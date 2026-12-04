"""Tools available to the action agent.

Order tools come from the MCP server (listed at runtime and converted to
Gemini function declarations). Two local tools are added: policy search and
escalation to a human.
"""

from __future__ import annotations

import json
from typing import Any

from google.genai import types
from mcp.client.client import Client

from app import kb

ESCALATE = "escalate_to_human"
SEARCH_POLICIES = "search_policies"

LOCAL_TOOLS = [
    types.FunctionDeclaration(
        name=SEARCH_POLICIES,
        description="Search the company's support policies (refunds, shipping, warranty, payments, addresses).",
        parameters_json_schema={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to look up"}},
            "required": ["query"],
        },
    ),
    types.FunctionDeclaration(
        name=ESCALATE,
        description=(
            "Hand the ticket to a human agent. Use when a tool says approval_required, when the "
            "request needs something the tools cannot do, or when you are unsure what is correct."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {"reason": {"type": "string", "description": "Short reason for the human agent"}},
            "required": ["reason"],
        },
    ),
]


def _clean_schema(schema: dict) -> dict:
    """Drop JSON-schema keys Gemini does not need (titles)."""
    if isinstance(schema, dict):
        return {k: _clean_schema(v) for k, v in schema.items() if k != "title"}
    if isinstance(schema, list):
        return [_clean_schema(v) for v in schema]
    return schema


class Toolbox:
    """Connects to the MCP server for the lifetime of one ticket."""

    def __init__(self, target):
        # target: MCP server URL, or an MCPServer instance (tests)
        self._client = Client(target)
        self.declarations: list[types.FunctionDeclaration] = []
        self._mcp_names: set[str] = set()

    async def __aenter__(self) -> Toolbox:
        await self._client.__aenter__()
        listed = await self._client.list_tools()
        for tool in listed.tools:
            self._mcp_names.add(tool.name)
            self.declarations.append(types.FunctionDeclaration(
                name=tool.name,
                description=tool.description or "",
                parameters_json_schema=_clean_schema(tool.input_schema),
            ))
        self.declarations.extend(LOCAL_TOOLS)
        return self

    async def __aexit__(self, *exc) -> None:
        await self._client.__aexit__(*exc)

    async def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == SEARCH_POLICIES:
            hits = kb.index().search(str(args.get("query", "")), k=2)
            return {"results": [{"id": c.id, "text": c.text} for c, _ in hits]}
        if name not in self._mcp_names:
            return {"error": {"code": "unknown_tool", "message": f"No tool named {name}"}}

        result = await self._client.call_tool(name, args)
        if result.structured_content is not None:
            return dict(result.structured_content)
        text = " ".join(getattr(c, "text", "") for c in result.content)
        if result.is_error:
            return {"error": {"code": "invalid_arguments", "message": text[:500]}}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"result": text}
