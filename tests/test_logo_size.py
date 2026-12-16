"""How big the company logo prints (Settings, Company Logo, Logo size when
printed).

The logo printed at most 60 px tall and 200 px wide on every form, too small
for a logo with a tagline or a square crest. invoice_logo_size chooses
Small (that size, the default), Medium (0.9 in), Large (1.25 in) or Extra
large (1.6 in); the width limit grows with it, so a wide logo stops at the
width first. Every printed form with the logo takes it.
"""

import base64
import re
from pathlib import Path

import pytest

from app.services import pdf_service

ROOT = Path(__file__).resolve().parents[1]
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
)


@pytest.fixture
def logo(monkeypatch, client):
    r = client.post("/api/uploads/logo", files={"file": ("logo.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())


def _invoice_html(client, cid):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cid,
            "date": "2026-04-01",
            "tax_rate": 0,
            "lines": [{"description": "x", "quantity": 1, "rate": 40, "line_order": 0}],
        },
    )
    assert r.status_code == 201, r.text
    return client.get(f"/api/invoices/{r.json()['id']}/pdf").text


def _logo_rule(html):
    m = re.search(r"\.company-logo \{[^}]*\}", html)
    assert m, "no .company-logo rule"
    return m.group(0)


def test_small_is_the_default_and_the_size_it_always_printed(
    client, seed_accounts, seed_customer, logo
):
    assert client.get("/api/settings").json()["invoice_logo_size"] == "small"
    rule = _logo_rule(_invoice_html(client, seed_customer.id))
    assert "max-height: 60px" in rule and "max-width: 200px" in rule


@pytest.mark.parametrize(
    "size,height,width",
    [
        ("medium", "0.9in", "3in"),
        ("large", "1.25in", "3.75in"),
        ("xlarge", "1.6in", "4.25in"),
    ],
)
def test_a_bigger_logo_prints_bigger(
    client, seed_accounts, seed_customer, logo, size, height, width
):
    r = client.put("/api/settings", json={"invoice_logo_size": size})
    assert r.status_code == 200, r.text
    inv = _invoice_html(client, seed_customer.id)
    rule = _logo_rule(inv)
    assert f"max-height: {height}" in rule and f"max-width: {width}" in rule
    statement = client.get(
        f"/api/reports/customer-statement/{seed_customer.id}/pdf"
    ).text
    assert f"max-height: {height}" in _logo_rule(statement)


def test_an_unknown_size_is_refused(client):
    r = client.put("/api/settings", json={"invoice_logo_size": "huge"})
    assert r.status_code in (400, 422), r.text


def test_every_form_with_the_logo_rule_takes_the_size():
    """No printed form keeps a fixed 60 px logo rule of its own."""
    for path in (ROOT / "app" / "templates").glob("*.html"):
        text = path.read_text(encoding="utf-8")
        if ".company-logo {" in text:
            assert "logo_size" in text, path.name
            assert "max-height: 60px; max-width: 200px" not in text, path.name


def test_the_size_function_falls_back_to_small():
    assert pdf_service.logo_size_of({}) == pdf_service.LOGO_SIZES["small"]
    assert pdf_service.logo_size_of({"invoice_logo_size": "bogus"}) == (
        pdf_service.LOGO_SIZES["small"]
    )
    assert pdf_service.logo_size_of({"invoice_logo_size": "large"})["height"] == (
        "1.25in"
    )
