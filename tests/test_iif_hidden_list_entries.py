"""Inactive QuickBooks list entries stay inactive (``HIDDEN=Y``).

QuickBooks Desktop writes HIDDEN=Y on every inactive row of an exported list:
an account, customer, job, vendor or item. The IIF import read the flag on
classes only, so every inactive account, customer, vendor and item came in
active. They crowded every picker: a chart with eight same-named
sub-accounts, seven of them long retired, offered all eight on a journal line.

Each now comes in inactive, as classes already came in archived. Accounts are
made inactive after the whole list is in, since an inactive account takes no
sub-accounts and a retired parent's sub-accounts follow it in the file. An
account the chart already had is left as it is.
"""

from decimal import Decimal

from app.models.accounts import Account
from app.models.contacts import Customer, Vendor
from app.models.items import Item
from app.models.jobs import Job
from app.models.transactions import Transaction, TransactionLine

ACCOUNTS = (
    "!ACCNT\tNAME\tACCNTTYPE\tOBAMOUNT\tHIDDEN\n"
    "ACCNT\tOld Rentals\tEXP\t\tY\n"
    "ACCNT\tOld Rentals:Upkeep\tEXP\t\tY\n"
    "ACCNT\tGround Rent\tEXP\t\tN\n"
    "ACCNT\tRetired Savings\tBANK\t125.00\tY\n"
    "ACCNT\tLive Savings\tBANK\t300.00\tN\n"
)


def _account(db, name):
    return db.query(Account).filter(Account.name == name).one()


def test_hidden_accounts_come_in_inactive(db_session):
    from app.services.iif_import import import_all

    result = import_all(db_session, ACCOUNTS)
    assert result["accounts"] == 5, result["errors"]
    assert not result["errors"]

    parent = _account(db_session, "Old Rentals")
    child = _account(db_session, "Upkeep")
    assert parent.is_active is False
    # still nested under its retired parent
    assert child.parent_id == parent.id and child.is_active is False
    assert _account(db_session, "Retired Savings").is_active is False
    assert _account(db_session, "Ground Rent").is_active is True
    assert _account(db_session, "Live Savings").is_active is True


def test_a_hidden_account_keeps_its_opening_balance(db_session):
    from app.services.iif_import import import_all

    # what the opening entry balances against
    db_session.add(Account(name="Opening Balance Equity", account_type="equity"))
    db_session.commit()
    import_all(db_session, ACCOUNTS)
    retired = _account(db_session, "Retired Savings")
    posted = (
        db_session.query(TransactionLine.debit)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.reference == "IIF-OPENING",
            TransactionLine.account_id == retired.id,
        )
        .scalar()
    )
    assert posted == Decimal("125.00")


def test_pickers_leave_out_hidden_accounts(client, db_session):
    from app.services.iif_import import import_all

    import_all(db_session, ACCOUNTS)
    db_session.commit()
    names = {a["name"] for a in client.get("/api/accounts?active_only=true").json()}
    assert {"Ground Rent", "Live Savings"} <= names
    assert not names & {"Old Rentals", "Upkeep", "Retired Savings"}


def test_an_account_already_in_the_chart_is_left_active(db_session):
    from app.services.iif_import import import_all

    db_session.add(Account(name="Ground Rent", account_type="expense", is_active=True))
    db_session.commit()
    import_all(
        db_session,
        "!ACCNT\tNAME\tACCNTTYPE\tHIDDEN\nACCNT\tGround Rent\tEXP\tY\n",
    )
    assert _account(db_session, "Ground Rent").is_active is True


def test_hidden_customers_jobs_vendors_and_items_come_in_inactive(db_session):
    from app.services.iif_import import import_all

    iif = (
        "!CUST\tNAME\tHIDDEN\n"
        "CUST\tFormer Tenant\tY\n"
        "CUST\tCurrent Tenant\tN\n"
        "CUST\tCurrent Tenant:Old Lease\tY\n"
        "!VEND\tNAME\tHIDDEN\n"
        "VEND\tClosed Hardware Store\tY\n"
        "VEND\tOpen Hardware Store\tN\n"
        "!INVITEM\tNAME\tINVITEMTYPE\tHIDDEN\n"
        "INVITEM\tDiscontinued Service\tSERV\tY\n"
        "INVITEM\tCurrent Service\tSERV\tN\n"
    )
    result = import_all(db_session, iif)
    assert not result["errors"], result["errors"]

    def one(model, name):
        return db_session.query(model).filter(model.name == name).one()

    assert one(Customer, "Former Tenant").is_active is False
    assert one(Customer, "Current Tenant").is_active is True
    # the job is retired, its customer is not
    assert one(Job, "Old Lease").is_active is False
    assert one(Vendor, "Closed Hardware Store").is_active is False
    assert one(Vendor, "Open Hardware Store").is_active is True
    assert one(Item, "Discontinued Service").is_active is False
    assert one(Item, "Current Service").is_active is True


def test_a_hidden_sub_customer_comes_in_inactive(db_session):
    from app.services.iif_import import import_all

    iif = (
        "!CUST\tNAME\tHIDDEN\n" "CUST\tMaple Court\tN\n" "CUST\tMaple Court:Unit 2\tY\n"
    )
    import_all(db_session, iif, sub_customers=True)
    sub = db_session.query(Customer).filter(Customer.name == "Unit 2").one()
    assert sub.parent_customer_id is not None and sub.is_active is False


def test_a_list_with_no_hidden_column_comes_in_active(db_session):
    from app.services.iif_import import import_all

    iif = (
        "!ACCNT\tNAME\tACCNTTYPE\nACCNT\tGround Rent\tEXP\n"
        "!CUST\tNAME\nCUST\tCurrent Tenant\n"
        "!VEND\tNAME\nVEND\tOpen Hardware Store\n"
        "!INVITEM\tNAME\tINVITEMTYPE\nINVITEM\tCurrent Service\tSERV\n"
    )
    result = import_all(db_session, iif)
    assert not result["errors"], result["errors"]
    for model, name in (
        (Account, "Ground Rent"),
        (Customer, "Current Tenant"),
        (Vendor, "Open Hardware Store"),
        (Item, "Current Service"),
    ):
        assert db_session.query(model).filter(model.name == name).one().is_active
