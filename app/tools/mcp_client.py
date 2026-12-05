"""MCP Client adapter for ASTRA OS to invoke Model Context Protocol tools."""

from __future__ import annotations

import uuid
from typing import Any

from app.tools.mcp_server import AstraMCPServer


class MCPClient:
    """Client that communicates with AstraMCPServer via JSON-RPC 2.0."""

    def __init__(self, server: AstraMCPServer | None = None) -> None:
        self.server = server or AstraMCPServer()

    def list_tools(self) -> list[dict[str, Any]]:
        resp = self.server.handle_jsonrpc({
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/list",
            "params": {},
        })
        return resp.get("result", {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        resp = self.server.handle_jsonrpc({
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        return resp.get("result", {"isError": True, "error": resp.get("error")})
