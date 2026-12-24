"""A bank file's check number rules out a check with another number (#1797).

An OFX, QFX or Web Connect file's <CHECKNUM> is kept on the imported line,
so the rule that a statement line's check number rules out a check with a
different number holds for a bank file as it does for a CSV's Check #
column. And two lines alike in day, amount and words but for the check
number are two lines (#1794)."""

from app.models.banking import BankTransaction
from tests.test_bank_feed_review import (  # noqa: F401  (the fixtures)
    _bank_line,
    _expense,
    feed,
    vendor,
)
from tests.test_bank_import_check_number import _file, _line, _upload


def test_a_files_check_number_rules_out_a_check_with_another(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    """The only check for the amount is 1051. The file's line says 1052, so
    it is not cleared in 1052's place; the line that says 1051 clears it."""
    e = _expense(client, seed_accounts, vendor, "450.00", 3, reference="1051")
    bank = seed_accounts["1000"].id
    other = _file(_line("G1", "-450.00", "CHECK", "1052", day="20260903"))
    result = _upload(client, feed["id"], other)
    assert (result["imported"], result["matched"]) == (1, 0)
    line = db_session.query(BankTransaction).one()
    assert line.check_number == "1052" and line.match_status == "unmatched"
    assert not _bank_line(db_session, e["id"], bank).cleared

    mine = _file(_line("G2", "-450.00", "CHECK", "1051", day="20260903"))
    result = _upload(client, feed["id"], mine)
    # same day, amount and words as G1, and still its own line (#1794)
    assert (result["imported"], result["matched"]) == (1, 1)
    db_session.expire_all()
    matched = db_session.query(BankTransaction).filter_by(check_number="1051").one()
    assert matched.transaction_id == e["id"]
    assert _bank_line(db_session, e["id"], bank).cleared
