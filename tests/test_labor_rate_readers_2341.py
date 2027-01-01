"""Who reads an employee's rate in job labor (2.34.1).

An employee's pay is an administrator's: ``/api/employees`` blanks it for a
bookkeeper and a read-only sign-in and is refused to an accountant. Time
posts to a job at the employee's rate, so the same rule holds wherever job
labor is read. A reader without payroll access, signed in or on an API
token, reads a labor line's hours and amount without its rate and without
who it is, in job costs, a job's transactions, the cost detail, the
journal, the Profit & Loss detail, search, Activity and the audit log, and
reads a field ticket's labor at its bill rate only. An administrator, and
a token allowed to run payroll, reads all of it. A new labor line's text
says the hours and not the rate; a line stored before 2.34.1 is cleaned as
it is read.
"""

import re
import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.field_tickets import FieldTicketLine
from app.models.job_costing import JobCostLine
from app.models.transactions import TransactionLine
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import labor_text
from tests.test_audit_hr_rows import _package_audit
from tests.test_rbac_users import _login_as, _mk_user

FIRST, LAST = "Zebulon", "Quillhaven"
NAME = f"{FIRST} {LAST}"
RATE = "37.13"
_CLOCK_TIME = re.compile(r"\d{2}:\d{2}:\d{2}(\.\d+)?")


def _rate_in(text):
    """Whether the rate is in an answer. Times of day are taken out first: an
    audit row stamped at 04:01:37.131474 holds the rate's digits by chance."""
    return RATE in _CLOCK_TIME.sub("", text)


AMOUNT = "297.04"  # 8 hours at the rate
TOTAL = "356.45"  # with the 20% burden
WITHOUT = [ROLE_BOOKKEEPER, ROLE_READONLY, ROLE_ACCOUNTANT]
HOW = ["sign-in", "token"]
LABOR = re.compile(r"Labor: 8(\.0+)? cost hrs")


def _ok(r, *codes):
    assert r.status_code in (codes or (200, 201)), r.text
    return r.json()


@pytest.fixture
def books(client, seed_accounts, seed_customer):
    """A construction company with one employee's day posted to a job, and
    a T&M ticket an administrator wrote for the same employee."""
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    types = {t["code"]: t for t in _ok(client.post("/api/cost-types/setup-offsets"))}
    _ok(client.put(f"/api/cost-types/{types['labor']['id']}", json={"burden_pct": 20}))
    job = _ok(
        client.post("/api/jobs", json={"customer_id": seed_customer.id, "name": "Barn"})
    )
    emp = _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": FIRST,
                "last_name": LAST,
                "pay_type": "hourly",
                "pay_rate": RATE,
            },
        )
    )
    entry = _ok(
        client.post(
            "/api/time-entries",
            json={
                "employee_id": emp["id"],
                "date": "2026-11-03",
                "hours_regular": 8,
                "job_id": job["id"],
            },
        )
    )
    _ok(client.post(f"/api/time-entries/{entry['id']}/submit"))
    _ok(
        client.post(
            f"/api/time-entries/{entry['id']}/approve", json={"approved_by": "admin"}
        )
    )
    posted = _ok(client.post(f"/api/time-entries/{entry['id']}/post-to-job"))
    cost = _ok(client.get(f"/api/job-costs/{posted['job_cost_id']}"))
    ticket = _ok(
        client.post(
            "/api/field-tickets",
            json={
                "job_id": job["id"],
                "kind": "tm",
                "date": "2026-11-03",
                "lines": [
                    {
                        "line_type": "labor",
                        "employee_id": emp["id"],
                        "quantity": 3,
                        "bill_rate": 95,
                    }
                ],
            },
        )
    )
    return {"job": job, "emp": emp, "cost": cost, "ticket": ticket}


def _as_stored_before(db):
    """Put the rate back into the stored text, as a line posted before
    2.34.1 has it: on the job cost line, its ledger memos and the audit
    log's snapshots of both."""

    def old(text):
        if text and text.endswith("cost hrs"):
            return f"{text} @ {RATE}00"
        return text

    for model in (JobCostLine, TransactionLine):
        for row in db.query(model).all():
            row.description = old(row.description)
    for row in db.query(AuditLog).all():
        for column in ("old_values", "new_values"):
            values = getattr(row, column)
            if isinstance(values, dict) and isinstance(values.get("description"), str):
                setattr(
                    row, column, {**values, "description": old(values["description"])}
                )
    db.commit()
    assert (
        db.query(TransactionLine)
        .filter(TransactionLine.description.like(f"%{NAME}: %cost hrs @ {RATE}%"))
        .count()
    )


def _reader(client, db, role, how, **token_fields):
    """A client of its own for the role: signed in, or on an API token."""
    c = TestClient(app)
    if how == "token":
        made = _ok(
            client.post(
                "/api/tokens",
                json={"label": f"t-{role}", "role": role, **token_fields},
            )
        )
        c.headers["Authorization"] = f"Bearer {made['token']}"
    else:
        word = secrets.token_urlsafe(16)
        _mk_user(db, f"u-{role}", word, role)
        _login_as(c, f"u-{role}", word)
    return c


def _ledger_reads(books):
    """Every read that carries a job cost line's text or a copy of it."""
    job_id = books["job"]["id"]
    dates = {"start_date": "2026-01-01", "end_date": "2026-12-31"}
    return [
        ("/api/job-costs", {}),
        (f"/api/job-costs/{books['cost']['id']}", {}),
        (f"/api/jobs/{job_id}/transactions", {}),
        (f"/api/jobs/{job_id}/cost-tree", {}),
        (f"/api/jobs/{job_id}/cost-tree/csv", {}),
        (f"/api/journal/{books['cost']['transaction_id']}", {}),
        ("/api/reports/profit-loss-detail", dates),
        ("/api/reports/profit-loss-detail/csv", dates),
        ("/api/activity", {"type": "job_cost", "id": books["cost"]["id"]}),
    ]


# ---- what is written ------------------------------------------------------


def test_a_new_labor_line_says_the_hours_and_not_the_rate(books, db_session):
    labor, burden = books["cost"]["lines"]
    assert re.fullmatch(rf"{NAME}: 8(\.0+)? cost hrs", labor["description"])
    # the rate is the line's own figure, for the reader who is given it
    assert float(labor["rate"]) == float(RATE)
    assert burden["is_burden"] is True
    stored = [
        text
        for (text,) in db_session.query(TransactionLine.description).all()
        if text and "cost hrs" in text
    ]
    assert stored and not [t for t in stored if "@" in t or RATE in t]
    snapshots = [
        str(row.new_values)
        for row in db_session.query(AuditLog).all()
        if "cost hrs" in str(row.new_values)
    ]
    assert snapshots and not [s for s in snapshots if "cost hrs @" in s]


def test_the_cleaning_leaves_other_text_alone():
    same = [
        "Rent: office",
        "Job cost JC-0001 - Barn",
        "Offset: Lumber",
        "Labor and materials — phase 2",
        "",
        None,
    ]
    assert [labor_text.without_pay(t) for t in same] == same
    assert (
        labor_text.without_pay(f"VOID: Offset: {NAME}: 8.00 cost hrs @ 37.1300")
        == "VOID: Offset: Labor: 8.00 cost hrs"
    )
    assert labor_text.without_pay(f"Labor burden 20% — {NAME}") == "Labor burden 20%"
    assert (
        labor_text.without_pay(f"Labor — {NAME} — 2026-11-03") == "Labor — 2026-11-03"
    )


# ---- job costs and every copy of their text -------------------------------


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("role", WITHOUT)
@pytest.mark.parametrize("stored", ["new", "before-2.34.1"])
def test_without_payroll_access_labor_reads_with_no_rate_and_no_name(
    client, db_session, books, role, how, stored
):
    if stored != "new":
        _as_stored_before(db_session)
    reader = _reader(client, db_session, role, how)
    for path, params in _ledger_reads(books):
        r = reader.get(path, params=params)
        assert r.status_code == 200, (path, r.text)
        assert not _rate_in(r.text), path
        assert LAST not in r.text, path
        assert "cost hrs @" not in r.text, path
    # the hours and the amount stay, and so do the job's totals
    cost = reader.get(f"/api/job-costs/{books['cost']['id']}").json()
    labor, burden = cost["lines"]
    assert LABOR.fullmatch(labor["description"])
    assert re.fullmatch(r"Labor burden 20(\.0+)?%", burden["description"])
    for line in (labor, burden):
        assert line["rate"] is None
        assert line["employee_id"] is None and line["time_entry_id"] is None
    assert float(labor["quantity"]) == 8 and float(labor["amount"]) == float(AMOUNT)
    assert cost["memo"] == "Labor — 2026-11-03"
    assert cost["total"] == books["cost"]["total"]
    rows = reader.get(f"/api/jobs/{books['job']['id']}/transactions").json()
    assert [r for r in rows if LABOR.fullmatch(r["description"])]
    # labor and its burden, in the job's totals
    assert TOTAL in reader.get(f"/api/jobs/{books['job']['id']}/cost-tree/csv").text


@pytest.mark.parametrize("stored", ["new", "before-2.34.1"])
def test_an_administrator_reads_the_rate_and_the_name(
    client, db_session, books, stored
):
    if stored != "new":
        _as_stored_before(db_session)
    for path, params in _ledger_reads(books):
        if path == "/api/activity" or path.endswith("/cost-tree/csv"):
            continue  # the entry's own events, and totals by cost code
        r = client.get(path, params=params)
        assert r.status_code == 200, (path, r.text)
        assert LAST in r.text, path
        if stored != "new":
            assert f"cost hrs @ {RATE}" in r.text, path
    labor = client.get(f"/api/job-costs/{books['cost']['id']}").json()["lines"][0]
    assert float(labor["rate"]) == float(RATE)
    assert labor["employee_id"] == books["emp"]["id"]


def test_a_token_allowed_to_run_payroll_reads_them_too(client, db_session, books):
    _as_stored_before(db_session)
    reader = _reader(client, db_session, ROLE_BOOKKEEPER, "token", allow_payroll=True)
    labor = reader.get(f"/api/job-costs/{books['cost']['id']}").json()["lines"][0]
    assert float(labor["rate"]) == float(RATE)
    assert labor["description"].startswith(f"{NAME}: ")
    assert labor["employee_id"] == books["emp"]["id"]


# ---- search ---------------------------------------------------------------


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("role", WITHOUT)
def test_search_does_not_find_labor_by_the_name_on_it(
    client, db_session, books, role, how
):
    _as_stored_before(db_session)
    reader = _reader(client, db_session, role, how)
    for words in (LAST, FIRST, "cost hrs", RATE):
        r = reader.get("/api/search", params={"q": words})
        assert r.status_code == 200, r.text
        assert "transactions" not in r.json(), words
        assert f"cost hrs @ {RATE}" not in r.text
    # the entry is still found by its own number, without the name
    found = reader.get("/api/search", params={"q": books["cost"]["number"]})
    hits = found.json().get("transactions")
    assert hits and LAST not in found.text and not _rate_in(found.text)


def test_search_finds_it_for_an_administrator(client, db_session, books):
    _as_stored_before(db_session)
    hits = client.get("/api/search", params={"q": LAST}).json()["transactions"]
    assert [h for h in hits if f"cost hrs @ {RATE}" in h["memo"]]


# ---- the audit log --------------------------------------------------------


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_ACCOUNTANT])
def test_the_audit_log_reads_labor_with_no_rate(client, db_session, books, role, how):
    _as_stored_before(db_session)
    reader = _reader(client, db_session, role, how)
    r = reader.get("/api/audit", params={"limit": 500})
    assert r.status_code == 200, r.text
    assert not _rate_in(r.text)
    by_table = {}
    for row in r.json():
        by_table.setdefault(row["table_name"], []).append(row)
    for table in ("job_cost_lines", "job_costs", "transaction_lines"):
        assert by_table[table], table
        assert LAST not in str(by_table[table]), table
    labor = [
        row["new_values"]
        for row in by_table["job_cost_lines"]
        if "cost hrs" in str(row["new_values"].get("description"))
    ]
    assert labor and all(LABOR.fullmatch(v["description"]) for v in labor)
    whole = [v for v in labor if "rate" in v]  # the line as it was posted
    assert whole and all(
        v["rate"] is None and v["employee_id"] is None and v["time_entry_id"] is None
        for v in whole
    )
    ticket_lines = [row["new_values"] for row in by_table["field_ticket_lines"]]
    assert ticket_lines and all(v["cost_rate"] is None for v in ticket_lines)
    # what is stored is what was written: only the reading is cleaned
    db_session.expire_all()
    assert [
        row
        for row in db_session.query(AuditLog).filter(
            AuditLog.table_name == "job_cost_lines"
        )
        if f"cost hrs @ {RATE}" in str(row.new_values)
    ]


def test_the_packages_audit_file_follows_the_reader(client, db_session, books):
    """The Accountant's Package carries the audit log as a file: the same
    rows, as the person making the package is given them."""
    _as_stored_before(db_session)
    whole = _package_audit(client)
    assert f"cost hrs @ {RATE}" in whole and LAST in whole
    theirs = _package_audit(_reader(client, db_session, ROLE_ACCOUNTANT, "sign-in"))
    assert "cost hrs" in theirs
    assert f"cost hrs @ {RATE}" not in theirs and f"{NAME}: " not in theirs


def test_the_audit_log_reads_whole_for_an_administrator(client, db_session, books):
    _as_stored_before(db_session)
    r = client.get("/api/audit", params={"table_name": "job_cost_lines", "limit": 500})
    assert f"{NAME}: " in r.text and f"cost hrs @ {RATE}" in r.text
    labor = [v["new_values"] for v in r.json() if v["new_values"].get("time_entry_id")]
    assert labor and labor[0]["employee_id"] == books["emp"]["id"]


# ---- field tickets --------------------------------------------------------


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("role", WITHOUT)
def test_a_ticket_reads_labor_at_its_bill_rate_only(
    client, db_session, books, role, how
):
    reader = _reader(client, db_session, role, how)
    listed = reader.get("/api/field-tickets", params={"job_id": books["job"]["id"]})
    one = reader.get(f"/api/field-tickets/{books['ticket']['id']}")
    for r in (listed, one):
        assert r.status_code == 200, r.text
        assert not _rate_in(r.text)
    ticket = one.json()
    (line,) = ticket["lines"]
    assert line["cost_rate"] is None and line["cost_amount"] is None
    assert ticket["cost_total"] is None
    # a ticket is billed by who worked: the name and the bill side stay
    assert line["employee_name"] == NAME and line["employee_id"] == books["emp"]["id"]
    assert line["bill_rate"] == 95 and line["bill_amount"] == 285
    assert ticket["bill_total"] == 285


def test_an_administrator_reads_a_tickets_cost(client, books):
    ticket = client.get(f"/api/field-tickets/{books['ticket']['id']}").json()
    (line,) = ticket["lines"]
    assert line["cost_rate"] == float(RATE)
    assert line["cost_amount"] == pytest.approx(3 * float(RATE))
    assert ticket["cost_total"] == pytest.approx(3 * float(RATE))


@pytest.mark.parametrize("how", HOW)
def test_a_bookkeeper_makes_reads_edits_and_bills_a_ticket(
    client, db_session, books, how
):
    keeper = _reader(client, db_session, ROLE_BOOKKEEPER, how)
    labor = {"line_type": "labor", "employee_id": books["emp"]["id"], "quantity": 2}
    body = {"job_id": books["job"]["id"], "kind": "tm", "date": "2026-11-04"}
    # a blank bill rate would be worked out from the cost rate: it is asked for
    refused = keeper.post("/api/field-tickets", json={**body, "lines": [labor]})
    assert refused.status_code == 422, refused.text
    assert "bill rate" in refused.json()["detail"] and not _rate_in(refused.text)
    made = keeper.post(
        "/api/field-tickets", json={**body, "lines": [{**labor, "bill_rate": 80}]}
    )
    assert made.status_code == 201, made.text
    assert not _rate_in(made.text)
    ticket = made.json()
    (line,) = ticket["lines"]
    assert line["cost_rate"] is None and line["cost_amount"] is None
    assert line["bill_rate"] == 80 and ticket["bill_total"] == 160
    # the cost side is filled in all the same, for job costing
    stored = db_session.get(FieldTicketLine, line["id"])
    assert float(stored.cost_rate) == float(RATE)

    # the form sends the line back as it read it: the rates it has stay
    again = keeper.put(
        f"/api/field-tickets/{ticket['id']}",
        json={"description": "Day two", "lines": [{**labor, "quantity": 4}]},
    )
    assert again.status_code == 200, again.text
    assert not _rate_in(again.text)
    (line,) = again.json()["lines"]
    assert line["bill_rate"] == 80 and line["bill_amount"] == 320
    db_session.expire_all()
    assert float(db_session.get(FieldTicketLine, line["id"]).cost_rate) == float(RATE)

    read = keeper.get(f"/api/field-tickets/{ticket['id']}")
    assert read.status_code == 200 and not _rate_in(read.text)
    signed = keeper.post(
        f"/api/field-tickets/{ticket['id']}/sign",
        json={"signed_by_name": "Pat Owner", "signed_at": "2026-11-05"},
    )
    assert signed.status_code == 200, signed.text
    billed = keeper.post("/api/field-tickets/bill", json={"ticket_ids": [ticket["id"]]})
    assert billed.status_code == 200, billed.text
    assert billed.json()["total"] == 320 and not _rate_in(billed.text)


def test_an_administrators_blank_rates_are_filled_in_as_before(client, books):
    made = client.post(
        "/api/field-tickets",
        json={
            "job_id": books["job"]["id"],
            "kind": "tm",
            "lines": [
                {
                    "line_type": "labor",
                    "employee_id": books["emp"]["id"],
                    "quantity": 1,
                }
            ],
        },
    )
    assert made.status_code == 201, made.text
    (line,) = made.json()["lines"]
    assert line["cost_rate"] == float(RATE) and line["bill_rate"] == float(RATE)


def test_a_change_order_from_a_ticket_lists_an_employees_labor_as_labor(client, books):
    ticket_id = books["ticket"]["id"]
    _ok(
        client.post(
            f"/api/field-tickets/{ticket_id}/sign",
            json={"signed_by_name": "Pat Owner", "signed_at": "2026-11-05"},
        )
    )
    made = _ok(
        client.post(
            "/api/field-tickets/make-change-order", json={"ticket_ids": [ticket_id]}
        )
    )
    (line,) = made["change_order"]["lines"]
    assert line["description"] == f"{books['ticket']['number']}: Labor"
    assert LAST not in str(made["change_order"])
