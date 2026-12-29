"""A certified payroll report downloaded with an API token saves nothing
(#1897).

A person's print or download of a week keeps it as printed: the week is
saved when it was not yet (its payroll number, fringe choice and signer),
and the digest of what was printed is kept so a later change is said. A
GET by a program changes nothing in the books: with an API token the CSV,
the PDF and the print page are the same document, and the table of saved
weeks is left exactly as it was. A token is still never given a full
Social Security number.
"""

import csv
import io

from app.models.audit import AuditLog
from app.models.certified_payroll import CertifiedPayrollJob, CertifiedPayrollReport
from app.services import employee_ssn
from tests.test_api_token_payroll_grant_755 import _bearer, _mint
from tests.test_certified_payroll_1654 import WEEK, _ned, _report
from tests.test_employee_full_ssn_1654 import _never_holds, _number
from tests.test_prevailing_wage_1654 import _ok, book

BASE = "/api/union/certified/report"
NO_WORK_WEEK = "2026-07-25"


def _agent(client, label="agent-1897"):
    return _bearer(_mint(client, label, allow_payroll=True)["token"])


def _table(db_session, model):
    """Every column of every row, as the database holds it now."""
    db_session.expire_all()
    cols = [c.key for c in model.__table__.columns]
    return [
        {c: getattr(row, c) for c in cols}
        for row in db_session.query(model).order_by(model.id).all()
    ]


def _saved(db_session):
    return (
        _table(db_session, CertifiedPayrollReport),
        _table(db_session, CertifiedPayrollJob),
    )


def _get(who, kind, job, week=WEEK, **extra):
    return who.get(
        f"{BASE}/{kind}", params={"job_id": job, "week_ending": week, **extra}
    )


def test_a_token_s_download_of_a_week_never_saved_saves_nothing(
    client, seed_accounts, db_session
):
    b = book(client)
    _ned(client, b)
    agent = _agent(client)
    before = _saved(db_session)
    assert before[0] == []
    got = {}
    for kind in ("csv", "print"):
        r = _get(agent, kind, b["school"])
        assert r.status_code == 200, r.text
        got[kind] = r.text
        assert _saved(db_session) == before
    # the number a person's first download shows, worked out and not saved
    rows = list(csv.DictReader(io.StringIO(got["csv"].lstrip("\ufeff"))))
    assert rows and {x["payroll_number"] for x in rows} == {"2"}
    assert "Payroll no. 2" in got["print"]
    rep = _ok(_report(client, b["school"]))
    assert rep["saved"] is False and rep["printed_at"] is None
    assert rep["payroll_number"] == 2

    # a person's download is the same document, and is kept as before
    mine = _get(client, "csv", b["school"])
    assert mine.status_code == 200 and mine.text == got["csv"]
    (row,) = _table(db_session, CertifiedPayrollReport)
    assert row["payroll_number"] == 2 and str(row["week_ending"]) == WEEK
    assert row["printed_digest"] and row["printed_at"] is not None
    assert row["fringe_choice"] == rep["statement"]["fringe_choice"]
    rep = _ok(_report(client, b["school"]))
    assert rep["saved"] is True and rep["changed_since_printed"] is False


def test_a_person_s_print_is_the_page_a_token_is_given(
    client, seed_accounts, db_session
):
    b = book(client)
    _ned(client, b)
    theirs = _get(_agent(client), "print", b["school"])
    assert theirs.status_code == 200
    assert _table(db_session, CertifiedPayrollReport) == []
    mine = _get(client, "print", b["school"])
    assert mine.status_code == 200 and mine.text == theirs.text
    assert len(_table(db_session, CertifiedPayrollReport)) == 1


def test_a_token_s_download_of_a_week_with_no_time_makes_no_week(
    client, seed_accounts, db_session
):
    b = book(client)
    agent = _agent(client)
    before = _saved(db_session)
    for kind in ("csv", "print"):
        r = _get(agent, kind, b["school"], NO_WORK_WEEK)
        assert r.status_code == 200, r.text
    assert "No work performed this week" in r.text
    assert _saved(db_session) == before
    assert before[0] == []
    job = _ok(client.get(f"/api/union/certified/jobs/{b['school']}"))
    assert [w for w in job["weeks"] if w["saved"]] == []
    # a person's makes the week, as before
    assert _get(client, "csv", b["school"], NO_WORK_WEEK).status_code == 200
    (row,) = _table(db_session, CertifiedPayrollReport)
    assert str(row["week_ending"]) == NO_WORK_WEEK and row["payroll_number"] == 4


def test_a_token_s_download_leaves_a_saved_and_printed_week_as_it_is(
    client, seed_accounts, db_session
):
    b = book(client)
    ned, pay = _ned(client, b)
    _ok(
        client.put(
            BASE,
            json={
                "job_id": b["school"],
                "week_ending": WEEK,
                "payroll_number": 7,
                "signer_name": "Pat Example",
                "signer_title": "Office Manager",
                "fringe_choice": "cash",
                "remarks": "As typed.",
            },
        )
    )
    assert _get(client, "csv", b["school"]).status_code == 200
    # the week changes after it was printed
    _ok(client.post(f"/api/payroll/{pay['id']}/void", params={"confirm": True}))
    assert _ok(_report(client, b["school"]))["changed_since_printed"] is True
    # and the job's signer is changed for the weeks to come
    job = _ok(client.get(f"/api/union/certified/jobs/{b['school']}"))
    before = _saved(db_session)
    (row,) = before[0]
    assert row["payroll_number"] == 7 and row["printed_digest"]

    agent = _agent(client)
    for kind in ("csv", "print"):
        r = _get(agent, kind, b["school"])
        assert r.status_code == 200, r.text
        assert _saved(db_session) == before
    # the saved week's own number and statement are what a token is shown
    assert "Payroll no. 7" in r.text and "Pat Example" in r.text
    assert "have changed since it was printed" in r.text
    # still said to a person, who has not printed it again
    assert _ok(_report(client, b["school"]))["changed_since_printed"] is True
    # a later week never saved: nothing of it is frozen for the token's asking
    later = "2026-07-18"
    assert _get(agent, "csv", b["school"], later).status_code == 200
    assert _saved(db_session) == before
    assert (
        job["weeks"]
        == _ok(client.get(f"/api/union/certified/jobs/{b['school']}"))["weeks"]
    )

    # a person's print is the printed copy again, as before
    assert _get(client, "print", b["school"]).status_code == 200
    (after,) = _table(db_session, CertifiedPayrollReport)
    assert after["printed_digest"] != row["printed_digest"]
    assert after["printed_at"] != row["printed_at"]
    assert {
        k: v for k, v in after.items() if not k.startswith(("printed_", "upd"))
    } == {k: v for k, v in row.items() if not k.startswith(("printed_", "upd"))}
    assert _ok(_report(client, b["school"]))["changed_since_printed"] is False


def test_the_pdf_is_kept_for_a_person_and_not_for_a_token(
    client, seed_accounts, db_session
):
    b = book(client)
    _ned(client, b)
    before = _saved(db_session)
    r = _get(_agent(client), "pdf", b["school"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content[:5] == b"%PDF-"
    assert _saved(db_session) == before and before[0] == []
    mine = _get(client, "pdf", b["school"])
    assert mine.status_code == 200 and mine.content[:5] == b"%PDF-"
    assert mine.headers["content-disposition"] == r.headers["content-disposition"]
    (row,) = _table(db_session, CertifiedPayrollReport)
    assert row["payroll_number"] == 2 and row["printed_digest"]
    # and a token's after it changes nothing of the week a person printed
    kept = _saved(db_session)
    assert _get(_agent(client, "agent-1897-b"), "pdf", b["school"]).status_code == 200
    assert _saved(db_session) == kept


def test_a_token_is_still_given_the_last_four_only(client, seed_accounts, db_session):
    b = book(client)
    digits, formatted = _number()
    _ned(client, b, ssn=formatted)
    agent = _agent(client)
    before = _saved(db_session)
    for kind in ("csv", "print"):
        r = _get(agent, kind, b["school"])
        assert r.status_code == 200, r.text
        _never_holds(r.text, digits, formatted)
        assert f"XXX-XX-{digits[-4:]}" in r.text
    # asking for the full numbers is refused, as before, and saves nothing
    for kind in ("csv", "pdf", "print"):
        r = _get(agent, kind, b["school"], full_ssn=True)
        assert r.status_code == 403 and "API token" in r.json()["detail"]
        _never_holds(r.text, digits, formatted)
    assert _saved(db_session) == before
    db_session.expire_all()
    assert (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .count()
        == 0
    )
