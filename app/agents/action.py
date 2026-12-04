"""Action agent: a ReAct loop with Gemini function calling over the toolbox."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from google.genai import types

from app.llm import LLM, user
from app.tools import ESCALATE, Toolbox

SYSTEM = """You are the action agent of an e-commerce support team. You resolve tickets by
calling tools that read and change real orders.

Work step by step: decide what you need to know, call a tool, read the result, repeat.
Rules:
- Always look up the order before changing it or answering about it.
- Never say something was done unless a tool call confirmed it.
- If a tool returns an error, read its code. Explain policy limits (e.g. refund window
  expired, address locked after shipping) to the customer politely.
- Call escalate_to_human when a tool returns approval_required, when the customer asks for
  something no tool can do, or when you are unsure.
- If the ticket has no order id and you need one, ask the customer for it.
When done, reply with the final message to the customer (no tool call). Be brief and
concrete: include dates, amounts, ids and next steps."""


@dataclass
class Step:
    tool: str
    args: dict[str, Any]
    result: dict[str, Any]


@dataclass
class ActionOutcome:
    reply: str
    escalated: bool = False
    escalation_reason: str = ""
    steps: list[Step] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


async def run(
    llm: LLM,
    toolbox: Toolbox,
    ticket: str,
    *,
    context: str = "",
    feedback: str = "",
    max_steps: int = 6,
) -> ActionOutcome:
    prompt = ticket if not context else f"{context}\n\nCustomer ticket:\n{ticket}"
    if feedback:
        prompt += f"\n\nA reviewer rejected your previous reply: {feedback}\nFix these problems."
    contents: list[types.Content] = [user(prompt)]
    out = ActionOutcome(reply="")

    for _ in range(max_steps):
        res = await llm.generate(contents, system=SYSTEM, tools=toolbox.declarations)
        out.input_tokens += res.input_tokens
        out.output_tokens += res.output_tokens

        if not res.function_calls:
            out.reply = res.text.strip()
            return out

        contents.append(res.content)
        responses = []
        for fc in res.function_calls:
            if fc.name == ESCALATE:
                out.escalated = True
                out.escalation_reason = str(fc.args.get("reason", "escalated by agent"))
                out.steps.append(Step(fc.name, fc.args, {"status": "escalated"}))
                return out
            result = await toolbox.call(fc.name, fc.args)
            out.steps.append(Step(fc.name, fc.args, result))
            responses.append(types.Part(function_response=types.FunctionResponse(
                id=fc.id, name=fc.name, response=result)))
        contents.append(types.Content(role="user", parts=responses))

    out.escalated = True
    out.escalation_reason = f"no answer after {max_steps} steps"
    return out


def steps_summary(steps: list[Step]) -> str:
    return "\n".join(f"- {s.tool}({json.dumps(s.args)}) -> {json.dumps(s.result)[:600]}" for s in steps)
