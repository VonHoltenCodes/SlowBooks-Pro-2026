"""Union payroll, piece 5 (#1654): prevailing-wage jobs for shops that are
not union, on the same sheets.

A wage determination is a "local" of the kind prevailing_wage: its
classifications and wages are its sheet, its fringes are its funds. A job
marked certified payroll required names the determination that governs it.
An hourly employee with no home local is paid, for hours on such a job, at
least the determination's wage for the entry's classification (overtime
1.5x of it), plus the fringes as cash in lieu at straight time for every
hour, less the employee's plan credit. A union employee on such a job is
paid by the home sheet; the run warns when the determination pays more.
Everyone else is paid exactly as before.

The book, every name and number made up:

  Test Determination 1 (prevailing wage), sheet from 2026-01-01:
    Laborer  $30, fringes $10/hr
    Operator $40, fringes $12/hr
  Test Local 30 (union): Laborer $28, Health (employer) $5/hr
  Test Owner's jobs: Test School (certified, Test Determination 1, first
    week ending Sat 2026-07-04), Test Shop (ordinary)
  Pay period 2026-07-05 to 2026-07-18 (biweekly), paid 2026-07-24.
"""

from decimal import Decimal

from app.models.certified_payroll import PayStubCertifiedEntry
from app.models.payroll import PayStub
from app.services import prevailing

D = Decimal
START, END, PAY = "2026-07-05", "2026-07-18", "2026-07-24"


def _ok(r, status=(200, 201)):
    assert r.status_code in ((status,) if isinstance(status, int) else status), r.text
    return r.json()


def _post(client, url, body=None):
    return _ok(client.post(url, json=body or {}))


def book(client, union=True):
    """The book above; its ids by name."""
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    det = _post(
        client,
        "/api/union/locals",
        {"name": "Test Determination 1", "kind": "prevailing_wage"},
    )
    lab = _post(
        client,
        f"/api/union/locals/{det['id']}/classifications",
        {"name": "Laborer", "sort_order": 10},
    )
    op = _post(
        client,
        f"/api/union/locals/{det['id']}/classifications",
        {"name": "Operator", "sort_order": 20},
    )
    fringe = _post(
        client,
        f"/api/union/locals/{det['id']}/funds",
        {"name": "Fringe benefits", "paid_by": "employer", "basis": "hours_worked"},
    )
    sheet = _post(
        client,
        f"/api/union/locals/{det['id']}/sheets",
        {"label": "Determination 2026", "effective_from": "2026-01-01"},
    )
    _ok(
        client.put(
            f"/api/union/sheets/{sheet['id']}/grid",
            json={
                "wages": [
                    {"classification_id": lab["id"], "method": "amount", "value": "30"},
                    {"classification_id": op["id"], "method": "amount", "value": "40"},
                ],
                "cells": [
                    {
                        "fund_id": fringe["id"],
                        "classification_id": lab["id"],
                        "rate": "10",
                    },
                    {
                        "fund_id": fringe["id"],
                        "classification_id": op["id"],
                        "rate": "12",
                    },
                ],
            },
        )
    )
    owner = _post(client, "/api/customers", {"name": "Test Owner"})
    school = _post(
        client, "/api/jobs", {"customer_id": owner["id"], "name": "Test School"}
    )
    shop = _post(client, "/api/jobs", {"customer_id": owner["id"], "name": "Test Shop"})
    _ok(
        client.put(
            f"/api/union/certified/jobs/{school['id']}",
            json={
                "first_week_ending": "2026-07-04",
                "determination_local_id": det["id"],
                "project_number": "P-100",
                "awarding_party": "Test Agency",
                "role": "sub",
                "project_location": "100 Example Road, Testville",
            },
        )
    )
    b = {
        "det": det["id"],
        "lab": lab["id"],
        "op": op["id"],
        "fringe": fringe["id"],
        "school": school["id"],
        "shop": shop["id"],
    }
    if union:
        loc = _post(client, "/api/union/locals", {"name": "Test Local 30"})
        ulab = _post(
            client,
            f"/api/union/locals/{loc['id']}/classifications",
            {"name": "Laborer", "sort_order": 10},
        )
        health = _post(
            client,
            f"/api/union/locals/{loc['id']}/funds",
            {"name": "Health", "paid_by": "employer", "basis": "hours_worked"},
        )
        us = _post(
            client,
            f"/api/union/locals/{loc['id']}/sheets",
            {"label": "Local sheet", "effective_from": "2026-01-01"},
        )
        _ok(
            client.put(
                f"/api/union/sheets/{us['id']}/grid",
                json={
                    "wages": [
                        {
                            "classification_id": ulab["id"],
                            "method": "amount",
                            "value": "28",
                        }
                    ],
                    "cells": [{"fund_id": health["id"], "rate": "5"}],
                },
            )
        )
        b.update(local=loc["id"], ulab=ulab["id"], health=health["id"])
    return b


def person(client, first, rate=25, **kw):
    body = {
        "first_name": first,
        "last_name": "Example",
        "pay_type": "hourly",
        "pay_rate": rate,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "TX",
    }
    body.update(kw)
    return _post(client, "/api/employees", body)


def entry(client, emp_id, day, job, approve=True, **body):
    te = _post(
        client,
        "/api/time-entries",
        {"employee_id": emp_id, "date": day, "job_id": job, **body},
    )
    if approve:
        _post(client, f"/api/time-entries/{te['id']}/submit")
        _post(client, f"/api/time-entries/{te['id']}/approve")
    return te


def run(client, *emp_ids, start=START, end=END, pay=PAY):
    return client.post(
        "/api/payroll",
        json={
            "period_start": start,
            "period_end": end,
            "pay_date": pay,
            "stubs": [{"employee_id": e, "use_time_entries": True} for e in emp_ids],
        },
    )


def ned_time(client, b, emp_id):
    """Ned's period: Laborer and Operator on the school, a day on the shop,
    week two on the school, and an entry left unapproved."""
    lab, op = b["lab"], b["op"]
    return [
        entry(
            client,
            emp_id,
            "2026-07-06",
            b["school"],
            union_classification_id=lab,
            hours_regular=8,
        ),
        entry(
            client,
            emp_id,
            "2026-07-07",
            b["school"],
            union_classification_id=lab,
            hours_regular=8,
            hours_overtime=2,
        ),
        entry(client, emp_id, "2026-07-08", b["shop"], hours_regular=8),
        entry(
            client,
            emp_id,
            "2026-07-09",
            b["school"],
            union_classification_id=op,
            hours_regular=4,
        ),
        entry(
            client,
            emp_id,
            "2026-07-10",
            b["school"],
            approve=False,
            union_classification_id=lab,
            hours_regular=6,
        ),
        entry(
            client,
            emp_id,
            "2026-07-13",
            b["school"],
            union_classification_id=op,
            hours_regular=8,
        ),
    ]


# Ned, $25 an hour, no home local:
#   Laborer  16 reg + 2 OT at $30: 480 + 90 = 570; cash $10 x 18 = 180
#   Operator 12 reg at $40: 480;                   cash $12 x 12 = 144
#   Shop      8 reg at his own $25:                200
NED_GROSS = D("1574.00")


def _stub(pay):
    return pay["stubs"][0]


# ── the arithmetic ─────────────────────────────────────────────────────


def test_a_non_union_employee_is_paid_the_determination_with_cash_in_lieu(
    client, seed_accounts, db_session
):
    b = book(client)
    ned = person(client, "Ned")
    ned_time(client, b, ned["id"])
    pay = _ok(run(client, ned["id"]))
    stub = _stub(pay)
    assert D(str(stub["gross_pay"])) == NED_GROSS
    # the stub's hours are every hour paid (the unapproved day is not)
    assert D(str(stub["regular_hours"])) == D("36")
    assert D(str(stub["overtime_hours"])) == D("2")
    notes = " ".join(stub["notes"])
    assert "Prevailing wage on Test School (Test Determination 1)" in notes
    assert "16.00 regular, 2.00 overtime hours as Laborer at $30.00" in notes
    assert "cash in lieu of fringes $10.00 for each of 18.00 hours" in notes
    assert "= $180.00" in notes and "= $144.00" in notes
    # frozen: every entry with a job, the determination's on the school
    rows = (
        db_session.query(PayStubCertifiedEntry)
        .filter_by(pay_stub_id=stub["id"])
        .order_by(PayStubCertifiedEntry.work_date)
        .all()
    )
    assert [(str(r.work_date), r.kind, r.rate, r.cash_fringe_rate) for r in rows] == [
        ("2026-07-06", "prevailing", D("30"), D("10")),
        ("2026-07-07", "prevailing", D("30"), D("10")),
        ("2026-07-08", "own_rate", D("25"), None),
        ("2026-07-09", "prevailing", D("40"), D("12")),
        ("2026-07-13", "prevailing", D("40"), D("12")),
    ]
    # the stub PDF's earnings: the own-rate rest, each group and its cash
    from app.services.prevailing import earning_lines

    got = earning_lines(db_session.get(PayStub, stub["id"]))
    assert [(x["label"], x["amount"]) for x in got] == [
        ("Hours at own pay rate", D("200.00")),
        (
            "Laborer (prevailing wage, Test School): 16.00 reg, 2.00 OT hrs at $30.00",
            D("570.00"),
        ),
        ("Cash in lieu of fringes (Laborer): 18.00 hrs at $10.00", D("180.00")),
        (
            "Operator (prevailing wage, Test School): 12.00 reg hrs at $40.00",
            D("480.00"),
        ),
        ("Cash in lieu of fringes (Operator): 12.00 hrs at $12.00", D("144.00")),
    ]
    pdf = client.get(f"/api/payroll/{pay['id']}/paystub/{stub['id']}")
    assert pdf.status_code == 200


def test_overtime_premium_on_the_wage_and_cash_at_straight_time(client, seed_accounts):
    b = book(client, union=False)
    dot = person(client, "Dot")
    entry(
        client,
        dot["id"],
        "2026-07-06",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
        hours_overtime=2,
        hours_doubletime=1,
    )
    stub = _stub(_ok(run(client, dot["id"])))
    # 8 x 30 + 2 x 45 + 1 x 60 = 390; cash 10 x 11 = 110 (never 1.5x)
    assert D(str(stub["gross_pay"])) == D("500.00")


def test_the_plan_credit_reduces_the_cash(client, seed_accounts):
    b = book(client, union=False)
    pat = person(client, "Pat")
    _ok(
        client.put(
            f"/api/union/certified/plan-credits/{pat['id']}",
            json={"hourly_credit": "4", "note": "Test health plan, $4 an hour"},
        )
    )
    credits = _ok(client.get("/api/union/certified/plan-credits"))["credits"]
    assert credits == [
        {
            "employee_id": pat["id"],
            "employee_name": "Pat Example",
            "hourly_credit": 4.0,
            "note": "Test health plan, $4 an hour",
        }
    ]
    entry(
        client,
        pat["id"],
        "2026-07-06",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
    )
    stub = _stub(_ok(run(client, pat["id"])))
    # 8 x 30 = 240; cash (10 - 4) x 8 = 48
    assert D(str(stub["gross_pay"])) == D("288.00")
    assert "less the plan credit of $4.00" in " ".join(stub["notes"])
    # a credit above the fringes owes no cash
    _ok(
        client.put(
            f"/api/union/certified/plan-credits/{pat['id']}",
            json={"hourly_credit": "12"},
        )
    )
    entry(
        client,
        pat["id"],
        "2026-07-13",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
    )
    stub = _stub(_ok(run(client, pat["id"], start="2026-07-12")))
    assert D(str(stub["gross_pay"])) == D("240.00")


def test_a_higher_own_rate_stands(client, seed_accounts, db_session):
    b = book(client, union=False)
    rae = person(client, "Rae", rate=35)
    entry(
        client,
        rae["id"],
        "2026-07-06",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
        hours_overtime=2,
    )
    stub = _stub(_ok(run(client, rae["id"])))
    # 8 x 35 + 2 x 52.50 = 385; cash 10 x 10 = 100
    assert D(str(stub["gross_pay"])) == D("485.00")
    row = (
        db_session.query(PayStubCertifiedEntry).filter_by(pay_stub_id=stub["id"]).one()
    )
    assert (row.rate, row.determination_wage, row.own_rate) == (
        D("35"),
        D("30"),
        D("35"),
    )
    assert "the employee's own rate, above the determination's $30.00" in " ".join(
        stub["notes"]
    )


def test_an_entry_with_no_classification_is_refused_then_remembered(
    client, seed_accounts
):
    b = book(client, union=False)
    eve = person(client, "Eve")
    entry(client, eve["id"], "2026-07-06", b["school"], hours_regular=8)
    r = run(client, eve["id"])
    assert r.status_code == 422
    assert "Eve Example's time on 2026-07-06 on Test School can't be paid" in r.text
    assert "Choose the classification on the time entry" in r.text
    # remembered for Eve on the job: the entry naming none is paid at it
    _ok(
        client.put(
            "/api/union/certified/classifications",
            json={
                "employee_id": eve["id"],
                "job_id": b["school"],
                "determination_classification_id": b["op"],
            },
        )
    )
    stub = _stub(_ok(run(client, eve["id"])))
    assert D(str(stub["gross_pay"])) == D("416.00")  # 8 x 40 + 8 x 12


def test_time_entry_classification_rules(client, seed_accounts):
    b = book(client)
    ned = person(client, "Ned")
    # a determination's classification on a job it does not govern
    r = client.post(
        "/api/time-entries",
        json={
            "employee_id": ned["id"],
            "date": "2026-07-06",
            "job_id": b["shop"],
            "union_classification_id": b["lab"],
            "hours_regular": 8,
        },
    )
    assert r.status_code == 422 and "Test Determination 1" in r.json()["detail"]
    # a union employee can't name one: paid from the home sheet
    uma = person(
        client, "Uma", union_local_id=b["local"], union_classification_id=b["ulab"]
    )
    r = client.post(
        "/api/time-entries",
        json={
            "employee_id": uma["id"],
            "date": "2026-07-06",
            "job_id": b["school"],
            "union_classification_id": b["lab"],
            "hours_regular": 8,
        },
    )
    assert r.status_code == 422 and "home local" in r.json()["detail"]
    # a determination is no one's home local
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Ivy",
            "last_name": "Example",
            "pay_type": "hourly",
            "pay_rate": 20,
            "union_local_id": b["det"],
        },
    )
    assert r.status_code == 422 and "wage determination" in r.json()["detail"]
    # nor can a home local become one
    r = client.put(f"/api/union/locals/{b['local']}", json={"kind": "prevailing_wage"})
    assert r.status_code == 409


def test_a_union_employee_is_paid_by_the_home_sheet_and_warned(
    client, seed_accounts, db_session
):
    b = book(client)
    uma = person(
        client, "Uma", union_local_id=b["local"], union_classification_id=b["ulab"]
    )
    entry(client, uma["id"], "2026-07-06", b["school"], hours_regular=8)
    pay = _ok(run(client, uma["id"]))
    stub = _stub(pay)
    assert D(str(stub["gross_pay"])) == D("224.00")  # 8 x 28: pay not changed
    warned = " ".join(pay["warnings"])
    # determination Laborer 30 + 10 = 40; home sheet 28 + 5 = 33; 7 less
    assert (
        "Uma Example: on Test School the wage determination Test Determination 1 "
        "pays Laborer $30.00 plus $10.00 fringes, $40.00 an hour; the home sheet "
        "paid Laborer $28.00 plus $5.00 to the employer funds, $33.00 an hour, "
        "$7.00 an hour less."
    ) in warned
    assert any("$7.00 an hour less" in n for n in stub["notes"])
    row = (
        db_session.query(PayStubCertifiedEntry).filter_by(pay_stub_id=stub["id"]).one()
    )
    assert (row.kind, row.rate, row.classification_name) == (
        "union",
        D("28"),
        "Laborer",
    )


def test_a_union_employee_with_no_comparable_classification_is_told(
    client, seed_accounts
):
    b = book(client)
    _ok(client.put(f"/api/union/classifications/{b['ulab']}", json={"name": "Helper"}))
    uma = person(
        client, "Uma", union_local_id=b["local"], union_classification_id=b["ulab"]
    )
    entry(client, uma["id"], "2026-07-06", b["school"], hours_regular=8)
    pay = _ok(run(client, uma["id"]))
    assert "has no classification named Helper" in " ".join(pay["warnings"])
    # chosen for her on the job, the comparison runs
    _ok(
        client.put(
            "/api/union/certified/classifications",
            json={
                "employee_id": uma["id"],
                "job_id": b["school"],
                "determination_classification_id": b["lab"],
            },
        )
    )
    _ok(client.delete(f"/api/payroll/{pay['id']}"))
    pay = _ok(run(client, uma["id"]))
    assert "$7.00 an hour less" in " ".join(pay["warnings"])


# ── nobody else changes ───────────────────────────────────────────────


_COLUMNS = (
    "hours",
    "regular_hours",
    "overtime_hours",
    "doubletime_hours",
    "gross_pay",
    "federal_tax",
    "state_tax",
    "state_other_employee",
    "ss_tax",
    "medicare_tax",
    "pretax_deductions",
    "posttax_deductions",
    "net_pay",
    "employer_ss_tax",
    "employer_medicare_tax",
    "futa_tax",
    "suta_tax",
    "employer_benefits",
)


def test_a_non_union_employee_on_an_ordinary_job_is_paid_as_before(
    client, seed_accounts, db_session
):
    """Before and after: Al with the switch on in a company with a
    determination job, Bo the same with the switch off. Same figures,
    same detail, nothing from this piece in it."""
    b = book(client)
    al = person(client, "Al")
    bo = person(client, "Bo")
    for who in (al, bo):
        entry(
            client,
            who["id"],
            "2026-07-06",
            b["shop"],
            hours_regular=8,
            hours_overtime=1,
        )
        entry(client, who["id"], "2026-07-07", None, hours_regular=4)
    on = _stub(_ok(run(client, al["id"])))
    _ok(client.put("/api/settings", json={"feature_union_payroll": "false"}))
    off = _stub(_ok(run(client, bo["id"])))
    for col in _COLUMNS:
        assert on[col] == off[col], col
    assert D(str(on["gross_pay"])) == D("337.50")  # 12 x 25 + 1 x 37.50
    a = db_session.get(PayStub, on["id"])
    o = db_session.get(PayStub, off["id"])
    assert a.detail_json == o.detail_json
    assert prevailing.NOTE_PREFIX not in a.detail_json
    # the switch on keeps the entry with a job for the weekly report
    assert [
        r.kind
        for r in db_session.query(PayStubCertifiedEntry).filter_by(pay_stub_id=on["id"])
    ] == ["own_rate"]
    assert (
        db_session.query(PayStubCertifiedEntry).filter_by(pay_stub_id=off["id"]).count()
        == 0
    )


def test_a_determination_charged_by_percent_of_gross_is_refused(client, seed_accounts):
    b = book(client, union=False)
    _ok(client.put(f"/api/union/funds/{b['fringe']}", json={"basis": "percent_gross"}))
    ned = person(client, "Ned")
    entry(
        client,
        ned["id"],
        "2026-07-06",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
    )
    r = run(client, ned["id"])
    assert r.status_code == 422
    assert "amount per hour or a percent of the straight-time rate" in r.text


def test_the_local_kind_is_on_the_local(client, seed_accounts):
    b = book(client)
    locals_ = {x["name"]: x["kind"] for x in _ok(client.get("/api/union/locals"))}
    assert locals_ == {
        "Test Determination 1": "prevailing_wage",
        "Test Local 30": "union",
    }
    dets = _ok(client.get("/api/union/certified/determinations"))["determinations"]
    assert [(d["name"], [c["name"] for c in d["classifications"]]) for d in dets] == [
        ("Test Determination 1", ["Laborer", "Operator"])
    ]
    r = client.post("/api/union/locals", json={"name": "X", "kind": "other"})
    assert r.status_code == 422
    assert b["det"]
