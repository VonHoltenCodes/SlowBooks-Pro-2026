"""Automatic updates (#1991): the desktop app on Windows and macOS.

What the launcher does with no server running (auto_update_desktop.Closed)
and the background download (Stager) run here with a clock and stand-ins
for the installer, the held file, the question, the disk image and the
verifier. No installer and no disk image has been run or opened here.
"""

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services import (
    app_update,
    auto_update,
    auto_update_desktop,
    auto_update_host,
)
from tests.test_auto_update_1991 import BYTES, SHA, _manifest, _Steps

ROOT = Path(__file__).resolve().parents[1]
RUNNING = "2.34.5"
NEW = "99.0.0"
NOW = datetime(2027, 1, 11, 17, 30, tzinfo=timezone.utc)


class _Process:
    def __init__(self, code=0, hangs=False):
        self.code = code
        self.hangs = hangs

    def wait(self, timeout=None):
        if self.hangs:
            raise TimeoutError
        return self.code


class _Held:
    def __init__(self, log):
        self.log = log

    def close(self):
        self.log.append("let-go")


class _Desk:
    def __init__(self, tmp_path, mode="at-close", plat="windows"):
        self.install = auto_update_host.Install(
            "desktop", mode, "", auto_update.Places(tmp_path / "SlowBooksPro")
        )
        self.places = self.install.places
        self.places.home.mkdir()
        self.plat = plat
        self.now = NOW
        self.steps = _Steps()
        self.log = []
        self.started = []
        self.process = _Process(0)
        self.start_error = None
        self.answer = True
        self.asked = []
        self.told = []
        self.opened = []
        self.backup_results = [{"company": "harbor.db", "made": "harbor_x.db"}]
        self.audited = []
        self.backup_skips = []
        # the published list, as the launcher is answered when it asks
        self.manifest = _manifest(NEW)
        self.list_error = None
        self.list_asked = 0

    def fetch(self):
        self.list_asked += 1
        if self.list_error:
            raise self.list_error
        return self.manifest

    def clock(self):
        return self.now

    def check(self, path, plan):
        self.log.append("check")
        self.steps.check(path, plan)

    def hold(self, path):
        self.log.append("hold")
        return _Held(self.log)

    def backups(self, already=frozenset()):
        self.log.append("backup")
        self.backup_skips.append(already)
        return self.backup_results

    def start_installer(self, path, arguments):
        self.log.append("run")
        # the record of the install is on disk before the installer starts
        assert auto_update.load_state(self.places.state)["pending"]["to_version"]
        if self.start_error:
            raise self.start_error
        self.started.append((path, arguments))
        return self.process

    def ask(self, text):
        self.log.append("ask")
        self.asked.append(text)
        return self.answer

    def open_image(self, path):
        self.log.append("open")
        self.opened.append(path)

    def audit(self, entry, from_version):
        self.audited.append((entry["step"], entry["result"]))
        return 1

    def on(self):
        auto_update.save_settings(
            self.places.settings, True, 2, "pat", self.now - timedelta(days=30)
        )

    def state(self):
        return auto_update.load_state(self.places.state)

    def stage(self, version=NEW, seen_days_ago=4):
        plan = auto_update.stable_plan(_manifest(version), self.plat, RUNNING)
        state = self.state()
        state["first_seen"][version] = auto_update._iso(
            self.now - timedelta(days=seen_days_ago)
        )
        auto_update.stage_installer(
            plan,
            self.places.stage,
            state,
            self.now,
            fetch_file=self.steps.fetch_file,
            check=self.steps.check,
        )
        auto_update.save_state(self.places.state, state)
        return auto_update.staged_path(self.places.stage, self.plat)

    def closed(self, when="close", running=RUNNING):
        return auto_update_desktop.Closed(
            self.install,
            clock=self.clock,
            backups=self.backups,
            start_installer=self.start_installer,
            hold=self.hold if self.plat == "windows" else None,
            ask=self.ask,
            open_image=self.open_image,
            tell=self.told.append,
            check=self.check,
            fetch=self.fetch,
            running=running,
        ).run(when)

    def stager(self, manifest=None, running=RUNNING):
        return auto_update_desktop.Stager(
            self.install,
            clock=self.clock,
            plat=self.plat,
            fetch=lambda: manifest if manifest is not None else _manifest(NEW),
            fetch_file=self.steps.fetch_file,
            check=self.steps.check,
            audit=self.audit,
            running=running,
        )


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    return d


# ---------------------------------------------------------------------------
# Windows, installed for one person: at close
# ---------------------------------------------------------------------------


def test_off_by_default_the_close_does_nothing(tmp_path):
    d = _Desk(tmp_path)
    d.stage()
    assert d.closed() == "off"
    assert d.log == []


def test_nothing_staged_nothing_happens(desk):
    assert desk.closed() == "nothing"
    assert desk.log == []


def test_a_per_user_install_runs_silently_at_close(desk):
    staged = desk.stage()
    assert desk.closed("close") == "installing"
    # held, then checked, then backed up, then run, and held until the end
    assert desk.log == ["hold", "check", "backup", "run", "let-go"]
    path, arguments = desk.started[0]
    assert path == staged
    assert arguments == (
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CURRENTUSER",
        f"/LOG={desk.places.stage / 'install.log'}",
    )
    assert desk.asked == []
    pending = desk.state()["pending"]
    assert (pending["to_version"], pending["from_version"]) == (NEW, RUNNING)
    assert pending["when"] == "close"


def test_a_close_that_was_missed_installs_at_the_next_start_and_reopens(desk):
    desk.stage()
    assert desk.closed("start") == "installing"
    assert desk.started[0][1][-1] == "/RELAUNCH"
    assert "/CURRENTUSER" in desk.started[0][1]


def test_the_switches_are_fixed():
    log = Path("C:/Users/pat/AppData/Local/SlowBooksPro/updates/install.log")
    per_user = auto_update_desktop.installer_arguments("at-close", log, False)
    everyone = auto_update_desktop.installer_arguments("at-close-ask", log, True)
    assert per_user[:4] == (
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CURRENTUSER",
    )
    assert everyone[:4] == (
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/ALLUSERS",
    )
    assert everyone[4:] == (f"/LOG={log}", "/RELAUNCH")
    assert len(per_user) == 5


def test_nothing_is_installed_before_the_three_days(desk):
    desk.stage(seen_days_ago=1)
    assert desk.closed() == "wait"
    assert desk.log == []


@pytest.mark.parametrize("other", [b"something else " * 500, b"x" * len(BYTES)])
def test_a_swapped_staged_file_is_never_run(desk, other):
    staged = desk.stage()
    staged.chmod(0o600)
    staged.write_bytes(other)
    assert desk.closed() == "staged-refused"
    assert desk.log[0] == "hold" and desk.log[-1] == "let-go"
    assert "run" not in desk.log and "backup" not in desk.log
    assert not staged.exists() and not desk.started
    state = desk.state()
    assert state["staged"] == {} and state["pending"] == {}
    assert state["attempts"][-1]["step"] == "verify"
    assert state["attempts"][-1]["audited"] is False


def test_a_company_file_that_cannot_be_copied_stops_the_install(desk):
    desk.stage()
    desk.backup_results = [
        {"company": "harbor.db", "failed": "its file could not be copied"}
    ]
    assert desk.closed() == "backup-failed"
    assert "run" not in desk.log and desk.state()["pending"] == {}


def test_a_version_that_failed_to_install_is_never_run_again(desk):
    staged = desk.stage()
    state = desk.state()
    auto_update.mark_failed(state, NEW, "the installer did not finish", NOW)
    auto_update.save_state(desk.places.state, state)
    assert desk.closed() == "failed-before"
    assert desk.log == [] and not staged.exists()


def test_a_staged_version_that_is_not_newer_is_discarded(desk):
    staged = desk.stage()
    assert desk.closed(running=NEW) == "nothing"
    assert not staged.exists() and desk.log == []


def test_no_second_install_while_one_is_unresolved(desk):
    desk.stage()
    assert desk.closed() == "installing"
    desk.log.clear()
    assert desk.closed("start") == "pending"
    assert desk.log == []


def test_an_installer_that_could_not_be_started_leaves_nothing_pending(desk):
    desk.stage()
    desk.start_error = OSError("no")
    assert desk.closed() == "start-failed"
    assert desk.state()["pending"] == {}
    assert desk.log[-1] == "let-go"


def test_an_installer_still_running_after_the_wait_is_left_to_the_next_start(desk):
    desk.stage()
    desk.process = _Process(hangs=True)
    assert desk.closed() == "installing"
    assert "exit_code" not in desk.state()["pending"]


# ---------------------------------------------------------------------------
# Windows, installed for everyone: prepared, and the person is asked
# ---------------------------------------------------------------------------


@pytest.fixture
def everyone(tmp_path):
    d = _Desk(tmp_path, mode="at-close-ask")
    d.on()
    return d


def test_an_all_users_install_asks_first(everyone):
    everyone.stage()
    assert everyone.closed() == "installing"
    assert everyone.log == ["hold", "check", "ask", "backup", "run", "let-go"]
    assert "/ALLUSERS" in everyone.started[0][1]
    assert "Windows will ask for an administrator's permission" in everyone.asked[0]
    assert NEW in everyone.asked[0]


def test_not_now_is_asked_again_tomorrow_not_at_every_close(everyone):
    everyone.stage()
    everyone.answer = False
    assert everyone.closed() == "declined"
    assert not everyone.started and "backup" not in everyone.log
    assert everyone.closed("start") == "asked-today"
    assert len(everyone.asked) == 1
    everyone.now += timedelta(days=1)
    everyone.answer = True
    assert everyone.closed() == "installing"


def test_a_declined_permission_prompt_is_a_failed_install(everyone):
    everyone.stage()
    everyone.process = _Process(code=5)
    assert everyone.closed("start") == "not-installed"
    assert everyone.state()["pending"]["exit_code"] == 5
    # the server inside the app, starting next, says so and never retries
    out = auto_update_desktop.resolve(
        everyone.install,
        NOW + timedelta(seconds=20),
        running=RUNNING,
        audit=everyone.audit,
    )
    assert out == "failed"
    state = everyone.state()
    assert auto_update.has_failed(state, NEW)
    notice = auto_update.notice(state)
    assert notice["text"].startswith(
        f"SlowBooks Pro tried to update itself to version {NEW} and did not. "
        "The installer ended without installing (exit code 5)."
    )


# ---------------------------------------------------------------------------
# The server inside the app: how it ended
# ---------------------------------------------------------------------------


def test_the_new_version_says_it_was_installed(desk):
    desk.stage()
    assert desk.closed() == "installing"
    out = auto_update_desktop.resolve(
        desk.install, NOW + timedelta(minutes=1), running=NEW, audit=desk.audit
    )
    assert out == "installed"
    notice = auto_update.notice(desk.state())
    assert notice["text"] == (
        f"SlowBooks Pro updated itself from version {RUNNING} to version {NEW}. "
        "A backup of every company was made first."
    )
    assert desk.audited == [("install", "installed")]


def test_an_install_started_a_moment_ago_is_not_called_failed_yet(desk):
    desk.stage()
    assert desk.closed() == "installing"
    before = desk.places.state.read_bytes()
    out = auto_update_desktop.resolve(
        desk.install, NOW + timedelta(minutes=2), running=RUNNING, audit=desk.audit
    )
    assert out == "waiting"
    assert desk.places.state.read_bytes() == before


def test_the_old_version_still_running_later_is_a_failed_install(desk):
    desk.stage()
    assert desk.closed() == "installing"
    out = auto_update_desktop.resolve(
        desk.install, NOW + timedelta(minutes=30), running=RUNNING, audit=desk.audit
    )
    assert out == "failed"
    assert auto_update.has_failed(desk.state(), NEW)
    # and it is not installed again at the next close
    desk.stage()
    assert desk.closed() == "failed-before"


def test_what_the_launcher_did_is_written_to_the_audit_log_by_the_server(desk):
    desk.stage()
    assert desk.closed() == "installing"
    assert auto_update_desktop.flush_audit(desk.install, audit=desk.audit) == 2
    assert desk.audited == [("backup", "made"), ("install", "started")]
    # once
    assert auto_update_desktop.flush_audit(desk.install, audit=desk.audit) == 0


# ---------------------------------------------------------------------------
# The background download
# ---------------------------------------------------------------------------


def test_the_download_waits_three_days_then_stages(desk):
    stager = desk.stager()
    assert stager.tick() == "wait"
    assert not desk.places.stage.exists()
    desk.now += timedelta(days=3, minutes=1)
    assert stager.tick() == "staged"
    staged = auto_update.staged_path(desk.places.stage, "windows")
    assert staged.read_bytes() == BYTES
    assert desk.state()["staged"]["sha256"] == SHA
    assert desk.audited == [("download", "staged")]
    assert stager.tick() == "ready"


def test_off_means_the_manifest_is_never_asked_for(tmp_path):
    d = _Desk(tmp_path)
    asked = []
    stager = auto_update_desktop.Stager(
        d.install, clock=d.clock, plat="windows", fetch=lambda: asked.append(1)
    )
    assert stager.tick() == "off" and asked == []


def test_a_pre_release_is_never_downloaded(desk):
    stager = desk.stager(manifest=_manifest("99.0.0-rc.2"))
    desk.now += timedelta(days=9)
    assert stager.tick() == "current"
    assert not desk.places.stage.exists()


def test_a_failed_download_is_tried_once_a_day_three_days_then_a_notice(desk):
    desk.steps = _Steps(
        fail_download=app_update.UpdateRefused("download", "It did not finish.")
    )
    state = desk.state()
    state["first_seen"][NEW] = auto_update._iso(NOW - timedelta(days=5))
    auto_update.save_state(desk.places.state, state)
    stager = desk.stager()
    for day in range(3):
        assert stager.tick() == "download-failed"
        assert stager.tick() == ("gave-up" if day == 2 else "tried-today")
        desk.now += timedelta(days=1)
    assert stager.tick() == "gave-up"
    notice = auto_update.notice(desk.state())
    assert notice["kind"] == "download" and "3 days" in notice["text"]


def test_nothing_is_downloaded_while_an_install_is_unresolved(desk):
    desk.stage()
    assert desk.closed() == "installing"
    assert desk.stager().tick() == "pending"


# ---------------------------------------------------------------------------
# The copy of every company file
# ---------------------------------------------------------------------------


def _books(path, rows=3):
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE t (n INTEGER)")
        conn.executemany("INSERT INTO t VALUES (?)", [(n,) for n in range(rows)])
    return path


def test_a_company_file_is_copied_under_a_backups_name(tmp_path):
    from app.services import backup_service

    source = _books(tmp_path / "Harbor Light Bakery.db")
    folder = tmp_path / "backups"
    out = auto_update_desktop.copy_company_file(
        source, folder, datetime(2027, 1, 11, 17, 30, 5)
    )
    assert out == {
        "company": "Harbor Light Bakery.db",
        "made": "harbor-light-bakery_20270111_173005-before-update.db",
    }
    copy = folder / out["made"]
    assert copy.read_bytes() == source.read_bytes()
    assert backup_service.parse_backup_name(out["made"])["tag"] == "before-update"
    assert [p.name for p in folder.iterdir()] == [out["made"]]  # nothing part-way
    # a second in the same second does not overwrite the first
    again = auto_update_desktop.copy_company_file(
        source, folder, datetime(2027, 1, 11, 17, 30, 5)
    )
    assert again["made"].endswith("-before-update-2.db")


def test_a_file_with_changes_still_in_its_journal_is_copied_through_sqlite(tmp_path):
    source = tmp_path / "harbor.db"
    writer = sqlite3.connect(source)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE t (n INTEGER)")
    writer.execute("INSERT INTO t VALUES (7)")
    writer.commit()
    try:
        assert (tmp_path / "harbor.db-wal").stat().st_size > 0
        out = auto_update_desktop.copy_company_file(source, tmp_path / "backups")
        assert "made" in out, out
    finally:
        writer.close()
    with sqlite3.connect(tmp_path / "backups" / out["made"]) as conn:
        assert conn.execute("SELECT n FROM t").fetchall() == [(7,)]


def test_a_file_that_is_not_there_is_skipped_not_failed(tmp_path):
    out = auto_update_desktop.copy_company_file(tmp_path / "gone.db", tmp_path / "b")
    assert out == {"company": "gone.db", "skipped": "its file is not there"}


# ---------------------------------------------------------------------------
# The launcher and the installer
# ---------------------------------------------------------------------------


def test_the_launcher_runs_it_with_no_server_running():
    text = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    main = text[text.index("def main() -> int:") :]
    start = main.index('if _automatic_update("start"):')
    window = main.index("code = run_window(port, log_fh)")
    close = main.index('_automatic_update("close")')
    assert main.index("take_app_lock(get_data_dir())") < start < window < close
    # run_window stops the company's server (and its backup at close) first
    body = text[text.index("def run_window(") : text.index("def _lan_addresses")]
    assert "api._stop_for_close()" in body


def test_the_installer_reopens_the_app_only_when_asked():
    iss = (ROOT / "packaging" / "windows" / "SlowBooksPro.iss").read_text(
        encoding="utf-8"
    )
    assert "Check: WantsRelaunch and not ServerTaskExists" in iss
    assert "CompareText(ParamStr(I), '/RELAUNCH') = 0" in iss
    assert auto_update_desktop.RELAUNCH == "/RELAUNCH"


def test_the_server_inside_the_app_starts_the_background_check():
    text = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "_auto_update_desktop.start()" in text
    auto_update_host.forget()
    assert auto_update_desktop.start() is False  # not the desktop app here
    auto_update_host.forget()


# ---------------------------------------------------------------------------
# macOS: prepared and opened; the person drags it over
# ---------------------------------------------------------------------------


@pytest.fixture
def mac(tmp_path):
    d = _Desk(tmp_path, mode="mac-prepare", plat="macos")
    d.on()
    return d


def test_the_disk_image_is_staged_for_this_account_only(mac):
    import stat

    mac.now -= timedelta(days=4)
    stager = mac.stager()
    assert stager.tick() == "wait"
    mac.now += timedelta(days=4)
    assert stager.tick() == "staged"
    staged = auto_update.staged_path(mac.places.stage, "macos")
    assert staged.name == app_update.INSTALLER_NAMES["macos"]
    assert staged.parent == mac.places.stage and staged.is_file()
    assert not staged.is_symlink() and not mac.places.stage.is_symlink()
    if os.name == "posix":
        # macOS (and this test on Linux): the folder and the file are this
        # account's alone
        assert stat.S_IMODE(mac.places.stage.stat().st_mode) == 0o700
        assert stat.S_IMODE(staged.stat().st_mode) == 0o600
    else:
        # Windows has no such modes and the code sets none: the desktop's
        # folder is the person's own profile folder, as Windows made it
        assert auto_update.ensure_stage_dir(mac.places.stage) is None


def test_at_close_the_disk_image_is_checked_again_and_opened(mac):
    staged = mac.stage()
    assert mac.closed("close") == "offered"
    assert mac.log == ["check", "backup", "open"]
    assert mac.opened == [staged]
    assert mac.started == [] and mac.asked == []  # nothing is installed for them
    assert mac.told == [
        f"SlowBooks Pro {NEW} is downloaded and checked. Its disk image is open: "
        "drag SlowBooks Pro onto the Applications folder and choose Replace. "
        "A copy of every company file was made first."
    ]
    state = mac.state()
    assert state["pending"] == {}  # not an install this app started
    assert state["offered"]["version"] == NEW
    assert staged.exists()


def test_the_disk_image_is_never_opened_as_the_app_is_opening(mac):
    mac.stage()
    assert mac.closed("start") == "at-close"
    assert mac.log == []


def test_it_is_offered_once_a_day_until_the_new_version_runs(mac):
    mac.stage()
    assert mac.closed() == "offered"
    assert mac.closed() == "asked-today"
    assert len(mac.opened) == 1
    mac.now += timedelta(days=1)
    assert mac.closed() == "offered"
    assert len(mac.opened) == 2


def test_a_swapped_disk_image_is_never_opened(mac):
    staged = mac.stage()
    staged.chmod(0o600)
    staged.write_bytes(b"x" * len(BYTES))
    assert mac.closed() == "staged-refused"
    assert mac.opened == [] and not staged.exists()


def test_a_disk_image_that_does_not_open_is_tried_another_day(mac):
    mac.stage()

    def refuse(path):
        raise app_update.UpdateRefused("launch", "The installer could not be opened.")

    mac.open_image = refuse
    assert mac.closed() == "open-failed"
    assert mac.told == [] and mac.state()["offered"] == {}


def test_not_dragging_it_over_is_not_a_failed_install(mac):
    mac.stage()
    assert mac.closed() == "offered"
    out = auto_update_desktop.resolve(
        mac.install, NOW + timedelta(days=2), running=RUNNING, audit=mac.audit
    )
    assert out == "nothing"
    state = mac.state()
    assert not auto_update.has_failed(state, NEW) and auto_update.notice(state) is None


def test_once_the_new_version_runs_the_disk_image_is_cleared_away(mac):
    staged = mac.stage()
    assert mac.closed() == "offered"
    out = auto_update_desktop.resolve(
        mac.install, NOW + timedelta(hours=1), running=NEW, audit=mac.audit
    )
    assert out == "installed"
    assert mac.audited == [("install", "installed")]
    state = mac.state()
    assert state["offered"] == {} and state["staged"] == {}
    assert not staged.exists()
    assert mac.closed(running=NEW) == "nothing"


def test_the_launcher_opens_the_disk_image_the_way_update_now_does():
    text = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    body = text[text.index("def _automatic_update(") :]
    body = body[: body.index("\ndef ")]
    assert 'app_update.launch(path, "macos")' in body
    assert 'sys.platform not in ("win32", "darwin")' in body
