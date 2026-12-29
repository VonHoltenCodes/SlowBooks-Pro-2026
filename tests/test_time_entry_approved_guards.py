"""What a person approved stays as approved.

An approval covers a time entry as it stood, and a pay run pays approved
entries only. So for time the office entered:

- an approved entry takes no change until it is rejected (a PUT that sends
  every value back as it stands is still no change);
- submit moves a draft or a rejected entry to submitted, and is refused on
  an approved entry, on one a pay run holds and on one posted to a job;
- reject is refused on an entry a pay run holds, and a rejected entry
  carries no approver.

Time an employee entered in the portal keeps its own weekly workflow.
"""

from tests.test_weekly_timesheets_followup_1805 import approved_week

START, END, PAY_DATE = "2026-07-06", "2026-07-19", "2026-07-24"
DAY = "2026-07-08"


def _hourly(client, **extra):
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Robin",
            "last_name": "Mason",
            "pay_type": "hourly",
            "pay_rate": 30,
            **extra,
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _log(client, emp_id, hours=8, **extra):
    r = client.post(
        "/api/time-entries",
        json={"employee_id": emp_id, "date": DAY, "hours_regular": hours, **extra},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _do(client, entry_id, action):
    return client.post(
        f"/api/time-entries/{entry_id}/{action}",
        **({"json": {}} if action == "approve" else {}),
    )


def _approved(client, emp_id, **extra):
    entry = _log(client, emp_id, **extra)
    assert _do(client, entry["id"], "submit").status_code == 200
    r = _do(client, entry["id"], "approve")
    assert r.status_code == 200, r.text
    return r.json()


def _get(client, entry_id):
    return next(
        e for e in client.get("/api/time-entries").json() if e["id"] == entry_id
    )


def _summary(client):
    r = client.get(
        "/api/time-entries/summary",
        params={"period_start": START, "period_end": END},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _on_a_pay_run(client, emp_id):
    entry = _approved(client, emp_id)
    r = client.post(
        "/api/payroll",
        json={
            "period_start": START,
            "period_end": END,
            "pay_date": PAY_DATE,
            "stubs": [{"employee_id": emp_id, "use_time_entries": True}],
        },
    )
    assert r.status_code == 201, r.text
    assert _get(client, entry["id"])["pay_run_id"] == r.json()["id"]
    return entry["id"]


def _posted_to_a_job(client, seed_customer):
    assert client.post("/api/cost-types/setup-offsets").status_code == 200
    job = client.post(
        "/api/jobs", json={"customer_id": seed_customer.id, "name": "Barn"}
    ).json()
    emp = _hourly(client, cost_rate=40)
    entry = _approved(client, emp, job_id=job["id"])
    posted = _do(client, entry["id"], "post-to-job")
    assert posted.status_code == 200, posted.text
    return entry["id"]


# ── PUT on an approved entry ───────────────────────────────────────────────


def test_an_approved_entry_takes_no_change_of_hours(client):
    entry = _approved(client, _hourly(client))
    r = client.put(f"/api/time-entries/{entry['id']}", json={"hours_regular": 12})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        "This time entry is approved. Reject it, change it and submit it again."
    )
    after = _get(client, entry["id"])
    assert after["hours_regular"] == 8
    assert after["status"] == "approved"
    assert after["approved_by"] == "admin"


def test_an_approved_entry_takes_no_change_of_any_other_field(client):
    entry = _approved(client, _hourly(client))
    url = f"/api/time-entries/{entry['id']}"
    for change in (
        {"date": "2026-07-09"},
        {"hours_overtime": 1},
        {"notes": "a second look"},
        {"billable": True},
        {"union_second_wage": True},
    ):
        r = client.put(url, json=change)
        assert r.status_code == 409, (change, r.text)
        assert "Reject it, change it and submit it again" in r.json()["detail"]
    assert _get(client, entry["id"]) == entry


def test_a_put_that_changes_nothing_on_an_approved_entry_answers_200(client):
    entry = _approved(client, _hourly(client), notes="as worked")
    url = f"/api/time-entries/{entry['id']}"
    assert client.put(url, json={}).status_code == 200
    # the whole entry sent back as it was read
    r = client.put(
        url,
        json={
            "date": entry["date"],
            "hours_regular": 8.0,
            "hours_overtime": 0,
            "hours_doubletime": 0,
            "notes": "as worked",
            "billable": False,
            "job_id": None,
            "union_extra_ids": [],
            "status": "approved",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json() == entry


def test_a_status_change_by_put_keeps_its_own_refusal(client):
    entry = _approved(client, _hourly(client))
    r = client.put(f"/api/time-entries/{entry['id']}", json={"status": "draft"})
    assert r.status_code == 400, r.text
    assert "Status cannot be changed here" in r.json()["detail"]


def test_a_draft_and_a_submitted_entry_are_still_changed(client):
    emp = _hourly(client)
    entry = _log(client, emp)
    url = f"/api/time-entries/{entry['id']}"
    assert client.put(url, json={"hours_regular": 7}).json()["hours_regular"] == 7
    assert _do(client, entry["id"], "submit").status_code == 200
    assert client.put(url, json={"hours_regular": 6}).json()["hours_regular"] == 6


def test_reject_change_submit_approve_is_the_way_to_correct_approved_time(client):
    emp = _hourly(client)
    entry = _approved(client, emp)
    url = f"/api/time-entries/{entry['id']}"
    assert _do(client, entry["id"], "reject").status_code == 200
    r = client.put(url, json={"hours_regular": 6})
    assert r.status_code == 200, r.text
    assert _do(client, entry["id"], "submit").json()["status"] == "submitted"
    again = _do(client, entry["id"], "approve").json()
    assert again["status"] == "approved"
    assert again["hours_regular"] == 6
    assert again["approved_by"] == "admin"
    assert [(s["regular"], s["entry_count"]) for s in _summary(client)] == [(6.0, 1)]


# ── Submit ─────────────────────────────────────────────────────────────────


def test_submit_from_draft_and_a_repeat_submit(client):
    entry = _log(client, _hourly(client))
    first = _do(client, entry["id"], "submit")
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "submitted"
    again = _do(client, entry["id"], "submit")
    assert again.status_code == 200, again.text
    assert again.json() == first.json()


def test_submit_from_rejected(client):
    entry = _log(client, _hourly(client))
    assert _do(client, entry["id"], "submit").status_code == 200
    assert _do(client, entry["id"], "reject").json()["status"] == "rejected"
    r = _do(client, entry["id"], "submit")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "submitted"


def test_submit_is_refused_on_an_approved_entry_and_the_pay_period_stands(client):
    emp = _hourly(client)
    entry = _approved(client, emp)
    before = _summary(client)
    assert [(s["regular"], s["pending_count"]) for s in before] == [(8.0, 0)]
    r = _do(client, entry["id"], "submit")
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        "Time entry is already approved. Reject it first to send it back."
    )
    assert _summary(client) == before
    assert _get(client, entry["id"]) == entry


def test_submit_is_refused_on_an_entry_on_a_pay_run(client, seed_accounts):
    entry_id = _on_a_pay_run(client, _hourly(client))
    before = _get(client, entry_id)
    r = _do(client, entry_id, "submit")
    assert r.status_code == 400, r.text
    assert "locked to a pay run and cannot be submitted again" in r.json()["detail"]
    assert _get(client, entry_id) == before


def test_submit_is_refused_on_an_entry_posted_to_a_job(
    client, seed_accounts, seed_customer
):
    entry_id = _posted_to_a_job(client, seed_customer)
    before = _get(client, entry_id)
    r = _do(client, entry_id, "submit")
    assert r.status_code == 400, r.text
    assert "costed to a job and cannot be submitted again" in r.json()["detail"]
    assert _get(client, entry_id) == before


# ── Reject ─────────────────────────────────────────────────────────────────


def test_reject_clears_the_approver(client):
    entry = _approved(client, _hourly(client))
    assert entry["approved_by"] == "admin" and entry["approved_at"]
    r = _do(client, entry["id"], "reject")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"
    assert r.json()["approved_by"] is None
    assert r.json()["approved_at"] is None
    assert _summary(client) == []


def test_reject_is_refused_on_an_entry_on_a_pay_run(client, seed_accounts):
    entry_id = _on_a_pay_run(client, _hourly(client))
    before = _get(client, entry_id)
    r = _do(client, entry_id, "reject")
    assert r.status_code == 400, r.text
    assert "locked to a pay run and cannot be rejected" in r.json()["detail"]
    assert "Void the pay run first" in r.json()["detail"]
    assert _get(client, entry_id) == before
    assert before["status"] == "approved"


def test_reject_still_takes_a_posted_job_cost_back(
    client, seed_accounts, seed_customer
):
    entry_id = _posted_to_a_job(client, seed_customer)
    r = _do(client, entry_id, "reject")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"
    assert r.json()["job_cost_id"] is None
    assert r.json()["approved_by"] is None


# ── Portal time keeps its own workflow ─────────────────────────────────────


def test_a_portal_row_behaves_as_before(client, db_session):
    _, _, week, _ = approved_week(client, db_session)
    row = week["entries"][0]
    url = f"/api/time-entries/{row['id']}"
    # an administrator still sets the coding of an approved portal row
    assert client.put(url, json={"cost_code_id": None}).status_code == 200
    assert client.put(url, json={"union_second_wage": True}).status_code == 200
    # and what the employee entered is refused in the portal's own words
    r = client.put(url, json={"hours_regular": 3})
    assert r.status_code == 409, r.text
    assert "entered this time in the portal" in r.json()["detail"]
    for action in ("submit", "approve", "reject"):
        r = _do(client, row["id"], action)
        assert r.status_code == 409, (action, r.text)
        assert "reviewed a week at a time" in r.json()["detail"]
    after = _get(client, row["id"])
    assert after["status"] == "approved"
    assert after["union_second_wage"] is True
