"""Automatic updates (#1991): a version is marked "failed, never again" only
when its install failed.

Not when the clock was set back while the install was under way, not when
the time the install took to reach its start is counted against it, and
not when a person has meanwhile installed a newer version by hand.
"""

from datetime import timedelta

import pytest

from app.services import auto_update, auto_update_desktop, auto_update_server
from tests.test_auto_update_desktop_1991 import _Desk
from tests.test_auto_update_server_1991 import NEW, RUNNING, _pending, _World


@pytest.fixture
def world(tmp_path):
    w = _World(tmp_path)
    w.on()
    return w


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    return d


def _resolve(world, running):
    return auto_update_server.resolve(
        world.install, world.utc(), running=running, audit=world.audit
    )


# ---------------------------------------------------------------------------
# The clock set back
# ---------------------------------------------------------------------------


def test_a_clock_set_back_is_not_six_hours_gone(world):
    _pending(world, None, done=False, started_minutes_ago=10)
    world.later(hours=-3)
    assert _resolve(world, RUNNING) == "waiting"
    state = world.state()
    assert not auto_update.has_failed(state, NEW)
    assert state["pending"]["to_version"] == NEW
    # the six hours count again from the clock as it now is: never for ever
    assert state["pending"]["started_at"] == auto_update._iso(world.utc())
    world.later(hours=5, minutes=59)
    assert _resolve(world, RUNNING) == "waiting"
    world.later(minutes=2)
    assert _resolve(world, RUNNING) == "failed"


def test_a_script_that_reports_after_the_clock_went_back_is_read_as_it_reports(world):
    _pending(world, {"result": "installed", "detail": "ok", "to_version": NEW})
    world.later(hours=-3)
    assert _resolve(world, NEW) == "installed"


def test_on_a_desktop_a_clock_set_back_still_waits_for_the_installer(desk):
    desk.stage()
    assert desk.closed() == "installing"
    earlier = desk.now - timedelta(hours=2)
    out = auto_update_desktop.resolve(
        desk.install, earlier, running="2.34.5", audit=desk.audit
    )
    assert out == "waiting"
    state = desk.state()
    assert not auto_update.has_failed(state, "99.0.0")
    assert state["pending"]["started_at"] == auto_update._iso(earlier)
    # and from then the usual few minutes, then it is said to have failed
    out = auto_update_desktop.resolve(
        desk.install, earlier + timedelta(minutes=6), running="2.34.5", audit=desk.audit
    )
    assert out == "failed"


# ---------------------------------------------------------------------------
# When the install is taken to have started
# ---------------------------------------------------------------------------


def test_the_desktop_install_is_timed_from_when_the_installer_starts(tmp_path):
    desk = _Desk(tmp_path, mode="at-close-ask")
    desk.on()
    desk.stage()
    begun = desk.now

    def ask(text):
        # the person takes a while to answer, and the copies take a while
        desk.now += timedelta(minutes=12)
        return True

    desk.ask = ask
    assert desk.closed() == "installing"
    pending = desk.state()["pending"]
    assert pending["started_at"] == auto_update._iso(begun + timedelta(minutes=12))
    # a minute after the installer started is still "wait and see"
    out = auto_update_desktop.resolve(
        desk.install, desk.now + timedelta(minutes=1), running="2.34.5"
    )
    assert out == "waiting"


def test_the_servers_install_is_timed_from_the_hand_over(world):
    world.seen(4)
    begun = world.utc()

    def slow_backups(version):
        world.later(minutes=25)
        return [{"company": "", "made": "books.db"}]

    world.night.backups = slow_backups
    assert world.tick() == "handed-over"
    started = world.state()["pending"]["started_at"]
    assert started == auto_update._iso(begun + timedelta(minutes=25))


# ---------------------------------------------------------------------------
# A newer version installed by hand meanwhile
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("running", ["99.0.1", "100.0.0", "99.1.0-rc.1"])
def test_a_newer_version_installed_by_hand_is_not_a_failed_update(world, running):
    _pending(world, None, done=False, started_minutes_ago=6 * 60 + 1)
    assert _resolve(world, running) == "overtaken"
    state = world.state()
    assert state["pending"] == {}
    assert not auto_update.has_failed(state, NEW)
    assert auto_update.notice(state) is None
    assert state["staged"] == {}
    assert state["attempts"][-1]["result"] == "overtaken"
    assert ("install", "overtaken") in world.audited
    # nothing is said of it under Settings as a failure
    assert state["last_result"] == {}


def test_a_report_of_failure_is_overtaken_too(world):
    _pending(world, {"result": "failed", "detail": "It did not start."})
    assert _resolve(world, "99.0.1") == "overtaken"
    assert not auto_update.has_failed(world.state(), NEW)


def test_the_version_it_started_from_still_running_is_a_failure(world):
    _pending(world, None, done=False, started_minutes_ago=6 * 60 + 1)
    assert _resolve(world, RUNNING) == "failed"
    assert auto_update.has_failed(world.state(), NEW)


def test_an_older_version_running_is_a_failure(world):
    _pending(world, {"result": "failed", "detail": "It did not start."})
    assert _resolve(world, "2.0.0") == "failed"


def test_on_a_desktop_a_newer_version_installed_by_hand_is_not_a_failure(desk):
    desk.stage()
    desk.process.code = 1  # the installer ended without installing
    assert desk.closed() == "not-installed"
    out = auto_update_desktop.resolve(
        desk.install, desk.now + timedelta(days=1), running="99.0.1", audit=desk.audit
    )
    assert out == "overtaken"
    state = desk.state()
    assert not auto_update.has_failed(state, "99.0.0")
    assert auto_update.notice(state) is None and state["pending"] == {}
