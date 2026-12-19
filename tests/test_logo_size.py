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
    # the form's own rule (a line of its own), not _print_text.html's
    m = re.search(r"^\s*\.company-logo \{[^}]*\}", html, re.M)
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


# ── a wide logo beside a long title ───────────────────────────────────────
#
# A wide logo (6:1) at Extra large is 4.25 in wide; SALES RECEIPT at 22 pt is
# about 2.6 in, and the content box is 7 in on Letter and 6.77 in on A4. The
# title keeps its width (_print_text.html: the title column is flex: none and
# never wraps), so the logo gives way: no wider than its column, which is
# the row less the title and the gap between them.


def _png(width, height):
    """A plain PNG of the size given, made here (no image library)."""
    import struct
    import zlib

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\x00" + b"\x00\x50\xa0" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def wide_logo(monkeypatch, client):
    png = _png(900, 150)  # 6:1
    r = client.post("/api/uploads/logo", files={"file": ("logo.png", png, "image/png")})
    assert r.status_code == 200, r.text
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())


def _heading_beside_logo(html):
    """The logo's right edge, the title's left ink and the logo's width, in
    CSS px, from the page as WeasyPrint lays it out."""
    pytest.importorskip("weasyprint")
    from weasyprint import HTML
    from weasyprint.formatting_structure import boxes as wb

    page = HTML(string=html).render().pages[0]._page_box
    found = list(page.descendants())
    img = next(b for b in found if getattr(b, "element_tag", None) == "img")
    h1 = next(b for b in found if getattr(b, "element_tag", None) == "h1")
    ink = [t for t in h1.descendants() if isinstance(t, wb.TextBox)]
    lines = [x for x in h1.descendants() if isinstance(x, wb.LineBox)]
    return {
        "logo_right": img.border_box_x() + img.border_width(),
        "title_left": min(t.position_x for t in ink),
        "logo_width": img.width,
        "title_lines": len(lines),
    }


def _sales_receipt_html(client, customer_id):
    r = client.post(
        "/api/sales-receipts",
        json={
            "customer_id": customer_id,
            "date": "2026-04-01",
            "method": "Cash",
            "lines": [{"description": "Service", "quantity": 1, "rate": "100.00"}],
        },
    )
    assert r.status_code == 201, r.text
    invoice_id = r.json()["invoice"]["id"]
    return client.get(f"/api/invoices/{invoice_id}/pdf").text


@pytest.mark.parametrize("paper", ["letter", "a4"])
@pytest.mark.parametrize("size", ["small", "medium", "large", "xlarge"])
def test_a_wide_logo_never_meets_sales_receipt(
    client, seed_accounts, seed_customer, wide_logo, size, paper
):
    r = client.put(
        "/api/settings", json={"invoice_logo_size": size, "pdf_paper_size": paper}
    )
    assert r.status_code == 200, r.text
    html = _sales_receipt_html(client, seed_customer.id)
    assert "SALES RECEIPT" in html
    got = _heading_beside_logo(html)
    assert got["title_lines"] == 1
    # clear of each other, with the header's gap (16 px) between them
    assert got["title_left"] - got["logo_right"] >= 15.9, got


@pytest.mark.parametrize("paper", ["letter", "a4"])
def test_a_short_title_leaves_the_wide_logo_its_full_width(
    client, seed_accounts, seed_customer, wide_logo, paper
):
    """INVOICE leaves room: the logo prints its full 4.25 in, so the
    limit is not lowered for every form."""
    r = client.put(
        "/api/settings", json={"invoice_logo_size": "xlarge", "pdf_paper_size": paper}
    )
    assert r.status_code == 200, r.text
    got = _heading_beside_logo(_invoice_html(client, seed_customer.id))
    assert got["logo_width"] == pytest.approx(4.25 * 96, abs=0.5)
    assert got["title_left"] - got["logo_right"] >= 15.9, got


def test_small_keeps_the_rule_it_always_printed_with(
    client, seed_accounts, seed_customer, wide_logo
):
    """Only a bigger size gives way; Small's page is as it was."""
    small = _sales_receipt_html(client, seed_customer.id)
    assert ".company-logo { max-width: min(" not in small
    client.put("/api/settings", json={"invoice_logo_size": "medium"})
    medium = _sales_receipt_html(client, seed_customer.id)
    assert ".header > :first-child > .company-logo { max-width: min(3in, 100%); }" in (
        medium
    )
