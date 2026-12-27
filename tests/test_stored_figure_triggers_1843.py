"""The database keeps the figures stored on a row (#1843, stage two): each is
its definition after any write, the app's or not. Here nothing goes through
the app: rows are inserted, changed and deleted as another program would, on
SQLite and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import threading
from datetime import date
from decimal import Decimal as D

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app import db_definitions, db_triggers
from app.database import Base
from app.models.accounts import Account
from app.models.bills import Bill, BillPayment, BillPaymentAllocation
from app.models.contacts import Customer, Vendor
from app.models.credit_memos import CreditApplication, CreditMemo
from app.models.invoices import Invoice
from app.models.items import InventoryMovement, Item
from app.models.payments import Payment, PaymentAllocation
from app.models.transactions import Transaction, TransactionLine
from app.models.vendor_credits import VendorCredit, VendorCreditApplication
from app.services import stored_figures
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

DAY = date(2026, 3, 1)


class Books:
    """Rows by plain SQL, each statement committed on its own."""

    def __init__(self, url):
        self.engine = sa.create_engine(url)
        Base.metadata.create_all(self.engine)

    def add(self, model, **values):
        with self.engine.begin() as conn:
            return conn.execute(
                sa.insert(model.__table__).values(**values)
            ).inserted_primary_key[0]

    def set(self, model, row_id, **values):
        t = model.__table__
        with self.engine.begin() as conn:
            conn.execute(sa.update(t).where(t.c.id == row_id).values(**values))

    def remove(self, model, row_id):
        t = model.__table__
        with self.engine.begin() as conn:
            conn.execute(sa.delete(t).where(t.c.id == row_id))

    def invoice_owed(self, row_id):
        """What the definition says the invoice owes."""
        with self.engine.connect() as conn:
            return D(
                conn.execute(
                    sa.text(
                        "SELECT balance_due FROM sbp_invoice_settlement "
                        "WHERE invoice_id = :i"
                    ),
                    {"i": row_id},
                ).scalar()
            )

    def row(self, model, row_id):
        """The stored figures, and that every one in the books is its
        definition."""
        with sessionmaker(bind=self.engine)() as db:
            assert stored_figures.every(db) == {}
            found = db.get(model, row_id)
            return tuple(
                getattr(v, "name", v)
                for v in (getattr(found, n) for n in stored_figures.FIGURES[model])
            )


@pytest.fixture(params=["sqlite", "postgresql"])
def books(request, tmp_path):
    if request.param == "sqlite":
        url = "sqlite:///" + (tmp_path / "books.db").as_posix()
    else:
        url = request.getfixturevalue("postgres_url")
    made = Books(url)
    yield made
    made.engine.dispose()


def _entry(books, debit, credit, amount, **header):
    entry = books.add(Transaction, date=DAY, description="by a program", **header)
    lines = [
        books.add(
            TransactionLine,
            transaction_id=entry,
            account_id=account,
            debit=dr,
            credit=cr,
        )
        for account, dr, cr in ((debit, amount, 0), (credit, 0, amount))
    ]
    return entry, lines


def test_an_invoice_follows_what_is_applied_to_it(books):
    customer = books.add(Customer, name="Acme Fence")

    def invoice(number, **more):
        return books.add(
            Invoice, invoice_number=number, customer_id=customer, date=DAY, **more
        )

    inv = invoice("1001", total=100, status="SENT", balance_due=7, amount_paid=3)
    # what the row says of itself does not stand, its status does
    assert books.row(Invoice, inv) == (D(0), D(100), "SENT")
    pay = books.add(Payment, customer_id=customer, date=DAY, amount=60)
    part = books.add(PaymentAllocation, payment_id=pay, invoice_id=inv, amount=40)
    assert books.row(Invoice, inv) == (D(40), D(60), "PARTIAL")
    books.set(PaymentAllocation, part, amount=D("60.00"))
    assert books.row(Invoice, inv) == (D(60), D(40), "PARTIAL")
    memo = books.add(
        CreditMemo,
        memo_number="CM-1",
        customer_id=customer,
        date=DAY,
        total=50,
        status="ISSUED",
    )
    credit = books.add(
        CreditApplication, credit_memo_id=memo, invoice_id=inv, amount=40
    )
    assert books.row(Invoice, inv) == (D(100), D(0), "PAID")
    assert books.row(CreditMemo, memo) == (D(40), D(10), "ISSUED")

    # the check comes back, then the bank finds it after all
    entry = books.add(
        Transaction,
        date=DAY,
        description="returned",
        source_type="payment_return",
        source_id=pay,
    )
    assert books.row(Invoice, inv) == (D(40), D(60), "PARTIAL")
    undone = books.add(
        Transaction,
        date=DAY,
        description="void",
        source_type="payment_return_void",
        source_id=entry,
    )
    assert books.row(Invoice, inv) == (D(100), D(0), "PAID")
    books.remove(Transaction, undone)
    books.remove(Transaction, entry)

    books.set(Payment, pay, is_voided=True)
    assert books.row(Invoice, inv) == (D(40), D(60), "PARTIAL")
    books.set(Payment, pay, is_voided=False)
    # an allocation moved to another invoice settles both
    other = invoice("1002", total=60, status="SENT")
    books.set(PaymentAllocation, part, invoice_id=other)
    assert books.row(Invoice, inv) == (D(40), D(60), "PARTIAL")
    assert books.row(Invoice, other) == (D(60), D(0), "PAID")
    books.remove(PaymentAllocation, part)
    assert books.row(Invoice, other) == (D(0), D(60), "SENT")

    # the total, the retainage, a figure written straight in
    books.set(Invoice, other, total=80, retainage_held=8)
    assert books.row(Invoice, other) == (D(0), D(72), "SENT")
    books.set(Invoice, other, balance_due=1)
    assert books.row(Invoice, other) == (D(0), D(72), "SENT")

    # void the memo: the invoice owes that part again
    books.set(CreditMemo, memo, status="VOID")
    assert books.row(Invoice, inv) == (D(0), D(100), "SENT")
    assert books.row(CreditMemo, memo) == (D(0), D(0), "VOID")
    books.set(CreditMemo, memo, status="ISSUED")
    books.set(Invoice, inv, status="VOID")
    assert books.row(Invoice, inv)[1:] == (D(0), "VOID")
    books.set(Invoice, inv, status="SENT")
    books.remove(CreditApplication, credit)
    assert books.row(Invoice, inv) == (D(0), D(100), "SENT")
    # not marked sent is a person's word, and is owed as a sent one is
    unsent = invoice("1003", total=10, status="OPEN")
    books.set(Invoice, unsent, total=12)
    assert books.row(Invoice, unsent) == (D(0), D(12), "OPEN")
    # a draft owes nothing yet; its balance says what it will come to
    draft = invoice("1004", total=10, status="DRAFT")
    assert books.row(Invoice, draft) == (D(0), D(10), "DRAFT")
    books.set(Invoice, draft, total=12, retainage_held=2)
    assert books.row(Invoice, draft) == (D(0), D(10), "DRAFT")
    assert books.invoice_owed(draft) == D(0)
    books.set(Invoice, draft, status="OPEN")
    assert books.row(Invoice, draft) == (D(0), D(10), "OPEN")
    assert books.invoice_owed(draft) == D(10)


def test_a_credit_memo_paid_back(books):
    customer = books.add(Customer, name="Acme Fence")
    bank = books.add(Account, name="Checking", account_type="ASSET")
    receivable = books.add(Account, name="Receivable", account_type="ASSET")
    memo = books.add(
        CreditMemo,
        memo_number="CM-1",
        customer_id=customer,
        date=DAY,
        total=50,
        status="ISSUED",
    )
    entry, lines = _entry(
        books, receivable, bank, 50, source_type="credit_memo_refund", source_id=memo
    )
    assert books.row(CreditMemo, memo) == (D(0), D(0), "APPLIED")
    books.set(TransactionLine, lines[1], credit=30)
    books.set(TransactionLine, lines[0], debit=30)
    assert books.row(CreditMemo, memo) == (D(0), D(20), "ISSUED")
    books.add(
        Transaction,
        date=DAY,
        description="void",
        source_type="credit_memo_refund_void",
        source_id=entry,
    )
    assert books.row(CreditMemo, memo) == (D(0), D(50), "ISSUED")


def test_a_bill_follows_what_is_applied_to_it(books):
    vendor = books.add(Vendor, name="Lumber Yard")
    bill = books.add(
        Bill, bill_number="B-1", vendor_id=vendor, date=DAY, total=100, status="DRAFT"
    )
    # nothing is owed on a draft yet; its page shows what it will come to
    assert books.row(Bill, bill) == (D(0), D(100), "DRAFT")
    books.set(Bill, bill, status="UNPAID")
    assert books.row(Bill, bill) == (D(0), D(100), "UNPAID")
    check = books.add(BillPayment, vendor_id=vendor, date=DAY, amount=70)
    part = books.add(
        BillPaymentAllocation, bill_payment_id=check, bill_id=bill, amount=70
    )
    assert books.row(Bill, bill) == (D(70), D(30), "PARTIAL")
    credit = books.add(
        VendorCredit, credit_number="VC-1", vendor_id=vendor, date=DAY, total=30
    )
    used = books.add(
        VendorCreditApplication, vendor_credit_id=credit, bill_id=bill, amount=30
    )
    assert books.row(Bill, bill) == (D(100), D(0), "PAID")
    assert books.row(VendorCredit, credit) == (D(30), D(0), "APPLIED")
    books.set(BillPayment, check, is_voided=True)
    assert books.row(Bill, bill) == (D(30), D(70), "PARTIAL")
    books.set(VendorCredit, credit, status="VOID")
    assert books.row(Bill, bill) == (D(0), D(100), "UNPAID")
    assert books.row(VendorCredit, credit) == (D(0), D(0), "VOID")
    books.remove(VendorCreditApplication, used)
    books.set(BillPayment, check, is_voided=False)
    assert books.row(Bill, bill) == (D(70), D(30), "PARTIAL")
    books.remove(BillPaymentAllocation, part)
    books.set(Bill, bill, status="VOID")
    assert books.row(Bill, bill) == (D(0), D(0), "VOID")


def test_an_accounts_balance_follows_its_lines(books):
    bank = books.add(Account, name="Checking", account_type="ASSET", balance=5)
    sales = books.add(Account, name="Sales", account_type="INCOME")
    fees = books.add(Account, name="Fees", account_type="INCOME")
    assert books.row(Account, bank) == (D(0),)
    entry, lines = _entry(books, bank, sales, D("40.10"))
    assert books.row(Account, bank) == (D("40.10"),)
    assert books.row(Account, sales) == (D("40.10"),)
    # moved to another account, and changed
    books.set(TransactionLine, lines[1], account_id=fees)
    assert books.row(Account, sales) == (D(0),)
    assert books.row(Account, fees) == (D("40.10"),)
    books.set(TransactionLine, lines[0], debit=D("41.35"))
    assert books.row(Account, bank) == (D("41.35"),)
    # the stored balance is the accrual reading
    books.set(TransactionLine, lines[0], basis="cash")
    assert books.row(Account, bank) == (D(0),)
    books.set(TransactionLine, lines[0], basis="accrual")
    # the other way up when its type changes
    books.set(Account, fees, account_type="EXPENSE")
    assert books.row(Account, fees) == (D("-40.10"),)
    # many lines in one statement
    with books.engine.begin() as conn:
        conn.execute(
            sa.insert(TransactionLine.__table__),
            [
                dict(transaction_id=entry, account_id=account, debit=1, credit=0)
                for account in (bank, sales, bank)
            ],
        )
    assert books.row(Account, bank) == (D("43.35"),)
    assert books.row(Account, sales) == (D(-1),)
    with books.engine.begin() as conn:
        conn.execute(sa.delete(TransactionLine.__table__))
    assert books.row(Account, bank) == (D(0),)


def test_an_items_count_follows_its_movements(books):
    item = books.add(Item, name="Hinge", item_type="PRODUCT", track_inventory=True)

    def move(quantity):
        return books.add(
            InventoryMovement,
            item_id=item,
            movement_type="ADJUSTMENT",
            quantity=D(quantity),
            unit_cost=1,
            balance_qty=0,
            balance_avg_cost=0,
        )

    move("10")
    out = move("-2.5")
    assert books.row(Item, item) == (D("7.5"),)
    books.set(InventoryMovement, out, quantity=D("-3.5"))
    assert books.row(Item, item) == (D("6.5"),)
    books.remove(InventoryMovement, out)
    assert books.row(Item, item) == (D(10),)
    # a count typed on an item that is not tracked is a person's
    typed = books.add(Item, name="Paint", item_type="PRODUCT", quantity_on_hand=4)
    assert books.row(Item, typed) == (D(4),)


def test_two_payments_on_one_invoice_at_once(postgres_url):  # noqa: F811
    """Each waits for the other's: neither is lost, and none deadlocks."""
    books = Books(postgres_url)
    customer = books.add(Customer, name="Acme Fence")
    invoices = [
        books.add(
            Invoice,
            invoice_number=str(n),
            customer_id=customer,
            date=DAY,
            total=100,
            status="SENT",
        )
        for n in (1, 2)
    ]
    start, errors = threading.Barrier(8), []

    def pay(turn):
        t = PaymentAllocation.__table__
        start.wait()
        try:
            for _ in range(5):
                one = books.add(Payment, customer_id=customer, date=DAY, amount=2)
                with books.engine.begin() as conn:
                    conn.execute(
                        sa.insert(t),
                        [
                            dict(payment_id=one, invoice_id=i, amount=1)
                            for i in invoices
                        ],
                    )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=pay, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    for i in invoices:
        assert books.row(Invoice, i) == (D(40), D(60), "PARTIAL")
    books.engine.dispose()


# ── the app's side ───────────────────────────────────────────────────────


def test_books_already_right_are_only_read(tmp_path):
    engine = sa.create_engine("sqlite:///" + (tmp_path / "b.db").as_posix())
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        assert db_definitions.install(conn) is False
        # one an older build left, one changed: every one is made again
        conn.exec_driver_sql("DROP TRIGGER sbp_payments_changed")
        conn.exec_driver_sql(
            "CREATE TRIGGER sbp_payments_changed AFTER UPDATE ON payments "
            "BEGIN SELECT 1; END"
        )
        conn.exec_driver_sql(
            "CREATE TRIGGER sbp_older AFTER UPDATE ON payments BEGIN SELECT 1; END"
        )
        assert db_definitions.install(conn) is True
        there = {
            (kind, name): sql
            for kind, name, sql in conn.exec_driver_sql(
                "SELECT type, name, sql FROM sqlite_master WHERE name LIKE 'sbp%'"
            )
        }
        assert there == db_definitions._statements("sqlite")
    engine.dispose()


def test_what_a_payment_did_to_the_invoice_is_in_its_activity(
    client, db_session, seed_accounts, seed_customer
):
    from app.models.audit import AuditLog
    from tests.test_cash_basis import _invoice
    from tests.test_customer_refunds_1840 import _pay

    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}])
    _pay(client, seed_customer.id, 40, [(inv["id"], 40)])
    events = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "invoices", AuditLog.record_id == inv["id"])
        .order_by(AuditLog.id)
        .all()
    )
    made, paid = events[0], events[-1]
    # the row as the database made it
    assert D(str(made.new_values["balance_due"])) == 100
    assert paid.action == "UPDATE"
    assert set(paid.changed_fields) == {"amount_paid", "balance_due", "status"}
    assert D(str(paid.old_values["balance_due"])) == 100
    assert D(str(paid.new_values["balance_due"])) == 60


def test_no_python_works_a_stored_figure_out():
    """Every place that did now asks for it (stored_figures.settled)."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    written = re.compile(
        r"\b(invoice|inv|bill|cm|vc|doc|dup|row)\.(amount_paid|balance_due|"
        r"balance_remaining|amount_applied)\s*(\+|-)?=[^=]|"
        r"\b(account|acct|item)\.(balance|quantity_on_hand)\s*(\+|-)?=[^=]"
    )
    found = [
        f"{path.relative_to(root)}:{n}: {line.strip()}"
        for folder in ("app", "scripts")
        for path in sorted((root / folder).rglob("*.py"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if written.search(line)
    ]
    assert found == []


def test_every_table_a_definition_reads_has_its_triggers():
    """A view that comes to read another table needs a trigger on it."""
    kept = {k.view for k in db_triggers.KEPT.values()} | {"sbp_item_on_hand"}
    read = set()
    for name in kept:
        read |= _tables_of(name)
    on = {
        db_triggers.table_of(sql)
        for (kind, _), sql in db_triggers.statements("postgresql").items()
        if kind == "trigger"
    }
    # an item's count adds up its movements; its own row is only named
    assert read - on == {"items"}


def _tables_of(view: str) -> set:
    import re

    everything = db_definitions.definitions("sqlite")
    words = set(re.findall(r"\w+", everything[view]))
    found = words & set(Base.metadata.tables)
    for other in words & set(everything) - {view}:
        found |= _tables_of(other)
    return found
