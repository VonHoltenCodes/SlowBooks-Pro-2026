"""One action on one record at a time (2.34.3, #1956).

A void, a post, an approval or a pay run's Process is refused a second time
by a check its route makes. Two requests at the same moment could both make
that check before either had saved, and both went on: a journal entry
reversed twice, a pay run posted twice. get_db now makes the second wait
for the first before its route reads anything.

The PostgreSQL test needs SLOWBOOKS_TEST_POSTGRES_URL (an admin URL on a
server the test may CREATE/DROP DATABASE on) and skips without it."""

import contextlib
import os
import threading
import time
import uuid
from datetime import date
from decimal import Decimal

import pytest
import sqlalchemy as sa
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.services import one_at_a_time

# Actions on one record that are left out on purpose: they read, send, make
# a file, or save part of a record as an ordinary edit does. A new action
# word on a route goes here or into one_at_a_time.ACTIONS, so it is decided.
LEFT_OUT = {
    "attach",
    "bank",
    "bank-accounts",
    "charges",
    "check",
    "classifications",
    # a firm person into or out of every company (#1961): it starts a run,
    # and a second run is refused while one is under way
    "companies",
    "contacts",
    "create-checkout-session",
    "documents",
    "dry-run",
    "duplicate",
    "email",
    "email-preview",
    # a sign-in link asked of LedgerSync (#2030): it writes nothing here,
    # and the calls to LedgerSync already go one at a time
    "fix-link",
    "import",
    "lines",
    "nacha",
    "pdf",
    "portal-token",
    "profile",
    "pto",
    "rates",
    "refresh-lines",
    "region",
    "remind",
    "replace",
    "retry",  # Only a failed receipt can win the guarded update to waiting.
    # a firm person's password (#1961): one save to the firm's own
    # directory, under that directory's lock
    "reset-password",
    "seed",
    "send",
    "send-test",
    "sheets",
    "ssn",
    "statements",
    "update",
    "webhook",
}


def _actions_on_a_record():
    """Each POST /…/{id}/<action> the app documents: its path and the word."""
    from app.main import app

    for path, methods in app.openapi()["paths"].items():
        head, _, word = path.rstrip("/").rpartition("/")
        if "post" in methods and "{" in head and "{" not in word:
            yield path, word


def _sent(path):
    """PATH as a request would send it: each {name} a number."""
    import re

    return re.sub(r"\{[^}]+\}", "12", path)


def test_which_requests_wait():
    key = one_at_a_time.key_for
    assert key("POST", "/api/payroll/7/process") == "/api/payroll/7/process"
    assert key("post", "/api/journal/3/void/") == "/api/journal/3/void"
    # two records, two names
    assert key("POST", "/api/bills/1/void") != key("POST", "/api/bills/2/void")
    # an action on a record of a record
    assert key("POST", "/api/payments/4/refunds/9/void")
    # a read, a save, an action on no one record, an action left out
    assert key("GET", "/api/journal/3/void") is None
    assert key("PUT", "/api/bills/1") is None
    assert key("POST", "/api/bills") is None
    assert key("POST", "/api/bank-rules/apply") is None
    assert key("POST", "/api/invoices/1/email") is None
    assert key(None, None) is None


def test_every_action_on_a_record_is_decided():
    """Each POST /…/{id}/<action> in the app is one that waits its turn or
    one left out by name, and the ones that post to the ledger all wait."""
    seen = {}
    for path, word in _actions_on_a_record():
        seen.setdefault(word, path)
    undecided = {
        w: p for w, p in seen.items() if w not in one_at_a_time.ACTIONS | LEFT_OUT
    }
    assert not undecided, (
        "decide these: add the word to one_at_a_time.ACTIONS, or to LEFT_OUT "
        f"here: {undecided}"
    )
    assert not one_at_a_time.ACTIONS & LEFT_OUT
    paths = {path for path, _ in _actions_on_a_record()}
    for path in (
        "/api/payroll/{run_id}/process",
        "/api/payroll/{run_id}/void",
        "/api/journal/{entry_id}/void",
        "/api/bills/{bill_id}/void",
        "/api/invoices/{invoice_id}/void",
        "/api/payments/{payment_id}/void",
    ):
        assert path in paths, path
    for path, word in _actions_on_a_record():
        if word in {"void", "process", "approve", "post", "refund", "convert"}:
            assert one_at_a_time.key_for("POST", _sent(path)), path


# --------------------------------------------------------------------------
# Two requests at the same moment, through get_db, on a database of its own.
# --------------------------------------------------------------------------


def _two_at_once(url, monkeypatch, path):
    """A small app on URL with one record and two routes that do the same
    thing: read whether the record is done, wait, mark it done. /process is
    an action that waits its turn; /note is not. Answers the two status
    codes and how many times the record was marked."""
    import app.database as db_module

    kwargs = (
        {"connect_args": {"check_same_thread": False}}
        if url.startswith("sqlite")
        else {}
    )
    engine = sa.create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        db_module.enable_sqlite_tuning(engine)
    with engine.begin() as conn:
        conn.execute(
            sa.text("CREATE TABLE things (id INTEGER PRIMARY KEY, times INTEGER)")
        )
        conn.execute(sa.text("INSERT INTO things (id, times) VALUES (1, 0)"))
    monkeypatch.setattr(db_module, "SessionLocal", sessionmaker(bind=engine))
    small = FastAPI()
    both_reading = threading.Barrier(2)

    def once(thing_id: int, db: Session):
        times = db.execute(
            sa.text("SELECT times FROM things WHERE id = :i"), {"i": thing_id}
        ).scalar()
        if times:
            raise HTTPException(status_code=400, detail="already done")
        try:
            both_reading.wait(1.5)  # the other request has made the same check
        except threading.BrokenBarrierError:
            pass  # it is waiting its turn instead
        db.execute(
            sa.text("UPDATE things SET times = times + 1 WHERE id = :i"),
            {"i": thing_id},
        )
        db.commit()
        return {"ok": True}

    @small.post("/api/things/{thing_id}/process")
    def process(thing_id: int, db: Session = Depends(db_module.get_db)):
        return once(thing_id, db)

    @small.post("/api/things/{thing_id}/note")
    def note(thing_id: int, db: Session = Depends(db_module.get_db)):
        return once(thing_id, db)

    codes = []

    def send():
        with TestClient(small) as client:
            codes.append(client.post(path).status_code)

    threads = [threading.Thread(target=send) for _ in range(2)]
    for t in threads:
        t.start()
        time.sleep(0.05)
    for t in threads:
        t.join(30)
    with engine.connect() as conn:
        times = conn.execute(sa.text("SELECT times FROM things WHERE id = 1")).scalar()
    engine.dispose()
    return sorted(codes), times


def test_two_at_once_on_sqlite_the_second_is_refused(tmp_path, monkeypatch):
    codes, times = _two_at_once(
        f"sqlite:///{tmp_path / 'books.db'}", monkeypatch, "/api/things/1/process"
    )
    assert codes == [200, 400] and times == 1


def test_what_an_action_left_out_does_on_sqlite(tmp_path, monkeypatch):
    """The same two requests to a route that does not wait: both go on.
    This is what the test above would show without the wait."""
    codes, times = _two_at_once(
        f"sqlite:///{tmp_path / 'books.db'}", monkeypatch, "/api/things/1/note"
    )
    assert codes == [200, 200] and times == 2


@contextlib.contextmanager
def _scratch_pg():
    admin_url = os.environ.get("SLOWBOOKS_TEST_POSTGRES_URL")
    if not admin_url:
        pytest.skip("SLOWBOOKS_TEST_POSTGRES_URL is not set")
    pytest.importorskip("psycopg2")
    name = "slowbooks_once_" + uuid.uuid4().hex[:12]
    admin = sa.create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    except Exception as exc:  # pragma: no cover - depends on the machine
        admin.dispose()
        pytest.skip(f"cannot create a scratch PostgreSQL database: {exc}")
    url = sa.engine.make_url(admin_url).set(database=name)
    try:
        yield url.render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(
                sa.text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :n AND pid <> pg_backend_pid()"
                ),
                {"n": name},
            )
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def test_two_at_once_on_postgresql(monkeypatch):
    with _scratch_pg() as url:
        codes, times = _two_at_once(url, monkeypatch, "/api/things/1/process")
        assert codes == [200, 400] and times == 1
    with _scratch_pg() as url:
        codes, times = _two_at_once(url, monkeypatch, "/api/things/1/note")
        assert codes == [200, 200] and times == 2


def test_a_journal_entry_voided_twice_at_once_is_reversed_once(tmp_path):
    """#1956, with two connections to one company file."""
    from app.database import Base, enable_sqlite_tuning
    from app.models.accounts import Account, AccountType
    from app.models.transactions import Transaction, TransactionLine
    from app.routes.journal import void_journal_entry

    engine = sa.create_engine(
        f"sqlite:///{tmp_path / 'books.db'}", connect_args={"check_same_thread": False}
    )
    enable_sqlite_tuning(engine)
    Base.metadata.create_all(engine)
    Local = sessionmaker(bind=engine)
    with Local() as db:
        bank = Account(
            account_number="1000", name="Checking", account_type=AccountType.ASSET
        )
        rent = Account(
            account_number="6500", name="Rent", account_type=AccountType.EXPENSE
        )
        db.add_all([bank, rent])
        db.flush()
        entry = Transaction(
            id=1, date=date(2026, 3, 10), description="Rent", source_type="manual"
        )
        entry.lines = [
            TransactionLine(
                account_id=rent.id, debit=Decimal("100"), credit=Decimal("0")
            ),
            TransactionLine(
                account_id=bank.id, debit=Decimal("0"), credit=Decimal("100")
            ),
        ]
        db.add(entry)
        db.commit()
    together = threading.Barrier(2)
    results = []

    def void():
        with Local() as db:
            together.wait(10)
            # as get_db does for POST /api/journal/1/void
            one_at_a_time.hold(
                db,
                one_at_a_time.key_for("POST", "/api/journal/1/void"),
            )
            try:
                void_journal_entry(1, db=db, request=None)
                results.append(200)
            except HTTPException as exc:
                results.append(exc.status_code)

    threads = [threading.Thread(target=void) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [200, 400]
    with Local() as db:
        assert (
            db.query(Transaction)
            .filter(Transaction.source_type == "manual_void")
            .count()
            == 1
        )
    engine.dispose()


def test_a_pay_run_processed_twice_at_once_posts_once(tmp_path, monkeypatch):
    """The app itself on a company file of its own, with get_db as it ships:
    two Process requests for one draft pay run at the same moment. One is
    processed; the other is told it already was, and the ledger holds one
    payroll entry. The void after it finds one entry to reverse."""
    import app.database as db_module
    from app.database import Base, enable_sqlite_tuning
    from app.main import app
    from app.models.accounts import Account, AccountType
    from app.models.transactions import Transaction
    from app.seed.chart_of_accounts import CHART_OF_ACCOUNTS
    from app.services.audit import register_audit_hooks

    engine = sa.create_engine(
        f"sqlite:///{tmp_path / 'books.db'}", connect_args={"check_same_thread": False}
    )
    enable_sqlite_tuning(engine)
    Base.metadata.create_all(engine)
    Local = sessionmaker(bind=engine)
    register_audit_hooks(Local)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", Local)
    monkeypatch.setattr(app, "dependency_overrides", {})
    with Local() as db:
        for data in CHART_OF_ACCOUNTS:
            db.add(
                Account(
                    account_number=data["account_number"],
                    name=data["name"],
                    account_type=AccountType(data["account_type"]),
                    bank_kind=data.get("bank_kind"),
                    detail_type=data.get("detail_type"),
                    is_system=True,
                    balance=Decimal("0"),
                )
            )
        db.commit()
    import secrets

    first = TestClient(app)
    r = first.post("/api/auth/setup", json={"password": secrets.token_urlsafe(16)})
    assert r.status_code == 200, r.text
    r = first.post(
        "/api/employees",
        json={
            "first_name": "Ines",
            "last_name": "Moreno",
            "pay_type": "hourly",
            "pay_rate": 20,
            "pay_frequency": "biweekly",
            "filing_status": "single",
        },
    )
    assert r.status_code == 201, r.text
    r = first.post(
        "/api/payroll",
        json={
            "period_start": "2026-03-01",
            "period_end": "2026-03-14",
            "pay_date": "2026-03-20",
            "stubs": [{"employee_id": r.json()["id"], "hours": 80}],
        },
    )
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    second = TestClient(app)
    second.cookies.update(first.cookies)
    together = threading.Barrier(2)
    codes = []

    def process(client):
        together.wait(10)
        codes.append(client.post(f"/api/payroll/{run_id}/process").status_code)

    threads = [threading.Thread(target=process, args=(c,)) for c in (first, second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(codes) == [200, 400]
    with Local() as db:
        assert (
            db.query(Transaction).filter(Transaction.source_type == "payroll").count()
            == 1
        )
    r = first.post(f"/api/payroll/{run_id}/void")
    assert r.status_code == 200, r.text
    with Local() as db:
        assert (
            db.query(Transaction)
            .filter(Transaction.source_type == "payroll_void")
            .count()
            == 1
        )
    engine.dispose()
