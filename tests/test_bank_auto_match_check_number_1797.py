"""A statement line's check number rules out a check with another number
(#1797).

Auto-match narrowed to the ledger line carrying the statement's check
number when one did, and otherwise fell back to the amount and the date
alone. So a statement line for check 1052 cleared check 1051, when 1051
was the only entry of that amount nearby. A ledger line that carries a
different check number is now left out; one with no number, or with a
reference that is not a number, still matches on the amount and the date.
"""

from datetime import date
from decimal import Decimal

from app.models.banking import BankTransaction
from tests.test_bank_feed_review import (  # noqa: F401  (the fixtures)
    _bank_line,
    _expense,
    feed,
    vendor,
)


def _statement_line(db_session, feed, check_number, amount="-450.00"):  # noqa: F811
    bt = BankTransaction(
        bank_account_id=feed["id"],
        date=date(2026, 9, 3),
        amount=Decimal(amount),
        payee=f"CHECK {check_number}" if check_number else "CHECK",
        description="",
        check_number=check_number,
        import_id=f"T-{check_number or 'none'}",
        import_source="ofx",
        match_status="unmatched",
    )
    db_session.add(bt)
    db_session.commit()
    return bt.id


def _find_matches(client, feed):  # noqa: F811
    r = client.post(f"/api/banking/accounts/{feed['id']}/feed/auto-match")
    assert r.status_code == 200, r.text
    return r.json()


def _row(db_session, row_id):
    db_session.expire_all()
    return db_session.query(BankTransaction).filter_by(id=row_id).one()


def test_a_check_with_another_number_is_not_cleared_in_its_place(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    e = _expense(client, seed_accounts, vendor, "450.00", 3, reference="1051")
    row = _statement_line(db_session, feed, "1052")
    assert _find_matches(client, feed)["matched"] == 0
    bt = _row(db_session, row)
    assert bt.match_status == "unmatched" and bt.transaction_line_id is None
    assert not _bank_line(db_session, e["id"], seed_accounts["1000"].id).cleared
    # it is still there to be matched by hand, if that is the check after all
    cands = client.get(f"/api/banking/transactions/{row}/candidates").json()
    assert [c["reference"] for c in cands] == ["1051"]


def test_the_check_with_the_number_is_the_one_cleared(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    other = _expense(client, seed_accounts, vendor, "450.00", 3, reference="1051")
    mine = _expense(client, seed_accounts, vendor, "450.00", 3, reference="1052")
    row = _statement_line(db_session, feed, "1052")
    assert _find_matches(client, feed)["matched"] == 1
    assert _row(db_session, row).transaction_id == mine["id"]
    bank = seed_accounts["1000"].id
    assert _bank_line(db_session, mine["id"], bank).cleared
    assert not _bank_line(db_session, other["id"], bank).cleared


def test_the_same_number_written_with_zeros_is_the_same_check(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    _expense(client, seed_accounts, vendor, "450.00", 3, reference="1051")
    mine = _expense(client, seed_accounts, vendor, "450.00", 3, reference="1052")
    row = _statement_line(db_session, feed, "0001052")
    assert _find_matches(client, feed)["matched"] == 1
    assert _row(db_session, row).transaction_id == mine["id"]


def test_an_entry_with_no_number_still_matches_on_amount_and_date(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    """The check was recorded without its number, or as a card or ACH
    payment with a confirmation code: nothing contradicts the statement."""
    blank = _expense(client, seed_accounts, vendor, "450.00", 3)
    row = _statement_line(db_session, feed, "1052")
    assert _find_matches(client, feed)["matched"] == 1
    assert _row(db_session, row).transaction_id == blank["id"]

    coded = _expense(client, seed_accounts, vendor, "210.00", 3, reference="ACH-77")
    row2 = _statement_line(db_session, feed, "1060", amount="-210.00")
    assert _find_matches(client, feed)["matched"] == 1
    assert _row(db_session, row2).transaction_id == coded["id"]


def test_a_statement_line_with_no_number_matches_as_before(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    e = _expense(client, seed_accounts, vendor, "450.00", 3, reference="1051")
    row = _statement_line(db_session, feed, None)
    assert _find_matches(client, feed)["matched"] == 1
    assert _row(db_session, row).transaction_id == e["id"]


def test_the_numbered_check_is_passed_over_for_the_unnumbered_entry(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    """Two entries of the amount on the day, one of them another check:
    that one is ruled out, which leaves one candidate, not a tie."""
    _expense(client, seed_accounts, vendor, "450.00", 3, reference="1051")
    blank = _expense(client, seed_accounts, vendor, "450.00", 3)
    row = _statement_line(db_session, feed, "1052")
    assert _find_matches(client, feed)["matched"] == 1
    assert _row(db_session, row).transaction_id == blank["id"]
