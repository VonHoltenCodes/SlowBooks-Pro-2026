"""The rest of the "job" words a nonprofit reads, in its own words: the
accrual account SlowBooks Pro makes for it, the refusals its grant screens
can bring up, and the grant reports and Cost Detail it saves as PDF or CSV.
A business reads, posts and saves exactly what it did before, and an
account already in a chart keeps the name it has."""

import csv
import io
from datetime import date

import pytest

from app.models.accounts import Account
from app.models.contacts import Customer
from app.models.jobs import Job
from app.services import accrued_job_costs
from app.services.books_check import books_check

ON = date(2026, 10, 30)


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _company(client, db_session, mode):
    _ok(client.put("/api/settings", json={"company_type": mode}))
    if mode == "nonprofit":
        client.post("/api/nonprofit/setup-accounts")
    donor = Customer(name="Riverside Fund", is_active=True)
    db_session.add(donor)
    db_session.flush()
    row = Job(customer_id=donor.id, name="Literacy", status="in_progress")
    db_session.add(row)
    db_session.commit()
    return row.id


def _drop_2010(db_session):
    db_session.query(Account).filter(Account.account_number == "2010").delete()
    db_session.commit()


def _accrue(client, job_id, debit):
    return _ok(
        client.post(
            "/api/job-costs",
            json={
                "date": ON.isoformat(),
                "job_id": job_id,
                "lines": [
                    {
                        "description": "Tutor stipend",
                        "quantity": 1,
                        "rate": 300,
                        "debit_account_id": debit,
                        "accrue": True,
                    }
                ],
            },
        )
    )


def _account_2010(db_session):
    db_session.expire_all()
    return db_session.query(Account).filter(Account.account_number == "2010").one()


# --- 2010: made under the nonprofit's name, never renamed -------------------

MADE_AS = {"nonprofit": "Accrued Grant Costs", "business": "Accrued Job Costs"}


@pytest.mark.parametrize("mode", list(MADE_AS))
def test_the_first_accrual_makes_2010_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    debit = seed_accounts["5300"].id
    job_id = _company(client, db_session, mode)
    _drop_2010(db_session)
    jc = _accrue(client, job_id, debit)
    acct = _account_2010(db_session)
    assert acct.name == MADE_AS[mode]
    # it is the accrual account: the entry is an accrual and reverses
    assert float(jc["accrued"]) == 300.0
    assert jc["reverses_on"] == "2026-11-01"
    assert accrued_job_costs.account_id(db_session) == acct.id
    # a second accrual finds it, and makes no other
    _accrue(client, job_id, debit)
    assert (
        db_session.query(Account).filter(Account.account_number == "2010").count() == 1
    )
    # Books Check names it as the chart has it
    row = next(r for r in books_check(db_session, None)["rows"] if "accru" in r["key"])
    assert MADE_AS[mode] in row["control_label"]
    other = "Accrued Job Costs" if mode == "nonprofit" else "Accrued Grant Costs"
    assert other not in " ".join([row["name"], row["sentence"], row["control_label"]])


def test_a_nonprofits_2010_already_in_its_chart_keeps_its_name(
    client, db_session, seed_accounts
):
    debit = seed_accounts["5300"].id
    job_id = _company(client, db_session, "nonprofit")
    jc = _accrue(client, job_id, debit)
    acct = _account_2010(db_session)
    assert acct.name == "Accrued Job Costs"
    assert float(jc["accrued"]) == 300.0
    row = next(r for r in books_check(db_session, None)["rows"] if "accru" in r["key"])
    text = " ".join([row["name"], row["sentence"], row["control_label"]])
    assert "Accrued Job Costs" in text and "Grant Costs" not in text, text


def test_a_construction_company_still_gets_accrued_job_costs(
    client, db_session, seed_accounts
):
    debit = seed_accounts["5300"].id
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    _ok(client.post("/api/construction/setup"))
    donor = Customer(name="Owner Co", is_active=True)
    db_session.add(donor)
    db_session.flush()
    job = Job(customer_id=donor.id, name="Barn", status="in_progress")
    db_session.add(job)
    db_session.commit()
    _drop_2010(db_session)
    _accrue(client, job.id, debit)
    assert _account_2010(db_session).name == "Accrued Job Costs"


# --- refusals a grant screen can bring up -----------------------------------

VOID = {
    "nonprofit": "Grant Cost Entry is already void",
    "business": "Job cost entry is already void",
}


@pytest.mark.parametrize("mode", list(VOID))
def test_voiding_twice_is_refused_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    a = {n: acct.id for n, acct in seed_accounts.items()}
    job_id = _company(client, db_session, mode)
    jc = _ok(
        client.post(
            "/api/job-costs",
            json={
                "date": ON.isoformat(),
                "job_id": job_id,
                "lines": [
                    {
                        "quantity": 1,
                        "rate": 50,
                        "debit_account_id": a["5300"],
                        "credit_account_id": a["1000"],
                    }
                ],
            },
        )
    )
    _ok(client.post(f"/api/job-costs/{jc['id']}/void"))
    r = client.post(f"/api/job-costs/{jc['id']}/void")
    assert r.status_code >= 400
    assert VOID[mode] in r.json()["detail"], r.text


NEGATIVE = {"nonprofit": "Grant cost lines", "business": "Job cost lines"}


@pytest.mark.parametrize("mode", list(NEGATIVE))
def test_a_negative_line_is_refused_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    a = {n: acct.id for n, acct in seed_accounts.items()}
    job_id = _company(client, db_session, mode)
    r = client.post(
        "/api/job-costs",
        json={
            "date": ON.isoformat(),
            "job_id": job_id,
            "lines": [
                {
                    "quantity": 1,
                    "rate": -50,
                    "debit_account_id": a["5300"],
                    "credit_account_id": a["1000"],
                }
            ],
        },
    )
    assert r.status_code == 422, r.text
    said = " ".join(d.get("message", "") for d in r.json()["detail"])
    assert f"{NEGATIVE[mode]} cannot be negative" in said, said
    other = NEGATIVE["business" if mode == "nonprofit" else "nonprofit"]
    assert other not in said


POSTED = {
    "nonprofit": "Only submitted or approved time entries post to a grant",
    "business": "Only submitted or approved time entries post to a job",
}


@pytest.mark.parametrize("mode", list(POSTED))
def test_the_time_tabs_post_names_a_refusal_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    """The grant's Time tab posts through the batch route and toasts its
    first failure: the sentence reads as the one-entry route's does."""
    job_id = _company(client, db_session, mode)
    emp = _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": "Ana",
                "last_name": "Tutor",
                "pay_type": "hourly",
                "pay_rate": 20,
                "cost_rate": 25,
            },
        )
    )
    te = _ok(
        client.post(
            "/api/time-entries",
            json={
                "employee_id": emp["id"],
                "date": ON.isoformat(),
                "hours_regular": 2,
                "job_id": job_id,
            },
        )
    )
    # a draft is refused, by the batch route and the one-entry route alike
    r = _ok(client.post("/api/time-entries/post-to-job", json={"ids": [te["id"]]}))
    assert r["results"][0]["error"] == POSTED[mode]
    one = client.post(f"/api/time-entries/{te['id']}/post-to-job")
    assert one.status_code == 400 and one.json()["detail"] == POSTED[mode]


# --- the grant reports and Cost Detail, saved ------------------------------


def _csv_rows(r):
    assert r.status_code == 200, r.text[:300]
    return list(csv.reader(io.StringIO(r.text)))


HEADS = {
    "nonprofit": ("Grant", "Donor"),
    "business": ("Job", "Customer"),
}


@pytest.mark.parametrize("mode", list(HEADS))
def test_the_grant_reports_save_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    _company(client, db_session, mode)
    job, person = HEADS[mode]
    q = "start_date=2026-01-01&end_date=2026-12-31"

    rows = _csv_rows(client.get(f"/api/reports/job-profitability/csv?{q}"))
    title = "Grant Income & Costs" if mode == "nonprofit" else "Job Profitability"
    assert rows[1] == ["Report", title]
    assert rows[4][:2] == [person, job]
    r = client.get(f"/api/reports/job-profitability/csv?{q}")
    slug = "grant-income-costs" if mode == "nonprofit" else "job-profitability"
    assert f"{slug}_2026-01-01_2026-12-31.csv" in r.headers["content-disposition"]

    rows = _csv_rows(client.get(f"/api/reports/job-budget-vs-actual/csv?{q}"))
    assert rows[1] == ["Report", f"{job} Budget vs Actual"]
    assert rows[4][:2] == [person, job]

    rows = _csv_rows(client.get(f"/api/reports/job-cost-by-vendor/csv?{q}"))
    assert rows[1] == ["Report", f"{job} Cost by Vendor"]
    assert rows[4][0] == job

    for path in (
        "job-profitability/pdf",
        "job-budget-vs-actual/pdf",
        "job-cost-by-vendor/pdf",
    ):
        r = client.get(f"/api/reports/{path}?{q}")
        assert r.status_code == 200, (path, r.text[:300])
        name = r.headers["content-disposition"]
        assert job.lower() in name, name
        if mode == "nonprofit":
            assert "job" not in name, name


@pytest.mark.parametrize("mode", list(HEADS))
def test_the_grants_cost_detail_saves_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    from app.routes.reports.construction import cost_tree_sections
    from app.services.terminology import Terms

    job_id = _company(client, db_session, mode)
    word = HEADS[mode][0]
    r = client.get(f"/api/jobs/{job_id}/cost-tree/csv")
    rows = _csv_rows(r)
    assert rows[1][0] == "Report"
    assert rows[1][1].startswith(f"{word} Cost Detail — "), rows[1]
    assert rows[1][1].endswith("Literacy"), rows[1]
    assert rows[2] == ["Period", f"{word} to date"]
    low = word.lower()
    assert f"{low}-cost-detail_{job_id}_{low}-to-date.csv" in (
        r.headers["content-disposition"]
    )
    r = client.get(f"/api/jobs/{job_id}/cost-tree/pdf")
    assert r.status_code == 200, r.text[:300]
    assert f"{low}-cost-detail_{job_id}_{low}-to-date.pdf" in (
        r.headers["content-disposition"]
    )

    # the whole-job row is ours; a cost code's name is the company's own
    tree = {
        "start_date": "2026-01-01",
        "end_date": "2026-03-31",
        "types": [],
        "totals": {
            k: 0
            for k in (
                "original",
                "changes",
                "revised",
                "committed",
                "actual",
                "projected",
                "variance",
                "pct_used",
                "est_revenue",
                "act_revenue",
            )
        },
        "job_level_budget": {
            "original": 100,
            "changes": 0,
            "revised": 100,
            "committed": 0,
            "actual": 0,
            "projected": 0,
            "variance": 100,
            "pct_used": 0,
            "est_revenue": 0,
            "act_revenue": 0,
        },
    }
    t = Terms(mode)
    [section] = cost_tree_sections(tree, "Riverside Fund:Literacy", None, t.text)
    assert section["title"] == f"{word} Cost Detail — Riverside Fund:Literacy"
    labels = [row["cells"][0] for row in section["rows"]]
    assert f"Whole-{low} budget (not by code)" in labels
    assert section["note"].startswith(f"Budgets and committed cost are {low} to date")


def test_past_customers_saves_its_columns_in_the_companys_words(
    client, db_session, seed_accounts
):
    _company(client, db_session, "nonprofit")
    header = client.get("/api/customers/past.csv").text.lstrip("\ufeff").splitlines()[0]
    assert header == (
        "Name,Company,Address 1,Address 2,City,State,Zip,Service address,"
        "Phone,Email,First grant,Last grant,Grants,Lifetime sales,"
        "Last grant type,Last grant name"
    )
