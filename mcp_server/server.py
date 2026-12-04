"""MCP server exposing the company API as typed tools for the agents.

Tools never raise on business-rule failures; they return
{"error": {"code": ..., "message": ...}} so the agent can read the reason
(for example "approval_required") and decide what to do next.
"""

import os
from typing import Annotated, Any

import httpx
from mcp.server.mcpserver import MCPServer
from pydantic import Field

OrderId = Annotated[str, Field(pattern=r"^ORD-\d{4}$", description="Order id, e.g. ORD-1042")]


def _error(resp: httpx.Response) -> dict[str, Any]:
    try:
        detail = resp.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict):
        return {"error": detail}
    return {"error": {"code": f"http_{resp.status_code}", "message": str(detail or resp.text)[:300]}}


def make_server(http: httpx.AsyncClient) -> MCPServer:
    """Build the server around an HTTP client pointed at the company API."""
    mcp = MCPServer(
        "support-tools",
        instructions="Tools for looking up and changing customer orders.",
    )

    async def call(method: str, path: str, json: dict | None = None) -> dict[str, Any]:
        try:
            resp = await http.request(method, path, json=json)
        except httpx.HTTPError as exc:
            return {"error": {"code": "company_api_unavailable", "message": str(exc)}}
        return resp.json() if resp.is_success else _error(resp)

    @mcp.tool()
    async def get_order(order_id: OrderId) -> dict[str, Any]:
        """Get an order's status, items, total, dates, shipping address and refunds."""
        return await call("GET", f"/orders/{order_id}")

    @mcp.tool()
    async def track_shipment(order_id: OrderId) -> dict[str, Any]:
        """Get the carrier, estimated delivery date and tracking events for a shipped order."""
        return await call("GET", f"/orders/{order_id}/shipment")

    @mcp.tool()
    async def create_refund(
        order_id: OrderId,
        reason: Annotated[str, Field(min_length=3, max_length=500, description="Why the customer wants a refund")],
        amount: Annotated[float | None, Field(gt=0, description="Amount to refund; omit for the full order total")] = None,
    ) -> dict[str, Any]:
        """Refund a delivered order. Only allowed within 30 days of delivery, once per order,
        and up to 500 without human approval."""
        body: dict[str, Any] = {"reason": reason}
        if amount is not None:
            body["amount"] = amount
        return await call("POST", f"/orders/{order_id}/refunds", body)

    @mcp.tool()
    async def update_shipping_address(
        order_id: OrderId,
        address: Annotated[str, Field(min_length=10, max_length=200, description="Full new street address")],
    ) -> dict[str, Any]:
        """Change the shipping address of an order that has not shipped yet."""
        return await call("PATCH", f"/orders/{order_id}/address", {"address": address})

    return mcp


def main():
    from mcp.server.transport_security import TransportSecuritySettings

    base_url = os.environ.get("COMPANY_API_URL", "http://localhost:8001")
    server = make_server(httpx.AsyncClient(base_url=base_url, timeout=10))
    server.run(
        transport="streamable-http",
        host=os.environ.get("MCP_HOST", "127.0.0.1"),
        port=int(os.environ.get("MCP_PORT", "8002")),
        # Other containers reach this server by service name, not localhost.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


if __name__ == "__main__":
    main()
