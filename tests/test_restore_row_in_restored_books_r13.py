"""A restore leaves a RESTORE row in the restored books (round 13, N1).

The route writes its RESTORE row before the copy, into the books as they
were, so it lives on only in the safety backup: right after a restore the
Audit Log's RESTORE filter showed nothing. Once a restore has finished, the
restored books now carry one RESTORE row of their own: who ran it, when,
and the backup's name. The row before the copy is unchanged. A restore
never fails because this row could not be written, and a restore that
failed (the books put back) writes none.

These run on the Server Edition harness (tests/test_served_companies.py),
which serves real SQLite company files, so the restore copies a real file
over the books.
"""

import secrets
import sqlite3

from app.services import backup_service, company_file
from tests import test_restore_keeps_backup_records_287 as r287
from tests import test_served_companies as served_tests

served = served_tests.served


def _restore_rows(client):
    r = client.get("/api/audit", params={"action": "RESTORE"})
    assert r.status_code == 200, r.text
    return [row for row in r.json() if row["action"] == "RESTORE"]


def test_the_restored_books_say_a_restore_happened(served):
    admin = r287._admin()
    older, _newer = r287._two_backups(admin)
    assert _restore_rows(admin) == []

    restored = r287._restore(admin, older)
    admin = r287._admin()
    rows = _restore_rows(admin)
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["new_values"]["filename"] == older
    assert row["new_values"]["safety_backup"] == restored["safety_backup"]
    assert row["username"] == "pat"
    assert row["timestamp"]

    assert row["source"] == backup_service.RESTORE_AUDIT_SOURCE


def test_the_row_before_the_copy_is_unchanged(served, monkeypatch):
    """The route's own row, written before anything is copied, is as it
    was: the backup's name, by the administrator, source "admin". Seen here
    where the safety backup cannot be made, so nothing is restored and the
    books keep it."""
    admin = r287._admin()
    older, _newer = r287._two_backups(admin)
    monkeypatch.setattr(
        "app.routes.backups.create_backup",
        lambda *a, **k: {"success": False, "error": ""},
    )
    r = admin.post("/api/backups/restore", json={"filename": older})
    assert r.status_code == 500
    rows = _restore_rows(admin)
    assert [(x["new_values"], x["source"], x["username"]) for x in rows] == [
        ({"filename": older}, "admin", "pat")
    ]


def test_a_second_restore_adds_its_own_row(served):
    admin = r287._admin()
    older, _newer = r287._two_backups(admin)
    first = r287._restore(admin, older)
    admin = r287._admin()
    # the safety backup holds the first restore's earlier row only
    r287._restore(admin, first["safety_backup"])
    admin = r287._admin()
    names = [row["new_values"]["filename"] for row in _restore_rows(admin)]
    assert first["safety_backup"] in names
    # one row for this restore
    assert names.count(first["safety_backup"]) == 1, names


def test_an_encrypted_company_gets_the_row(served, monkeypatch, request):
    key = secrets.token_bytes(company_file.KEY_BYTES)
    live = r287._encrypt_and_serve(served, monkeypatch, request, key)
    admin = r287._admin()
    older, _newer = r287._two_backups(admin)
    r287._restore(admin, older)
    assert company_file.is_encrypted_file(live)
    admin = r287._admin()
    rows = _restore_rows(admin)
    assert [row["new_values"]["filename"] for row in rows] == [older]


def test_a_row_that_cannot_be_written_never_fails_the_restore(served, monkeypatch):
    admin = r287._admin()
    older, _newer = r287._two_backups(admin)

    from app.services import audit

    write = audit.log_event

    def refuse_the_restores_own(db, *a, **k):
        # only the row written once the restore has finished
        if k.get("source") == backup_service.RESTORE_AUDIT_SOURCE:
            raise sqlite3.OperationalError("the log could not be written")
        return write(db, *a, **k)

    monkeypatch.setattr(audit, "log_event", refuse_the_restores_own)
    r = admin.post("/api/backups/restore", json={"filename": older})
    assert r.status_code == 200, r.text
    assert r.json()["safety_backup"]
    admin = r287._admin()
    assert _restore_rows(admin) == []


def test_a_failed_restore_writes_no_row(served, monkeypatch):
    admin = r287._admin()
    older, _newer = r287._two_backups(admin)
    monkeypatch.setattr(
        backup_service,
        "bring_restored_books_up_to_date",
        lambda: {"success": False, "error": "Could not be brought up to date."},
    )
    r = admin.post("/api/backups/restore", json={"filename": older})
    assert r.status_code == 500
    # the books were put back from the safety copy: they hold the row written
    # before the copy (as they always did), and no row saying it finished
    rows = _restore_rows(admin)
    assert all("safety_backup" not in (row["new_values"] or {}) for row in rows)
