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


# ── 2. the preview: every method side by side, nothing written ───────────


def _preview(client, amount, **params):
    r = client.get(
        "/api/job-costs/allocation-preview",
        params={"amount": amount, **JULY, **params},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    return body, {m["method"]: m for m in body["methods"]}


def _shares(method):
    return {s["job_id"]: float(s["share"]) for s in method["shares"]}


def _rows(db):
    from app.models.audit import AuditLog
    from app.models.job_costing import CostType, JobCost, JobCostLine
    from app.models.transactions import Transaction, TransactionLine

    return {
        m.__name__: db.query(m).count()
        for m in (
            AuditLog,
            CostType,
            JobCost,
            JobCostLine,
            Transaction,
            TransactionLine,
        )
    }


def test_the_preview_shows_every_method_side_by_side(
    client, seed_accounts, seed_customer
):
    a, b = _two_jobs(client, seed_customer.id)
    body, by = _preview(client, 1000, weights=[f"{a}:1", f"{b}:4"])
    assert [m["method"] for m in body["methods"]] == [
        "hours",
        "revenue",
        "costs",
        "equal",
        "percent",
    ]
    assert {j["job_id"] for j in body["jobs"]} == {a, b}
    assert _shares(by["costs"]) == {a: 750.0, b: 250.0}
    assert {s["job_id"]: float(s["base"]) for s in by["costs"]["shares"]} == {
        a: 3000.0,
        b: 1000.0,
    }
    assert _shares(by["equal"]) == {a: 500.0, b: 500.0}
    assert _shares(by["percent"]) == {a: 200.0, b: 800.0}
    # a method with nothing to spread by says so in a sentence, and no shares
    assert by["hours"]["shares"] == [] and by["revenue"]["shares"] == []
    assert by["hours"]["refusal"] == (
        "None of the chosen jobs has labor hours from 2026-07-01 to 2026-07-31, "
        "so there is nothing to spread the amount by. Pick another way to "
        "spread it, or another period."
    )
    for m in body["methods"]:
        if m["shares"]:
            assert float(m["total"]) == 1000.0 and m["refusal"] is None


def test_the_preview_is_what_the_allocation_posts_to_the_cent(
    client, seed_accounts, seed_customer
):
    """$100.01 over three jobs of equal cost: 33.34, 33.34 and 33.33, the
    last taking what rounding leaves, exactly as the allocation posts it."""
    _setup(client)
    ids = [_job(client, seed_customer.id, name=n)["id"] for n in ("C1", "C2", "C3")]
    for j in ids:
        _cost(client, j, 100)
    _, by = _preview(client, "100.01", job_ids=ids)
    previewed = [(s["job_id"], float(s["share"])) for s in by["costs"]["shares"]]
    assert sum(sh for _j, sh in previewed) == 100.01
    posted, _ = _allocate(
        client, "100.01", "costs", targets=[{"job_id": j} for j in ids]
    )
    assert dict(previewed) == posted
    assert sorted(posted.values()) == [33.33, 33.34, 33.34]


def test_the_preview_writes_nothing(client, seed_accounts, seed_customer, db_session):
    a, b = _two_jobs(client, seed_customer.id)
    _allocate(client, 1000, "equal")
    before = _rows(db_session)
    _preview(client, 1000, weights=[f"{a}:1", f"{b}:4"])
    _preview(client, 5, job_ids=[a])
    db_session.expire_all()
    assert _rows(db_session) == before


def test_the_preview_refuses_what_it_cannot_read(client, seed_accounts, seed_customer):
    a, _b = _two_jobs(client, seed_customer.id)
    url = "/api/job-costs/allocation-preview"
    r = client.get(url, params={"amount": "10.005"})
    assert r.status_code == 422
    assert (
        r.json()["detail"] == "An amount to allocate is in whole cents; 10.005 isn't."
    )
    r = client.get(url, params={"amount": 0})
    assert r.status_code == 422
    r = client.get(url, params={"amount": 10, "weights": f"{a}=5"})
    assert r.status_code == 422
    assert r.json()["detail"] == (
        f"{a}=5 is not a weight: write each as job id:weight, such as 12:50."
    )
    r = client.get(url, params={"amount": 10, "method": "costs"})
    assert r.status_code == 422  # not a filter here


def test_a_read_only_sign_in_previews_but_does_not_post(
    client, seed_accounts, seed_customer, db_session
):
    import secrets

    from app.models.users import ROLE_READONLY, User
    from app.services import auth as auth_service

    a, b = _two_jobs(client, seed_customer.id)
    password = secrets.token_urlsafe(16)
    db_session.add(
        User(
            username="reviewer",
            display_name="Reviewer",
            password_hash=auth_service.hash_password(password),
            role=ROLE_READONLY,
            is_active=True,
        )
    )
    db_session.commit()
    client.post("/api/auth/logout")
    r = client.post(
        "/api/auth/login", json={"username": "reviewer", "password": password}
    )
    assert r.status_code == 200, r.text
    _, by = _preview(client, 1000)
    assert _shares(by["costs"]) == {a: 750.0, b: 250.0}
    r = client.post(
        "/api/job-costs/allocate",
        json={"date": "2026-07-31", "amount": 1000, "method": "costs", **JULY},
    )
    assert r.status_code == 403
