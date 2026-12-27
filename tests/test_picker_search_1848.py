"""A picker can reach a row older than its newest page (#1848).

The purchase order form's Fills invoice list, the invoice's Link a PO list
and the fixed asset form's Bill or expense list show the newest rows a list
endpoint sends. `search` on the invoice, purchase order and bill lists finds
one by its number or by the customer's or vendor's name however old it is,
and leaves every other filter and the paging as they were."""

import pytest


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


@pytest.fixture
def books(client, seed_accounts):
    acme = _ok(client.post("/api/customers", json={"name": "Acme Hardware"}))
    birch = _ok(client.post("/api/customers", json={"name": "Birch & Sons"}))
    mill = _ok(client.post("/api/vendors", json={"name": "Mill Supply"}))
    nut = _ok(client.post("/api/vendors", json={"name": "Nut and Bolt Co"}))
    expense = next(
        a.id for a in seed_accounts.values() if a.account_type.value == "expense"
    )

    def invoice(customer, day):
        return _ok(
            client.post(
                "/api/invoices",
                json={
                    "customer_id": customer["id"],
                    "date": f"2026-03-{day:02d}",
                    "lines": [{"description": "Work", "quantity": 1, "rate": 100}],
                },
            )
        )

    def po(vendor, day):
        return _ok(
            client.post(
                "/api/purchase-orders",
                json={
                    "vendor_id": vendor["id"],
                    "date": f"2026-03-{day:02d}",
                    "lines": [{"description": "Stock", "quantity": 1, "rate": 40}],
                },
            )
        )

    def bill(vendor, day, number):
        return _ok(
            client.post(
                "/api/bills",
                json={
                    "vendor_id": vendor["id"],
                    "bill_number": number,
                    "date": f"2026-03-{day:02d}",
                    "lines": [
                        {
                            "description": "Stock",
                            "quantity": 1,
                            "rate": 40,
                            "account_id": expense,
                        }
                    ],
                },
            )
        )

    return {
        "invoices": [invoice(acme, 1), invoice(birch, 2), invoice(acme, 3)],
        "pos": [po(mill, 1), po(nut, 2), po(mill, 3)],
        "bills": [
            bill(mill, 1, "M-1001"),
            bill(nut, 2, "N-2002"),
            bill(mill, 3, "M-1003"),
        ],
    }


def _ids(rows):
    return [r["id"] for r in rows]


def test_an_invoice_behind_the_newest_page_is_found_by_number_or_customer(
    client, books
):
    oldest, middle, newest = books["invoices"]
    # the picker's page: the newest only, as a full page of 500 would be
    page = _ok(client.get("/api/invoices?is_sales_receipt=false&limit=1"))
    assert _ids(page) == [newest["id"]]

    by_number = _ok(
        client.get(f"/api/invoices?search={oldest['invoice_number']}&limit=1")
    )
    assert _ids(by_number) == [oldest["id"]]

    by_name = _ok(client.get("/api/invoices?search=birch"))
    assert _ids(by_name) == [middle["id"]]

    # part of a name, any case, spaces around it; newest first
    assert _ids(_ok(client.get("/api/invoices?search=%20ACME%20"))) == [
        newest["id"],
        oldest["id"],
    ]
    assert _ok(client.get("/api/invoices?search=nobody-by-this-name")) == []
    # blank is no search at all
    assert len(_ok(client.get("/api/invoices?search=%20"))) == 3


def test_search_keeps_the_other_filters_and_the_paging(client, books):
    oldest, _, newest = books["invoices"]
    acme_id = oldest["customer_id"]
    rows = _ok(client.get(f"/api/invoices?search=acme&customer_id={acme_id}&limit=1"))
    assert _ids(rows) == [newest["id"]]
    rows = _ok(
        client.get(f"/api/invoices?search=acme&customer_id={acme_id}&limit=1&skip=1")
    )
    assert _ids(rows) == [oldest["id"]]
    # a sales receipt is not an invoice the order form offers
    assert _ok(client.get("/api/invoices?search=acme&is_sales_receipt=true")) == []


def test_a_purchase_order_is_found_by_number_or_vendor(client, books):
    oldest, middle, newest = books["pos"]
    assert _ids(_ok(client.get("/api/purchase-orders?limit=1"))) == [newest["id"]]
    found = _ok(client.get(f"/api/purchase-orders?search={oldest['po_number']}"))
    assert _ids(found) == [oldest["id"]]
    assert _ids(_ok(client.get("/api/purchase-orders?search=nut%20and"))) == [
        middle["id"]
    ]
    assert _ids(_ok(client.get("/api/purchase-orders?search=mill"))) == [
        newest["id"],
        oldest["id"],
    ]
    assert _ok(client.get("/api/purchase-orders?search=nobody")) == []


def test_a_bill_is_found_by_number_or_vendor(client, books):
    oldest, middle, newest = books["bills"]
    assert _ids(_ok(client.get("/api/bills?limit=1"))) == [newest["id"]]
    assert _ids(_ok(client.get("/api/bills?search=m-1001"))) == [oldest["id"]]
    assert _ids(_ok(client.get("/api/bills?search=bolt"))) == [middle["id"]]
    assert _ids(_ok(client.get("/api/bills?search=Mill&open_only=true"))) == [
        newest["id"],
        oldest["id"],
    ]
    assert _ok(client.get("/api/bills?search=nobody")) == []
