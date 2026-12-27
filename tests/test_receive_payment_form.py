"""Receive Payment applies what was received, and a payment is not a check.

Explore 2.17.3:
- macbase1 F12: Amount 200 against the customer's only invoice recorded the
  payment with nothing applied; the only cue was a small line saying the
  remainder "will be tracked as a customer credit". Typing the amount now
  fills the Apply column oldest invoice first (the user can change it), and
  money left over is kept as a credit only when the user ticks a box that
  says so. Credits the customer already holds are offered for applying.
- skytech W-M5: Receive Payment listed only sent and partial invoices, so a
  one not marked sent — in A/R all the same — could not be paid on the normal
  screen, while Batch Payments and credit-memo Apply listed it.
- skytech W-M9 / F12: Print Check on a RECEIVED payment printed a check
  payable to the customer for the money they paid us, its stub listing
  "Invoice #1" (the internal id) and not adding up to the check.
"""

import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.contacts import Vendor

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"


def _read(name):
    return (JS / name).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def probe():
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    out = subprocess.run(
        ["node", str(ROOT / "tests" / "js" / "receive_payment_probe.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return {r["name"]: r for r in map(json.loads, out.stdout.splitlines())}


def test_the_early_payment_discount_is_suggested_and_sent(probe):
    """#664: the invoice's terms offer 2% until Sep 30; paid Sep 26, $6.25
    comes off its $312.50 and Apply fills the rest. The other's discount
    date has passed. The save sends each discount and the account."""
    got = probe["discount"]
    assert got["discounts"] == ["6.25", ""]
    assert got["apply"] == ["306.25", "500.00"]
    assert got["accountShown"] is True
    assert "Fully allocated ($806.25)" in got["status"]
    body = probe["discount-save"]["body"]
    assert body["allocations"] == [
        {"invoice_id": 11, "amount": 306.25, "discount": 6.25},
        {"invoice_id": 12, "amount": 500},
    ]
    assert body["discount_account_id"] == 41


def test_no_discount_goes_on_an_invoice_the_payment_does_not_reach(probe):
    """Omarchy B3: both invoices were in their window, the payment covered
    the first, and the save sent the second as {amount: 0, discount: 10},
    which the server refused in a sentence naming neither."""
    got = probe["discount-unreached"]
    assert got["apply"] == ["306.25", ""]
    assert got["discounts"] == ["6.25", ""]
    assert probe["discount-unreached-save"]["body"]["allocations"] == [
        {"invoice_id": 11, "amount": 306.25, "discount": 6.25}
    ]


def test_a_refused_discount_is_asked_and_sent_with_the_override(probe):
    got = probe["discount-override"]
    assert got["asked"] == (
        "Invoice 1001's discount had to be taken by Sep 30, 2026; this payment "
        "is dated Oct 2, 2026.\n\nTake the discount anyway?"
    )
    assert got["sent"] == [False, True]


def test_typing_the_amount_applies_it_oldest_first(probe):
    assert probe["partial"]["apply"] == ["312.30", "87.70"]
    assert probe["partial"]["keepShown"] is False
    # more than is owed: every invoice filled, the rest left over
    assert probe["over"]["apply"] == ["312.30", "500.00"]
    # the user can still change an amount
    assert probe["edited"]["apply"] == ["312.30", "100.00"]
    assert "$487.70 not applied" in probe["edited"]["status"]


def test_an_apply_amount_over_its_balance_is_named_not_fully_allocated(probe):
    # 2.18.0 gate, skytech N5: $400 on a $312.30 invoice and $100 on the
    # next matched a $500 payment, so the status read "Fully allocated"
    # while the browser refused to save the form.
    status = probe["over-balance"]["status"]
    assert "Fully allocated" not in status
    assert "invoice #1001 is more than its balance of $312.30" in status
    assert probe["fully"]["status"] == "Fully allocated ($500.00)."
    # Apply Credit names it the same way
    assert probe["credit-over-balance"]["status"] == (
        "The Apply amount for invoice #1001 is more than its balance of $312.30."
    )
    assert (
        probe["credit-ok"]["status"] == "Applying $412.30; $187.70 stays as a credit."
    )


def test_money_left_over_is_kept_only_when_the_box_is_ticked(probe):
    assert probe["over"]["keepShown"] is True
    assert "Keep the $87.70 not applied as a credit" in probe["over"]["keepText"]
    unticked = probe["save-unticked"]
    assert unticked["posts"] == 0
    assert unticked["toast"][1] == "error"
    assert "tick the box to keep it as a credit" in unticked["toast"][0]
    ticked = probe["save-ticked"]
    assert ticked["posts"] == 1
    assert ticked["body"]["allocations"] == [
        {"invoice_id": 11, "amount": 312.3},
        {"invoice_id": 12, "amount": 500},
    ]
    # the box starts unticked on the form
    form = _read("payments.js")
    assert '<input type="checkbox" id="keep-credit">' in form


def test_unsent_ones_are_listed_oldest_first_and_voids_are_not(probe):
    assert probe["open"]["ids"] == [1, 5, 3]
    js = _read("payments.js")
    load = js[js.index("async loadInvoices(") : js.index("_autoApply() {")]
    assert "status=sent" not in load and "status=partial" not in load
    assert "/invoices?customer_id=${customerId}&open_only=true&billed_to=true`" in load


def test_an_invoice_not_marked_sent_can_be_paid(client, seed_accounts, seed_customer):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-09-01",
            "tax_rate": 0,
            "lines": [{"description": "Sign", "quantity": 1, "rate": 200}],
        },
    )
    inv = r.json()
    assert inv["status"] == "open"
    r = client.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-09-10",
            "amount": 200,
            "allocations": [{"invoice_id": inv["id"], "amount": 200}],
        },
    )
    assert r.status_code == 201, r.text
    assert client.get(f"/api/invoices/{inv['id']}").json()["status"] == "paid"


def test_receive_payment_and_the_customer_page_offer_credits_to_apply():
    js = _read("payments.js")
    load = js[js.index("async loadInvoices(") : js.index("_autoApply() {")]
    assert "/customers/${customerId}/credits" in load
    assert "showApplyCredit(" in js and "/payments/${creditId}/apply" in js
    assert "/credit-memos/${creditId}/apply" in js
    view = js[js.index("async view(id)") : js.index("async void(id")]
    assert "p.unapplied" in view and "showApplyCredit('payment'" in view
    customers = _read("customers.js")
    assert "/customers/${id}/credits" in customers
    assert "PaymentsPage.showApplyCredit(" in customers
    # the Method column read a field the API never sends
    assert "p.payment_method" not in customers


def test_a_received_payment_offers_no_check_and_names_invoices_by_number(
    client, seed_accounts, seed_customer
):
    js = _read("payments.js")
    assert "checks/print" not in js
    view = js[js.index("async view(id)") : js.index("async void(id")]
    assert "a.invoice_number" in view

    r = client.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-09-10",
            "amount": 332.30,
            "method": "Check",
            "check_number": "4420",
        },
    )
    assert r.status_code == 201, r.text
    r = client.get(f"/api/checks/print?payment_id={r.json()['id']}")
    assert r.status_code == 400, r.text
    assert "payment you received, so there is no check to print" in r.json()["detail"]


def test_a_bill_payment_check_stub_names_the_bills_and_adds_up(
    client, db_session, seed_accounts, monkeypatch
):
    import app.routes.checks as checks

    seen = {}
    monkeypatch.setattr(
        checks,
        "generate_check_pdf",
        lambda data, company: seen.update(data) or b"%PDF-",
    )
    v = Vendor(name="Sign Supply", is_active=True)
    db_session.add(v)
    db_session.commit()
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": v.id,
            "bill_number": "SS-1050",
            "date": "2026-09-01",
            "lines": [
                {
                    "account_id": seed_accounts["6000"].id,
                    "description": "x",
                    "rate": 150,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    bill = r.json()
    r = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": v.id,
            "date": "2026-09-05",
            "amount": 200,
            "check_number": "1050",
            "pay_from_account_id": seed_accounts["1000"].id,
            "allocations": [{"bill_id": bill["id"], "amount": 150}],
        },
    )
    assert r.status_code == 201, r.text
    r = client.get(f"/api/checks/print?bill_payment_id={r.json()['id']}")
    assert r.status_code == 200, r.text
    assert seen["payee"] == "Sign Supply"
    assert [d["description"] for d in seen["details"]] == [
        "Bill #SS-1050",
        "Paid ahead (not applied to a bill)",
    ]
    assert sum(Decimal(str(d["amount"])) for d in seen["details"]) == Decimal("200")


def test_a_date_change_keeps_the_apply_amounts_the_person_typed(probe):
    """#1639: $500 against two open invoices fills oldest first; the person
    moves it all to the second invoice, then corrects the date. No discount
    depends on the date, so nothing on the form changes."""
    assert probe["date-drawn"]["apply"] == ["312.50", "187.50"]
    kept = probe["date-kept"]
    assert kept["apply"] == ["", "500.00"]
    assert kept["discounts"] == ["", ""]
    assert "Fully allocated ($500.00)" in kept["status"]
    js = _read("payments.js")
    assert 'onchange="PaymentsPage._dateChanged()"' in js
    assert 'oninput="PaymentsPage._applyChanged(this)"' in js


def test_a_date_that_moves_a_discount_leaves_typed_amounts_alone(probe):
    """#1639: the date moves into an invoice's discount window after the
    person typed Apply. The typed amounts stay, the discount nobody typed
    follows the terms on the row that is paid, and the form says that row
    is over its balance; a discount typed by hand stays through a date
    that drops the terms' own."""
    typed = probe["date-discount-typed"]
    assert typed["apply"] == ["", "500.00"]
    assert typed["discounts"] == ["", "10.00"]
    assert "more than its balance of $500.00" in typed["status"]
    kept = probe["date-discount-kept"]
    assert kept["apply"] == ["", "500.00"]
    assert kept["discounts"] == ["", "4.00"]


def test_a_date_that_moves_a_discount_refills_an_untouched_apply_column(probe):
    """With nothing typed, a date that drops a discount fills Apply again,
    as before #1639."""
    assert probe["date-untyped-in-window"]["discounts"] == ["", "10.00"]
    after = probe["date-untyped-refilled"]
    assert after["apply"] == ["312.50", "187.50"]
    assert after["discounts"] == ["", ""]
