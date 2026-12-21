"""A failure after the QuickBooks Online export import wrote the chart and
the Journal leaves no half import (#1462).

The export writes the chart and the Journal, then the contacts, the carried
invoices and the carried bills. A problem in that second stage used to be
answered with a 422 while the chart and the Journal stayed committed. The
whole import is one unit now: a failure leaves the books as they were,
whether the failure is a sentence for the person (422) or a bug (500), and
importing again once it is put right brings everything in.
"""

import io
from pathlib import Path

import pytest

from app.models.accounts import Account
from app.models.contacts import Customer, Vendor
from app.models.transactions import Transaction
from app.services import qbo_export_import as qbo
from app.services.safe_errors import DataProblem

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "qbo_export"
BUNDLE = [
    "Balance_sheet.csv",
    "Profit_and_loss.csv",
    "Journal.csv",
    "General_ledger.csv",
    "Trial_balance.csv",
    "Customers.csv",
    "Vendors.csv",
    "Employees.csv",
]


def _csv_files():
    return [
        ("files", (name, io.BytesIO((FIXTURES / name).read_bytes()), "text/csv"))
        for name in BUNDLE
    ]


def test_a_failed_second_stage_leaves_no_half_import(
    client, db_session, seed_accounts, monkeypatch
):
    before_accounts = db_session.query(Account).count()
    assert (
        db_session.query(Transaction)
        .filter(Transaction.source_type == qbo.SOURCE_TYPE)
        .count()
        == 0
    )

    def refuse(db, plan):
        raise DataProblem("The carried documents could not be written")

    monkeypatch.setattr(qbo, "_import_carried", refuse)
    resp = client.post("/api/migration/qbo_export/import", files=_csv_files())
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == "The carried documents could not be written"

    assert db_session.query(Account).count() == before_accounts
    assert (
        db_session.query(Transaction)
        .filter(Transaction.source_type == qbo.SOURCE_TYPE)
        .count()
        == 0
    )
    assert db_session.query(Customer).count() == 0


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


def test_importing_again_after_a_refused_second_stage_brings_everything_in(
    client, db_session, seed_accounts, monkeypatch
):
    before = _books(db_session)
    real = qbo._import_employees

    def refuse(db, bundle):
        raise DataProblem("Employee list: a row could not be read.")

    monkeypatch.setattr(qbo, "_import_employees", refuse)
    resp = _import(client)
    assert resp.status_code == 422, resp.text
    assert _books(db_session) == before

    # the stage mended, the same files import whole, at once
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
