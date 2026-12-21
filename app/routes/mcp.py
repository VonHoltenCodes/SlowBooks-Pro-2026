"""MCP (Model Context Protocol) endpoint for Slowbooks.

Exposes the existing AI accounting tools (app/services/ai_tools.py) over
JSON-RPC 2.0 so external agents — Claude Desktop, Hermes, Zapier MCP, any
MCP-compatible client — can work the books directly.

Transport: streamable HTTP (POST /api/mcp). Auth: the same scoped Bearer
API tokens every other /api route uses (bookkeeper role recommended for
agents; read-only roles are enforced by the existing role middleware, and
every MCP tool here is read-only by construction).

Protocol flow:
    1. initialize  → client sends protocolVersion + capabilities
    2. tools/list  → JSON schemas for all accounting tools
    3. tools/call  → execute one tool by name with arguments

Error style follows JSON-RPC 2.0: {"jsonrpc":"2.0","error":{code,message}}.
Method-not-found uses -32601; bad params use -32602; auth failures are
plain HTTP 401/403 (handled upstream by the session middleware).
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.services.ai_tools import TOOLS, call_tool, get_tool_schema

router = APIRouter(prefix="/api/mcp", tags=["mcp"])

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {
    "name": "slowbooks-mcp",
    "version": "1.0.0",
    "title": "Slowbooks Pro Accounting",
    "description": (
        "Double-entry accounting tools: search bills, invoices, transactions, "
        "payments; list customers, vendors, accounts; balances, P&L, balance "
        "sheet, aging, tax and category summaries."
    ),
}

_JSONRPC_PARSE_ERROR = -32700
_JSONRPC_METHOD_NOT_FOUND = -32601
_JSONRPC_INVALID_PARAMS = -32602
_JSONRPC_INTERNAL_ERROR = -32603


def _rpc_result(req_id: Any, result: Dict[str, Any]) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})


def _rpc_error(req_id: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
    )


def _tools_list_payload() -> Dict[str, Any]:
    """All tools in MCP tool shape (name, description, inputSchema)."""
    tools = []
    for name in sorted(TOOLS):
        spec = get_tool_schema(name)
        if spec:
            tools.append(
                {
                    "name": spec["name"],
                    "description": spec["description"],
                    "inputSchema": spec["parameters"],
                    # All tools are read-only queries over the ledger —
                    # declared so clients can auto-approve without prompting.
                    "annotations": {"readOnlyHint": True},
                }
            )
    return {"tools": tools}


def _tool_call_payload(name: str, arguments: Dict[str, Any], db) -> Dict[str, Any]:
    """Execute a tool and wrap the result in MCP content blocks."""
    if name not in TOOLS:
        return {
            "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
            "isError": True,
        }
    result = call_tool(name, db, **arguments)
    import json as _json

    try:
        text = _json.dumps(result, default=str)
    except (TypeError, ValueError):
        text = str(result)
    return {
        "content": [{"type": "text", "text": text}],
        "isError": "error" in result,
    }


@router.post("")
async def mcp_endpoint(request: Request):
    """Single JSON-RPC entry point. One request → one response (no batching)."""
    try:
        body = await request.json()
    except Exception:
        return _rpc_error(None, _JSONRPC_PARSE_ERROR, "Invalid JSON body")

    # JSON-RPC requires an id for requests; notifications (no id) get no reply
    # but MCP clients don't send notifications here, so treat missing id as
    # parse-level noise.
    req_id = body.get("id")
    method = body.get("method")
    params = body.get("params") or {}

    if method == "initialize":
        client_info = params.get("clientInfo") or {}
        return _rpc_result(
            req_id,
            {
                "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": (
                    "Slowbooks Pro double-entry accounting. Authenticated with a "
                    "scoped API token. Call tools/list to discover the accounting "
                    "tools, then tools/call to run them. All tools are read-only."
                ),
                "_client": client_info.get("name", "unknown"),
            },
        )

    if method == "notifications/initialized":
        # Notification per spec: no response body needed, but 200 keeps
        # simple HTTP clients happy.
        return JSONResponse({"jsonrpc": "2.0", "result": {}})

    if method == "tools/list":
        return _rpc_result(req_id, _tools_list_payload())

    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return _rpc_error(req_id, _JSONRPC_INVALID_PARAMS, "Missing tool name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _rpc_error(req_id, _JSONRPC_INVALID_PARAMS, "arguments must be an object")
        from app.database import SessionLocal

        db = SessionLocal()
        try:
            return _rpc_result(req_id, _tool_call_payload(name, arguments, db))
        finally:
            db.close()

    if method == "ping":
        return _rpc_result(req_id, {})

    return _rpc_error(req_id, _JSONRPC_METHOD_NOT_FOUND, f"Unknown method: {method}")


@router.get("")
async def mcp_info():
    """Human/agent-readable hint: MCP speaks POST only."""
    return {
        "server": SERVER_INFO,
        "transport": "streamable-http",
        "endpoint": "POST /api/mcp (JSON-RPC 2.0)",
        "auth": "Authorization: Bearer <slowbooks api token>",
        "protocolVersion": PROTOCOL_VERSION,
    }
