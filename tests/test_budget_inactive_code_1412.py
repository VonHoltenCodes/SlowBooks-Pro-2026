"""A job's budget on a cost code that was later made inactive (#1412).

The Budget tab listed active codes only, so that line was missing from the
screen, and Save Budget deleted every manual row it did not send: one press
of Save erased the figure the Overview and the reports still counted. The
tab now lists inactive codes too (and shows one when the job has a budget on
it), and the save keeps a manual row on an inactive code that was not sent.
An explicit zero sent for the code still clears it."""

import pytest


def _code(client, code, name, cost_type="material"):
    r = client.post(
        "/api/cost-codes", json={"code": code, "name": name, "cost_type": cost_type}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _deactivate(client, code_id):
    r = client.put(f"/api/cost-codes/{code_id}", json={"is_active": False})
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False


def _put(client, job_id, rows):
    return client.put(f"/api/jobs/{job_id}/budgets", json={"rows": rows})


def _by_code(client, job_id):
    return {
        r["cost_code_id"]: (float(r["amount"]), float(r["revenue_amount"]))
        for r in client.get(f"/api/jobs/{job_id}/budgets").json()
        if r["cost_code_id"]
    }


def _tree_original(client, job_id):
    return float(
        client.get(f"/api/jobs/{job_id}/cost-tree").json()["totals"]["original"]
    )


@pytest.fixture
def budgeted(client, seed_accounts, seed_customer):
    """A job with manual budgets on two codes; the first is then retired."""
    r = client.put("/api/settings", json={"company_type": "construction"})
    assert r.status_code == 200, r.text
    old = _code(client, "03 10 00", "Old forms")
    live = _code(client, "03 30 00", "Concrete")
    r = client.post(
        "/api/jobs", json={"customer_id": seed_customer.id, "name": "Annex"}
    )
    assert r.status_code == 201, r.text
    job = r.json()
    r = _put(
        client,
        job["id"],
        [
            {"cost_code_id": old["id"], "amount": 450, "revenue_amount": 500},
            {"cost_code_id": live["id"], "amount": 600, "revenue_amount": 700},
        ],
    )
    assert r.status_code == 200, r.text
    _deactivate(client, old["id"])
    return client, job, old, live


def test_the_list_the_budget_tab_reads_includes_inactive_codes(budgeted):
    client, _job, old, live = budgeted
    default = {c["id"] for c in client.get("/api/cost-codes").json()}
    assert live["id"] in default and old["id"] not in default
    listed = {
        c["id"]: c["is_active"]
        for c in client.get("/api/cost-codes?include_inactive=true").json()
    }
    assert listed[old["id"]] is False
    assert listed[live["id"]] is True


def test_a_save_that_leaves_out_an_inactive_code_keeps_its_budget(budgeted):
    """An older page, or an API client listing active codes only."""
    client, job, old, live = budgeted
    r = _put(
        client,
        job["id"],
        [{"cost_code_id": live["id"], "amount": 600, "revenue_amount": 700}],
    )
    assert r.status_code == 200, r.text
    assert _by_code(client, job["id"]) == {
        old["id"]: (450.0, 500.0),
        live["id"]: (600.0, 700.0),
    }
    assert _tree_original(client, job["id"]) == 1050.0


def test_an_active_code_left_out_is_still_deleted(budgeted):
    client, job, old, live = budgeted
    r = _put(client, job["id"], [])
    assert r.status_code == 200, r.text
    assert _by_code(client, job["id"]) == {old["id"]: (450.0, 500.0)}


def test_an_inactive_code_sent_with_a_new_figure_is_updated(budgeted):
    client, job, old, live = budgeted
    r = _put(
        client,
        job["id"],
        [
            {"cost_code_id": old["id"], "amount": 475, "revenue_amount": 500},
            {"cost_code_id": live["id"], "amount": 600, "revenue_amount": 700},
        ],
    )
    assert r.status_code == 200, r.text
    assert _by_code(client, job["id"])[old["id"]] == (475.0, 500.0)


def test_an_explicit_zero_clears_an_inactive_code(budgeted):
    client, job, old, live = budgeted
    r = _put(
        client,
        job["id"],
        [
            {"cost_code_id": old["id"], "amount": 0, "revenue_amount": 0},
            {"cost_code_id": live["id"], "amount": 600, "revenue_amount": 700},
        ],
    )
    assert r.status_code == 200, r.text
    assert _by_code(client, job["id"]) == {live["id"]: (600.0, 700.0)}
