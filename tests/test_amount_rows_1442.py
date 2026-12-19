"""The amount boxes in a table's rows say SlowBooks Pro's own sentence (#1442).

The first round of #1442 (tests/test_amount_boxes_1442.py) made every amount
box on a form saved by submit the app's amount box, and left the boxes in
the rows of a table for a follow-up: a bill's lines, Bill Quick Entry's, the
Apply and Discount columns of Record Payment and Pay Bills, the Apply Credit
dialogs, a deposit's other lines, an in-kind gift's fair values, a register
entry's split lines, a statement line's Receive payment / Pay bills, the
schedule of values, a pay application's lines, a purchase order's To Bill
and retainage release, an employee's opening year-to-date figures and an
asset's depreciation already taken. Their forms add the rows up in cents
before sending them, so with the browser's step gone a figure finer than a
cent would have been rounded there, not refused.

Each of those boxes is now the app's amount box (class "money", step="any",
no min or max), and its save hands the row boxes to the shared
AmountProblem.rows (utils.js) before its own sums: the first figure finer
than a cent, or a minus where the rows take none, is said at that box, in
the server's words, on the form's own line, with the box marked invalid,
described by the sentence and given the keyboard; nothing is sent. The
server refuses the same figures in a sentence too, where it used to round
them (a bill line, a deposit's other line, an in-kind fair value, a split
line, a statement line's amounts applied, a pay application's lines, a
purchase order's This period and release, the opening year-to-date figures
and depreciation already taken)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_amount_boxes_1442 import (
    JS,
    _construction,
    _number_boxes,
    _rows,
    _said,
)
from tests.test_release_retainage_date_1227 import _sent_po, _vendor

ROOT = Path(__file__).resolve().parent.parent

requires_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed"
)


# ---------------------------------------------------------------------------
# Server truth: a row's figure finer than a cent is refused, not rounded
# ---------------------------------------------------------------------------


def _cases(S, a, extra):
    """(what, method, path, body for a value, [(value, sentence)])"""
    feed, po, pay_app = extra["feed"], S["po"], extra["pay_app"]
    return [
        (
            "a bill's line",
            "post",
            "/api/bills",
            lambda v: {
                "vendor_id": S["vendor"],
                "date": "2026-09-08",
                "lines": [{"account_id": a["5000"], "amount": v}],
            },
            [("10.005", "The amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a memorized bill's line",
            "post",
            "/api/memorized",
            lambda v: {
                "kind": "bill",
                "name": "Flour every month",
                "frequency": "monthly",
                "start_date": "2026-10-01",
                "vendor_id": S["vendor"],
                "lines": [{"account_id": a["5000"], "amount": v}],
            },
            [("10.005", "The amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a payment's Apply amount",
            "post",
            "/api/payments",
            lambda v: {
                "customer_id": S["customer"],
                "date": "2026-09-20",
                "amount": 20,
                "allocations": [{"invoice_id": S["partial"], "amount": v}],
            },
            [
                ("10.005", "An allocation amount is in whole cents; 10.005 isn't."),
                ("-5", "Allocation amounts must be positive"),
            ],
        ),
        (
            "a payment's discount",
            "post",
            "/api/payments",
            lambda v: {
                "customer_id": S["customer"],
                "date": "2026-09-20",
                "amount": 10,
                "allocations": [
                    {"invoice_id": S["partial"], "amount": 10, "discount": v}
                ],
                "discount_account_id": a["6000"],
            },
            [("1.005", "A discount is in whole cents; 1.005 isn't.")],
        ),
        (
            "a credit memo applied",
            "post",
            f"/api/credit-memos/{S['memo']}/apply",
            lambda v: {"invoice_id": S["invoice2"], "amount": v},
            [("10.005", "An applied amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a vendor credit applied",
            "post",
            f"/api/vendor-credits/{S['vendor_credit']}/apply",
            lambda v: {"bill_id": S["bill"], "amount": v},
            [("10.005", "An applied amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a bill payment's amount",
            "post",
            "/api/bill-payments",
            lambda v: {
                "vendor_id": S["vendor"],
                "date": "2026-09-09",
                "amount": 20,
                "allocations": [{"bill_id": S["bill"], "amount": v}],
            },
            [("10.005", "An allocation amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a deposit's other line",
            "post",
            "/api/deposits",
            lambda v: {
                "deposit_to_account_id": a["1000"],
                "date": "2026-09-22",
                "total": "10.01",
                "line_ids": [],
                "other_lines": [{"account_id": a["6000"], "amount": v}],
            },
            [
                ("10.005", "The amount is in whole cents; 10.005 isn't."),
                ("-5", "enter the amount that came in (more than $0.00)"),
            ],
        ),
        (
            "an edited deposit's other line",
            "put",
            f"/api/deposits/{S['deposit']}",
            lambda v: {"other_lines": [{"account_id": a["6000"], "amount": v}]},
            [("10.005", "The amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "an in-kind gift's fair value",
            "post",
            "/api/in-kind-gifts",
            lambda v: {
                "customer_id": S["customer"],
                "date": "2026-09-22",
                "lines": [
                    {
                        "description": "Oven mitts",
                        "quantity": 1,
                        "fair_value": v,
                        "debit_account_id": a["6000"],
                    }
                ],
            },
            [
                ("10.005", "A fair value is in whole cents; 10.005 isn't."),
                ("-5", "fair value cannot be negative"),
            ],
        ),
        (
            "a register entry's split line",
            "post",
            "/api/banking/transactions",
            lambda v: {
                "account_id": a["1000"],
                "date": "2026-09-01",
                "amount": "20",
                "category_account_id": a["6000"],
                "splits": [
                    {"category_account_id": a["6000"], "amount": v},
                    {"category_account_id": a["5000"], "amount": "9.995"},
                ],
            },
            [("10.005", "A split line's amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a statement line's Receive payment",
            "post",
            f"/api/banking/transactions/{feed}/receive-payment",
            lambda v: {
                "customer_id": S["customer"],
                "allocations": [{"invoice_id": S["partial"], "amount": v}],
            },
            [("10.005", "An amount applied is in whole cents; 10.005 isn't.")],
        ),
        (
            "a statement line's Pay bills",
            "post",
            f"/api/banking/transactions/{feed}/pay-bills",
            lambda v: {
                "vendor_id": S["vendor"],
                "allocations": [{"bill_id": S["bill"], "amount": v}],
            },
            [("10.005", "An amount applied is in whole cents; 10.005 isn't.")],
        ),
        (
            "a schedule of values line",
            "put",
            f"/api/jobs/{S['job']}/sov",
            lambda v: {
                "lines": [{"description": "Base", "kind": "work", "scheduled_value": v}]
            },
            [("10.005", "A scheduled value is in whole cents; 10.005 isn't.")],
        ),
        (
            "a pay application's This period",
            "put",
            f"/api/pay-applications/{pay_app}",
            lambda v: {
                "lines": [{"sov_line_id": extra["allowance"], "this_period": v}]
            },
            [("10.005", "This period's amount is in whole cents; 10.005 isn't.")],
        ),
        (
            "a pay application's Stored",
            "put",
            f"/api/pay-applications/{pay_app}",
            lambda v: {"lines": [{"sov_line_id": extra["allowance"], "stored": v}]},
            [("10.005", "Stored materials is in whole cents; 10.005 isn't.")],
        ),
        (
            "a purchase order's This period",
            "post",
            f"/api/purchase-orders/{po}/convert-to-bill",
            lambda v: {"lines": [{"line_id": extra["po_line"], "amount": v}]},
            [
                ("10.005", "This period's amount is in whole cents; 10.005 isn't."),
                ("-5", "cannot be negative"),
            ],
        ),
        (
            "a retainage release",
            "post",
            f"/api/purchase-orders/{po}/release-retainage",
            lambda v: {"amount": v, "date": "2026-09-30"},
            [("10.005", "A release is in whole cents; 10.005 isn't.")],
        ),
        *[
            (
                f"an opening year-to-date {field}",
                "put",
                f"/api/employees/{S['employee2']}/opening-ytd",
                body,
                [("10.005", f"{label} is in whole cents; 10.005 isn't.")],
            )
            for field, label, body in [
                (
                    "gross",
                    "Gross",
                    lambda v: {
                        "year": 2026,
                        "as_of": "2026-03-31",
                        "quarters": [{"quarter": 1, "gross": v}],
                    },
                ),
                (
                    "state wages",
                    "State wages",
                    lambda v: {
                        "year": 2026,
                        "as_of": "2026-03-31",
                        "quarters": [
                            {"quarter": 1, "states": [{"state": "IL", "wages": v}]}
                        ],
                    },
                ),
                (
                    "benefit",
                    "A benefit's employee amount",
                    lambda v: {
                        "year": 2026,
                        "as_of": "2026-03-31",
                        "benefits": [
                            {
                                "benefit_code_id": S["benefit_code"],
                                "employee_amount": v,
                            }
                        ],
                    },
                ),
            ]
        ],
        (
            "an opening year-to-date figure below zero",
            "put",
            f"/api/employees/{S['employee2']}/opening-ytd",
            lambda v: {
                "year": 2026,
                "as_of": "2026-03-31",
                "quarters": [{"quarter": 1, "gross": v}],
            },
            [("-5", "Q1 gross cannot be negative")],
        ),
        (
            "an asset's depreciation already taken",
            "post",
            "/api/fixed-assets",
            lambda v: {
                "name": "Deck oven",
                "asset_type_id": S["asset_type"],
                "purchase_date": "2025-01-01",
                "purchase_price": "1000",
                "acquisition": {
                    "method": "opening_balance",
                    "as_of": "2026-01-01",
                    "accumulated_depreciation": v,
                },
            },
            [
                (
                    "10.005",
                    "Depreciation already taken is in whole cents; 10.005 isn't.",
                ),
                ("-5", "Depreciation already taken must be between $0.00"),
            ],
        ),
    ]


def test_the_server_refuses_a_row_figure_finer_than_a_cent_and_saves_nothing(
    client, books, seed_accounts, db_session
):
    S = books
    a = {n: x.id for n, x in seed_accounts.items()}
    allowance, pay_app = _construction(client, db_session, S, a)
    po_line = client.get(f"/api/purchase-orders/{S['po']}").json()["lines"][0]["id"]
    extra = {
        "feed": S["feed_line"],
        "allowance": allowance,
        "pay_app": pay_app,
        "po_line": po_line,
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
    assert len(refused) == 28


def test_the_rows_figures_in_whole_cents_still_save(
    client, books, seed_accounts, db_session
):
    S = books
    a = {n: x.id for n, x in seed_accounts.items()}
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": S["vendor"],
            "date": "2026-09-08",
            "lines": [{"account_id": a["5000"], "amount": 10.1}],
        },
    )
    assert r.status_code == 201, r.text
    assert float(r.json()["total"]) == 10.1
    r = client.post(
        "/api/deposits",
        json={
            "deposit_to_account_id": a["1000"],
            "date": "2026-09-22",
            "total": "10.01",
            "line_ids": [],
            "other_lines": [{"account_id": a["6000"], "amount": "10.01"}],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 10.01
    r = client.post(
        "/api/in-kind-gifts",
        json={
            "customer_id": S["customer"],
            "date": "2026-09-22",
            "lines": [
                {
                    "description": "Oven mitts",
                    "quantity": 3,
                    "fair_value": "3.35",
                    "debit_account_id": a["6000"],
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["total"] == "10.05"
    r = client.post(
        "/api/banking/transactions",
        json={
            "account_id": a["1000"],
            "date": "2026-09-01",
            "amount": "-20",
            "category_account_id": a["6000"],
            "splits": [
                {"category_account_id": a["6000"], "amount": "-10.01"},
                {"category_account_id": a["5000"], "amount": "-9.99"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    r = client.put(
        f"/api/employees/{S['employee2']}/opening-ytd",
        json={
            "year": 2026,
            "as_of": "2026-03-31",
            "quarters": [{"quarter": 1, "gross": "1000.10", "net": "800.10"}],
        },
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/fixed-assets",
        json={
            "name": "Deck oven",
            "asset_type_id": S["asset_type"],
            "purchase_date": "2025-01-01",
            "purchase_price": "1000",
            "acquisition": {
                "method": "opening_balance",
                "as_of": "2026-01-01",
                "accumulated_depreciation": "100.10",
            },
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["accumulated_depreciation"] == 100.1
    # a subcontract billed this period, then part of its retainage released
    from datetime import date

    v = _vendor(client, db_session)
    po = _sent_po(client, v["id"], date(2026, 5, 1))
    r = client.post(
        f"/api/purchase-orders/{po['id']}/convert-to-bill",
        json={"lines": [{"line_id": po["lines"][0]["id"], "amount": "4000.10"}]},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/purchase-orders/{po['id']}/release-retainage",
        json={"amount": "200.01"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 200.01


# ---------------------------------------------------------------------------
# The markup: each row box is the app's amount box
# ---------------------------------------------------------------------------

# Every amount box in a table's rows (and the two lone boxes of a dialog of
# rows), by a marker unique to its tag.
ROW_BOXES = [
    ("banking.js", 'class="feed-pay-amount money"'),
    ("banking.js", 'class="split-amt money"'),
    ("bill_quick_entry.js", 'class="line-amt money"'),
    ("bills.js", 'class="line-amt money"'),
    ("bills.js", 'class="pay-discount money"'),
    ("bills.js", 'class="pay-amount money"'),
    ("credit_memos.js", 'class="apply-amt money"'),
    ("deposits.js", 'class="dep-other-amount money"'),
    ("employees.js", 'data-k="${k}"'),
    ("fixed_assets.js", 'name="acq_taken"'),
    ("in_kind.js", 'class="ik-fv money"'),
    ("invoices.js", 'class="credit-take money"'),
    ("invoices.js", 'class="jc-now money"'),
    ("jobs.js", 'class="sov-value money"'),
    ("jobs.js", 'class="pa-tp money"'),
    ("jobs.js", 'class="pa-st money"'),
    ("payments.js", 'class="alloc-discount money"'),
    ("payments.js", 'class="alloc-amount money"'),
    ("payments.js", 'class="credit-alloc money"'),
    ("purchase_orders.js", 'id="po-ret-amount"'),
    ("purchase_orders.js", 'class="po-conv-amount money"'),
    ("vendor_credits.js", 'class="vc-apply-amt money"'),
]


@pytest.mark.parametrize("name,marker", ROW_BOXES)
def test_each_row_box_is_the_apps_amount_box(name, marker):
    text = (JS / name).read_text(encoding="utf-8")
    tags = [t for _at, t in _number_boxes(text) if marker in t]
    assert tags, marker
    for tag in tags:
        # the calculator tape and the decimal-point preference, and no
        # browser limit of its own to stop the save before the app's sentence
        assert re.search(r'class="[^"]*\bmoney\b', tag), tag
        assert 'step="any"' in tag, tag
        assert not re.search(r'\s(min|max)="', tag), tag


# Each save that sends rows, the row boxes it hands to AmountProblem.rows
# before its own sums, and the host the sentence is said in.
ROW_SAVES = [
    (
        "payments.js",
        "async save(e)",
        ".alloc-discount, #payment-invoices .alloc-amount",
    ),
    ("payments.js", "async saveApplyCredit(", "$$('.credit-alloc')"),
    ("bills.js", "async save(e, id = null)", "#bill-lines .line-amt"),
    ("bills.js", "async savePay(e)", "'.pay-discount, .pay-amount'"),
    ("bill_quick_entry.js", "async save(e)", "#bqe-lines .line-amt"),
    ("memorized.js", "async saveBill(e, id)", "#bill-lines .line-amt"),
    ("deposits.js", "async saveEdit(id)", "#dep-edit-other-rows .dep-other-amount"),
    ("deposits.js", "async makeDeposit()", "#dep-other-rows .dep-other-amount"),
    ("in_kind.js", "async save(e)", "#ik-lines .ik-fv"),
    ("invoices.js", "async saveApplyCredit(e, invoiceId)", "$$('.credit-take')"),
    ("banking.js", "async saveEntry(e, accountId)", "#entry-split-rows .split-amt"),
    ("banking.js", "async submitFeedPay(e)", "AmountProblem.rows(form, boxes)"),
    ("jobs.js", "async saveSov()", "#sov-body .sov-value"),
    ("jobs.js", "paRowsRefused()", "#pa-body .pa-tp, #pa-body .pa-st"),
    (
        "purchase_orders.js",
        "async doConvert(id)",
        "AmountProblem.rows(host, amtInputs)",
    ),
    ("purchase_orders.js", "async doReleaseRetainage(id)", "[amountEl]"),
    ("employees.js", "async saveOpening(e, id)", "input.money[data-k]"),
]


def _body(text, signature):
    start = text.index(f"    {signature}")
    return text[start : text.index("\n    },", start)]


@pytest.mark.parametrize("name,signature,boxes", ROW_SAVES)
def test_each_row_save_refuses_a_bad_figure_at_its_box_before_its_sums(
    name, signature, boxes
):
    body = _body((JS / name).read_text(encoding="utf-8"), signature)
    at = body.index("AmountProblem.rows(")
    end = body.find("\n", at)
    call = body[at : end if end >= 0 else None]
    assert boxes in call, (name, signature, call)
    # before anything is sent
    for send in ("API.post(", "API.put("):
        if send in body:
            assert at < body.index(send), (name, signature)


def test_the_pay_application_checks_its_rows_before_each_save():
    jobs = (JS / "jobs.js").read_text(encoding="utf-8")
    for signature in (
        "async paSave(e, id)",
        "async paSubmit(id)",
        "async paApprove(id)",
    ):
        body = _body(jobs, signature)
        assert "if (JobsPage.paRowsRefused()) return;" in body, signature


def test_the_dialogs_of_rows_saved_by_a_button_are_marked_for_the_sentence():
    # no <form>: the dialog's own wrapper is where the sentence goes, and
    # typing in a box there takes it away (utils.js's input listener)
    for name, wrapper in [
        ("credit_memos.js", "`<div data-amount-form>"),
        ("vendor_credits.js", "`<div data-amount-form>"),
        ("purchase_orders.js", "`<div data-amount-form>"),
        ("purchase_orders.js", '`<div id="po-conv" data-amount-form>'),
        ("deposits.js", '<div id="dep-other" data-write data-amount-form>'),
        ("jobs.js", '<div id="sov-area" data-amount-form>'),
    ]:
        assert wrapper in (JS / name).read_text(encoding="utf-8"), (name, wrapper)
    utils = (JS / "utils.js").read_text(encoding="utf-8")
    assert "e.target.closest('form, [data-amount-form]')" in utils
    # the Apply Credit dialogs' row refusals go through the shared helper
    memos = (JS / "credit_memos.js").read_text(encoding="utf-8")
    assert "if (host) AmountProblem.say(host, input, message);" in memos
    assert memos.count("CreditApply.refuse(input, ") == 2
    # the edit deposit form and the employee opening form are marked forms
    deposits = (JS / "deposits.js").read_text(encoding="utf-8")
    assert 'DepositsPage.saveEdit(${d.id})" data-amount-form>' in deposits


def _attrs(tag):
    """A number box's declared limits: step, min and max, and whether it is
    the app's amount box."""
    got = {k: re.search(rf'\s{k}="([^"]*)"', tag) for k in ("step", "min", "max")}
    return {
        **{k: m.group(1) if m else None for k, m in got.items()},
        "money": bool(re.search(r'class="[^"]*\bmoney\b', tag)),
    }


def test_quick_entrys_qty_and_rate_are_declared_as_the_invoice_forms():
    # Quick Entry's line was the one #1442 missed (#1484): its Qty and Rate
    # were step="0.01", so 10.005 in Rate met the browser's own bubble where
    # the invoice form's Rate takes four places. Now each box carries the
    # invoice form's own step, floor and amount-box class.
    app = dict(_number_boxes((JS / "app.js").read_text(encoding="utf-8")))
    inv = dict(_number_boxes((JS / "invoices.js").read_text(encoding="utf-8")))

    def tag(boxes, marker):
        found = [t for t in boxes.values() if marker in t]
        assert len(found) == 1, (marker, found)
        return found[0]

    qe_qty = tag(app, 'class="line-qty"')
    qe_rate = tag(app, 'class="line-rate money"')
    inv_qty = tag(inv, 'class="line-qty"')
    # the invoice form's floor is lifted for a line already negative or a
    # Discount item; a new line (all Quick Entry draws) has it
    inv_rate = tag(inv, 'class="line-rate money"').replace(
        "${Number(line.rate) < 0 || items.some(i => i.is_discount && "
        "i.id == line.item_id) ? '' : 'min=\"0\" '}",
        'min="0" ',
    )
    assert (
        _attrs(qe_qty)
        == _attrs(inv_qty)
        == {
            "step": "0.0001",
            "min": None,
            "max": None,
            "money": False,
        }
    )
    assert (
        _attrs(qe_rate)
        == _attrs(inv_rate)
        == {
            "step": "0.0001",
            "min": "0",
            "max": None,
            "money": True,
        }
    )
    # and a Discount item picked lifts the floor there as on the invoice
    # form: both fill the line through SalesLines.fillFromItem
    assert "SalesLines.fillFromItem(row, App._qeItems)" in (JS / "app.js").read_text(
        encoding="utf-8"
    )
    # nothing else on the form keeps a browser limit the invoice form lacks:
    # the tax rate is the invoice form's (four places, no floor; the
    # server's sentence answers a minus)
    assert (
        _attrs(tag(app, 'id="qe-tax-rate"'))
        == _attrs(tag(inv, 'name="tax_rate"'))
        == {"step": "0.0001", "min": None, "max": None, "money": False}
    )


# ---------------------------------------------------------------------------
# The forms: the real save (the shared helper's own rules are
# tests/js/amount_rows_1442.test.cjs)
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


@requires_node
def test_record_payment_says_a_bad_apply_figure_at_its_row_and_sends_nothing():
    fine, minus, over, good = _probe(
        [
            {
                "form": "payment_rows",
                "values": {"amount": "20", "alloc": "10.005"},
                "response": {"status": 201, "body": {"id": 5}},
            },
            {
                "form": "payment_rows",
                "values": {"amount": "20", "discount": "-1"},
                "response": {"status": 201, "body": {"id": 5}},
            },
            {
                "form": "payment_rows",
                "values": {"amount": "400", "alloc": "300.01"},
                "response": {"status": 201, "body": {"id": 5}},
            },
            {
                "form": "payment_rows",
                "values": {"amount": "20", "alloc": "10.010"},
                "response": {"status": 201, "body": {"id": 5}},
            },
        ]
    )
    for seen, sentence, box in [
        (fine, "Apply to 1001 is in whole cents; 10.005 isn't.", "alloc-amount money"),
        (minus, "Discount on 1001 can't be negative.", "alloc-discount money"),
        (
            over,
            "Invoice #1001: $300.01 is more than its $300.00 balance. "
            "Nothing was recorded.",
            "alloc-amount money",
        ),
    ]:
        # nothing sent; the sentence on the form's own line above Save, the
        # row's box marked, described by it and given the keyboard
        assert seen["posted"] == [], seen
        assert seen["toasts"] == [[sentence, "error"]]
        assert seen["said"]["text"] == sentence and seen["said"]["role"] == "alert"
        assert seen["said"]["under"] == "form" and seen["said"]["before_actions"]
        assert seen["invalid"] == [box] and seen["described"] == [True]
        assert seen["focused"] == box
        assert seen["closed"] is False
        # typing in another field leaves it; typing in the box takes it away
        assert seen["kept"] == 1
        assert seen["cleared"] == {"lines": 0, "invalid": [], "described": []}
    # whole cents, with a trailing zero, are sent as they always were
    assert good["lines"] == 0 and good["invalid"] == []
    assert good["posted"][0][2]["allocations"] == [
        {"invoice_id": 1001, "amount": 10.01}
    ]
