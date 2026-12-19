"""Finding an account by a name with no parent path (``_find_account``).

A QuickBooks chart often has a top-level account and a sub-account with the
same short name: an "Insurance" expense, and an "Insurance" sub-account under
a payables account. The list import keeps each sub-account under its own short
name, and a transaction line naming the top-level account carries just
"Insurance". The lookup took whichever same-named account the database
returned first, so the line could post to the payables sub-account: an expense
moved to a liability in silence, with the totals still balancing.

A bare name now means the top-level account. Where there is none and several
sub-accounts share the name, the name is refused (None) rather than guessed.
The case-insensitive step also treated ``_`` and ``%`` in a name as wildcards.
"""

from app.models.accounts import Account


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
    from app.services.iif_import import _find_account

    one, two = _add(db_session, "Rental One"), _add(db_session, "Rental Two")
    _add(db_session, "Repairs", one)
    _add(db_session, "Repairs", two)
    db_session.commit()

    assert _find_account(db_session, "Repairs") is None
    assert _find_account(db_session, "repairs") is None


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
