"""A gift that went back to the donor comes off the giving statement (#1979).

A gift entered on the bank register and later charged back, entered as a
line below zero on the same income account naming the donor, stayed on the
year-end giving statement in full, while Contributions by Donor took it
off. The statement now counts that line below zero, so the two agree and
the deductible total is what the organization kept. An acknowledgment
letter is still never written for such a line. Every name and number here
is made up."""

from decimal import Decimal as D

import pytest

from app.models.transactions import TransactionLine
from app.routes.donors import _donors_with_gifts
from app.services.donor_documents import NotAGift, collect_gifts, load_gift
from tests.test_donor_documents import _nonprofit
from tests.test_income_by_customer_deposits_new272 import _customer, _ids

YEAR = {"start_date": "2026-01-01", "end_date": "2026-12-31", "basis": "cash"}


def _entry(client, bank, when, amount, splits):
    r = client.post(
        "/api/banking/transactions",
        json={
            "account_id": bank,
            "date": when,
            "amount": amount,
            "payee": "Online giving",
            "splits": splits,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _by_donor(client, name):
    r = client.get("/api/reports/income-by-customer", params=YEAR)
    assert r.status_code == 200, r.text
    rows = {i["customer_name"]: i["total_sales"] for i in r.json()["items"]}
    return rows.get(name, 0)


def _split(income, amount, donor=None):
    line = {"category_account_id": income, "amount": amount}
    if donor:
        line["customer_id"] = donor
    return line


def test_a_gift_charged_back_in_full(client, db_session, seed_accounts):
    _nonprofit(client)
    bank, income = _ids(db_session)
    donor = _customer(db_session, "Dana Example")
    _entry(
        client,
        bank,
        "2026-03-05",
        "150.00",
        [_split(income, "100.00", donor), _split(income, "50.00")],
    )
    before = collect_gifts(db_session, donor, 2026)
    assert before["totals"]["amount"] == D("100.00")

    _entry(client, bank, "2026-03-19", "-100.00", [_split(income, "-100.00", donor)])
    db_session.expire_all()
    gifts = collect_gifts(db_session, donor, 2026)
    assert [g["amount"] for g in gifts["cash"]] == [D("100.00"), D("-100.00")]
    assert [g["deductible"] for g in gifts["cash"]] == [D("100.00"), D("-100.00")]
    assert gifts["totals"] == {
        "amount": D("0.00"),
        "fair_value": D("0.00"),
        "deductible": D("0.00"),
    }
    # the statement and Contributions by Donor agree
    assert _by_donor(client, "Dana Example") == 0
    # a donor whose gifts all went back is not in the year's batch
    assert _donors_with_gifts(db_session, 2026) == []


def test_a_chargeback_on_a_net_payout_takes_off_part(client, db_session, seed_accounts):
    _nonprofit(client)
    bank, income = _ids(db_session)
    ann = _customer(db_session, "Ann Example")
    ben = _customer(db_session, "Ben Example")
    _entry(client, bank, "2026-06-01", "240.00", [_split(income, "240.00", ben)])
    # the processor's payout: Ann's new gift less Ben's chargeback
    _entry(
        client,
        bank,
        "2026-06-15",
        "190.00",
        [_split(income, "250.00", ann), _split(income, "-60.00", ben)],
    )
    db_session.expire_all()
    assert collect_gifts(db_session, ann, 2026)["totals"]["deductible"] == D("250.00")
    bens = collect_gifts(db_session, ben, 2026)
    assert bens["totals"]["amount"] == D("180.00")
    assert bens["totals"]["deductible"] == D("180.00")
    assert _by_donor(client, "Ben Example") == 180.00
    assert _by_donor(client, "Ann Example") == 250.00
    names = [c.name for c in _donors_with_gifts(db_session, 2026)]
    assert names == ["Ann Example", "Ben Example"]


def test_no_acknowledgment_is_written_for_money_that_went_back(
    client, db_session, seed_accounts
):
    _nonprofit(client)
    bank, income = _ids(db_session)
    donor = _customer(db_session, "Dana Example")
    _entry(client, bank, "2026-03-19", "-100.00", [_split(income, "-100.00", donor)])
    line = (
        db_session.query(TransactionLine)
        .filter(TransactionLine.customer_id == donor)
        .one()
    )
    with pytest.raises(NotAGift):
        load_gift(db_session, "bank-entry", line.id)
    # on its own in a year it is still on that donor's statement, below zero
    gifts = collect_gifts(db_session, donor, 2026)
    assert gifts["totals"]["deductible"] == D("-100.00")
    assert _donors_with_gifts(db_session, 2026) == []
