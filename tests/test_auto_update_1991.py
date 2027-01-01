"""Automatic updates (#1991): the rules, the kept state and the staged file.

Everything here runs with a clock handed in and stand-ins for the download
and the verifier; nothing contacts the update address.
"""

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services import app_update, auto_update

GH = "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/download"
BYTES = b"installer bytes " * 500
SHA = hashlib.sha256(BYTES).hexdigest()
T0 = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)


def _manifest(version="99.0.0", **extra):
    data = {
        "version": version,
        "download_url": "https://www.slowbookspro.com/#install",
        "windows_installer_url": f"{GH}/v{version}/SlowBooksPro-Setup-x64.exe",
        "windows_installer_sha256": SHA,
        "macos_installer_url": f"{GH}/v{version}/SlowBooksPro-macos-arm64.dmg",
        "macos_installer_sha256": SHA,
    }
    data.update(extra)
    return data


def _plan(version="99.0.0", plat="windows", running="2.34.5"):
    return auto_update.stable_plan(_manifest(version), plat, running)


class _Steps:
    """Stand-ins for app_update.download and app_update.verify."""

    def __init__(self, body=BYTES, fail_download=None, fail_check=None):
        self.body = body
        self.fail_download = fail_download
        self.fail_check = fail_check
        self.checked = []

    def fetch_file(self, plan, dest, job):
        if self.fail_download:
            raise self.fail_download
        with open(dest, "xb") as fh:
            fh.write(self.body)

    def check(self, path, plan):
        self.checked.append(Path(path))
        if self.fail_check:
            raise self.fail_check
        if app_update.sha256_of(path) != plan.sha256:
            raise app_update.UpdateRefused("checksum", "The SHA-256 does not match.")


# ---------------------------------------------------------------------------
# The decided numbers
# ---------------------------------------------------------------------------


def test_the_decided_numbers():
    assert auto_update.WAIT == timedelta(days=3)
    assert auto_update.DOWNLOAD_NIGHTS == 3
    assert auto_update.QUIET_SECONDS == 15 * 60
    assert auto_update.WINDOW_HOURS == 4
    assert auto_update.DEFAULT_HOUR == 2


# ---------------------------------------------------------------------------
# Where things are kept
# ---------------------------------------------------------------------------


def test_a_windows_server_keeps_them_in_programdata():
    home = auto_update.home_for(
        "server", "win32", program_data=Path("C:/ProgramData"), environ={}
    )
    places = auto_update.Places(home)
    assert places.stage.as_posix() == "C:/ProgramData/SlowBooksPro/updates"
    assert places.state.as_posix() == "C:/ProgramData/SlowBooksPro/update-state.json"
    assert places.settings.as_posix() == "C:/ProgramData/SlowBooksPro/auto-update.json"


def test_the_windows_desktop_app_keeps_them_in_the_persons_own_folder():
    home = auto_update.home_for(
        "desktop", "win32", environ={"LOCALAPPDATA": "C:/Users/pat/AppData/Local"}
    )
    assert auto_update.Places(home).stage.as_posix() == (
        "C:/Users/pat/AppData/Local/SlowBooksPro/updates"
    )


def test_the_mac_app_keeps_them_in_application_support():
    home = auto_update.home_for(
        "desktop", "darwin", environ={}, user_home=Path("/Users/pat")
    )
    assert home == Path("/Users/pat/Library/Application Support/SlowBooksPro")


def test_the_data_folder_override_does_not_move_them():
    environ = {
        "LOCALAPPDATA": "C:/Users/pat/AppData/Local",
        "SLOWBOOKS_DATA_DIR": "D:/x",
    }
    home = auto_update.home_for("desktop", "win32", environ=environ)
    assert home.as_posix() == "C:/Users/pat/AppData/Local/SlowBooksPro"


@pytest.mark.parametrize(
    "kind, platform",
    [
        ("desktop", "linux"),
        ("server", "linux"),
        ("server", "darwin"),
        ("docker", "linux"),
        ("", "win32"),
    ],
)
def test_no_folder_where_it_is_not_offered(kind, platform):
    assert (
        auto_update.home_for(
            kind, platform, environ={}, program_data=Path("/x"), user_home=Path("/h")
        )
        is None
    )


def test_a_server_needs_windows_to_say_where_programdata_is():
    assert auto_update.home_for("server", "win32", environ={}) is None


def test_each_install_that_is_not_offered_has_one_sentence():
    for sentence in (
        auto_update.HOW_LINUX,
        auto_update.HOW_DOCKER,
        auto_update.HOW_SOURCE,
    ):
        assert sentence.count(".") == 1 and sentence.endswith(".")


# ---------------------------------------------------------------------------
# The choice
# ---------------------------------------------------------------------------


def test_the_choice_is_off_by_default(tmp_path):
    assert auto_update.load_settings(tmp_path / "auto-update.json") == {
        "enabled": False,
        "hour": 2,
    }


def test_the_choice_is_kept_with_who_and_when(tmp_path):
    path = tmp_path / "home" / "auto-update.json"
    assert auto_update.save_settings(path, True, 23, "pat", T0) == {
        "enabled": True,
        "hour": 23,
    }
    assert auto_update.load_settings(path) == {"enabled": True, "hour": 23}
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert kept["changed_by"] == "pat"
    assert kept["changed_at"] == "2027-01-04T08:00:00+00:00"
    assert [p.name for p in path.parent.iterdir()] == ["auto-update.json"]


@pytest.mark.parametrize(
    "written",
    [
        '{"enabled": "true", "hour": 2}',
        '{"enabled": 1, "hour": 2}',
        '{"enabled": "yes"}',
        "[true]",
        "not json",
        "",
    ],
)
def test_only_a_plain_true_turns_it_on(tmp_path, written):
    path = tmp_path / "auto-update.json"
    path.write_text(written, encoding="utf-8")
    assert auto_update.load_settings(path)["enabled"] is False


@pytest.mark.parametrize("hour", [-1, 24, 2.5, "2", None, True])
def test_an_hour_that_is_not_one_is_refused(tmp_path, hour):
    with pytest.raises(auto_update.SettingRefused):
        auto_update.save_settings(tmp_path / "a.json", True, hour, "pat", T0)
    assert not (tmp_path / "a.json").exists()


def test_an_hour_in_the_file_that_is_not_one_reads_as_two(tmp_path):
    path = tmp_path / "auto-update.json"
    path.write_text('{"enabled": true, "hour": 99}', encoding="utf-8")
    assert auto_update.load_settings(path) == {"enabled": True, "hour": 2}


def test_on_or_off_must_be_a_plain_yes_or_no(tmp_path):
    with pytest.raises(auto_update.SettingRefused):
        auto_update.save_settings(tmp_path / "a.json", "true", 2, "pat", T0)


def _link(link, target, folder=False):
    """A symbolic link, on Windows too: the build machines may make one.
    A Windows account that may not (no Developer Mode, not elevated) has
    nothing to test here, and says so."""
    try:
        link.symlink_to(target, target_is_directory=folder)
    except OSError as refused:
        if os.name != "nt":
            raise
        pytest.skip(f"this Windows account cannot make a link: {refused}")


def test_a_settings_file_that_is_a_link_is_not_read(tmp_path):
    real = tmp_path / "elsewhere.json"
    real.write_text('{"enabled": true, "hour": 2}', encoding="utf-8")
    link = tmp_path / "auto-update.json"
    _link(link, real)
    assert auto_update.load_settings(link)["enabled"] is False


# ---------------------------------------------------------------------------
# The kept state
# ---------------------------------------------------------------------------


def test_a_new_install_starts_with_an_empty_state(tmp_path):
    state = auto_update.load_state(tmp_path / "update-state.json")
    assert state == auto_update.new_state()
    assert not (tmp_path / "update-state.json").exists()


def test_the_state_is_kept_whole(tmp_path):
    path = tmp_path / "update-state.json"
    state = auto_update.new_state()
    auto_update.note_seen(state, "99.0.0", T0)
    auto_update.mark_failed(state, "98.0.0", "the installer did not finish", T0)
    auto_update.record_attempt(state, T0, "99.0.0", "download", "failed", "cut short")
    auto_update.save_state(path, state)
    assert auto_update.load_state(path) == state
    assert [p.name for p in tmp_path.iterdir()] == ["update-state.json"]


def test_a_state_file_that_cannot_be_read_is_set_aside_not_lost(tmp_path):
    path = tmp_path / "update-state.json"
    path.write_text("{ half a file", encoding="utf-8")
    state = auto_update.load_state(path, now=T0)
    assert state["notice"]["kind"] == "record"
    state["notice"] = {}
    assert state == auto_update.new_state()
    assert (tmp_path / "update-state.json.unreadable-20270104T080000Z").read_text(
        encoding="utf-8"
    ) == "{ half a file"


def test_a_part_of_the_wrong_type_reads_as_empty(tmp_path):
    path = tmp_path / "update-state.json"
    path.write_text(
        json.dumps({"failed_versions": ["99.0.0"], "night": 7}), encoding="utf-8"
    )
    state = auto_update.load_state(path)
    assert state["failed_versions"] == {} and state["night"] == ""


def test_the_state_is_read_with_the_mark_windows_powershell_writes(tmp_path):
    path = tmp_path / "update-state.json"
    body = json.dumps({"apply_result": {"result": "installed", "to_version": "9.0.0"}})
    path.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))
    assert auto_update.load_state(path)["apply_result"]["result"] == "installed"


def test_only_the_newest_attempts_are_kept():
    state = auto_update.new_state()
    for n in range(40):
        auto_update.record_attempt(state, T0, "99.0.0", "download", "failed", str(n))
    assert len(state["attempts"]) == 30
    assert state["attempts"][-1]["detail"] == "39"


def test_a_notice_stays_until_it_is_dismissed():
    state = auto_update.new_state()
    assert auto_update.notice(state) is None
    auto_update.set_notice(state, "failed", "99.0.0", "It did not finish.", T0)
    assert auto_update.notice(state) == {
        "kind": "failed",
        "version": "99.0.0",
        "text": "It did not finish.",
        "at": "2027-01-04T08:00:00+00:00",
    }
    auto_update.dismiss_notice(state)
    assert auto_update.notice(state) is None


# ---------------------------------------------------------------------------
# Stable releases only
# ---------------------------------------------------------------------------


def test_a_stable_release_newer_than_this_one_is_taken():
    plan = auto_update.stable_plan(_manifest("2.35.0"), "windows", "2.34.5")
    assert plan.version == "2.35.0" and plan.sha256 == SHA


@pytest.mark.parametrize("published", ["2.34.5", "2.34.4", "1.0.0"])
def test_nothing_older_or_the_same_is_taken(published):
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.stable_plan(_manifest(published), "windows", "2.34.5")
    assert refused.value.check == "version"


@pytest.mark.parametrize(
    "published", ["2.35.0-rc.1", "2.35.0rc1", "v2.35.0", "2.35", "2.35.0.1", ""]
)
def test_a_version_that_is_not_three_numbers_is_never_taken(published):
    with pytest.raises(app_update.UpdateRefused):
        auto_update.stable_plan(_manifest(published), "windows", "2.34.5")


def test_an_installer_that_sits_in_a_release_candidates_folder_is_never_taken():
    manifest = _manifest(
        "2.35.0",
        windows_installer_url=f"{GH}/v2.35.0-rc.1/SlowBooksPro-Setup-x64.exe",
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.stable_plan(manifest, "windows", "2.34.5")
    assert refused.value.check == "address"


@pytest.mark.parametrize("running", ["2.35.0-rc.1", "2.35.0rc2", "v2.35.0-rc.3"])
def test_a_computer_on_a_release_candidate_takes_the_release_it_is_for(running):
    assert auto_update.stable_plan(_manifest("2.35.0"), "windows", running).version == (
        "2.35.0"
    )
    assert auto_update.stable_plan(_manifest("2.35.1"), "windows", running).version == (
        "2.35.1"
    )


def test_a_computer_on_a_release_candidate_takes_nothing_older():
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.stable_plan(_manifest("2.34.6"), "windows", "2.35.0-rc.1")
    assert refused.value.check == "version"


def test_a_running_version_that_cannot_be_read_takes_nothing():
    with pytest.raises(app_update.UpdateRefused):
        auto_update.stable_plan(_manifest("2.35.0"), "windows", "dev")


@pytest.mark.parametrize(
    "version, running, answer",
    [
        ("2.35.0", "2.34.5", True),
        ("2.34.5", "2.34.5", False),
        ("2.34.4", "2.34.5", False),
        ("2.35.0", "2.35.0-rc.1", True),
        ("2.34.9", "2.35.0-rc.1", False),
        ("2.35.0-rc.2", "2.34.5", False),
        ("", "2.34.5", False),
        ("2.35.0", "", False),
    ],
)
def test_takes(version, running, answer):
    assert auto_update.takes(version, running) is answer


# ---------------------------------------------------------------------------
# Three days from when this install first saw it
# ---------------------------------------------------------------------------


def test_the_wait_counts_from_the_first_time_this_install_saw_the_version():
    state = auto_update.new_state()
    assert auto_update.note_seen(state, "99.0.0", T0) == T0
    # seeing it again later does not move the start
    assert auto_update.note_seen(state, "99.0.0", T0 + timedelta(days=2)) == T0
    assert not auto_update.waited(state, "99.0.0", T0 + timedelta(days=3, seconds=-1))
    assert auto_update.waited(state, "99.0.0", T0 + timedelta(days=3))
    assert auto_update.ready_at(state, "99.0.0") == T0 + timedelta(days=3)


def test_a_version_never_seen_has_not_waited():
    assert not auto_update.waited(auto_update.new_state(), "99.0.0", T0)


def test_a_newer_version_starts_its_own_wait_and_the_older_one_is_forgotten():
    state = auto_update.new_state()
    auto_update.note_seen(state, "99.0.0", T0)
    later = T0 + timedelta(days=2)
    auto_update.note_seen(state, "99.0.1", later)
    assert state["first_seen"] == {"99.0.1": "2027-01-06T08:00:00+00:00"}
    assert not auto_update.waited(state, "99.0.1", T0 + timedelta(days=4))
    assert auto_update.waited(state, "99.0.1", later + timedelta(days=3))


def test_a_clock_set_back_starts_the_wait_again_and_never_shortens_it():
    state = auto_update.new_state()
    auto_update.note_seen(state, "99.0.0", T0)
    earlier = T0 - timedelta(days=30)
    assert auto_update.note_seen(state, "99.0.0", earlier) == earlier
    assert not auto_update.waited(state, "99.0.0", earlier + timedelta(days=2))


def test_a_clock_set_forward_ends_the_wait_and_nothing_else():
    state = auto_update.new_state()
    auto_update.note_seen(state, "99.0.0", T0)
    assert auto_update.next_step(state, "99.0.0", T0 + timedelta(days=400)) == (
        "download"
    )


# ---------------------------------------------------------------------------
# What the rules allow
# ---------------------------------------------------------------------------


def test_the_steps_in_order():
    state = auto_update.new_state()
    assert auto_update.next_step(state, "99.0.0", T0) == "wait"
    after = T0 + timedelta(days=3)
    assert auto_update.next_step(state, "99.0.0", after) == "download"
    state["staged"] = {"version": "99.0.0"}
    assert auto_update.next_step(state, "99.0.0", after) == "ready"


def test_a_staged_file_for_another_version_is_not_ready():
    state = auto_update.new_state()
    auto_update.note_seen(state, "99.0.1", T0)
    state["staged"] = {"version": "99.0.0"}
    assert auto_update.next_step(state, "99.0.1", T0 + timedelta(days=3)) == "download"


def test_a_version_whose_install_failed_is_never_tried_again():
    state = auto_update.new_state()
    auto_update.note_seen(state, "99.0.0", T0)
    auto_update.mark_failed(state, "99.0.0", "the installer did not finish", T0)
    for days in (0, 3, 30, 3000):
        assert (
            auto_update.next_step(state, "99.0.0", T0 + timedelta(days=days))
            == "failed-before"
        )
    # the next version is its own
    assert auto_update.next_step(state, "99.0.1", T0) == "wait"
    assert auto_update.has_failed(state, "99.0.0")


def test_a_download_is_tried_on_three_nights_then_given_up():
    state = auto_update.new_state()
    assert auto_update.note_download_failure(state, "99.0.0", "2027-01-04") is False
    # the same night again is the same night
    assert auto_update.note_download_failure(state, "99.0.0", "2027-01-04") is False
    assert auto_update.note_download_failure(state, "99.0.0", "2027-01-05") is False
    assert not auto_update.download_given_up(state, "99.0.0")
    assert auto_update.note_download_failure(state, "99.0.0", "2027-01-06") is True
    assert auto_update.download_given_up(state, "99.0.0")
    assert auto_update.next_step(state, "99.0.0", T0 + timedelta(days=9)) == "gave-up"


def test_the_three_nights_are_counted_for_each_version():
    state = auto_update.new_state()
    for night in ("2027-01-04", "2027-01-05"):
        auto_update.note_download_failure(state, "99.0.0", night)
    assert auto_update.note_download_failure(state, "99.0.1", "2027-01-06") is False
    assert state["download"]["nights"] == ["2027-01-06"]
    assert not auto_update.download_given_up(state, "99.0.0")


def test_clearing_the_download_failures_lets_it_try_again():
    state = auto_update.new_state()
    for night in ("2027-01-04", "2027-01-05", "2027-01-06"):
        auto_update.note_download_failure(state, "99.0.0", night)
    auto_update.clear_download_failures(state)
    assert not auto_update.download_given_up(state, "99.0.0")


# ---------------------------------------------------------------------------
# The window and the quiet server
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "clock, hour, night",
    [
        ("2027-01-05 01:59", 2, None),
        ("2027-01-05 02:00", 2, "2027-01-05"),
        ("2027-01-05 05:59", 2, "2027-01-05"),
        ("2027-01-05 06:00", 2, None),
        ("2027-01-05 23:30", 23, "2027-01-05"),
        # past midnight, still the evening's window
        ("2027-01-06 02:59", 23, "2027-01-05"),
        ("2027-01-06 03:00", 23, None),
        ("2027-01-05 00:00", 0, "2027-01-05"),
    ],
)
def test_the_window_is_four_hours_after_the_chosen_hour(clock, hour, night):
    now = datetime.strptime(clock, "%Y-%m-%d %H:%M")
    assert auto_update.window_night(now, hour) == night


def test_quiet_is_nothing_in_flight_and_fifteen_minutes_without_a_signed_in_request():
    assert auto_update.is_quiet(0, 15 * 60) is True
    assert auto_update.is_quiet(0, 15 * 60 - 1) is False
    assert auto_update.is_quiet(1, 86400) is False
    assert auto_update.is_quiet(0, None) is True


def test_a_night_is_used_once():
    state = auto_update.new_state()
    assert not auto_update.night_done(state, "2027-01-05")
    auto_update.note_night(state, "2027-01-05", busy=False)
    assert auto_update.night_done(state, "2027-01-05")
    assert not auto_update.night_done(state, "2027-01-06")
    assert not auto_update.night_done(state, "")


def test_seven_busy_nights_in_a_row_are_worth_a_notice():
    state = auto_update.new_state()
    told = [
        auto_update.note_night(state, f"2027-01-{day:02d}", busy=True)
        for day in range(1, 8)
    ]
    assert told == [False] * 6 + [True]
    # a night that was not busy starts the count again
    assert auto_update.note_night(state, "2027-01-08", busy=False) is False
    assert state["busy_nights"] == 0


def test_the_same_night_is_not_counted_twice():
    state = auto_update.new_state()
    auto_update.note_night(state, "2027-01-05", busy=True)
    auto_update.note_night(state, "2027-01-05", busy=True)
    assert state["busy_nights"] == 1


def test_an_install_that_never_reported_back_is_lost_after_six_hours():
    state = auto_update.new_state()
    assert not auto_update.pending_lost(state, T0)
    state["pending"] = {"to_version": "99.0.0", "started_at": T0.isoformat()}
    assert not auto_update.pending_lost(state, T0 + timedelta(hours=5, minutes=59))
    assert auto_update.pending_lost(state, T0 + timedelta(hours=6))
    # a clock set back past its start is not six hours gone; the six hours
    # count again from the clock as it now is, so it is not waited on for ever
    back = T0 - timedelta(days=1)
    assert not auto_update.pending_lost(state, back)
    assert state["pending"]["started_at"] == auto_update._iso(back)
    assert not auto_update.pending_lost(state, back + timedelta(hours=5))
    assert auto_update.pending_lost(state, back + timedelta(hours=6))


# ---------------------------------------------------------------------------
# Staging: verify, then keep
# ---------------------------------------------------------------------------


def test_a_verified_installer_is_kept_under_its_fixed_name(tmp_path):
    stage = tmp_path / "home" / "updates"
    state = auto_update.new_state()
    steps = _Steps()
    kept = auto_update.stage_installer(
        _plan(), stage, state, T0, fetch_file=steps.fetch_file, check=steps.check
    )
    assert kept == stage / "SlowBooksPro-Setup-x64.exe"
    assert kept.read_bytes() == BYTES
    # verified where it was downloaded, before it took the fixed name
    assert steps.checked[0].parent.name.startswith("incoming-")
    assert [p.name for p in stage.iterdir()] == ["SlowBooksPro-Setup-x64.exe"]
    assert state["staged"] == {
        "version": "99.0.0",
        "sha256": SHA,
        "url": f"{GH}/v99.0.0/SlowBooksPro-Setup-x64.exe",
        "plat": "windows",
        "size": len(BYTES),
        "at": "2027-01-04T08:00:00+00:00",
        "confirmed_at": "2027-01-04T08:00:00+00:00",
    }


def test_the_staging_folder_and_file_are_this_accounts_only(tmp_path):
    stage = tmp_path / "updates"
    stage.mkdir(mode=0o777)
    os.chmod(stage, 0o777)
    steps = _Steps()
    kept = auto_update.stage_installer(
        _plan(plat="macos"),
        stage,
        auto_update.new_state(),
        T0,
        fetch_file=steps.fetch_file,
        check=steps.check,
    )
    assert Path(kept).is_file() and Path(kept).parent == stage
    if os.name == "posix":
        # Windows keeps access in the folder's list, not in mode bits
        assert (os.stat(stage).st_mode & 0o777) == 0o700
        assert (os.stat(kept).st_mode & 0o777) == 0o600


@pytest.mark.parametrize(
    "steps",
    [
        _Steps(fail_download=app_update.UpdateRefused("download", "cut short")),
        _Steps(fail_check=app_update.UpdateRefused("signer", "not ours")),
        _Steps(body=b"another file"),  # the SHA-256 does not match
    ],
)
def test_a_download_that_fails_any_check_leaves_nothing_staged(tmp_path, steps):
    stage = tmp_path / "updates"
    state = auto_update.new_state()
    with pytest.raises(app_update.UpdateRefused):
        auto_update.stage_installer(
            _plan(), stage, state, T0, fetch_file=steps.fetch_file, check=steps.check
        )
    assert list(stage.iterdir()) == []
    assert state["staged"] == {}


def test_staging_replaces_what_was_staged_before(tmp_path):
    stage = tmp_path / "updates"
    state = auto_update.new_state()
    steps = _Steps()
    auto_update.stage_installer(
        _plan("99.0.0"),
        stage,
        state,
        T0,
        fetch_file=steps.fetch_file,
        check=steps.check,
    )
    (stage / "incoming-leftover").mkdir()
    auto_update.stage_installer(
        _plan("99.0.1"),
        stage,
        state,
        T0,
        fetch_file=steps.fetch_file,
        check=steps.check,
    )
    assert state["staged"]["version"] == "99.0.1"
    assert [p.name for p in stage.iterdir()] == ["SlowBooksPro-Setup-x64.exe"]


def test_a_staging_folder_that_is_a_link_is_refused(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    stage = tmp_path / "updates"
    _link(stage, elsewhere, folder=True)
    steps = _Steps()
    with pytest.raises(app_update.UpdateRefused):
        auto_update.stage_installer(
            _plan(),
            stage,
            auto_update.new_state(),
            T0,
            fetch_file=steps.fetch_file,
            check=steps.check,
        )
    assert list(elsewhere.iterdir()) == []


def test_the_servers_own_step_makes_the_folder(tmp_path):
    made = []

    def make_private(path):
        made.append(path)
        path.mkdir(parents=True)

    steps = _Steps()
    auto_update.stage_installer(
        _plan(),
        tmp_path / "updates",
        auto_update.new_state(),
        T0,
        fetch_file=steps.fetch_file,
        check=steps.check,
        make_private=make_private,
    )
    assert made == [tmp_path / "updates"]


# ---------------------------------------------------------------------------
# Verified again immediately before it is used
# ---------------------------------------------------------------------------


def _staged(tmp_path, version="99.0.0", running="2.34.5"):
    stage = tmp_path / "updates"
    state = auto_update.new_state()
    steps = _Steps()
    plan = _plan(version, running=running)
    auto_update.stage_installer(
        plan, stage, state, T0, fetch_file=steps.fetch_file, check=steps.check
    )
    return stage, state


def test_the_staged_file_is_checked_again_before_use(tmp_path):
    stage, state = _staged(tmp_path)
    steps = _Steps()
    path = auto_update.reverify_staged(
        stage, state, _plan(), check=steps.check, running="2.34.5"
    )
    assert path == stage / "SlowBooksPro-Setup-x64.exe"
    assert steps.checked == [path]
    assert state["staged"]["version"] == "99.0.0"


def test_a_staged_file_that_was_swapped_is_removed_and_never_used(tmp_path):
    stage, state = _staged(tmp_path)
    (stage / "SlowBooksPro-Setup-x64.exe").write_bytes(b"x" * len(BYTES))
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.reverify_staged(
            stage, state, _plan(), check=_Steps().check, running="2.34.5"
        )
    assert refused.value.check == "staged"
    assert not (stage / "SlowBooksPro-Setup-x64.exe").exists()
    assert state["staged"] == {}


def test_a_staged_file_of_another_size_is_refused_before_it_is_read(tmp_path):
    stage, state = _staged(tmp_path)
    (stage / "SlowBooksPro-Setup-x64.exe").write_bytes(b"short")
    steps = _Steps()
    with pytest.raises(app_update.UpdateRefused):
        auto_update.reverify_staged(
            stage, state, _plan(), check=steps.check, running="2.34.5"
        )
    assert steps.checked == []


def test_a_staged_file_that_became_a_link_is_refused(tmp_path):
    stage, state = _staged(tmp_path)
    real = tmp_path / "real.exe"
    real.write_bytes(BYTES)
    staged = stage / "SlowBooksPro-Setup-x64.exe"
    staged.unlink()
    _link(staged, real)
    steps = _Steps()
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.reverify_staged(
            stage, state, _plan(), check=steps.check, running="2.34.5"
        )
    assert refused.value.check == "staged" and steps.checked == []
    assert real.exists()


def test_a_staged_file_that_is_gone_is_refused(tmp_path):
    stage, state = _staged(tmp_path)
    (stage / "SlowBooksPro-Setup-x64.exe").unlink()
    with pytest.raises(app_update.UpdateRefused):
        auto_update.reverify_staged(
            stage, state, _plan(), check=_Steps().check, running="2.34.5"
        )


def test_a_signature_that_no_longer_passes_removes_the_staged_file(tmp_path):
    stage, state = _staged(tmp_path)
    steps = _Steps(fail_check=app_update.UpdateRefused("signature", "Revoked."))
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.reverify_staged(
            stage, state, _plan(), check=steps.check, running="2.34.5"
        )
    assert refused.value.check == "staged" and "Revoked." in refused.value.sentence
    assert list(stage.iterdir()) == []


def test_a_published_checksum_that_changed_since_staging_is_refused(tmp_path):
    stage, state = _staged(tmp_path)
    changed = app_update.Plan(
        version="99.0.0", url=_plan().url, sha256="0" * 64, plat="windows"
    )
    with pytest.raises(app_update.UpdateRefused):
        auto_update.reverify_staged(
            stage, state, changed, check=_Steps().check, running="2.34.5"
        )
    assert state["staged"] == {}


def test_a_staged_version_is_never_older_than_the_running_one(tmp_path):
    """The kept record is a file; one edited to name an old version (with a
    genuine old installer beside it) is refused whatever its signature."""
    stage, state = _staged(tmp_path, "2.0.0", running="1.0.0")
    steps = _Steps()
    kept = auto_update.staged_plan(state)
    assert kept.version == "2.0.0"
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.reverify_staged(
            stage, state, kept, check=steps.check, running="2.34.5"
        )
    assert refused.value.check == "staged" and steps.checked == []


@pytest.mark.parametrize(
    "change",
    [
        {"version": "99.0.0-rc.1"},
        {"sha256": "ABC"},
        {"sha256": 5},
        {"plat": "linux"},
        {"url": "https://example.invalid/SlowBooksPro-Setup-x64.exe"},
        {"url": f"{GH}/v98.0.0/SlowBooksPro-Setup-x64.exe"},
        {"url": f"{GH}/v99.0.0-rc.1/SlowBooksPro-Setup-x64.exe"},
    ],
)
def test_a_kept_record_that_does_not_read_as_a_plan_is_no_plan(tmp_path, change):
    stage, state = _staged(tmp_path)
    state["staged"].update(change)
    assert auto_update.staged_plan(state) is None
    with pytest.raises(app_update.UpdateRefused):
        auto_update.reverify_staged(
            stage, state, _plan(), check=_Steps().check, running="2.34.5"
        )


def test_the_kept_record_reads_back_as_the_plan_it_was_staged_for(tmp_path):
    _stage, state = _staged(tmp_path)
    assert auto_update.staged_plan(state) == _plan()


def test_discarding_leaves_other_files_alone(tmp_path):
    stage, state = _staged(tmp_path)
    (stage / "install.log").write_text("kept", encoding="utf-8")
    auto_update.discard_staged(stage, state)
    assert [p.name for p in stage.iterdir()] == ["install.log"]


# ---------------------------------------------------------------------------
# Nothing here picks an address or reads the environment for one
# ---------------------------------------------------------------------------


def test_the_rules_module_names_no_address_and_runs_nothing():
    source = (Path(auto_update.__file__)).read_text("utf-8")
    assert "http://" not in source and "https://" not in source
    assert "subprocess" not in source and "os.system" not in source
    assert "startfile" not in source
