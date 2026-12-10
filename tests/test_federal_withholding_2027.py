"""Federal withholding for a 2027 pay date: Publication 15-T (2027).

The source is named once, in payroll_service.FEDERAL_2027_SOURCE: IRS
Publication 15-T (2027), final, dated Dec 2, 2026, Worksheet 1A (page 10)
and the "2027 Percentage Method Tables for Automated Payroll Systems"
(page 12). The rows below are typed from that page, columns A, B, C and D
as printed; the worked examples follow Worksheet 1A line by line with the
arithmetic written out, not the code under test.
"""

from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.services import payroll_service as ps
from app.services.payroll_service import federal_income_tax

D = Decimal
CENT = D("0.01")


def _c(x) -> Decimal:
    return D(x).quantize(CENT, rounding=ROUND_HALF_UP)


# (A at least, B but less than, C tentative amount, D percentage), page 12.
PUB_15T_2027 = {
    "standard": {
        "married": [
            ("0", "20300", "0.00", "0"),
            ("20300", "45900", "0.00", "10"),
            ("45900", "124350", "2560.00", "12"),
            ("124350", "238550", "11974.00", "22"),
            ("238550", "436950", "37098.00", "24"),
            ("436950", "549400", "84714.00", "32"),
            ("549400", "813950", "120698.00", "35"),
            ("813950", None, "213290.50", "37"),
        ],
        "single": [
            ("0", "8000", "0.00", "0"),
            ("8000", "20800", "0.00", "10"),
            ("20800", "60025", "1280.00", "12"),
            ("60025", "117125", "5987.00", "22"),
            ("117125", "216325", "18549.00", "24"),
            ("216325", "272550", "42357.00", "32"),
            ("272550", "669375", "60349.00", "35"),
            ("669375", None, "199237.75", "37"),
        ],
        "head_of_household": [
            ("0", "16325", "0.00", "0"),
            ("16325", "34575", "0.00", "10"),
            ("34575", "85975", "1825.00", "12"),
            ("85975", "125425", "7993.00", "22"),
            ("125425", "224625", "16672.00", "24"),
            ("224625", "280875", "40480.00", "32"),
            ("280875", "677675", "58480.00", "35"),
            ("677675", None, "197360.00", "37"),
        ],
    },
    "checkbox": {
        "married": [
            ("0", "16600", "0.00", "0"),
            ("16600", "29400", "0.00", "10"),
            ("29400", "68625", "1280.00", "12"),
            ("68625", "125725", "5987.00", "22"),
            ("125725", "224925", "18549.00", "24"),
            ("224925", "281150", "42357.00", "32"),
            ("281150", "413425", "60349.00", "35"),
            ("413425", None, "106645.25", "37"),
        ],
        "single": [
            ("0", "8300", "0.00", "0"),
            ("8300", "14700", "0.00", "10"),
            ("14700", "34313", "640.00", "12"),
            ("34313", "62863", "2993.50", "22"),
            ("62863", "112463", "9274.50", "24"),
            ("112463", "140575", "21178.50", "32"),
            ("140575", "338988", "30174.50", "35"),
            ("338988", None, "99618.88", "37"),
        ],
        "head_of_household": [
            ("0", "12463", "0.00", "0"),
            ("12463", "21588", "0.00", "10"),
            ("21588", "47288", "912.50", "12"),
            ("47288", "67013", "3996.50", "22"),
            ("67013", "116613", "8336.00", "24"),
            ("116613", "144738", "20240.00", "32"),
            ("144738", "343138", "29240.00", "35"),
            ("343138", None, "98680.00", "37"),
        ],
    },
}
# Worksheet 1A (2027) line 1g, Step 2 box not checked.
ADDBACK = {"married": D("12900"), "single": D("8600"), "head_of_household": D("8600")}

SCHEDULES = [(k, fs) for k in ("standard", "checkbox") for fs in ADDBACK]


def test_the_source_is_named_once():
    assert ps.FEDERAL_2027_SOURCE.startswith(
        "IRS Publication 15-T (2027), final, dated Dec 2, 2026"
    )


@pytest.mark.parametrize("kind,fs", SCHEDULES)
def test_every_row_is_the_publications(kind, fs):
    published = PUB_15T_2027[kind][fs]
    rows = ps.FEDERAL_TABLES[2027][kind][fs]
    assert len(rows) == len(published) == 8
    for (a, rate, c), (pa, pb, pc, pd) in zip(rows, published):
        assert a == D(pa)
        assert c == D(pc)
        assert rate == D(pd) / 100
    # column B is the next row's column A; the last row is open-ended
    for i, (_, pb, _, _) in enumerate(published[:-1]):
        assert D(pb) == rows[i + 1][0]
    assert published[-1][1] is None


def test_the_line_1g_add_back():
    assert ps.FEDERAL_TABLES[2027]["addback"] == ADDBACK


@pytest.mark.parametrize("kind,fs", SCHEDULES)
def test_each_row_withholds_its_column_c_at_a_and_its_rate_to_b(kind, fs):
    # One annual pay period, no Step 3 or 4 amounts: line 1i is the wage
    # less the line 1g add-back (none when the Step 2 box is checked), and
    # line 2g is C + D x (1i - A).
    addback = D("0") if kind == "checkbox" else ADDBACK[fs]
    checked = kind == "checkbox"
    for pa, pb, pc, pd in PUB_15T_2027[kind][fs]:
        a, c, rate = D(pa), D(pc), D(pd) / 100
        at_a = federal_income_tax(a + addback, 1, fs, multiple_jobs=checked, year=2027)
        assert at_a == c, (pa, at_a)
        if pb is not None:
            below_b = D(pb) - 1
            got = federal_income_tax(
                below_b + addback, 1, fs, multiple_jobs=checked, year=2027
            )
            assert got == _c(c + (below_b - a) * rate), (pb, got)


@pytest.mark.parametrize("kind,fs", SCHEDULES)
def test_column_c_runs_on_from_the_row_before(kind, fs):
    # C of each row is C + D x (B - A) of the row before, to the cent,
    # except in the Step 2 checkbox Single schedule: its bounds are
    # half-brackets rounded to the dollar, and the printed C is off by
    # these amounts (row 4: $640.00 + 12% x $19,613 = $2,993.56 against
    # $2,993.50 printed).
    off = {("checkbox", "single"): ["0", "0", "0.06", "0", "0", "-0.16", "0.17"]}
    rows = PUB_15T_2027[kind][fs]
    expected = off.get((kind, fs), ["0"] * (len(rows) - 1))
    for (pa, pb, pc, pd), nxt, diff in zip(rows, rows[1:], expected):
        run_on = D(pc) + (D(pb) - D(pa)) * D(pd) / 100
        assert run_on - D(nxt[2]) == D(diff), (pb, run_on)


# --- Worksheet 1A worked examples ------------------------------------------
def test_single_2000_biweekly_step_2_not_checked():
    # 1a 2,000; 1b 26; 1c 52,000; 1d 0; 1e 52,000; 1f 0; 1g 8,600; 1h 8,600;
    # 1i 43,400. Row 20,800-60,025: 2b 20,800; 2c 1,280.00; 2d 12%;
    # 2e 22,600; 2f 2,712.00; 2g 3,992.00; 2h 3,992 / 26 = 153.538...
    # 3c 153.54; 4b 153.54.
    assert federal_income_tax(D("2000"), 26, "single", year=2027) == D("153.54")
    # the 2026 schedule withholds (1,240 + 23,500 x 12%) / 26 = 156.15
    assert federal_income_tax(D("2000"), 26, "single", year=2026) == D("156.15")


def test_married_5000_semimonthly_step_2_checked():
    # 1c 120,000; 1g 0 (box checked); 1i 120,000. Checkbox Married row
    # 68,625-125,725: 2c 5,987.00; 2e 51,375; 2f 51,375 x 22% = 11,302.50;
    # 2g 17,289.50; 2h / 24 = 720.395...; 4b 720.40.
    got = federal_income_tax(D("5000"), 24, "married", multiple_jobs=True, year=2027)
    assert got == D("720.40")


def test_head_of_household_1500_weekly_with_steps_3_and_4():
    # Step 4(a) 5,000; Step 4(b) 3,000; Step 3 2,000; Step 4(c) 10.00.
    # 1c 78,000; 1e 83,000; 1h 3,000 + 8,600 = 11,600; 1i 71,400.
    # Row 34,575-85,975: 2c 1,825.00; 2e 36,825; 2f 4,419.00; 2g 6,244.00;
    # 2h 6,244 / 52 = 120.0769...; 3b 2,000 / 52 = 38.4615...;
    # 3c 81.6153...; 4b 91.6153... -> 91.62.
    got = federal_income_tax(
        D("1500"),
        52,
        "head_of_household",
        dependents_amount=D("2000"),
        other_income_annual=D("5000"),
        deductions_annual=D("3000"),
        extra_withholding=D("10"),
        year=2027,
    )
    assert got == D("91.62")


def test_single_checkbox_uses_the_printed_column_c():
    # annual 48,000, box checked: row 34,313-62,863, 2c 2,993.50;
    # 2e 13,687; 2f 3,011.14; 2g 6,004.64 (the rounded bounds alone would
    # give 6,004.70)
    got = federal_income_tax(D("48000"), 1, "single", multiple_jobs=True, year=2027)
    assert got == D("6004.64")


def test_single_top_row():
    # annual 700,000: 1i 691,400; row 669,375 and up: 2c 199,237.75;
    # 2e 22,025; 2f 8,149.25; 2g 207,387.00
    assert federal_income_tax(D("700000"), 1, "single", year=2027) == D("207387.00")


def test_a_caller_naming_no_year_still_gets_2026():
    # the newest schedules are for runs dated 2027; no year means this year
    assert ps.TABLES_YEAR == 2026
    assert federal_income_tax(D("2000"), 26, "single") == D("156.15")
