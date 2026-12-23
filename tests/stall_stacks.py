"""Where a test was shortly before its time limit (#1715).

On Windows, pytest-timeout ends the whole worker when a test reaches its
limit, and the worker's own error output never reaches the log: the run says
only "node down: Not properly terminated". With SLOWBOOKS_STALL_STACKS set
to a folder, each worker keeps one small file there: the test it is running
and, once that test has used most of its limit, every thread's stack. A
worker that is then stopped leaves the file behind, and the CI step prints
it. Nothing is written, and nothing is armed, when the variable is not set.
"""

import faulthandler
import os

import pytest

# how far into its limit a test is when its stacks are written
SHARE_OF_LIMIT = 0.85

_file = None


def stall_after(item) -> float | None:
    """Seconds into this test at which its stacks are written: a share of
    its own limit (a timeout marker, else the run's --timeout), or None
    when it has no limit."""
    limit = None
    marker = item.get_closest_marker("timeout")
    if marker is not None:
        limit = marker.args[0] if marker.args else marker.kwargs.get("timeout")
    if limit is None:
        limit = item.config.getoption("timeout", None)
    try:
        limit = float(limit)
    except (TypeError, ValueError):
        return None
    return limit * SHARE_OF_LIMIT if limit > 0 else None


def _worker_file(folder: str):
    global _file
    if _file is None:
        os.makedirs(folder, exist_ok=True)
        worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
        _file = open(os.path.join(folder, f"stall-{worker}.txt"), "w")
    return _file


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    folder = os.environ.get("SLOWBOOKS_STALL_STACKS")
    after = stall_after(item) if folder else None
    if after is None:
        yield
        return
    out = _worker_file(folder)
    # one test at a time: the file holds the one that was running
    out.seek(0)
    out.truncate()
    out.write(f"{item.nodeid}\n")
    out.flush()
    faulthandler.dump_traceback_later(after, file=out)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()
