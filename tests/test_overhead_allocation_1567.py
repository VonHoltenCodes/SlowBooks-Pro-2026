"""Overhead allocation across jobs (#1567).

1. Allocating by costs leaves out the job-cost lines earlier allocations put
   on the jobs, so a second run over the same dates weighs each job by its
   own cost and not by overhead already given to it.
"""

from tests.test_job_costing import _job, _setup

JULY = {"start_date": "2026-07-01", "end_date": "2026-07-31"}


def _cost(client, job_id, amount, cost_type="material", when="2026-07-10"):
    r = client.post(
        "/api/job-costs",
        json={
            "date": when,
            "job_id": job_id,
            "memo": f"{cost_type} cost",
            "lines": [{"cost_type": cost_type, "quantity": 1, "rate": amount}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _allocate(client, amount, method, **extra):
    body = {
        "date": "2026-07-31",
        "amount": amount,
        "method": method,
        "cost_type": "other",
        **JULY,
        **extra,
    }
    r = client.post("/api/job-costs/allocate", json=body)
    assert r.status_code == 201, r.text
    return {ln["job_id"]: float(ln["amount"]) for ln in r.json()["lines"]}, r.json()


def _two_jobs(client, customer_id):
    _setup(client)
    a = _job(client, customer_id, name="Alder")["id"]
    b = _job(client, customer_id, name="Birch")["id"]
    _cost(client, a, 3000)
    _cost(client, b, 1000)
    return a, b


# ── 1. the bug: an allocation's own lines are no part of the cost base ────


def test_allocating_by_costs_leaves_out_what_earlier_allocations_put_on_the_jobs(
    client, seed_accounts, seed_customer
):
    a, b = _two_jobs(client, seed_customer.id)
    # the first run spreads $1,000 equally: $500 on each job
    first, _ = _allocate(client, 1000, "equal")
    assert first == {a: 500.0, b: 500.0}
    # by costs, the jobs' own July cost is $3,000 and $1,000: 3 to 1. Counting
    # the equal run's $500 each (3,500 to 1,500) would give $700 / $300.
    shares, _ = _allocate(client, 1000, "costs")
    assert shares == {a: 750.0, b: 250.0}
    # and a third run by costs still reads 3 to 1, the second run left out too
    again, _ = _allocate(client, 1000, "costs")
    assert again == {a: 750.0, b: 250.0}


def test_a_voided_allocation_and_its_void_are_both_left_out(
    client, seed_accounts, seed_customer
):
    a, b = _two_jobs(client, seed_customer.id)
    _, jc = _allocate(client, 1000, "equal")
    assert client.post(f"/api/job-costs/{jc['id']}/void").status_code == 200
    shares, _ = _allocate(client, 1000, "costs")
    assert shares == {a: 750.0, b: 250.0}


def test_an_accrued_allocation_and_its_reversal_are_both_left_out(
    client, seed_accounts, seed_customer, db_session
):
    """An allocation offset to 2010 reverses itself (#897): the reversal
    carries the jobs too, and is no more the jobs' own cost than the
    allocation it undoes."""
    from datetime import date

    from app.services import accrued_job_costs

    a, b = _two_jobs(client, seed_customer.id)
    _, jc = _allocate(
        client,
        1000,
        "equal",
        date="2026-07-15",
        accrue=True,
        reverses_on="2026-07-20",
    )
    done = accrued_job_costs.reverse_due_accruals(db_session, date(2026, 7, 31))
    assert done["reversed"] == [jc["number"]]
    shares, _ = _allocate(client, 1000, "costs")
    assert shares == {a: 750.0, b: 250.0}


def test_the_overhead_account_an_allocation_credits_is_on_no_job(
    client, seed_accounts, seed_customer, db_session
):
    """The offset side of an allocation (the overhead or applied-overhead
    account) is posted with no job, so it never lands in any job's base."""
    from app.models.transactions import Transaction, TransactionLine

    _two_jobs(client, seed_customer.id)
    _, jc = _allocate(client, 1000, "equal")
    txn = db_session.get(Transaction, jc["transaction_id"])
    assert txn.job_id is None
    credits = (
        db_session.query(TransactionLine)
        .filter(TransactionLine.transaction_id == txn.id, TransactionLine.credit > 0)
        .all()
    )
    assert credits and all(ln.job_id is None for ln in credits)


def test_a_cost_posted_by_a_journal_with_no_source_still_counts(
    client, seed_accounts, seed_customer, db_session
):
    """The allocation filter reads a journal's missing source as nothing,
    so a plain journal entry's cost on a job stays in the base."""
    from datetime import date
    from decimal import Decimal

    from app.models.accounts import Account
    from app.services.accounting import create_journal_entry

    a, b = _two_jobs(client, seed_customer.id)
    cogs = db_session.query(Account).filter(Account.account_number == "5100").one()
    cash = db_session.query(Account).filter(Account.account_number == "1000").one()
    create_journal_entry(
        db_session,
        date(2026, 7, 12),
        "hand-entered cost",
        [
            {"account_id": cogs.id, "debit": Decimal("2000"), "job_id": b},
            {"account_id": cash.id, "credit": Decimal("2000")},
        ],
    )
    db_session.commit()
    # 3,000 to 1,000 + 2,000: 1 to 1
    shares, _ = _allocate(client, 1000, "costs")
    assert shares == {a: 500.0, b: 500.0}
