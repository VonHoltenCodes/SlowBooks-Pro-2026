"""Serve this office from this computer (#1961, stage 4).

The app starts scripts/windows/serveredition-install.ps1 itself, elevated,
in place of an administrator opening PowerShell. These tests run on Linux:
Windows is a stand-in object here, and app/services/windows_elevation.py
(the real calls: the permission prompt, Program Files, the account) has
NEVER been executed by a test in this repository. Neither has either script.

What a Windows computer has to check, by hand, before this ships:

 1. All-users install, an administrator's Windows account, a company open:
    Settings, Users and security, Serve the office, Serve this office from
    this computer. One Windows permission prompt, naming Windows PowerShell.
    No PowerShell window shows. The dialog ends with the computer's name
    and address on port 3001; the button opens the browser at
    http://localhost:3001, the desktop window closes, and the same username
    and password sign in. From a second computer the address opens.
 2. Per-user install (in the user's own folder): the button is gray and the
    sentence says to uninstall, then install for all users. No prompt. Then
    do exactly that and confirm the books are still there and Serve works;
    and confirm that running the installer OVER a per-user copy does not
    offer "Install for all users" (UsePreviousPrivileges=yes), which is why
    the sentence says to uninstall first.
 3. Portable copy from the .zip: "not installed by the installer". No prompt.
 4. The prompt declined (No, or closed): "Windows was not given permission,
    so nothing was changed."; the company is still open and still works.
 5. The script fails midway (make C:\\ProgramData\\SlowBooksPro\\data a file,
    or hold port 3001 with another program so the server cannot answer):
    the dialog says which step, names the log, and Back to the company list
    opens the list; the company opens again from it.
 6. The firewall rule "SlowBooks Pro Server Edition" already there (a rerun
    after Stop, or made by hand): one rule afterwards, private and domain.
 7. Already serving: the desktop shortcut opens "This computer serves the
    office" in place of the company list; Open SlowBooks Pro in my browser
    works; Settings in the served copy offers Stop serving the office, which
    writes its audit line and lists the steps.
 8. Stop serving the office from that window: one prompt; the task
    SlowBooksProServer and the firewall rule are gone; the books are still in
    C:\\ProgramData\\SlowBooksPro\\data; the company list opens and the
    desktop copies open. Declining the prompt changes nothing.
 9. A brand-new install with no company: window.pywebview.api.serve_office('')
    from the first screen; the browser opens the served copy's first-run
    screen, and the administrator password is set there.
10. Books present and C:\\ProgramData\\SlowBooksPro\\data already holding
    books from an earlier run: the note that the books already there are
    the ones served, and the open ones were not copied.
11. A standard Windows account (not an administrator) with books: refused
    before any prompt, with the sentence about the administrator's folder.
    With no books: the prompt asks for an administrator's name and password
    and the served copy starts empty.
12. The network marked Public in Windows: the note says other computers
    cannot connect yet, and how to mark it Private.
13. Smart App Control on, and separately a Group Policy execution policy of
    AllSigned: the scripts are not signed, so expect the set-up to be
    blocked; the dialog must say it failed and name the log, and the
    company must open again from the list.
14. A company encrypted under a recovery key: refused before any prompt.
15. That the window is still there after the script has stopped every other
    SlowBooksPro process (-KeepProcessId), on Windows 10 and Windows 11.
16. C:\\ProgramData\\SlowBooksPro\\serveredition-install.log is written and
    readable by an administrator only.
17. The audit log of the served copy has the SERVE line (it was written in
    the desktop books just before they were copied).
"""

import json
import secrets
import subprocess
from datetime import datetime
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import desktop_launcher as dl
from app.main import app
from app.models.audit import AuditLog
from app.models.users import User
from app.routes import office_serving as routes
from app.services import auth as auth_service
from app.services import desktop_window
from app.services import office_serving as serving

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "app/static/js/serve_office.js").read_text(encoding="utf-8")
SERVICE = (ROOT / "app/services/office_serving.py").read_text(encoding="utf-8")

PF = r"C:\Program Files"
APP = PF + r"\SlowBooks Pro 2026"
EXE = APP + r"\SlowBooksPro.exe"
SYS32 = r"C:\Windows\System32"
PS = SYS32 + r"\WindowsPowerShell\v1.0\powershell.exe"


class FakeWindows:
    """Stands in for windows_elevation.Windows."""

    def __init__(
        self,
        outcome=("exited", 0),
        account="administrator",
        missing=(),
        ran_script=True,
    ):
        self.outcome = outcome
        # the script makes the server's folder as it starts; ran_script=False
        # is PowerShell ending without having run it
        self.ran_script = ran_script
        self.account = account
        self.missing = set(missing)
        self.ran = []
        self.links = {}
        self.before = False

    def program_files(self):
        return PureWindowsPath(PF)

    def system_directory(self):
        return PureWindowsPath(SYS32)

    def real_path(self, path):
        return self.links.get(str(path), path)

    def is_file(self, path):
        return str(path) not in self.missing

    def account_kind(self):
        return self.account

    def served_before(self):
        return self.before

    def run_elevated(self, program, parameters, wait_seconds):
        self.ran.append((str(program), parameters, wait_seconds))
        if self.ran_script and self.outcome[0] == "exited":
            self.before = True
        return self.outcome


def _computer(tmp_path, exe=EXE, installed=True, platform="win32", books=True):
    data = tmp_path / "SlowBooksPro" / "data"
    (data / "companies").mkdir(parents=True, exist_ok=True)
    if books:
        (data / "companies" / "acme.db").write_bytes(b"x")
    return serving.Computer(
        platform=platform,
        installed=installed,
        exe=PureWindowsPath(exe),
        data_dir=data,
        default_data_dir=data,
        process_id=4242,
    )


def _nothing(port):
    return "none"


def _own_server(port):
    return "other"


def _served(port):
    return "served"


# ---------------------------------------------------------------------------
# What Windows is asked to run is fixed
# ---------------------------------------------------------------------------


def test_the_command_is_the_shipped_script_and_fixed_switches(tmp_path):
    windows = FakeWindows()
    out = serving.start(_computer(tmp_path), windows, _own_server, ["http://PC:3001"])
    assert out["state"] == "serving"
    ((program, parameters, wait),) = windows.ran
    assert program == PS
    assert parameters == (
        "-NoProfile -NonInteractive -ExecutionPolicy Bypass "
        f'-File "{APP}\\_internal\\scripts\\windows\\serveredition-install.ps1" '
        "-FromApp -KeepProcessId 4242"
    )
    assert wait == serving.START_WAIT_SECONDS


def test_stop_runs_the_shipped_uninstall_script(tmp_path):
    answers = iter(["served", "none"])
    windows = FakeWindows()
    out = serving.stop(_computer(tmp_path), windows, lambda port: next(answers))
    assert out["state"] == "stopped" and out["message"] == serving.STOPPED
    ((program, parameters, _),) = windows.ran
    assert program == PS
    assert parameters.endswith(
        '\\_internal\\scripts\\windows\\serveredition-uninstall.ps1" '
        "-FromApp -KeepProcessId 4242"
    )


def test_only_the_two_scripts_can_be_named():
    exe = PureWindowsPath(EXE)
    for name in (serving.INSTALL_SCRIPT, serving.UNINSTALL_SCRIPT):
        assert str(serving.script_path(exe, name)).startswith(APP + "\\_internal\\")
    for name in ("update-server-edition.ps1", "..\\evil.ps1", "", "x.ps1"):
        with pytest.raises(ValueError):
            serving.script_path(exe, name)


@pytest.mark.parametrize(
    "script",
    [
        'C:\\Program Files\\a" -Command calc "\\x.ps1',
        "C:\\Program Files\\a\nb\\x.ps1",
        "C:\\Program Files\\$(calc)\\x.ps1",
        "C:\\Program Files\\`a\\x.ps1",
    ],
)
def test_a_path_that_could_end_the_quoting_is_refused(script):
    with pytest.raises(ValueError):
        serving.powershell_parameters(PureWindowsPath(script), 10)


@pytest.mark.parametrize("pid", [0, -1, 2**32, "12", 1.5, True, None, "1; calc"])
def test_the_process_id_is_a_whole_number_in_range(pid):
    with pytest.raises(ValueError):
        serving.powershell_parameters(PureWindowsPath(EXE), pid)


def test_a_window_with_no_company_tells_the_set_up_to_bring_none(tmp_path):
    # Windows may run the set-up as another account (a standard account
    # types an administrator's name and password), and that account's own
    # desktop books are not the ones that were asked for.
    windows = FakeWindows()
    out = serving.start(
        _computer(tmp_path, books=False), windows, _nothing, ["http://PC:3001"]
    )
    assert out["state"] == "serving" and serving.NEW_BOOKS_NOTE in out["notes"]
    ((_, parameters, _),) = windows.ran
    assert parameters.endswith("-FromApp -KeepProcessId 4242 -NoDesktopBooks")


def test_the_switch_is_the_install_scripts_alone_and_is_yes_or_no():
    install = PureWindowsPath(APP + "\\x\\" + serving.INSTALL_SCRIPT)
    stop = PureWindowsPath(APP + "\\x\\" + serving.UNINSTALL_SCRIPT)
    assert serving.powershell_parameters(install, 7, True).endswith(
        " -KeepProcessId 7 -NoDesktopBooks"
    )
    assert serving.powershell_parameters(install, 7).endswith(" -KeepProcessId 7")
    with pytest.raises(ValueError):
        serving.powershell_parameters(stop, 7, True)
    for value in ("-Port 80", 1, None, "yes"):
        with pytest.raises(ValueError):
            serving.powershell_parameters(install, 7, value)


@pytest.mark.parametrize(
    "code, words",
    [
        (13, "took its startup task and its firewall rule away again"),
        (15, "are still on this computer"),
    ],
)
def test_a_server_that_did_not_answer_says_what_is_left(tmp_path, code, words):
    out = serving.start(
        _computer(tmp_path), FakeWindows(("exited", code)), _own_server, []
    )
    assert out["state"] == "failed" and words in out["message"]
    assert "did not answer within a minute" in out["message"]
    assert out["log"] == serving.INSTALL_LOG and out["window_closed_company"] is True
    assert ("nothing is serving the office" in out["message"]) is (code == 13)


def test_the_port_is_never_on_the_command_line():
    text = serving.powershell_parameters(PureWindowsPath(EXE), 77)
    assert "-Port" not in text and "-DataDir" not in text and "-ExePath" not in text
    assert serving.SERVE_PORT == 3001


def test_nothing_in_the_service_reads_the_environment_or_a_request():
    # where Windows' folders are is asked of Windows (the seam), and the
    # command line is built from constants and the process id alone
    import ast

    imported = set()
    for node in ast.walk(ast.parse(SERVICE)):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported == {
        "__future__",
        "dataclasses",
        "datetime",
        "hashlib",
        "hmac",
        "json",
        "pathlib",
        "secrets",
        "time",
    }


# ---------------------------------------------------------------------------
# Where the copy is installed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "folder, path, inside",
    [
        (PF, EXE, True),
        (PF, r"c:\program files\SlowBooks Pro 2026\SlowBooksPro.exe", True),
        (PF, r"C:\Program Files (x86)\App\a.exe", False),
        (PF, r"C:\Program FilesX\a.exe", False),
        (PF, r"C:\Users\pat\AppData\Local\Programs\SlowBooks Pro 2026\a.exe", False),
        (PF, PF, False),
        (PF, r"D:\Program Files\a.exe", False),
        (PF, r"C:\Program Files\..\Users\pat\a.exe", False),
    ],
)
def test_inside_program_files(folder, path, inside):
    assert serving.is_under(PureWindowsPath(folder), PureWindowsPath(path)) is inside


def test_a_copy_installed_for_one_user_is_refused_before_any_prompt(tmp_path):
    windows = FakeWindows()
    per_user = (
        r"C:\Users\pat\AppData\Local\Programs\SlowBooks Pro 2026\SlowBooksPro.exe"
    )
    out = serving.start(_computer(tmp_path, exe=per_user), windows, _own_server, [])
    assert out["state"] == "refused"
    assert out["message"] == serving.NOT_FOR_ALL_USERS
    assert "Install for all users" in out["message"]
    assert windows.ran == []


def test_a_portable_copy_is_refused(tmp_path):
    windows = FakeWindows()
    out = serving.start(_computer(tmp_path, installed=False), windows, _nothing, [])
    assert out["message"] == serving.NOT_INSTALLED and windows.ran == []


def test_a_missing_script_is_refused(tmp_path):
    script = APP + "\\_internal\\scripts\\windows\\serveredition-install.ps1"
    windows = FakeWindows(missing=[script])
    out = serving.start(_computer(tmp_path), windows, _nothing, [])
    assert out["message"] == serving.SCRIPT_MISSING and windows.ran == []


def test_a_script_that_is_a_link_out_of_program_files_is_refused(tmp_path):
    script = APP + "\\_internal\\scripts\\windows\\serveredition-install.ps1"
    windows = FakeWindows()
    windows.links[script] = PureWindowsPath(r"C:\Users\pat\evil.ps1")
    out = serving.start(_computer(tmp_path), windows, _nothing, [])
    assert out["message"] == serving.SCRIPT_MISSING and windows.ran == []


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_elsewhere_says_how_an_office_is_served_there(tmp_path, platform):
    out = serving.start(_computer(tmp_path, platform=platform), None, _nothing, [])
    assert out["state"] == "refused"
    assert out["message"] == serving.ELSEWHERE[platform]
    assert "no script to run" in out["message"]
    assert out["guide"] == "https://www.slowbookspro.com/docs/server-edition/"


# ---------------------------------------------------------------------------
# Before the prompt: the books and the account
# ---------------------------------------------------------------------------


def test_already_served_is_refused(tmp_path):
    windows = FakeWindows()
    out = serving.start(_computer(tmp_path), windows, _served, [])
    assert out["message"] == serving.ALREADY_SERVED and windows.ran == []


def test_a_standard_windows_account_with_books_is_refused(tmp_path):
    # the prompt would run the script as another account, which looks for
    # the books in ITS folder: the office would be served without them
    windows = FakeWindows(account="standard")
    out = serving.start(_computer(tmp_path), windows, _own_server, [])
    assert out["message"] == serving.STANDARD_ACCOUNT and windows.ran == []


def test_a_standard_windows_account_with_no_books_may_ask(tmp_path):
    windows = FakeWindows(account="standard")
    out = serving.start(_computer(tmp_path, books=False), windows, _nothing, [])
    assert out["state"] == "serving" and len(windows.ran) == 1
    assert serving.NEW_BOOKS_NOTE in out["notes"]


def test_books_under_a_recovery_key_are_refused(tmp_path):
    computer = _computer(tmp_path)
    (computer.data_dir / "companies" / "acme.db.keyring").write_text("{}")
    windows = FakeWindows()
    out = serving.start(computer, windows, _own_server, [])
    assert out["message"] == serving.ENCRYPTED_BOOKS and windows.ran == []


def test_books_kept_somewhere_the_script_does_not_look_are_refused(tmp_path):
    computer = _computer(tmp_path)
    elsewhere = serving.Computer(
        **{**computer.__dict__, "default_data_dir": tmp_path / "other" / "data"}
    )
    windows = FakeWindows()
    out = serving.start(elsewhere, windows, _own_server, [])
    assert out["message"] == serving.OTHER_DATA_FOLDER and windows.ran == []


def test_has_books_looks_where_the_script_looks(tmp_path):
    data = tmp_path / "data"
    (data / "companies").mkdir(parents=True)
    assert serving.has_books(data) is False
    (data / "webview").mkdir()
    (data / "companies.json").write_text("{}")
    assert serving.has_books(data) is False
    (data / "legacy.db").write_bytes(b"x")
    assert serving.has_books(data) is True
    assert serving.has_books(tmp_path / "missing") is False


# ---------------------------------------------------------------------------
# How it ended
# ---------------------------------------------------------------------------


def test_declined_changes_nothing(tmp_path):
    windows = FakeWindows(outcome=("declined", 0))
    out = serving.start(_computer(tmp_path), windows, _own_server, [])
    assert out["state"] == "declined" and out["message"] == serving.DECLINED
    assert out["window_closed_company"] is False and out["addresses"] == []


def test_serving_gives_the_addresses_and_what_to_open(tmp_path):
    office = serving.addresses(
        "FRONTDESK", ["192.168.1.20", "127.0.0.1", "169.254.1.1"]
    )
    assert office == ["http://FRONTDESK:3001", "http://192.168.1.20:3001"]
    out = serving.start(_computer(tmp_path), FakeWindows(), _own_server, office)
    assert out["state"] == "serving" and out["message"] == serving.SERVING
    assert out["addresses"] == office
    assert out["local_address"] == "http://localhost:3001"
    assert out["notes"] == [serving.SIGN_IN_AGAIN_NOTE]
    assert out["window_closed_company"] is True


@pytest.mark.parametrize(
    "code, expected",
    [
        (2, [serving.KEPT_BOOKS_NOTE]),
        (4, [serving.PUBLIC_NETWORK_NOTE]),
        (6, [serving.KEPT_BOOKS_NOTE, serving.PUBLIC_NETWORK_NOTE]),
    ],
)
def test_serving_with_something_to_know(tmp_path, code, expected):
    out = serving.start(
        _computer(tmp_path), FakeWindows(("exited", code)), _own_server, []
    )
    assert out["state"] == "serving"
    assert out["notes"][: len(expected)] == expected
    # the open books were not the ones served: nothing says "sign in with
    # the same username" unless they were copied
    assert (serving.SIGN_IN_AGAIN_NOTE in out["notes"]) is (code == 4)


def test_a_first_run_on_a_computer_that_served_before(tmp_path):
    out = serving.start(
        _computer(tmp_path, books=False), FakeWindows(("exited", 2)), _nothing, []
    )
    assert out["notes"] == [serving.SERVED_BEFORE_NOTE]


@pytest.mark.parametrize(
    "code, words, closed",
    [
        (10, "was not found", False),
        (11, "installed for you only", False),
        (12, "could not be restricted", True),
        (13, "did not answer within a minute", True),
        (1, "stopped at a step that failed", True),
        (3, "stopped at a step that failed", True),
        (-1073741510, "stopped at a step that failed", True),
    ],
)
def test_a_failure_says_which_and_where_the_log_is(tmp_path, code, words, closed):
    out = serving.start(
        _computer(tmp_path), FakeWindows(("exited", code)), _own_server, []
    )
    assert out["state"] == "failed" and words in out["message"]
    assert out["window_closed_company"] is closed
    if closed:
        assert serving.INSTALL_LOG in out["message"]
        assert out["log"] == serving.INSTALL_LOG


def test_a_set_up_still_running_says_so(tmp_path):
    out = serving.start(
        _computer(tmp_path), FakeWindows(("timeout", 0)), _own_server, []
    )
    assert out["state"] == "failed" and out["message"] == serving.STILL_WORKING


def test_a_prompt_that_could_not_be_shown(tmp_path):
    out = serving.start(
        _computer(tmp_path), FakeWindows(("failed", 5)), _own_server, []
    )
    assert out["state"] == "failed" and out["message"] == serving.COULD_NOT_ASK
    assert out["window_closed_company"] is False


def test_stop_is_refused_when_nothing_is_served(tmp_path):
    windows = FakeWindows()
    out = serving.stop(_computer(tmp_path), windows, _nothing)
    assert out["message"] == serving.NOT_SERVING and windows.ran == []


def test_stop_declined_and_stop_that_did_not_take(tmp_path):
    out = serving.stop(_computer(tmp_path), FakeWindows(("declined", 0)), _served)
    assert out["state"] == "declined"
    # the script said 0 but the server still answers, or it said 14
    out = serving.stop(_computer(tmp_path), FakeWindows(("exited", 0)), _served)
    assert out["state"] == "failed" and out["message"] == serving.STOP_NOT_DONE
    answers = iter(["served", "none"])
    out = serving.stop(
        _computer(tmp_path), FakeWindows(("exited", 14)), lambda p: next(answers)
    )
    assert out["state"] == "failed"


def test_stop_needs_the_all_users_copy_too(tmp_path):
    per_user = (
        r"C:\Users\pat\AppData\Local\Programs\SlowBooks Pro 2026\SlowBooksPro.exe"
    )
    windows = FakeWindows()
    out = serving.stop(_computer(tmp_path, exe=per_user), windows, _served)
    assert out["state"] == "refused" and windows.ran == []


def test_the_note_of_the_day_serving_started(tmp_path):
    assert serving.served_since(tmp_path) == ""
    serving.write_marker(tmp_path, datetime(2027, 1, 4, 9, 30))
    assert serving.served_since(tmp_path) == "2027-01-04"
    (tmp_path / serving.MARKER_NAME).write_text("not json")
    assert serving.served_since(tmp_path) == ""


# ---------------------------------------------------------------------------
# The ticket
# ---------------------------------------------------------------------------


def test_a_ticket_is_good_once_made_and_for_two_minutes():
    secret = secrets.token_urlsafe(32)
    ticket = serving.make_ticket("serve", secret, now=1000.0)
    assert serving.ticket_is_good(ticket, "serve", secret, now=1000.0)
    assert serving.ticket_is_good(ticket, "serve", secret, now=1119.0)
    assert not serving.ticket_is_good(ticket, "serve", secret, now=1121.0)
    assert not serving.ticket_is_good(ticket, "stop", secret, now=1000.0)
    assert not serving.ticket_is_good(
        ticket, "serve", secrets.token_urlsafe(32), now=1000.0
    )


def test_a_changed_or_made_up_ticket_is_refused():
    secret = secrets.token_urlsafe(32)
    ticket = serving.make_ticket("serve", secret, now=1000.0)
    action, expires, nonce, mac = ticket.split(".")
    later = f"{action}.{int(expires) + 60}.{nonce}.{mac}"
    assert not serving.ticket_is_good(later, "serve", secret, now=1000.0)
    for bad in (
        "",
        "serve",
        "serve.x.y.z",
        f"serve.{expires}.{nonce}.",
        None,
        7,
        "a" * 500,
    ):
        assert not serving.ticket_is_good(bad, "serve", secret, now=1000.0)
    # a ticket dated far ahead is not one this server made
    far = int(1000.0 + 10_000)
    forged = f"serve.{far}.{nonce}.{serving._mac(secret, 'serve', far, nonce)}"
    assert not serving.ticket_is_good(forged, "serve", secret, now=1000.0)


def test_no_window_secret_no_ticket():
    with pytest.raises(ValueError):
        serving.make_ticket("serve", "")
    assert not serving.ticket_is_good("serve.1.a.b", "serve", "")


# ---------------------------------------------------------------------------
# The server's part
# ---------------------------------------------------------------------------


def _window(monkeypatch, platform="win32", served=False, secret=True, host=None):
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1" if served else "0")
    if served if host is None else host:
        monkeypatch.setenv("SLOWBOOKS_OFFICE_HOST", "1")
    else:
        monkeypatch.delenv("SLOWBOOKS_OFFICE_HOST", raising=False)
    value = secrets.token_urlsafe(32)
    if secret:
        monkeypatch.setenv(desktop_window.SECRET_ENV, value)
    else:
        monkeypatch.delenv(desktop_window.SECRET_ENV, raising=False)
    monkeypatch.setattr(routes.sys, "platform", platform)
    return value


def _signed_in(db_session, role):
    password = secrets.token_urlsafe(16)
    name = f"{role}-{secrets.token_hex(3)}"
    db_session.add(
        User(
            username=name,
            display_name=name,
            password_hash=auth_service.hash_password(password),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


def test_the_window_on_windows_is_offered_it(client, monkeypatch):
    _window(monkeypatch)
    st = client.get("/api/server-edition/office").json()
    assert st["kind"] == "offered" and st["can_start"] is True
    assert st["what_will_happen"] == list(serving.WHAT_WILL_HAPPEN)
    assert any(
        "Windows will ask for permission once" in s for s in st["what_will_happen"]
    )


def test_serve_answers_with_a_ticket_the_launcher_accepts(client, monkeypatch):
    secret = _window(monkeypatch)
    r = client.post("/api/server-edition/office/serve")
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    assert set(r.json()) == {"ticket", "seconds"}
    assert serving.ticket_is_good(r.json()["ticket"], "serve", secret)


def test_serve_writes_an_audit_line(client, db_session, monkeypatch):
    _window(monkeypatch)
    assert client.post("/api/server-edition/office/serve").status_code == 200
    row = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "office_serving")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert row.action == "SERVE" and row.username
    assert "serve the office from this computer" in row.new_values["what"]


@pytest.mark.parametrize(
    "kwargs, kind",
    [
        ({"platform": "darwin"}, "elsewhere"),
        ({"platform": "linux"}, "elsewhere"),
        ({"secret": False}, "no_window"),
        ({"served": True}, "served"),
    ],
)
def test_serve_is_refused_where_it_cannot_be_done(client, monkeypatch, kwargs, kind):
    _window(monkeypatch, **kwargs)
    st = client.get("/api/server-edition/office").json()
    assert st["kind"] == kind and st["can_start"] is False and st["message"]
    r = client.post("/api/server-edition/office/serve")
    assert r.status_code == 409 and r.json()["detail"] == st["message"]


def test_docker_and_a_source_run_are_refused(client, monkeypatch):
    # neither has the desktop flag, whatever else is set
    _window(monkeypatch)
    monkeypatch.delenv("SLOWBOOKS_DESKTOP")
    st = client.get("/api/server-edition/office").json()
    assert st["kind"] == "self_managed" and st["can_start"] is False
    assert client.post("/api/server-edition/office/serve").status_code == 409


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_serve_and_stop_are_an_administrators(client, db_session, monkeypatch, role):
    _window(monkeypatch)
    other = _signed_in(db_session, role)
    assert other.post("/api/server-edition/office/serve").status_code == 403
    assert other.post("/api/server-edition/office/stop").status_code == 403
    st = other.get("/api/server-edition/office")
    assert st.status_code == 200 and st.json()["can_start"] is False


def test_an_api_token_is_refused_whatever_its_role(client, monkeypatch):
    _window(monkeypatch)
    r = client.post(
        "/api/tokens", json={"label": f"t-{secrets.token_hex(3)}", "role": "admin"}
    )
    if r.status_code != 201:  # a token is never an administrator's
        r = client.post(
            "/api/tokens",
            json={"label": f"t-{secrets.token_hex(3)}", "role": "bookkeeper"},
        )
    assert r.status_code == 201, r.text
    token = TestClient(app)
    token.headers["Authorization"] = f"Bearer {r.json()['token']}"
    for method, path in (
        ("get", "/api/server-edition/office"),
        ("post", "/api/server-edition/office/serve"),
        ("post", "/api/server-edition/office/stop"),
    ):
        answer = getattr(token, method)(path)
        assert answer.status_code == 403, path
        assert "API token" in answer.json()["detail"]


def test_a_token_is_refused_even_where_the_role_check_would_pass():
    request = SimpleNamespace(
        state=SimpleNamespace(token_principal={"role": "admin", "username": "t"}),
        session={},
    )
    assert routes._signed_in_admin(request) is False


def test_nobody_signed_in_is_refused(monkeypatch):
    _window(monkeypatch)
    anyone = TestClient(app)
    assert anyone.post("/api/server-edition/office/serve").status_code == 401
    assert anyone.post("/api/server-edition/office/stop").status_code == 401


def test_the_writes_are_rate_limited_like_other_sensitive_actions():
    text = (ROOT / "app/routes/office_serving.py").read_text(encoding="utf-8")
    for name in ("def serve_office(", "def stop_serving_office("):
        before = text[: text.index(name)].rstrip().splitlines()[-1]
        assert before == '@limiter.limit("5/minute")', name


def test_the_session_cookie_is_not_sent_from_another_website():
    # what keeps another website from making these requests, as for every
    # other write: the session cookie is SameSite=Strict
    main = (ROOT / "app/main.py").read_text(encoding="utf-8")
    assert 'same_site="strict"' in main
    assert '"/api/server-edition",' in main  # an administrator's writes


def test_stop_on_a_served_copy_writes_its_line_and_says_where(
    client, db_session, monkeypatch
):
    _window(monkeypatch, served=True, secret=False)
    monkeypatch.setattr(routes.socket, "gethostname", lambda: "FRONTDESK")
    st = client.get("/api/server-edition/office").json()
    assert st["kind"] == "served" and st["can_ask_to_stop"] is True
    r = client.post("/api/server-edition/office/stop")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["host"] == "FRONTDESK" and "FRONTDESK" in out["steps"][0]
    assert "Stop serving the office" in out["steps"][2]
    row = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "office_serving")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert row.action == "STOP" and "stop serving the office" in row.new_values["what"]


def test_stop_is_refused_on_a_copy_that_is_not_served(client, monkeypatch):
    _window(monkeypatch)
    r = client.post("/api/server-edition/office/stop")
    assert r.status_code == 409 and r.json()["detail"] == serving.NOT_SERVING


def test_the_server_never_starts_a_program():
    text = (ROOT / "app/routes/office_serving.py").read_text(encoding="utf-8")
    for word in (
        "subprocess",
        "Popen",
        "startfile",
        "windows_elevation",
        "run_elevated",
    ):
        assert word not in text, word


def test_health_says_served_only_on_the_installed_server(client, monkeypatch):
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    monkeypatch.delenv("SLOWBOOKS_OFFICE_HOST", raising=False)
    assert "served" not in client.get("/health").json()
    # a quick trial (--serve-lan by hand) serves this account's own books
    monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
    assert "served" not in client.get("/health").json()
    monkeypatch.setenv("SLOWBOOKS_OFFICE_HOST", "1")
    assert client.get("/health").json()["served"] is True
    monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "0")
    assert "served" not in client.get("/health").json()


def test_a_quick_trial_is_served_but_is_not_stopped_from_here(client, monkeypatch):
    _window(monkeypatch, served=True, secret=False, host=False)
    st = client.get("/api/server-edition/office").json()
    assert st["kind"] == "served" and st["message"] == serving.TRIAL_SERVING
    assert st["can_start"] is False and st["can_ask_to_stop"] is False
    r = client.post("/api/server-edition/office/stop")
    assert r.status_code == 409 and r.json()["detail"] == serving.TRIAL_SERVING
    assert client.post("/api/server-edition/office/serve").status_code == 409


def test_only_the_startup_tasks_run_is_named_the_office_host():
    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    main = source[source.index("def main(") :]
    pop = main.index('os.environ.pop("SLOWBOOKS_OFFICE_HOST", None)')
    name = main.index('os.environ["SLOWBOOKS_OFFICE_HOST"] = "1"')
    assert pop < name
    assert "if args.serve_lan and args.data_dir:" in main[pop:name]
    # the script's task is that run
    text = (ROOT / "scripts/windows/serveredition-install.ps1").read_text(
        encoding="utf-8"
    )
    assert '"--serve-lan --port $Port --data-dir `"$ServerData`""' in text


# ---------------------------------------------------------------------------
# The launcher's part
# ---------------------------------------------------------------------------


@pytest.fixture
def bridge(monkeypatch, tmp_path):
    """The window's bridge on a made-up Windows computer."""
    windows = FakeWindows()
    state = {"computer": _computer(tmp_path), "probe": "other"}
    monkeypatch.setattr(dl, "_this_computer", lambda: state["computer"])
    monkeypatch.setattr(dl, "_windows_seam", lambda: windows)
    monkeypatch.setattr(
        dl,
        "_office_probe",
        lambda port: (
            state["probe"](port) if callable(state["probe"]) else state["probe"]
        ),
    )
    monkeypatch.setattr(dl, "_office_addresses", lambda: ["http://FRONTDESK:3001"])
    monkeypatch.setattr(dl.sys, "platform", "win32")
    api = dl.PickerApi(3001)
    return SimpleNamespace(api=api, windows=windows, state=state, tmp=tmp_path)


def test_with_books_the_launcher_wants_the_servers_ticket(bridge):
    for ticket in ("", "serve.1.a.b", None):
        out = bridge.api.serve_office(ticket)
        assert out["state"] == "refused"
        assert out["message"] == serving.SIGN_IN_FIRST
    assert bridge.windows.ran == []


def test_a_ticket_is_taken_once(bridge):
    ticket = serving.make_ticket("serve", bridge.api._window_secret)
    assert bridge.api.serve_office(ticket)["state"] == "serving"
    again = bridge.api.serve_office(ticket)
    assert again["state"] == "refused" and again["message"] == serving.SIGN_IN_FIRST
    assert len(bridge.windows.ran) == 1


def test_another_windows_ticket_is_refused(bridge):
    ticket = serving.make_ticket("serve", secrets.token_urlsafe(32))
    assert bridge.api.serve_office(ticket)["state"] == "refused"
    assert bridge.windows.ran == []


def test_a_first_run_with_no_company_needs_no_ticket(bridge):
    bridge.state["computer"] = _computer(bridge.tmp / "new", books=False)
    bridge.state["probe"] = "none"
    out = bridge.api.serve_office("")
    assert out["state"] == "serving"
    assert out["addresses"] == ["http://FRONTDESK:3001"]
    assert serving.NEW_BOOKS_NOTE in out["notes"]
    assert out["window_closed_company"] is True
    # the day is noted beside this account's own copies
    assert serving.served_since(bridge.state["computer"].data_dir)


def test_the_open_companys_server_is_let_go_of_when_the_script_stopped_it(bridge):
    stopped = SimpleNamespace(poll=lambda: 1)
    bridge.api._server = stopped
    ticket = serving.make_ticket("serve", bridge.api._window_secret)
    out = bridge.api.serve_office(ticket)
    assert out["state"] == "serving" and out["window_closed_company"] is True
    assert bridge.api._server is None


def test_a_declined_prompt_leaves_the_open_company_as_it_was(bridge):
    running = SimpleNamespace(poll=lambda: None)
    bridge.api._server = running
    bridge.windows.outcome = ("declined", 0)
    ticket = serving.make_ticket("serve", bridge.api._window_secret)
    out = bridge.api.serve_office(ticket)
    assert out["state"] == "declined" and out["window_closed_company"] is False
    assert bridge.api._server is running
    assert serving.served_since(bridge.state["computer"].data_dir) == ""


def test_a_failure_after_the_company_was_closed_says_so(bridge):
    bridge.api._server = SimpleNamespace(poll=lambda: 1)
    bridge.windows.outcome = ("exited", 13)
    ticket = serving.make_ticket("serve", bridge.api._window_secret)
    out = bridge.api.serve_office(ticket)
    assert out["state"] == "failed" and out["window_closed_company"] is True
    assert bridge.api._server is None


def test_a_failure_before_anything_was_touched_keeps_the_company_open(bridge):
    running = SimpleNamespace(poll=lambda: None)
    bridge.api._server = running
    bridge.windows.outcome = ("exited", 11)
    ticket = serving.make_ticket("serve", bridge.api._window_secret)
    out = bridge.api.serve_office(ticket)
    assert out["state"] == "failed" and out["window_closed_company"] is False
    assert bridge.api._server is running


def test_the_seam_failing_is_an_answer_not_a_traceback(bridge, monkeypatch):
    def boom():
        raise OSError("no such call here")

    monkeypatch.setattr(dl, "_windows_seam", boom)
    ticket = serving.make_ticket("serve", bridge.api._window_secret)
    out = bridge.api.serve_office(ticket)
    assert out["state"] == "refused" and out["message"] == serving.COULD_NOT_ASK


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_the_bridge_refuses_off_windows_without_touching_windows(
    bridge, monkeypatch, platform
):
    bridge.state["computer"] = _computer(bridge.tmp / "m", platform=platform)
    monkeypatch.setattr(dl.sys, "platform", platform)
    monkeypatch.setattr(dl, "_windows_seam", lambda: pytest.fail("not on Windows"))
    out = bridge.api.serve_office("")
    assert out["state"] == "refused" and out["message"] == serving.ELSEWHERE[platform]
    st = bridge.api.office_serving_state()
    assert st["refusal"] == serving.ELSEWHERE[platform] and st["served"] is False
    assert bridge.api.stop_serving_office()["state"] == "refused"


def test_the_state_the_page_reads(bridge):
    st = bridge.api.office_serving_state()
    assert st["refusal"] == "" and st["needs_sign_in"] is True and st["served"] is False
    assert st["addresses"] == ["http://FRONTDESK:3001"]
    assert st["warning"] == ""
    bridge.windows.before = True
    assert bridge.api.office_serving_state()["warning"] == serving.SERVED_BEFORE_WARNING
    bridge.state["probe"] = "served"
    st = bridge.api.office_serving_state()
    assert st["served"] is True and st["refusal"] == serving.ALREADY_SERVED
    assert st["warning"] == ""


def test_stop_from_the_window(bridge):
    answers = iter(["served", "none"])
    bridge.state["probe"] = lambda port: next(answers)
    serving.write_marker(bridge.state["computer"].data_dir, datetime(2027, 1, 4))
    out = bridge.api.stop_serving_office()
    assert out["state"] == "stopped"
    assert "as they were on 2027-01-04" in out["copies_note"]
    assert bridge.windows.ran[0][1].endswith("-FromApp -KeepProcessId 4242")
    # this computer is no longer marked as serving: the next start is the list
    assert serving.marked_as_serving(bridge.state["computer"].data_dir) is False


def test_stop_from_the_window_on_a_firms_install_names_no_company_list(
    bridge, monkeypatch
):
    """A firm's install has no list of company files in the window: after
    Stop serving the sentence and the button say what opens instead."""
    monkeypatch.setattr(dl, "install_has_firm", lambda: True)
    answers = iter(["served", "none"])
    bridge.state["probe"] = lambda port: next(answers)
    serving.write_marker(bridge.state["computer"].data_dir, datetime(2027, 1, 4))
    out = bridge.api.stop_serving_office()
    assert out["state"] == "stopped"
    assert out["copies_note"] == (
        "SlowBooks Pro on this computer opens your own copies, "
        "as they were on 2027-01-04."
    )
    assert out["after_label"] == "Open SlowBooks Pro"
    # and the page puts that on its button
    source = Path(dl.__file__).read_text(encoding="utf-8")
    assert (
        "if (out.after_label) document.getElementById('list-btn').textContent"
        " = out.after_label;" in source
    )


def test_stop_from_the_window_with_no_firm_profile_says_the_company_list(
    bridge, monkeypatch
):
    monkeypatch.setattr(dl, "install_has_firm", lambda: False)
    answers = iter(["served", "none"])
    bridge.state["probe"] = lambda port: next(answers)
    out = bridge.api.stop_serving_office()
    assert out["copies_note"] == (
        "The company list on this computer shows your own copies, "
        "as they were when serving started."
    )
    assert "after_label" not in out


def test_opening_the_served_copy_opens_this_computers_own_address(bridge, monkeypatch):
    import webbrowser

    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    assert bridge.api.open_served_office()["success"] is False  # not served
    bridge.state["probe"] = "served"
    bridge.api._server = SimpleNamespace(poll=lambda: None)  # a company is open
    assert bridge.api.open_served_office() == {"success": True}
    assert opened == ["http://localhost:3001"]


def test_the_probe_reads_served_from_health(monkeypatch):
    class Answer:
        def __init__(self, body):
            self.body = body

        def read(self, n=-1):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Opener:
        def __init__(self, body):
            self.body = body

        def open(self, url, timeout=0):
            assert url == "http://127.0.0.1:3001/health"
            if self.body is None:
                raise OSError("refused")
            return Answer(self.body)

    for body, expected in (
        (b'{"status": "ok", "served": true}', "served"),
        (b'{"status": "ok"}', "other"),
        (b'{"status": "ok", "served": "true"}', "other"),
        (b"<html>", "none"),
        (None, "none"),
    ):
        monkeypatch.setattr(
            dl.urllib.request, "build_opener", lambda *a, body=body: Opener(body)
        )
        assert dl._office_probe(3001) == expected


def test_only_the_bridge_methods_are_public():
    # pywebview exposes every public attribute of the bridge to the page
    public = {n for n in vars(dl.PickerApi) if not n.startswith("_")}
    assert {
        "office_serving_state",
        "serve_office",
        "stop_serving_office",
        "open_served_office",
    } <= public
    api = dl.PickerApi(0)
    assert [n for n in vars(api) if not n.startswith("_")] == []


def test_a_serving_computers_window_opens_on_the_office_page():
    page = dl.OFFICE_HOST_HTML
    assert "This computer serves the office." in page
    for call in (
        "office_serving_state()",
        "open_served_office()",
        "stop_serving_office()",
    ):
        assert f"window.pywebview.api.{call}" in page
    assert "list_companies" not in page  # this account's copies are not shown
    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    run = source[source.index("def run_window(") :]
    assert "first_page = OFFICE_HOST_HTML" in run and "html=first_page" in run


def test_the_office_pages_script_parses(tmp_path):
    page = dl.OFFICE_HOST_HTML
    assert page.count("<script>") == 1 and page.count("</script>") == 1
    script = page[page.index("<script>") + len("<script>") : page.index("</script>")]
    path = tmp_path / "host.js"
    path.write_text(script, encoding="utf-8")
    subprocess.run(["node", "--check", str(path)], check=True)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_the_page_sends_nothing_that_could_reach_the_command_line():
    assert "API.post('/server-edition/office/serve')" in JS
    assert "API.post('/server-edition/office/stop')" in JS
    assert "api.serve_office(go.ticket)" in JS
    # no port, path or switch is typed or sent
    assert "<input" not in JS and "port" not in JS.lower().replace("support", "")


def test_the_page_is_loaded_and_settings_shows_the_section():
    index = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/serve_office.js"></script>' in index
    settings = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    assert 'id="settings-serve-office"' in settings
    assert "SettingsPage.loadServeOffice();" in settings
    assert "window.ServeOffice = ServeOffice;" in JS


def test_the_words_say_what_will_happen():
    text = " ".join(serving.WHAT_WILL_HAPPEN)
    for words in (
        "whenever it is on",
        "only this computer's administrators",
        "in a browser",
        "Windows will ask for permission once",
        "http://localhost:3001",
    ):
        assert words in text, words
    assert "PowerShell" not in text and "MCP" not in text


def test_the_marker_is_json(tmp_path):
    serving.write_marker(tmp_path, datetime(2027, 1, 4, 9, 30, 12, 999))
    data = json.loads((tmp_path / serving.MARKER_NAME).read_text())
    assert data == {"since": "2027-01-04T09:30:12", "port": 3001}


# ---------------------------------------------------------------------------
# The Windows calls, with Windows itself faked
#
# windows_elevation.py cannot run here. These only prove its own Python:
# the structures build, every call it names is made, and each answer from
# Windows becomes the outcome office_serving expects. Whether Windows
# behaves as assumed is for the list at the top of this file.
# ---------------------------------------------------------------------------


class _FakeDll:
    def __init__(self, calls, behavior):
        self._calls, self._behavior = calls, behavior

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        fn = _FakeFn(name, self._calls, self._behavior)
        setattr(self, name, fn)
        return fn


class _FakeFn:
    def __init__(self, name, calls, behavior):
        self.name, self._calls, self._behavior = name, calls, behavior

    def __call__(self, *args):
        self._calls.append(self.name)
        return self._behavior.get(self.name, lambda *a: 1)(*args)


def _fake_windows(monkeypatch, behavior, last_error=0):
    import ctypes

    from app.services import windows_elevation

    calls = []
    monkeypatch.setattr(
        ctypes, "WinDLL", lambda name, **kw: _FakeDll(calls, behavior), raising=False
    )
    monkeypatch.setattr(ctypes, "get_last_error", lambda: last_error, raising=False)
    return windows_elevation.Windows(), calls


def _started(handle=77):
    def shell_execute(info_ref):
        info = info_ref._obj
        assert info.lpVerb == "runas"
        assert info.lpFile == PS
        assert info.lpParameters == "-File x"
        assert info.nShow == 0  # no window
        assert info.fMask == 0x40 | 0x100 | 0x400
        info.hProcess = handle
        return 1

    return shell_execute


def _exit_code(value):
    def get(handle, code_ref):
        code_ref._obj.value = value
        return 1

    return get


def test_the_prompt_accepted_and_the_script_ended(monkeypatch):
    windows, calls = _fake_windows(
        monkeypatch,
        {
            "ShellExecuteExW": _started(),
            "WaitForSingleObject": lambda h, ms: 0,
            "GetExitCodeProcess": _exit_code(13),
            "CoInitializeEx": lambda *a: 0,
        },
    )
    assert windows.run_elevated(PureWindowsPath(PS), "-File x", 60) == ("exited", 13)
    assert calls == [
        "CoInitializeEx",
        "ShellExecuteExW",
        "WaitForSingleObject",
        "GetExitCodeProcess",
        "CloseHandle",
        "CoUninitialize",
    ]


def test_the_prompt_declined(monkeypatch):
    windows, calls = _fake_windows(
        monkeypatch, {"ShellExecuteExW": lambda info: 0}, last_error=1223
    )
    assert windows.run_elevated(PureWindowsPath(PS), "-File x", 60) == ("declined", 0)
    assert "WaitForSingleObject" not in calls


def test_the_prompt_could_not_be_shown(monkeypatch):
    windows, _ = _fake_windows(
        monkeypatch, {"ShellExecuteExW": lambda info: 0}, last_error=2
    )
    assert windows.run_elevated(PureWindowsPath(PS), "-File x", 60) == ("failed", 2)


def test_a_script_still_running_is_a_timeout(monkeypatch):
    waits = []
    windows, calls = _fake_windows(
        monkeypatch,
        {
            "ShellExecuteExW": _started(),
            "WaitForSingleObject": lambda h, ms: waits.append(ms) or 0x102,
        },
    )
    assert windows.run_elevated(PureWindowsPath(PS), "-File x", 90) == ("timeout", 0)
    assert waits == [90000] and "CloseHandle" in calls


@pytest.mark.parametrize(
    "kind, is_admin, expected",
    [
        (3, 0, "administrator"),  # an administrator's account, limited now
        (2, 1, "administrator"),  # already elevated
        (1, 1, "administrator"),  # one token: the prompt is off
        (1, 0, "standard"),
    ],
)
def test_the_windows_account(monkeypatch, kind, is_admin, expected):
    def token_information(token, what, out_ref, size, needed_ref):
        assert what == 18  # TokenElevationType
        out_ref._obj.value = kind
        return 1

    windows, _ = _fake_windows(
        monkeypatch,
        {
            "GetTokenInformation": token_information,
            "IsUserAnAdmin": lambda: is_admin,
        },
    )
    assert windows.account_kind() == expected


def test_an_account_that_cannot_be_read_is_standard(monkeypatch):
    windows, _ = _fake_windows(monkeypatch, {"OpenProcessToken": lambda *a: 0})
    assert windows.account_kind() == "standard"


def test_the_system_folder_is_asked_of_windows(monkeypatch):
    def system_directory(buffer, size):
        buffer.value = SYS32
        return len(SYS32)

    windows, _ = _fake_windows(monkeypatch, {"GetSystemDirectoryW": system_directory})
    assert str(windows.system_directory()).replace("/", "\\") == SYS32
    text = (ROOT / "app/services/windows_elevation.py").read_text(encoding="utf-8")
    # where Windows' folders are is never read from a variable
    for name in ("SystemRoot", "ProgramFiles", "ProgramData", "windir", "PATH"):
        assert f'environ["{name}"]' not in text and f'environ.get("{name}"' not in text
    assert "os.environ" not in text


def test_program_files_is_asked_of_windows(monkeypatch):
    import ctypes

    keep = ctypes.create_unicode_buffer(PF)

    def known_folder(guid_ref, flags, token, out_ref):
        assert guid_ref._obj.Data1 in (0x905E63B6, 0x62AB5D82)
        out_ref._obj.value = ctypes.addressof(keep)
        return 0

    windows, calls = _fake_windows(monkeypatch, {"SHGetKnownFolderPath": known_folder})
    assert str(windows.program_files()) == PF
    assert "CoTaskMemFree" in calls
    assert windows.served_before() is False  # no such folder on this machine
    windows, _ = _fake_windows(monkeypatch, {"SHGetKnownFolderPath": lambda *a: 1})
    with pytest.raises(OSError):
        windows.program_files()
    assert windows.served_before() is False


# ---------------------------------------------------------------------------
# A serving computer whose served books do not answer
# ---------------------------------------------------------------------------


def test_the_note_says_whether_this_computer_still_serves(tmp_path):
    assert serving.marked_as_serving(tmp_path) is False
    serving.write_marker(tmp_path, datetime(2027, 1, 4, 9, 30))
    assert serving.marked_as_serving(tmp_path) is True
    serving.mark_stopped(tmp_path, datetime(2027, 2, 1, 8, 0))
    assert serving.marked_as_serving(tmp_path) is False
    # the day serving started is still known, for what the list says
    assert serving.served_since(tmp_path) == "2027-01-04"
    # served again: marked again, from the new day
    serving.write_marker(tmp_path, datetime(2027, 3, 1, 8, 0))
    assert serving.marked_as_serving(tmp_path) is True
    assert serving.served_since(tmp_path) == "2027-03-01"
    # a note that cannot be read marks nothing, and stopping with none is quiet
    (tmp_path / serving.MARKER_NAME).write_text("{", encoding="utf-8")
    assert serving.marked_as_serving(tmp_path) is False
    (tmp_path / serving.MARKER_NAME).unlink()
    serving.mark_stopped(tmp_path)
    assert not (tmp_path / serving.MARKER_NAME).exists()


@pytest.mark.parametrize(
    "platform, answer, marked, page",
    [
        ("win32", "served", True, "office"),
        ("win32", "served", False, "office"),
        # marked as serving and the served books do not say so: never the
        # company list, whatever does or does not answer on the port
        ("win32", "none", True, "waiting"),
        ("win32", "other", True, "waiting"),
        ("win32", "none", False, "companies"),
        ("win32", "other", False, "companies"),
        ("darwin", "none", True, "companies"),
        ("linux", "served", True, "companies"),
    ],
)
def test_which_page_the_window_opens_on(platform, answer, marked, page):
    assert serving.first_page(platform, answer, marked) == page


def test_the_launcher_asks_the_note_and_the_port(tmp_path, monkeypatch):
    monkeypatch.setattr(dl.sys, "platform", "win32")
    monkeypatch.setattr(dl, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(dl, "_office_probe", lambda port: "none")
    assert dl._first_page_kind() == "companies"
    serving.write_marker(tmp_path, datetime(2027, 1, 4))
    assert dl._first_page_kind() == "waiting"
    monkeypatch.setattr(dl, "_office_probe", lambda port: "served")
    assert dl._first_page_kind() == "office"
    monkeypatch.setattr(dl, "_office_probe", lambda port: "none")
    serving.mark_stopped(tmp_path)
    assert dl._first_page_kind() == "companies"


def test_the_window_never_opens_the_last_company_while_the_office_does_not_answer():
    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    run = source[source.index("def run_window(") :]
    chosen = run[run.index("first_page = PICKER_HTML") : run.index("html=first_page")]
    assert 'kind == "waiting"' in chosen
    waiting = chosen[chosen.index('kind == "waiting"') :]
    assert "first_page = OFFICE_WAITING_HTML" in waiting
    assert "api._auto_open = False" in waiting
    assert "first_page = OFFICE_HOST_HTML" in chosen


def test_the_waiting_page_says_whose_books_are_whose():
    page = dl.OFFICE_WAITING_HTML
    assert "This computer serves the office&rsquo;s books." in page
    assert "They are not answering yet." in page
    assert "may still be starting after a restart" in page
    assert ">Try again</button>" in page
    assert "Open the copies on this computer as they were" in page
    assert "They are not the office&rsquo;s books" in page
    for call in ("office_waiting_state()", "office_try_again()", "open_own_copies()"):
        assert f"window.pywebview.api.{call}" in page
    assert "list_companies" not in page
    assert page.count("<script>") == 1 and page.count("</script>") == 1


def test_the_waiting_pages_script_parses(tmp_path):
    page = dl.OFFICE_WAITING_HTML
    script = page[page.index("<script>") + len("<script>") : page.index("</script>")]
    path = tmp_path / "waiting.js"
    path.write_text(script, encoding="utf-8")
    subprocess.run(["node", "--check", str(path)], check=True)


class _Loaded:
    def __init__(self):
        self.pages = []

    def load_html(self, html):
        self.pages.append(html)

    def set_title(self, title):
        pass


def test_try_again_and_the_copies_button(tmp_path, monkeypatch):
    monkeypatch.setattr(dl.sys, "platform", "win32")
    monkeypatch.setattr(dl, "get_data_dir", lambda: tmp_path)
    serving.write_marker(tmp_path, datetime(2027, 1, 4))
    api = dl.PickerApi(0)
    api._window = _Loaded()
    monkeypatch.setattr(dl, "_office_probe", lambda port: "none")
    assert api.office_waiting_state() == {"served_since": "2027-01-04"}
    assert api.office_try_again() == {"served": False}
    assert api._window.pages == []
    monkeypatch.setattr(dl, "_office_probe", lambda port: "served")
    assert api.office_try_again() == {"served": True}
    assert api._window.pages == [dl.OFFICE_HOST_HTML]
    # the copies: the list, by the person's own press, opening nothing itself
    api._auto_open = True
    assert api.open_own_copies() == {"success": True}
    import time

    for _ in range(500):  # the list is loaded a moment after the answer
        if len(api._window.pages) == 2:
            break
        time.sleep(0.01)
    assert api._window.pages[1] == dl.PICKER_HTML
    assert api._auto_open is False
    # pressing it does not unmark the computer: the next start asks again
    assert serving.marked_as_serving(tmp_path) is True


# ---------------------------------------------------------------------------
# PowerShell ended without the set-up's script having run
# ---------------------------------------------------------------------------


def test_a_set_up_that_never_started_does_not_point_at_a_log_that_is_not_there(
    tmp_path,
):
    # the folder the script makes first is not there afterwards, and the
    # ending is none of the script's own: PowerShell did not run it
    windows = FakeWindows(outcome=("exited", 1), ran_script=False)
    out = serving.start(_computer(tmp_path), windows, _own_server, [])
    assert out["state"] == "failed"
    assert out["message"] == serving.NOT_STARTED
    assert out["log"] == "" and serving.INSTALL_LOG not in out["message"]
    assert "could not start" in out["message"]
    assert "policy on this computer may be stopping PowerShell scripts" in (
        out["message"]
    )
    assert out["window_closed_company"] is False
    assert out["exit_code"] == 1


def test_a_failure_of_the_scripts_own_still_names_the_log(tmp_path):
    # the script ran: its folder is there afterwards
    windows = FakeWindows(outcome=("exited", 1))
    out = serving.start(_computer(tmp_path), windows, _own_server, [])
    assert "policy" not in out["message"]
    assert out["state"] == "failed" and out["log"] == serving.INSTALL_LOG
    assert serving.INSTALL_LOG in out["message"]
    assert "Nothing is deleted" in out["message"]


def test_where_the_folder_was_there_before_the_message_covers_both(tmp_path):
    # a computer that served before: whether the script ran cannot be told
    # from the folder, so the message sends nobody to a log without saying
    # it may not be this try's
    windows = FakeWindows(outcome=("exited", 1), ran_script=False)
    windows.before = True
    out = serving.start(_computer(tmp_path), windows, _own_server, [])
    assert out["state"] == "failed"
    assert serving.INSTALL_LOG in out["message"]
    assert "policy on this computer may be stopping PowerShell scripts" in (
        out["message"]
    )
    # a failure the script names is its own sentence, as before
    for code in (12, 13):
        again = FakeWindows(outcome=("exited", code))
        out = serving.start(_computer(tmp_path), again, _own_server, [])
        assert "policy" not in out["message"], code
