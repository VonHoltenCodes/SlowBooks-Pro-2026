"""Books an older version wrote are brought to the definitions once, when this
version first opens or restores them (#1843): every stored figure, nothing in
the ledger, each change in the audit log and on Books Check. On SQLite and on
PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import logging
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app import __version__, db_definitions, db_triggers
from app.database import Base
from app.models.accounts import Account
from app.models.audit import AuditLog
from app.models.bills import Bill, BillPayment, BillPaymentAllocation
from app.models.contacts import Customer, Vendor
from app.models.credit_memos import CreditApplication, CreditMemo
from app.models.invoices import Invoice
from app.models.items import InventoryMovement, Item
from app.models.payments import Payment, PaymentAllocation
from app.models.settings import Settings
from app.models.transactions import Transaction, TransactionLine
from app.models.vendor_credits import VendorCredit
from app.services import company_startup, realign, stored_figures
from app.services.activity import _Words
from app.services.books_check import books_check
from tests.older_books import triggers_off
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

CLOSED, OPEN = date(2025, 11, 3), date(2026, 3, 1)
CLOSING = date(2025, 12, 31)
# what the figures are worked out from
RECORD = (
    Transaction,
    TransactionLine,
    Payment,
    PaymentAllocation,
    BillPayment,
    BillPaymentAllocation,
    CreditApplication,
    InventoryMovement,
)


def _no_triggers(conn, engine):
    """Nothing keeps a stored figure from here on, as in an older version."""
    for kind, name in db_triggers.statements(engine.dialect.name):
        if kind == "trigger":
            table = conn.dialect.name == "postgresql"
            on = f" ON {_table_of(engine, name)}" if table else ""
            conn.exec_driver_sql(f"DROP TRIGGER {name}{on}")


def _older(url, off=True):
    """A company file with nothing keeping its stored figures. In a closed
    period and in an open one: an invoice stored as paid with no payment, one
    half paid that says nothing was, and the same for bills. With `off` False
    the figures are what the definitions say."""
    engine = sa.create_engine(url)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        _no_triggers(conn, engine)

        def add(model, **values):
            made = conn.execute(sa.insert(model.__table__).values(**values))
            return made.inserted_primary_key[0]

        add(Settings, key="closing_date", value=CLOSING.isoformat())
        customer = add(Customer, name="Acme Fence")
        vendor = add(Vendor, name="Post Supply")
        bank = add(
            Account,
            name="Checking",
            account_number="1000",
            account_type="ASSET",
            balance=999 if off else 240,
        )
        sales = add(
            Account,
            name="Sales",
            account_number="4000",
            account_type="INCOME",
            balance=240,
        )
        ids = SimpleNamespace(bank=bank)
        for when, day in (("closed", CLOSED), ("open", OPEN)):
            entry = add(Transaction, date=day, description="by an older version")
            for account, dr, cr in ((bank, 120, 0), (sales, 0, 120)):
                add(
                    TransactionLine,
                    transaction_id=entry,
                    account_id=account,
                    debit=dr,
                    credit=cr,
                )

            def invoice(number, status, paid, due, total=100):
                return add(
                    Invoice,
                    invoice_number=f"{when}-{number}",
                    customer_id=customer,
                    date=day,
                    total=total,
                    status=status,
                    amount_paid=paid,
                    balance_due=due,
                )

            def bill(number, status, paid, due):
                return add(
                    Bill,
                    bill_number=f"{when}-{number}",
                    vendor_id=vendor,
                    date=day,
                    total=80,
                    status=status,
                    amount_paid=paid,
                    balance_due=due,
                )

            found = {
                # no payment on record
                "unpaid": invoice(*(1, "PAID", 100, 0) if off else (1, "SENT", 0, 100)),
                "bill": bill(*(1, "PAID", 80, 0) if off else (1, "UNPAID", 0, 80)),
                "half": invoice(
                    *(2, "SENT", 0, 100) if off else (2, "PARTIAL", 40, 60)
                ),
                "half_bill": bill(
                    *(2, "UNPAID", 0, 80) if off else (2, "PARTIAL", 30, 50)
                ),
                # the amounts agree, the word does not
                "word": invoice(3, "PAID" if off else "SENT", 0, 100),
                # as they should be, and to stay so
                "draft": invoice(4, "DRAFT", 0, 0, total=0),
                "nothing": invoice(5, "PAID", 0, 0, total=0),
            }
            pay = add(Payment, customer_id=customer, date=day, amount=40)
            add(
                PaymentAllocation,
                payment_id=pay,
                invoice_id=found["half"],
                amount=40,
            )
            pay = add(BillPayment, vendor_id=vendor, date=day, amount=30)
            add(
                BillPaymentAllocation,
                bill_payment_id=pay,
                bill_id=found["half_bill"],
                amount=30,
            )
            setattr(ids, when, SimpleNamespace(**found))
        ids.memo = add(
            CreditMemo,
            memo_number="CM-1",
            customer_id=customer,
            date=OPEN,
            total=50,
            status="ISSUED",
            amount_applied=10 if off else 0,
            balance_remaining=40 if off else 50,
        )
        ids.vendor_credit = add(
            VendorCredit,
            credit_number="VC-1",
            vendor_id=vendor,
            date=OPEN,
            total=50,
            status="APPLIED" if off else "ISSUED",
            amount_applied=50 if off else 0,
            balance_remaining=0 if off else 50,
        )
        ids.item = add(
            Item,
            name="Post cap",
            item_type="PRODUCT",
            track_inventory=True,
            quantity_on_hand=9 if off else 4,
        )
        add(
            InventoryMovement,
            item_id=ids.item,
            movement_type="PURCHASE",
            quantity=4,
            unit_cost=1,
            balance_qty=4,
            balance_avg_cost=1,
        )
        # its quantity is a note a person typed
        ids.note = add(
            Item,
            name="Labor",
            item_type="LABOR",
            track_inventory=False,
            quantity_on_hand=7,
        )
    with engine.begin() as conn:
        db_definitions.install(conn)
    return engine, ids


def _table_of(engine, name):
    return db_triggers.table_of(
        db_triggers.statements(engine.dialect.name)[("trigger", name)]
    )


@pytest.fixture(params=["sqlite", "postgresql"])
def url(request, tmp_path):
    if request.param == "sqlite":
        return "sqlite:///" + (tmp_path / "books.db").as_posix()
    return request.getfixturevalue("postgres_url")


def _rows(engine, *models):
    with engine.connect() as conn:
        return {
            m.__tablename__: conn.execute(
                sa.select(m.__table__).order_by(m.__table__.c.id)
            ).all()
            for m in models
        }


def _figures(engine, model, row_id):
    with sessionmaker(bind=engine)() as db:
        row = db.get(model, row_id)
        return tuple(
            getattr(v, "value", v)
            for v in (getattr(row, n) for n in stored_figures.FIGURES[model])
        )


def test_every_stored_figure_is_brought_to_its_definition_once(url):
    engine, ids = _older(url)
    try:
        new_session = sessionmaker(bind=engine)
        with new_session() as db:
            assert set(stored_figures.every(db)) == {
                "invoices",
                "bills",
                "credit_memos",
                "vendor_credits",
                "accounts",
                "items",
            }
        before = _rows(engine, *RECORD)
        assert company_startup.run(new_session) == []

        with new_session() as db:
            assert stored_figures.every(db) == {}
        for when in (ids.closed, ids.open):
            assert _figures(engine, Invoice, when.unpaid) == (0, 100, "sent")
            assert _figures(engine, Bill, when.bill) == (0, 80, "unpaid")
            assert _figures(engine, Invoice, when.half) == (40, 60, "partial")
            assert _figures(engine, Bill, when.half_bill) == (30, 50, "partial")
            assert _figures(engine, Invoice, when.word) == (0, 100, "sent")
            assert _figures(engine, Invoice, when.draft) == (0, 0, "draft")
            assert _figures(engine, Invoice, when.nothing) == (0, 0, "paid")
        assert _figures(engine, CreditMemo, ids.memo) == (0, 50, "issued")
        assert _figures(engine, VendorCredit, ids.vendor_credit) == (0, 50, "issued")
        assert _figures(engine, Account, ids.bank) == (240,)
        # its count stays: what its movements do not come to is a starting
        # quantity from before 2.27.0, recorded as a movement (2.34.1)
        assert _figures(engine, Item, ids.item) == (9,)
        assert _figures(engine, Item, ids.note) == (7,)
        # the ledger, the payments and the movements, in both periods; the
        # one movement more is the starting quantity's, with no entry (2.34.1)
        after = _rows(engine, *RECORD)
        added = after["inventory_movements"].pop()
        assert after == before
        assert (added.item_id, added.quantity, added.balance_qty) == (ids.item, 5, 9)
        assert (added.source_type, added.transaction_id) == ("starting_quantity", None)

        # once: a second start and a second server write nothing
        tables = [m for m in stored_figures.FIGURES] + [AuditLog, Settings]
        after = _rows(engine, *tables)
        assert company_startup.run(new_session) == []
        with new_session() as db:
            assert realign.bring_to_definition(db) is None
        assert _rows(engine, *tables) == after
    finally:
        engine.dispose()


def test_an_open_invoice_follows_its_payments_and_a_draft_is_left_alone(url):
    """An invoice an older version called Draft is in the books and reads
    Open by now: it follows what was paid on it like any other. A draft,
    which is not in the books, keeps what it will come to."""
    engine, ids = _older(url)
    try:
        with engine.begin() as conn:
            _no_triggers(conn, engine)
            customer = conn.execute(sa.select(Customer.__table__.c.id)).scalar()

            def invoice(number, status):
                made = conn.execute(
                    sa.insert(Invoice.__table__).values(
                        invoice_number=f"later-{number}",
                        customer_id=customer,
                        date=OPEN,
                        total=100,
                        status=status,
                        amount_paid=0,
                        balance_due=100,
                    )
                )
                return made.inserted_primary_key[0]

            untouched, paid_on, draft = (
                invoice(1, "OPEN"),
                invoice(2, "OPEN"),
                invoice(3, "DRAFT"),
            )
            pay = conn.execute(
                sa.insert(Payment.__table__).values(
                    customer_id=customer, date=OPEN, amount=25
                )
            ).inserted_primary_key[0]
            conn.execute(
                sa.insert(PaymentAllocation.__table__).values(
                    payment_id=pay, invoice_id=paid_on, amount=25
                )
            )
            db_definitions.install(conn)
        new_session = sessionmaker(bind=engine)
        assert company_startup.run(new_session) == []
        assert _figures(engine, Invoice, untouched) == (0, 100, "open")
        assert _figures(engine, Invoice, paid_on) == (25, 75, "partial")
        assert _figures(engine, Invoice, draft) == (0, 100, "draft")
        with new_session() as db:
            said = {
                r.record_id
                for r in db.query(AuditLog).filter(
                    AuditLog.source.like("update:%"), AuditLog.table_name == "invoices"
                )
            }
        assert paid_on in said and untouched not in said and draft not in said
    finally:
        engine.dispose()


def test_what_moved_is_in_the_audit_log_and_on_books_check(url):
    engine, ids = _older(url)
    try:
        new_session = sessionmaker(bind=engine)
        company_startup.run(new_session)
        with new_session() as db:
            rows = db.query(AuditLog).filter(AuditLog.source.like("update:%")).all()
            assert {r.source for r in rows} == {f"update:{__version__}"}
            # the one INSERT is the starting quantity's stock movement (2.34.1)
            recorded = [r for r in rows if r.action == "INSERT"]
            rows = [r for r in rows if r.action == "UPDATE"]
            assert {r.username for r in rows + recorded} == {"system"}
            assert [(r.table_name, r.new_values["item_id"]) for r in recorded] == [
                ("inventory_movements", ids.item)
            ]
            said = {(r.table_name, r.record_id): r for r in rows}
            row = said[("invoices", ids.closed.unpaid)]
            assert row.changed_fields == ["amount_paid", "balance_due", "status"]
            assert row.old_values == {
                "amount_paid": "100.00",
                "balance_due": "0.00",
                "status": "paid",
            }
            assert row.new_values == {
                "amount_paid": "0.00",
                "balance_due": "100.00",
                "status": "sent",
            }
            assert ("items", ids.item) not in said, "its count did not move"
            assert recorded[0].new_values["quantity"] == "5.0000"
            assert said[("accounts", ids.bank)].new_values == {"balance": "240.00"}
            assert ("items", ids.note) not in said
            assert ("invoices", ids.open.draft) not in said
            assert _Words(db).who(row.username, row.source) == (
                f"the system, in the update to {__version__}"
            )

            data = books_check(db)
            checks = {r["key"]: r for r in data["rows"]}
            for key in (
                "invoice_balances",
                "bill_balances",
                "credits_remaining",
                "account_balances",
                "items_on_hand",
            ):
                assert checks[key]["status"] == "pass", key
            unpaid = checks["update_paid_without_payment"]
            others = checks["update_corrected"]
            assert "Adjust Quantity" not in others["sentence"]
            assert "1 item had a starting quantity" in (
                checks["update_starting_quantities"]["sentence"]
            )
            assert unpaid["ok"] and others["ok"], "done, so not a difference"
            assert {(d["type"], d["number"]) for d in unpaid["documents"]} == {
                (kind, f"{when}-{number}")
                for when in ("closed", "open")
                for kind, number in (("invoice", 1), ("invoice", 3), ("bill", 1))
            }
            first = next(d for d in unpaid["documents"] if d["number"] == "open-1")
            assert first["why"] == (
                "Amount paid said $100.00, now says $0.00. Balance due said $0.00, "
                "now says $100.00. Status said Paid, now says Sent."
            )
            assert {(d["type"], d["number"]) for d in others["documents"]} == {
                ("invoice", "closed-2"),
                ("invoice", "open-2"),
                ("bill", "closed-2"),
                ("bill", "open-2"),
                ("credit_memo", "CM-1"),
                ("vendor_credit", "VC-1"),
                ("account", "1000 Checking"),
            }
            assert len(said) == len(unpaid["documents"]) + len(others["documents"])
            # a report as of a day before the update does not speak of it
            keys = {
                r["key"]
                for r in books_check(db, date.today() - timedelta(days=2))["rows"]
            }
            assert not {k for k in keys if k.startswith("update_")}
    finally:
        engine.dispose()


def test_books_with_nothing_out_of_step_say_nothing(url):
    engine, _ids = _older(url, off=False)
    try:
        new_session = sessionmaker(bind=engine)
        before = _rows(engine, *stored_figures.FIGURES)
        with new_session() as db:
            assert realign.bring_to_definition(db) == 0
            assert realign.record(db) is None
            assert db.query(AuditLog).count() == 0
            keys = {r["key"] for r in books_check(db)["rows"]}
            assert not {k for k in keys if k.startswith("update_")}
        assert _rows(engine, *stored_figures.FIGURES) == before
    finally:
        engine.dispose()


def test_an_amount_that_was_empty_is_on_record_and_not_listed(url):
    engine, ids = _older(url, off=False)
    try:
        with engine.begin() as conn:
            for name in ("sbp_invoices_changed",):
                on = f" ON {_table_of(engine, name)}" if "postgres" in url else ""
                conn.exec_driver_sql(f"DROP TRIGGER {name}{on}")
            conn.execute(
                sa.update(Invoice.__table__)
                .where(Invoice.id == ids.open.unpaid)
                .values(amount_paid=None)
            )
            db_definitions.install(conn)
        with sessionmaker(bind=engine)() as db:
            assert realign.bring_to_definition(db) == 0
            assert realign.record(db) is None
            (row,) = db.query(AuditLog).all()
            assert row.old_values == {"amount_paid": None}
            assert row.new_values == {"amount_paid": "0.00"}
    finally:
        engine.dispose()


def test_a_failure_is_named_in_the_log_and_tried_again(url, monkeypatch, caplog):
    engine, _ids = _older(url)
    try:
        new_session = sessionmaker(bind=engine)
        tables = [Invoice, AuditLog, Settings]
        before = _rows(engine, *tables)
        real, seen = realign._bring, []

        def broken(db, dialect, table):
            seen.append(table)
            if table == "items":
                raise RuntimeError("no")
            return real(db, dialect, table)

        monkeypatch.setattr(realign, "_bring", broken)
        monkeypatch.setattr(
            company_startup,
            "PASSES",
            [p for p in company_startup.PASSES if p[0] == company_startup.REALIGN],
        )
        with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
            assert company_startup.run(new_session) == [company_startup.REALIGN]
        assert seen[-1] == "items" and len(seen) == len(db_triggers.WHOLE)
        assert company_startup.REALIGN in caplog.text
        assert _rows(engine, *tables) == before, "none of it is half done"

        monkeypatch.setattr(realign, "_bring", real)
        assert company_startup.run(new_session) == []
        with new_session() as db:
            assert stored_figures.every(db) == {} and realign.record(db)
    finally:
        engine.dispose()


def test_a_failure_does_not_stop_the_app(monkeypatch, caplog, lifespan_client):
    def broken(db):
        raise RuntimeError("no")

    monkeypatch.setattr(realign, "bring_to_definition", broken)
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        with lifespan_client as c:
            assert c.get("/api/accounts").status_code == 200
    assert company_startup.REALIGN in caplog.text


def test_a_failure_does_not_fail_a_restore(db_session, monkeypatch, caplog):
    def broken(db):
        raise RuntimeError("no")

    monkeypatch.setattr(realign, "bring_to_definition", broken)
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        realign.after_restore(db_session)
    assert company_startup.REALIGN in caplog.text


# ── what the app says about it ───────────────────────────────────────────

UPDATE = "/api/reports/books-check/update"


@pytest.fixture
def off_by(db_session, seed_customer):
    """Make some invoices an older version stored as paid, and some whose
    balance alone is off, and bring them to their definition."""

    def make(paid, others):
        with triggers_off(db_session):
            for n in range(paid + others):
                db_session.add(
                    Invoice(
                        invoice_number=f"{n + 1:04}",
                        customer_id=seed_customer.id,
                        date=OPEN,
                        total=100,
                        status="paid" if n < paid else "sent",
                        amount_paid=100 if n < paid else 0,
                        balance_due=0 if n < paid else 99,
                    )
                )
        db_session.commit()
        return realign.bring_to_definition(db_session)

    return make


def test_the_app_says_so_once_and_keeps_the_list(client, off_by):
    assert off_by(paid=30, others=3) == 33
    got = client.get(UPDATE).json()
    assert got.pop("at")
    assert got == {
        "version": __version__,
        "changed": 33,
        "paid_with_nothing_behind": 30,
        "items": 0,
        "starting_quantities": 0,
        "counts_put_back": 0,
        "about_items": [],
        "notice": True,
    }
    unpaid = client.get(f"{UPDATE}/changes?paid_with_nothing_behind=true").json()
    assert [c["number"] for c in unpaid] == [f"{n:04}" for n in range(1, 31)]
    assert unpaid[0]["figures"][1] == {
        "field": "balance_due",
        "label": "Balance due",
        "was": "$0.00",
        "now": "$100.00",
    }
    # a page at a time, and never into the other list
    page = client.get(
        f"{UPDATE}/changes?paid_with_nothing_behind=true&skip=28&limit=10"
    ).json()
    assert [c["number"] for c in page] == ["0029", "0030"]
    past = f"{UPDATE}/changes?paid_with_nothing_behind=true&skip=30&limit=10"
    assert client.get(past).json() == []
    others = client.get(f"{UPDATE}/changes").json()
    assert [c["number"] for c in others] == ["0031", "0032", "0033"]
    row = next(
        r
        for r in client.get("/api/reports/books-check").json()["rows"]
        if r["key"] == "update_paid_without_payment"
    )
    assert (len(row["documents"]), row["more_documents"]) == (25, 5)

    assert client.post(f"{UPDATE}/seen").status_code == 200
    got = client.get(UPDATE).json()
    assert (got["notice"], got["changed"]) == (False, 33)
    assert len(client.get(f"{UPDATE}/changes").json()) == 3
    sentences = " ".join(
        r["sentence"] for r in client.get("/api/reports/books-check").json()["rows"]
    )
    assert "Adjust Quantity" not in sentences, "no item is on the list"
    for kind in ("csv", "pdf"):
        r = client.get(f"/api/reports/books-check/{kind}")
        assert r.status_code == 200, r.text
        if kind == "csv":
            assert "Stored as paid, with no payment on record" in r.text


def test_the_app_says_nothing_when_nothing_moved(client, db_session, off_by):
    nothing = {
        "version": None,
        "at": None,
        "changed": 0,
        "paid_with_nothing_behind": 0,
        "items": 0,
        "starting_quantities": 0,
        "counts_put_back": 0,
        "about_items": [],
        "notice": False,
    }
    assert client.get(UPDATE).json() == nothing  # it has not run
    assert off_by(paid=0, others=0) == 0
    assert client.get(UPDATE).json() == nothing
    assert client.get(f"{UPDATE}/changes").json() == []


def test_a_document_deleted_since_is_still_on_the_list(client, db_session, off_by):
    off_by(paid=0, others=2)
    db_session.delete(db_session.query(Invoice).filter_by(invoice_number="0001").one())
    db_session.commit()
    gone, other = client.get(f"{UPDATE}/changes").json()
    assert (gone["document_id"], gone["number"]) == (None, "")
    assert other["number"] == "0002"
    assert client.get("/api/reports/books-check").status_code == 200


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_list_and_the_notice_in_the_window():
    script = Path(__file__).parent / "js" / "realign_1843.test.cjs"
    done = subprocess.run(
        ["node", "--test", str(script)], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stdout + done.stderr
