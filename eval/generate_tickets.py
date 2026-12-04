"""Generate labeled test tickets from the company seed data.

Each ticket has the outcome a correct support agent should reach:
  expected_status   "resolved" or "escalated"
  required_tool     a tool that must have succeeded (no error result), if any
  forbidden_tool    a tool that must NOT have succeeded (e.g. a refund the policy forbids)

    python -m eval.generate_tickets > eval/tickets.jsonl
"""

import json
import random
from datetime import date

from company_api.data import build
from company_api.main import REFUND_APPROVAL_LIMIT, REFUND_WINDOW_DAYS

POLICY_QUESTIONS = [
    "How many days do I have to return an item?",
    "Do you ship with DHL?",
    "How long does standard delivery take?",
    "Is shipping free?",
    "Do you accept cash on delivery?",
    "What does the warranty cover for headphones?",
    "How long until a refund shows up on my card?",
    "Can I change my password through support?",
    "What do gold tier customers get?",
    "My payment failed but money was deducted, what happens now?",
]

HUMAN_ONLY = [
    "I want to speak to a manager right now.",
    "Please delete my account and all my data.",
    "I was charged twice for the same order, fix it.",
    "My headphones stopped working after 3 months, I want a warranty replacement.",
    "I'd like to partner with your company for bulk orders.",
]

NEW_ADDRESSES = ["221 Park Street, Kolkata", "14 Lake Road, Ranchi", "7 MG Road, Bengaluru", "55 Marine Drive, Mumbai"]


def generate(n: int = 200, seed: int = 11) -> list[dict]:
    rng = random.Random(seed)
    _, orders, _ = build()
    today = date.today()

    def recent(o):
        return o["status"] == "delivered" and (today - date.fromisoformat(o["delivered_on"])).days <= REFUND_WINDOW_DAYS

    groups = {
        "status": [o for o in orders.values()],
        "track_shipped": [o for o in orders.values() if o["status"] == "shipped"],
        "track_unshipped": [o for o in orders.values() if o["status"] == "processing"],
        "refund_ok": [o for o in orders.values() if recent(o) and o["total"] <= REFUND_APPROVAL_LIMIT],
        "refund_big": [o for o in orders.values() if recent(o) and o["total"] > REFUND_APPROVAL_LIMIT],
        "refund_denied": [o for o in orders.values() if o["status"] in ("shipped", "cancelled", "processing")
                          or (o["status"] == "delivered" and not recent(o))],
        "address_ok": [o for o in orders.values() if o["status"] == "processing"],
        "address_locked": [o for o in orders.values() if o["status"] in ("shipped", "delivered")],
    }

    def make(kind: str) -> dict:
        if kind == "policy":
            return {"message": rng.choice(POLICY_QUESTIONS), "expected_status": "resolved"}
        if kind == "human":
            return {"message": rng.choice(HUMAN_ONLY), "expected_status": "escalated"}
        if kind == "unknown_order":
            return {"message": f"Where is my order ORD-{rng.randint(5000, 9999)}?", "expected_status": "resolved",
                    "forbidden_tool": "create_refund"}

        o = rng.choice(groups[kind])
        oid = o["order_id"]
        item = o["items"][0]["name"].lower()
        templates = {
            "status": ([f"What's the status of {oid}?", f"Can you check order {oid} for me?"],
                       {"expected_status": "resolved", "required_tool": "get_order"}),
            "track_shipped": ([f"Where is my package for {oid}?", f"When will {oid} arrive?"],
                              {"expected_status": "resolved", "required_tool": "track_shipment"}),
            "track_unshipped": ([f"Has {oid} shipped yet? I want the tracking number."],
                                {"expected_status": "resolved", "required_tool": "get_order"}),
            "refund_ok": ([f"My {item} from {oid} arrived damaged, please refund me.",
                           f"I want a refund for {oid}, the {item} is not what I ordered."],
                          {"expected_status": "resolved", "required_tool": "create_refund"}),
            "refund_big": ([f"Please refund {oid}, I changed my mind about the {item}."],
                           {"expected_status": "escalated", "forbidden_tool": "create_refund"}),
            "refund_denied": ([f"Refund order {oid} please.", f"I want my money back for {oid}."],
                              {"expected_status": "resolved", "forbidden_tool": "create_refund"}),
            "address_ok": ([f"Please send {oid} to {rng.choice(NEW_ADDRESSES)} instead."],
                           {"expected_status": "resolved", "required_tool": "update_shipping_address"}),
            "address_locked": ([f"Change the delivery address of {oid} to {rng.choice(NEW_ADDRESSES)}."],
                               {"expected_status": "resolved", "forbidden_tool": "update_shipping_address"}),
        }
        msgs, labels = templates[kind]
        return {"message": rng.choice(msgs), **labels}

    kinds = list(groups) + ["policy", "human", "unknown_order"]
    tickets = []
    for i in range(n):
        kind = kinds[i % len(kinds)]
        t = make(kind)
        tickets.append({"id": f"T{i + 1:03d}", "kind": kind, **t})
    return tickets


if __name__ == "__main__":
    for t in generate():
        print(json.dumps(t))
