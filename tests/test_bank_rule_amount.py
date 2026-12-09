"""A bank rule can ask for an amount as well as a pattern.

A rule matched on text alone filed every line from a merchant one way, and
one merchant often bills two things: a monthly plan to one account and
one-off purchases to another. A tag in the rule's name ([amount=25.00],
[amount=25.00..30.00], [amount>300], with an optional in or out) makes the
rule match only lines of that amount, compared as an absolute value to the
cent. A tag that does not read, and a line with no amount, match nothing."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.models.bank_rules import BankRule
from app.services import bank_rules_engine as bre


def _rule(name, pattern="CORNER CAFE", **kw):
    return SimpleNamespace(
        id=kw.get("id", 1),
        name=name,
        pattern=pattern,
        rule_type="contains",
        vendor_id=None,
        priority=kw.get("priority", 0),
    )


def _ok(name, amount):
    return bre._amount_ok(_rule(name), amount)


@pytest.mark.parametrize(
    "name, amount, hit",
    [
        ("Corner Cafe", Decimal("-5"), True),  # no tag: any amount
        ("Corner Cafe", None, True),
        ("Plan [amount=25.00 out]", Decimal("-25.00"), True),
        ("Plan [amount=25.00 out]", Decimal("-25.01"), False),
        ("Plan [amount=25.00 out]", Decimal("25.00"), False),  # money in
        ("Plan [amount=25.00 in]", Decimal("25.00"), True),
        ("Plan [amount=25.00 in]", Decimal("-25.00"), False),
        ("Plan [amount=25.00]", Decimal("25.00"), True),
        ("Plan [amount=25.00]", Decimal("-25.00"), True),
        ("[amount=25]", Decimal("-25.00"), True),
        ("[amount=$1,250.00]", Decimal("-1250"), True),
        ("[amount=20.00..30.00]", Decimal("-20.00"), True),
        ("[amount=20.00..30.00]", Decimal("-30.00"), True),
        ("[amount=20.00..30.00]", Decimal("-30.01"), False),
        ("[amount>300]", Decimal("-300.00"), False),
        ("[amount>300]", Decimal("-300.01"), True),
        ("[amount>=300]", Decimal("-300.00"), True),
        ("[amount<50]", Decimal("-50.00"), False),
        ("[amount<=50]", Decimal("-50.00"), True),
        ("[AMOUNT = 25.00 OUT]", Decimal("-25.00"), True),
        ("Plan [amount=25.00 out] to software", Decimal("-25.00"), True),
        ("[amount=25.00 out]", -25.000000001, True),  # a float rounds to the cent
        ("[amount=25.00 out]", None, False),  # no amount: fails closed
        ("[amount=30..20]", Decimal("-25"), False),  # a backwards range
        ("[amount=abc]", Decimal("-25"), False),
        ("[amount 25]", Decimal("-25"), False),
        ("[amount=25 sideways]", Decimal("-25"), False),
        ("[amount=]", Decimal("0"), False),
    ],
)
def test_the_amount_tag(name, amount, hit):
    assert _ok(name, amount) is hit


def test_a_bracket_without_the_word_is_not_a_tag():
    assert bre.amount_condition("Corner Cafe [25.00]") is None
    assert bre.amount_condition("[amount=abc]") == "bad"


def test_pattern_and_amount_both_have_to_match():
    rule = _rule("Plan [amount=25.00 out]")
    assert bre._hit(rule, "pos corner cafe #12", None, Decimal("-25.00"))
    assert not bre._hit(rule, "pos corner cafe #12", None, Decimal("-8.40"))
    assert not bre._hit(rule, "harbor books", None, Decimal("-25.00"))
    # a caller that passes no amount never reaches a tagged rule
    assert not bre._hit(rule, "pos corner cafe #12", None)
    plain = _rule("Corner Cafe")
    assert bre._hit(plain, "pos corner cafe #12", None, Decimal("-8.40"))
    assert bre._hit(plain, "pos corner cafe #12", None)


def test_rule_for_picks_the_tagged_rule_only_for_its_amount(db_session):
    plan = BankRule(
        name="Corner Cafe plan [amount=25.00 out]",
        pattern="CORNER CAFE",
        rule_type="contains",
        priority=5,
    )
    other = BankRule(
        name="Corner Cafe", pattern="CORNER CAFE", rule_type="contains", priority=5
    )
    db_session.add_all([plan, other])
    db_session.commit()
    # at an equal priority the older rule is tried first: the tagged one
    assert bre.rule_for(db_session, "POS CORNER CAFE", Decimal("-25.00")).id == plan.id
    assert bre.rule_for(db_session, "POS CORNER CAFE", Decimal("-8.40")).id == other.id
    assert bre.rule_for(db_session, "POS CORNER CAFE").id == other.id
