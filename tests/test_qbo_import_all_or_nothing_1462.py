"""The QuickBooks Online export import is one unit (#1462).

It wrote the chart and the Journal, committed them, and then brought in the
customers, vendors, employees and the carried invoices and bills. A failure
in that second stage left the first committed: the person saw an error and
books that were half there. Nothing in the second stage needs the first
committed (it reads the accounts and entries the same session made), so the
import now commits once, at the end, and a failure anywhere writes nothing.

The second stage is made to fail here, with a sentence for the person (a
DataProblem, answered 422) and with a bug (answered 500); either way the
books are as they were, and the same files then import whole.

Invented books (tests/fixtures/qbo_export).
"""

import pytest

from app.models.accounts import Account
from app.models.contacts import Customer, Vendor
from app.models.transactions import Transaction
from app.services import qbo_export_import as qbo
from app.services.safe_errors import DataProblem
from tests.test_qbo_export_migration import _csv_files


def _books(db_session):
    db_session.expire_all()
    return {
        "accounts": db_session.query(Account).count(),
        "journals": db_session.query(Transaction)
        .filter(Transaction.source_type == qbo.SOURCE_TYPE)
        .count(),
        "customers": db_session.query(Customer).count(),
        "vendors": db_session.query(Vendor).count(),
    }


def _import(client):
    return client.post("/api/migration/qbo_export/import", files=_csv_files())


def test_a_second_stage_refusal_writes_nothing(
    client, db_session, seed_accounts, monkeypatch
):
    before = _books(db_session)
    real = qbo._import_employees

    def refuse(db, bundle):
        raise DataProblem("Employee list: a row could not be read.")

    monkeypatch.setattr(qbo, "_import_employees", refuse)
    resp = _import(client)
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == "Employee list: a row could not be read."
    assert _books(db_session) == before

    # importing again, the stage mended, brings everything in at once
    monkeypatch.setattr(qbo, "_import_employees", real)
    resp = _import(client)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"], body
    after = _books(db_session)
    assert after["journals"] == body["imported_journals"] > 0
    assert after["accounts"] > before["accounts"]
    assert after["customers"] > before["customers"]


def test_a_second_stage_bug_writes_nothing(
    client, db_session, seed_accounts, monkeypatch
):
    def broken(db, bundle):
        raise RuntimeError("a bug in the carry-over")

    monkeypatch.setattr(qbo, "_import_contacts", broken)
    before = _books(db_session)
    # the test client hands the server's exception on (a person sees a 500)
    with pytest.raises(RuntimeError):
        _import(client)
    assert _books(db_session) == before


def test_the_import_commits_once(client, db_session, seed_accounts, monkeypatch):
    """No commit between the stages: the chart and the Journal are written
    in the same transaction as the lists and the carried documents."""
    from sqlalchemy.orm import Session

    commits = []
    real = Session.commit
    in_stage_two = []

    def counted(self):
        commits.append(bool(in_stage_two))
        return real(self)

    real_contacts = qbo._import_contacts

    def contacts(db, bundle):
        in_stage_two.append(True)
        return real_contacts(db, bundle)

    monkeypatch.setattr(Session, "commit", counted)
    monkeypatch.setattr(qbo, "_import_contacts", contacts)
    resp = _import(client)
    assert resp.status_code == 200, resp.text
    # nothing was committed before the second stage began
    assert in_stage_two and commits and commits[0] is True, commits
