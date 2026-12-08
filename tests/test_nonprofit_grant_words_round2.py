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
    "nonprofit": "Grant cost entry is already void",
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
    # one that is not there, in the same sentence case
    r = client.get("/api/job-costs/999999")
    assert r.status_code == 404
    word = "Grant" if mode == "nonprofit" else "Job"
    assert r.json()["detail"] == f"{word} cost entry not found"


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


# --- round 2, review: the rest of the sentences a nonprofit reads ----------

WORD = {"nonprofit": "grant", "business": "job"}


def _other(mode):
    return WORD["business" if mode == "nonprofit" else "nonprofit"]


@pytest.mark.parametrize("mode", list(WORD))
def test_the_exemption_certificate_warning_names_the_grant(
    client, db_session, seed_accounts, mode
):
    """A grant marked sales-tax exempt whose certificate expired: the
    warning under the donor on a pledge, invoice or donation, and the API's
    tax_note, name it in the company's word; the grant's name is as typed."""
    job_id = _company(client, db_session, mode)
    job = db_session.get(Job, job_id)
    job.is_taxable = False
    job.exempt_certificate_number = "EX-1"
    job.exempt_certificate_expires = date(2020, 1, 1)
    db_session.commit()
    donor = job.customer_id
    said = _ok(
        client.get(
            f"/api/customers/{donor}/exemption-warning"
            f"?job_id={job_id}&as_of=2026-12-01"
        )
    )["warning"]
    assert said == (
        f"The exemption certificate for the {WORD[mode]} Literacy expired on "
        "January 1, 2020."
    )
    job.exempt_certificate_number = None
    db_session.commit()
    said = _ok(client.get(f"/api/customers/{donor}/exemption-warning?job_id={job_id}"))[
        "warning"
    ]
    assert said == f"No exemption certificate is on file for the {WORD[mode]} Literacy."


@pytest.mark.parametrize("mode", list(WORD))
def test_a_job_named_like_our_words_keeps_its_name_in_the_warning(
    client, db_session, seed_accounts, mode
):
    job_id = _company(client, db_session, mode)
    job = db_session.get(Job, job_id)
    job.name = "Job Training Customer"
    job.is_taxable = False
    db_session.commit()
    said = _ok(
        client.get(
            f"/api/customers/{job.customer_id}/exemption-warning?job_id={job_id}"
        )
    )["warning"]
    assert said == (
        f"No exemption certificate is on file for the {WORD[mode]} "
        "Job Training Customer."
    )


@pytest.mark.parametrize("mode", list(WORD))
def test_the_reconciled_entry_note_names_fund_and_grant(client, db_session, mode):
    from types import SimpleNamespace

    from app.routes import banking, journal

    _ok(client.put("/api/settings", json={"company_type": mode}))
    recon = SimpleNamespace(statement_date=date(2026, 11, 30))
    bank = banking._reconciled_sentence(db_session, recon)
    entry = journal._reconciled_sentence(db_session, recon)
    if mode == "nonprofit":
        assert bank.endswith(
            "Its payee, memo, category, fund and grant can still be corrected."
        )
        assert "Its memo, reference, fund, grant and the other lines' accounts" in entry
    else:
        assert bank.endswith(
            "Its payee, memo, category, class and job can still be corrected."
        )
        assert "Its memo, reference, class, job and the other lines' accounts" in entry


@pytest.mark.parametrize("mode", list(WORD))
def test_reclassify_says_why_a_line_stays_in_the_companys_words(
    client, db_session, seed_accounts, mode
):
    from app.models.transactions import TransactionLine
    from app.services.accounting import create_journal_entry

    job_id = _company(client, db_session, mode)
    a = seed_accounts
    entry = _ok(
        client.post(
            "/api/journal",
            json={
                "date": "2026-03-10",
                "description": "Tile",
                "job_id": job_id,
                "lines": [
                    {"account_id": a["6900"].id, "debit": "50", "credit": "0"},
                    {"account_id": a["2500"].id, "debit": "0", "credit": "50"},
                ],
            },
        )
    )
    line = (
        db_session.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == entry["id"],
            TransactionLine.account_id == a["6900"].id,
        )
        .one()
    )
    r = _ok(
        client.post(
            "/api/reclassify",
            json={"line_ids": [line.id], "clear_job": True, "dry_run": True},
        )
    )
    reason = r["skipped"][0]["reason"]
    w = WORD[mode]
    assert reason == (
        f"the entry itself is on the {w} Riverside Fund: Literacy; "
        f"take the {w} off the entry"
    ), reason
    # a job cost entry's line is named as the company calls it, and stays
    create_journal_entry(
        db_session,
        date(2026, 3, 11),
        "JC-1",
        [
            {"account_id": a["6900"].id, "debit": 30, "credit": 0},
            {"account_id": a["6300"].id, "debit": 0, "credit": 30},
        ],
        source_type="job_cost",
        source_id=1,
    )
    db_session.commit()
    listed = _ok(
        client.get(
            f"/api/reclassify/lines?account_id={a['6300'].id}"
            "&start_date=2026-01-01&end_date=2026-12-31"
        )
    )
    [jc] = [ln for ln in listed["lines"] if ln["source_type"] == "job_cost"]
    cap = w.capitalize()
    assert jc["source_label"] == f"{cap} cost"
    assert (
        jc["reason"]
        == f"a {w} cost's account comes from the document; edit the document"
    )


@pytest.mark.parametrize("mode", list(WORD))
def test_the_time_report_import_names_the_grants_list(
    client, db_session, seed_accounts, mode
):
    from tests.test_qb_desktop_time import BY_NAME

    _ok(client.put("/api/settings", json={"company_type": mode}))
    r = _ok(
        client.post(
            "/api/csv/import/qb-report",
            files={
                "file": (
                    BY_NAME.name,
                    io.BytesIO(BY_NAME.read_bytes()),
                    "application/x",
                )
            },
        )
    )
    said = " ".join(r["warnings"])
    w = WORD[mode]
    cap = w.capitalize()
    assert (
        f"customer or job label(s) in the report are not a {w} on the {cap}s list"
        in said
    )
    assert f"for the customer:jobs, or add the {w}s and import again" in said
    assert (
        f"post an entry to its {w} from there if the labor belongs on the {w}." in said
    )
    if mode == "nonprofit":
        assert "not a job" not in said and "the Jobs list" not in said


@pytest.mark.parametrize("mode", list(WORD))
def test_the_invoice_csv_import_names_the_donors_grants(
    client, db_session, seed_accounts, mode
):
    from app.services.csv_invoice_import import import_invoices

    _company(client, db_session, mode)
    text = (
        "invoice_number,date,customer,item,description,quantity,rate,job\n"
        "N-1,2026-11-02,Riverside Fund,,Tutoring,1,100,Science\n"
    )
    out = import_invoices(db_session, text, dry_run=True)
    said = " ".join(out.get("problems") or out.get("errors") or [])
    w = WORD[mode]
    assert f'job "Science" is not one of Riverside Fund\'s {w}s.' in said, out


@pytest.mark.parametrize("mode", list(WORD))
def test_the_grants_export_names_its_columns_and_file(
    client, db_session, seed_accounts, mode
):
    _company(client, db_session, mode)
    r = client.get("/api/csv/export/jobs")
    rows = _csv_rows(r)
    head = rows[0]
    head[0] = head[0].lstrip("﻿")
    if mode == "nonprofit":
        assert head[:5] == ["ID", "Donor", "Grant", "Donor:Grant", "Grant #"]
        assert "grants.csv" in r.headers["content-disposition"]
    else:
        assert head[:5] == ["ID", "Customer", "Job", "Customer:Job", "Job #"]
        assert "jobs.csv" in r.headers["content-disposition"]
    for path, word in (("bills", 7), ("sales-receipts", 4)):
        head = _csv_rows(client.get(f"/api/csv/export/{path}"))[0]
        assert head[word] == ("Grant" if mode == "nonprofit" else "Job"), head
        assert head[word - 1] == ("Fund" if mode == "nonprofit" else "Class"), head


@pytest.mark.parametrize("mode", list(WORD))
def test_estimate_accept_refusals_name_the_grant(
    client, db_session, seed_accounts, mode
):
    job_id = _company(client, db_session, mode)
    donor = db_session.get(Job, job_id).customer_id
    line = [{"description": "Shell", "quantity": 1, "rate": 100, "unit_cost": 80}]

    def estimate(**extra):
        return _ok(
            client.post(
                "/api/estimates",
                json={
                    "customer_id": donor,
                    "date": "2026-02-01",
                    "lines": line,
                    **extra,
                },
            )
        )

    r = client.post(f"/api/estimates/{estimate()['id']}/accept", json={})
    assert r.status_code == 409
    w = WORD[mode]
    assert r.json()["detail"]["message"] == f"Accepting needs a {w} to budget."
    _ok(client.post(f"/api/estimates/{estimate(job_id=job_id)['id']}/accept", json={}))
    r = client.post(f"/api/estimates/{estimate(job_id=job_id)['id']}/accept", json={})
    assert r.status_code == 409
    assert r.json()["detail"]["message"] == (
        f"This {w}'s budget is already locked to another estimate."
    )


# --- 2010, named as the chart names it ------------------------------------

ACCRUE_SAYS = {
    # (2010 in the chart, chart has none)
    "nonprofit": ("2010 Accrued Job Costs", "2010 Accrued Grant Costs"),
    "business": ("2010 Accrued Job Costs", "2010 Accrued Job Costs"),
}


def _post_to_payable(client, job_id, a):
    return client.post(
        "/api/job-costs",
        json={
            "date": ON.isoformat(),
            "job_id": job_id,
            "lines": [
                {
                    "quantity": 1,
                    "rate": 50,
                    "debit_account_id": a["5300"].id,
                    "credit_account_id": a["2000"].id,
                }
            ],
        },
    )


@pytest.mark.parametrize("mode", list(ACCRUE_SAYS))
def test_the_payable_refusal_names_2010_as_the_chart_does(
    client, db_session, seed_accounts, mode
):
    job_id = _company(client, db_session, mode)
    in_chart, none = ACCRUE_SAYS[mode]
    r = _post_to_payable(client, job_id, seed_accounts)
    assert r.status_code == 422, r.text
    assert f"credit {in_chart} instead" in r.json()["detail"], r.text
    _drop_2010(db_session)
    r = _post_to_payable(client, job_id, seed_accounts)
    assert f"credit {none} instead" in r.json()["detail"], r.text


def test_the_payable_and_receivable_refusals_keep_the_chart_names_as_written(
    client, db_session, seed_accounts
):
    """The A/P and A/R account named in a nonprofit's refusal is the user's
    own name for it; only our words around it read as grant and donor."""
    a = seed_accounts
    job_id = _company(client, db_session, "nonprofit")
    a["2000"].name = "Job Payables to Customers"
    a["1100"].name = "Customer Job Receivables"
    db_session.commit()
    r = _post_to_payable(client, job_id, a)
    assert r.status_code == 422, r.text
    said = r.json()["detail"]
    assert "Line 1 can't post to 2000 Job Payables to Customers, which" in said
    assert "coded to the grant" in said, said
    r = client.post(
        "/api/journal",
        json={
            "date": ON.isoformat(),
            "description": "Pledge",
            "lines": [
                {"account_id": a["1100"].id, "debit": "50", "credit": "0"},
                {"account_id": a["1000"].id, "debit": "0", "credit": "50"},
            ],
        },
    )
    assert r.status_code == 422, r.text
    said = r.json()["detail"]
    assert "Line 1 can't post to 1100 Customer Job Receivables, which" in said
    assert "bill the donor" in said, said


@pytest.mark.parametrize("mode", list(ACCRUE_SAYS))
def test_the_reverses_on_refusal_names_2010_as_the_chart_does(
    client, db_session, seed_accounts, mode
):
    a = seed_accounts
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
                        "debit_account_id": a["5300"].id,
                        "credit_account_id": a["1000"].id,
                    }
                ],
            },
        )
    )
    r = client.put(
        f"/api/job-costs/{jc['id']}/reverses-on", json={"reverses_on": "2026-12-01"}
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        f"{jc['number']} credits nothing to {ACCRUE_SAYS[mode][0]}, so it has "
        "no reversal date."
    )


@pytest.mark.parametrize("mode", list(ACCRUE_SAYS))
def test_an_item_refused_2010_names_it_as_the_chart_does(
    client, db_session, seed_accounts, mode
):
    _company(client, db_session, mode)
    acct = _account_2010(db_session)
    r = client.post(
        "/api/items",
        json={"name": "Tutoring", "item_type": "service", "income_account_id": acct.id},
    )
    assert r.status_code == 422, r.text
    said = r.json()["detail"]
    assert "2010 Accrued Job Costs: Books Check ties it to" in said, said
    assert "would put its Accrued Job Costs row out" in said, said
    assert "Grant Costs" not in said


def _account_numbered(db_session, number):
    db_session.expire_all()
    return db_session.query(Account).filter(Account.account_number == number).one()


def test_a_construction_item_refusal_reads_as_it_did_before(
    client, db_session, seed_accounts
):
    """A construction company's item-account refusal is byte-for-byte the
    release's: the account's name goes through the construction words as it
    always has (this release changes no business or construction text)."""
    _company(client, db_session, "construction")
    acct = _account_numbered(db_session, "5300")
    assert acct.name == "Subcontractor Costs"
    r = client.post(
        "/api/items",
        json={
            "name": "Rebar",
            "item_type": "product",
            "track_inventory": True,
            "asset_account_id": acct.id,
        },
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        "An item's inventory asset account can't be 5300 Sub Costs: an item's "
        "stock is kept in an Other Current Asset account, such as 1300 "
        "Inventory. Choose another account."
    ), r.text


def test_a_nonprofit_item_refusal_keeps_the_account_name_as_written(
    client, db_session, seed_accounts
):
    _company(client, db_session, "nonprofit")
    acct = _account_numbered(db_session, "5300")
    acct.name = "Customer Job Supplies"
    db_session.commit()
    r = client.post(
        "/api/items",
        json={
            "name": "Workbooks",
            "item_type": "product",
            "track_inventory": True,
            "asset_account_id": acct.id,
        },
    )
    assert r.status_code == 422, r.text
    said = r.json()["detail"]
    assert "can't be 5300 Customer Job Supplies: " in said, said


def test_2010_can_be_added_back_under_the_name_the_software_makes(
    client, db_session, seed_accounts
):
    _company(client, db_session, "nonprofit")
    _drop_2010(db_session)
    r = client.post(
        "/api/accounts",
        json={
            "name": "Accrued Grant Costs",
            "account_number": "2010",
            "account_type": "liability",
        },
    )
    assert r.status_code == 201, r.text
    assert accrued_job_costs.account_id(db_session) == r.json()["id"]
    # a foreign name on the number is still refused
    _drop_2010(db_session)
    r = client.post(
        "/api/accounts",
        json={
            "name": "Deposits Held",
            "account_number": "2010",
            "account_type": "liability",
        },
    )
    assert r.status_code == 409, r.text


@pytest.mark.parametrize("mode", ["business", "construction"])
def test_a_business_still_cannot_add_2010_as_accrued_grant_costs(
    client, db_session, seed_accounts, mode
):
    """Only a nonprofit makes 2010 under the grant name; a business or
    construction company is refused it, by the form and by a chart import,
    exactly as before."""
    _company(client, db_session, mode)
    _drop_2010(db_session)
    r = client.post(
        "/api/accounts",
        json={
            "name": "Accrued Grant Costs",
            "account_number": "2010",
            "account_type": "liability",
        },
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"].startswith(
        "Account number 2010 is reserved for Accrued Job Costs"
    ), r.text
    r = client.post(
        "/api/csv/import/accounts?dry_run=0",
        files={
            "file": (
                "chart.csv",
                io.BytesIO(b"Number,Name,Type\n2010,Accrued Grant Costs,liability\n"),
                "text/csv",
            )
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["row_errors"] == 1, r.json()
    db_session.expire_all()
    assert (
        db_session.query(Account).filter(Account.account_number == "2010").count() == 0
    )
    # its own name still restores the slot
    r = client.post(
        "/api/accounts",
        json={
            "name": "Accrued Job Costs",
            "account_number": "2010",
            "account_type": "liability",
        },
    )
    assert r.status_code == 201, r.text


def test_restore_conflict_takes_the_grant_name_only_when_told():
    from app.services import control_accounts

    assert control_accounts.restore_conflict(
        "2010", "Accrued Grant Costs", "liability"
    ).startswith("Account number 2010 is reserved for Accrued Job Costs")
    assert (
        control_accounts.restore_conflict(
            "2010", "Accrued Grant Costs", "liability", also_name_ok=True
        )
        == ""
    )


def test_a_chart_import_restores_2010_as_accrued_grant_costs(
    client, db_session, seed_accounts
):
    _company(client, db_session, "nonprofit")
    _drop_2010(db_session)
    r = client.post(
        "/api/csv/import/accounts?dry_run=0",
        files={
            "file": (
                "chart.csv",
                io.BytesIO(b"Number,Name,Type\n2010,Accrued Grant Costs,liability\n"),
                "text/csv",
            )
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["row_errors"] == 0, r.json()
    assert _account_2010(db_session).name == "Accrued Grant Costs"
