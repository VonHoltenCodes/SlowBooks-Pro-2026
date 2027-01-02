"""The desktop app's own window on a firm's install works the way a served
install does (#1961, the 2.35.0 release candidate's gate): one sign-in, only
the person's companies, a switch with no password, nothing of any company
before a sign-in, and a firm that needs no company to exist. The server is
the window's own: loopback, the launcher's secret, started on the firm's
home file (app/services/firm_window.py)."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import (
    company_service,
    desktop_window,
    firm_store,
    firm_window,
    served_companies,
)
from tests import firm_1961, made_up

COMPANIES = ("Alpha Hardware", "Bravo Food Pantry", "Cedar Dental")


def _window_client():
    """The page in the app's own window: this computer, no secret."""
    return TestClient(app, client=("127.0.0.1", 40000))


def _launcher(install):
    client = TestClient(app, client=("127.0.0.1", 40001))
    client.headers[desktop_window.SECRET_HEADER] = install.secret
    return client


def _sign_in(client, install, username="morgan"):
    return client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(
        tmp_path, monkeypatch, companies=COMPANIES, window=True
    ) as found:
        yield found


@pytest.fixture
def empty(tmp_path, monkeypatch):
    """A firm profile and no company at all."""
    with firm_1961.host(tmp_path, monkeypatch, companies=(), window=True) as found:
        yield found


@pytest.fixture
def new_install(tmp_path, monkeypatch):
    """The window after "Many clients" on a new install: no firm profile
    yet, no company."""
    with firm_1961.host(
        tmp_path, monkeypatch, firm=False, companies=(), window=True
    ) as found:
        yield found


# ---- what the mode is ------------------------------------------------------


def test_the_window_serves_the_list_and_the_home_file_is_no_company(install):
    assert firm_window.on()
    assert served_companies.enabled()
    started = served_companies.started_file()
    assert started == firm_window.HOME_FILE
    assert started not in [r["file"] for r in served_companies.listed()]
    assert not served_companies.is_served(started)
    # nothing of the home file is in the company folder or on the list
    assert not (install.dir / "companies" / started).exists()
    assert firm_window.home_path(install.dir).exists()


@pytest.mark.parametrize(
    "change",
    [
        {firm_window.ENV: None},
        {"SLOWBOOKS_SERVER_MODE": "1"},
        {"SLOWBOOKS_DESKTOP": None},
        {desktop_window.SECRET_ENV: None},
        {desktop_window.SECRET_ENV: "short"},
    ],
)
def test_the_mode_needs_everything_the_launcher_gives_its_window(
    install, monkeypatch, change
):
    for name, value in change.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    assert not firm_window.on()


# ---- nothing of any company before a sign-in ---------------------------------


def _names(install):
    rows = json.loads((install.dir / "companies.json").read_text())["companies"]
    words = {firm_1961.FIRM_NAME, "morgan", "lee"}
    for row in rows:
        words.add(row["name"])
        words.add(row["file"])
        words.add(row["file"].removesuffix(".db"))
    return words


def test_signed_out_the_window_is_told_nothing_of_any_company(install):
    client = _window_client()
    status = client.get("/api/auth/status")
    assert status.status_code == 200
    body = status.json()
    assert body["firm"] == {"sign_in": True, "window": True}
    assert body["company_name"] == "" and body["authenticated"] is False
    assert "companies" not in body and "usernames" not in body
    texts = [status.text, client.get("/").text]
    for path in (
        "/api/companies",
        "/api/auth/firm/staff",
        "/api/auth/company-logo",
        "/api/auth/app-manifest",
        "/api/auth/firm/offer",
        "/api/companies/templates",
    ):
        texts.append(client.get(path).text)
    for file in install.files:
        texts.append(client.get(f"/api/auth/company-logo?file={file}").text)
        texts.append(client.post("/api/auth/company", json={"file": file}).text)
        texts.append(
            client.get("/api/auth/status", headers={"X-SlowBooks-Company": file}).text
        )
    for word in _names(install):
        for text in texts:
            assert word not in text, word


# What answers a signed-out request in the window: the sign-in page's own
# status, the app's manifest, and whether a firm profile is offered.
_ANSWERS_SIGNED_OUT = {
    ("GET", "/api/auth/status"),
    ("GET", "/api/auth/app-manifest"),
    ("GET", "/api/auth/firm/offer"),
    # signing out when nobody is signed in says it is done
    ("POST", "/api/auth/logout"),
    ("POST", "/api/auth/firm/logout"),
}


def test_signed_out_every_address_in_the_window_names_no_company(install):
    """Every address of the app, asked with no sign-in from the window's own
    page: none but the sign-in page's three answers, and no answer at all
    (a refusal's words included) holds a company's name or file, the firm's
    name or a person's username. The server starts on a file with no users;
    that opens nothing."""
    import re

    from tests.test_sensitive_route_auth_contract import _iter_app_routes

    client = _window_client()
    words = _names(install)
    asked = 0
    for route in _iter_app_routes(app.routes):
        path = getattr(route, "path", "")
        if not path.startswith("/api/"):
            continue
        real = re.sub(r"\{[^}]+\}", "1", path)
        for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
            if method == "GET":
                r = client.get(real)
            else:
                r = client.request(method, real, json={})
            asked += 1
            found = sorted(w for w in words if w in r.text)
            assert not found, (method, path, found)
            if (method, path) not in _ANSWERS_SIGNED_OUT:
                assert r.status_code >= 400, (method, path, r.status_code)
    assert asked > 1000, asked
    assert client.get("/api/auth/status").json()["authenticated"] is False


def test_the_status_is_the_same_whatever_the_install_holds(tmp_path, monkeypatch):
    seen = []
    for at, companies in enumerate(((), COMPANIES)):
        folder = tmp_path / str(at)
        folder.mkdir()
        with firm_1961.host(folder, monkeypatch, companies=companies, window=True):
            seen.append(_window_client().get("/api/auth/status").json())
    assert seen[0] == seen[1]


def test_a_browser_elsewhere_is_not_told_this_is_the_window(install):
    body = TestClient(app).get("/api/auth/status").json()
    assert body["firm"] == {"sign_in": True}
    assert body["desktop"] is False


# ---- one sign-in, the person's companies, a switch with no password -----------


def test_one_sign_in_opens_only_the_persons_companies_and_switches(install):
    alpha, bravo, cedar = install.files
    # lee is taken out of Cedar Dental
    from app.models.users import User

    with firm_1961.company(install, cedar) as db:
        db.query(User).filter(User.username == "lee").update({"is_active": False})
        db.commit()
    client = _window_client()
    signed = _sign_in(client, install, "lee").json()
    assert signed["authenticated"] is False
    assert [c["file"] for c in signed["companies"]] == [alpha, bravo]
    assert client.post("/api/auth/company", json={"file": alpha}).status_code == 200
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert [(c["file"], c["current"]) for c in status["companies"]] == [
        (alpha, True),
        (bravo, False),
    ]
    assert status["firm"]["staff"] is True
    assert status["desktop"] is True and status["firm_window"] is True
    assert client.get("/api/settings").json()["company_name"] == "Alpha Hardware"
    # the switch: no password, and the books are the other company's
    assert client.post("/api/auth/company", json={"file": bravo}).status_code == 200
    assert client.get("/api/settings").json()["company_name"] == "Bravo Food Pantry"
    # a company they are not in, the home file and a made-up name: one answer
    for file in (cedar, firm_window.HOME_FILE, "nobody.db"):
        r = client.post("/api/auth/company", json={"file": file})
        assert (r.status_code, r.json()) == (
            404,
            {"detail": served_companies.NOT_SERVED},
        ), file
    assert [c["file"] for c in client.get("/api/companies").json()] == [alpha, bravo]
    # signing out ends it; the window is back at a sign-in that names nothing
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/status").json()["firm"] == {
        "sign_in": True,
        "window": True,
    }
    assert client.get("/api/customers").status_code == 401


def test_start_from_offers_every_company_the_person_administers(install):
    client = _window_client()
    _sign_in(client, install)
    client.post("/api/auth/company", json={"file": install.files[0]})
    offered = client.get("/api/companies/templates")
    assert offered.status_code == 200
    assert sorted(c["file"] for c in offered.json()) == sorted(install.files)
    # a bookkeeper administers none, and is offered none
    other = _window_client()
    _sign_in(other, install, "lee")
    other.post("/api/auth/company", json={"file": install.files[0]})
    assert other.get("/api/companies/templates").status_code == 403


def test_the_home_file_is_never_signed_in_to_or_set_up(install, new_install=None):
    client = _window_client()
    _sign_in(client, install)
    # a forged choice of the home file works in no company
    r = client.post("/api/auth/company", json={"file": firm_window.HOME_FILE})
    assert r.status_code == 404
    assert client.get("/api/customers").status_code == 401


# ---- a company's own users: by the company's code, never from a list ----------


def test_a_companys_own_user_signs_in_with_the_companys_code(install):
    alpha = install.files[0]
    password = firm_1961.add_local_user(install, alpha, "client")
    code = firm_store.make_link("morgan", alpha)
    client = _window_client()
    status = client.get("/api/auth/status").json()
    # the window names no company to sign in to "here"
    assert "own_sign_in" not in status["firm"]
    body = {"username": "client", "password": password}
    # without the code: refused, the same answer as a wrong password
    refused = client.post("/api/auth/firm/company-login", json=body)
    wrong = client.post(
        "/api/auth/firm/company-login",
        json={"link": code, "username": "client", "password": made_up.password()},
    )
    assert (refused.status_code, refused.json()) == (wrong.status_code, wrong.json())
    assert refused.status_code == 401
    ok = client.post("/api/auth/firm/company-login", json={**body, "link": code})
    assert ok.status_code == 200, ok.text
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True and status["firm"] == {"staff": False}
    assert "companies" not in status
    assert client.get("/api/settings").json()["company_name"] == "Alpha Hardware"
    # and cannot switch
    r = client.post("/api/auth/company", json={"file": install.files[1]})
    assert r.status_code == 404


# ---- a firm administrator's forgotten password, at the computer ---------------


def test_the_launcher_sets_a_firm_administrators_password(install):
    url = "/api/auth/firm/reset-at-computer"
    launcher = _launcher(install)
    assert launcher.get(url).json() == {"admins": ["morgan"]}
    new = made_up.password()
    r = launcher.post(url, json={"new_password": new})
    assert (r.status_code, r.json()) == (200, {"status": "ok", "username": "morgan"})
    client = _window_client()
    r = client.post(
        "/api/auth/firm/login", json={"username": "morgan", "password": new}
    )
    assert r.status_code == 200


def test_only_the_launcher_of_this_run_resets_at_the_computer(install):
    url = "/api/auth/firm/reset-at-computer"
    body = {"new_password": made_up.password()}
    page = _window_client()  # the page has no secret
    assert page.get(url).status_code == 403
    assert page.post(url, json=body).status_code == 403
    wrong = TestClient(app, client=("127.0.0.1", 40002))
    wrong.headers[desktop_window.SECRET_HEADER] = "x" * 43
    assert wrong.post(url, json=body).status_code == 403
    away = TestClient(app, client=("192.168.1.20", 40003))
    away.headers[desktop_window.SECRET_HEADER] = install.secret
    assert away.post(url, json=body).status_code == 403
    token = _launcher(install)
    token.headers["Authorization"] = "Bearer " + made_up.password()
    assert token.post(url, json=body).status_code == 403
    # the company administrator's reset stays refused on a server of several
    assert _launcher(install).get("/api/auth/reset-at-computer").status_code == 403


def test_a_damaged_firm_profile_is_said_in_the_window_only(install):
    firm_store.path().write_text("{ not a firm profile", encoding="utf-8")
    firm_store.forget_cache()
    body = _window_client().get("/api/auth/status").json()
    assert body["firm"] == {
        "sign_in": True,
        "window": True,
        "unreadable": firm_store.DAMAGED_MESSAGE,
    }
    assert TestClient(app).get("/api/auth/status").json()["firm"] == {"sign_in": True}


# ---- firm first, companies after ----------------------------------------------


def test_a_firm_is_set_up_with_no_company_and_adds_one_after(new_install):
    client = _window_client()
    status = client.get("/api/auth/status").json()
    assert status["firm_window"] is True and "firm" not in status
    assert client.get("/api/auth/firm/offer").json() == {
        "offered": True,
        "supported": True,
    }
    # the home file is never set up as a company
    password = made_up.password()
    r = client.post(
        "/api/auth/setup", json={"password": password, "company_name": "Not This"}
    )
    assert (r.status_code, r.json()) == (403, {"detail": firm_window.NOT_A_COMPANY})
    r = client.post(
        "/api/auth/firm/setup",
        json={
            "firm_name": "Harbor Ledger Group",
            "username": "avery",
            "display_name": "Avery Stone",
            "password": password,
        },
    )
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": False})
    status = client.get("/api/auth/status").json()
    firm = status["firm"]
    assert firm["signed_in"] is True and firm["admin"] is True
    # a new firm starts with the sample company, named as one
    sample = company_service.manifest_list_companies()
    assert [(c["name"], c["sample"]) for c in sample] == [
        (company_service.SAMPLE_COMPANY_NAME, True)
    ]
    assert firm["companies"] == [
        {"file": sample[0]["file"], "name": company_service.SAMPLE_COMPANY_NAME}
    ]
    assert firm["recovery_codes_owed"] is True
    assert "first_company" not in firm
    # and nothing of it is told to someone who has not signed in
    signed_out = _window_client().get("/api/auth/status")
    assert signed_out.json()["firm"] == {"sign_in": True, "window": True}
    assert "Henry" not in signed_out.text and "sample" not in signed_out.text.lower()
    # no company until the codes are saved
    body = {"company_name": "Juniper Plumbing", "use_account_numbers": "true"}
    assert client.post("/api/auth/firm/company-setup", json=body).status_code == 403
    _codes, said = firm_1961.save_codes(client)
    # the person lands in the sample company, and the Home page welcomes
    assert said == {"status": "ok", "authenticated": True}
    status = client.get("/api/auth/status").json()
    assert status["firm"]["welcome"] is True and status["firm"]["admin"] is True
    assert status["firm"]["window"] is True
    assert client.get("/api/settings").json()["company_name"] == (
        company_service.SAMPLE_BOOKS_NAME
    )
    assert client.get("/api/auth/firm/staff").status_code == 200
    assert [
        (u[0], u[1], u[2]) for u in firm_1961.users_of(new_install, sample[0]["file"])
    ] == [("avery", "firm", "admin")]
    # add a company from the firm's page
    made = client.post("/api/auth/firm/company-setup", json=body)
    assert made.status_code == 200, made.text
    assert made.json() == {"status": "ok", "authenticated": True}
    assert client.get("/api/settings").json()["company_name"] == "Juniper Plumbing"
    users = firm_1961.users_of(new_install, "juniper-plumbing.db")
    assert [(u[0], u[1], u[2]) for u in users] == [("avery", "firm", "admin")]
    assert firm_store.audit_lines()[0]["action"] == "company added"
    # in a company of the firm's own, the welcome is over
    assert "welcome" not in client.get("/api/auth/status").json()["firm"]
    # the home file is still nobody's
    from app.models.users import User

    import app.database as db_module

    with db_module.use_company(None):
        db = db_module.SessionLocal()
        try:
            assert db.query(User).count() == 0
        finally:
            db.close()
    # and a second company the same way, from the list of companies
    second = _window_client()
    second.post(
        "/api/auth/firm/login", json={"username": "avery", "password": password}
    )
    r = second.post(
        "/api/auth/firm/company-setup", json={"company_name": "Kestrel Cafe"}
    )
    assert r.status_code == 200, r.text
    assert sorted(c["name"] for c in second.get("/api/companies").json()) == [
        "Juniper Plumbing",
        "Kestrel Cafe",
        company_service.SAMPLE_COMPANY_NAME,
    ]
    # a name already taken makes nothing
    r = second.post(
        "/api/auth/firm/company-setup", json={"company_name": "Kestrel Cafe"}
    )
    assert r.status_code == 400
    assert len(company_service.manifest_list_companies()) == 3


def test_only_a_firm_administrator_adds_a_company_from_the_firms_page(empty):
    body = {"company_name": "Juniper Plumbing"}
    assert (
        _window_client().post("/api/auth/firm/company-setup", json=body).status_code
        == 401
    )
    lee = _window_client()
    signed = _sign_in(lee, empty, "lee").json()
    assert signed == {"status": "ok", "authenticated": False, "companies": []}
    assert lee.post("/api/auth/firm/company-setup", json=body).status_code == 403
    assert company_service.manifest_list_companies() == []
    token = _window_client()
    token.headers["Authorization"] = "Bearer " + made_up.password()
    assert token.post("/api/auth/firm/company-setup", json=body).status_code == 403


def test_a_firm_profile_is_not_offered_once_there_is_a_company(tmp_path, monkeypatch):
    with firm_1961.host(
        tmp_path, monkeypatch, firm=False, companies=("Alpha Hardware",), window=True
    ):
        client = _window_client()
        assert client.get("/api/auth/firm/offer").json()["offered"] is False
        r = client.post(
            "/api/auth/firm/setup",
            json={
                "firm_name": "Harbor Ledger Group",
                "username": "avery",
                "password": made_up.password(),
            },
        )
        assert r.status_code == 409
        assert not firm_store.exists()


def test_on_a_served_install_the_started_company_is_still_the_first(
    tmp_path, monkeypatch
):
    """Server Edition starts with a company file nobody has set up: the firm
    is made first, lands in no company, and Add a company sets that file up
    instead of making another."""
    with firm_1961.host(
        tmp_path, monkeypatch, firm=False, companies=("My Company",), served=True
    ) as install:
        client = TestClient(app)
        password = made_up.password()
        r = client.post(
            "/api/auth/firm/setup",
            json={
                "firm_name": "Harbor Ledger Group",
                "username": "avery",
                "password": password,
            },
        )
        assert r.json() == {
            "status": "ok",
            "authenticated": False,
            "first_company": True,
        }
        _codes, said = firm_1961.save_codes(client)
        # in the sample company; the file the install started with waits
        assert said == {"status": "ok", "authenticated": True}
        firm = client.get("/api/auth/status").json()["firm"]
        assert firm["welcome"] is True and firm["first_company"] is True
        r = client.post(
            "/api/auth/firm/company-setup", json={"company_name": "Juniper Plumbing"}
        )
        assert r.status_code == 200, r.text
        assert [
            (u[0], u[2]) for u in firm_1961.users_of(install, install.files[0])
        ] == [("avery", "admin")]
        assert [c["name"] for c in company_service.manifest_list_companies()] == [
            "Juniper Plumbing",
            company_service.SAMPLE_COMPANY_NAME,
        ]


def test_a_bookkeeper_in_the_sample_is_welcomed_with_no_button(new_install):
    client = _window_client()
    password = made_up.password()
    client.post(
        "/api/auth/firm/setup",
        json={
            "firm_name": "Harbor Ledger Group",
            "username": "avery",
            "password": password,
        },
    )
    firm_1961.save_codes(client)
    firm_store.add_person("avery", "lee", "", "bookkeeper")
    lee_password = made_up.password()
    firm_store.set_own_password("lee", lee_password)
    sample = company_service.manifest_list_companies()[0]["file"]
    import app.database as db_module
    from app.services import firm_users

    with db_module.use_company(sample):
        db = db_module.SessionLocal()
        try:
            firm_users.seed(db, firm_store.load())
            db.commit()
        finally:
            db.close()
    firm_users.forget_grants()
    lee = _window_client()
    r = lee.post(
        "/api/auth/firm/login", json={"username": "lee", "password": lee_password}
    )
    assert r.json() == {"status": "ok", "authenticated": True}
    firm = lee.get("/api/auth/status").json()["firm"]
    assert firm["welcome"] is True and firm["admin"] is False


# ---- an install with no firm profile is never converted ------------------------


def test_the_window_of_one_company_with_no_firm_profile_is_as_it_was(
    tmp_path, monkeypatch
):
    """An install updated from an earlier version: the window opens the one
    company chosen from the list, and signs in, as it always did. Nothing of
    a firm is made, offered or said. (The same on a served install is
    tests/test_firm_sign_in_1961.py, "with no firm profile".)"""
    import secrets

    with firm_1961.host(
        tmp_path,
        monkeypatch,
        firm=False,
        companies=("Alpha Hardware", "Bravo Food Pantry"),
        served=False,
    ) as install:
        # as the launcher starts the server of one company for its window
        monkeypatch.setenv(desktop_window.SECRET_ENV, secrets.token_urlsafe(32))
        assert not firm_window.on() and not served_companies.enabled()
        client = _window_client()
        assert client.get("/api/auth/status").json() == {
            "setup_needed": True,
            "authenticated": False,
            "multi_user": False,
            "company_name": "Alpha Hardware",
            "accountants_copy": None,
            "desktop": True,
            "has_data": False,
        }
        assert client.get("/api/auth/firm/offer").json()["offered"] is False
        password = made_up.password()
        r = client.post("/api/auth/setup", json={"password": password})
        assert (r.status_code, r.json()) == (
            200,
            {"status": "ok", "authenticated": True},
        )
        status = client.get("/api/auth/status").json()
        assert "firm" not in status and "firm_window" not in status
        assert "companies" not in status
        client.post("/api/auth/logout")
        r = client.post("/api/auth/login", json={"password": password})
        assert (r.status_code, r.json()) == (
            200,
            {"status": "ok", "authenticated": True},
        )
        # the other company is not this server's, as before
        r = client.post("/api/auth/company", json={"file": install.files[1]})
        assert r.status_code != 200
        # nothing was made: no firm profile, no home file, no sample
        assert not firm_store.exists()
        assert not firm_window.home_path(install.dir).parent.exists()
        assert [c["file"] for c in company_service.manifest_list_companies()] == (
            install.files
        )
        # the backup at close and the update's backups are the one company's
        from app.services import auto_update_admin, close_backup

        assert close_backup._companies_open() == [None]
        assert auto_update_admin.served_files() == [None]
        assert auto_update_admin.files_to_back_up() == ([None], [])


def test_the_home_file_is_in_no_backup_and_every_company_is(install):
    from app.services import auto_update_admin, close_backup

    assert auto_update_admin.served_files() == install.files
    assert auto_update_admin.files_to_back_up() == (install.files, [])
    # at close: the companies opened in this run, never the home file
    client = _window_client()
    _sign_in(client, install)
    client.post("/api/auth/company", json={"file": install.files[1]})
    client.get("/api/settings")
    assert close_backup._companies_open() == [install.files[1]]


# ---- every start of the app asks for the sign-in ------------------------------


def _a_new_run(monkeypatch, restart_only=False):
    """The app is started again: a new server, and (unless only the window's
    server was started again during a run) a new run of the launcher."""
    from app.services import auth

    monkeypatch.setattr(auth, "BOOT_ID", made_up.password())
    if not restart_only:
        began = int(firm_window.since() or time.time()) + 7
        monkeypatch.setenv(firm_window.SINCE_ENV, str(began))


def test_a_start_of_the_app_asks_for_the_firm_sign_in_again(install, monkeypatch):
    monkeypatch.setenv(firm_window.SINCE_ENV, str(int(time.time()) - 60))
    alpha = install.files[0]
    client = _window_client()
    assert _sign_in(client, install, "morgan").status_code == 200
    assert client.post("/api/auth/company", json={"file": alpha}).status_code == 200
    assert client.get("/api/customers").status_code == 200
    # the window's server started again during the run (a backup opened as a
    # company, a company unlocked): the person is still signed in
    _a_new_run(monkeypatch, restart_only=True)
    assert client.get("/api/auth/status").json()["authenticated"] is True
    assert client.get("/api/customers").status_code == 200
    # the app quit and started: the firm's sign-in, naming nothing
    _a_new_run(monkeypatch)
    assert client.get("/api/customers").status_code == 401
    assert client.get("/api/auth/status").json()["firm"] == {
        "sign_in": True,
        "window": True,
    }
    # and the sign-in then made holds
    assert _sign_in(client, install, "morgan").status_code == 200
    assert client.post("/api/auth/company", json={"file": alpha}).status_code == 200
    assert client.get("/api/customers").status_code == 200


def test_a_start_asks_again_whatever_the_page_asks_first(install, monkeypatch):
    """The page's first question at start is the status: it answers as
    signed out too, for a person in a company and for one at the firm's
    list of companies (the recovery codes page is shown from there)."""
    monkeypatch.setenv(firm_window.SINCE_ENV, str(int(time.time()) - 60))
    in_company, at_the_list = _window_client(), _window_client()
    for client in (in_company, at_the_list):
        assert _sign_in(client, install, "morgan").status_code == 200
    body = {"file": install.files[0]}
    assert in_company.post("/api/auth/company", json=body).status_code == 200
    # the page the company opens on asks for its settings at once
    assert in_company.get("/api/settings").status_code == 200
    assert at_the_list.get("/api/auth/status").json()["firm"]["signed_in"] is True
    _a_new_run(monkeypatch)
    for client in (in_company, at_the_list):
        status = client.get("/api/auth/status").json()
        assert status["authenticated"] is False
        assert status["firm"] == {"sign_in": True, "window": True}
        assert client.get("/api/companies").status_code == 401


def test_a_start_asks_a_companys_own_user_again(install, monkeypatch):
    monkeypatch.setenv(firm_window.SINCE_ENV, str(int(time.time()) - 60))
    alpha = install.files[0]
    password = firm_1961.add_local_user(install, alpha, "client")
    code = firm_store.make_link("morgan", alpha)
    client = _window_client()
    body = {"link": code, "username": "client", "password": password}
    assert client.post("/api/auth/firm/company-login", json=body).status_code == 200
    assert client.get("/api/customers").status_code == 200
    _a_new_run(monkeypatch)
    assert client.get("/api/customers").status_code == 401
    assert client.get("/api/auth/status").json()["authenticated"] is False


def test_the_time_the_run_began_is_the_launchers_and_only_in_the_window(
    install, monkeypatch
):
    monkeypatch.delenv(firm_window.SINCE_ENV, raising=False)
    assert firm_window.since() is None
    unmarked = {}
    assert firm_window.left_before_this_run(unmarked) is False and unmarked == {}
    for bad in ("", "soon", "-5", "0", "1.5"):
        monkeypatch.setenv(firm_window.SINCE_ENV, bad)
        assert firm_window.since() is None, bad
    monkeypatch.setenv(firm_window.SINCE_ENV, "1000")
    assert firm_window.since() == 1000
    # a sign-in not seen before is marked with this run, and stays
    session = {}
    assert firm_window.left_before_this_run(session) is False
    assert session == {firm_window.SESSION_RUN_KEY: 1000}
    assert firm_window.left_before_this_run(session) is False
    # the next run: it is from before this start, and is not marked again
    monkeypatch.setenv(firm_window.SINCE_ENV, "2000")
    assert firm_window.left_before_this_run(session) is True
    assert session == {firm_window.SESSION_RUN_KEY: 1000}
    assert firm_window.left_before_this_run(None) is False
    # not the window: the time means nothing
    monkeypatch.delenv(firm_window.ENV)
    assert firm_window.since() is None
    assert firm_window.left_before_this_run(session) is False


def test_a_served_install_keeps_its_sign_ins_across_a_restart(tmp_path, monkeypatch):
    """Server Edition is as it was: a restart signs nobody out unless a
    company asks for the password at each start."""
    with firm_1961.host(tmp_path, monkeypatch, companies=COMPANIES) as served:
        monkeypatch.setenv(firm_window.SINCE_ENV, str(int(time.time()) + 3600))
        client = TestClient(app)
        assert _sign_in(client, served, "morgan").status_code == 200
        body = {"file": served.files[0]}
        assert client.post("/api/auth/company", json=body).status_code == 200
        _a_new_run(monkeypatch, restart_only=True)
        assert client.get("/api/customers").status_code == 200
        assert client.get("/api/auth/status").json()["authenticated"] is True

