"""Earnings types (#1690): the pay items a company sets up itself.

The list and its rules; a run's lines figured four ways; each tax's wages,
the year-to-date wage bases and the 941, 940, SUI and W-2 following a
type's switches; the journal entry; the stub; the register; overtime hours
that count; void, discard, roles and the audit log. Every name and number
is made up."""

import csv
import io
from decimal import Decimal as D

import pytest

from app.models.payroll import PayStub
from app.services import paystub_pdf
from app.services.payroll_service import calculate_withholdings, stub_taxable_wages
from tests.test_earnings_types_unchanged_1690 import _emp, _ok

ALL_TAXES = ("federal", "state", "local", "ss", "medicare", "futa", "suta")
TYPES = "/api/payroll/earnings-types"


def kind(client, name, calc="hours_rate", **kw):
    return _ok(client.post(TYPES, json={"name": name, "calc_method": calc, **kw}))


def untaxed(*taxes):
    return {f"subject_{t}": False for t in taxes or ALL_TAXES}


def run_json(stubs, month="07", **kw):
    return {
        "period_start": f"2026-{month}-01",
        "period_end": f"2026-{month}-14",
        "pay_date": f"2026-{month}-20",
        "stubs": stubs,
        **kw,
    }


def make(client, stubs, month="07", **kw):
    return _ok(client.post("/api/payroll", json=run_json(stubs, month, **kw)))


def refused(client, stubs, **kw):
    r = client.post("/api/payroll", json=run_json(stubs, **kw))
    assert r.status_code == 422, r.text
    assert client.get("/api/payroll").json() == []
    return r.json()["detail"]


def process(client, run):
    return _ok(client.post(f"/api/payroll/{run['id']}/process"))


def line(type_, **kw):
    return {"earnings_type_id": type_["id"], **kw}


def account(client, number, name, type_="expense"):
    return _ok(
        client.post(
            "/api/accounts",
            json={"account_number": number, "name": name, "account_type": type_},
        )
    )["id"]


def entry(db, run_id):
    """{(account name, description): debit - credit} of the run's entry."""
    from app.models.transactions import Transaction

    txn = db.query(Transaction).filter_by(source_type="payroll", source_id=run_id).one()
    assert sum(ln.debit - ln.credit for ln in txn.lines) == 0
    return {(ln.account.name, ln.description): ln.debit - ln.credit for ln in txn.lines}


@pytest.fixture
def books(client, seed_accounts):
    return client


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------
def test_a_type_is_made_changed_and_made_inactive(books):
    t = kind(books, "  Holiday ")
    assert t["name"] == "Holiday" and t["is_active"] and not t["used"]
    assert all(t[f"subject_{x}"] for x in ALL_TAXES) and not t["counts_overtime"]
    t = _ok(books.put(f"{TYPES}/{t['id']}", json={"subject_ss": False}))
    assert t["subject_ss"] is False and t["subject_medicare"] is True
    _ok(books.put(f"{TYPES}/{t['id']}", json={"is_active": False}))
    assert books.get(TYPES).json() == []
    listed = books.get(TYPES, params={"include_inactive": True}).json()
    assert [x["name"] for x in listed] == ["Holiday"]
    assert _ok(books.get(f"{TYPES}/{t['id']}"))["is_active"] is False
    assert books.get(f"{TYPES}/999").status_code == 404


def test_what_a_type_is_refused_for(books, seed_accounts):
    kind(books, "Holiday")
    cases = [
        ({"name": "HOLIDAY"}, 409, "already an earnings type named Holiday"),
        ({"name": " "}, 422, ""),
        ({"name": "Shift", "calc_method": "hours_multiplier"}, 422, "multiplier"),
        ({"name": "Shift", "calc_method": "flat"}, 422, "flat amount"),
        ({"name": "Shift", "calc_method": "tips"}, 422, ""),
        (
            {"name": "Shift", "calc_method": "flat", "flat_amount": 10.005},
            422,
            "whole cents",
        ),
        (
            {"name": "Shift", "expense_account_id": seed_accounts["1000"].id},
            422,
            "earnings type's expense account",
        ),
        ({"name": "Shift", "expense_account_id": 99999}, 422, "expense account"),
        ({"name": "Shift", "w2_box12_code": "D"}, 422, ""),
    ]
    for body, status, words in cases:
        r = books.post(TYPES, json=body)
        assert r.status_code == status, (body, r.text)
        assert words in r.text, (body, r.text)
    # a figure another calculation would use is not kept
    t = kind(books, "Shift", multiplier=2, flat_amount=5)
    assert t["multiplier"] is None and t["flat_amount"] is None


def test_a_used_type_is_never_deleted(books):
    emp = _emp(books, "Hal")
    used, free = kind(books, "Holiday"), kind(books, "Sick")
    run = make(books, [{"employee_id": emp, "earnings": [line(used, hours=8)]}])
    r = books.delete(f"{TYPES}/{used['id']}")
    assert r.status_code == 409 and "Make it inactive" in r.json()["detail"]
    assert _ok(books.get(f"{TYPES}/{used['id']}"))["used"] is True
    _ok(books.delete(f"{TYPES}/{free['id']}"))
    # a discarded draft used it no longer
    _ok(books.delete(f"/api/payroll/{run['id']}"))
    _ok(books.delete(f"{TYPES}/{used['id']}"))


# ---------------------------------------------------------------------------
# The lines
# ---------------------------------------------------------------------------
def test_the_four_calculations(books):
    emp = _emp(books, "Hal")
    lines = [
        line(kind(books, "Holiday"), hours=8),
        line(kind(books, "Call-In", "hours_multiplier", multiplier=1.5), hours=2.25),
        line(kind(books, "Phone", "flat", flat_amount=25)),
        line(kind(books, "Commission", "typed"), amount=300.1),
    ]
    run = make(books, [{"employee_id": emp, "hours": 40, "earnings": lines}])
    stub = run["stubs"][0]
    assert [e["amount"] for e in stub["earnings"]] == [160, 67.5, 25, 300.1]
    assert [e["hours"] for e in stub["earnings"]] == [8, 2.25, None, None]
    assert [e["rate"] for e in stub["earnings"]] == [20, 20, None, None]
    assert stub["gross_pay"] == 800 + 552.6 == run["total_gross"]
    # the hours worked stay the ones the run was given
    assert stub["hours"] == 40
    # taxed as the same gross without lines is
    plain = make(books, [{"employee_id": emp, "gross_override": 1352.6}])["stubs"][0]
    for tax in ("federal_tax", "ss_tax", "medicare_tax", "state_tax", "suta_tax"):
        assert stub[tax] == plain[tax]
    assert stub["net_pay"] == plain["net_pay"]


def test_lines_on_bonus_and_off_cycle_runs(books):
    emp = _emp(books, "Hal")
    award = kind(books, "Award", "typed")
    for run_type in ("bonus", "off_cycle"):
        run = make(
            books,
            [
                {
                    "employee_id": emp,
                    "gross_override": 0,
                    "supplemental": True,
                    "earnings": [line(award, amount=500)],
                }
            ],
            run_type=run_type,
        )
        stub = run["stubs"][0]
        assert stub["gross_pay"] == 500 and stub["federal_tax"] == 110  # 22%


def test_a_salaried_rate_is_the_salary_over_2080_hours(books):
    emp = _emp(books, "Sal", pay_type="salary", pay_rate=50000)
    run = make(
        books,
        [{"employee_id": emp, "earnings": [line(kind(books, "Holiday"), hours=8)]}],
    )
    e = run["stubs"][0]["earnings"][0]
    assert e["rate"] == 24.0385 and e["amount"] == 192.31
    assert run["stubs"][0]["gross_pay"] == round(1923.08 + 192.31, 2)


def test_what_a_line_is_refused_for(books):
    hal = _emp(books, "Hal")
    free = _emp(books, "Fay", pay_rate=0)
    hours, flat = kind(books, "Holiday"), kind(books, "Phone", "flat", flat_amount=5)
    typed = kind(books, "Commission", "typed")
    old = kind(books, "Old")
    _ok(books.put(f"{TYPES}/{old['id']}", json={"is_active": False}))
    for who, bad, words in [
        (hal, line(hours), "Hal Example: enter the hours of Holiday"),
        (hal, line(hours, hours=1, amount=5), "not an amount"),
        (hal, line(flat, amount=5), "Leave the amount out"),
        (hal, line(typed, hours=1), "Leave its hours out"),
        (hal, line(typed), "Enter an amount"),
        (hal, line(old, hours=8), "Old is inactive"),
        (hal, {"earnings_type_id": 999, "hours": 1}, "999 was not found"),
        (free, line(hours, hours=8), "Set the employee's pay rate"),
    ]:
        said = refused(books, [{"employee_id": who, "hours": 40, "earnings": [bad]}])
        assert words in said, said
    for body in (line(typed, amount=1.005), line(typed, amount=-1)):
        r = books.post(
            "/api/payroll", json=run_json([{"employee_id": hal, "earnings": [body]}])
        )
        assert r.status_code == 422


def test_a_changed_type_changes_no_run_already_made(books, db_session):
    emp = _emp(books, "Hal")
    t = kind(books, "Holiday")
    run = make(books, [{"employee_id": emp, "earnings": [line(t, hours=8)]}])
    _ok(
        books.put(
            f"{TYPES}/{t['id']}",
            json={
                "name": "Paid Holiday",
                "calc_method": "hours_multiplier",
                "multiplier": 2,
                **untaxed(),
            },
        )
    )
    e = _ok(books.get(f"/api/payroll/{run['id']}"))["stubs"][0]["earnings"][0]
    assert (e["name"], e["amount"], e["subject_ss"]) == ("Holiday", 160, True)


# ---------------------------------------------------------------------------
# The taxes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("tax", ALL_TAXES)
def test_each_switch_takes_the_line_off_its_own_tax_only(tax):
    kw = dict(work_state="PA", local_tax_rate=1, suta_rate=D("0.03"), year=2026)
    whole = calculate_withholdings(D("2000"), **kw)
    less = calculate_withholdings(D("2000"), not_subject={tax: D("500")}, **kw)
    smaller = calculate_withholdings(D("1500"), **kw)

    def of(r):
        d = r["detail"]
        return {
            "federal": r["federal"],
            "state": r["state_income"],
            "local": d["PA local income tax"],
            "ss": (r["ss"], r["employer_ss"]),
            "medicare": (r["medicare"], r["employer_medicare"]),
            "futa": r["futa"],
            "suta": r["suta"],
            # the state's own premium has no switch
            "premium": d["PA employee unemployment contribution"],
        }

    a, b, c = of(whole), of(less), of(smaller)
    assert b[tax] == c[tax] != a[tax]
    assert {k: v for k, v in b.items() if k != tax} == {
        k: v for k, v in a.items() if k != tax
    }
    assert calculate_withholdings(D("2000"), not_subject={}, **kw) == whole


@pytest.mark.parametrize(
    "state,premium",
    [
        ("CA", "CA SDI"),
        ("NY", "NY PFL"),
        ("OR", "OR statewide transit tax"),
        ("WA", "WA Cares"),
    ],
)
def test_state_premiums_stay_when_no_pay_is_state_taxable(state, premium):
    whole = calculate_withholdings(D("1000"), work_state=state, year=2026)
    none = calculate_withholdings(
        D("1000"), work_state=state, year=2026, not_subject={"state": D("1000")}
    )
    assert none["state_income"] == 0
    assert none["detail"][premium] == whole["detail"][premium] > 0
    assert none["state_other_employee"] == whole["state_other_employee"]


def test_the_stub_reads_back_the_wages_the_paycheck_taxed(books, db_session):
    emp = _emp(books, "Hal", local_tax_rate=1)
    t = kind(books, "Award", "typed", **untaxed("federal", "ss", "local"))
    run = make(
        books,
        [
            {
                "employee_id": emp,
                "hours": 80,
                "pretax_deductions": 100,
                "earnings": [line(t, amount=400)],
            }
        ],
    )
    stub = db_session.get(PayStub, run["stubs"][0]["id"])
    assert stub_taxable_wages(stub) == {
        "gross": D("2000"),
        "federal": D("1500"),
        "state": D("1900"),
        "local": D("1500"),
        "fica": D("2000"),
        "ss": D("1600"),
        "medicare": D("2000"),
        "futa": D("2000"),
        "suta": D("2000"),
    }
    assert stub.ss_tax == D("99.20") and stub.medicare_tax == D("29.00")


def test_a_percent_of_taxable_benefit_leaves_the_exempt_line_out(books, db_session):
    from datetime import date

    from app.services import benefits_engine as be

    class Code:
        id = 0
        kind, category, calc_method = "deduction", "pretax", "percent_of_taxable"
        employer_calc_method = None
        tracks_balance = reduces_state = reduces_fica = False
        reduces_federal = True

    class Rule:
        code, employee_rate, employer_rate = Code, D("10"), D("0")
        wage_base_ceiling = per_period_cap = annual_cap = None
        employer_annual_cap = employer_match_limit_pct = assignment = None
        tiers = None

    class Emp:
        id = 0

    args = (db_session, Emp, D("1000"), D("0"), date(2026, 7, 1), date(2026, 7, 14))
    plain = be.compute(*args, 2026, resolved=[Rule])
    less = be.compute(*args, 2026, resolved=[Rule], federal_exempt=D("400"))
    assert plain.pretax_total == plain.pretax_federal == D("100.00")
    assert less.pretax_total == less.pretax_federal == D("60.00")


def test_the_wage_bases_and_the_forms_follow_the_switches(books, db_session):
    """$6,000 of wages and $4,000 not subject to Social Security, FUTA,
    SUTA or federal income tax: the next check still has room under each
    base, and the forms carry the same wages."""
    from app.routes.payroll.ytd import wage_base_ytd
    from app.services.tax_forms.form_940 import compute_940
    from app.services.tax_forms.form_941 import compute_941
    from app.services.tax_forms.state_sui import compute_sui
    from app.services.tax_forms.w2_w3 import compute_w2

    emp = _emp(books, "Hal")
    t = kind(books, "Award", "typed", **untaxed("federal", "ss", "futa", "suta"))
    stub = {"employee_id": emp, "earnings": [line(t, amount=4000)]}
    process(books, make(books, [{**stub, "gross_override": 6000}]))
    assert wage_base_ytd(db_session, emp, 2026, "PA") == {
        "ss": D("6000"),
        "medicare": D("10000"),
        "futa": D("6000"),
        "suta": D("6000"),
        "state": D("10000"),
    }
    second = make(books, [{**stub, "gross_override": 3000}], month="08")
    assert second["stubs"][0]["futa_tax"] == 6.0  # $1,000 left of $7,000
    process(books, second)

    q3 = compute_941(db_session, 2026, 3)
    assert q3["total_wages"] == q3["social_security_wages"] == D("9000")
    assert q3["medicare_wages"] == D("17000")
    assert q3["fractions_of_cents"] == 0
    f940 = compute_940(db_session, 2026)
    assert f940["total_payments"] == D("17000")
    assert f940["futa_taxable_wages"] == D("7000")
    assert f940["total_futa_tax"] == D("42.00")
    sui = compute_sui(db_session, 2026, 3, "PA")
    assert sui["total_wages"] == D("17000")
    assert sui["total_suta_taxable_wages"] == D("9000")
    w2 = compute_w2(db_session, 2026, emp)
    assert w2["box1_federal_wages"] == w2["box3_ss_wages"] == D("9000")
    assert w2["box5_medicare_wages"] == w2["box16_state_wages"] == D("17000")
    assert "box14" not in w2


def test_w2_box_16_and_box_14(books, db_session):
    from app.services.tax_forms.w2_w3 import compute_w2, render_w2_html

    emp = _emp(books, "Hal")
    other = _emp(books, "Ida")
    a = kind(books, "Award", "typed", w2_box14_label="AWARD", **untaxed("state"))
    b = kind(books, "Extra Award", "typed", w2_box14_label="AWARD")
    for month in ("07", "08"):
        lines = [line(a, amount=100), line(b, amount=50)]
        run = make(
            books,
            [
                {"employee_id": emp, "hours": 10, "earnings": lines},
                {"employee_id": other, "hours": 10},
            ],
            month=month,
        )
        process(books, run)
    w2 = compute_w2(db_session, 2026, emp)
    assert w2["box1_federal_wages"] == D("700") and w2["box16_state_wages"] == D("500")
    assert w2["box14"] == [{"label": "AWARD", "amount": D("300")}]
    html = render_w2_html(db_session, 2026, emp, {"name": "Test Company"})
    # the 2026 form names the box 14a (#1691 prints the Local Services Tax there too)
    assert "Box 14a &mdash; Other" in html and "AWARD: $300.00" in html
    got = _ok(books.post(f"/api/payroll/forms/w2/{emp}", params={"year": 2026}))
    assert got["box_14"] == [{"label": "AWARD", "amount": "300.00"}]
    plain = _ok(books.post(f"/api/payroll/forms/w2/{other}", params={"year": 2026}))
    assert "box_14" not in plain


# ---------------------------------------------------------------------------
# Posting, void and discard
# ---------------------------------------------------------------------------
def test_each_line_debits_its_own_account(books, db_session):
    emp = _emp(books, "Hal")
    acct = account(books, "6112", "Holiday Pay")
    lines = [
        line(kind(books, "Holiday", expense_account_id=acct), hours=8),
        line(kind(books, "Sick"), hours=4),
    ]
    run = make(books, [{"employee_id": emp, "hours": 40, "earnings": lines}])
    plain = make(books, [{"employee_id": emp, "gross_override": 1040}])
    process(books, run)
    process(books, plain)
    got, before = entry(db_session, run["id"]), entry(db_session, plain["id"])
    wages = next(k for k in before if k[1] == "Gross wages")
    assert before[wages] == D("1040")
    assert got.pop(("Holiday Pay", "Holiday")) == D("160")
    # the line with no account of its own stays in gross wages
    assert got[wages] == D("880")
    # and every other line is the one the same gross always posted
    del got[wages], before[wages]
    assert got == before

    _ok(books.post(f"/api/payroll/{run['id']}/void", params={"confirm": True}))
    from app.models.accounts import Account
    from app.models.transactions import TransactionLine

    held = db_session.query(TransactionLine).filter_by(account_id=acct).all()
    assert sum(ln.debit - ln.credit for ln in held) == 0 and len(held) == 2
    assert db_session.get(Account, acct).name == "Holiday Pay"


def test_an_account_gone_inactive_is_refused_in_a_sentence(books, db_session):
    emp = _emp(books, "Hal")
    acct = account(books, "6112", "Holiday Pay")
    t = kind(books, "Holiday", expense_account_id=acct)
    run = make(books, [{"employee_id": emp, "earnings": [line(t, hours=8)]}])
    from app.models.accounts import Account

    db_session.get(Account, acct).is_active = False
    db_session.commit()
    r = books.post(f"/api/payroll/{run['id']}/process")
    assert r.status_code == 400 and r.json()["detail"].startswith("Holiday: ")
    assert _ok(books.get(f"/api/payroll/{run['id']}"))["status"] == "draft"
    # the rest of the type can still be changed
    _ok(books.put(f"{TYPES}/{t['id']}", json={"name": "Paid Holiday"}))


def test_a_void_run_leaves_the_year_and_a_discard_leaves_no_line(books, db_session):
    from app.models.earnings_types import PayStubEarning
    from app.services.tax_forms.w2_w3 import compute_w2

    emp = _emp(books, "Hal")
    t = kind(books, "Holiday", w2_box14_label="HOL")
    stubs = [{"employee_id": emp, "earnings": [line(t, hours=8)]}]
    paid = make(books, stubs)
    process(books, paid)
    assert "box14" in compute_w2(db_session, 2026, emp)
    _ok(books.post(f"/api/payroll/{paid['id']}/void", params={"confirm": True}))
    db_session.expire_all()
    assert "box14" not in compute_w2(db_session, 2026, emp)
    draft = make(books, stubs, month="08")
    assert db_session.query(PayStubEarning).count() == 2
    _ok(books.delete(f"/api/payroll/{draft['id']}"))
    assert db_session.query(PayStubEarning).count() == 1


# ---------------------------------------------------------------------------
# Overtime: said, never figured
# ---------------------------------------------------------------------------
def test_hours_that_count_are_totaled_and_no_pay_is_changed(books):
    emp = _emp(books, "Hal")
    t = kind(books, "Travel Time", counts_overtime=True)
    quiet = kind(books, "Holiday")

    def run(hours, extra, type_=t, **kw):
        return make(
            books,
            [
                {
                    "employee_id": emp,
                    "hours": hours,
                    "earnings": [line(type_, hours=extra)],
                    **kw,
                }
            ],
        )

    under = run(76, 4)
    assert not any("count toward" in w for w in under["warnings"])
    assert any("80.00 hours count toward overtime" in n for n in under["notes"])
    over = run(76, 6)
    assert any("more than 40 straight-time hours" in w for w in over["warnings"])
    assert over["stubs"][0]["overtime_hours"] == 0
    assert over["stubs"][0]["gross_pay"] == 82 * 20
    # with the hours past 40 entered as overtime there is nothing to say
    typed = run(76, 6, overtime_hours=2)
    assert not any("more than 40" in n for n in typed["notes"] + typed["warnings"])
    # a type that doesn't count says nothing
    off = run(80, 16, quiet)
    assert not any("overtime" in n for n in off["notes"] + off["warnings"])


# ---------------------------------------------------------------------------
# The pay stub
# ---------------------------------------------------------------------------
def printed(client, run, stub, monkeypatch):
    seen = []
    with monkeypatch.context() as m:
        m.setattr(paystub_pdf, "render_pdf", lambda html: seen.append(html) or b"")
        r = client.get(f"/api/payroll/{run['id']}/paystub/{stub['id']}")
    assert r.status_code == 200, r.text
    return seen[0]


def rows_of(html):
    """The Earnings table's rows as [[cell text, ...], ...]."""
    import re

    table = html[html.index(">Earnings<") : html.index(">Deductions<")]
    return [
        [
            re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", c)).strip()
            for c in re.findall(r"<td.*?</td>", r, re.S)
        ]
        for r in re.findall(r"<tr.*?</tr>", table, re.S)
        if "<td" in r
    ]


def test_each_type_has_its_own_line_with_the_year_to_date(books, monkeypatch):
    emp = _emp(books, "Hal")
    hol = kind(books, "Holiday")
    call = kind(books, "Call-In", "hours_multiplier", multiplier=1.5)
    com = kind(books, "Commission", "typed")
    first = make(
        books,
        [
            {
                "employee_id": emp,
                "hours": 40,
                "earnings": [line(hol, hours=8), line(com, amount=100)],
            }
        ],
    )
    process(books, first)
    run = make(
        books,
        [
            {
                "employee_id": emp,
                "hours": 40,
                "earnings": [
                    line(hol, hours=4),
                    line(call, hours=2),
                    line(hol, hours=4),
                ],
            }
        ],
        month="08",
    )
    rows = rows_of(printed(books, run, run["stubs"][0], monkeypatch))
    assert rows == [
        ["Gross Wages", "$800.00", "$1,600.00"],
        [
            "Holiday 8.00 hrs at $20.00; 16.00 hrs year to date",
            "$160.00",
            "$320.00",
        ],
        [
            "Call-In 2.00 hrs at $20.00 × 1.5; 2.00 hrs year to date",
            "$60.00",
            "$60.00",
        ],
        ["Commission", "$0.00", "$100.00"],
        ["Total Gross", "$1,020.00", "$2,080.00"],
    ]


def test_a_stub_with_no_line_is_as_it_was_beside_one_with(books, monkeypatch):
    emp = _emp(books, "Hal")
    t = kind(books, "Holiday")
    first = make(books, [{"employee_id": emp, "earnings": [line(t, hours=8)]}])
    process(books, first)
    run = make(books, [{"employee_id": emp, "hours": 40}], month="08")
    assert rows_of(printed(books, run, run["stubs"][0], monkeypatch)) == [
        ["Gross Wages", "$800.00", "$960.00"],
        ["Total Gross", "$800.00", "$960.00"],
    ]


def test_a_union_stub_carries_lines_beside_its_own(books, db_session, monkeypatch):
    from tests.test_union_options_1654 import member, mini

    uma = member(books, mini(books), first_name="Uma")["id"]
    t = kind(books, "Holiday")
    plain = make(books, [{"employee_id": uma, "hours": 40}])["stubs"][0]
    run = make(
        books,
        [{"employee_id": uma, "hours": 40, "earnings": [line(t, hours=8)]}],
        month="08",
    )
    stub = run["stubs"][0]
    # the home classification's wage on the sheet, not the employee's rate
    assert stub["earnings"][0]["rate"] == 40 and stub["gross_pay"] == 1920
    # the sheet's wages and funds are figured as without the line
    assert stub["union_wages"] == plain["union_wages"]
    assert stub["union_funds"] == plain["union_funds"]
    rows = rows_of(printed(books, run, stub, monkeypatch))
    assert [r[1] for r in rows] == ["$1,600.00", "$320.00", "$1,920.00"]
    assert rows[1][0].startswith("Holiday 8.00 hrs at $40.00")
    process(books, run)


def test_a_union_member_with_no_sheet_in_force_is_refused(books):
    from tests.test_union_options_1654 import member, mini

    uma = member(books, mini(books), first_name="Uma")["id"]
    t = kind(books, "Holiday")
    said = refused(
        books,
        [{"employee_id": uma, "gross_override": 0, "earnings": [line(t, hours=8)]}],
        month="03",
    )
    assert "no wage in force on 2026-03-14" in said


# ---------------------------------------------------------------------------
# The payroll register
# ---------------------------------------------------------------------------
def test_the_register_has_a_column_only_for_types_that_were_paid(books):
    hal, ida = _emp(books, "Hal"), _emp(books, "Ida")
    t = kind(books, "Holiday")
    kind(books, "Never Used")
    process(books, make(books, [{"employee_id": hal, "hours": 40}]))
    aug = [
        {"employee_id": hal, "hours": 40, "earnings": [line(t, hours=8)]},
        {"employee_id": ida, "hours": 10},
    ]
    process(books, make(books, aug, month="08"))
    make(books, aug, month="09")  # a draft is not in it

    def get(start, end, path="", **kw):
        return books.get(
            f"/api/payroll/register{path}",
            params={"start_date": start, "end_date": end, **kw},
        )

    july = _ok(get("2026-07-01", "2026-07-31"))
    assert july["earnings_types"] == [] and D(str(july["total"]["gross"])) == 800
    year = _ok(get("2026-01-01", "2026-12-31"))
    assert [x["name"] for x in year["earnings_types"]] == ["Holiday"]
    by = {e["employee_name"]: e for e in year["employees"]}
    assert D(str(by["Hal Example"]["wages"])) == 1600
    assert D(str(by["Hal Example"]["earnings"][0]["amount"])) == 160
    assert by["Ida Example"]["earnings"] == []
    assert [len(r["earnings"]) for r in year["runs"]] == [0, 1]
    assert len(year["paychecks"]) == 3
    t_ = {k: D(str(v)) for k, v in year["total"].items() if k != "earnings"}
    assert t_["gross"] == t_["wages"] + 160 == D("1960")
    assert t_["net"] == t_["gross"] - sum(
        t_[k]
        for k in ("federal_tax", "ss_tax", "medicare_tax", "state_tax", "state_other")
    )
    assert get("2026-02-01", "2026-01-01").status_code == 422
    for view, n in (("employees", 2), ("runs", 2), ("paychecks", 3)):
        r = get("2026-01-01", "2026-12-31", "/csv", view=view)
        rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        assert len(rows) == n + 2 and len({len(x) for x in rows}) == 1
        total = dict(zip(rows[0], rows[-1]))
        assert total["Holiday Hours"] == "8.00" and total["Holiday"] == "160.00"
        assert total["Gross Pay"] == "1960.00"
    r = get("2026-07-01", "2026-07-31", "/csv")
    assert "Holiday" not in r.content.decode("utf-8-sig")


# ---------------------------------------------------------------------------
# Who may, and the audit log
# ---------------------------------------------------------------------------
def test_tokens_need_the_payroll_grant(books):
    from tests.test_api_token_payroll_grant_755 import _bearer, _mint

    emp = _emp(books, "Hal")
    granted = _bearer(_mint(books, "agent-payroll", allow_payroll=True)["token"])
    plain = _bearer(_mint(books, "agent-books")["token"])
    reader = _bearer(_mint(books, "agent-reader", role="readonly")["token"])
    register = "/api/payroll/register?start_date=2026-01-01&end_date=2026-12-31"
    for c in (plain, reader):
        assert c.get(TYPES).status_code == 403
        assert c.post(TYPES, json={"name": "Holiday"}).status_code == 403
        assert c.get(register).status_code == 403
    t = _ok(granted.post(TYPES, json={"name": "Holiday"}))
    run = make(granted, [{"employee_id": emp, "earnings": [line(t, hours=8)]}])
    assert run["stubs"][0]["earnings"][0]["name"] == "Holiday"
    assert granted.get(register).status_code == 200


def test_the_audit_log_holds_them_as_payroll_rows(books, db_session):
    from app.models.audit import AuditLog
    from app.services.audit_redaction import HR_TABLES

    emp = _emp(books, "Hal")
    t = kind(books, "Holiday")
    _ok(books.put(f"{TYPES}/{t['id']}", json={"name": "Paid Holiday"}))
    make(books, [{"employee_id": emp, "earnings": [line(t, hours=8)]}])
    rows = db_session.query(AuditLog).all()
    said = {(r.table_name, r.action) for r in rows}
    assert {("earnings_types", "INSERT"), ("earnings_types", "UPDATE")} <= said
    assert ("pay_stub_earnings", "INSERT") in said
    assert {"earnings_types", "pay_stub_earnings"} <= HR_TABLES
