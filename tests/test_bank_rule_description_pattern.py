"""A bank rule may have a second pattern, for the description, joined to
its payee pattern by AND or OR ("none", the default, is the payee alone, as
every rule was until now). A city that debits several utility meters on one
day prints one payee for all of them and names the meter only in the
description; payee AND description tells them apart, and the line comes in
with that rule's category and class. The migration adds the columns and
walks back."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.banking import BankTransaction
from app.models.transactions import Transaction, TransactionLine
from app.services.ofx_import import import_transactions

ROOT = Path(__file__).resolve().parent.parent
REVISION = "d3a5f19c0e42"
BELOW = "c2a7e4b9d1f3"

PAYEE = "CITY OF RIVERTON UTILITY"


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


@pytest.fixture
def feed(client, seed_accounts):
    return _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
        )
    )


@pytest.fixture
def places(client):
    north = _ok(client.post("/api/classes", json={"name": "North Duplex"}))
    south = _ok(client.post("/api/classes", json={"name": "South Duplex"}))
    return {"north": north, "south": south}


def _import(db, feed, *rows):
    """rows: (day, amount, payee, description)."""
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"LI{i}",
                "date": date(2026, 11, d),
                "amount": Decimal(a),
                "payee": p,
                "memo": m,
            }
            for i, (d, a, p, m) in enumerate(rows)
        ],
    )
    db.expire_all()
    return {bt.description: bt for bt in db.query(BankTransaction).all()}


def _rule(client, account_id, **fields):
    body = {"name": fields.get("pattern", "R"), "account_id": account_id, **fields}
    return _ok(client.post("/api/bank-rules", json=body))


def _posted_class(db, bt_id):
    db.expire_all()
    bt = db.get(BankTransaction, bt_id)
    feed_line = db.get(TransactionLine, bt.transaction_line_id)
    txn = db.get(Transaction, feed_line.transaction_id)
    other = next(ln for ln in txn.lines if ln.id != feed_line.id)
    return other.account_id, other.class_id


def test_a_rule_is_payee_only_unless_it_says_otherwise(client, seed_accounts):
    acct = seed_accounts["6000"].id
    rule = _rule(client, acct, pattern="RIVERTON")
    assert rule["description_join"] == "none"
    assert rule["description_pattern"] is None
    [listed] = _ok(client.get("/api/bank-rules"))
    assert listed["description_join"] == "none"
    changed = _ok(
        client.put(
            f"/api/bank-rules/{rule['id']}",
            json={
                "description_join": "and",
                "description_pattern": " 11-0001 ",
                "description_rule_type": "contains",
            },
        )
    )
    assert changed["description_join"] == "and"
    assert changed["description_pattern"] == "11-0001"  # trimmed
    # a PUT that leaves them out keeps them
    kept = _ok(client.put(f"/api/bank-rules/{rule['id']}", json={"priority": 3}))
    assert kept["description_join"] == "and"
    assert kept["description_pattern"] == "11-0001"


def test_what_cannot_match_is_refused(client, seed_accounts):
    acct = seed_accounts["6000"].id
    post = lambda **f: client.post(  # noqa: E731
        "/api/bank-rules", json={"name": "R", "account_id": acct, **f}
    )
    # an unknown join
    assert post(pattern="X", description_join="maybe").status_code == 422
    # payee only needs a payee pattern
    assert post(pattern="  ").status_code == 422
    # joined, the description pattern needs text...
    r = post(pattern="X", description_join="and", description_pattern="*")
    assert r.status_code == 422 and "description pattern" in r.text
    assert post(pattern="X", description_join="or").status_code == 422
    # ...and a payee pattern given needs text
    r = post(pattern="**", description_join="and", description_pattern="11-0001")
    assert r.status_code == 422 and "payee pattern" in r.text
    # a blank payee pattern is fine once the description is joined
    _ok(post(pattern="", description_join="and", description_pattern="11-0001"))
    # an edit is checked against what the rule already has
    rule = _ok(post(pattern="X"))
    r = client.put(f"/api/bank-rules/{rule['id']}", json={"description_join": "and"})
    assert r.status_code == 422
    r = client.put(f"/api/bank-rules/{rule['id']}", json={"pattern": ""})
    assert r.status_code == 422


def test_a_payee_rule_does_not_read_the_description(
    client, db_session, seed_accounts, feed
):
    """What every rule did before: the meter number in the description
    is not seen by a payee-only rule."""
    _rule(client, seed_accounts["6000"].id, pattern="11-0001")
    lines = _import(db_session, feed, (20, "-88.35", PAYEE, f"{PAYEE} DD 11-0001-00"))
    assert lines[f"{PAYEE} DD 11-0001-00"].category_account_id is None


def _meter_rule(client, acct, meter, class_id, payee=PAYEE):
    return _rule(
        client,
        acct,
        pattern=payee,
        description_join="and",
        description_pattern=meter,
        class_id=class_id,
    )


def test_payee_and_description_tell_one_payees_charges_apart(
    client, db_session, seed_accounts, feed, places
):
    acct = seed_accounts["6000"].id
    _meter_rule(client, acct, "11-0001", places["north"]["id"])
    _meter_rule(client, acct, "11-0002", places["south"]["id"])
    north_text = f"{PAYEE} DD 261120 11-0001-00 J SMITH"
    south_text = f"{PAYEE} DD 261120 11-0002-00 J SMITH"
    other_text = f"{PAYEE} DD 261120 11-0003-00 J SMITH"
    gas_text = "NORTHERN GAS 11-0001 AUTOPAY"
    lines = _import(
        db_session,
        feed,
        (20, "-88.35", PAYEE, north_text),
        (20, "-40.17", PAYEE, south_text),
        (20, "-12.00", PAYEE, other_text),
        (20, "-30.00", "NORTHERN GAS", gas_text),
    )
    north, south, other = lines[north_text], lines[south_text], lines[other_text]
    assert north.category_account_id == acct
    assert south.category_account_id == acct
    assert other.category_account_id is None  # no rule names that meter
    # the same number under another payee: AND needs both
    assert lines[gas_text].category_account_id is None

    # the review row shows each line's class from its own rule
    rows = _ok(
        client.get(
            f"/api/banking/transactions?bank_account_id={feed['id']}&status=unmatched"
        )
    )
    rows = rows["items"] if isinstance(rows, dict) else rows
    by_id = {r["id"]: r for r in rows}
    assert by_id[north.id]["rule_class_id"] == places["north"]["id"]
    assert by_id[south.id]["rule_class_id"] == places["south"]["id"]

    # and Add posts with it
    _ok(client.post(f"/api/banking/transactions/{north.id}/add", json={}))
    _ok(client.post(f"/api/banking/transactions/{south.id}/add", json={}))
    assert _posted_class(db_session, north.id) == (acct, places["north"]["id"])
    assert _posted_class(db_session, south.id) == (acct, places["south"]["id"])


def test_a_blank_payee_leaves_it_to_the_description(
    client, db_session, seed_accounts, feed
):
    acct = seed_accounts["6000"].id
    _rule(
        client,
        acct,
        pattern="",
        description_join="and",
        description_pattern="11-0001",
    )
    lines = _import(
        db_session,
        feed,
        (3, "-10.00", PAYEE, f"{PAYEE} 11-0001-00"),
        (4, "-11.00", "NORTHERN GAS", "NORTHERN GAS 11-0001"),
        (5, "-12.00", PAYEE, f"{PAYEE} 11-0002-00"),
    )
    assert lines[f"{PAYEE} 11-0001-00"].category_account_id == acct
    assert lines["NORTHERN GAS 11-0001"].category_account_id == acct
    assert lines[f"{PAYEE} 11-0002-00"].category_account_id is None


def test_or_matches_in_one_or_the_other(client, db_session, seed_accounts, feed):
    acct = seed_accounts["6000"].id
    _rule(
        client,
        acct,
        pattern="HARBOR",
        description_join="or",
        description_pattern="harbor",
        description_rule_type="contains",
    )
    lines = _import(
        db_session,
        feed,
        (3, "-10.00", "HARBOR LIGHT", "POS PURCHASE"),
        (4, "-11.00", "SQ MERCHANT", "SQ *HARBOR LIGHT BAKERY"),
        (5, "-12.00", "SQ MERCHANT", "SQ *ANOTHER SHOP"),
    )
    assert lines["POS PURCHASE"].category_account_id == acct
    assert lines["SQ *HARBOR LIGHT BAKERY"].category_account_id == acct
    assert lines["SQ *ANOTHER SHOP"].category_account_id is None


def test_the_description_match_type_is_its_own(client, db_session, seed_accounts, feed):
    acct = seed_accounts["6000"].id
    _rule(
        client,
        acct,
        pattern=PAYEE,
        description_join="and",
        description_pattern="CITY OF RIVERTON UTILITY DD",
        description_rule_type="starts_with",
    )
    lines = _import(
        db_session,
        feed,
        (3, "-10.00", PAYEE, f"{PAYEE} DD 11-0001"),
        (4, "-11.00", PAYEE, f"REVERSAL {PAYEE} DD 11-0001"),
    )
    assert lines[f"{PAYEE} DD 11-0001"].category_account_id == acct
    assert lines[f"REVERSAL {PAYEE} DD 11-0001"].category_account_id is None


def test_a_none_rule_ignores_a_kept_description_pattern(
    client, db_session, seed_accounts, feed
):
    """Switched back to payee only, the rule keeps no description pattern
    (the form's box for it is hidden under "any"), and the payee alone
    matches."""
    acct = seed_accounts["6000"].id
    rule = _meter_rule(client, acct, "11-0001", None)
    out = _ok(
        client.put(f"/api/bank-rules/{rule['id']}", json={"description_join": "none"})
    )
    assert out["description_pattern"] is None
    lines = _import(db_session, feed, (3, "-10.00", PAYEE, f"{PAYEE} 11-0002-00"))
    assert lines[f"{PAYEE} 11-0002-00"].category_account_id == acct


def test_an_amount_still_applies_with_the_description(
    client, db_session, seed_accounts, feed
):
    """A rule that asks for an amount (#1351) needs it whatever its
    patterns match: payee AND description AND the amount."""
    acct = seed_accounts["6000"].id
    _rule(
        client,
        acct,
        pattern=PAYEE,
        description_join="and",
        description_pattern="11-0001",
        amount_min="50.00",
        amount_max="100.00",
        amount_direction="out",
    )
    lines = _import(
        db_session,
        feed,
        (3, "-88.35", PAYEE, f"{PAYEE} 11-0001 A"),
        (4, "-12.00", PAYEE, f"{PAYEE} 11-0001 B"),
        (5, "88.35", PAYEE, f"{PAYEE} 11-0001 C"),
        (6, "-88.35", PAYEE, f"{PAYEE} 11-0002 D"),
    )
    assert lines[f"{PAYEE} 11-0001 A"].category_account_id == acct
    assert lines[f"{PAYEE} 11-0001 B"].category_account_id is None  # too small
    assert lines[f"{PAYEE} 11-0001 C"].category_account_id is None  # money in
    assert lines[f"{PAYEE} 11-0002 D"].category_account_id is None  # meter


def test_apply_rules_reads_the_description_too(client, db_session, seed_accounts, feed):
    """A rule made after the lines came in is applied by Apply Rules."""
    lines = _import(db_session, feed, (20, "-88.35", PAYEE, f"{PAYEE} DD 11-0001-00"))
    acct = seed_accounts["6000"].id
    _meter_rule(client, acct, "11-0001", None)
    _ok(client.post("/api/bank-rules/apply"))
    db_session.expire_all()
    bt = db_session.get(BankTransaction, lines[f"{PAYEE} DD 11-0001-00"].id)
    assert bt.category_account_id == acct


def test_the_rule_form_has_look_for_and_change_to():
    src = (ROOT / "app/static/js/bank_rules.js").read_text(encoding="utf-8")
    assert "<legend>Look for</legend>" in src
    assert "<legend>Change to</legend>" in src
    assert 'name="description_join"' in src
    assert 'name="description_pattern"' in src
    assert 'name="description_rule_type"' in src
    for value in ("none", "and", "or"):
        assert f'<option value="{value}"' in src
    # the list shows the description pattern under the payee's, and the
    # amount under them, in one Look For column
    assert "patternCell(r)" in src
    # (the headings are the shared list's columns since discussion #1647)
    columns = src[src.index("columns: [") : src.index("],", src.index("columns: ["))]
    assert "'Look For'" in columns
    assert "Match Type" not in columns
    assert "Amount" not in columns
    # the amount boxes sit in Look for
    look_for = src[
        src.index("<legend>Look for</legend>") : src.index("<legend>Change to</legend>")
    ]
    assert 'name="amount_min"' in look_for
    # Rule… names the rule by the line's whole description
    banking = (ROOT / "app/static/js/banking.js").read_text(encoding="utf-8")
    assert "name: (line.description || '').trim() || payee" in banking


def _cfg(db):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + Path(db).as_posix()
    return cfg


def test_the_migration_adds_the_columns_and_walks_back(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.script import ScriptDirectory

    db = tmp_path / "rules.db"
    cfg = _cfg(db)
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [
        "a7c3e9f1b5d2"
    ]  # foreign-key indexes on the large tables
    assert script.get_revision("e7b3c1d9a5f2").down_revision == REVISION
    assert script.get_revision(REVISION).down_revision == BELOW
    command.upgrade(cfg, BELOW)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO bank_rules (id, name, pattern, rule_type, priority, is_active)"
            " VALUES (1, 'Old', 'ACME', 'contains', 0, 1)"
        )
    command.upgrade(cfg, REVISION)  # its own step (#770)
    with sqlite3.connect(db) as conn:
        # a rule there before stays payee only
        assert conn.execute(
            "SELECT description_join, description_pattern FROM bank_rules"
        ).fetchone() == ("none", None)
    command.downgrade(cfg, BELOW)
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bank_rules)")}
        assert not cols & {"description_join", "description_pattern"}
        assert "description_rule_type" not in cols
        assert conn.execute("SELECT pattern FROM bank_rules").fetchone() == ("ACME",)
    # up again; over books that already have the column (stamped back, as
    # create_all books are) it is a no-op, not an error
    command.upgrade(cfg, REVISION)
    command.stamp(cfg, BELOW)
    command.upgrade(cfg, REVISION)
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bank_rules)")}
        assert {
            "description_join",
            "description_pattern",
            "description_rule_type",
        } <= cols


def test_the_description_fields_are_checked(client, seed_accounts):
    """A description pattern longer than its column holds, and a match type
    the form does not offer, are refused (422), not stored or failed on."""
    acct = seed_accounts["6000"].id
    base = {
        "name": "R",
        "account_id": acct,
        "pattern": "X",
        "description_join": "and",
    }
    long = client.post(
        "/api/bank-rules", json={**base, "description_pattern": "M" * 201}
    )
    assert long.status_code == 422
    odd = client.post(
        "/api/bank-rules",
        json={**base, "description_pattern": "M", "description_rule_type": "regex"},
    )
    assert odd.status_code == 422
    rule = _ok(
        client.post(
            "/api/bank-rules",
            json={**base, "description_pattern": "M", "description_rule_type": "exact"},
        )
    )
    r = client.put(
        f"/api/bank-rules/{rule['id']}", json={"description_rule_type": "fuzzy"}
    )
    assert r.status_code == 422


def test_a_rule_reading_the_description_is_not_the_vendors_rule(client, seed_accounts):
    """The vendor form's bank-feed rule files every line of the payee; a rule
    for the vendor joined to a description pattern files only some, so the
    vendor form neither shows it as the vendor's rule nor takes it over."""
    acct = seed_accounts["6000"].id
    vendor = _ok(
        client.post(
            "/api/vendors",
            json={"name": "City Of Riverton", "default_expense_account_id": acct},
        )
    )
    meter = _rule(
        client,
        seed_accounts["6400"].id,
        pattern="RIVERTON",
        vendor_id=vendor["id"],
        description_join="and",
        description_pattern="11-0001",
    )
    got = _ok(client.get(f"/api/vendors/{vendor['id']}"))
    assert not got.get("bank_feed_rule")
    _ok(client.put(f"/api/vendors/{vendor['id']}", json={"bank_feed_rule": True}))
    rules = {r["id"]: r for r in _ok(client.get("/api/bank-rules"))}
    # the meter's rule kept its own account; the vendor's rule is a new one
    assert rules[meter["id"]]["account_id"] == seed_accounts["6400"].id
    made = [r for r in rules.values() if r["id"] != meter["id"]]
    assert len(made) == 1
    assert (made[0]["account_id"], made[0]["description_join"]) == (acct, "none")


def test_any_keeps_no_description_pattern(client, db_session, seed_accounts):
    """Description "any" reads the payee alone, and its pattern box is
    hidden: a pattern sent with it is not kept, on a new rule or an edit,
    so choosing AND or OR later starts from an empty box rather than
    bringing back a `*` refused earlier."""
    from app.models.bank_rules import BankRule

    acct = seed_accounts["6000"].id
    made = _rule(
        client,
        acct,
        pattern="RIVERTON",
        description_join="none",
        description_pattern="*",
    )
    assert made["description_pattern"] is None
    db_session.expire_all()
    assert db_session.get(BankRule, made["id"]).description_pattern is None
    # an edit to "any" with the box's old text drops it too
    joined = _rule(
        client,
        acct,
        pattern="RIVERTON",
        description_join="and",
        description_pattern="11-0001",
    )
    out = _ok(
        client.put(
            f"/api/bank-rules/{joined['id']}",
            json={
                "pattern": "RIVERTON",
                "description_join": "none",
                "description_pattern": "11-0001",
            },
        )
    )
    assert out["description_pattern"] is None
    db_session.expire_all()
    assert db_session.get(BankRule, joined["id"]).description_pattern is None
    # choosing AND again needs a pattern of its own
    r = client.put(f"/api/bank-rules/{joined['id']}", json={"description_join": "and"})
    assert r.status_code == 422 and "description pattern" in r.text


def test_a_hidden_pattern_kept_from_before_is_not_read_and_goes_on_save(
    client, db_session, seed_accounts
):
    """A rule stored with "any" and a description pattern (before this was
    dropped) shows none to the form and the list, and its next save drops
    it, whatever that save changes. No migration rewrites such rows."""
    from app.models.bank_rules import BankRule

    acct = seed_accounts["6000"].id
    rule = _rule(client, acct, pattern="RIVERTON")
    stored = db_session.get(BankRule, rule["id"])
    stored.description_pattern = "*"
    db_session.commit()
    assert (
        _ok(client.get(f"/api/bank-rules/{rule['id']}"))["description_pattern"] is None
    )
    [listed] = _ok(client.get("/api/bank-rules"))
    assert listed["description_pattern"] is None
    _ok(client.put(f"/api/bank-rules/{rule['id']}", json={"priority": 2}))
    db_session.expire_all()
    assert db_session.get(BankRule, rule["id"]).description_pattern is None
