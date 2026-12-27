"""launcher.log without errors for ordinary events (#1712): a dropped
connection, a request its client cut off, and a port the first copy of
SlowBooks Pro holds. What is wrong is still logged."""

import asyncio
import contextlib
import errno
import logging
import socket
import threading
import time

import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import PlainTextResponse, StreamingResponse
from starlette.routing import Route

import desktop_launcher as dl
from app.services import server_log

PROACTOR = (
    "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)"
)


# --- the event loop ---------------------------------------------------------


def _loop_logs(caplog, context):
    loop = asyncio.new_event_loop()
    try:
        loop.set_exception_handler(server_log.loop_exception_handler)
        with caplog.at_level(logging.INFO):
            loop.call_exception_handler(context)
    finally:
        loop.close()
    return [r for r in caplog.records if r.levelno >= logging.INFO]


def test_a_dropped_connection_is_not_logged(caplog):
    reset = ConnectionResetError(10054, "forcibly closed by the remote host")
    assert _loop_logs(caplog, {"message": PROACTOR, "exception": reset}) == []


@pytest.mark.parametrize(
    "context",
    [
        # the server can no longer take connections
        {
            "message": "Accept failed on a socket",
            "exception": ConnectionResetError(10054, "reset"),
        },
        {
            "message": "Task exception was never retrieved",
            "exception": ConnectionResetError(10054, "reset"),
        },
        {"message": PROACTOR, "exception": ValueError("a bug")},
        {"message": "something else"},
    ],
    ids=["accept", "task", "other-error", "no-exception"],
)
def test_every_other_loop_error_is_logged(caplog, context):
    (record,) = _loop_logs(caplog, context)
    assert record.levelno == logging.ERROR
    assert context["message"] in record.getMessage()


# --- a request cut off by its client, under a real uvicorn ------------------


class _NoAnswer:
    """A bug: an app that ends without a response."""

    async def __call__(self, scope, receive, send):
        return


async def _slow_stream(_request):
    async def body():
        await asyncio.sleep(30)
        yield b"late"

    return StreamingResponse(body())


async def _loop_handler(_request):
    handler = asyncio.get_running_loop().get_exception_handler()
    return PlainTextResponse(getattr(handler, "__name__", "none"))


async def _gate(request, call_next):
    return await call_next(request)


@contextlib.contextmanager
def _served(wrap):
    """The app behind gzip and two BaseHTTPMiddlewares, as in app.main."""
    app = Starlette(
        routes=[
            Route("/slow", _slow_stream),
            Route("/bug", _NoAnswer()),
            Route("/handler", _loop_handler),
        ],
        middleware=[Middleware(BaseHTTPMiddleware, dispatch=_gate)] * 2
        + [Middleware(GZipMiddleware)],
    )
    server = uvicorn.Server(
        uvicorn.Config(wrap(app), host="127.0.0.1", port=0, log_config=None)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.01)
    try:
        yield server, server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(10)


def _connect(port, path):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode())
    return s


def _errors(caplog):
    return [r for r in caplog.records if r.levelno >= logging.ERROR]


def _cut_off(server, port):
    s = _connect(port, "/slow")
    while not server.server_state.tasks:
        time.sleep(0.01)
    s.close()
    while server.server_state.tasks:
        time.sleep(0.01)


def test_a_request_cut_off_by_its_client_ends_quietly(caplog):
    with _served(server_log.QuietDisconnects) as (server, port):
        _cut_off(server, port)
    assert _errors(caplog) == []


def test_without_the_wrapper_it_is_the_reported_traceback(caplog):
    with _served(lambda app: app) as (server, port):
        _cut_off(server, port)
    (record,) = _errors(caplog)
    assert str(record.exc_info[1]) == "No response returned."


def test_no_response_to_a_waiting_client_is_still_logged(caplog):
    with _served(server_log.QuietDisconnects) as (_server, port):
        with _connect(port, "/bug") as s:
            assert b" 500 " in s.recv(200)
    (record,) = _errors(caplog)
    assert str(record.exc_info[1]) == "No response returned."


def test_the_server_sets_the_loop_handler_as_it_starts():
    with _served(server_log.QuietDisconnects) as (_server, port):
        with _connect(port, "/handler") as s:
            answer = b""
            while part := s.recv(1000):
                answer += part
    assert answer.endswith(b"loop_exception_handler")


# --- the port ---------------------------------------------------------------


@pytest.fixture
def uvicorn_log():
    """uvicorn's own logger, put back as it was."""
    log = logging.getLogger("uvicorn.error")
    before = list(log.filters)
    yield log
    log.filters[:] = before


@pytest.mark.parametrize("slowbooks", [True, False])
def test_a_second_copy_is_said_plainly_and_a_strange_program_is_an_error(
    caplog, uvicorn_log, slowbooks
):
    with socket.socket() as first:
        first.bind(("127.0.0.1", 0))
        first.listen()
        port = first.getsockname()[1]
        asked = []
        server_log.explain_a_port_in_use(port, lambda p: asked.append(p) or slowbooks)
        config = uvicorn.Config(
            Starlette(), host="127.0.0.1", port=port, log_config=None
        )
        with caplog.at_level(logging.INFO), pytest.raises(SystemExit):
            uvicorn.Server(config).run()
    assert asked == [port]
    said = [r for r in caplog.records if str(port) in r.getMessage()]
    assert len(said) == 1
    if slowbooks:
        assert said[0].levelname == "INFO" and not _errors(caplog)
        assert "already running" in said[0].getMessage()
    else:
        assert said[0].levelname == "ERROR"


def test_windows_number_for_a_port_in_use_counts_and_others_do_not(uvicorn_log):
    server_log.explain_a_port_in_use(3001, lambda _port: True)
    for number, level in ((10048, "INFO"), (errno.EACCES, "ERROR")):
        record = uvicorn_log.makeRecord(
            "uvicorn.error", logging.ERROR, "", 0, OSError(number, "x"), (), None
        )
        assert uvicorn_log.filter(record)
        assert record.levelname == level


def test_the_server_child_uses_them(monkeypatch, uvicorn_log):
    served = []
    monkeypatch.setattr(dl, "_watch_parent", lambda _pid: None)
    monkeypatch.setattr(uvicorn, "run", lambda app, **_kw: served.append(app))
    before = len(uvicorn_log.filters)
    assert dl._serve() == 0
    assert isinstance(served[0], server_log.QuietDisconnects)
    assert len(uvicorn_log.filters) == before + 1
