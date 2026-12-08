"""A nonprofit's ledger and refusals name each invoice by its own document.

A nonprofit has pledges and program-fee invoices (and donation receipts).
The General Ledger, an account's drill-down and the P&L Detail (screen, PDF
and CSV) call a program-fee invoice's rows "Invoice" and a pledge's
"Pledge", by the rule its printed page uses; the void of either keeps that
name. A refusal about one invoice names it the same way, past the
vocabulary swap every error body crosses. A business reads "Invoice" on
every invoice row, as it always has, and no figure changes."""

from app.services.bank_register import source_word


def _nonprofit(client):
    assert (
        client.put("/api/settings", json={"company_type": "nonprofit"}).status_code
        == 200
    )
    client.post("/api/nonprofit/setup-accounts")


def _documents(client, customer_id, nonprofit):
    body = {
        "customer_id": customer_id,
        "date": "2026-03-02",
        "terms": "Net 30",
        "tax_rate": "0",
        "lines": [{"description": "Program fee", "quantity": 1, "rate": "100"}],
    }
    made = {}
    kinds = (
        (("pledge", True), ("invoice", False)) if nonprofit else (("invoice", False),)
    )
    for kind, pledge in kinds:
        extra = {"is_pledge": pledge} if nonprofit else {}
        r = client.post("/api/invoices", json={**body, **extra})
        assert r.status_code in (200, 201), r.text
        made[kind] = r.json()["id"]
    r = client.post(
        "/api/sales-receipts",
        json={
            "customer_id": customer_id,
            "date": "2026-03-03",
            "tax_rate": "0",
            "method": "Cash",
            "lines": [{"description": "Bake sale", "quantity": 1, "rate": "40"}],
        },
    )
    assert r.status_code in (200, 201), r.text
    made["receipt"] = r.json()["invoice"]["id"]
    return made


PERIOD = "start_date=2026-03-01&end_date=2026-03-31"


def _gl_names(client):
    """{(source_type, transaction id): doc_label} for the invoice rows."""
    data = client.get(f"/api/reports/general-ledger?{PERIOD}").json()
    return {
        (e["source_type"], e["transaction_id"]): e["doc_label"]
        for a in data["accounts"]
        for e in a["entries"]
        if e["source_type"].startswith("invoice")
    }


def _pl_types(client):
    data = client.get(f"/api/reports/profit-loss-detail?{PERIOD}").json()
    out = []

    def walk(node):
        if isinstance(node, dict):
            if "type" in node and "source_type" in node:
                out.append((node["source_type"], node["type"], node["amount"]))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return out


def test_nonprofit_ledger_rows_name_each_document(client, seed_accounts, seed_customer):
    _nonprofit(client)
    made = _documents(client, seed_customer.id, nonprofit=True)
    names = set(_gl_names(client).values())
    assert names == {"Pledge", "Invoice", "Donation Receipt"}
    types = {(s, t) for s, t, _ in _pl_types(client)}
    assert ("invoice", "Pledge") in types
    assert ("invoice", "Invoice") in types
    assert ("invoice", "Donation Receipt") in types

    # an account's drill-down (and its register) and the Journal view too
    ar = seed_accounts["1100"].id
    rows = client.get(
        f"/api/reports/account-transactions?account_id={ar}&{PERIOD}"
    ).json()["entries"]
    by_txn = {
        e["transaction_id"]: e["doc_label"]
        for e in rows
        if e["source_type"] == "invoice"
    }
    # a row that is no invoice's names none
    assert {e["doc_label"] for e in rows if e["source_type"] != "invoice"} <= {None}
    assert set(by_txn.values()) == {"Pledge", "Invoice", "Donation Receipt"}
    for txn_id, name in by_txn.items():
        assert client.get(f"/api/journal/{txn_id}").json()["doc_label"] == name

    # each void keeps its invoice's name
    for kind in ("invoice", "pledge"):
        r = client.post(f"/api/invoices/{made[kind]}/void")
        assert r.status_code == 200, r.text
    voids = {
        name for (src, _), name in _gl_names(client).items() if src == "invoice_void"
    }
    assert voids == {"Invoice", "Pledge"}
    types = {t for s, t, _ in _pl_types(client) if s == "invoice_void"}
    assert types == {"Invoice void", "Pledge void"}

    # the CSV and the PDF print the same words
    csv = client.get(f"/api/reports/profit-loss-detail/csv?{PERIOD}").text
    # a voided document's rows carry " (void)" after the word
    for word in ("Invoice void", "Pledge void", "Invoice", "Pledge"):
        assert f",{word} (void),2026-03-02," in csv, word
    assert ",Donation Receipt,2026-03-03," in csv
    pdf = client.get(f"/api/reports/profit-loss-detail/pdf?{PERIOD}")
    assert pdf.status_code == 200


def test_business_ledger_reads_invoice_as_before(client, seed_accounts, seed_customer):
    made = _documents(client, seed_customer.id, nonprofit=False)
    assert set(_gl_names(client).values()) == {None}
    types = {t for s, t, _ in _pl_types(client) if s == "invoice"}
    assert types == {"Invoice"}
    client.post(f"/api/invoices/{made['invoice']}/void")
    types = {t for s, t, _ in _pl_types(client) if s == "invoice_void"}
    assert types == {"Invoice void"}


def test_figures_do_not_change_with_the_names(client, seed_accounts, seed_customer):
    _documents(client, seed_customer.id, nonprofit=False)
    before = sorted(a for _, _, a in _pl_types(client))
    _nonprofit(client)
    assert sorted(a for _, _, a in _pl_types(client)) == before


def test_source_word_takes_the_documents_name_for_invoice_rows_only():
    assert source_word("invoice", None, None, "Invoice") == "Invoice"
    assert source_word("invoice_void", None, None, "Pledge") == "Pledge void"
    assert source_word("invoice_edit", None, None, "Invoice") == "Invoice edit"
    assert source_word("bill", None, None, "Invoice") == "Bill"
    assert source_word("invoice") == "Invoice"
    # an import's own word still wins
    assert source_word("invoice", None, "Invoice", "Pledge") == "Invoice (imported)"


def test_a_refusal_names_the_document(client, seed_accounts, seed_customer):
    _nonprofit(client)
    made = _documents(client, seed_customer.id, nonprofit=True)
    for kind, word in (("invoice", "Invoice"), ("pledge", "Pledge")):
        assert client.post(f"/api/invoices/{made[kind]}/void").status_code == 200
        r = client.post(f"/api/invoices/{made[kind]}/void")
        assert r.status_code == 400
        assert r.json()["detail"] == f"{word} already voided"


def test_a_business_refusal_reads_as_before(client, seed_accounts, seed_customer):
    made = _documents(client, seed_customer.id, nonprofit=False)
    assert client.post(f"/api/invoices/{made['invoice']}/void").status_code == 200
    r = client.post(f"/api/invoices/{made['invoice']}/void")
    assert r.json()["detail"] == "Invoice already voided"
    # a paid receipt's refusal reads as it always has
    r = client.post(f"/api/invoices/{made['receipt']}/void")
    assert r.json()["detail"] == (
        "This invoice has payments applied and cannot be voided. "
        "Void the payment(s) first, then void the invoice."
    )
