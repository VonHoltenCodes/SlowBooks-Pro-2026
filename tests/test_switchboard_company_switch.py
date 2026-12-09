"""A call through the AI assistant connection while the desktop app switches
companies.

On the desktop, Switch company stops the window's server (the line closes
with it) and opening the next company starts a new one, which opens the
line again. The relay remembers the assistant's 2025-11-25 session (it
keeps the session's id for days) and goes on sending it; the new server
must know it, or the first call after the switch is answered 404 with a
JSON-RPC error ("Session not found") although the books it names are still
connected.

Against the fake relay of test_switchboard_connect_1087; every credential
and token is made at run time.
"""

import json
import os
import secrets

import pytest

from app.services import switchboard_link as link
from app.switchboard import remote
from tests.test_switchboard_connect_1087 import _connected, _wait
from tests.test_switchboard_connect_1087 import relay  # noqa: F401  (fixture)

HANDSHAKE = "2025-11-25"


@pytest.fixture
def fake(relay):  # noqa: F811  (the fake relay of test_switchboard_connect_1087)
    return relay


def _initialize(line) -> str:
    init = line.mcp(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": HANDSHAKE,
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        }
    )
    assert init["status"] == 200, init
    return init["headers"]["mcp-session-id"]


def _call(line, sid, id_=2):
    return line.mcp(
        {
            "jsonrpc": "2.0",
            "id": id_,
            "method": "tools/call",
            "params": {"name": "context", "arguments": {}},
        },
        {"mcp-session-id": sid, "mcp-protocol-version": HANDSHAKE},
    )


def _switch_companies(fake, client):
    """What Switch company does to the connection: the window's server
    stops (its line closes), the next one starts (a new line, a new MCP
    core with nothing in memory)."""
    link.stop()
    assert _wait(
        lambda: client.get("/api/switchboard/status").json()["state"] != "connected"
    )
    link.start_in_background()
    line = fake.next_line()
    assert _wait(
        lambda: client.get("/api/switchboard/status").json()["state"] == "connected"
    )
    return line


def test_a_call_after_a_company_switch_is_served_in_the_same_session(fake, client):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    assert _call(line, sid)["status"] == 200

    line = _switch_companies(fake, client)

    called = _call(line, sid, id_=3)
    assert called["status"] == 200, called
    body = called["body"]
    assert "error" not in body, body
    assert body["result"].get("isError") is not True, body


def test_the_session_survives_more_than_one_switch(fake, client):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    for n in range(3):
        line = _switch_companies(fake, client)
        called = _call(line, sid, id_=10 + n)
        assert called["status"] == 200, called
        assert "error" not in called["body"], called


def test_a_session_ended_by_the_client_stays_ended_after_a_switch(fake, client):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    rid = "r" + secrets.token_hex(4)
    line.send(
        {
            "t": "mcp",
            "id": rid,
            "era": HANDSHAKE,
            "method": "DELETE",
            "headers": {"mcp-session-id": sid},
            "body": None,
        }
    )
    ended = line.expect("mcp.result")
    assert ended["status"] == 200, ended

    line = _switch_companies(fake, client)
    assert _call(line, sid)["status"] == 404


def test_a_session_this_computer_never_opened_is_still_not_found(fake, client):
    _connected(fake, client)
    line = _switch_companies(fake, client)
    called = _call(line, secrets.token_urlsafe(24))
    assert called["status"] == 404


def test_an_idle_session_is_not_brought_back(fake, client, monkeypatch):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    path = link.sessions_path()
    kept = json.loads(path.read_text())
    for entry in kept["sessions"].values():
        entry["used"] -= remote.SESSION_IDLE + 60
    path.write_text(json.dumps(kept))

    line = _switch_companies(fake, client)
    assert _call(line, sid)["status"] == 404


def test_a_new_connection_does_not_take_the_last_ones_sessions(fake, client):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    # the kept sessions belong to the line they were opened on: another
    # device credential (a Disconnect, then Connect) starts with none
    path = link.sessions_path()
    kept = json.loads(path.read_text())
    kept["line"] = secrets.token_hex(32)
    path.write_text(json.dumps(kept))

    line = _switch_companies(fake, client)
    assert _call(line, sid)["status"] == 404


def test_the_kept_sessions_hold_no_session_id_and_are_private(fake, client):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    path = link.sessions_path()
    text = path.read_text()
    assert sid not in text
    assert fake.credential not in text
    if os.name != "nt":
        assert (path.stat().st_mode & 0o777) == 0o600


def test_disconnect_forgets_the_kept_sessions(fake, client):
    _, line = _connected(fake, client)
    _initialize(line)
    assert link.sessions_path().exists()
    r = client.post("/api/switchboard/disconnect")
    assert r.status_code == 200, r.text
    assert not link.sessions_path().exists()


@pytest.mark.parametrize("damage", ["", "{", "[]", '{"v": 1, "sessions": 7}'])
def test_a_damaged_sessions_file_only_means_no_session_is_known(fake, client, damage):
    _, line = _connected(fake, client)
    sid = _initialize(line)
    link.sessions_path().write_text(damage)
    line = _switch_companies(fake, client)
    assert _call(line, sid)["status"] == 404
    # and a new session is opened and kept as before
    sid = _initialize(line)
    line = _switch_companies(fake, client)
    assert _call(line, sid)["status"] == 200
