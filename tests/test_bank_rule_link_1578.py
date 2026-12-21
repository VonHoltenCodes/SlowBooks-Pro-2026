"""A statement line names the bank rule that set its category (#1578).

A category a rule set and one picked by hand were kept in the same field
with nothing to tell them apart, so a rule run replaced a category picked
by hand (problem 2), and deleting or changing a rule left its categories
behind on the lines waiting in To Review (problem 1). The line now keeps
`category_rule_id`: a rule run fills a line with no category and keeps a
category a rule set in step with the rules, and never replaces a pick
made by hand; deleting or changing a rule takes back what it set. The
migration adds the column and walks back."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.banking import BankTransaction
from app.services.ofx_import import import_transactions
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
REVISION = "e7b3c1d9a5f2"
BELOW = "d3a5f19c0e42"


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


def _feed(client, account_id, name):
    return _ok(
        client.post(
            "/api/banking/accounts", json={"name": name, "account_id": account_id}
        )
    )


@pytest.fixture
def feed(client, seed_accounts):
    return _feed(client, seed_accounts["1000"].id, "Checking feed")


_fitid = iter(range(1, 10_000))


def _import(db, feed, *rows):
    """rows: (payee, amount). Returns the new lines by payee."""
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"L{next(_fitid)}",
                "date": date(2026, 11, 20),
                "amount": Decimal(a),
                "payee": p,
                "memo": p,
            }
            for p, a in rows
        ],
    )
    db.expire_all()
    return {
        bt.payee: bt
        for bt in db.query(BankTransaction)
        .filter(BankTransaction.bank_account_id == feed["id"])
        .all()
    }


def _line(db, line_id):
    db.expire_all()
    return db.get(BankTransaction, line_id)


def _rule(client, account_id, pattern, **fields):
    body = {"name": pattern, "pattern": pattern, "account_id": account_id, **fields}
    return _ok(client.post("/api/bank-rules", json=body))


def _pick(client, line_id, account_id):
    return _ok(
        client.patch(
            f"/api/banking/transactions/{line_id}",
            json={"category_account_id": account_id},
        )
    )


def _apply(client):
    return _ok(client.post("/api/bank-rules/apply"))


# ── problem 1: a deleted or changed rule takes back what it set ──────────


def test_deleting_a_rule_takes_back_the_category_it_set(
    client, db_session, seed_accounts, feed
):
    """The issue's first case: the rule is deleted, and the category it set
    goes with its class."""
    utilities = seed_accounts["6900"].id
    shop = _ok(client.post("/api/classes", json={"name": "Shop"}))
    rule = _rule(client, utilities, "NORTHWIND", class_id=shop["id"])
    line = _import(db_session, feed, ("NORTHWIND GAS", "-61.20"))["NORTHWIND GAS"]
    assert (line.category_account_id, line.category_rule_id) == (utilities, rule["id"])
    [row] = _ok(client.get(f"/api/banking/transactions?bank_account_id={feed['id']}"))
    assert row["category_rule_id"] == rule["id"]

    out = _ok(client.delete(f"/api/bank-rules/{rule['id']}"))
    assert out["lines_changed"] == 1
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (None, None)


def test_deleting_a_rule_keeps_hand_picks_and_lines_in_the_books(
    client, db_session, seed_accounts, feed
):
    utilities = seed_accounts["6900"].id
    supplies = seed_accounts["6400"].id
    rule = _rule(client, utilities, "NORTHWIND")
    got = _import(
        db_session,
        feed,
        ("NORTHWIND GAS", "-61.20"),
        ("NORTHWIND WATER", "-20.00"),
        ("NORTHWIND POWER", "-40.00"),
    )
    # one picked by hand, one added to the books
    _pick(client, got["NORTHWIND WATER"].id, supplies)
    _ok(client.post(f"/api/banking/transactions/{got['NORTHWIND POWER'].id}/add"))

    out = _ok(client.delete(f"/api/bank-rules/{rule['id']}"))
    assert out["lines_changed"] == 1
    gas = _line(db_session, got["NORTHWIND GAS"].id)
    water = _line(db_session, got["NORTHWIND WATER"].id)
    power = _line(db_session, got["NORTHWIND POWER"].id)
    assert gas.category_account_id is None
    assert (water.category_account_id, water.category_rule_id) == (supplies, None)
    # in the books: its category stays, the gone rule is no longer named
    assert power.match_status == "added"
    assert (power.category_account_id, power.category_rule_id) == (utilities, None)


def test_deleting_a_rule_lets_the_next_rule_fill_its_lines(
    client, db_session, seed_accounts, feed
):
    utilities = seed_accounts["6900"].id
    repairs = seed_accounts["6600"].id
    first = _rule(client, utilities, "NORTHWIND", priority=5)
    second = _rule(client, repairs, "NORTHWIND", priority=1)
    line = _import(db_session, feed, ("NORTHWIND GAS", "-61.20"))["NORTHWIND GAS"]
    assert line.category_rule_id == first["id"]
    _ok(client.delete(f"/api/bank-rules/{first['id']}"))
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (repairs, second["id"])


def test_editing_a_rule_takes_back_lines_it_no_longer_matches(
    client, db_session, seed_accounts, feed
):
    """The typo case: the pattern is fixed, and the line the wrong pattern
    caught loses the category while the right one gets it."""
    utilities = seed_accounts["6900"].id
    rule = _rule(client, utilities, "NORTH")
    got = _import(
        db_session, feed, ("NORTHWIND GAS", "-61.20"), ("NORTHSIDE DELI", "-9.50")
    )
    assert got["NORTHSIDE DELI"].category_rule_id == rule["id"]
    _ok(client.put(f"/api/bank-rules/{rule['id']}", json={"pattern": "NORTHWIND"}))
    gas = _line(db_session, got["NORTHWIND GAS"].id)
    deli = _line(db_session, got["NORTHSIDE DELI"].id)
    assert (gas.category_account_id, gas.category_rule_id) == (utilities, rule["id"])
    assert (deli.category_account_id, deli.category_rule_id) == (None, None)


def test_editing_a_rule_fills_lines_it_now_matches_and_moves_its_category(
    client, db_session, seed_accounts, feed
):
    utilities = seed_accounts["6900"].id
    repairs = seed_accounts["6600"].id
    supplies = seed_accounts["6400"].id
    rule = _rule(client, utilities, "NORTHWIND GAS")
    got = _import(
        db_session,
        feed,
        ("NORTHWIND GAS", "-61.20"),
        ("NORTHWIND WATER", "-20.00"),
        ("NORTHWIND POWER", "-40.00"),
    )
    _pick(client, got["NORTHWIND POWER"].id, supplies)
    _ok(
        client.put(
            f"/api/bank-rules/{rule['id']}",
            json={"pattern": "NORTHWIND", "account_id": repairs},
        )
    )
    gas = _line(db_session, got["NORTHWIND GAS"].id)
    water = _line(db_session, got["NORTHWIND WATER"].id)
    power = _line(db_session, got["NORTHWIND POWER"].id)
    assert (gas.category_account_id, gas.category_rule_id) == (repairs, rule["id"])
    assert (water.category_account_id, water.category_rule_id) == (repairs, rule["id"])
    # picked by hand: left as picked
    assert (power.category_account_id, power.category_rule_id) == (supplies, None)


def test_turning_a_rule_off_is_as_if_it_no_longer_matched(
    client, db_session, seed_accounts, feed
):
    utilities = seed_accounts["6900"].id
    rule = _rule(client, utilities, "NORTHWIND")
    line = _import(db_session, feed, ("NORTHWIND GAS", "-61.20"))["NORTHWIND GAS"]
    assert line.category_account_id == utilities
    _ok(client.put(f"/api/bank-rules/{rule['id']}", json={"is_active": False}))
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (None, None)
    # on again: it fills the line again
    _ok(client.put(f"/api/bank-rules/{rule['id']}", json={"is_active": True}))
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (utilities, rule["id"])


# ── problem 2: a rule run never replaces a category picked by hand ───────


def test_apply_rules_now_keeps_a_category_picked_by_hand(
    client, db_session, seed_accounts, feed
):
    """The issue's second case: picked by hand, then a rule for the payee
    is made and run."""
    supplies = seed_accounts["6400"].id
    repairs = seed_accounts["6600"].id
    line = _import(db_session, feed, ("HARBOR HARDWARE", "-35.00"))["HARBOR HARDWARE"]
    picked = _pick(client, line.id, supplies)
    assert picked["category_rule_id"] is None
    _rule(client, repairs, "HARBOR")
    out = _apply(client)
    assert (out["matched"], out["total_unmatched"]) == (0, 1)
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (supplies, None)


def test_an_import_keeps_a_category_picked_by_hand(
    client, db_session, seed_accounts, feed
):
    supplies = seed_accounts["6400"].id
    repairs = seed_accounts["6600"].id
    line = _import(db_session, feed, ("HARBOR HARDWARE", "-35.00"))["HARBOR HARDWARE"]
    _pick(client, line.id, supplies)
    _rule(client, repairs, "HARBOR")
    # the next import runs the rules over the account's To Review
    _import(db_session, feed, ("HARBOR HARDWARE", "-12.00"))
    line = _line(db_session, line.id)
    assert line.category_account_id == supplies
    new = (
        db_session.query(BankTransaction)
        .filter(BankTransaction.amount == Decimal("-12.00"))
        .one()
    )
    assert new.category_account_id == repairs


def test_a_category_set_by_a_rule_follows_the_rule_on_apply(
    client, db_session, seed_accounts, feed
):
    """A rule-set category is refreshed by a later run (a rule above it
    made since), and the count is the lines whose category changed."""
    utilities = seed_accounts["6900"].id
    repairs = seed_accounts["6600"].id
    old = _rule(client, utilities, "NORTHWIND")
    got = _import(
        db_session, feed, ("NORTHWIND GAS", "-61.20"), ("NORTHWIND WATER", "-20.00")
    )
    assert got["NORTHWIND GAS"].category_rule_id == old["id"]
    new = _rule(client, repairs, "NORTHWIND GAS", priority=9)
    # a rule naming the same account as the line has is no change
    _rule(client, utilities, "NORTHWIND WATER", priority=9)
    out = _apply(client)
    assert out["matched"] == 1
    gas = _line(db_session, got["NORTHWIND GAS"].id)
    assert (gas.category_account_id, gas.category_rule_id) == (repairs, new["id"])
    # nothing more to change
    assert _apply(client)["matched"] == 0


def test_a_line_picked_by_hand_then_cleared_is_filled_by_the_rules(
    client, db_session, seed_accounts, feed
):
    supplies = seed_accounts["6400"].id
    repairs = seed_accounts["6600"].id
    line = _import(db_session, feed, ("HARBOR HARDWARE", "-35.00"))["HARBOR HARDWARE"]
    _pick(client, line.id, supplies)
    rule = _rule(client, repairs, "HARBOR")
    cleared = _pick(client, line.id, None)
    assert (cleared["category_account_id"], cleared["category_rule_id"]) == (None, None)
    assert _apply(client)["matched"] == 1
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (repairs, rule["id"])


def test_a_hand_pick_over_a_rules_category_is_a_hand_pick(
    client, db_session, seed_accounts, feed
):
    """Picking over what a rule set: the line no longer names the rule, so
    deleting the rule leaves the pick be."""
    utilities = seed_accounts["6900"].id
    supplies = seed_accounts["6400"].id
    rule = _rule(client, utilities, "NORTHWIND")
    line = _import(db_session, feed, ("NORTHWIND GAS", "-61.20"))["NORTHWIND GAS"]
    picked = _pick(client, line.id, supplies)
    assert picked["category_rule_id"] is None
    _ok(client.delete(f"/api/bank-rules/{rule['id']}"))
    line = _line(db_session, line.id)
    assert line.category_account_id == supplies


def test_add_with_its_own_category_is_a_pick_of_its_own(
    client, db_session, seed_accounts, feed
):
    utilities = seed_accounts["6900"].id
    supplies = seed_accounts["6400"].id
    rule = _rule(client, utilities, "NORTHWIND")
    got = _import(
        db_session, feed, ("NORTHWIND GAS", "-61.20"), ("NORTHWIND WATER", "-20.00")
    )
    gas, water = got["NORTHWIND GAS"], got["NORTHWIND WATER"]
    _ok(
        client.post(
            f"/api/banking/transactions/{gas.id}/add",
            json={"category_account_id": supplies},
        )
    )
    _ok(client.post(f"/api/banking/transactions/{water.id}/add"))
    gas, water = _line(db_session, gas.id), _line(db_session, water.id)
    assert (gas.category_account_id, gas.category_rule_id) == (supplies, None)
    assert (water.category_account_id, water.category_rule_id) == (
        utilities,
        rule["id"],
    )


def test_lines_there_before_are_treated_as_picked_by_hand(
    client, db_session, seed_accounts, feed
):
    """A line categorised before the link existed names no rule: no run
    replaces it."""
    supplies = seed_accounts["6400"].id
    repairs = seed_accounts["6600"].id
    line = _import(db_session, feed, ("HARBOR HARDWARE", "-35.00"))["HARBOR HARDWARE"]
    line.category_account_id = supplies  # as an older build left it
    line.category_rule_id = None
    db_session.commit()
    _rule(client, repairs, "HARBOR")
    assert _apply(client)["matched"] == 0
    assert _line(db_session, line.id).category_account_id == supplies


def test_the_apply_toast_counts_changed_lines_in_plain_words():
    js = (ROOT / "app" / "static" / "js" / "bank_rules.js").read_text(encoding="utf-8")
    assert "unmatched transactions" not in js
    assert "Categories changed on" in js
    assert "No categories changed" in js


# ── the migration ────────────────────────────────────────────────────────


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    """Up from the step below, a line there before kept and naming no
    rule; down again, the column gone and the line as it was; up again."""
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO bank_accounts (id, name, is_active)"
                    " VALUES (1, 'Feed', true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO bank_transactions (id, bank_account_id, date,"
                    " amount, payee, match_status) VALUES"
                    " (1, 1, '2026-11-20', -35, 'HARBOR', 'unmatched')"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert "category_rule_id" in {
            c["name"] for c in insp.get_columns("bank_transactions")
        }
        assert any(
            i["column_names"] == ["category_rule_id"]
            for i in insp.get_indexes("bank_transactions")
        )
        fk = next(
            f
            for f in insp.get_foreign_keys("bank_transactions")
            if f["constrained_columns"] == ["category_rule_id"]
        )
        assert fk["referred_table"] == "bank_rules"
        assert (fk.get("options") or {}).get("ondelete", "").upper() == "SET NULL"
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT payee, category_rule_id FROM bank_transactions")
            ).fetchall() == [("HARBOR", None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        assert "category_rule_id" not in {
            c["name"] for c in sa.inspect(engine).get_columns("bank_transactions")
        }
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT payee FROM bank_transactions")
            ).fetchall() == [("HARBOR",)]
        command.upgrade(cfg, REVISION)  # and up again
        # books that already have the column (stamped back, as create_all
        # books are): a no-op, not an error
        command.stamp(cfg, BELOW)
        command.upgrade(cfg, REVISION)
    finally:
        engine.dispose()


def test_the_migration_is_the_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    assert script.get_revision("f3c8a2d6b190").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "rulelink.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


def test_the_vendor_forms_rule_turned_off_takes_back_its_categories(
    client, db_session, seed_accounts, feed
):
    """The vendor form's bank-feed tick edits an ordinary rule: unticked,
    the rule is off and the categories it set go, as on Bank Rules."""
    utilities = seed_accounts["6900"].id
    vendor = _ok(
        client.post(
            "/api/vendors",
            json={
                "name": "Northwind",
                "default_expense_account_id": utilities,
                "bank_feed_rule": True,
            },
        )
    )
    line = _import(db_session, feed, ("NORTHWIND GAS", "-61.20"))["NORTHWIND GAS"]
    assert line.category_account_id == utilities
    assert line.category_rule_id is not None
    _ok(client.put(f"/api/vendors/{vendor['id']}", json={"bank_feed_rule": False}))
    line = _line(db_session, line.id)
    assert (line.category_account_id, line.category_rule_id) == (None, None)
