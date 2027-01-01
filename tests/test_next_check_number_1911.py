"""A bank account's next check number (#1911).

It is kept on the bank account. A person sets it on the account; a check
saved with a number at or past it moves it to one past that number; nothing
else moves it, and nothing moves it back. Books from before it was kept
start from what the old rule gives (one past the highest numeric number on
any money out of the account, a transfer's included), worked out once the
first time the number is needed.
"""

import threading
import time
from datetime import date
from decimal import Decimal

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.models.accounts import Account, AccountType
from app.models.banking import BankTransaction
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.routes import checks as checks_route
from app.services import check_numbers
from tests import made_up
from tests.test_accountant_role import _login_as, _mk_user
from tests.test_bank_feed_review import feed  # noqa: F401  (the fixture)


@pytest.fixture
def vendor(client, seed_accounts):
    r = client.post("/api/vendors", json={"name": "Harbor Supply"})
    assert r.status_code in (200, 201), r.text
    return r.json()


@pytest.fixture
def printed(monkeypatch):
    monkeypatch.setattr(
        checks_route, "generate_checks_pdf", lambda checks, company: b"%PDF-stub"
    )


def _bank(seed_accounts):
    return seed_accounts["1000"].id


def _account(client, account_id):
    r = client.get(f"/api/accounts/{account_id}")
    assert r.status_code == 200, r.text
    return r.json()


def _next(client, seed_accounts, number="1000"):
    return _account(client, seed_accounts[number].id)["next_check_number"]


def _set(client, account_id, value):
    return client.put(f"/api/accounts/{account_id}", json={"next_check_number": value})


def _kept(db_session, account_id):
    db_session.expire_all()
    return db_session.get(Account, account_id).next_check_number


def _forget(db_session, *account_ids):
    """Books from before the number was kept: nothing stored."""
    db_session.query(Account).filter(Account.id.in_(account_ids)).update(
        {Account.next_check_number: None}, synchronize_session=False
    )
    db_session.commit()


def _entry(client, seed_accounts, amount, number, category="6000", paid="1000"):
    r = client.post(
        "/api/banking/transactions",
        json={
            "account_id": seed_accounts[paid].id,
            "date": "2026-09-10",
            "amount": amount,
            "category_account_id": seed_accounts[category].id,
            "payee": "Harbor Supply",
            "check_number": number,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _expense(client, seed_accounts, number, paid="1000", amount="25.00"):
    return {
        "date": "2026-09-10",
        "expense_account_id": seed_accounts["6000"].id,
        "paid_from_account_id": seed_accounts[paid].id,
        "amount": amount,
        "reference": number,
    }


def _save_expense(client, seed_accounts, number, paid="1000"):
    r = client.post("/api/expenses", json=_expense(client, seed_accounts, number, paid))
    assert r.status_code == 201, r.text
    return r.json()


_n = iter(range(1, 1000))


def _bill(client, seed_accounts, vendor, amount=100.0):
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor["id"],
            "bill_number": f"B-{next(_n)}",
            "date": "2026-09-01",
            "lines": [
                {
                    "description": "Supplies",
                    "amount": amount,
                    "account_id": seed_accounts["6000"].id,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _pay(client, seed_accounts, vendor, amount=100.0, **extra):
    bill = _bill(client, seed_accounts, vendor, amount)
    r = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor["id"],
            "date": "2026-09-10",
            "amount": amount,
            "method": "check",
            "allocations": [{"bill_id": bill["id"], "amount": amount}],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------
# Books from before the number was kept
# --------------------------------------------------------------------------


def test_old_books_start_from_the_number_the_old_rule_gives(
    client, db_session, seed_accounts
):
    """A check 1040 and a transfer saved as 7000: the old rule counted the
    transfer, so the account starts at 7001. That is worked out once; the
    next transfer with a number does not move it, and a check does."""
    bank = _bank(seed_accounts)
    _entry(client, seed_accounts, "-50.00", "1040")
    _entry(client, seed_accounts, "-500.00", "7000", category="1010")  # a transfer
    _forget(db_session, bank)
    assert _kept(db_session, bank) is None

    listing = client.get(f"/api/checks/unprinted?bank_account_id={bank}").json()
    assert listing["next_check_number"] == "7001"
    assert _kept(db_session, bank) == 7001  # kept from here on

    _entry(client, seed_accounts, "-500.00", "9000", category="1010")
    assert _next(client, seed_accounts) == "7001"
    _entry(client, seed_accounts, "-20.00", "7001")
    assert _next(client, seed_accounts) == "7002"


def test_old_books_are_started_by_the_first_check_saved(
    client, db_session, seed_accounts
):
    bank = _bank(seed_accounts)
    _entry(client, seed_accounts, "-500.00", "7000", category="1010")
    _forget(db_session, bank)
    # an old check entered late, before anything asked for the number
    _entry(client, seed_accounts, "-20.00", "1040")
    assert _kept(db_session, bank) == 7001


def test_an_account_with_no_numbers_starts_at_1001_and_the_list_says_nothing_until_asked(
    client, db_session, seed_accounts
):
    bank = _bank(seed_accounts)
    listed = {a["id"]: a for a in client.get("/api/accounts").json()}
    assert listed[bank]["next_check_number"] is None  # the list starts nothing
    assert _kept(db_session, bank) is None
    assert _next(client, seed_accounts) == "1001"
    assert _kept(db_session, bank) == 1001
    listed = {a["id"]: a for a in client.get("/api/accounts").json()}
    assert listed[bank]["next_check_number"] == "1001"
    # an account that is not a bank account has none
    assert _next(client, seed_accounts, "2100") is None
    assert _next(client, seed_accounts, "6000") is None
    assert _kept(db_session, seed_accounts["2100"].id) is None


def test_a_number_too_long_to_be_a_checks_is_not_where_old_books_start(
    client, db_session, seed_accounts
):
    bank = _bank(seed_accounts)
    _entry(client, seed_accounts, "-50.00", "1040")
    _entry(client, seed_accounts, "-60.00", "202609100012345")  # a confirmation
    _forget(db_session, bank)
    assert _next(client, seed_accounts) == "1041"
    _entry(client, seed_accounts, "-60.00", "202609100012346")
    assert _next(client, seed_accounts) == "1041"


# --------------------------------------------------------------------------
# Setting it
# --------------------------------------------------------------------------


def test_a_person_sets_it_on_the_bank_account(client, db_session, seed_accounts):
    bank = _bank(seed_accounts)
    r = _set(client, bank, "2500")
    assert r.status_code == 200, r.text
    assert r.json()["next_check_number"] == "2500"
    assert _next(client, seed_accounts) == "2500"
    listing = client.get(f"/api/checks/unprinted?bank_account_id={bank}").json()
    assert listing["next_check_number"] == "2500"
    # a whole number is taken as its digits; zeros in front are not kept
    assert _set(client, bank, 300).json()["next_check_number"] == "300"
    assert _set(client, bank, "000412").json()["next_check_number"] == "412"
    assert _kept(db_session, bank) == 412
    # it may be set below a number already used: a new box of checks
    _entry(client, seed_accounts, "-20.00", "412")
    assert _set(client, bank, "101").json()["next_check_number"] == "101"
    # a save that does not name it, or sends null, leaves it
    r = client.put(f"/api/accounts/{bank}", json={"description": "Main account"})
    assert r.json()["next_check_number"] == "101"
    assert _set(client, bank, None).json()["next_check_number"] == "101"


@pytest.mark.parametrize(
    "value", ["", "12a", "-5", "0", "000", "1234567890", "10.5", " ", True]
)
def test_only_one_to_nine_digits_are_taken(client, seed_accounts, value):
    bank = _bank(seed_accounts)
    _set(client, bank, "2500")
    r = _set(client, bank, value)
    assert r.status_code == 422, r.text
    assert "1 to 9" in r.text
    assert _next(client, seed_accounts) == "2500"


def test_only_a_bank_account_takes_one(client, db_session, seed_accounts):
    for number in ("2100", "6000"):  # a card, an expense account
        r = _set(client, seed_accounts[number].id, "2500")
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == "Only a bank account has a next check number."
        assert _kept(db_session, seed_accounts[number].id) is None
    r = client.post(
        "/api/accounts",
        json={"name": "Office", "account_type": "expense", "next_check_number": "9"},
    )
    assert r.status_code == 400, r.text
    r = client.post(
        "/api/accounts",
        json={
            "name": "Payroll Checking",
            "account_type": "asset",
            "bank_kind": "bank",
            "next_check_number": "5001",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["next_check_number"] == "5001"


def test_who_can_set_it_is_who_can_edit_the_account(client, db_session, seed_accounts):
    bank = _bank(seed_accounts)
    _set(client, bank, "2500")
    secret = made_up.password()
    for n, (role, allowed) in enumerate(
        ((ROLE_BOOKKEEPER, True), (ROLE_ACCOUNTANT, False), (ROLE_READONLY, False))
    ):
        _mk_user(db_session, f"person{n}", secret, role)
        _login_as(client, f"person{n}", secret)
        r = _set(client, bank, str(3000 + n))
        assert (r.status_code == 200) is allowed, (role, r.text)
        # everyone who can open the account reads it
        want = str(3000 + n) if allowed else "3000"
        assert _next(client, seed_accounts) == want, role


# --------------------------------------------------------------------------
# What moves it, and what does not
# --------------------------------------------------------------------------


def test_a_register_check_moves_it_and_the_rest_of_the_register_does_not(
    client, seed_accounts
):
    _set(client, _bank(seed_accounts), "2000")
    _entry(client, seed_accounts, "-20.00", "2000")  # a check
    assert _next(client, seed_accounts) == "2001"
    _entry(client, seed_accounts, "-20.00", "2050")  # one out of order
    assert _next(client, seed_accounts) == "2051"
    _entry(client, seed_accounts, "-20.00", "ACH")  # words are no check number
    _entry(client, seed_accounts, "-20.00", "EFT 3000")
    _entry(client, seed_accounts, "-20.00", None)
    _entry(client, seed_accounts, "300.00", "4000")  # a deposit
    _entry(client, seed_accounts, "-500.00", "5000", category="1010")  # a transfer
    _entry(client, seed_accounts, "-500.00", "5500", category="2100")  # a card payment
    _entry(client, seed_accounts, "-20.00", "6000", paid="2100")  # a card charge
    assert _next(client, seed_accounts) == "2051"
    assert _next(client, seed_accounts, "1010") == "1001"  # the transfer's other side


def test_a_check_given_a_new_number_moves_it_and_one_edited_otherwise_does_not(
    client, seed_accounts
):
    bank = _bank(seed_accounts)
    entry = _entry(client, seed_accounts, "-20.00", "5000")
    assert _next(client, seed_accounts) == "5001"
    _set(client, bank, "101")  # a new box of checks
    r = client.put(
        f"/api/banking/entries/{entry['id']}", json={"description": "Paint, two cans"}
    )
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "101"
    r = client.put(f"/api/banking/entries/{entry['id']}", json={"check_number": "150"})
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "151"


def test_an_expense_by_check_moves_it(client, seed_accounts):
    _set(client, _bank(seed_accounts), "2000")
    _save_expense(client, seed_accounts, "2000")
    assert _next(client, seed_accounts) == "2001"
    _save_expense(client, seed_accounts, "rcpt 9187")  # a receipt, not a check
    _save_expense(client, seed_accounts, "8000", paid="2100")  # paid by card
    assert _next(client, seed_accounts) == "2001"


def test_an_expense_replaced_under_its_own_number_is_not_a_new_check(
    client, seed_accounts
):
    bank = _bank(seed_accounts)
    first = _save_expense(client, seed_accounts, "5000")
    _set(client, bank, "101")
    body = _expense(client, seed_accounts, "5000", amount="30.00")
    r = client.post(f"/api/expenses/{first['id']}/replace", json=body)
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "101"
    body = _expense(client, seed_accounts, "120", amount="30.00")
    r = client.post(f"/api/expenses/{r.json()['id']}/replace", json=body)
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "121"


def test_a_bill_paid_by_check_moves_it_and_one_paid_another_way_does_not(
    client, seed_accounts, vendor
):
    _set(client, _bank(seed_accounts), "2000")
    _pay(client, seed_accounts, vendor, check_number="2000")
    assert _next(client, seed_accounts) == "2001"
    # a payment that names no method is a check, as the print list has it
    _pay(client, seed_accounts, vendor, check_number="2001", method=None)
    assert _next(client, seed_accounts) == "2002"
    for method in ("ach", "cash", "credit_card"):
        _pay(client, seed_accounts, vendor, check_number="7700", method=method)
    _pay(client, seed_accounts, vendor, check_number="EFT")
    _pay(client, seed_accounts, vendor)  # a check waiting to be printed
    assert _next(client, seed_accounts) == "2002"
    # a check on another account moves that account's number
    _pay(
        client,
        seed_accounts,
        vendor,
        check_number="310",
        pay_from_account_id=seed_accounts["1010"].id,
    )
    assert _next(client, seed_accounts) == "2002"
    assert _next(client, seed_accounts, "1010") == "311"


def test_numbering_a_payment_afterwards_moves_it_only_for_a_check(
    client, seed_accounts, vendor
):
    _set(client, _bank(seed_accounts), "2000")
    check = _pay(client, seed_accounts, vendor)
    online = _pay(client, seed_accounts, vendor, method="ach")
    r = client.put(
        f"/api/bill-payments/{online['id']}/number", json={"check_number": "8800"}
    )
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "2000"
    r = client.put(
        f"/api/bill-payments/{check['id']}/number", json={"check_number": "2004"}
    )
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "2005"


def test_printed_checks_move_it_past_the_highest(
    client, seed_accounts, vendor, printed
):
    bank = _bank(seed_accounts)
    _set(client, bank, "2000")
    a, b = _pay(client, seed_accounts, vendor), _pay(client, seed_accounts, vendor)
    r = client.post(
        "/api/checks/print-batch",
        json={
            "bank_account_id": bank,
            "checks": [
                {"bill_payment_id": b["id"], "check_number": "2001"},
                {"bill_payment_id": a["id"], "check_number": "2000"},
            ],
        },
    )
    assert r.status_code == 200, r.text
    listing = client.get(f"/api/checks/unprinted?bank_account_id={bank}").json()
    assert listing["next_check_number"] == "2002"


def test_a_refused_check_moves_nothing(client, seed_accounts, vendor):
    bank = _bank(seed_accounts)
    _set(client, bank, "2000")
    _entry(client, seed_accounts, "-20.00", "2000")
    client.put("/api/settings", json={"warn_duplicate_check_number": "true"})
    r = client.post(
        "/api/expenses", json=_expense(client, seed_accounts, "2000", amount="31.00")
    )
    assert r.status_code == 409, r.text
    r = client.post(
        "/api/expenses",
        json={**_expense(client, seed_accounts, "2600"), "amount": "-1"},
    )
    assert r.status_code in (400, 422), r.text
    assert _next(client, seed_accounts) == "2001"


def test_a_customers_refund_by_check_moves_it(client, seed_accounts, seed_customer):
    _set(client, _bank(seed_accounts), "2000")
    r = client.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-03-10",
            "amount": 80,
            "method": "Check",
            "check_number": "9911",  # the customer's own check number
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text
    assert _next(client, seed_accounts) == "2000"  # money in is no check of ours
    r = client.post(
        f"/api/payments/{r.json()['id']}/refund",
        json={
            "date": "2026-03-20",
            "account_id": _bank(seed_accounts),
            "amount": 80,
            "reference": "2000",
        },
    )
    assert r.status_code in (200, 201), r.text
    assert _next(client, seed_accounts) == "2001"


def test_a_journal_entry_with_a_number_does_not_move_it(client, seed_accounts):
    _set(client, _bank(seed_accounts), "2000")
    r = client.post(
        "/api/journal",
        json={
            "date": "2026-09-10",
            "description": "Bank fee",
            "reference": "4400",
            "lines": [
                {"account_id": seed_accounts["6000"].id, "debit": 12, "credit": 0},
                {"account_id": _bank(seed_accounts), "debit": 0, "credit": 12},
            ],
        },
    )
    assert r.status_code in (200, 201), r.text
    assert _next(client, seed_accounts) == "2000"


def _statement_line(db_session, feed, check_number, amount):  # noqa: F811
    bt = BankTransaction(
        bank_account_id=feed["id"],
        date=date(2026, 9, 10),
        amount=Decimal(amount),
        payee=f"CHECK {check_number}",
        description="",
        check_number=check_number,
        import_id=f"T-{check_number}-{amount}",
        import_source="ofx",
        match_status="unmatched",
    )
    db_session.add(bt)
    db_session.commit()
    return bt.id


def test_a_line_from_the_bank_never_moves_it(
    client, db_session, seed_accounts, feed, vendor  # noqa: F811
):
    bank = _bank(seed_accounts)
    _set(client, bank, "2000")
    # matched to a check already in the books: nothing changes
    _save_expense(client, seed_accounts, "2000")
    assert _next(client, seed_accounts) == "2001"
    matched = _statement_line(db_session, feed, "2000", "-25.00")
    r = client.post(f"/api/banking/accounts/{feed['id']}/feed/auto-match")
    assert r.status_code == 200 and r.json()["matched"] == 1, r.text
    assert _next(client, seed_accounts) == "2001"
    # added to the books from the line
    added = _statement_line(db_session, feed, "3000", "-61.00")
    r = client.post(
        f"/api/banking/transactions/{added}/add",
        json={"category_account_id": seed_accounts["6000"].id},
    )
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "2001"
    # paid against a bill from the line
    bill = _bill(client, seed_accounts, vendor, 75.0)
    paid = _statement_line(db_session, feed, "3001", "-75.00")
    r = client.post(
        f"/api/banking/transactions/{paid}/pay-bills",
        json={
            "vendor_id": vendor["id"],
            "allocations": [{"bill_id": bill["id"], "amount": 75.0}],
        },
    )
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "2001"
    assert matched != added != paid


# --------------------------------------------------------------------------
# A late check, a void, a delete
# --------------------------------------------------------------------------


def test_an_old_check_entered_late_leaves_it(client, seed_accounts, vendor):
    _set(client, _bank(seed_accounts), "2000")
    _entry(client, seed_accounts, "-20.00", "1500")
    _save_expense(client, seed_accounts, "1999")
    _pay(client, seed_accounts, vendor, check_number="12")
    assert _next(client, seed_accounts) == "2000"


def test_a_void_does_not_move_it_back(client, seed_accounts, vendor):
    _set(client, _bank(seed_accounts), "2000")
    entry = _entry(client, seed_accounts, "-20.00", "2000")
    expense = _save_expense(client, seed_accounts, "2001")
    payment = _pay(client, seed_accounts, vendor, check_number="2002")
    assert _next(client, seed_accounts) == "2003"
    for url in (
        f"/api/banking/entries/{entry['id']}/void",
        f"/api/expenses/{expense['id']}/void",
        f"/api/bill-payments/{payment['id']}/void",
    ):
        r = client.post(url)
        assert r.status_code == 200, (url, r.text)
    assert _next(client, seed_accounts) == "2003"


def test_taking_the_number_off_a_check_does_not_move_it_back(
    client, seed_accounts, vendor
):
    """No check is deleted outright (each is voided); the nearest thing is
    a number taken off again."""
    _set(client, _bank(seed_accounts), "2000")
    payment = _pay(client, seed_accounts, vendor, check_number="2000")
    entry = _entry(client, seed_accounts, "-20.00", "2001")
    r = client.put(
        f"/api/bill-payments/{payment['id']}/number", json={"check_number": None}
    )
    assert r.status_code == 200, r.text
    r = client.put(f"/api/banking/entries/{entry['id']}", json={"check_number": None})
    assert r.status_code == 200, r.text
    assert _next(client, seed_accounts) == "2002"


def test_a_company_started_from_this_one_does_not_take_its_number():
    from app.services.company_template import COPIED_TABLES

    accounts = COPIED_TABLES["accounts"]
    assert "next_check_number" in accounts.fresh
    assert "next_check_number" not in accounts.columns


# --------------------------------------------------------------------------
# Two people at the same moment
# --------------------------------------------------------------------------


def test_two_checks_saved_at_once_both_count(tmp_path):
    """Each save holds the account while it moves the number, so the second
    waits and reads what the first left: the higher number always wins,
    whichever commits last."""
    import app.database as db_module
    from app.database import Base

    engine = sa.create_engine(
        f"sqlite:///{tmp_path / 'books.db'}",
        connect_args={"check_same_thread": False},
    )
    db_module.enable_sqlite_tuning(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.add(
            Account(
                id=1,
                name="Checking",
                account_type=AccountType.ASSET,
                bank_kind="bank",
                next_check_number=2000,
            )
        )
        db.commit()
    errors = []

    def save(number, hold):
        try:
            with Session() as db:
                check_numbers.check_written(db, 1, number)
                time.sleep(hold)  # the rest of the save
                db.commit()
        except Exception as exc:  # the test's own report
            errors.append(exc)

    first = threading.Thread(target=save, args=("2005", 0.4))
    second = threading.Thread(target=save, args=("2003", 0))
    first.start()
    time.sleep(0.1)
    second.start()
    first.join(30)
    second.join(30)
    with Session() as db:
        kept = db.get(Account, 1).next_check_number
    engine.dispose()
    assert not errors, errors
    assert kept == 2006


# --- reading never fails because the number could not be kept ----------------


def test_a_read_that_cannot_keep_the_number_still_answers(
    client, db_session, seed_accounts, monkeypatch
):
    """The file is busy with someone's long save: the account's form and the
    list of checks to print still open, with the number the old rule gives,
    and nothing is kept until a later asking."""
    from sqlalchemy.exc import OperationalError

    from app.services import check_numbers

    bank = _bank(seed_accounts)
    _entry(client, seed_accounts, "-50.00", "1040")
    _forget(db_session, bank)

    def busy(db, account_id):
        raise OperationalError("UPDATE accounts", {}, Exception("database is locked"))

    monkeypatch.setattr(check_numbers, "next_check_number", busy)
    r = client.get(f"/api/checks/unprinted?bank_account_id={bank}")
    assert r.status_code == 200, r.text
    assert r.json()["next_check_number"] == "1041"
    r = client.get(f"/api/accounts/{bank}")
    assert r.status_code == 200, r.text
    assert r.json()["next_check_number"] is None
    assert _kept(db_session, bank) is None

    monkeypatch.undo()
    assert _next(client, seed_accounts) == "1041"
    assert _kept(db_session, bank) == 1041


def test_the_account_is_held_without_waiting_for_its_own_lines():
    """On PostgreSQL the lock is FOR NO KEY UPDATE: a save's own lines point
    at the bank account and hold its key, and a plain FOR UPDATE by two
    saves at once would have each wait for the other."""
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.orm import Query

    from app.models.accounts import Account as A

    q = Query(A).filter(A.id == 1).with_for_update(key_share=True)
    assert "FOR NO KEY UPDATE" in str(q.statement.compile(dialect=postgresql.dialect()))
    import inspect

    from app.services import check_numbers

    assert "with_for_update(key_share=True)" in inspect.getsource(check_numbers._held)
