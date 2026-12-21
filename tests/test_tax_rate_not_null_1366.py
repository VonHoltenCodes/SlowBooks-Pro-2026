"""A document's tax rate is NOT NULL, with a server default of 0 (#1366).

The seven documents that carry a rate kept it in a nullable column. The app
always wrote a number, but a row written to the database by something else
could leave it NULL, and one such bill took the whole Bills list down.
2.32.3 reads an empty rate as 0 (test_empty_tax_rate_1366.py); 2.33.0's
migration 7e2a47052486 sets every empty rate to 0 and makes the column
refuse one. Here: the migration on SQLite (and on PostgreSQL when
SLOWBOOKS_TEST_POSTGRES_URL names a server), the models agreeing with it,
and every way the app writes a rate still writing a number, an API
client's null included.
"""

import os
import sqlite3
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.database import Base
from app.models.contacts import Vendor

ROOT = Path(__file__).resolve().parent.parent
REVISION = "7e2a47052486"
BELOW = "b1351d4e7a2c"
TABLES = (
    "invoices",
    "estimates",
    "credit_memos",
    "recurring_invoices",
    "bills",
    "purchase_orders",
    "vendor_credits",
)
DAY = "2026-09-10"
LINE = {"description": "Catering, 40 guests", "quantity": 1, "rate": 1000}


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _cfg(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


# --- the migration ---------------------------------------------------------


def _filler(col: dict, n: int):
    """A value for a NOT NULL column with no default, by its type."""
    kind = str(col["type"]).upper()
    if getattr(col["type"], "enums", None):
        return col["type"].enums[0]
    if "BOOL" in kind:
        return False
    if "INT" in kind:
        return 0
    if "NUMERIC" in kind or "DECIMAL" in kind or "FLOAT" in kind:
        return 0
    if "DATETIME" in kind or "TIMESTAMP" in kind:
        return "2026-09-10 00:00:00"
    if "DATE" in kind:
        return DAY
    return f"R{n}"


_next_id = iter(range(100, 100000))
LEFT_OUT = object()  # an insert that does not name the rate


def _insert(conn, insp, table: str, given: dict, parents: dict) -> int:
    """A row on `table` with SQL (no ORM): what is given, and every other
    required column filled by type. A required foreign key gets a row of
    its own on the table it names (once per table; PostgreSQL checks
    them)."""
    n = next(_next_id)
    required_fks = {
        fk["constrained_columns"][0]: fk["referred_table"]
        for fk in insp.get_foreign_keys(table)
        if len(fk["constrained_columns"]) == 1
    }
    values = {"id": n}
    for col in insp.get_columns(table):
        name = col["name"]
        if name in given or name == "id":
            continue
        if col["nullable"] or col.get("default") is not None:
            continue
        referred = required_fks.get(name)
        if referred:
            if referred not in parents:
                parents[referred] = _insert(conn, insp, referred, {}, parents)
            values[name] = parents[referred]
        else:
            values[name] = _filler(col, n)
    values.update(given)
    names = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    conn.execute(text(f"INSERT INTO {table} ({names}) VALUES ({params})"), values)
    return n


def _put_rows(engine, rates_by_table: dict[str, list]) -> dict[str, list[int]]:
    """A row per rate on each table. Returns the ids by table."""
    insp = sa.inspect(engine)
    ids: dict[str, list[int]] = {}
    parents: dict[str, int] = {}
    with engine.begin() as conn:
        for table, rates in rates_by_table.items():
            ids[table] = []
            for rate in rates:
                given = {}
                if rate is not LEFT_OUT:
                    given["tax_rate"] = None if rate is None else str(rate)
                ids[table].append(_insert(conn, insp, table, given, parents))
    return ids


def _rates(engine, table) -> dict[int, Decimal | None]:
    with engine.connect() as conn:
        rows = conn.execute(text(f"SELECT id, tax_rate FROM {table}")).fetchall()
    return {r[0]: None if r[1] is None else Decimal(str(r[1])) for r in rows}


def _rate_column(engine, table) -> dict:
    return next(
        c for c in sa.inspect(engine).get_columns(table) if c["name"] == "tax_rate"
    )


def _refuses_a_null(engine, table) -> bool:
    try:
        _put_rows(engine, {table: [None]})
    except sa.exc.IntegrityError as exc:
        said = str(exc.orig).lower()
        assert "not null" in said or "not-null" in said, said
        assert "tax_rate" in said, said
        return True
    return False


def _schema_sql(db: Path) -> dict:
    """What SQLite says of the seven tables: every column, foreign key,
    index and CHECK constraint, the rate's own column set apart."""
    shape = {}
    with sqlite3.connect(db) as conn:
        for table in TABLES:
            cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
            shape[f"{table} columns"] = [c for c in cols if c[1] != "tax_rate"]
            # (the rewrite renumbers them: their id and seq are left out)
            shape[f"{table} foreign keys"] = sorted(
                fk[2:] for fk in conn.execute(f"PRAGMA foreign_key_list({table})")
            )
            indexes = {}
            for ix in conn.execute(f"PRAGMA index_list({table})").fetchall():
                cols_of = conn.execute(f"PRAGMA index_info('{ix[1]}')").fetchall()
                # an unnamed UNIQUE's autoindex is renumbered by the rewrite
                name = ix[1] if not ix[1].startswith("sqlite_autoindex") else ""
                indexes[(name, ix[2], tuple(c[2] for c in cols_of))] = ix[3]
            shape[f"{table} indexes"] = sorted(indexes.items())
    engine = sa.create_engine("sqlite:///" + db.as_posix())
    try:
        insp = sa.inspect(engine)
        for table in TABLES:
            shape[f"{table} checks"] = sorted(
                c["sqltext"] for c in insp.get_check_constraints(table)
            )
    finally:
        engine.dispose()
    return shape


def _walk(url: str, engine, check_schema_sql=None):
    """Below the migration: NULLs on every table, beside a rate that must
    not move. Up: the NULLs are 0, the rest is as it was, and the column
    refuses a NULL and fills a missing one. Down: nullable again, the 0s
    stay. Up and down a second time change nothing."""
    cfg = _cfg(url)
    command.upgrade(cfg, BELOW)
    ids = _put_rows(engine, {t: [None, None, Decimal("0.08875")] for t in TABLES})
    for table in TABLES:
        assert _rate_column(engine, table)["nullable"]
    before_sql = check_schema_sql() if check_schema_sql else None

    command.upgrade(cfg, REVISION)
    for table in TABLES:
        empty_a, empty_b, kept = ids[table]
        rates = _rates(engine, table)
        assert rates[empty_a] == 0 and rates[empty_b] == 0, table
        assert rates[kept] == Decimal("0.08875"), table
        column = _rate_column(engine, table)
        assert not column["nullable"], table
        assert column["default"] is not None and "0" in str(column["default"]), table
        assert _refuses_a_null(engine, table), table
        # an insert that leaves the rate out gets 0
        (left_out,) = _put_rows(engine, {table: [LEFT_OUT]})[table]
        assert _rates(engine, table)[left_out] == 0, table
    if check_schema_sql:
        # every other column, foreign key, index and CHECK of the seven
        # tables is as it was: only the rate's own definition changed
        after_sql = check_schema_sql()
        for name, before in before_sql.items():
            assert after_sql[name] == before, name

    command.stamp(cfg, BELOW)
    command.upgrade(cfg, REVISION)  # a second run changes nothing
    for table in TABLES:
        assert not _rate_column(engine, table)["nullable"]

    command.downgrade(cfg, BELOW)
    for table in TABLES:
        column = _rate_column(engine, table)
        assert column["nullable"], table
        assert column["default"] is None, table
        rates = _rates(engine, table)
        assert [rates[i] for i in ids[table]] == [0, 0, Decimal("0.08875")], table
        assert not _refuses_a_null(engine, table), table
    command.stamp(cfg, REVISION)
    command.downgrade(cfg, BELOW)  # and walking back twice is harmless


def test_the_migration_sits_on_the_bank_rule_amount():
    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    # review row and rule cost fields (#1501) sits on this one, budgets by
    # fiscal period (#1504) on it, and payment holds on bills (#1555) on that
    # is the head
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    assert script.get_revision("c2a7e4b9d1f3").down_revision == "b1504a7c3e91"
    assert script.get_revision("b1504a7c3e91").down_revision == "c1501d7a4e2b"
    assert script.get_revision("c1501d7a4e2b").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file_with_empty_rates(tmp_path):
    db = tmp_path / "company.db"
    url = "sqlite:///" + db.as_posix()
    engine = sa.create_engine(url)
    try:
        _walk(url, engine, check_schema_sql=lambda: _schema_sql(db))
    finally:
        engine.dispose()


def test_the_migration_on_a_file_with_no_empty_rates(tmp_path):
    db = tmp_path / "company.db"
    url = "sqlite:///" + db.as_posix()
    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)
        rates = [Decimal("0"), Decimal("0.0825"), Decimal("0.08875")]
        ids = _put_rows(engine, {t: rates for t in TABLES})
        command.upgrade(cfg, REVISION)
        for table in TABLES:
            stored = _rates(engine, table)
            assert [stored[i] for i in ids[table]] == rates, table
            assert not _rate_column(engine, table)["nullable"], table
    finally:
        engine.dispose()


@pytest.fixture
def postgres_url():
    """A scratch PostgreSQL database, dropped afterwards (the suite's
    convention): SLOWBOOKS_TEST_POSTGRES_URL is an admin URL; skipped
    without."""
    admin_url = os.environ.get("SLOWBOOKS_TEST_POSTGRES_URL")
    if not admin_url:
        pytest.skip("SLOWBOOKS_TEST_POSTGRES_URL is not set")
    pytest.importorskip("psycopg2")
    name = "slowbooks_rate_" + uuid.uuid4().hex[:12]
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


def test_the_migration_on_postgresql_with_empty_rates(postgres_url):
    engine = sa.create_engine(postgres_url)
    try:
        _walk(postgres_url, engine)
    finally:
        engine.dispose()


# --- the models agree with the migrated file ------------------------------


def test_the_models_say_what_the_migrated_file_has(tmp_path):
    db = tmp_path / "head.db"
    url = "sqlite:///" + db.as_posix()
    command.upgrade(_cfg(url), "head")
    engine = sa.create_engine(url)
    try:
        for table in TABLES:
            model = Base.metadata.tables[table].c.tax_rate
            assert model.nullable is False, table
            assert model.server_default.arg == "0", table
            assert model.default.arg == 0, table
            assert model.type.impl.precision == 7 and model.type.impl.scale == 6
            column = _rate_column(engine, table)
            assert column["nullable"] is False, table
            assert "NUMERIC(7, 6)" in str(column["type"]).upper(), table
    finally:
        engine.dispose()


def test_no_other_document_keeps_a_nullable_rate():
    """Every other table with a tax_rate column was NOT NULL already (a
    memorized transaction, a pay application). A bill line's use_tax_rate
    is a different thing: empty means no use tax accrued."""
    nullable = sorted(
        name
        for name, table in Base.metadata.tables.items()
        if "tax_rate" in table.c and table.c.tax_rate.nullable
    )
    assert nullable == []


# --- every way the app writes a rate writes a number -----------------------


def _stored(db_session, table, doc_id):
    db_session.expire_all()
    value = db_session.execute(
        text(f"SELECT tax_rate FROM {table} WHERE id = :id"), {"id": doc_id}
    ).scalar()
    assert value is not None
    return Decimal(str(value))


def _vendor(db_session, seed_accounts):
    v = Vendor(
        name="Cascade Flour Mill",
        is_active=True,
        default_expense_account_id=seed_accounts["5000"].id,
    )
    db_session.add(v)
    db_session.commit()
    return v.id


@pytest.mark.parametrize(
    "base, table",
    [
        ("/api/invoices", "invoices"),
        ("/api/estimates", "estimates"),
        ("/api/purchase-orders", "purchase_orders"),
        ("/api/recurring", "recurring_invoices"),
    ],
)
def test_an_edit_that_sends_a_null_rate_sets_it_to_0(
    client, db_session, seed_accounts, seed_customer, base, table
):
    """As before the column was NOT NULL: the null was stored empty and read
    as 0. Now it is stored as 0, not refused."""
    body = {"date": DAY, "tax_rate": 0.05, "lines": [LINE]}
    if table == "purchase_orders":
        body["vendor_id"] = _vendor(db_session, seed_accounts)
    else:
        body["customer_id"] = seed_customer.id
    if table == "recurring_invoices":
        body.update(frequency="monthly", start_date=body.pop("date"))
    doc = _ok(client.post(base, json=body))
    assert _stored(db_session, table, doc["id"]) == Decimal("0.05")

    edited = _ok(client.put(f"{base}/{doc['id']}", json={"tax_rate": None}))
    assert Decimal(str(edited["tax_rate"])) == 0
    assert _stored(db_session, table, doc["id"]) == 0
    _ok(client.put(f"{base}/{doc['id']}", json={"tax_rate": 0.05}))
    again = _ok(
        client.put(f"{base}/{doc['id']}", json={"tax_rate": None, "lines": [LINE]})
    )
    assert Decimal(str(again["tax_rate"])) == 0
    assert _stored(db_session, table, doc["id"]) == 0


def test_a_bill_edit_that_sends_a_null_rate_keeps_the_rate(
    client, db_session, seed_accounts
):
    """A bill's edit always kept its rate on a null (the re-post took the
    stored one). It still does, with or without the lines."""
    vid = _vendor(db_session, seed_accounts)
    bill = _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": vid,
                "bill_number": "CF-1001",
                "date": DAY,
                "tax_rate": 0.05,
                "lines": [LINE],
            },
        )
    )
    path = f"/api/bills/{bill['id']}"
    for body in ({"tax_rate": None}, {"tax_rate": None, "lines": [LINE]}):
        edited = _ok(client.put(path, json=body))
        assert Decimal(str(edited["tax_rate"])) == Decimal("0.05")
        assert Decimal(str(edited["total"])) == Decimal("1050.00")
        assert _stored(db_session, "bills", bill["id"]) == Decimal("0.05")


@pytest.mark.parametrize(
    "base, table",
    [
        ("/api/invoices", "invoices"),
        ("/api/estimates", "estimates"),
        ("/api/recurring", "recurring_invoices"),
        ("/api/credit-memos", "credit_memos"),
    ],
)
def test_a_new_document_with_a_null_rate_takes_the_default(
    client, db_session, seed_accounts, seed_customer, base, table
):
    """Left out or null, a new sales document takes the company's Default
    Tax Rate (#1129), as before."""
    _ok(client.put("/api/settings", json={"default_tax_rate": "7.5"}))
    body = {"customer_id": seed_customer.id, "date": DAY, "lines": [LINE]}
    body["tax_rate"] = None
    if table == "recurring_invoices":
        body.update(frequency="monthly", start_date=body.pop("date"))
    doc = _ok(client.post(base, json=body))
    assert _stored(db_session, table, doc["id"]) == Decimal("0.075")


@pytest.mark.parametrize(
    "base", ["/api/bills", "/api/purchase-orders", "/api/vendor-credits"]
)
def test_a_new_purchase_document_with_a_null_rate_is_refused_as_before(
    client, db_session, seed_accounts, base
):
    """A bill, purchase order or vendor credit takes a number for its rate
    (0 when left out); a null is a 422 that names the field, as it was
    before the column was NOT NULL. Never a 500."""
    body = {
        "vendor_id": _vendor(db_session, seed_accounts),
        "date": DAY,
        "tax_rate": None,
        "lines": [LINE],
    }
    if base == "/api/bills":
        body["bill_number"] = "CF-2001"
    r = client.post(base, json=body)
    assert r.status_code == 422, r.text
    assert "tax_rate" in r.text
    body.pop("tax_rate")
    doc = _ok(client.post(base, json=body))
    assert Decimal(str(doc["tax_rate"])) == 0


def test_a_rate_the_app_hands_over_empty_is_stored_as_0(
    db_session, seed_accounts, seed_customer
):
    """Below the routes: a model given no rate, or None, stores 0 (the
    column type writes an empty rate as 0), so an importer or a copy that
    hands over an empty rate is not refused by the NOT NULL."""
    from app.models.bills import Bill
    from app.models.credit_memos import CreditMemo
    from app.models.estimates import Estimate
    from app.models.invoices import Invoice
    from app.models.purchase_orders import PurchaseOrder
    from app.models.recurring import RecurringInvoice
    from app.models.vendor_credits import VendorCredit

    vid = _vendor(db_session, seed_accounts)
    cid = seed_customer.id
    d = date(2026, 9, 10)
    made = [
        Invoice(invoice_number="E-1", customer_id=cid, date=d, tax_rate=None),
        Estimate(estimate_number="E-1", customer_id=cid, date=d, tax_rate=None),
        CreditMemo(memo_number="E-1", customer_id=cid, date=d, tax_rate=None),
        RecurringInvoice(
            customer_id=cid,
            frequency="monthly",
            start_date=d,
            next_due=d,
            tax_rate=None,
        ),
        Bill(bill_number="E-1", vendor_id=vid, date=d, tax_rate=None),
        PurchaseOrder(po_number="E-1", vendor_id=vid, date=d, tax_rate=None),
        VendorCredit(credit_number="E-1", vendor_id=vid, date=d, tax_rate=None),
        Invoice(invoice_number="E-2", customer_id=cid, date=d),
    ]
    db_session.add_all(made)
    db_session.commit()
    for doc in made:
        assert _stored(db_session, doc.__tablename__, doc.id) == 0


def test_the_column_refuses_a_null_written_below_the_app(db_session):
    """The suite's own database (built from the models) refuses a NULL on
    every one of the seven, as a migrated company file does.
    test_empty_tax_rate_1366.py loosens a table inside its own tests only;
    this one, run after it, finds every table as the models make it."""
    for table in TABLES:
        info = db_session.execute(text(f"PRAGMA table_info({table})")).fetchall()
        rate = next(c for c in info if c[1] == "tax_rate")
        assert rate[3] == 1, table  # notnull
        assert rate[4] in ("0", "'0'"), table  # the server default
