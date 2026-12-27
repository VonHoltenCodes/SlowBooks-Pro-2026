"""A liability account of its own for each state payroll item (#1731).

Every state item but state unemployment posted to "Other payroll deductions
payable" (2370) with the garnishments, though each is paid to its own
agency. Settings → Payroll Accounts now names an account per item. Blank is
2370 as before, line for line; a named one takes the employee's and the
employer's part of that item and nothing else moves; the void puts back what
the run posted; and the payroll tax liability report follows the accounts
the runs really posted to.
"""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.models.accounts import Account
from app.models.settings import DEFAULT_SETTINGS
from app.models.transactions import TransactionLine
from app.models.users import ROLE_BOOKKEEPER
from app.services.state_items import STATE_ITEMS, amounts
from app.services.state_tax import EMPLOYEE_UI_LABELS, _BY_YEAR, _PUBLISHED
from tests.test_payroll_posting_accounts import (
    _account_id,
    _by_number,
    _make_account,
    _process,
    _void_txn,
)
from tests.test_rbac_users import FIXTURE_PW, _login_as, _mk_user

PFML = "payroll_state_wa_pfml_account_id"
LNI = "payroll_state_wa_lni_account_id"
CA_SDI = "payroll_state_ca_sdi_account_id"


def _employee(client, state):
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Test",
            "last_name": state,
            "pay_type": "salary",
            "pay_rate": 78000,
            "pay_frequency": "biweekly",
            "filing_status": "single",
            "state": state,
            "work_state": state,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _run(client, *stubs, pay_date="2026-04-20"):
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-04-01",
            "period_end": "2026-04-15",
            "pay_date": pay_date,
            "stubs": list(stubs),
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _four_states(client):
    """Washington (with $25 typed on the stub), California, New Jersey and
    Oregon on one run."""
    wa, *rest = [_employee(client, s) for s in ("WA", "CA", "NJ", "OR")]
    return _run(
        client,
        {"employee_id": wa, "posttax_deductions": 25},
        *({"employee_id": e} for e in rest),
    )


def _lines(db, txn_id):
    return [
        (a.account_number, str(ln.debit), str(ln.credit), ln.description)
        for ln, a in db.query(TransactionLine, Account)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(TransactionLine.transaction_id == txn_id)
        .order_by(TransactionLine.id)
    ]


def _choose(client, **accounts):
    r = client.put("/api/settings", json={k: str(v) for k, v in accounts.items()})
    assert r.status_code == 200, r.text


def _report(client):
    r = client.get("/api/tax-forms/liability", params={"year": 2026, "quarter": 2})
    assert r.status_code == 200, r.text
    data = r.json()
    return data, {ln["form"]: ln for ln in data["liabilities"]}


def _pay(client, account_id, amount):
    """The payment to the agency: a journal entry from the bank."""
    r = client.post(
        "/api/journal",
        json={
            "date": "2026-05-15",
            "description": "Paid to the agency",
            "lines": [
                {"account_id": account_id, "debit": amount, "credit": 0},
                {
                    "account_id": _account_id(client, "1000"),
                    "debit": 0,
                    "credit": amount,
                },
            ],
        },
    )
    assert r.status_code == 201, r.text


# What the code before #1731 posted for _four_states, captured from it.
BEFORE = [
    ("6110", "12000.00", "0.00", "Gross wages"),
    ("6120", "1142.86", "0.00", "Employer payroll taxes"),
    ("2310", "0.00", "1281.52", "Federal income tax withheld"),
    ("2320", "0.00", "467.17", "State income tax withheld"),
    ("2330", "0.00", "1488.00", "Social Security payable"),
    ("2340", "0.00", "348.00", "Medicare payable"),
    ("2350", "0.00", "72.00", "FUTA payable"),
    ("2360", "0.00", "156.75", "SUTA payable"),
    ("2370", "0.00", "153.98", "Other payroll deductions payable"),
    ("1000", "0.00", "9175.44", "Net payroll"),
]


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------
def test_with_every_box_blank_the_run_and_the_report_are_as_before(
    client, db_session, seed_accounts
):
    txn_id = _process(client, _four_states(client)["id"])["transaction_id"]
    assert _lines(db_session, txn_id) == BEFORE
    data, _ = _report(client)
    due = {"prior_system": 0.0, "due_date": "2026-07-31"}
    assert data["liabilities"][-2:] == [
        {
            "form": "State WH",
            "agency": "State",
            "description": "State income tax withheld",
            "amount": 467.17,
            "due": 467.17,
            **due,
        },
        {
            "form": "State Other",
            "agency": "State",
            "description": "State disability / paid-leave / L&I premiums",
            "amount": 128.98,
            "due": 128.98,
            **due,
        },
    ]
    assert len(data["liabilities"]) == 5
    assert data["total_due"] == data["total_liability"] == 3942.42


def test_one_item_with_its_own_account_moves_and_nothing_else_does(
    client, db_session, seed_accounts
):
    """L&I has an employee's part (5.91) and an employer's (8.86)."""
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _choose(client, **{LNI: lni})
    txn_id = _process(client, _four_states(client)["id"])["transaction_id"]
    expected = list(BEFORE)
    expected[8] = ("2370", "0.00", "139.21", "Other payroll deductions payable")
    expected.insert(
        2, ("2371", "0.00", "14.77", "Washington workers' compensation (L&I) payable")
    )
    assert _lines(db_session, txn_id) == expected


def test_every_item_can_move_and_the_typed_deduction_stays(
    client, db_session, seed_accounts
):
    held = _make_account(client, "State Items Payable", "liability", "2371")
    _choose(client, **{item.key: held for item in STATE_ITEMS})
    txn_id = _process(client, _four_states(client)["id"])["transaction_id"]
    posted = _by_number(db_session, txn_id)
    assert posted["2371"] == (Decimal("0"), Decimal("128.98"))
    assert posted["2370"] == (Decimal("0"), Decimal("25.00"))
    assert posted["2360"] == (Decimal("0"), Decimal("156.75"))
    assert sum(d for d, _ in posted.values()) == sum(c for _, c in posted.values())


def test_the_void_reverses_to_the_accounts_the_run_posted_to(
    client, db_session, seed_accounts
):
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _choose(client, **{LNI: lni})
    run = _four_states(client)
    posted = _by_number(db_session, _process(client, run["id"])["transaction_id"])
    _choose(client, **{LNI: ""})
    r = client.post(f"/api/payroll/{run['id']}/void")
    assert r.status_code == 200, r.text
    reversed_ = _by_number(db_session, _void_txn(db_session, run["id"]).id)
    assert reversed_ == {k: (c, d) for k, (d, c) in posted.items()}
    assert reversed_["2371"] == (Decimal("14.77"), Decimal("0"))
    _, lines = _report(client)
    assert "WA L&I" not in lines and lines["State Other"]["due"] == 0


def test_an_account_that_stopped_working_stops_only_the_runs_that_need_it(
    client, seed_accounts
):
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _choose(client, **{LNI: lni})
    r = client.put(f"/api/accounts/{lni}", json={"is_active": False})
    assert r.status_code == 200, r.text
    _process(client, _run(client, {"employee_id": _employee(client, "CA")})["id"])
    run = _run(client, {"employee_id": _employee(client, "WA")})
    r = client.post(f"/api/payroll/{run['id']}/process")
    assert r.status_code == 400
    assert r.json()["detail"] == (
        "The chosen Washington workers' compensation (L&I) account is inactive. "
        "Choose another under Settings → Payroll Accounts, then process the pay "
        "run again."
    )
    assert client.get(f"/api/payroll/{run['id']}").json()["status"] == "draft"


# ---------------------------------------------------------------------------
# The liability report, and paying what it shows
# ---------------------------------------------------------------------------
def test_the_report_reads_the_item_from_its_account_and_a_payment_clears_it(
    client, seed_accounts
):
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _choose(client, **{LNI: lni})
    _process(client, _four_states(client)["id"])
    data, lines = _report(client)
    line = lines["WA L&I"]
    assert line["agency"] == "Washington"
    assert line["due"] == line["amount"] == 14.77
    assert line["accounts"] == [
        {
            "account_id": lni,
            "account": "2371 L&I Payable",
            "amount": 14.77,
            "balance": 14.77,
        }
    ]
    # the rest of the state items, in the account that also holds the $25
    other = lines["State Other"]
    assert other["due"] == 114.21
    [umbrella] = other["accounts"]
    assert umbrella["account_id"] == _account_id(client, "2370")
    assert (umbrella["amount"], umbrella["balance"]) == (114.21, 139.21)
    # split, not added to
    assert data["total_due"] == 3942.42

    _pay(client, line["accounts"][0]["account_id"], 14.77)
    _, lines = _report(client)
    assert lines["WA L&I"]["accounts"][0]["balance"] == 0
    assert lines["State Other"]["accounts"][0]["balance"] == 139.21


def test_a_balance_left_in_the_old_account_is_still_shown_and_payable(
    client, seed_accounts
):
    wa = {"employee_id": _employee(client, "WA")}
    _process(client, _run(client, wa)["id"])
    old = _account_id(client, "2370")
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _choose(client, **{LNI: lni})

    # nothing posted has moved
    _, lines = _report(client)
    assert "WA L&I" not in lines
    [held] = lines["State Other"]["accounts"]
    first = lines["State Other"]["due"]
    assert held["account_id"] == old
    assert held["amount"] == held["balance"] == first > 0

    # the next run's goes to the new account, and to a third after that
    _process(client, _run(client, wa, pay_date="2026-05-04")["id"])
    third = _make_account(client, "L&I Payable 2", "liability", "2372")
    _choose(client, **{LNI: third})
    _process(client, _run(client, wa, pay_date="2026-05-18")["id"])
    _, lines = _report(client)
    owed = {a["account_id"]: a["amount"] for a in lines["WA L&I"]["accounts"]}
    assert owed == {lni: 14.77, third: 14.77}
    assert lines["WA L&I"]["due"] == 29.54
    [held] = lines["State Other"]["accounts"]
    assert held["amount"] == lines["State Other"]["due"]

    _pay(client, old, held["balance"])
    _, lines = _report(client)
    assert lines["State Other"]["accounts"][0]["balance"] == 0
    assert {a["balance"] for a in lines["WA L&I"]["accounts"]} == {14.77}


def test_books_check_agrees_when_an_item_has_its_own_account(client, seed_accounts):
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _choose(client, **{LNI: lni})
    _process(client, _four_states(client)["id"])
    r = client.get("/api/reports/books-check", params={"as_of": "2026-12-31"})
    assert r.status_code == 200, r.text
    [check] = [c for c in r.json()["rows"] if c["key"] == "payroll_liabilities"]
    assert check["status"] == "pass", check


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "number, said",
    [
        ("1000", "account must be a liability account."),
        ("6110", "account must be a liability account."),
        ("2100", "cannot be a credit card"),
        ("2000", "kept by its own documents"),
    ],
)
def test_an_account_that_will_not_do_is_refused_on_save(
    client, seed_accounts, number, said
):
    r = client.put("/api/settings", json={PFML: str(_account_id(client, number))})
    assert r.status_code == 400
    assert r.json()["detail"].startswith("The Washington paid family and medical")
    assert said in r.json()["detail"]
    assert client.get("/api/settings").json()[PFML] == ""


def test_the_pickers_list_every_item_with_the_companys_states_marked(
    client, seed_accounts
):
    _employee(client, "WA")
    sdi = _make_account(client, "SDI Payable", "liability", "2371")
    other = _make_account(client, "Other Withholding", "liability", "2372")
    _choose(client, **{CA_SDI: sdi, "payroll_other_deductions_account_id": other})
    data = client.get("/api/settings/payroll-accounts").json()
    rows = {p["key"]: p for p in data["state_pieces"]}
    assert list(rows) == [item.key for item in STATE_ITEMS]
    assert {p["state"] for p in rows.values() if p["in_use"]} == {"WA", "CA"}
    assert rows[CA_SDI]["chosen"] == str(sdi)
    # blank means wherever the other deductions post, a chosen one included
    assert rows[PFML]["default"]["label"] == "2372 Other Withholding"
    assert rows[PFML]["wanted"] == "a liability account"


def test_only_an_administrator_may_change_one(client, db_session, seed_accounts):
    lni = _make_account(client, "L&I Payable", "liability", "2371")
    _mk_user(db_session, "keeper", FIXTURE_PW, ROLE_BOOKKEEPER)
    _login_as(client, "keeper", FIXTURE_PW)
    assert client.put("/api/settings", json={LNI: str(lni)}).status_code == 403
    assert client.get("/api/settings").json()[LNI] == ""


# ---------------------------------------------------------------------------
# The list of items
# ---------------------------------------------------------------------------
def _labels_figured():
    """Every item the state engines can put on a stub, by side, for every
    year SlowBooks Pro keeps tables for."""
    found = {"employee": set(), "employer": set()}
    for engines in (*_BY_YEAR.values(), *_PUBLISHED.values()):
        for engine in engines.values():
            spec = getattr(engine, "spec", None)
            if spec is not None:
                found["employee"] |= {i.label for i in spec.employee_items}
                found["employer"] |= {i.label for i in spec.employer_items}
                continue
            detail = engine.calculate(
                gross=Decimal("3000"),
                taxable=Decimal("3000"),
                ytd_gross=Decimal("0"),
                pay_periods=26,
                hours=Decimal("80"),
                filing_status="single",
                wc_class_code=None,
            ).detail
            for label in detail:
                if not label.endswith("income tax"):
                    side = "employer" if "(employer)" in label else "employee"
                    found[side].add(label)
    found["employee"] -= EMPLOYEE_UI_LABELS
    return found


def test_the_list_has_every_item_of_every_states_tables():
    """An item added to a state's tables and not here could not be given an
    account."""
    listed = {
        side: [label for item in STATE_ITEMS for label in getattr(item, side)]
        for side in ("employee", "employer")
    }
    assert {side: set(labels) for side, labels in listed.items()} == _labels_figured()
    assert all(len(v) == len(set(v)) for v in listed.values())
    for name in ("key", "line", "short"):
        assert len({getattr(i, name) for i in STATE_ITEMS}) == len(STATE_ITEMS)


def test_every_item_has_a_setting_blank_by_default():
    saved = {k for k in DEFAULT_SETTINGS if k.startswith("payroll_state_")}
    saved.discard("payroll_state_withholding_account_id")
    assert saved == {item.key for item in STATE_ITEMS}
    assert not any(DEFAULT_SETTINGS[key] for key in saved)


@pytest.mark.parametrize(
    "detail, employee, employer, expected",
    [
        (None, 5, 5, {}),
        ("not json", 5, 5, {}),
        ("[1]", 5, 5, {}),
        ({"WA PFML (employee)": "2", "WA PFML (employer)": "1"}, 2, 1, {PFML: "3"}),
        # never more than the stub holds as "other", on either side
        ({"WA PFML (employee)": "9", "WA PFML (employer)": "9"}, 2, 1, {PFML: "3"}),
        ({"WA PFML (employee)": "x", "CA SDI": "4"}, 4, 0, {CA_SDI: "4"}),
        ({"CA local income tax": "4"}, 4, 0, {}),
        # the employee's unemployment is the SUTA account's (#1730)
        ({"NJ unemployment + workforce (employee)": "4"}, 4, 0, {}),
    ],
)
def test_the_reader_takes_only_what_a_stub_holds(detail, employee, employer, expected):
    stub = SimpleNamespace(
        detail_json=json.dumps(detail) if isinstance(detail, dict) else detail,
        state_other_employee=employee,
        state_other_employer=employer,
        local_taxes=[],
    )
    assert amounts(stub) == {k: Decimal(v) for k, v in expected.items()}
