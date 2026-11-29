"""Setting your own password checks first that the sign-in is still good.

The routes under /api/auth/ are outside the gate that re-checks a session
against its user row on every request, so each one that acts for the
signed-in person re-checks it itself. A sign-in that has been ended (by an
administrator's password reset, a password set from another sign-in, Sign
out, a role change, deactivation or an end date) is signed out instead of
setting a password, and the user row is left as it was. The ordinary ways
of setting a password keep working: an invitee's first password, and a
change made with the current password.

Every password here is made at run time.
"""

import secrets
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.models.users import ROLE_BOOKKEEPER, ROLE_READONLY, User
from app.services import auth as auth_service

ENDED = "Your sign-in has ended. Sign in again to continue."


def _new_password() -> str:
    return secrets.token_urlsafe(18)


def _sign_in(username, password):
    """A cookie jar of its own, signed in as this user."""
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return c


def _copy_of(c):
    """A second cookie jar holding the same session cookie."""
    other = TestClient(app)
    for name, value in c.cookies.items():
        other.cookies.set(name, value)
    return other


def _invite(client, username="cpa", role=None):
    body = {"username": username, "display_name": username.title()}
    if role:
        body["role"] = role
    r = client.post("/api/users/invite", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _row(db_session, user_id):
    db_session.expire_all()
    return db_session.get(User, user_id)


def _hash_of(db_session, user_id):
    return _row(db_session, user_id).password_hash


def _ordinary_user(db_session, username="keeper", role=ROLE_BOOKKEEPER):
    password = _new_password()
    u = User(
        username=username,
        display_name=username.title(),
        password_hash=auth_service.hash_password(password),
        role=role,
        is_active=True,
    )
    db_session.add(u)
    db_session.commit()
    return u, password


def _refused_as_ended(r):
    assert r.status_code == 401, r.text
    assert r.json()["detail"] == ENDED


def _signed_out(c):
    assert c.get("/api/auth/status").json()["authenticated"] is False


# ---------------------------------------------------------------------------
# An ended one-time-password sign-in cannot set a password
# ---------------------------------------------------------------------------


def test_a_sign_in_ended_by_an_administrators_reset_cannot_set_a_password(
    client, db_session
):
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])

    reset = _new_password()
    r = client.put(f"/api/users/{inv['id']}", json={"password": reset})
    assert r.status_code == 200, r.text
    before = _hash_of(db_session, inv["id"])

    _refused_as_ended(
        session.post("/api/auth/password", json={"new_password": _new_password()})
    )
    assert _hash_of(db_session, inv["id"]) == before
    assert auth_service.verify_password(reset, before)
    _signed_out(session)
    # the administrator's reset password still signs in
    _sign_in("cpa", reset)


def test_a_second_sign_in_with_the_same_one_time_password_is_ended_by_the_first(
    client, db_session
):
    inv = _invite(client)
    first = _sign_in("cpa", inv["password"])
    second = _sign_in("cpa", inv["password"])

    chosen = _new_password()
    r = first.post("/api/auth/password", json={"new_password": chosen})
    assert r.status_code == 200, r.text
    after_first = _hash_of(db_session, inv["id"])

    _refused_as_ended(
        second.post("/api/auth/password", json={"new_password": _new_password()})
    )
    assert _hash_of(db_session, inv["id"]) == after_first
    assert _row(db_session, inv["id"]).must_change_password is False
    _signed_out(second)
    # the first sign-in keeps working, and its password signs in
    assert first.get("/api/customers").status_code == 200
    _sign_in("cpa", chosen)


def test_a_copy_of_a_one_time_password_sign_in_is_ended_by_sign_out(client, db_session):
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    copy = _copy_of(session)
    before = _hash_of(db_session, inv["id"])

    assert session.post("/api/auth/logout").status_code == 200
    _refused_as_ended(
        copy.post("/api/auth/password", json={"new_password": _new_password()})
    )
    assert _hash_of(db_session, inv["id"]) == before
    assert _row(db_session, inv["id"]).must_change_password is True


def test_a_one_time_password_sign_in_is_ended_by_a_role_change(client, db_session):
    inv = _invite(client, role=ROLE_BOOKKEEPER)
    session = _sign_in("cpa", inv["password"])
    before = _hash_of(db_session, inv["id"])

    r = client.put(f"/api/users/{inv['id']}", json={"role": ROLE_READONLY})
    assert r.status_code == 200, r.text
    _refused_as_ended(
        session.post("/api/auth/password", json={"new_password": _new_password()})
    )
    assert _hash_of(db_session, inv["id"]) == before


def test_a_deactivated_sign_in_cannot_set_a_password(client, db_session):
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    before = _hash_of(db_session, inv["id"])

    r = client.put(f"/api/users/{inv['id']}", json={"is_active": False})
    assert r.status_code == 200, r.text
    _refused_as_ended(
        session.post("/api/auth/password", json={"new_password": _new_password()})
    )
    assert _hash_of(db_session, inv["id"]) == before
    assert _row(db_session, inv["id"]).must_change_password is True


def test_a_sign_in_past_its_end_date_cannot_set_a_password(client, db_session):
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    before = _hash_of(db_session, inv["id"])

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    r = client.put(f"/api/users/{inv['id']}", json={"expires_on": yesterday})
    assert r.status_code == 200, r.text
    _refused_as_ended(
        session.post("/api/auth/password", json={"new_password": _new_password()})
    )
    assert _hash_of(db_session, inv["id"]) == before
    assert _row(db_session, inv["id"]).must_change_password is True


def test_an_ordinary_sign_in_ended_elsewhere_cannot_change_its_password(
    client, db_session
):
    user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    other = _sign_in("keeper", password)

    chosen = _new_password()
    r = other.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": chosen},
    )
    assert r.status_code == 200, r.text
    after = _hash_of(db_session, user.id)

    # the old password is known to this ended sign-in, but it is ended
    _refused_as_ended(
        session.post(
            "/api/auth/password",
            json={"current_password": password, "new_password": _new_password()},
        )
    )
    assert _hash_of(db_session, user.id) == after
    _sign_in("keeper", chosen)


# ---------------------------------------------------------------------------
# The other routes outside the gate
# ---------------------------------------------------------------------------


def test_sign_out_from_an_ended_copy_leaves_the_current_sign_in_alone(
    client, db_session
):
    _user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    copy = _copy_of(session)
    assert session.post("/api/auth/logout").status_code == 200

    current = _sign_in("keeper", password)
    # the ended copy signs itself out, and nobody else
    assert copy.post("/api/auth/logout").status_code == 200
    assert current.get("/api/customers").status_code == 200


def test_status_reports_an_ended_sign_in_as_signed_out(client, db_session):
    user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    assert session.get("/api/auth/status").json()["authenticated"] is True

    r = client.put(f"/api/users/{user.id}", json={"is_active": False})
    assert r.status_code == 200, r.text
    status = session.get("/api/auth/status").json()
    assert status["authenticated"] is False
    assert "user" not in status
    # and it stays signed out
    assert session.get("/api/customers").status_code == 401


# ---------------------------------------------------------------------------
# What legitimate sign-ins do is unchanged
# ---------------------------------------------------------------------------


def test_an_invitee_sets_the_first_password_without_the_current_one(client, db_session):
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    chosen = _new_password()
    r = session.post("/api/auth/password", json={"new_password": chosen})
    assert r.status_code == 200, r.text
    assert auth_service.verify_password(chosen, _hash_of(db_session, inv["id"]))
    status = session.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert status["user"]["must_change_password"] is False
    assert session.get("/api/customers").status_code == 200


def test_an_ordinary_change_with_the_current_password_keeps_this_sign_in(
    client, db_session
):
    user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    chosen = _new_password()
    r = session.post(
        "/api/auth/password",
        json={"current_password": password, "new_password": chosen},
    )
    assert r.status_code == 200, r.text
    assert auth_service.verify_password(chosen, _hash_of(db_session, user.id))
    assert session.get("/api/customers").status_code == 200
    assert session.get("/api/auth/status").json()["authenticated"] is True


def test_an_ordinary_change_without_the_current_password_is_still_refused(
    client, db_session
):
    user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    before = _hash_of(db_session, user.id)
    r = session.post("/api/auth/password", json={"new_password": _new_password()})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "The current password is not right."
    r = session.post(
        "/api/auth/password",
        json={"current_password": _new_password(), "new_password": _new_password()},
    )
    assert r.status_code == 403, r.text
    assert _hash_of(db_session, user.id) == before
    assert session.get("/api/customers").status_code == 200


def test_sign_out_still_ends_every_copy_of_a_good_sign_in(client, db_session):
    _user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    copy = _copy_of(session)
    assert session.post("/api/auth/logout").status_code == 200
    assert copy.get("/api/customers").status_code == 401


# ---------------------------------------------------------------------------
# The idle cap, and two sign-ins setting a password at the same moment
# ---------------------------------------------------------------------------

IDLE = "Session expired (idle timeout)"


def _with_idle_cap(monkeypatch, seconds=60):
    """Turn the idle cap on (the test harness turns it off): the gate's own
    copy of the setting and the one the /api/auth/ routes read."""
    import app.config as config_module
    import app.main as main_module

    monkeypatch.setattr(main_module, "SESSION_IDLE_TIMEOUT_SECONDS", seconds)
    monkeypatch.setattr(config_module, "SESSION_IDLE_TIMEOUT_SECONDS", seconds)


def _clock_at(monkeypatch, base, offset):
    import app.main as main_module

    monkeypatch.setattr(main_module._time, "time", lambda: base + offset)


def test_a_one_time_password_sign_in_idle_too_long_cannot_set_a_password(
    client, db_session, monkeypatch
):
    import app.main as main_module

    _with_idle_cap(monkeypatch)
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    # the shell's own read stamps the sign-in's last activity
    assert session.get("/api/system").status_code == 200
    before = _hash_of(db_session, inv["id"])

    _clock_at(monkeypatch, main_module._time.time(), 3600)
    r = session.post("/api/auth/password", json={"new_password": _new_password()})
    assert r.status_code == 401, r.text
    assert r.json()["detail"] == IDLE
    assert _hash_of(db_session, inv["id"]) == before
    assert _row(db_session, inv["id"]).must_change_password is True
    _signed_out(session)


def test_status_reports_a_sign_in_idle_too_long_as_signed_out(
    client, db_session, monkeypatch
):
    import app.main as main_module

    _with_idle_cap(monkeypatch)
    _user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    assert session.get("/api/customers").status_code == 200

    base = main_module._time.time()
    _clock_at(monkeypatch, base, 30)
    # a status check reads the last activity but does not refresh it
    assert session.get("/api/auth/status").json()["authenticated"] is True
    _clock_at(monkeypatch, base, 90)
    assert session.get("/api/auth/status").json()["authenticated"] is False


def test_sign_out_from_an_idle_sign_in_still_ends_a_copy_kept_active(
    client, db_session, monkeypatch
):
    import app.main as main_module

    _with_idle_cap(monkeypatch)
    _user, password = _ordinary_user(db_session)
    session = _sign_in("keeper", password)
    assert session.get("/api/customers").status_code == 200
    copy = _copy_of(session)

    base = main_module._time.time()
    _clock_at(monkeypatch, base, 30)
    assert copy.get("/api/customers").status_code == 200
    # past the cap for the original, not for the copy
    _clock_at(monkeypatch, base, 80)
    assert session.post("/api/auth/logout").status_code == 200
    assert copy.get("/api/customers").status_code == 401


def test_setting_the_first_password_counts_as_activity(client, db_session, monkeypatch):
    import app.main as main_module

    _with_idle_cap(monkeypatch)
    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    assert session.get("/api/system").status_code == 200

    base = main_module._time.time()
    _clock_at(monkeypatch, base, 45)
    r = session.post("/api/auth/password", json={"new_password": _new_password()})
    assert r.status_code == 200, r.text
    _clock_at(monkeypatch, base, 90)
    assert session.get("/api/customers").status_code == 200


def test_a_password_set_elsewhere_after_the_check_still_ends_this_sign_in(
    client, db_session, monkeypatch
):
    """Two sign-ins with the same one-time password set a password at the
    same moment: the other one's change lands after this one's check and
    before its write. This one is ended and changes nothing."""
    import app.routes.auth as auth_routes

    inv = _invite(client)
    session = _sign_in("cpa", inv["password"])
    real_refusal = auth_routes.sign_in_refusal
    elsewhere = auth_service.hash_password(_new_password())

    def refusal_then_the_other_change(s):
        out = real_refusal(s)
        row = _row(db_session, inv["id"])
        row.password_hash = elsewhere
        row.must_change_password = False
        auth_service.bump_session_version(row)
        db_session.commit()
        return out

    monkeypatch.setattr(auth_routes, "sign_in_refusal", refusal_then_the_other_change)
    _refused_as_ended(
        session.post("/api/auth/password", json={"new_password": _new_password()})
    )
    monkeypatch.setattr(auth_routes, "sign_in_refusal", real_refusal)
    assert _hash_of(db_session, inv["id"]) == elsewhere
    _signed_out(session)


def test_the_version_claim_refuses_a_row_that_moved_on_since_it_was_read(client):
    """The claim is made against the database, not the copy in hand: a row
    whose version moved on after it was read is not written."""
    from sqlalchemy import update

    import app.database as database
    import app.routes.auth as auth_routes

    inv = _invite(client)
    db = database.SessionLocal()
    try:
        stale = db.get(User, inv["id"])
        seen = stale.session_version or 0
        # another sign-in's change lands; the object in hand keeps the old value
        db.execute(
            update(User)
            .where(User.id == inv["id"])
            .values(session_version=seen + 1)
            .execution_options(synchronize_session=False)
        )
        assert stale.session_version == seen
        assert auth_routes._claim_session_version(db, stale, seen) is False

        db.refresh(stale)
        assert auth_routes._claim_session_version(db, stale, seen + 1) is True
        db.commit()
        db.expire_all()
        assert db.get(User, inv["id"]).session_version == seen + 2
    finally:
        db.close()
