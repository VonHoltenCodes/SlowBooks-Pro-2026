"""2010 under the name "Accrued Grant Costs" is the accrual control account on
a nonprofit only. On a business or construction company that name makes a
2010 of the chart's own an ordinary one, as in 2.32.1: not flagged,
deletable, and an accrual is refused naming it rather than posted to an
account nothing protects. (The software's own 2010 stays the accrual account
under any name, #1369.) On a nonprofit the account the posting code credits
is the one that is protected, whichever way the name got there (a chart
import, the Chart of Accounts window, or the account added by hand)."""

import io

import pytest

from app.models.accounts import Account
from app.models.contacts import Customer
from app.models.jobs import Job
from app.services import accrued_job_costs, control_accounts
from app.services.books_check import books_check

GRANT_NAME = "Accrued Grant Costs"

# 2.32.1's sentence when 2010 carries a name that is not the control account's
REFUSED = (
    "Account number 2010 is Accrued Grant Costs in this chart, so 2010 Accrued "
    "Job Costs can't be made for job costs accrued before the vendor's bill "
    "arrives; each accrual reverses itself on its Reverses on date. Renumber "
    "Accrued Grant Costs (Chart of Accounts, Edit), then try again. Nothing was "
    "posted."
)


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


def _accrue(client, job_id, debit):
    return client.post(
        "/api/job-costs",
        json={
            "date": "2026-10-30",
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


def _import_rename(client):
    r = _ok(
        client.post(
            "/api/csv/import/accounts?dry_run=0",
            files={
                "file": (
                    "chart.csv",
                    io.BytesIO(
                        b"Number,Name,Type\n2010,Accrued Grant Costs,liability\n"
                    ),
                    "text/csv",
                )
            },
        )
    )
    assert r["row_errors"] == 0, r


def _window_rename(client, db_session):
    acct = _account_2010(db_session)
    return _ok(client.put(f"/api/accounts/{acct.id}", json={"name": GRANT_NAME}))


def _flag(client, acct_id):
    listed = _ok(client.get("/api/accounts"))
    row = next(a for a in listed if a["id"] == acct_id)
    one = _ok(client.get(f"/api/accounts/{acct_id}"))
    assert row["is_control"] == one["is_control"]
    return one["is_control"]


def _accrual_row(db_session):
    return [r for r in books_check(db_session, None)["rows"] if "accru" in r["key"]]


@pytest.mark.parametrize("mode", ["business", "construction"])
@pytest.mark.parametrize("how", ["import", "window"])
def test_the_grant_name_on_a_business_2010_is_an_ordinary_account(
    client, db_session, seed_accounts, mode, how
):
    job_id = _company(client, db_session, mode)
    # a 2010 of the chart's own, not the software's: the software's own 2010
    # stays the accrual account under any name (#1369,
    # test_accrual_account_rename_1369.py)
    own = _account_2010(db_session)
    own.is_system = False
    db_session.commit()
    if how == "import":
        _import_rename(client)
    else:
        assert _window_rename(client, db_session)["is_control"] is False
    acct = _account_2010(db_session)
    assert acct.name == GRANT_NAME
    assert _flag(client, acct.id) is False
    assert accrued_job_costs.account_id(db_session) is None
    assert _accrual_row(db_session) == []
    # an accrual is refused, naming the account, with nothing posted to it
    r = _accrue(client, job_id, seed_accounts["5300"].id)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == REFUSED
    assert float(_account_2010(db_session).balance or 0) == 0
    # and, ordinary, it deletes
    assert client.delete(f"/api/accounts/{acct.id}").status_code == 200


@pytest.mark.parametrize("how", ["import", "window"])
def test_the_grant_name_on_a_nonprofit_2010_is_the_accrual_account(
    client, db_session, seed_accounts, how
):
    job_id = _company(client, db_session, "nonprofit")
    if how == "import":
        _import_rename(client)
    else:
        assert _window_rename(client, db_session)["is_control"] is True
    acct = _account_2010(db_session)
    assert acct.name == GRANT_NAME
    assert _flag(client, acct.id) is True
    assert accrued_job_costs.account_id(db_session) == acct.id
    # the accrual credits that account, and Books Check ties it
    jc = _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    assert float(jc["accrued"]) == 40.0
    assert {ln["credit_account_id"] for ln in jc["lines"]} == {acct.id}
    rows = _accrual_row(db_session)
    assert len(rows) == 1 and GRANT_NAME in rows[0]["control_label"]
    # protected: the delete is refused
    r = client.delete(f"/api/accounts/{acct.id}")
    assert r.status_code == 400, r.text
    assert "is a control account" in r.json()["detail"]


def test_a_nonprofits_2010_added_by_hand_comes_back_flagged(
    client, db_session, seed_accounts
):
    _company(client, db_session, "nonprofit")
    db_session.query(Account).filter(Account.account_number == "2010").delete()
    db_session.commit()
    made = _ok(
        client.post(
            "/api/accounts",
            json={
                "name": GRANT_NAME,
                "account_number": "2010",
                "account_type": "liability",
            },
        )
    )
    assert made["is_control"] is True
    assert made["control_purpose"]
    assert accrued_job_costs.account_id(db_session) == made["id"]


def test_is_control_takes_the_grant_name_only_when_told():
    assert not control_accounts.is_control("2010", "liability", GRANT_NAME)
    assert control_accounts.is_control(
        "2010", "liability", GRANT_NAME, also_name_ok=True
    )
    # the registry name is the control account on every company type
    assert control_accounts.is_control("2010", "liability", "Accrued Job Costs")
    # a name of the chart's own is never the control account
    assert not control_accounts.is_control(
        "2010", "liability", "Old accrual", also_name_ok=True
    )
