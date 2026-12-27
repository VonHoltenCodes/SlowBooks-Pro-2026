"""A restore keeps the backups' records (2.32.1 gate, NEW-287).

A backup's record is written after its copy is taken, so no backup holds
its own record, nor those of the backups made after it. Restoring one used
to lose them: every one of this company's own backups was then listed by
the clock time in its name, as if it had come from another computer, and
the restore confirmation no longer named its time. A restore now puts back
the records the restored books lack, for backups still in the folder. A
file that never had a record (one brought in from elsewhere) still has none.

These run on the Server Edition harness, which serves real SQLite company
files, so the restore copies a real file over the books.
"""

import secrets
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import app
from app.services import backup_service, company_file
from tests import test_served_companies as served_tests

served = served_tests.served


def _admin():
    c = TestClient(app)
    r = served_tests._sign_in(c, "pat", served_tests.A_PW)
    assert r.status_code == 200, r.text
    return c


def _backup(client):
    r = client.post("/api/backups")
    assert r.status_code == 200, r.text
    return r.json()["filename"]


def _two_backups(client):
    older = _backup(client)
    newer = _backup(client)
    assert older != newer
    return older, newer


def _listed(client):
    r = client.get("/api/backups")
    assert r.status_code == 200, r.text
    return {b["filename"]: b for b in r.json()}


def _restore(client, filename):
    r = client.post("/api/backups/restore", json={"filename": filename})
    assert r.status_code == 200, r.text
    return r.json()


def _times(listed, *names):
    return {n: (listed[n]["created_at"], listed[n]["name_clock_time"]) for n in names}


def _foreign_copy(of):
    """A copy of a backup brought in by hand under a name of its own: this
    company's name, a stamp, and no record in the books."""
    name = "alpha_20261201_101500.db"
    shutil.copy2(backup_service.BACKUP_DIR / of, backup_service.BACKUP_DIR / name)
    return name


def test_restoring_the_older_of_two_backups_keeps_both_times(served):
    admin = _admin()
    older, newer = _two_backups(admin)
    before = _times(_listed(admin), older, newer)
    assert all(created for created, _clock in before.values())

    restored = _restore(admin, older)
    admin = _admin()
    listed = _listed(admin)
    assert _times(listed, older, newer) == before
    # the safety backup taken just before the restore keeps its time too
    safety = listed[restored["safety_backup"]]
    assert safety["created_at"] and safety["name_clock_time"] is None
    assert safety["backup_type"] == "pre-restore"
    # and nothing is listed twice
    rows = admin.get("/api/backups").json()
    assert len(rows) == len({b["filename"] for b in rows})


def test_the_records_are_not_written_twice_on_a_second_restore(served):
    admin = _admin()
    older, newer = _two_backups(admin)
    before = _times(_listed(admin), older, newer)
    first = _restore(admin, older)
    admin = _admin()
    _restore(admin, first["safety_backup"])
    admin = _admin()
    listed = _listed(admin)
    assert _times(listed, older, newer) == before
    rows = admin.get("/api/backups").json()
    assert len(rows) == len({b["filename"] for b in rows})


def test_a_file_with_no_record_still_has_none_after_a_restore(served):
    admin = _admin()
    older, newer = _two_backups(admin)
    foreign = _foreign_copy(older)
    unrecorded = (None, "2026-12-01T10:15:00")
    assert _times(_listed(admin), foreign)[foreign] == unrecorded

    _restore(admin, older)
    admin = _admin()
    listed = _listed(admin)
    assert _times(listed, foreign)[foreign] == unrecorded
    assert listed[older]["created_at"] and listed[newer]["created_at"]


def test_restoring_the_file_with_no_record_keeps_the_others_times(served):
    admin = _admin()
    older, newer = _two_backups(admin)
    foreign = _foreign_copy(older)
    before = _times(_listed(admin), older, newer)
    _restore(admin, foreign)
    admin = _admin()
    listed = _listed(admin)
    assert _times(listed, older, newer) == before
    assert listed[foreign]["created_at"] is None


def _stamp_this_version(path):
    """The harness builds its company file without a migration history; a
    file brought in to restore from must name the version it is at."""
    head = backup_service._migration_script()[1].get_current_head()
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS alembic_version "
            "(version_num VARCHAR(32) PRIMARY KEY)"
        )
        conn.execute("INSERT INTO alembic_version VALUES (?)", (head,))
        conn.commit()


def test_restore_from_a_file_keeps_this_companys_backup_times(served):
    import app.database as db_module

    db_module.engine.dispose()
    _stamp_this_version(served / "companies" / "alpha.db")
    admin = _admin()
    older, newer = _two_backups(admin)
    before = _times(_listed(admin), older, newer)
    body = (backup_service.BACKUP_DIR / older).read_bytes()
    r = admin.post(
        "/api/backups/restore/upload",
        params={"filename": "alpha_20261130_080000 (1).db"},
        content=body,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 200, r.text
    arrived = r.json()["filename"]

    _restore(admin, arrived)
    admin = _admin()
    listed = _listed(admin)
    assert _times(listed, older, newer) == before
    # the file brought in keeps the round 2 wording: no record, no moment
    assert listed[arrived]["created_at"] is None
    assert listed[arrived]["name_clock_time"] == "2026-11-30T08:00:00"


def _encrypt_and_serve(served, monkeypatch, request, key, old_key=None):
    """alpha.db encrypted under key (re-keyed from old_key, if given), served
    by a new engine that keys its connections, the way the app's own does."""
    from sqlalchemy.orm import sessionmaker

    import app.database as db_module
    from app.services.audit import register_audit_hooks

    monkeypatch.setenv(company_file.KEY_ENV, key.hex())
    db_module.engine.dispose()
    live = served / "companies" / "alpha.db"
    if old_key is None:
        company_file.convert(live, key, encrypt=True)
    else:
        company_file.rekey(live, old_key, key)
    assert company_file.is_encrypted_file(live)
    engine = company_file.create_sqlite_engine(
        "sqlite:///" + live.as_posix(), company_file.resolve_key
    )
    db_module.enable_sqlite_tuning(engine)
    factory = sessionmaker(
        class_=db_module.CompanySession,
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    register_audit_hooks(factory)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    request.addfinalizer(engine.dispose)
    return live


def test_an_encrypted_company_keeps_its_backup_times(served, monkeypatch, request):
    key = secrets.token_bytes(company_file.KEY_BYTES)
    live = _encrypt_and_serve(served, monkeypatch, request, key)
    admin = _admin()
    older, newer = _two_backups(admin)
    assert company_file.is_encrypted_file(backup_service.BACKUP_DIR / older)
    before = _times(_listed(admin), older, newer)
    _restore(admin, older)
    admin = _admin()
    assert _times(_listed(admin), older, newer) == before
    assert company_file.is_encrypted_file(live)


def test_a_backup_opened_with_its_recovery_key_keeps_the_times(
    served, monkeypatch, request
):
    """Backups made under the key a recovery key gives, restored after the
    company has moved to another key: the recovery key opens them."""
    from app.services import company_keyring

    recovery = company_keyring.new_recovery_key()
    made_under = company_keyring.key_from_recovery(recovery)
    _encrypt_and_serve(served, monkeypatch, request, made_under)
    admin = _admin()
    older, newer = _two_backups(admin)
    before = _times(_listed(admin), older, newer)

    now_under = secrets.token_bytes(company_file.KEY_BYTES)
    live = _encrypt_and_serve(
        served, monkeypatch, request, now_under, old_key=made_under
    )
    admin = _admin()
    r = admin.post("/api/backups/restore", json={"filename": older})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "other_key"
    r = admin.post(
        "/api/backups/restore", json={"filename": older, "recovery_key": recovery}
    )
    assert r.status_code == 200, r.text
    company_file.verify_key(live, now_under)
    admin = _admin()
    assert _times(_listed(admin), older, newer) == before


def test_a_failed_restore_put_back_keeps_the_safety_backups_record(served, monkeypatch):
    admin = _admin()
    older, newer = _two_backups(admin)
    before = _times(_listed(admin), older, newer)
    monkeypatch.setattr(
        backup_service,
        "bring_restored_books_up_to_date",
        lambda: {"success": False, "error": "Could not be brought up to date."},
    )
    r = admin.post("/api/backups/restore", json={"filename": older})
    assert r.status_code == 500
    listed = _listed(admin)
    assert _times(listed, older, newer) == before
    safety = [b for b in listed.values() if b["backup_type"] == "pre-restore"]
    assert len(safety) == 1 and safety[0]["created_at"]


def test_records_that_cannot_be_put_back_leave_the_restore_standing(
    served, monkeypatch
):
    admin = _admin()
    older, newer = _two_backups(admin)
    # a record that cannot be written: the restore still stands, and the
    # backups it lacks are listed by the clock time in their names
    monkeypatch.setattr(
        backup_service,
        "backup_records",
        lambda: [{"filename": newer, "created_at": "not a moment"}],
    )
    restored = _restore(admin, older)
    assert restored["success"] is True
    admin = _admin()
    listed = _listed(admin)
    for name in (older, newer):
        stamp = backup_service.parse_backup_name(name)["stamp"]
        assert listed[name]["created_at"] is None
        assert (
            listed[name]["name_clock_time"]
            == datetime.strptime(stamp, "%Y%m%d_%H%M%S").isoformat()
        )


def test_the_records_are_read_while_the_restore_holds_requests(served, monkeypatch):
    """Read once this company's requests wait: a backup asked for after that
    is made after the restore, so none falls between the read and the copy."""
    from app.services import auth as auth_service

    admin = _admin()
    older, _newer = _two_backups(admin)
    read = backup_service.backup_records
    held = []

    def reading():
        held.append(auth_service.restore_under_way())
        return read()

    monkeypatch.setattr(backup_service, "backup_records", reading)
    _restore(admin, older)
    assert held == [True]


def _audit_rows(path, after_id):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(
            "SELECT action, source, username, new_values FROM audit_log "
            "WHERE table_name = 'backups' AND id > ? ORDER BY id",
            (after_id,),
        ).fetchall()


def test_a_record_put_back_is_logged_as_the_restores(served):
    """The audit log reads as a restore putting the records back, by the
    administrator who ran it, never as backups made at the restore."""
    import json

    import app.database as db_module

    admin = _admin()
    older, newer = _two_backups(admin)
    created = {name: row["created_at"] for name, row in _listed(admin).items()}
    live = served / "companies" / "alpha.db"
    db_module.engine.dispose()
    with closing(sqlite3.connect(backup_service.BACKUP_DIR / older)) as conn:
        (last,) = conn.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()

    restored = _restore(admin, older)
    db_module.engine.dispose()
    # the records put back; the restore's own RESTORE row (round 13) is
    # tests/test_restore_row_in_restored_books_r13.py's
    rows = [row for row in _audit_rows(live, last) if row[0] != "RESTORE"]
    put_back = {
        json.loads(values)["filename"]: (action, source, username)
        for action, source, username, values in rows
    }
    for name in (older, newer, restored["safety_backup"]):
        assert put_back[name] == ("INSERT", "restore", "pat")
    for _action, _source, _username, values in rows:
        values = json.loads(values)
        if values["filename"] in created:
            assert values["created_at"].startswith(created[values["filename"]][:19])
