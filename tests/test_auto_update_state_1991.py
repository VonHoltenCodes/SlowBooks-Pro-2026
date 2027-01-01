"""Automatic updates (#1991): the kept record (update-state.json) is not
thrown away because it could not be read for a moment.

A file that cannot be opened just now is "not now": the tick is skipped and
the page is answered without it, and nothing is renamed. Only a file whose
text is not the record is set aside, under a name with the time in it, and
the new record says so to the next administrator. A request that only
reads never renames anything.
"""

import json
import os
from datetime import datetime, timezone

import pytest

from app.services import (
    auto_update,
    auto_update_admin,
    auto_update_desktop,
    auto_update_server,
)
from tests.test_auto_update_desktop_1991 import _Desk
from tests.test_auto_update_server_1991 import RUNNING, _World

NOW = datetime(2027, 1, 11, 2, 10, tzinfo=timezone.utc)


def _kept(tmp_path):
    path = tmp_path / "update-state.json"
    state = auto_update.new_state()
    auto_update.mark_failed(state, "99.0.0", "it did not start", NOW)
    state["busy_nights"] = 4
    auto_update.save_state(path, state)
    return path, state


def _in_use(monkeypatch, times=10**6):
    """The file is there and Windows will not open it (another program has
    it): the first ``times`` reads fail."""
    real = auto_update._state_text
    calls = []

    def text(path):
        calls.append(1)
        if len(calls) <= times:
            raise PermissionError(13, "The process cannot access the file")
        return real(path)

    monkeypatch.setattr(auto_update, "_state_text", text)
    monkeypatch.setattr(auto_update.time, "sleep", lambda s: None)
    return calls


def _set_aside(folder):
    return sorted(p.name for p in folder.iterdir() if ".unreadable" in p.name)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def test_a_record_that_cannot_be_opened_just_now_is_not_now(tmp_path, monkeypatch):
    path, state = _kept(tmp_path)
    before = path.read_bytes()
    _in_use(monkeypatch)
    with pytest.raises(auto_update.StateBusy):
        auto_update.load_state(path)
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["update-state.json"]


def test_a_record_that_opens_at_the_third_try_is_read(tmp_path, monkeypatch):
    path, state = _kept(tmp_path)
    calls = _in_use(monkeypatch, times=2)
    assert auto_update.load_state(path) == state
    assert len(calls) == 3


@pytest.mark.parametrize("text", ["{ half a file", "", "[1, 2]", '"words"', "null"])
def test_text_that_is_not_the_record_is_set_aside_and_said(tmp_path, text):
    path = tmp_path / "update-state.json"
    path.write_text(text, encoding="utf-8")
    state = auto_update.load_state(path, now=NOW)
    names = _set_aside(tmp_path)
    assert names == ["update-state.json.unreadable-20270111T021000Z"]
    assert (tmp_path / names[0]).read_text(encoding="utf-8") == text
    found = auto_update.notice(state)
    assert found["kind"] == "record"
    assert "could not read its record" in found["text"]
    # the new record is on disk with its notice: the next reader is told too
    assert auto_update.notice(auto_update.load_state(path))["kind"] == "record"
    assert state["failed_versions"] == {}


def test_an_earlier_set_aside_record_is_kept(tmp_path):
    path = tmp_path / "update-state.json"
    path.write_text("first", encoding="utf-8")
    auto_update.load_state(path, now=NOW)
    path.write_text("second", encoding="utf-8")
    auto_update.load_state(path, now=NOW)
    path.write_text("third", encoding="utf-8")
    auto_update.load_state(path, now=NOW.replace(minute=11))
    names = _set_aside(tmp_path)
    assert len(names) == 3
    assert sorted((tmp_path / n).read_text(encoding="utf-8") for n in names) == [
        "first",
        "second",
        "third",
    ]


def test_a_reader_that_only_reads_renames_nothing(tmp_path):
    path = tmp_path / "update-state.json"
    path.write_text("{ half a file", encoding="utf-8")
    state = auto_update.load_state(path, repair=False, now=NOW)
    assert [p.name for p in tmp_path.iterdir()] == ["update-state.json"]
    assert path.read_text(encoding="utf-8") == "{ half a file"
    assert auto_update.notice(state)["kind"] == "record"


def test_a_record_that_cannot_be_set_aside_is_not_now(tmp_path, monkeypatch):
    path = tmp_path / "update-state.json"
    path.write_text("{ half a file", encoding="utf-8")

    def replace(src, dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(auto_update.os, "replace", replace)
    monkeypatch.setattr(auto_update.time, "sleep", lambda s: None)
    with pytest.raises(auto_update.StateBusy):
        auto_update.load_state(path, now=NOW)
    assert path.read_text(encoding="utf-8") == "{ half a file"


def test_no_record_yet_is_a_new_one_with_nothing_to_say(tmp_path):
    state = auto_update.load_state(tmp_path / "update-state.json")
    assert state == auto_update.new_state()
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def test_a_move_windows_refuses_for_a_moment_is_tried_again(tmp_path, monkeypatch):
    path, state = _kept(tmp_path)
    real = os.replace
    calls = []

    def replace(src, dst):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(5, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(auto_update.os, "replace", replace)
    monkeypatch.setattr(auto_update.time, "sleep", lambda s: None)
    state["busy_nights"] = 5
    auto_update.save_state(path, state)
    assert len(calls) == 3
    assert auto_update.load_state(path)["busy_nights"] == 5
    assert [p.name for p in tmp_path.iterdir()] == ["update-state.json"]


def test_a_move_that_never_goes_through_leaves_the_old_record(tmp_path, monkeypatch):
    path, state = _kept(tmp_path)
    before = path.read_bytes()

    def replace(src, dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(auto_update.os, "replace", replace)
    monkeypatch.setattr(auto_update.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        auto_update.save_state(path, dict(state, busy_nights=5))
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["update-state.json"]


# ---------------------------------------------------------------------------
# The callers
# ---------------------------------------------------------------------------


def test_the_settings_page_renames_nothing(tmp_path):
    world = _World(tmp_path)
    world.on()
    world.places.state.write_text("{ half a file", encoding="utf-8")
    out = auto_update_admin.describe(world.install, admin=True)
    assert out["enabled"] is True
    assert out["notice"]["kind"] == "record" and "link" not in out["notice"]
    assert _set_aside(world.places.home) == []
    assert world.places.state.read_text(encoding="utf-8") == "{ half a file"


def test_the_settings_page_is_answered_without_a_record_in_use(tmp_path, monkeypatch):
    world = _World(tmp_path)
    world.on()
    auto_update.save_state(world.places.state, auto_update.new_state())
    _in_use(monkeypatch)
    out = auto_update_admin.describe(world.install, admin=True)
    assert out["enabled"] is True and out["offered"] is True
    assert out["notice"] is None and out["status"] == ""


def test_dismiss_with_the_record_in_use_changes_nothing(tmp_path, monkeypatch):
    world = _World(tmp_path)
    world.on()
    state = auto_update.new_state()
    auto_update.set_notice(state, "failed", "99.0.0", "It did not install.", NOW)
    auto_update.save_state(world.places.state, state)
    before = world.places.state.read_bytes()
    _in_use(monkeypatch)
    auto_update_admin.dismiss(world.install)
    assert world.places.state.read_bytes() == before


def test_turning_it_on_with_the_record_in_use_is_refused_before_anything_is_saved(
    tmp_path, monkeypatch
):
    world = _World(tmp_path)
    auto_update.save_state(world.places.state, auto_update.new_state())
    _in_use(monkeypatch)

    class _Win:
        @staticmethod
        def make_private_dir(path):
            path.mkdir(exist_ok=True)

    with pytest.raises(auto_update_admin.Refused) as refused:
        auto_update_admin.save(world.install, True, 2, "pat", win=_Win)
    assert refused.value.status == 409
    assert auto_update.load_settings(world.places.settings)["enabled"] is False


def test_the_night_skips_a_tick_when_the_record_is_in_use(tmp_path, monkeypatch):
    world = _World(tmp_path)
    world.on()
    world.seen(4)
    before = world.places.state.read_bytes()
    _in_use(monkeypatch)
    assert world.tick() == "state-busy"
    assert world.fetches == 0 and not world.handed
    assert world.places.state.read_bytes() == before
    assert _set_aside(world.places.home) == []


def test_the_report_after_a_restart_waits_for_a_record_in_use(tmp_path, monkeypatch):
    world = _World(tmp_path)
    auto_update.save_state(world.places.state, auto_update.new_state())
    _in_use(monkeypatch)
    word = auto_update_server.resolve(world.install, NOW, running=RUNNING)
    assert word == "state-busy"


def test_the_desktop_steps_skip_when_the_record_is_in_use(tmp_path, monkeypatch):
    desk = _Desk(tmp_path)
    desk.on()
    desk.stage()
    before = desk.places.state.read_bytes()
    _in_use(monkeypatch)
    assert desk.closed() == "state-busy"
    assert desk.log == []
    assert desk.stager().tick() == "state-busy"
    assert auto_update_desktop.resolve(desk.install, desk.now) == "state-busy"
    assert auto_update_desktop.flush_audit(desk.install, audit=desk.audit) == 0
    assert desk.places.state.read_bytes() == before


def test_the_record_written_by_the_script_with_a_mark_in_front_still_reads(tmp_path):
    path = tmp_path / "update-state.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"busy_nights": 2}).encode())
    assert auto_update.load_state(path)["busy_nights"] == 2
