"""Automatic updates (#1991): a Server Edition host updates itself overnight.

The night (auto_update_server.Nightly) runs here with a clock, a manifest,
a download, a verifier, a meter, the backups and the hand-over all handed
in; nothing contacts the update address and nothing Windows is called. The
apply script and the task's definition are read as text: neither has run
here (no Windows, no PowerShell on this machine).
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services import (
    app_update,
    auto_update,
    auto_update_host,
    auto_update_server,
    auto_update_windows,
)
from tests.test_auto_update_1991 import BYTES, SHA, _manifest, _Steps
from tests.test_served_companies import served  # noqa: F401  (the fixture)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "windows" / "auto-update-apply.ps1"
RUNNING = "2.34.5"
NEW = "99.0.0"
# a Monday, 02:10 server time, inside the default window
NIGHT = datetime(2027, 1, 11, 2, 10)


class _Meter:
    def __init__(self, in_flight=0, since=3600.0):
        self.flight = in_flight
        self.since = since

    def in_flight(self):
        return self.flight

    def seconds_since_activity(self):
        return self.since


class _World:
    """One server, its clock and everything the night is handed."""

    def __init__(self, tmp_path, *, manifest=None, steps=None):
        self.install = auto_update_host.Install(
            "server", "overnight", "", auto_update.Places(tmp_path / "SlowBooksPro")
        )
        self.places = self.install.places
        self.places.home.mkdir()
        self.local = NIGHT
        self.mono = 1000.0
        self.manifest = manifest if manifest is not None else _manifest(NEW)
        self.fetches = 0
        self.fetch_error = None
        self.steps = steps or _Steps()
        self.meter = _Meter()
        self.backup_results = [{"company": "", "made": "books_20270111_021000.db"}]
        self.backups_made = []
        self.handed = []
        self.handoff_error = None
        self.audited = []
        self.private = []
        self.order = []
        self.night = auto_update_server.Nightly(
            self.install,
            clock=self.utc,
            local_clock=lambda: self.local,
            monotonic=lambda: self.mono,
            meter=self.meter,
            fetch=self.fetch,
            fetch_file=self.steps.fetch_file,
            check=self.check,
            backups=self.backups,
            handoff=self.handoff,
            make_private=self.make_private,
            audit=self.audit,
            running=RUNNING,
        )

    def make_private(self, path):
        # the Windows step creates the folder and checks who may write to it
        path.mkdir(mode=0o700, exist_ok=True)
        self.private.append(path)

    def utc(self):
        return self.local.replace(tzinfo=timezone.utc)

    def fetch(self):
        self.fetches += 1
        if self.fetch_error:
            raise self.fetch_error
        return self.manifest

    def check(self, path, plan):
        self.order.append("check")
        self.steps.check(path, plan)

    def backups(self, version):
        self.order.append("backup")
        self.backups_made.append(version)
        return self.backup_results

    def handoff(self, install, plan, *, now, from_version):
        self.order.append("handoff")
        # the record of the install is on disk before the task is started
        on_disk = auto_update.load_state(self.places.state)["pending"]
        assert on_disk["to_version"] == plan.version
        if self.handoff_error:
            raise self.handoff_error
        self.handed.append((plan, from_version))

    def audit(self, entry, from_version):
        self.audited.append((entry["step"], entry["result"]))
        return 1

    def on(self, hour=2):
        auto_update.save_settings(
            self.places.settings, True, hour, "pat", self.utc() - timedelta(days=30)
        )

    def seen(self, days_ago, version=NEW):
        state = self.state()
        state["first_seen"][version] = auto_update._iso(
            self.utc() - timedelta(days=days_ago)
        )
        auto_update.save_state(self.places.state, state)

    def state(self):
        return auto_update.load_state(self.places.state)

    def later(self, **delta):
        self.local += timedelta(**delta)
        self.mono += timedelta(**delta).total_seconds()

    def tick(self):
        return self.night.tick()


@pytest.fixture
def world(tmp_path):
    w = _World(tmp_path)
    w.on()
    return w


# ---------------------------------------------------------------------------
# The night
# ---------------------------------------------------------------------------


def test_off_by_default_nothing_is_asked_for(tmp_path):
    w = _World(tmp_path)
    assert w.tick() == "off"
    assert w.fetches == 0 and not w.places.stage.exists()
    assert not w.places.state.exists()


def test_outside_the_window_nothing_is_asked_for(world):
    world.local = NIGHT.replace(hour=14)
    assert world.tick() == "outside"
    assert world.fetches == 0
    assert not world.places.state.exists()


def test_a_version_first_seen_tonight_waits_three_days(world):
    assert world.tick() == "wait"
    assert world.state()["first_seen"].keys() == {NEW}
    assert not world.handed and not world.places.stage.exists()
    # and that is tonight's answer: the manifest is not asked for again
    world.later(minutes=1)
    assert world.tick() == "done"
    assert world.fetches == 1


def test_three_days_on_a_quiet_server_installs_in_the_decided_order(world):
    world.seen(4)
    assert world.tick() == "handed-over"
    # verified when staged, verified again before the backups, then handed over
    assert world.order == ["check", "check", "backup", "handoff"]
    plan, from_version = world.handed[0]
    assert (plan.version, plan.sha256, from_version) == (NEW, SHA, RUNNING)
    assert world.backups_made == [NEW]
    state = world.state()
    assert state["pending"]["to_version"] == NEW
    assert state["pending"]["from_version"] == RUNNING
    assert world.audited == [
        ("download", "staged"),
        ("backup", "made"),
        ("install", "started"),
    ]
    staged = auto_update.staged_path(world.places.stage, "windows")
    assert staged.read_bytes() == BYTES
    # both folders were made private before they were used
    assert world.places.home in world.private and world.places.stage in world.private


def test_nothing_more_is_tried_while_an_install_is_under_way(world):
    world.seen(4)
    assert world.tick() == "handed-over"
    world.later(minutes=1)
    assert world.tick() == "pending"
    assert len(world.handed) == 1 and world.fetches == 1


def test_a_busy_server_waits_and_installs_once_it_is_quiet(world):
    world.seen(4)
    world.meter.since = 60.0
    assert world.tick() == "busy"
    assert world.order == ["check"] and not world.backups_made
    world.later(minutes=5)
    world.meter.flight, world.meter.since = 1, 5000.0
    assert world.tick() == "busy"  # a request is in flight
    world.later(minutes=20)
    world.meter.flight = 0
    assert world.tick() == "handed-over"
    assert world.fetches == 1  # one read of the manifest for the night


def test_someone_signing_in_during_the_backups_stops_the_hand_over(world):
    world.seen(4)

    def backups(version):
        world.meter.since = 1.0
        return world.backup_results

    world.night.backups = backups
    assert world.tick() == "busy"
    assert not world.handed and world.state()["pending"] == {}
    # quiet again later the same night: the backups are not made twice
    world.later(minutes=30)
    world.meter.since = 1000.0
    world.night.backups = world.backups
    assert world.tick() == "handed-over"
    assert world.backups_made == []


def test_never_quiet_in_the_window_is_tried_the_next_night(world):
    world.seen(4)
    world.meter.since = 10.0
    assert world.tick() == "busy"
    world.later(hours=4)  # 06:10: the window is over
    assert world.tick() == "outside"
    state = world.state()
    assert state["busy_nights"] == 1 and not state["pending"]
    world.later(hours=20)  # the next night
    world.meter.since = 5000.0
    assert world.tick() == "handed-over"
    assert world.state()["busy_nights"] == 0


def test_a_week_of_busy_nights_tells_an_administrator(world):
    world.seen(4)
    world.meter.since = 10.0
    for _ in range(auto_update.BUSY_NIGHTS_NOTICE):
        assert world.tick() == "busy"
        world.later(hours=4)
        assert world.tick() == "outside"
        world.later(hours=20)
    notice = auto_update.notice(world.state())
    assert notice["kind"] == "busy"
    assert "has not been quiet" in notice["text"]
    assert ("wait", "busy") in world.audited


def test_a_failed_download_is_tried_on_three_nights_then_a_notice(tmp_path):
    refused = app_update.UpdateRefused("download", "The download did not finish.")
    w = _World(tmp_path, steps=_Steps(fail_download=refused))
    w.on()
    w.seen(4)
    for night in range(auto_update.DOWNLOAD_NIGHTS):
        assert w.tick() == "download-failed"
        w.later(minutes=1)
        assert w.tick() == "done"  # once a night
        assert (auto_update.notice(w.state()) is not None) is (night == 2)
        w.later(hours=24, minutes=-1)
    assert w.tick() == "gave-up"
    notice = auto_update.notice(w.state())
    assert notice["kind"] == "download" and "3 nights" in notice["text"]
    assert not w.handed
    assert w.audited.count(("download", "failed")) == 3


def test_a_staged_file_that_was_swapped_is_never_run(world):
    world.seen(4)
    world.meter.since = 10.0
    assert world.tick() == "busy"
    staged = auto_update.staged_path(world.places.stage, "windows")
    staged.chmod(0o600)
    staged.write_bytes(b"something else " * 500)
    world.later(minutes=20)
    world.meter.since = 5000.0
    assert world.tick() == "staged-refused"
    assert not world.handed and not world.backups_made
    assert not staged.exists()
    assert ("verify", "failed") in world.audited
    assert world.state()["staged"] == {}


def test_a_folder_that_cannot_be_made_private_is_never_used(world):
    world.seen(4)

    def refuse(path):
        raise OSError("not private")

    world.night.make_private = refuse
    assert world.tick() == "download-failed"
    assert not world.handed
    assert not auto_update.staged_path(world.places.stage, "windows").exists()


def test_a_company_that_cannot_be_backed_up_stops_the_install(world):
    world.seen(4)
    world.backup_results = [
        {"company": "", "made": "a_20270111_021000-before-update.db"},
        {"company": "bravo.db", "failed": "the backup was not made"},
    ]
    assert world.tick() == "backup-failed"
    assert not world.handed and world.state()["pending"] == {}
    assert ("backup", "failed") in world.audited
    # the staged installer is kept for the next night
    assert auto_update.staged_path(world.places.stage, "windows").exists()


def test_a_task_windows_will_not_start_leaves_the_server_as_it_was(world):
    world.seen(4)
    world.handoff_error = OSError("schtasks 1")
    assert world.tick() == "handover-failed"
    state = world.state()
    assert state["pending"] == {}
    assert ("handover", "failed") in world.audited
    world.later(minutes=1)
    assert world.tick() == "done"


def test_a_version_that_failed_to_install_is_never_tried_again(world):
    world.seen(4)
    state = world.state()
    auto_update.mark_failed(state, NEW, "the installer did not finish", world.utc())
    auto_update.save_state(world.places.state, state)
    assert world.tick() == "failed-before"
    assert not world.handed and not world.places.stage.exists()
    # ... and the one after it is taken as usual, after its own three days
    world.later(hours=24)
    world.manifest = _manifest("99.0.1")
    assert world.tick() == "wait"


def test_a_pre_release_is_never_taken(tmp_path):
    w = _World(tmp_path, manifest=_manifest("99.0.0-rc.1"))
    w.on()
    w.seen(9, "99.0.0-rc.1")
    assert w.tick() == "current"
    assert not w.handed and not w.places.stage.exists()


def test_nothing_newer_is_the_nights_answer(tmp_path):
    w = _World(tmp_path, manifest=_manifest(RUNNING))
    w.on()
    assert w.tick() == "current"
    w.later(minutes=1)
    assert w.tick() == "done"
    assert w.fetches == 1


def test_a_manifest_that_cannot_be_read_is_asked_for_again_later(world):
    world.seen(4)
    world.fetch_error = app_update.UpdateRefused("manifest", "No answer.")
    assert world.tick() == "no-manifest"
    world.later(minutes=1)
    assert world.tick() == "no-manifest"
    assert world.fetches == 1  # not every minute
    world.fetch_error = None
    world.later(minutes=31)
    assert world.tick() == "handed-over"


def test_a_clock_set_back_never_shortens_the_wait(world):
    state = world.state()
    state["first_seen"][NEW] = auto_update._iso(world.utc() + timedelta(days=40))
    auto_update.save_state(world.places.state, state)
    assert world.tick() == "wait"
    assert not world.handed


def test_a_tick_that_changes_nothing_writes_nothing(world):
    assert world.tick() == "wait"
    before = world.places.state.stat().st_mtime_ns
    world.later(minutes=1)
    assert world.tick() == "done"
    assert world.places.state.stat().st_mtime_ns == before


# ---------------------------------------------------------------------------
# The hand-over
# ---------------------------------------------------------------------------


class _Tasks:
    def __init__(self, fail=""):
        self.calls = []
        self.fail = fail

    def register_update_task(self, script, stage):
        self.calls.append(("register", script, stage))
        if self.fail == "register":
            raise OSError("no")

    def run_update_task(self):
        self.calls.append(("run",))
        if self.fail == "run":
            raise OSError("no")

    def delete_update_task(self):
        self.calls.append(("delete",))


def _stable_plan():
    return auto_update.stable_plan(_manifest(NEW), "windows", RUNNING)


def test_the_hand_over_writes_a_plan_of_five_plain_values(world):
    stage = world.places.stage
    stage.mkdir()
    (stage / auto_update_server.DONE_FILE).write_text("{}", encoding="utf-8")
    (stage / auto_update_server.APPLY_SCRIPT).write_text(
        "left from before", encoding="utf-8"
    )
    tasks = _Tasks()
    auto_update_server.hand_over(
        world.install,
        _stable_plan(),
        win=tasks,
        now=world.utc(),
        from_version=RUNNING,
        environ={"APP_PORT": "3010", "APP_HOST": "0.0.0.0"},
    )
    plan = auto_update_server.read_plan(stage)
    assert plan == {
        "schema": 1,
        "sha256": SHA,
        "to_version": NEW,
        "from_version": RUNNING,
        "health_host": "127.0.0.1",
        "port": 3010,
        "created_at": auto_update._iso(world.utc()),
    }
    # the script is this build's own, written afresh, byte for byte
    written = (stage / auto_update_server.APPLY_SCRIPT).read_bytes()
    assert written.replace(b"\r\n", b"\n") == SCRIPT.read_bytes().replace(
        b"\r\n", b"\n"
    )
    assert not (stage / auto_update_server.DONE_FILE).exists()
    assert tasks.calls == [
        ("register", stage / auto_update_server.APPLY_SCRIPT, stage),
        ("run",),
    ]


@pytest.mark.parametrize("fail", ["register", "run"])
def test_a_task_that_did_not_start_is_not_left_for_the_next_boot(world, fail):
    world.places.stage.mkdir()
    tasks = _Tasks(fail)
    with pytest.raises(OSError):
        auto_update_server.hand_over(
            world.install,
            _stable_plan(),
            win=tasks,
            now=world.utc(),
            environ={},
            script_text="# nothing\n",
        )
    assert tasks.calls[-1] == ("delete",)
    assert auto_update_server.read_plan(world.places.stage) is None
    assert not (world.places.stage / auto_update_server.APPLY_SCRIPT).exists()


@pytest.mark.parametrize(
    "environ, address",
    [
        ({}, ("127.0.0.1", 3001)),
        ({"APP_HOST": "0.0.0.0", "APP_PORT": "3001"}, ("127.0.0.1", 3001)),
        ({"APP_HOST": "192.168.1.20", "APP_PORT": "8443"}, ("192.168.1.20", 8443)),
        ({"APP_HOST": "books.example; rm", "APP_PORT": "99999"}, ("127.0.0.1", 3001)),
        ({"APP_HOST": "999.1.1.1", "APP_PORT": "x"}, ("127.0.0.1", 3001)),
        ({"APP_HOST": "::", "APP_PORT": "0"}, ("127.0.0.1", 3001)),
    ],
)
def test_the_health_address_is_an_ipv4_address_and_a_port(environ, address):
    assert auto_update_server.health_address(environ) == address


# ---------------------------------------------------------------------------
# The task
# ---------------------------------------------------------------------------

NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
PS = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
APPLY = Path(r"C:\ProgramData\SlowBooksPro\updates\apply.ps1")


def test_the_task_runs_as_system_with_a_constant_command_line():
    task = ET.fromstring(
        auto_update_windows.task_xml(PS, APPLY).split("?>", 1)[1].strip()
    )
    assert task.find("t:Principals/t:Principal/t:UserId", NS).text == "S-1-5-18"
    actions = task.findall("t:Actions/t:Exec", NS)
    assert len(actions) == 1
    assert actions[0].find("t:Command", NS).text == str(PS)
    assert actions[0].find("t:Arguments", NS).text == (
        "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File " f'"{APPLY}"'
    )
    # started on demand, and again at start-up so a power cut is picked up
    triggers = task.find("t:Triggers", NS)
    assert [child.tag.split("}")[1] for child in triggers] == ["BootTrigger"]
    assert task.find("t:Settings/t:MultipleInstancesPolicy", NS).text == "IgnoreNew"


def test_the_task_definition_takes_nothing_but_two_paths():
    import inspect

    assert list(inspect.signature(auto_update_windows.task_xml).parameters) == [
        "powershell",
        "script",
    ]
    with pytest.raises(OSError):
        auto_update_windows.task_xml(PS, Path('C:\\x" -Command calc "'))


def test_the_task_names():
    assert auto_update_windows.UPDATE_TASK == "SlowBooksProUpdate"
    assert auto_update_windows.SERVER_TASK == "SlowBooksProServer"


# ---------------------------------------------------------------------------
# The apply script, as text (it has never run here)
# ---------------------------------------------------------------------------


def _script():
    return SCRIPT.read_text(encoding="ascii")  # ASCII only, or this raises


def _constant(name):
    m = re.search(rf'^\${name} = "([^"]*)"$', _script(), re.M)
    assert m, name
    return m.group(1)


def test_the_script_is_ascii_and_takes_no_arguments():
    text = _script()
    assert "param(" not in text.lower()
    assert "$args" not in text.lower()
    assert "Invoke-Expression" not in text and "iex " not in text.lower()
    assert "-EncodedCommand" not in text
    assert "cmd.exe" not in text.lower() and "cmd /c" not in text.lower()


def test_the_scripts_constants_are_the_apps_own():
    assert _constant("Signer") == app_update.WINDOWS_SIGNER_SUBJECT
    assert _constant("InstallerName") == app_update.INSTALLER_NAMES["windows"]
    assert _constant("ServerTask") == auto_update_windows.SERVER_TASK
    assert _constant("UpdateTask") == auto_update_windows.UPDATE_TASK
    assert _constant("AppPathValue") == auto_update_windows.APP_PATH_VALUE
    assert auto_update_windows.UNINSTALL_KEY.lower() in _constant(
        "UninstallKey"
    ).lower().replace("hklm:\\", "")
    names = {
        "plan.json": auto_update_server.PLAN_FILE,
        "apply-progress.json": auto_update_server.PROGRESS_FILE,
        "apply-done.json": auto_update_server.DONE_FILE,
        "migrated.log": auto_update_server.MIGRATED_FILE,
        "update-state.json": auto_update.STATE_FILE,
    }
    for literal, ours in names.items():
        assert literal == ours and f'"{literal}"' in _script()


def test_the_installer_is_run_with_exactly_the_decided_switches():
    text = _script()
    m = re.search(r"\$arguments = @\((.*?)\)\n", text)
    assert m
    assert m.group(1) == (
        '"/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/ALLUSERS", '
        '("/LOG=" + (Quote $InstallLog))'
    )
    assert text.count("Start-Process -FilePath $Installer") == 1


def test_every_check_is_made_before_the_installer_is_run():
    text = _script()
    body = text[text.index("function Open-VerifiedInstaller") :]
    body = body[: body.index("\nfunction Close-Installer")]
    order = [
        "ReparsePoint",
        "[System.IO.FileShare]::Read)",
        "ComputeHash",
        "$hash -cne $Sha",
        "Get-AuthenticodeSignature -LiteralPath $Installer",
        "SignatureStatus]::Valid",
        "Subject -cne $Signer",
        "[version]$product -ne [version]$ToVersion",
    ]
    places = [body.index(part) for part in order]
    assert places == sorted(places)
    # the handle is held from the check until the installer has exited
    run = text.index("Start-Process -FilePath $Installer")
    assert text.index("$problem = Open-VerifiedInstaller") < run
    assert (
        "Close-Installer"
        not in text[text.index('Set-Progress $runs "installing"') : run]
    )


def test_every_value_of_the_plan_is_checked_before_it_is_used():
    text = _script()
    main = text[text.index("$plan = Read-JsonFile $PlanPath") :]
    first_use = main.index("$result.from_version = $fromVersion")
    for check in (
        "$sha -cnotmatch $ShaPattern",
        "$toVersion -cnotmatch $VersionPattern",
        "$fromVersion -cnotmatch $RunningPattern",
        "$port -lt 1 -or $port -gt 65535",
        "[System.Net.IPAddress]::TryParse($hostText",
    ):
        assert 0 < main.index(check) < first_use, check
    assert _constant("ShaPattern") == "^[0-9a-f]{64}$"
    assert _constant("VersionPattern") == r"^\d{1,4}\.\d{1,4}\.\d{1,4}$"
    # no value of the plan is ever part of a command line
    for name in ("$sha", "$toVersion", "$fromVersion", "$hostText", "$plan."):
        for line in text.splitlines():
            if (
                "Invoke-Tool" in line
                or "Start-Process" in line
                or "$arguments =" in line
            ):
                assert name not in line, line


def test_the_old_program_is_put_back_only_when_no_file_was_migrated():
    text = _script()
    tail = text[text.index("# It did not come back on the new version.") :]
    migrated = tail.index("if ($result.migrated) {")
    restore = tail.index("Copy-Folder $Backup $app")
    assert 0 < migrated < restore
    between = tail[migrated:restore]
    assert 'result = "left"' in between and "exit 1" in between
    assert "left in place" in between


def test_the_script_reports_then_marks_done_then_removes_its_task():
    text = _script()
    body = text[text.index("function Complete-Run") :]
    body = body[: body.index("\n}\n")]
    order = ["Save-Result $Result", "$DonePath", '"/Delete", "/TN", $UpdateTask']
    places = [body.index(part) for part in order]
    assert places == sorted(places)
    assert _constant("UpdateTask") and "$MaxRuns = 2" in text


def test_tools_are_run_by_full_path():
    text = _script()
    assert 'Join-Path $System32 "schtasks.exe"' in text
    assert 'Join-Path $System32 "robocopy.exe"' in text
    for line in text.splitlines():
        assert not re.match(r"\s*(schtasks|robocopy|taskkill|icacls)\b", line), line


def test_the_script_ships_with_the_app():
    spec = (ROOT / "packaging" / "windows").glob("*.spec")
    text = "".join(p.read_text(encoding="utf-8") for p in spec) or "".join(
        p.read_text(encoding="utf-8") for p in ROOT.glob("*.spec")
    )
    assert '_tree("scripts/windows"' in text
    assert auto_update_server.apply_script_text() == _script()


# ---------------------------------------------------------------------------
# The migration journal
# ---------------------------------------------------------------------------


def test_a_file_about_to_be_migrated_is_named_first(tmp_path):
    stage = tmp_path / "updates"
    stage.mkdir()
    db = tmp_path / "harbor.db"
    # no update under way: nothing is written
    assert auto_update_server.note_migration(stage, db, ["a1"], {"b2"}) is False
    (stage / auto_update_server.PROGRESS_FILE).write_text("{}", encoding="utf-8")
    # already at this version's revision: nothing to migrate
    assert auto_update_server.note_migration(stage, db, ["b2"], {"b2"}) is False
    assert not (stage / auto_update_server.MIGRATED_FILE).exists()
    assert auto_update_server.note_migration(stage, db, ["a1"], {"b2"}) is True
    # a file that cannot be read is named too
    assert auto_update_server.note_migration(stage, db, None, {"b2"}) is True
    lines = (
        (stage / auto_update_server.MIGRATED_FILE)
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(lines) == 2 and all(line.endswith("\tharbor.db") for line in lines)


def test_the_launcher_names_the_file_before_it_migrates():
    text = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    body = text[text.index("def migrate(db_url") :]
    assert body.index("note_migration_here(db_url, key)") < body.index(
        "command.upgrade(cfg"
    )


def test_off_windows_the_journal_is_not_looked_for():
    assert auto_update_server.note_migration_here("sqlite:///x.db") is False


# ---------------------------------------------------------------------------
# After the restart
# ---------------------------------------------------------------------------


def _pending(world, result=None, done=True, started_minutes_ago=20):
    state = world.state()
    state["pending"] = {
        "to_version": NEW,
        "from_version": RUNNING,
        "started_at": auto_update._iso(
            world.utc() - timedelta(minutes=started_minutes_ago)
        ),
        "night": "2027-01-11",
    }
    state["staged"] = {"version": NEW, "sha256": SHA, "plat": "windows"}
    if result is not None:
        state["apply_result"] = result
    auto_update.save_state(world.places.state, state)
    world.places.stage.mkdir(exist_ok=True)
    auto_update.staged_path(world.places.stage, "windows").write_bytes(BYTES)
    if done:
        (world.places.stage / auto_update_server.DONE_FILE).write_text(
            json.dumps(result or {}), encoding="utf-8"
        )


def _resolve(world, running):
    return auto_update_server.resolve(
        world.install, world.utc(), running=running, audit=world.audit
    )


def test_the_new_version_says_it_was_installed(world):
    _pending(world, {"result": "installed", "detail": "ok", "to_version": NEW})
    assert _resolve(world, NEW) == "installed"
    state = world.state()
    notice = auto_update.notice(state)
    assert notice["kind"] == "installed"
    assert notice["text"] == (
        f"This server updated itself from version {RUNNING} to version {NEW}. "
        "A backup of every company was made first."
    )
    assert state["pending"] == {} and "apply_result" not in state
    assert state["last_result"]["outcome"] == "installed"
    assert world.audited == [("install", "installed")]
    assert not auto_update.staged_path(world.places.stage, "windows").exists()
    assert not (world.places.stage / auto_update_server.DONE_FILE).exists()
    # told once
    assert _resolve(world, NEW) == "nothing"
    assert world.audited == [("install", "installed")]


def test_a_restored_server_says_so_and_never_tries_that_version_again(world):
    detail = (
        "The new version did not start. No company file had been changed, so "
        f"the program folder was put back and the server is running version {RUNNING}."
    )
    _pending(world, {"result": "restored", "detail": detail, "restored": True})
    assert _resolve(world, RUNNING) == "failed"
    state = world.state()
    assert auto_update.has_failed(state, NEW)
    notice = auto_update.notice(state)
    assert notice["kind"] == "failed" and detail in notice["text"]
    assert f"will not try version {NEW} again by itself" in notice["text"]
    assert state["last_result"]["restored"] is True
    assert world.audited == [("install", "failed")]
    # the night after: not retried
    world.on()
    world.later(hours=24)
    assert world.tick() == "failed-before"
    assert not world.handed


def test_a_new_version_left_in_place_says_a_file_was_migrated(world):
    detail = (
        "The new version did not start, and a company file had already been "
        "brought up to it, so the new version was left in place."
    )
    _pending(world, {"result": "left", "detail": detail, "migrated": True})
    # it came up later (someone started it): the version is the new one, and
    # the report of the failure is still what is told
    assert _resolve(world, RUNNING) == "failed"
    assert world.state()["last_result"]["migrated"] is True
    assert "left in place" in auto_update.notice(world.state())["text"]


def test_while_the_script_is_at_work_nothing_is_touched(world):
    _pending(world, None, done=False)
    before = world.places.state.read_bytes()
    assert _resolve(world, NEW) == "waiting"
    assert world.places.state.read_bytes() == before
    assert world.audited == []


def test_the_scripts_own_copy_of_its_report_is_enough(world):
    _pending(world, None, done=False)
    (world.places.stage / auto_update_server.DONE_FILE).write_text(
        "\ufeff"
        + json.dumps({"result": "failed", "detail": "The installer was not run."}),
        encoding="utf-8",
    )
    assert _resolve(world, RUNNING) == "failed"
    assert "The installer was not run." in auto_update.notice(world.state())["text"]


def test_a_script_that_never_reported_is_a_failure_after_six_hours(world):
    _pending(world, None, done=False, started_minutes_ago=6 * 60 + 1)
    assert _resolve(world, RUNNING) == "failed"
    assert auto_update.has_failed(world.state(), NEW)
    assert "did not finish" in auto_update.notice(world.state())["text"]


def test_a_power_cut_that_still_ended_on_the_new_version_is_installed(world):
    _pending(world, None, done=False, started_minutes_ago=6 * 60 + 1)
    assert _resolve(world, NEW) == "installed"


def test_the_result_is_read_even_when_the_choice_was_turned_off(world):
    _pending(world, {"result": "installed", "detail": "ok"})
    auto_update.save_settings(world.places.settings, False, 2, "pat", world.utc())
    world.night.running = NEW
    assert world.tick() == "off"
    assert auto_update.notice(world.state())["kind"] == "installed"


def test_a_result_written_by_powershell_with_a_mark_in_front_is_read(world):
    _pending(world, None, done=True)
    state = json.loads(world.places.state.read_text(encoding="utf-8"))
    state["apply_result"] = {"result": "installed", "detail": "ok"}
    world.places.state.write_text("\ufeff" + json.dumps(state), encoding="utf-8")
    assert _resolve(world, NEW) == "installed"


def test_settings_says_how_the_last_install_ended(world):
    from app.services import auto_update_admin

    _pending(world, {"result": "installed", "detail": "ok"})
    assert _resolve(world, NEW) == "installed"
    settings = {"enabled": True, "hour": 2}
    line = auto_update_admin.status_line(world.state(), settings, world.utc())
    assert line == f"Version {NEW} was installed automatically on 2027-01-11."
    # still said after the choice is turned off
    off = {"enabled": False, "hour": 2}
    assert auto_update_admin.status_line(world.state(), off, world.utc()) == line


def test_settings_says_a_failed_install_will_not_be_tried_again(world):
    from app.services import auto_update_admin

    _pending(world, {"result": "restored", "detail": "put back", "restored": True})
    assert _resolve(world, RUNNING) == "failed"
    line = auto_update_admin.status_line(
        world.state(), {"enabled": True, "hour": 2}, world.utc()
    )
    assert line == (
        f"The automatic update to version {NEW} on 2027-01-11 did not finish. "
        "It will not be tried again by itself."
    )


def test_settings_says_a_new_version_was_left_in_place(world):
    from app.services import auto_update_admin

    _pending(world, {"result": "left", "detail": "left", "migrated": True})
    assert _resolve(world, RUNNING) == "failed"
    line = auto_update_admin.status_line(
        world.state(), {"enabled": True, "hour": 2}, world.utc()
    )
    assert line.endswith("did not finish, and the new version was left in place.")


def test_the_result_is_an_audit_line_in_every_served_company(
    served, tmp_path  # noqa: F811
):
    import app.database as db_module
    from app.models.audit import AuditLog

    (tmp_path / "w").mkdir()
    w = _World(tmp_path / "w")
    _pending(w, {"result": "installed", "detail": "ok"})
    assert auto_update_server.resolve(w.install, w.utc(), running=NEW) == "installed"
    for company in (None, "bravo.db"):
        with db_module.use_company(company):
            db = db_module.SessionLocal()
            try:
                row = (
                    db.query(AuditLog)
                    .filter(AuditLog.table_name == "app_updates")
                    .order_by(AuditLog.id.desc())
                    .first()
                )
            finally:
                db.close()
        assert row.action == "AUTO" and row.username == "automatic update"
        assert row.new_values["result"] == "installed"
        assert row.new_values["to_version"] == NEW
        assert row.new_values["from_version"] == RUNNING


# ---------------------------------------------------------------------------
# The thread
# ---------------------------------------------------------------------------


def test_no_thread_where_the_server_does_not_update_itself():
    auto_update_host.forget()
    assert auto_update_server.start() is False
    auto_update_host.forget()


def test_the_server_starts_the_night_from_its_lifespan():
    text = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "_auto_update_server.start()" in text


# ---------------------------------------------------------------------------
# The backups before an install
# ---------------------------------------------------------------------------


def test_every_served_company_is_backed_up_and_the_backups_are_kept(
    served, monkeypatch  # noqa: F811
):
    import app.database as db_module
    from app.models.backups import Backup
    from app.services import backup_service, close_backup

    folder = served / "backups"
    monkeypatch.setattr(backup_service, "BACKUP_DIR", folder)
    manifest = served / "companies.json"
    listed = json.loads(manifest.read_text("utf-8"))
    listed["companies"].insert(1, {"name": "Gone Away", "file": "gone.db"})
    manifest.write_text(json.dumps(listed), encoding="utf-8")

    made = auto_update_server.backup_every_company(NEW)
    assert [r["company"] for r in made] == ["", "gone.db", "bravo.db"]
    assert made[1] == {"company": "gone.db", "skipped": "its file is not there"}
    assert not [r for r in made if r.get("failed")]
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 2
    assert names[0].startswith("alpha_") and names[1].startswith("bravo_")
    for name in names:
        assert name.endswith("-before-update.db")
        assert backup_service.parse_backup_name(name)["tag"] == "before-update"
    # recorded in each company's own books, under a type the app never prunes
    assert auto_update_server.BACKUP_TYPE != close_backup.BACKUP_TYPE
    with db_module.use_company("bravo.db"):
        db = db_module.SessionLocal()
        try:
            rows = db.query(Backup).all()
        finally:
            db.close()
    assert [(r.backup_type, r.filename) for r in rows] == [("before-update", names[1])]
    assert rows[0].notes == f"Made automatically before the update to version {NEW}"
