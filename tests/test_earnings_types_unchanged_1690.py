"""Earnings types (#1690): a pay stub and a W-2 with no earnings type lines
print exactly as they did before earnings types existed.

The HTML of four ordinary stubs (hourly with overtime and double time; a
salaried one with a 401(k) and an ad-hoc deduction; one with a
reimbursement; a union member's with a fund) and of two W-2s is compared,
byte for byte, with tests/fixtures/earnings_types_unchanged_1690.json,
recorded from the code at commit 52f646bc, before this feature.

Every name and number here is made up.
"""

import json
from pathlib import Path

import pytest

from app.models.payroll import PayStub
from app.services import paystub_pdf

GOLDEN = Path(__file__).parent / "fixtures" / "earnings_types_unchanged_1690.json"


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _emp(client, first, **kw):
    body = {
        "first_name": first,
        "last_name": "Example",
        "pay_type": "hourly",
        "pay_rate": 20,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "PA",
        "ssn_last_four": "0000",
    }
    body.update(kw)
    return _ok(client.post("/api/employees", json=body))["id"]


def _run(client, day, stubs):
    run = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": f"2026-{day}-01",
                "period_end": f"2026-{day}-14",
                "pay_date": f"2026-{day}-20",
                "stubs": stubs,
            },
        )
    )
    _ok(client.post(f"/api/payroll/{run['id']}/process"))
    return run


def pages(client, db, monkeypatch):
    """{name: the HTML} of each ordinary stub and W-2."""
    from app.services.tax_forms.w2_w3 import render_w2_html
    from tests.test_union_options_1654 import member, mini

    out = {}
    hal = _emp(client, "Hal", local_tax_rate=1)
    sal = _emp(client, "Sal", pay_type="salary", pay_rate=52000)
    codes = {
        c["code"]: c for c in _ok(client.post("/api/benefits/codes/seed-standard"))
    }
    # the preset has a W-2 box 12 code since #1728; a benefit code without one
    # still prints the W-2 recorded here
    _ok(
        client.put(
            f"/api/benefits/codes/{codes['401K']['id']}",
            json={"w2_box12_employee": None},
        )
    )
    _ok(
        client.post(
            "/api/benefits/enrollments",
            json={
                "employee_id": sal,
                "benefit_code_id": codes["401K"]["id"],
                "employee_rate": 5,
            },
        )
    )
    uma = member(client, mini(client), first_name="Uma")["id"]
    _run(client, "07", [{"employee_id": hal, "hours": 80}, {"employee_id": sal}])
    run = _run(
        client,
        "08",
        [
            {
                "employee_id": hal,
                "regular_hours": 80,
                "overtime_hours": 5,
                "doubletime_hours": 2,
            },
            {"employee_id": sal, "posttax_deductions": 10},
            {"employee_id": uma, "hours": 40},
        ],
    )
    last = _run(client, "09", [{"employee_id": hal, "hours": 60, "reimbursements": 25}])
    with monkeypatch.context() as m:
        seen = []
        m.setattr(paystub_pdf, "render_pdf", lambda html: seen.append(html) or b"")
        for r in (run, last):
            for stub in db.query(PayStub).filter_by(pay_run_id=r["id"]):
                resp = client.get(f"/api/payroll/{r['id']}/paystub/{stub.id}")
                assert resp.status_code == 200, resp.text
                out[f"stub {len(seen)}"] = seen[-1]
    company = {"name": "Test Company", "ein": "00-0000000"}
    out["w2 hourly"] = render_w2_html(db, 2026, hal, company)
    out["w2 salaried"] = render_w2_html(db, 2026, sal, company)
    return out


@pytest.fixture
def printed(client, seed_accounts, db_session, monkeypatch):
    return pages(client, db_session, monkeypatch)


def test_ordinary_stubs_and_w2s_print_exactly_as_before(printed):
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert list(printed) == list(golden)
    assert len(golden) == 6
    for name, html in golden.items():
        assert printed[name] == html, name
