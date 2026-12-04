import httpx
import pytest

from app.orchestrator import HANDOFF_REPLY, Orchestrator
from company_api import main as company
from mcp_server.server import make_server
from tests.fakes import FakeLLM, as_json, call, text


@pytest.fixture
def mcp():
    company.reset()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=company.app), base_url="http://company")
    return make_server(http)


def routed(intent, order_id=None):
    return as_json({"intent": intent, "order_id": order_id, "summary": "s"})


@pytest.mark.anyio
async def test_action_ticket_resolved_after_review(mcp):
    agent = FakeLLM(call("get_order", order_id="ORD-1001"), text("Your order ORD-1001 is listed."))
    fast = FakeLLM(routed("order_status", "ORD-1001"), as_json({"approved": True, "issues": ""}))
    res = await Orchestrator(agent, fast, mcp).handle("status of ORD-1001?")
    assert res.status == "resolved" and res.reply == "Your order ORD-1001 is listed."
    assert res.steps[0]["tool"] == "get_order" and res.reflections[0]["approved"]
    assert res.input_tokens > 0


@pytest.mark.anyio
async def test_rejected_reply_is_retried_with_feedback(mcp):
    agent = FakeLLM(text("Refunded!"), call("get_order", order_id="ORD-1001"), text("Here is your order status."))
    fast = FakeLLM(
        routed("order_status", "ORD-1001"),
        as_json({"approved": False, "issues": "Claims a refund no tool made."}),
        as_json({"approved": True, "issues": ""}),
    )
    res = await Orchestrator(agent, fast, mcp).handle("status of ORD-1001?")
    assert res.status == "resolved" and res.attempts == 2
    retry_prompt = agent.calls[1]["contents"][0].parts[0].text
    assert "Claims a refund no tool made." in retry_prompt


@pytest.mark.anyio
async def test_escalates_when_review_keeps_failing(mcp):
    agent = FakeLLM(text("wrong"), text("still wrong"))
    fast = FakeLLM(routed("refund", "ORD-1001"), *[as_json({"approved": False, "issues": "bad"})] * 2)
    res = await Orchestrator(agent, fast, mcp).handle("refund ORD-1001")
    assert res.status == "escalated" and res.reply == HANDOFF_REPLY and "review" in res.escalation_reason


@pytest.mark.anyio
async def test_policy_question_uses_retrieval(mcp):
    fast = FakeLLM(
        routed("policy_question"),
        as_json({"answerable": True, "answer": "30 days.", "citations": ["returns-and-refunds#refund-window"]}),
    )
    res = await Orchestrator(FakeLLM(), fast, mcp).handle("how long is the refund window?")
    assert res.status == "resolved" and res.agent == "retrieval" and res.citations


@pytest.mark.anyio
async def test_other_goes_to_human(mcp):
    res = await Orchestrator(FakeLLM(), FakeLLM(routed("other")), mcp).handle("I want to speak to a manager")
    assert res.status == "escalated" and res.agent == "human"
