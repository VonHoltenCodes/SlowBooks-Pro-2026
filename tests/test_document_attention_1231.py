"""Attn: the contact a document is addressed to (#1231, 2.33.1).

Invoices and purchase orders carry ``contact_id`` (b1231f7a9c2e); estimates
and credit memos carry it too, and a sales receipt, being an invoice, has
it with the invoice. Every one keeps the contact's name as it was when the
pick was saved (``contact_name``), so an issued document prints the name it
was issued with after the contact is renamed or its row is gone. The pick
must be an active contact of the document's own customer or vendor; the
one already on the document is kept as it is. A document with no contact
prints exactly as it did before the line was added: the page is compared
byte for byte with the one the template made without it. One with a
contact prints it at the end of the address block's heading, out of the
flow, and every other box on the page is where it is without one. Who an emailed
document goes to is still the Receives boxes' to choose.
"""

from pathlib import Path

from app.models.contacts import Contact
from app.models.credit_memos import CreditMemo
from app.models.estimates import Estimate
from app.models.invoices import Invoice
from app.models.purchase_orders import PurchaseOrder
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"
TEMPLATES = ROOT / "app" / "templates"

ADDRESS = {
    "company": "Harbor Supply Company",
    "bill_address1": "1200 Harbor Industrial Parkway",
    "bill_address2": "Building C, Receiving Dock 4",
    "bill_city": "Springfield",
    "bill_state": "IL",
    "bill_zip": "62704-1234",
}


def _ok(r, code=(200, 201)):
    assert r.status_code in ((code,) if isinstance(code, int) else code), r.text
    return r.json()


def _customer(client, name="Harbor Supply", **kw):
    return _ok(
        client.post(
            "/api/customers",
            json={"name": name, "email": "office@harbor.test", **ADDRESS, **kw},
        )
    )


def _vendor(client, name="Ridge Lumber"):
    return _ok(
        client.post(
            "/api/vendors",
            json={
                "name": name,
                "email": "orders@ridge.test",
                "address1": "88 Mill Road",
                "address2": "Suite 400",
                "city": "Springfield",
                "state": "IL",
                "zip": "62701",
            },
        )
    )


def _contact(client, owner, kind="customers", **body):
    body.setdefault("first_name", "Avery")
    body.setdefault("last_name", "Quill")
    return _ok(client.post(f"/api/{kind}/{owner['id']}/contacts", json=body))


LINE = {"description": "Sign", "quantity": 1, "rate": 100}


def _invoice(client, cust, **kw):
    return _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": cust["id"],
                "date": "2026-06-01",
                "tax_rate": 0,
                "lines": [LINE],
                **kw,
            },
        )
    )


def _estimate(client, cust, **kw):
    return _ok(
        client.post(
            "/api/estimates",
            json={
                "customer_id": cust["id"],
                "date": "2026-06-01",
                "tax_rate": 0,
                "lines": [LINE],
                **kw,
            },
        )
    )


def _credit_memo(client, cust, **kw):
    return _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": cust["id"],
                "date": "2026-06-01",
                "tax_rate": 0,
                "lines": [LINE],
                **kw,
            },
        )
    )


def _sales_receipt(client, cust, **kw):
    return _ok(
        client.post(
            "/api/sales-receipts",
            json={
                "customer_id": cust["id"],
                "date": "2026-06-01",
                "tax_rate": 0,
                "method": "cash",
                "lines": [LINE],
                **kw,
            },
        )
    )["invoice"]


def _po(client, vend, **kw):
    return _ok(
        client.post(
            "/api/purchase-orders",
            json={
                "vendor_id": vend["id"],
                "date": "2026-06-01",
                "lines": [{"description": "Studs", "quantity": 10, "rate": 5}],
                **kw,
            },
        )
    )


# ── saved on the document ────────────────────────────────────────────────


def test_each_document_saves_the_contact_and_its_name(client, seed_accounts):
    cust = _customer(client)
    who = _contact(client, cust)
    pick = (who["id"], "Avery Quill")
    inv = _invoice(client, cust, contact_id=who["id"])
    assert (inv["contact_id"], inv["contact_name"]) == pick
    est = _estimate(client, cust, contact_id=who["id"])
    assert (est["contact_id"], est["contact_name"]) == pick
    cm = _credit_memo(client, cust, contact_id=who["id"])
    assert (cm["contact_id"], cm["contact_name"]) == pick
    sr = _sales_receipt(client, cust, contact_id=who["id"])
    assert (sr["contact_id"], sr["contact_name"]) == pick
    vend = _vendor(client)
    rep = _contact(client, vend, "vendors", first_name="Lee", last_name="Rep")
    po = _po(client, vend, contact_id=rep["id"])
    assert (po["contact_id"], po["contact_name"]) == (rep["id"], "Lee Rep")
    # read back the same
    for url, name in (
        (f"/api/purchase-orders/{po['id']}", "Lee Rep"),
        (f"/api/estimates/{est['id']}", "Avery Quill"),
        (f"/api/credit-memos/{cm['id']}", "Avery Quill"),
        (f"/api/invoices/{sr['id']}", "Avery Quill"),
    ):
        assert _ok(client.get(url))["contact_name"] == name, url
    # none picked: none saved
    plain = _invoice(client, cust)
    assert (plain["contact_id"], plain["contact_name"]) == (None, None)


def test_only_an_active_contact_of_the_documents_own_customer_or_vendor(
    client, seed_accounts
):
    cust, other = _customer(client), _customer(client, "Pine Mart")
    theirs = _contact(client, other, first_name="Blake")
    body = {"date": "2026-06-01", "tax_rate": 0, "lines": [LINE]}
    for url in ("/api/invoices", "/api/estimates", "/api/credit-memos"):
        r = client.post(
            url, json={"customer_id": cust["id"], "contact_id": theirs["id"], **body}
        )
        assert r.status_code == 404, url
        assert r.json()["detail"] == "Contact not found"
    gone = _contact(client, cust, first_name="Casey")
    client.delete(f"/api/customers/{cust['id']}/contacts/{gone['id']}")
    for url in ("/api/invoices", "/api/estimates", "/api/credit-memos"):
        r = client.post(
            url, json={"customer_id": cust["id"], "contact_id": gone["id"], **body}
        )
        assert r.status_code == 422, url
        assert "That contact is inactive." in r.json()["detail"]
    r = client.post(
        "/api/sales-receipts",
        json={"customer_id": cust["id"], "contact_id": gone["id"], **body},
    )
    assert r.status_code == 422
    # a customer's contact is no purchase order's
    vend = _vendor(client)
    mine = _contact(client, cust, first_name="Drew")
    r = client.post(
        "/api/purchase-orders",
        json={
            "vendor_id": vend["id"],
            "date": "2026-06-01",
            "lines": [{"description": "Studs", "quantity": 1, "rate": 5}],
            "contact_id": mine["id"],
        },
    )
    assert r.status_code == 404


def test_an_edit_keeps_changes_or_clears_it(client, seed_accounts):
    cust = _customer(client)
    first = _contact(client, cust)
    second = _contact(client, cust, first_name="Blake", last_name="Ward")
    for doc, url in (
        (_invoice(client, cust, contact_id=first["id"]), "/api/invoices"),
        (_estimate(client, cust, contact_id=first["id"]), "/api/estimates"),
    ):
        url = f"{url}/{doc['id']}"
        # left out: kept
        assert _ok(client.put(url, json={"notes": "Thanks"}))["contact_name"] == (
            "Avery Quill"
        )
        # an inactive contact the document already has is kept, and sent
        # back it keeps the name saved with it, renamed since or not
        client.put(
            f"/api/customers/{cust['id']}/contacts/{first['id']}",
            json={"last_name": "Quill-Ward", "is_active": False},
        )
        out = _ok(client.put(url, json={"contact_id": first["id"]}))
        assert (out["contact_id"], out["contact_name"]) == (first["id"], "Avery Quill")
        client.put(
            f"/api/customers/{cust['id']}/contacts/{first['id']}",
            json={"last_name": "Quill", "is_active": True},
        )
        # another contact: its name now
        out = _ok(client.put(url, json={"contact_id": second["id"]}))
        assert (out["contact_id"], out["contact_name"]) == (second["id"], "Blake Ward")
        # none
        out = _ok(client.put(url, json={"contact_id": None}))
        assert (out["contact_id"], out["contact_name"]) == (None, None)
    vend = _vendor(client)
    rep = _contact(client, vend, "vendors", first_name="Lee", last_name="Rep")
    po = _po(client, vend, contact_id=rep["id"])
    url = f"/api/purchase-orders/{po['id']}"
    client.put(
        f"/api/vendors/{vend['id']}/contacts/{rep['id']}", json={"last_name": "Roe"}
    )
    out = _ok(client.put(url, json={"contact_id": rep["id"], "notes": "Rush"}))
    assert out["contact_name"] == "Lee Rep"


def test_an_issued_document_prints_the_name_it_was_issued_with(client, seed_accounts):
    """Renamed afterwards, the contact's new name is on the contact list and
    on new documents; the invoice and purchase order already issued keep
    printing the name they were issued with."""
    cust = _customer(client)
    who = _contact(client, cust)
    inv = _invoice(client, cust, contact_id=who["id"])
    vend = _vendor(client)
    rep = _contact(client, vend, "vendors", first_name="Lee", last_name="Rep")
    po = _po(client, vend, contact_id=rep["id"])
    client.put(
        f"/api/customers/{cust['id']}/contacts/{who['id']}",
        json={"first_name": "Morgan"},
    )
    client.put(
        f"/api/vendors/{vend['id']}/contacts/{rep['id']}", json={"last_name": "Roe"}
    )
    html = client.get(f"/api/invoices/{inv['id']}/print-preview").text
    assert "Attn: Avery Quill" in html and "Morgan" not in html
    html = client.get(f"/api/purchase-orders/{po['id']}/print-preview").text
    assert "Attn: Lee Rep" in html and "Lee Roe" not in html
    assert _ok(client.get(f"/api/invoices/{inv['id']}"))["contact_name"] == (
        "Avery Quill"
    )
    listed = _ok(client.get(f"/api/invoices?customer_id={cust['id']}"))
    assert [i["contact_name"] for i in listed] == ["Avery Quill"]
    fresh = _invoice(client, cust, contact_id=who["id"])
    assert fresh["contact_name"] == "Morgan Quill"


def test_moving_the_document_to_another_owner_clears_it(client, seed_accounts):
    cust, other = _customer(client), _customer(client, "Pine Mart")
    who = _contact(client, cust)
    for doc, url in (
        (_invoice(client, cust, contact_id=who["id"]), "/api/invoices"),
        (_estimate(client, cust, contact_id=who["id"]), "/api/estimates"),
    ):
        out = _ok(client.put(f"{url}/{doc['id']}", json={"customer_id": other["id"]}))
        assert (out["contact_id"], out["contact_name"]) == (None, None), url
    vend, vend2 = _vendor(client), _vendor(client, "Pine Supply")
    rep = _contact(client, vend, "vendors", first_name="Lee")
    po = _po(client, vend, contact_id=rep["id"])
    out = _ok(
        client.put(f"/api/purchase-orders/{po['id']}", json={"vendor_id": vend2["id"]})
    )
    assert (out["contact_id"], out["contact_name"]) == (None, None)


def test_a_contact_row_gone_leaves_the_name_on_the_document(
    client, seed_accounts, db_session
):
    cust = _customer(client)
    who = _contact(client, cust)
    inv = _invoice(client, cust, contact_id=who["id"])
    db_session.query(Invoice).filter(Invoice.id == inv["id"]).update(
        {"contact_id": None}
    )
    db_session.query(Contact).filter(Contact.id == who["id"]).delete()
    db_session.commit()
    got = _ok(client.get(f"/api/invoices/{inv['id']}"))
    assert (got["contact_id"], got["contact_name"]) == (None, "Avery Quill")
    # an edit that does not name it keeps the name, and it still prints
    _ok(client.put(f"/api/invoices/{inv['id']}", json={"notes": "Thanks"}))
    html = client.get(f"/api/invoices/{inv['id']}/print-preview").text
    assert '<span class="attn">Attn: Avery Quill</span></div>' in html


def test_convert_and_duplicate_carry_it(client, seed_accounts):
    cust = _customer(client)
    who = _contact(client, cust)
    est = _estimate(client, cust, contact_id=who["id"])
    inv = _ok(client.post(f"/api/estimates/{est['id']}/convert"))
    assert (inv["contact_id"], inv["contact_name"]) == (who["id"], "Avery Quill")
    copy = _ok(client.post(f"/api/invoices/{inv['id']}/duplicate"))
    assert (copy["contact_id"], copy["contact_name"]) == (who["id"], "Avery Quill")


# ── the send ─────────────────────────────────────────────────────────────


def test_attn_chooses_no_recipient(client, seed_accounts, monkeypatch):
    """The Receives boxes alone choose the To and CC: a contact picked for
    Attn that does not receive invoices is not written to."""
    import app.routes.invoices.documents as inv_routes
    import app.services.email_service as es

    sent = []
    monkeypatch.setattr(
        es,
        "send_email",
        lambda db, to_email, subject, html_body, **kw: sent.append(
            (to_email, kw.get("cc"))
        )
        or True,
    )
    monkeypatch.setattr(inv_routes, "generate_invoice_pdf", lambda *a, **k: b"%PDF-")
    client.put("/api/settings", json={"smtp_host": "smtp.example.com"})
    cust = _customer(client)
    who = _contact(client, cust, email="avery@harbor.test")
    _contact(
        client,
        cust,
        first_name="Blake",
        email="blake@harbor.test",
        receives_invoices=True,
    )
    inv = _invoice(client, cust, contact_id=who["id"])
    _ok(client.post(f"/api/invoices/{inv['id']}/email", json={}))
    assert sent[-1] == ("office@harbor.test", ["blake@harbor.test"])


# ── the printed page ─────────────────────────────────────────────────────

LINE_OF = {
    "invoice_pdf.html": "{% if attn %}"
    '<span class="attn">Attn: {{ attn }}</span>{% endif %}',
    "purchase_order_pdf.html": "{% if attn %}"
    '<span class="attn">Attn: {{ attn }}</span>{% endif %}',
    "estimate_pdf.html": "{% if est.contact_name %}"
    '<span class="attn">Attn: {{ est.contact_name }}</span>{% endif %}',
    "credit_memo_pdf.html": "{% if cm.contact_name %}"
    '<span class="attn">Attn: {{ cm.contact_name }}</span>{% endif %}',
}


def _before(name):
    """The template as it was before the Attn line: the same text with the
    line taken out (the line is the only change to it that prints)."""
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    assert text.count(LINE_OF[name]) == 1, name
    return text.replace(LINE_OF[name], "")


def _render_both(monkeypatch, name, render):
    from app.services import pdf_service

    after = render()
    env = pdf_service._jinja_env
    real = env.get_template
    old = env.from_string(_before(name))
    monkeypatch.setattr(
        env, "get_template", lambda n, *a, **k: old if n == name else real(n, *a, **k)
    )
    before = render()
    monkeypatch.setattr(env, "get_template", real)
    return before, after


def test_no_contact_prints_byte_for_byte_as_before(
    client, seed_accounts, db_session, monkeypatch
):
    from app.services.pdf_service import (
        _render,
        render_credit_memo_html,
        render_invoice_html,
    )
    from app.services.settings_service import get_all_settings

    cust = _customer(client)
    _contact(client, cust)  # a contact on file, none picked
    inv = db_session.get(Invoice, _invoice(client, cust, po_number="PO-77")["id"])
    sr = db_session.get(Invoice, _sales_receipt(client, cust)["id"])
    est = db_session.get(Estimate, _estimate(client, cust)["id"])
    cm = db_session.get(CreditMemo, _credit_memo(client, cust)["id"])
    vend = _vendor(client)
    _contact(client, vend, "vendors", first_name="Lee")
    po = db_session.get(PurchaseOrder, _po(client, vend)["id"])
    company = get_all_settings(db_session)

    for name, render in (
        ("invoice_pdf.html", lambda: render_invoice_html(inv, company)),
        ("invoice_pdf.html", lambda: render_invoice_html(sr, company)),
        ("estimate_pdf.html", lambda: _render("estimate_pdf.html", company, est=est)),
        ("credit_memo_pdf.html", lambda: render_credit_memo_html(cm, company)),
        (
            "purchase_order_pdf.html",
            lambda: _render("purchase_order_pdf.html", company, po=po),
        ),
    ):
        before, after = _render_both(monkeypatch, name, render)
        assert "Harbor Supply" in after or "Ridge Lumber" in after
        assert after == before, name
        assert "Attn:" not in after


def test_a_contact_picked_prints_on_the_blocks_heading_line(client, seed_accounts):
    cust = _customer(client)
    who = _contact(client, cust)
    vend = _vendor(client)
    rep = _contact(client, vend, "vendors", first_name="Lee", last_name="Rep")
    for url, name, attn in (
        (
            f"/api/invoices/{_invoice(client, cust, contact_id=who['id'])['id']}",
            "Harbor Supply",
            "Avery Quill",
        ),
        (
            f"/api/invoices/{_sales_receipt(client, cust, contact_id=who['id'])['id']}",
            "Harbor Supply",
            "Avery Quill",
        ),
        (
            f"/api/estimates/{_estimate(client, cust, contact_id=who['id'])['id']}",
            "Harbor Supply",
            "Avery Quill",
        ),
        (
            f"/api/credit-memos/"
            f"{_credit_memo(client, cust, contact_id=who['id'])['id']}",
            "Harbor Supply",
            "Avery Quill",
        ),
        (
            f"/api/purchase-orders/{_po(client, vend, contact_id=rep['id'])['id']}",
            "Ridge Lumber",
            "Lee Rep",
        ),
    ):
        html = client.get(f"{url}/print-preview").text
        line = f'<span class="attn">Attn: {attn}</span>'
        assert html.count(line) == 1, url
        # at the end of the block's heading (Bill To, Vendor), and the name
        # under the heading is followed by the address as it always was
        assert line + "</div>" in html, url
        assert f"<strong>{name}</strong><br>\n" in html, url


def test_the_templates_print_it_on_the_heading_and_out_of_the_flow():
    for name, line in LINE_OF.items():
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        # inside the heading's own element, with not one character added to
        # a page that has none picked
        assert text.count(line + "</div>\n") == 1, name
        assert text.count('class="attn"') == 1, name
        # out of the flow, so it can push nothing, and on one line however
        # long the name is
        rule = text.split(".address-label .attn {", 1)[1].split("}", 1)[0]
        for part in (
            "position: absolute;",
            "white-space: nowrap;",
            "overflow: hidden;",
            "text-overflow: ellipsis;",
        ):
            assert part in rule, (name, part)
        assert ".address-label { position: relative; }" in text, name


def _boxes(box, out):
    """Every box WeasyPrint laid out on the page, as (tag, class, text, x, y,
    width, height), the Attn box and the text inside it left out."""
    el = getattr(box, "element", None)
    if el is not None and "attn" in (el.get("class") or "").split():
        return
    out.append(
        (
            getattr(box, "element_tag", None),
            el.get("class") if el is not None else None,
            getattr(box, "text", None),
            round(box.position_x, 3),
            round(box.position_y, 3),
            round(box.width, 3) if isinstance(box.width, (int, float)) else box.width,
            (
                round(box.height, 3)
                if isinstance(box.height, (int, float))
                else box.height
            ),
        )
    )
    for child in getattr(box, "children", None) or ():
        _boxes(child, out)


def _attn_box(box):
    el = getattr(box, "element", None)
    if el is not None and "attn" in (el.get("class") or "").split():
        return box
    for child in getattr(box, "children", None) or ():
        found = _attn_box(child)
        if found is not None:
            return found
    return None


def _label_box(box, attn):
    """The heading's own block, the one the Attn box is placed against."""
    for child in getattr(box, "children", None) or ():
        found = _label_box(child, attn)
        if found is not None:
            return found
    el = getattr(box, "element", None)
    if (
        el is not None
        and el.get("class") == "address-label"
        and type(box).__name__ == "BlockBox"
        and _attn_box(box) is attn
    ):
        return box
    return None


def test_a_contact_moves_nothing_else_on_the_printed_page(
    client, seed_accounts, db_session, monkeypatch
):
    """The owner's rule for #1231: a contact must not disturb print. Each
    document is laid out twice by the PDF engine, as it is and from the
    template without the Attn line, and every other box on the page is in
    the same place at the same size. A long name stays on the heading's
    line, inside the block."""
    import pytest

    weasyprint = pytest.importorskip("weasyprint")
    from app.services.pdf_service import (
        _render,
        render_credit_memo_html,
        render_invoice_html,
    )
    from app.services.settings_service import get_all_settings

    cust = _customer(client)
    vend = _vendor(client)
    company = get_all_settings(db_session)
    long = {
        "first_name": "Maximilian Alexander",
        "last_name": "Featherstonehaugh-Worthington of the Lakes",
    }
    for who_kw in ({}, long):
        who = _contact(client, cust, **who_kw)
        rep = _contact(client, vend, "vendors", **who_kw)
        inv = db_session.get(
            Invoice, _invoice(client, cust, contact_id=who["id"])["id"]
        )
        sr = db_session.get(
            Invoice, _sales_receipt(client, cust, contact_id=who["id"])["id"]
        )
        est = db_session.get(
            Estimate, _estimate(client, cust, contact_id=who["id"])["id"]
        )
        cm = db_session.get(
            CreditMemo, _credit_memo(client, cust, contact_id=who["id"])["id"]
        )
        po = db_session.get(
            PurchaseOrder, _po(client, vend, contact_id=rep["id"])["id"]
        )
        for name, render in (
            ("invoice_pdf.html", lambda: render_invoice_html(inv, company)),
            ("invoice_pdf.html", lambda: render_invoice_html(sr, company)),
            (
                "estimate_pdf.html",
                lambda: _render("estimate_pdf.html", company, est=est),
            ),
            ("credit_memo_pdf.html", lambda: render_credit_memo_html(cm, company)),
            (
                "purchase_order_pdf.html",
                lambda: _render("purchase_order_pdf.html", company, po=po),
            ),
        ):
            before, after = _render_both(monkeypatch, name, render)
            assert "Attn:" in after and "Attn:" not in before, name
            without = weasyprint.HTML(string=before).render()
            with_it = weasyprint.HTML(string=after).render()
            assert len(with_it.pages) == len(without.pages) == 1, name
            was, now = [], []
            _boxes(without.pages[0]._page_box, was)
            _boxes(with_it.pages[0]._page_box, now)
            assert now == was, name
            # the Attn box itself: on the heading's line, inside the block,
            # one line high
            root = with_it.pages[0]._page_box
            attn = _attn_box(root)
            label = _label_box(root, attn)
            assert attn is not None and label is not None, name
            assert attn.position_y == label.content_box_y(), name
            right = attn.position_x + attn.margin_width()
            assert abs(right - (label.content_box_x() + label.width)) < 0.01, name
            assert attn.width <= label.width * 0.62 + 0.01, name
            assert attn.height <= label.height + 0.01, name


# ── the screens ──────────────────────────────────────────────────────────


def _src(name):
    return (JS / name).read_text(encoding="utf-8")


def test_the_five_forms_and_views_carry_it():
    for page, prefix, var in (
        ("invoices.js", "inv", "inv"),
        ("estimates.js", "est", "est"),
        ("credit_memos.js", "cm", "cm"),
        ("sales_receipts.js", "sr", "sr"),
        ("purchase_orders.js", "po", "po"),
    ):
        src = _src(page)
        assert f'<label for="{prefix}-contact-select">Attn:</label>' in src, page
        assert f'<select name="contact_id" id="{prefix}-contact-select">' in src, page
        assert "ContactsPanel.contactOptions(" in src, page
        assert "ContactsPanel.contactPayload(form)" in src, page
        view = (
            f"${{{var}.contact_name ? `<strong>Attn:</strong> "
            f"${{escapeHtml({var}.contact_name)}}<br>` : ''}}"
        )
        assert view in src, page
    panel = _src("contacts.js")
    # the saved name stays listed, and a save leaves it
    assert '<option value="kept" selected>' in panel
    assert "select.value === 'kept'" in panel


# ── the migration ────────────────────────────────────────────────────────

REVISION = "c2331b2a7c02"
BELOW = "e1568d2f7a3c"
NEW_PICK = ("estimates", "credit_memos")
SAVED_NAME = ("invoices", "estimates", "credit_memos", "purchase_orders")


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO vendors (id, name, is_active) VALUES (1, 'V', true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO purchase_orders (id, po_number, vendor_id, date,"
                    " commitment_type, retainage_released, tax_rate) VALUES"
                    " (1, 'PO-1', 1, '2026-06-01', 'po', 0, 0)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        for table in SAVED_NAME:
            cols = {c["name"] for c in insp.get_columns(table)}
            assert {"contact_id", "contact_name"} <= cols, table
        for table in NEW_PICK:
            fks = [
                f
                for f in insp.get_foreign_keys(table)
                if f["constrained_columns"] == ["contact_id"]
            ]
            assert [f["referred_table"] for f in fks] == ["contacts"], table
            assert fks[0]["options"].get("ondelete") == "SET NULL", table
            assert f"ix_{table}_contact_id" in {
                i["name"] for i in insp.get_indexes(table)
            }, table
        with engine.begin() as conn:
            # a document already there names nobody
            assert conn.execute(
                sa.text(
                    "SELECT po_number, contact_id, contact_name FROM purchase_orders"
                )
            ).fetchall() == [("PO-1", None, None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        for table in SAVED_NAME:
            cols = {c["name"] for c in insp.get_columns(table)}
            assert "contact_name" not in cols, table
            # the column b1231f7a9c2e added stays on its two tables
            assert ("contact_id" in cols) == (table not in NEW_PICK), table
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT po_number FROM purchase_orders")
            ).fetchall() == [("PO-1",)]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_sits_on_the_bill_line_equipment_step():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "attention.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
