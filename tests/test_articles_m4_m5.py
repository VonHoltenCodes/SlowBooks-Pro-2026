"""Two sentences the 2.32.2 gate's Mac read (M-4, M-5).

M-4: the chart import's preview said "is a asset type"; the article
agrees with the type ("an asset", "an equity", "an income", "an expense",
"a liability").

M-5: a nonprofit's refusal to void an invoice by editing its status named
POST /api/pledges/N/void, which is no route: the path is said as it is."""

import io

from tests.test_nonprofit_refusal_doc_names import _invoice, _nonprofit


def _preview(client, text):
    return client.post(
        "/api/csv/import/accounts",
        files={"file": ("chart.csv", io.BytesIO(text.encode("utf-8")), "text/csv")},
    ).json()


def test_the_chart_import_says_an_asset_type(client, seed_accounts):
    plan = _preview(
        client,
        "Number,Name,Type,Detail Type\n"
        "7801,Odd A,expense,Other Current Asset\n"
        "1801,Odd B,asset,Other Current Liability\n",
    )
    notes = " ".join(plan["errors"])
    assert "is an asset type" in notes, plan
    assert "is a liability type" in notes, plan
    assert " a asset" not in notes


def _void_by_status(client, invoice_id):
    r = client.put(f"/api/invoices/{invoice_id}", json={"status": "void"})
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def test_a_nonprofit_is_pointed_at_the_route_that_exists(
    client, db_session, seed_accounts, seed_customer
):
    _nonprofit(client)
    inv = _invoice(client, seed_customer.id, pledge=True)
    detail = _void_by_status(client, inv["id"])
    assert f"use POST /api/invoices/{inv['id']}/void" in detail
    assert "/api/pledges/" not in detail
    assert detail.startswith("A pledge is voided with its void action")


def test_a_business_reads_the_refusal_as_before(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id)
    assert _void_by_status(client, inv["id"]) == (
        "An invoice is voided with its void action, not by editing its "
        f"status: use POST /api/invoices/{inv['id']}/void"
    )
