"""The app's own window on a firm's install (#1961): the launcher's side.

The window used to show its list of company files before anyone had signed
in, and start a server for one company at a time. On an install with a firm
profile it now names no company: it starts one server on the firm's home
file, which serves every company to whoever signs in and is in it, the way a
served install does. An install with no firm profile is as it was."""

import json
import time
from pathlib import Path

import pytest

import desktop_launcher as dl
from app.services import company_service, desktop_window, firm_store, firm_window

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "companies").mkdir(parents=True)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    monkeypatch.setattr(dl, "get_data_dir", lambda: data)
    monkeypatch.setitem(dl._FIRM_WINDOW, "on", False)
    monkeypatch.setitem(dl._FIRM_WINDOW, "keys", {})
    saved = dict(dl._WINDOW_ENV)
    yield data
    dl._WINDOW_ENV.clear()
    dl._WINDOW_ENV.update(saved)


def _companies(data: Path, *files: str, there=True) -> None:
    for name in files:
        if there:
            (data / "companies" / name).write_bytes(b"books")
    (data / "companies.json").write_text(
        json.dumps(
            {
                "companies": [
                    {"name": f.removesuffix(".db").title(), "file": f} for f in files
                ],
                "last_opened": files[0] if files else None,
            }
        ),
        encoding="utf-8",
    )


def _firm(monkeypatch, answer):
    def load(assume_supported=False):
        assert assume_supported is True  # the launcher has no database URL
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(firm_store, "load", load)


PROFILES = pytest.mark.parametrize(
    "profile",
    [{"firm_id": "f", "people": {}}, firm_store.FirmError("cannot be read")],
    ids=["a firm profile", "one that cannot be read"],
)


class _Proc:
    def __init__(self):
        self.stopped = False

    def poll(self):
        return 0 if self.stopped else None

    def wait(self, timeout=None):
        return 0


class _Window:
    def __init__(self, cookies=()):
        self.loaded = []
        self._cookies = list(cookies)

    def load_url(self, url):
        self.loaded.append(("url", url))

    def load_html(self, html):
        self.loaded.append(("html", html))

    def set_title(self, title):
        pass

    def get_cookies(self):
        return self._cookies


# ---- an install with no firm profile is as it was ----------------------------


def test_with_no_firm_profile_the_list_is_the_list(data_dir, monkeypatch):
    _companies(data_dir, "alpha.db", "bravo.db")
    _firm(monkeypatch, None)
    made = []
    monkeypatch.setattr(
        company_service,
        "manifest_create_company",
        lambda name, company_type="business": made.append((name, company_type))
        or {"success": True, "file": "new.db"},
    )
    api = dl.PickerApi(port=0)
    listed = api.list_companies()
    assert [c["file"] for c in listed["companies"]] == ["alpha.db", "bravo.db"]
    assert listed["last_opened"] == "alpha.db" and listed["auto_open"] is True
    assert listed["firm"] is False and listed["firm_offer"] is False
    assert listed["firm_adds"] == ""
    assert api.create_company("Cedar", "nonprofit")["success"] is True
    assert made == [("Cedar", "nonprofit")]
    # and the firm's own server is not for it
    assert api.open_firm() == {"success": False, "error": dl.FIRM_NEEDS_NO_COMPANY}
    assert dl._FIRM_WINDOW["on"] is False


def test_a_new_install_is_asked_one_business_or_many_clients(data_dir, monkeypatch):
    _companies(data_dir)
    _firm(monkeypatch, None)
    listed = dl.PickerApi(port=0).list_companies()
    assert listed["companies"] == [] and listed["firm"] is False
    assert listed["firm_offer"] is True
    page = dl.PICKER_HTML
    assert 'id="firm-ask"' in page and "One business, or many clients?" in page
    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    refresh = source[source.index("async function refresh()") :]
    assert (
        "document.getElementById('firm-ask').hidden = "
        "!(info.firm_offer && !info.companies.length);" in refresh
    )


def test_the_server_of_one_company_is_told_nothing_of_a_firm(data_dir):
    dl._WINDOW_ENV.update({"secret": "s" * 43})
    env = dl._server_env("sqlite:///x.db", 3001)
    assert firm_window.ENV not in env and firm_window.KEYS_ENV not in env
    assert firm_window.SINCE_ENV not in env
    assert env["SLOWBOOKS_SERVER_MODE"] == "0" and env["SLOWBOOKS_DESKTOP"] == "1"


# ---- a firm's install names no company at the window -------------------------


@PROFILES
def test_on_a_firms_install_the_list_names_nothing(data_dir, monkeypatch, profile):
    _companies(data_dir, "alpha.db", "bravo.db")
    _firm(monkeypatch, profile)
    api = dl.PickerApi(port=0)
    listed = api.list_companies()
    assert listed == {
        "companies": [],
        "last_opened": None,
        "auto_open": False,
        "firm_adds": "",
        "firm": True,
    }
    assert "alpha" not in json.dumps(listed).lower()


@PROFILES
def test_on_a_firms_install_nothing_opens_a_company_the_old_way(
    data_dir, monkeypatch, profile
):
    _companies(data_dir, "alpha.db")
    _firm(monkeypatch, profile)

    def never(*args, **kwargs):
        raise AssertionError("a company was opened or made from the list")

    monkeypatch.setattr(dl, "launch_company", never)
    monkeypatch.setattr(company_service, "manifest_create_company", never)
    monkeypatch.setattr(company_service, "remove_missing_from_list", never)
    api = dl.PickerApi(port=0)
    monkeypatch.setattr(api, "_choose_backup_file", never)
    refused = {"success": False, "error": dl.FIRM_OPENS_AT_SIGN_IN}
    assert api.open_company("alpha.db") == refused
    assert api.unlock_company("alpha.db", recovery_key="x") == refused
    assert api.remove_from_list("alpha.db") == refused
    assert api.open_backup() == refused
    assert api.create_company("Bravo") == {
        "success": False,
        "error": dl.FIRM_ADDS_COMPANIES,
    }


def test_the_page_opens_the_firms_sign_in_and_draws_no_list():
    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    refresh = source[source.index("async function refresh()") :]
    firm = refresh[refresh.index("if (info.firm) {") :]
    firm = firm[: firm.index("return;")]
    assert "list.innerHTML = ''" in firm and "await openFirm();" in firm
    assert "document.querySelector('.newco').hidden = true" in firm
    # before anything of a company is drawn
    assert refresh.index("if (info.firm) {") < refresh.index("info.companies")


# ---- the firm's server ---------------------------------------------------------


def _fake_start(monkeypatch, calls):
    monkeypatch.setattr(dl, "_server_already_running", lambda port: False)
    monkeypatch.setattr(
        dl,
        "migrate",
        lambda url, output=None, key=None: calls.append(("migrate", url, key)),
    )

    def start(db_url, port, output, bind_host, key, on_progress):
        calls.append(("start", db_url, bind_host, dict(dl._FIRM_WINDOW), key))
        return _Proc()

    monkeypatch.setattr(dl, "_start_and_wait", start)


def test_the_firms_server_starts_on_the_home_file_on_this_computer(
    data_dir, monkeypatch
):
    _companies(data_dir, "alpha.db", "bravo.db")
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    calls = []
    _fake_start(monkeypatch, calls)
    persisted = []
    monkeypatch.setattr(dl, "set_env_value", lambda *a: persisted.append(a))
    api = dl.PickerApi(port=3001)
    assert api.open_firm() == {"success": True, "url": "http://127.0.0.1:3001"}
    home = firm_window.home_path(data_dir)
    home_url = "sqlite:///" + home.as_posix()
    companies = data_dir / "companies"
    assert [c[:2] for c in calls if c[0] == "migrate"] == [
        ("migrate", home_url),
        ("migrate", "sqlite:///" + (companies / "alpha.db").as_posix()),
        ("migrate", "sqlite:///" + (companies / "bravo.db").as_posix()),
    ]
    start = calls[-1]
    assert start[:3] == ("start", home_url, "127.0.0.1") and start[4] is None
    assert start[3]["on"] is True
    # the home file is not a company's: outside the company folder
    assert home.parent.name == firm_window.HOME_FOLDER
    assert companies not in home.parents
    # nothing is remembered as the company to open next time
    assert persisted == []
    assert json.loads((data_dir / "companies.json").read_text())["last_opened"] == (
        "alpha.db"
    )
    # a second ask is the same server
    assert api.open_firm()["success"] is True
    assert len([c for c in calls if c[0] == "start"]) == 1


def test_the_firms_server_is_loopback_with_the_window_secret_or_not_at_all(data_dir):
    dl._FIRM_WINDOW["on"] = True
    dl._WINDOW_ENV.clear()
    # no window secret (a windowless run): no firm window
    assert firm_window.ENV not in dl._server_env("sqlite:///h.db", 3001)
    dl._WINDOW_ENV.update({"secret": "s" * 43})
    env = dl._server_env("sqlite:///h.db", 3001)
    assert env[firm_window.ENV] == "1"
    # when this run of the app began: the launcher's own clock, once a run
    assert env[firm_window.SINCE_ENV] == str(dl._RUN_BEGAN)
    assert 0 < dl._RUN_BEGAN <= int(time.time())
    assert env["SLOWBOOKS_SERVER_MODE"] == "0" and env["APP_HOST"] == "127.0.0.1"
    assert env[desktop_window.SECRET_ENV] == "s" * 43
    assert firm_window.KEYS_ENV not in env
    # never beyond this computer, whatever is asked
    lan = dl._server_env("sqlite:///h.db", 3001, bind_host="0.0.0.0")
    assert firm_window.ENV not in lan and desktop_window.SECRET_ENV not in lan
    # a key unlocked at the window goes to the child and nowhere else
    dl._FIRM_WINDOW["keys"] = {"alpha.db": bytes(range(32))}
    env = dl._server_env("sqlite:///h.db", 3001)
    assert json.loads(env[firm_window.KEYS_ENV]) == {"alpha.db": bytes(range(32)).hex()}


def test_a_value_from_the_shell_never_turns_the_firm_window_on(data_dir, monkeypatch):
    monkeypatch.setenv(firm_window.ENV, "1")
    monkeypatch.setenv(firm_window.KEYS_ENV, "{}")
    monkeypatch.setenv(firm_window.SINCE_ENV, "1")
    dl._WINDOW_ENV.update({"secret": "s" * 43})
    env = dl._server_env("sqlite:///x.db", 3001)
    assert firm_window.ENV not in env and firm_window.KEYS_ENV not in env
    assert firm_window.SINCE_ENV not in env


def test_many_clients_on_a_new_install_starts_the_firms_server(data_dir, monkeypatch):
    _companies(data_dir)
    _firm(monkeypatch, None)
    calls = []
    _fake_start(monkeypatch, calls)
    api = dl.PickerApi(port=3001)
    assert api.open_firm()["success"] is True
    assert dl._FIRM_WINDOW["on"] is True


def test_a_start_that_fails_leaves_the_firm_window_off(data_dir, monkeypatch):
    _companies(data_dir, "alpha.db")
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    _fake_start(monkeypatch, [])

    def fail(*args):
        raise RuntimeError("Server did not become healthy")

    monkeypatch.setattr(dl, "_start_and_wait", fail)
    api = dl.PickerApi(port=3001)
    assert api.open_firm() == {
        "success": False,
        "error": "Server did not become healthy",
    }
    assert dl._FIRM_WINDOW["on"] is False and api._server is None


# ---- "the list of companies" from inside the app --------------------------------


def _serving(api):
    api._server = _Proc()
    dl._FIRM_WINDOW["on"] = True
    api._window = _Window()
    return api._server


def test_show_picker_on_a_firms_install_goes_to_the_sign_in_not_a_list(
    data_dir, monkeypatch
):
    _companies(data_dir, "alpha.db")
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    stopped = []
    monkeypatch.setattr(dl, "stop_server", lambda proc: stopped.append(proc))
    api = dl.PickerApi(port=3001)
    proc = _serving(api)
    assert api.show_picker() == {"success": True, "firm": True}
    time.sleep(0.4)
    assert api._window.loaded == [("url", "http://127.0.0.1:3001")]
    assert stopped == [] and api._server is proc


def test_with_the_firm_profile_gone_show_picker_is_the_list_again(
    data_dir, monkeypatch
):
    _companies(data_dir, "alpha.db")
    _firm(monkeypatch, None)
    stopped = []
    monkeypatch.setattr(dl, "stop_server", lambda proc: stopped.append(proc))
    api = dl.PickerApi(port=3001)
    monkeypatch.setattr(api, "_hold_assistant", lambda proc, wait: 0)
    proc = _serving(api)
    dl._FIRM_WINDOW["keys"]["alpha.db"] = b"k" * 32
    assert api.show_picker() == {"success": True}
    time.sleep(0.4)
    assert stopped == [proc] and api._server is None
    assert dl._FIRM_WINDOW == {"on": False, "keys": {}}
    assert api._window.loaded == [("html", dl.PICKER_HTML)]


# ---- what only a firm administrator signed in at the window does ---------------


def test_nobody_signed_in_at_the_window_is_no_firm_administrator(data_dir, monkeypatch):
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    api = dl.PickerApi(port=3001)
    assert api._firm_admin_signed_in() is False  # no server
    _serving(api)
    assert api._firm_admin_signed_in() is False  # no cookie in the window
    api._window = None
    assert api._firm_admin_signed_in() is False


def _answer(monkeypatch, body, seen):
    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(body).encode()

    class _Opener:
        def open(self, request, timeout=None):
            seen.append(request)
            return _Resp()

    monkeypatch.setattr(dl.urllib.request, "build_opener", lambda *a: _Opener())


@pytest.mark.parametrize(
    "status,expected",
    [
        ({"authenticated": True, "firm": {"staff": True, "admin": True}}, True),
        ({"authenticated": True, "firm": {"staff": True, "admin": False}}, False),
        ({"authenticated": True, "firm": {"staff": False}}, False),
        ({"authenticated": True}, False),
        ({"authenticated": False, "firm": {"sign_in": True}}, False),
        (
            {"authenticated": False, "firm": {"signed_in": True, "admin": True}},
            True,
        ),
        (
            {
                "authenticated": False,
                "firm": {
                    "signed_in": True,
                    "admin": True,
                    "must_change_password": True,
                },
            },
            False,
        ),
        ([], False),
    ],
)
def test_the_launcher_asks_the_server_who_is_signed_in(
    data_dir, monkeypatch, status, expected
):
    from http.cookies import SimpleCookie

    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    api = dl.PickerApi(port=3001)
    _serving(api)
    cookie = SimpleCookie()
    cookie["session"] = "abc"
    api._window = _Window([cookie])
    seen = []
    _answer(monkeypatch, status, seen)
    assert api._firm_admin_signed_in() is expected
    request = seen[0]
    assert request.full_url == "http://127.0.0.1:3001/api/auth/status"
    assert request.get_header("Cookie") == "session=abc"
    # the launcher's own call: this run's window secret, which the page never has
    assert (
        request.headers[desktop_window.SECRET_HEADER.capitalize()] == api._window_secret
    )


def test_the_firms_own_tools_are_refused_without_a_firm_administrator(
    data_dir, monkeypatch
):
    _companies(data_dir, "alpha.db", "gone.db")
    (data_dir / "companies" / "gone.db").unlink()
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    api = dl.PickerApi(port=3001)
    _serving(api)

    def never(*args, **kwargs):
        raise AssertionError("done for someone who is not a firm administrator")

    monkeypatch.setattr(api, "_choose_backup_file", never)
    monkeypatch.setattr(company_service, "remove_missing_from_list", never)
    monkeypatch.setattr(api, "_restart_firm", never)
    refused = {"success": False, "error": dl.FIRM_ADMIN_AT_WINDOW}
    assert api.firm_open_backup() == refused
    assert api.firm_remove_from_list("gone.db") == refused
    assert api.firm_missing_companies() == refused
    assert api.firm_locked_companies() == refused
    assert api.firm_unlock_company("alpha.db", recovery_key="x") == refused
    assert "alpha" not in json.dumps(refused).lower()


def test_a_firm_administrator_takes_a_missing_company_off_the_list(
    data_dir, monkeypatch
):
    _companies(data_dir, "alpha.db", "gone.db")
    (data_dir / "companies" / "gone.db").unlink()
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    api = dl.PickerApi(port=3001)
    _serving(api)
    monkeypatch.setattr(api, "_firm_admin_signed_in", lambda: True)
    assert api.firm_missing_companies() == {
        "success": True,
        "companies": [{"file": "gone.db", "name": "Gone"}],
    }
    assert api.firm_remove_from_list("gone.db")["success"] is True
    assert api.firm_missing_companies()["companies"] == []
    # a company whose file is there is never taken off
    assert api.firm_remove_from_list("alpha.db")["success"] is False
    assert (data_dir / "companies" / "alpha.db").exists()


def test_the_guide_is_named_once_where_the_list_says_why_not():
    """The Mac's first window read "The guide has the steps. The Server
    Edition guide has the steps." (2.35.0-rc.1 gate)."""
    from app.services import office_serving

    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    assert r"refusal.replace(/\s*The guide has the steps\.\s*$/, '')" in source
    for sentence in office_serving.ELSEWHERE.values():
        assert sentence.endswith("guide has the steps.")



# ---- the Mac's window: the cookies are read without ending the app -----------


class _MacView:
    """pywebview's Mac view before any load_url(): no ``url`` at all."""


class _MacWindow:
    uid = "master"

    def __init__(self, view, address, cookies):
        self._view, self._address, self._cookies = view, address, cookies

    def get_current_url(self):
        return self._address

    def get_cookies(self):
        # as pywebview 6.2.1 does: the view's url is read, and a view with
        # none raised inside WebKit's callback, which ended the app
        assert isinstance(self._view.url, str)
        return [c for c in self._cookies if "127.0.0.1" in self._view.url]


def test_on_a_mac_the_view_is_given_the_pages_address_before_its_cookies_are_read(
    monkeypatch,
):
    monkeypatch.setattr(dl.sys, "platform", "darwin")
    view = _MacView()
    monkeypatch.setattr(dl, "_mac_view", lambda window: view)
    window = _MacWindow(view, "http://127.0.0.1:3001/#/settings", ["one"])
    assert dl._window_cookies(window) == ["one"]
    assert view.url == "http://127.0.0.1:3001/#/settings"
    # a page with no address yet: no cookie, and still no error
    blank = _MacView()
    monkeypatch.setattr(dl, "_mac_view", lambda window: blank)
    assert dl._window_cookies(_MacWindow(blank, None, ["one"])) == []
    assert blank.url == ""


def test_on_a_mac_with_no_view_no_cookie_is_read(monkeypatch):
    monkeypatch.setattr(dl.sys, "platform", "darwin")
    monkeypatch.setattr(dl, "_mac_view", lambda window: None)

    class Window:
        def get_cookies(self):
            raise AssertionError("the cookies are not asked for")

    assert dl._window_cookies(Window()) == []


def test_on_a_mac_a_view_that_cannot_be_found_is_nobody_signed_in(
    data_dir, monkeypatch
):
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    api = dl.PickerApi(port=3001)
    _serving(api)
    monkeypatch.setattr(dl.sys, "platform", "darwin")

    def gone(window):
        raise ImportError("no Mac view here")

    monkeypatch.setattr(dl, "_mac_view", gone)
    assert api._firm_admin_signed_in() is False
