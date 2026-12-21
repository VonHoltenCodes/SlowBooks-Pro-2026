"""A bank rule can ask for an amount as well as a pattern (#1351).

A rule matched on text alone filed every line from a merchant one way, and
one merchant often bills two things: a monthly plan to one account and
one-off purchases to another. A rule now has Amount from and Amount to
(amount_min, amount_max: each included, either blank for no limit, the same
figure in both for that amount exactly) and a Direction (amount_direction:
out, in, or none for either). The amount is compared without its sign, to
the cent. A line with no amount matches no rule that asks for one, and a
figure that could make a rule match nothing is refused when it is saved,
with a sentence, never kept as a silently dead rule."""

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models.bank_rules import BankRule
from app.models.banking import BankTransaction
from app.services import bank_rules_engine as bre
from app.services.ofx_import import import_transactions

ROOT = Path(__file__).resolve().parent.parent
RULES_JS = (ROOT / "app/static/js/bank_rules.js").read_text(encoding="utf-8")
ENGINE = (ROOT / "app/services/bank_rules_engine.py").read_text(encoding="utf-8")
REVISION = "b1351d4e7a2c"
BELOW = "c1206a3f5d7b"


def _rule(lo=None, hi=None, direction=None, pattern="CORNER CAFE"):
    return SimpleNamespace(
        id=1,
        name="Corner Cafe",
        pattern=pattern,
        rule_type="contains",
        vendor_id=None,
        priority=0,
        amount_min=None if lo is None else Decimal(lo),
        amount_max=None if hi is None else Decimal(hi),
        amount_direction=direction,
    )


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


# --- matching ----------------------------------------------------------------


@pytest.mark.parametrize(
    "lo, hi, direction, amount, hit",
    [
        (None, None, None, Decimal("-5"), True),  # no amount: any line
        (None, None, None, None, True),
        ("25.00", "25.00", "out", Decimal("-25.00"), True),  # exactly, out
        ("25.00", "25.00", "out", Decimal("-25.01"), False),
        ("25.00", "25.00", "out", Decimal("25.00"), False),  # money in
        ("25.00", "25.00", "in", Decimal("25.00"), True),
        ("25.00", "25.00", "in", Decimal("-25.00"), False),
        ("25.00", "25.00", None, Decimal("25.00"), True),  # either way
        ("25.00", "25.00", None, Decimal("-25.00"), True),
        ("1250.00", "1250.00", None, Decimal("-1250"), True),
        ("20.00", "30.00", None, Decimal("-20.00"), True),  # a range, both ends in
        ("20.00", "30.00", None, Decimal("-30.00"), True),
        ("20.00", "30.00", None, Decimal("-30.01"), False),
        ("20.00", "30.00", None, Decimal("-19.99"), False),
        ("300.01", None, None, Decimal("-300.00"), False),  # was [amount>300]
        ("300.01", None, None, Decimal("-300.01"), True),
        ("300.00", None, None, Decimal("-300.00"), True),  # was [amount>=300]
        (None, "49.99", None, Decimal("-50.00"), False),  # was [amount<50]
        (None, "50.00", None, Decimal("-50.00"), True),  # was [amount<=50]
        (None, None, "out", Decimal("-8.40"), True),  # a direction alone
        (None, None, "out", Decimal("8.40"), False),
        (None, None, "in", Decimal("0"), False),  # zero is neither way
        ("25.00", "25.00", "out", -25.000000001, True),  # a float to the cent
        ("25.00", "25.00", "out", Decimal("-24.995"), True),  # half up (_q)
        ("25.00", "25.00", "out", None, False),  # no amount: fails closed
        (None, None, "in", None, False),
    ],
)
def test_the_amount_condition(lo, hi, direction, amount, hit):
    assert bre._amount_ok(_rule(lo, hi, direction), amount) is hit


def test_pattern_and_amount_both_have_to_match():
    rule = _rule("25.00", "25.00", "out")
    assert bre._hit(rule, "pos corner cafe #12", None, Decimal("-25.00"))
    assert not bre._hit(rule, "pos corner cafe #12", None, Decimal("-8.40"))
    assert not bre._hit(rule, "harbor books", None, Decimal("-25.00"))
    # a caller that passes no amount never reaches a rule with one
    assert not bre._hit(rule, "pos corner cafe #12", None)
    plain = _rule()
    assert bre._hit(plain, "pos corner cafe #12", None, Decimal("-8.40"))
    assert bre._hit(plain, "pos corner cafe #12", None)


def test_the_name_is_only_a_name():
    """The amount lives in the rule's fields; a bracket in its name is text
    (the tag format never shipped in a release)."""
    rule = _rule()
    rule.name = "Plan [amount=25.00 out]"
    assert bre._amount_ok(rule, Decimal("-8.40"))
    assert "amount_condition" not in ENGINE and "_AMOUNT_TAG" not in ENGINE


def test_rule_for_picks_the_amount_rule_only_for_its_amount(db_session):
    plan = BankRule(
        name="Corner Cafe plan",
        pattern="CORNER CAFE",
        rule_type="contains",
        priority=5,
        amount_min=Decimal("25.00"),
        amount_max=Decimal("25.00"),
        amount_direction="out",
    )
    other = BankRule(
        name="Corner Cafe", pattern="CORNER CAFE", rule_type="contains", priority=5
    )
    db_session.add_all([plan, other])
    db_session.commit()
    # at an equal priority the older rule is tried first: the one with an amount
    assert bre.rule_for(db_session, "POS CORNER CAFE", Decimal("-25.00")).id == plan.id
    assert bre.rule_for(db_session, "POS CORNER CAFE", Decimal("-8.40")).id == other.id
    assert bre.rule_for(db_session, "POS CORNER CAFE").id == other.id


def test_apply_files_each_line_by_its_amount(client, db_session, seed_accounts):
    feed = _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
        )
    )
    import_transactions(
        db_session,
        feed["id"],
        [
            {
                "fitid": f"A{i}",
                "date": date(2026, 10, 3 + i),
                "amount": Decimal(a),
                "payee": "SOFTCO",
                "memo": "",
            }
            for i, a in enumerate(["-25.00", "-310.00", "25.00"])
        ],
    )
    db_session.commit()
    accts = [a for a in seed_accounts.values() if a.account_type.value == "expense"]
    plan_acct, other_acct = accts[0].id, accts[1].id
    _ok(
        client.post(
            "/api/bank-rules",
            json={
                "name": "SoftCo plan",
                "pattern": "SOFTCO",
                "account_id": plan_acct,
                "amount_min": "25.00",
                "amount_max": "25.00",
                "amount_direction": "out",
                "priority": 5,
            },
        )
    )
    _ok(
        client.post(
            "/api/bank-rules",
            json={
                "name": "SoftCo",
                "pattern": "SOFTCO",
                "account_id": other_acct,
                "amount_direction": "out",
            },
        )
    )
    _ok(client.post("/api/bank-rules/apply"))
    db_session.expire_all()
    got = {
        str(t.amount): t.category_account_id
        for t in db_session.query(BankTransaction).filter_by(bank_account_id=feed["id"])
    }
    assert got["-25.00"] == plan_acct
    assert got["-310.00"] == other_acct
    assert got["25.00"] is None  # money in: neither rule


# --- the API -------------------------------------------------------------------


def test_a_rule_keeps_its_amount_and_clears_it(client):
    made = _ok(
        client.post(
            "/api/bank-rules",
            json={
                "name": "Plan",
                "pattern": "SOFTCO",
                "amount_min": 20,
                "amount_max": "30.5",
                "amount_direction": "OUT",
            },
        )
    )
    assert Decimal(made["amount_min"]) == Decimal("20.00")
    assert Decimal(made["amount_max"]) == Decimal("30.50")
    assert made["amount_direction"] == "out"
    listed = {r["id"]: r for r in _ok(client.get("/api/bank-rules"))}
    assert listed[made["id"]]["amount_direction"] == "out"
    # one end changed: checked against the other end as the rule has it
    edited = _ok(client.put(f"/api/bank-rules/{made['id']}", json={"amount_min": 25}))
    assert Decimal(edited["amount_min"]) == Decimal("25.00")
    assert Decimal(edited["amount_max"]) == Decimal("30.50")
    cleared = _ok(
        client.put(
            f"/api/bank-rules/{made['id']}",
            json={"amount_min": None, "amount_max": "", "amount_direction": ""},
        )
    )
    assert cleared["amount_min"] is None
    assert cleared["amount_max"] is None
    assert cleared["amount_direction"] is None


def test_a_rule_without_an_amount_is_as_before(client):
    made = _ok(client.post("/api/bank-rules", json={"name": "P", "pattern": "P"}))
    assert made["amount_min"] is None
    assert made["amount_max"] is None
    assert made["amount_direction"] is None


@pytest.mark.parametrize(
    "body, words",
    [
        ({"amount_min": "-25"}, "without a minus sign"),
        ({"amount_max": "25.005"}, "whole cents; 25.005 isn't"),
        ({"amount_direction": "sideways"}, "Direction must be Money in, Money out"),
        ({"amount_min": "abc"}, None),
        ({"amount_max": "99999999999999"}, "or less"),
        (
            {"amount_min": "30", "amount_max": "20"},
            "Amount from (30.00) is more than its Amount to (20.00)",
        ),
    ],
)
def test_an_amount_that_does_not_read_is_a_422_sentence(client, body, words):
    r = client.post("/api/bank-rules", json={"name": "P", "pattern": "P", **body})
    assert r.status_code == 422, r.text
    if words:
        assert words in r.text
    assert _ok(client.get("/api/bank-rules")) == []  # nothing was saved


def test_an_edit_that_crosses_the_stored_end_is_refused(client):
    made = _ok(
        client.post(
            "/api/bank-rules",
            json={"name": "P", "pattern": "P", "amount_min": 20, "amount_max": 30},
        )
    )
    r = client.put(f"/api/bank-rules/{made['id']}", json={"amount_min": "40"})
    assert r.status_code == 422
    assert "Amount from (40.00) is more than its Amount to (30.00)" in r.text
    again = _ok(client.get(f"/api/bank-rules/{made['id']}"))
    assert Decimal(again["amount_min"]) == Decimal("20.00")


def test_the_vendor_forms_rule_is_the_one_without_an_amount(db_session):
    from app.models.contacts import Vendor
    from app.services.vendor_bank_rule import set_vendor_rule, vendor_rules

    from app.models.accounts import Account, AccountType

    acct = Account(name="Software", account_type=AccountType.EXPENSE)
    db_session.add(acct)
    db_session.flush()
    vendor = Vendor(name="SoftCo", default_expense_account_id=acct.id)
    db_session.add(vendor)
    db_session.flush()
    plan = BankRule(
        name="SoftCo plan",
        pattern="SOFTCO",
        rule_type="contains",
        vendor_id=vendor.id,
        amount_min=Decimal("25.00"),
        amount_max=Decimal("25.00"),
    )
    db_session.add(plan)
    db_session.flush()
    assert vendor_rules(db_session, [vendor.id]) == {}
    made = set_vendor_rule(db_session, vendor, True)
    assert made.id != plan.id and made.amount_min is None
    assert plan.account_id is None  # the plan's rule is left as it is
    assert vendor_rules(db_session, [vendor.id])[vendor.id].id == made.id


# --- the form ------------------------------------------------------------------


def test_the_form_has_labeled_amount_fields():
    assert '<label for="bank-rule-amount-min">Amount from ${hint(' in RULES_JS
    assert 'id="bank-rule-amount-min" name="amount_min" class="money"' in RULES_JS
    assert '<label for="bank-rule-amount-max">Amount to</label>' in RULES_JS
    assert 'id="bank-rule-amount-max" name="amount_max" class="money"' in RULES_JS
    assert '<label for="bank-rule-direction">Direction</label>' in RULES_JS
    assert 'id="bank-rule-direction" name="amount_direction"' in RULES_JS
    assert ">Money in or out</option>" in RULES_JS
    assert "data.amount_min = BankRulesPage.amountField(data.amount_min)" in RULES_JS
    assert "data.amount_direction = data.amount_direction || null" in RULES_JS
    # the list says what a rule's amount asks for
    assert "BankRulesPage.amountText(r)" in RULES_JS


# --- the migration ---------------------------------------------------------------


def test_the_migration_adds_the_columns_and_walks_back(tmp_path):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    db = tmp_path / "rules.db"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_revision(REVISION).down_revision == BELOW
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    command.upgrade(cfg, BELOW)  # the step below it
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO bank_rules (id, name, pattern, rule_type, priority,"
            " is_active) VALUES (1, 'Old', 'OLD', 'contains', 0, 1)"
        )
    command.upgrade(cfg, REVISION)  # its own step (#770)
    cols = ("amount_min", "amount_max", "amount_direction")
    with sqlite3.connect(db) as conn:
        have = {r[1] for r in conn.execute("PRAGMA table_info(bank_rules)")}
        assert set(cols) <= have
        row = conn.execute(
            "SELECT name, amount_min, amount_max, amount_direction FROM bank_rules"
        ).fetchone()
        assert row == ("Old", None, None, None)  # an existing rule is unchanged
    command.stamp(cfg, BELOW)
    command.upgrade(cfg, REVISION)  # a second run changes nothing
    command.downgrade(cfg, BELOW)
    with sqlite3.connect(db) as conn:
        have = {r[1] for r in conn.execute("PRAGMA table_info(bank_rules)")}
        assert not set(cols) & have
        assert conn.execute("SELECT count(*) FROM bank_rules").fetchone() == (1,)
    command.stamp(cfg, REVISION)
    command.downgrade(cfg, BELOW)  # and walking back twice is harmless
