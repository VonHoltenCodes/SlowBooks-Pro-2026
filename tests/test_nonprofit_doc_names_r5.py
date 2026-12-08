"""Round 5 of the 2.32.2 gate: more places that name ONE document read
that document's own name on a nonprofit.

Every error body crosses a vocabulary swap that turns "Invoice" into
"Pledge" (and "Sales Receipt" into "Donation") on a nonprofit. A
nonprofit's program-fee invoice prints as Invoice, a flagged pledge as
Pledge and a sales receipt as Donation Receipt, so a refusal, a printed
line or a report row about one of them fills the name in as data (said())
and only the words around it are the company's. A business and a
construction company read exactly as before."""

import secrets
from datetime import date

import pytest

from app.models.invoices import Invoice


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


def _message(r):
    detail = r.json()["detail"]
    return detail["message"] if isinstance(detail, dict) else detail


def _company(client, mode):
    if mode == "business":
        return
    _ok(client.put("/api/settings", json={"company_type": mode}))
    if mode == "nonprofit":
        client.post("/api/nonprofit/setup-accounts")


def _invoice(client, customer_id, pledge=None, lines=None, **extra):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-02",
        "terms": "Net 30",
        "tax_rate": "0",
        "lines": lines or [{"description": "Program fee", "quantity": 1, "rate": 100}],
        **extra,
    }
    if pledge is not None:
        body["is_pledge"] = pledge
    return client.post("/api/invoices", json=body)


def _receipt(client, customer_id, lines=None):
    return client.post(
        "/api/sales-receipts",
        json={
            "customer_id": customer_id,
            "date": "2026-03-02",
            "method": "Cash",
            "tax_rate": "0",
            "lines": lines or [{"description": "Gift", "quantity": 1, "rate": 100}],
        },
    )


# what each company's documents are called: (is_pledge, name)
NONPROFIT_DOCS = ((False, "Invoice"), (True, "Pledge"))
OTHERS = ("business", "construction")


def _closing(client, day="2026-06-30"):
    _ok(client.put("/api/settings", json={"closing_date": day}))


# ── the closing date: a void, and an estimate's conversion ─────────────────


def _void_in_closed_period(client, customer_id, pledge):
    inv = _ok(_invoice(client, customer_id, pledge=pledge))
    return inv, client.post(f"/api/invoices/{inv['id']}/void")


def test_nonprofit_void_in_a_closed_period_names_the_document(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    made = [
        (word, _ok(_invoice(client, seed_customer.id, pledge=pledge)))
        for pledge, word in NONPROFIT_DOCS
    ]
    _closing(client)
    for word, inv in made:
        r = client.post(f"/api/invoices/{inv['id']}/void")
        assert r.status_code == 403, r.text
        assert _message(r) == (
            f"{word} {inv['invoice_number']} is dated 2026-03-02, on or before"
            " the closing date (2026-06-30). Modifications to closed periods"
            " are not allowed."
        )


@pytest.mark.parametrize("mode", OTHERS)
def test_void_in_a_closed_period_reads_as_before(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    inv = _ok(_invoice(client, seed_customer.id))
    _closing(client)
    r = client.post(f"/api/invoices/{inv['id']}/void")
    assert r.status_code == 403, r.text
    assert _message(r) == (
        f"Invoice {inv['invoice_number']} is dated 2026-03-02, on or before"
        " the closing date (2026-06-30). Modifications to closed periods"
        " are not allowed."
    )


def test_a_closing_date_document_given_as_plain_text_reads_as_before(db_session):
    """A caller that passes plain text (a credit memo, a payment) is
    reworded as it always was; a said() one keeps its data."""
    from fastapi import HTTPException

    from app.models.settings import Settings
    from app.services.closing_date import check_closing_date
    from app.services.terminology import Sentence, Terms, said

    db_session.add(Settings(key="closing_date", value="2026-06-30"))
    db_session.commit()
    np = Terms("nonprofit")
    with pytest.raises(HTTPException) as plain:
        check_closing_date(db_session, date(2026, 3, 2), document="Invoice 7")
    assert not isinstance(plain.value.detail, Sentence)
    assert np.worded(plain.value.detail).startswith("Pledge 7 is dated")
    with pytest.raises(HTTPException) as kept:
        check_closing_date(
            db_session, date(2026, 3, 2), document=said("{} {}", "Invoice", 7)
        )
    assert isinstance(kept.value.detail, Sentence)
    assert np.worded(kept.value.detail).startswith("Invoice 7 is dated")
    assert kept.value.detail == plain.value.detail


def _estimate(client, customer_id):
    return _ok(
        client.post(
            "/api/estimates",
            json={
                "customer_id": customer_id,
                "date": "2026-01-10",
                "tax_rate": 0,
                "lines": [{"description": "Program", "quantity": 1, "rate": 450}],
            },
        )
    )


@pytest.mark.parametrize("mode", ("nonprofit",) + OTHERS)
def test_converting_an_estimate_in_a_closed_period_names_the_invoice(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    est = _estimate(client, seed_customer.id)
    today = date.today().isoformat()
    _closing(client, today)
    r = client.post(f"/api/estimates/{est['id']}/convert")
    assert r.status_code == 403, r.text
    # the conversion makes a program-fee Invoice on a nonprofit ("The
    # pledge from estimate" before), the same words everywhere else
    assert _message(r) == (
        f"The invoice from estimate {est['estimate_number']} is dated {today},"
        f" on or before the closing date ({today}). Modifications to closed"
        " periods are not allowed."
    )


# ── a job (grant) of another customer, and moving a carried one ─────────────


def _job(client, customer_id, name):
    return _ok(
        client.post("/api/jobs", json={"customer_id": customer_id, "name": name})
    )


def _other_customer(client):
    return _ok(client.post("/api/customers", json={"name": "Second Party"}))


def test_nonprofit_another_donors_grant_names_the_document(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    other = _other_customer(client)
    job = _job(client, other["id"], "Library Fund")
    for pledge, word in NONPROFIT_DOCS:
        r = _invoice(client, seed_customer.id, pledge=pledge, job_id=job["id"])
        assert r.status_code == 400, r.text
        assert _message(r) == (
            f"Grant Library Fund belongs to a different donor than this"
            f" {word.lower()} — clear the Grant field or pick one of this"
            " donor's."
        )


@pytest.mark.parametrize("mode", OTHERS)
def test_another_customers_job_reads_as_before(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    other = _other_customer(client)
    job = _job(client, other["id"], "Kitchen")
    r = _invoice(client, seed_customer.id, job_id=job["id"])
    assert r.status_code == 400, r.text
    assert _message(r) == (
        "Job Kitchen belongs to a different customer than this invoice —"
        " clear the Job field or pick one of this customer's."
    )


def test_construction_job_refusals_word_the_names_as_before(
    client, seed_accounts, seed_customer
):
    # 2.32.1 reworded the whole sentence on a construction company, the
    # job's and customer's names with it; they still read that way
    _company(client, "construction")
    other = _ok(client.post("/api/customers", json={"name": "Subcontractor Co"}))
    job = _job(client, other["id"], "Subcontractor Labor")
    r = _invoice(client, seed_customer.id, job_id=job["id"])
    assert r.status_code == 400, r.text
    assert _message(r) == (
        "Job Sub Labor belongs to a different customer than this invoice —"
        " clear the Job field or pick one of this customer's."
    )
    _ok(_invoice(client, other["id"], job_id=job["id"]))
    r = client.put(f"/api/jobs/{job['id']}", json={"customer_id": seed_customer.id})
    assert r.status_code == 400, r.text
    assert _message(r) == "Job Sub Labor is on 1 invoice for Sub Co; move those first."


def test_nonprofit_moving_a_carried_grant_counts_each_document_by_its_name(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    other = _other_customer(client)
    job = _job(client, seed_customer.id, "Library Fund")
    for pledge, _word in NONPROFIT_DOCS:
        _ok(_invoice(client, seed_customer.id, pledge=pledge, job_id=job["id"]))
    r = client.put(f"/api/jobs/{job['id']}", json={"customer_id": other["id"]})
    assert r.status_code == 400, r.text
    # "1 pledge and 1 pledge" before
    assert _message(r) == (
        f"Grant Library Fund is on 1 invoice and 1 pledge for"
        f" {seed_customer.name}; move those first."
    )


@pytest.mark.parametrize("mode", OTHERS)
def test_moving_a_carried_job_reads_as_before(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    other = _other_customer(client)
    job = _job(client, seed_customer.id, "Kitchen")
    _ok(_invoice(client, seed_customer.id, job_id=job["id"]))
    r = client.put(f"/api/jobs/{job['id']}", json={"customer_id": other["id"]})
    assert r.status_code == 400, r.text
    assert _message(r) == (
        f"Job Kitchen is on 1 invoice for {seed_customer.name}; move those first."
    )


# ── discounts past the other lines ─────────────────────────────────────────


def _past(client):
    """A line and a discount past it: the discount on its own item."""
    item = _ok(
        client.post(
            "/api/items",
            json={
                "name": "Scholarship discount",
                "item_type": "service",
                "rate": 0,
                "allows_negative_price": True,
            },
        )
    )
    return [
        {"description": "Program fee", "quantity": 1, "rate": 100},
        {"item_id": item["id"], "description": "Discount", "quantity": 1, "rate": -200},
    ]


def test_nonprofit_negative_sale_names_the_document(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    past = _past(client)
    for pledge, word in NONPROFIT_DOCS:
        r = _invoice(client, seed_customer.id, pledge=pledge, lines=past)
        assert r.status_code == 422, r.text
        assert _message(r) == (
            f"The discounts on this {word.lower()} come to more than its other"
            " lines. A refund belongs on a credit memo."
        )
    r = _receipt(client, seed_customer.id, lines=past)
    assert r.status_code == 422, r.text
    # "this donation" before
    assert _message(r) == (
        "The discounts on this donation receipt come to more than its other"
        " lines. A refund belongs on a credit memo."
    )


@pytest.mark.parametrize("mode", OTHERS)
def test_negative_sale_reads_as_before(client, seed_accounts, seed_customer, mode):
    _company(client, mode)
    past = _past(client)
    r = _invoice(client, seed_customer.id, lines=past)
    assert r.status_code == 422, r.text
    assert _message(r) == (
        "The discounts on this invoice come to more than its other lines."
        " A refund belongs on a credit memo."
    )
    r = _receipt(client, seed_customer.id, lines=past)
    assert r.status_code == 422, r.text
    assert _message(r) == (
        "The discounts on this sales receipt come to more than its other"
        " lines. A refund belongs on a credit memo."
    )


def test_a_deduct_alternate_past_the_scope_names_the_invoice_it_makes():
    from app.routes.invoices.helpers import negative_sale_sentence
    from app.services.terminology import Terms

    class Line:
        def __init__(self, rate):
            self.quantity, self.rate, self.is_taxable = 1, rate, False

    said = negative_sale_sentence([Line(100), Line(-200)], 0, -100, "estimate", True)
    want = (
        "The accepted deduct alternates on this estimate come to more than its"
        " other lines, so the invoice would be below zero."
    )
    assert said == want
    # the conversion makes a program-fee Invoice ("the pledge" before)
    assert Terms("nonprofit").worded(said) == want
    assert Terms("construction").worded(said) == want


# ── purchase-order links ───────────────────────────────────────────────────


def _po(client):
    vendor = _ok(client.post("/api/vendors?force=true", json={"name": "Paper Supply"}))
    return _ok(
        client.post(
            "/api/purchase-orders",
            json={
                "vendor_id": vendor["id"],
                "date": "2026-03-02",
                "lines": [{"description": "goods", "quantity": 1, "rate": 20}],
            },
        )
    )


def _link(client, inv, po):
    return client.post(f"/api/invoices/{inv['id']}/purchase-orders/{po['id']}")


def test_nonprofit_po_link_refusals_name_the_document(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    receipt = _ok(_receipt(client, seed_customer.id))["invoice"]
    po = _po(client)
    r = _link(client, receipt, po)
    assert r.status_code == 409, r.text
    # "Donation 1021" before
    assert _message(r) == (
        f"Donation receipt {receipt['invoice_number']} carries no balance for a"
        " purchase order to fill, so none can be linked to it."
    )
    for pledge, word in NONPROFIT_DOCS:
        po = _po(client)
        filled = _ok(_invoice(client, seed_customer.id, pledge=pledge))
        second = _ok(_invoice(client, seed_customer.id, pledge=pledge))
        _ok(_link(client, filled, po))
        r = _link(client, second, po)
        assert r.status_code == 409, r.text
        assert _message(r) == (
            f"Purchase order {po['po_number']} already fills {word.lower()}"
            f" {filled['invoice_number']}. Unlink it there first."
        )
        r = client.delete(f"/api/invoices/{second['id']}/purchase-orders/{po['id']}")
        assert r.status_code == 409, r.text
        assert _message(r) == (
            f"Purchase order {po['po_number']} does not fill this {word.lower()}."
        )


@pytest.mark.parametrize("mode", OTHERS)
def test_po_link_refusals_read_as_before(client, seed_accounts, seed_customer, mode):
    _company(client, mode)
    receipt = _ok(_receipt(client, seed_customer.id))["invoice"]
    po = _po(client)
    r = _link(client, receipt, po)
    assert r.status_code == 409, r.text
    assert _message(r) == (
        f"Sales receipt {receipt['invoice_number']} carries no balance for a"
        " purchase order to fill, so none can be linked to it."
    )
    filled = _ok(_invoice(client, seed_customer.id))
    second = _ok(_invoice(client, seed_customer.id))
    _ok(_link(client, filled, po))
    r = _link(client, second, po)
    assert r.status_code == 409, r.text
    assert _message(r) == (
        f"Purchase order {po['po_number']} already fills invoice"
        f" {filled['invoice_number']}. Unlink it there first."
    )
    r = client.delete(f"/api/invoices/{second['id']}/purchase-orders/{po['id']}")
    assert r.status_code == 409, r.text
    assert _message(r) == (
        f"Purchase order {po['po_number']} does not fill this invoice."
    )


# ── credit memos: applying past the balance, and the printed "For" line ────


def _credit_memo(client, customer_id, amount=500, original=None):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-05",
        "tax_rate": "0",
        "lines": [{"description": "Credit", "quantity": 1, "rate": amount}],
    }
    if original is not None:
        body["original_invoice_id"] = original
    return _ok(client.post("/api/credit-memos", json=body))


def _apply_past_balance(client, customer_id, inv):
    cm = _credit_memo(client, customer_id)
    r = client.post(
        f"/api/credit-memos/{cm['id']}/apply",
        json={"invoice_id": inv["id"], "amount": "200"},
    )
    assert r.status_code == 400, r.text
    return _message(r)


def test_nonprofit_credit_past_the_balance_names_the_document(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    for pledge, word in NONPROFIT_DOCS:
        inv = _ok(_invoice(client, seed_customer.id, pledge=pledge))
        said = _apply_past_balance(client, seed_customer.id, inv)
        assert said == f"Amount exceeds {word.lower()} balance"


@pytest.mark.parametrize("mode", OTHERS)
def test_credit_past_the_balance_reads_as_before(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    inv = _ok(_invoice(client, seed_customer.id))
    assert (
        _apply_past_balance(client, seed_customer.id, inv)
        == "Amount exceeds invoice balance"
    )


def _eur_invoice(client, customer_id, pledge=None):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-02",
        "currency": "EUR",
        "exchange_rate": "1.10",
        "tax_rate": "0",
        "lines": [{"description": "Program fee", "quantity": 1, "rate": "100"}],
    }
    if pledge is not None:
        body["is_pledge"] = pledge
    return _ok(client.post("/api/invoices", json=body))


def _apply_to_eur(client, customer_id, inv):
    cm = _credit_memo(client, customer_id, amount=50)
    r = client.post(
        f"/api/credit-memos/{cm['id']}/apply",
        json={"invoice_id": inv["id"], "amount": "10"},
    )
    assert r.status_code == 400, r.text
    return cm, _message(r)


def test_nonprofit_credit_in_another_currency_reads_a_pledge(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    for pledge, word in NONPROFIT_DOCS:
        inv = _eur_invoice(client, seed_customer.id, pledge=pledge)
        cm, said = _apply_to_eur(client, seed_customer.id, inv)
        # "A credit pays an pledge" before
        assert said == (
            f"{word} {inv['invoice_number']} is in EUR, and credit memo"
            f" {cm['memo_number']} is in USD. A credit pays a pledge in its own"
            " currency only."
        )


@pytest.mark.parametrize("mode", OTHERS)
def test_credit_in_another_currency_reads_as_before(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    inv = _eur_invoice(client, seed_customer.id)
    cm, said = _apply_to_eur(client, seed_customer.id, inv)
    assert said == (
        f"Invoice {inv['invoice_number']} is in EUR, and credit memo"
        f" {cm['memo_number']} is in USD. A credit pays an invoice in its own"
        " currency only."
    )


def _printed_for_line(client, cm):
    page = client.get(f"/api/credit-memos/{cm['id']}/print-preview")
    assert page.status_code == 200, page.text
    return page.text


def test_nonprofit_printed_credit_memo_names_its_original_document(
    client, seed_accounts, seed_customer, db_session
):
    from app.services.pdf_service import render_credit_memo_html
    from app.services.settings_service import get_all_settings
    from app.models.credit_memos import CreditMemo

    _company(client, "nonprofit")
    docs = [
        (word, _ok(_invoice(client, seed_customer.id, pledge=pledge)))
        for pledge, word in NONPROFIT_DOCS
    ]
    docs.append(
        ("Donation Receipt", _ok(_receipt(client, seed_customer.id))["invoice"])
    )
    for word, inv in docs:
        cm = _credit_memo(client, seed_customer.id, 10, original=inv["id"])
        want = f'For {word} #:</th><td class="text">{inv["invoice_number"]}<'
        assert want in _printed_for_line(client, cm)
        # the PDF renders the same page
        db_session.expire_all()
        memo = db_session.get(CreditMemo, cm["id"])
        assert want in render_credit_memo_html(memo, get_all_settings(db_session))


@pytest.mark.parametrize("mode", OTHERS)
def test_printed_credit_memo_reads_as_before(
    client, seed_accounts, seed_customer, mode
):
    _company(client, mode)
    inv = _ok(_invoice(client, seed_customer.id))
    receipt = _ok(_receipt(client, seed_customer.id))["invoice"]
    for original in (inv, receipt):
        cm = _credit_memo(client, seed_customer.id, 10, original=original["id"])
        page = _printed_for_line(client, cm)
        # a business's sales receipt still prints "For Invoice #:"
        assert (
            f'For Invoice #:</th><td class="text">{original["invoice_number"]}<' in page
        )


# ── the public payment page ────────────────────────────────────────────────


def _pay_page(client, db_session, inv_id):
    # the pay link's token is made here, at run time, as the app makes one
    token = secrets.token_urlsafe(24)
    row = db_session.get(Invoice, inv_id)
    row.payment_token = token
    db_session.commit()
    r = client.get(f"/pay/{token}")
    assert r.status_code == 200, r.text
    return r.text


def test_nonprofit_pay_page_names_the_document(
    client, seed_accounts, seed_customer, db_session
):
    _company(client, "nonprofit")
    for pledge, word in NONPROFIT_DOCS:
        inv = _ok(_invoice(client, seed_customer.id, pledge=pledge))
        page = _pay_page(client, db_session, inv["id"])
        num = inv["invoice_number"]
        assert f"<title>Pay {word} #{num} " in page
        assert f'<div class="inv-number">{word} #{num}</div>' in page
    receipt = _ok(_receipt(client, seed_customer.id))["invoice"]
    page = _pay_page(client, db_session, receipt["id"])
    num = receipt["invoice_number"]
    assert f"<title>Pay Donation Receipt #{num} " in page
    assert f'<div class="inv-number">Donation Receipt #{num}</div>' in page
    assert "This donation receipt has been paid in full." in page


@pytest.mark.parametrize("mode", OTHERS)
def test_pay_page_reads_as_before(
    client, seed_accounts, seed_customer, db_session, mode
):
    _company(client, mode)
    inv = _ok(_invoice(client, seed_customer.id))
    page = _pay_page(client, db_session, inv["id"])
    num = inv["invoice_number"]
    assert f"<title>Pay Invoice #{num} " in page
    assert f'<div class="inv-number">Invoice #{num}</div>' in page
    receipt = _ok(_receipt(client, seed_customer.id))["invoice"]
    page = _pay_page(client, db_session, receipt["id"])
    num = receipt["invoice_number"]
    assert f'<div class="inv-number">Invoice #{num}</div>' in page
    assert "This invoice has been paid in full." in page


# ── Sales by Item's drill-down ─────────────────────────────────────────────


def _item_rows(client, customer_id, basis):
    item = _ok(
        client.post(
            "/api/items",
            json={"name": "Workshop seat", "item_type": "service", "rate": 50},
        )
    )
    line = [{"item_id": item["id"], "description": "Seat", "quantity": 1, "rate": 50}]
    return item, line


def _drill(client, item, basis):
    r = client.get(
        "/api/reports/sales-by-item/lines?start_date=2026-01-01"
        f"&end_date=2026-12-31&item_id={item['id']}&basis={basis}"
    )
    assert r.status_code == 200, r.text
    return sorted((ln["doc_type"], ln["number"]) for ln in r.json()["lines"])


@pytest.mark.parametrize("basis", ["accrual", "cash"])
def test_nonprofit_sales_by_item_rows_name_each_document(
    client, seed_accounts, seed_customer, basis
):
    _company(client, "nonprofit")
    item, line = _item_rows(client, seed_customer.id, basis)
    want = []
    for pledge, word in NONPROFIT_DOCS:
        inv = _ok(_invoice(client, seed_customer.id, pledge=pledge, lines=line))
        if basis == "cash":
            _ok(
                client.post(
                    "/api/payments",
                    json={
                        "customer_id": seed_customer.id,
                        "date": "2026-03-05",
                        "amount": "50",
                        "method": "Check",
                        "allocations": [{"invoice_id": inv["id"], "amount": "50"}],
                    },
                )
            )
        want.append((word, inv["invoice_number"]))
    receipt = _ok(_receipt(client, seed_customer.id, lines=line))["invoice"]
    want.append(("Donation Receipt", receipt["invoice_number"]))
    assert _drill(client, item, basis) == sorted(want)


@pytest.mark.parametrize("mode", OTHERS)
def test_sales_by_item_rows_read_as_before(client, seed_accounts, seed_customer, mode):
    _company(client, mode)
    item, line = _item_rows(client, seed_customer.id, "accrual")
    inv = _ok(_invoice(client, seed_customer.id, lines=line))
    receipt = _ok(_receipt(client, seed_customer.id, lines=line))["invoice"]
    assert _drill(client, item, "accrual") == sorted(
        [
            ("Invoice", inv["invoice_number"]),
            ("Sales Receipt", receipt["invoice_number"]),
        ]
    )


# ── a receipt that adds up to nothing ──────────────────────────────────────

NOTHING = [{"description": "Nothing", "quantity": 1, "rate": 0}]


def test_nonprofit_empty_receipt_names_the_donation_receipt(
    client, seed_accounts, seed_customer
):
    _company(client, "nonprofit")
    r = _receipt(client, seed_customer.id, lines=NOTHING)
    assert r.status_code == 400, r.text
    # "Donation total must be positive" before
    assert _message(r) == (
        "Donation receipt total must be positive; add at least one line"
        " with an amount"
    )


@pytest.mark.parametrize("mode", OTHERS)
def test_empty_receipt_reads_as_before(client, seed_accounts, seed_customer, mode):
    _company(client, mode)
    r = _receipt(client, seed_customer.id, lines=NOTHING)
    assert r.status_code == 400, r.text
    assert _message(r) == (
        "Sales receipt total must be positive; add at least one line with an amount"
    )
