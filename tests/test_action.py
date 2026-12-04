import httpx
import pytest

from app.agents import action
from app.tools import Toolbox
from company_api import main as company
from mcp_server.server import make_server
from tests.fakes import FakeLLM, call, text


@pytest.fixture
def mcp():
    company.reset()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=company.app), base_url="http://company")
    return make_server(http)


def order_with(status):
    return next(o for o in company.ORDERS.values() if o["status"] == status)


@pytest.mark.anyio
async def test_toolbox_merges_mcp_and_local_tools(mcp):
    async with Toolbox(mcp) as tb:
        names = {d.name for d in tb.declarations}
    assert {"get_order", "track_shipment", "create_refund", "update_shipping_address",
            "search_policies", "escalate_to_human"} <= names


@pytest.mark.anyio
async def test_react_loop_calls_tool_then_answers(mcp):
    order = order_with("shipped")
    llm = FakeLLM(
        call("track_shipment", order_id=order["order_id"]),
        text("Your package is on the way."),
    )
    async with Toolbox(mcp) as tb:
        out = await action.run(llm, tb, f"where is {order['order_id']}?")
    assert out.reply == "Your package is on the way." and not out.escalated
    assert out.steps[0].tool == "track_shipment" and out.steps[0].result["carrier"]
    # The tool result is sent back to the model as a function response.
    fr = llm.calls[1]["contents"][-1].parts[0].function_response
    assert fr.name == "track_shipment" and fr.response["order_id"] == order["order_id"]


@pytest.mark.anyio
async def test_escalation_stops_the_loop(mcp):
    llm = FakeLLM(call("escalate_to_human", reason="refund above limit"))
    async with Toolbox(mcp) as tb:
        out = await action.run(llm, tb, "refund ORD-1001")
    assert out.escalated and out.escalation_reason == "refund above limit"


@pytest.mark.anyio
async def test_step_limit_escalates(mcp):
    llm = FakeLLM(*[call("get_order", order_id="ORD-1001") for _ in range(3)])
    async with Toolbox(mcp) as tb:
        out = await action.run(llm, tb, "hi", max_steps=3)
    assert out.escalated and "3 steps" in out.escalation_reason
