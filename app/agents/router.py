"""Router agent: decides what kind of ticket this is and who handles it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.llm import LLM, user

INTENTS = ["order_status", "shipping", "refund", "address_change", "policy_question", "other"]

# Which agent handles each intent.
ACTION_INTENTS = {"order_status", "shipping", "refund", "address_change"}

SYSTEM = """You are the routing agent of an e-commerce support team.
Classify the customer's ticket:
- order_status: questions about an order's state, items or total
- shipping: where is my package, delivery date, tracking
- refund: wants money back, return, damaged or wrong item
- address_change: wants to change the delivery address
- policy_question: general "how does it work" questions about returns, refunds, shipping
  times and costs, warranty coverage, payment methods, or account settings (email,
  password, tiers) that do not need a specific order looked up
- other: requests that need a person to act (talk to a manager, delete an account,
  billing disputes, warranty claims) or anything unrelated to orders

Extract the order id if one is mentioned (format ORD-1234), else null.
Write a one-sentence summary of what the customer wants."""

SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "order_id": {"type": ["string", "null"]},
        "summary": {"type": "string"},
    },
    "required": ["intent", "order_id", "summary"],
}

ORDER_RE = re.compile(r"\bORD-?\s?(\d{4})\b", re.IGNORECASE)


@dataclass
class Route:
    intent: str
    order_id: str | None
    summary: str

    @property
    def agent(self) -> str:
        if self.intent in ACTION_INTENTS:
            return "action"
        if self.intent == "policy_question":
            return "retrieval"
        return "human"


def find_order_id(text: str) -> str | None:
    m = ORDER_RE.search(text)
    return f"ORD-{m.group(1)}" if m else None


async def route(llm: LLM, message: str) -> tuple[Route, int, int]:
    """Returns the route plus input/output tokens used."""
    result = await llm.generate([user(message)], system=SYSTEM, json_schema=SCHEMA)
    try:
        data = json.loads(result.text)
        intent = data["intent"] if data.get("intent") in INTENTS else "other"
        order_id = data.get("order_id") or None
        summary = data.get("summary") or message[:200]
    except (json.JSONDecodeError, KeyError, TypeError):
        intent, order_id, summary = "other", None, message[:200]

    # Trust the text over the model for the id format.
    order_id = find_order_id(order_id or "") or find_order_id(message)
    return Route(intent, order_id, summary), result.input_tokens, result.output_tokens
