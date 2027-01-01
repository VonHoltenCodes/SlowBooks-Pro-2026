"""Firm staff inside a company file (#1961, stage 1).

A new company on an install with a firm profile starts with the firm's
staff and their roles: a `users` row each, auth_source 'firm', no password
of its own. These tests cover the seeding and the guards: a firm row can be
given no local password and is never signed in as by the company's own
sign-in, on the firm's install or on one with no firm profile at all.
"""

import pytest

from app.models.users import User
from app.services import auth as auth_service
from app.services import company_service, firm_store, firm_users
from tests import firm_1961, made_up


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch) as made:
        yield made


@pytest.fixture
def plain_install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch, firm=False) as made:
        yield made


def test_a_new_company_starts_with_the_firms_staff(install):
    for filename in install.files:
        assert firm_1961.users_of(install, filename) == [
            ("lee", "firm", "bookkeeper", True, "!"),
            ("morgan", "firm", "admin", True, "!"),
        ]
        with firm_1961.company(install, filename) as db:
            assert firm_users.company_firm_id(db) == firm_store.firm_id()
            assert firm_users.belongs(db) is True
            assert db.query(User).filter_by(username="morgan").one().display_name == (
                "Morgan Reyes"
            )


def test_a_person_whose_sign_in_is_off_is_not_put_in_a_new_company(install):
    firm_store.update_person("morgan", "lee", is_active=False)
    made = company_service.manifest_create_company("Cedar Street Dental")
    assert made["success"]
    assert [u[0] for u in firm_1961.users_of(install, made["file"])] == ["morgan"]


def test_a_person_added_later_is_in_the_next_company_only(install):
    firm_store.add_person("morgan", "kim", "Kim", "readonly")
    made = company_service.manifest_create_company("Cedar Street Dental")
    assert ("kim", "firm", "readonly", True, "!") in firm_1961.users_of(
        install, made["file"]
    )
    assert "kim" not in [u[0] for u in firm_1961.users_of(install, install.files[0])]


def test_with_no_firm_profile_a_new_company_has_no_users(plain_install):
    for filename in plain_install.files:
        assert firm_1961.users_of(plain_install, filename) == []
        with firm_1961.company(plain_install, filename) as db:
            assert firm_users.company_firm_id(db) is None
            assert firm_users.belongs(db) is False


def test_a_firm_profile_that_cannot_be_read_makes_no_company(install):
    (install.dir / "firm.json").write_text("{", encoding="utf-8")
    firm_store.forget_cache()
    made = company_service.manifest_create_company("Cedar Street Dental")
    assert made["success"] is False
    assert not (install.dir / "companies" / "cedar-street-dental.db").exists()
    assert len(company_service.manifest_list_companies()) == 2


def test_the_firms_id_is_not_a_setting_a_page_reads(install):
    from app.services.settings_service import get_all_settings

    with firm_1961.company(install, install.files[0]) as db:
        assert "firm_id" not in get_all_settings(db)


# ---- a firm row is never a local sign-in --------------------------------


def _firm_row(db, username="morgan", role="admin"):
    db.add(
        User(
            username=username,
            display_name=username.title(),
            password_hash=firm_users.NO_PASSWORD,
            auth_source=firm_users.FIRM,
            role=role,
            is_active=True,
        )
    )
    db.commit()


@pytest.mark.parametrize("guess", ["", "!", " ", "morgan", None])
def test_no_password_matches_a_firm_row(db_session, guess):
    from app.services.settings_service import set_setting

    _firm_row(db_session)
    set_setting(db_session, auth_service.AUTH_PASSWORD_KEY, firm_users.NO_PASSWORD)
    db_session.commit()
    given = made_up.password() if guess is None else guess
    assert auth_service.verify_password(given, firm_users.NO_PASSWORD) is False
    assert auth_service.authenticate(db_session, given, username="morgan") is None
    assert auth_service.authenticate(db_session, given) is None
    assert auth_service.check_password(db_session, given) is False


def test_the_local_sign_in_refuses_a_firm_row_on_an_install_with_no_firm(
    unauthed_client, db_session
):
    """A company file that left its firm: opened where there is no firm
    directory, its firm rows are nobody's sign-in."""
    from app.services.settings_service import set_setting

    _firm_row(db_session)
    set_setting(db_session, auth_service.AUTH_PASSWORD_KEY, firm_users.NO_PASSWORD)
    db_session.commit()
    assert firm_store.exists() is False
    for guess in ("!", " ", "morgan", made_up.password()):
        r = unauthed_client.post(
            "/api/auth/login", json={"username": "morgan", "password": guess}
        )
        assert r.status_code == 401, guess
        assert r.json() == {"detail": "Incorrect password"}
    status = unauthed_client.get("/api/auth/status").json()
    assert status["authenticated"] is False
    # firm rows are not offered as names to sign in under
    assert status["multi_user"] is False
    assert "usernames" not in status


def test_a_local_user_of_a_file_that_left_its_firm_still_signs_in(
    unauthed_client, db_session
):
    from app.services.auth import hash_password
    from app.services.settings_service import set_setting

    _firm_row(db_session)
    set_setting(db_session, auth_service.AUTH_PASSWORD_KEY, firm_users.NO_PASSWORD)
    password = made_up.password()
    db_session.add(
        User(
            username="owner",
            display_name="Owner",
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
        )
    )
    db_session.commit()
    r = unauthed_client.post("/api/auth/login", json={"password": password})
    assert r.status_code == 200, r.text
    assert unauthed_client.get("/api/auth/status").json()["user"]["username"] == "owner"
    # the firm rows are listed, and cannot be given a password
    users = unauthed_client.get("/api/users").json()
    firm = next(u for u in users if u["username"] == "morgan")
    assert firm["auth_source"] == "firm"
    r = unauthed_client.put(
        f"/api/users/{firm['id']}", json={"password": made_up.password()}
    )
    assert r.status_code == 409
    assert r.json()["detail"] == firm_users.PASSWORD_REFUSAL
    db_session.expire_all()
    assert db_session.get(User, firm["id"]).password_hash == firm_users.NO_PASSWORD


def test_setup_is_refused_on_a_firm_file_nobody_set_up(unauthed_client, db_session):
    """Setup would sign in as the file's first user row: a firm person's."""
    _firm_row(db_session)
    assert unauthed_client.get("/api/auth/status").json()["setup_needed"] is True
    r = unauthed_client.post("/api/auth/setup", json={"password": made_up.password()})
    assert r.status_code == 403
    assert r.json()["detail"] == firm_users.FIRM_FILE_SETUP_REFUSAL
    assert unauthed_client.get("/api/auth/status").json()["authenticated"] is False
    assert auth_service.password_is_set(db_session) is False


def test_a_session_that_names_a_firm_row_is_refused_without_the_firm(
    db_session, monkeypatch
):
    """The signed cookie alone is not enough: with no firm directory, or
    with no firm sign-in in the session, a firm row's session has ended."""
    import app.database as db_module

    _firm_row(db_session)
    user = db_session.query(User).filter_by(username="morgan").one()
    monkeypatch.setattr(db_module, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    session = {
        "authenticated": True,
        "user_id": user.id,
        "session_version": user.session_version,
    }
    assert auth_service.check_session_user(dict(session))[0] == "revoked"
    forged = dict(session, firm_user="morgan", firm_sv=0, firm_id="0" * 32)
    assert auth_service.check_session_user(forged)[0] == "revoked"


def test_a_firm_sign_in_names_no_local_row(db_session, monkeypatch):
    import app.database as db_module
    from app.services.auth import hash_password

    db_session.add(
        User(
            username="owner",
            display_name="Owner",
            password_hash=hash_password(made_up.password()),
            role="admin",
            is_active=True,
        )
    )
    db_session.commit()
    user = db_session.query(User).filter_by(username="owner").one()
    monkeypatch.setattr(db_module, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    session = {"authenticated": True, "user_id": user.id, "session_version": 0}
    assert auth_service.check_session_user(dict(session))[0] == "ok"
    mixed = dict(session, firm_user="owner", firm_sv=0, firm_id="0" * 32)
    assert auth_service.check_session_user(mixed)[0] == "revoked"


def test_a_firm_row_is_good_only_while_the_directory_says_so(install):
    import app.database as db_module

    with firm_1961.company(install, install.files[0]) as db:
        user = db.query(User).filter_by(username="lee").one()
        user_id, row_version = user.id, user.session_version
    version = firm_store.person("lee")["session_version"]
    session = {
        "authenticated": True,
        "user_id": user_id,
        "session_version": row_version,
        firm_users.SESSION_USER_KEY: "lee",
        firm_users.SESSION_VERSION_KEY: version,
        firm_users.SESSION_FIRM_KEY: firm_store.firm_id(),
    }
    assert db_module.SessionLocal is not None
    assert auth_service.check_session_user(dict(session))[0] == "ok"
    # another person's firm sign-in does not open this row
    other = dict(session, **{firm_users.SESSION_USER_KEY: "morgan"})
    assert auth_service.check_session_user(other)[0] == "revoked"
    # turned off in the directory: the very next check refuses it
    firm_store.update_person("morgan", "lee", is_active=False)
    assert auth_service.check_session_user(dict(session))[0] == "revoked"
    firm_store.update_person("morgan", "lee", is_active=True)
    assert auth_service.check_session_user(dict(session))[0] == "revoked"


def test_a_company_of_another_firm_grants_nothing(install):
    from app.services.settings_service import set_setting

    with firm_1961.company(install, install.files[0]) as db:
        set_setting(db, firm_users.FIRM_ID_SETTING, "f" * 32)
        db.commit()
        assert firm_users.belongs(db) is False
        assert firm_users.firm_row(db, "morgan") is None
    assert [c["file"] for c in firm_users.granted_companies("morgan")] == [
        install.files[1]
    ]


def test_granted_companies_follow_the_rows(install):
    assert [c["name"] for c in firm_users.granted_companies("lee")] == [
        "Alpha Hardware",
        "Bravo Food Pantry",
    ]
    with firm_1961.company(install, install.files[1]) as db:
        db.query(User).filter_by(username="lee").one().is_active = False
        db.commit()
    assert [c["name"] for c in firm_users.granted_companies("lee")] == [
        "Alpha Hardware"
    ]
    assert firm_users.granted_companies("nobody") == []


def test_a_connection_made_by_a_firm_person_ends_with_them(install):
    from app.services.api_token_service import _maker_still_admin

    with firm_1961.company(install, install.files[0]) as db:
        assert _maker_still_admin(db, "morgan") is True
        assert _maker_still_admin(db, "lee") is False  # a bookkeeper here
    firm_store.add_person("morgan", "kim", "Kim", "admin")
    firm_store.update_person("kim", "morgan", is_active=False)
    with firm_1961.company(install, install.files[0]) as db:
        assert _maker_still_admin(db, "morgan") is False
