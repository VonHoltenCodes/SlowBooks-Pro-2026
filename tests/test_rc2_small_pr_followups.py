"""Follow-ups to four small changes merged for 2.34.0:

- the foreign-key indexes (#1837) are on the models too, so a database built
  from the models has the same indexes as one the migrations built;
- the expense list (#1838) costs the same handful of queries however many
  expenses there are, and still names the account each was paid from;
- a token limited to the receipt-capture pack (#1829) reads vendors without
  their tax IDs.
"""

import importlib.util
from collections import Counter
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.database import Base
from app.main import app
from app.services.api_packs import VENDOR_TAX_ID, pack

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "migrations" / "versions" / "a7c3e9f1b5d2_foreign_key_indexes.py"


def _fk_indexes() -> dict[str, list[str]]:
    spec = importlib.util.spec_from_file_location("fk_indexes_1837", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.FK_INDEXES


def _single_column_indexes(engine) -> set[tuple[str, str, str]]:
    insp = sa.inspect(engine)
    return {
        (table, ix["column_names"][0], ix["name"])
        for table in insp.get_table_names()
        for ix in insp.get_indexes(table)
        if len(ix["column_names"]) == 1
    }


# ---- the indexes -----------------------------------------------------------


def test_every_index_the_migration_makes_is_on_the_model():
    missing = []
    for table, columns in _fk_indexes().items():
        indexed = {
            (tuple(c.name for c in ix.columns), ix.name)
            for ix in Base.metadata.tables[table].indexes
        }
        for column in columns:
            if ((column,), f"ix_{table}_{column}") not in indexed:
                missing.append(f"{table}.{column}")
    assert not missing, missing


def test_a_file_built_from_the_models_has_the_indexes_a_migrated_one_has(tmp_path):
    made = sa.create_engine("sqlite:///" + (tmp_path / "made.db").as_posix())
    Base.metadata.create_all(made)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + (tmp_path / "walked.db").as_posix()
    command.upgrade(cfg, "head")
    walked = sa.create_engine(cfg.attributes["database_url"])
    try:
        expected = {
            (table, column, f"ix_{table}_{column}")
            for table, columns in _fk_indexes().items()
            for column in columns
        }
        assert expected <= _single_column_indexes(made)
        assert expected <= _single_column_indexes(walked)
    finally:
        made.dispose()
        walked.dispose()


# ---- the expense list ------------------------------------------------------


def _expense(client, seed_accounts, n, **more):
    body = {
        "date": "2026-09-02",
        "expense_account_id": seed_accounts["6000"].id,
        "paid_from_account_id": seed_accounts["1000"].id,
        "amount": f"{10 + n}.00",
        "payee": f"Corner Hardware {n}",
    }
    body.update(more)
    r = client.post("/api/expenses", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _queries_to_list(client, db_engine):
    seen = []

    def note(_conn, _cursor, statement, *_args):
        seen.append(statement)

    event.listen(db_engine, "before_cursor_execute", note)
    try:
        r = client.get("/api/expenses")
    finally:
        event.remove(db_engine, "before_cursor_execute", note)
    assert r.status_code == 200, r.text
    return seen, r.json()


def test_the_expense_list_costs_the_same_queries_for_two_as_for_twelve(
    client, db_engine, seed_accounts
):
    vendor = client.post("/api/vendors", json={"name": "Sweet Forest Cafe"}).json()
    for n in range(2):
        _expense(client, seed_accounts, n, vendor_id=vendor["id"], payee=None)
    two, _ = _queries_to_list(client, db_engine)
    for n in range(2, 12):
        _expense(client, seed_accounts, n)
    twelve, rows = _queries_to_list(client, db_engine)
    assert len(rows) == 12
    # a failure names the statements the longer list ran that the shorter
    # one did not, so a count that differs says what made it differ
    extra = Counter(twelve) - Counter(two)
    assert len(twelve) == len(two), sorted(extra.elements())


def test_each_expense_in_the_list_names_what_it_was_paid_from(client, seed_accounts):
    _expense(client, seed_accounts, 1)
    _expense(client, seed_accounts, 2, paid_from_account_id=seed_accounts["2100"].id)
    rows = {r["payee"]: r for r in client.get("/api/expenses").json()}
    assert rows["Corner Hardware 1"]["paid_from_account_id"] == seed_accounts["1000"].id
    assert rows["Corner Hardware 1"]["paid_from_account_name"] == (
        seed_accounts["1000"].name
    )
    assert rows["Corner Hardware 2"]["paid_from_account_id"] == seed_accounts["2100"].id
    assert rows["Corner Hardware 2"]["expense_account_id"] == seed_accounts["6000"].id


# ---- the receipt-capture pack and a vendor's tax ID ------------------------


def _token(client, label, **body):
    r = client.post("/api/tokens", json={"label": label, **body})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def test_the_receipt_capture_pack_withholds_the_vendor_tax_id_and_says_so():
    p = pack("receipt-capture")
    assert VENDOR_TAX_ID in p.withholds
    assert any("tax ID" in line for line in p.not_in_it)
    # the packs that prepare tax forms need the number and keep it
    assert not pack("tax-preparation").withholds
    assert not pack("tax-preparation-read-only").withholds


def test_a_receipt_capture_token_reads_vendors_without_the_tax_id(
    client, seed_accounts
):
    made = client.post(
        "/api/vendors", json={"name": "Juniper Supply", "tax_id": "00-0000001"}
    )
    assert made.status_code == 201, made.text
    vendor_id = made.json()["id"]
    # the bookkeeper signed in still sees it
    assert client.get(f"/api/vendors/{vendor_id}").json()["tax_id"] == "00-0000001"

    tool = _token(client, "receipts", pack="receipt-capture")
    one = tool.get(f"/api/vendors/{vendor_id}")
    assert one.status_code == 200, one.text
    assert one.json()["name"] == "Juniper Supply"
    assert one.json()["tax_id"] is None
    listed = tool.get("/api/vendors")
    assert listed.status_code == 200, listed.text
    assert [v["tax_id"] for v in listed.json()] == [None]

    # a vendor the tool adds keeps the number it sent; it is not read back
    added = tool.post(
        "/api/vendors", json={"name": "Alder Freight", "tax_id": "00-0000002"}
    )
    assert added.status_code == 201, added.text
    assert added.json()["tax_id"] is None
    kept = client.get(f"/api/vendors/{added.json()['id']}").json()
    assert kept["tax_id"] == "00-0000002"


def test_a_token_with_no_pack_reads_the_tax_id_as_before(client, seed_accounts):
    client.post("/api/vendors", json={"name": "Juniper Supply", "tax_id": "00-0000001"})
    plain = _token(client, "books", role="bookkeeper")
    assert [v["tax_id"] for v in plain.get("/api/vendors").json()] == ["00-0000001"]
