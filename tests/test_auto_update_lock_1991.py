"""Automatic updates (#1991): the record's lock is not held while the
slow work is done.

The download, the signature checks and the backups can take minutes. The
Settings page reads the same record, so it must not wait for them: the
lock is taken to read and decide, let go for the work, and taken again to
write down what happened. What someone else wrote in between is kept, and
an install is not handed over when the choice was turned off meanwhile.
"""

import threading
from datetime import timedelta

import pytest

from app.services import auto_update, auto_update_admin
from tests.test_auto_update_1991 import _manifest, _Steps
from tests.test_auto_update_desktop_1991 import NEW as DESK_NEW
from tests.test_auto_update_desktop_1991 import _Desk
from tests.test_auto_update_server_1991 import _World


def _lock_is_free() -> bool:
    """Whether another thread could take the record's lock right now."""
    got = []

    def take():
        if auto_update_admin.STATE_LOCK.acquire(timeout=2):
            got.append(True)
            auto_update_admin.STATE_LOCK.release()

    other = threading.Thread(target=take)
    other.start()
    other.join(10)
    return bool(got)


class _Watched(_Steps):
    """The stand-in steps, each noting whether the lock was free and then
    doing whatever the test asks in the middle of the work."""

    def __init__(self):
        super().__init__()
        self.free = {}
        self.during = {}

    def _at(self, step):
        self.free[step] = _lock_is_free()
        if step in self.during:
            self.during.pop(step)()

    def fetch_file(self, plan, dest, job):
        self._at("download")
        super().fetch_file(plan, dest, job)

    def check(self, path, plan):
        self._at("check")
        super().check(path, plan)


# ---------------------------------------------------------------------------
# changes_recorded: what the work changed, put onto what is on disk now
# ---------------------------------------------------------------------------


def test_the_works_changes_go_onto_what_is_on_disk_now():
    before = {"staged": {}, "night": "", "notice": {"kind": "busy"}, "declined": "x"}
    after = dict(before, staged={"version": "9"}, night="2027-01-11")
    current = dict(before, notice={})  # dismissed while the work ran
    merged = auto_update.changes_recorded(before, after, current)
    assert merged == {
        "staged": {"version": "9"},
        "night": "2027-01-11",
        "notice": {},
        "declined": "x",
    }


def test_work_that_changed_nothing_leaves_the_record_as_it_is_now():
    before = {"staged": {}, "notice": {"kind": "busy"}}
    current = {"staged": {}, "notice": {}}
    assert auto_update.changes_recorded(before, dict(before), current) == current


def test_the_same_part_changed_by_both_is_given_up():
    before = {"download": {"version": "9", "nights": ["a"]}, "night": ""}
    after = {"download": {"version": "9", "nights": ["a", "b"]}, "night": "n"}
    current = {"download": {}, "night": ""}  # cleared by an administrator
    assert auto_update.changes_recorded(before, after, current) is None


def test_a_new_notice_replaces_one_dismissed_meanwhile():
    before = {"notice": {"kind": "busy"}}
    after = {"notice": {"kind": "download"}}
    current = {"notice": {}}
    assert auto_update.changes_recorded(before, after, current) == after


def test_a_part_the_work_removed_is_removed():
    merged = auto_update.changes_recorded({"a": 1, "b": 2}, {"b": 2}, {"a": 1, "b": 2})
    assert merged == {"b": 2}


# ---------------------------------------------------------------------------
# The server's night
# ---------------------------------------------------------------------------


@pytest.fixture
def world(tmp_path):
    steps = _Watched()
    w = _World(tmp_path, steps=steps)
    w.on()
    w.seen(4)
    w.meter.since = 5000.0
    real = w.backups

    def backups(version):
        steps._at("backup")
        return real(version)

    w.night.backups = backups
    return w


def test_the_lock_is_free_during_the_download_the_checks_and_the_backups(world):
    assert world.tick() == "handed-over"
    assert world.steps.free == {"download": True, "check": True, "backup": True}


def test_a_notice_dismissed_during_the_download_stays_dismissed(world):
    state = world.state()
    auto_update.set_notice(state, "busy", "", "It has not been quiet.", world.utc())
    auto_update.save_state(world.places.state, state)
    world.meter.since = 10.0  # busy: the night stops after the download

    world.steps.during["download"] = lambda: auto_update_admin.dismiss(world.install)
    assert world.tick() == "busy"
    state = world.state()
    assert not auto_update.notice(state)
    assert state["staged"]["version"]  # and the download is on record


def test_turned_off_during_the_backups_nothing_is_handed_over(world):
    def off():
        auto_update.save_settings(world.places.settings, False, 2, "pat", world.utc())

    world.steps.during["backup"] = off
    assert world.tick() == "off"
    assert world.handed == []
    state = world.state()
    assert not state["pending"]
    # what was done is on record: the staged file is there for another night
    assert state["staged"]["version"]


def test_a_record_changed_under_the_night_is_not_overwritten(world):
    def someone_else():
        state = auto_update.load_state(world.places.state)
        state["staged"] = {"version": "0.0.1", "sha256": "elsewhere"}
        auto_update.save_state(world.places.state, state)

    world.meter.since = 10.0
    world.steps.during["download"] = someone_else
    assert world.tick() == "changed"
    assert world.state()["staged"] == {"version": "0.0.1", "sha256": "elsewhere"}
    assert world.handed == []


def test_a_record_changed_before_the_hand_over_stops_it(world):
    def someone_else():
        state = auto_update.load_state(world.places.state)
        state["staged"] = {}
        auto_update.save_state(world.places.state, state)

    # the download is on record; the second check and the backups follow
    world.steps.during["backup"] = someone_else
    assert world.tick() == "handover-failed"
    assert world.handed == []
    assert not world.state()["pending"]


# ---------------------------------------------------------------------------
# The desktop app's download
# ---------------------------------------------------------------------------


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.steps = _Watched()
    d.on()
    return d


def _staging(desk):
    asked = {}

    def fetch():
        asked["list"] = _lock_is_free()
        return _manifest(DESK_NEW)

    stager = desk.stager()
    stager.fetch = fetch
    # seen long enough ago to be downloaded now
    assert stager.tick() in ("wait", "staged")
    desk.now += timedelta(days=4)
    return stager, asked


def test_the_desktop_lock_is_free_for_the_list_the_download_and_the_check(desk):
    stager, asked = _staging(desk)
    assert stager.tick() == "staged"
    assert asked == {"list": True}
    assert desk.steps.free == {"download": True, "check": True}


def test_a_notice_dismissed_during_the_desktop_download_stays_dismissed(desk):
    stager, _ = _staging(desk)
    state = auto_update.load_state(desk.places.state)
    auto_update.set_notice(state, "download", "", "It was not downloaded.", desk.now)
    auto_update.save_state(desk.places.state, state)
    desk.steps.during["download"] = lambda: auto_update_admin.dismiss(desk.install)
    assert stager.tick() == "staged"
    state = auto_update.load_state(desk.places.state)
    assert not auto_update.notice(state)
    assert state["staged"]["version"] == DESK_NEW


def test_a_desktop_record_changed_under_the_download_is_not_overwritten(desk):
    stager, _ = _staging(desk)

    def someone_else():
        state = auto_update.load_state(desk.places.state)
        state["staged"] = {"version": "0.0.1", "sha256": "elsewhere"}
        auto_update.save_state(desk.places.state, state)

    desk.steps.during["download"] = someone_else
    before = len(desk.audited) if hasattr(desk, "audited") else None
    assert stager.tick() == "changed"
    state = auto_update.load_state(desk.places.state)
    assert state["staged"] == {"version": "0.0.1", "sha256": "elsewhere"}
    if before is not None:
        assert len(desk.audited) == before  # nothing is said of work given up
