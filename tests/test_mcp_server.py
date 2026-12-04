import httpx
import pytest
from mcp.client.client import Client

from company_api import main as company
from mcp_server.server import make_server


@pytest.fixture
def server():
    company.reset()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=company.app), base_url="http://company")
    return make_server(http)


@pytest.mark.anyio
async def test_lists_four_typed_tools(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {"get_order", "track_shipment", "create_refund", "update_shipping_address"}
    order_id = tools["get_order"].input_schema["properties"]["order_id"]
    assert order_id["pattern"] == r"^ORD-\d{4}$"


@pytest.mark.anyio
async def test_tool_calls_company_api(server):
    async with Client(server) as client:
        ok = await client.call_tool("get_order", {"order_id": "ORD-1001"})
        missing = await client.call_tool("get_order", {"order_id": "ORD-9999"})
    assert ok.structured_content["order_id"] == "ORD-1001"
    assert missing.structured_content["error"]["code"] == "order_not_found"


@pytest.mark.anyio
async def test_invalid_arguments_are_rejected(server):
    async with Client(server) as client:
        bad = await client.call_tool("get_order", {"order_id": "1001"})
    assert bad.is_error


@pytest.fixture
def anyio_backend():
    return "asyncio"
