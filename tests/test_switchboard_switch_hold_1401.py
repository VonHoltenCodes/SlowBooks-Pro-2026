"""Switch company while an AI assistant's call is in flight (#1401).

On the desktop, Switch company stops the window's server and starts one for
the next company. A call that changes the books, cut off before its answer
got back, was sent again by the relay down the next server's line and run
there a second time. Now the launcher asks the server first
(POST /api/auth/window-closing, with its window secret): new calls are held
(neither started nor answered), the switch waits for the calls running to
answer (switchboard_link.HOLD_MAX at most), and the line is closed once none
is running. The relay sends a held call again down the next line, where it
runs once.

Against the fake relay of test_switchboard_connect_1087, as the company
switch tests of #1400 are. Every wait here ends on an event the test sets;
the one timed wait is the bound itself, cut short by a lowered HOLD_MAX
while a call is held open by the test. Every credential and token is made
at run time.
"""

import json
import secrets
import threading

import pytest
from fastapi.testclient import TestClient

import desktop_launcher as dl
from app.main import app
from app.services import desktop_window
from app.services import switchboard_link as link
from tests.switchboard_clock import BACKSTOP
from tests.test_switchboard_company_switch import (
    _initialize,
    _switch_companies,
)
from tests.test_switchboard_connect_1087 import (
    _connected,
    _in_process_transport,
    _wait,
)
from tests.test_switchboard_connect_1087 import relay  # noqa: F401  (fixture)

HANDSHAKE = "2025-11-25"
CLOSING = "/api/auth/window-closing"


@pytest.fixture(autouse=True)
def _nothing_held():
    link._release_held()
    yield
    link._release_held()


class _Gate:
    """Holds a create of the customer named ``held`` inside the books until
    ``go`` is set; counts every customer create that reached the books."""

    def __init__(self, held: str):
        self.held = held
        self.entered = threading.Event()
        self.go = threading.Event()
        self.reached: list = []

    def transport(self, entry):
        send = _in_process_transport(entry)

        def gated(method, path, params, body, headers):
            if method.upper() == "POST" and path == "/api/customers":
                name = (body or {}).get("name")
                self.reached.append(name)
                if name == self.held:
                    self.entered.set()
                    assert self.go.wait(BACKSTOP), "the test never let it go"
            return send(method, path, params, body, headers)

        return gated


@pytest.fixture
def gate(relay, monkeypatch):  # noqa: F811  (the fake relay)
    made = _Gate("Held " + secrets.token_hex(4))
    monkeypatch.setattr(link, "_books_transport", made.transport)
    yield made
    made.go.set()


def _send_create(line, sid, name, rid=None) -> str:
    """A create_customer call down the line, not waited for; its id."""
    rid = rid or "r" + secrets.token_hex(4)
    line.send(
        {
            "t": "mcp",
            "id": rid,
            "era": HANDSHAKE,
            "headers": {
                "content-type": "application/json",
                "mcp-session-id": sid,
                "mcp-protocol-version": HANDSHAKE,
            },
            "body": {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "create_customer",
                    "arguments": {"data": {"name": name}, "asked_user": True},
                },
            },
        }
    )
    return rid


def _settled():
    """Until no call is running: the line sends a call's answer before it
    stops counting the call, so the test can see the answer first."""
    with link._hold:
        assert link._hold.wait_for(lambda: link._held["running"] == 0, BACKSTOP)


def _initialized(line) -> str:
    sid = _initialize(line)
    _settled()
    return sid


def _result(line, rid):
    while True:
        frame = line.expect("mcp.result", timeout=30)
        if frame.get("id") == rid:
            return frame


def _answered_ok(frame):
    assert frame["status"] == 200, frame
    body = frame["body"]
    assert "error" not in body, body
    assert body["result"].get("isError") is not True, body


def _customers(client, name) -> int:
    rows = client.get("/api/customers").json()
    rows = rows.get("items", rows) if isinstance(rows, dict) else rows
    return sum(1 for c in rows if c.get("name") == name)


def _frames_left(line) -> list:
    out = []
    while not line.frames.empty():
        out.append(line.frames.get_nowait())
    return out


# -- the line ------------------------------------------------------------------


def test_the_switch_waits_for_a_call_in_flight_and_it_answers_once(
    relay, gate, client  # noqa: F811
):
    _, line = _connected(relay, client)
    sid = _initialized(line)
    rid = _send_create(line, sid, gate.held)
    assert gate.entered.wait(BACKSTOP)
    assert link.calls_in_flight() == 1
    # asked without a wait: it says one is running, and the line stays open
    assert link.hold_for_switch(0) == 1
    assert not line.closed.is_set()

    seen = {}

    def hold():
        seen["left"] = link.hold_for_switch(link.HOLD_MAX)
        # the call had answered by then: the customer is in the books
        seen["made"] = _customers(client, gate.held)

    waiting = threading.Thread(target=hold)
    waiting.start()
    gate.go.set()
    waiting.join(BACKSTOP)
    assert not waiting.is_alive()
    assert seen == {"left": 0, "made": 1}
    _answered_ok(_result(line, rid))
    # nothing left running: the line is closed for the switch
    assert line.closed.wait(BACKSTOP)
    assert _customers(client, gate.held) == 1


def test_the_wait_has_an_upper_bound(relay, gate, client, monkeypatch):  # noqa: F811
    _, line = _connected(relay, client)
    sid = _initialized(line)
    rid = _send_create(line, sid, gate.held)
    assert gate.entered.wait(BACKSTOP)
    monkeypatch.setattr(link, "HOLD_MAX", 0.2)
    # a call that does not finish cannot hold the switch past HOLD_MAX,
    # whatever wait is asked for
    assert link.hold_for_switch(3600) == 1
    # the line is left open: the call may still answer before the server
    # stops (on Windows it is stopped at once, and cut off as before)
    assert not line.closed.is_set()
    gate.go.set()
    _answered_ok(_result(line, rid))
    assert _customers(client, gate.held) == 1


def test_a_call_during_the_switch_is_held_then_served_once_by_the_next_server(
    relay, gate, client  # noqa: F811
):
    _, line = _connected(relay, client)
    sid = _initialized(line)
    first = _send_create(line, sid, gate.held)
    assert gate.entered.wait(BACKSTOP)
    seen = {}
    waiting = threading.Thread(
        target=lambda: seen.update(left=link.hold_for_switch(link.HOLD_MAX))
    )
    waiting.start()
    assert _wait(lambda: link._held["on"], BACKSTOP)

    # a call that comes while the company closes is not started
    later = "Later " + secrets.token_hex(4)
    held_id = _send_create(line, sid, later)
    assert _wait(lambda: link.calls_held() == 1, BACKSTOP)
    assert later not in gate.reached
    assert link.calls_in_flight() == 1

    gate.go.set()
    waiting.join(BACKSTOP)
    assert seen == {"left": 0}
    _answered_ok(_result(line, first))
    assert line.closed.wait(BACKSTOP)
    # and is not answered on the old line, refused or otherwise
    left = _frames_left(line)
    assert not [f for f in left if f.get("id") == held_id], left
    assert _customers(client, later) == 0

    # the next company's server: the relay sends the held call again down
    # its line, as it does any call it had no answer to
    line = _switch_companies(relay, client)
    assert not link._held["on"]
    _send_create(line, sid, later, rid=held_id)
    _answered_ok(_result(line, held_id))
    assert gate.reached.count(later) == 1
    assert _customers(client, later) == 1
    assert _customers(client, gate.held) == 1


def test_with_nothing_running_the_hold_closes_the_line_at_once(
    relay, client  # noqa: F811
):
    _, line = _connected(relay, client)
    _initialized(line)
    assert link.hold_for_switch(0) == 0
    assert line.closed.wait(BACKSTOP)


def test_a_hold_with_no_connection_is_nothing():
    assert link.hold_for_switch(0) == 0
    assert link.calls_in_flight() == 0


# -- the window's request -------------------------------------------------------

SECRET = secrets.token_urlsafe(32)


@pytest.fixture
def window(monkeypatch, client):
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    monkeypatch.setenv(desktop_window.SECRET_ENV, SECRET)
    asked = []
    monkeypatch.setattr(
        link, "hold_for_switch", lambda wait=0.0: asked.append(wait) or 0
    )
    return asked


def _at(host="127.0.0.1"):
    return TestClient(app, client=(host, 40000))


def test_the_window_asks_with_its_secret(window):
    r = _at().post(
        CLOSING, json={"wait": 5}, headers={desktop_window.SECRET_HEADER: SECRET}
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"in_flight": 0}
    assert window == [5.0]


@pytest.mark.parametrize(
    "how",
    ["no secret", "another secret", "from the network", "with a token", "server"],
)
def test_nobody_else_can_hold_the_assistant(window, monkeypatch, how):
    headers = {desktop_window.SECRET_HEADER: SECRET}
    host = "127.0.0.1"
    if how == "no secret":
        headers = {}
    elif how == "another secret":
        headers = {desktop_window.SECRET_HEADER: secrets.token_urlsafe(32)}
    elif how == "from the network":
        host = "192.168.1.20"
    elif how == "with a token":
        headers["Authorization"] = "Bearer sbp_" + secrets.token_urlsafe(24)
    else:
        monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
    r = _at(host).post(CLOSING, json={"wait": 0}, headers=headers)
    assert r.status_code == 403, r.text
    assert window == []


# -- the launcher ----------------------------------------------------------------


class _Proc:
    def __init__(self):
        self.terminated = threading.Event()

    def poll(self):
        return 0 if self.terminated.is_set() else None

    def terminate(self):
        self.terminated.set()

    def wait(self, timeout=None):
        self.terminated.wait(timeout)
        return 0


class _Asked:
    """The launcher's two asks: the first (no wait) answers ``first``; the
    second waits for ``go`` and answers ``then``."""

    def __init__(self, first, then):
        self.first, self.then = first, then
        self.go = threading.Event()
        self.waits = []

    def __call__(self, api, proc, wait):
        self.waits.append(wait)
        if len(self.waits) == 1:
            return self.first
        assert self.go.wait(BACKSTOP), "the test never let it go"
        return self.then


def _picker(monkeypatch, asked):
    monkeypatch.setattr(
        dl.PickerApi, "_hold_assistant", lambda api, proc, wait: asked(api, proc, wait)
    )
    monkeypatch.setattr(dl.time, "sleep", lambda s: None)
    api = dl.PickerApi(3001)
    api._server = proc = _Proc()
    return api, proc


def test_switch_company_waits_for_the_call_and_the_list_says_so(monkeypatch):
    asked = _Asked(1, 0)
    api, proc = _picker(monkeypatch, asked)
    assert api.show_picker() == {"success": True}
    # the server is not stopped while the call runs, and the list says why
    assert not proc.terminated.is_set()
    assert api.closing() == {"closing": True, "text": dl.SWITCH_WAITING}
    asked.go.set()
    assert proc.terminated.wait(BACKSTOP)
    assert _wait(lambda: not api.closing()["closing"], BACKSTOP)
    assert api.closing() == {"closing": False, "text": ""}
    assert asked.waits == [0, dl.SWITCH_HOLD_SECONDS]


def test_a_call_past_the_bound_is_cut_off_and_the_list_says_so(monkeypatch):
    asked = _Asked(1, 1)
    api, proc = _picker(monkeypatch, asked)
    api.show_picker()
    asked.go.set()
    assert proc.terminated.wait(BACKSTOP)
    assert _wait(lambda: not api.closing()["closing"], BACKSTOP)
    assert api.closing() == {"closing": False, "text": dl.SWITCH_CUT_OFF}
    assert "30 seconds" in dl.SWITCH_CUT_OFF


def test_with_no_call_running_the_switch_is_as_before(monkeypatch):
    asked = _Asked(0, 0)
    api, proc = _picker(monkeypatch, asked)
    api.show_picker()
    assert proc.terminated.is_set()  # stopped before show_picker returned
    assert api.closing() == {"closing": False, "text": ""}
    assert asked.waits == [0]


def test_the_next_company_opens_after_the_last_one_has_closed(monkeypatch):
    asked = _Asked(1, 0)
    api, proc = _picker(monkeypatch, asked)
    api.show_picker()
    opened = {}

    def launch(filename, port, **kw):
        opened["closed_first"] = proc.terminated.is_set()
        return _Proc()

    monkeypatch.setattr(dl, "launch_company", launch)
    opening = threading.Thread(target=lambda: opened.update(r=api.open_company("b.db")))
    opening.start()
    asked.go.set()
    opening.join(BACKSTOP)
    assert opened["r"]["success"] is True
    assert opened["closed_first"] is True


def test_the_launcher_asks_only_when_a_connection_is_kept(monkeypatch, tmp_path):
    kept = tmp_path / link.LINK_FILE
    monkeypatch.setattr(link, "link_path", lambda: kept)
    sent = []

    class _Opener:
        def open(self, request, timeout=None):
            sent.append((request, timeout))

            class _Resp:
                def read(self):
                    return json.dumps({"in_flight": 2}).encode()

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

            return _Resp()

    monkeypatch.setattr(dl.urllib.request, "build_opener", lambda *a: _Opener())
    api = dl.PickerApi(3999)
    # no connection: nothing is asked
    assert api._hold_assistant(_Proc(), 0) == 0
    assert sent == []
    kept.write_text("{}")
    assert api._hold_assistant(_Proc(), dl.SWITCH_HOLD_SECONDS) == 2
    ((request, timeout),) = sent
    assert request.full_url == "http://127.0.0.1:3999" + CLOSING
    assert request.get_header(desktop_window.SECRET_HEADER.capitalize()) == (
        api._window_secret
    )
    assert json.loads(request.data) == {"wait": dl.SWITCH_HOLD_SECONDS}
    assert timeout > dl.SWITCH_HOLD_SECONDS
    # a server already gone is not asked
    gone = _Proc()
    gone.terminate()
    assert api._hold_assistant(gone, 0) == 0
    assert len(sent) == 1


def test_the_list_waits_with_the_switch_and_a_closing_window_stops_it():
    page = dl.PICKER_HTML
    assert "window.pywebview.api.closing()" in page
    assert "window.addEventListener('pywebviewready', waitForClose);" in page
    src = (dl.ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    assert "api._stop_for_close()" in src
    for text in (dl.SWITCH_WAITING, dl.SWITCH_CUT_OFF):
        assert "MCP" not in text and "AI assistant" in text


# -- who stops the server: the switch or the window's close, once -----------------


def _counted_stops(monkeypatch, hold_first=False):
    """stop_server, recording each server it is asked to stop (None
    included); with ``hold_first`` the first real stop waits for
    ``go``."""
    stops = []
    entered, go = threading.Event(), threading.Event()

    def stop(proc):
        stops.append(proc)
        if proc is None:
            return
        if hold_first and len([p for p in stops if p is not None]) == 1:
            entered.set()
            assert go.wait(BACKSTOP), "the test never let it go"
        proc.terminate()

    monkeypatch.setattr(dl, "stop_server", stop)
    return stops, entered, go


def test_closing_the_window_during_the_wait_stops_the_server_once(monkeypatch):
    stops, _, _ = _counted_stops(monkeypatch)
    asked = _Asked(1, 0)
    api, proc = _picker(monkeypatch, asked)
    api.show_picker()
    closer = api._closing_thread
    assert closer is not None and not proc.terminated.is_set()
    # the window closes while the switch still waits on the call: the
    # close stops the server, and the switch, when its wait ends, does not
    api._stop_for_close()
    assert stops == [proc]
    asked.go.set()
    closer.join(BACKSTOP)
    assert not closer.is_alive()
    assert stops == [proc]
    assert api.closing()["closing"] is False


def test_closing_the_window_while_the_switch_stops_it_waits_for_that_stop(
    monkeypatch,
):
    stops, entered, go = _counted_stops(monkeypatch, hold_first=True)
    asked = _Asked(1, 0)
    api, proc = _picker(monkeypatch, asked)
    api.show_picker()
    asked.go.set()
    assert entered.wait(BACKSTOP)  # the switch is stopping it now
    seen = {}

    def close():
        api._stop_for_close()
        # it returned only once the switch's stop had ended
        seen["stopped"] = proc.terminated.is_set()

    closing = threading.Thread(target=close)
    closing.start()
    go.set()
    closing.join(BACKSTOP)
    assert seen == {"stopped": True}
    # the close waited for the switch's stop rather than stopping it again
    assert [p for p in stops if p is not None] == [proc]


def test_a_window_closed_after_the_switch_stopped_nothing_twice(monkeypatch):
    stops, _, _ = _counted_stops(monkeypatch)
    asked = _Asked(0, 0)
    api, proc = _picker(monkeypatch, asked)
    api.show_picker()
    api._stop_for_close()
    assert [p for p in stops if p is not None] == [proc]
    assert len(stops) == 2  # the close's own stop had nothing left: None
