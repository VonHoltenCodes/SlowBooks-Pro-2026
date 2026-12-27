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
        "self_performed",
        "cost_type",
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


# ── 3. two new ways: self-performed costs, and costs weighted by type ────

TYPE_WEIGHTS = {
    "labor": 100,
    "equipment": 100,
    "material": 35,
    "other": 50,
    "subcontract": 10,
}


def _three_jobs(client, customer_id, db_session):
    """July costs by type:

        Alder  labor 4,000  material 2,000  subcontract 10,000
        Birch  labor 2,000  equipment 1,000  subcontract 1,000
        Cedar  material 3,000  other 1,000

    Birch's subcontract cost is a journal line on Subcontractor Costs with
    no cost type or code: it reads as Subcontract by its account (#1501)."""
    from datetime import date
    from decimal import Decimal

    from app.models.accounts import Account
    from app.services.accounting import create_journal_entry

    _setup(client)
    a = _job(client, customer_id, name="Alder")["id"]
    b = _job(client, customer_id, name="Birch")["id"]
    c = _job(client, customer_id, name="Cedar")["id"]
    for job, amount, ctype in (
        (a, 4000, "labor"),
        (a, 2000, "material"),
        (a, 10000, "subcontract"),
        (b, 2000, "labor"),
        (b, 1000, "equipment"),
        (c, 3000, "material"),
        (c, 1000, "other"),
    ):
        _cost(client, job, amount, ctype)
    subs = db_session.query(Account).filter(Account.name == "Subcontractor Costs").one()
    cash = db_session.query(Account).filter(Account.account_number == "1000").one()
    create_journal_entry(
        db_session,
        date(2026, 7, 20),
        "sub's invoice, entered by hand",
        [
            {"account_id": subs.id, "debit": Decimal("1000"), "job_id": b},
            {"account_id": cash.id, "credit": Decimal("1000")},
        ],
    )
    db_session.commit()
    return a, b, c


def test_self_performed_costs_leave_out_subcontract(
    client, seed_accounts, seed_customer, db_session
):
    a, b, c = _three_jobs(client, seed_customer.id, db_session)
    # 6,000 / 3,000 / 4,000 of 13,000: 461.54, 230.77 and 307.69, the last
    # (lightest) job taking the rounding
    shares, jc = _allocate(client, 1000, "self_performed")
    assert shares == {a: 461.54, b: 230.77, c: 307.69}
    assert round(sum(shares.values()), 2) == 1000.0
    basis = (
        "Allocated by self-performed costs from 2026-07-01 to 2026-07-31 "
        "(Subcontract left out)"
    )
    assert jc["memo"] == basis
    assert {ln["description"] for ln in jc["lines"]} == {basis}
    # by costs, the subcontract-heavy job takes far more: 16,000 / 4,000 / 4,000
    by_costs, _ = _allocate(client, 1000, "costs")
    assert by_costs == {a: 666.67, b: 166.67, c: 166.66}


def test_self_performed_costs_can_leave_out_material_too(
    client, seed_accounts, seed_customer, db_session
):
    a, b, c = _three_jobs(client, seed_customer.id, db_session)
    # 4,000 / 3,000 / 1,000 of 8,000
    shares, jc = _allocate(
        client, 1000, "self_performed", leave_out_material=True, memo="July shop"
    )
    assert shares == {a: 500.0, b: 375.0, c: 125.0}
    # a typed memo stays the entry's; the lines say how it was figured
    assert jc["memo"] == "July shop"
    assert {ln["description"] for ln in jc["lines"]} == {
        "Allocated by self-performed costs from 2026-07-01 to 2026-07-31 "
        "(Subcontract and Material left out)"
    }


def test_costs_weighted_by_cost_type(client, seed_accounts, seed_customer, db_session):
    a, b, c = _three_jobs(client, seed_customer.id, db_session)
    # Alder 4,000 + 35% of 2,000 + 10% of 10,000 = 5,700
    # Birch 2,000 + 1,000 + 10% of 1,000           = 3,100
    # Cedar 35% of 3,000 + 50% of 1,000              = 1,550   (of 10,350)
    shares, jc = _allocate(client, 1000, "cost_type", type_weights=TYPE_WEIGHTS)
    assert shares == {a: 550.72, b: 299.52, c: 149.76}
    assert round(sum(shares.values()), 2) == 1000.0
    basis = (
        "Allocated by costs weighted by cost type from 2026-07-01 to "
        "2026-07-31: Labor 100%, Material 35%, Subcontract 10%, Equipment "
        "100%, Other 50%"
    )
    assert jc["memo"] == basis
    assert {ln["description"] for ln in jc["lines"]} == {basis}


def test_a_cost_type_left_out_of_the_weights_counts_in_full(
    client, seed_accounts, seed_customer, db_session
):
    a, b, c = _three_jobs(client, seed_customer.id, db_session)
    # only Subcontract named, at 0: the same as self-performed costs
    shares, jc = _allocate(client, 1000, "cost_type", type_weights={"subcontract": 0})
    assert shares == {a: 461.54, b: 230.77, c: 307.69}
    assert "Labor 100%, Material 100%, Subcontract 0%" in jc["memo"]


def test_the_existing_ways_are_unchanged_by_the_weights(
    client, seed_accounts, seed_customer, db_session
):
    """Cost-type weights sent with another way are not used by it."""
    a, b, c = _three_jobs(client, seed_customer.id, db_session)
    shares, jc = _allocate(client, 1000, "costs", type_weights={"subcontract": 0})
    assert shares == {a: 666.67, b: 166.67, c: 166.66}
    assert jc["memo"] == "Allocation by costs"
    assert {ln["description"] for ln in jc["lines"]} == {"Allocated by costs"}


def _refused(client, **extra):
    body = {
        "date": "2026-07-31",
        "amount": 1000,
        "cost_type": "other",
        **JULY,
        **extra,
    }
    r = client.post("/api/job-costs/allocate", json=body)
    assert r.status_code == 422, r.text
    return r.json()["detail"]


def test_cost_type_weights_are_percents_from_0_to_100_not_all_zero(
    client, seed_accounts, seed_customer, db_session
):
    from app.models.job_costing import JobCost

    _three_jobs(client, seed_customer.id, db_session)
    before = db_session.query(JobCost).count()
    assert _refused(client, method="cost_type", type_weights={"material": 150}) == (
        "Material's weight is 150%: a cost type's weight is a percent from 0 to 100."
    )
    assert _refused(client, method="cost_type", type_weights={"labor": -5}) == (
        "Labor's weight is -5%: a cost type's weight is a percent from 0 to 100."
    )
    assert _refused(
        client, method="cost_type", type_weights={k: 0 for k in TYPE_WEIGHTS}
    ) == (
        "Every cost type's weight is 0%, so no cost would count. Give at least "
        "one cost type a weight above 0."
    )
    assert _refused(client, method="cost_type", type_weights={"permits": 50}) == (
        "permits is not a cost type. The cost types are labor, material, "
        "subcontract, equipment, other."
    )
    db_session.expire_all()
    assert db_session.query(JobCost).count() == before


def test_a_zero_base_is_refused_in_a_sentence(
    client, seed_accounts, seed_customer, db_session
):
    """Jobs with only subcontract cost have no self-performed cost: nothing
    to divide by, so the allocation is refused and nothing posts."""
    from app.models.job_costing import JobCost

    _setup(client)
    a = _job(client, seed_customer.id, name="Alder")["id"]
    b = _job(client, seed_customer.id, name="Birch")["id"]
    _cost(client, a, 5000, "subcontract")
    _cost(client, b, 2000, "subcontract")
    before = db_session.query(JobCost).count()
    assert _refused(client, method="self_performed") == (
        "None of the chosen jobs has self-performed costs (costs other than "
        "subcontract) from 2026-07-01 to 2026-07-31, so there is nothing to "
        "spread the amount by. Pick another way to spread it, or another period."
    )
    assert _refused(
        client, method="cost_type", type_weights={"subcontract": 0, "material": 50}
    ) == (
        "None of the chosen jobs has costs on a cost type weighted above 0% from "
        "2026-07-01 to 2026-07-31, so there is nothing to spread the amount by. "
        "Pick another way to spread it, or another period."
    )
    db_session.expire_all()
    assert db_session.query(JobCost).count() == before


def test_the_preview_shows_the_new_ways_beside_the_others(
    client, seed_accounts, seed_customer, db_session
):
    a, b, c = _three_jobs(client, seed_customer.id, db_session)
    before = _rows(db_session)
    body, by = _preview(
        client,
        1000,
        type_weights=[f"{k}:{v}" for k, v in TYPE_WEIGHTS.items()],
        leave_out_material="true",
    )
    assert [m["method"] for m in body["methods"]] == [
        "hours",
        "revenue",
        "costs",
        "self_performed",
        "cost_type",
        "equal",
        "percent",
    ]
    assert _shares(by["self_performed"]) == {a: 500.0, b: 375.0, c: 125.0}
    assert _shares(by["cost_type"]) == {a: 550.72, b: 299.52, c: 149.76}
    assert {s["job_id"]: float(s["base"]) for s in by["cost_type"]["shares"]} == {
        a: 5700.0,
        b: 3100.0,
        c: 1550.0,
    }
    assert by["self_performed"]["basis"] == (
        "Allocated by self-performed costs from 2026-07-01 to 2026-07-31 "
        "(Subcontract and Material left out)"
    )
    assert by["costs"]["basis"] is None
    # what the preview shows is what posts
    posted, _ = _allocate(client, 1000, "cost_type", type_weights=TYPE_WEIGHTS)
    assert posted == _shares(by["cost_type"])
    # weights that cannot be used: the cost-type column says why, the rest show
    db_session.expire_all()
    before = _rows(db_session)
    _, by = _preview(client, 1000, type_weights=["material:150"])
    assert by["cost_type"]["shares"] == []
    assert by["cost_type"]["refusal"] == (
        "Material's weight is 150%: a cost type's weight is a percent from 0 to 100."
    )
    assert _shares(by["equal"]) == {a: 333.33, b: 333.33, c: 333.34}
    db_session.expire_all()
    assert _rows(db_session) == before


def test_self_performed_with_no_subcontract_is_the_same_as_costs(
    client, seed_accounts, seed_customer
):
    a, b = _two_jobs(client, seed_customer.id)
    _, by = _preview(client, 1000)
    assert (
        _shares(by["self_performed"])
        == _shares(by["costs"])
        == {
            a: 750.0,
            b: 250.0,
        }
    )


# ── round 15: an allocation with no memo says its way in words ───────────


def test_an_allocation_with_no_memo_names_its_way_in_words(
    client, seed_accounts, seed_customer
):
    """The way the form calls "Weights below" was "Allocation by percent"
    in the list, and an equal one "Allocation by equal"."""
    a, b = _two_jobs(client, seed_customer.id)
    _, jc = _allocate(
        client,
        1000,
        "percent",
        targets=[{"job_id": a, "weight": 3}, {"job_id": b, "weight": 1}],
    )
    assert jc["memo"] == "Allocation by the weights given"
    assert {ln["description"] for ln in jc["lines"]} == {
        "Allocated by the weights given"
    }
    _, jc = _allocate(client, 1000, "equal")
    assert jc["memo"] == "Allocation in equal shares"
    assert {ln["description"] for ln in jc["lines"]} == {"Allocated in equal shares"}
    # a memo typed is the entry's own
    _, jc = _allocate(client, 1000, "equal", memo="July shop rent")
    assert jc["memo"] == "July shop rent"
    assert {ln["description"] for ln in jc["lines"]} == {"July shop rent"}
