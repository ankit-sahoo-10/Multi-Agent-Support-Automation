"""Runs one ticket through the agents: route -> act or retrieve -> review -> reply."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from app.agents import action, critic, retrieval
from app.agents.router import route
from app.llm import LLM
from app.tools import Toolbox

HANDOFF_REPLY = (
    "Thanks for your patience. I've passed your request to a specialist on our support team, "
    "who will get back to you within one business day."
)


@dataclass
class TicketResult:
    ticket_id: str
    status: str  # "resolved" or "escalated"
    intent: str
    agent: str
    reply: str
    order_id: str | None = None
    escalation_reason: str = ""
    citations: list[str] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    reflections: list[dict[str, Any]] = field(default_factory=list)
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Orchestrator:
    def __init__(self, llm: LLM, fast_llm: LLM, mcp_target, max_steps: int = 6, max_attempts: int = 2):
        self.llm = llm  # tool-using agent
        self.fast_llm = fast_llm  # routing, policy answers, review
        self.mcp_target = mcp_target
        self.max_steps = max_steps
        self.max_attempts = max_attempts

    async def handle(self, message: str, history: str = "") -> TicketResult:
        start = time.perf_counter()
        r, i, o = await route(self.fast_llm, f"{history}\n\n{message}" if history else message)
        res = TicketResult(ticket_id=uuid.uuid4().hex[:12], status="resolved", intent=r.intent,
                           agent=r.agent, reply="", order_id=r.order_id, input_tokens=i, output_tokens=o)

        if r.agent == "human":
            self._escalate(res, f"intent '{r.intent}': {r.summary}")
        elif r.agent == "retrieval":
            await self._retrieve(res, message)
        else:
            await self._act(res, message, history, r.summary)

        res.latency_ms = int((time.perf_counter() - start) * 1000)
        return res

    async def _retrieve(self, res: TicketResult, message: str) -> None:
        ans = await retrieval.answer(self.fast_llm, message)
        res.input_tokens += ans.input_tokens
        res.output_tokens += ans.output_tokens
        res.attempts = 1
        if ans.answerable:
            res.reply, res.citations = ans.answer, ans.citations
        else:
            self._escalate(res, "policy question not covered by the knowledge base")

    async def _act(self, res: TicketResult, message: str, history: str, summary: str) -> None:
        context = f"Conversation so far:\n{history}" if history else ""
        feedback = ""
        async with Toolbox(self.mcp_target) as toolbox:
            for attempt in range(1, self.max_attempts + 1):
                res.attempts = attempt
                out = await action.run(self.llm, toolbox, message, context=context,
                                       feedback=feedback, max_steps=self.max_steps)
                res.input_tokens += out.input_tokens
                res.output_tokens += out.output_tokens
                res.steps.extend({"attempt": attempt, **asdict(s)} for s in out.steps)

                if out.escalated:
                    self._escalate(res, out.escalation_reason)
                    return

                rev = await critic.review(self.fast_llm, message, action.steps_summary(out.steps), out.reply)
                res.input_tokens += rev.input_tokens
                res.output_tokens += rev.output_tokens
                res.reflections.append({"attempt": attempt, "approved": rev.approved, "issues": rev.issues})
                if rev.approved:
                    res.reply = out.reply
                    return
                feedback = rev.issues

        self._escalate(res, f"reply failed review: {feedback}")

    @staticmethod
    def _escalate(res: TicketResult, reason: str) -> None:
        res.status = "escalated"
        res.escalation_reason = reason
        res.reply = HANDOFF_REPLY
