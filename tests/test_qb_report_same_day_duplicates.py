"""Check Detail and Deposit Detail imports keep same-day look-alikes.

A utility that draws one ACH payment per meter sends several unnumbered
checks to one payee on one day, each for its own amount; the Check Detail
import took every one after the first for a duplicate (it matched on date
and payee only) and skipped it. Two payments can also be identical in
every column (two meters with the same bill; two equal deposits on one
day). A re-upload still posts nothing twice: an upload skips as many of a
kind as the books already hold and posts the rest.

Invented data: Riverside Water, a made-up utility.
"""

from decimal import Decimal

HEADER = ",Type,Date,Num,Name,Memo,Item,Account,Original Amount,Paid Amount\n"


def _check(date, payee, bank, amount, expense="Utilities"):
    return (
        f",Check,{date},,{payee},,,{bank},-{amount},\n"
        f",,,,,,,{expense},{amount},-{amount}\n"
        f"TOTAL,,,,,,,,{amount},-{amount}\n"
    )


def _checks_csv(*blocks):
    return "Check Detail,,,,,,,,,\n" + HEADER + "".join(blocks)


def _bank_credits(db_session, bank):
    from app.models.transactions import Transaction, TransactionLine

    return sorted(
        Decimal(str(line.credit))
        for line in db_session.query(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type == "check", TransactionLine.account_id == bank.id
        )
    )


METERS = _checks_csv(
    _check("01/19/26", "Riverside Water", "Checking", "82.70"),
    _check("01/19/26", "Riverside Water", "Checking", "100.08"),
    _check("01/19/26", "Riverside Water", "Checking", "186.18"),
)


def test_same_day_checks_to_one_payee_all_post(db_session, seed_accounts):
    from app.services.qb_report_import import import_check_report

    result = import_check_report(db_session, METERS)
    assert result["errors"] == [], result
    assert result["checks"] == 3
    assert result["duplicates_skipped"] == 0
    assert _bank_credits(db_session, seed_accounts["1000"]) == [
        Decimal("82.70"),
        Decimal("100.08"),
        Decimal("186.18"),
    ]


def test_same_day_checks_reupload_posts_nothing(db_session, seed_accounts):
    from app.services.qb_report_import import import_check_report

    assert import_check_report(db_session, METERS)["checks"] == 3
    again = import_check_report(db_session, METERS)
    assert again["checks"] == 0
    assert again["duplicates_skipped"] == 3
    assert len(_bank_credits(db_session, seed_accounts["1000"])) == 3


def test_identical_checks_both_post_and_reupload_skips_both(db_session, seed_accounts):
    from app.services.qb_report_import import import_check_report

    twins = _checks_csv(
        _check("08/20/26", "Riverside Water", "Checking", "82.70"),
        _check("08/20/26", "Riverside Water", "Checking", "82.70"),
    )
    first = import_check_report(db_session, twins)
    assert first["checks"] == 2, first
    assert first["duplicates_skipped"] == 0
    again = import_check_report(db_session, twins)
    assert again["checks"] == 0
    assert again["duplicates_skipped"] == 2
    assert _bank_credits(db_session, seed_accounts["1000"]) == [
        Decimal("82.70"),
        Decimal("82.70"),
    ]


def test_same_payee_same_day_different_banks_both_post(db_session, seed_accounts):
    from app.services.qb_report_import import import_check_report

    text = _checks_csv(
        _check("01/16/26", "Riverside Water", "Checking", "48.91"),
        _check("01/16/26", "Riverside Water", "Savings", "48.91"),
    )
    result = import_check_report(db_session, text)
    assert result["checks"] == 2, result
    assert _bank_credits(db_session, seed_accounts["1000"]) == [Decimal("48.91")]
    assert _bank_credits(db_session, seed_accounts["1010"]) == [Decimal("48.91")]


def test_fuller_file_after_partial_one_posts_only_the_missing(
    db_session, seed_accounts
):
    """Books that hold one of the day's checks (an earlier, shorter file)
    take the others from the full file, and nothing twice."""
    from app.services.qb_report_import import import_check_report

    first = import_check_report(
        db_session,
        _checks_csv(_check("01/19/26", "Riverside Water", "Checking", "100.08")),
    )
    assert first["checks"] == 1
    result = import_check_report(db_session, METERS)
    assert result["checks"] == 2, result
    assert result["duplicates_skipped"] == 1
    assert _bank_credits(db_session, seed_accounts["1000"]) == [
        Decimal("82.70"),
        Decimal("100.08"),
        Decimal("186.18"),
    ]


DEPOSITS = (
    "Deposit Detail,,,,,,,,\n"
    ",Type,Date,Num,Name,Memo,Account,Pay Meth,Amount\n"
    ",Deposit,03/09/26,,,Deposit,Checking,,5.00\n"
    ",,,,,,Service Income,,-5.00\n"
    "TOTAL,,,,,,,,\n"
    ",Deposit,03/09/26,,,Deposit,Checking,,5.00\n"
    ",,,,,,Service Income,,-5.00\n"
    "TOTAL,,,,,,,,\n"
)


def test_identical_same_day_deposits_both_post_and_reupload_skips_both(
    db_session, seed_accounts
):
    from app.models.transactions import Transaction
    from app.services.qb_report_import import import_deposit_report

    first = import_deposit_report(db_session, DEPOSITS)
    assert first["errors"] == [], first
    assert first["deposits"] == 2
    assert first["duplicates_skipped"] == 0
    again = import_deposit_report(db_session, DEPOSITS)
    assert again["deposits"] == 0
    assert again["duplicates_skipped"] == 2
    assert db_session.query(Transaction).filter_by(source_type="deposit").count() == 2
