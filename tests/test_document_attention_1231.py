"""Attention: the contact a document is addressed to (#1231, 2.33.1).

An invoice, a sales receipt, an estimate and a credit memo may pick one of
the customer's contacts, and a purchase order one of the vendor's: saved
on the document with the contact's name as it was, shown on the View, and
printed as one "Attn: <name>" line at the top of the address block, only
when a contact was picked. A document with none prints exactly as it did:
the page with no contact is compared byte for byte with the one the
template made before the line was added. Who an emailed document goes to
is still the Receives boxes' to choose.
"""

from pathlib import Path

from app.models.contacts import Contact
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
    inv = _invoice(client, cust, attn_contact_id=who["id"])
    assert (inv["attn_contact_id"], inv["attn_name"]) == (who["id"], "Avery Quill")
    est = _estimate(client, cust, attn_contact_id=who["id"])
    assert est["attn_name"] == "Avery Quill"
    cm = _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": cust["id"],
                "date": "2026-06-01",
                "tax_rate": 0,
                "lines": [LINE],
                "attn_contact_id": who["id"],
            },
        )
    )
    assert cm["attn_name"] == "Avery Quill"
    sr = _ok(
        client.post(
            "/api/sales-receipts",
            json={
                "customer_id": cust["id"],
                "date": "2026-06-01",
                "tax_rate": 0,
                "method": "cash",
                "lines": [LINE],
                "attn_contact_id": who["id"],
            },
        )
    )
    assert sr["invoice"]["attn_name"] == "Avery Quill"
    vend = _vendor(client)
    rep = _contact(client, vend, "vendors", first_name="Lee", last_name="Rep")
    po = _po(client, vend, attn_contact_id=rep["id"])
    assert (po["attn_contact_id"], po["attn_name"]) == (rep["id"], "Lee Rep")
    # read back the same
    assert _ok(client.get(f"/api/purchase-orders/{po['id']}"))["attn_name"] == (
        "Lee Rep"
    )
    assert _ok(client.get(f"/api/estimates/{est['id']}"))["attn_name"] == (
        "Avery Quill"
    )
    # none picked: none saved
    plain = _invoice(client, cust)
    assert (plain["attn_contact_id"], plain["attn_name"]) == (None, None)


def test_only_an_active_contact_of_the_documents_own_customer_or_vendor(
    client, seed_accounts
):
    cust, other = _customer(client), _customer(client, "Pine Mart")
    theirs = _contact(client, other, first_name="Blake")
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust["id"],
            "date": "2026-06-01",
            "tax_rate": 0,
            "lines": [LINE],
            "attn_contact_id": theirs["id"],
        },
    )
    assert r.status_code == 422
    assert "not one of this customer's contacts" in r.json()["detail"]
    gone = _contact(client, cust, first_name="Casey")
    client.delete(f"/api/customers/{cust['id']}/contacts/{gone['id']}")
    r = client.post(
        "/api/estimates",
        json={
            "customer_id": cust["id"],
            "date": "2026-06-01",
            "tax_rate": 0,
            "lines": [LINE],
            "attn_contact_id": gone["id"],
        },
    )
    assert r.status_code == 422
    assert "That contact is inactive." in r.json()["detail"]
    # a customer's contact is no purchase order's
    vend = _vendor(client)
    mine = _contact(client, cust, first_name="Drew")
    r = client.post(
        "/api/purchase-orders",
        json={
            "vendor_id": vend["id"],
            "date": "2026-06-01",
            "lines": [{"description": "Studs", "quantity": 1, "rate": 5}],
            "attn_contact_id": mine["id"],
        },
    )
    assert r.status_code == 422
    assert "not one of this vendor's contacts" in r.json()["detail"]


def test_an_edit_keeps_changes_or_clears_it(client, seed_accounts):
    cust = _customer(client)
    first = _contact(client, cust)
    second = _contact(client, cust, first_name="Blake", last_name="Ward")
    inv = _invoice(client, cust, attn_contact_id=first["id"])
    url = f"/api/invoices/{inv['id']}"
    # left out: kept
    assert _ok(client.put(url, json={"notes": "Thanks"}))["attn_name"] == (
        "Avery Quill"
    )
    # the same contact sent back keeps the name saved, even after a rename
    client.put(
        f"/api/customers/{cust['id']}/contacts/{first['id']}",
        json={"last_name": "Quill-Ward"},
    )
    out = _ok(client.put(url, json={"attn_contact_id": first["id"]}))
    assert out["attn_name"] == "Avery Quill"
    # made inactive afterwards: still the document's
    client.delete(f"/api/customers/{cust['id']}/contacts/{first['id']}")
    out = _ok(client.put(url, json={"attn_contact_id": first["id"]}))
    assert out["attn_name"] == "Avery Quill"
    # another contact: its name now
    out = _ok(client.put(url, json={"attn_contact_id": second["id"]}))
    assert (out["attn_contact_id"], out["attn_name"]) == (second["id"], "Blake Ward")
    # none
    out = _ok(client.put(url, json={"attn_contact_id": None}))
    assert (out["attn_contact_id"], out["attn_name"]) == (None, None)


def test_moving_the_document_to_another_owner_clears_it(client, seed_accounts):
    cust, other = _customer(client), _customer(client, "Pine Mart")
    who = _contact(client, cust)
    inv = _invoice(client, cust, attn_contact_id=who["id"])
    out = _ok(
        client.put(f"/api/invoices/{inv['id']}", json={"customer_id": other["id"]})
    )
    assert (out["attn_contact_id"], out["attn_name"]) == (None, None)
    est = _estimate(client, cust, attn_contact_id=who["id"])
    out = _ok(
        client.put(f"/api/estimates/{est['id']}", json={"customer_id": other["id"]})
    )
    assert out["attn_name"] is None
    vend, vend2 = _vendor(client), _vendor(client, "Pine Supply")
    rep = _contact(client, vend, "vendors", first_name="Lee")
    po = _po(client, vend, attn_contact_id=rep["id"])
    out = _ok(
        client.put(f"/api/purchase-orders/{po['id']}", json={"vendor_id": vend2["id"]})
    )
    assert out["attn_name"] is None


def test_a_contact_row_gone_leaves_the_name_on_the_document(
    client, seed_accounts, db_session
):
    cust = _customer(client)
    who = _contact(client, cust)
    inv = _invoice(client, cust, attn_contact_id=who["id"])
    db_session.query(Invoice).filter(Invoice.id == inv["id"]).update(
        {"attn_contact_id": None}
    )
    db_session.query(Contact).filter(Contact.id == who["id"]).delete()
    db_session.commit()
    got = _ok(client.get(f"/api/invoices/{inv['id']}"))
    assert (got["attn_contact_id"], got["attn_name"]) == (None, "Avery Quill")
    # an edit that does not name it keeps the name, and it still prints
    _ok(client.put(f"/api/invoices/{inv['id']}", json={"notes": "Thanks"}))
    html = client.get(f"/api/invoices/{inv['id']}/print-preview").text
    assert "Attn: Avery Quill<br>" in html


def test_convert_and_duplicate_carry_it(client, seed_accounts):
    cust = _customer(client)
    who = _contact(client, cust)
    est = _estimate(client, cust, attn_contact_id=who["id"])
    inv = _ok(client.post(f"/api/estimates/{est['id']}/convert"))
    assert inv["attn_name"] == "Avery Quill"
    copy = _ok(client.post(f"/api/invoices/{inv['id']}/duplicate"))
    assert copy["attn_name"] == "Avery Quill"


# ── the send ─────────────────────────────────────────────────────────────


def test_attention_chooses_no_recipient(client, seed_accounts, monkeypatch):
    """The Receives boxes alone choose the To and CC: a contact picked for
    Attention that does not receive invoices is not written to."""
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
    inv = _invoice(client, cust, attn_contact_id=who["id"])
    _ok(client.post(f"/api/invoices/{inv['id']}/email", json={}))
    assert sent[-1] == ("office@harbor.test", ["blake@harbor.test"])


# ── the printed page ─────────────────────────────────────────────────────

SNIPPET = "{% if X.attn_name %}Attn: {{ X.attn_name }}<br>{% endif %}"


def _before(name, var):
    """The template as it was before the Attn line: the same text with the
    line taken out (the line is the only change to it)."""
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    snippet = SNIPPET.replace("X", var)
    assert text.count(snippet) == 1, name
    return text.replace(snippet, "")


def _render_both(monkeypatch, name, var, render):
    from app.services import pdf_service

    after = render()
    env = pdf_service._jinja_env
    real = env.get_template
    old = env.from_string(_before(name, var))
    monkeypatch.setattr(
        env, "get_template", lambda n, *a, **k: old if n == name else real(n, *a, **k)
    )
    before = render()
    monkeypatch.setattr(env, "get_template", real)
    return before, after


def _company(db):
    from app.services.settings_service import get_all_settings

    return get_all_settings(db)


def test_no_contact_prints_byte_for_byte_as_before(
    client, seed_accounts, db_session, monkeypatch
):
    from app.services.pdf_service import _render, render_invoice_html

    cust = _customer(client)
    _contact(client, cust)  # a contact on file, none picked
    inv_id = _invoice(client, cust, po_number="PO-77")["id"]
    vend = _vendor(client)
    _contact(client, vend, "vendors", first_name="Lee")
    po_id = _po(client, vend)["id"]
    company = _company(db_session)
    inv = db_session.get(Invoice, inv_id)
    po = db_session.get(PurchaseOrder, po_id)
    est = db_session.get(Estimate, _estimate(client, cust)["id"])

    for name, var, render in (
        ("invoice_pdf.html", "inv", lambda: render_invoice_html(inv, company)),
        (
            "purchase_order_pdf.html",
            "po",
            lambda: _render("purchase_order_pdf.html", company, po=po),
        ),
        (
            "estimate_pdf.html",
            "est",
            lambda: _render("estimate_pdf.html", company, est=est),
        ),
    ):
        before, after = _render_both(monkeypatch, name, var, render)
        assert "Harbor Supply" in after or "Ridge Lumber" in after
        assert after == before, name
        assert "Attn:" not in after


def test_a_contact_picked_prints_one_line_at_the_top_of_the_address(
    client, seed_accounts
):
    cust = _customer(client)
    who = _contact(client, cust)
    inv = _invoice(client, cust, attn_contact_id=who["id"])
    html = client.get(f"/api/invoices/{inv['id']}/print-preview").text
    assert html.count("Attn: Avery Quill<br>") == 1
    block = html[html.index('<div class="address-text">') :]
    # the first line of the Bill To block, above the customer's name
    assert block.index("Attn: Avery Quill") < block.index("<strong>Harbor Supply")
    vend = _vendor(client)
    rep = _contact(client, vend, "vendors", first_name="Lee", last_name="Rep")
    po = _po(client, vend, attn_contact_id=rep["id"])
    html = client.get(f"/api/purchase-orders/{po['id']}/print-preview").text
    block = html[html.index('<div class="address-text">') :]
    assert block.index("Attn: Lee Rep<br>") < block.index("<strong>Ridge Lumber")
    est = _estimate(client, cust, attn_contact_id=who["id"])
    html = client.get(f"/api/estimates/{est['id']}/print-preview").text
    assert html.count("Attn: Avery Quill<br>") == 1


def test_the_four_templates_print_it_on_the_address_blocks_first_line():
    for name, var in (
        ("invoice_pdf.html", "inv"),
        ("estimate_pdf.html", "est"),
        ("credit_memo_pdf.html", "cm"),
        ("purchase_order_pdf.html", "po"),
    ):
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        line = '<div class="address-text">' + SNIPPET.replace("X", var)
        # on the line that opens the block, so a page with none picked has
        # not one character more
        assert text.count(line) == 1, name


# ── the screens ──────────────────────────────────────────────────────────


def _src(name):
    return (JS / name).read_text(encoding="utf-8")


def test_the_five_forms_and_views_carry_it():
    for page, form, prefix, owner, kind in (
        ("invoices.js", "#invoice-form", "inv", "customer_id", "customers"),
        ("estimates.js", "#est-form", "est", "customer_id", "customers"),
        ("credit_memos.js", "#cm-form", "cm", "customer_id", "customers"),
        ("sales_receipts.js", "#sales-receipt-form", "sr", "customer_id", "customers"),
        ("purchase_orders.js", "#po-form", "po", "vendor_id", "vendors"),
    ):
        src = _src(page)
        assert f"ContactsPanel.attnGroupHtml('{prefix}'" in src, page
        assert f"ContactsPanel.watchAttn($('{form}'), '{owner}', '{kind}')" in src
        assert "ContactsPanel.attnPayload(form)" in src, page
        assert "ContactsPanel.attnViewHtml(" in src, page
    panel = _src("contacts.js")
    # the box has its label, and the saved name stays listed
    assert '<label for="${idPrefix}-attn">Attention' in panel
    assert 'id="${idPrefix}-attn" name="attn_contact_id"' in panel
    assert '<option value="kept" selected>' in panel


# ── the migration ────────────────────────────────────────────────────────

REVISION = "c2331b2a7c02"
BELOW = "c2331a1e5f01"
TABLES = ("invoices", "estimates", "credit_memos", "purchase_orders")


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
        for table in TABLES:
            cols = {c["name"] for c in insp.get_columns(table)}
            assert {"attn_contact_id", "attn_name"} <= cols, table
            fks = [
                f
                for f in insp.get_foreign_keys(table)
                if f["constrained_columns"] == ["attn_contact_id"]
            ]
            assert [f["referred_table"] for f in fks] == ["contacts"], table
        with engine.begin() as conn:
            # a document already there names nobody
            assert conn.execute(
                sa.text(
                    "SELECT po_number, attn_contact_id, attn_name FROM purchase_orders"
                )
            ).fetchall() == [("PO-1", None, None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        for table in TABLES:
            cols = {c["name"] for c in insp.get_columns(table)}
            assert not {"attn_contact_id", "attn_name"} & cols, table
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT po_number FROM purchase_orders")
            ).fetchall() == [("PO-1",)]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_sits_on_the_vendor_contacts_step():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "attention.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
