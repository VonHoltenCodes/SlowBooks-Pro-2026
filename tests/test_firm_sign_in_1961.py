"""The firm profile's sign-in (#1961, stage 1).

With a firm profile the sign-in asks who you are first. A caller who has
not signed in learns no company's name, no username, no logo and no count;
one password is checked once, in the firm directory; after it the person
sees and can enter only the companies they have an active row in. With no
firm profile every answer is what it was.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.users import User
from app.routes import firm as firm_routes
from app.services import firm_store, firm_users, served_companies
from tests import firm_1961, made_up


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch) as made:
        yield made


@pytest.fixture
def plain_install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch, firm=False) as made:
        yield made


def _sign_in(install, username="lee", client=None):
    client = client or TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )
    assert r.status_code == 200, r.text
    return client, r.json()


def _enter(client, filename):
    return client.post("/api/auth/company", json={"file": filename})


# ---- with no firm profile, nothing is different --------------------------


def test_with_no_firm_profile_the_status_is_todays(plain_install):
    assert TestClient(app).get("/api/auth/status").json() == {
        "setup_needed": True,
        "authenticated": False,
        "multi_user": False,
        "company_name": "Alpha Hardware",
        "accountants_copy": None,
        "desktop": False,
        "companies": [
            {
                "file": "alpha-hardware.db",
                "name": "Alpha Hardware",
                "current": True,
                "opens": False,
            },
            {
                "file": "bravo-food-pantry.db",
                "name": "Bravo Food Pantry",
                "current": False,
                "opens": False,
            },
        ],
        "has_data": False,
    }


def test_with_no_firm_profile_the_sign_in_answers_are_todays(plain_install):
    client = TestClient(app)
    r = client.post("/api/auth/login", json={"password": made_up.password()})
    assert (r.status_code, r.json()) == (
        409,
        {"detail": "Setup required — set a password first"},
    )
    r = _enter(client, plain_install.files[1])
    assert (r.status_code, r.json()) == (
        200,
        {"status": "ok", "authenticated": False, "username": ""},
    )
    r = client.get("/api/auth/company-logo")
    assert (r.status_code, r.json()) == (404, {"detail": "No logo is set."})
    r = TestClient(app).get("/api/customers", headers={"X-SlowBooks-Company": "no.db"})
    assert r.status_code == 421
    password = made_up.password()
    client = TestClient(app)
    r = client.post("/api/auth/setup", json={"password": password})
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})
    status = client.get("/api/auth/status").json()
    assert "firm" not in status
    assert status["user"]["username"] == "admin"
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"password": made_up.password()})
    assert (r.status_code, r.json()) == (401, {"detail": "Incorrect password"})
    r = client.post("/api/auth/login", json={"password": password})
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})


def test_with_no_firm_profile_the_firm_sign_in_is_not_there(plain_install):
    client = TestClient(app)
    for path, body in (
        ("/api/auth/firm/login", {"username": "lee", "password": made_up.password()}),
        ("/api/auth/firm/password", {"new_password": made_up.password()}),
        (
            "/api/auth/firm/company-login",
            {"link": "x", "username": "lee", "password": made_up.password()},
        ),
    ):
        r = client.post(path, json=body)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), path


# ---- before the sign-in: nothing of any company ---------------------------

NOTHING = {
    "setup_needed": False,
    "authenticated": False,
    "multi_user": False,
    "company_name": "",
    "accountants_copy": None,
    "desktop": False,
    "firm": {"sign_in": True},
}


def _says_nothing(install, text: str):
    low = text.lower()
    for word in ("alpha", "bravo", "hardware", "pantry", "morgan", "lee", "lantern"):
        assert word not in low, word
    for filename in install.files:
        assert filename not in text


def test_an_unauthenticated_status_names_nothing(install):
    r = TestClient(app).get("/api/auth/status")
    assert r.json() == NOTHING
    _says_nothing(install, r.text)


def test_the_status_is_the_same_whatever_the_install_holds(tmp_path, monkeypatch):
    """No count either: one company or three, one person or several."""
    with firm_1961.host(
        tmp_path,
        monkeypatch,
        staff=(),
        companies=("Alpha Hardware",),
        served=False,
    ):
        assert TestClient(app).get("/api/auth/status").json() == NOTHING


def test_a_cookie_or_header_changes_nothing_before_the_sign_in(install):
    client = TestClient(app)
    for filename in (install.files[1], "nothing-here.db", "../x", ""):
        r = client.get("/api/auth/status", headers={"X-SlowBooks-Company": filename})
        assert (r.status_code, r.json()) == (200, NOTHING), filename
        r = client.get("/api/customers", headers={"X-SlowBooks-Company": filename})
        assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})
    # a company chosen before any sign-in: refused before the name is read
    for filename in (install.files[1], "nothing-here.db"):
        r = _enter(client, filename)
        assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})
    assert client.get("/api/auth/status").json() == NOTHING


def test_a_token_that_names_a_company_learns_no_file_names(install):
    """A company header with a bearer secret that matches nothing: the same
    answer for a company that is served and one that is not there."""
    answers = set()
    for filename in (install.files[0], install.files[1], "nothing-here.db", "x"):
        r = TestClient(app).get(
            "/api/customers",
            headers={
                "X-SlowBooks-Company": filename,
                "Authorization": "Bearer " + made_up.password(),
            },
        )
        answers.add((r.status_code, r.text, r.headers.get("www-authenticate")))
    assert len(answers) == 1
    assert next(iter(answers))[0] == 401


def test_no_logo_icon_or_page_names_a_company_before_the_sign_in(install):
    from app.services import company_logo
    from app.services.settings_service import set_setting

    with firm_1961.company(install, install.files[0]) as db:
        set_setting(db, company_logo.SETTING, "logo.png")
        db.commit()
    client = TestClient(app)
    for query in (
        "",
        f"?file={install.files[0]}",
        f"?file={install.files[1]}",
        "?file=x.db",
    ):
        r = client.get("/api/auth/company-logo" + query)
        assert (r.status_code, r.json()) == (404, {"detail": "No logo is set."}), query
    for query in ("", f"?file={install.files[1]}"):
        manifest = client.get("/api/auth/app-manifest" + query)
        assert manifest.status_code == 200
        _says_nothing(install, manifest.text)
    page = client.get("/")
    assert page.status_code == 200
    _says_nothing(install, page.text)


def test_the_old_sign_in_and_setup_answer_one_thing(install):
    client = TestClient(app)
    answers = set()
    for username in ("morgan", "lee", "nobody", None):
        body = {"password": install.passwords["morgan"]}
        if username:
            body["username"] = username
        for headers in ({}, {"X-SlowBooks-Company": install.files[1]}):
            r = client.post("/api/auth/login", json=body, headers=headers)
            answers.add((r.status_code, r.text))
    assert answers == {(401, '{"detail":"Incorrect username or password"}')}
    r = client.post("/api/auth/setup", json={"password": made_up.password()})
    assert (r.status_code, r.json()) == (
        403,
        {"detail": firm_routes.LOCAL_SETUP_REFUSAL},
    )
    assert client.get("/api/auth/status").json() == NOTHING


# ---- the sign-in ----------------------------------------------------------


def test_wrong_password_unknown_person_off_and_locked_are_one_answer(install):
    firm_store.add_person("morgan", "kim", "Kim", "readonly")
    firm_store.update_person("morgan", "kim", is_active=False)
    firm_store.add_person("morgan", "pat", "Pat", "readonly")
    for _ in range(firm_store.LOCKOUT_FAILURES):
        firm_store.check_sign_in("pat", made_up.password(), address="testclient")
    assert firm_store.locked_at(firm_store.person("pat"), "testclient")
    from app.services import auth as auth_service

    checks = []
    real = auth_service.verify_password

    def counting(plain, stored):
        checks.append(1)
        return real(plain, stored)

    answers = set()
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(auth_service, "verify_password", counting)
        for username in ("lee", "kim", "pat", "nobody", "Lee ", "x" * 80):
            before = len(checks)
            r = TestClient(app).post(
                "/api/auth/firm/login",
                json={"username": username, "password": made_up.password()},
            )
            answers.add((r.status_code, r.text, tuple(sorted(r.headers.keys()))))
            # about the same time: exactly one password check each
            assert len(checks) - before == 1, username
    assert len(answers) == 1
    assert next(iter(answers))[:2] == (
        401,
        '{"detail":"Incorrect username or password"}',
    )


def test_the_tenth_failure_locks_for_fifteen_minutes(install):
    client = TestClient(app)

    def attempt(password):
        return client.post(
            "/api/auth/firm/login", json={"username": "lee", "password": password}
        ).status_code

    for _ in range(firm_store.LOCKOUT_FAILURES - 1):
        assert attempt(made_up.password()) == 401
    # nine failures: the right password still signs in, and clears the count
    assert attempt(install.passwords["lee"]) == 200
    for _ in range(firm_store.LOCKOUT_FAILURES):
        assert attempt(made_up.password()) == 401
    # the tenth locked it: the right password is refused like a wrong one
    assert attempt(install.passwords["lee"]) == 401
    install.clock.at += firm_store.LOCKOUT_SECONDS - 1
    assert attempt(install.passwords["lee"]) == 401
    install.clock.at += 2
    assert attempt(install.passwords["lee"]) == 200
    # another person was never locked
    assert _sign_in(install, "morgan")[1]["status"] == "ok"


def test_signing_in_lists_only_the_persons_companies(install):
    with firm_1961.company(install, install.files[0]) as db:
        db.query(User).filter_by(username="lee").one().is_active = False
        db.commit()
    made = firm_1961.company_service.manifest_create_company("Cedar Street Dental")
    with firm_1961.company(install, made["file"]) as db:
        db.query(User).filter_by(username="lee").delete()
        db.commit()
    served_companies._manifest_cache.update(stamp=None, rows=[])
    client, answer = _sign_in(install)
    # one company granted: the person is in it at once
    assert answer == {"status": "ok", "authenticated": True}
    status = client.get("/api/auth/status").json()
    assert status["company_name"] == "Bravo Food Pantry"
    assert status["companies"] == [
        {
            "file": "bravo-food-pantry.db",
            "name": "Bravo Food Pantry",
            "current": True,
            "opens": True,
        }
    ]
    assert status["user"] == {
        "username": "lee",
        "display_name": "Lee",
        "role": "bookkeeper",
        # the box on this company's own row for the person (#2010)
        "can_run_payroll": False,
        "must_change_password": False,
    }
    assert status["firm"] == {
        "staff": True,
        "name": firm_1961.FIRM_NAME,
        "admin": False,
    }
    listed = client.get("/api/companies").json()
    assert [c["file"] for c in listed] == ["bravo-food-pantry.db"]
    # the administrator sees all three, and chooses
    client, answer = _sign_in(install, "morgan")
    assert answer["authenticated"] is False
    assert [c["name"] for c in answer["companies"]] == [
        "Alpha Hardware",
        "Bravo Food Pantry",
        "Cedar Street Dental",
    ]
    before = client.get("/api/auth/status").json()
    assert before["authenticated"] is False and before["company_name"] == ""
    assert before["firm"]["companies"] == answer["companies"]
    assert client.get("/api/customers").status_code == 401


def test_entering_and_switching_go_by_the_grant(install):
    with firm_1961.company(install, install.files[0]) as db:
        db.query(User).filter_by(username="lee").one().is_active = False
        db.commit()
    client, _ = _sign_in(install)
    assert client.get("/api/customers").status_code == 200
    refused = set()
    for filename in (install.files[0], "nothing-here.db", "../x.db"):
        r = _enter(client, filename)
        refused.add((r.status_code, r.text))
        # ...and the session stays where it was
        assert client.get("/api/auth/status").json()["company_name"] == (
            "Bravo Food Pantry"
        )
    assert refused == {(404, '{"detail":"%s"}' % served_companies.NOT_SERVED)}
    # the company header by hand does not move a signed-in session
    r = client.get("/api/settings", headers={"X-SlowBooks-Company": install.files[0]})
    assert r.status_code == 200
    assert r.json()["company_name"] == "Bravo Food Pantry"
    # a logo of a company that is not theirs is not shown
    r = client.get(f"/api/auth/company-logo?file={install.files[0]}")
    assert r.status_code == 404
    # the role is the row's, per company
    client, _ = _sign_in(install, "morgan")
    assert _enter(client, install.files[1]).status_code == 200
    assert client.get("/api/auth/status").json()["user"]["role"] == "admin"
    with firm_1961.company(install, install.files[0]) as db:
        db.query(User).filter_by(username="morgan").one().role = "readonly"
        db.commit()
    assert _enter(client, install.files[0]).status_code == 200
    status = client.get("/api/auth/status").json()
    assert status["company_name"] == "Alpha Hardware"
    assert status["user"]["role"] == "readonly"


def test_turning_a_person_off_ends_their_open_sessions_everywhere(install):
    first, _ = _sign_in(install)
    assert _enter(first, install.files[0]).status_code == 200
    second, _ = _sign_in(install)
    assert _enter(second, install.files[1]).status_code == 200
    other, _ = _sign_in(install, "morgan")
    assert _enter(other, install.files[0]).status_code == 200
    assert first.get("/api/customers").status_code == 200
    assert second.get("/api/customers").status_code == 200
    firm_store.update_person("morgan", "lee", is_active=False)
    # the very next request, in every company
    assert first.get("/api/customers").status_code == 401
    assert second.get("/api/customers").status_code == 401
    assert first.get("/api/auth/status").json() == NOTHING
    assert _enter(second, install.files[0]).status_code == 401
    assert other.get("/api/customers").status_code == 200
    # turned back on: the old sessions stay ended
    firm_store.update_person("morgan", "lee", is_active=True)
    assert first.get("/api/customers").status_code == 401


def test_taking_a_person_out_of_one_company_ends_it_there_only(install):
    first, _ = _sign_in(install)
    assert _enter(first, install.files[0]).status_code == 200
    second, _ = _sign_in(install)
    assert _enter(second, install.files[1]).status_code == 200
    with firm_1961.company(install, install.files[0]) as db:
        db.query(User).filter_by(username="lee").one().is_active = False
        db.commit()
    assert first.get("/api/customers").status_code == 401
    assert second.get("/api/customers").status_code == 200


def test_a_forged_company_in_the_session_is_not_enough(install):
    """The row decides on every request, not what the cookie says."""
    client, _ = _sign_in(install)
    assert _enter(client, install.files[0]).status_code == 200
    with firm_1961.company(install, install.files[0]) as db:
        from app.services.settings_service import set_setting

        set_setting(db, firm_users.FIRM_ID_SETTING, "e" * 32)
        db.commit()
    # the company is no longer this firm's: the session in it ends
    assert client.get("/api/customers").status_code == 401


def test_a_firm_row_cannot_sign_in_by_the_local_path(install):
    link = firm_store.make_link("morgan", install.files[0])
    for password in (install.passwords["lee"], "!", made_up.password()):
        r = TestClient(app).post(
            "/api/auth/firm/company-login",
            json={"link": link, "username": "lee", "password": password},
        )
        assert (r.status_code, r.json()) == (
            401,
            {"detail": "Incorrect username or password"},
        )


# ---- a company's own users -------------------------------------------------


def test_a_local_user_signs_in_only_to_their_own_company(install):
    password = firm_1961.add_local_user(install, install.files[1], "client")
    link = firm_store.make_link("morgan", install.files[1])
    other_link = firm_store.make_link("morgan", install.files[0])
    body = {"username": "client", "password": password}
    answers = set()
    for code in (other_link, "no-such-code", link[:-1]):
        r = TestClient(app).post(
            "/api/auth/firm/company-login", json={**body, "link": code}
        )
        answers.add((r.status_code, r.text))
    r = TestClient(app).post(
        "/api/auth/firm/company-login",
        json={"link": link, "username": "client", "password": made_up.password()},
    )
    answers.add((r.status_code, r.text))
    # ...nor by the firm's sign-in
    r = TestClient(app).post("/api/auth/firm/login", json=body)
    answers.add((r.status_code, r.text))
    assert answers == {(401, '{"detail":"Incorrect username or password"}')}

    client = TestClient(app)
    r = client.post("/api/auth/firm/company-login", json={**body, "link": link})
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})
    status = client.get("/api/auth/status").json()
    assert status["company_name"] == "Bravo Food Pantry"
    assert status["user"]["username"] == "client"
    assert "companies" not in status
    assert status["firm"] == {"staff": False}
    assert [c["file"] for c in client.get("/api/companies").json()] == [
        install.files[1]
    ]
    # no other company, by the chooser or by the header
    r = _enter(client, install.files[0])
    assert (r.status_code, r.json()) == (404, {"detail": served_companies.NOT_SERVED})
    r = client.get("/api/settings", headers={"X-SlowBooks-Company": install.files[0]})
    assert r.json()["company_name"] == "Bravo Food Pantry"
    assert (
        client.get(f"/api/auth/company-logo?file={install.files[0]}").status_code == 404
    )
    # a readonly user of a company adds no company to the firm's install
    assert client.post("/api/companies", json={"name": "Mine"}).status_code == 403


def test_one_password_check_for_a_company_sign_in_whatever_is_wrong(install):
    from app.services import auth as auth_service

    password = firm_1961.add_local_user(install, install.files[1], "client")
    link = firm_store.make_link("morgan", install.files[1])
    checks = []
    real = auth_service.verify_password

    def counting(plain, stored):
        checks.append(1)
        return real(plain, stored)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(auth_service, "verify_password", counting)
        for code, username, given in (
            (link, "client", made_up.password()),
            (link, "nobody", password),
            (link, "lee", password),
            ("no-such-code", "client", password),
            (link, "client", password),
        ):
            before = len(checks)
            TestClient(app).post(
                "/api/auth/firm/company-login",
                json={"link": code, "username": username, "password": given},
            )
            assert len(checks) - before == 1, (code, username)


# ---- a firm person's own password ------------------------------------------


def test_a_one_time_password_opens_nothing_until_it_is_replaced(install):
    added = firm_store.add_person("morgan", "kim", "Kim", "admin")
    with firm_1961.company(install, install.files[0]) as db:
        db.add(
            User(
                username="kim",
                display_name="Kim",
                password_hash=firm_users.NO_PASSWORD,
                auth_source=firm_users.FIRM,
                role="admin",
                is_active=True,
            )
        )
        db.commit()
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/login", json={"username": "kim", "password": added["password"]}
    )
    assert r.json() == {
        "status": "ok",
        "authenticated": False,
        "must_change_password": True,
    }
    status = client.get("/api/auth/status").json()
    assert status["firm"]["must_change_password"] is True
    assert status["firm"]["companies"] == []
    r = _enter(client, install.files[0])
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.ONE_TIME_FIRST})
    assert client.get("/api/customers").status_code == 401
    r = client.post(
        "/api/auth/firm/password", json={"new_password": made_up.password()[:5]}
    )
    assert r.status_code == 400
    new = made_up.password()
    r = client.post("/api/auth/firm/password", json={"new_password": new})
    # kim is a firm administrator: their recovery codes come next, and the
    # one company they have opens when they have said they saved them
    assert r.json() == {
        "status": "ok",
        "authenticated": False,
        "recovery_codes_owed": True,
    }
    assert client.get("/api/customers").status_code == 401
    _codes, said = firm_1961.save_codes(client)
    assert said == {"status": "ok", "authenticated": True}
    assert client.get("/api/customers").status_code == 200
    # the one-time password is spent
    r = TestClient(app).post(
        "/api/auth/firm/login", json={"username": "kim", "password": added["password"]}
    )
    assert r.status_code == 401
    r = TestClient(app).post(
        "/api/auth/firm/login", json={"username": "kim", "password": new}
    )
    assert r.json() == {"status": "ok", "authenticated": True}


def test_changing_the_password_needs_the_current_one_and_ends_other_sessions(install):
    mine, _ = _sign_in(install)
    assert _enter(mine, install.files[0]).status_code == 200
    elsewhere, _ = _sign_in(install)
    assert _enter(elsewhere, install.files[1]).status_code == 200
    new = made_up.password()
    r = mine.post("/api/auth/firm/password", json={"new_password": new})
    assert r.status_code == 403
    r = mine.post(
        "/api/auth/firm/password",
        json={"new_password": new, "current_password": made_up.password()},
    )
    assert r.status_code == 403
    r = mine.post(
        "/api/auth/firm/password",
        json={"new_password": new, "current_password": install.passwords["lee"]},
    )
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})
    assert mine.get("/api/customers").status_code == 200
    assert elsewhere.get("/api/customers").status_code == 401
    r = TestClient(app).post(
        "/api/auth/firm/password", json={"new_password": made_up.password()}
    )
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})


# ---- API tokens and the AI assistant ---------------------------------------


def test_a_token_reaches_no_firm_sign_in_operation(install):
    headers = {"Authorization": "Bearer " + made_up.password()}
    client = TestClient(app)
    for path, body in (
        (
            "/api/auth/firm/login",
            {"username": "lee", "password": install.passwords["lee"]},
        ),
        ("/api/auth/firm/password", {"new_password": made_up.password()}),
        (
            "/api/auth/firm/company-login",
            {"link": "x", "username": "lee", "password": made_up.password()},
        ),
    ):
        r = client.post(path, json=body, headers=headers)
        assert (r.status_code, r.json()) == (
            403,
            {"detail": firm_routes.TOKEN_REFUSAL},
        ), path
    assert client.get("/api/auth/status").json() == NOTHING


def test_only_a_firm_administrator_adds_a_company(install):
    client, _ = _sign_in(install)
    _enter(client, install.files[0])
    with firm_1961.company(install, install.files[0]) as db:
        db.query(User).filter_by(username="lee").one().role = "admin"
        db.commit()
    r = client.post("/api/companies", json={"name": "Cedar Street Dental"})
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.FIRM_ADMIN_ONLY})
    admin, _ = _sign_in(install, "morgan")
    _enter(admin, install.files[0])
    r = admin.post("/api/companies", json={"name": "Cedar Street Dental"})
    assert r.status_code == 201, r.text
    served_companies._manifest_cache.update(stamp=None, rows=[])
    assert [u[0] for u in firm_1961.users_of(install, "cedar-street-dental.db")] == [
        "lee",
        "morgan",
    ]
    status = admin.get("/api/auth/status").json()
    assert "Cedar Street Dental" in [c["name"] for c in status["companies"]]


def test_a_company_backup_takes_a_copy_of_the_firm_directory(install):
    import os
    import stat

    admin, _ = _sign_in(install, "morgan")
    _enter(admin, install.files[0])
    r = admin.post("/api/backups", json={})
    assert r.status_code in (200, 201), r.text
    copies = sorted((install.dir / "backups").glob("firm-directory-*.json"))
    assert len(copies) == 1
    if os.name == "posix":
        assert stat.S_IMODE(copies[0].stat().st_mode) == 0o600
    # the copy is not offered as a company's backup
    listed = admin.get("/api/backups").json()
    assert "firm-directory" not in str(listed)


def test_a_sign_in_left_at_the_company_list_ends_at_the_idle_limit(
    install, monkeypatch
):
    import time

    from app import config

    client, _ = _sign_in(install, "morgan")
    assert client.get("/api/auth/status").json()["firm"]["signed_in"] is True
    monkeypatch.setattr(config, "SESSION_IDLE_TIMEOUT_SECONDS", 600)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 601)
    assert client.get("/api/auth/status").json() == NOTHING
    r = _enter(client, install.files[0])
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})


# ---- signing out ends the person's firm sign-in everywhere ----------------


def _copy_of(client):
    copy = TestClient(app)
    for name, value in client.cookies.items():
        copy.cookies.set(name, value)
    return copy


def test_signing_out_ends_a_copy_of_the_cookie_taken_before(install):
    client, _ = _sign_in(install)
    assert _enter(client, install.files[0]).status_code == 200
    copy = _copy_of(client)
    assert copy.get("/api/customers").status_code == 200

    assert client.post("/api/auth/logout").status_code == 200

    # the copy is in no company and can enter none
    assert copy.get("/api/customers").status_code == 401
    assert _enter(copy, install.files[1]).status_code in (401, 403)
    assert copy.get("/api/customers").status_code == 401
    assert _enter(copy, install.files[0]).status_code in (401, 403)
    assert "signed_in" not in copy.get("/api/auth/status").json()["firm"]
    # the person signs in again as ever
    again, _ = _sign_in(install)
    assert _enter(again, install.files[0]).status_code == 200


def test_signing_out_at_the_list_of_companies_ends_a_copy_too(install):
    client, _ = _sign_in(install)
    copy = _copy_of(client)
    assert client.post("/api/auth/logout").status_code == 200
    assert _enter(copy, install.files[0]).status_code in (401, 403)
    assert copy.get("/api/customers").status_code == 401


def test_a_copy_that_has_ended_signs_only_itself_out(install):
    client, _ = _sign_in(install)
    old = _copy_of(client)
    assert client.post("/api/auth/logout").status_code == 200
    current, _ = _sign_in(install)
    assert _enter(current, install.files[0]).status_code == 200
    # the ended copy's own sign-out leaves the new sign-in alone
    assert old.post("/api/auth/logout").status_code == 200
    assert current.get("/api/customers").status_code == 200


def test_signing_out_succeeds_when_the_firm_profile_cannot_be_written(
    install, monkeypatch
):
    client, _ = _sign_in(install)

    def refuse(*args, **kwargs):
        raise OSError("the disk is full")

    monkeypatch.setattr(firm_store, "_write_private", refuse)
    assert client.post("/api/auth/logout").status_code == 200
    assert "signed_in" not in client.get("/api/auth/status").json()["firm"]


# ---- the lock is for one username from one address -------------------------


def test_wrong_passwords_from_one_computer_do_not_lock_out_another(install):
    here = TestClient(app, client=("192.0.2.10", 50000))
    there = TestClient(app, client=("192.0.2.20", 50000))
    right = {"username": "morgan", "password": install.passwords["morgan"]}
    for _ in range(firm_store.LOCKOUT_FAILURES):
        r = here.post(
            "/api/auth/firm/login",
            json={"username": "morgan", "password": made_up.password()},
        )
        assert r.status_code == 401
    refused = here.post("/api/auth/firm/login", json=right)
    assert (refused.status_code, refused.json()) == (401, r.json())
    assert there.post("/api/auth/firm/login", json=right).status_code == 200
    install.clock.at += firm_store.LOCKOUT_SECONDS
    assert here.post("/api/auth/firm/login", json=right).status_code == 200
