"""Finding an account by a name with no parent path (``_find_account``).

A QuickBooks chart often has a top-level account and a sub-account with the
same short name: an "Insurance" expense, and an "Insurance" sub-account under
a payables account. The list import keeps each sub-account under its own short
name, and a transaction line naming the top-level account carries just
"Insurance". The lookup took whichever same-named account the database
returned first, so the line could post to the payables sub-account: an expense
moved to a liability in silence, with the totals still balancing.

A bare name now means the top-level account. Where there is none and several
sub-accounts share the name, the name is refused rather than guessed: the line
is reported the way each import reports a line it cannot place, naming the
account and the paths it could be (#1435). The case-insensitive step also
treated ``_`` and ``%`` in a name as wildcards.

Every importer that looks an account up by name reads a bare name the same
way: IIF, the report CSV imports, the Transaction Detail ledger, the
categorized bank sheet, the migration engine (QuickBooks Online and the other
sources), the item list's Income Account column. The same answer on SQLite
and PostgreSQL: the last test runs the reported file on PostgreSQL.

Invented books; round numbers.
"""

from decimal import Decimal

import pytest

from app.models.accounts import Account, AccountType
from app.models.transactions import Transaction, TransactionLine
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401


def _add(db_session, name, parent=None, account_type="expense"):
    acct = Account(
        name=name,
        account_type=account_type,
        is_active=True,
        parent_id=parent.id if parent else None,
    )
    db_session.add(acct)
    db_session.flush()
    return acct


def test_a_bare_name_picks_the_top_level_account(db_session):
    from app.services.iif_import import _find_account

    # the sub-account is made first, so it has the lower id and is what an
    # unordered query is likely to return
    payables = _add(db_session, "Payables", account_type="liability")
    sub = _add(db_session, "Insurance", payables, account_type="liability")
    other = _add(db_session, "Rental One")
    _add(db_session, "Insurance", other)
    top = _add(db_session, "Insurance")
    db_session.commit()

    assert _find_account(db_session, "Insurance").id == top.id
    assert _find_account(db_session, "INSURANCE").id == top.id
    # the path still finds the sub-account
    assert _find_account(db_session, "Payables:Insurance").id == sub.id


def test_a_bare_name_shared_only_by_sub_accounts_is_refused(db_session):
    from app.services.account_names import AmbiguousAccount
    from app.services.iif_import import _find_account

    one, two = _add(db_session, "Rental One"), _add(db_session, "Rental Two")
    _add(db_session, "Repairs", one)
    _add(db_session, "Repairs", two)
    db_session.commit()

    for spelled in ("Repairs", "repairs"):
        with pytest.raises(AmbiguousAccount) as refused:
            _find_account(db_session, spelled)
        assert refused.value.paths == ["Rental One:Repairs", "Rental Two:Repairs"]
        assert "'Rental One:Repairs', 'Rental Two:Repairs'" in refused.value.user_text
    # the path still finds each
    assert _find_account(db_session, "Rental Two:Repairs").parent_id == two.id


def test_a_top_level_account_in_other_capitals_still_wins(db_session):
    from app.services.iif_import import _find_account

    payables = _add(db_session, "Payables", account_type="liability")
    _add(db_session, "Property Taxes", payables, account_type="liability")
    top = _add(db_session, "Property taxes")
    db_session.commit()

    assert _find_account(db_session, "Property Taxes").id == top.id


def test_a_bare_name_with_one_sub_account_still_finds_it(db_session):
    from app.services.iif_import import _find_account

    automobile = _add(db_session, "Automobile")
    gasoline = _add(db_session, "Gasoline", automobile)
    db_session.commit()

    assert _find_account(db_session, "Gasoline").id == gasoline.id
    assert _find_account(db_session, "GASOLINE").id == gasoline.id


def test_underscore_and_percent_in_a_name_are_not_wildcards(db_session):
    from app.services.iif_import import _find_account

    rent = _add(db_session, "Rent_Young")
    db_session.commit()

    assert _find_account(db_session, "rent_young").id == rent.id
    assert _find_account(db_session, "RentXYoung") is None
    assert _find_account(db_session, "Rent%") is None


# ── the reported file, end to end ──────────────────────────────────────────

CHART_IIF = (
    "!ACCNT\tNAME\tACCNTTYPE\n"
    "ACCNT\tAccrued Expenses\tOCLIAB\n"
    "ACCNT\tAccrued Expenses:Property Taxes\tOCLIAB\n"
    "ACCNT\tRental One\tEXP\n"
    "ACCNT\tRental One:Property Taxes\tEXP\n"
    "ACCNT\tProperty Taxes\tEXP\n"
)


def _journal_iif(account: str, count: int = 2) -> str:
    out = [
        "!TRNS\tTRNSTYPE\tDATE\tACCNT\tAMOUNT\tDOCNUM\tMEMO",
        "!SPL\tTRNSTYPE\tDATE\tACCNT\tAMOUNT\tDOCNUM\tMEMO",
        "!ENDTRNS",
    ]
    for n in range(1, count + 1):
        amount = f"{n * 100}.00"
        out += [
            f"TRNS\tGENERAL JOURNAL\t01/{10 + n}/2026\tChecking\t-{amount}"
            f"\tTAX-{n}\tTax payment {n}",
            f"SPL\tGENERAL JOURNAL\t01/{10 + n}/2026\t{account}\t{amount}"
            f"\tTAX-{n}\tTax payment {n}",
            "ENDTRNS",
        ]
    return "\n".join(out) + "\n"


def _posted_to(db, reference):
    txn = db.query(Transaction).filter(Transaction.reference == reference).one()
    lines = db.query(TransactionLine).filter_by(transaction_id=txn.id).all()
    debit = next(ln for ln in lines if ln.debit > 0)
    return db.get(Account, debit.account_id)


def _the_reported_file(db):
    """The two files of #1435, in order: every Property Taxes line lands on
    the top-level expense, the second as well as the first (on PostgreSQL
    posting the first moved the top-level row behind the sub-accounts)."""
    from app.services.iif_import import import_all

    chart = import_all(db, CHART_IIF)
    assert not chart["errors"], chart
    result = import_all(db, _journal_iif("Property Taxes"))
    assert not result["errors"], result
    assert result["journal_entries"] == 2, result
    top = (
        db.query(Account)
        .filter(Account.name == "Property Taxes", Account.parent_id.is_(None))
        .one()
    )
    for ref in ("TAX-1", "TAX-2"):
        acct = _posted_to(db, ref)
        assert acct.id == top.id, (ref, acct.name, acct.parent_id)
    db.refresh(top)
    assert Decimal(str(top.balance)) == Decimal("300.00")


def test_the_reported_file_posts_to_the_top_level_account(db_session, seed_accounts):
    _the_reported_file(db_session)


def test_an_iif_line_on_a_shared_sub_account_name_is_reported(
    db_session, seed_accounts
):
    from app.services.iif_import import import_all

    chart = import_all(
        db_session,
        "!ACCNT\tNAME\tACCNTTYPE\n"
        "ACCNT\tRental One\tEXP\n"
        "ACCNT\tRental One:Repairs\tEXP\n"
        "ACCNT\tRental Two\tEXP\n"
        "ACCNT\tRental Two:Repairs\tEXP\n",
    )
    assert not chart["errors"], chart
    result = import_all(db_session, _journal_iif("Repairs", count=1))
    assert result["journal_entries"] == 0
    [error] = result["errors"]
    assert "Transaction block 1" in error["message"]
    assert "'Repairs'" in error["message"]
    assert "'Rental One:Repairs', 'Rental Two:Repairs'" in error["message"]
    assert db_session.query(Transaction).filter_by(reference="TAX-1").count() == 0


def _rentals(db):
    one, two = _add(db, "Rental One"), _add(db, "Rental Two")
    _add(db, "Repairs", one)
    _add(db, "Repairs", two)
    db.commit()


def test_the_ledger_report_refuses_a_shared_name_whole(
    client, db_session, seed_accounts
):
    """Transaction Detail by Account, in the layout of
    test_qb_ledger_flat_sub_accounts: a section headed by a bare name that
    two sub-accounts share is refused, by name, before anything posts."""
    from tests.test_qb_ledger_flat_sub_accounts import (
        HEADER,
        _csv,
        _upload,
        heading,
        row,
        total,
    )

    _rentals(db_session)
    report = [
        HEADER,
        heading("Checking"),
        row("Check", "01/10/2026", "101", "Roofer", "Roof", "Repairs", "", "100.00"),
        total("Total Checking", "0.00", "100.00"),
        heading("Repairs"),
        row("Check", "01/10/2026", "101", "Roofer", "Roof", "Checking", "100.00", ""),
        total("Total Repairs", "100.00", "0.00"),
        total("TOTAL", "100.00", "100.00"),
    ]
    body = _upload(client, _csv(report))
    assert body["errors"][0] == "Nothing was imported.", body
    assert "'Rental One:Repairs', 'Rental Two:Repairs'" in body["errors"][1]
    assert db_session.query(Transaction).count() == 0


def test_the_categorized_sheet_names_a_shared_account(
    client, db_session, seed_accounts
):
    from tests.test_categorized_import import SHEET
    from tests.test_categorized_import import _upload as upload_sheet

    _rentals(db_session)
    text = SHEET.read_text(encoding="utf-8").replace(
        "Advertising & Marketing", "Repairs"
    )
    body = upload_sheet(client, text).json()
    assert body["posted"] == 0, body
    assert any(
        "'Rental One:Repairs', 'Rental Two:Repairs'" in e for e in body["errors"]
    ), body
    assert db_session.query(Transaction).count() == 0


def test_the_migration_engine_names_a_shared_leaf(db_session, seed_accounts):
    from app.services.migration_common import books_by_name, leaf_names, account_paths

    _rentals(db_session)
    top = _add(db_session, "Licenses")
    payables = _add(db_session, "Payables", account_type="liability")
    _add(db_session, "Licenses", payables, account_type="liability")
    db_session.commit()

    found = books_by_name(db_session)
    assert "repairs" not in found
    assert found["rental two:repairs"].parent.name == "Rental Two"
    assert found["licenses"].id == top.id
    named, shared = leaf_names(account_paths(db_session))
    assert [a.parent.name for a in shared["repairs"]] == ["Rental One", "Rental Two"]
    assert named["licenses"].id == top.id


def test_the_item_list_takes_the_top_level_income_account(db_session, seed_accounts):
    from app.models.items import Item
    from app.services.csv_import import import_items

    retail = _add(db_session, "Retail", account_type="income")
    _add(db_session, "Lessons", retail, account_type="income")
    top = _add(db_session, "Lessons", account_type="income")
    online = _add(db_session, "Online", account_type="income")
    _add(db_session, "Tutoring", retail, account_type="income")
    _add(db_session, "Tutoring", online, account_type="income")
    db_session.commit()

    result = import_items(
        db_session,
        "Name,Type,Rate,Income Account\n"
        "Guitar lesson,service,50.00,Lessons\n"
        "Math hour,service,40.00,Tutoring\n",
    )
    lesson = db_session.query(Item).filter_by(name="Guitar lesson").one()
    assert lesson.income_account_id == top.id
    assert db_session.query(Item).filter_by(name="Math hour").count() == 0
    assert any("'Online:Tutoring'" in e for e in result["errors"]), result


def test_the_reported_file_on_postgresql(postgres_url):  # noqa: F811
    """The bug was PostgreSQL's: posting rewrote the top-level row at the end
    of the table, and the unordered lookup then met a sub-account first."""
    import sqlalchemy as sa
    from sqlalchemy.orm import sessionmaker

    from app.database import Base

    engine = sa.create_engine(postgres_url)
    try:
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        try:
            db.add(
                Account(
                    account_number="1000",
                    name="Checking",
                    account_type=AccountType.ASSET,
                    bank_kind="bank",
                    balance=Decimal("0"),
                )
            )
            db.commit()
            _the_reported_file(db)
        finally:
            db.close()
    finally:
        engine.dispose()
