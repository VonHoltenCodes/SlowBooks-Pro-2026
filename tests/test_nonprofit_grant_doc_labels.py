"""A job's Cost Detail and Transactions rows carry each invoice's own
document name (doc_label), from the rule its printed page uses: on a
nonprofit a program-fee invoice is an Invoice, a flagged pledge a Pledge
and a sales receipt a Donation Receipt; a business's rows say Invoice and
Sales Receipt. An invoice's void carries the invoice's name too, so a
voided program-fee invoice is not called a pledge. Rows that are not
invoices carry none."""


def _nonprofit(client):
    assert (
        client.put("/api/settings", json={"company_type": "nonprofit"}).status_code
        == 200
    )
    client.post("/api/nonprofit/setup-accounts")


def _documents(client, customer_id, nonprofit):
    job = client.post(
        "/api/jobs", json={"customer_id": customer_id, "name": "Literacy Program"}
    )
    assert job.status_code in (200, 201), job.text
    job_id = job.json()["id"]
    body = {
        "customer_id": customer_id,
        "job_id": job_id,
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
            "job_id": job_id,
            "date": "2026-03-03",
            "tax_rate": "0",
            "method": "Cash",
            "lines": [{"description": "Bake sale", "quantity": 1, "rate": "40"}],
        },
    )
    assert r.status_code in (200, 201), r.text
    made["receipt"] = r.json()["invoice"]["id"]
    return job_id, made


def _tree_lines(node):
    """Every posted line anywhere in the cost tree."""
    if isinstance(node, dict):
        if "source_type" in node and "transaction_id" in node:
            yield node
        for value in node.values():
            yield from _tree_lines(value)
    elif isinstance(node, list):
        for value in node:
            yield from _tree_lines(value)


def _labels(rows):
    return {
        r["source_id"]: r["doc_label"] for r in rows if r["source_type"] == "invoice"
    }


def test_nonprofit_rows_name_each_document(client, seed_accounts, seed_customer):
    _nonprofit(client)
    job_id, made = _documents(client, seed_customer.id, nonprofit=True)
    want = {
        made["pledge"]: "Pledge",
        made["invoice"]: "Invoice",
        made["receipt"]: "Donation Receipt",
    }
    rows = client.get(f"/api/jobs/{job_id}/transactions").json()
    assert _labels(rows) == want
    tree = list(_tree_lines(client.get(f"/api/jobs/{job_id}/cost-tree").json()))
    assert _labels(tree) == want


def test_business_rows_keep_their_names(client, seed_accounts, seed_customer):
    job_id, made = _documents(client, seed_customer.id, nonprofit=False)
    want = {made["invoice"]: "Invoice", made["receipt"]: "Sales Receipt"}
    rows = client.get(f"/api/jobs/{job_id}/transactions").json()
    assert _labels(rows) == want
    tree = list(_tree_lines(client.get(f"/api/jobs/{job_id}/cost-tree").json()))
    assert _labels(tree) == want


def test_rows_that_are_not_invoices_carry_no_label():
    from types import SimpleNamespace

    from app.services.jobs_service import doc_label_for, invoice_doc_labels

    labels = {5: "Pledge"}
    for source in ("bill", "job_cost", "credit_memo_void", "sales_receipt", None):
        assert (
            doc_label_for(SimpleNamespace(source_type=source, source_id=5), labels)
            is None
        )
    assert (
        doc_label_for(SimpleNamespace(source_type="invoice", source_id=5), labels)
        == "Pledge"
    )
    # an invoice's void and edit carry its id, so they take its name
    for source in ("invoice_void", "invoice_edit"):
        assert (
            doc_label_for(SimpleNamespace(source_type=source, source_id=5), labels)
            == "Pledge"
        )
    # no invoice among the rows: nothing is looked up
    assert (
        invoice_doc_labels(None, [SimpleNamespace(source_type="bill", source_id=1)])
        == {}
    )


def test_a_voided_program_fee_invoice_keeps_its_name(
    client, seed_accounts, seed_customer
):
    _nonprofit(client)
    job_id, made = _documents(client, seed_customer.id, nonprofit=True)
    for kind in ("invoice", "pledge"):
        r = client.post(f"/api/invoices/{made[kind]}/void")
        assert r.status_code == 200, r.text
    want = {made["invoice"]: "Invoice", made["pledge"]: "Pledge"}
    rows = client.get(f"/api/jobs/{job_id}/transactions").json()
    voids = {
        r["source_id"]: r["doc_label"]
        for r in rows
        if r["source_type"] == "invoice_void"
    }
    assert voids == want
    tree = list(_tree_lines(client.get(f"/api/jobs/{job_id}/cost-tree").json()))
    voids = {
        r["source_id"]: r["doc_label"]
        for r in tree
        if r["source_type"] == "invoice_void"
    }
    assert voids == want
