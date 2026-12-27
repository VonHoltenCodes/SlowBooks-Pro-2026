"""Two statement lines the bank itself tells apart are two lines (#1794,
#1795).

A line already on the account is recognised by its id, and failing that by
its date, amount and description, which is how a month imported as a CSV
and again as an OFX file lands once (#705). That second look also answered
for a line the bank had given another id of the same kind: a second $100
at the same shop on the same day, in a later file than the first, was
skipped as a duplicate (#1794). And a line with nothing in the books was
set aside as "already in the books" because another line of its date and
amount was matched, though the two had different ids, payees and check
numbers (#1795).

Lines from the same kind of source with different ids, or with different
check numbers, are now different lines in both places. A CSV against an
OFX file, and a line with no id, are compared as before.
"""

from datetime import date
from decimal import Decimal

from app.models.banking import BankTransaction
from app.services.bank_dedupe import (
    cannot_be_the_same_line,
    drop_already_imported,
    set_aside_already_in_books,
)
from app.services.ofx_import import import_transactions
from tests.test_bank_import_cross_format import (  # noqa: F401  (the fixture)
    _to_review,
    feed,
)

DAY = date(2026, 12, 1)


def _line(fitid, payee="FARM SUPPLY", amount="-100.00", **more):
    return {
        "fitid": fitid,
        "date": DAY,
        "amount": Decimal(amount),
        "payee": payee,
        "memo": "",
        **more,
    }


def _ids(db_session, feed):  # noqa: F811
    rows = db_session.query(BankTransaction).filter_by(bank_account_id=feed["id"])
    return sorted(r.import_id for r in rows)


# ── #1794: a later file's twin with its own id ───────────────────────────


def test_a_second_file_with_another_id_of_the_banks_is_another_line(
    client, db_session, feed  # noqa: F811
):
    one = import_transactions(db_session, feed["id"], [_line("BANK-001")])
    assert one["imported"] == 1 and one["skipped"] == 0
    # the same day, shop and amount, in a file of its own: it was skipped
    two = import_transactions(db_session, feed["id"], [_line("BANK-002")])
    assert two["imported"] == 1 and two["skipped"] == 0
    assert _ids(db_session, feed) == ["BANK-001", "BANK-002"]


def test_a_repeat_of_an_id_is_still_skipped(client, db_session, feed):  # noqa: F811
    import_transactions(db_session, feed["id"], [_line("BANK-001")])
    again = import_transactions(db_session, feed["id"], [_line("BANK-001")])
    assert again["imported"] == 0 and again["skipped"] == 1
    both = import_transactions(
        db_session, feed["id"], [_line("BANK-001"), _line("BANK-002")]
    )
    assert both["imported"] == 1 and both["skipped"] == 1
    whole = import_transactions(
        db_session, feed["id"], [_line("BANK-001"), _line("BANK-002")]
    )
    assert whole["imported"] == 0 and whole["skipped"] == 2
    assert _ids(db_session, feed) == ["BANK-001", "BANK-002"]


def test_a_feeds_own_ids_tell_its_lines_apart_too(
    client, db_session, feed  # noqa: F811
):
    for txn_id in ("TRN-a1", "TRN-b2"):
        out = import_transactions(
            db_session, feed["id"], [_line(txn_id)], import_source="simplefin"
        )
        assert out["imported"] == 1, txn_id
    assert _ids(db_session, feed) == ["TRN-a1", "TRN-b2"]


def test_another_kind_of_source_is_still_compared_by_what_the_line_says(
    client, db_session, feed  # noqa: F811
):
    """A file's FITID and a feed's id name the same line differently, as a
    CSV and an OFX file do (#705): the description answers."""
    import_transactions(db_session, feed["id"], [_line("BANK-001")])
    fed = import_transactions(
        db_session, feed["id"], [_line("TRN-a1")], import_source="simplefin"
    )
    assert fed["imported"] == 0 and fed["skipped"] == 1
    # and a line that names no source at all is compared the same way
    fresh, skipped = drop_already_imported(db_session, feed["id"], [_line("X-9")])
    assert fresh == [] and skipped == 1


def test_a_line_with_no_id_is_still_a_duplicate_by_its_description(
    client, db_session, feed  # noqa: F811
):
    import_transactions(db_session, feed["id"], [_line("BANK-001")])
    fresh, skipped = drop_already_imported(db_session, feed["id"], [_line("")], "ofx")
    assert fresh == [] and skipped == 1


def test_a_different_check_number_is_a_different_check(
    client, db_session, feed  # noqa: F811
):
    """Two checks of one amount cleared the same day, each line reading
    only "CHECK": the numbers tell them apart, in any format."""
    db_session.add(
        BankTransaction(
            bank_account_id=feed["id"],
            date=DAY,
            amount=Decimal("-100.00"),
            payee="CHECK",
            description="",
            check_number="501",
            import_id="csv_one",
            import_source="csv_generic",
            match_status="unmatched",
        )
    )
    db_session.commit()
    other = _line("F-2", payee="CHECK", check_number="502")
    fresh, skipped = drop_already_imported(db_session, feed["id"], [other], "ofx")
    assert fresh == [other] and skipped == 0
    # the same check from the other format, its number written with zeros
    same = _line("F-1", payee="CHECK", check_number="000501")
    fresh, skipped = drop_already_imported(db_session, feed["id"], [same], "ofx")
    assert fresh == [] and skipped == 1


def test_the_rule_itself():
    differ = cannot_be_the_same_line
    assert differ("ofx", "A", None, "ofx", "B", None)
    assert differ("OFX", "A", None, "ofx", "B", None)
    assert not differ("ofx", "A", None, "ofx", "A", None)
    assert not differ("ofx", "A", None, "simplefin", "B", None)
    # a CSV's id is made from the row's text, not given by the bank
    assert not differ("csv_chase", "A", None, "csv_chase", "B", None)
    assert not differ(None, "A", None, None, "B", None)
    assert not differ("ofx", "", None, "ofx", "B", None)
    assert differ("csv_chase", "A", "501", "ofx", "B", "502")
    assert not differ("csv_chase", "A", "0501", "ofx", "B", "501")
    assert not differ("csv_chase", "A", "501", "ofx", "B", None)


# ── #1795: set aside as "in the books" on the date and amount alone ──────


def _booked_check(client, seed_accounts, payee):
    r = client.post(
        "/api/banking/transactions",
        json={
            "account_id": seed_accounts["1000"].id,
            "date": DAY.isoformat(),
            "amount": "-100.00",
            "category_account_id": seed_accounts["6000"].id,
            "payee": payee,
        },
    )
    assert r.status_code in (200, 201), r.text


def test_an_unrecorded_payment_is_not_set_aside_for_anothers_posting(
    client, db_session, feed, seed_accounts  # noqa: F811
):
    _booked_check(client, seed_accounts, "Farm Supply")
    one = import_transactions(db_session, feed["id"], [_line("BANK-001")])
    assert one["matched"] == 1
    # another $100 the same day, to someone else, that nobody has recorded
    two = import_transactions(
        db_session, feed["id"], [_line("BANK-002", payee="VETERINARIAN")]
    )
    assert two["imported"] == 1 and two["matched"] == 0
    assert two["already_in_books"] == 0
    bt = db_session.query(BankTransaction).filter_by(import_id="BANK-002").one()
    assert bt.match_status == "unmatched"
    assert bt.id in {t["id"] for t in _to_review(client, feed)}


def test_find_matches_leaves_it_in_review_too(
    client, db_session, feed, seed_accounts  # noqa: F811
):
    """Find matches runs the same set-aside over every line in To review."""
    from app.models.banking import BankAccount

    _booked_check(client, seed_accounts, "Farm Supply")
    import_transactions(db_session, feed["id"], [_line("BANK-001")])
    # the other payment, in To review since before this import
    db_session.add(
        BankTransaction(
            bank_account_id=feed["id"],
            date=DAY,
            amount=Decimal("-100.00"),
            payee="VETERINARIAN",
            description="",
            import_id="BANK-002",
            import_source="ofx",
            match_status="unmatched",
        )
    )
    db_session.commit()
    ba = db_session.query(BankAccount).filter_by(id=feed["id"]).one()
    rows = db_session.query(BankTransaction).filter_by(match_status="unmatched").all()
    assert [r.import_id for r in rows] == ["BANK-002"]
    assert set_aside_already_in_books(db_session, ba, rows) == 0
    assert rows[0].match_status == "unmatched"


def test_the_same_line_from_another_format_is_still_set_aside(
    client, db_session, feed, seed_accounts  # noqa: F811
):
    """What the set-aside is for (#705): the bank's other format names the
    payee differently, so the description does not catch it, and its
    posting is already matched through the first format's line."""
    _booked_check(client, seed_accounts, "Farm Supply")
    import_transactions(db_session, feed["id"], [_line("BANK-001")])
    other = import_transactions(
        db_session,
        feed["id"],
        [_line("TRN-a1", payee="POS DEBIT 4471 FS")],
        import_source="simplefin",
    )
    assert other["imported"] == 1 and other["already_in_books"] == 1
    bt = db_session.query(BankTransaction).filter_by(import_id="TRN-a1").one()
    assert bt.match_status == "in_books"
