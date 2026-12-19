"""Renaming 2010 Accrued Job Costs leaves it the accrual account (#1369).

The account was found by its name as well as its number, so a rename in the
Chart of Accounts or by a chart import, or a company type change away from
nonprofit while 2010 read "Accrued Grant Costs", turned it into an ordinary
account: the open accruals stopped reversing on their dates, a new accrual
was refused, and Books Check dropped its accrued-costs row, with no word why.

The software's own 2010 (seeded, made by the first accrual, or restored by
its registry name) is now found by its number, its type and the software's
own mark, so a rename is harmless. A company already in that state (renamed
in an older version, accruals stuck) comes right with no change to the
account's name, and a 2010 of the chart's own stays an ordinary account.
"""

import io
from datetime import date

import pytest

from app.models.accounts import Account
from app.models.contacts import Customer
from app.models.jobs import Job
from app.models.transactions import Transaction
from app.services import accrued_job_costs, control_accounts
from app.services.books_check import books_check

ACCRUED_ON = date(2026, 10, 30)
REVERSES = date(2026, 11, 1)
NEW_NAME = "Accrued Subcontract Costs"
GRANT_NAME = "Accrued Grant Costs"


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _company(client, db_session, mode):
    _ok(client.put("/api/settings", json={"company_type": mode}))
    if mode == "nonprofit":
        _ok(client.post("/api/nonprofit/setup-accounts"))
    if mode == "construction":
        _ok(client.post("/api/construction/setup"))
    owner = Customer(name="Sample Owner", is_active=True)
    db_session.add(owner)
    db_session.flush()
    job = Job(customer_id=owner.id, name="Sample Project", status="in_progress")
    db_session.add(job)
    db_session.commit()
    return job.id


def _account_2010(db_session):
    db_session.expire_all()
    return db_session.query(Account).filter(Account.account_number == "2010").one()


def _accrue(client, job_id, debit, when=ACCRUED_ON):
    return client.post(
        "/api/job-costs",
        json={
            "date": when.isoformat(),
            "job_id": job_id,
            "lines": [
                {
                    "description": "Sample cost",
                    "quantity": 1,
                    "rate": 40,
                    "debit_account_id": debit,
                    "accrue": True,
                }
            ],
        },
    )


def _chart_csv(name):
    return {
        "file": (
            "chart.csv",
            io.BytesIO(f"Number,Name,Type\n2010,{name},liability\n".encode()),
            "text/csv",
        )
    }


def _import_rename(client, name):
    # the dry run shows the rename as an ordinary change, no error
    plan = _ok(
        client.post("/api/csv/import/accounts?dry_run=1", files=_chart_csv(name))
    )
    assert plan["row_errors"] == 0, plan
    done = _ok(
        client.post("/api/csv/import/accounts?dry_run=0", files=_chart_csv(name))
    )
    assert done["row_errors"] == 0, done


def _window_rename(client, db_session, name):
    acct = _account_2010(db_session)
    return _ok(client.put(f"/api/accounts/{acct.id}", json={"name": name}))


def _accrual_row(db_session, as_of=None):
    db_session.expire_all()
    rows = {r["key"]: r for r in books_check(db_session, as_of)["rows"]}
    return rows.get("accrued_job_costs")


def _reversals(db_session, jc_id):
    db_session.expire_all()
    return (
        db_session.query(Transaction)
        .filter_by(source_type="job_cost_reversal", source_id=jc_id)
        .all()
    )


def _still_the_accrual_account(client, db_session, seed_accounts, job_id, jc, name):
    """The three things #1369 saw stop, read together so a failure names
    each: Books Check keeps its row, the open accrual reverses on its date,
    and a new accrual posts to the same account. Then the account is still
    protected, and the person's name for it is kept."""
    acct = _account_2010(db_session)
    assert acct.name == name

    row = _accrual_row(db_session, ACCRUED_ON)
    done = accrued_job_costs.reverse_due_accruals(db_session, REVERSES)
    again = _accrue(client, job_id, seed_accounts["5300"].id, date(2026, 11, 20))
    seen = {
        "books_check_row": None if row is None else (row["status"], row["control"]),
        "reversed": done,
        "new_accrual": again.status_code,
    }
    assert seen == {
        "books_check_row": ("pass", 40.0),
        "reversed": {"reversed": [jc["number"]], "skipped": []},
        "new_accrual": 201,
    }, again.text
    assert len(_reversals(db_session, jc["id"])) == 1
    assert accrued_job_costs.account_id(db_session) == acct.id
    assert {ln["credit_account_id"] for ln in again.json()["lines"]} == {acct.id}
    row = _accrual_row(db_session)
    assert row is not None and row["status"] == "pass"
    assert row["subledger"] == row["control"] == 40.0

    one = _ok(client.get(f"/api/accounts/{acct.id}"))
    assert one["is_control"] is True
    r = client.put(f"/api/accounts/{acct.id}", json={"account_number": "2410"})
    assert r.status_code == 400 and "is a control account" in r.json()["detail"]
    r = client.delete(f"/api/accounts/{acct.id}")
    assert r.status_code == 400 and "is a control account" in r.json()["detail"]
    assert _account_2010(db_session).name == name


@pytest.mark.parametrize("mode", ["business", "construction", "nonprofit"])
@pytest.mark.parametrize("how", ["window", "import"])
def test_renaming_2010_with_open_accruals_keeps_them_reversing(
    client, db_session, seed_accounts, mode, how
):
    job_id = _company(client, db_session, mode)
    jc = _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    assert jc["reverses_on"] == REVERSES.isoformat()
    if how == "window":
        _window_rename(client, db_session, NEW_NAME)
    else:
        _import_rename(client, NEW_NAME)
    _still_the_accrual_account(client, db_session, seed_accounts, job_id, jc, NEW_NAME)


@pytest.mark.parametrize("to", ["business", "construction"])
def test_a_nonprofit_turning_business_keeps_its_accrued_grant_costs(
    client, db_session, seed_accounts, to
):
    job_id = _company(client, db_session, "nonprofit")
    # a nonprofit chart without 2010: the first accrual makes Accrued Grant Costs
    db_session.query(Account).filter(Account.account_number == "2010").delete()
    db_session.commit()
    jc = _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    assert _account_2010(db_session).name == GRANT_NAME
    _ok(client.put("/api/settings", json={"company_type": to}))
    if to == "construction":
        _ok(client.post("/api/construction/setup"))
    _still_the_accrual_account(
        client, db_session, seed_accounts, job_id, jc, GRANT_NAME
    )


def test_a_nonprofit_that_renamed_its_2010_then_turned_business(
    client, db_session, seed_accounts
):
    job_id = _company(client, db_session, "nonprofit")
    jc = _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    _window_rename(client, db_session, GRANT_NAME)
    _ok(client.put("/api/settings", json={"company_type": "business"}))
    _still_the_accrual_account(
        client, db_session, seed_accounts, job_id, jc, GRANT_NAME
    )


@pytest.mark.parametrize("own_mark", [True, False])
def test_a_company_renamed_in_an_older_version_comes_right(
    client, db_session, seed_accounts, own_mark
):
    """The rename was saved by an older version straight to the account, and
    the accrual has waited since. own_mark False: a 2010 restored by a chart
    import in an older version, which did not carry the software's mark; the
    accrual it holds says what it is. Nothing renames it back."""
    job_id = _company(client, db_session, "business")
    jc = _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    acct = _account_2010(db_session)
    acct.name = "Accrued costs (old)"
    acct.is_system = own_mark
    db_session.commit()
    _still_the_accrual_account(
        client, db_session, seed_accounts, job_id, jc, "Accrued costs (old)"
    )
    # the start-up pass gave it the software's mark, so the chart protects it
    assert _account_2010(db_session).is_system is True


def test_an_accrual_already_reversed_still_marks_the_account(
    client, db_session, seed_accounts
):
    job_id = _company(client, db_session, "business")
    jc = _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    accrued_job_costs.reverse_due_accruals(db_session, REVERSES)
    acct = _account_2010(db_session)
    acct.name = "Accrued costs (old)"
    acct.is_system = False
    db_session.commit()
    assert accrued_job_costs.account_id(db_session) == acct.id
    # the reversal is not posted twice
    assert accrued_job_costs.reverse_due_accruals(db_session, date(2026, 12, 5)) == {
        "reversed": [],
        "skipped": [],
    }
    assert len(_reversals(db_session, jc["id"])) == 1


def test_a_2010_of_the_charts_own_stays_ordinary(client, db_session, seed_accounts):
    """An older chart's own 2010 (never the software's, never accrued to) is
    not taken over whatever it is called."""
    job_id = _company(client, db_session, "business")
    acct = _account_2010(db_session)
    acct.name = "Line of Credit"
    acct.is_system = False
    db_session.commit()
    assert accrued_job_costs.account_id(db_session) is None
    assert _ok(client.get(f"/api/accounts/{acct.id}"))["is_control"] is False
    r = _accrue(client, job_id, seed_accounts["5300"].id)
    assert r.status_code == 409
    assert "Account number 2010 is Line of Credit" in r.json()["detail"]
    assert _accrual_row(db_session) is None


def test_a_chart_import_restoring_2010_restores_the_softwares_own(
    client, db_session, seed_accounts
):
    _company(client, db_session, "business")
    db_session.query(Account).filter(Account.account_number == "2010").delete()
    db_session.commit()
    done = _ok(
        client.post(
            "/api/csv/import/accounts?dry_run=0",
            files=_chart_csv("Accrued Job Costs"),
        )
    )
    assert done["row_errors"] == 0, done
    acct = _account_2010(db_session)
    assert acct.is_system is True
    # so a later rename leaves it the accrual account
    _window_rename(client, db_session, NEW_NAME)
    assert accrued_job_costs.account_id(db_session) == acct.id


def test_is_control_account_reads_the_softwares_mark():
    own = Account(
        account_number="2010", name=NEW_NAME, account_type="liability", is_system=True
    )
    theirs = Account(
        account_number="2010", name=NEW_NAME, account_type="liability", is_system=False
    )
    assert control_accounts.is_control_account(own) is True
    assert control_accounts.is_control_account(theirs) is False
    # the mark never makes a wrong type the control account
    wrong = Account(
        account_number="2010", name=NEW_NAME, account_type="expense", is_system=True
    )
    assert control_accounts.is_control_account(wrong) is False
