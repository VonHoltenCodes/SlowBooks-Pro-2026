"""Local tax jurisdictions (#1691): the earned income tax at the higher of
the resident and nonresident rates, the Local Services Tax by the pay period,
their posting, year to date, pay stub, W-2, quarterly report and Make Bill.

Every place, person and rate is made up; the PSD codes only have the shape of
one (nine nine and up are not on Pennsylvania's register).

  Home Township   999901  resident 2%    nonresident 1%   no LST
  Work Borough    999902  resident 1.5%  nonresident 1%   LST $52 a year
"""

import csv
import io
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.local_tax import PayStubLocalTax
from app.models.payroll import PayRun, PayStub
from app.models.transactions import Transaction
from app.services import local_tax, local_tax_report, paystub_pdf
from app.services.tax_forms import w2_w3

BASE = "/api/payroll/local-tax"


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _refused(r, status, words):
    assert r.status_code == status, r.text
    assert words in r.json()["detail"], r.text


def _place(client, name, code, resident, nonresident, lst=0, **more):
    return _ok(
        client.post(
            f"{BASE}/jurisdictions",
            json={
                "name": name,
                "state": "PA",
                "code": code,
                "rate": {
                    "effective_date": "2026-01-01",
                    "resident_rate": resident,
                    "nonresident_rate": nonresident,
                    "lst_annual": lst,
                },
                **more,
            },
        )
    )


def _employee(client, first="Avery", **more):
    return _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": first,
                "last_name": "Sample",
                "pay_type": "hourly",
                "pay_rate": 25,
                "pay_frequency": "biweekly",
                "work_state": "PA",
                "local_tax_rate": 3,
                "ssn_last_four": "0000",
                "address1": "2 Test Way",
                "city": "Testville",
                "state": "PA",
                "zip": "17000",
                **more,
            },
        )
    )


@pytest.fixture
def setup(client, seed_accounts):
    collector = _ok(client.post("/api/vendors", json={"name": "Test Tax Bureau"}))
    home = _place(
        client, "Home Township", "999901", 2, 1, collector_vendor_id=collector["id"]
    )
    work = _place(
        client,
        "Work Borough",
        "999902",
        1.5,
        1,
        52,
        collector_vendor_id=collector["id"],
    )
    return {"collector": collector["id"], "home": home["id"], "work": work["id"]}


def _worker(client, setup, first="Avery", **more):
    fields = {
        "resident_tax_jurisdiction_id": setup["home"],
        "work_tax_jurisdiction_id": setup["work"],
        **more,
    }
    return _employee(client, first, **fields)


def _draft(client, emp_ids, n=0, start=None, days=14, run_type="regular", **stub):
    """The n-th two-week run from 2026-01-05, paid five days after it ends."""
    start = start or date(2026, 1, 5) + timedelta(days=14 * n)
    end = start + timedelta(days=days - 1)
    return client.post(
        "/api/payroll",
        json={
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "pay_date": (end + timedelta(days=5)).isoformat(),
            "run_type": run_type,
            "stubs": [{"employee_id": i, "hours": 80, **stub} for i in emp_ids],
        },
    )


def _run(client, emp_ids, n=0, **kw):
    run = _ok(_draft(client, emp_ids, n, **kw))
    _ok(client.post(f"/api/payroll/{run['id']}/process"))
    return run


def _rate_id(client, jurisdiction_id):
    return _ok(client.get(f"{BASE}/jurisdictions/{jurisdiction_id}"))["rates"][0]["id"]


def _taxes(run, i=0):
    return {t["kind"]: t for t in run["stubs"][i]["local_taxes"]}


# --- figuring --------------------------------------------------------------


def test_the_higher_rate_is_withheld_and_owed_to_the_work_location(client, setup):
    emp = _worker(client, setup)
    run = _run(client, [emp["id"]])
    eit = _taxes(run)["eit"]
    # 2% where they live beats 1% where they work; the flat 3% is not used
    assert (eit["amount"], eit["rate"], eit["rate_basis"]) == (40, 2, "resident")
    assert (eit["resident_rate"], eit["nonresident_rate"]) == (2, 1)
    assert eit["jurisdiction_name"] == "Work Borough"
    assert (eit["resident_code"], eit["work_code"]) == ("999901", "999902")
    assert eit["wages"] == 2000
    lst = _taxes(run)["lst"]
    assert (lst["amount"], lst["annual_amount"]) == (2, 52)  # 52 / 26
    stub = run["stubs"][0]
    # the state's own employee unemployment is in there too, the flat rate not
    assert 42 <= stub["state_other_employee"] < 60


def test_the_nonresident_rate_when_it_is_higher(client, setup):
    town = _place(client, "Low Township", "999903", "0.5", "0.5")
    emp = _worker(client, setup, resident_tax_jurisdiction_id=town["id"])
    eit = _taxes(_run(client, [emp["id"]]))["eit"]
    assert (eit["amount"], eit["rate"], eit["rate_basis"]) == (20, 1, "nonresident")


@pytest.mark.parametrize(
    "fields, amount, basis, owed_to",
    [
        ({"resident_tax_jurisdiction_id": None}, 20, "nonresident", "Work Borough"),
        ({"work_tax_jurisdiction_id": None}, 40, "resident", "Home Township"),
    ],
)
def test_one_jurisdiction_alone(client, setup, fields, amount, basis, owed_to):
    emp = _worker(client, setup, **fields)
    eit = _taxes(_run(client, [emp["id"]]))["eit"]
    assert (eit["amount"], eit["rate_basis"]) == (amount, basis)
    assert eit["jurisdiction_name"] == owed_to


def test_living_and_working_in_one_place_takes_its_resident_rate(client, setup):
    emp = _worker(client, setup, resident_tax_jurisdiction_id=setup["work"])
    eit = _taxes(_run(client, [emp["id"]]))["eit"]
    assert (eit["amount"], eit["rate_basis"]) == (30, "resident")


def test_work_in_another_state_is_not_taxed_and_the_run_says_so(client, setup):
    emp = _worker(client, setup)
    run = _ok(_draft(client, [emp["id"]], work_state="NJ"))
    assert run["stubs"][0]["local_taxes"] == []
    assert any("no local tax was figured" in w for w in run["warnings"])


def test_no_jurisdiction_keeps_the_flat_rate(client, setup):
    emp = _employee(client)
    run = _run(client, [emp["id"]])
    assert run["stubs"][0]["local_taxes"] == []
    assert run["stubs"][0]["state_other_employee"] >= 60  # 3% of 2,000


def test_the_tax_is_figured_on_one_local_taxable_wages_value(client, setup, db_session):
    """What another feature feeds to take wages out of the local tax."""
    from app.models.payroll import Employee
    from app.services.payroll_service import calculate_withholdings

    emp = db_session.get(Employee, _worker(client, setup)["id"])
    day = date(2026, 1, 23)
    plan = local_tax.plan_for(db_session, emp, "PA", day, day, day)
    kw = dict(work_state="PA", year=2026, local_tax=plan, local_tax_rate=3)
    every = calculate_withholdings(2000, pretax_deductions=100, **kw)["local_taxes"]
    assert every.rows[0]["wages"] == 1900  # the state's, unless it is told
    some = calculate_withholdings(2000, local_taxable_wages=500, **kw)["local_taxes"]
    assert (some.rows[0]["wages"], some.rows[0]["amount"]) == (500, 10)


# --- dated rates -----------------------------------------------------------


def test_new_rates_start_on_their_date_and_old_stubs_stay(client, setup):
    emp = _worker(client, setup)
    first = _run(client, [emp["id"]])  # paid 2026-01-23
    _ok(
        client.post(
            f"{BASE}/jurisdictions/{setup['home']}/rates",
            json={"effective_date": "2026-02-06", "resident_rate": 3},
        )
    )
    second = _run(client, [emp["id"]], 1)  # paid 2026-02-06
    assert _taxes(second)["eit"]["amount"] == 60
    again = _ok(client.get(f"/api/payroll/{first['id']}"))
    assert _taxes(again)["eit"]["amount"] == 40


def test_a_pay_date_before_any_rates_refuses_the_run(client, setup):
    emp = _worker(client, setup)
    _refused(
        _draft(client, [emp["id"]], start=date(2025, 12, 1)),
        422,
        "has no local tax rates for 2025-12-19",
    )


# --- the Local Services Tax ------------------------------------------------


def test_the_share_is_rounded_down_and_stops_at_the_year(client, setup):
    # $52 over 24 periods is 2.1666…: 2.16, never 2.17
    emp = _worker(client, setup, pay_frequency="semi_monthly")
    assert _taxes(_ok(_draft(client, [emp["id"]])))["lst"]["amount"] == 2.16


def test_twenty_seven_paydays_never_take_more_than_the_year(client, setup, db_session):
    emp = _worker(client, setup)
    rates = _ok(client.get(f"{BASE}/jurisdictions/{setup['work']}"))["rates"]
    _run(client, [emp["id"]])
    row = db_session.query(PayStubLocalTax).filter_by(kind="lst").one()
    row.amount = Decimal("51.25")
    db_session.commit()
    assert _taxes(_run(client, [emp["id"]], 1))["lst"]["amount"] == 0.75
    assert "lst" not in _taxes(_run(client, [emp["id"]], 2))
    assert rates[0]["lst_annual"] == 52


def test_ten_dollars_or_less_is_taken_at_once(client, setup):
    small = _place(client, "Small Borough", "999904", 1, 1, 10)
    emp = _worker(client, setup, work_tax_jurisdiction_id=small["id"])
    assert _taxes(_run(client, [emp["id"]]))["lst"]["amount"] == 10
    assert "lst" not in _taxes(_run(client, [emp["id"]], 1))


def test_a_pay_period_has_one_share(client, setup):
    emp = _worker(client, setup)
    _run(client, [emp["id"]])
    extra = _run(client, [emp["id"]], run_type="off_cycle", hours=10)
    assert set(_taxes(extra)) == {"eit"}


def test_a_bonus_run_takes_none(client, setup):
    emp = _worker(client, setup)
    assert set(_taxes(_run(client, [emp["id"]], run_type="bonus"))) == {"eit"}


def test_the_year_is_fifty_two_dollars_wherever_they_work(client, setup, db_session):
    emp = _worker(client, setup)
    _run(client, [emp["id"]])
    db_session.query(PayStubLocalTax).filter_by(kind="lst").one().amount = 51
    db_session.commit()
    other = _place(client, "Other Borough", "999905", 1, 1, 52)
    _ok(
        client.put(
            f"/api/employees/{emp['id']}",
            json={"work_tax_jurisdiction_id": other["id"]},
        )
    )
    assert _taxes(_run(client, [emp["id"]], 1))["lst"]["amount"] == 1


def test_withheld_elsewhere_takes_none(client, setup):
    emp = _worker(
        client, setup, lst_exempt=True, lst_exempt_reason="withheld_elsewhere"
    )
    assert set(_taxes(_run(client, [emp["id"]]))) == {"eit"}


def test_a_low_income_exemption_ends_at_twelve_thousand(client, setup):
    emp = _worker(client, setup, lst_exempt=True, pay_rate=50)  # $4,000 a run
    assert emp["lst_exempt_reason"] == "low_income"
    for n in (0, 1):
        lst = _taxes(_run(client, [emp["id"]], n))["lst"]
        assert (lst["amount"], lst["waived_amount"]) == (0, 2)
    run = _ok(_draft(client, [emp["id"]], 2))  # reaches $12,000
    lst = _taxes(run)["lst"]
    assert (lst["amount"], lst["catch_up_amount"]) == (6, 4)
    assert any("low-income exemption" in w for w in run["warnings"])
    after = _taxes(_ok(_draft(client, [emp["id"]], 3)))["lst"]
    assert (after["amount"], after["catch_up_amount"]) == (2, 0)


def test_the_tax_takes_no_more_than_the_pay_left(client, setup):
    emp = _worker(client, setup)
    run = _ok(_draft(client, [emp["id"]], hours=0, gross_override=1))
    assert _taxes(run)["lst"]["amount"] < 1
    assert run["stubs"][0]["net_pay"] == 0


# --- posting, voids, discards ----------------------------------------------


def _credits(db_session, run_id):
    txn = db_session.get(Transaction, db_session.get(PayRun, run_id).transaction_id)
    out = {}
    for ln in txn.lines:
        number = db_session.get(Account, ln.account_id).account_number
        out[number] = out.get(number, 0) + ln.credit - ln.debit
    assert sum(out.values()) == 0
    return out


def test_it_is_owed_from_its_own_account(client, setup, db_session):
    flat, local = _employee(client, "Flat"), _worker(client, setup)
    before = _credits(db_session, _run(client, [flat["id"]])["id"])
    assert "2375" not in before
    assert before["2370"] >= 60
    run = _run(client, [local["id"]])
    after = _credits(db_session, run["id"])
    assert after["2375"] == 42
    # nothing else is left there: Pennsylvania's employee unemployment share
    # is owed from the SUTA account with the employer's (#1730)
    assert before["2370"] == 60
    assert after.get("2370", 0) == before["2370"] - 60
    assert after["2360"] == before["2360"]
    acct = db_session.query(Account).filter_by(account_number="2375").one()
    assert acct.name == "Local Income Tax Payable"
    # and a second run uses the same one
    _run(client, [local["id"]], 1)
    named = db_session.query(Account).filter_by(name="Local Income Tax Payable")
    assert named.count() == 1


def test_a_number_in_use_is_left_alone(client, setup, db_session):
    _ok(
        client.post(
            "/api/accounts",
            json={
                "account_number": "2375",
                "name": "Truck Loan",
                "account_type": "liability",
            },
        )
    )
    run = _run(client, [_worker(client, setup)["id"]])
    assert _credits(db_session, run["id"])["2376"] == 42


def test_a_jurisdiction_can_name_its_account(client, setup, seed_accounts, db_session):
    url = f"{BASE}/jurisdictions/{setup['work']}"
    _refused(
        client.put(url, json={"liability_account_id": seed_accounts["2000"].id}),
        422,
        "local tax liability",
    )
    own = _ok(
        client.post(
            "/api/accounts",
            json={
                "account_number": "2425",
                "name": "Owed to the Borough",
                "account_type": "liability",
            },
        )
    )
    _ok(client.put(url, json={"liability_account_id": own["id"]}))
    run = _run(client, [_worker(client, setup)["id"]])
    assert _credits(db_session, run["id"])["2425"] == 42


def test_books_check_still_ties(client, setup, db_session):
    from app.services import books_check

    run = _run(client, [_worker(client, setup)["id"]])
    owed = books_check.run_liabilities(db_session.get(PayRun, run["id"]))
    lines = _credits(db_session, run["id"])
    assert owed == sum(v for k, v in lines.items() if k.startswith("23"))


def test_a_void_gives_the_year_back(client, setup, db_session):
    emp = _worker(client, setup)
    run = _run(client, [emp["id"]])
    _ok(client.post(f"/api/payroll/{run['id']}/void?confirm=true"))
    ytd = _ok(client.get(f"/api/employees/{emp['id']}/ytd?year=2026"))
    assert (ytd["local_income_tax"], ytd["local_services_tax"]) == (0, 0)
    acct = db_session.query(Account).filter_by(account_number="2375").one()
    assert acct.balance == 0
    # the period's share can be taken again
    assert _taxes(_run(client, [emp["id"]]))["lst"]["amount"] == 2


def test_a_discarded_draft_flags_a_later_one(client, setup):
    emp = _worker(client, setup)
    first = _ok(_draft(client, [emp["id"]]))
    later = _ok(_draft(client, [emp["id"]], 1))
    got = _ok(client.delete(f"/api/payroll/{first['id']}"))
    assert got["flagged_runs"] == [later["id"]]


def test_year_to_date_has_its_own_figures(client, setup):
    emp = _worker(client, setup)
    for n in (0, 1):
        stub = _run(client, [emp["id"]], n)["stubs"][0]
    ytd = _ok(client.get(f"/api/employees/{emp['id']}/ytd?year=2026"))
    assert (ytd["local_income_tax"], ytd["local_services_tax"]) == (80, 4)
    left = 2 * (stub["state_other_employee"] - 42)
    assert ytd["state_other"] == pytest.approx(left, abs=0.02)


def test_the_liability_schedule_lists_each_tax(client, setup):
    run = _run(client, [_worker(client, setup)["id"]])
    got = _ok(client.get("/api/tax-forms/liability?year=2026&quarter=1"))
    lines = {x["form"]: x for x in got["liabilities"]}
    assert lines["Local EIT"]["amount"] == 40
    assert lines["Local EIT"]["agency"] == "Test Tax Bureau"
    assert lines["Local EIT"]["due_date"] == "2026-04-30"
    assert lines["Local LST"]["amount"] == 2
    # what is left of the stub's "other" is the employee's unemployment
    # share, which is listed with the employer's (#1730)
    stub = run["stubs"][0]
    share = stub["state_other_employee"] - 42
    assert share > 0
    assert lines["State Other"]["due"] == 0
    assert lines["State SUI"]["due"] == pytest.approx(
        stub["suta_tax"] + share, abs=0.01
    )
    total = sum(x["due"] for x in got["liabilities"])
    assert got["total_due"] == pytest.approx(total, abs=0.01)


def test_the_gross_up_uses_the_jurisdictions(client, setup):
    # the same rate either way: the same answer, less the period's LST
    rate = {"effective_date": date.today().isoformat(), "resident_rate": 3}
    _ok(client.post(f"{BASE}/jurisdictions/{setup['home']}/rates", json=rate))
    flat, local = _employee(client, "Flat"), _worker(client, setup)
    got = [
        _ok(
            client.post(
                "/api/payroll/gross-up",
                json={"employee_id": e["id"], "target_net": 1000},
            )
        )["gross"]
        for e in (flat, local)
    ]
    assert got[0] == got[1]


# --- the pay stub ----------------------------------------------------------


def test_the_stub_prints_a_line_for_each_with_year_to_date(client, setup, monkeypatch):
    emp = _worker(client, setup)
    for n in (0, 1):
        run = _run(client, [emp["id"]], n)
    seen = []
    monkeypatch.setattr(
        paystub_pdf, "render_pdf", lambda html, *a, **k: seen.append(html) or b"%PDF-"
    )
    r = client.get(f"/api/payroll/{run['id']}/paystub/{run['stubs'][0]['id']}")
    assert r.status_code == 200, r.text
    rows = [
        "".join(part.split("</tr>")[0].split()) for part in seen[0].split("<tr>")[1:]
    ]
    eit = next(x for x in rows if "EarnedIncomeTax(WorkBorough)" in x)
    assert "$40.00" in eit and "$80.00" in eit
    lst = next(x for x in rows if "LocalServicesTax(WorkBorough)" in x)
    assert "$2.00" in lst and "$4.00" in lst
    assert "PA Local Income Tax" not in seen[0]
    assert "localtax" not in seen[0]


# --- the W-2 ---------------------------------------------------------------


def _w2_html(db_session, emp_id):
    return w2_w3.render_w2_html(db_session, 2026, emp_id, {"name": "Test Trades LLC"})


def test_boxes_18_to_20_and_the_lst_in_box_14(client, setup, db_session):
    emp = _worker(client, setup)
    for n in (0, 1):
        _run(client, [emp["id"]], n)
    w2 = _ok(client.post(f"/api/payroll/forms/w2/{emp['id']}?year=2026"))
    # box 20 is the work location's code in Pennsylvania
    assert w2["localities"] == [
        {"box_18": "4000.00", "box_19": "80.00", "box_20": "999902"}
    ]
    assert w2["box_14"] == [{"label": "LST", "amount": "4.00"}]
    html = _w2_html(db_session, emp["id"])
    assert "Box 14a" in html and "LST $4.00" in html
    assert "999902" in html and "999901" not in html
    w3 = _ok(client.post("/api/payroll/forms/w3/2026"))
    assert (w3["box_18"], w3["box_19"]) == ("4000.00", "80.00")


def test_two_localities_print_two_lines_and_a_third_another_form(
    client, setup, db_session
):
    emp = _worker(client, setup)
    _run(client, [emp["id"]])
    for n, code in ((1, "999905"), (2, "999906")):
        place = _place(client, f"Place {code}", code, 1, 1)
        _ok(
            client.put(
                f"/api/employees/{emp['id']}",
                json={"work_tax_jurisdiction_id": place["id"]},
            )
        )
        _run(client, [emp["id"]], n)
        html = _w2_html(db_session, emp["id"])
        assert html.count("FORM W-2</h1>") == n
        assert code in html
    assert "states or localities" in html
    # the state's line is on the first form only
    assert html.count("Box 15 &mdash;") == 1


def test_the_box_20_text_can_be_set(client, setup):
    # one collector for every location: the code with a district after it
    _ok(
        client.put(
            f"{BASE}/jurisdictions/{setup['work']}", json={"w2_locality": "999902-99"}
        )
    )
    emp = _worker(client, setup)
    _run(client, [emp["id"]])
    w2 = _ok(client.post(f"/api/payroll/forms/w2/{emp['id']}?year=2026"))
    assert [x["box_20"] for x in w2["localities"]] == ["999902-99"]


def test_another_states_place_prints_its_name(client, setup):
    city = _ok(
        client.post(
            f"{BASE}/jurisdictions",
            json={
                "name": "Test City",
                "state": "OH",
                "rate": {
                    "effective_date": "2026-01-01",
                    "resident_rate": 2,
                    "nonresident_rate": 2,
                },
            },
        )
    )
    emp = _employee(client, work_state="OH", work_tax_jurisdiction_id=city["id"])
    _run(client, [emp["id"]])
    w2 = _ok(client.post(f"/api/payroll/forms/w2/{emp['id']}?year=2026"))
    assert w2["localities"][0]["box_20"] == "Test City"


# --- the quarterly report and Make Bill ------------------------------------


def _report(client, **params):
    params = params or {"year": 2026, "quarter": 1}
    return _ok(client.get(f"{BASE}/report", params=params))


def test_the_report_by_employee_and_by_resident_code(client, setup):
    a = _worker(client, setup)
    b = _worker(client, setup, "Blake", resident_tax_jurisdiction_id=setup["work"])
    _run(client, [a["id"], b["id"]])
    _run(client, [a["id"]], 1)
    _ok(_draft(client, [a["id"]], 2))  # a draft is not on it
    got = _report(client)
    (c,) = got["collectors"]
    assert c["name"] == "Test Tax Bureau"
    rows = [
        (r["name"], r["resident_code"], r["wages"], r["tax"]) for r in c["eit"]["rows"]
    ]
    assert rows == [
        ("Avery Sample", "999901", 4000, 80),
        ("Blake Sample", "999902", 2000, 30),
    ]
    assert c["eit"]["rows"][0]["work_code"] == "999902"
    assert c["eit"]["rows"][0]["ssn_masked"].endswith("0000")
    totals = [
        (r["resident_code"], r["people"], r["tax"]) for r in c["eit"]["residents"]
    ]
    assert totals == [("999901", 1, 80), ("999902", 1, 30)]
    (place,) = c["lst"]
    assert (place["name"], place["people"], place["tax"]) == ("Work Borough", 2, 6)
    assert (c["total"], got["total"]) == (116, 116)
    assert _report(client, year=2026, quarter=2)["collectors"] == []
    assert _report(client, start="2026-02-01", end="2026-02-28")["total"] == 42
    _refused(client.get(f"{BASE}/report?year=2026"), 422, "year and quarter")


def test_a_separate_lst_collector(client, setup):
    other = _ok(client.post("/api/vendors", json={"name": "Second Bureau"}))
    _ok(
        client.put(
            f"{BASE}/jurisdictions/{setup['work']}",
            json={"lst_collector_vendor_id": other["id"]},
        )
    )
    _run(client, [_worker(client, setup)["id"]])
    got = _report(client)["collectors"]
    assert [(c["name"], c["total"]) for c in got] == [
        ("Second Bureau", 2),
        ("Test Tax Bureau", 40),
    ]
    one = _report(client, year=2026, quarter=1, collector_id=other["id"])
    assert one["total"] == 2


def test_make_bill_bills_once_and_a_void_bill_frees_it(client, setup, db_session):
    emp = _worker(client, setup)
    _run(client, [emp["id"]])
    ask = {"vendor_id": setup["collector"], "year": 2026, "quarter": 1}
    bill = _ok(client.post(f"{BASE}/report/bill", json=ask))
    assert bill["total"] == 42
    acct = db_session.query(Account).filter_by(account_number="2375").one()
    db_session.refresh(acct)
    assert acct.balance == 0  # the liability moved to Accounts Payable
    _refused(client.post(f"{BASE}/report/bill", json=ask), 409, bill["bill_number"])
    run = _run(client, [emp["id"]], 1)  # more in the quarter: only that
    billing = _report(client)["collectors"][0]["billing"]
    assert (billing["billed"], billing["unbilled"]) == (42, 42)
    second = _ok(client.post(f"{BASE}/report/bill", json=ask))
    assert second["total"] == 42
    _ok(client.post(f"/api/bills/{second['bill_id']}/void"))
    assert _report(client)["collectors"][0]["billing"]["unbilled"] == 42
    _ok(client.post(f"{BASE}/report/bill", json=ask))
    # a run voided after it was billed says so, and leaves the report
    got = _ok(client.post(f"/api/payroll/{run['id']}/void?confirm=true"))
    assert any("still includes it" in w for w in got["warnings"])
    assert _report(client)["total"] == 42


def test_a_run_whose_only_bill_was_voided_voids_with_no_second_look(client, setup):
    """2.33.2 gate, PM1-6: the voided bill's debit to Local Income Tax
    Payable was counted as money paid out of it since the pay date."""
    run = _run(client, [_worker(client, setup)["id"]])
    ask = {"vendor_id": setup["collector"], "year": 2026, "quarter": 1}
    bill = _ok(client.post(f"{BASE}/report/bill", json=ask))
    _ok(client.post(f"/api/bills/{bill['bill_id']}/void"))
    got = _ok(client.post(f"/api/payroll/{run['id']}/void"))
    assert got["status"] == "void"
    assert got["warnings"] == []


def test_nothing_to_bill_and_no_collector(client, setup):
    ask = {"vendor_id": setup["collector"], "year": 2026, "quarter": 1}
    _refused(client.post(f"{BASE}/report/bill", json=ask), 422, "Nothing to bill")
    _ok(
        client.put(
            f"{BASE}/jurisdictions/{setup['work']}", json={"collector_vendor_id": None}
        )
    )
    _run(client, [_worker(client, setup)["id"]])
    (c,) = _report(client)["collectors"]
    assert (c["vendor_id"], c["name"]) == (None, "No collector set")
    assert "Choose the tax collector" in c["how"]


def test_the_report_prints_and_exports(client, setup):
    _run(client, [_worker(client, setup)["id"]])
    q = "year=2026&quarter=1"
    r = client.get(f"{BASE}/report/pdf?{q}")
    assert r.status_code == 200 and r.content.startswith(b"%PDF"), r.text
    page = client.get(f"{BASE}/report/print?{q}").text
    for words in ("LOCAL TAX REPORT", "Quarter 1, 2026", "2 Test Way", "2.00%"):
        assert words in page
    assert page.count("Prepared with") == 1
    rows = list(csv.DictReader(io.StringIO(client.get(f"{BASE}/report/csv?{q}").text)))
    assert [(r["tax"], r["wages"], r["tax_withheld"]) for r in rows] == [
        ("EIT", "2000.00", "40.00"),
        ("LST", "2000.00", "2.00"),
    ]
    empty = client.get(f"{BASE}/report/print?year=2027&quarter=1").text
    assert "No local tax was withheld" in empty


# --- setting jurisdictions up ----------------------------------------------


@pytest.mark.parametrize(
    "change, words",
    [
        ({"code": "12345"}, "six-digit PSD code"),
        ({"code": None}, "six-digit PSD code"),
        ({"state": "ZZ"}, "two-letter state code"),
        ({"collector_vendor_id": 999}, "not on file"),
    ],
)
def test_what_a_jurisdiction_refuses(client, setup, change, words):
    body = {
        "name": "New Place",
        "state": "PA",
        "code": "999950",
        "rate": {"effective_date": "2026-01-01"},
        **change,
    }
    _refused(client.post(f"{BASE}/jurisdictions", json=body), 422, words)


def test_names_and_codes_are_not_repeated(client, setup):
    body = {"state": "PA", "rate": {"effective_date": "2026-01-01"}}
    url = f"{BASE}/jurisdictions"
    r = client.post(url, json={**body, "name": "home township", "code": "999950"})
    _refused(r, 409, "already a jurisdiction named")
    r = client.post(url, json={**body, "name": "New Place", "code": "999901"})
    _refused(r, 409, "already on Home Township")


def test_a_jurisdictions_own_amount_over_52_is_taken_in_full(client, setup):
    """The state's register lists a few municipalities above $52 a year;
    theirs is the year's limit there, not $52."""
    city = _place(client, "Big City", "999904", 1, 1, 156)
    emp = _worker(
        client, setup, work_tax_jurisdiction_id=city["id"], pay_frequency="monthly"
    )
    # 156 over 12 pay periods is 13 a period; five of them pass $52
    taken = [_taxes(_run(client, [emp["id"]], n))["lst"]["amount"] for n in range(5)]
    assert taken == [13, 13, 13, 13, 13]


def test_52_is_still_the_limit_over_places_that_set_no_more(client, setup):
    emp = _worker(client, setup, pay_frequency="monthly")
    other = _place(client, "Next Borough", "999905", 1, 1, 52)
    # 52 over 12 is 4.33 a period, rounded down
    for n in range(11):
        assert _taxes(_run(client, [emp["id"]], n))["lst"]["amount"] == 4.33
    _ok(
        client.put(
            f"/api/employees/{emp['id']}",
            json={"work_tax_jurisdiction_id": other["id"]},
        )
    )
    # 47.63 is withheld in the state this year: the next place takes 4.33,
    # and the one after only the 4 cents that reach $52
    assert _taxes(_run(client, [emp["id"]], 11))["lst"]["amount"] == 4.33
    assert _taxes(_run(client, [emp["id"]], 12))["lst"]["amount"] == 0.04
    assert "lst" not in _taxes(_run(client, [emp["id"]], 13))


def test_a_low_income_exemption_ends_at_the_jurisdictions_own_amount(client, setup):
    _ok(
        client.put(
            f"{BASE}/rates/{_rate_id(client, setup['work'])}",
            json={"lst_exempt_under": 8000},
        )
    )
    emp = _worker(client, setup, lst_exempt=True, pay_rate=50)  # $4,000 a run
    lst = _taxes(_run(client, [emp["id"]], 0))["lst"]
    assert (lst["amount"], lst["waived_amount"]) == (0, 2)
    run = _ok(_draft(client, [emp["id"]], 1))  # reaches $8,000
    lst = _taxes(run)["lst"]
    assert (lst["amount"], lst["catch_up_amount"]) == (4, 2)
    assert any("$8,000.00 or more" in w for w in run["warnings"])


def test_a_jurisdiction_with_no_exemption_takes_the_tax(client, setup):
    _ok(
        client.put(
            f"{BASE}/rates/{_rate_id(client, setup['work'])}",
            json={"lst_exempt_under": 0},
        )
    )
    emp = _worker(client, setup, lst_exempt=True)
    run = _ok(_draft(client, [emp["id"]]))
    lst = _taxes(run)["lst"]
    assert (lst["amount"], lst["waived_amount"]) == (2, 0)
    assert any("has no low-income exemption" in w for w in run["warnings"])


def test_the_exemption_amount_is_saved_cleared_and_refused_below_zero(client, setup):
    rate = _rate_id(client, setup["work"])
    url = f"{BASE}/jurisdictions/{setup['work']}"
    assert _ok(client.get(url))["current"]["lst_exempt_under"] is None
    got = _ok(client.put(f"{BASE}/rates/{rate}", json={"lst_exempt_under": 15600}))
    assert got["current"]["lst_exempt_under"] == 15600
    got = _ok(client.put(f"{BASE}/rates/{rate}", json={"lst_exempt_under": None}))
    assert got["current"]["lst_exempt_under"] is None
    r = client.put(f"{BASE}/rates/{rate}", json={"lst_exempt_under": -1})
    assert r.status_code == 422, r.text


# --- with earnings types (#1690) --------------------------------------------


def test_an_earnings_type_not_subject_to_local_tax_is_left_out(client, setup):
    """A line of a type local income tax does not apply to is not in the
    wages the earned income tax is figured on, nor in W-2 Box 18; a line of
    a type it does apply to is."""
    spared = _ok(
        client.post(
            "/api/payroll/earnings-types",
            json={
                "name": "Safety award",
                "calc_method": "typed",
                "subject_local": False,
                "w2_box14_label": "AWARD",
            },
        )
    )
    taxed = _ok(
        client.post(
            "/api/payroll/earnings-types",
            json={"name": "Holiday", "calc_method": "hours_rate"},
        )
    )
    emp = _worker(client, setup)
    run = _ok(
        _draft(
            client,
            [emp["id"]],
            earnings=[
                {"earnings_type_id": spared["id"], "amount": 300},
                {"earnings_type_id": taxed["id"], "hours": 8},
            ],
        )
    )
    stub = run["stubs"][0]
    # 80 hours and 8 holiday hours at $25, and the $300 award
    assert stub["gross_pay"] == 2500
    eit = _taxes(run)["eit"]
    assert (eit["wages"], eit["amount"]) == (2200, 44)  # 2% of 2,200
    _ok(client.post(f"/api/payroll/{run['id']}/process"))
    w2 = _ok(client.post(f"/api/payroll/forms/w2/{emp['id']}?year=2026"))
    assert [ln["box_18"] for ln in w2["localities"]] == ["2200.00"]
    # Box 14: the labeled earnings, then the Local Services Tax
    assert [b["label"] for b in w2["box_14"]] == ["AWARD", "LST"]


# --- the state's register ---------------------------------------------------
# These read Pennsylvania's own published register as the app carries it
# (tests/test_pa_local_register.py covers the data itself).


def test_the_registers_the_app_carries(client, setup):
    got = _ok(client.get(f"{BASE}/registers"))
    assert [(r["state"], r["year"], r["effective"]) for r in got] == [
        ("PA", 2027, "2027-01-01")
    ]
    assert got[0]["url"].startswith("https://") and got[0]["retrieved"]


def test_a_search_finds_a_municipality_with_what_the_form_fills(client, setup):
    got = _ok(client.get(f"{BASE}/register/search?state=pa&q=scranton city"))
    assert [e["code"] for e in got] == ["350901"]
    e = got[0]
    # the resident rate is the municipality's and the school district's
    assert (e["resident_rate"], e["nonresident_rate"]) == ("3.4", "1")
    assert (e["lst_annual"], e["lst_exempt_under"]) == ("156", "15600")
    assert e["register"]["year"] == 2027
    assert e["eit_collector"]["name"]
    # what the register says saves as a jurisdiction, though it is over $52
    made = _place(client, e["name"], e["code"], e["resident_rate"], 1, e["lst_annual"])
    assert made["current"]["lst_annual"] == 156


def test_a_search_for_nothing_or_another_state_finds_nothing(client, setup):
    assert _ok(client.get(f"{BASE}/register/search?state=PA&q=")) == []
    assert _ok(client.get(f"{BASE}/register/search?state=OH&q=adams")) == []
    assert len(_ok(client.get(f"{BASE}/register/search?state=PA&q=twp&limit=5"))) == 5
    r = client.get(f"{BASE}/register/search?state=PA&q=twp&limit=500")
    assert r.status_code == 422, r.text


def test_a_code_is_looked_up_or_not_found(client, setup):
    e = _ok(client.get(f"{BASE}/register/PA/350901"))
    assert e["name"] == "Scranton City" and e["lst_exempt_amounts_differ"] is True
    _refused(client.get(f"{BASE}/register/PA/999902"), 404, "is not in the register")
    _refused(client.get(f"{BASE}/register/OH/350901"), 404, "is not in the register")


def test_rates_are_changed_and_deleted_but_never_all(client, setup):
    url = f"{BASE}/jurisdictions/{setup['home']}"
    got = _ok(client.post(f"{url}/rates", json={"effective_date": "2027-01-01"}))
    newest, first = got["rates"]
    r = client.post(f"{url}/rates", json={"effective_date": "2027-01-01"})
    _refused(r, 409, "already has rates from 2027-01-01")
    got = _ok(
        client.put(f"{BASE}/rates/{newest['id']}", json={"resident_rate": "1.1250"})
    )
    assert got["rates"][0]["resident_rate"] == 1.125
    _ok(client.delete(f"{BASE}/rates/{newest['id']}"))
    _refused(client.delete(f"{BASE}/rates/{first['id']}"), 409, "only rates")


def test_the_list_carries_rates_that_have_not_started(client, setup):
    """2.33.2 gate, PM3-6: none are in force, and the ones to come are sent,
    newest first, for the list to show with their date."""
    year = date.today().year
    first = {"effective_date": f"{year + 1}-01-01", "resident_rate": 3.4}
    more = {"effective_date": f"{year + 2}-01-01", "resident_rate": 5}
    j = _place(client, "Later Township", "999970", 0, 0, rate=first)
    _ok(client.post(f"{BASE}/jurisdictions/{j['id']}/rates", json=more))
    listed = _ok(client.get(f"{BASE}/jurisdictions"))
    got = next(x for x in listed if x["id"] == j["id"])
    assert got["current"] is None
    assert [r["resident_rate"] for r in got["rates"]] == [5, 3.4]


def test_a_used_jurisdiction_is_made_inactive_not_deleted(client, setup):
    emp = _worker(client, setup)
    url = f"{BASE}/jurisdictions/{setup['work']}"
    _refused(client.delete(url), 409, "set on 1 employee")
    _run(client, [emp["id"]])
    _refused(client.delete(url), 409, "on pay stubs")
    _refused(client.put(url, json={"is_active": False}), 409, "Avery Sample")
    _ok(
        client.put(
            f"/api/employees/{emp['id']}", json={"work_tax_jurisdiction_id": None}
        )
    )
    assert _ok(client.put(url, json={"is_active": False}))["is_active"] is False
    r = client.put(
        f"/api/employees/{emp['id']}",
        json={"work_tax_jurisdiction_id": setup["work"]},
    )
    _refused(r, 422, "is inactive")
    spare = _place(client, "Spare Place", "999960", 1, 1)
    _ok(client.delete(f"{BASE}/jurisdictions/{spare['id']}"))


def test_the_exemption_and_its_reason_go_together(client, setup):
    emp = _worker(client, setup, lst_exempt_reason="low_income")
    assert (emp["lst_exempt"], emp["lst_exempt_reason"]) == (False, None)
    url = f"/api/employees/{emp['id']}"
    got = _ok(client.put(url, json={"lst_exempt": True}))
    assert got["lst_exempt_reason"] == "low_income"
    got = _ok(client.put(url, json={"lst_exempt": False}))
    assert got["lst_exempt_reason"] is None


def test_the_audit_log_keeps_them_from_others():
    from app.services.audit_redaction import HR_TABLES

    assert {
        "local_tax_jurisdictions",
        "local_tax_rates",
        "pay_stub_local_taxes",
    } <= HR_TABLES


def test_the_stub_keeps_names_as_they_were(client, setup, db_session):
    run = _run(client, [_worker(client, setup)["id"]])
    _ok(
        client.put(
            f"{BASE}/jurisdictions/{setup['work']}", json={"name": "Renamed Borough"}
        )
    )
    stub = db_session.get(PayStub, run["stubs"][0]["id"])
    assert {r.jurisdiction_name for r in stub.local_taxes} == {"Work Borough"}
    labels = [label for _k, label, _a in paystub_pdf._deduction_items(stub)]
    assert "Earned Income Tax (Work Borough)" in labels
    assert "meta:localtax:lst:" in json.dumps(json.loads(stub.detail_json))


def test_rate_words():
    words = local_tax_report.rate_words
    assert [words(Decimal(x)) for x in ("1", "1.25", "0.5", "3.7625")] == [
        "1.00%",
        "1.25%",
        "0.50%",
        "3.7625%",
    ]
