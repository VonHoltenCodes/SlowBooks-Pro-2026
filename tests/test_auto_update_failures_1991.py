"""Automatic updates (#1991): a step that goes wrong in a way nobody planned
for is still a failed try.

A staged installer that is gone is downloaded again. Anything else that
stops the check, the backups or the start of the install (a file another
program has open, a system tool that never answers, an error of any kind)
is counted like a failed download: three days or nights, then an
administrator is told. Nothing stalls with no notice.
"""

import subprocess
from datetime import timedelta

import pytest

from app.services import auto_update
from tests.test_auto_update_desktop_1991 import NEW, _Desk
from tests.test_auto_update_server_1991 import _World


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    return d


@pytest.fixture
def world(tmp_path):
    w = _World(tmp_path)
    w.on()
    return w


def _slow_tool():
    return subprocess.TimeoutExpired(["/usr/bin/codesign"], 300)


# ---------------------------------------------------------------------------
# The desktop app
# ---------------------------------------------------------------------------


def test_a_staged_installer_that_is_gone_is_downloaded_again(desk):
    staged = desk.stage()
    staged.unlink()
    assert desk.closed() == "staged-gone"
    # nothing was held, checked or run, and it is not a failed try
    assert desk.log == []
    state = desk.state()
    assert state["staged"] == {}
    assert state["download"] == {} and state["notice"] == {}
    assert state["attempts"][-1]["result"] == "gone"
    # the background check stages it again
    assert desk.stager().tick() == "staged"
    assert staged.exists()
    assert desk.closed() == "installing"


def _three_days(desk, word):
    for day in range(auto_update.DOWNLOAD_NIGHTS):
        assert desk.closed() == word
        assert "run" not in desk.log
        assert (auto_update.notice(desk.state()) is not None) is (day == 2)
        desk.now += timedelta(hours=24)
        # the app was open meanwhile: its own check saw the version named
        state = desk.state()
        auto_update.confirm_staged(state, desk.now)
        auto_update.save_state(desk.places.state, state)
    notice = auto_update.notice(desk.state())
    assert notice["kind"] == "download" and NEW in notice["text"]
    assert desk.closed() == "gave-up"


def test_a_staged_installer_another_program_has_open_is_a_failed_try(desk):
    staged = desk.stage()

    def locked(path):
        raise PermissionError(32, "in use by another process")

    desk.hold = locked
    _three_days(desk, "verify-failed")
    # the file is not thrown away for being busy
    assert staged.exists()
    assert desk.state()["attempts"][-1]["step"] == "verify"


def test_a_check_that_never_answers_is_a_failed_try(desk):
    desk.stage()
    desk.steps.fail_check = _slow_tool()
    _three_days(desk, "verify-failed")
    assert desk.log.count("let-go") == desk.log.count("hold")


def test_backups_that_raise_are_a_failed_try(desk):
    desk.stage()

    def broken():
        raise RuntimeError("the list could not be read")

    desk.backups = broken
    _three_days(desk, "backup-failed")
    assert desk.state()["pending"] == {}


def test_a_question_that_cannot_be_asked_is_a_failed_try(tmp_path):
    desk = _Desk(tmp_path, mode="at-close-ask")
    desk.on()
    desk.stage()

    def broken(text):
        raise RuntimeError("no window")

    desk.ask = broken
    assert desk.closed() == "error"
    state = desk.state()
    assert state["download"]["nights"] and state["pending"] == {}
    assert state["attempts"][-1]["result"] == "failed"
    assert desk.log[-1] == "let-go"


def test_a_background_check_that_never_answers_is_a_failed_try(desk):
    state = desk.state()
    state["first_seen"][NEW] = auto_update._iso(desk.now - timedelta(days=4))
    auto_update.save_state(desk.places.state, state)
    desk.steps.fail_check = _slow_tool()
    for day in range(auto_update.DOWNLOAD_NIGHTS):
        assert desk.stager().tick() == "download-failed"
        again = "tried-today" if day < 2 else "gave-up"
        assert desk.stager().tick() == again
        desk.now += timedelta(hours=24)
    assert auto_update.notice(desk.state())["kind"] == "download"
    assert desk.stager().tick() == "gave-up"
    assert list(desk.places.stage.iterdir()) == []


# ---------------------------------------------------------------------------
# The server
# ---------------------------------------------------------------------------


def _three_nights(w, word):
    for night in range(auto_update.DOWNLOAD_NIGHTS):
        assert w.tick() == word
        assert not w.handed
        w.later(minutes=1)
        assert w.tick() == "done"  # once a night
        assert (auto_update.notice(w.state()) is not None) is (night == 2)
        w.later(hours=24, minutes=-1)
    assert w.tick() == "gave-up"
    assert auto_update.notice(w.state())["kind"] == "download"


def test_a_download_check_that_breaks_is_a_failed_night(world):
    world.seen(4)
    world.steps.fail_check = RuntimeError("the trust check broke")
    _three_nights(world, "download-failed")
    assert world.audited.count(("download", "failed")) == 3


def test_a_second_check_that_breaks_is_a_failed_night(world):
    world.seen(4)
    world.meter.since = 10.0
    assert world.tick() == "busy"
    world.meter.since = 5000.0
    world.steps.fail_check = RuntimeError("the trust check broke")
    assert world.tick() == "staged-refused"
    assert not world.handed and not world.backups_made
    state = world.state()
    assert state["download"]["nights"] and state["pending"] == {}
    assert ("verify", "failed") in world.audited
    world.later(minutes=1)
    assert world.tick() == "done"


def test_server_backups_that_raise_are_a_failed_night(world):
    world.seen(4)

    def broken(version):
        raise RuntimeError("the list could not be read")

    world.night.backups = broken
    _three_nights(world, "backup-failed")
    assert ("backup", "failed") in world.audited


def test_a_hand_over_that_breaks_in_any_way_leaves_nothing_pending(world):
    world.seen(4)
    world.handoff_error = subprocess.TimeoutExpired(["schtasks"], 60)
    assert world.tick() == "handover-failed"
    state = world.state()
    assert state["pending"] == {}
    assert state["download"]["nights"]
    assert ("handover", "failed") in world.audited
    world.later(minutes=1)
    assert world.tick() == "done"


class _Tasks:
    SERVER_TASK = "SlowBooksProServer"

    def __init__(self):
        self.deleted = 0

    def register_update_task(self, script, stage):
        raise subprocess.TimeoutExpired(["schtasks"], 60)

    def delete_update_task(self):
        self.deleted += 1


def test_a_task_that_never_registered_is_cleared_away_whatever_went_wrong(world):
    from app.services import auto_update_server

    world.places.stage.mkdir()
    plan = auto_update.stable_plan(world.manifest, "windows", "2.34.5")
    tasks = _Tasks()
    with pytest.raises(subprocess.TimeoutExpired):
        auto_update_server.hand_over(
            world.install,
            plan,
            win=tasks,
            now=world.utc(),
            from_version="2.34.5",
            environ={},
            script_text="# nothing\n",
        )
    assert tasks.deleted == 1
    left = {p.name for p in world.places.stage.iterdir()}
    assert auto_update_server.PLAN_FILE not in left
    assert auto_update_server.APPLY_SCRIPT not in left
