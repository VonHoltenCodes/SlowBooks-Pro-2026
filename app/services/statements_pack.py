"""The Financial Statements Pack's own choices (#1446).

The pack (Reports → Financial Statements Pack, GET
/api/reports/financial-statements/pdf) prints the statements, and for an
accountant who prepares or compiles them for a client it can also print:

- a cover page (company, "Financial Statements", what is inside, the period);
- an accountant's report, a plain letter ahead of the statements, whose text
  the accountant writes and the company keeps;
- a page legend at the foot of every statement page ("See accountant's
  compilation report.");
- basis wording under each statement's title ("Income Tax Basis");
- the Statement of Cash Flows, and the Trial Balance left out or in;
- each statement beside the prior period or the prior year (#1459), a
  statement of changes in equity, notes to the financial statements (the
  accountant's own text, the last statement page) and the Balance Sheet
  first.

Each choice is a company setting (the ``statements_pack_*`` keys below), so
an accountant sets them once per client; the pack route takes a query
parameter for each choice that overrides the saved one for one print. The
defaults print the pack exactly as it printed before these choices existed.

The report's text is the accountant's: SlowBooks Pro prints what is entered.
It may hold the placeholders in PLACEHOLDERS, resolved when the pack prints
so one saved text serves every period. They are replaced as literal text,
in one pass (a company name that itself reads "{period}" stays as it is);
the text is never a template, and the page escapes all of it.
"""

import re
from datetime import date

# The settings keys and their defaults (merged into DEFAULT_SETTINGS).
PACK_SETTINGS = {
    # which pages the pack holds: "true" | "false"
    "statements_pack_cash_flows": "false",
    "statements_pack_trial_balance": "true",
    "statements_pack_cover": "false",
    # the accountant's report: none | preparation | compilation
    "statements_pack_report": "none",
    # the line at the foot of every statement page; blank with a report kind
    # chosen prints that kind's DEFAULT_LEGENDS line
    "statements_pack_legend": "",
    # the line under each statement's title ("Income Tax Basis")
    "statements_pack_basis_wording": "",
    # the compilation report's letter
    "statements_pack_report_text": "",
    "statements_pack_firm_name": "",
    "statements_pack_firm_location": "",
    "statements_pack_signature": "",
    # the report's date; blank is the day the pack is printed
    "statements_pack_report_date": "",
    # the optional paragraphs "Use standard wording" puts in the text; they
    # change nothing printed by themselves
    "statements_pack_omit_disclosures": "false",
    "statements_pack_other_basis": "false",
    "statements_pack_not_independent": "false",
    # #1459: a prior-period column beside each statement: none |
    # prior_period (the same length just before) | prior_year
    "statements_pack_compare": "none",
    # a statement of changes in equity (net assets) for the period
    "statements_pack_changes_in_equity": "false",
    # the Balance Sheet ahead of the Profit & Loss
    "statements_pack_balance_sheet_first": "false",
    # notes to the financial statements: the accountant's own text, plain
    # text with paragraphs, printed after the statements when not empty
    "statements_pack_notes": "",
}

REPORT_KINDS = ("none", "preparation", "compilation")

# The comparison column (#1459): what the reports' own comparison calls
# each (financial._compare_columns names the column), and the dates it reads
# (financial._compare_range: the prior period is the range of the same
# length just before, fiscal_ranges.prior_period_range; the prior year is
# the Profit & Loss's own prior-year comparison).
COMPARE_KINDS = ("none", "prior_period", "prior_year")

NOTES_TITLE = "Notes to the Financial Statements"

DEFAULT_LEGENDS = {
    "preparation": "No assurance is provided on these financial statements.",
    "compilation": "See accountant's compilation report.",
}

# Free-text settings and their caps: {key: (label, most characters)}.
TEXT_LIMITS = {
    "statements_pack_legend": ("Page legend", 200),
    "statements_pack_basis_wording": ("Basis wording", 80),
    "statements_pack_report_text": ("Accountant's report text", 8000),
    "statements_pack_firm_name": ("Firm name", 120),
    "statements_pack_firm_location": ("Firm city and state", 120),
    "statements_pack_signature": ("Signature line", 120),
    "statements_pack_notes": ("Notes to the financial statements", 20000),
}
# the ones printed on one line: a line break typed into them is a space
ONE_LINE_KEYS = frozenset(
    {
        "statements_pack_legend",
        "statements_pack_basis_wording",
        "statements_pack_firm_name",
        "statements_pack_firm_location",
        "statements_pack_signature",
    }
)
BOOLEAN_KEYS = (
    "statements_pack_cash_flows",
    "statements_pack_trial_balance",
    "statements_pack_cover",
    "statements_pack_omit_disclosures",
    "statements_pack_other_basis",
    "statements_pack_not_independent",
    "statements_pack_changes_in_equity",
    "statements_pack_balance_sheet_first",
)

# The placeholders the report's text may hold, and what each prints.
PLACEHOLDERS = {
    "company": "the company's name",
    "statements": (
        "the statements in the pack with their dates, e.g. "
        '"the Balance Sheet as of December 31, 2026, and the related '
        'Profit & Loss for the period January 1, 2026 through December 31, 2026"'
    ),
    "as_of": "the pack's end date, e.g. December 31, 2026",
    "period": "the pack's period, e.g. January 1, 2026 through December 31, 2026",
    "basis": "the basis wording, as entered",
}
_PLACEHOLDER = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")


def one_line(text: str) -> str:
    """``text`` with every run of white space (line breaks included) one
    space: the legend and the letterhead print on one line."""
    return " ".join(str(text or "").split())


def long_date(day: date) -> str:
    """December 31, 2026 (no platform strftime flags: Windows has none)."""
    return f"{day:%B} {day.day}, {day.year}"


def period_words(start: date, end: date) -> str:
    return f"{long_date(start)} through {long_date(end)}"


# ── a period calendar's ranges in words (#1504) ──────────────────────────

_SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split()


def _weeks_words(weeks: int) -> str:
    """ "four weeks", "thirteen weeks"; a whole year by its figure, as a
    52/53-week year is named on a statement: "52 weeks"."""
    return f"{_SMALL[weeks] if weeks < 20 else weeks} weeks"


def fiscal_range_words(cal, start: date, end: date) -> str | None:
    """On a period calendar (``cal``, a fiscal_calendar.FiscalCalendar), the
    range in a statement's words when it is exactly one fiscal period,
    quarter or year: "the four weeks ended June 13, 2026 (Period 6,
    FY2026)", "the thirteen weeks ended March 28, 2026 (Quarter 1,
    FY2026)", "the 52 weeks ended December 26, 2026 (FY2026)". None on
    months, and for any other range: the caller keeps its own words."""
    from app.services import fiscal_calendar as fc

    if cal is None or not cal.is_weeks or start > end:
        return None
    y_start, y_end = fc.year_bounds(cal, start)
    if end > y_end:
        return None
    fy = fc.year_label(y_start, y_end)
    weeks = ((end - start).days + 1) // 7
    ended = f"the {_weeks_words(weeks)} ended {long_date(end)}"
    if (start, end) == (y_start, y_end):
        return f"{ended} ({fy})"
    for number, q_start, q_end in fc.quarters(cal, start) or ():
        if (start, end) == (q_start, q_end):
            return f"{ended} (Quarter {number}, {fy})"
    for p in fc.periods(cal, start):
        if (start, end) == (p.start, p.end):
            return f"{ended} ({p.label})"
    return None


def cover_period(start: date, end: date, cal=None) -> str:
    """The period line on the pack's cover: "For the four weeks ended June
    13, 2026 (Period 6, FY2026)" when the range is one fiscal period,
    quarter or year of a period calendar, and otherwise (always on months)
    "January 1, 2026 through December 31, 2026", as it always printed."""
    words = fiscal_range_words(cal, start, end)
    return f"For {words}" if words else period_words(start, end)


def _true(value) -> bool:
    return str(value).strip().lower() == "true"


def choices(settings: dict, **overrides) -> dict:
    """The pack's choices: the saved settings, each overridden by a value
    passed for this print (None leaves the saved one)."""
    kind = overrides.get("report")
    if kind is None:
        kind = settings.get("statements_pack_report") or "none"
    if kind not in REPORT_KINDS:
        kind = "none"

    def flag(name, key):
        value = overrides.get(name)
        if value is None:
            return _true(settings.get(key, PACK_SETTINGS[key]))
        return bool(value)

    def text(name, key):
        value = overrides.get(name)
        if value is None:
            value = settings.get(key) or ""
        return one_line(value)

    compare = overrides.get("compare")
    if compare is None:
        compare = settings.get("statements_pack_compare") or "none"
    if compare not in COMPARE_KINDS:
        compare = "none"

    legend = text("legend", "statements_pack_legend")
    if not legend:
        legend = DEFAULT_LEGENDS.get(kind, "")
    return {
        "cash_flows": flag("cash_flows", "statements_pack_cash_flows"),
        "trial_balance": flag("trial_balance", "statements_pack_trial_balance"),
        "cover": flag("cover", "statements_pack_cover"),
        "report": kind,
        "legend": legend,
        "basis_wording": text("basis_wording", "statements_pack_basis_wording"),
        "compare": compare,
        "changes_in_equity": flag(
            "changes_in_equity", "statements_pack_changes_in_equity"
        ),
        "balance_sheet_first": flag(
            "balance_sheet_first", "statements_pack_balance_sheet_first"
        ),
    }


def _join(titles: list[str]) -> str:
    if len(titles) <= 1:
        return "".join(titles)
    if len(titles) == 2:
        return f"{titles[0]} and {titles[1]}"
    return ", ".join(titles[:-1]) + f", and {titles[-1]}"


def statements_phrase(
    statements: list[tuple[str, str]], start: date, end: date, cal=None
):
    """The statements in the pack, in a sentence's words: each is (title,
    "position" | "period"). "the Balance Sheet as of December 31, 2026, and
    the related Profit & Loss and Statement of Cash Flows for the period
    January 1, 2026 through December 31, 2026". On a period calendar
    (``cal``, #1504) a range that is exactly one fiscal period, quarter or
    year reads "for the 52 weeks ended December 26, 2026 (FY2026)"."""
    positions = [t for t, kind in statements if kind == "position"]
    periods = [t for t, kind in statements if kind == "period"]
    as_of = f"as of {long_date(end)}"
    fiscal = fiscal_range_words(cal, start, end)
    during = f"for {fiscal}" if fiscal else f"for the period {period_words(start, end)}"
    if positions and periods:
        return (
            f"the {_join(positions)} {as_of}, and the related "
            f"{_join(periods)} {during}"
        )
    if positions:
        return f"the {_join(positions)} {as_of}"
    if periods:
        return f"the {_join(periods)} {during}"
    return ""


def resolve(text: str, values: dict) -> str:
    """The report's text with its placeholders filled in: literal
    replacement, one pass, nothing evaluated. A brace that is not one of
    PLACEHOLDERS stays as typed."""
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), text or "")


def paragraphs(text: str) -> list[str]:
    """Plain text in paragraphs, split at a blank line; each keeps its own
    line breaks. Nothing in it is markup: the page escapes all of it."""
    return [
        p.strip("\n")
        for p in re.split(r"\n[ \t]*\n", (text or "").replace("\r\n", "\n"))
        if p.strip()
    ]


def notes(settings: dict) -> list[str]:
    """The notes to the financial statements (#1459) as paragraphs; none
    when the box is empty, and the pack then prints no notes page."""
    return paragraphs(settings.get("statements_pack_notes") or "")


def report_day(settings: dict) -> date:
    """The day the report is dated: the saved date, or today."""
    raw = (settings.get("statements_pack_report_date") or "").strip()
    try:
        return date.fromisoformat(raw) if raw else date.today()
    except ValueError:
        return date.today()


def letter(settings: dict, values: dict) -> dict:
    """The accountant's report page, ready to print: the letterhead, the
    date, the body (paragraphs split at a blank line) and the signature
    block. Every value is plain text; the template escapes it."""
    body = resolve(settings.get("statements_pack_report_text") or "", values)
    return {
        "firm": one_line(settings.get("statements_pack_firm_name")),
        "location": one_line(settings.get("statements_pack_firm_location")),
        "signature": one_line(settings.get("statements_pack_signature")),
        "date": long_date(report_day(settings)),
        "paragraphs": paragraphs(body),
    }


# A CSS string, for the legend in the page's margin box: every character
# but a plain letter, digit or space is a hex escape, so no quote, brace,
# backslash or "</style" can end the string or the style block. Each escape
# is six digits and a space, which the escape takes as its end: a space
# typed after the character is then kept.
_CSS_PLAIN = re.compile(r"[A-Za-z0-9 ]")


def css_string(text: str) -> str:
    return (
        '"'
        + "".join(
            ch if _CSS_PLAIN.fullmatch(ch) else f"\\{ord(ch):06x} "
            for ch in one_line(text)
        )
        + '"'
    )
