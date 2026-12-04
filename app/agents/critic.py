"""Reflection step: a second model call checks the action agent's reply."""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.llm import LLM, user

SYSTEM = """You review replies written by a support agent before they reach the customer.
You get the ticket, the tool calls the agent made with their results, and the draft reply.
Approve the reply only if ALL of these hold:
1. Every fact in the reply (status, dates, amounts, ids) matches a tool result.
2. It does not claim an action (refund, address change) that no tool result confirms.
3. It follows the tool errors (e.g. does not promise a refund the API refused).
4. It actually answers what the customer asked, or asks for missing information.
If not approved, list the concrete problems in one or two sentences."""

SCHEMA = {
    "type": "object",
    "properties": {"approved": {"type": "boolean"}, "issues": {"type": "string"}},
    "required": ["approved", "issues"],
}


@dataclass
class Review:
    approved: bool
    issues: str
    input_tokens: int = 0
    output_tokens: int = 0


async def review(llm: LLM, ticket: str, tool_log: str, reply: str) -> Review:
    prompt = f"Ticket:\n{ticket}\n\nTool calls:\n{tool_log or '(none)'}\n\nDraft reply:\n{reply}"
    res = await llm.generate([user(prompt)], system=SYSTEM, json_schema=SCHEMA)
    try:
        data = json.loads(res.text)
        return Review(bool(data["approved"]), str(data.get("issues", "")), res.input_tokens, res.output_tokens)
    except (json.JSONDecodeError, KeyError, TypeError):
        # An unreadable review must not let an unchecked reply through.
        return Review(False, "review could not be parsed", res.input_tokens, res.output_tokens)
