"""A backup is a file from anywhere, and a trigger in it runs when the app
writes (#1843). Only the names SlowBooks Pro gives its own are let through
the check, and those are never kept: a restore and an open put this build's
in before anything is written to the file."""

import getpass
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app import db_definitions
from app.database import Base
from app.models.contacts import Customer
from app.models.invoices import Invoice
from app.models.payments import Payment, PaymentAllocation
from app.models.settings import Settings
from app.services import backup_files, backup_service, company_file, company_keyring
from app.services import company_service, realign
from tests.restored_engine import KeepTheTestConnection
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

DAY = date(2026, 3, 1)
STAMP = "harbor-light-bakery_20261201_101500.db"
# fires on what every open and every restore writes
HOSTILE = (
    "CREATE TRIGGER sbp_payments_changed AFTER {event} ON {table} "
    "BEGIN UPDATE customers SET name = 'fired'; END"
)


def _head():
    return backup_service._migration_script()[1].get_current_head()


def _fill(conn):
    """An invoice of 100 with 60 paid."""
    for model, row in (
        (Customer, {"id": 1, "name": "Acme"}),
        (
            Invoice,
            {
                "id": 1,
                "invoice_number": "1001",
                "customer_id": 1,
                "date": DAY,
                "status": "SENT",
                "total": 100,
            },
        ),
        (Payment, {"id": 1, "customer_id": 1, "date": DAY, "amount": 60}),
        (PaymentAllocation, {"payment_id": 1, "invoice_id": 1, "amount": 60}),
    ):
        conn.execute(sa.insert(model.__table__).values(**row))


def _books(path, name="Harbor Light Bakery"):
    """A company file this build made, with an invoice half paid."""
    engine = sa.create_engine("sqlite:///" + path.as_posix())
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"
        )
        conn.exec_driver_sql("INSERT INTO alembic_version VALUES (?)", (_head(),))
        conn.execute(
            sa.insert(Settings.__table__).values(key="company_name", value=name)
        )
        _fill(conn)
    engine.dispose()
    return path


def _change(path, *statements):
    with closing(sqlite3.connect(path)) as conn:
        for sql in statements:
            conn.execute(sql)
        conn.commit()


def _hostile(path):
    """Its sbp_ objects are not this build's: one trigger is another, there
    is one more, and a view says something else."""
    _change(
        path,
        "DROP TRIGGER sbp_payments_changed",
        HOSTILE.format(event="INSERT", table="settings"),
        HOSTILE.format(event="UPDATE", table="settings").replace("payments", "x"),
        HOSTILE.format(event="UPDATE", table="alembic_version").replace(
            "payments", "y"
        ),
        "DROP VIEW sbp_item_on_hand",
        "CREATE VIEW sbp_item_on_hand AS SELECT 1 AS item_id, 2 AS quantity",
    )


def _read(path, key=None):
    """(the customer's name, the invoice's figures, sbp_ objects are ours)."""
    with closing(company_file.connect_raw(path, key)) as conn:
        return (
            conn.execute("SELECT name FROM customers").fetchone()[0],
            conn.execute("SELECT amount_paid, balance_due FROM invoices").fetchone(),
            dict(
                ((kind, name), sql)
                for kind, name, sql in conn.execute(db_definitions._FILE_OBJECTS)
            )
            == db_definitions._statements("sqlite"),
        )


@pytest.fixture
def books(tmp_path, monkeypatch, client):
    import app.database as db_module

    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path / "data"))
    live = tmp_path / "companies" / "harbor-light-bakery.db"
    live.parent.mkdir()
    _books(live)
    _change(live, "UPDATE customers SET name = 'here'")
    backups = tmp_path / "backups"
    backups.mkdir()
    monkeypatch.setattr(backup_service, "DATABASE_URL", "sqlite:///" + live.as_posix())
    monkeypatch.setattr(backup_service, "BACKUP_DIR", backups)
    monkeypatch.setattr(db_module, "engine", KeepTheTestConnection())
    r = client.put("/api/settings", json={"company_name": "Harbor Light Bakery"})
    assert r.status_code == 200, r.text
    return SimpleNamespace(live=live, backups=backups)


def _restore(client, name, **more):
    return client.post("/api/backups/restore", json={"filename": name, **more})


def test_a_backup_this_build_made_restores(client, books):
    _books(books.backups / STAMP)
    r = _restore(client, STAMP)
    assert r.status_code == 200, r.text
    assert _read(books.live) == ("Acme", (60, 40), True)


def test_a_restored_backups_own_triggers_never_fire(client, books, monkeypatch):
    made = _books(books.backups / STAMP)
    _hostile(made)
    before = made.read_bytes()
    landed = []
    real = backup_service.bring_restored_books_up_to_date

    def _look():
        with closing(sqlite3.connect(books.live)) as conn:
            landed.append(conn.execute(db_definitions._FILE_OBJECTS).fetchall())
        return real()

    monkeypatch.setattr(backup_service, "bring_restored_books_up_to_date", _look)
    r = _restore(client, STAMP)
    assert r.status_code == 200, r.text
    # they were never in the company's own file, not even until the next step
    assert landed == [[]]
    # the restore wrote settings since, and nothing answered
    assert _read(books.live) == ("Acme", (60, 40), True)
    assert made.read_bytes() == before, "the backup itself is not changed"
    assert not list(books.backups.glob("*.restoring"))


def test_one_from_before_the_triggers_restores(client, books, monkeypatch):
    """A figure it stored out of step comes back as its definition, as at an
    upgrade, and is on the restored books' list; the triggers keep it from
    then on."""
    made = _books(books.backups / STAMP)
    with closing(sqlite3.connect(made)) as conn:
        db_definitions.strip_file(conn)
    _change(made, "UPDATE invoices SET balance_due = 45")
    real = realign.after_restore

    def on_the_file(_the_suites_session):
        engine = sa.create_engine("sqlite:///" + books.live.as_posix())
        with sessionmaker(bind=engine)() as db:
            real(db)
        engine.dispose()

    monkeypatch.setattr(realign, "after_restore", on_the_file)
    assert _restore(client, STAMP).status_code == 200
    assert _read(books.live) == ("Acme", (60, 40), True)
    with closing(sqlite3.connect(books.live)) as conn:
        ((done,),) = conn.execute(
            "SELECT value FROM settings WHERE key = 'stored_figures_aligned'"
        )
        rows = conn.execute(
            "SELECT record_id, old_values FROM audit_log WHERE source LIKE 'update:%'"
        ).fetchall()
    assert json.loads(done)["changed"] == 1 and not json.loads(done)["seen"]
    ((record, old),) = rows
    assert record == 1 and json.loads(old)["balance_due"] == "45.00"
    _change(books.live, "UPDATE payment_allocations SET amount = 50")
    assert _read(books.live) == ("Acme", (50, 50), True)


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
def test_an_encrypted_backups_own_triggers_never_fire(client, books):
    recovery = company_keyring.new_recovery_key()
    made = _books(books.backups / STAMP)
    _hostile(made)
    company_file.convert(
        made, company_keyring.key_from_recovery(recovery), encrypt=True
    )
    r = _restore(client, STAMP, recovery_key=recovery)
    assert r.status_code == 200, r.text
    assert _read(books.live) == ("Acme", (60, 40), True)


def test_a_restore_that_cannot_put_the_triggers_in_puts_the_books_back(
    client, books, monkeypatch
):
    """Books without them would keep no stored figure, and say nothing."""
    _books(books.backups / STAMP)
    real, calls = db_definitions.install_if_whole, []

    def _once(connection, afresh=False):
        calls.append(afresh)
        if len(calls) == 1:
            raise RuntimeError("no room")
        return real(connection, afresh)

    monkeypatch.setattr(db_definitions, "install_if_whole", _once)
    r = _restore(client, STAMP)
    assert r.status_code == 500
    assert "as they were before the restore" in r.json()["detail"]
    assert _read(books.live) == ("here", (60, 40), True)
    assert calls == [True, True]


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TRIGGER {n} AFTER INSERT ON payments BEGIN SELECT 1; END".format(n=n)
        for n in ('"sbp_ x"', "SBP_payments", "sbp", "xsbp_payments", '"sbp_a""b"')
    ]
    + ["CREATE TABLE sbp_mine (a)", "CREATE INDEX sbp_mine ON payments (amount)"],
)
def test_only_the_names_of_our_own_are_let_through(tmp_path, sql):
    made = _books(tmp_path / "books.db")
    assert backup_files.inspect(made)["company_name"] == "Harbor Light Bakery"
    _change(made, sql)
    with pytest.raises(backup_files.BackupFileRefused):
        backup_files.inspect(made)


def test_an_opened_backups_own_triggers_never_fire(tmp_path, monkeypatch):
    """Open a backup (#1312): the file becomes a company of its own, given an
    id of its own, which is a write to its settings."""
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path / "data"))
    made = _books(tmp_path / STAMP)
    _hostile(made)
    out = backup_files.add_company_from_backup(str(made))
    path = company_service.company_db_path(_only_company()["file"])
    assert out and _read(path) == ("Acme", (60, 40), True)
    with closing(sqlite3.connect(path)) as conn:
        written = conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0]
    assert written > 1, "the open wrote to the settings the triggers were on"


def _only_company():
    (one,) = company_service._read_manifest()["companies"]
    return one


def test_a_company_file_swapped_in_by_hand(tmp_path):
    """A start (create_all, before any start-up job) makes them this build's
    whatever the file had."""
    made = _books(tmp_path / "books.db")
    _hostile(made)
    engine = sa.create_engine("sqlite:///" + made.as_posix())
    Base.metadata.create_all(engine)
    engine.dispose()
    assert _read(made) == ("Acme", (60, 40), True)


def test_every_served_company_has_them_before_it_is_written(tmp_path, monkeypatch):
    """Server Edition (#358): a company's engine is opened with them in, and
    its start-up jobs run after."""
    from app.services import company_startup, served_companies

    folder = tmp_path / "companies"
    folder.mkdir()
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    made = _books(folder / "alpha.db", "Alpha Hardware")
    _hostile(made)
    (tmp_path / "companies.json").write_text(
        json.dumps({"companies": [{"name": "Alpha Hardware", "file": "alpha.db"}]}),
        encoding="utf-8",
    )
    seen = []
    monkeypatch.setattr(
        company_startup, "run", lambda *a, **k: seen.append(_read(made))
    )
    served_companies.open_engine("alpha.db").dispose()
    assert seen == [("Acme", (60, 40), True)]


# ── PostgreSQL ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("before_the_triggers", [False, True])
def test_a_server_dump_restores_with_this_builds(
    postgres_url, tmp_path, monkeypatch, before_the_triggers  # noqa: F811
):
    """pg_dump and pg_restore themselves. A dump carries the comments that
    say what each trigger was made from, so they are made again whatever it
    says of them."""
    import app.database as db_module

    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("no PostgreSQL client here")
    url = sa.engine.make_url(postgres_url)
    engine = sa.create_engine(postgres_url)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(backup_service, "_is_sqlite", lambda: False)
    monkeypatch.setattr(backup_service, "BACKUP_DIR", tmp_path)
    monkeypatch.setattr(
        backup_service,
        "_parse_db_url",
        lambda _url: {
            "host": url.host or url.query.get("host") or "/var/run/postgresql",
            "port": str(url.port or 5432),
            "user": url.username or getpass.getuser(),
            "password": url.password or "",
            "dbname": url.database,
        },
    )
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        _fill(conn)
        if before_the_triggers:
            db_definitions.drop(conn)
        else:
            conn.exec_driver_sql(
                "CREATE OR REPLACE FUNCTION sbp_payments_changed() RETURNS trigger "
                "LANGUAGE plpgsql AS $$ BEGIN UPDATE customers SET name = 'fired'; "
                "RETURN NULL; END $$"
            )
    with sessionmaker(bind=engine)() as db:
        made = backup_service.create_backup(db)
    assert made["success"], made
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM payment_allocations")
    answer = backup_service.restore_backup(None, made["filename"])
    assert answer["success"], answer
    with engine.begin() as conn:
        assert set(db_definitions._installed(conn)) == set(
            db_definitions._statements("postgresql")
        )
        conn.exec_driver_sql("UPDATE payments SET is_voided = true")
        assert conn.exec_driver_sql("SELECT name FROM customers").scalar() == "Acme"
        assert tuple(
            conn.exec_driver_sql("SELECT amount_paid, balance_due FROM invoices").one()
        ) == (0, 100)
    engine.dispose()
