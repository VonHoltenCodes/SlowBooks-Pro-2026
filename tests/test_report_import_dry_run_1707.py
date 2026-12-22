"""Import from Report CSV shows what it found before it writes (#1707): the
same endpoint with dry_run runs the import itself and rolls it back.

On a company file on disk, as the installed app keeps it: the suite's own
session cannot show a savepoint that commits on SQLite (W-148). Every table
is compared before and after, so a row of any kind left behind (a customer,
a class, an audit entry) fails."""

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.qb_ledger_files import URL, build, grand, heading, row, total
from tests.test_csv_invoice_import_dry_run_file_148 import file_app  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
CATEGORIZED = (
    "Bank Account,Transaction Date,Memo,Payee,Account,Amount\n"
    "Checking,01/05/2026,Paper,Harbor Paper Supply,Office Supplies,-20.00\n"
    "Checking,01/05/2026,Paper,Harbor Paper Supply,Repairs & Maintenance,-5.00\n"
)


def _ledger():
    return build(
        [
            heading("Checking"),
            row(
                "Check",
                "01/05/2026",
                "101",
                "Acme Paper",
                "",
                "Office Supplies",
                "",
                "40.00",
            ),
            total("Checking", "0.00", "40.00"),
            heading("Office Supplies"),
            row("Check", "01/05/2026", "101", "Acme Paper", "", "Checking", "40.00"),
            total("Office Supplies", "40.00", "0.00"),
            grand("40.00", "40.00"),
        ]
    )


REPORTS = {
    "sales receipts": (
        lambda: (FIXTURES / "qb_transaction_detail_sales_receipts.csv").read_bytes(),
        "receipts.csv",
        "sales_receipts",
    ),
    "invoices": (
        lambda: (
            FIXTURES / "qb_transaction_detail_invoices_open_balance.csv"
        ).read_bytes(),
        "invoices.csv",
        "invoices",
    ),
    "deposits": (
        lambda: (FIXTURES / "qb_deposit_detail.csv").read_bytes(),
        "deposits.csv",
        "deposits",
    ),
    "checks": (
        lambda: (FIXTURES / "qb_check_detail.csv").read_bytes(),
        "checks.csv",
        "checks",
    ),
    "ledger": (_ledger, "ledger.csv", "journals"),
    "time": (
        lambda: (FIXTURES / "qb_desktop" / "Time_by_Name_by_Job.xlsx").read_bytes(),
        "time.xlsx",
        "time_entries",
    ),
    "categorized": (lambda: CATEGORIZED.encode(), "sheet.csv", "posted"),
}


def _send(client, content, name, dry_run=None, **data):
    params = {} if dry_run is None else {"dry_run": dry_run}
    r = client.post(URL, params=params, files={"file": (name, content)}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def _every_row(engine):
    """Each table's rows, read on a connection of its own."""
    with engine.connect() as conn:
        tables = [
            name
            for (name,) in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            )
        ]
        return {
            t: sorted(map(repr, conn.execute(text(f'SELECT * FROM "{t}"'))))
            for t in tables
        }


def _files_beside(engine):
    folder = Path(engine.url.database).parent
    return sorted(p.name for p in folder.rglob("*"))


def _with_accounts(client):
    """The accounts the sample reports name that a new company lacks."""
    have = {a["name"] for a in client.get("/api/accounts").json()}
    for name, kind in (
        ("Office Supplies", "expense"),
        ("Repairs & Maintenance", "expense"),
        ("Payroll Expenses", "expense"),
        ("Payroll Liabilities", "liability"),
    ):
        if name not in have:
            r = client.post("/api/accounts", json={"name": name, "account_type": kind})
            assert r.status_code in (200, 201), r.text


@pytest.mark.parametrize("which", list(REPORTS))
def test_a_dry_run_leaves_nothing_and_counts_what_the_import_brings(
    file_app, which  # noqa: F811
):
    client, engine = file_app
    _with_accounts(client)
    read, name, counted = REPORTS[which]
    content = read()
    before, files = _every_row(engine), _files_beside(engine)
    for _ in range(2):  # the second must not find the first in the books
        dry = _send(client, content, name, dry_run=True)
        assert dry["dry_run"] is True
        assert dry[counted] > 0, dry
        assert _every_row(engine) == before
        assert _files_beside(engine) == files

    # the import after it brings in what the dry run counted
    done = _send(client, content, name)
    assert done["dry_run"] is False
    for key, value in dry.items():
        if key not in ("dry_run", "warnings", "classes_text"):
            assert done[key] == value, key
    assert len(done["warnings"]) == len(dry["warnings"])
    after = _every_row(engine)
    assert after != before
    assert len(after["audit_log"]) > len(before["audit_log"])

    # and a dry run of the same file then finds it all here
    again = _send(client, content, name, dry_run=True)
    assert again[counted] == 0 and again["duplicates_skipped"] > 0, again
    assert _every_row(engine) == after


def test_the_notes_say_what_will_happen_then_what_did(file_app):  # noqa: F811
    client, _engine = file_app
    _with_accounts(client)
    dry = _send(client, CATEGORIZED.encode(), "sheet.csv", dry_run=True)
    assert dry["warnings"] == [
        "1 payee(s) in the sheet are not on the Vendors or Customers list and "
        "will be added from their names: Harbor Paper Supply (vendor)",
        "1 entry will post as a split: rows sharing the bank account, date, payee "
        "and memo are one entry across their accounts.",
    ]
    done = _send(client, CATEGORIZED.encode(), "sheet.csv")
    assert done["warnings"] == [
        "1 payee(s) in the sheet were not on the Vendors or Customers list and "
        "were added from their names: Harbor Paper Supply (vendor)",
        "1 entry posted as a split: rows sharing the bank account, date, payee "
        "and memo are one entry across their accounts.",
    ]


def test_a_dry_run_says_the_problems_the_import_would(file_app):  # noqa: F811
    client, engine = file_app
    before = _every_row(engine)
    dry = _send(
        client, CATEGORIZED.replace("Checking", "Nowhere").encode(), "s.csv", True
    )
    assert dry["posted"] == 0
    assert any("named 'Nowhere'" in e for e in dry["errors"]), dry
    assert "Unrecognized" in _send(client, b"a,b\n1,2\n", "x.csv", True)["errors"][0]
    assert _every_row(engine) == before


def test_a_ledger_files_problems_come_from_the_dry_run(file_app):  # noqa: F811
    """The list a person answers (#663) is the dry run's, and answers sent
    with a dry run write nothing either."""
    client, engine = file_app
    _with_accounts(client)
    content = _ledger().replace(b"Office Supplies", b"Sundry Things")
    before = _every_row(engine)
    dry = _send(client, content, "ledger.csv", True)
    assert [p["kind"] for p in dry["problems"]] == ["missing_account"]
    assert dry["file_sha256"] == hashlib.sha256(content).hexdigest()
    import json

    answers = json.dumps(
        {
            "file_sha256": dry["file_sha256"],
            "unbalanced": [],
            "replaces": [],
            "accounts": {"Sundry Things": "expense"},
            "cut_off": False,
        }
    )
    tried = _send(client, content, "ledger.csv", True, answers=answers)
    assert tried["journals"] == 1 and tried["accepted"]["accounts"] == ["Sundry Things"]
    assert _every_row(engine) == before
    done = _send(client, content, "ledger.csv", answers=answers)
    assert done["journals"] == 1


@pytest.mark.parametrize("dry_run", [True, False])
def test_only_a_sign_in_that_may_import_may_dry_run(dry_run):
    """The dry run is the import's own POST, so every gate on the import (the
    roles, a token's) is the dry run's too, as it is for IIF's Validate."""
    from app.main import _role_allows

    for role, may in (
        ("admin", True),
        ("bookkeeper", True),
        ("accountant", False),
        ("readonly", False),
    ):
        assert _role_allows(role, "POST", URL) is may
        assert _role_allows(role, "POST", "/api/iif/validate") is may


def test_a_dry_run_may_not_add_employees_the_import_may_not(
    file_app, monkeypatch  # noqa: F811
):
    client, engine = file_app
    monkeypatch.setattr("app.routes._roles.may_run_payroll", lambda request: False)
    before = _every_row(engine)
    content, name = REPORTS["time"][0](), "time.xlsx"
    for dry_run in (True, False):
        r = client.post(
            URL,
            params={"dry_run": dry_run},
            files={"file": (name, content)},
            data={"add_employees": "true"},
        )
        assert r.status_code == 403
    dry = _send(client, content, name, True)
    assert dry["time_entries"] == 0 and dry["entries_left_out"] > 0
    assert any("will be left out" in w for w in dry["warnings"]), dry
    assert _every_row(engine) == before
