import os

import pytest

from app.audit import AuditLog, events_for

RESULT = {
    "ticket_id": "t-audit-1", "status": "escalated", "intent": "refund", "agent": "action",
    "reply": "handed off", "order_id": "ORD-1007", "escalation_reason": "approval_required",
    "citations": [], "attempts": 1, "input_tokens": 100, "output_tokens": 20, "latency_ms": 900,
    "steps": [
        {"attempt": 1, "tool": "get_order", "args": {"order_id": "ORD-1007"}, "result": {"total": 769}},
        {"attempt": 1, "tool": "escalate_to_human", "args": {"reason": "approval_required"}, "result": {"status": "escalated"}},
    ],
    "reflections": [],
}


def test_events_are_ordered():
    types = [t for t, _ in events_for(RESULT)]
    assert types == ["route", "tool_call", "tool_call", "escalation"]


@pytest.mark.anyio
@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL (Postgres)")
async def test_record_and_read_back():
    audit = await AuditLog.connect(os.environ["TEST_DATABASE_URL"])
    try:
        await audit.conn.execute("DELETE FROM tickets WHERE id = %s", (RESULT["ticket_id"],))
        await audit.record("refund ORD-1007", "s1", RESULT)
        row = await audit.ticket(RESULT["ticket_id"])
        assert row["status"] == "escalated" and [e["type"] for e in row["events"]][-1] == "escalation"
        assert row["events"][1]["payload"]["tool"] == "get_order"
        assert any(e["id"] == RESULT["ticket_id"] for e in await audit.escalations())
    finally:
        await audit.close()
