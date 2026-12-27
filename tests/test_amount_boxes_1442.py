"""Amount boxes say SlowBooks Pro's own sentence, app-wide (#1442).

Many amount boxes were number boxes with min and step="0.01" on a form that
saves by submitting. A minus, a zero where an amount is wanted or a figure
finer than a cent was stopped by the browser's own bubble before the app's
sentence could show, and in the desktop app's window Save did nothing you
could see. Every such box is now the app's amount box (class "money": the
calculator tape and the decimal-point preference) with step="any" and no
min or max, on a form marked data-amount-form. Its save hands a refusal to
the shared AmountProblem (utils.js), which shows the server's sentence under
the box it is about (role="alert", the box described by it and marked
invalid, the keyboard on it) or on the form's own line above its buttons,
and the toast says it too. A required amount left blank is said the same
way, in the words the server uses ("Amount is required."), not the
browser's bubble.

The browser's limits were the only guard on several of these figures; the
server now refuses each such figure with a sentence, and nothing is saved:
the API tests below go through every box that changed."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.database import Base
from tests.test_co_effective_date_allowance import _app, _return, _setup

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "app/static/js"
TEMPLATES = ROOT / "app/templates"

requires_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed"
)


def _said(r):
    """The sentence a refusal carries, as the app shows it."""
    detail = r.json().get("detail")
    if isinstance(detail, list):
        return " ".join(d["message"] for d in detail)
    if isinstance(detail, dict):
        return detail.get("message", "")
    return detail


def _rows(db_session):
    """How many rows every table holds."""
    out = {}
    for table in Base.metadata.sorted_tables:
        out[table.name] = db_session.execute(
            select(func.count()).select_from(table)
        ).scalar()
    return out


# ---------------------------------------------------------------------------
# Server truth: a box with no browser limits never lets a bad figure be saved
# ---------------------------------------------------------------------------


def _cases(S, a, extra):
    """(what, method, path, body for a value, [(value, sentence)])"""
    feed = extra["feed"]
    return [
        (
            "bank account statement balance",
            "post",
            "/api/banking/accounts",
            lambda v: {
                "name": "Second checking",
                "account_id": extra["ledger"],
                "opening_balance": v,
                "opening_date": "2026-01-01",
            },
            [("10.005", "A statement balance is in whole cents; 10.005 isn't.")],
        ),
        (
            "register entry",
            "post",
            "/api/banking/transactions",
            lambda v: {
                "account_id": a["1000"],
                "date": "2026-09-01",
                "amount": v,
                "category_account_id": a["6000"],
            },
            [
                ("10.005", "An entry's amount is in whole cents; 10.005 isn't."),
                ("0", "Amount must not be zero"),
            ],
        ),
        (
            "transfer",
            "post",
            "/api/transfers",
            lambda v: {
                "date": "2026-09-01",
                "from_account_id": a["1000"],
                "to_account_id": extra["ledger"],
                "amount": v,
            },
            [
                ("10.005", "A transfer amount is in whole cents; 10.005 isn't."),
                ("-10", "Transfer amount must be positive"),
                ("0", "Transfer amount must be positive"),
            ],
        ),
        (
            "new reconciliation",
            "post",
            "/api/banking/reconciliations",
            lambda v: {
                "account_id": extra["ledger"],
                "statement_date": "2026-09-30",
                "statement_balance": v,
            },
            [("10.005", "A statement balance is in whole cents; 10.005 isn't.")],
        ),
        (
            "reconciliation's statement",
            "put",
            f"/api/banking/reconciliations/{extra['recon']}",
            lambda v: {"statement_balance": v},
            [("10.005", "A statement balance is in whole cents; 10.005 isn't.")],
        ),
        (
            "payout's gross",
            "post",
            f"/api/banking/transactions/{feed}/payout",
            lambda v: {"provider": "stripe", "gross": v},
            [("10.005", "The gross cleared is in whole cents; 10.005 isn't.")],
        ),
        (
            "credit card charge",
            "post",
            "/api/cc-charges",
            lambda v: {
                "date": "2026-09-01",
                "payee": "Fuel",
                "amount": v,
                "account_id": a["6000"],
            },
            [
                ("10.005", "A charge amount is in whole cents; 10.005 isn't."),
                ("-5", "Amount must be positive"),
                ("0", "Amount must be positive"),
            ],
        ),
        (
            "customer's credit limit",
            "post",
            "/api/customers",
            lambda v: {"name": "Limit Test Co", "credit_limit": v},
            [
                ("10.005", "A credit limit is in whole cents; 10.005 isn't."),
                ("-5", "A credit limit can't be negative."),
            ],
        ),
        (
            "payment",
            "post",
            "/api/payments",
            lambda v: {
                "customer_id": S["customer"],
                "date": "2026-09-20",
                "amount": v,
                "allocations": [],
            },
            [
                ("10.005", "A payment amount is in whole cents; 10.005 isn't."),
                ("-5", "Payment amount must be positive"),
                ("0", "Payment amount must be positive"),
            ],
        ),
        (
            "payment's discount",
            "post",
            f"/api/payments/{S['payment']}/discount",
            lambda v: {
                "invoice_id": S["paid"],
                "discount": v,
                "discount_account_id": a["4000"],
            },
            [
                ("10.005", "A discount is in whole cents; 10.005 isn't."),
                ("-5", "A discount must be more than zero."),
                ("0", "A discount must be more than zero."),
            ],
        ),
        (
            "bill payment's discount",
            "post",
            f"/api/bill-payments/{S['bill_payment']}/discount",
            lambda v: {
                "bill_id": S["paid_bill"],
                "discount": v,
                "discount_account_id": a["5000"],
            },
            [
                ("10.005", "A discount is in whole cents; 10.005 isn't."),
                ("-5", "A discount must be more than zero."),
                ("0", "A discount must be more than zero."),
            ],
        ),
        (
            "write-off",
            "post",
            f"/api/invoices/{S['partial']}/write-off",
            lambda v: {"date": "2026-09-30", "amount": v},
            [
                ("10.005", "A write-off is in whole cents; 10.005 isn't."),
                ("-5", "Write-off must be between 0 and the open balance"),
                ("0", "Write-off must be between 0 and the open balance"),
                ("300.01", "Write-off must be between 0 and the open balance"),
            ],
        ),
        (
            "expense",
            "post",
            "/api/expenses",
            lambda v: {
                "date": "2026-09-02",
                "paid_from_account_id": a["1000"],
                "amount": v,
                "lines": [{"account_id": a["6000"], "amount": v}],
            },
            [
                ("10.005", "The amount paid is in whole cents; 10.005 isn't."),
                ("10.005", "Line 1: The amount is in whole cents; 10.005 isn't."),
                ("-5", "Line 1: the amount must be positive"),
                ("0", "Line 1 is 0.00 and posts nothing"),
            ],
        ),
        (
            "sales tax payment",
            "post",
            "/api/reports/sales-tax/pay",
            lambda v: {
                "amount": v,
                "date": "2026-09-30",
                "pay_from_account_id": a["1000"],
            },
            [
                ("10.005", "A sales tax payment is in whole cents; 10.005 isn't."),
                ("-5", "Amount must be positive"),
                ("0", "Amount must be positive"),
            ],
        ),
        (
            "garnishment",
            "post",
            "/api/deductions/garnishments",
            lambda v: {
                "employee_id": S["employee"],
                "garnishment_type": "creditor",
                "calc_method": "fixed",
                "amount": v,
            },
            [
                (
                    "10.005",
                    "A garnishment amount is kept to two decimal places; 10.005 isn't.",
                ),
                ("-5", "A garnishment amount can't be negative."),
            ],
        ),
        (
            "fixed asset's purchase price",
            "post",
            "/api/fixed-assets",
            lambda v: {
                "name": "Mixer",
                "asset_type_id": S["asset_type"],
                "purchase_date": "2025-11-04",
                "purchase_price": v,
            },
            [
                ("10.005", "A purchase price is in whole cents; 10.005 isn't."),
                ("-5", "Enter the purchase price: it must be more than $0.00."),
                ("0", "Enter the purchase price: it must be more than $0.00."),
            ],
        ),
        (
            "fixed asset's salvage value",
            "post",
            "/api/fixed-assets",
            lambda v: {
                "name": "Mixer",
                "asset_type_id": S["asset_type"],
                "purchase_date": "2025-11-04",
                "purchase_price": "100",
                "salvage_value": v,
            },
            [
                ("10.005", "A salvage value is in whole cents; 10.005 isn't."),
                ("-5", "Salvage value can't be less than $0.00."),
            ],
        ),
        (
            "fixed asset's disposal",
            "post",
            f"/api/fixed-assets/{S['asset']}/dispose",
            lambda v: {
                "disposal_date": "2026-09-30",
                "proceeds": v,
                "deposit_account_id": a["1000"],
            },
            [
                ("10.005", "The proceeds amount is in whole cents; 10.005 isn't."),
                ("-5", "The proceeds can't be negative."),
            ],
        ),
        (
            "new job's contract amount",
            "post",
            "/api/jobs",
            lambda v: {
                "customer_id": S["customer"],
                "name": "Harbor Lunch",
                "contract_amount": v,
            },
            [
                ("10.005", "A contract amount is in whole cents; 10.005 isn't."),
                ("-5", "Contract amount must be 0 or more."),
            ],
        ),
        *[
            (
                f"contract's {field}",
                "put",
                f"/api/jobs/{S['job']}/contract",
                (lambda f: lambda v: {f: v})(field),
                [
                    ("10.005", f"{label} is in whole cents; 10.005 isn't."),
                    ("-5", f"{words} must be 0 or more."),
                ],
            )
            for field, label, words in [
                ("contract_amount", "A contract amount", "Contract amount"),
                ("fee_amount", "A fixed fee", "Fee amount"),
                ("cap_amount", "A cap", "Cap amount"),
                ("contingency_amount", "A contingency", "Contingency amount"),
            ]
        ],
        (
            "job deposit",
            "post",
            f"/api/jobs/{S['job']}/deposits",
            lambda v: {
                "date": "2026-09-30",
                "amount": v,
                "deposit_to_account_id": a["1000"],
            },
            [
                ("10.005", "A deposit is in whole cents; 10.005 isn't."),
                ("-5", "A deposit must be for more than zero."),
                ("0", "A deposit must be for more than zero."),
            ],
        ),
        (
            "pay application",
            "put",
            f"/api/pay-applications/{extra['pay_app']}",
            lambda v: {"release_retainage": v},
            [
                ("10.005", "A retainage release is in whole cents; 10.005 isn't."),
                ("-5", "A retainage release can't be negative."),
            ],
        ),
        (
            "pay application's deposit",
            "put",
            f"/api/pay-applications/{extra['pay_app']}",
            lambda v: {"deposit_applied": v},
            [
                ("10.005", "A deposit applied is in whole cents; 10.005 isn't."),
                ("-5", "A deposit applied can't be negative."),
            ],
        ),
        (
            "allowance return",
            "post",
            "/api/change-orders/allowance-return",
            lambda v: {
                "allowance_sov_line_id": extra["allowance"],
                "date": "2026-09-30",
                "amount": v,
            },
            [
                ("10.005", "An amount to return is in whole cents; 10.005 isn't."),
                ("-5", "Return an amount above zero"),
                ("0", "Return an amount above zero"),
                ("12000.01", "Return an amount above zero"),
            ],
        ),
        (
            "job cost allocation",
            "post",
            "/api/job-costs/allocate",
            lambda v: {
                "date": "2026-09-30",
                "amount": v,
                "method": "equal",
                "debit_account_id": a["5000"],
                "credit_account_id": a["6000"],
                "targets": [{"job_id": S["job"], "weight": 1}],
            },
            [
                ("10.005", "An amount to allocate is in whole cents; 10.005 isn't."),
                ("-5", "Allocation amount must be positive"),
                ("0", "Allocation amount must be positive"),
            ],
        ),
        (
            "release from restriction",
            "post",
            "/api/nonprofit/releases",
            lambda v: {"date": "2026-09-30", "class_id": extra["fund"], "amount": v},
            [
                ("10.005", "A release is in whole cents; 10.005 isn't."),
                ("-5", "A release must be more than zero."),
                ("0", "A release must be more than zero."),
            ],
        ),
        (
            "sales receipt's fair value",
            "post",
            "/api/sales-receipts",
            lambda v: {
                "customer_id": S["customer2"],
                "date": "2026-09-19",
                "tax_rate": 0,
                "method": "card",
                "lines": [{"description": "Gala seat", "quantity": 1, "rate": 50}],
                "fair_value_amount": v,
            },
            [
                ("10.005", "The fair value is in whole cents; 10.005 isn't."),
                (
                    "-5",
                    "Fair value of goods or services must be between 0 and the total",
                ),
            ],
        ),
        *[
            (
                f"employee's {field}",
                "put",
                f"/api/employees/{S['employee2']}",
                (lambda f: lambda v: {f: v})(field),
                [("10.005", f"{label} is in whole cents; 10.005 isn't.")],
            )
            for field, label in [
                ("pay_rate", "A pay rate"),
                ("cost_rate", "A cost rate"),
                ("state_extra_withholding", "State extra withholding"),
                ("dependents_amount", "The dependents amount"),
                ("other_income_annual", "Other income"),
                ("deductions_annual", "The deductions amount"),
                ("extra_withholding", "Extra withholding"),
            ]
        ],
        (
            "employee's pay rate below zero",
            "put",
            f"/api/employees/{S['employee2']}",
            lambda v: {"pay_rate": v},
            [("-5", "Pay rate can't be negative.")],
        ),
        *[
            (
                f"benefit rate's {field}",
                "post",
                f"/api/benefits/codes/{S['benefit_code']}/rates",
                (lambda f: lambda v: {"effective_from": "2026-12-01", f: v})(field),
                [("10.005", f"{label} is in whole cents; 10.005 isn't.")],
            )
            for field, label in [
                ("per_period_cap", "A per-period cap"),
                ("annual_cap", "An annual cap"),
                ("wage_base_ceiling", "A wage-base ceiling"),
                ("employer_annual_cap", "An employer annual cap"),
            ]
        ],
        *[
            (
                f"enrollment's {field}",
                "post",
                "/api/benefits/enrollments",
                (
                    lambda f: lambda v: {
                        "employee_id": S["employee2"],
                        "benefit_code_id": S["benefit_code"],
                        f: v,
                    }
                )(field),
                [("10.005", f"{label} is in whole cents; 10.005 isn't.")],
            )
            for field, label in [
                ("per_period_cap", "A per-period cap"),
                ("annual_cap", "An annual cap"),
                ("balance_remaining", "A balance remaining"),
            ]
        ],
        (
            "batch payment",
            "post",
            "/api/batch-payments",
            lambda v: {
                "date": "2026-09-30",
                "method": "check",
                "allocations": [
                    {
                        "customer_id": S["customer"],
                        "invoice_id": S["partial"],
                        "amount": v,
                    }
                ],
            },
            [("10.005", "An allocation amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "journal entry",
            "post",
            "/api/journal",
            lambda v: {
                "date": "2026-09-25",
                "description": "Accrual",
                "lines": [
                    {"account_id": a["6000"], "debit": v, "credit": "0"},
                    {"account_id": a["1000"], "debit": "0", "credit": v},
                ],
            },
            [("10.005", "Amounts are in cents: at most two decimal places.")],
        ),
    ]


def _construction(client, db_session, S, a):
    """An allowance and an open pay application on a job of their own."""
    from app.models.cost_codes import CostCode

    code = CostCode(code="09 72 00", name="Fixtures", cost_type="material")
    db_session.add(code)
    db_session.commit()
    job, sov = _setup(
        client,
        S["customer"],
        [
            {"description": "Base", "kind": "work", "scheduled_value": 88000},
            {
                "description": "Fixture allowance",
                "kind": "allowance",
                "scheduled_value": 12000,
                "cost_code_id": code.id,
            },
        ],
        100000,
        name="Pier Pavilion",
    )
    allowance = next(s for s in sov if s["kind"] == "allowance")["id"]
    # an allowance return is construction mode's; asking it sets the mode
    r = _return(client, allowance, date="2026-09-30", amount="1")
    assert r.status_code == 201, r.text
    assert client.delete(f"/api/change-orders/{r.json()['id']}").status_code == 200
    app = _app(client, job["id"], "2026-09-30")
    return allowance, app["id"]


def test_the_server_refuses_every_bad_figure_with_a_sentence_and_saves_nothing(
    client, books, seed_accounts, db_session
):
    S = books
    a = {n: x.id for n, x in seed_accounts.items()}
    ledger = client.post(
        "/api/accounts",
        json={"name": "Savings", "account_type": "asset", "bank_kind": "bank"},
    ).json()["id"]
    recon = client.post(
        "/api/banking/reconciliations",
        json={
            "account_id": ledger,
            "statement_date": "2026-09-30",
            "statement_balance": "0",
        },
    )
    assert recon.status_code == 201, recon.text
    fund = client.post(
        "/api/classes",
        json={"name": "Building Fund", "restriction": "temporarily_restricted"},
    )
    assert fund.status_code == 201, fund.text
    allowance, pay_app = _construction(client, db_session, S, a)
    extra = {
        "ledger": ledger,
        "recon": recon.json()["id"],
        "feed": S["feed_line"],
        "fund": fund.json()["id"],
        "allowance": allowance,
        "pay_app": pay_app,
    }
    before = _rows(db_session)
    refused = []
    for what, method, path, body, bad in _cases(S, a, extra):
        for value, sentence in bad:
            r = getattr(client, method)(path, json=body(value))
            said = _said(r)
            assert r.status_code in (400, 422), (what, value, r.status_code, r.text)
            assert sentence in said, (what, value, said)
            # a person's sentence, not the validator's
            assert "Input should" not in said and "Value error" not in said
            refused.append((what, value))
    # nothing was saved by any of them
    assert _rows(db_session) == before
    assert len(refused) >= 85


def test_the_figures_the_boxes_always_took_still_save(client, books, seed_accounts):
    S = books
    a = {n: x.id for n, x in seed_accounts.items()}
    # whole cents, a minus where a minus means something, zero where it is
    # allowed, and a blank: as before
    r = client.post(
        "/api/banking/transactions",
        json={
            "account_id": a["1000"],
            "date": "2026-09-01",
            "amount": "-25.10",
            "category_account_id": a["6000"],
        },
    )
    assert r.status_code == 201, r.text
    r = client.post("/api/customers", json={"name": "No Limit Co", "credit_limit": 0})
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/deductions/garnishments",
        json={
            "employee_id": S["employee"],
            "garnishment_type": "creditor",
            "calc_method": "percent_disposable",
            "amount": 12.5,
        },
    )
    assert r.status_code == 201, r.text
    r = client.put(
        f"/api/employees/{S['employee2']}",
        json={"pay_rate": 21.75, "extra_withholding": 15, "cost_rate": None},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/payments",
        json={
            "customer_id": S["customer"],
            "date": "2026-09-20",
            "amount": 10.1,
            "allocations": [{"invoice_id": S["partial"], "amount": 10.1}],
        },
    )
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/expenses",
        json={
            "date": "2026-09-02",
            "paid_from_account_id": a["1000"],
            "amount": "12.30",
            "lines": [{"account_id": a["6000"], "amount": "12.30"}],
        },
    )
    assert r.status_code == 201, r.text


# ---------------------------------------------------------------------------
# The forms: the sentence on the box it is about
# ---------------------------------------------------------------------------


def _probe(cases):
    out = subprocess.run(
        ["node", str(ROOT / "tests/js/amount_problem_probe.js"), json.dumps(cases)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _answer(r):
    return {"status": r.status_code, "body": r.json()}


@requires_node
def test_each_form_shows_the_servers_sentence_on_the_box_it_is_about(
    client, books, seed_accounts
):
    S = books
    a = {n: x.id for n, x in seed_accounts.items()}

    def payment(v):
        return client.post(
            "/api/payments",
            json={
                "customer_id": S["customer"],
                "date": "2026-09-20",
                "amount": float(v),
                "allocations": [],
            },
        )

    def write_off(v):
        return client.post(
            f"/api/invoices/{S['partial']}/write-off",
            json={"date": "2026-09-30", "amount": float(v)},
        )

    def garnishment(v):
        return client.post(
            "/api/deductions/garnishments",
            json={
                "employee_id": S["employee"],
                "garnishment_type": "creditor",
                "calc_method": "fixed",
                "amount": float(v),
            },
        )

    def expense(v):
        return client.post(
            "/api/expenses",
            json={
                "date": "2026-09-02",
                "paid_from_account_id": a["1000"],
                "amount": float(v),
                "lines": [{"account_id": a["6000"], "amount": float(v)}],
            },
        )

    # (form, what is typed, the server's answer, the box it is about)
    plan = [
        ("payment", {"amount": "10.005"}, payment("10.005"), "amount"),
        ("payment", {"amount": "0"}, payment("0"), "amount"),
        ("writeoff", {"amount": "10.005"}, write_off("10.005"), "amount"),
        ("writeoff", {"amount": "300.01"}, write_off("300.01"), "amount"),
        ("garnishment", {"amount": "-5"}, garnishment("-5"), "amount"),
        ("garnishment", {"amount": "10.005"}, garnishment("10.005"), "amount"),
        ("expense", {"amount": "10.005"}, expense("10.005"), "amount"),
    ]
    cases = [
        {"form": form, "values": values, "response": _answer(r)}
        for form, values, r, _box in plan
    ]
    got = _probe(cases)
    for (form, values, r, box), case, seen in zip(plan, cases, got):
        body = case["response"]["body"]
        detail = body["detail"]
        if isinstance(detail, list):
            # the sentences about the box; the toast has them all
            sentence = " ".join(
                d["message"]
                for d in detail
                if d["loc"][-1] == box and len(d["loc"]) == 2
            )
            toast = " ".join(d["message"] for d in detail)
        else:
            sentence = toast = detail
        assert r.status_code in (400, 422), r.text
        # the server's sentence, word for word, under the box and in the toast
        assert seen["lines"] == 1, (form, seen)
        assert seen["said"]["text"] == sentence, (form, seen)
        assert seen["said"]["role"] == "alert"
        assert seen["said"]["under"] == box
        assert "var(--danger)" in seen["said"]["style"]
        assert seen["toasts"] == [[toast, "error"]], (form, seen)
        # the box is marked, described by the sentence and has the keyboard
        assert seen["invalid"] == [box] and seen["described"] == [True]
        assert seen["focused"] == box
        # the figure went to the server as typed, the form stays open as typed
        assert seen["posted"][-1][2]["amount"] == float(values["amount"])
        assert seen["closed"] is False
        assert values["amount"] in seen["values"]
        # typing in another field leaves it; typing in the box takes it away
        assert seen["kept"] == 1
        assert seen["cleared"] == {"lines": 0, "invalid": [], "described": []}
    # the sentences themselves
    said = [s["said"]["text"] for s in got]
    assert said[0] == "A payment amount is in whole cents; 10.005 isn't."
    assert said[1].startswith("Payment amount must be positive")
    assert said[2] == "A write-off is in whole cents; 10.005 isn't."
    assert said[3] == "Write-off must be between 0 and the open balance"
    assert said[4] == "A garnishment amount can't be negative."
    assert said[6] == "The amount paid is in whole cents; 10.005 isn't."


@requires_node
def test_a_sentence_about_no_one_box_goes_on_the_forms_own_line():
    # a 422 about a line of the expense (its loc has the line's number): on
    # the form's line above Save, the line's own box left alone
    detail = [
        {
            "loc": ["body", "lines", 0, "amount"],
            "msg": "x",
            "message": "Line 1: The amount is in whole cents; 10.005 isn't.",
        }
    ]
    got = _probe(
        [
            {
                "form": "expense",
                "values": {"amount": "10.005"},
                "response": {"status": 422, "body": {"detail": detail}},
            },
            # a 400 the form does not name stays a toast
            {
                "form": "payment",
                "values": {"amount": "10"},
                "response": {
                    "status": 400,
                    "body": {"detail": "Pick the account the discount posts to."},
                },
            },
        ]
    )
    line, toast_only = got
    assert line["said"]["text"] == detail[0]["message"]
    assert line["said"]["under"] == "form" and line["said"]["before_actions"]
    assert line["invalid"] == [] and line["focused"] is None
    assert toast_only["lines"] == 0 and toast_only["invalid"] == []
    assert toast_only["toasts"] == [
        ["Pick the account the discount posts to.", "error"]
    ]


@requires_node
def test_the_forms_own_checks_say_their_sentence_at_the_box():
    # a minus payment is refused before it is sent, in the server's words,
    # not the Apply amounts' sentence it used to fall into; an expense line
    # at zero (a lone line takes the amount paid) is said at its box
    pay, exp = _probe(
        [
            {
                "form": "payment",
                "values": {"amount": "-5"},
                "response": {"status": 200, "body": {}},
            },
            {
                "form": "expense",
                "values": {"amount": "0"},
                "response": {"status": 200, "body": {}},
            },
        ]
    )
    said = "Payment amount must be positive; use a credit memo for refunds"
    assert pay["posted"] == [] and pay["toasts"] == [[said, "error"]]
    assert pay["said"]["text"] == said and pay["said"]["under"] == "amount"
    assert pay["invalid"] == ["amount"] and pay["focused"] == "amount"
    said = "Every line needs an amount above 0.00; remove a line that is not used."
    assert exp["posted"] == [] and exp["toasts"] == [[said, "error"]]
    assert exp["said"]["text"] == said
    assert exp["invalid"] == ["line-amt money"] and exp["focused"] == "line-amt money"


@requires_node
def test_a_blank_required_amount_is_said_in_the_servers_words():
    got = _probe(
        [
            {
                "form": "payment",
                "values": {"amount": ""},
                "invalid": "amount",
                "response": {"status": 200, "body": {}},
            },
            {
                "form": "writeoff",
                "values": {"amount": ""},
                "invalid": "amount",
                "response": {"status": 200, "body": {}},
            },
            {
                "form": "expense",
                "values": {"amount": ""},
                "invalid": "amount",
                "response": {"status": 200, "body": {}},
            },
        ]
    )
    for seen, sentence in zip(
        got, ["Amount is required.", "Amount is required.", "Amount Paid is required."]
    ):
        # the browser's own bubble is not shown; the app's sentence is
        assert seen["prevented"] is True
        assert seen["posted"] == []
        assert seen["said"]["text"] == sentence and seen["said"]["under"] == "amount"
        assert seen["toasts"] == [[sentence, "error"]]
        assert seen["invalid"] == ["amount"] and seen["focused"] == "amount"
        assert seen["cleared"] == {"lines": 0, "invalid": [], "described": []}


def test_the_blank_sentence_is_the_servers_own():
    from app.services.validation_messages import plain_message

    assert plain_message({"type": "missing", "loc": ["body", "amount"]}) == (
        "Amount is required."
    )
    assert plain_message({"type": "decimal_parsing", "loc": ["body", "amount"]}) == (
        "Amount must be a number."
    )
    src = (JS / "utils.js").read_text(encoding="utf-8")
    assert "`${name} is required.`" in src and "`${name} must be a number.`" in src


# ---------------------------------------------------------------------------
# The markup: no amount box carries the browser's limits any more
# ---------------------------------------------------------------------------

# The forms whose amount boxes are the app's amount box, marked for the
# shared refusal, by the handler their <form> saves with.
AMOUNT_FORMS = {
    "banking.js": [
        "BankingPage.saveAccount(event)",
        "BankingPage.submitPayout(event,",
        "BankingPage.saveEntry(event,",
        "BankingPage.saveTransfer(event)",
        "BankingPage.createReconciliation(event,",
        "BankingPage.saveStatement(event,",
        "BankingPage.submitFeedPay(event)",
    ],
    "batch_payments.js": ["BatchPaymentsPage.save(event)"],
    "customer_refunds.js": ["CustomerRefunds.save(event,"],
    "returned_checks.js": ["ReturnedChecks.save(event,"],
    "benefits.js": [
        "BenefitsPage.saveCode(event,",
        "BenefitsPage.saveRate(event,",
        "BenefitsPage.saveEnrollment(event",
    ],
    "earnings_types.js": ["EarningsTypesPage.save(event"],
    "billing_schedule.js": ["BillingSchedulePage.save(event)"],
    "bills.js": [
        "BillsPage.saveTakeDiscount(event,",
        "BillsPage.save(event,",
        "BillsPage.savePay(event)",
    ],
    "bill_quick_entry.js": ["BillQuickEntry.save(event)"],
    "brokerage.js": [
        "BrokeragePage.saveDeal(event, ${d.id",
        "BrokeragePage.saveAgent(event,",
        "BrokeragePage.saveCharge(event,",
        "BrokeragePage.savePlan(event,",
        "BrokeragePage.saveTrust(event,",
        "BrokeragePage.saveHeld(event,",
        "BrokeragePage.saveTrustDetails(event,",
        "BrokeragePage.saveOwn(event,",
    ],
    "in_kind.js": ["InKindPage.save(event)"],
    "memorized.js": [
        "MemorizedPage.saveBill(event,",
        "MemorizedPage.saveJournal(event,",
    ],
    "cc_charges.js": ["CCChargesPage.save(event)"],
    "customers.js": ["CustomersPage.save(event,"],
    "deductions.js": ["DeductionsPage.saveGarnishment(event)"],
    "employees.js": ["EmployeesPage.save(event,", "EmployeesPage.saveOpening(event,"],
    "expenses.js": ["ExpensesPage.save(event)"],
    "fixed_assets.js": [
        "FixedAssetsPage.saveAsset(event)",
        "FixedAssetsPage.dispose(event,",
    ],
    "invoices.js": ["InvoicesPage.saveWriteOff(event,"],
    "job_costs.js": ["JobCostsPage.saveAllocate(event)"],
    # lien waivers and notices received (#1569)
    "lien_papers.js": ["LienPapers.saveWaiver(event,", "LienPapers.saveNotice(event,"],
    "jobs.js": [
        "JobsPage.saveContract(event)",
        "JobsPage.coReturnAllowanceSubmit(event,",
        "JobsPage.paSave(event,",
        "JobsPage.paSaveDeposit(event)",
        "JobsPage.save(event,",
    ],
    "journal.js": ["JournalPage.save(event)"],
    "nonprofit.js": ["ReleasesPage.save(event)"],
    "payments.js": [
        "PaymentsPage.saveTakeDiscount(event,",
        "PaymentsPage.save(event)",
        "PaymentsPage.saveApplyCredit(event,",
    ],
    "sales_receipts.js": ["SalesReceiptsPage.save(event)"],
    "settings.js": ["SettingsPage.submitProviderPayout(event,"],
    "tax.js": ["TaxPage.submitPaySalesTax(event)"],
}

# Every number box that still has step="0.01", or a money box that still has
# min, max or a step of its own, by a marker unique to its tag, with the
# reason it is left. A new one fails the test until it is the app's amount
# box or is added here with its reason.
LEFT = {
    # not money: percents, hours, weights, offsets, a burden
    ("benefits.js", 'name="rate_employer_match_limit_pct"'): "a percent of gross",
    ("benefits.js", 'name="employer_match_limit_pct"'): "a percent of gross",
    ("employees.js", 'name="burden_pct"'): "a percent",
    ("local_tax.js", 'name="local_tax_rate"'): "a percent",
    ("earnings_types.js", 'class="pr-earn-hours"'): "hours",
    ("jobs.js", 'id="c-ret"'): "a percent",
    ("jobs.js", 'id="pa-pct"'): "a percent",
    ("purchase_orders.js", 'name="retainage_pct"'): "a percent",
    ("settings.js", 'name="late_fee_rate"'): "a percent",
    ("settings.js", 'name="discount_percent"'): "a percent",
    ("settings.js", 'class="ct-burden"'): "a percent",
    ("job_costs.js", 'class="jc-qty"'): "a quantity",
    ("app.js", 'class="line-qty"'): "a quantity",
    ("in_kind.js", 'class="ik-qty"'): "a quantity",
    ("job_costs.js", 'class="alloc-weight"'): "a weight",
    ("nonprofit.js", 'class="tg-weight"'): "a weight",
    ("time_entries.js", 'name="regular_hours"'): "hours",
    ("time_entries.js", 'name="overtime_hours"'): "hours",
    ("time_entries.js", 'name="doubletime_hours"'): "hours",
    ("pto.js", 'name="accrual_rate"'): "hours per hour worked",
    ("pto.js", 'name="max_balance"'): "hours",
    ("pto.js", 'name="max_carryover"'): "hours",
    ("pto.js", 'name="balance"'): "hours",
    ("settings.js", 'name="check_nudge_x_in"'): "a print offset in inches",
    ("settings.js", 'name="check_nudge_y_in"'): "a print offset in inches",
    ("settings.js", 'data-check-field="${key}"'): "a check field's print offset",
    (
        "settings.js",
        'data-slip-field="${key}"',
    ): "a deposit slip field's print position",
    ("settings.js", 'name="deposit_slip_nudge_x_in"'): "a print offset in inches",
    ("settings.js", 'name="deposit_slip_nudge_y_in"'): "a print offset in inches",
    ("settings.js", 'id="deposit-slip-lines-spacing"'): "a print spacing in inches",
    ("settings.js", 'id="deposit-slip-office-x"'): "a print offset in inches",
    ("settings.js", 'id="deposit-slip-office-y"'): "a print offset in inches",
    # a line's rate or unit cost: a price per unit kept to four places, its
    # sign decided by the line's item; not an amount
    ("app.js", 'class="line-rate money"'): "a line's rate",
    ("bills.js", 'class="line-rate money"'): "a line's rate",
    ("credit_memos.js", 'class="line-rate money"'): "a line's rate",
    ("estimates.js", 'class="line-rate money"'): "a line's rate",
    ("estimates.js", 'class="line-unit-cost money"'): "a line's unit cost",
    ("invoices.js", 'class="line-rate money"'): "a line's rate",
    ("purchase_orders.js", 'class="line-rate money"'): "a line's rate",
    ("recurring.js", 'class="line-rate money"'): "a line's rate",
    ("sales_receipts.js", 'class="line-rate money"'): "a line's rate",
    ("vendor_credits.js", 'class="line-rate money"'): "a line's rate",
    # money saved by a plain button or a row's own keys: the browser never
    # stops them, and their refusal is a toast
    ("budgets.js", 'class="budget-cell"'): "saved by a button",
    ("jobs.js", 'class="bud-cost"'): "saved by a button",
    ("jobs.js", 'class="bud-rev"'): "saved by a button",
    ("opening_balances.js", 'class="ob-amount"'): "saved by a button",
    ("settings.js", 'id="new-eq-rate"'): "added by a button",
    ("banking.js", 'id="qe-out"'): "the register's quick row, saved by its keys",
    ("banking.js", 'id="qe-in"'): "the register's quick row, saved by its keys",
    ("reports.js", 'class="ctcf-input"'): "saved by a button",
    ("reports.js", 'id="write-off-under"'): "a report's filter, read by a button",
    ("reports.js", 'id="pc-min"'): "a report's filter",
    ("banking.js", 'id="payout-fee"'): "read-only: figured from the gross",
    # the amount boxes in a table's rows (a bill's lines, a payment's Apply
    # column) are the app's amount boxes since the follow-up: their forms
    # refuse a figure finer than a cent at the box before adding the rows up
    # (tests/test_amount_rows_1442.py)
}


def _number_boxes(text):
    """Every <input> tag with type="number" in a page script or template."""
    for m in re.finditer(r"<input\b", text):
        i, depth = m.start(), 0
        while i < len(text):
            if text.startswith("${", i):
                depth += 1
                i += 2
                continue
            if text[i] == "}" and depth:
                depth -= 1
            if text[i] == ">" and not depth:
                break
            i += 1
        tag = text[m.start() : i + 1]
        if 'type="number"' in tag:
            yield m.start(), tag


def _left(name, text, at, tag):
    """The LEFT entry this box is, by a marker in its tag."""
    for (file, marker), why in LEFT.items():
        if file == name and marker in tag:
            return why
    return None


def test_no_amount_box_carries_the_browsers_limits():
    """A box with step="0.01", or a money box with min, max or its own step,
    is one this test knows and has a reason for; any other fails."""
    unknown = []
    for path in sorted(JS.glob("*.js")):
        if path.name in ("chart.umd.js",):
            continue
        text = path.read_text(encoding="utf-8")
        for at, tag in _number_boxes(text):
            money = re.search(r'class="[^"]*\bmoney\b', tag) is not None
            limited = re.search(r'\s(min|max)="', tag) is not None or (
                'step="any"' not in tag
            )
            if 'step="0.01"' in tag or (money and limited):
                if not _left(path.name, text, at, tag):
                    unknown.append(f"{path.name}: {tag[:140]}")
    assert unknown == []


def test_the_amount_forms_are_marked_and_their_boxes_are_amount_boxes():
    for name, handlers in AMOUNT_FORMS.items():
        text = (JS / name).read_text(encoding="utf-8")
        for handler in handlers:
            at = text.index(f'onsubmit="{handler}')
            start = text.rindex("<form", 0, at)
            form_tag = text[start : text.index(">", at) + 1]
            assert form_tag.endswith(" data-amount-form>"), (name, form_tag)
            # the save hands its refusal to the shared helper
            save = handler.split("(")[0].split(".")[1]
            body = text[text.index(f"    async {save}(") :]
            body = body[: body.index("\n    },")]
            assert "AmountProblem.show(" in body, (name, save)


FIXED = [
    ("banking.js", 'name="opening_balance"'),
    ("banking.js", 'id="payout-gross"'),
    ("banking.js", 'name="statement_balance"'),
    ("bills.js", 'id="take-bill-discount-amount"'),
    ("payments.js", 'id="take-discount-amount"'),
    ("payments.js", 'oninput="PaymentsPage._autoApply()"'),
    ("cc_charges.js", 'name="amount"'),
    ("customers.js", 'name="credit_limit"'),
    ("deductions.js", 'name="amount"'),
    ("employees.js", 'name="pay_rate"'),
    ("employees.js", 'name="cost_rate"'),
    ("employees.js", 'name="state_extra_withholding"'),
    ("employees.js", 'name="dependents_amount"'),
    ("employees.js", 'name="other_income_annual"'),
    ("employees.js", 'name="deductions_annual"'),
    ("employees.js", 'name="extra_withholding"'),
    ("expenses.js", 'oninput="ExpensesPage.amountChanged()"'),
    ("expenses.js", 'class="line-amt money"'),
    ("fixed_assets.js", 'name="purchase_price"'),
    ("fixed_assets.js", 'name="salvage_value"'),
    ("fixed_assets.js", 'name="proceeds"'),
    ("job_costs.js", 'name="amount"'),
    ("jobs.js", 'name="contract_amount"'),
    ("jobs.js", 'name="fee_amount"'),
    ("jobs.js", 'name="cap_amount"'),
    ("jobs.js", 'name="contingency_amount"'),
    ("jobs.js", 'id="co-return-amount"'),
    ("jobs.js", 'id="pa-release"'),
    ("jobs.js", 'id="pa-deposit"'),
    ("nonprofit.js", 'name="amount"'),
    ("sales_receipts.js", 'name="fair_value_amount"'),
    ("settings.js", 'id="pp-net"'),
    ("settings.js", 'id="pp-fee"'),
    ("tax.js", 'name="amount"'),
    ("benefits.js", 'cap"'),
    ("benefits.js", 'name="wage_base_ceiling"'),
    ("benefits.js", 'name="balance_remaining"'),
    ("earnings_types.js", 'name="flat_amount"'),
    ("earnings_types.js", 'class="money pr-earn-amount"'),
    ("journal.js", 'class="je-debit money"'),
    ("journal.js", 'class="je-credit money"'),
    ("batch_payments.js", 'class="batch-amt money"'),
    ("brokerage.js", 'name="price"'),
    ("brokerage.js", 'name="commission_amount"'),
    ("brokerage.js", 'name="commission_from_trust"'),
    ("brokerage.js", 'id="brk-trust-amount"'),
    ("brokerage.js", 'id="brk-held-amount"'),
    ("brokerage.js", 'id="brk-td-minimum"'),
    ("brokerage.js", 'id="brk-own-amount"'),
    ("brokerage.js", 'data-field="charges_limit"'),
    ("brokerage.js", 'name="opening_commission"'),
    ("brokerage.js", 'name="opening_company_share"'),
    ("brokerage.js", 'id="brk-charge-amount"'),
    ("brokerage.js", 'name="cap_amount"'),
    ("brokerage.js", 'data-field="threshold"'),
    ("billing_schedule.js", 'id="bs-total"'),
    ("lien_papers.js", 'id="lw-amount"'),
    ("lien_papers.js", 'id="ln-amount"'),
    ("leases.js", 'name="monthly_rent"'),
    ("leases.js", 'name="monthly_recoveries"'),
    ("leases.js", 'name="security_deposit"'),
    ("leases.js", 'name="step_rent"'),
]


@pytest.mark.parametrize("name,marker", FIXED)
def test_each_fixed_box_is_the_apps_amount_box(name, marker):
    text = (JS / name).read_text(encoding="utf-8")
    tags = [t for _at, t in _number_boxes(text) if marker in t]
    assert tags, marker
    for tag in tags:
        assert re.search(r'class="[^"]*\bmoney\b', tag), tag
        assert 'step="any"' in tag, tag
        assert not re.search(r'\s(min|max)="', tag), tag
        # the 422's field finds it: by name, or by data-field
        assert (
            re.search(r'\s(name|data-field)="', tag)
            or "je-" in tag
            or "batch-amt" in tag
            or "line-amt" in tag
        ), tag


def test_the_boxes_without_a_name_are_found_by_the_field_the_server_names():
    pairs = [
        ("banking.js", 'id="payout-gross"', 'data-field="gross"'),
        ("jobs.js", 'id="co-return-amount"', 'data-field="amount"'),
        ("jobs.js", 'id="pa-release"', 'data-field="release_retainage"'),
        ("jobs.js", 'id="pa-deposit"', 'data-field="deposit_applied"'),
        ("settings.js", 'id="pp-net"', 'data-field="net"'),
        ("settings.js", 'id="pp-fee"', 'data-field="fee"'),
        ("billing_schedule.js", 'id="bs-total"', 'data-field="total_amount"'),
        ("benefits.js", 'name="rate_per_period_cap"', 'data-field="per_period_cap"'),
    ]
    for name, marker, field in pairs:
        text = (JS / name).read_text(encoding="utf-8")
        tag = next(t for _at, t in _number_boxes(text) if marker in t)
        assert field in tag, tag


def test_the_forms_send_the_figure_as_typed():
    """A form that rounded the figure to cents before sending it would turn
    the refusal into a silent rounding once the box stopped refusing it."""
    payments = (JS / "payments.js").read_text(encoding="utf-8")
    bills = (JS / "bills.js").read_text(encoding="utf-8")
    banking = (JS / "banking.js").read_text(encoding="utf-8")
    settings = (JS / "settings.js").read_text(encoding="utf-8")
    for src in (payments, bills):
        assert "discount: parseFloat(form.discount.value) || 0," in src
        assert "Math.round((parseFloat(form.discount.value)" not in src
    assert "gross: String(gross)," in banking
    # a provider payout's net and fee are kept to the cent by the route
    # itself (it rounds a figure finer than a cent, as it always has)
    assert "net: net.toFixed(2)," in settings and "fee: fee.toFixed(2)," in settings


def test_the_templates_have_no_amount_box_on_the_apps_forms():
    # the employee portal's own pages post a plain HTML form to the portal,
    # not the app's API, and open in the system browser, not the desktop
    # window: their boxes keep the browser's check (named in #1442's PR)
    for path in TEMPLATES.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        for _at, tag in _number_boxes(text):
            assert path.parent.name == "portal", (path, tag)
