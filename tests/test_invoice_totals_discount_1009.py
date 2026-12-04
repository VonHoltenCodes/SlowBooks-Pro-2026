"""A discount on the printed invoice is a discount (#1009).

The totals block printed Subtotal, Tax and Total with a discount line
already netted into the Subtotal, and an early-payment discount taken
counted in Paid. A discount now has a row of its own: with discount lines,
Subtotal is the amount before them and Discount takes them off, so
Subtotal - Discount + Tax = Total, and Total is the invoice form's total;
an early-payment discount taken is its own row above Paid, so Total -
Early-payment discount - Paid = Balance Due. Total prints larger than the
other figures. Without a discount the rows are as they were.
"""

import re
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.invoices import Invoice
from app.services import pdf_service
from app.services.settings_service import get_all_settings

D = Decimal


def _item(client, name, **extra):
    r = client.post(
        "/api/items", json={"name": name, "item_type": "service", "rate": 0, **extra}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _invoice(client, customer_id, lines, tax_rate="0", terms=None):
    body = {
        "customer_id": customer_id,
        "date": "2026-10-05",
        "tax_rate": tax_rate,
        "lines": lines,
    }
    if terms:
        body["terms"] = terms
    r = client.post("/api/invoices", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _pay(client, customer_id, invoice_id, amount, account=None, **alloc):
    extra = {"discount_account_id": account} if account else {}
    r = client.post(
        "/api/payments",
        json={
            "customer_id": customer_id,
            "date": "2026-10-12",
            "amount": amount,
            "allocations": [{"invoice_id": invoice_id, "amount": amount, **alloc}],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _rows(db_session, invoice_id):
    """The totals block as [(label, figure, is_total)], in order."""
    db_session.expire_all()
    inv = db_session.get(Invoice, invoice_id)
    html = pdf_service.render_invoice_html(inv, get_all_settings(db_session))
    block = re.search(r'<div class="totals">(.*?)</table>', html, re.S).group(1)
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", block, re.S):
        cells = re.findall(r'<td class="([^"]*)"[^>]*>(.*?)</td>', tr, re.S)
        if len(cells) != 2:
            continue
        (label_cls, label), (_, figure) = cells
        rows.append(
            (
                re.sub(r"\s+", " ", label).strip(),
                figure.strip(),
                "total" in label_cls.split(),
            )
        )
    return rows


def _money(figure):
    return D(figure.replace("$", "").replace(",", ""))


def _check_sums(rows):
    """Subtotal - Discount + Tax = Total; Total - early - Paid = Balance Due."""
    got = {label.split(" (")[0]: _money(fig) for label, fig, _ in rows}
    total = got["Subtotal"] + got.get("Discount", 0) + got.get("Tax", 0)
    assert total == got["Total"]
    if "Balance Due" in got:
        assert (
            got["Total"] + got.get("Early-payment discount", 0) - got.get("Paid", 0)
            == got["Balance Due"]
        )
    return got


@pytest.fixture
def coupon(client, seed_accounts):
    return _item(client, "Coupon", allows_negative_price=True)


def test_no_discount_rows_as_before_with_a_larger_total(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(
        client,
        seed_customer.id,
        [{"description": "Work", "quantity": 1, "rate": "200.00"}],
        tax_rate="0.05",
    )
    rows = _rows(db_session, inv["id"])
    assert [(label, fig) for label, fig, _ in rows] == [
        ("Subtotal", "$200.00"),
        ("Tax (5.00%)", "$10.00"),
        ("Total", "$210.00"),
    ]
    assert [is_total for *_, is_total in rows] == [False, False, True]
    _check_sums(rows)


def test_a_discount_line_has_its_own_row(client, db_session, seed_customer, coupon):
    inv = _invoice(
        client,
        seed_customer.id,
        [
            {"description": "Work", "quantity": 1, "rate": "200.00"},
            {
                "item_id": coupon["id"],
                "description": "Coupon",
                "quantity": 1,
                "rate": "-25.00",
            },
        ],
        tax_rate="0.05",
    )
    rows = _rows(db_session, inv["id"])
    assert [(label, fig) for label, fig, _ in rows] == [
        ("Subtotal", "$200.00"),
        ("Discount", "-$25.00"),
        ("Tax (5.00%)", "$8.75"),
        ("Total", "$183.75"),
    ]
    got = _check_sums(rows)
    # Total is the form's total, what the API says the invoice is
    assert got["Total"] == D(inv["total"])


def test_partial_payment_with_a_discount_line(
    client, db_session, seed_customer, coupon
):
    inv = _invoice(
        client,
        seed_customer.id,
        [
            {"description": "Work", "quantity": 3, "rate": "33.33"},
            {"item_id": coupon["id"], "description": "Off", "rate": "-10.01"},
        ],
        tax_rate="0.0825",
    )
    _pay(client, seed_customer.id, inv["id"], "40.00")
    rows = _rows(db_session, inv["id"])
    labels = [label for label, *_ in rows]
    assert labels[:2] == ["Subtotal", "Discount"]
    assert labels[-2:] == ["Paid", "Balance Due"]
    got = _check_sums(rows)
    assert got["Subtotal"] == D("99.99") and got["Discount"] == D("-10.01")
    assert got["Paid"] == D("40.00")


def test_an_early_payment_discount_taken_is_not_paid(
    client, db_session, seed_accounts, seed_customer
):
    r = client.post(
        "/api/payment-terms",
        json={
            "name": "2% 10 Net 30",
            "net_days": 30,
            "discount_percent": "2",
            "discount_days": 10,
        },
    )
    assert r.status_code == 201, r.text
    inv = _invoice(
        client,
        seed_customer.id,
        [{"description": "Service", "quantity": 1, "rate": "100.00"}],
        terms="2% 10 Net 30",
    )
    account = (
        db_session.query(Account).filter(Account.account_number == "4900").one().id
    )
    _pay(client, seed_customer.id, inv["id"], "60.00", discount="2.00", account=account)
    rows = _rows(db_session, inv["id"])
    assert [(label, fig) for label, fig, _ in rows] == [
        ("Subtotal", "$100.00"),
        ("Total", "$100.00"),
        ("Early-payment discount", "-$2.00"),
        ("Paid", "$60.00"),
        ("Balance Due", "$38.00"),
    ]
    _check_sums(rows)


def test_the_template_variables_are_documented():
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[1] / "docs/local-templates.md").read_text()
    assert "`line_discount`" in doc and "`early_discount`" in doc


# -- a negative line that is not a discount ---------------------------------


def test_an_accepted_deduct_alternate_is_not_a_discount(
    client, db_session, seed_accounts, seed_customer
):
    """A deduct alternate carried over from an estimate is a smaller scope:
    it stays netted in the Subtotal and no Discount row prints."""
    r = client.post(
        "/api/estimates",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-10-05",
            "tax_rate": "0",
            "lines": [
                {"description": "Base", "quantity": 1, "rate": "100.00"},
                {
                    "description": "Deduct skylight",
                    "quantity": 1,
                    "rate": "-20.00",
                    "line_kind": "alternate",
                    "alternate_accepted": True,
                    "line_order": 1,
                },
            ],
        },
    )
    assert r.status_code == 201, r.text
    r = client.post(f"/api/estimates/{r.json()['id']}/convert")
    assert r.status_code == 200, r.text
    inv = r.json()
    assert any(D(str(line["amount"])) < 0 for line in inv["lines"])
    rows = _rows(db_session, inv["id"])
    assert [(label, fig) for label, fig, _ in rows] == [
        ("Subtotal", "$80.00"),
        ("Total", "$80.00"),
    ]
    got = _check_sums(rows)
    assert got["Total"] == D(str(inv["total"]))


def test_a_deductive_change_order_on_a_pay_application_is_not_a_discount(
    client, db_session, seed_accounts, seed_customer
):
    from tests.test_co_effective_date_allowance import _app
    from tests.test_sov_sections_and_co_lines import _base_job, _signage_co

    job, sov = _base_job(client, seed_customer.id)
    _signage_co(client, job["id"], cost=-550)
    co_line = next(
        s
        for s in client.get(f"/api/jobs/{job['id']}/contract").json()["sov"]
        if s["kind"] == "change_order"
    )
    app = _app(
        client,
        job["id"],
        "2026-08-31",
        lines=[
            {"sov_line_id": sov[0]["id"], "this_period": 10000, "stored": 0},
            {"sov_line_id": co_line["id"], "this_period": -550, "stored": 0},
        ],
    )
    r = client.post(f"/api/pay-applications/{app['id']}/approve")
    assert r.status_code == 200, r.text
    invoice_id = r.json()["invoice_id"]
    db_session.expire_all()
    inv = db_session.get(Invoice, invoice_id)
    assert any(line.amount < 0 for line in inv.lines)
    rows = _rows(db_session, invoice_id)
    labels = [label for label, *_ in rows]
    assert "Discount" not in labels
    got = _check_sums(rows)
    assert got["Subtotal"] == D(str(inv.subtotal))
    assert got["Total"] == D(str(inv.total))
