"""Transaction Detail by Account with one label column: sub-accounts nest by
QuickBooks' Total rows.

QuickBooks can export the report with every account heading in the one
column before Type, sub-accounts included: "Payroll Liabilities", then
"FUTA Payable" under it, with nothing in the row to say the second is inside
the first. The parser read nesting from the heading's column only, so each
heading replaced the one above it and every sub-account section came
through as its bare name. A bare name then posted to whatever account had
it at the top level (the starter chart's own "FUTA Payable", a top-level
"Meals") instead of the sub-account the lines belong to, in silence; or,
where several sub-accounts shared the name, the section was refused as an
account not in the chart.

The report closes every section with "Total <name>", sub-accounts before
their parent, so in a one-column file a heading opens a section inside the
ones still open and its Total row closes it. A file whose headings and
Total rows do not pair up (cut short, or edited) is read as before.

Invented books; no customer records.
"""

import io
from decimal import Decimal

from app.models.accounts import Account, AccountType
from app.models.transactions import Transaction, TransactionLine
from app.services.qb_ledger_import import SOURCE_TYPE

HEADER = ",Type,Date,Num,Name,Memo,Split,Debit,Credit,Balance"


def row(ttype, date, num, name, memo, split, debit, credit):
    return f",{ttype},{date},{num},{name},{memo},{split},{debit},{credit},"


def heading(text):
    return f"{text},,,,,,,,,"


def total(text, debit, credit):
    return f"{text},,,,,,,{debit},{credit},"


FLAT_REPORT = [
    HEADER,
    heading("Checking"),
    row("Check", "01/10/2026", "201", "State", "FUTA Q4", "FUTA Payable", "", "42.00"),
    row("Check", "01/15/2026", "202", "Diner", "Lunch", "Meals", "", "18.50"),
    row("Check", "01/20/2026", "203", "Bank A", "Jan", "Unit 1", "", "300.00"),
    row("Check", "01/25/2026", "204", "Staples", "Paper", "Office", "", "12.00"),
    total("Total Checking", "0.00", "372.50"),
    heading("Payroll Liabilities"),
    heading("FUTA Payable"),
    row("Check", "01/10/2026", "201", "State", "FUTA Q4", "Checking", "42.00", ""),
    total("Total FUTA Payable", "42.00", "0.00"),
    total("Total Payroll Liabilities", "42.00", "0.00"),
    heading("Loans"),
    heading("Bank A"),
    heading("Unit 1"),
    row("Check", "01/20/2026", "203", "Bank A", "Jan", "Checking", "300.00", ""),
    total("Total Unit 1", "300.00", "0.00"),
    total("Total Bank A", "300.00", "0.00"),
    total("Total Loans", "300.00", "0.00"),
    heading("Office"),
    heading("Office - Other"),
    row("Check", "01/25/2026", "204", "Staples", "Paper", "Checking", "12.00", ""),
    total("Total Office - Other", "12.00", "0.00"),
    total("Total Office", "12.00", "0.00"),
    heading("Travel & Ent"),
    heading("Meals"),
    row("Check", "01/15/2026", "202", "Diner", "Lunch", "Checking", "18.50", ""),
    total("Total Meals", "18.50", "0.00"),
    total("Total Travel & Ent", "18.50", "0.00"),
    total("TOTAL", "372.50", "372.50"),
]


def _csv(lines) -> bytes:
    return ("\r\n".join(lines) + "\r\n").encode("cp1252")


def _upload(client, data: bytes):
    return client.post(
        "/api/csv/import/qb-report",
        files={
            "file": ("Transaction Detail by Account.csv", io.BytesIO(data), "text/csv")
        },
    ).json()


def _add(db, name, kind, parent=None):
    acct = Account(
        name=name,
        account_type=kind,
        balance=Decimal("0"),
        parent_id=parent.id if parent else None,
    )
    db.add(acct)
    db.flush()
    return acct


def _chart(db):
    """The starter chart (seed_accounts: a top-level FUTA Payable and
    Payroll Liabilities) plus what the QuickBooks list import would make."""
    payroll = db.query(Account).filter(Account.name == "Payroll Liabilities").one()
    accts = {"futa_sub": _add(db, "FUTA Payable", AccountType.LIABILITY, payroll)}
    travel = _add(db, "Travel & Ent", AccountType.EXPENSE)
    accts["meals_sub"] = _add(db, "Meals", AccountType.EXPENSE, travel)
    accts["meals_top"] = _add(db, "Meals", AccountType.EXPENSE)
    loans = _add(db, "Loans", AccountType.LIABILITY)
    bank_a = _add(db, "Bank A", AccountType.LIABILITY, loans)
    bank_b = _add(db, "Bank B", AccountType.LIABILITY, loans)
    accts["unit_a"] = _add(db, "Unit 1", AccountType.LIABILITY, bank_a)
    _add(db, "Unit 1", AccountType.LIABILITY, bank_b)
    accts["office"] = _add(db, "Office", AccountType.EXPENSE)
    _add(db, "Supplies", AccountType.EXPENSE, accts["office"])
    accts["futa_top"] = (
        db.query(Account)
        .filter(Account.name == "FUTA Payable", Account.parent_id.is_(None))
        .one()
    )
    db.commit()
    return accts


def _net(db, acct):
    lines = (
        db.query(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type == SOURCE_TYPE,
            TransactionLine.account_id == acct.id,
        )
        .all()
    )
    return sum((ln.debit or 0) - (ln.credit or 0) for ln in lines)


def test_one_column_sub_accounts_post_under_their_parents(
    client, db_session, seed_accounts
):
    accts = _chart(db_session)
    data = _upload(client, _csv(FLAT_REPORT))
    assert data["detected"] == "ledger"
    assert data["errors"] == [], data["errors"]
    assert not data.get("problems"), data.get("problems")
    assert data["journals"] == 4

    # the sub-account, not the starter chart's top-level FUTA Payable
    assert _net(db_session, accts["futa_sub"]) == Decimal("42.00")
    assert _net(db_session, accts["futa_top"]) == Decimal("0")
    # Travel & Ent:Meals, not the top-level Meals
    assert _net(db_session, accts["meals_sub"]) == Decimal("18.50")
    assert _net(db_session, accts["meals_top"]) == Decimal("0")
    # two levels down, a leaf name another parent shares: not refused
    assert _net(db_session, accts["unit_a"]) == Decimal("300.00")
    # "Office - Other" is the parent's own postings
    assert _net(db_session, accts["office"]) == Decimal("12.00")


def test_unpaired_headings_are_read_as_before(db_session):
    """A one-column file whose headings and Total rows do not pair up (here
    the parent's Total row is missing) keeps today's reading: each heading
    replaces the one above it, so nothing is nested on a guess."""
    import csv

    from app.services.qb_ledger_import import parse_ledger

    lines = [ln for ln in FLAT_REPORT if ln != total("Total Loans", "300.00", "0.00")]
    rows = list(csv.reader(io.StringIO("\n".join(lines))))
    cols = {name: i for i, name in enumerate(rows[0]) if name}
    parsed, errors, _notes, _cut = parse_ledger(rows, 0, cols)
    assert errors == []
    paths = {ln["path"] for ln in parsed}
    assert "Unit 1" in paths and "Loans:Bank A:Unit 1" not in paths
    assert "FUTA Payable" in paths


def test_paired_headings_nest_in_the_parse(db_session):
    import csv

    from app.services.qb_ledger_import import parse_ledger

    rows = list(csv.reader(io.StringIO("\n".join(FLAT_REPORT))))
    cols = {name: i for i, name in enumerate(rows[0]) if name}
    parsed, errors, _notes, cut = parse_ledger(rows, 0, cols)
    assert errors == []
    assert cut == {}  # every section adds up to QuickBooks' total
    assert {ln["path"] for ln in parsed} == {
        "Checking",
        "Payroll Liabilities:FUTA Payable",
        "Loans:Bank A:Unit 1",
        "Office:Office - Other",
        "Travel & Ent:Meals",
    }
