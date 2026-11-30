"""The top search finds documents and checks by the vendor's or customer's
name, as QuickBooks' Find does (#1276). A vendor's name finds its bills,
its checks, its bill payments and its register entries; a customer's name
its invoices, sales receipts, estimates, credit memos, payments and deposit
lines. Inactive vendors and customers count. A document matched by its own
number, memo or amount is listed before the name matches, so a name that
holds the text typed never pushes it out of the section. A vendor or
customer found opens its own page."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _post(client, path, body):
    r = client.post(path, json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


@pytest.fixture
def books(client, db_session, seed_accounts, seed_customer):
    from app.models.contacts import Vendor

    acct = seed_accounts
    vendor = Vendor(name="Northgate Lumber", is_active=True)
    other = Vendor(name="City Water", is_active=True)
    db_session.add_all([vendor, other])
    db_session.commit()
    check = _post(
        client,
        "/api/expenses",
        {
            "date": "2026-09-04",
            "vendor_id": vendor.id,
            "expense_account_id": acct["6000"].id,
            "paid_from_account_id": acct["1000"].id,
            "amount": "48.10",
            "reference": "1201",
            "memo": "Two-by-fours",
        },
    )
    other_check = _post(
        client,
        "/api/expenses",
        {
            "date": "2026-09-05",
            "vendor_id": other.id,
            "expense_account_id": acct["6000"].id,
            "paid_from_account_id": acct["1000"].id,
            "amount": "22.00",
            "reference": "1202",
            "memo": "Water",
        },
    )
    bill = _post(
        client,
        "/api/bills",
        {
            "vendor_id": vendor.id,
            "bill_number": "NL-77",
            "date": "2026-09-01",
            "lines": [
                {
                    "account_id": acct["6000"].id,
                    "description": "Studs",
                    "quantity": 1,
                    "rate": 300,
                }
            ],
        },
    )
    pay = _post(
        client,
        "/api/bill-payments",
        {
            "vendor_id": vendor.id,
            "date": "2026-09-06",
            "amount": 90.0,
            "method": "check",
            "check_number": "1203",
            "pay_from_account_id": acct["1000"].id,
        },
    )
    return {
        "vendor": vendor.id,
        "check": check["id"],
        "other": other_check["id"],
        "bill": bill["id"],
        "pay": pay["id"],
        "customer": seed_customer,
    }


def test_a_vendor_name_finds_its_bills_and_checks(client, books):
    r = client.get("/api/search", params={"q": "northgate"}).json()
    assert [v["id"] for v in r["vendors"]] == [books["vendor"]]
    assert [b["id"] for b in r["bills"]] == [books["bill"]]
    kinds = sorted(t["source_type"] for t in r["transactions"])
    assert kinds == ["bill_payment", "expense"]
    assert all(t["payee"] == "Northgate Lumber" for t in r["transactions"])


def test_another_vendors_checks_are_not_found(client, books):
    r = client.get("/api/search", params={"q": "northgate"}).json()
    assert all(t["reference"] != "1202" for t in r["transactions"])


def test_a_customer_name_finds_its_invoices(client, books, seed_accounts):
    c = books["customer"]
    inv = _post(
        client,
        "/api/invoices",
        {
            "customer_id": c.id,
            "date": "2026-09-02",
            "lines": [{"description": "Work", "quantity": 1, "rate": 100}],
        },
    )
    r = client.get("/api/search", params={"q": c.name[:6]}).json()
    assert inv["id"] in [i["id"] for i in r.get("invoices", [])]


def test_a_customer_or_vendor_found_opens_its_own_page():
    js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert "App.navigate('#/vendors/${Number(item.id)}')" in js
    assert "App.navigate('#/customers/${Number(item.id)}')" in js


# ---------------------------------------------------------------------------
# More of what the name finds (#1276), and what it never crowds out
# ---------------------------------------------------------------------------


def _find(client, q):
    r = client.get("/api/search", params={"q": q})
    assert r.status_code == 200, r.text
    return r.json()


def _bill(client, acct, vendor_id, number, when, rate):
    return _post(
        client,
        "/api/bills",
        {
            "vendor_id": vendor_id,
            "bill_number": number,
            "date": when,
            "lines": [
                {
                    "account_id": acct["6000"].id,
                    "description": "Supplies",
                    "quantity": 1,
                    "rate": rate,
                }
            ],
        },
    )


def _vendor(db_session, name, active=True):
    from app.models.contacts import Vendor

    v = Vendor(name=name, is_active=active)
    db_session.add(v)
    db_session.commit()
    return v


def _customer(db_session, name, active=True):
    from app.models.contacts import Customer

    c = Customer(name=name, is_active=active)
    db_session.add(c)
    db_session.commit()
    return c


def test_a_name_holding_the_amount_never_crowds_out_the_exact_bill(
    client, db_session, seed_accounts
):
    """A vendor named "84 Lumber" with six newer bills, and another vendor's
    bill for exactly $84.00: searching 84 still lists that bill, first."""
    lumber = _vendor(db_session, "84 Lumber")
    water = _vendor(db_session, "City Water")
    exact = _bill(client, seed_accounts, water.id, "W-1", "2026-08-01", "84.00")
    for n in range(6):
        _bill(client, seed_accounts, lumber.id, f"L-{n}", f"2026-09-0{n + 1}", 300 + n)
    bills = _find(client, "84")["bills"]
    assert len(bills) == 5
    assert bills[0]["id"] == exact["id"]
    # the name matches follow, newest first
    assert [b["bill_number"] for b in bills[1:]] == ["L-5", "L-4", "L-3", "L-2"]


def test_a_two_letter_search_lists_numbers_before_names(
    client, db_session, seed_accounts
):
    """Two letters ("co") are in many names ("Co.", "Corp"): six newer bills
    from such a vendor leave the bill numbered CO-1 in the list, and a
    journal entry whose memo holds the text in the Transactions list."""
    acme = _vendor(db_session, "Acme Supply Co")
    other = _vendor(db_session, "Ridge Hardware")
    numbered = _bill(client, seed_accounts, other.id, "CO-1", "2026-08-01", 40)
    for n in range(6):
        _bill(client, seed_accounts, acme.id, f"A-{n}", f"2026-09-0{n + 1}", 50 + n)
    journal = _post(
        client,
        "/api/journal",
        {
            "date": "2026-08-02",
            "description": "Cover the quarterly insurance",
            "lines": [
                {"account_id": seed_accounts["6300"].id, "debit": "10", "credit": "0"},
                {"account_id": seed_accounts["2500"].id, "debit": "0", "credit": "10"},
            ],
        },
    )
    # register entries tied to the vendor, whose words do not hold "co"
    for n in range(6):
        _post(
            client,
            "/api/banking/transactions",
            {
                "account_id": seed_accounts["1000"].id,
                "date": f"2026-09-1{n}",
                "amount": "-5.00",
                "category_account_id": seed_accounts["6000"].id,
                "payee": "Hardware",
                "description": "Nails",
                "vendor_id": acme.id,
            },
        )
    found = _find(client, "co")
    assert found["bills"][0]["id"] == numbered["id"]
    txns = found["transactions"]
    assert txns[0]["id"] == journal["id"]
    assert len(txns) == 5
    assert all(t["source_type"] == "bank_entry" for t in txns[1:])


def test_an_inactive_vendors_and_customers_documents_are_found(
    client, db_session, seed_accounts
):
    vendor = _vendor(db_session, "Old Quarry Stone")
    customer = _customer(db_session, "Former Client Bakery")
    bill = _bill(client, seed_accounts, vendor.id, "Q-1", "2026-09-01", 120)
    inv = _post(
        client,
        "/api/invoices",
        {
            "customer_id": customer.id,
            "date": "2026-09-02",
            "lines": [{"description": "Work", "quantity": 1, "rate": 100}],
        },
    )
    vendor.is_active = False
    customer.is_active = False
    db_session.commit()

    found = _find(client, "old quarry")
    assert "vendors" not in found  # the vendor list still shows active ones
    assert [b["id"] for b in found["bills"]] == [bill["id"]]
    found = _find(client, "former client")
    assert "customers" not in found
    assert [i["id"] for i in found["invoices"]] == [inv["id"]]


def _line(rate):
    return {"description": "Work", "quantity": 1, "rate": rate, "line_order": 0}


def _invoice(client, cid, when="2026-09-01", amount="100.00"):
    return _post(
        client,
        "/api/invoices",
        {"customer_id": cid, "date": when, "tax_rate": "0", "lines": [_line(amount)]},
    )["id"]


def _sales_receipt(client, cid, when="2026-09-02", amount="25.00"):
    return _post(
        client,
        "/api/sales-receipts",
        {
            "customer_id": cid,
            "date": when,
            "tax_rate": "0",
            "method": "Cash",
            "lines": [_line(amount)],
        },
    )["invoice"]["id"]


def _estimate(client, cid, when="2026-09-03", amount="400.00"):
    return _post(
        client,
        "/api/estimates",
        {"customer_id": cid, "date": when, "tax_rate": "0", "lines": [_line(amount)]},
    )["id"]


def _credit_memo(client, cid, when="2026-09-04", amount="15.00"):
    return _post(
        client,
        "/api/credit-memos",
        {"customer_id": cid, "date": when, "tax_rate": "0", "lines": [_line(amount)]},
    )["id"]


def _payment(client, cid, when="2026-09-05", amount="60.00"):
    return _post(
        client,
        "/api/payments",
        {
            "customer_id": cid,
            "date": when,
            "amount": amount,
            "check_number": "3307",
        },
    )["id"]


_CUSTOMER_SECTIONS = [
    ("invoices", _invoice),
    ("sales_receipts", _sales_receipt),
    ("estimates", _estimate),
    ("credit_memos", _credit_memo),
    ("payments", _payment),
]


@pytest.mark.parametrize("section, make", _CUSTOMER_SECTIONS)
def test_a_customer_name_finds_each_of_its_documents(
    client, db_session, seed_accounts, section, make
):
    customer = _customer(db_session, "Harbor Bakery")
    other = _customer(db_session, "Valley Florist")
    doc = make(client, customer.id)
    make(client, other.id)
    found = _find(client, "harbor bak")
    assert [d["id"] for d in found[section]] == [doc]


@pytest.mark.parametrize("section, make", _CUSTOMER_SECTIONS)
def test_a_customer_name_holding_the_amount_never_crowds_out_the_exact_document(
    client, db_session, seed_accounts, section, make
):
    """A customer named "84 Market" with six newer documents, and another
    customer's document for exactly $84.00: searching 84 still lists that
    document, first, in every customer section."""
    market = _customer(db_session, "84 Market")
    florist = _customer(db_session, "Valley Florist")
    exact = make(client, florist.id, "2026-08-01", "84.00")
    newest = [
        make(client, market.id, f"2026-09-0{n + 1}", f"{300 + n}.00") for n in range(6)
    ]
    docs = _find(client, "84")[section]
    assert len(docs) == 5
    assert docs[0]["id"] == exact
    # the name matches follow, newest first
    assert [d["id"] for d in docs[1:]] == newest[::-1][:4]


def test_a_bank_entry_is_found_by_its_vendor(client, db_session, seed_accounts):
    vendor = _vendor(db_session, "Ridgeline Supply")
    entry = _post(
        client,
        "/api/banking/transactions",
        {
            "account_id": seed_accounts["1000"].id,
            "date": "2026-09-02",
            "amount": "-64.00",
            "category_account_id": seed_accounts["6000"].id,
            "payee": "Counter sale",
            "description": "Nails",
            "vendor_id": vendor.id,
        },
    )
    hits = {t["id"]: t for t in _find(client, "ridgeline").get("transactions", [])}
    assert hits[entry["id"]]["source_type"] == "bank_entry"
    assert hits[entry["id"]]["register_account_id"] == seed_accounts["1000"].id


def test_a_deposit_line_naming_a_customer_finds_the_deposit(
    client, db_session, seed_accounts
):
    customer = _customer(db_session, "Lakeside Rotary Club")
    r = client.post(
        "/api/deposits",
        json={
            "deposit_to_account_id": seed_accounts["1000"].id,
            "date": "2026-09-10",
            "reference": "SLIP-9",
            "line_ids": [],
            "other_lines": [
                {
                    "account_id": seed_accounts["4000"].id,
                    "customer_id": customer.id,
                    "memo": "Raffle table",
                    "amount": "40.00",
                }
            ],
        },
    )
    assert r.status_code in (200, 201), r.text
    deposit = r.json()["transaction_id"]
    hits = [t["id"] for t in _find(client, "lakeside rot").get("transactions", [])]
    assert hits == [deposit]


def test_a_register_entry_naming_a_customer_is_found_by_the_customer(
    client, db_session, seed_accounts
):
    """Not only a deposit: any register or bank entry with a line naming the
    customer is listed under Transactions."""
    customer = _customer(db_session, "Maple Street Dental")
    entry = _post(
        client,
        "/api/banking/transactions",
        {
            "account_id": seed_accounts["1000"].id,
            "date": "2026-09-12",
            "amount": "-18.00",
            "category_account_id": seed_accounts["6000"].id,
            "payee": "Courier",
            "description": "Delivery",
            "customer_id": customer.id,
        },
    )
    hits = {t["id"]: t for t in _find(client, "maple street").get("transactions", [])}
    assert hits[entry["id"]]["source_type"] == "bank_entry"
