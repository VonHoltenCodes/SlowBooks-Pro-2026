"""Benefits remittance after the upgrade that began marking each benefit line
with its bill (#1654, piece 3).

A company that used Benefits -> Remittance before has remittance bills that
mark nothing, and they can't be matched to their lines exactly, so migration
8f3880caf321 stamps where tracking began (tests/test_migration_union_fund_
reports_1654.py walks it) and the pay processed before then shows as it
always did, never as "not yet billed", with Create bill as it always was.
Here the stamp is written the way the migration writes it, over the book of
tests/test_union_pay_runs_1654.py (Test Local 10, every name made up); a
fresh company has none and behaves as the fund reports' tests build it.
"""

import json
from datetime import date
from decimal import Decimal

from sqlalchemy import func

from app.models.benefits import PayStubBenefit
from app.models.payroll import PayRun
from app.services import benefits_engine
from app.services.settings_service import set_setting
from tests.test_union_fund_reports_1654 import _processed_week
from tests.test_union_pay_runs_1654 import _ok, _post, book, entry, run

D = Decimal
RANGE = "start_date=2026-07-01&end_date=2026-07-31"
SINCE = "2026-12-20"


def _stamp(db_session, draft_runs=()):
    """What 8f3880caf321 writes in a file that had pay: every line on file
    now is from before tracking."""
    through = db_session.query(func.max(PayStubBenefit.id)).scalar()
    set_setting(
        db_session,
        benefits_engine.BILLING_TRACKED_KEY,
        json.dumps(
            {"since": SINCE, "through_line": through, "draft_runs": list(draft_runs)}
        ),
    )
    db_session.commit()
    return through


def _office_rows(client, b):
    rem = _ok(client.get(f"/api/benefits/remittance?{RANGE}"))
    return rem, [x for x in rem["rows"] if x["vendor_id"] == b["office"]]


def _old_bill(client, b, total):
    """A remittance bill as the code before this version made it: its lines
    name the code and the dates, and mark nothing."""
    acct = client.get("/api/accounts").json()
    payable = next(a for a in acct if a["account_number"] == "2395")
    return _post(
        client,
        "/api/bills",
        {
            "vendor_id": b["office"],
            "bill_number": "REMIT-20260701-20260731",
            "date": "2026-07-31",
            "terms": "Net 15",
            "notes": "Benefit remittance for pay dates 2026-07-01 to 2026-07-31",
            "lines": [
                {
                    "account_id": payable["id"],
                    "description": "Union funds 2026-07-01 – 2026-07-31",
                    "quantity": 1,
                    "rate": float(total),
                }
            ],
        },
    )


def test_a_fresh_company_tracks_everything(client, seed_accounts, db_session):
    b = book(client)
    _processed_week(client, b)
    assert benefits_engine.billing_tracked(db_session) is None
    rem, mine = _office_rows(client, b)
    assert rem["billing_tracked_since"] is None and rem["total_untracked"] == 0
    assert mine and all(
        x["untracked_total"] == 0 and x["unbilled_total"] == x["total"] for x in mine
    )


def test_pay_from_before_the_upgrade_is_never_not_yet_billed(
    client, seed_accounts, db_session
):
    b = book(client)
    emp, _ = _processed_week(client, b)
    _stamp(db_session)
    rem, mine = _office_rows(client, b)
    total = sum(D(str(x["total"])) for x in mine)
    assert total > 0
    _old_bill(client, b, total)
    rem, mine = _office_rows(client, b)
    # not billed, not unbilled: not known, and the screen is told when
    # tracking began
    assert rem["billing_tracked_since"] == SINCE
    for x in mine:
        assert x["unbilled_total"] == 0 and x["billed_total"] == 0
        assert x["untracked_total"] == x["total"] and x["bills"] == []
    assert D(str(rem["total_untracked"])) == total
    assert rem["total_unbilled"] == 0

    # pay processed after the upgrade is tracked as the last commit built it
    entry(client, emp["id"], "2026-07-20", hours_regular=8)
    late = _ok(
        run(client, emp["id"], start="2026-07-15", end="2026-07-28", pay="2026-07-31")
    )
    _post(client, f"/api/payroll/{late['id']}/process")
    rem, mine = _office_rows(client, b)
    left = sum(D(str(x["unbilled_total"])) for x in mine)
    assert left > 0
    assert sum(D(str(x["untracked_total"])) for x in mine) == total
    for x in mine:
        assert D(str(x["untracked_total"])) + D(str(x["unbilled_total"])) == D(
            str(x["total"])
        )

    # Create bill stays possible there, as it always was: it bills what no
    # standing bill marks (the old pay too), and marks it
    bill = _post(
        client,
        "/api/benefits/remittance/bill",
        {
            "vendor_id": b["office"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-31",
        },
    )
    assert D(str(bill["total"])) == total + left
    rem, mine = _office_rows(client, b)
    for x in mine:
        assert x["untracked_total"] == 0 and x["unbilled_total"] == 0
        assert x["billed_total"] == x["total"]
        assert [y["bill_id"] for y in x["bills"]] == [bill["bill_id"]]


def test_a_draft_at_the_upgrade_is_tracked(client, seed_accounts, db_session):
    b = book(client)
    _processed_week(client, b)
    # a draft run whose lines exist at the upgrade, processed after it
    from tests.test_union_pay_runs_1654 import week, worker

    e = worker(client, b, first_name="Ivo")
    week(client, b, e["id"])
    draft = _ok(run(client, e["id"]))
    _stamp(db_session, draft_runs=[draft["id"]])
    _post(client, f"/api/payroll/{draft['id']}/process")
    tracked = benefits_engine.billing_tracked(db_session)
    assert tracked.since == date(2026, 12, 20) and tracked.draft_runs == {draft["id"]}
    rem, mine = _office_rows(client, b)
    lines = db_session.query(PayStubBenefit).join(PayStubBenefit.pay_stub).all()
    drafted = sum(
        D(str(x.employee_amount)) + D(str(x.employer_amount))
        for x in lines
        if x.pay_stub.pay_run_id == draft["id"]
        and x.remittance_vendor_id == b["office"]
    )
    assert drafted > 0
    assert sum(D(str(x["unbilled_total"])) for x in mine) == drafted
    assert db_session.get(PayRun, draft["id"]).status.value == "processed"
