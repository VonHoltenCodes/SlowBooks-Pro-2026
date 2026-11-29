"""A long payee is cut before the check's amount box where it would print
over it.

The amount box sits at the right of the face. With the check at the bottom
and no address line under the company's name, or one, the payee's line
shares the box's height, and a name long enough to reach the box printed
over the amount: such a name is now cut there with an ellipsis, on one
line, with the amount filled with asterisks or not, with the dollar sign or
without it, for small and large amounts. The room is worked out from where
each check's amount box starts (pdf_service.check_payee_style()).

Everywhere else the face prints exactly as it always has, to the byte: with
the check on top (whose line was always cut at its own longest), with two
address lines under the company's name (the payee's line is then below the
box), when the per-field layout moves the payee or the box up or down, when
the payee is set larger than 12 pt (a cut line would clip its letters), and
whenever the face cannot be sure where the payee's line sits (a company
name or an address line that may take two lines).

The PDF test reads the real WeasyPrint output with pypdf (it skips without
it). It measures each line of text from the PDF's own drawing operations
and the font's own glyph widths, because a cut line's text, as pypdf
extracts it, is the whole name (WeasyPrint maps the ellipsis back to the
letters it stands for).
"""

import datetime
import io
import json
import re
from decimal import Decimal

import pytest

import app.services.pdf_service as pdf_service
from app.services.pdf_service import (
    check_amount_figures,
    check_payee_style,
    render_checks_html,
)

# no address under the company's name: the payee's line then sits on the
# amount box's own row at the bottom, where a long name would print over it
_COMPANY = {"company_name": "Acme Builders"}
_STREET = {"company_address1": "1 Main St"}
_CITY = {"company_city": "Tampa", "company_state": "FL", "company_zip": "33601"}
_ADDRESS = {**_STREET, **_CITY}
_AMOUNTS = [Decimal("1234.56"), Decimal("98765.43")]
_LENGTHS = [40, 46, 50, 55, 58, 70, 120]
# wide letters, narrow ones, and a name as people type them
_KINDS = {
    "wide": "WM",
    "narrow": "il.",
    "name": "Northern Lakes Regional Mechanical & Supply, LLC ",
}
# a legal name of 67 letters: clear of the box below it, it prints whole
_LONG_NAME = "Northern Lakes Regional Mechanical Contracting Services Cooperative"
_CIRCLED = "".join(chr(0x2460 + k) for k in range(10))
_BLANK_BANK = {
    "bank_name": "First Bank",
    "bank_city_state": "Tampa, FL",
    "routing_number": "063100277",
    "account_number": "123456789",
}
# where the payee's line starts at the bottom, in points from the sheet's
# left edge: the 0.5 in page margin, the body's 8 px and the face's 0.25 in
_PAYEE_LEFT = round((0.5 + 1 / 12 + 0.25) * 72, 2)
# the amount box's 12 px padding and 2 px border, in points: its left edge
# is that far left of its first figure
_BOX_LEFT_PAD = 14 * 0.75
_ROOM = re.compile(r"max-width: ([\d.]+)in;")


def _payee(kind, length):
    """The kind's letters over and over, cut at `length`. A name never ends
    or begins in a space (no name people type does, and an older Pango
    breaks a line before the last word of a name that ends in one): where
    the cut would land on a space, the name begins at a later word of the
    kind's letters instead, keeping its length; at a whole number of the
    kind's letters, where every word's start ends in a space, the name ends
    in a period in its place ("Supply, LLC.")."""
    letters = _KINDS[kind]
    starts = [0] + [m.end() for m in re.finditer(r"\s+", letters)]
    for start in starts:
        turned = letters[start:] + letters[:start]
        name = (turned * (length // len(turned) + 1))[:length]
        if name == name.strip():
            return name
    name = (letters * (length // len(letters) + 1))[:length].rstrip()
    return name + "." * (length - len(name))


def _check(payee, amount, number, **extra):
    return {
        "payee": payee,
        "date": datetime.date(2026, 10, 24),
        "amount": amount,
        "check_number": str(number),
        "memo": "Invoice 55",
        "details": [{"description": "Bill #B-1", "amount": amount}],
        "bank_account": "Operating Checking",
        **extra,
    }


def _cases():
    """Every (amount, kind, length) as one check of a batch, each on its own
    page, in this order."""
    return [
        (amount, kind, length)
        for amount in _AMOUNTS
        for kind in _KINDS
        for length in _LENGTHS
    ]


def _batch():
    return [
        _check(_payee(kind, length), amount, 2000 + n)
        for n, (amount, kind, length) in enumerate(_cases())
    ]


def _settings(position, fill, no_sign, **extra):
    return {
        **_COMPANY,
        "check_position": position,
        "check_amount_asterisk_fill": "true" if fill else "false",
        "check_amount_no_dollar_sign": "true" if no_sign else "false",
        **extra,
    }


def _before_template():
    """check_pdf.html as it printed before the payee's cut: no line carries
    a room of its own and no cut rule is on the page; at the bottom a long
    name ran on, and on top every line was one line cut at 5.2 in (5 in with
    the asterisks), as it still is."""
    src = (pdf_service.TEMPLATE_DIR / "check_pdf.html").read_text(encoding="utf-8")
    src, n = re.subn(
        r"\{%- if payee_cut %\}\n<style>.*?</style>\n\{%- endif %\}\n",
        "",
        src,
        flags=re.S,
    )
    assert n == 1
    src, n = re.subn(r"\{% set payee_style = payee_styles\[loop\.index0\] %\}", "", src)
    assert n == 1
    src, n = re.subn(
        r'\{% if payee_style %\} payee-cut" style="\{\{ payee_style \}\}\{% endif %\}',
        "",
        src,
    )
    assert n == 1
    assert "payee_style" not in src and "payee-cut" not in src
    assert src.count("min-width: 4.6in; max-width: 5.2in; white-space: nowrap;") == 1
    assert ".check-top .pay-to-line { max-width: 5in; }" in src
    return pdf_service._jinja_env.from_string(src)


class _Template:
    """Renders through the given template in place of check_pdf.html."""

    def __init__(self, template):
        self.template = template

    def __enter__(self):
        self.real_env = pdf_service._jinja_env
        template = self.template

        class _Env:
            def get_template(self, _name):
                return template

        pdf_service._jinja_env = _Env()

    def __exit__(self, *exc):
        pdf_service._jinja_env = self.real_env


def _html(checks, settings, template=None):
    if template is None:
        return render_checks_html(checks, settings)
    with _Template(template):
        return render_checks_html(checks, settings)


def _with_bank(checks, settings):
    if settings.get("check_blank_stock") == "true":
        for check in checks:
            check["bank_details"] = dict(_BLANK_BANK)
    return checks


def _names():
    return [
        "Gulf Supply",
        _LONG_NAME,
        "W" * 46,
        "W" * 50,
        "W" * 58,
        "W" * 70,
        "W" * 120,
        _CIRCLED * 4,
        "東京" * 20,
    ]


def _assert_as_before(settings, case, names=None, **check_extra):
    """The whole page, every check of it, is what it printed before."""
    before = _before_template()
    names = _names() if names is None else names

    def checks():
        return _with_bank(
            [
                _check(name, amount, 100 + n, **check_extra)
                for n, name in enumerate(names)
                for amount in _AMOUNTS
            ],
            settings,
        )

    now = _html(checks(), settings)
    assert "payee-cut" not in now, case
    assert now == _html(checks(), settings, before), case


# ----- where the cut applies ---------------------------------------------


def test_the_check_on_top_prints_exactly_as_before():
    layouts = [
        None,
        {"payee": {"x": 0.3, "size": 10}},
        {"amount": {"x": -0.5, "size": 18}},
        {"payee": {"y": -0.1}},
    ]
    for fill in (False, True):
        for no_sign in (False, True):
            for address in ({}, _STREET, _ADDRESS):
                for layout in layouts:
                    extra = dict(address)
                    if layout:
                        extra["check_field_layout"] = json.dumps(layout)
                    settings = _settings("top", fill, no_sign, **extra)
                    case = ("top", fill, no_sign, address, layout)
                    _assert_as_before(settings, case)
                    for name in _names():
                        text = check_amount_figures(_AMOUNTS[0], no_sign, fill)
                        assert (
                            check_payee_style("top", text, layout or {}, name, settings)
                            == ""
                        )
    # pre-printed and blank stock, and a payee's postal address
    for stock in ({"check_stock": "preprinted"}, {"check_blank_stock": "true"}):
        _assert_as_before(_settings("top", True, False, **stock), ("top", stock))
    _assert_as_before(
        _settings("top", True, False), "top, postal address", payee_address=["PO Box 1"]
    )


def test_a_payee_clear_of_the_box_at_the_bottom_prints_exactly_as_before():
    # two address lines put the payee's line below the box: a long name
    # prints whole (on two lines if it is longer than the face, as before)
    for fill in (False, True):
        for no_sign in (False, True):
            for stock in (
                {},
                {"check_stock": "preprinted"},
                {"check_blank_stock": "true"},
            ):
                settings = _settings("bottom", fill, no_sign, **_ADDRESS, **stock)
                _assert_as_before(settings, ("two lines", fill, no_sign, stock))
                _assert_as_before(
                    settings,
                    ("two lines, postal address", fill, no_sign, stock),
                    payee_address=["Northern Lakes", "PO Box 1", "Duluth MN 55801"],
                )
    # the per-field layout moves the payee below the box, or the box above it
    for layout in (
        {"payee": {"y": 0.4}},
        {"amount": {"y": -0.4}},
        {"payee": {"y": -0.5}},
    ):
        settings = _settings(
            "bottom", True, False, check_field_layout=json.dumps(layout)
        )
        _assert_as_before(settings, ("moved", layout))
    # a payee set larger than 12 pt: a cut line would clip its letters
    for size in (14, 16, 18):
        for address in ({}, _STREET):
            layout = json.dumps({"payee": {"size": size}})
            settings = _settings(
                "bottom", True, False, check_field_layout=layout, **address
            )
            _assert_as_before(settings, ("payee size", size, address))
    # where the face cannot be sure the payee's line is beside the box: a
    # company name or an address line that may take two lines, one in a
    # fallback font's letters, or an address line of nothing but spaces
    for company in (
        {"company_name": "Acme " * 30},
        {"company_name": "東京建設"},
        {**_COMPANY, "company_address1": "1 Main St " * 15},
        {**_COMPANY, "company_address1": "   "},
        {**_COMPANY, "company_city": "東京"},
    ):
        settings = {**_settings("bottom", True, False), **company}
        _assert_as_before(settings, ("unsure", company))
    # a "name" of no letter or figure at all
    _assert_as_before(_settings("bottom", True, False), "dots", names=["." * 90])


def test_a_payee_beside_the_box_at_the_bottom_is_cut():
    long_name = "W" * 70
    for address in ({}, _STREET, _CITY):
        for fill in (False, True):
            for no_sign in (False, True):
                settings = _settings("bottom", fill, no_sign, **address)
                text = check_amount_figures(_AMOUNTS[0], no_sign, fill)
                style = check_payee_style("bottom", text, {}, long_name, settings)
                assert _ROOM.fullmatch(style), (address, fill, no_sign, style)
                # a name that clears the box is not cut
                for name in ("Gulf Supply", "W" * 40, ""):
                    assert check_payee_style("bottom", text, {}, name, settings) == ""
                short = _check("Gulf Supply", _AMOUNTS[0], 1)
                html = render_checks_html(
                    [short, _check(long_name, _AMOUNTS[0], 2)], settings
                )
                assert '<span class="pay-to-line">Gulf Supply</span>' in html
                assert re.search(
                    r'<span class="pay-to-line payee-cut" style="max-width: [\d.]+in;">'
                    r'(<span class="long-word">)?' + long_name + "(</span>)?</span>",
                    html,
                ), (address, fill, no_sign)
                assert html.count(".pay-to-line.payee-cut {") == 1
    # with one address line the payee's letters reach only into the box's
    # lower edge: a payee set at 6 pt is under it and prints as before
    small = {"payee": {"size": 6}}
    settings = _settings("bottom", True, False, **_STREET)
    assert check_payee_style("bottom", "$**1,234.56", small, "W" * 120, settings) == ""
    settings = _settings("bottom", True, False)
    assert check_payee_style("bottom", "$**1,234.56", small, "W" * 200, settings) != ""


def test_the_room_follows_the_amount_box():
    long_name = "W" * 120
    settings = _settings("bottom", False, False)
    rooms = {}
    for text in ("$1,234.56", "$**1,234.56", "**98,765.43", "$**98,765.43"):
        got = _ROOM.fullmatch(
            check_payee_style("bottom", text, {}, long_name, settings)
        )
        assert got, text
        rooms[text] = Decimal(got.group(1))
    # each figure more in the box takes one figure's width off the room
    figure = Decimal("0.6") * 14 / 72
    narrower = rooms["$1,234.56"] - rooms["$**1,234.56"]
    assert abs(narrower - 2 * figure) < Decimal("0.0002"), narrower
    narrower = rooms["**98,765.43"] - rooms["$**98,765.43"]
    assert abs(narrower - figure) < Decimal("0.0002"), narrower


def test_a_wide_character_counts_as_two_letters():
    settings = _settings("bottom", False, False)
    # 30 wide characters take the room of 60 letters, past the box
    assert check_payee_style("bottom", "$1,234.56", {}, "東" * 30, settings) != ""
    assert check_payee_style("bottom", "$1,234.56", {}, "e" * 30, settings) == ""
    # a combining mark takes no room of its own
    assert check_payee_style("bottom", "$1,234.56", {}, "é" * 50, settings) == ""


def test_a_character_the_face_font_does_not_draw_carries_the_room_beside_the_box():
    # a fallback font's width is not known: beside the box, the line itself
    # stops short of it
    beside = _settings("bottom", True, False)
    clear = _settings("bottom", True, False, **_ADDRESS)
    for name in ("①②③", "Acme ★ Co", "東京"):
        style = check_payee_style("bottom", "$**1,234.56", {}, name, beside)
        assert _ROOM.fullmatch(style), name
        # clear of the box, and on top, it prints as before
        assert check_payee_style("bottom", "$**1,234.56", {}, name, clear) == ""
        assert check_payee_style("top", "$**1,234.56", {}, name, beside) == ""
    # the letters the face's font draws are measured as before
    for name in ("Café Ωmega Жuk", "O’Brien – Sons…"):
        assert check_payee_style("bottom", "$**1,234.56", {}, name, beside) == ""


def test_the_layout_offsets_and_sizes_move_the_room():
    name = "W" * 120
    settings = _settings("bottom", False, False)

    def room(layout):
        style = check_payee_style("bottom", "$1,234.56", layout, name, settings)
        return Decimal(_ROOM.match(style).group(1))

    today = room({})
    assert room({"amount": {"x": -0.5}}) == today - Decimal("0.5")
    assert room({"payee": {"x": 0.3}}) == today - Decimal("0.3")
    # the amount's figures at 18 pt take 9 figures x 0.6 x 4 pt more room
    assert abs(today - room({"amount": {"size": 18}}) - Decimal("0.3")) < Decimal(
        "0.0002"
    )
    # a small move up or down keeps the payee beside the box
    assert room({"payee": {"y": 0.05}}) == today
    assert room({"amount": {"y": -0.05}}) == today


def test_a_room_under_the_lines_minimum_takes_the_minimum_down():
    settings = _settings("bottom", True, False)
    style = check_payee_style(
        "bottom", "$**9,999,999.99", {"amount": {"x": -3}}, "W" * 80, settings
    )
    width = re.match(r"max-width: ([\d.]+in);", style).group(1)
    assert f"min-width: {width};" in style
    style = check_payee_style("bottom", "$1,234.56", {}, "W" * 80, settings)
    assert "min-width" not in style


# ----- the PDF -----------------------------------------------------------


def _mul(a, b):
    return [
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    ]


def _glyph_widths(font):
    """(bytes per code, code -> width in 1/1000 em, the font's bounding box
    bottom and top in 1/1000 em) from the PDF font."""
    from pypdf.generic import ArrayObject

    font = font.get_object()
    if font["/Subtype"] == "/Type0":
        cid = font["/DescendantFonts"][0].get_object()
        bbox = [float(v) for v in cid["/FontDescriptor"].get_object()["/FontBBox"]]
        default = float(cid.get("/DW", 1000))
        widths = {}
        spec = [w.get_object() for w in cid.get("/W", [])]
        i = 0
        while i < len(spec):
            first = int(spec[i])
            if isinstance(spec[i + 1], ArrayObject):
                for k, w in enumerate(spec[i + 1]):
                    widths[first + k] = float(w)
                i += 2
            else:
                for code in range(first, int(spec[i + 1]) + 1):
                    widths[code] = float(spec[i + 2])
                i += 3
        return 2, lambda code: widths.get(code, default), (bbox[1], bbox[3])
    first = int(font.get("/FirstChar", 0))
    table = [float(w) for w in font.get("/Widths", [])]
    descriptor = font.get("/FontDescriptor")
    bbox = (
        [float(v) for v in descriptor.get_object()["/FontBBox"]]
        if descriptor
        else [0, -300, 0, 1000]
    )
    return (
        1,
        lambda code: (table[code - first] if 0 <= code - first < len(table) else 0.0),
        (bbox[1], bbox[3]),
    )


def _runs(pdf, clips=None):
    """Every line of text the PDF shows, page by page, as it is seen: x
    where its first glyph starts, x where its last seen glyph ends (the
    glyphs' own widths, not any spacing after them), the baseline's y, the
    size in points and the number of glyphs seen. A glyph outside the clip
    in force (a cut line's overflow) is not seen, and a line with none seen
    is left out. All on the sheet, in points. With `clips` (a dict), each
    run is also mapped to (the clip's bottom and top, the glyphs' lowest
    and highest reach by their font's bounding box), from the bottom of the
    sheet."""
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import ContentStream

    reader = pypdf.PdfReader(io.BytesIO(pdf))
    pages = []
    inf = float("inf")
    for page in reader.pages:
        runs = []

        def walk(stream, resources, state, page=page, runs=runs):
            fonts = resources.get("/Font", {}) if resources else {}
            xobjects = resources.get("/XObject", {}) if resources else {}
            # state: the transformation and the clip's left, right, bottom
            # and top edges
            saved, tm, font, size, path = [], [1, 0, 0, 1, 0, 0], None, 0.0, []
            for operands, op in ContentStream(stream, page.pdf).operations:
                ctm, clip = state[0], state[1:]
                if op == b"q":
                    saved.append(state)
                elif op == b"Q":
                    state = saved.pop()
                elif op == b"cm":
                    state = (_mul([float(v) for v in operands], ctm), *clip)
                elif op == b"re":
                    x, y, w, h = (float(v) for v in operands)
                    across = sorted(v * ctm[0] + ctm[4] for v in (x, x + w))
                    down = sorted(v * ctm[3] + ctm[5] for v in (y, y + h))
                    path.append((*across, *down))
                elif op in (b"W", b"W*"):
                    left, right, low, high = clip
                    for p_left, p_right, p_low, p_high in path:
                        left, right = max(left, p_left), min(right, p_right)
                        low, high = max(low, p_low), min(high, p_high)
                    state = (ctm, left, right, low, high)
                elif op in (b"n", b"f", b"f*", b"S", b"B", b"b"):
                    path = []
                elif op == b"BT":
                    tm = [1, 0, 0, 1, 0, 0]
                elif op == b"Tm":
                    tm = [float(v) for v in operands]
                elif op == b"Td":
                    tm = _mul([1, 0, 0, 1, float(operands[0]), float(operands[1])], tm)
                elif op == b"Tf":
                    font, size = fonts[operands[0]], float(operands[1])
                elif op in (b"TJ", b"Tj"):
                    clip_left, clip_right, clip_low, clip_high = clip
                    items = operands[0] if op == b"TJ" else [operands[0]]
                    step, width_of, bbox = _glyph_widths(font)
                    m = _mul(tm, ctm)
                    advance = 0.0
                    seen = []
                    for item in items:
                        if isinstance(item, (int, float)):
                            advance -= float(item) / 1000 * size
                            continue
                        raw = getattr(item, "_original_bytes", None) or bytes(
                            item.get_original_bytes()
                            if hasattr(item, "get_original_bytes")
                            else item
                        )
                        for at in range(0, len(raw), step):
                            code = int.from_bytes(raw[at : at + step], "big")
                            start = m[4] + advance * m[0]
                            advance += width_of(code) / 1000 * size
                            end = m[4] + advance * m[0]
                            if start < clip_right - 0.01 and end > clip_left + 0.01:
                                seen.append((start, min(end, clip_right)))
                    if seen:
                        run = (
                            round(seen[0][0], 2),
                            round(seen[-1][1], 2),
                            round(m[5], 2),
                            round(size * abs(m[3]), 2),
                            len(seen),
                        )
                        runs.append(run)
                        if clips is not None:
                            scale = size * abs(m[3]) / 1000
                            clips[len(pages), run] = (
                                clip_low,
                                clip_high,
                                m[5] + bbox[0] * scale,
                                m[5] + bbox[1] * scale,
                            )
                    tm = _mul([1, 0, 0, 1, advance, 0], tm)
                elif op == b"Do":
                    form = xobjects[operands[0]].get_object()
                    matrix = [float(v) for v in form.get("/Matrix", [1, 0, 0, 1, 0, 0])]
                    walk(
                        form,
                        form.get("/Resources", resources),
                        (_mul(matrix, ctm), *clip),
                    )

        walk(
            page.get_contents(),
            page["/Resources"],
            ([1, 0, 0, 1, 0, 0], -inf, inf, -inf, inf),
        )
        pages.append(runs)
    return pages


def _payee_runs(runs, size=12, left=_PAYEE_LEFT):
    """The runs of the face's payee line: the one that starts the line, and
    those on its baseline after it (a long word is set in pieces)."""
    first = [r for r in runs if r[0] == left and r[3] == size]
    assert first, runs
    line = first[0]
    return [r for r in runs if r[2] == line[2] and r[3] == size and r[0] >= line[0]]


def _face(runs, amount_text, size=12, left=_PAYEE_LEFT):
    """The face's payee line, as one run (its first x, its last seen x, its
    baseline, its size and the glyphs seen), its amount box's run and the
    payee line's pieces."""
    # the amount box is the face's rightmost line of its size and length
    amount = [r for r in runs if r[3] >= 12 and r[4] == len(amount_text)]
    assert amount, (amount_text, runs)
    amount = [max(amount, key=lambda r: r[1])]
    pieces = [r for r in _payee_runs(runs, size, left) if r != amount[0]]
    payee = (
        pieces[0][0],
        max(r[1] for r in pieces),
        pieces[0][2],
        pieces[0][3],
        sum(r[4] for r in pieces),
    )
    return payee, amount[0], pieces


# The PDF cases are one test that loops inside, not one test a case: Windows
# CI has no WeasyPrint, and every test that renders a PDF counts once against
# its exact skip budget (MAX_SKIPS in .github/workflows/ci.yml).


def _render(checks, settings, template=None, clips=None):
    html = _html(_with_bank(checks, settings), settings, template)
    return _runs(pdf_service.render_pdf(html), clips)


def _assert_clears_the_box(runs, text, length, case):
    """The payee's line ends left of the amount box; a cut one is cut at the
    box, not well short of it, and only when the whole name would not have
    cleared it."""
    payee, box, _pieces = _face(runs, text)
    box_left = box[0] - _BOX_LEFT_PAD
    assert payee[1] < box_left, (case, payee, box)
    letter = (payee[1] - payee[0]) / payee[4]
    if payee[4] < length:
        whole = payee[0] + length * letter
        assert whole > box_left - 1.44 - letter, (case, payee)
        assert payee[1] > box_left - 1.44 - 2 * letter, (case, payee)
    else:
        assert payee[4] == length, (case, payee)
    return payee


def _assert_nothing_else_moved(runs, old, text, length, case):
    """Against the page as it printed before: the name starts where it did,
    on its baseline; a name whole on both is the very same page; otherwise
    every other line is where it was, unless the whole name took a second
    line before (one wider than the face breaks), which moved what was
    under it."""
    payee, _box, pieces = _face(runs, text)
    old_payee, _old_box, old_pieces = _face(old, text)
    assert pieces[0][0] == old_pieces[0][0], case
    assert pieces[0][2:4] == old_pieces[0][2:4], case
    if payee[4] == length and old_payee[4] == length:
        assert sorted(runs) == sorted(old), case
        return
    starts = [r for r in old if r[0] == _PAYEE_LEFT and r[3] == 12]
    if len(starts) > 1:
        assert length * 7.2 > 6.8 * 72, case
        return
    rest = sorted(r for r in runs if r not in pieces)
    old_rest = sorted(r for r in old if r not in old_pieces)
    assert rest == old_rest, case


def _assert_cut_lines_beside_the_box(before):
    """Beside the box (no address line, or one): no name reaches the box,
    and nothing else on the page moves; before, long names reached it."""
    reached_before = 0
    for address, combos in (
        ({}, [(False, False), (False, True), (True, False), (True, True)]),
        (_STREET, [(False, False), (True, False)]),
    ):
        for fill, no_sign in combos:
            settings = _settings("bottom", fill, no_sign, **address)
            pages = _render(_batch(), settings)
            assert len(pages) == len(_cases())
            # the page as it printed before, for the dollar sign on (the
            # sign only moves the box by a letter, measured above)
            old_pages = (
                _render(_batch(), settings, before)
                if not no_sign
                else [None] * len(pages)
            )
            for runs, old, (amount, kind, length) in zip(pages, old_pages, _cases()):
                text = check_amount_figures(amount, no_sign, fill)
                case = f"{address}, {text}, {length} {kind} letters"
                _assert_clears_the_box(runs, text, length, case)
                if old is None:
                    continue
                _assert_nothing_else_moved(runs, old, text, length, case)
                old_payee, old_box, _ = _face(old, text)
                if old_payee[1] >= old_box[0] - _BOX_LEFT_PAD:
                    reached_before += 1
    # what this guards against: before, long names reached the box
    assert reached_before, "no case reached the amount box before the cut"


def _assert_clear_of_the_box_prints_whole(before):
    """Below the box (two address lines, with or without the payee's postal
    address), the 67-letter legal name prints whole on its line, and a name
    longer than the face whole on two, exactly as before; a payee set at 14
    to 18 pt beside the box prints as before, every letter whole."""
    postal = ["Northern Lakes", "PO Box 1", "Duluth MN 55801"]
    for fill in (False, True):
        settings = _settings("bottom", fill, False, **_ADDRESS)
        text = check_amount_figures(_AMOUNTS[0], False, fill)
        checks = [
            _check(_LONG_NAME, _AMOUNTS[0], 1),
            _check(_LONG_NAME, _AMOUNTS[0], 2, payee_address=postal),
            _check("W" * 120, _AMOUNTS[0], 3),
        ]
        pages = _render(checks, settings)
        old_pages = _render(checks, settings, before)
        assert pages == old_pages, fill
        for runs in pages[:2]:
            payee, box, _ = _face(runs, text)
            assert payee[4] == len(_LONG_NAME), (fill, payee)
            # below the box, past its left edge
            assert payee[1] > box[0] - _BOX_LEFT_PAD, (fill, payee, box)
            assert payee[2] < box[2] - 12, (fill, payee, box)
        # a long word is set in pieces: two lines of them, every letter
        pieces = [r for r in pages[2] if r[3] == 12 and r[0] >= _PAYEE_LEFT]
        assert len({r[2] for r in pieces}) == 2, pieces
        assert sum(r[4] for r in pieces) == 120, pieces
    for size in (14, 16, 18):
        layout = json.dumps({"payee": {"size": size}})
        settings = _settings("bottom", True, False, check_field_layout=layout)
        # long enough to reach the box, short enough for one line
        name = ("ÅÉÇÑ Wgjy " * 9)[: int(440 / (0.6 * size))].rstrip()
        checks = [_check(name, _AMOUNTS[0], 1)]
        pages = _render(checks, settings)
        assert pages == _render(checks, settings, before), size
        # whole on one line (on its own baseline, as before)
        line = _payee_runs(pages[0], size)
        assert sum(r[4] for r in line) == len(name), (size, line)
        # and it runs into the box, as it did before: it is not cut
        box = max((r for r in pages[0] if r[3] == 14), key=lambda r: r[1])
        assert max(r[1] for r in line) > box[0] - _BOX_LEFT_PAD, (size, line, box)


def _assert_a_cut_line_keeps_its_letters_whole():
    """A cut line clips to its own box: at every size it is cut at, 6 to 12
    pt, every glyph's reach (its font's bounding box) is inside the clip, so
    no letter loses its top or its bottom. (With one address line a payee
    set at 6 pt is under the box and not cut.)"""
    for size in (6, 8, 10, 12):
        for address in ({}, _STREET) if size > 6 else ({},):
            layout = json.dumps({"payee": {"size": size}})
            settings = _settings(
                "bottom", True, False, check_field_layout=layout, **address
            )
            name = "ÅÉÇÑgjyqp|_W" * 30
            assert check_payee_style(
                "bottom", "$**1,234.56", json.loads(layout), name, settings
            )
            clips = {}
            runs = _render([_check(name, _AMOUNTS[0], 1)], settings, clips=clips)[0]
            pieces = _payee_runs(runs, size)
            assert sum(r[4] for r in pieces) < len(name), (size, address)
            for run in pieces:
                clip_low, clip_high, reach_low, reach_high = clips[0, run]
                assert clip_low <= reach_low and reach_high <= clip_high, (
                    size,
                    address,
                    run,
                    clips[0, run],
                )


def _assert_layout_moves_the_cut():
    """The per-field layout's offsets and sizes are taken into the room."""
    layout = json.dumps(
        {"amount": {"x": -0.4, "size": 16}, "payee": {"x": 0.2, "size": 11}}
    )
    settings = _settings("bottom", True, False, check_field_layout=layout)
    checks = [_check("W" * 70, Decimal("98765.43"), 3000)]
    runs = _render(checks, settings)[0]
    text = check_amount_figures(Decimal("98765.43"), False, True)
    amount = [r for r in runs if r[4] == len(text) and r[3] == 16]
    # moved 0.2 in right (where its line starts), and cut
    payee = _payee_runs(runs, 11, left=round(_PAYEE_LEFT + 0.2 * 72, 2))
    assert len(amount) == 1 and payee, runs
    assert sum(r[4] for r in payee) < 70, payee
    assert max(r[1] for r in payee) < amount[0][0] - _BOX_LEFT_PAD, (payee, amount)


def _assert_fallback_font_names_clear_the_box():
    """Circled digits print from a fallback font, about 1 em a glyph, far
    wider than the face's letters: beside the box such a name is cut at the
    box like any other, and a short one prints whole."""
    circled = _CIRCLED * 13
    amount = Decimal("1234.56")
    for fill in (False, True):
        settings = _settings("bottom", fill, False)
        lengths = [3, 30, 44, 47, 50, 120]
        checks = [
            _check(circled[:length], amount, 4000 + n)
            for n, length in enumerate(lengths)
        ]
        pages = _render(checks, settings)
        text = check_amount_figures(amount, False, fill)
        for runs, length in zip(pages, lengths):
            case = f"{text}, {length} circled digits"
            box = max(
                (r for r in runs if r[3] >= 12 and r[4] == len(text)),
                key=lambda r: r[1],
            )
            box_left = box[0] - _BOX_LEFT_PAD
            # every run on the payee's line: the face's and the fallback's
            payee = [
                r
                for r in runs
                if r != box
                and r[3] == 12
                and r[0] >= _PAYEE_LEFT
                and abs(r[2] - box[2]) < 14
            ]
            assert payee, (case, runs)
            assert max(r[1] for r in payee) < box_left, (case, payee, box)
            if length == 3:
                assert sum(r[4] for r in payee) == 3, (case, payee)


def test_a_long_payee_is_cut_only_beside_the_box_and_nothing_else_moves():
    pytest.importorskip("pypdf")
    before = _before_template()
    _assert_cut_lines_beside_the_box(before)
    _assert_clear_of_the_box_prints_whole(before)
    _assert_a_cut_line_keeps_its_letters_whole()
    _assert_layout_moves_the_cut()
    _assert_fallback_font_names_clear_the_box()
