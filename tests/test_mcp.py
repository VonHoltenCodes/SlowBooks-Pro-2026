"""MCP endpoint (app/routes/mcp.py): JSON-RPC over POST /api/mcp so external
agents can discover and call the read-only accounting tools in
app/services/ai_tools.py. Covers the protocol flow (initialize →
tools/list → tools/call), error shapes, and — critically — that a readonly
token may use MCP (POST, but read-only by construction) while still being
barred from every REST write."""

import json
from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.services.ai_tools import TOOLS


def _rpc(client, method, params=None, req_id=1):
    body = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/api/mcp", json=body)


def _mint(client, label="mcp-agent", role="readonly"):
    r = client.post("/api/tokens", json={"label": label, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(token):
    """Fresh cookie-less client so the Bearer path (not the session) auths."""
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {token}"
    return c


# ---------------------------------------------------------------------------
# Protocol flow (admin session — the `client` fixture)
# ---------------------------------------------------------------------------


def test_initialize(client):
    r = _rpc(
        client,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "clientInfo": {"name": "mcp-test", "version": "0.1"},
        },
    )
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "slowbooks-mcp"
    assert result["capabilities"]["tools"]["listChanged"] is False


def test_tools_list(client):
    r = _rpc(client, "tools/list")
    assert r.status_code == 200, r.text
    tools = r.json()["result"]["tools"]
    assert {t["name"] for t in tools} == set(TOOLS)
    assert len(tools) == len(TOOLS) == 16
    for t in tools:
        assert t["annotations"]["readOnlyHint"] is True
        assert t["inputSchema"]["type"] == "object"
        assert t["description"]


def test_tools_call_get_current_date(client):
    r = _rpc(client, "tools/call", {"name": "get_current_date", "arguments": {}})
    assert r.status_code == 200, r.text
    content = r.json()["result"]["content"]
    assert content[0]["type"] == "text"
    payload = json.loads(content[0]["text"])
    assert payload["current_date"] == date.today().isoformat()
    assert r.json()["result"]["isError"] is False


def test_tools_call_unknown_tool_is_error_not_500(client):
    r = _rpc(client, "tools/call", {"name": "wire_money", "arguments": {}})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is True
    assert "Unknown tool" in result["content"][0]["text"]


def test_unknown_method_is_jsonrpc_error(client):
    r = _rpc(client, "resources/list")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["error"]["code"] == -32601
    assert body["id"] == 1


def test_tools_call_missing_name_is_invalid_params(client):
    r = _rpc(client, "tools/call", {"arguments": {}})
    assert r.json()["error"]["code"] == -32602


def test_invalid_json_is_parse_error(client):
    r = client.post(
        "/api/mcp", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["error"]["code"] == -32700


def test_get_info(client):
    r = client.get("/api/mcp")
    assert r.status_code == 200, r.text
    assert r.json()["server"]["name"] == "slowbooks-mcp"
    assert r.json()["endpoint"] == "POST /api/mcp (JSON-RPC 2.0)"


def test_ping(client):
    r = _rpc(client, "ping")
    assert r.status_code == 200, r.text
    assert r.json()["result"] == {}


# ---------------------------------------------------------------------------
# Auth: unauthenticated, and the readonly-token role gate
# ---------------------------------------------------------------------------


def test_unauthenticated_mcp_is_401(unauthed_client):
    assert _rpc(unauthed_client, "tools/list").status_code == 401


def test_readonly_token_can_use_mcp_but_not_write_rest(client):
    tok = _mint(client, "mcp-readonly", "readonly")["token"]
    api = _bearer(tok)
    # MCP is POST transport over read-only tools: allowed for readonly.
    assert _rpc(api, "initialize").status_code == 200
    r = _rpc(api, "tools/list")
    assert r.status_code == 200, r.text
    assert len(r.json()["result"]["tools"]) == len(TOOLS)
    r = _rpc(api, "tools/call", {"name": "get_current_date", "arguments": {}})
    assert r.status_code == 200, r.text
    # …but REST writes stay closed to the same token.
    assert api.post("/api/customers", json={"name": "Nope"}).status_code == 403
    assert api.get("/api/customers").status_code == 200


def test_bookkeeper_token_can_use_mcp(client):
    tok = _mint(client, "mcp-keeper", "bookkeeper")["token"]
    api = _bearer(tok)
    assert _rpc(api, "tools/list").status_code == 200
    r = _rpc(api, "tools/call", {"name": "list_customers", "arguments": {}})
    assert r.status_code == 200, r.text
    assert r.json()["result"]["isError"] is False
