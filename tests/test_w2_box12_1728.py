"""W-2 box 12 from benefit codes (#1728): the code each side of a benefit
carries, the year's totals on the W-2 (12a to 12d, then another form), the
Retirement plan mark in box 13, W-3 box 12a, the SIMPLE IRA preset, and
everything as it was for an employee with none. Every name and number here
is made up."""

from decimal import Decimal

import pytest

from app.services.document_audit import form_content_hash
from app.services.tax_forms import w2_w3
from app.services.w2_box12 import BOX12_CODES

D = Decimal
COMPANY = {"name": "Test Company", "ein": "00-0000000"}
NEW_KEYS = {"box12", "box13_retirement_plan"}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _emp(client, first="Lena", last="Ortiz", **kw):
    body = {
        "first_name": first,
        "last_name": last,
        "pay_type": "hourly",
        "pay_rate": 50,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "PA",
        **kw,
    }
    return _ok(client.post("/api/employees", json=body))["id"]


def _code(client, code, employee=100, employer=0, **kw):
    body = {
        "code": code,
        "name": code.title(),
        "kind": "both",
        "category": "posttax",
        "calc_method": "fixed_amount",
        "rate": {"employee_rate": employee, "employer_rate": employer},
        **kw,
    }
    return _ok(client.post("/api/benefits/codes", json=body))


def _enroll(client, emp, code, **kw):
    return _ok(
        client.post(
            "/api/benefits/enrollments",
            json={"employee_id": emp, "benefit_code_id": code["id"], **kw},
        )
    )


def _run(client, *emps, month="07", process=True):
    run = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": f"2026-{month}-01",
                "period_end": f"2026-{month}-14",
                "pay_date": f"2026-{month}-17",
                "stubs": [{"employee_id": e, "hours": 80} for e in emps],
            },
        )
    )
    if process:
        _ok(client.post(f"/api/payroll/{run['id']}/process"))
    return run


def _w2(db, emp, **kw):
    db.expire_all()
    return w2_w3.compute_w2(db, 2026, emp, **kw)


def _page(db, emp):
    db.expire_all()
    return w2_w3.render_w2_html(db, 2026, emp, COMPANY)


def _set(client, code, **kw):
    return _ok(client.put(f"/api/benefits/codes/{code['id']}", json=kw))


# ---------------------------------------------------------------------------
# The two fields
# ---------------------------------------------------------------------------
def test_a_code_keeps_a_box_12_code_for_each_side(client):
    c = _code(client, "HSA2", w2_box12_employee=" w ", w2_box12_employer="W")
    assert (c["w2_box12_employee"], c["w2_box12_employer"]) == ("W", "W")
    # an edit that leaves them out leaves them; a blank or null clears
    c = _set(client, c, name="Other")
    assert (c["w2_box12_employee"], c["w2_box12_employer"]) == ("W", "W")
    c = _set(client, c, w2_box12_employee="", w2_box12_employer=None)
    assert (c["w2_box12_employee"], c["w2_box12_employer"]) == (None, None)
    for letter in BOX12_CODES:
        assert _set(client, c, w2_box12_employee=letter)["w2_box12_employee"] == letter


@pytest.mark.parametrize("field", ["w2_box12_employee", "w2_box12_employer"])
def test_another_letter_is_refused_in_a_sentence(client, field):
    c = _code(client, "PLAN")
    r = client.put(f"/api/benefits/codes/{c['id']}", json={field: "zz"})
    assert r.status_code == 422
    assert "ZZ is not a W-2 box 12 code SlowBooks Pro prints. Use one of C, D," in (
        r.text
    )
    r = client.post(
        "/api/benefits/codes", json={"code": "NEW", "name": "New", field: "9"}
    )
    assert r.status_code == 422 and "9 is not a W-2 box 12 code" in r.text


# ---------------------------------------------------------------------------
# The totals
# ---------------------------------------------------------------------------
def test_the_year_totals_each_side_over_every_processed_run(client, db_session):
    emp = _emp(client)
    plan = _code(
        client, "PLAN", 100.25, 40, w2_box12_employee="S", w2_box12_employer="DD"
    )
    _enroll(client, emp, plan)
    first = _run(client, emp, month="05")
    _run(client, emp, month="06")
    _run(client, emp, month="07")
    _run(client, emp, month="08", process=False)  # a draft is not in the year
    w2 = _w2(db_session, emp)
    assert w2["box12"] == [
        {"code": "S", "amount": D("300.75")},
        {"code": "DD", "amount": D("120.00")},
    ]
    _ok(client.post(f"/api/payroll/{first['id']}/void", params={"confirm": True}))
    assert _w2(db_session, emp)["box12"][0]["amount"] == D("200.50")


def test_one_side_alone_leaves_the_other_out(client, db_session):
    emp = _emp(client)
    plan = _code(client, "PLAN", 100, 40, w2_box12_employee="D")
    _enroll(client, emp, plan)
    _run(client, emp)
    assert _w2(db_session, emp)["box12"] == [{"code": "D", "amount": D("100.00")}]
    # the letter is the benefit code's today, for paychecks already made too
    _set(client, plan, w2_box12_employee=None, w2_box12_employer="C")
    w2 = _w2(db_session, emp)
    assert w2["box12"] == [{"code": "C", "amount": D("40.00")}]
    assert "box13_retirement_plan" not in w2


def test_two_benefits_and_both_sides_under_one_letter_add(client, db_session):
    emp = _emp(client)
    a = _code(client, "HSA1", 50, 25, w2_box12_employee="W", w2_box12_employer="W")
    b = _code(client, "HSA2", 10, 0, w2_box12_employee="W")
    # nothing recorded under this one: a zero total is left out
    c = _code(client, "NONE", 0, 0, kind="benefit", w2_box12_employer="DD")
    for code in (a, b, c):
        _enroll(client, emp, code)
    _run(client, emp)
    assert _w2(db_session, emp)["box12"] == [{"code": "W", "amount": D("85.00")}]


def test_the_retired_code_still_reports_its_year(client, db_session):
    emp = _emp(client)
    plan = _code(client, "PLAN", 100, w2_box12_employee="E")
    _enroll(client, emp, plan)
    _run(client, emp)
    _ok(client.delete(f"/api/benefits/codes/{plan['id']}"))
    assert _w2(db_session, emp)["box12"] == [{"code": "E", "amount": D("100.00")}]


# ---------------------------------------------------------------------------
# The printed forms and the JSON
# ---------------------------------------------------------------------------
def _with(client, letters, **emp):
    who = _emp(client, **emp)
    for i, letter in enumerate(letters):
        code = _code(client, f"P{i}", 10 + i, w2_box12_employee=letter)
        _enroll(client, who, code)
    _run(client, who)
    return who


def test_four_items_fit_on_one_form(client, db_session):
    emp = _with(client, ["EE", "D", "W", "AA"])
    html = _page(db_session, emp)
    assert html.count("FORM W-2") == 1
    at = [html.index(f"Box 12{x} &mdash;") for x in "abcd"]
    assert at == sorted(at)
    assert "Box 12a &mdash; 401(k) deferrals" in html and "D $11.00" in html
    assert "Box 12d &mdash; Roth 457(b) contributions" in html
    assert at[-1] < html.index("Box 13 &mdash; Retirement plan")


def test_a_fifth_item_goes_on_another_form(client, db_session):
    emp = _with(client, ["DD", "D", "W", "AA", "C"])
    w2 = _w2(db_session, emp)
    assert [x["code"] for x in w2["box12"]] == ["C", "D", "W", "AA", "DD"]
    forms = w2_w3.w2_forms(w2, w2_w3.w2_state_lines(db_session, 2026, emp))
    assert [(f["number"], f["of"], f["federal"]) for f in forms] == [
        (1, 2, True),
        (2, 2, False),
    ]
    assert [[x["code"] for x in f["box12"]] for f in forms] == [
        ["C", "D", "W", "AA"],
        ["DD"],
    ]
    first, second = _page(db_session, emp).split("Form 2 of 2")
    assert "DD $10.00" not in first and "DD $10.00" in second
    # who it is from and for again, the overflow, and nothing twice
    assert "Lena Ortiz" in second and "EIN: 00-0000000" in second
    assert "Box 12a &mdash; Cost of employer-sponsored" in second
    assert "more than four in box 12" in second
    for once in ("Box 1 &mdash;", "Box 13 &mdash;", "Box 15 &mdash;"):
        assert once in first and once not in second
    # the W-3 counts an amount once, however many forms it takes
    assert w2_w3.compute_w3(db_session, 2026)["num_w2"] == 1


def test_the_overflow_shares_a_form_with_a_third_state():
    lines = [{"state": s} for s in ("AL", "GA", "PA")]
    items = [{"code": c, "amount": D(1)} for c in ("C", "D", "W", "AA", "DD")]
    forms = w2_w3.w2_forms({"box12": items}, lines)
    assert [(len(f["states"]), len(f["box12"])) for f in forms] == [(2, 4), (1, 1)]


def test_the_routes_carry_box_12_only_when_there_is_some(client):
    emp = _with(client, ["S", "G"])
    plain = _emp(client, "Pat", "Example")
    form = _ok(client.post(f"/api/payroll/forms/w2/{emp}?year=2026"))
    assert form["box_12"] == [
        {"code": "G", "amount": "11.00"},
        {"code": "S", "amount": "10.00"},
    ]
    assert form["box_13_retirement_plan"] is True
    got = _ok(client.get(f"/api/tax-forms/w2/{emp}?year=2026"))
    assert [x["code"] for x in got["box12"]] == ["G", "S"]
    assert _ok(client.post("/api/payroll/forms/w3/2026"))["box_12a"] == "21.00"
    form = _ok(client.post(f"/api/payroll/forms/w2/{plain}?year=2026"))
    assert not {"box_12", "box_13_retirement_plan"} & form.keys()
    r = client.get(f"/api/tax-forms/w2/{emp}/pdf?year=2026")
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")


# ---------------------------------------------------------------------------
# Box 13 and W-3 box 12a
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("letter", list(BOX12_CODES))
def test_box_13_and_w3_box_12a_by_letter(client, db_session, letter):
    emp = _with(client, [letter])
    w2 = _w2(db_session, emp)
    plan = letter in ("D", "E", "F", "H", "S", "AA", "BB")
    assert w2.get("box13_retirement_plan", False) is plan
    assert ("Box 13" in _page(db_session, emp)) is plan
    w3 = w2_w3.compute_w3(db_session, 2026)
    if plan or letter in ("G", "Y", "EE"):
        assert w3["box12a_deferred_compensation"] == D("10.00")
    else:
        assert "box12a_deferred_compensation" not in w3


def test_w3_box_12a_adds_every_employee(client, db_session, monkeypatch):
    a, b = _emp(client), _emp(client, "Pat", "Example")
    plan = _code(client, "PLAN", 100, 30, w2_box12_employee="S", w2_box12_employer="DD")
    _enroll(client, a, plan)
    _enroll(client, b, plan, employee_rate=60)
    _run(client, a, b)
    seen = []
    monkeypatch.setattr(w2_w3, "render_pdf", lambda html: seen.append(html) or b"")
    w2_w3.generate_w3_pdf(db_session, 2026, COMPANY)
    assert "Box 12a — Deferred compensation" in seen[0] and "$160.00" in seen[0]


# ---------------------------------------------------------------------------
# Nothing moves for a W-2 with none
# ---------------------------------------------------------------------------
def test_a_w2_with_no_box_12_is_the_dict_it_was(client, db_session):
    """tests/test_local_tax_ordinary_prints_1691.py pins the page and the hash
    recorded before; here, a benefit with no box 12 code adds no key."""
    emp = _emp(client)
    plan = _code(client, "PLAN", 100, 40)
    _enroll(client, emp, plan)
    _run(client, emp)
    before, w3 = _w2(db_session, emp), w2_w3.compute_w3(db_session, 2026)
    page = _page(db_session, emp)
    assert "Box 12" not in page and "Box 13" not in page
    _set(client, plan, w2_box12_employee="S")
    after = _w2(db_session, emp)
    assert after.keys() - before.keys() == NEW_KEYS
    kept = {k: v for k, v in after.items() if k not in NEW_KEYS}
    assert list(kept.items()) == list(before.items())
    assert form_content_hash(COMPANY, kept) == form_content_hash(COMPANY, before)
    assert _w2(db_session, emp, legacy=True).keys().isdisjoint(NEW_KEYS)
    new3 = w2_w3.compute_w3(db_session, 2026)
    assert new3.pop("box12a_deferred_compensation") == D("100.00")
    assert new3 == w3
    legacy = w2_w3.compute_w3(db_session, 2026, legacy=True)
    assert "box12a_deferred_compensation" not in legacy


def test_form_history_tells_a_new_box_12_from_a_changed_pay_run(client):
    emp = _emp(client)
    plan = _code(client, "PLAN", 100)
    _enroll(client, emp, plan)
    _run(client, emp)

    def generate():
        r = client.get(f"/api/payroll/forms/w2/{emp}/pdf?year=2026")
        assert r.status_code == 200, r.text
        r = client.get("/api/payroll/forms/w3/2026/pdf")
        assert r.status_code == 200, r.text
        got = _ok(client.get("/api/document-audits"))
        rows = got if isinstance(got, list) else next(iter(got.values()))
        return [r["id"] for r in rows[:2]]

    def check(row):
        return _ok(client.get(f"/api/document-audits/{row}/check"))

    old = generate()
    assert all(check(r)["matches"] for r in old)
    # a W-2 made before the benefit code had its box 12 code
    _set(client, plan, w2_box12_employee="D")
    for row in old:
        body = check(row)
        assert body["matches"] is True
        assert "it was generated by admin. Re-figured today the W-" in body["message"]
        assert "also has box 12 amounts" in body["message"]
    # and with the company renamed as well
    _ok(client.put("/api/settings", json={"company_name": "Test Company Two"}))
    body = check(old[0])
    assert body["employer_changed"] is True
    assert "also has box 12 amounts" in body["message"]
    new = generate()
    for row in new:
        assert check(row)["matches"] and "box 12" not in check(row)["message"]
    _set(client, plan, w2_box12_employee="S")
    body = check(new[1])  # the W-2; the W-3's total is the same
    assert body["matches"] is False
    assert "or a benefit code's W-2 box 12 code, changed" in body["message"]
    _run(client, emp, month="08")
    assert check(old[0])["matches"] is False


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------
def test_the_presets_carry_their_codes(client):
    codes = {
        c["code"]: c for c in _ok(client.post("/api/benefits/codes/seed-standard"))
    }
    assert {
        k: (c["w2_box12_employee"], c["w2_box12_employer"])
        for k, c in codes.items()
        if c["w2_box12_employee"] or c["w2_box12_employer"]
    } == {
        "HSA": ("W", "W"),
        "401K": ("D", None),
        "SIMPLE": ("S", None),
        "ROTH401K": ("AA", None),
        "GTL": (None, "C"),
    }
    assert "2% nonelective" in codes["SIMPLE"]["notes"]


def test_the_simple_preset_on_a_paycheck(client, db_session):
    from app.models.payroll import PayStub
    from app.services.payroll_service import stub_taxable_wages

    codes = {
        c["code"]: c for c in _ok(client.post("/api/benefits/codes/seed-standard"))
    }
    plain, two, five = (_emp(client, n) for n in ("Ann", "Bea", "Cal"))
    _enroll(client, two, codes["SIMPLE"], employee_rate=2)
    _enroll(client, five, codes["SIMPLE"], employee_rate=5)
    _run(client, plain, two, five)  # 80 hours at $50: $4,000 each
    stubs = {s.employee_id: s for s in db_session.query(PayStub)}
    line = {e: stubs[e].benefits[0] for e in (two, five)}
    assert (line[two].employee_amount, line[two].employer_amount) == (80, 80)
    # dollar for dollar up to 3% of pay
    assert (line[five].employee_amount, line[five].employer_amount) == (200, 120)
    wages = stub_taxable_wages(stubs[five])
    assert (wages["federal"], wages["ss"], wages["medicare"]) == (3800, 4000, 4000)
    assert stubs[five].federal_tax < stubs[plain].federal_tax
    assert stubs[five].ss_tax == stubs[plain].ss_tax
    assert stubs[five].medicare_tax == stubs[plain].medicare_tax
    # state wages, as the 401K preset
    assert codes["SIMPLE"]["reduces_state"] is codes["401K"]["reduces_state"] is True
    w2 = _w2(db_session, five)
    assert w2["box1_federal_wages"] == D("3800.00")
    assert w2["box3_ss_wages"] == w2["box5_medicare_wages"] == D("4000.00")
    # the match is not in box 12
    assert w2["box12"] == [{"code": "S", "amount": D("200.00")}]
    assert w2["box13_retirement_plan"] is True


def test_the_simple_preset_as_a_nonelective_contribution(client, db_session):
    """As its note says: percent of gross and an employer rate of 2, for an
    employee who defers nothing too."""
    codes = {
        c["code"]: c for c in _ok(client.post("/api/benefits/codes/seed-standard"))
    }
    _set(client, codes["SIMPLE"], employer_calc_method="percent_of_gross")
    emp = _emp(client)
    _enroll(client, emp, codes["SIMPLE"], employer_rate=2)
    run = _run(client, emp)
    [b] = run["stubs"][0]["benefits"]
    assert (b["employee_amount"], b["employer_amount"]) == (0, 80)
    assert "box12" not in _w2(db_session, emp)


# ---------------------------------------------------------------------------
# Opening balances
# ---------------------------------------------------------------------------
def test_an_opening_balances_benefits_are_counted_and_one_with_none_is_named(
    client, db_session
):
    """The opening balance's benefit amounts are part of the year's box 12; an
    opening with none, for an employee the benefit applies to, is named."""
    plan = _code(client, "PLAN", 100, w2_box12_employee="S")
    other = _code(client, "DUES", 5)
    paid, before, enrolled, none = (
        _emp(client, n) for n in ("Ann", "Bea", "Cal", "Dot")
    )
    openings = {paid: [], before: [plan], enrolled: [], none: [other]}
    for emp, codes in openings.items():
        _ok(
            client.put(
                f"/api/employees/{emp}/opening-ytd",
                json={
                    "year": 2026,
                    "as_of": "2026-06-30",
                    "quarters": [{"quarter": 2, "gross": 1000}],
                    "benefits": [
                        {"benefit_code_id": c["id"], "employee_amount": 70}
                        for c in codes
                    ],
                },
            )
        )
    _enroll(client, paid, plan)
    _enroll(client, enrolled, plan)
    _run(client, paid)
    said = (
        "{} Ortiz: the 2026 opening balance has no benefit amounts for box 12 of "
        "the W-2, so box 12 (and the Retirement plan mark in box 13) holds only "
        "what SlowBooks Pro recorded. Add the earlier payroll's under Benefits "
        "in the opening balance."
    )
    got = _ok(client.get("/api/tax-forms/work-state-missing?year=2026"))["warnings"]
    assert got == [said.format(n) for n in ("Ann", "Cal")]
    form = _ok(client.post(f"/api/payroll/forms/w2/{paid}?year=2026"))
    assert form["warnings"] == [said.format("Ann")]
    assert form["box_12"] == [{"code": "S", "amount": "100.00"}]
    form = _ok(client.post(f"/api/payroll/forms/w2/{none}?year=2026"))
    assert "warnings" not in form
    # the earlier payroll's deferrals are in box 12, and mark box 13
    w2 = _w2(db_session, before)
    assert w2["box12"] == [{"code": "S", "amount": D("70.00")}]
    assert w2["box13_retirement_plan"] is True
    form = _ok(client.post(f"/api/payroll/forms/w2/{before}?year=2026"))
    assert "warnings" not in form
    # and they add to what SlowBooks Pro withheld after
    _enroll(client, before, plan)
    _run(client, before)
    assert _w2(db_session, before)["box12"] == [{"code": "S", "amount": D("170.00")}]
