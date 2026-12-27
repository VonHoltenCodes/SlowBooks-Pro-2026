"""A draft invoice is not in the books until it is posted.

"Save As Draft" (``status: "draft"`` on POST /api/invoices) keeps an invoice
out of every figure: the ledger, A/R, income, sales tax, stock, job costs,
customer balances, statements and reports. It can be edited and deleted, and
not paid, credited, emailed or marked sent. Posting it gives the books an
ordinary save of the same invoice gives. An ordinary save posts as always,
and an invoice posted and not marked sent is "open"."""

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.main import app
from app.models.audit import AuditLog
from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice, InvoiceLine, InvoiceLineCost, InvoiceStatus
from app.models.items import Item, ItemType
from app.models.transactions import Transaction, TransactionLine

D = Decimal
# recent and past due, so the overdue, aging and reminder figures would move
DAY = date.today() - timedelta(days=45)
DUE = date.today() - timedelta(days=15)


def _ok(r, status=(200, 201)):
    assert r.status_code in status, r.text
    return r.json()


@pytest.fixture
def shop(client, db_session, seed_accounts):
    """Two like customers with a job each, a stock item with ten on hand at
    $6.00, and a service."""
    vendor = Vendor(name="Sample Supplier", is_active=True)
    db_session.add(vendor)
    stock = Item(
        name="Sample Widget",
        item_type=ItemType.PRODUCT,
        rate=D("25.00"),
        track_inventory=True,
        asset_account_id=seed_accounts["1300"].id,
        is_taxable=True,
    )
    service = Item(name="Sample Labor", item_type=ItemType.SERVICE, is_taxable=False)
    people = [Customer(name=f"Sample Customer {n}", is_active=True) for n in "AB"]
    db_session.add_all([stock, service, *people])
    db_session.commit()
    _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": vendor.id,
                "bill_number": "S-1",
                "date": (DAY - timedelta(days=30)).isoformat(),
                "tax_rate": 0,
                "lines": [{"item_id": stock.id, "quantity": 10, "rate": 6}],
            },
        )
    )
    jobs = [
        _ok(client.post("/api/jobs", json={"customer_id": p.id, "name": "Job"}))["id"]
        for p in people
    ]
    return {
        "vendor": vendor.id,
        "stock": stock.id,
        "service": service.id,
        "customers": [p.id for p in people],
        "jobs": jobs,
        "exp": seed_accounts["6000"].id,
        "bank": seed_accounts["1000"].id,
    }


def _body(shop, who=0, **more):
    return {
        "customer_id": shop["customers"][who],
        "job_id": shop["jobs"][who],
        "date": DAY.isoformat(),
        "due_date": DUE.isoformat(),
        "tax_rate": 0.08875,
        "lines": [
            {"item_id": shop["stock"], "quantity": 3, "rate": 25, "is_taxable": True},
            {"item_id": shop["service"], "quantity": 1.5, "rate": 80},
        ],
        **more,
    }


def _save(client, shop, who=0, **more):
    return _ok(client.post("/api/invoices", json=_body(shop, who, **more)), (201,))


def _draft(client, shop, who=0, **more):
    made = _save(client, shop, who, status="draft", **more)
    assert made["status"] == "draft"
    return made


_CLOCK = re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-]\d\d:\d\d)?")


def _figures(client, shop) -> dict:
    """Every report the app has, on both bases, and the other places a
    figure of an invoice shows."""
    out = {}
    span = {
        "start_date": (DAY - timedelta(days=60)).isoformat(),
        "end_date": date.today().isoformat(),
        "as_of_date": date.today().isoformat(),
        "as_of": date.today().isoformat(),
    }
    dates = {"as_of_date": span["as_of_date"]}
    asks = []
    for path, ops in app.openapi()["paths"].items():
        if (
            not path.startswith("/api/reports/")
            or "get" not in ops
            or "{" in path
            or path.endswith(("/pdf", "/csv", "/print", "/accountants-package"))
        ):
            continue
        takes = ops["get"].get("parameters", [])
        names = {p["name"] for p in takes}
        if any(p.get("required") for p in takes) or "account_id" in names:
            continue
        params = {k: v for k, v in span.items() if k in names}
        for basis in BASES if "basis" in names else (None,):
            asks.append((path, {**params, **({"basis": basis} if basis else {})}))
    assert len(asks) > 40
    asks += [
        ("/api/dashboard/data", {}),
        ("/api/dashboard/weekly-revenue", {}),
        ("/api/analytics/dashboard", {}),
        ("/api/collections/invoices", {}),
        ("/api/collections/reminders/due", {}),
        ("/api/collections/statements/due", {}),
        ("/api/items", {}),
        ("/api/accounts", {}),
        ("/api/invoices", {"open_only": True}),
        ("/api/invoices/write-offs/candidates", {"under": 100000}),
    ]
    for cid in shop["customers"]:
        asks += [
            (f"/api/customers/{cid}", {}),
            (f"/api/customers/{cid}/credits", {}),
            (f"/api/reports/customer-statement/{cid}/print", dates),
        ]
    asks += [(f"/api/jobs/{jid}", {}) for jid in shop["jobs"]]
    for path, params in asks:
        r = client.get(path, params=params)
        out[(path, params.get("basis"))] = (
            r.status_code,
            _CLOCK.sub("", r.text),
        )
    # a report for another kind of company is not asked further
    refused = {k: v for k, v in out.items() if v[0] != 200}
    assert {v[0] for v in refused.values()} <= {409}, refused
    assert len(out) - len(refused) > 60
    return out


BASES = ("accrual", "cash")


def _changed(before, after):
    return {
        key: (before[key][1][:600], after[key][1][:600])
        for key in before
        if before[key] != after[key]
    }


def _ledger(db):
    db.expire_all()
    return (
        db.query(Transaction).count(),
        db.query(TransactionLine).count(),
    )


def _entries(db, invoice_id):
    """What an invoice put in the ledger, without the ids."""
    rows = (
        db.query(Transaction)
        .filter(Transaction.source_id == invoice_id)
        .filter(Transaction.source_type.in_(("invoice", "inventory_sale", "cogs")))
        .order_by(Transaction.id)
        .all()
    )
    return [
        (
            t.source_type,
            t.date,
            [
                (ln.account_id, ln.debit, ln.credit, ln.description, ln.class_id)
                for ln in sorted(t.lines, key=lambda x: x.id)
            ],
        )
        for t in rows
    ]


def test_an_ordinary_save_posts_as_it_always_did(client, db_session, shop):
    before = _ledger(db_session)
    made = _save(client, shop)
    assert made["status"] == "open"
    # 3 × 25.00 taxed at 8.875% = 6.66, and 1.5 × 80.00 not taxed
    assert (D(made["total"]), D(made["balance_due"])) == (D("201.66"), D("201.66"))
    assert _ledger(db_session)[0] > before[0]
    inv = db_session.get(Invoice, made["id"])
    lines = {
        (ln.account.account_number, ln.debit, ln.credit) for ln in inv.transaction.lines
    }
    assert ("1100", D("201.66"), D("0.00")) in lines
    assert ("2200", D("0.00"), D("6.66")) in lines
    assert inv.payment_token
    assert db_session.get(Item, shop["stock"]).quantity_on_hand == 7
    # "open" says the same as leaving the status out
    assert _save(client, shop, status="open")["status"] == "open"


@pytest.mark.parametrize("status", ["sent", "partial", "paid", "void", "posted"])
def test_a_new_invoice_takes_no_other_status(client, shop, status):
    r = client.post("/api/invoices", json=_body(shop, status=status))
    assert r.status_code == 422


def test_a_draft_moves_no_figure_anywhere(
    client, db_session, shop, figures_agree  # noqa: F811
):
    _save(client, shop, who=1)
    ledger = _ledger(db_session)
    before = _figures(client, shop)
    made = _draft(client, shop)
    assert _ledger(db_session) == ledger
    assert _changed(before, _figures(client, shop)) == {}
    inv = db_session.get(Invoice, made["id"])
    assert inv.transaction_id is None and inv.payment_token is None
    assert db_session.get(Item, shop["stock"]).quantity_on_hand == 7
    # an edit moves nothing either, whatever it changes
    body = _body(shop, who=1, notes="Changed")
    body["date"] = (DAY + timedelta(days=1)).isoformat()
    body["lines"][0]["quantity"] = 400
    edited = _ok(client.put(f"/api/invoices/{made['id']}", json=body))
    assert edited["status"] == "draft" and edited["warnings"] == []
    assert D(edited["total"]) == D("11007.50")
    assert D(edited["balance_due"]) == D("11007.50")
    assert _ledger(db_session) == ledger
    assert _changed(before, _figures(client, shop)) == {}
    # and the same sweep does see one that is posted
    _ok(client.post(f"/api/invoices/{made['id']}/post"))
    moved = {path for path, _ in _changed(before, _figures(client, shop))}
    assert {
        "/api/reports/ar-aging",
        "/api/reports/profit-loss",
        "/api/reports/profit-loss-by-job",
        "/api/reports/job-profitability",
        "/api/reports/balance-sheet",
        "/api/reports/sales-tax",
        "/api/reports/sales-by-item",
        "/api/reports/income-by-customer",
        "/api/dashboard/data",
        "/api/items",
        f"/api/reports/customer-statement/{shop['customers'][1]}/print",
        f"/api/customers/{shop['customers'][1]}",
    } <= moved


def test_posting_gives_the_books_an_ordinary_save_gives(
    client, db_session, shop, figures_agree  # noqa: F811
):
    draft = _draft(client, shop, who=0)
    posted = _ok(client.post(f"/api/invoices/{draft['id']}/post"))
    saved = _save(client, shop, who=1)
    same = ("status", "date", "due_date", "subtotal", "tax_amount", "total")
    same += ("amount_paid", "balance_due", "terms", "warnings")
    assert {k: posted[k] for k in same} == {k: saved[k] for k in same}
    assert posted["invoice_number"] == draft["invoice_number"]
    db_session.expire_all()
    a, b = (db_session.get(Invoice, i["id"]) for i in (posted, saved))
    assert a.payment_token and b.payment_token and a.payment_token != b.payment_token

    def told(inv):
        return [
            (
                kind,
                day,
                [
                    (acct, dr, cr, (text or "").replace(inv.invoice_number, "#"), cls)
                    for acct, dr, cr, text, cls in lines
                ],
            )
            for kind, day, lines in _entries(db_session, inv.id)
        ]

    assert told(a) == told(b) and len(told(a)) >= 1
    t, u = a.transaction, b.transaction
    assert (t.date, t.source_type, t.job_id) == (DAY, "invoice", shop["jobs"][0])
    assert (u.date, u.source_type, u.job_id) == (DAY, "invoice", shop["jobs"][1])
    assert db_session.get(Item, shop["stock"]).quantity_on_hand == 4
    # what each customer owes is the same
    owed = [
        _ok(client.get(f"/api/customers/{c}"))["balance"] for c in shop["customers"]
    ]
    assert owed[0] == owed[1] and D(str(owed[0])) == D("201.66")
    # once: the second time there is nothing to post
    before = _ledger(db_session)
    r = client.post(f"/api/invoices/{draft['id']}/post")
    assert r.status_code == 409 and "is not a draft" in r.json()["detail"]
    assert _ledger(db_session) == before


def test_a_draft_is_not_paid_credited_emailed_or_marked_sent(client, db_session, shop):
    draft = _draft(client, shop)
    iid, cid = draft["id"], shop["customers"][0]
    ledger = _ledger(db_session)
    alloc = [{"invoice_id": iid, "amount": 10}]
    memo = _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": cid,
                "date": DAY.isoformat(),
                "tax_rate": 0,
                "lines": [{"description": "Back", "quantity": 1, "rate": 10}],
            },
        )
    )
    onacct = _ok(
        client.post(
            "/api/payments",
            json={"customer_id": cid, "date": DAY.isoformat(), "amount": 10},
        )
    )
    ledger = _ledger(db_session)
    asks = {
        "pay": (
            "/api/payments",
            {
                "customer_id": cid,
                "date": DAY.isoformat(),
                "amount": 10,
                "allocations": alloc,
            },
        ),
        "apply": (f"/api/payments/{onacct['id']}/apply", {"allocations": alloc}),
        "batch": (
            "/api/batch-payments",
            {
                "date": DAY.isoformat(),
                "deposit_to_account_id": shop["bank"],
                "allocations": [{"customer_id": cid, **alloc[0]}],
            },
        ),
        "credit": (
            f"/api/credit-memos/{memo['id']}/apply",
            {"invoice_id": iid, "amount": 10},
        ),
        "credit for it": (
            "/api/credit-memos",
            {
                "customer_id": cid,
                "date": DAY.isoformat(),
                "original_invoice_id": iid,
                "lines": [{"description": "Back", "quantity": 1, "rate": 10}],
            },
        ),
        "write off": (f"/api/invoices/{iid}/write-off", {"date": DAY.isoformat()}),
        "email": (f"/api/invoices/{iid}/email", {"recipient": "a@example.com"}),
        "send": (f"/api/invoices/{iid}/send", None),
        "void": (f"/api/invoices/{iid}/void", None),
    }
    for what, (url, body) in asks.items():
        r = client.post(url, json=body)
        assert r.status_code == 409, (what, r.status_code, r.text)
        said = r.json()["detail"]
        assert f"Invoice {draft['invoice_number']} is a draft" in said, (what, said)
    batch = _ok(
        client.post(
            "/api/invoices/write-offs",
            json={"date": DAY.isoformat(), "under": 1000, "invoice_ids": [iid]},
        )
    )
    assert batch["written_off"] == []
    assert batch["skipped"][0]["reason"] == "a draft, not posted"
    for wanted in ("open", "sent", "paid"):
        r = client.put(f"/api/invoices/{iid}", json={"status": wanted})
        assert r.status_code == 409 and f"/api/invoices/{iid}/post" in r.text
    assert _ledger(db_session) == ledger
    assert _ok(client.get(f"/api/invoices/{iid}"))["status"] == "draft"
    # no pay link while it is a draft; one once it is posted
    for ask in (client.get, client.post):
        r = ask(f"/api/payments/payment-link/{iid}")
        assert r.status_code == 409 and "be paid online yet" in r.json()["detail"]
    db_session.expire_all()
    assert db_session.get(Invoice, iid).payment_token is None


def test_mark_sent_and_the_way_back_on_a_posted_invoice(client, db_session, shop):
    inv = _save(client, shop)
    ledger = _ledger(db_session)
    assert _ok(client.post(f"/api/invoices/{inv['id']}/send"))["status"] == "sent"
    assert client.post(f"/api/invoices/{inv['id']}/send").status_code == 400
    back = _ok(client.put(f"/api/invoices/{inv['id']}", json={"status": "open"}))
    assert back["status"] == "open"
    r = client.put(f"/api/invoices/{inv['id']}", json={"status": "draft"})
    assert r.status_code == 409 and "cannot be made a draft" in r.json()["detail"]
    assert _ledger(db_session) == ledger


def test_a_draft_is_deleted_and_a_posted_invoice_is_not(client, db_session, shop):
    draft = _draft(client, shop)
    iid = draft["id"]
    _ok(
        client.post(
            f"/api/attachments/invoice/{iid}",
            files={"file": ("notes.txt", b"measured twice", "text/plain")},
        )
    )
    po = _ok(
        client.post(
            "/api/purchase-orders",
            json={
                "vendor_id": shop["vendor"],
                "date": DAY.isoformat(),
                "invoice_id": iid,
                "lines": [{"item_id": shop["stock"], "quantity": 1, "rate": 6}],
            },
        )
    )
    ledger, before = _ledger(db_session), _figures(client, shop)
    r = client.delete(f"/api/invoices/{iid}")
    assert _ok(r) == {"status": "deleted", "invoice_number": draft["invoice_number"]}
    assert client.get(f"/api/invoices/{iid}").status_code == 404
    assert _ledger(db_session) == ledger
    assert _changed(before, _figures(client, shop)) == {}
    assert db_session.query(InvoiceLine).filter_by(invoice_id=iid).count() == 0
    assert _ok(client.get(f"/api/attachments/invoice/{iid}")) == []
    assert _ok(client.get(f"/api/purchase-orders/{po['id']}"))["invoice_id"] is None
    kept = (
        db_session.query(AuditLog)
        .filter_by(table_name="invoices", record_id=iid, action="DELETE")
        .one()
    )
    assert kept.old_values["invoice_number"] == draft["invoice_number"]
    # posted, sent, or posted from a draft: voided, never deleted
    posted = _save(client, shop)
    was = _draft(client, shop)
    _ok(client.post(f"/api/invoices/{was['id']}/post"))
    for one in (posted, was):
        r = client.delete(f"/api/invoices/{one['id']}")
        assert r.status_code == 405
        assert f"/api/invoices/{one['id']}/void" in r.json()["detail"]
        assert _ok(client.post(f"/api/invoices/{one['id']}/void"))["status"] == "void"


def test_a_drafts_number_is_its_own_and_never_given_again(client, db_session, shop):
    first = _save(client, shop)["invoice_number"]
    draft = _draft(client, shop)
    assert int(draft["invoice_number"]) == int(first) + 1
    after = _save(client, shop)["invoice_number"]
    assert int(after) == int(first) + 2
    _ok(client.delete(f"/api/invoices/{draft['id']}"))
    last = _draft(client, shop)
    assert int(last["invoice_number"]) == int(first) + 3
    # the newest number deleted is not handed out again
    _ok(client.delete(f"/api/invoices/{last['id']}"))
    assert int(_save(client, shop)["invoice_number"]) == int(first) + 4


def test_a_number_is_not_reused_where_the_counter_says_its_default(
    client, db_session, shop
):
    """A file whose invoices run below 1001 goes on from its own highest
    number, and 1000 leaves the counter reading 1001, its untouched value."""
    db_session.add(
        Invoice(
            invoice_number="999",
            customer_id=shop["customers"][0],
            date=DAY,
            status=InvoiceStatus.VOID,
        )
    )
    db_session.commit()
    draft = _draft(client, shop)
    assert draft["invoice_number"] == "1000"
    _ok(client.delete(f"/api/invoices/{draft['id']}"))
    assert _save(client, shop)["invoice_number"] == "1001"


def test_posting_asks_what_a_save_asks(client, db_session, shop):
    cid = shop["customers"][0]
    # none of it is asked of a draft: a closed date, $0.00, the credit
    # limit, more stock than there is
    _ok(client.put(f"/api/customers/{cid}", json={"credit_limit": 100}))
    _ok(client.put("/api/settings", json={"inventory_refuse_oversell": "true"}))
    free = _draft(
        client, shop, lines=[{"description": "Warranty", "quantity": 1, "rate": 0}]
    )
    many = _draft(
        client, shop, lines=[{"item_id": shop["stock"], "quantity": 11, "rate": 1}]
    )
    dear = _draft(client, shop)
    ledger = _ledger(db_session)

    r = client.post(f"/api/invoices/{free['id']}/post")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "zero_total"
    assert "Post it anyway?" in r.json()["detail"]["question"]
    r = client.post(f"/api/invoices/{dear['id']}/post")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "credit_limit"
    r = client.post(f"/api/invoices/{many['id']}/post")
    assert r.status_code == 422 and "Sample Widget" in r.text

    _ok(client.put("/api/settings", json={"closing_date": DAY.isoformat()}))
    r = client.post(
        f"/api/invoices/{dear['id']}/post", json={"allow_over_credit_limit": True}
    )
    assert r.status_code == 403
    # a draft in the closed period can still be saved, changed and deleted
    late = _draft(client, shop)
    _ok(client.put(f"/api/invoices/{late['id']}", json={"notes": "Later"}))
    _ok(client.delete(f"/api/invoices/{late['id']}"))
    assert _ledger(db_session) == ledger
    for one in (free, many, dear):
        assert _ok(client.get(f"/api/invoices/{one['id']}"))["status"] == "draft"

    _ok(client.put("/api/settings", json={"closing_date": ""}))
    done = _ok(
        client.post(
            f"/api/invoices/{dear['id']}/post", json={"allow_over_credit_limit": True}
        )
    )
    assert done["status"] == "open"
    both = {"allow_zero_total": True, "allow_over_credit_limit": True}
    # for nothing, it is paid as it is posted, as an ordinary save marks it
    done = _ok(client.post(f"/api/invoices/{free['id']}/post", json=both))
    assert done["status"] == "paid"


def test_a_job_cost_on_a_draft_is_not_billed_until_it_is_posted(
    client, db_session, shop
):
    cid, jid = shop["customers"][0], shop["jobs"][0]
    bill = _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": shop["vendor"],
                "bill_number": "C-1",
                "date": DAY.isoformat(),
                "tax_rate": 0,
                "lines": [
                    {
                        "account_id": shop["exp"],
                        "description": "Permit",
                        "quantity": 1,
                        "rate": 90,
                        "job_id": jid,
                        "is_billable": True,
                    }
                ],
            },
        )
    )
    cost = [{"bill_line_id": bill["lines"][0]["id"], "amount": "90.00"}]
    line = {"description": "Permit", "quantity": 1, "rate": 90, "billed_costs": cost}

    def waiting():
        return _ok(client.get(f"/api/jobs/{jid}/unbilled-costs"))

    before = waiting()
    drafts = [_draft(client, shop, lines=[line]) for _ in range(2)]
    assert waiting() == before
    # the bill stays put while an invoice names its cost
    assert client.post(f"/api/bills/{bill['id']}/void").status_code == 409
    _ok(client.post(f"/api/invoices/{drafts[0]['id']}/post"))
    assert waiting() != before
    r = client.post(f"/api/invoices/{drafts[1]['id']}/post")
    assert r.status_code == 409 and "already billed in full" in r.text
    _ok(client.delete(f"/api/invoices/{drafts[1]['id']}"))
    links = db_session.query(InvoiceLineCost).all()
    assert [ln.invoice_id for ln in links] == [drafts[0]["id"]]
    assert cid


def test_the_copy_of_a_draft_is_a_draft(client, db_session, shop):
    draft = _draft(client, shop)
    ledger = _ledger(db_session)
    copy = _ok(client.post(f"/api/invoices/{draft['id']}/duplicate"))
    assert copy["status"] == "draft"
    assert copy["invoice_number"] != draft["invoice_number"]
    assert _ledger(db_session) == ledger
    posted = _save(client, shop)
    assert _ok(client.post(f"/api/invoices/{posted['id']}/duplicate"))["status"] == (
        "open"
    )


def test_a_draft_prints_marked_and_a_posted_page_is_as_it_was(client, db_session, shop):
    draft = _draft(client, shop)
    page = client.get(f"/api/invoices/{draft['id']}/print-preview").text
    assert 'INVOICE <span class="void">DRAFT</span></h1>' in page
    posted = _save(client, shop)
    page = client.get(f"/api/invoices/{posted['id']}/print-preview").text
    assert "<h1>INVOICE</h1>" in page
    assert "DRAFT" not in page and "OPEN" not in page


def test_the_lists_and_the_activity_say_which_is_which(client, db_session, shop):
    draft, posted = _draft(client, shop), _save(client, shop)

    def ids(**ask):
        rows = _ok(client.get("/api/invoices", params=ask))
        return {r["id"] for r in rows}

    assert ids() == {draft["id"], posted["id"]}
    assert ids(status="draft") == {draft["id"]}
    assert ids(status="open") == {posted["id"]}
    assert ids(open_only=True) == {posted["id"]}
    _ok(client.post(f"/api/invoices/{draft['id']}/post"))
    told = client.get("/api/activity", params={"type": "invoice", "id": draft["id"]})
    assert told.status_code == 200, told.text
    assert "Posted by" in told.text and "Marked open" not in told.text
