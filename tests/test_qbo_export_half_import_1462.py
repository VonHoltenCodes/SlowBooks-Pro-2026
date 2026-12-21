"""A failure after the QuickBooks Online export import wrote the chart and
the Journal leaves no half import (#1462).

The export writes the chart and the Journal, then the contacts, the carried
invoices and the carried bills. A problem in that second stage used to be
answered with a 422 while the chart and the Journal stayed committed. The
whole import is one unit now: a failure leaves the books as they were.
"""

import io
from pathlib import Path

from app.models.accounts import Account
from app.models.contacts import Customer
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
