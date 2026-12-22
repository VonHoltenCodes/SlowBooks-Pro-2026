"""A test that uses most of its time limit leaves every thread's stack in
its worker's file (#1715), so a worker stopped at the limit on Windows,
which logs nothing itself, can be explained."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import stall_stacks

ROOT = Path(__file__).resolve().parents[1]


def _item(marker=None, option=None):
    return SimpleNamespace(
        get_closest_marker=lambda name: marker if name == "timeout" else None,
        config=SimpleNamespace(getoption=lambda name, default=None: option),
    )


def _marker(*args, **kwargs):
    return SimpleNamespace(args=args, kwargs=kwargs)


@pytest.mark.parametrize(
    "item, limit",
    [
        (_item(option=120), 120),
        (_item(marker=_marker(300), option=120), 300),  # its own limit wins
        (_item(marker=_marker(timeout=40)), 40),
        (_item(option="60"), 60),
    ],
)
def test_the_stacks_are_written_a_share_of_the_way_into_the_limit(item, limit):
    assert stall_stacks.stall_after(item) == limit * stall_stacks.SHARE_OF_LIMIT
    assert 0.5 < stall_stacks.SHARE_OF_LIMIT < 1


@pytest.mark.parametrize("item", [_item(), _item(option=0), _item(option="none")])
def test_a_test_with_no_limit_is_left_alone(item):
    assert stall_stacks.stall_after(item) is None


def _run(tmp_path, body, stalls=True):
    (tmp_path / "conftest.py").write_text(
        "from tests.stall_stacks import pytest_runtest_protocol  # noqa: F401\n"
    )
    (tmp_path / "test_slow.py").write_text(body)
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    env.pop("SLOWBOOKS_STALL_STACKS", None)
    env.pop("PYTEST_XDIST_WORKER", None)  # the run inside has no workers
    if stalls:
        env["SLOWBOOKS_STALL_STACKS"] = str(tmp_path / "stalls")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "test_slow.py", "-q", "-p", "no:cacheprovider"]
        + ["-p", "no:timeout", "-W", "ignore::pytest.PytestUnknownMarkWarning"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return tmp_path / "stalls" / "stall-main.txt"


SLOW = """import time
import pytest


@pytest.mark.timeout(1)
def test_waits_on_something():
    time.sleep(1.6)
"""

QUICK = """import pytest


@pytest.mark.timeout(60)
def test_first():
    pass


@pytest.mark.timeout(60)
def test_second():
    pass
"""


def test_a_test_near_its_limit_leaves_its_name_and_every_stack(tmp_path):
    written = _run(tmp_path, SLOW).read_text()
    lines = written.splitlines()
    assert lines[0] == "test_slow.py::test_waits_on_something"
    assert "most recent call first" in written
    assert "in test_waits_on_something" in written


def test_a_quick_test_leaves_only_the_name_of_the_last_one(tmp_path):
    assert _run(tmp_path, QUICK).read_text() == "test_slow.py::test_second\n"


def test_nothing_is_written_unless_the_folder_is_named(tmp_path):
    _run(tmp_path, SLOW, stalls=False)
    assert not (tmp_path / "stalls").exists()
