"""Automatic updates (#1991), the desktop app: a staged installer is used
only while the published list still names its version.

The background check discards a staged file the list has moved on from,
and the launcher installs at close only when the list named the staged
version within the last day; otherwise it asks the list itself, and a list
it cannot reach leaves the update for another close.
"""

from datetime import timedelta
from pathlib import Path

import pytest

from app.services import app_update, auto_update, auto_update_desktop
from tests.test_auto_update_1991 import _manifest
from tests.test_auto_update_desktop_1991 import NEW, RUNNING, _Desk

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    return d


def _unreachable():
    return app_update.UpdateRefused("manifest", "The list could not be read.")


# ---------------------------------------------------------------------------
# The background check
# ---------------------------------------------------------------------------


def test_staging_records_that_the_list_named_the_version(desk):
    desk.stage()
    assert desk.state()["staged"]["confirmed_at"] == auto_update._iso(desk.now)


def test_each_check_that_finds_the_staged_version_still_named_says_when(desk):
    desk.stage()
    desk.now += timedelta(hours=4)
    assert desk.stager().tick() == "ready"
    assert desk.state()["staged"]["confirmed_at"] == auto_update._iso(desk.now)


@pytest.mark.parametrize("published", [RUNNING, "2.0.0"])
def test_a_staged_version_the_list_took_back_is_discarded(desk, published):
    staged = desk.stage()
    assert desk.stager(_manifest(published)).tick() == "current"
    assert not staged.exists()
    assert desk.state()["staged"] == {}
    assert ("download", "withdrawn") in desk.audited


def test_a_staged_version_the_list_moved_on_from_is_discarded(desk):
    staged = desk.stage()
    assert desk.stager(_manifest("99.0.1")).tick() == "wait"
    assert not staged.exists()
    assert desk.state()["staged"] == {}
    # and the close has nothing to install
    assert desk.closed() == "nothing"
    assert desk.log == []


def test_a_staged_file_the_list_now_gives_another_checksum_for_is_discarded(desk):
    staged = desk.stage()
    changed = _manifest(NEW, windows_installer_sha256="0" * 64)
    desk.steps.fail_download = app_update.UpdateRefused("download", "No.")
    assert desk.stager(changed).tick() == "download-failed"
    assert not staged.exists()
    assert desk.state()["staged"] == {}


def test_a_list_that_cannot_be_read_discards_nothing(desk):
    staged = desk.stage()
    before = desk.state()["staged"]
    desk.now += timedelta(hours=4)

    def fetch():
        raise _unreachable()

    stager = desk.stager()
    stager.fetch = fetch
    assert stager.tick() == "no-manifest"
    assert staged.exists()
    assert desk.state()["staged"] == before


# ---------------------------------------------------------------------------
# The launcher, at close
# ---------------------------------------------------------------------------


def test_within_a_day_of_the_list_naming_it_the_close_does_not_ask_again(desk):
    desk.stage()
    desk.now += timedelta(hours=23)
    assert desk.closed() == "installing"
    assert desk.list_asked == 0


def test_after_a_day_the_close_asks_the_list_and_installs_what_it_still_names(desk):
    desk.stage()
    desk.now += timedelta(hours=25)
    assert desk.closed() == "installing"
    assert desk.list_asked == 1
    # asked before anything else was done
    assert desk.log == ["hold", "check", "backup", "run", "let-go"]


def test_after_a_day_a_list_that_cannot_be_reached_leaves_it_for_another_close(desk):
    staged = desk.stage()
    desk.now += timedelta(hours=25)
    desk.list_error = _unreachable()
    assert desk.closed() == "list-unreachable"
    assert desk.log == []
    assert staged.exists()
    state = desk.state()
    # not a failed try: nothing counted, nobody told
    assert state["download"] == {}
    assert state["notice"] == {}
    assert state["pending"] == {}
    # and the next close, with the list back, installs
    desk.list_error = None
    assert desk.closed() == "installing"


def test_a_list_that_fails_in_any_other_way_is_also_not_this_time(desk):
    desk.stage()
    desk.now += timedelta(hours=25)
    desk.list_error = RuntimeError("no network")
    assert desk.closed() == "list-unreachable"
    assert desk.log == []


@pytest.mark.parametrize("published", [RUNNING, "99.0.1", "2.0.0", "not a version"])
def test_after_a_day_a_version_the_list_no_longer_names_is_not_installed(
    desk, published
):
    staged = desk.stage()
    desk.now += timedelta(hours=25)
    desk.manifest = _manifest(published)
    assert desk.closed() == "withdrawn"
    assert desk.log == []
    assert not staged.exists()
    state = desk.state()
    assert state["staged"] == {}
    assert state["pending"] == {}
    assert state["download"] == {} and state["notice"] == {}
    assert state["attempts"][-1]["result"] == "withdrawn"


def test_a_published_checksum_that_changed_is_not_installed(desk):
    desk.stage()
    desk.now += timedelta(hours=25)
    desk.manifest = _manifest(NEW, windows_installer_sha256="0" * 64)
    assert desk.closed() == "withdrawn"
    assert desk.log == []


def test_a_clock_set_back_does_not_make_an_old_answer_fresh(desk):
    desk.stage()
    desk.now -= timedelta(hours=2)
    state = desk.state()
    state["first_seen"][NEW] = auto_update._iso(desk.now - timedelta(days=4))
    auto_update.save_state(desk.places.state, state)
    assert desk.closed() == "installing"
    assert desk.list_asked == 1


def test_a_record_that_never_said_when_is_asked_about(desk):
    desk.stage()
    state = desk.state()
    del state["staged"]["confirmed_at"]
    auto_update.save_state(desk.places.state, state)
    assert desk.closed() == "installing"
    assert desk.list_asked == 1


def test_a_launcher_with_no_way_to_ask_installs_nothing_stale(desk):
    desk.stage()
    desk.now += timedelta(hours=25)
    word = auto_update_desktop.Closed(
        desk.install,
        clock=desk.clock,
        backups=desk.backups,
        start_installer=desk.start_installer,
        hold=desk.hold,
        check=desk.check,
        running=RUNNING,
    ).run("close")
    assert word == "list-unreachable"
    assert desk.log == []


def test_the_launcher_asks_the_list_with_a_short_wait():
    text = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    body = text[text.index("def _automatic_update(") :]
    body = body[: body.index("\ndef ", 10)]
    assert "fetch=lambda: app_update.fetch_manifest(" in body
    assert "auto_update_desktop.LIST_TIMEOUT" in body
    limit = auto_update_desktop.LIST_TIMEOUT
    assert limit.connect <= 5 and limit.read <= 10
