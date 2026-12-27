"""The invoices still open at a QuickBooks Online migration come across as
invoices (2.23.2, the release gate's NEW-120).

The Export data zip carries the history: every invoice and payment posts as
a journal entry on the export's own receivable account, "Accounts Receivable
(A/R)". The A/R aging reads documents, so after the import it was empty and
the open balance sat on that account with nothing behind it. QuickBooks
Online's A/R Aging Detail report (Reports → A/R Aging Detail → Export to
Excel), uploaded beside the zip, lists what was open: each invoice with its
number, dates and open balance, and each payment not (fully) applied. They
are carried over as invoices and unapplied payments, so the aging and every
customer's balance are right; no income is touched, the sales being in the
history already. When the report carries all the Journal leaves on the
export's receivable account, that account is 1100 itself and no empty one
is left beside it (#704); otherwise the documents' postings move the open
balance from it to 1100. An invoice the Journal holds at a larger total is
carried at that total, with the part paid as a payment applied to it
(#711).

The fixture is the Sutehk sample's report in the layout of the real
download the importer was built against (that company's report, every row
matched to its Journal block, stays private).
"""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.accounts import Account, AccountType
from app.models.contacts import Customer
from app.models.invoices import Invoice, InvoiceStatus
from app.models.items import Item
from app.models.payments import Payment
from app.models.transactions import Transaction, TransactionLine
from app.services import qbo_export_import as qbo

# every figure stored is its definition at the end of each test (#1843)
pytestmark = pytest.mark.usefixtures("figures_agree")

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "qbo_export"
AGING = "Sutehk_Realty_Group_A_R_Aging_Detail_Report.csv"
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


def _files(aging_text=None, replace=None, journal_extra=""):
    """The bundle as CSVs, with the aging report (as given, or the
    fixture's); `replace` rewrites names in every file (a renamed
    account); `journal_extra` adds entries to the Journal."""
    out = []
    for name in BUNDLE:
        text = (FIXTURES / name).read_text()
        if name == "Journal.csv" and journal_extra:
            text = text.rstrip("\n") + "\n" + journal_extra
        for old, new in (replace or {}).items():
            text = text.replace(old, new)
        out.append(("files", (name, io.BytesIO(text.encode()), "text/csv")))
    if aging_text is not False:
        text = aging_text if aging_text is not None else (FIXTURES / AGING).read_text()
        for old, new in (replace or {}).items():
            text = text.replace(old, new)
        out.append(("files", (AGING, io.BytesIO(text.encode()), "text/csv")))
    return out


def _balance(client, name=None, number=None):
    for account in client.get("/api/accounts").json():
        if (name and account["name"] == name) or (
            number and account.get("account_number") == number
        ):
            return Decimal(str(account["balance"]))
    raise AssertionError(f"no account {name or number}")


def _imported(client):
    data = client.post("/api/migration/qbo_export/import", files=_files()).json()
    assert data["ok"] is True, data["errors"]
    return data


# ── the report ─────────────────────────────────────────────────────────────


def test_the_report_is_told_apart_by_name():
    assert qbo.classify_filename(AGING.replace(".csv", ".xlsx")) == "ar_aging"
    assert qbo.classify_filename("Any Co_A_R_Aging_Detail_Report.xlsx") == "ar_aging"


def test_the_reports_rows_read_as_invoices_and_payments():
    items, errors, notes = qbo.parse_ar_aging((FIXTURES / AGING).read_text())
    assert errors == [] and notes == []
    assert [(i["kind"], i["num"], i["customer"], i["open"]) for i in items] == [
        ("payment", "4417", "Sam Ortiz - CUST", Decimal("-150")),
        ("invoice", "1004", "Sam Ortiz - CUST", Decimal("275")),
        ("invoice", "1003", "Dana Reyes - CUST", Decimal("500")),
        ("payment", "", "Dana Reyes - CUST", Decimal("-100")),
    ]
    partly_paid = items[2]
    assert partly_paid["amount"] == Decimal("800")
    assert partly_paid["date"].isoformat() == "2026-08-20"
    assert partly_paid["due_date"].isoformat() == "2026-09-19"
    assert items[0]["amount"] == Decimal("-600")  # 450 of it applied


# ── the dry run ────────────────────────────────────────────────────────────


def test_the_dry_run_counts_them_and_checks_them_against_the_journal(
    client, db_session, seed_accounts
):
    data = client.post("/api/migration/qbo_export/dry-run", files=_files()).json()
    assert data["ok"] is True, data["errors"]
    assert data["open_invoices"] == 2 and data["unapplied_payments"] == 2
    # the report carries all the Journal leaves on the receivable: it is
    # 1100 here, and no second receivable account is made (#704)
    assert any(
        "come to 525.00, what the Journal leaves on Accounts Receivable (A/R): "
        "Accounts Receivable (A/R) is 1100 Accounts Receivable here" in w
        and "no second receivable account is made" in w
        for w in data["warnings"]
    ), data["warnings"]
    # 1003 is in the Journal at 800.00: carried at that total (#711)
    assert any(
        "1 of the open invoices is carried at its total from the Journal" in w
        for w in data["warnings"]
    ), data["warnings"]
    assert db_session.query(Invoice).count() == 0
    assert db_session.query(Payment).count() == 0


# ── the import ─────────────────────────────────────────────────────────────


def test_the_open_invoices_and_unapplied_payments_come_across(
    client, db_session, seed_accounts
):
    data = _imported(client)
    assert data["imported_open_invoices"] == 2
    assert data["imported_unapplied_payments"] == 2
    invoices = {i.invoice_number: i for i in db_session.query(Invoice).all()}
    assert set(invoices) == {"1003", "1004"}
    partly = invoices["1003"]
    assert partly.customer.name == "Dana Reyes - CUST"
    assert partly.date.isoformat() == "2026-08-20"
    assert partly.due_date.isoformat() == "2026-09-19"
    # the Journal holds it at 800.00: carried at that total, with the 300.00
    # paid on it (the Journal's payment of 09/25) applied (#711)
    assert partly.status == InvoiceStatus.PARTIAL
    assert partly.total == Decimal("800.00")
    assert partly.amount_paid == Decimal("300.00")
    assert partly.balance_due == Decimal("500.00")
    assert partly.tax_amount == 0
    (line,) = partly.lines
    assert line.item.name == qbo.CARRY_ITEM
    assert line.description == "QuickBooks Online invoice 1003 of 08/20/2026"
    (paid,) = [a.payment for a in partly.payment_allocations]
    assert paid.amount == Decimal("300.00") and paid.date.isoformat() == "2026-09-25"
    assert invoices["1004"].status == InvoiceStatus.SENT
    assert invoices["1004"].total == Decimal("275.00")
    assert invoices["1004"].balance_due == Decimal("275.00")
    assert invoices["1004"].due_date.isoformat() == "2026-09-02"
    payments = {
        (p.customer.name, p.date.isoformat()): p for p in db_session.query(Payment)
    }
    sam = payments[("Sam Ortiz - CUST", "2026-06-30")]
    assert sam.amount == Decimal("150.00") and sam.reference == "4417"
    assert "a payment of 600.00, 150.00 of it not applied" in sam.notes
    dana = payments[("Dana Reyes - CUST", "2026-10-01")]
    assert dana.amount == Decimal("100.00") and dana.allocations == []
    # the export's receivable is 1100 here (#704): no second account beside
    # it, 1100 holds what was open, with the documents behind it, and they
    # posted nothing of their own (the history put it there)
    assert (
        db_session.query(Account)
        .filter(Account.name == "Accounts Receivable (A/R)")
        .count()
        == 0
    )
    assert (
        db_session.query(Account)
        .filter(Account.account_type == AccountType.ASSET)
        .filter(Account.name.like("Accounts Receivable%"))
        .count()
        == 1
    )
    assert _balance(client, number="1100") == Decimal("525.00")
    assert (
        db_session.query(Transaction)
        .filter(Transaction.source_type.in_(("invoice", "payment")))
        .count()
        == 0
    )
    aging = client.get("/api/reports/ar-aging", params={"as_of_date": "2026-10-15"})
    totals = aging.json()["totals"]
    assert Decimal(str(totals["total"])) == Decimal("525.00")
    assert Decimal(str(totals["unapplied_credits"])) == Decimal("250.00")
    # no income touched: the sales are in the history already
    carried = (
        db_session.query(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(Transaction.source_type.in_(("invoice", "payment")))
        .filter(Account.account_type == AccountType.INCOME)
        .count()
    )
    assert carried == 0
    item = db_session.query(Item).filter(Item.name == qbo.CARRY_ITEM).one()
    assert item.income_account_id == seed_accounts["1100"].id
    # on the carried invoices, in no item picker (#711)
    assert item.is_active is False
    picker = client.get("/api/items", params={"active_only": "true"}).json()
    assert qbo.CARRY_ITEM not in [i["name"] for i in picker]


def test_a_second_upload_carries_nothing_twice(client, db_session, seed_accounts):
    _imported(client)
    again = client.post("/api/migration/qbo_export/import", files=_files()).json()
    assert again["ok"], again["errors"]
    assert again["imported_open_invoices"] == 0
    assert again["imported_unapplied_payments"] == 0
    assert any(
        "All 4 rows of the A/R Aging Detail report are in the books already" in w
        for w in again["warnings"]
    ), again["warnings"]
    assert db_session.query(Invoice).count() == 2
    # two unapplied payments, and the paid part of 1003
    assert db_session.query(Payment).count() == 3
    assert _balance(client, number="1100") == Decimal("525.00")
    dry = client.post("/api/migration/qbo_export/dry-run", files=_files()).json()
    assert dry["open_invoices"] == 0 and dry["unapplied_payments"] == 0


def test_a_carried_payment_applies_to_a_carried_invoice(
    client, db_session, seed_accounts
):
    _imported(client)
    invoice = db_session.query(Invoice).filter(Invoice.invoice_number == "1003").one()
    credit = (
        db_session.query(Payment)
        .join(Customer, Customer.id == Payment.customer_id)
        .filter(Customer.name == "Dana Reyes - CUST")
        .filter(Payment.date == date(2026, 10, 1))
        .one()
    )
    resp = client.post(
        f"/api/payments/{credit.id}/apply",
        json={"allocations": [{"invoice_id": invoice.id, "amount": "100.00"}]},
    )
    assert resp.status_code == 200, resp.text
    db_session.refresh(invoice)
    assert invoice.balance_due == Decimal("400.00")
    # the credit was in 1100 already: applying it posts nothing
    assert _balance(client, number="1100") == Decimal("525.00")


def _short_report():
    """The report without Dana's 10/01 payment: it carries 625.00 where the
    Journal leaves 525.00, so the export's receivable stays an account of
    its own and the carried documents post their move to 1100."""
    text = (FIXTURES / AGING).read_text()
    return (
        "\n".join(ln for ln in text.splitlines() if ",10/01/2026,Payment," not in ln)
        + "\n"
    )


def test_voiding_a_carried_invoice_moves_its_balance_back(
    client, db_session, seed_accounts
):
    data = client.post(
        "/api/migration/qbo_export/import", files=_files(_short_report())
    ).json()
    assert data["ok"] is True, data["errors"]
    assert _balance(client, number="1100") == Decimal("625.00")
    assert _balance(client, name="Accounts Receivable (A/R)") == Decimal("-100.00")
    invoice = db_session.query(Invoice).filter(Invoice.invoice_number == "1004").one()
    resp = client.post(f"/api/invoices/{invoice.id}/void")
    assert resp.status_code == 200, resp.text
    assert _balance(client, number="1100") == Decimal("350.00")
    assert _balance(client, name="Accounts Receivable (A/R)") == Decimal("175.00")


def test_voiding_a_carried_invoice_on_1100_moves_it_to_the_export_receivable(
    client, db_session, seed_accounts
):
    # the receivable is 1100 here (#704) and the carried invoice has no
    # posting of its own: its void moves its balance off 1100 to the
    # export's receivable account, made then, so the aging still equals 1100
    _imported(client)
    assert (
        db_session.query(Account).filter_by(name="Accounts Receivable (A/R)").count()
        == 0
    )
    invoice = db_session.query(Invoice).filter(Invoice.invoice_number == "1004").one()
    assert invoice.transaction_id is None
    resp = client.post(f"/api/invoices/{invoice.id}/void")
    assert resp.status_code == 200, resp.text
    assert "moved from 1100 Accounts Receivable" in resp.json()["notice"]
    assert _balance(client, number="1100") == Decimal("250.00")
    assert _balance(client, name="Accounts Receivable (A/R)") == Decimal("275.00")
    aging = client.get("/api/reports/ar-aging", params={"as_of_date": "2099-12-31"})
    assert Decimal(str(aging.json()["totals"]["total"])) == Decimal("250.00")


def test_a_carried_invoices_lines_are_not_edited(client, db_session, seed_accounts):
    # no posting of its own (#704): an edit of the lines would post both
    # sides on 1100 and move the aging without the control, so it is
    # refused with what to do instead; the notes still edit
    _imported(client)
    invoice = db_session.query(Invoice).filter(Invoice.invoice_number == "1004").one()
    before = _balance(client, number="1100")
    resp = client.put(
        f"/api/invoices/{invoice.id}",
        json={"lines": [{"description": "changed", "quantity": 1, "rate": "100.00"}]},
    )
    assert resp.status_code == 409, resp.text
    assert "carried over from QuickBooks Online" in resp.json()["detail"]
    assert "credit memo" in resp.json()["detail"]
    resp = client.put(f"/api/invoices/{invoice.id}", json={"notes": "called 11/4"})
    assert resp.status_code == 200, resp.text
    # the form sends the stored lines back with every save: no change, no posting
    same = [
        {
            "item_id": ln.item_id,
            "description": ln.description,
            "quantity": str(ln.quantity),
            "rate": str(ln.rate),
        }
        for ln in invoice.lines
    ]
    resp = client.put(
        f"/api/invoices/{invoice.id}", json={"notes": "second call", "lines": same}
    )
    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    assert db_session.get(Invoice, invoice.id).transaction_id is None
    assert _balance(client, number="1100") == before
    aging = client.get("/api/reports/ar-aging", params={"as_of_date": "2099-12-31"})
    assert Decimal(str(aging.json()["totals"]["total"])) == before
    # W-118: a change to a line's description alone is a change too, refused
    # with the same sentence rather than answered 200 and dropped
    stored = [ln.description for ln in invoice.lines]
    worded = [dict(line) for line in same]
    worded[0]["description"] = worded[0]["description"] + " (spring)"
    resp = client.put(f"/api/invoices/{invoice.id}", json={"lines": worded})
    assert resp.status_code == 409, resp.text
    assert "carried over from QuickBooks Online" in resp.json()["detail"]
    db_session.expire_all()
    invoice = db_session.get(Invoice, invoice.id)
    assert [ln.description for ln in invoice.lines] == stored
    # a line with no description and one sent blank are the same: no change
    invoice.lines[0].description = None
    db_session.commit()
    blank = [dict(line) for line in same]
    blank[0]["description"] = ""
    resp = client.put(f"/api/invoices/{invoice.id}", json={"lines": blank})
    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    assert db_session.get(Invoice, invoice.id).transaction_id is None


def test_new_invoices_continue_past_the_carried_numbers(
    client, db_session, seed_accounts
):
    from app.services.numbering import next_invoice_number

    _imported(client)
    assert next_invoice_number(db_session) == "1005"


# ── what is left where it is, and why ──────────────────────────────────────


def test_a_report_that_disagrees_with_the_journal_says_by_how_much(
    client, db_session, seed_accounts
):
    text = (FIXTURES / AGING).read_text()
    short = "\n".join(
        ln for ln in text.splitlines() if ",10/01/2026,Payment," not in ln
    )
    data = client.post(
        "/api/migration/qbo_export/dry-run", files=_files(short + "\n")
    ).json()
    assert data["ok"] is True, data["errors"]
    assert data["unapplied_payments"] == 1
    assert any(
        "open balances come to 625.00, and the Journal leaves 525.00" in w
        and "the difference, -100.00, stays on Accounts Receivable (A/R)" in w
        for w in data["warnings"]
    ), data["warnings"]


def test_a_row_of_another_kind_stays_with_a_note(client, db_session, seed_accounts):
    text = (
        (FIXTURES / AGING)
        .read_text()
        .replace(
            ",10/01/2026,Payment,,Dana Reyes - CUST,10/01/2026,-100,-100\n",
            ",10/01/2026,Payment,,Dana Reyes - CUST,10/01/2026,-100,-100\n"
            ",10/05/2026,Credit Memo,CM-7,Dana Reyes - CUST,10/05/2026,-50,-50\n",
        )
    )
    items, errors, notes = qbo.parse_ar_aging(text)
    assert errors == [] and len(items) == 4
    assert any("Credit Memo CM-7" in n and "not carried over" in n for n in notes)
    data = client.post("/api/migration/qbo_export/import", files=_files(text)).json()
    assert data["ok"] is True, data["errors"]
    assert data["imported_open_invoices"] == 2
    assert any("Credit Memo CM-7" in w for w in data["warnings"])


def _imported_counts_of_the_fixture():
    return 2  # as test_the_open_invoices_and_unapplied_payments_come_across


def test_a_deposit_row_comes_across_as_an_unapplied_payment(
    client, db_session, seed_accounts
):
    """#1461: a customer's deposit with no invoice is on the report as a
    Deposit row. It was left out, so the carried total differed from the
    receivable; it is carried the way a Payment row is."""
    row = ",10/01/2026,Payment,,Dana Reyes - CUST,10/01/2026,-100,-100\n"
    original = (FIXTURES / AGING).read_text()
    assert original.count(row) == 1
    text = original.replace(row, row.replace(",Payment,", ",Deposit,"))
    as_payment, _, _ = qbo.parse_ar_aging(original)
    items, errors, notes = qbo.parse_ar_aging(text)
    assert errors == []
    assert [i["kind"] for i in items] == [i["kind"] for i in as_payment]
    assert [i["open"] for i in items] == [i["open"] for i in as_payment]
    assert not any("Deposit" in n and "not carried over" in n for n in notes)
    data = client.post("/api/migration/qbo_export/import", files=_files(text)).json()
    assert data["ok"] is True, data["errors"]
    assert data["imported_unapplied_payments"] == _imported_counts_of_the_fixture()
    assert not any("not carried over" in w and "Deposit" in w for w in data["warnings"])


def test_a_deposit_row_with_an_amount_owed_stays_with_a_note():
    """Only money received is carried: a Deposit row whose open amount is
    owed (positive) is no payment, and stays on the export's receivable."""
    row = ",10/01/2026,Payment,,Dana Reyes - CUST,10/01/2026,-100,-100\n"
    text = (
        (FIXTURES / AGING)
        .read_text()
        .replace(
            row, row + ",10/06/2026,Deposit,D-9,Dana Reyes - CUST,10/06/2026,40,40\n"
        )
    )
    items, errors, notes = qbo.parse_ar_aging(text)
    assert errors == []
    assert any("Deposit D-9" in n and "not carried over" in n for n in notes)


def test_an_ap_aging_report_is_not_read_as_invoices(client, db_session, seed_accounts):
    text = (
        (FIXTURES / AGING)
        .read_text()
        .replace("A/R Aging Detail Report", "A/P Aging Detail Report")
    )
    data = client.post("/api/migration/qbo_export/import", files=_files(text)).json()
    # Since #713 an A/P Aging Detail report is read as one, whatever its file
    # is called: placed by its title on the payables side, never as invoices.
    # This one names customers, not vendors, so it is refused for that.
    assert data["ok"] is False
    assert "imported_open_invoices" not in data
    assert data["imported_open_bills"] == 0
    assert any(
        e.startswith("The A/P Aging Detail report lacks its Transaction type or Vendor")
        for e in data["errors"]
    ), data["errors"]
    assert db_session.query(Invoice).count() == 0


def test_a_name_off_the_customer_list_is_matched_or_created(
    client, db_session, seed_accounts
):
    text = (
        (FIXTURES / AGING)
        .read_text()
        # the list's Full Name for Dana, and a name the list does not have
        .replace(
            ",08/20/2026,Invoice,1003,Dana Reyes - CUST,",
            ",08/20/2026,Invoice,1003,Dana Reyes,",
        )
        .replace(
            ",09/02/2026,Invoice,1004,Sam Ortiz - CUST,",
            ",09/02/2026,Invoice,1004,Riley Park,",
        )
    )
    data = client.post("/api/migration/qbo_export/import", files=_files(text)).json()
    assert data["ok"] is True, data["errors"]
    assert any(
        "Riley Park is on the A/R Aging Detail report but not on the Customer list" in w
        for w in data["warnings"]
    ), data["warnings"]
    invoices = {i.invoice_number: i for i in db_session.query(Invoice).all()}
    assert invoices["1003"].customer.name == "Dana Reyes - CUST"
    assert invoices["1004"].customer.name == "Riley Park"


def test_a_renamed_receivable_account_is_found_by_its_section(
    client, db_session, seed_accounts
):
    rename = {"Accounts Receivable (A/R)": "Trade Receivables"}
    data = client.post(
        "/api/migration/qbo_export/import", files=_files(replace=rename)
    ).json()
    assert data["ok"] is True, data["errors"]
    assert data["imported_open_invoices"] == 2
    # found, and landed on 1100 (#704)
    assert db_session.query(Account).filter_by(name="Trade Receivables").count() == 0
    assert _balance(client, number="1100") == Decimal("525.00")


def test_a_renamed_receivable_the_report_does_not_empty_stays_its_own(
    client, db_session, seed_accounts
):
    rename = {"Accounts Receivable (A/R)": "Trade Receivables"}
    data = client.post(
        "/api/migration/qbo_export/import",
        files=_files(_short_report(), replace=rename),
    ).json()
    assert data["ok"] is True, data["errors"]
    assert _balance(client, name="Trade Receivables") == Decimal("-100.00")
    assert _balance(client, number="1100") == Decimal("625.00")


def test_a_receivable_named_like_1100_lands_on_it(client, db_session, seed_accounts):
    # the report carries all the Journal leaves: the history on 1100 is the
    # open balance, and the documents post nothing more (#704)
    control = db_session.query(Account).filter(Account.account_number == "1100").one()
    rename = {"Accounts Receivable (A/R)": control.name}
    data = client.post(
        "/api/migration/qbo_export/import", files=_files(replace=rename)
    ).json()
    assert data["ok"] is True, data["errors"]
    assert data["imported_open_invoices"] == 2
    assert _balance(client, number="1100") == Decimal("525.00")


def test_a_receivable_named_like_1100_is_refused_before_anything_is_written(
    client, db_session, seed_accounts
):
    # a report that does not carry it all would count the invoices twice
    control = db_session.query(Account).filter(Account.account_number == "1100").one()
    rename = {"Accounts Receivable (A/R)": control.name}
    data = client.post(
        "/api/migration/qbo_export/import",
        files=_files(_short_report(), replace=rename),
    ).json()
    assert data["ok"] is False
    assert any(
        "open balances come to 625.00, and the Journal leaves 525.00" in e
        and "-100.00 would sit in 1100 with no document behind it" in e
        and "Rename 1100 in the Chart of Accounts here" in e
        for e in data["errors"]
    ), data["errors"]
    assert not any("count twice" in e for e in data["errors"])
    assert data["imported_journals"] == 0
    assert (
        db_session.query(Transaction)
        .filter(Transaction.source_type == qbo.SOURCE_TYPE)
        .count()
        == 0
    )


# Two credit memos and a journal entry credit the receivable in the Journal
# and sit on the report as negative rows, which are not carried over.
CREDITS_JOURNAL = """\
,10/05/2026,Credit Memo,CM-1,Dana Reyes - CUST,Fee refund,Accounts Receivable (A/R),,=40.00
,,,,,Fee refund,Commission Income,=40.00,
,,,,,,,=40.00,=40.00
,,,,,,,,
,10/06/2026,Credit Memo,CM-2,Sam Ortiz - CUST,Fee refund,Accounts Receivable (A/R),,=35.00
,,,,,Fee refund,Commission Income,=35.00,
,,,,,,,=35.00,=35.00
,,,,,,,,
,10/07/2026,Journal Entry,JE-9,Sam Ortiz - CUST,Small balance,Accounts Receivable (A/R),,=25.00
,,,,,Small balance,Commission Income,=25.00,
,,,,,,,=25.00,=25.00
,,,,,,,,
"""


def _credits_report():
    anchor = ",10/01/2026,Payment,,Dana Reyes - CUST,10/01/2026,-100,-100\n"
    text = (FIXTURES / AGING).read_text()
    assert anchor in text
    return text.replace(
        anchor,
        anchor + ",10/05/2026,Credit Memo,CM-1,Dana Reyes - CUST,10/05/2026,-40,-40\n"
        ",10/06/2026,Credit Memo,CM-2,Sam Ortiz - CUST,10/06/2026,-35,-35\n"
        ",10/07/2026,Journal Entry,JE-9,Sam Ortiz - CUST,10/07/2026,-25,-25\n",
    )


def test_rows_not_carried_are_named_when_named_like_1100_is_refused(
    client, db_session, seed_accounts
):
    control = db_session.query(Account).filter(Account.account_number == "1100").one()
    rename = {"Accounts Receivable (A/R)": control.name}
    data = client.post(
        "/api/migration/qbo_export/dry-run",
        files=_files(_credits_report(), rename, CREDITS_JOURNAL),
    ).json()
    assert data["ok"] is False
    refusal = [e for e in data["errors"] if "not carried over" in e]
    assert len(refusal) == 1, data["errors"]
    said = refusal[0]
    assert "has 3 rows that are not carried over" in said
    assert "Credit Memo CM-1 for Dana Reyes - CUST (-40.00)" in said
    assert "Credit Memo CM-2 for Sam Ortiz - CUST (-35.00)" in said
    assert "Journal Entry JE-9 for Sam Ortiz - CUST (-25.00)" in said
    assert "together -100.00" in said
    assert "-100.00 would sit in 1100 with no document behind it" in said
    assert "Rename 1100 in the Chart of Accounts here" in said
    assert "rename the account in QuickBooks Online" in said
    assert "import without the A/R Aging Detail report" in said
    assert not any("count twice" in e for e in data["errors"])
    # the per-row notes no longer send anyone to enter the credit again
    assert not any("Enter it after" in w for w in data["warnings"])
    assert any(
        "Credit Memo CM-1" in w
        and "the customer's aging here will read higher by 40.00" in w
        for w in data["warnings"]
    ), data["warnings"]


def test_the_difference_note_names_the_rows_not_carried(
    client, db_session, seed_accounts
):
    data = client.post(
        "/api/migration/qbo_export/dry-run",
        files=_files(_credits_report(), journal_extra=CREDITS_JOURNAL),
    ).json()
    assert data["ok"] is True, data["errors"]
    assert any(
        "the difference, -100.00, stays on Accounts Receivable (A/R). The rows not "
        "carried over come to -100.00: Credit Memo CM-1 for Dana Reyes - CUST "
        "(-40.00), Credit Memo CM-2" in w
        and "Journal Entry JE-9 for Sam Ortiz - CUST (-25.00)." in w
        and "another day" not in w
        for w in data["warnings"]
    ), data["warnings"]


def test_more_than_five_rows_not_carried_are_counted():
    rows = [
        {"type": "Credit Memo", "num": f"CM-{n}", "customer": "Dana", "open": -n}
        for n in range(1, 8)
    ]
    said = qbo._rows_not_carried(rows)
    assert said.count("Credit Memo") == 5 and said.endswith(", and 2 more")


# ── as QuickBooks Online hands it over ─────────────────────────────────────


def _real_layout_workbook(csv_text: str) -> bytes:
    """The report as the real download types it: figures as numbers with
    the money format, totals as formulas, dates as text, the title rows and
    the run time merged across the report."""
    import csv

    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    rows = list(csv.reader(io.StringIO(csv_text)))
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row, start=1):
            if value == "":
                continue
            cell = sheet.cell(row=r, column=c)
            try:
                cell.value = (
                    float(value) if c >= 7 and not value.startswith("=") else value
                )
                if c >= 7 and not value.startswith("="):
                    cell.number_format = "#,##0.00"
            except ValueError:
                cell.value = value
    for r in (1, 2, 3, len(rows)):
        sheet.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_the_report_as_downloaded_reads_the_same(client, db_session, seed_accounts):
    from app.routes.migration import _sheet_as_csv

    workbook = _real_layout_workbook((FIXTURES / AGING).read_text())
    assert _sheet_as_csv(workbook) == (FIXTURES / AGING).read_text()
    files = _files(aging_text=False) + [
        (
            "files",
            (
                AGING.replace(".csv", ".xlsx"),
                io.BytesIO(workbook),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        )
    ]
    data = client.post("/api/migration/qbo_export/dry-run", files=files).json()
    assert data["ok"] is True, data["errors"]
    assert data["open_invoices"] == 2 and data["unapplied_payments"] == 2
