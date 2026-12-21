"""A numbered receivable that lands on 1100, with an A/R Aging Detail report
that does not carry all the Journal leaves on it (#1448).

With account numbers on, QuickBooks Online writes the receivable "11000
Accounts Receivable"; the chart import puts it on the seeded 1100
Accounts Receivable, as it does any numbered account the books hold under
the same name (#767). A report row the import leaves out (then a Deposit) made
the report's total differ from the Journal's, and the dry run passed while
the import looked the account up by the export's spelling, found nothing
and failed with an HTTP 500 after the chart and the Journal were written.
The dry run now gives the refusal a receivable named as 1100 gets, and
the import writes nothing.

A Deposit row is carried over as an unapplied payment since #1461, so the
row left out here is a Journal Entry that credits the customer; the export
with a Deposit in its place now imports, payment and all.

The books here are invented, in the numbered layout of
tests/fixtures/qbo_export_numbered/.
"""

import io
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.invoices import Invoice
from app.models.payments import Payment
from app.models.transactions import Transaction
from app.services import qbo_export_import as qbo
from app.services.safe_errors import DataProblem

BALANCE_SHEET = """\
Maple Row Studio,
Balance Sheet,
All Dates,
,
,Total
ASSETS,
   Current Assets,
      Bank Accounts,
         1010 Studio Checking,={checking}
      Total Bank Accounts,={checking}
      Accounts Receivable,
         11000 Accounts Receivable,={ar}
      Total Accounts Receivable,={ar}
   Total Current Assets,={assets}
TOTAL ASSETS,={assets}
LIABILITIES AND EQUITY,
   Equity,
      3050 Opening Balance Equity,=1000.00
      Net Income,={income}
   Total Equity,={assets}
TOTAL LIABILITIES AND EQUITY,={assets}
,
,
"Monday, Nov 9, 2026 06:00:00 AM GMT-8 - Accrual Basis",
"""

PROFIT_AND_LOSS = """\
Maple Row Studio,
Profit and Loss,
All Dates,
,
,Total
Income,
   4100 Lesson Fees,={income}
Total Income,={income}
Gross Profit,={income}
Net Operating Income,={income}
Net Income,={income}
,
,
"Monday, Nov 9, 2026 06:00:00 AM GMT-8 - Accrual Basis",
"""

JOURNAL_HEAD = """\
,Maple Row Studio,,,,,,,
,Journal,,,,,,,
,All Dates,,,,,,,
,,,,,,,,
,Date,Transaction Type,Num,Name,Memo/Description,Account,Debit,Credit
,01/05/2026,Journal Entry,1,,Opening deposit,1010 Studio Checking,=1000.00,
,,,,,Opening deposit,3050 Opening Balance Equity,,=1000.00
,,,,,,,=1000.00,=1000.00
,,,,,,,,
,02/01/2026,Invoice,101,Hill Street Arts,Spring lessons,11000 Accounts Receivable,=400.00,
,,,,,Spring lessons,4100 Lesson Fees,,=400.00
,,,,,,,=400.00,=400.00
,,,,,,,,
,02/10/2026,Invoice,102,Lakeview Music,Spring lessons,11000 Accounts Receivable,=250.00,
,,,,,Spring lessons,4100 Lesson Fees,,=250.00
,,,,,,,=250.00,=250.00
,,,,,,,,
,03/01/2026,Payment,,Hill Street Arts,Payment,1010 Studio Checking,=400.00,
,,,,,Payment,11000 Accounts Receivable,,=400.00
,,,,,,,=400.00,=400.00
,,,,,,,,
"""

# a customer's deposit posted to the receivable by journal entry, with no
# invoice behind it
DEPOSIT = """\
,03/05/2026,Journal Entry,7,Lakeview Music,Deposit on summer lessons,1010 Studio Checking,=100.00,
,,,,,Deposit on summer lessons,11000 Accounts Receivable,,=100.00
,,,,,,,=100.00,=100.00
,,,,,,,,
"""

TRIAL_BALANCE = """\
Maple Row Studio,,
Trial Balance,,
All Dates,,
,,
,Debit,Credit
1010 Studio Checking,={checking},
11000 Accounts Receivable,={ar},
3050 Opening Balance Equity,,=1000.00
4100 Lesson Fees,,=650.00
TOTAL,={assets},={assets}
,,
,,
"Monday, Nov 9, 2026 06:00:00 AM GMT-8 - Accrual Basis",,
"""

AGING_HEAD = """\
Maple Row Studio,,,,,,,
A/R Aging Detail Report,,,,,,,
All Dates,,,,,,,
,,,,,,,
,Date,Transaction type,Num,Customer full name,Due date,Amount,Open balance
1 - 30 days past due,,,,,,,
,02/10/2026,Invoice,102,Lakeview Music,03/12/2026,250,250
"""

AGING_DEPOSIT = ",03/05/2026,Journal Entry,7,Lakeview Music,03/05/2026,-100,-100\n"

# the same money entered as a Deposit, which is carried over (#1461)
DEPOSIT_AS_DEPOSIT = DEPOSIT.replace("Journal Entry,7,", "Deposit,,")
AGING_DEPOSIT_AS_DEPOSIT = AGING_DEPOSIT.replace("Journal Entry,7,", "Deposit,,")

AGING_TAIL = """\
Total for 1 - 30 days past due,,,,,,,
,,,,,,,
" Thursday, October 15, 2026 09:00 AM GMT-07:00",,,,,,,
"""

AGING = "Maple_Row_Studio_A_R_Aging_Detail_Report.csv"


def _files(deposit=True, as_deposit=False):
    """The export with the customer's deposit (the report's total then
    differs from the Journal's by it) or without it (they agree). With
    ``as_deposit`` the same money is a Deposit, which is carried over."""
    checking = Decimal("1500.00") if deposit else Decimal("1400.00")
    ar = Decimal("150.00") if deposit else Decimal("250.00")
    assets = checking + ar
    income = Decimal("650.00")
    journal_row = DEPOSIT_AS_DEPOSIT if as_deposit else DEPOSIT
    aging_row = AGING_DEPOSIT_AS_DEPOSIT if as_deposit else AGING_DEPOSIT
    texts = {
        "Balance_sheet.csv": BALANCE_SHEET.format(
            checking=checking, ar=ar, assets=assets, income=income
        ),
        "Profit_and_loss.csv": PROFIT_AND_LOSS.format(income=income),
        "Journal.csv": JOURNAL_HEAD + (journal_row if deposit else ""),
        "Trial_balance.csv": TRIAL_BALANCE.format(
            checking=checking, ar=ar, assets=assets
        ),
        AGING: AGING_HEAD + (aging_row if deposit else "") + AGING_TAIL,
    }
    return [
        ("files", (name, io.BytesIO(text.encode()), "text/csv"))
        for name, text in texts.items()
    ]


def _control(db_session):
    return db_session.query(Account).filter(Account.account_number == "1100").one()


def _imported_journals(db_session):
    return (
        db_session.query(Transaction)
        .filter(Transaction.source_type == qbo.SOURCE_TYPE)
        .count()
    )


def test_the_dry_run_refuses_a_numbered_receivable_that_lands_on_1100(
    client, db_session, seed_accounts
):
    assert _control(db_session).name == "Accounts Receivable"
    resp = client.post("/api/migration/qbo_export/dry-run", files=_files())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is False
    refusal = [e for e in data["errors"] if "no document behind it" in e]
    assert len(refusal) == 1, data["errors"]
    said = refusal[0]
    assert "has 1 row that is not carried over" in said
    assert "Journal Entry 7 for Lakeview Music (-100.00)" in said
    assert (
        "The export's receivable account is '11000 Accounts Receivable', which "
        "is 1100 Accounts Receivable here" in said
    )
    assert "-100.00 would sit in 1100 with no document behind it" in said
    assert "Rename 1100 in the Chart of Accounts here" in said


def test_the_same_money_entered_as_a_deposit_is_carried_over_and_imports(
    client, db_session, seed_accounts
):
    """#1461: a Deposit on the report is the customer's unapplied payment,
    so nothing is left on 1100 without a document and the import goes in."""
    resp = client.post(
        "/api/migration/qbo_export/dry-run", files=_files(as_deposit=True)
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert not [e for e in data["errors"] if "no document behind it" in e]
    assert data["ok"] is True, data["errors"]
    resp = client.post(
        "/api/migration/qbo_export/import", files=_files(as_deposit=True)
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True, data["errors"]
    assert db_session.query(Invoice).count() == 1
    assert db_session.query(Payment).count() == 1
    payment = db_session.query(Payment).one()
    assert payment.amount == Decimal("100.00")


def test_the_import_is_refused_with_the_same_sentence_and_writes_nothing(
    client, db_session, seed_accounts
):
    resp = client.post("/api/migration/qbo_export/import", files=_files())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is False
    assert any("no document behind it" in e for e in data["errors"]), data["errors"]
    assert data["imported_journals"] == 0
    assert _imported_journals(db_session) == 0
    assert db_session.query(Invoice).count() == 0
    assert (
        db_session.query(Account).filter_by(name="11000 Accounts Receivable").count()
        == 0
    )


def test_a_report_that_carries_it_all_lands_on_1100(client, db_session, seed_accounts):
    # the report and the Journal agree: the history on 1100 is the open
    # balance and the carried invoice posts nothing more (#704)
    dry = client.post("/api/migration/qbo_export/dry-run", files=_files(False)).json()
    assert dry["ok"] is True, dry["errors"]
    data = client.post("/api/migration/qbo_export/import", files=_files(False)).json()
    assert data["ok"] is True, data["errors"]
    assert data["imported_open_invoices"] == 1
    accounts = {a["account_number"]: a for a in client.get("/api/accounts").json()}
    assert Decimal(str(accounts["1100"]["balance"])) == Decimal("250.00")
    invoice = db_session.query(Invoice).one()
    assert invoice.invoice_number == "102"


def test_the_carried_receivable_is_found_the_way_the_chart_import_placed_it(
    db_session, seed_accounts
):
    # the export's numbered spelling resolves to the books' same-named
    # account, as the chart import puts it there (#767)
    control = _control(db_session)
    found = qbo._landed_account(db_session, "11000 Accounts Receivable", True)
    assert found is not None and found.id == control.id
    # not for a company without numbers (#1220)
    assert qbo._landed_account(db_session, "11000 Accounts Receivable", False) is None


def test_a_receivable_the_books_lack_is_a_sentence_not_a_500(db_session, seed_accounts):
    plan = {
        "invoices": [{"customer": "Lakeview Music"}],
        "payments": [],
        "receivable": "99999 Nowhere Receivable",
        "numbered": True,
        "onto_control": False,
    }
    with pytest.raises(DataProblem) as caught:
        qbo._import_carried(db_session, plan)
    assert "99999 Nowhere Receivable" in caught.value.user_text
