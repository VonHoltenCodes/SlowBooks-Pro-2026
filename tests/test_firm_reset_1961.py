"""A firm administrator's forgotten password, set at the computer that
holds the books (#1961, stage 2): the same proof as a company
administrator's reset (the launcher's window secret, from this computer,
on a desktop install), for a firm administrator only, with the firm's log
saying how it was done."""

import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import auth as auth_routes
from app.routes import firm as firm_routes
from app.services import company_file, desktop_window, firm_store
from tests import firm_1961, made_up

URL = "/api/auth/firm/reset-at-computer"


@pytest.fixture
def window(tmp_path, monkeypatch):
    """The desktop app's own window on a firm's install: one company open,
    started by the launcher with this run's window secret."""
    with firm_1961.host(
        tmp_path, monkeypatch, companies=("Alpha Hardware",), served=False
    ) as install:
        import app.config as config

        monkeypatch.setattr(config, "DATABASE_URL", install.url)
        monkeypatch.delenv(company_file.KEY_ENV, raising=False)
        monkeypatch.delenv(company_file.SECRET_ENV, raising=False)
        monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
        install.secret = secrets.token_urlsafe(32)
        monkeypatch.setenv(desktop_window.SECRET_ENV, install.secret)
        monkeypatch.delenv(desktop_window.RECOVERY_OPENED_ENV, raising=False)
        yield install


def _launcher(install, host="127.0.0.1", secret=None):
    client = TestClient(app, client=(host, 40000))
    sent = install.secret if secret is None else secret
    client.headers[desktop_window.SECRET_HEADER] = sent
    return client


def _sign_in(username, password):
    return TestClient(app).post(
        "/api/auth/firm/login", json={"username": username, "password": password}
    )


def test_the_window_sets_a_firm_administrators_new_password(window):
    launcher = _launcher(window)
    assert launcher.get(URL).json() == {"admins": ["morgan"]}
    # someone is signed in as morgan elsewhere, and morgan is locked out
    # after ten wrong passwords
    elsewhere = TestClient(app)
    r = elsewhere.post(
        "/api/auth/firm/login",
        json={"username": "morgan", "password": window.passwords["morgan"]},
    )
    assert r.status_code == 200
    for _ in range(10):
        assert _sign_in("morgan", made_up.password()).status_code == 401
    assert _sign_in("morgan", window.passwords["morgan"]).status_code == 401
    new = made_up.password()
    r = launcher.post(URL, json={"new_password": new})
    assert (r.status_code, r.json()) == (200, {"status": "ok", "username": "morgan"})
    # the new password signs in at once; the old one and the old session
    # are over
    assert _sign_in("morgan", new).status_code == 200
    assert _sign_in("morgan", window.passwords["morgan"]).status_code == 401
    assert elsewhere.get("/api/customers").status_code == 401
    # the firm's log says how, and no password
    line = [
        entry
        for entry in firm_store.audit_lines()
        if entry["action"] == "administrator password reset"
    ][-1]
    assert (line["actor"], line["subject"]) == ("at the computer", "morgan")
    assert line["details"] == {"how": "at the computer that holds the books"}
    log = (window.dir / "firm-audit.log").read_text(encoding="utf-8")
    assert new not in log and window.passwords["morgan"] not in log


def test_only_a_firm_administrators_and_only_a_good_password(window):
    launcher = _launcher(window)
    before = firm_store.person("lee")["password_hash"]
    r = launcher.post(URL, json={"username": "lee", "new_password": made_up.password()})
    assert (r.status_code, r.json()["detail"]) == (400, firm_routes.NOT_A_FIRM_ADMIN)
    r = launcher.post(
        URL, json={"username": "nobody", "new_password": made_up.password()}
    )
    assert (r.status_code, r.json()["detail"]) == (400, firm_routes.NOT_A_FIRM_ADMIN)
    assert firm_store.person("lee")["password_hash"] == before
    r = launcher.post(URL, json={"new_password": made_up.password()[:5]})
    assert r.status_code == 400
    # two administrators: which one has to be said
    firm_store.add_person("morgan", "pat", "", "admin")
    assert launcher.get(URL).json() == {"admins": ["morgan", "pat"]}
    r = launcher.post(URL, json={"new_password": made_up.password()})
    assert (r.status_code, r.json()["detail"]) == (
        400,
        auth_routes.CHOOSE_ADMIN_MESSAGE,
    )
    # one turned off is not an administrator to reset
    firm_store.update_person("morgan", "pat", is_active=False)
    r = launcher.post(URL, json={"username": "pat", "new_password": made_up.password()})
    assert (r.status_code, r.json()["detail"]) == (400, firm_routes.NOT_A_FIRM_ADMIN)
    new = made_up.password()
    r = launcher.post(URL, json={"username": "morgan", "new_password": new})
    assert r.status_code == 200
    assert _sign_in("morgan", new).status_code == 200


def test_nothing_but_the_launchers_window_resets_it(window, monkeypatch):
    body = {"new_password": made_up.password()}
    before = firm_store.person("morgan")["password_hash"]

    def refused(client):
        for r in (client.get(URL), client.post(URL, json=body)):
            assert (r.status_code, r.json()["detail"]) == (
                403,
                auth_routes.WINDOW_ONLY_MESSAGE,
            )

    # a browser on this computer: no secret, or a wrong one
    refused(TestClient(app, client=("127.0.0.1", 40000)))
    refused(_launcher(window, secret=secrets.token_urlsafe(32)))
    # another computer, even with the secret somehow in hand
    refused(_launcher(window, host="192.0.2.10"))
    # an API token beside the secret
    client = _launcher(window)
    client.headers["Authorization"] = "Bearer " + made_up.password()
    refused(client)
    # a server serving the office: a firm administrator resets it there
    monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
    refused(_launcher(window))
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE")
    # a run with no window: the launcher gave it no secret
    monkeypatch.delenv(desktop_window.SECRET_ENV)
    refused(_launcher(window, secret=""))
    assert firm_store.person("morgan")["password_hash"] == before


def test_an_encrypted_company_wants_its_recovery_key_first(window, monkeypatch):
    """The company's own reset asks for the recovery key when the open file
    is encrypted under one; the firm's asks the same."""
    from app.services import company_keyring

    monkeypatch.setattr(company_keyring, "exists", lambda path: True)
    monkeypatch.setattr(company_file, "resolve_key", lambda: secrets.token_bytes(32))
    before = firm_store.person("morgan")["password_hash"]
    launcher = _launcher(window)
    r = launcher.post(URL, json={"new_password": made_up.password()})
    assert (r.status_code, r.json()["detail"]) == (
        403,
        auth_routes.ENCRYPTED_NEEDS_KEY_MESSAGE,
    )
    r = launcher.post(
        URL, json={"new_password": made_up.password(), "recovery_key": "not-a-key"}
    )
    assert (r.status_code, r.json()["detail"]) == (
        403,
        company_keyring.WRONG_RECOVERY_MESSAGE,
    )
    assert firm_store.person("morgan")["password_hash"] == before


def test_with_no_firm_profile_the_reset_is_not_there(tmp_path, monkeypatch):
    with firm_1961.host(
        tmp_path, monkeypatch, firm=False, companies=("Alpha Hardware",), served=False
    ):
        monkeypatch.setenv(desktop_window.SECRET_ENV, secrets.token_urlsafe(32))
        client = TestClient(app, client=("127.0.0.1", 40000))
        assert client.get(URL).status_code == 404
        r = client.post(URL, json={"new_password": made_up.password()})
        assert r.status_code == 404


def test_the_launcher_sends_it_with_the_secret_and_the_page_never_does():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    launcher = (root / "desktop_launcher.py").read_text(encoding="utf-8")
    assert "def reset_firm_admins(self)" in launcher
    assert "def reset_firm_admin_password(" in launcher
    assert "/api/auth/firm/reset-at-computer" in launcher
    page = (root / "app/static/js/auth.js").read_text(encoding="utf-8")
    assert "api.reset_firm_admin_password(" in page
    assert "reset-at-computer" not in page


# ---- a firm profile that cannot be read ------------------------------------


def _damage():
    firm_store.path().write_text("{not json", encoding="utf-8")
    firm_store.forget_cache()


def test_the_windows_status_still_answers_when_the_profile_cannot_be_read(window):
    _damage()
    client = TestClient(app, client=("127.0.0.1", 40000))
    r = client.get("/api/auth/status")
    assert r.status_code == 200, r.text
    # still a firm's sign-in, with no company's own sign-in offered; the
    # window is told what is wrong (the test below)
    assert r.json()["firm"] == {
        "sign_in": True,
        "unreadable": firm_store.DAMAGED_MESSAGE,
    }
    assert firm_routes.own_sign_in_here(_request_from_the_window()) is None


def test_the_window_is_told_in_words_that_the_profile_cannot_be_read(
    window, monkeypatch
):
    """2.35.0-rc.1 gate: with a damaged firm profile the sign-in page opened
    as usual and answered the right password with "Incorrect username or
    password". The app's own window now says what is wrong; a caller from
    anywhere else is still told nothing."""
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    here = TestClient(app, client=("127.0.0.1", 40000))
    assert "unreadable" not in here.get("/api/auth/status").json()["firm"]
    _damage()
    r = here.get("/api/auth/status")
    assert r.status_code == 200, r.text
    assert r.json()["firm"] == {
        "sign_in": True,
        "unreadable": firm_store.DAMAGED_MESSAGE,
    }
    elsewhere = TestClient(app, client=("192.168.7.20", 40000))
    assert elsewhere.get("/api/auth/status").json()["firm"] == {"sign_in": True}
    # the windowless Server Edition is not the window either
    monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
    assert here.get("/api/auth/status").json()["firm"] == {"sign_in": True}


def _request_from_the_window():
    from starlette.requests import Request

    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/auth/status",
            "headers": [],
            "client": ("127.0.0.1", 40000),
            "session": {},
        }
    )


def test_the_reset_says_so_when_the_profile_cannot_be_read(window):
    launcher = _launcher(window)
    _damage()
    damaged = {"detail": firm_store.DAMAGED_MESSAGE}
    r = launcher.get(URL)
    assert (r.status_code, r.json()) == (409, damaged)
    r = launcher.post(URL, json={"new_password": made_up.password()})
    assert (r.status_code, r.json()) == (409, damaged)
    # and only the window is told even that
    r = TestClient(app, client=("127.0.0.1", 40000)).get(URL)
    assert (r.status_code, r.json()["detail"]) == (403, auth_routes.WINDOW_ONLY_MESSAGE)
