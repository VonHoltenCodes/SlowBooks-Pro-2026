"""A Job Cost Entry posts its entry in the company's own words: on a
nonprofit the register reads "Grant cost JC-… - <grant>" (the dictionary's
Job Cost Entry is a Grant Cost Entry), a line with no description of its own
reads "Grant cost", and an accrual's reversal reads "Reversal of accrued
grant cost JC-…". A business and a construction company post exactly what
they always did. The grant's own name is never reworded, and an entry
already posted keeps the words it was posted with."""

from datetime import date
from decimal import Decimal

import pytest

from app.models.contacts import Customer
from app.models.jobs import Job
from app.models.transactions import Transaction
from app.services import accrued_job_costs
from app.services.terminology import NONPROFIT

ON = date(2026, 10, 30)


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _company(client, db_session, mode):
    _ok(client.put("/api/settings", json={"company_type": mode}))
    if mode == "nonprofit":
        client.post("/api/nonprofit/setup-accounts")
    if mode == "construction":
        _ok(client.post("/api/construction/setup"))
    donor = Customer(name="Riverside Fund", is_active=True)
    db_session.add(donor)
    db_session.flush()
    # a name holding the word itself, to show a name is never reworded
    row = Job(customer_id=donor.id, name="Job Training Program", status="in_progress")
    db_session.add(row)
    db_session.commit()
    return row.id


def _post(client, job_id, debit, credit=None, accrue=False):
    lines = [
        {"description": "Tutor stipend", "quantity": 1, "rate": 300},
        {"quantity": 1, "rate": 200},  # no description of its own
    ]
    for ln in lines:
        ln["debit_account_id"] = debit
        if accrue:
            ln["accrue"] = True
        else:
            ln["credit_account_id"] = credit
    return _ok(
        client.post(
            "/api/job-costs",
            json={"date": ON.isoformat(), "job_id": job_id, "lines": lines},
        )
    )


def _entry(db_session, txn_id):
    db_session.expire_all()
    txn = db_session.get(Transaction, txn_id)
    return txn.description, sorted(ln.description for ln in txn.lines)


def test_the_dictionary_names_a_job_cost_entry_a_grant_cost_entry():
    assert NONPROFIT["Job Cost Entry"] == "Grant Cost Entry"


WORDS = {
    "nonprofit": "Grant cost",
    "business": "Job cost",
    "construction": "Job cost",
}


@pytest.mark.parametrize("mode", list(WORDS))
def test_a_job_cost_entry_posts_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    job_id = _company(client, db_session, mode)
    a = {n: acct.id for n, acct in seed_accounts.items()}
    jc = _post(client, job_id, a["5300"], a["1000"])
    word = WORDS[mode]
    memo, lines = _entry(db_session, jc["transaction_id"])
    assert memo == f"{word} {jc['number']} - Riverside Fund: Job Training Program"
    assert lines == sorted(
        [
            "Tutor stipend",
            "Offset: Tutor stipend",
            word,
            f"Offset: {word}",
        ]
    )

    # an entry already posted keeps the words it was posted with
    if mode == "business":
        _ok(client.put("/api/settings", json={"company_type": "nonprofit"}))
        assert _entry(db_session, jc["transaction_id"])[0] == memo


@pytest.mark.parametrize("mode", list(WORDS))
def test_an_accruals_reversal_posts_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    job_id = _company(client, db_session, mode)
    a = {n: acct.id for n, acct in seed_accounts.items()}
    jc = _post(client, job_id, a["5300"], accrue=True)
    done = accrued_job_costs.reverse_due_accruals(db_session, date(2026, 11, 1))
    assert done["reversed"] == [jc["number"]]
    db_session.expire_all()
    rev = (
        db_session.query(Transaction)
        .filter(Transaction.source_type == accrued_job_costs.REVERSAL_SOURCE)
        .one()
    )
    word = WORDS[mode]
    assert rev.description == (
        f"Reversal of accrued {word.split()[0].lower()} cost {jc['number']}"
        " - Riverside Fund: Job Training Program"
    )
    assert sorted(ln.description for ln in rev.lines) == sorted(
        ["Accrual reversed: Tutor stipend"] * 2 + [f"Accrual reversed: {word}"] * 2
    )
    assert Decimal(str(sum(ln.debit for ln in rev.lines))) == Decimal("500")
