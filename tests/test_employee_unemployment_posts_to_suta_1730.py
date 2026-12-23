"""The employee's share of state unemployment is owed with the employer's (#1730).

Alaska, New Jersey and Pennsylvania withhold a share of state unemployment
from the employee, and it is paid to the state with the employer's on the
one quarterly return. A pay run credited it to "Other payroll deductions
payable" (2370) with the garnishments, so each payment meant picking it out
of a mixed account. It is now credited to the SUTA payable account (2360),
and the payroll tax liability report lists it in the state unemployment
line. The employer's expense, the paycheck and every other state's posting
are as they were.
"""

import json
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.payroll import PayStub
from app.models.transactions import Transaction, TransactionLine
from app.services.state_tax import EMPLOYEE_UI_LABELS, employee_unemployment
from app.services.state_tax.tables import STATES
from app.services.state_tax.tables_2027 import STATES_2027

PAY_DATE = "2026-04-20"


def _employee(client, state, **overrides):
    body = {
        "first_name": "Lena",
        "last_name": "Ortiz",
        "pay_type": "salary",
        "pay_rate": 78000,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "state": state,
        "work_state": state,
    }
    body.update(overrides)
    r = client.post("/api/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _run(client, *emp_ids):
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-04-01",
            "period_end": "2026-04-15",
            "pay_date": PAY_DATE,
            "stubs": [{"employee_id": e} for e in emp_ids],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _process(client, run_id):
    r = client.post(f"/api/payroll/{run_id}/process")
    assert r.status_code == 200, r.text
    return r.json()["transaction_id"]


def _money(x):
    return Decimal(str(x or 0)).quantize(Decimal("0.01"))


def _by_number(db, txn_id):
    out = {}
    rows = (
        db.query(TransactionLine, Account)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(TransactionLine.transaction_id == txn_id)
        .all()
    )
    for ln, acct in rows:
        dr, cr = out.get(acct.account_number, (Decimal("0"), Decimal("0")))
        out[acct.account_number] = (dr + _money(ln.debit), cr + _money(ln.credit))
    return out


def _detail(db, stub_id):
    stub = db.query(PayStub).filter(PayStub.id == stub_id).one()
    return stub, json.loads(stub.detail_json or "{}")


def _posted(client, db, state):
    emp = _employee(client, state)
    run = _run(client, emp["id"])
    stub = run["stubs"][0]
    row, detail = _detail(db, stub["id"])
    txn_id = _process(client, run["id"])
    return run, stub, row, detail, _by_number(db, txn_id)


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "state, label",
    [
        ("PA", "PA employee unemployment contribution"),
        ("NJ", "NJ unemployment + workforce (employee)"),
        ("AK", "AK employee unemployment insurance"),
    ],
)
def test_the_employees_unemployment_is_owed_from_the_suta_account(
    client, db_session, seed_accounts, state, label
):
    run, stub, row, detail, posted = _posted(client, db_session, state)

    share = _money(detail[label])
    assert share > 0
    assert employee_unemployment(row) == share

    # with the employer's, in the one account
    assert posted["2360"] == (Decimal("0"), _money(stub["suta_tax"]) + share)
    # and out of the umbrella account, which keeps the rest of the state's
    # other items (New Jersey's disability and family leave)
    rest = (
        _money(stub["state_other_employee"])
        - share
        + _money(stub["state_other_employer"])
    )
    assert posted.get("2370", (Decimal("0"), Decimal("0")))[1] == rest
    # the entry balances and the employer's expense is the employer's alone
    assert sum(d for d, _ in posted.values()) == sum(c for _, c in posted.values())
    employer = (
        _money(stub["employer_ss_tax"])
        + _money(stub["employer_medicare_tax"])
        + _money(stub["futa_tax"])
        + _money(stub["suta_tax"])
        + _money(stub["state_other_employer"])
    )
    assert posted["6120"] == (employer, Decimal("0"))
    # the paycheck is what it was: the share is still withheld from it
    withheld = (
        stub["federal_tax"]
        + stub["state_tax"]
        + stub["state_other_employee"]
        + stub["ss_tax"]
        + stub["medicare_tax"]
    )
    assert round(stub["gross_pay"] - withheld, 2) == stub["net_pay"]
    assert posted["1000"] == (Decimal("0"), _money(stub["net_pay"]))


def test_pennsylvanias_share_leaves_nothing_in_the_umbrella_account(
    client, db_session, seed_accounts
):
    """A Pennsylvania paycheck with no local tax and no garnishment has no
    other state item, so the run posts nothing to 2370 at all."""
    _, stub, _, _, posted = _posted(client, db_session, "PA")
    assert _money(stub["state_other_employee"]) > 0
    assert "2370" not in posted


@pytest.mark.parametrize("state", ["WA", "CA", "IL", "TX"])
def test_a_state_with_no_employee_share_posts_as_it_did(
    client, db_session, seed_accounts, state
):
    _, stub, row, _, posted = _posted(client, db_session, state)
    assert employee_unemployment(row) == 0
    assert posted["2360"] == (Decimal("0"), _money(stub["suta_tax"]))
    other = _money(stub["state_other_employee"]) + _money(stub["state_other_employer"])
    assert posted.get("2370", (Decimal("0"), Decimal("0")))[1] == other


def test_the_void_takes_the_share_back_out_of_the_suta_account(
    client, db_session, seed_accounts
):
    run, stub, _, detail, posted = _posted(client, db_session, "PA")
    share = _money(detail["PA employee unemployment contribution"])
    r = client.post(f"/api/payroll/{run['id']}/void", json={"confirm": True})
    assert r.status_code == 200, r.text
    void = (
        db_session.query(Transaction)
        .filter(
            Transaction.source_type == "payroll_void",
            Transaction.source_id == run["id"],
        )
        .one()
    )
    reversed_ = _by_number(db_session, void.id)
    assert reversed_["2360"] == (_money(stub["suta_tax"]) + share, Decimal("0"))
    assert "2370" not in reversed_


# ---------------------------------------------------------------------------
# The payroll tax liability report
# ---------------------------------------------------------------------------
def _liability_lines(client):
    r = client.get("/api/tax-forms/liability", params={"year": 2026, "quarter": 2})
    assert r.status_code == 200, r.text
    return {ln["form"]: ln for ln in r.json()["liabilities"]}


def test_the_liability_report_lists_the_share_with_state_unemployment(
    client, db_session, seed_accounts
):
    _, stub, _, detail, _ = _posted(client, db_session, "NJ")
    share = _money(detail["NJ unemployment + workforce (employee)"])
    lines = _liability_lines(client)
    assert _money(lines["State SUI"]["due"]) == _money(stub["suta_tax"]) + share
    assert _money(lines["State Other"]["due"]) == (
        _money(stub["state_other_employee"])
        - share
        + _money(stub["state_other_employer"])
    )


def test_the_liability_report_is_unchanged_for_a_state_with_no_share(
    client, db_session, seed_accounts
):
    _, stub, _, _, _ = _posted(client, db_session, "WA")
    lines = _liability_lines(client)
    assert _money(lines["State SUI"]["due"]) == _money(stub["suta_tax"])
    assert _money(lines["State Other"]["due"]) == _money(
        stub["state_other_employee"]
    ) + _money(stub["state_other_employer"])


# ---------------------------------------------------------------------------
# The tables, the reader and the page
# ---------------------------------------------------------------------------
def test_every_employee_unemployment_item_in_the_tables_is_marked():
    """A state item that says unemployment and is withheld from the employee
    is one of these, in each year's tables: one added later without the mark
    would go back to the umbrella account."""
    for tables in (STATES, STATES_2027):
        for spec in tables.values():
            for item in spec.employee_items:
                says = "unemployment" in item.label.lower()
                assert (item.kind == "ui") == says, (spec.code, item.label)
    assert len(EMPLOYEE_UI_LABELS) == 3


class _Stub:
    def __init__(self, detail_json, other):
        self.detail_json = detail_json
        self.state_other_employee = other


@pytest.mark.parametrize(
    "detail_json, other, expected",
    [
        (None, 0, "0"),
        ("", 5, "0"),
        ("not json", 5, "0"),
        ("[1, 2]", 5, "0"),
        ('{"PA employee unemployment contribution": "2.10"}', "2.10", "2.10"),
        # never more than the stub withheld as "other"
        ('{"PA employee unemployment contribution": "9.00"}', "2.10", "2.10"),
        ('{"PA employee unemployment contribution": "x"}', "2.10", "0"),
        ('{"NJ family leave (employee)": "4.00"}', "4.00", "0"),
    ],
)
def test_the_reader_takes_only_what_a_stubs_detail_names(detail_json, other, expected):
    got = employee_unemployment(_Stub(detail_json, other))
    assert got == Decimal(expected)


def test_the_payroll_accounts_page_says_where_the_share_goes(client, seed_accounts):
    r = client.get("/api/settings/payroll-accounts")
    assert r.status_code == 200, r.text
    hints = {p["key"]: p.get("hint", "") for p in r.json()["pieces"]}
    assert "Alaska, New Jersey, Pennsylvania" in hints["payroll_suta_account_id"]
    assert (
        "other than income tax and unemployment"
        in hints["payroll_other_deductions_account_id"]
    )
