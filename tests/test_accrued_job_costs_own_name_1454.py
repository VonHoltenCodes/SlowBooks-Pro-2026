"""A renamed 2010 Accrued Job Costs is named as the chart names it (#1454).

After #1369 a rename leaves 2010 the accrual account, and the offset column
and the Books Check rows read its new name. Three places still printed the
default name: the control-account refusals in the Chart of Accounts, the job
cost entry's accrual sentence (tests/js/nonprofit_grant_empty_words.test.cjs)
and Books Check's sentences about the account, and (#1488) its open-accruals
row's title. Each now reads the name the company gave it, a nonprofit's
"Accrued Grant Costs" and its renames too.
"""

from datetime import date

import pytest

from app.services import accrued_job_costs
from app.services.books_check import books_check
from tests.test_accrual_account_rename_1369 import (
    ACCRUED_ON,
    GRANT_NAME,
    NEW_NAME,
    _account_2010,
    _accrue,
    _company,
    _ok,
    _window_rename,
)

DEFAULTS = ("Accrued Job Costs", GRANT_NAME)


def _accrued(client, db_session, seed_accounts, mode):
    job_id = _company(client, db_session, mode)
    _ok(_accrue(client, job_id, seed_accounts["5300"].id))
    return job_id


def _refusals(client, acct_id):
    out = []
    r = client.put(f"/api/accounts/{acct_id}", json={"account_number": "2410"})
    assert r.status_code == 400, r.text
    out.append(r.json()["detail"])
    r = client.put(f"/api/accounts/{acct_id}", json={"account_type": "expense"})
    assert r.status_code == 400, r.text
    out.append(r.json()["detail"])
    r = client.delete(f"/api/accounts/{acct_id}")
    assert r.status_code == 400, r.text
    out.append(r.json()["detail"])
    return out


@pytest.mark.parametrize("mode", ["business", "construction", "nonprofit"])
def test_the_control_account_refusals_name_the_renamed_account(
    client, db_session, seed_accounts, mode
):
    _accrued(client, db_session, seed_accounts, mode)
    _window_rename(client, db_session, NEW_NAME)
    acct = _account_2010(db_session)
    for detail in _refusals(client, acct.id):
        assert detail.startswith(f"2010 {NEW_NAME} is a control account"), detail
        for default in DEFAULTS:
            assert default not in detail, detail


@pytest.mark.parametrize("name", [GRANT_NAME, "Accrued Job Costs"])
def test_a_nonprofit_reads_its_chart_s_own_name_in_the_refusal(
    client, db_session, seed_accounts, name
):
    # the chart's name is the company's data: neither reworded into the
    # nonprofit's term nor out of it
    _accrued(client, db_session, seed_accounts, "nonprofit")
    if _account_2010(db_session).name != name:
        _window_rename(client, db_session, name)
    acct = _account_2010(db_session)
    for detail in _refusals(client, acct.id):
        assert detail.startswith(f"2010 {name} is a control account"), detail


@pytest.mark.parametrize("mode", ["business", "nonprofit"])
def test_the_sentences_that_name_the_accrual_account_read_its_new_name(
    client, db_session, seed_accounts, mode
):
    _accrued(client, db_session, seed_accounts, mode)
    _window_rename(client, db_session, NEW_NAME)
    db_session.expire_all()
    assert accrued_job_costs.account_words(db_session) == f"2010 {NEW_NAME}"
    # a job cost entry crediting Accounts Payable is pointed at it
    job_id = _company(client, db_session, mode)
    r = client.post(
        "/api/job-costs",
        json={
            "date": date(2026, 11, 3).isoformat(),
            "job_id": job_id,
            "lines": [
                {
                    "description": "Sample cost",
                    "quantity": 1,
                    "rate": 40,
                    "debit_account_id": seed_accounts["5300"].id,
                    "credit_account_id": seed_accounts["2000"].id,
                }
            ],
        },
    )
    assert r.status_code == 422, r.text
    assert f"credit 2010 {NEW_NAME} instead" in r.json()["detail"]
    # Books Check: a hand entry on it is named with the account's new name
    acct = _account_2010(db_session)
    r = client.post(
        "/api/journal",
        json={
            "date": ACCRUED_ON.isoformat(),
            "description": "By hand",
            "lines": [
                {"account_id": seed_accounts["6000"].id, "debit": 15, "credit": 0},
                {"account_id": acct.id, "debit": 0, "credit": 15},
            ],
        },
    )
    assert r.status_code == 201, r.text
    db_session.expire_all()
    rows = {c["key"]: c for c in books_check(db_session, ACCRUED_ON)["rows"]}
    row = rows["accrued_job_costs"]
    assert row["status"] != "pass"
    whys = [d["why"] for d in row["documents"]]
    entry = "grant cost entry" if mode == "nonprofit" else "job cost entry"
    assert (
        f"Posted to 2010 {NEW_NAME} by something other than a {entry}, "
        "so no accrual reverses it."
    ) in whys, whys
    for default in DEFAULTS:
        assert not any(default in w for w in whys), whys
        assert default not in row["sentence"], row["sentence"]
    # the row's own title and its account column read the new name too
    # (#1488: the title kept "Open accruals = Accrued Job Costs")
    assert row["name"] == f"Open accruals = {NEW_NAME}", row["name"]
    assert row["control_label"] == NEW_NAME, row["control_label"]
    # and an item pointed at it is told the row by that name (the tied
    # accounts are read from the rows' labels)
    r = client.post(
        "/api/items",
        json={
            "name": "Sample service",
            "item_type": "service",
            "is_taxable": False,
            "expense_account_id": acct.id,
        },
    )
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert f"would put its {NEW_NAME} row out" in detail, detail
    for default in DEFAULTS:
        assert default not in detail, detail


@pytest.mark.parametrize("mode", ["business", "nonprofit"])
def test_the_open_accruals_title_reads_the_charts_name_before_any_rename(
    client, db_session, seed_accounts, mode
):
    # unrenamed, each company type's row reads the name its chart has
    _accrued(client, db_session, seed_accounts, mode)
    db_session.expire_all()
    name = _account_2010(db_session).name
    rows = {c["key"]: c for c in books_check(db_session, ACCRUED_ON)["rows"]}
    row = rows["accrued_job_costs"]
    assert row["name"] == f"Open accruals = {name}", row["name"]
    assert row["control_label"] == name, row["control_label"]


def test_with_no_2010_yet_the_words_are_the_name_the_first_accrual_makes(
    client, db_session
):
    # an empty chart: business reads the default, a nonprofit its own term
    assert accrued_job_costs.account_id(db_session) is None
    assert accrued_job_costs.account_words(db_session) == "2010 Accrued Job Costs"
    _ok(client.put("/api/settings", json={"company_type": "nonprofit"}))
    db_session.expire_all()
    assert accrued_job_costs.account_words(db_session) == f"2010 {GRANT_NAME}"
