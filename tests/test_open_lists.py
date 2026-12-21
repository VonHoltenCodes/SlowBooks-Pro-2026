"""The screens that apply money see every open invoice and bill (issue #191).

GET /api/invoices and /api/bills send the newest 500 by default, and
Batch Payments, Pay Bills, Receive Payment, the credit screens and the
credit-limit check read that page and kept the open ones, so once a
company had more than 500 an old unpaid one never appeared: the oldest,
most overdue, the ones most worth collecting. The lists take open_only,
filtered on the server, and the pages read every page of it. The record
lists (Invoices, Bills and the rest) open on their first page and read
every other row in the background, so each row is reachable through the
list's pager (#1647; until then they showed the newest 500 with Show all).
"""

import json
import shutil
import subprocess
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.bills import Bill, BillStatus
from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice, InvoiceStatus

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"


def _many_invoices(db, customer, n=520):
    start = date(2026, 1, 1)
    for i in range(n):
        db.add(
            Invoice(
                invoice_number=f"P-{i:04d}",
                customer_id=customer.id,
                date=start + timedelta(days=i % 200),
                status=InvoiceStatus.PAID,
                subtotal=Decimal("10"),
                total=Decimal("10"),
                amount_paid=Decimal("10"),
                balance_due=Decimal("0"),
            )
        )
    old = Invoice(
        invoice_number="OLD-1",
        customer_id=customer.id,
        date=date(2024, 3, 1),
        status=InvoiceStatus.SENT,
        subtotal=Decimal("75"),
        total=Decimal("75"),
        amount_paid=Decimal("0"),
        balance_due=Decimal("75"),
    )
    db.add(old)
    db.commit()
    return old


def test_an_old_open_invoice_is_listed_open_only(client, db_session):
    c = Customer(name="Tardy Tavern", is_active=True)
    db_session.add(c)
    db_session.commit()
    old = _many_invoices(db_session, c)
    newest = client.get("/api/invoices").json()
    assert len(newest) == 500 and old.id not in {i["id"] for i in newest}
    open_ = client.get("/api/invoices?open_only=true").json()
    assert [i["id"] for i in open_] == [old.id]
    mine = client.get(f"/api/invoices?customer_id={c.id}&open_only=true").json()
    assert [i["invoice_number"] for i in mine] == ["OLD-1"]


def test_an_old_unpaid_bill_is_listed_open_only(client, db_session):
    v = Vendor(name="Cascade Flour Mill", is_active=True)
    db_session.add(v)
    db_session.commit()
    for i in range(510):
        db_session.add(
            Bill(
                bill_number=f"B-{i:04d}",
                vendor_id=v.id,
                date=date(2026, 1, 1) + timedelta(days=i % 200),
                status=BillStatus.PAID,
                subtotal=Decimal("5"),
                total=Decimal("5"),
                amount_paid=Decimal("5"),
                balance_due=Decimal("0"),
            )
        )
    old = Bill(
        bill_number="OLD-B",
        vendor_id=v.id,
        date=date(2024, 5, 1),
        status=BillStatus.UNPAID,
        subtotal=Decimal("40"),
        total=Decimal("40"),
        amount_paid=Decimal("0"),
        balance_due=Decimal("40"),
    )
    db_session.add(old)
    db_session.commit()
    assert old.id not in {b["id"] for b in client.get("/api/bills").json()}
    assert [b["id"] for b in client.get("/api/bills?open_only=true").json()] == [old.id]


def test_every_screen_that_applies_money_reads_every_open_page():
    uses = {
        "batch_payments.js": ["fetchAllPages('/invoices?open_only=true')"],
        "bills.js": ["fetchAllPages('/bills?open_only=true')"],
        # the customer's open invoices and those of sub-customers billed
        # with it (#638): the same pages, read whole
        "payments.js": [
            "fetchAllPages(`/invoices?customer_id=${customerId}&open_only=true&billed_to=true`)"
        ],
        "credit_memos.js": ["&open_only=true&billed_to=true`)"],
        "vendor_credits.js": [
            "fetchAllPages(`/bills?vendor_id=${vc.vendor_id}&open_only=true`)"
        ],
        "invoices.js": [
            "fetchAllPages(`/invoices?customer_id=${encodeURIComponent(customer.id)}&open_only=true`)",
            "listSource('/invoices?is_sales_receipt=false')",
        ],
    }
    for name, needles in uses.items():
        text = (JS / name).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, (name, needle)
    bills = (JS / "bills.js").read_text(encoding="utf-8")
    assert "API.get('/bills?status=unpaid')" not in bills
    assert "listSource('/bills')" in bills


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_fetch_all_pages_reads_until_a_short_page():
    probe = r"""
const fs = require('fs'), vm = require('vm');
const asked = [];
const ctx = { console, window: {}, document: { addEventListener: () => {} },
  API: { get: async (url) => { asked.push(url);
    const skip = Number(/skip=(\d+)/.exec(url)[1]);
    return Array.from({ length: skip < 2000 ? 1000 : skip === 2000 ? 3 : 0 }, (_, i) => skip + i); } } };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/utils.js', 'utf8')
  + '\nthis.fetchAllPages = fetchAllPages;', ctx);
(async () => {
  const rows = await ctx.fetchAllPages('/invoices?open_only=true');
  console.log(JSON.stringify({ n: rows.length, asked }));
})();
"""
    out = subprocess.run(
        ["node", "-e", probe],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got["n"] == 2003
    # it asks until a page comes back empty, so a server that sends fewer
    # than asked for (payroll sends at most 500) is still read to the end
    assert got["asked"] == [
        "/invoices?open_only=true&skip=0&limit=1000",
        "/invoices?open_only=true&skip=1000&limit=1000",
        "/invoices?open_only=true&skip=2000&limit=1000",
        "/invoices?open_only=true&skip=2003&limit=1000",
    ]


def test_every_paged_list_reads_every_row():
    """Each document list opens on its first rows and hands the endpoint
    to the shared list, which reads the rest (tests/js/list_pager_1647)."""
    pages = {
        "estimates.js": "'/estimates'",
        "sales_receipts.js": "'/sales-receipts'",
        "credit_memos.js": "'/credit-memos'",
        "purchase_orders.js": "'/purchase-orders'",
        "vendor_credits.js": "'/vendor-credits'",
        "payments.js": "'/payments'",
        "payroll.js": "'/payroll'",
        "bills.js": "'/bills'",
        "invoices.js": "'/invoices?is_sales_receipt=false'",
    }
    for name, path in pages.items():
        text = (JS / name).read_text(encoding="utf-8")
        assert f"await listSource({path})" in text, name
        assert "source," in text or "source })" in text, name
        # no page keeps a cap of its own any more
        assert "showAll" not in text and "listCapNote" not in text, name
    utils = (JS / "utils.js").read_text(encoding="utf-8")
    assert "function listCapNote" not in utils and "function listRows(" not in utils
    # the review queue and a customer's payments are read to the end
    banking = (JS / "banking.js").read_text(encoding="utf-8")
    assert "review = await fetchAllPages(`/banking/transactions?" in banking
    customers = (JS / "customers.js").read_text(encoding="utf-8")
    assert "fetchAllPages(`/payments?customer_id=${id}`)" in customers
