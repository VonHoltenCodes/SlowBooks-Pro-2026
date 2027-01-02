"""Automatic updates (#1991): the quiet meter, where it is offered, the
choice and who may change it, its audit lines and the notice.

The Windows answers come from a stand-in; nothing here contacts the update
address, and nothing is installed.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.users import User
from app.routes import system as system_routes
from app.services import (
    auth as auth_service,
    auto_update,
    auto_update_admin,
    auto_update_host,
    auto_update_windows,
    quiet_meter,
)
from tests.test_served_companies import (  # noqa: F401  (the fixture and helpers)
    A_PW,
    B_PW,
    _sign_in,
    served,
)

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)


class _Win:
    """Windows' answers, as the tests set them."""

    SERVER_TASK = auto_update_windows.SERVER_TASK

    def __init__(
        self,
        mode="all-users",
        system=True,
        task=True,
        program_data=None,
        problem="",
        cannot_make=False,
    ):
        self.mode = mode
        self.system = system
        self.task = task
        self._program_data = program_data
        self.problem = problem
        self.cannot_make = cannot_make
        self.made = []

    def install_mode(self, exe_dir):
        return self.mode

    def running_as_system(self):
        return self.system

    def task_exists(self, name):
        assert name == "SlowBooksProServer"
        return self.task

    def program_data(self):
        return self._program_data

    def folder_problem(self, path):
        return self.problem

    def make_private_dir(self, path):
        if self.cannot_make:
            raise OSError("another account has access to it")
        self.made.append(Path(path))
        Path(path).mkdir(parents=True, exist_ok=True)


def _detect(win=None, **facts):
    given = {
        "platform": "win32",
        "frozen": True,
        "desktop": True,
        "server_mode": False,
        "exe_dir": Path("C:/Program Files/SlowBooks Pro 2026"),
        "environ": {"LOCALAPPDATA": "C:/Users/pat/AppData/Local"},
        "user_home": Path("/Users/pat"),
    }
    given.update(facts)
    return auto_update_host.detect(win=win, **given)


@pytest.fixture(autouse=True)
def _fresh():
    auto_update_host.forget()
    quiet_meter.reset()
    yield
    auto_update_host.forget()
    quiet_meter.reset()


# ---------------------------------------------------------------------------
# The quiet meter
# ---------------------------------------------------------------------------


def test_the_meter_counts_what_is_in_flight():
    assert quiet_meter.in_flight() == 0
    quiet_meter.enter()
    quiet_meter.enter()
    assert quiet_meter.in_flight() == 2
    quiet_meter.leave()
    quiet_meter.leave()
    assert quiet_meter.in_flight() == 0


def test_a_server_that_just_started_is_not_yet_known_to_be_quiet():
    quiet_meter.reset(started=1000.0)
    assert quiet_meter.seconds_since_activity(now=1000.0 + 60) == 60
    assert not auto_update.is_quiet(0, quiet_meter.seconds_since_activity(now=1060.0))
    assert auto_update.is_quiet(0, quiet_meter.seconds_since_activity(now=1900.0))


@pytest.mark.parametrize(
    "method, path, token, counted",
    [
        ("GET", "/api/invoices", False, True),
        ("POST", "/api/invoices", False, True),
        ("POST", "/api/invoices", True, True),
        # a program that only reads is not someone working
        ("GET", "/api/invoices", True, False),
        ("HEAD", "/api/invoices", True, False),
        # nobody working: the liveness check, the update's own questions
        ("GET", "/health", False, False),
        ("GET", "/api/system", False, False),
        ("GET", "/api/system/update-check", False, False),
        ("GET", "/api/system/app-update/status", False, False),
        ("GET", "/api/system/auto-update", False, False),
        ("GET", "/api/mercury/status", False, False),
        # the page's own files
        ("GET", "/static/js/app.js", False, False),
        ("GET", "/", False, False),
    ],
)
def test_what_is_activity(method, path, token, counted):
    quiet_meter.reset(started=0.0)
    quiet_meter.touch(method, path, token)
    assert (quiet_meter._last_activity is not None) is counted


def test_the_meter_is_two_numbers_and_no_lock():
    """It is on every request's path: no lock, no log line, nothing written."""
    source = (ROOT / "app/services/quiet_meter.py").read_text("utf-8")
    code = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    for word in ("threading", "Lock", "logging", "open(", "print("):
        assert word not in code


def test_a_signed_in_request_is_activity_and_leaves_nothing_in_flight(client):
    quiet_meter.reset(started=0.0)
    assert client.get("/api/settings").status_code == 200
    assert quiet_meter._last_activity is not None
    assert quiet_meter.in_flight() == 0


def test_health_checks_and_the_update_poller_are_not_activity(client, monkeypatch):
    quiet_meter.reset(started=0.0)
    seen = []
    monkeypatch.setattr(quiet_meter, "enter", lambda: seen.append("enter"))
    for path in ("/health", "/api/system/update-check", "/api/system/auto-update"):
        assert client.get(path).status_code == 200
    assert quiet_meter._last_activity is None
    assert seen == []


def test_a_request_nobody_is_signed_in_for_is_not_activity():
    quiet_meter.reset(started=0.0)
    anonymous = TestClient(app)
    anonymous.get("/api/invoices", headers={"Authorization": "Bearer nothing"})
    assert quiet_meter._last_activity is None
    assert quiet_meter.in_flight() == 0


def test_a_tokens_read_is_not_activity_and_its_write_is(client):
    r = client.post(
        "/api/tokens", json={"label": f"t-{secrets.token_hex(3)}", "role": "bookkeeper"}
    )
    assert r.status_code == 201, r.text
    token = TestClient(app)
    token.headers["Authorization"] = f"Bearer {r.json()['token']}"
    quiet_meter.reset(started=0.0)
    assert token.get("/api/customers").status_code == 200
    assert quiet_meter._last_activity is None
    assert token.post("/api/customers", json={"name": "Cedar Row"}).status_code in (
        200,
        201,
    )
    assert quiet_meter._last_activity is not None


def test_a_refused_request_still_leaves_nothing_in_flight(client):
    assert client.get("/api/no-such-route").status_code == 404
    assert quiet_meter.in_flight() == 0


# ---------------------------------------------------------------------------
# A folder for SYSTEM and Administrators alone
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sddl",
    [
        auto_update_windows.PRIVATE_SDDL,
        "O:BAD:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)",
        "O:SYD:AI(A;OICIID;FA;;;SY)(A;OICIID;FA;;;BA)",
        "O:S-1-5-32-544D:P(A;;FA;;;S-1-5-18)",
        "O:BAG:SYD:P(A;OICI;FA;;;SY)S:AI(AU;SAFA;FA;;;WD)",
    ],
)
def test_a_folder_left_to_system_and_administrators(sddl):
    assert auto_update_windows.sddl_problem(sddl) == ""


@pytest.mark.parametrize(
    "sddl",
    [
        "",
        "garbage",
        "O:BA",  # no access list: access for everyone
        "O:BAD:P",  # an empty one
        "O:BUD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)",  # owned by Users
        "O:S-1-5-21-1-2-3-1001D:P(A;OICI;FA;;;SY)",  # owned by a person
        "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)",  # Users read
        "O:BAD:P(A;OICI;FA;;;SY)(A;;0x100002;;;AU)",  # Authenticated Users write
        "O:BAD:P(A;OICI;FA;;;SY)(A;OICIIO;GA;;;CO)",  # Creator Owner
        "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;WD)",  # Everyone
        "O:BAD:P(D;OICI;FA;;;BU)(A;OICI;FA;;;SY)",  # a deny entry
        "O:BAD:P(A;OICI;FA;;;BA)",  # SYSTEM has none
        "O:BAD:P(A;OICI;FA;;;SY)(XA;OICI;FA;;;BA;(x))",  # a conditional entry
    ],
)
def test_a_folder_open_to_anyone_else_is_a_problem(sddl):
    assert auto_update_windows.sddl_problem(sddl) != ""


def test_the_uninstall_key_is_the_installers_appid():
    iss = (ROOT / "packaging/windows/SlowBooksPro.iss").read_text("utf-8")
    assert "AppId={{f67ccf1c-2072-4f4a-9102-4e3897758a97}" in iss
    assert auto_update_windows.UNINSTALL_KEY.endswith(
        "{f67ccf1c-2072-4f4a-9102-4e3897758a97}_is1"
    )
    script = (ROOT / "scripts/windows/serveredition-install.ps1").read_text("utf-8")
    assert f'$TaskName = "{auto_update_windows.SERVER_TASK}"' in script


class _Registry:
    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CURRENT_USER = "HKCU"
    KEY_READ = 1
    KEY_WOW64_64KEY = 0x100
    KEY_WOW64_32KEY = 0x200
    REG_SZ = 1

    def __init__(self, paths):
        self.paths = paths  # {(root, view): path}

    def OpenKey(self, root, name, reserved, access):
        assert name == auto_update_windows.UNINSTALL_KEY
        view = access & ~self.KEY_READ
        if (root, view) not in self.paths:
            raise FileNotFoundError(name)
        return _Key(self.paths[(root, view)])

    def QueryValueEx(self, key, value):
        assert value == "Inno Setup: App Path"
        return key.path, self.REG_SZ


class _Key:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.mark.parametrize(
    "paths, mode",
    [
        ({("HKLM", 0x100): "/opt/sbp"}, "all-users"),
        ({("HKLM", 0x200): "/opt/sbp/"}, "all-users"),
        ({("HKCU", 0): "/opt/sbp"}, "per-user"),
        # registered, but for another folder than the copy that is running
        ({("HKLM", 0x100): "/opt/other"}, ""),
        ({}, ""),
    ],
)
def test_how_the_running_copy_was_installed(paths, mode):
    found = auto_update_windows.install_mode(Path("/opt/sbp"), _Registry(paths))
    assert found == mode


# ---------------------------------------------------------------------------
# Where it is offered
# ---------------------------------------------------------------------------


def test_a_windows_server_started_by_its_task_updates_overnight(tmp_path):
    win = _Win(program_data=tmp_path)
    install = _detect(win, server_mode=True)
    assert (install.kind, install.mode, install.offered) == (
        "server",
        "overnight",
        True,
    )
    assert install.places.home == tmp_path / "SlowBooksPro"
    # asking does not make the folder
    assert not install.places.home.exists()


@pytest.mark.parametrize(
    "win, reason",
    [
        (_Win(mode="per-user"), auto_update_host.SERVER_NOT_ALL_USERS),
        (_Win(mode=""), auto_update_host.SERVER_NOT_ALL_USERS),
        (_Win(system=False), auto_update_host.SERVER_NOT_THE_TASK),
        (_Win(task=False), auto_update_host.SERVER_NOT_THE_TASK),
        (_Win(program_data=None), auto_update_host.SERVER_FOLDER_OPEN),
    ],
)
def test_a_server_that_cannot_update_itself_says_why(win, reason):
    install = _detect(win, server_mode=True)
    assert not install.offered and install.places is None
    assert install.reason == reason


def test_a_server_whose_folder_is_open_to_others_is_not_offered(tmp_path):
    (tmp_path / "SlowBooksPro").mkdir()
    win = _Win(program_data=tmp_path, problem="another account has access to it")
    install = _detect(win, server_mode=True)
    assert not install.offered
    assert install.reason == auto_update_host.SERVER_FOLDER_OPEN


def test_the_folder_is_looked_at_every_time_on_a_running_server(tmp_path):
    # Who may write to the update folder can change while the server runs.
    # Saving looks at the folder as it is; the Settings screen used to read
    # what was found when the server started, and went on offering a choice
    # that could not be saved.
    (tmp_path / "SlowBooksPro").mkdir()
    win = _Win(program_data=tmp_path)
    found = _detect(win, server_mode=True)
    assert found.offered
    assert auto_update_host._folder_now(found, win) is found
    win.problem = "another account has access to it"
    now = auto_update_host._folder_now(found, win)
    assert not now.offered and now.places is None
    assert now.kind == "server" and now.reason == auto_update_host.SERVER_FOLDER_OPEN
    # restricted again: offered again, with no start of the server between
    win.problem = ""
    assert auto_update_host._folder_now(found, win) is found

    # a question Windows cannot answer is "not offered", never an error
    class _Broken(_Win):
        def folder_problem(self, path):
            raise OSError("no such privilege")

    broken = auto_update_host._folder_now(found, _Broken(program_data=tmp_path))
    assert not broken.offered and broken.reason == auto_update_host.SERVER_FOLDER_OPEN
    # a desktop copy, and a copy that is not offered, are left as found
    desktop = _detect(_Win(mode="per-user"))
    assert auto_update_host._folder_now(desktop, win) is desktop
    no = _detect(_Win(system=False), server_mode=True)
    assert auto_update_host._folder_now(no, win) is no


def test_a_folder_found_open_at_start_is_asked_about_again(monkeypatch):
    # not remembered for the life of the process: running the install
    # script again restricts the folder, and the choice comes back
    asked = []

    def detect(**facts):
        asked.append(1)
        if len(asked) == 1:
            return auto_update_host._no("server", auto_update_host.SERVER_FOLDER_OPEN)
        return auto_update_host._no("", auto_update_host.NOT_INSTALLED)

    monkeypatch.setattr(auto_update_host, "detect", detect)
    first = auto_update_host.this_install()
    assert first.reason == auto_update_host.SERVER_FOLDER_OPEN
    second = auto_update_host.this_install()
    assert second.reason == auto_update_host.NOT_INSTALLED and len(asked) == 2
    # any other answer is asked once
    assert auto_update_host.this_install() is second and len(asked) == 2


def test_the_windows_desktop_app_for_one_person_installs_at_close():
    install = _detect(_Win(mode="per-user"))
    assert (install.kind, install.mode) == ("desktop", "at-close")
    assert install.places.home.as_posix() == "C:/Users/pat/AppData/Local/SlowBooksPro"


def test_the_windows_desktop_app_for_everyone_prepares_and_asks():
    assert _detect(_Win(mode="all-users")).mode == "at-close-ask"


def test_a_copy_the_installer_did_not_put_in_is_not_offered():
    install = _detect(_Win(mode=""))
    assert not install.offered and install.reason == auto_update_host.NOT_INSTALLED


def test_the_mac_app_prepares_and_opens():
    install = _detect(None, platform="darwin")
    assert (install.kind, install.mode) == ("desktop", "mac-prepare")
    assert install.places.home == Path(
        "/Users/pat/Library/Application Support/SlowBooksPro"
    )


@pytest.mark.parametrize(
    "facts, reason",
    [
        ({"platform": "linux"}, auto_update.HOW_LINUX),
        ({"platform": "linux", "server_mode": True}, auto_update.HOW_LINUX),
        (
            {"platform": "darwin", "server_mode": True},
            auto_update_host.NOT_WINDOWS_SERVER,
        ),
        ({"frozen": False}, auto_update.HOW_SOURCE),
        (
            {"desktop": False, "docker": True, "platform": "linux"},
            auto_update.HOW_DOCKER,
        ),
        ({"desktop": False, "platform": "linux"}, auto_update.HOW_SOURCE),
    ],
)
def test_everywhere_else_one_sentence_says_how_it_is_updated(facts, reason):
    install = _detect(None, **facts)
    assert not install.offered and install.places is None
    assert install.reason == reason
    assert reason.count(".") == 1 or reason.count(";") == 1


def test_every_mode_says_what_will_happen_and_when():
    for mode in auto_update_host.MODES:
        install = auto_update_host.Install("desktop", mode, "")
        words = auto_update_host.how_it_works(install, 23)
        assert "3 days" in words and "When this is on" in words
    overnight = auto_update_host.how_it_works(
        auto_update_host.Install("server", "overnight", ""), 23
    )
    assert "between 11:00 PM and 3:00 AM" in overnight
    assert "15 minutes" in overnight and "backup of every" in overnight


@pytest.mark.parametrize(
    "hour, words", [(0, "12:00 AM"), (2, "2:00 AM"), (12, "12:00 PM"), (23, "11:00 PM")]
)
def test_an_hour_in_words(hour, words):
    assert auto_update_host.clock_hour(hour) == words


def test_the_test_run_itself_is_not_offered():
    install = auto_update_host.this_install()
    assert not install.offered and install.reason


# ---------------------------------------------------------------------------
# The routes
# ---------------------------------------------------------------------------


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    """The Windows desktop app, installed for one person, keeping its update
    files in a temporary folder."""
    install = auto_update_host.Install(
        "desktop", "at-close", "", auto_update.Places(tmp_path / "SlowBooksPro")
    )
    monkeypatch.setattr(auto_update_host, "_found", install)
    return install


def _rows(db):
    db.expire_all()
    return (
        db.query(AuditLog)
        .filter(AuditLog.table_name == "app_updates")
        .order_by(AuditLog.id)
        .all()
    )


def test_not_offered_here_with_the_sentence(client):
    st = client.get("/api/system/auto-update").json()
    assert st["offered"] is False and st["enabled"] is False
    assert st["reason"] in (auto_update.HOW_SOURCE, auto_update.HOW_DOCKER)
    r = client.put("/api/system/auto-update", json={"enabled": True, "hour": 2})
    assert r.status_code == 409 and r.json()["detail"] == st["reason"]


def test_it_is_off_until_an_administrator_turns_it_on(client, desktop):
    st = client.get("/api/system/auto-update").json()
    assert st["offered"] is True and st["enabled"] is False and st["hour"] == 2
    assert st["mode"] == "at-close" and "When this is on" in st["how"]
    assert not desktop.places.home.exists()  # reading writes nothing


def test_an_administrator_turns_it_on(client, desktop, db_session):
    r = client.put("/api/system/auto-update", json={"enabled": True, "hour": 4})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True and r.json()["hour"] == 4
    assert auto_update.load_settings(desktop.places.settings) == {
        "enabled": True,
        "hour": 4,
    }
    rows = _rows(db_session)
    assert len(rows) == 1
    assert rows[0].action == "SETTING" and rows[0].source == "admin"
    assert rows[0].old_values == {"enabled": False, "hour": 2}
    assert rows[0].new_values == {"enabled": True, "hour": 4}
    assert rows[0].username


def test_saving_the_same_choice_writes_no_audit_line(client, desktop, db_session):
    for _ in range(2):
        r = client.put("/api/system/auto-update", json={"enabled": True, "hour": 2})
        assert r.status_code == 200
    assert len(_rows(db_session)) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"enabled": "true", "hour": 2},
        {"enabled": 1, "hour": 2},
        {"enabled": True, "hour": 24},
        {"enabled": True, "hour": -1},
        {"enabled": True, "hour": "2"},
        {"hour": 2},
        # no address, path, version or checksum is taken from the browser
        {"enabled": True, "hour": 2, "url": "https://example.invalid/x.exe"},
        {"enabled": True, "hour": 2, "version": "99.0.0"},
        {"enabled": True, "hour": 2, "sha256": "0" * 64},
        {"enabled": True, "hour": 2, "install_now": True},
    ],
)
def test_a_choice_that_is_not_one_is_refused(client, desktop, body):
    r = client.put("/api/system/auto-update", json=body)
    assert r.status_code == 422, r.text
    assert not desktop.places.settings.exists()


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


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_only_an_administrator_changes_it(client, desktop, db_session, role):
    other = _signed_in(db_session, role)
    r = other.put("/api/system/auto-update", json={"enabled": True, "hour": 2})
    assert r.status_code == 403
    assert other.post("/api/system/auto-update/dismiss").status_code == 403
    assert not desktop.places.settings.exists()
    # every role reads whether it is on; none but an administrator the notice
    state = auto_update.new_state()
    auto_update.set_notice(state, "failed", "99.0.0", "It did not finish.", T0)
    auto_update.save_state(desktop.places.state, state)
    st = other.get("/api/system/auto-update")
    assert st.status_code == 200 and st.json()["notice"] is None
    assert st.json()["status"] == ""


def test_an_api_token_never_changes_it(client, desktop):
    r = client.post(
        "/api/tokens", json={"label": f"t-{secrets.token_hex(3)}", "role": "bookkeeper"}
    )
    assert r.status_code == 201, r.text
    token = TestClient(app)
    token.headers["Authorization"] = f"Bearer {r.json()['token']}"
    r = token.put("/api/system/auto-update", json={"enabled": True, "hour": 2})
    assert r.status_code == 403
    assert token.post("/api/system/auto-update/dismiss").status_code == 403
    assert not desktop.places.settings.exists()


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_an_api_token_never_reads_it(client, desktop, role):
    auto_update.save_settings(desktop.places.settings, True, 4, "pat", T0)
    r = client.post(
        "/api/tokens", json={"label": f"t-{secrets.token_hex(3)}", "role": role}
    )
    assert r.status_code == 201, r.text
    token = TestClient(app)
    token.headers["Authorization"] = f"Bearer {r.json()['token']}"
    r = token.get("/api/system/auto-update")
    assert r.status_code == 403
    assert "enabled" not in r.text and "hour" not in r.text
    # a person signed in still reads it
    assert client.get("/api/system/auto-update").json()["hour"] == 4


def test_a_token_is_refused_the_read_even_where_the_role_check_would_pass(desktop):
    request = SimpleNamespace(
        state=SimpleNamespace(token_principal={"role": "admin", "username": "t"}),
        session={},
    )
    with pytest.raises(system_routes.HTTPException) as refused:
        system_routes.auto_update_choice(request)
    assert refused.value.status_code == 403


def test_a_token_is_refused_even_where_the_role_check_would_pass(desktop):
    request = SimpleNamespace(
        state=SimpleNamespace(token_principal={"role": "admin", "username": "t"}),
        session={},
    )
    with pytest.raises(system_routes.HTTPException) as refused:
        system_routes.save_auto_update_choice(
            system_routes.AutoUpdateChoice(enabled=True, hour=2), request
        )
    assert refused.value.status_code == 403
    with pytest.raises(system_routes.HTTPException):
        system_routes.dismiss_auto_update_notice(request)
    assert not desktop.places.settings.exists()


def test_no_pack_and_no_tool_reaches_the_choice():
    import re

    from app.services import api_packs

    assert any(
        re.match(pattern, "/api/system/auto-update")
        and re.match(pattern, "/api/system/auto-update/dismiss")
        for pattern in api_packs.NEVER_IN_A_PACK
    )
    from app.main import _role_allows

    for role in ("bookkeeper", "accountant", "readonly"):
        assert not _role_allows(role, "PUT", "/api/system/auto-update")
        assert not _role_allows(role, "POST", "/api/system/auto-update/dismiss")
    # the AI assistant's own tools name no update route at all
    for name in ("ai_tools.py", "ai_actions.py"):
        assert "auto-update" not in (ROOT / "app/services" / name).read_text("utf-8")


def test_there_is_no_route_that_starts_an_automatic_install():
    paths = app.openapi()["paths"]
    mine = {p: sorted(paths[p]) for p in paths if "auto-update" in p}
    assert mine == {
        "/api/system/auto-update": ["get", "put"],
        "/api/system/auto-update/dismiss": ["post"],
    }


def test_the_update_check_has_no_setting_still(client, desktop):
    """Turning automatic updates off does not turn the check off, and no
    setting does."""
    client.put("/api/system/auto-update", json={"enabled": False, "hour": 2})
    assert system_routes._update_check_enabled() == system_routes._is_desktop()
    from app.models.settings import DEFAULT_SETTINGS

    assert not [k for k in DEFAULT_SETTINGS if "update_check" in k]
    kept = json.loads(desktop.places.settings.read_text(encoding="utf-8"))
    assert set(kept) == {"schema", "enabled", "hour", "changed_by", "changed_at"}


# ---------------------------------------------------------------------------
# A server: the folder is made private first, and every company's log says
# ---------------------------------------------------------------------------


def _server_install(tmp_path):
    return auto_update_host.Install(
        "server", "overnight", "", auto_update.Places(tmp_path / "pd" / "SlowBooksPro")
    )


def test_a_server_makes_its_folder_private_before_anything_is_written(tmp_path):
    install = _server_install(tmp_path)
    win = _Win()
    auto_update_admin.save(install, True, 3, "pat", win=win, now=T0)
    assert win.made == [install.places.home]
    assert auto_update.load_settings(install.places.settings)["hour"] == 3


def test_a_server_folder_that_cannot_be_made_private_refuses_the_change(tmp_path):
    install = _server_install(tmp_path)
    with pytest.raises(auto_update_admin.Refused) as refused:
        auto_update_admin.save(
            install, True, 3, "pat", win=_Win(cannot_make=True), now=T0
        )
    assert refused.value.sentence == auto_update_host.SERVER_FOLDER_OPEN
    assert not install.places.settings.exists()


def test_the_change_is_in_the_audit_log_of_every_served_company(
    served, tmp_path, monkeypatch  # noqa: F811
):
    import app.database as db_module

    install = _server_install(tmp_path)
    monkeypatch.setattr(auto_update_host, "_found", install)
    # Windows' answers are the stand-in's
    monkeypatch.setattr(
        auto_update_admin,
        "save",
        lambda *a, _save=auto_update_admin.save, **kw: _save(
            *a, **{**kw, "win": _Win()}
        ),
    )
    # lee is an administrator of bravo, which is not the company the server
    # was started for: the choice is the server's, and theirs to make
    lee = TestClient(app)
    assert _sign_in(lee, "lee", B_PW, company="bravo.db").status_code == 200
    r = lee.put("/api/system/auto-update", json={"enabled": True, "hour": 1})
    assert r.status_code == 200, r.text

    assert auto_update_admin.served_files() == [None, "bravo.db"]
    for filename in (None, "bravo.db"):
        with db_module.use_company(filename):
            db = db_module.SessionLocal()
            try:
                rows = _rows(db)
            finally:
                db.close()
        assert [(r.action, r.username, r.new_values) for r in rows] == [
            ("SETTING", "lee", {"enabled": True, "hour": 1})
        ]
    # lee is a bookkeeper in alpha: not theirs to change from there
    also_lee = TestClient(app)
    assert _sign_in(also_lee, "lee", A_PW).status_code == 200
    r = also_lee.put("/api/system/auto-update", json={"enabled": False, "hour": 1})
    assert r.status_code == 403


def test_one_company_that_cannot_be_opened_does_not_keep_the_line_from_the_rest(
    served,  # noqa: F811
):
    import app.database as db_module

    manifest = served / "companies.json"
    listed = json.loads(manifest.read_text("utf-8"))
    listed["companies"].insert(1, {"name": "Gone Away", "file": "gone.db"})
    manifest.write_text(json.dumps(listed), encoding="utf-8")
    assert auto_update_admin.served_files() == [None, "gone.db", "bravo.db"]
    written = auto_update_admin.audit_everywhere(
        "AUTO", {"step": "download", "result": "failed"}, "automatic update"
    )
    assert written == 2
    with db_module.use_company("bravo.db"):
        db = db_module.SessionLocal()
        try:
            row = _rows(db)[-1]
        finally:
            db.close()
    assert row.action == "AUTO" and row.source == "automatic update"
    assert row.username == "automatic update"


def test_an_attempt_is_an_audit_line(client, db_session):
    state = auto_update.new_state()
    entry = auto_update.record_attempt(
        state, T0, "99.0.0", "download", "failed", "The download was cut short."
    )
    assert auto_update_admin.audit_attempt(entry, from_version="2.34.5") == 1
    row = _rows(db_session)[-1]
    assert row.new_values == {
        "from_version": "2.34.5",
        "to_version": "99.0.0",
        "step": "download",
        "result": "failed",
        "detail": "The download was cut short.",
    }


# ---------------------------------------------------------------------------
# The notice to the next administrator, and where things stand
# ---------------------------------------------------------------------------


def _with_notice(install, kind, text, version="99.0.0"):
    state = auto_update.load_state(install.places.state)
    auto_update.set_notice(state, kind, version, text, T0)
    auto_update.save_state(install.places.state, state)


def test_the_next_administrator_is_told_until_one_dismisses_it(client, desktop):
    _with_notice(desktop, "failed", "Version 99.0.0 was not installed.")
    notice = client.get("/api/system/auto-update").json()["notice"]
    assert notice["text"] == "Version 99.0.0 was not installed."
    assert notice["link"] == "https://www.slowbookspro.com/#install"
    assert notice["link_text"] == "Download it from the website instead"
    # still there for the next one
    assert client.get("/api/system/auto-update").json()["notice"] is not None
    r = client.post("/api/system/auto-update/dismiss")
    assert r.status_code == 200 and r.json()["notice"] is None
    assert client.get("/api/system/auto-update").json()["notice"] is None


def test_an_installed_notice_links_to_that_releases_notes(client, desktop):
    _with_notice(desktop, "installed", "SlowBooks Pro updated itself to 99.0.0.")
    notice = client.get("/api/system/auto-update").json()["notice"]
    assert notice["link"] == (
        "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/tag/v99.0.0"
    )
    assert notice["link_text"] == "See what changed"


def test_a_notice_whose_version_is_not_one_carries_no_made_up_link(client, desktop):
    _with_notice(desktop, "installed", "Updated.", version='"><script>')
    notice = client.get("/api/system/auto-update").json()["notice"]
    assert "link" not in notice


def test_dismissing_with_nothing_to_dismiss_writes_nothing(client, desktop):
    assert client.post("/api/system/auto-update/dismiss").status_code == 200
    assert not desktop.places.state.exists()


@pytest.mark.parametrize(
    "change, words",
    [
        ({}, ""),
        (
            {"pending": {"to_version": "99.0.0"}},
            "Version 99.0.0 is being installed.",
        ),
        (
            {"staged": {"version": "99.0.0"}},
            "Version 99.0.0 is downloaded, checked and waiting to be installed.",
        ),
        (
            {"first_seen": {"99.0.0": "2027-01-04T08:00:00+00:00"}},
            "Version 99.0.0 is out. It will be downloaded on or after 2027-01-07.",
        ),
    ],
)
def test_where_things_stand(change, words):
    state = auto_update.new_state()
    state.update(change)
    now = T0 + timedelta(hours=1)
    assert auto_update_admin.status_line(state, {"enabled": True}, now) == words
    assert auto_update_admin.status_line(state, {"enabled": False}, now) == ""


def test_turning_it_on_again_is_the_try_again_for_a_download_given_up(tmp_path):
    install = auto_update_host.Install(
        "desktop", "at-close", "", auto_update.Places(tmp_path / "home")
    )
    state = auto_update.new_state()
    for night in ("2027-01-04", "2027-01-05", "2027-01-06"):
        auto_update.note_download_failure(state, "99.0.0", night)
    auto_update.mark_failed(state, "98.0.0", "the installer did not finish", T0)
    install.places.home.mkdir()
    auto_update.save_state(install.places.state, state)
    auto_update_admin.save(install, False, 2, "pat", now=T0)
    assert auto_update.download_given_up(
        auto_update.load_state(install.places.state), "99.0.0"
    )
    auto_update_admin.save(install, True, 2, "pat", now=T0)
    after = auto_update.load_state(install.places.state)
    assert not auto_update.download_given_up(after, "99.0.0")
    # a version whose install failed stays failed
    assert auto_update.has_failed(after, "98.0.0")


# ---------------------------------------------------------------------------
# The Settings screen and the notice, as written
# ---------------------------------------------------------------------------

SETTINGS_JS = (ROOT / "app/static/js/settings.js").read_text("utf-8")
APP_JS = (ROOT / "app/static/js/app.js").read_text("utf-8")


def test_the_choice_sits_in_updates_beside_update_now():
    section = SETTINGS_JS[SETTINGS_JS.index('id="settings-app-updates"') :]
    section = section[: section.index('id="settings-closing-date"')]
    assert section.index('id="install-updates-in-app"') < section.index(
        'id="auto-update-on"'
    )
    # a labelled checkbox and a labelled select, described by the help text
    assert '<label for="auto-update-on"' in section
    assert '<label for="auto-update-hour">' in section
    assert (
        section.count('aria-describedby="auto-update-about-help auto-update-help"') == 2
    )
    assert 'role="group" aria-labelledby="auto-update-h"' in section
    # saved by its own button: its fields carry no name
    assert 'name="auto' not in section
    assert "SettingsPage.saveAutoUpdate()" in section
    # not checked until the server says it is on
    assert 'id="auto-update-on" data-admin aria-describedby' in section
    assert "checked" not in section[section.index('id="auto-update-on"') :][:200]


def test_the_screen_says_not_available_with_the_servers_sentence():
    body = SETTINGS_JS[SETTINGS_JS.index("async loadAutoUpdate()") :]
    body = body[: body.index("async saveAutoUpdate()")]
    assert "`Not available here. ${st.reason}`" in body
    assert "getElementById('auto-update-choice').hidden = !st.offered" in body
    assert "getElementById('auto-update-save').hidden = !st.offered" in body
    assert "getElementById('auto-update-hour-group').hidden = !server" in body
    assert "It is off unless you turn it on here." in body


def test_the_screen_sends_the_choice_and_the_hour_and_nothing_else():
    body = SETTINGS_JS[SETTINGS_JS.index("async saveAutoUpdate()") :]
    body = body[: body.index("    // ----")]
    sent = body[body.index("API.put('/system/auto-update', {") :]
    sent = sent[: sent.index("});")]
    assert sent.count(":") == 3  # enabled, hour and its fallback
    assert "enabled:" in sent and "hour:" in sent


def test_the_notice_is_shown_to_an_administrator_and_can_be_dismissed():
    assert "App.showAutoUpdateNotice();" in APP_JS
    call = APP_JS[APP_JS.index("App.showAutoUpdateNotice();") - 200 :][:200]
    assert "a.user.role === 'admin'" in call
    body = APP_JS[APP_JS.index("async showAutoUpdateNotice()") :]
    body = body[: body.index("async showUpdateNotice()")]
    assert "escapeHtml(n.text)" in body and "escapeHtml(n.link)" in body
    assert "API.post('/system/auto-update/dismiss')" in body
    assert "role', 'status'" in body
