"""Firm Staff (#1961, stage 1): the firm administrator's list of the firm's
people (add, change role, turn off, reset a password), each change in the
firm's own log; firm staff added to a company that already exists; a
company's direct sign-in address; and leaving the firm, which starts with a
local administrator made in that company."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.users import User
from app.routes import firm as firm_routes
from app.routes import users as users_routes
from app.services import firm_store, firm_users, served_companies
from tests import firm_1961, made_up


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch) as made:
        yield made


def _in(install, username, filename=None):
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/company", json={"file": filename or install.files[0]})
    assert r.status_code == 200, r.text
    return client


STAFF_OPERATIONS = [
    ("GET", "/api/auth/firm/staff", None),
    ("POST", "/api/auth/firm/staff", {"username": "kim", "role": "readonly"}),
    ("PUT", "/api/auth/firm/staff/lee", {"role": "admin"}),
    ("POST", "/api/auth/firm/staff/lee/reset-password", None),
    ("GET", "/api/auth/firm/activity", None),
    ("POST", "/api/auth/firm/recovery-codes", {}),
    ("POST", "/api/auth/firm/recovery-codes/saved", None),
    ("GET", "/api/auth/firm/company-link", None),
    ("POST", "/api/auth/firm/company-link", None),
    ("DELETE", "/api/auth/firm/company-link", None),
    ("POST", "/api/auth/firm/staff/lee/companies", {"action": "remove"}),
    ("GET", "/api/auth/firm/runs/none", None),
    (
        "PUT",
        "/api/auth/firm/staff/lee/companies/alpha-hardware.db",
        {"is_active": False},
    ),
]


def _unchanged(install, before):
    """Nothing but what a sign-in itself records (its time) is different."""
    now = (install.dir / "firm.json").read_text(encoding="utf-8")
    assert firm_store._what_a_copy_is_for(now) == firm_store._what_a_copy_is_for(before)


@pytest.mark.parametrize("method, path, body", STAFF_OPERATIONS)
def test_firm_staff_operations_are_a_firm_administrators(install, method, path, body):
    """Not a caller with no sign-in, not a person who is not a firm
    administrator (an administrator of the company included), not one of
    the company's own users, and never an API token."""
    with firm_1961.company(install, install.files[0]) as db:
        db.query(User).filter_by(username="lee").one().role = "admin"
        db.commit()
    local_password = firm_1961.add_local_user(
        install, install.files[0], "owner", "admin"
    )
    link = firm_store.make_link("morgan", install.files[0])
    before = (install.dir / "firm.json").read_text(encoding="utf-8")

    r = TestClient(app).request(method, path, json=body)
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})

    lee = _in(install, "lee")
    assert lee.get("/api/auth/status").json()["user"]["role"] == "admin"
    r = lee.request(method, path, json=body)
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.FIRM_ADMIN_ONLY})

    owner = TestClient(app)
    r = owner.post(
        "/api/auth/firm/company-login",
        json={"link": link, "username": "owner", "password": local_password},
    )
    assert r.status_code == 200
    r = owner.request(method, path, json=body)
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})

    morgan = _in(install, "morgan")
    r = morgan.request(
        method,
        path,
        json=body,
        headers={"Authorization": "Bearer " + made_up.password()},
    )
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.TOKEN_REFUSAL})
    _unchanged(install, before)


@pytest.mark.parametrize("method, path, body", STAFF_OPERATIONS)
def test_with_no_firm_profile_the_staff_operations_are_not_there(
    tmp_path, monkeypatch, method, path, body
):
    with firm_1961.host(tmp_path, monkeypatch, firm=False):
        r = TestClient(app).request(method, path, json=body)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"})


def test_a_real_api_token_reaches_nothing_of_the_firm(install):
    """An AI assistant's connection, or any API token, even one made by the
    firm administrator: no firm staff operation, and no users route."""
    morgan = _in(install, "morgan")
    r = morgan.post("/api/tokens", json={"label": "Reports", "role": "bookkeeper"})
    assert r.status_code == 201, r.text
    headers = {
        "Authorization": "Bearer " + r.json()["token"],
        "X-SlowBooks-Company": install.files[0],
    }
    bare = TestClient(app)
    assert bare.get("/api/customers", headers=headers).status_code == 200
    for method, path, body in STAFF_OPERATIONS:
        r = bare.request(method, path, json=body, headers=headers)
        assert (r.status_code, r.json()) == (
            403,
            {"detail": firm_routes.TOKEN_REFUSAL},
        ), path
    for method, path, body in (
        ("GET", "/api/users/firm-staff", None),
        ("POST", "/api/users/firm", {"username": "lee"}),
        ("GET", "/api/users", None),
    ):
        assert bare.request(method, path, json=body, headers=headers).status_code == 403
    # ...and the token is a company's, in that company alone
    other = dict(headers, **{"X-SlowBooks-Company": install.files[1]})
    assert bare.get("/api/customers", headers=other).status_code == 401


def test_the_firm_administrator_lists_adds_changes_and_turns_off(install):
    morgan = _in(install, "morgan")
    listed = morgan.get("/api/auth/firm/staff").json()
    assert listed["firm"] == firm_1961.FIRM_NAME and listed["you"] == "morgan"
    assert listed["log"] == "firm-audit.log"
    assert [(p["username"], p["role"], p["is_active"]) for p in listed["people"]] == [
        ("lee", "bookkeeper", True),
        ("morgan", "admin", True),
    ]
    assert "hash" not in str(listed) and "argon2" not in str(listed)
    assert set(listed["people"][0]) == {
        "username",
        "display_name",
        "role",
        "is_active",
        "must_change_password",
        "locked",
        "locked_until",
        "created_at",
        "last_login_at",
        # an administrator's recovery codes: a count and a date, never a code
        "recovery_codes_left",
        "recovered_at",
    }

    r = morgan.post(
        "/api/auth/firm/staff",
        json={"username": "Kim", "display_name": "Kim Osei", "role": "accountant"},
    )
    assert r.status_code == 201, r.text
    made = r.json()
    one_time = made["password"]
    assert made["username"] == "kim" and made["must_change_password"] is True
    assert len(one_time) >= 12
    # shown once: not in the list, the file or the log
    assert one_time not in morgan.get("/api/auth/firm/staff").text
    assert one_time not in (install.dir / "firm.json").read_text(encoding="utf-8")
    assert one_time not in (install.dir / "firm-audit.log").read_text(encoding="utf-8")
    # in no existing company until an administrator there adds them
    kim = TestClient(app)
    r = kim.post("/api/auth/firm/login", json={"username": "kim", "password": one_time})
    assert r.json()["must_change_password"] is True
    r = kim.post("/api/auth/firm/password", json={"new_password": made_up.password()})
    assert r.json() == {"status": "ok", "authenticated": False, "companies": []}

    for body, code in (
        ({"username": "kim", "role": "readonly"}, 409),
        ({"username": "a b", "role": "readonly"}, 400),
        ({"username": "pat", "role": "owner"}, 400),
        ({"username": "system", "role": "readonly"}, 400),
    ):
        assert morgan.post("/api/auth/firm/staff", json=body).status_code == code, body

    r = morgan.put("/api/auth/firm/staff/kim", json={"role": "bookkeeper"})
    assert r.status_code == 200 and r.json()["role"] == "bookkeeper"
    r = morgan.put("/api/auth/firm/staff/kim", json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert kim.get("/api/auth/status").json()["firm"] == {"sign_in": True}
    assert (
        morgan.put("/api/auth/firm/staff/nobody", json={"role": "admin"}).status_code
        == 404
    )
    # the firm keeps an administrator
    for change in ({"is_active": False}, {"role": "bookkeeper"}):
        r = morgan.put("/api/auth/firm/staff/morgan", json=change)
        assert (r.status_code, r.json()) == (
            409,
            {"detail": firm_store.LAST_ADMIN_MESSAGE},
        )
    assert morgan.get("/api/customers").status_code == 200


def test_a_reset_gives_a_one_time_password_and_ends_their_sessions(install):
    morgan = _in(install, "morgan")
    lee = _in(install, "lee")
    for _ in range(firm_store.LOCKOUT_FAILURES):
        firm_store.check_sign_in("lee", made_up.password())
    r = morgan.post("/api/auth/firm/staff/lee/reset-password")
    assert r.status_code == 200, r.text
    one_time = r.json()["password"]
    assert lee.get("/api/customers").status_code == 401
    old = TestClient(app).post(
        "/api/auth/firm/login",
        json={"username": "lee", "password": install.passwords["lee"]},
    )
    assert old.status_code == 401
    again = TestClient(app)
    r = again.post(
        "/api/auth/firm/login", json={"username": "lee", "password": one_time}
    )
    assert r.json() == {
        "status": "ok",
        "authenticated": False,
        "must_change_password": True,
    }
    assert morgan.post("/api/auth/firm/staff/nobody/reset-password").status_code == 404


def test_every_change_is_in_the_firms_own_log(install):
    morgan = _in(install, "morgan")
    morgan.post("/api/auth/firm/staff", json={"username": "kim", "role": "readonly"})
    morgan.put("/api/auth/firm/staff/kim", json={"role": "bookkeeper"})
    morgan.put("/api/auth/firm/staff/kim", json={"is_active": False})
    morgan.post("/api/auth/firm/staff/lee/reset-password")
    morgan.post("/api/auth/firm/company-link")
    morgan.delete("/api/auth/firm/company-link")
    lines = morgan.get("/api/auth/firm/activity").json()["lines"]
    text = str(lines)
    assert "password_hash" not in text and "argon2" not in text
    by_action = {}
    for line in lines:
        by_action.setdefault(line["action"], line)
        assert line["actor"] and line["at"]
    for action in (
        "person added",
        "person changed",
        "password reset",
        "direct sign-in link made",
        "direct sign-in link removed",
    ):
        assert action in by_action, (action, sorted(by_action))
    assert by_action["person added"]["actor"] == "morgan"
    assert by_action["person added"]["subject"] == "kim"
    # the log is a file of its own beside the directory, as private as it
    import os
    import stat

    log = install.dir / "firm-audit.log"
    if os.name == "posix":
        assert stat.S_IMODE(log.stat().st_mode) == 0o600


def test_a_company_change_to_a_firm_row_is_in_that_companys_audit_log(install):
    morgan = _in(install, "morgan")
    users = morgan.get("/api/users").json()
    lee = next(u for u in users if u["username"] == "lee")
    assert lee["auth_source"] == "firm"
    r = morgan.put(f"/api/users/{lee['id']}", json={"role": "readonly"})
    assert r.status_code == 200 and r.json()["role"] == "readonly"
    r = morgan.put(f"/api/users/{lee['id']}", json={"is_active": False})
    assert r.status_code == 200
    from app.models.audit import AuditLog

    with firm_1961.company(install, install.files[0]) as db:
        rows = db.query(AuditLog).filter(AuditLog.table_name == "users").all()
        assert len(rows) >= 2
        assert {row.username for row in rows} == {"morgan"}
    # only in that company: the other still has the firm's role
    assert ("lee", "firm", "bookkeeper", True, "!") in firm_1961.users_of(
        install, install.files[1]
    )
    assert [c["file"] for c in firm_users.granted_companies("lee")] == [
        install.files[1]
    ]
    # a company keeps an administrator
    me = next(u for u in users if u["username"] == "morgan")
    r = morgan.put(f"/api/users/{me['id']}", json={"is_active": False})
    assert (r.status_code, r.json()) == (
        409,
        {"detail": "Cannot remove the last active admin"},
    )


def test_firm_staff_are_added_to_a_company_that_already_exists(install):
    morgan = _in(install, "morgan")
    assert morgan.get("/api/users/firm-staff").json() == []
    added = firm_store.add_person("morgan", "kim", "Kim Osei", "accountant")
    firm_store.add_person("morgan", "pat", "Pat", "readonly")
    firm_store.update_person("morgan", "pat", is_active=False)
    assert morgan.get("/api/users/firm-staff").json() == [
        {"username": "kim", "display_name": "Kim Osei", "role": "accountant"}
    ]
    for body, code in (
        ({"username": "pat"}, 404),
        ({"username": "nobody"}, 404),
        ({"username": "kim", "role": "owner"}, 400),
        ({"username": "lee"}, 409),
    ):
        assert morgan.post("/api/users/firm", json=body).status_code == code, body
    r = morgan.post("/api/users/firm", json={"username": "kim", "role": "bookkeeper"})
    assert r.status_code == 201, r.text
    assert r.json()["auth_source"] == "firm" and r.json()["role"] == "bookkeeper"
    assert ("kim", "firm", "bookkeeper", True, "!") in firm_1961.users_of(
        install, install.files[0]
    )
    assert morgan.get("/api/users/firm-staff").json() == []
    kim = TestClient(app)
    kim.post(
        "/api/auth/firm/login", json={"username": "kim", "password": added["password"]}
    )
    r = kim.post("/api/auth/firm/password", json={"new_password": made_up.password()})
    assert r.json() == {"status": "ok", "authenticated": True}
    assert kim.get("/api/auth/status").json()["company_name"] == "Alpha Hardware"
    # a local username that is one of the firm's is refused to firm staff
    r = morgan.post(
        "/api/users",
        json={"username": "pat", "password": made_up.password(), "role": "readonly"},
    )
    assert (r.status_code, r.json()) == (
        409,
        {"detail": users_routes.FIRM_USERNAME_TAKEN},
    )


def test_a_companys_own_administrator_is_not_told_who_is_in_the_firm(install):
    password = firm_1961.add_local_user(install, install.files[0], "owner", "admin")
    link = firm_store.make_link("morgan", install.files[0])
    firm_store.add_person("morgan", "kim", "Kim Osei", "accountant")
    owner = TestClient(app)
    r = owner.post(
        "/api/auth/firm/company-login",
        json={"link": link, "username": "owner", "password": password},
    )
    assert r.status_code == 200
    for method, path, body in (
        ("GET", "/api/users/firm-staff", None),
        ("POST", "/api/users/firm", {"username": "kim"}),
    ):
        r = owner.request(method, path, json=body)
        assert (r.status_code, r.json()) == (
            403,
            {"detail": users_routes.FIRM_STAFF_ONLY},
        )
    # their own company's people they do see
    assert "lee" in [u["username"] for u in owner.get("/api/users").json()]
    # A local user under a username the firm uses would keep that firm
    # person from ever being added to this company: it is refused, in a
    # sentence that does not say whose the name is.
    r = owner.post(
        "/api/users",
        json={"username": "kim", "password": made_up.password(), "role": "readonly"},
    )
    assert (r.status_code, r.json()) == (
        409,
        {"detail": users_routes.USERNAME_NOT_AVAILABLE},
    )
    assert "firm" not in users_routes.USERNAME_NOT_AVAILABLE.lower()
    # an invitation makes a local user too, and is refused the same way
    r = owner.post("/api/users/invite", json={"username": "kim", "role": "accountant"})
    assert (r.status_code, r.json()) == (
        409,
        {"detail": users_routes.USERNAME_NOT_AVAILABLE},
    )
    assert "kim" not in [u[0] for u in firm_1961.users_of(install, install.files[0])]
    # so the firm person can still be added to it
    morgan = _in(install, "morgan")
    r = morgan.post("/api/users/firm", json={"username": "kim"})
    assert r.status_code == 201, r.text
    # any other name is theirs to use
    r = owner.post(
        "/api/users",
        json={"username": "casey", "password": made_up.password(), "role": "readonly"},
    )
    assert r.status_code == 201


def test_with_no_firm_profile_a_company_has_no_firm_staff_operations(
    tmp_path, monkeypatch
):
    with firm_1961.host(tmp_path, monkeypatch, firm=False):
        client = TestClient(app)
        password = made_up.password()
        assert client.post("/api/auth/setup", json={"password": password}).is_success
        for method, path, body in (
            ("GET", "/api/users/firm-staff", None),
            ("POST", "/api/users/firm", {"username": "kim"}),
        ):
            r = client.request(method, path, json=body)
            assert (r.status_code, r.json()) == (
                409,
                {"detail": users_routes.NOT_A_FIRM_COMPANY},
            )


def test_a_companys_direct_sign_in_address(install):
    morgan = _in(install, "morgan")
    assert morgan.get("/api/auth/firm/company-link").json() == {
        "code": None,
        "path": None,
    }
    made = morgan.post("/api/auth/firm/company-link").json()
    assert made["path"] == "/?company=" + made["code"] and len(made["code"]) >= 20
    assert morgan.get("/api/auth/firm/company-link").json() == made
    assert firm_store.company_for_link(made["code"]) == install.files[0]
    # a new one replaces it; the other company has its own or none
    second = morgan.post("/api/auth/firm/company-link").json()
    assert second["code"] != made["code"]
    assert firm_store.company_for_link(made["code"]) is None
    assert morgan.post("/api/auth/company", json={"file": install.files[1]}).is_success
    assert morgan.get("/api/auth/firm/company-link").json()["code"] is None
    assert morgan.post("/api/auth/company", json={"file": install.files[0]}).is_success
    assert morgan.delete("/api/auth/firm/company-link").json() == {
        "code": None,
        "path": None,
    }
    assert firm_store.company_for_link(second["code"]) is None
    # a firm administrator who is not an administrator of this company
    with firm_1961.company(install, install.files[1]) as db:
        db.query(User).filter_by(username="lee").one().role = "admin"
        db.query(User).filter_by(username="morgan").one().role = "readonly"
        db.commit()
    assert morgan.post("/api/auth/company", json={"file": install.files[1]}).is_success
    r = morgan.post("/api/auth/firm/company-link")
    assert (r.status_code, r.json()) == (403, {"detail": "Admin role required"})


def test_leaving_the_firm_starts_with_a_local_administrator(install):
    """An administrator of the company makes a local administrator in it
    first. Opened where there is no firm directory, that person signs in;
    the firm rows are nobody's sign-in, with any password."""
    morgan = _in(install, "morgan", install.files[0])
    password = made_up.password()
    r = morgan.post(
        "/api/users",
        json={
            "username": "owner",
            "display_name": "The Owner",
            "password": password,
            "role": "admin",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["auth_source"] == "local"

    # the file, on an install with no firm directory
    (install.dir / "firm.json").unlink()
    firm_store.forget_cache()
    assert firm_store.exists() is False
    assert morgan.get("/api/customers").status_code == 401
    client = TestClient(app)
    status = client.get("/api/auth/status").json()
    assert status["setup_needed"] is False and "firm" not in status
    assert status["multi_user"] is False and "usernames" not in status
    for username in ("morgan", "lee"):
        for guess in (install.passwords[username], "!", made_up.password()):
            r = client.post(
                "/api/auth/login", json={"username": username, "password": guess}
            )
            assert r.status_code == 401, (username, guess)
    r = client.post("/api/auth/setup", json={"password": made_up.password()})
    assert r.status_code == 409  # a password is "set": no second first run
    r = client.post("/api/auth/login", json={"username": "owner", "password": password})
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})
    assert client.get("/api/auth/status").json()["user"]["role"] == "admin"
    # the old firm rows are listed, and stay without a password
    rows = {u["username"]: u for u in client.get("/api/users").json()}
    assert rows["morgan"]["auth_source"] == "firm"
    r = client.put(
        f"/api/users/{rows['morgan']['id']}", json={"password": made_up.password()}
    )
    assert r.status_code == 409
    assert served_companies.NOT_SERVED  # (imported for the sentence above)
