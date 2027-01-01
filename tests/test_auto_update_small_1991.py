"""Automatic updates (#1991): four small things.

A notice that an install failed is not replaced by a lesser one; the
Audit Log lines the launcher owes name the version that wrote them; a
result with no "from" version does not print the word None; and a Windows
junction is not a plain folder.
"""

import os
import stat
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services import (
    app_update,
    auto_update,
    auto_update_desktop,
    auto_update_server,
)
from tests.test_auto_update_desktop_1991 import NEW, RUNNING, _Desk
from tests.test_auto_update_server_1991 import _World

NOW = datetime(2027, 1, 11, 9, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# The notice is one slot
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lesser", ["busy", "download"])
def test_a_failed_install_is_not_replaced_by_a_lesser_notice(lesser):
    state = auto_update.new_state()
    auto_update.set_notice(state, "failed", "9.0.0", "The install failed.", NOW)
    auto_update.set_notice(state, lesser, "9.0.1", "Something smaller.", NOW)
    told = auto_update.notice(state)
    assert told["kind"] == "failed" and told["text"] == "The install failed."


@pytest.mark.parametrize("kind", ["installed", "failed", "record"])
def test_news_of_an_install_does_replace_it(kind):
    state = auto_update.new_state()
    auto_update.set_notice(state, "failed", "9.0.0", "The install failed.", NOW)
    auto_update.set_notice(state, kind, "9.0.1", "Newer.", NOW)
    assert auto_update.notice(state)["text"] == "Newer."


def test_once_dismissed_the_lesser_notice_is_shown():
    state = auto_update.new_state()
    auto_update.set_notice(state, "failed", "9.0.0", "The install failed.", NOW)
    auto_update.dismiss_notice(state)
    auto_update.set_notice(state, "busy", "", "Not quiet.", NOW)
    assert auto_update.notice(state)["kind"] == "busy"


@pytest.mark.parametrize("first", ["busy", "download", "installed", "record"])
def test_every_other_notice_is_replaced_as_before(first):
    state = auto_update.new_state()
    auto_update.set_notice(state, first, "", "Older.", NOW)
    auto_update.set_notice(state, "busy", "", "Newer.", NOW)
    assert auto_update.notice(state)["text"] == "Newer."


# ---------------------------------------------------------------------------
# The launcher's lines name the version that wrote them
# ---------------------------------------------------------------------------


def test_the_launchers_lines_are_from_the_version_that_wrote_them(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    d.stage()
    assert d.closed() == "installing"
    owed = [a for a in d.state()["attempts"] if a.get("audited") is False]
    assert owed and all(a["from_version"] == RUNNING for a in owed)

    # the new version starts: it says how the install ended (which clears
    # the install under way), then writes the lines the launcher owed
    seen = []

    def audit(entry, from_version):
        seen.append((entry["step"], from_version))
        return 1

    d.now += timedelta(minutes=10)
    assert (
        auto_update_desktop.resolve(d.install, d.now, running=NEW, audit=audit)
        == "installed"
    )
    assert auto_update_desktop.flush_audit(d.install, audit=audit) >= 1
    assert seen and {version for _step, version in seen} == {RUNNING}


def test_a_line_with_no_version_of_its_own_is_from_the_install_under_way(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    state = d.state()
    entry = auto_update.record_attempt(state, d.now, NEW, "backup", "made", "x")
    entry["audited"] = False
    state["pending"] = {"to_version": NEW, "from_version": "1.2.3"}
    auto_update.save_state(d.places.state, state)
    seen = []
    auto_update_desktop.flush_audit(
        d.install, audit=lambda entry, version: seen.append(version)
    )
    assert seen == ["1.2.3"]


# ---------------------------------------------------------------------------
# No "None" in what people read
# ---------------------------------------------------------------------------


def test_an_install_with_no_from_version_does_not_say_none(tmp_path):
    world = _World(tmp_path)
    state = world.state()
    state["pending"] = {
        "to_version": NEW,
        "started_at": auto_update._iso(world.utc() - timedelta(minutes=20)),
    }
    auto_update.save_state(world.places.state, state)
    world.places.stage.mkdir(exist_ok=True)
    (world.places.stage / auto_update_server.DONE_FILE).write_text(
        "{}", encoding="utf-8"
    )
    seen = []
    outcome = auto_update_server.resolve(
        world.install,
        world.utc(),
        running=NEW,
        audit=lambda entry, version: seen.append(version),
    )
    assert outcome == "installed"
    state = world.state()
    assert "None" not in auto_update.notice(state)["text"]
    assert f"updated itself to version {NEW}" in auto_update.notice(state)["text"]
    assert state["last_result"]["from_version"] == ""
    assert seen == [""]


# ---------------------------------------------------------------------------
# A junction is not a plain folder
# ---------------------------------------------------------------------------


def _lstat_saying(attributes, mode=stat.S_IFDIR | 0o700):
    def lstat(path):
        return SimpleNamespace(st_mode=mode, st_file_attributes=attributes)

    return lstat


def test_a_folder_that_is_a_reparse_point_is_not_plain(tmp_path, monkeypatch):
    folder = tmp_path / "updates"
    folder.mkdir()
    assert auto_update._is_plain_dir(folder)
    monkeypatch.setattr(
        auto_update.os, "lstat", _lstat_saying(stat.FILE_ATTRIBUTE_REPARSE_POINT)
    )
    assert not auto_update._is_plain_dir(folder)
    monkeypatch.setattr(
        auto_update.os, "lstat", _lstat_saying(stat.FILE_ATTRIBUTE_DIRECTORY)
    )
    assert auto_update._is_plain_dir(folder)


def test_a_staging_folder_that_is_a_junction_is_refused(tmp_path, monkeypatch):
    stage = tmp_path / "updates"
    stage.mkdir()
    real = os.lstat

    def lstat(path):
        found = real(path)
        if os.fspath(path) == os.fspath(stage):
            return SimpleNamespace(
                st_mode=found.st_mode,
                st_file_attributes=stat.FILE_ATTRIBUTE_DIRECTORY
                | stat.FILE_ATTRIBUTE_REPARSE_POINT,
            )
        return found

    monkeypatch.setattr(auto_update.os, "lstat", lstat)
    with pytest.raises(app_update.UpdateRefused):
        auto_update.ensure_stage_dir(stage)
