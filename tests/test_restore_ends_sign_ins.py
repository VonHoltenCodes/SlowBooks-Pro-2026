"""A restore signs everyone out.

Restoring a backup replaces the whole company file, its users table
included. Sign-ins made before the restore used to keep working against the
restored users; now every sign-in to that company ends at the restore, the
restoring administrator's too, and people sign in again against the users
the backup holds. Another company on the same server keeps its sign-ins.

These run on the Server Edition harness, which serves real SQLite company
files, so the restore copies a real file over the books.
"""

import secrets
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from app.main import app
from app.services import auth as auth_service
from app.services import backup_service
from tests import test_served_companies as served_tests

served = served_tests.served
A_PW = served_tests.A_PW
B_PW = served_tests.B_PW
_sign_in = served_tests._sign_in


def _signed_in(username, password, company=None):
    c = TestClient(app)
    r = _sign_in(c, username, password, company=company)
    assert r.status_code == 200, r.text
    return c


def _replay(cookies):
    """A new browser holding a cookie copied before the restore, so the
    test sees what the server says to that cookie, not to a cleared one."""
    c = TestClient(app)
    for name, value in cookies.items():
        c.cookies.set(name, value)
    return c


def _backup(client):
    r = client.post("/api/backups")
    assert r.status_code == 200, r.text
    return r.json()["filename"]


def _restore(client, filename):
    return client.post("/api/backups/restore", json={"filename": filename})


def _alpha(served_dir):
    return served_dir / "companies" / "alpha.db"


def _user_row(path, username):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(
            "SELECT id, session_version FROM users WHERE username = ?", (username,)
        ).fetchone()


def _give_row_to_someone_else(backup_file, user_id, username, password):
    """In the backup, the row with this id is another person, an
    administrator, with the session version left as it is."""
    with closing(sqlite3.connect(backup_file)) as conn:
        conn.execute(
            "UPDATE users SET username = ?, display_name = ?, role = 'admin', "
            "password_hash = ? WHERE id = ?",
            (
                username,
                username.title(),
                auth_service.hash_password(password),
                user_id,
            ),
        )
        conn.commit()


def test_restore_signs_everyone_out_and_the_restored_users_sign_in(served):
    admin = _signed_in("pat", A_PW)
    keeper = _signed_in("lee", A_PW)
    assert keeper.get("/api/customers").status_code == 200
    backup = _backup(admin)

    # The backup holds another person, an administrator, at the id that is
    # lee's in the live books, with the same session version.
    lee_id, lee_version = _user_row(_alpha(served), "lee")
    riley_pw = secrets.token_urlsafe(12)
    _give_row_to_someone_else(
        backup_service.BACKUP_DIR / backup, lee_id, "riley", riley_pw
    )

    admin_cookie = dict(admin.cookies)
    keeper_cookie = dict(keeper.cookies)
    r = _restore(admin, backup)
    assert r.status_code == 200, r.text
    assert _user_row(_alpha(served), "riley") == (lee_id, lee_version)

    # The restoring administrator's own sign-in has ended.
    assert admin.get("/api/settings").status_code == 401
    replayed = _replay(admin_cookie).get("/api/settings")
    assert replayed.status_code == 401
    assert "restored from a backup" in replayed.json()["detail"]

    # lee's cookie names a row that is now riley's: refused, not riley's role.
    stale = _replay(keeper_cookie)
    assert stale.get("/api/users").status_code == 401
    assert stale.get("/api/customers").status_code == 401
    assert stale.get("/api/auth/status").json()["authenticated"] is False

    # The restored users sign in as the backup has them.
    riley = _signed_in("riley", riley_pw)
    assert riley.get("/api/users").status_code == 200
    assert riley.get("/api/auth/status").json()["user"]["role"] == "admin"
    assert _signed_in("pat", A_PW).get("/api/settings").status_code == 200


def test_the_page_reload_after_a_restore_lands_on_the_sign_in_screen(served):
    admin = _signed_in("pat", A_PW)
    r = _restore(admin, _backup(admin))
    assert r.status_code == 200, r.text
    status = admin.get("/api/auth/status")
    assert status.status_code == 200
    assert status.json()["authenticated"] is False
    assert status.json()["setup_needed"] is False


def test_a_backup_carrying_the_same_restore_mark_still_signs_everyone_out(served):
    # A restore, then a backup made after it: the backup carries the mark
    # that every sign-in made since carries too.
    admin = _signed_in("pat", A_PW)
    assert _restore(admin, _backup(admin)).status_code == 200
    admin = _signed_in("pat", A_PW)
    keeper = _signed_in("lee", A_PW)
    backup = _backup(admin)
    keeper_cookie = dict(keeper.cookies)
    assert _restore(admin, backup).status_code == 200
    assert _replay(keeper_cookie).get("/api/customers").status_code == 401


def test_restoring_the_safety_copy_back_signs_everyone_out_again(served):
    admin = _signed_in("pat", A_PW)
    first = _restore(admin, _backup(admin))
    assert first.status_code == 200, first.text
    safety = first.json()["safety_backup"]

    admin = _signed_in("pat", A_PW)
    keeper = _signed_in("lee", A_PW)
    keeper_cookie = dict(keeper.cookies)
    assert _restore(admin, safety).status_code == 200
    assert _replay(keeper_cookie).get("/api/customers").status_code == 401
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200


def test_a_restore_keeps_this_companys_id(served):
    admin = _signed_in("pat", A_PW)
    backup = _backup(admin)
    before = auth_service._company_id()
    # a backup from another computer carries that file's own id
    with closing(sqlite3.connect(backup_service.BACKUP_DIR / backup)) as conn:
        conn.execute(
            "UPDATE settings SET value = ? WHERE key = 'company_session_id'",
            (secrets.token_hex(16),),
        )
        conn.commit()
    assert _restore(admin, backup).status_code == 200
    admin = _signed_in("pat", A_PW)
    auth_service.forget_company_ids()  # as after a restart
    assert auth_service._company_id() == before
    assert admin.get("/api/settings").status_code == 200


def test_a_failed_restore_that_puts_the_books_back_keeps_the_sign_ins(
    served, monkeypatch
):
    admin = _signed_in("pat", A_PW)
    keeper = _signed_in("lee", A_PW)
    backup = _backup(admin)
    monkeypatch.setattr(
        backup_service,
        "bring_restored_books_up_to_date",
        lambda: {"success": False, "error": "Could not be brought up to date."},
    )
    r = _restore(admin, backup)
    assert r.status_code == 500
    assert "as they were" in r.json()["detail"]
    assert keeper.get("/api/customers").status_code == 200
    assert admin.get("/api/settings").status_code == 200


def test_another_companys_sign_ins_stay(served):
    admin = _signed_in("pat", A_PW)
    elsewhere = _signed_in("lee", B_PW, company="bravo.db")
    assert served_tests._company_name(elsewhere) == "Bravo Food Pantry"
    assert _restore(admin, _backup(admin)).status_code == 200
    assert elsewhere.get("/api/customers").status_code == 200
    assert served_tests._company_name(elsewhere) == "Bravo Food Pantry"


def test_requests_wait_while_the_books_are_being_replaced(served):
    keeper = _signed_in("lee", A_PW)
    with auth_service.restoring_company():
        r = keeper.get("/api/customers")
        assert r.status_code == 503
        assert "being restored" in r.json()["detail"]
    # nothing was restored, so the sign-in goes on
    assert keeper.get("/api/customers").status_code == 200


def test_the_restore_mark_is_not_in_the_settings(served):
    key = auth_service.RESTORE_MARK_SETTING
    admin = _signed_in("pat", A_PW)
    assert _restore(admin, _backup(admin)).status_code == 200
    admin = _signed_in("pat", A_PW)
    assert key not in admin.get("/api/settings").json()
    assert admin.put("/api/settings", json={key: "chosen"}).status_code == 200
    assert admin.get("/api/customers").status_code == 200
