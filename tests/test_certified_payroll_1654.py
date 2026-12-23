"""Union payroll, piece 5 (#1654): the weekly certified payroll report.

One job marked "certified payroll required", one week: a row per employee
and classification (and rate), the seven days' straight and overtime hours,
the rates, the fringes, the gross on this project, and the pay period's
gross for all work, deductions and net; the Statement of Compliance; a CSV;
the printed document. Read from the processed pay runs' frozen records each
time, so a void changes it and the page says so.

The book is tests/test_prevailing_wage_1654.py's (every name and number
made up). Ned's hand-worked week ending Sat 2026-07-11 on Test School:

  Laborer   Mon 8, Tue 8 + 2 OT at $30 (OT $45), cash in lieu $10/hr:
            570 + 10 x 18 = $750.00
  Operator  Thu 4 at $40, cash in lieu $12/hr: 160 + 48 = $208.00
  Fri 6 hours never approved: left off and named.
The biweekly pay period 2026-07-05 to 2026-07-18 paid $1,574.00 gross.
"""

import csv
import io
import json
from decimal import Decimal

from app.models.audit import AuditLog
from app.routes._print import NO_BROWSER_HEADER
from app.services import employee_ssn
from tests.test_api_token_payroll_grant_755 import _bearer, _mint
from tests.test_employee_full_ssn_1654 import _never_holds, _number
from tests.test_prevailing_wage_1654 import (
    NED_GROSS,
    _ok,
    _post,
    book,
    entry,
    ned_time,
    person,
    run,
)

D = Decimal
WEEK = "2026-07-11"


def _report(client, job, week=WEEK, **extra):
    return client.get(
        "/api/union/certified/report",
        params={"job_id": job, "week_ending": week, **extra},
    )


def _processed(client, *emp_ids, **kw):
    pay = _ok(run(client, *emp_ids, **kw))
    _post(client, f"/api/payroll/{pay['id']}/process")
    return pay


def _ned(client, b, **kw):
    ned = person(client, "Ned", **kw)
    ned_time(client, b, ned["id"])
    pay = _processed(client, ned["id"])
    return ned, pay


def test_the_week_rows_days_and_totals(client, seed_accounts):
    b = book(client)
    ned, pay = _ned(client, b)
    assert D(str(pay["stubs"][0]["gross_pay"])) == NED_GROSS
    rep = _ok(_report(client, b["school"]))
    assert rep["payroll_number"] == 2  # first week ended 07-04
    assert [d["name"] for d in rep["days"]] == [
        "Sun",
        "Mon",
        "Tue",
        "Wed",
        "Thu",
        "Fri",
        "Sat",
    ]
    assert rep["days"][0]["date"] == "2026-07-05"
    lab, op = rep["lines"]
    assert lab["name"] == "Example, Ned" and lab["classification"] == "Laborer"
    assert lab["st"] == [0, 8, 8, 0, 0, 0, 0] and lab["ot"] == [0, 0, 2, 0, 0, 0, 0]
    assert (lab["total_st"], lab["total_ot"], lab["total_hours"]) == (16, 2, 18)
    assert (lab["rate_st"], lab["rate_ot"], lab["rate_dt"]) == (30, 45, None)
    assert (lab["cash_fringe"], lab["plan_fringe"]) == (10, None)
    assert lab["gross_project"] == 750.0
    assert op["classification"] == "Operator" and op["st"][4] == 4
    assert op["gross_project"] == 208.0 and op["cash_fringe"] == 12
    # the pay period's money once, on Ned's first line, labeled
    m = lab["money"]
    assert lab["first"] and not op["first"] and op["money"] is None
    assert m["gross_all_work"] == 1574.0
    assert m["covers_more_than_week"] is True
    assert m["periods"][0]["period_start"] == "2026-07-05"
    assert m["periods"][0]["period_end"] == "2026-07-18"
    stub = pay["stubs"][0]
    assert m["fica"] == round(stub["ss_tax"] + stub["medicare_tax"], 2)
    assert m["federal"] == stub["federal_tax"] and m["net"] == stub["net_pay"]
    assert round(m["gross_all_work"] - m["total_deductions"], 2) == m["net"]
    assert (rep["total_st"], rep["total_ot"], rep["total_gross_project"]) == (
        20,
        2,
        958.0,
    )
    # the unapproved Friday is left off and named, never estimated
    assert [(u["date"], u["hours"]) for u in rep["unpaid"]] == [("2026-07-10", 6.0)]
    assert "not on a pay run yet" in rep["unpaid"][0]["reason"]
    assert rep["no_work"] is False
    # the second week: Operator Monday
    rep2 = _ok(_report(client, b["school"], "2026-07-18"))
    assert rep2["payroll_number"] == 3
    (line,) = rep2["lines"]
    assert line["st"][1] == 8 and line["gross_project"] == 416.0


def test_a_union_row_shows_the_employer_funds_per_hour(client, seed_accounts):
    b = book(client)
    uma = person(
        client, "Uma", union_local_id=b["local"], union_classification_id=b["ulab"]
    )
    entry(client, uma["id"], "2026-07-08", b["school"], hours_regular=8)
    _processed(client, uma["id"])
    (line,) = _ok(_report(client, b["school"]))["lines"]
    assert line["classification"] == "Laborer" and line["rate_st"] == 28
    assert line["plan_fringe"] == 5.0 and line["cash_fringe"] is None
    assert line["gross_project"] == 224.0 and line["st"][3] == 8


def test_classification_typed_for_an_employee_with_none(client, seed_accounts):
    book(client, union=False)
    owner = _post(client, "/api/customers", {"name": "Sample Library District"})
    lib = _post(
        client, "/api/jobs", {"customer_id": owner["id"], "name": "Test Library"}
    )
    _ok(
        client.put(
            f"/api/union/certified/jobs/{lib['id']}",
            json={"first_week_ending": "2026-07-04"},
        )
    )
    al = person(client, "Al")
    entry(client, al["id"], "2026-07-06", lib["id"], hours_regular=8)
    _processed(client, al["id"])
    rep = _ok(_report(client, lib["id"]))
    (line,) = rep["lines"]
    assert (
        line["needs_classification"]
        and line["classification"] == "Classification needed"
    )
    assert rep["needs_classification"] == [
        {"employee_id": al["id"], "employee_name": "Example, Al"}
    ]
    assert line["rate_st"] == 25 and line["gross_project"] == 200.0
    _ok(
        client.put(
            "/api/union/certified/classifications",
            json={
                "employee_id": al["id"],
                "job_id": lib["id"],
                "classification": "Carpenter",
            },
        )
    )
    (line,) = _ok(_report(client, lib["id"]))["lines"]
    assert line["classification"] == "Carpenter" and not line["needs_classification"]


def test_weeks_and_numbering(client, seed_accounts):
    b = book(client)
    _ned(client, b)
    job = _ok(client.get(f"/api/union/certified/jobs/{b['school']}"))
    assert job["project_number"] == "P-100" and job["role"] == "sub"
    assert job["determination_name"] == "Test Determination 1"
    assert [
        (w["week_ending"], w["payroll_number"], w["saved"]) for w in job["weeks"]
    ] == [
        ("2026-07-18", 3, False),
        ("2026-07-11", 2, False),
    ]
    # a corrected number carries on to the weeks after it
    saved = _ok(
        client.put(
            "/api/union/certified/report",
            json={"job_id": b["school"], "week_ending": WEEK, "payroll_number": 7},
        )
    )
    assert saved["payroll_number"] == 7 and saved["saved"]
    assert _ok(_report(client, b["school"], "2026-07-18"))["payroll_number"] == 8
    # a week that is not one of the job's
    r = _report(client, b["school"], "2026-07-12")
    assert r.status_code == 422 and "Saturday" in r.json()["detail"]
    r = _report(client, b["school"], "2026-06-27")
    assert r.status_code == 422 and "first certified payroll week" in r.json()["detail"]
    r = _report(client, b["shop"])
    assert r.status_code == 422 and "not marked" in r.json()["detail"]
    jobs = _ok(client.get("/api/union/certified/jobs"))["jobs"]
    assert [j["job_name"] for j in jobs] == ["Test School"]


def test_no_work_performed_week(client, seed_accounts):
    b = book(client)
    rep = _ok(_report(client, b["school"], "2026-07-25"))
    assert rep["no_work"] is True and rep["lines"] == [] and rep["unpaid"] == []
    html = client.get(
        "/api/union/certified/report/print",
        params={"job_id": b["school"], "week_ending": "2026-07-25"},
    ).text
    assert "No work performed this week" in html
    assert "Statement of Compliance" in html


def test_the_statement_and_its_three_fringe_choices(client, seed_accounts):
    b = book(client)
    _ned(client, b)
    rep = _ok(_report(client, b["school"]))
    # cash in lieu and no union row: cash by default
    assert rep["statement"]["fringe_choice"] == "cash"
    assert "Social Security and Medicare" in rep["statement"]["deductions"]
    params = {"job_id": b["school"], "week_ending": WEEK}
    for choice in ("plans", "cash", "exceptions"):
        body = {
            "job_id": b["school"],
            "week_ending": WEEK,
            "fringe_choice": choice,
            "signer_name": "Sam Example",
            "signer_title": "Payroll Manager",
            "remarks": "Test remark",
        }
        if choice == "exceptions":
            body["exceptions"] = [
                {"classification": "Operator", "explanation": "Test plan pays part"},
                {"classification": "", "explanation": ""},
            ]
        saved = _ok(client.put("/api/union/certified/report", json=body))
        assert saved["statement"]["fringe_choice"] == choice
        html = client.get("/api/union/certified/report/print", params=params).text
        boxes = {
            "plans": '<span class="box">X</span>(a)',
            "cash": '<span class="box">X</span>(b)',
            "exceptions": '<span class="box">X</span>(c)',
        }
        for k, v in boxes.items():
            assert (v in html) == (k == choice), (choice, k)
    assert saved["statement"]["exceptions"] == [
        {"classification": "Operator", "explanation": "Test plan pays part"}
    ]
    assert "Test plan pays part" in html and "Test remark" in html
    assert "Sam Example, Payroll Manager" in html
    assert "Week Jul 05, 2026 to Jul 11, 2026" in html
    # the signer is remembered for the job's next week
    nxt = _ok(_report(client, b["school"], "2026-07-18"))
    assert nxt["statement"]["signer_name"] == "Sam Example"
    assert nxt["statement"]["signer_title"] == "Payroll Manager"
    r = client.put(
        "/api/union/certified/report",
        json={"job_id": b["school"], "week_ending": WEEK, "fringe_choice": "maybe"},
    )
    assert r.status_code == 422


def test_a_void_changes_the_report_and_the_page_says_so(client, seed_accounts):
    b = book(client)
    ned, pay = _ned(client, b)
    params = {"job_id": b["school"], "week_ending": WEEK}
    assert (
        client.get("/api/union/certified/report/pdf", params=params).status_code == 200
    )
    rep = _ok(_report(client, b["school"]))
    assert rep["printed_at"] and rep["changed_since_printed"] is False
    _ok(client.post(f"/api/payroll/{pay['id']}/void", params={"confirm": True}))
    rep = _ok(_report(client, b["school"]))
    assert rep["lines"] == []
    assert rep["changed_since_printed"] is True
    assert {u["date"] for u in rep["unpaid"]} == {
        "2026-07-06",
        "2026-07-07",
        "2026-07-09",
        "2026-07-10",
    }
    html = client.get("/api/union/certified/report/print", params=params).text
    # the print shows it changed and is then the printed copy again
    assert "have changed since it was printed" in html
    assert _ok(_report(client, b["school"]))["changed_since_printed"] is False
    # a draft run's entries say so
    _ok(run(client, ned["id"]))
    rep = _ok(_report(client, b["school"]))
    assert any("a draft not processed yet" in u["reason"] for u in rep["unpaid"])


def test_the_csv(client, seed_accounts):
    b = book(client)
    _ned(client, b, ssn_last_four="1234")
    r = client.get(
        "/api/union/certified/report/csv",
        params={"job_id": b["school"], "week_ending": WEEK},
    )
    assert r.status_code == 200
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert len(rows) == 2
    lab, op = rows
    assert lab["payroll_number"] == "2" and lab["week_ending"] == WEEK
    assert lab["project"] == "Test School" and lab["project_number"] == "P-100"
    assert lab["id_number"] == "XXX-XX-1234"
    assert lab["classification"] == "Laborer"
    assert (lab["day2_st"], lab["day3_st"], lab["day3_ot"]) == ("8.00", "8.00", "2.00")
    assert (lab["total_st"], lab["total_ot"], lab["rate_st"], lab["rate_ot"]) == (
        "16.00",
        "2.00",
        "30.00",
        "45.00",
    )
    assert lab["cash_in_lieu_per_hour"] == "10.00"
    assert lab["gross_this_project"] == "750.00"
    assert lab["gross_all_work"] == "1574.00"
    assert lab["pay_period"] == "2026-07-05 to 2026-07-18"
    assert op["gross_all_work"] == "" and op["net_pay"] == ""
    assert op["gross_this_project"] == "208.00"


def test_the_document_renders(client, seed_accounts):
    b = book(client)
    _ned(client, b, ssn_last_four="1234")
    params = {"job_id": b["school"], "week_ending": WEEK}
    pdf = client.get("/api/union/certified/report/pdf", params=params)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    html = client.get("/api/union/certified/report/print", params=params).text
    assert html.count('class="footer"') == 1
    # nothing of the document is in a page margin box: the only ones on the
    # page are the four empty corners that keep the web view's own header
    # and footer off the sheet (#1706), which print nothing
    own = html.replace(NO_BROWSER_HEADER, "")
    assert "position: fixed" not in own and "@bottom" not in own
    assert "@top" not in own
    assert "landscape" in html
    for words in (
        "CERTIFIED PAYROLL",
        "Payroll no. 2",
        "Test School",
        "100 Example Road, Testville",
        "P-100",
        "Test Agency",
        "Subcontractor",
        "Test Determination 1",
        "Example, Ned",
        "XXX-XX-1234",
        "Laborer",
        "$750.00",
        "$10.00<br>cash in lieu",
        "Gross all work, deductions and net are the pay period's: Jul 05, 2026 to",
        "Time on this project not yet on a processed pay run",
        "40 U.S.C. 3145",
    ):
        assert words in html, words


# ── Social Security numbers ─────────────────────────────────────────────


def _reveals(db_session):
    db_session.expire_all()
    return (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .order_by(AuditLog.id)
        .all()
    )


def test_ssn_last_four_by_default_full_only_for_an_admin_audited(
    client, seed_accounts, db_session
):
    b = book(client)
    digits, formatted = _number()
    ned, _ = _ned(client, b, ssn=formatted)
    params = {"job_id": b["school"], "week_ending": WEEK}
    rep = _report(client, b["school"])
    _never_holds(rep.text, digits, formatted)
    assert rep.json()["lines"][0]["ssn_masked"] == f"•••-••-{digits[-4:]}"
    for kind in ("csv", "print"):
        r = client.get(f"/api/union/certified/report/{kind}", params=params)
        _never_holds(r.text, digits, formatted)
        assert f"XXX-XX-{digits[-4:]}" in r.text
    assert _reveals(db_session) == []
    # an administrator asks: printed and exported, one audit row each
    html = client.get(
        "/api/union/certified/report/print", params={**params, "full_ssn": True}
    ).text
    assert formatted in html
    text = client.get(
        "/api/union/certified/report/csv", params={**params, "full_ssn": True}
    ).text
    assert formatted in text
    rows = _reveals(db_session)
    assert [(x.record_id, x.new_values["purpose"]) for x in rows] == [
        (ned["id"], "print"),
        (ned["id"], "export"),
    ]
    _never_holds(
        json.dumps([[x.old_values, x.new_values] for x in rows], default=str),
        digits,
        formatted,
    )
    # a token is refused the full number, grant or not
    payroll = _bearer(_mint(client, "agent-payroll", allow_payroll=True)["token"])
    for kind in ("csv", "pdf", "print"):
        r = payroll.get(
            f"/api/union/certified/report/{kind}", params={**params, "full_ssn": True}
        )
        assert r.status_code == 403 and "API token" in r.json()["detail"]
        _never_holds(r.text, digits, formatted)
    r = payroll.get("/api/union/certified/report/csv", params=params)
    assert r.status_code == 200
    _never_holds(r.text, digits, formatted)
    assert len(_reveals(db_session)) == 2


def test_the_docs_say_it():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    # the entry leads the release it shipped in
    unreleased = changelog[changelog.index("### v2.33.1 ") :]
    unreleased = unreleased[: unreleased.index("\n### v2.33.0")]
    assert unreleased.split("\n\n")[1].startswith("**Union Payroll (#1654).**")
    assert "\n\n*Certified payroll and prevailing wage.* " in unreleased
    feats = (root / "docs/features.md").read_text(encoding="utf-8")
    assert "\n  - **Certified payroll and prevailing wage** — " in feats
    # where allowances belong, and why the report and the stub can part
    assert "a daily allowance is not a wage for the prevailing wage rate" in feats
    assert "differ by under a cent per row" in feats
    for route in (
        "/api/union/certified/jobs",
        "/api/union/certified/report",
        "/api/union/certified/report/csv",
        "/api/union/certified/classifications",
        "/api/union/certified/plan-credits",
        "/api/union/certified/determinations",
    ):
        assert f"`{route}" in feats, route


def test_the_token_refusal_names_no_one_report():
    """One sentence refuses a token the full numbers on the fund reports and
    on this report alike, so it must not call the document a fund report."""
    from app.routes.union_payroll import _TOKEN_FULL_SSN_REFUSAL

    assert "fund report" not in _TOKEN_FULL_SSN_REFUSAL
    assert "a report carries them only for an administrator" in _TOKEN_FULL_SSN_REFUSAL
