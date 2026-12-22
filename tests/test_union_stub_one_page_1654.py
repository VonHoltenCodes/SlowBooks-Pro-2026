"""Union payroll (#1654), 2.33.1 gate NEW-315: a union pay stub fits one
page, and a stub that is not a union one prints exactly as before.

The gate's Windows stub (one classification, six deductions, one employer
fund) filled Letter page 1 and put only the employer section's repeated
heading, "Total employer contributions" and the footer on page 2. Nothing
was kept whole: the stub came out about a pixel and a half taller than the
page, the footer could not follow, and the footer's break-before: avoid
moved the break up into the employer table, before its total row. A union
stub is now set tighter (row padding, section spacing, the employer funds
two to a row from three funds up), its type unchanged; and when one truly
cannot fit, its page breaks keep a total with two of its rows and a section
label with its table, and the footer is printed once, at the end.

Every rule for that is under body.union, a class the template writes only
for a union stub. A stub that is not one gets the same page, box for box.

The stubs are stand-ins built to the gate's shapes (every name and number
made up), rendered by the real template through generate_paystub_pdf; two
stored stubs, one union and one not, are rendered from a pay run as well.
Each layout test needs WeasyPrint and is skipped without it, like every
other layout test here.
"""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import paystub_pdf
from app.services.pdf_service import _jinja_env, _print_capture
from tests.test_union_options_1654 import _ok, _post, log, member, mini, pay

TEMPLATE = Path(__file__).resolve().parents[1] / "app/templates/paystub_pdf.html"

# the template's only text that prints for a union stub and not for another
# (the employer funds section prints only for a union stub as it is)
UNION_STYLE = re.compile(r"\n\{%- if union_stub %\}.*?\{%- endif %\}", re.S)
UNION_CLASS = '{% if union_stub %} class="union"{% endif %}'

EMPLOYEE = SimpleNamespace(
    full_name="Uma Example",
    ssn_last_four=None,
    address1=None,
    address2=None,
    city=None,
    state=None,
    zip=None,
)
RUN = SimpleNamespace(
    pay_date="2026-12-24",
    period_start="2026-12-13",
    period_end="2026-12-19",
    status="processed",
)
COMPANY = {
    "name": "Example Trades Co",
    "address": "100 Main St",
    "city": "Springfield",
    "state": "IL",
    "zip": "60000",
    "phone": "(555) 555-0100",
    "ein": "00-0000000",
}
TAXES = {
    "federal_income_tax": 40,
    "social_security_employee": 42,
    "medicare_employee": 10,
    "IL income tax": 31,
}
EMPLOYER_FUNDS = (
    "Health and Welfare",
    "Pension",
    "Annuity",
    "Apprenticeship",
    "Industry Advancement",
    "Labor Management",
    "Supplemental Unemployment",
    "Legal Services",
)


@pytest.fixture
def stand_ins(monkeypatch):
    # a stand-in is not a stored row, so it has no prevailing-wage lines to
    # look up (the lookup reads the row's session)
    monkeypatch.setattr(paystub_pdf, "_prevailing_earnings", lambda stub: [])


def _wage(name="Apprentice 1st Year"):
    return SimpleNamespace(
        line_kind="wage",
        classification_name=name,
        local_name="Test Local 77",
        hours_regular=15,
        hours_overtime=5,
        hours_doubletime=4,
        wage=20,
        amount=610,
        second_wage=False,
        extra_name=None,
        taxable=True,
        days=0,
    )


def _fund(name, employer=0, employee=0, paid_by="employer"):
    return SimpleNamespace(
        fund_name=name,
        employer_amount=employer,
        employee_amount=employee,
        paid_by=paid_by,
    )


def _stub(deductions, wages=(), funds=()):
    return SimpleNamespace(
        detail_json=json.dumps(deductions),
        benefits=[],
        union_wages=list(wages),
        union_funds=list(funds),
        gross_pay=682,
        net_pay=473.30,
        regular_hours=15,
        overtime_hours=5,
        doubletime_hours=4,
        hours=24,
        reimbursements=0,
    )


def _members(*names):
    return {f"benefit:{n}": 10 for n in names}


def windows_stub():
    """The gate's Windows stub: one classification, a fund taxed then
    deducted, six deductions, one employer fund."""
    return _stub(
        {**TAXES, **_members("Vacation", "Working Dues")},
        [_wage()],
        [
            _fund("Vacation", employee=72, paid_by="taxed_then_deducted"),
            _fund("Health and Welfare", employer=240),
        ],
    )


def mac_stub():
    """The gate's Mac stub: nine deduction lines, three employer funds."""
    return _stub(
        {**TAXES, **_members("Dues", "Vacation", "Assessment", "Building", "PAC")},
        [_wage("Journeyman")],
        [_fund(n, employer=20) for n in EMPLOYER_FUNDS[:3]],
    )


def eight_and_eight_stub():
    """One classification, eight deductions, eight employer funds."""
    return _stub(
        {**TAXES, **_members("Vacation", "Working Dues", "Initiation", "PAC")},
        [_wage()],
        [_fund("Vacation", employee=10, paid_by="taxed_then_deducted")]
        + [_fund(n, employer=10) for n in EMPLOYER_FUNDS],
    )


def huge_stub(classifications=14, members=14, funds=24):
    return _stub(
        {**TAXES, **_members(*(f"Member Fund {n}" for n in range(members)))},
        [_wage(f"Classification {n}") for n in range(classifications)],
        [_fund(f"Employer Fund {n}", employer=10) for n in range(funds)]
        + [
            _fund(f"Taxed Fund {n}", employee=5, paid_by="taxed_then_deducted")
            for n in range(4)
        ],
    )


def plain_stub(**extra):
    stub = _stub(dict(TAXES))
    for k, v in extra.items():
        setattr(stub, k, v)
    return stub


def _html(stub, run=RUN):
    pages = []
    token = _print_capture.set(pages)
    try:
        paystub_pdf.generate_paystub_pdf(
            stub, EMPLOYEE, run, COMPANY, {"gross": 682, "net": 473.30}, [stub]
        )
    finally:
        _print_capture.reset(token)
    (html,) = pages
    return html


def _layout(html):
    weasyprint = pytest.importorskip("weasyprint")
    return weasyprint.HTML(string=html).render()


def _walk(box):
    yield box
    for child in getattr(box, "children", None) or ():
        yield from _walk(child)


def _classes(box):
    el = getattr(box, "element", None)
    return (el.get("class") or "").split() if el is not None else []


def _texts(box):
    return " ".join(b.text for b in _walk(box) if type(b).__name__ == "TextBox")


def _boxes(box, out):
    """Every box laid out on the page, as (tag, class, text, x, y, width,
    height): the approach of tests/test_document_attention_1231.py."""
    el = getattr(box, "element", None)
    out.append(
        (
            getattr(box, "element_tag", None),
            el.get("class") if el is not None else None,
            getattr(box, "text", None),
            round(box.position_x, 3),
            round(box.position_y, 3),
            round(box.width, 3) if isinstance(box.width, (int, float)) else box.width,
            (
                round(box.height, 3)
                if isinstance(box.height, (int, float))
                else box.height
            ),
        )
    )
    for child in getattr(box, "children", None) or ():
        _boxes(child, out)


def _page_text(doc, n):
    return _texts(doc.pages[n]._page_box)


# ── a union stub of ordinary size: one page ──────────────────────────────


@pytest.mark.parametrize(
    "build", [windows_stub, mac_stub, eight_and_eight_stub], ids=lambda f: f.__name__
)
def test_a_union_stub_of_ordinary_size_fits_one_page(stand_ins, build):
    stub = build()
    html = _html(stub)
    assert '<body class="union">' in html
    assert "Paid by your employer to union funds" in html
    doc = _layout(html)
    assert len(doc.pages) == 1, build.__name__
    text = _page_text(doc, 0)
    assert "Total employer contributions" in text
    assert "Generated by" in text
    # every employer fund is printed
    for f in stub.union_funds:
        if f.employer_amount:
            assert f.fund_name in text


def test_the_type_is_the_stubs_own(stand_ins):
    """Tighter, not smaller: a union stub's table text is the size of the
    same text on any other stub."""

    def sizes(html):
        doc = _layout(html)
        return {
            round(b.style["font_size"], 3)
            for b in _walk(doc.pages[0]._page_box)
            if type(b).__name__ == "TextBox"
        }

    assert min(sizes(_html(eight_and_eight_stub()))) == min(sizes(_html(plain_stub())))


def test_three_employer_funds_or_more_are_two_to_a_row(stand_ins):
    html = _html(eight_and_eight_stub())
    section = html[html.index('class="employer-funds"') :]
    assert 'class="grid funds-pairs"' in section
    rows = re.findall(r"<tr>(.*?)</tr>", section.split("<tbody>")[1], re.S)
    assert len(rows) == 4  # eight funds, then the total row
    assert "Health and Welfare" in rows[0] and "Pension" in rows[0]
    assert "Total employer contributions" in section
    # one fund stays one to a row
    assert 'class="grid funds-pairs"' not in _html(windows_stub())


def _columns(html):
    """Where Earnings and Deductions start and end on page 1, and where the
    page's own blocks do: (the two tables' (left, right), (left, right) of
    the stub's first full-width table)."""
    page = _layout(html).pages[0]._page_box
    tables = [
        (b.position_x + b.margin_left, b.position_x + b.margin_left + b.border_width())
        for b in _walk(page)
        if type(b).__name__ == "TableBox" and "grid" in _classes(b)
    ]
    full = tables[0]
    half = [t for t in tables if t[1] - t[0] < (full[1] - full[0]) * 0.6][:2]
    return [tuple(round(x, 2) for x in t) for t in half], full


def test_earnings_and_deductions_end_on_the_stubs_margins(stand_ins):
    """2.33.1 NEW-323: Deductions ran 18 pt past the right margin on a union
    stub. The two columns stand where any other stub has them."""
    plain, plain_full = _columns(_html(plain_stub()))
    assert plain[0][0] == plain_full[0] and plain[1][1] == plain_full[1]
    for build in (windows_stub, mac_stub, eight_and_eight_stub):
        columns, full = _columns(_html(build()))
        assert full == plain_full, build.__name__
        assert columns == plain, build.__name__


# ── a stub that cannot fit breaks cleanly ────────────────────────────────


def _check_clean_breaks(doc, name):
    pages = [p._page_box for p in doc.pages]
    footers = [
        (n, b)
        for n, page in enumerate(pages)
        for b in _walk(page)
        if "footer" in _classes(b) and type(b).__name__ == "BlockBox"
    ]
    assert len(footers) == 1, name
    assert footers[0][0] == len(pages) - 1, name
    for n, page in enumerate(pages):
        for box in _walk(page):
            kids = [c for c in getattr(box, "children", None) or ()]
            # a section label is never the last thing on its page: the table
            # it heads starts there with a row of its own
            for i, kid in enumerate(kids):
                if type(kid).__name__ != "BlockBox":
                    continue
                if "section-label" not in _classes(kid):
                    continue
                after = kids[i + 1] if i + 1 < len(kids) else None
                assert after is not None, (name, n, _texts(kid))
                body_rows = [
                    r
                    for g in _walk(after)
                    if type(g).__name__ == "TableRowGroupBox" and not g.is_header
                    for r in g.children
                ]
                tables = [g for g in _walk(after) if type(g).__name__ == "TableBox"]
                assert body_rows or not tables, (name, n, _texts(kid))
            # a total row has at least two of its table's rows above it on
            # its page (all of them when the table has fewer)
            if type(box).__name__ != "TableRowGroupBox" or box.is_header:
                continue
            rows = list(box.children)
            for i, row in enumerate(rows):
                if "total" not in _classes(row):
                    continue
                own = len(box.element.findall(".//tr")) - 1
                assert i >= min(2, own), (name, n, _texts(row))


# sizes whose page break, without the rules, fell before a total row (2, 8,
# 6 and 2, 8, 10) or right under the employer section's label (2, 14, 4)
@pytest.mark.parametrize(
    "classifications, members, funds",
    [(2, 8, 6), (2, 8, 10), (2, 14, 4), (6, 14, 16), (14, 14, 24), (14, 14, 36)],
)
def test_a_stub_that_cannot_fit_breaks_cleanly(
    stand_ins, classifications, members, funds
):
    name = f"{classifications} classifications, {members} members, {funds} funds"
    doc = _layout(_html(huge_stub(classifications, members, funds)))
    assert len(doc.pages) > 1, name
    _check_clean_breaks(doc, name)
    # every page break is clean for the stubs of ordinary size too
    for build in (windows_stub, eight_and_eight_stub):
        _check_clean_breaks(_layout(_html(build())), build.__name__)


def test_earnings_and_deductions_break_side_by_side(stand_ins):
    """The two columns break together: the deductions start on the page the
    earnings start on (a flex row moved whole to the next page and broke
    its columns apart there)."""
    doc = _layout(_html(huge_stub(14, 14, 24)))
    first = _page_text(doc, 0)
    assert "EARNINGS" in first.upper() and "Federal Income Tax" in first


# ── a stub that is not a union one prints exactly as before ──────────────


def _before():
    """The template without the union stub's rules: the text a stub that is
    not a union one was printed from."""
    text = TEMPLATE.read_text(encoding="utf-8")
    assert len(UNION_STYLE.findall(text)) == 1
    assert text.count(UNION_CLASS) == 1
    return UNION_STYLE.sub("", text).replace(UNION_CLASS, "")


def _render_both(monkeypatch, render):
    after = render()
    real = _jinja_env.get_template
    old = _jinja_env.from_string(_before())
    monkeypatch.setattr(
        _jinja_env,
        "get_template",
        lambda n, *a, **k: old if n == "paystub_pdf.html" else real(n, *a, **k),
    )
    before = render()
    monkeypatch.setattr(_jinja_env, "get_template", real)
    return before, after


def test_the_union_rules_are_all_under_body_union():
    text = TEMPLATE.read_text(encoding="utf-8")
    (block,) = UNION_STYLE.findall(text)
    css = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    selectors = [
        s.strip()
        for rule in re.findall(
            r"([^{}]+)\{[^{}]*\}",
            css.replace("{%- if union_stub %}", "").replace("{%- endif %}", ""),
        )
        for s in rule.split(",")
    ]
    assert selectors
    for s in selectors:
        assert s.startswith("body.union "), s
    # the class is written for a union stub only
    assert text.count('class="union"') == 1 and UNION_CLASS in text


def _void_run():
    return SimpleNamespace(**{**vars(RUN), "status": "void"})


@pytest.mark.parametrize(
    "make",
    [
        lambda: _html(plain_stub()),
        lambda: _html(plain_stub(reimbursements=25)),
        lambda: _html(
            plain_stub(
                detail_json=json.dumps(
                    {**TAXES, "note:work_state": "Work state missing."}
                )
            ),
            _void_run(),
        ),
    ],
    ids=["plain", "with an addition", "void, with a note"],
)
def test_a_stub_that_is_not_union_prints_box_for_box_as_before(
    stand_ins, monkeypatch, make
):
    before, after = _render_both(monkeypatch, make)
    assert 'class="union"' not in after and "body.union" not in after
    assert after == before
    was, now = [], []
    old, new = _layout(before), _layout(after)
    assert len(old.pages) == len(new.pages) == 1
    _boxes(old.pages[0]._page_box, was)
    _boxes(new.pages[0]._page_box, now)
    assert now == was


def test_a_stub_that_is_not_union_keeps_its_spacing(stand_ins):
    """The spacing a stub that is not a union one is laid out with, pinned:
    a later edit to the shared rules that moved anything on it fails here
    (the font's own sizes are left to the machine)."""
    doc = _layout(_html(plain_stub()))
    assert len(doc.pages) == 1
    page = doc.pages[0]._page_box
    boxes = list(_walk(page))

    def all_of(cls, kind="BlockBox"):
        return [b for b in boxes if cls in _classes(b) and type(b).__name__ == kind]

    body_cells = [
        c
        for t in all_of("grid", "TableBox")
        for c in _walk(t)
        if type(c).__name__ == "TableCellBox"
    ]
    assert body_cells
    for c in body_cells:
        assert (c.padding_top, c.padding_bottom) == (5, 5)
        assert (c.padding_left, c.padding_right) == (8, 8)
    for t in all_of("grid"):
        assert t.margin_bottom == 16
    for t in all_of("meta-table"):
        assert t.margin_bottom == 16
    (header,) = all_of("header", "FlexBox")
    assert header.margin_bottom == 20
    (addresses,) = all_of("addresses", "FlexBox")
    assert addresses.margin_bottom == 20
    for label in all_of("section-label"):
        assert label.margin_bottom == 4
    (two,) = all_of("two-col", "FlexBox")
    left, right = two.children
    assert abs(left.margin_width() - right.margin_width()) < 0.01
    assert abs(left.margin_width() * 2 + 24 - two.width) < 0.01
    (net,) = all_of("net-box", "FlexBox")
    assert (net.padding_top, net.padding_left) == (8, 12)
    (footer,) = all_of("footer")
    assert (footer.margin_top, footer.padding_top, footer.padding_bottom) == (12, 8, 8)
    # the page: Letter, 0.6in by 0.75in
    assert page.margin_top == page.margin_bottom == pytest.approx(57.6)
    assert page.margin_left == page.margin_right == pytest.approx(72)


# ── two stored stubs from a pay run ──────────────────────────────────────


def test_a_stored_union_stub_is_set_tight_and_a_plain_one_is_not(
    client, seed_accounts, monkeypatch
):
    pages = []
    monkeypatch.setattr(
        paystub_pdf, "render_pdf", lambda html: pages.append(html) or b"%PDF"
    )
    m = mini(client)
    emp = member(client, m)
    log(client, emp["id"], "2026-07-06", hours_regular=8)
    draft = pay(client, emp["id"])
    r = client.get(f"/api/payroll/{draft['id']}/paystub/{draft['stubs'][0]['id']}")
    assert r.status_code == 200, r.text
    plain = _post(
        client,
        "/api/employees",
        {
            "first_name": "Pat",
            "last_name": "Plain",
            "pay_type": "hourly",
            "pay_rate": 20,
            "pay_frequency": "biweekly",
            "filing_status": "single",
            "work_state": "WA",
        },
    )
    prun = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": "2026-07-01",
                "period_end": "2026-07-14",
                "pay_date": "2026-07-17",
                "stubs": [{"employee_id": plain["id"], "regular_hours": 10}],
            },
        )
    )
    r = client.get(f"/api/payroll/{prun['id']}/paystub/{prun['stubs'][0]['id']}")
    assert r.status_code == 200, r.text
    union_html, plain_html = pages
    assert '<body class="union">' in union_html
    assert "body.union" not in plain_html and "<body>" in plain_html
    assert len(_layout(union_html).pages) == 1
