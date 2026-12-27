"""Wages not paid in cash (#1729): an earnings type added to taxable wages
only, the more than 2% S corporation shareholder mark, and a benefit code
whose employer side is taxable to the employee.

Each paycheck is compared with the same one without the amount: the tax
wages, the net, the journal entry, the forms, the stub and the register, and
what is refused. Every name and number is made up."""

import csv
import io
from decimal import Decimal as D

import pytest

from app.models.payroll import PayStub
from app.services.payroll_service import calculate_withholdings, stub_taxable_wages
from app.services.tax_forms.form_940 import compute_940
from app.services.tax_forms.form_941 import compute_941
from app.services.tax_forms.state_sui import compute_sui
from app.services.tax_forms.w2_w3 import compute_w2, compute_w3
from tests.test_earnings_types_1690 import (
    ALL_TAXES,
    TYPES,
    account,
    entry,
    kind,
    line,
    make,
    printed,
    process,
    refused,
    rows_of,
    untaxed,
)
from tests.test_earnings_types_unchanged_1690 import _emp, _ok

FEDERAL_ONLY = untaxed("state", "local", "ss", "medicare", "futa", "suta")
TAXES = (
    "federal_tax",
    "state_tax",
    "state_other_employee",
    "ss_tax",
    "medicare_tax",
    "employer_ss_tax",
    "employer_medicare_tax",
    "futa_tax",
    "suta_tax",
    "state_other_employer",
)


@pytest.fixture
def books(client, seed_accounts):
    return client


def salaried(client, first="Lena", **kw):
    # $2,000.00 every two weeks
    body = {"pay_type": "salary", "pay_rate": 52000, "scorp_shareholder": True}
    return _emp(client, first, **{**body, **kw})


def premium(client, name="2% Shareholder Health", **kw):
    """The page's ready-made type (its own copy is in the node test)."""
    body = {
        "non_cash": True,
        "shareholders_only": True,
        "w2_box14_label": "SCorp MP",
        **FEDERAL_ONLY,
    }
    return kind(client, name, "typed", **{**body, **kw})


def pair(client, extra, **emp):
    """(the stub with `extra` earnings, the same one without), two employees
    alike on one run each, both processed."""
    a, b = salaried(client, "Lena", **emp), salaried(client, "Omar", **emp)
    one = make(client, [{"employee_id": a, "earnings": extra}])
    two = make(client, [{"employee_id": b}])
    process(client, one)
    process(client, two)
    return one, two, a, b


def changed(stub, plain):
    """{tax column: how much more} the stub has than the plain one."""
    out = {k: round(stub[k] - plain[k], 2) for k in TAXES}
    return {k: v for k, v in out.items() if v}


# ---------------------------------------------------------------------------
# A type not paid in cash
# ---------------------------------------------------------------------------
def test_a_premium_taxed_for_federal_income_tax_only(books, db_session):
    run, plain_run, lena, omar = pair(books, [line(premium(books), amount=1000)])
    stub, plain = run["stubs"][0], plain_run["stubs"][0]
    # cash gross as it was; only federal withholding moves, and the net with it
    assert stub["gross_pay"] == plain["gross_pay"] == run["total_gross"] == 2000
    more = calculate_withholdings(D("3000"), year=2026)["federal"]
    assert D(str(stub["federal_tax"])) == more
    extra = changed(stub, plain)
    assert list(extra) == ["federal_tax"]
    assert round(plain["net_pay"] - stub["net_pay"], 2) == extra["federal_tax"] > 0
    assert stub["earnings"][0]["non_cash"] is True

    row = db_session.get(PayStub, stub["id"])
    assert stub_taxable_wages(row) == {
        **{k: D("2000") for k in ("gross", "state", "local", "fica")},
        **{k: D("2000") for k in ("ss", "medicare", "futa", "suta")},
        "federal": D("3000"),
    }

    # nothing posts for the $1,000: the entry moves by the withholding alone
    got, before = entry(db_session, run["id"]), entry(db_session, plain_run["id"])
    assert set(got) == set(before)
    diff = {k[1]: got[k] - before[k] for k in got if got[k] != before[k]}
    held = D(str(extra["federal_tax"]))
    assert diff == {"Federal income tax withheld": -held, "Net payroll": held}

    w2, w2_plain = (compute_w2(db_session, 2026, e) for e in (lena, omar))
    assert (
        w2["box1_federal_wages"] == D("3000") == w2_plain["box1_federal_wages"] + 1000
    )
    for box in ("box3_ss_wages", "box5_medicare_wages", "box16_state_wages"):
        assert w2[box] == w2_plain[box] == D("2000")
    assert w2["gross_pay"] == D("2000")
    assert w2["box14"] == [{"label": "SCorp MP", "amount": D("1000.00")}]
    assert "box14" not in w2_plain
    assert compute_w3(db_session, 2026)["box1_federal_wages"] == D("5000")

    q3 = compute_941(db_session, 2026, 3)
    assert q3["total_wages"] == D("5000") and q3["num_employees"] == 2
    assert q3["social_security_wages"] == q3["medicare_wages"] == D("4000")
    assert abs(q3["fractions_of_cents"]) <= D("0.02")
    # a payment on line 3, exempt on line 4, as a cash type with FUTA off is
    f940 = compute_940(db_session, 2026)
    assert f940["total_payments"] == D("5000")
    assert f940["exempt_payments"] == D("1000")
    assert f940["futa_taxable_wages"] == D("4000")
    sui = compute_sui(db_session, 2026, 3, "PA")
    assert sui["total_wages"] == sui["total_suta_taxable_wages"] == D("4000")


@pytest.mark.parametrize("tax", ALL_TAXES)
def test_each_switch_adds_to_its_own_tax_only(books, db_session, tax):
    """Every switch alone: the same tax a cash line with the same switches
    is charged, no other tax, and the forms that follow it."""
    others = untaxed(*(t for t in ALL_TAXES if t != tax))
    t = kind(books, "Car", "typed", non_cash=True, **others)
    run, plain_run, lena, omar = pair(books, [line(t, amount=500)], local_tax_rate=1)
    stub, plain = run["stubs"][0], plain_run["stubs"][0]
    columns = {
        "federal": {"federal_tax"},
        "state": {"state_tax"},
        "local": {"state_other_employee"},
        "ss": {"ss_tax", "employer_ss_tax"},
        "medicare": {"medicare_tax", "employer_medicare_tax"},
        "futa": {"futa_tax"},
        "suta": {"suta_tax"},
    }[tax]
    extra = changed(stub, plain)
    assert set(extra) == columns and all(v > 0 for v in extra.values())
    withheld = sum(v for k, v in extra.items() if k in TAXES[:5])
    assert round(plain["net_pay"] - stub["net_pay"], 2) == round(withheld, 2)
    assert stub["gross_pay"] == 2000
    entry(db_session, run["id"])  # balanced

    # as a cash line with the same switches taxes it
    cash = kind(books, "Cash Car", "typed", **others)
    zoe = salaried(books, "Zoe", local_tax_rate=1)
    paid = make(books, [{"employee_id": zoe, "earnings": [line(cash, amount=500)]}])
    for column in columns:
        # the state's own premium (Pennsylvania's 0.07%) is on cash pay only
        extra_premium = 0.35 if tax == "local" else 0
        assert round(paid["stubs"][0][column] - extra_premium, 2) == stub[column]

    w2 = compute_w2(db_session, 2026, lena)
    boxes = {
        "federal": "box1_federal_wages",
        "ss": "box3_ss_wages",
        "medicare": "box5_medicare_wages",
        "state": "box16_state_wages",
    }
    assert {b: w2[b] for b in boxes.values()} == {
        b: D("2500") if t_ == tax else D("2000") for t_, b in boxes.items()
    }
    f940 = compute_940(db_session, 2026)
    assert f940["futa_taxable_wages"] == (D("4500") if tax == "futa" else D("4000"))
    sui = compute_sui(db_session, 2026, 3, "PA")
    want = D("4500") if tax == "suta" else D("4000")
    assert sui["total_wages"] == sui["total_suta_taxable_wages"] == want


def test_the_wage_bases_fill_with_it(books, db_session):
    """$6,500 toward the $7,000 FUTA base, $500 of it not cash: the next
    check has $500 left."""
    from app.routes.payroll.ytd import employee_ytd, wage_base_ytd

    emp = salaried(books)
    t = kind(books, "Car", "typed", non_cash=True)
    body = {"employee_id": emp, "gross_override": 6000}
    process(books, make(books, [{**body, "earnings": [line(t, amount=500)]}]))
    bases = wage_base_ytd(db_session, emp, 2026, "PA")
    assert bases == {
        **{k: D("6500") for k in ("ss", "medicare", "futa", "suta")},
        "state": D("6000"),  # the state's own premiums are on the cash gross
    }
    assert employee_ytd(db_session, emp, 2026)["gross"] == D("6000")
    assert make(books, [body], month="08")["stubs"][0]["futa_tax"] == 3.0


def test_a_flat_amount_and_state_and_local_wages_with_jurisdictions(books, db_session):
    """A flat line taxed by the state and locally: boxes 16 and 18."""
    from tests.test_local_tax_1691 import _place

    place = _place(books, "Elm Borough", "111111", 1, 1)
    t = kind(books, "Car", "flat", flat_amount=100, non_cash=True)
    emp = salaried(
        books,
        resident_tax_jurisdiction_id=place["id"],
        work_tax_jurisdiction_id=place["id"],
    )
    process(books, make(books, [{"employee_id": emp, "earnings": [line(t)]}]))
    w2 = compute_w2(db_session, 2026, emp)
    assert w2["box16_state_wages"] == D("2100")
    assert w2["localities"][0]["box18_local_wages"] == D("2100")


def test_a_void_puts_everything_back(books, db_session):
    emp = salaried(books)
    run = make(
        books, [{"employee_id": emp, "earnings": [line(premium(books), amount=1000)]}]
    )
    process(books, run)
    _ok(books.post(f"/api/payroll/{run['id']}/void", params={"confirm": True}))
    db_session.expire_all()
    from app.models.transactions import Transaction, TransactionLine

    held = {}
    for ln in (
        db_session.query(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(Transaction.source_type.in_(("payroll", "payroll_void")))
    ):
        held[ln.account_id] = held.get(ln.account_id, 0) + ln.debit - ln.credit
    assert held and not any(held.values())
    w2 = compute_w2(db_session, 2026, emp)
    assert w2["box1_federal_wages"] == 0 and "box14" not in w2
    assert compute_941(db_session, 2026, 3)["total_wages"] == 0
    assert compute_940(db_session, 2026)["total_payments"] == 0


def test_a_paycheck_with_nothing_but_the_premium(books, db_session):
    """No cash at all: it is recorded when no tax is due on it, posts no
    entry, and is on the W-2; with a tax due there is nothing to take it from."""
    emp = salaried(books)
    t = premium(books)
    stub = {"employee_id": emp, "gross_override": 0}
    run = make(books, [{**stub, "earnings": [line(t, amount=300)]}])
    got = run["stubs"][0]
    assert got["gross_pay"] == got["net_pay"] == 0 and not any(got[k] for k in TAXES)
    process(books, run)
    w2 = compute_w2(db_session, 2026, emp)
    assert w2["box1_federal_wages"] == D("300") and w2["box3_ss_wages"] == 0
    q3 = compute_941(db_session, 2026, 3)
    assert q3["num_employees"] == 1 and q3["total_wages"] == D("300")
    _ok(books.post(f"/api/payroll/{run['id']}/void", params={"confirm": True}))


@pytest.mark.parametrize("state", ["PA", "CA", "NY", "OR", "WA", "MS"])
def test_income_tax_is_due_on_it_with_no_cash_and_no_premium_is(state):
    kw = dict(work_state=state, year=2026, pay_frequency="weekly")
    got = calculate_withholdings(
        D("0"), non_cash={"state": D("3000"), "federal": D("3000")}, **kw
    )
    cash = calculate_withholdings(D("3000"), **kw)
    assert got["state_income"] == cash["state_income"]
    assert got["federal"] == cash["federal"] > 0
    assert got["state_other_employee"] == got["ss"] == got["futa"] == 0


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------
def test_taxes_that_would_take_the_net_below_zero_are_refused(books):
    emp = salaried(books)
    t = premium(books)
    stub = {"employee_id": emp, "gross_override": 100}
    said = refused(books, [{**stub, "earnings": [line(t, amount=20000)]}])
    assert said.startswith(
        "Lena Example: taxes and deductions exceed the cash pay (net would be -"
    )
    assert (
        "The tax on what is not paid in cash (2% Shareholder Health) comes out of "
        "the rest of the paycheck: pay more in cash on this run, or lower that "
        "amount, before running payroll."
    ) in said


def test_a_type_for_shareholders_is_refused_for_anyone_else(books):
    omar = salaried(books, "Omar", scorp_shareholder=False)
    t = premium(books)
    body = [{"employee_id": omar, "earnings": [line(t, amount=500)]}]
    assert refused(books, body) == (
        "Omar Example: 2% Shareholder Health is only for a more than 2% S "
        "corporation shareholder. Tick that on the employee's record if it is "
        "so, or leave the line out."
    )
    _ok(books.put(f"/api/employees/{omar}", json={"scorp_shareholder": True}))
    assert _ok(books.get(f"/api/employees/{omar}"))["scorp_shareholder"] is True
    make(books, body)


def test_an_employee_is_not_a_shareholder_unless_marked(books):
    emp = _emp(books, "Hal")
    assert _ok(books.get(f"/api/employees/{emp}"))["scorp_shareholder"] is False


def test_the_shareholder_mark_is_not_in_the_directory():
    from app.routes.employees import _EMPLOYEE_PRIVATE_DEFAULTS

    assert _EMPLOYEE_PRIVATE_DEFAULTS["scorp_shareholder"] is False


def test_hours_are_refused_and_an_account_is_not_kept(books):
    words = (
        "Pay that is not paid in cash is not figured from hours. Choose a flat "
        "amount, or an amount typed on the pay run."
    )
    for calc in ("hours_rate", "hours_multiplier"):
        body = {"name": "Car", "calc_method": calc, "multiplier": 2, "non_cash": True}
        r = books.post(TYPES, json=body)
        assert r.status_code == 422 and r.json()["detail"] == words
    hours = kind(books, "Holiday")
    r = books.put(f"{TYPES}/{hours['id']}", json={"non_cash": True})
    assert r.status_code == 422 and r.json()["detail"] == words
    acct = account(books, "6112", "Officer Wages")
    t = kind(books, "Car", "typed", non_cash=True, expense_account_id=acct)
    assert t["expense_account_id"] is None and t["counts_overtime"] is False


# ---------------------------------------------------------------------------
# What is printed
# ---------------------------------------------------------------------------
def test_the_stub_shows_it_apart_from_the_gross(books, monkeypatch):
    emp = salaried(books)
    t, bonus = premium(books), kind(books, "Award", "typed")
    body = {"employee_id": emp, "earnings": [line(t, amount=1000)]}
    process(books, make(books, [body]))
    body["earnings"].append(line(bonus, amount=50))
    run = make(books, [body], month="08")
    html = printed(books, run, run["stubs"][0], monkeypatch)
    assert rows_of(html) == [
        ["Gross Wages", "$2,000.00", "$4,000.00"],
        ["Award", "$50.00", "$50.00"],
        ["Total Gross", "$2,050.00", "$4,050.00"],
    ]
    box = html[html.index("Taxable, Not Paid in Cash") :]
    row = box[box.index("<td>2% Shareholder Health") : box.index("</tr>", 400)]
    assert "$1,000.00" in row and "$2,000.00" in row
    plain = make(books, [{"employee_id": emp}], month="09")
    html = printed(books, plain, plain["stubs"][0], monkeypatch)
    assert "Not Paid in Cash" not in html


def test_the_register_has_it_after_net_pay(books):
    run, *_ = pair(books, [line(premium(books), amount=1000)])
    params = {"start_date": "2026-01-01", "end_date": "2026-12-31"}
    data = _ok(books.get("/api/payroll/register", params=params))
    assert data["earnings_types"] == []
    assert [t["name"] for t in data["non_cash"]] == ["2% Shareholder Health"]
    assert D(str(data["total"]["gross"])) == D(str(data["total"]["wages"])) == 4000
    lena, omar = data["employees"]
    assert D(str(lena["non_cash"][0]["amount"])) == 1000 and "non_cash" not in omar
    r = books.get("/api/payroll/register/csv", params=params)
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][-2:] == ["Net Pay", "2% Shareholder Health (not paid in cash)"]
    assert [x[-1] for x in rows[1:]] == ["1000.00", "0.00", "1000.00"]
    assert {len(x) for x in rows} == {len(rows[0])}


# ---------------------------------------------------------------------------
# A type paid in cash, and figures from before
# ---------------------------------------------------------------------------
def test_a_type_paid_in_cash_is_as_it_was(books, db_session):
    t = kind(books, "Award", "typed")
    assert t["non_cash"] is False and t["shareholders_only"] is False
    run, _plain, lena, _omar = pair(books, [line(t, amount=500)])
    stub = run["stubs"][0]
    same = calculate_withholdings(D("2500"), work_state="PA", year=2026)
    assert stub["gross_pay"] == 2500 and D(str(stub["net_pay"])) == same["net"]
    posted = {k[1]: v for k, v in entry(db_session, run["id"]).items()}
    assert posted["Gross wages"] == 2500
    w2 = compute_w2(db_session, 2026, lena)
    assert w2["box1_federal_wages"] == w2["box3_ss_wages"] == w2["gross_pay"] == 2500


def test_an_ordinary_w2_keeps_its_form_history_hash(books, db_session):
    """No key is added to the figures of a W-2, a 941 or a 940 with nothing
    of this on it, so the hash Form history keeps is the one it had."""
    from app.services.document_audit import form_content_hash

    run, _plain, lena, omar = pair(books, [line(premium(books), amount=1000)])
    plain = compute_w2(db_session, 2026, omar)
    assert set(plain) == {
        "year",
        "employee_id",
        "num_stubs",
        "employee",
        "box1_federal_wages",
        "box2_federal_tax_withheld",
        "box3_ss_wages",
        "box4_ss_tax_withheld",
        "box5_medicare_wages",
        "box6_medicare_tax_withheld",
        "box16_state_wages",
        "box17_state_income_tax",
        "gross_pay",
        "pretax_deductions",
    }
    company = {"name": "Test Company"}
    with_it = compute_w2(db_session, 2026, lena)
    assert set(with_it) - set(plain) == {"box14"}
    assert form_content_hash(company, plain) != form_content_hash(company, with_it)
    # the shareholder mark is not on the form
    before = form_content_hash(company, plain)
    _ok(books.put(f"/api/employees/{omar}", json={"scorp_shareholder": False}))
    db_session.expire_all()
    assert form_content_hash(company, compute_w2(db_session, 2026, omar)) == before


# ---------------------------------------------------------------------------
# A benefit code's employer side, taxable to the employee
# ---------------------------------------------------------------------------
def enroll(client, emp, code):
    body = {"employee_id": emp, "benefit_code_id": code["id"]}
    return _ok(client.post("/api/benefits/enrollments", json=body))


def life(client, code="GTLX", **kw):
    client.post("/api/benefits/setup-accounts")
    body = {
        "code": code,
        "name": "Group Life",
        "kind": "benefit",
        "employer_taxable": True,
        "rate": {"effective_from": "2026-01-01", "employer_rate": 100},
        **kw,
    }
    return _ok(client.post("/api/benefits/codes", json=body))


def life_pair(client, **kw):
    """Two alike with the same $100.00 employer benefit, the first one's
    taxable: their runs, processed."""
    taxed = life(client, **kw)
    plain = life(client, "PLAIN", **{**kw, "employer_taxable": False})
    lena, omar = salaried(client, "Lena"), salaried(client, "Omar")
    enroll(client, lena, taxed)
    enroll(client, omar, plain)
    runs = [make(client, [{"employee_id": e}]) for e in (lena, omar)]
    for run in runs:
        process(client, run)
    return (*runs, lena, omar)


def test_the_employer_amount_reaches_boxes_1_3_5_and_not_futa(books, db_session):
    run, plain_run, lena, omar = life_pair(books, employer_box14_label="GTL")
    stub, plain = run["stubs"][0], plain_run["stubs"][0]
    assert stub["gross_pay"] == plain["gross_pay"] == 2000
    extra = changed(stub, plain)
    assert set(extra) == {
        "federal_tax",
        "state_tax",
        "ss_tax",
        "medicare_tax",
        "employer_ss_tax",
        "employer_medicare_tax",
    }
    assert extra["ss_tax"] == 6.2 and extra["medicare_tax"] == 1.45
    withheld = sum(extra[k] for k in TAXES[:5] if k in extra)
    assert round(plain["net_pay"] - stub["net_pay"], 2) == round(withheld, 2)
    # the benefit's own posting is as it was; only the taxes move
    got, before = entry(db_session, run["id"]), entry(db_session, plain_run["id"])
    moved = {k[1] for k in got if got[k] != before[k]}
    assert moved == {
        "Employer payroll taxes",
        "Federal income tax withheld",
        "State income tax withheld",
        "Social Security payable",
        "Medicare payable",
        "Net payroll",
    }
    w2, w2_plain = (compute_w2(db_session, 2026, e) for e in (lena, omar))
    for box in (
        "box1_federal_wages",
        "box3_ss_wages",
        "box5_medicare_wages",
        "box16_state_wages",
    ):
        assert (w2[box], w2_plain[box]) == (D("2100"), D("2000"))
    assert w2["box14"] == [{"label": "GTL", "amount": D("100.00")}]
    q3 = compute_941(db_session, 2026, 3)
    assert q3["total_wages"] == q3["social_security_wages"] == D("4100")
    f940 = compute_940(db_session, 2026)
    # both employees' $100.00 is a payment, the taxable one counted once
    assert f940["total_payments"] == D("4200")
    assert f940["futa_taxable_wages"] == D("4000")
    assert f940["exempt_payments"] == D("200")


def test_the_employer_side_has_its_own_switches(books, db_session):
    run, plain_run, lena, _omar = life_pair(
        books,
        employer_subject_state=False,
        employer_subject_ss=False,
        employer_subject_futa=True,
    )
    extra = changed(run["stubs"][0], plain_run["stubs"][0])
    assert set(extra) == {
        "federal_tax",
        "medicare_tax",
        "employer_medicare_tax",
        "futa_tax",
    }
    assert "box14" not in compute_w2(db_session, 2026, lena)
    # a code changed later changes no stub already made
    code = next(c for c in _ok(books.get("/api/benefits/codes")) if c["code"] == "GTLX")
    before = compute_w2(db_session, 2026, lena)
    _ok(
        books.put(f"/api/benefits/codes/{code['id']}", json={"employer_taxable": False})
    )
    db_session.expire_all()
    assert compute_w2(db_session, 2026, lena) == before


def test_the_stub_and_the_run_show_a_taxable_benefit(books, monkeypatch):
    run, plain_run, *_ = life_pair(books)
    html = printed(books, run, run["stubs"][0], monkeypatch)
    assert "Taxable, Not Paid in Cash" in html and "<td>Group Life</td>" in html
    assert run["stubs"][0]["benefits"][0]["employer_taxable"] is True
    html = printed(books, plain_run, plain_run["stubs"][0], monkeypatch)
    assert "Not Paid in Cash" not in html
    assert plain_run["stubs"][0]["benefits"][0]["employer_taxable"] is False


def test_a_code_without_the_tick_is_untouched_to_the_cent(books, db_session):
    """The same check with an employer benefit that is not taxable, whatever
    its switches say, and with no benefit at all."""
    code = life(books, employer_taxable=False, employer_subject_futa=True)
    lena, omar = salaried(books, "Lena"), salaried(books, "Omar")
    enroll(books, lena, code)
    with_, without = (
        make(books, [{"employee_id": e}])["stubs"][0] for e in (lena, omar)
    )
    assert with_["employer_benefits"] == 100
    own = {"id", "employee_id", "employee_name", "employer_benefits", "benefits"}
    assert {k: v for k, v in with_.items() if k not in own} == {
        k: v for k, v in without.items() if k not in own
    }
    # and the figures 2.33.2 gives this paycheck
    fixed = calculate_withholdings(D("2000"), work_state="PA", year=2026)
    assert D(str(with_["net_pay"])) == fixed["net"]
    row = db_session.get(PayStub, with_["id"])
    assert set(stub_taxable_wages(row).values()) == {D("2000")}


def test_a_stub_from_before_stays_untaxed_whatever_its_code_says(books, db_session):
    """A stub figured by an earlier version has the tick on its code and no
    tax for it: its W-2 stays as it was (the migration leaves the stub's own
    column off)."""
    from app.models.benefits import PayStubBenefit

    run, _plain, lena, omar = life_pair(books, employer_box14_label="GTL")
    db_session.query(PayStubBenefit).update({PayStubBenefit.employer_taxable: False})
    db_session.commit()
    db_session.expire_all()
    w2 = compute_w2(db_session, 2026, lena)
    assert w2["box1_federal_wages"] == D("2000") and "box14" not in w2


def test_group_term_life_starts_untaxed_by_unemployment(books):
    codes = {c["code"]: c for c in _ok(books.post("/api/benefits/codes/seed-standard"))}
    gtl = codes["GTL"]
    assert gtl["employer_taxable"] is True
    assert {t for t in ALL_TAXES if not gtl[f"employer_subject_{t}"]} == {
        "futa",
        "suta",
    }
    assert [c for c, v in codes.items() if v["employer_taxable"]] == ["GTL"]


def test_a_taxable_match_cut_short_is_taxed_as_recorded(books, db_session):
    """An after-tax deduction the check can't cover is cut short, and the
    match on it with it: the taxes are on the match that is recorded."""
    code = life(
        books,
        kind="both",
        category="posttax",
        calc_method="fixed_amount",
        employer_calc_method="match_percent",
        rate={
            "effective_from": "2026-01-01",
            "employee_rate": 5000,
            "employer_rate": 100,
        },
    )
    emp = salaried(books)
    enroll(books, emp, code)
    stub = make(books, [{"employee_id": emp}])["stubs"][0]
    ben = stub["benefits"][0]
    assert 0 < ben["employer_amount"] == ben["employee_amount"] < 2000
    assert stub["net_pay"] >= 0
    row = db_session.get(PayStub, stub["id"])
    wages = stub_taxable_wages(row)
    assert wages["ss"] == D("2000") + D(str(ben["employer_amount"]))
    assert row.ss_tax == (wages["ss"] * D("0.062")).quantize(D("0.01"))
