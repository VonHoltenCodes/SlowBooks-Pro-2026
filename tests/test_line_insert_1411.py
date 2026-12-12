"""A line inserted anywhere (#1411): the grids' Insert line above and Insert
line below put a blank line between two others, and the order the form
shows is the order it sends (each line's place in ``lines``, as #604 set
it). These check, through the API, that a document edited with a line
inserted in the middle, then edited again, is saved and read back in
exactly that order, on every document whose lines can be edited; and that
what an existing line carries is tied to the line itself, never to its
place, so an inserted line takes none of it:

- the job costs an invoice line bills (``invoice_line_costs``, #1206);
- the purchase order line a bill line draws on (``purchase_order_line_id``)
  and the bill line's own id, which an invoice's billed cost points at;
- a purchase order line's billed amount, carried by the line's id (#553).

Sales receipts, credit memos and vendor credits take their lines only when
they are made, so their order is the order sent then (test_line_order.py).
The grids' side is in tests/js/line_grid_1411.test.cjs and
tests/test_browser_line_insert_1411.py.
"""

from decimal import Decimal

import pytest

from app.models.invoices import InvoiceLineCost
from app.models.purchase_orders import PurchaseOrderLine
from tests.test_bill_job_costs_1206 import _cost_line, _invoice, _unbilled
from tests.test_bill_job_costs_1206 import books as _books  # noqa: F401
from tests.test_commitments import SUB_LINES, _convert, _sent_po, _vendor


@pytest.fixture
def books(_books):  # noqa: F811  (the fixture, by its own name here)
    return _books


def _order(lines):
    return [ln["description"] for ln in lines]


def _put(client, url, body):
    r = client.put(url, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _line(name, rate=10, **extra):
    return {"description": name, "quantity": 1, "rate": rate, **extra}


def _row(letter):
    # a description no page prints by itself
    return f"Insert check {letter}."


# --- the order, on every document whose lines are edited ------------------


@pytest.mark.parametrize(
    "kind",
    ["invoices", "estimates", "recurring", "bills", "purchase-orders"],
)
def test_a_line_inserted_in_the_middle_is_saved_and_reopened_where_it_was_put(
    client, seed_accounts, seed_customer, kind
):
    acct = seed_accounts["6000"].id
    extra = {"account_id": acct} if kind == "bills" else {}
    if kind in ("bills", "purchase-orders"):
        head = {"vendor_id": _vendor(client, name=f"Supplier {kind}")["id"]}
    else:
        head = {"customer_id": seed_customer.id}
    if kind == "recurring":
        head.update(frequency="monthly", start_date="2026-10-01")
    else:
        head["date"] = "2026-09-01"
    url = f"/api/{kind}"
    r = client.post(
        url, json={**head, "lines": [_line(_row(n), **extra) for n in "ABC"]}
    )
    assert r.status_code == 201, r.text
    doc = r.json()
    doc = doc.get("invoice", doc)
    ids = {ln["description"]: ln.get("id") for ln in doc["lines"]}

    def again(names, typed=None):
        # what the form sends: every line in its row's place, the lines it
        # already had by id where the document keeps them (bills, orders)
        lines = []
        for i, n in enumerate(names):
            ln = _line(n, **extra, line_order=i)
            if kind in ("bills", "purchase-orders") and ids.get(n):
                ln["id"] = ids[n]
            if typed and n in typed:
                ln["rate"] = typed[n]
            lines.append(ln)
        return {"lines": lines}

    # Insert line below on A, then Insert line above on C
    shown = [_row(n) for n in ("A", "A2", "B", "C1", "C")]
    got = _put(client, f"{url}/{doc['id']}", again(shown))
    assert _order(got["lines"]) == shown
    assert _order(client.get(f"{url}/{doc['id']}").json()["lines"]) == shown
    # further edits after the insert (a rate typed on the new line, then
    # another insert at the very top) and a save keep the order shown
    ids.update({ln["description"]: ln.get("id") for ln in got["lines"]})
    shown = [_row(n) for n in ("Top", "A", "A2", "B", "C1", "C")]
    got = _put(client, f"{url}/{doc['id']}", again(shown, typed={_row("A2"): 25}))
    assert _order(got["lines"]) == shown
    reopened = client.get(f"{url}/{doc['id']}").json()["lines"]
    assert _order(reopened) == shown
    assert [Decimal(str(ln["rate"])) for ln in reopened][2] == Decimal("25")
    if kind != "recurring":
        html = client.get(f"{url}/{doc['id']}/print-preview").text
        at = [html.index(n) for n in shown]
        assert at == sorted(at), (kind, at)


def test_a_document_saved_before_keeps_its_order_on_a_save_with_no_change(
    client, seed_accounts, seed_customer
):
    """A document saved before this change, its lines stored with their
    old line_order values, opens and saves in that order."""
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-09-01",
            "lines": [_line(n) for n in ("Charlie", "Alpha", "Bravo")],
        },
    )
    inv = r.json()
    lines = [
        {k: ln[k] for k in ("description", "quantity", "rate")} | {"line_order": i}
        for i, ln in enumerate(inv["lines"])
    ]
    got = _put(client, f"/api/invoices/{inv['id']}", {"lines": lines})
    assert _order(got["lines"]) == ["Charlie", "Alpha", "Bravo"]


# --- what a line carries stays with it --------------------------------------


def test_an_inserted_line_takes_none_of_the_job_costs_an_invoice_line_bills(
    client, db_session, books
):
    inv = _invoice(
        client,
        books["customer"],
        [_cost_line(books, 300), {"description": "Fee", "quantity": 1, "rate": 50}],
    )
    keep = ("description", "quantity", "rate", "job_id", "billed_costs")
    lines = [{k: ln[k] for k in keep} for ln in inv["lines"]]
    # Insert line above on the billed line, and Insert line below on it:
    # each new line is blank and says it bills nothing
    blank = {"description": "", "quantity": 1, "rate": 0, "billed_costs": []}
    sent = [dict(blank), lines[0], dict(blank, description="Haul away"), lines[1]]
    got = _put(client, f"/api/invoices/{inv['id']}", {"lines": sent})
    assert _order(got["lines"]) == ["", "Framing review", "Haul away", "Fee"]
    billed = [ln["billed_costs"] for ln in got["lines"]]
    assert billed[0] == [] and billed[2] == [] and billed[3] == []
    assert billed[1][0]["bill_line_id"] == books["bill_line"]
    assert billed[1][0]["amount"] == "300.00"
    link = db_session.query(InvoiceLineCost).one()
    line_ids = [ln["id"] for ln in got["lines"]]
    assert link.invoice_line_id == line_ids[1]
    # nothing came back to the job, and nothing more went out
    assert [c["source"] for c in _unbilled(client, books["job"])["costs"]] == [
        "expense"
    ]


def test_a_line_inserted_on_a_bill_leaves_the_billed_line_its_id_and_its_link(
    client, db_session, books
):
    _invoice(client, books["customer"], [_cost_line(books, 120)])
    bill = client.get(f"/api/bills/{books['bill']}").json()
    keep = (
        "id",
        "description",
        "account_id",
        "quantity",
        "rate",
        "job_id",
        "is_billable",
    )
    lines = [{k: ln[k] for k in keep} for ln in bill["lines"]]
    new = {
        "description": "Delivery",
        "account_id": books["account"],
        "quantity": 1,
        "rate": 15,
    }
    got = _put(
        client, f"/api/bills/{books['bill']}", {"lines": [new, lines[0], lines[1]]}
    )
    assert _order(got["lines"]) == ["Delivery", "Framing review", "Office copy"]
    db_session.expire_all()
    link = db_session.query(InvoiceLineCost).one()
    billed = next(ln for ln in got["lines"] if ln["description"] == "Framing review")
    assert link.bill_line_id == billed["id"] and link.amount == Decimal("120.00")
    # the cost is labelled by the line's new place, and still 120 billed
    cost = _unbilled(client, books["job"])["costs"][0]
    assert cost["label"] == "Bill SC-77 line 2"
    assert (cost["billed"], cost["unbilled"]) == (120, 180)


def test_a_line_inserted_on_a_purchase_order_or_its_bill_keeps_the_billed_links(
    client, db_session, seed_accounts
):
    v = _vendor(client, default_expense_account_id=seed_accounts["5100"].id)
    po = _sent_po(client, v["id"], SUB_LINES)
    ids = [ln["id"] for ln in po["lines"]]
    # the Slab line is billed in part
    r = _convert(client, po["id"], lines=[{"line_id": ids[1], "amount": 1000}])
    assert r.status_code in (200, 201), r.text
    bill_id = r.json()["bill_id"]

    # on the order: a line inserted above Slab and one at the top
    keep = ("id", "description", "quantity", "rate")
    lines = [{k: ln[k] for k in keep} for ln in po["lines"]]
    sent = [
        {"description": "Mobilization", "quantity": 1, "rate": 500},
        lines[0],
        {"description": "Rebar", "quantity": 1, "rate": 700},
        lines[1],
    ]
    got = _put(client, f"/api/purchase-orders/{po['id']}", {"lines": sent})
    assert _order(got["lines"]) == ["Mobilization", "Foundations", "Rebar", "Slab"]
    by_name = {ln["description"]: ln for ln in got["lines"]}
    assert (by_name["Foundations"]["id"], by_name["Slab"]["id"]) == tuple(ids)
    db_session.expire_all()
    slab = db_session.get(PurchaseOrderLine, ids[1])
    assert Decimal(str(slab.billed_amount)) == Decimal("1000.00")
    for name in ("Mobilization", "Rebar"):
        line = db_session.get(PurchaseOrderLine, by_name[name]["id"])
        assert Decimal(str(line.billed_amount or 0)) == Decimal("0")

    # on the bill: a line inserted above the one drawn on Slab
    bill = client.get(f"/api/bills/{bill_id}").json()
    drawn = bill["lines"][0]
    assert drawn["purchase_order_line_id"] == ids[1]
    keep = (
        "id",
        "description",
        "account_id",
        "quantity",
        "rate",
        "purchase_order_line_id",
    )
    sent = [
        {
            "description": "Freight",
            "account_id": seed_accounts["5100"].id,
            "quantity": 1,
            "rate": 40,
        },
        {k: drawn[k] for k in keep},
    ]
    got = _put(client, f"/api/bills/{bill_id}", {"lines": sent})
    assert [ln["purchase_order_line_id"] for ln in got["lines"]] == [None, ids[1]]
    db_session.expire_all()
    slab = db_session.get(PurchaseOrderLine, ids[1])
    assert Decimal(str(slab.billed_amount)) == Decimal("1000.00")
