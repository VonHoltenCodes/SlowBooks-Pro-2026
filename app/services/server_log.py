"""What the desktop app's server leaves out of launcher.log, or says plainly
(#1712): events that are ordinary for a window on the same computer but that
asyncio, Starlette and uvicorn log as errors.

Used by the server child only (desktop_launcher._serve). Each rule matches
one event; everything else is logged as it was.
"""

import asyncio
import errno
import logging

import anyio

logger = logging.getLogger(__name__)

# asyncio's Proactor loop (Windows) shuts a dropped connection's socket down
# once more in this callback, and Windows answers that it is already gone.
_CONNECTION_LOST = "_call_connection_lost"
# Starlette's BaseHTTPMiddleware, when the app under it ended without a
# response: what a request cut off by its client looks like, and a bug too.
_NO_RESPONSE = "No response returned."
_PORT_IN_USE = {errno.EADDRINUSE, 10048}  # 10048: Windows' WSAEADDRINUSE


def is_dropped_connection(context: dict) -> bool:
    """Whether an event loop error is only a connection the client dropped.
    A connection error from anywhere else (accepting connections, a task of
    the app's own) is not."""
    return isinstance(
        context.get("exception"), ConnectionError
    ) and _CONNECTION_LOST in str(context.get("message") or "")


def loop_exception_handler(loop, context: dict) -> None:
    if is_dropped_connection(context):
        logger.debug("a client dropped its connection: %r", context["exception"])
        return
    loop.default_exception_handler(context)


async def _client_is_gone(receive) -> bool:
    """Whether the server already knows the client disconnected. Never
    waits: the scope is cancelled before the question is asked."""
    message: dict = {}
    with anyio.CancelScope() as scope:
        scope.cancel()
        message = await receive()
    return message.get("type") == "http.disconnect"


class QuietDisconnects:
    """The app as uvicorn serves it, with a client that went away ending its
    request quietly. "No response returned." with the client still there is
    a bug, and is raised for uvicorn to log.

    Around the whole app, not one of its middlewares: the app also calls
    itself for a print sheet (routes/print_tokens.py), with no client."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            # the first thing uvicorn runs on its event loop
            asyncio.get_running_loop().set_exception_handler(loop_exception_handler)
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        gone = None  # not asked yet

        async def noting_send(message):
            # Starlette sends its own 500 before it raises, and once that is
            # sent uvicorn answers "disconnected" for every client: ask first.
            nonlocal gone
            if message["type"] == "http.response.start" and message["status"] == 500:
                gone = await _client_is_gone(receive)
            await send(message)

        try:
            await self.app(scope, receive, noting_send)
        except RuntimeError as exc:
            if str(exc) != _NO_RESPONSE:
                raise
            if gone is None:
                gone = await _client_is_gone(receive)
            if not gone:
                raise


class _PortInUse(logging.Filter):
    def __init__(self, port: int, slowbooks_answers):
        super().__init__()
        self.port = port
        self.slowbooks_answers = slowbooks_answers

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.msg
        if (
            isinstance(exc, OSError)
            and exc.errno in _PORT_IN_USE
            and self.slowbooks_answers(self.port)
        ):
            record.levelno, record.levelname = logging.INFO, "INFO"
            record.msg = (
                "SlowBooks Pro is already running on port %d, so this second "
                "copy's server stops."
            )
            record.args = (self.port,)
        return True


def explain_a_port_in_use(port: int, slowbooks_answers) -> None:
    """uvicorn logs a port it cannot take as an ERROR. When the one holding
    it is SlowBooks Pro (``slowbooks_answers(port)``), a second copy was
    started, and the log says that; a port another program holds stays an
    ERROR."""
    logging.getLogger("uvicorn.error").addFilter(_PortInUse(port, slowbooks_answers))
