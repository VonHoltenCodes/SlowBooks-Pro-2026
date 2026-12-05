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


_HOLD_A_RESTORE = """
import sys
from app.services import auth
with auth.restoring_company(sys.argv[1]):
    print("held", flush=True)
    sys.stdin.readline()
"""


def test_requests_wait_while_another_process_restores_the_books(served):
    # The Docker image runs several worker processes: a restore in one is
    # seen by the others through the restore record next to the books.
    import os
    import subprocess
    import sys
    from pathlib import Path

    keeper = _signed_in("lee", A_PW)
    root = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "DATABASE_URL": "sqlite:///" + _alpha(served).as_posix(),
        "SLOWBOOKS_DATA_DIR": str(served),
    }
    other = subprocess.Popen(
        [sys.executable, "-c", _HOLD_A_RESTORE, auth_service.new_restore_mark()],
        cwd=root,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert other.stdout.readline().strip() == "held"
        r = keeper.get("/api/customers")
        assert r.status_code == 503
        assert "being restored" in r.json()["detail"]
    finally:
        other.communicate("\n")
    assert other.returncode == 0
    assert keeper.get("/api/customers").status_code == 200


def test_the_sign_in_routes_keep_a_sign_in_while_the_books_are_replaced(served):
    keeper = _signed_in("lee", A_PW)
    with auth_service.restoring_company():
        status = keeper.get("/api/auth/status")
        assert status.status_code == 503
        assert "being restored" in status.json()["detail"]
        new_pw = secrets.token_urlsafe(16)
        changed = keeper.post(
            "/api/auth/password",
            json={"current_password": A_PW, "new_password": new_pw},
        )
        assert changed.status_code == 503
    # nothing was restored, so the sign-in goes on
    assert keeper.get("/api/customers").status_code == 200
    assert keeper.get("/api/auth/status").json()["authenticated"] is True


def test_a_restore_that_stopped_part_way_signs_everyone_out(served):
    keeper = _signed_in("lee", A_PW)
    keeper_cookie = dict(keeper.cookies)
    mark = auth_service.new_restore_mark()
    path = auth_service.restore_record_path()
    path.write_text(f'{{"until": 0, "mark": "{mark}"}}', encoding="utf-8")

    r = _replay(keeper_cookie).get("/api/customers")
    assert r.status_code == 401
    assert "restored from a backup" in r.json()["detail"]
    assert not path.exists()
    with closing(sqlite3.connect(_alpha(served))) as conn:
        stored = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (auth_service.RESTORE_MARK_SETTING,),
        ).fetchone()
    assert stored == (mark,)
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200


def test_a_restore_that_cannot_keep_its_record_changes_nothing(served, monkeypatch):
    admin = _signed_in("pat", A_PW)
    keeper = _signed_in("lee", A_PW)
    backup = _backup(admin)

    def cannot_write(*_args):
        raise OSError("read-only folder")

    monkeypatch.setattr(auth_service, "_write_restore_record", cannot_write)
    r = _restore(admin, backup)
    assert r.status_code == 500
    assert "Nothing was changed" in r.json()["detail"]
    assert keeper.get("/api/customers").status_code == 200
    assert admin.get("/api/settings").status_code == 200


def test_ending_the_sign_ins_after_books_put_back_by_hand(served):
    # A dump loaded with psql, or a file copied back, while the app was
    # stopped: the script ends the sign-ins made before.
    import importlib.util
    from pathlib import Path

    keeper = _signed_in("lee", A_PW)
    script = Path(__file__).resolve().parents[1] / "scripts" / "end_sign_ins.py"
    spec = importlib.util.spec_from_file_location("end_sign_ins", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main() == 0
    r = keeper.get("/api/customers")
    assert r.status_code == 401
    assert "restored from a backup" in r.json()["detail"]
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200


def test_sign_in_setup_and_company_switch_wait_while_the_books_are_replaced(served):
    elsewhere = _signed_in("lee", B_PW, company="bravo.db")
    with auth_service.restoring_company():
        refused = TestClient(app).post(
            "/api/auth/login", json={"username": "lee", "password": A_PW}
        )
        assert refused.status_code == 503
        assert refused.json()["detail"] == auth_service.RESTORING_MESSAGE
        setup = TestClient(app).post(
            "/api/auth/setup",
            json={"password": secrets.token_urlsafe(16), "company_name": "Alpha"},
        )
        assert setup.status_code == 503
        assert setup.json()["detail"] == auth_service.RESTORING_MESSAGE
        # bravo's administrator asks to work in alpha, which is being restored
        switch = elsewhere.post("/api/auth/company", json={"file": "alpha.db"})
        assert switch.status_code == 503
        assert switch.json()["detail"] == auth_service.RESTORING_MESSAGE
    # nothing was restored: bravo's sign-in goes on, and alpha signs in
    assert served_tests._company_name(elsewhere) == "Bravo Food Pantry"
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200


def test_a_company_restored_since_the_sign_in_asks_for_its_password(served):
    # pat's password opens alpha and bravo, so a sign-in to alpha moves to
    # bravo with a click. A restore of bravo since then ends that: the
    # switch asks for bravo's password.
    pat = _signed_in("pat", A_PW)
    bravo_admin = _signed_in("lee", B_PW, company="bravo.db")
    r = _restore(bravo_admin, _backup(bravo_admin))
    assert r.status_code == 200, r.text
    switch = pat.post("/api/auth/company", json={"file": "bravo.db"})
    assert switch.status_code == 200, switch.text
    assert switch.json()["authenticated"] is False
    assert switch.json()["username"] == "pat"
    # a new sign-in to alpha learns bravo's new mark, and the click works
    pat = _signed_in("pat", A_PW)
    switch = pat.post("/api/auth/company", json={"file": "bravo.db"})
    assert switch.json()["authenticated"] is True
    assert served_tests._company_name(pat) == "Bravo Food Pantry"


def _write_record(path, until, mark, pid):
    import json

    path.write_text(
        json.dumps({"until": until, "mark": mark, "pid": pid}), encoding="utf-8"
    )


def test_the_desktop_app_finishes_a_restore_an_earlier_start_left(served, monkeypatch):
    import os
    import time

    keeper = _signed_in("lee", A_PW)
    path = auth_service.restore_record_path()
    mark = auth_service.new_restore_mark()
    later = time.time() + auth_service.RESTORE_RECORD_SECONDS

    # On a server with several worker processes, a record another process
    # wrote may be a restore still running there: the request waits.
    _write_record(path, later, mark, os.getpid() + 1)
    assert keeper.get("/api/customers").status_code == 503

    # The desktop app runs one server process: a record this process did
    # not write was left by an earlier start, and is finished at once.
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    r = keeper.get("/api/customers")
    assert r.status_code == 401
    assert "restored from a backup" in r.json()["detail"]
    assert not path.exists()

    # one this process wrote is a restore under way here
    _write_record(path, later, auth_service.new_restore_mark(), os.getpid())
    try:
        assert (
            TestClient(app)
            .post("/api/auth/login", json={"username": "lee", "password": A_PW})
            .status_code
            == 503
        )
    finally:
        path.unlink()
    monkeypatch.delenv("SLOWBOOKS_DESKTOP")
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200


def test_the_restore_record_goes_before_the_restore_is_counted_done(
    served, monkeypatch
):
    from pathlib import Path

    path = auth_service.restore_record_path()
    counted_at_removal = []
    real_unlink = Path.unlink

    def watch(self, *args, **kwargs):
        if self == path:
            counted_at_removal.append(bool(auth_service._restores))
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", watch)
    with auth_service.restoring_company():
        assert path.exists()
    assert counted_at_removal == [True]
    assert not path.exists()
    assert not auth_service._restores


def test_a_record_that_cannot_be_removed_does_not_break_the_requests(
    served, monkeypatch
):
    from pathlib import Path

    keeper = _signed_in("lee", A_PW)
    path = auth_service.restore_record_path()
    _write_record(path, 0, auth_service.new_restore_mark(), None)
    real_unlink = Path.unlink

    def refuse(self, *args, **kwargs):
        if self == path:
            raise PermissionError("in use")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)
    r = keeper.get("/api/customers")
    assert r.status_code == 401
    assert "restored from a backup" in r.json()["detail"]
    monkeypatch.setattr(Path, "unlink", real_unlink)
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200
    assert not path.exists()


def test_every_worker_finishes_an_unreadable_record_with_one_mark(served):
    import os

    keeper = _signed_in("lee", A_PW)
    path = auth_service.restore_record_path()
    path.write_text("not a record", encoding="utf-8")
    os.utime(path, (0, 0))
    first = auth_service._read_restore_record(path)
    second = auth_service._read_restore_record(path)
    assert first["mark"] and first["mark"] == second["mark"]
    assert first["until"] < 3600 * 2

    r = keeper.get("/api/customers")
    assert r.status_code == 401
    assert not path.exists()
    assert _signed_in("lee", A_PW).get("/api/customers").status_code == 200


def test_books_that_cannot_be_put_back_keep_this_companys_id(served, monkeypatch):
    from app.routes import backups as backups_route

    admin = _signed_in("pat", A_PW)
    keeper = _signed_in("lee", A_PW)
    backup = _backup(admin)
    before = auth_service._company_id()
    with closing(sqlite3.connect(backup_service.BACKUP_DIR / backup)) as conn:
        conn.execute(
            "UPDATE settings SET value = ? WHERE key = 'company_session_id'",
            (secrets.token_hex(16),),
        )
        conn.commit()
    monkeypatch.setattr(
        backup_service,
        "bring_restored_books_up_to_date",
        lambda: {"success": False, "error": "Could not be brought up to date."},
    )
    real_restore = backups_route.restore_backup
    calls = []

    def put_back_fails(db, filename, *args):
        calls.append(filename)
        if len(calls) == 1:
            return real_restore(db, filename, *args)
        return {"success": False, "error": "Could not put it back."}

    monkeypatch.setattr(backups_route, "restore_backup", put_back_fails)
    assert _restore(admin, backup).status_code == 500
    assert len(calls) == 2
    with closing(sqlite3.connect(_alpha(served))) as conn:
        stored = conn.execute(
            "SELECT value FROM settings WHERE key = 'company_session_id'"
        ).fetchone()
    assert stored == (before,)
    # what the books hold is not known: every sign-in has ended
    assert keeper.get("/api/customers").status_code == 401


def test_a_restore_that_starts_during_the_check_makes_the_request_wait(
    served, monkeypatch
):
    import os
    import time

    keeper = _signed_in("lee", A_PW)
    path = auth_service.restore_record_path()
    real_check = auth_service._check_against_the_books

    def restore_begins_meanwhile(session):
        checked = real_check(session)
        _write_record(
            path,
            time.time() + auth_service.RESTORE_RECORD_SECONDS,
            auth_service.new_restore_mark(),
            os.getpid(),
        )
        return checked

    monkeypatch.setattr(
        auth_service, "_check_against_the_books", restore_begins_meanwhile
    )
    try:
        r = keeper.get("/api/customers")
        assert r.status_code == 503
        assert r.json()["detail"] == auth_service.RESTORING_MESSAGE
    finally:
        path.unlink(missing_ok=True)
    monkeypatch.setattr(auth_service, "_check_against_the_books", real_check)
    assert keeper.get("/api/customers").status_code == 200


def _current(status):
    return [c["file"] for c in status["companies"] if c["current"]]


def _sign_in_screen(client):
    """The sign-in screen's own status request (auth.js checkStatus)."""
    return client.get(
        "/api/auth/status", headers={auth_service.SIGN_IN_SCREEN_HEADER: "1"}
    ).json()


def test_a_sign_in_ended_by_a_restore_keeps_its_company_and_says_why_once(served):
    """W-255: the server was started for alpha. bravo's administrator
    restores bravo; bravo's other people land on bravo's sign-in screen,
    not alpha's, and that screen says once why they were signed out."""
    bravo_admin = _signed_in("lee", B_PW, company="bravo.db")
    reader = _signed_in("sam", B_PW, company="bravo.db")
    assert reader.get("/api/customers").status_code == 200
    assert _restore(bravo_admin, _backup(bravo_admin)).status_code == 200

    ended = reader.get("/api/customers")
    assert ended.status_code == 401
    assert ended.json()["detail"] == auth_service.RESTORED_MESSAGE
    first = _sign_in_screen(reader)
    assert first["authenticated"] is False
    assert first["company_name"] == "Bravo Food Pantry"
    assert _current(first) == ["bravo.db"]
    assert first["signed_out"] == auth_service.RESTORED_MESSAGE
    again = _sign_in_screen(reader)
    assert "signed_out" not in again  # once
    assert again["company_name"] == "Bravo Food Pantry"
    # and the sign-in there opens bravo
    r = reader.post("/api/auth/login", json={"username": "sam", "password": B_PW})
    assert r.status_code == 200, r.text
    assert served_tests._company_name(reader) == "Bravo Food Pantry"
    assert "signed_out" not in _sign_in_screen(reader)


def test_a_status_check_that_finds_the_restore_says_why_once(served):
    """The sign-in screen can be the first to see the restore (a reload)."""
    bravo_admin = _signed_in("lee", B_PW, company="bravo.db")
    reader = _signed_in("sam", B_PW, company="bravo.db")
    assert _restore(bravo_admin, _backup(bravo_admin)).status_code == 200
    first = _sign_in_screen(reader)
    assert first["authenticated"] is False
    assert _current(first) == ["bravo.db"]
    assert first["signed_out"] == auth_service.RESTORED_MESSAGE
    assert "signed_out" not in _sign_in_screen(reader)


def test_another_pages_status_check_does_not_use_up_the_sentence(served):
    """W-255: Settings and the company switcher ask /api/auth/status too.
    Whether that check is the first to see the restore, or comes after the
    gate's 401, the sentence is left for the sign-in screen's own request."""
    bravo_admin = _signed_in("lee", B_PW, company="bravo.db")
    first_seen = _signed_in("sam", B_PW, company="bravo.db")
    after_401 = _signed_in("sam", B_PW, company="bravo.db")
    assert _restore(bravo_admin, _backup(bravo_admin)).status_code == 200

    assert after_401.get("/api/customers").status_code == 401
    for reader in (first_seen, after_401):
        plain = reader.get("/api/auth/status").json()
        assert plain["authenticated"] is False
        assert _current(plain) == ["bravo.db"]
        assert "signed_out" not in plain
        assert "signed_out" not in reader.get("/api/auth/status").json()
        screen = _sign_in_screen(reader)
        assert screen["signed_out"] == auth_service.RESTORED_MESSAGE
        assert "signed_out" not in _sign_in_screen(reader)  # once


def test_a_deactivated_sign_in_keeps_its_company_with_no_restore_sentence(served):
    """The older way in (KNOWN-ISSUES 89): a sign-in ended because its user
    was deactivated lands on its own company's sign-in screen too."""
    reader = _signed_in("sam", B_PW, company="bravo.db")
    assert reader.get("/api/customers").status_code == 200
    with closing(sqlite3.connect(served / "companies" / "bravo.db")) as conn:
        conn.execute("UPDATE users SET is_active = 0 WHERE username = 'sam'")
        conn.commit()
    ended = reader.get("/api/customers")
    assert ended.status_code == 401
    assert ended.json()["detail"] == auth_service.SESSION_ENDED_MESSAGE
    status = _sign_in_screen(reader)
    assert status["company_name"] == "Bravo Food Pantry"
    assert _current(status) == ["bravo.db"]
    assert "signed_out" not in status


def test_the_sign_in_screen_shows_the_restore_sentence():
    """auth.js puts the status's sentence where the sign-in screen's
    messages go."""
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "app/static/js/auth.js").read_text(
        encoding="utf-8"
    )
    assert "status.signed_out" in js
    assert "box.textContent = status.signed_out" in js
    # its own status request says it is the sign-in screen's
    assert f'"{auth_service.SIGN_IN_SCREEN_HEADER}": "1"' in js
