"""A long payee is cut before the check's amount box, in every position.

The payee's line on the check face is one line. A name longer than the
room before the amount box is cut there with an ellipsis, so it never
prints over the amount in figures: at the bottom and on top, with the
amount filled with asterisks or not, with the dollar sign or without it,
for small and large amounts. The room is worked out from where each check's
amount box starts (pdf_service.check_payee_style()), so one rule covers
every case. A name that clears the box prints exactly as it always has.

The PDF tests read the real WeasyPrint output with pypdf (they skip without
it). They measure each line of text from the PDF's own drawing operations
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
_ADDRESS = {
    "company_address1": "1 Main St",
    "company_city": "Tampa",
    "company_state": "FL",
    "company_zip": "33601",
}
_POSITIONS = ["bottom", "top"]
_AMOUNTS = [Decimal("1234.56"), Decimal("98765.43")]
# 46 and 50 fit on top and were whole on one line before: they must not wrap
_LENGTHS = [40, 46, 50, 55, 58, 70, 120]
# wide letters, narrow ones, and a name as people type them
_KINDS = {
    "wide": "WM",
    "narrow": "il.",
    "name": "Northern Lakes Regional Mechanical & Supply, LLC ",
}
# where the payee's line starts, in points from the sheet's left edge: the
# 0.5 in page margin and the body's 8 px, then the face's 0.25 in padding at
# the bottom, or the line's 0.75 in on top
_FACE_LEFT_IN = 0.5 + 1 / 12
_PAYEE_LEFT = {
    "bottom": round((_FACE_LEFT_IN + 0.25) * 72, 2),
    "top": round((_FACE_LEFT_IN + 0.75) * 72, 2),
}
# the amount box's 12 px padding and 2 px border, in points: its left edge
# is that far left of its first figure
_BOX_LEFT_PAD = 14 * 0.75


def _payee(kind, length):
    letters = _KINDS[kind]
    return (letters * (length // len(letters) + 1))[:length]


def _check(payee, amount, number):
    return {
        "payee": payee,
        "date": datetime.date(2026, 10, 24),
        "amount": amount,
        "check_number": str(number),
        "memo": "Invoice 55",
        "details": [{"description": "Bill #B-1", "amount": amount}],
        "bank_account": "Operating Checking",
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


# ----- the rule ----------------------------------------------------------


def test_a_name_that_clears_the_box_carries_no_style():
    for position in _POSITIONS:
        for text in ("$1,234.56", "$**98,765.43", "**1,234.56"):
            assert check_payee_style(position, text, {}, "Gulf Supply") == ""
            assert check_payee_style(position, text, {}, "W" * 40) == ""
            assert check_payee_style(position, text, {}, "") == ""


def test_the_room_follows_the_amount_box_in_every_position():
    long_name = "W" * 120
    rooms = {}
    for position in _POSITIONS:
        for text in ("$1,234.56", "$**1,234.56", "**98,765.43", "$**98,765.43"):
            style = check_payee_style(position, text, {}, long_name)
            got = re.fullmatch(r"max-width: ([\d.]+)in;", style)
            assert got, style
            rooms[position, text] = Decimal(got.group(1))
    for position, size in (("bottom", 14), ("top", 12)):
        # each figure more in the box takes one figure's width off the room
        figure = Decimal("0.6") * size / 72
        narrower = rooms[position, "$1,234.56"] - rooms[position, "$**1,234.56"]
        assert abs(narrower - 2 * figure) < Decimal("0.0002"), (position, narrower)
        narrower = rooms[position, "**98,765.43"] - rooms[position, "$**98,765.43"]
        assert abs(narrower - figure) < Decimal("0.0002"), (position, narrower)
    # on top, the names the cut kept before keep the same letters: 52 at
    # 0.1 in a letter before "$1,234.56", 50 before "$**1,234.56"
    assert int(rooms["top", "$1,234.56"] * 10) == 52
    assert int(rooms["top", "$**1,234.56"] * 10) == 50


def test_a_wide_character_counts_as_two_letters():
    # 30 wide characters take the room of 60 letters, past the box
    assert check_payee_style("bottom", "$1,234.56", {}, "東" * 30) != ""
    assert check_payee_style("bottom", "$1,234.56", {}, "e" * 30) == ""
    # a combining mark takes no room of its own
    accented = "é" * 50
    assert check_payee_style("bottom", "$1,234.56", {}, accented) == ""


def test_a_character_the_face_font_does_not_draw_always_carries_the_room():
    # a fallback font's width is not known: the line itself stops at the box
    for position in _POSITIONS:
        for name in ("\u2460\u2461\u2462", "Acme \u2605 Co", "\u6771\u4eac"):
            style = check_payee_style(position, "$**1,234.56", {}, name)
            assert re.fullmatch(r"max-width: [\d.]+in;", style), (position, name)
        # the letters the face's font draws are measured as before
        for name in ("Caf\u00e9 \u03a9mega \u0416uk", "O\u2019Brien \u2013 Sons\u2026"):
            assert check_payee_style(position, "$**1,234.56", {}, name) == ""


def test_the_layout_offsets_and_sizes_move_the_room():
    name = "W" * 120

    def room(layout):
        style = check_payee_style("bottom", "$1,234.56", layout, name)
        return Decimal(re.match(r"max-width: ([\d.]+)in;", style).group(1))

    today = room({})
    assert room({"amount": {"x": -0.5}}) == today - Decimal("0.5")
    assert room({"payee": {"x": 0.3}}) == today - Decimal("0.3")
    # the amount's figures at 18 pt take 9 figures x 0.6 x 4 pt more room
    assert abs(today - room({"amount": {"size": 18}}) - Decimal("0.3")) < Decimal(
        "0.0002"
    )


def test_a_room_under_the_lines_minimum_takes_the_minimum_down():
    style = check_payee_style("top", "$**9,999,999.99", {"amount": {"x": -1}}, "W" * 80)
    width = re.match(r"max-width: ([\d.]+in);", style).group(1)
    assert f"min-width: {width};" in style
    style = check_payee_style("bottom", "$1,234.56", {}, "W" * 80)
    assert "min-width" not in style


def test_the_face_html_carries_the_style_only_on_a_long_name():
    short = _check("Gulf Supply", Decimal("1234.56"), 1)
    long_ = _check("W" * 70, Decimal("1234.56"), 2)
    for position in _POSITIONS:
        html = render_checks_html([short, long_], _settings(position, True, False))
        assert '<span class="pay-to-line">Gulf Supply</span>' in html
        assert re.search(
            r'<span class="pay-to-line payee-cut" style="max-width: [\d.]+in;">'
            r'(<span class="long-word">)?' + "W" * 70 + "(</span>)?</span>",
            html,
        ), position
        # the old cut with the asterisks on top is gone: the line's own room
        # takes its place
        assert "max-width: 5in" not in html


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
    """(bytes per code, code -> width in 1/1000 em) from the PDF font."""
    from pypdf.generic import ArrayObject

    font = font.get_object()
    if font["/Subtype"] == "/Type0":
        cid = font["/DescendantFonts"][0].get_object()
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
        return 2, lambda code: widths.get(code, default)
    first = int(font.get("/FirstChar", 0))
    table = [float(w) for w in font.get("/Widths", [])]
    return 1, lambda code: (
        table[code - first] if 0 <= code - first < len(table) else 0.0
    )


def _runs(pdf):
    """Every line of text the PDF shows, page by page, as it is seen: x
    where its first glyph starts, x where its last seen glyph ends (the
    glyphs' own widths, not any spacing after them), the baseline's y, the
    size in points and the number of glyphs seen. A glyph outside the clip
    in force (a cut line's overflow) is not seen, and a line with none seen
    is left out. All on the sheet, in points."""
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import ContentStream

    reader = pypdf.PdfReader(io.BytesIO(pdf))
    pages = []
    for page in reader.pages:
        runs = []

        def walk(stream, resources, state, page=page, runs=runs):
            fonts = resources.get("/Font", {}) if resources else {}
            xobjects = resources.get("/XObject", {}) if resources else {}
            # state: the transformation and the clip's left and right edges
            saved, tm, font, size, path = [], [1, 0, 0, 1, 0, 0], None, 0.0, []
            for operands, op in ContentStream(stream, page.pdf).operations:
                ctm, clip_left, clip_right = state
                if op == b"q":
                    saved.append(state)
                elif op == b"Q":
                    state = saved.pop()
                elif op == b"cm":
                    state = (
                        _mul([float(v) for v in operands], ctm),
                        clip_left,
                        clip_right,
                    )
                elif op == b"re":
                    x, _y, w, _h = (float(v) for v in operands)
                    ends = sorted(v * ctm[0] + ctm[4] for v in (x, x + w))
                    path.append(ends)
                elif op in (b"W", b"W*"):
                    for left, right in path:
                        clip_left = max(clip_left, left)
                        clip_right = min(clip_right, right)
                    state = (ctm, clip_left, clip_right)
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
                    items = operands[0] if op == b"TJ" else [operands[0]]
                    step, width_of = _glyph_widths(font)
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
                        runs.append(
                            (
                                round(seen[0][0], 2),
                                round(seen[-1][1], 2),
                                round(m[5], 2),
                                round(size * abs(m[3]), 2),
                                len(seen),
                            )
                        )
                    tm = _mul([1, 0, 0, 1, advance, 0], tm)
                elif op == b"Do":
                    form = xobjects[operands[0]].get_object()
                    matrix = [float(v) for v in form.get("/Matrix", [1, 0, 0, 1, 0, 0])]
                    walk(
                        form,
                        form.get("/Resources", resources),
                        (_mul(matrix, ctm), clip_left, clip_right),
                    )

        walk(
            page.get_contents(),
            page["/Resources"],
            ([1, 0, 0, 1, 0, 0], float("-inf"), float("inf")),
        )
        pages.append(runs)
    return pages


def _payee_runs(runs, position, size=12):
    """The runs of the face's payee line: the one that starts the line, and
    those on its baseline after it (a long word is set in pieces)."""
    first = [r for r in runs if r[0] == _PAYEE_LEFT[position] and r[3] == size]
    assert first, (position, runs)
    line = first[0]
    return [r for r in runs if r[2] == line[2] and r[3] == size and r[0] >= line[0]]


def _face(runs, position, amount_text, size=12):
    """The face's payee line, as one run (its first x, its last seen x, its
    baseline, its size and the glyphs seen), and its amount box's run."""
    # the amount box is the face's rightmost line of its size and length
    amount = [r for r in runs if r[3] >= 12 and r[4] == len(amount_text)]
    assert amount, (position, amount_text, runs)
    amount = [max(amount, key=lambda r: r[1])]
    pieces = [r for r in _payee_runs(runs, position, size) if r != amount[0]]
    payee = (
        pieces[0][0],
        max(r[1] for r in pieces),
        pieces[0][2],
        pieces[0][3],
        sum(r[4] for r in pieces),
    )
    return payee, amount[0], pieces


def _before_template():
    """check_pdf.html as it printed before the payee's cut followed the
    amount box: no line carries a room of its own; at the bottom a long name
    ran on, and on top every line was one line cut at 5.2 in."""
    src = (pdf_service.TEMPLATE_DIR / "check_pdf.html").read_text(encoding="utf-8")
    src, n = re.subn(
        r'\{% if check\.payee_style %\} payee-cut" style="'
        r"\{\{ check\.payee_style \}\}\{% endif %\}",
        "",
        src,
    )
    assert n == 2
    # on top every line was one line cut at 5.2 in, as it still is
    assert src.count("min-width: 4.6in; max-width: 5.2in; white-space: nowrap;") == 1
    return pdf_service._jinja_env.from_string(src)


# The PDF cases are one test that loops inside, not one test a case: Windows
# CI has no WeasyPrint, and every test that renders a PDF counts once against
# its exact skip budget (MAX_SKIPS in .github/workflows/ci.yml).


def _render(settings, template=None):
    if template is None:
        return _runs(pdf_service.render_pdf(render_checks_html(_batch(), settings)))
    real_env = pdf_service._jinja_env

    class _Env:
        def get_template(self, _name):
            return template

    pdf_service._jinja_env = _Env()
    try:
        return _render(settings)
    finally:
        pdf_service._jinja_env = real_env


def _assert_clears_the_box(runs, position, text, length, case):
    """The payee's line ends left of the amount box; a cut one is cut at the
    box, not well short of it, and only when the whole name would not have
    cleared it. Answers the payee's line and its runs."""
    payee, box, pieces = _face(runs, position, text)
    box_left = box[0] - _BOX_LEFT_PAD
    assert payee[1] < box_left, (case, payee, box)
    letter = (payee[1] - payee[0]) / payee[4]
    if payee[4] < length:
        whole = payee[0] + length * letter
        assert whole > box_left - 1.44 - letter, (case, payee)
        assert payee[1] > box_left - 1.44 - 2 * letter, (case, payee)
    else:
        assert payee[4] == length, (case, payee)
    return payee, pieces


def _assert_nothing_else_moved(runs, old, position, text, length, case):
    """Against the page as it printed before: the name starts where it did,
    on its baseline; a name whole on both is the very same page; otherwise
    every other line is where it was, unless at the bottom the whole name
    took a second line before (one wider than the face breaks), which moved
    what was under it."""
    payee, _box, pieces = _face(runs, position, text)
    old_payee, _old_box, old_pieces = _face(old, position, text)
    assert pieces[0][0] == old_pieces[0][0], case
    assert pieces[0][2:4] == old_pieces[0][2:4], case
    if payee[4] == length and old_payee[4] == length:
        assert sorted(runs) == sorted(old), case
        return
    starts = [r for r in old if r[0] == _PAYEE_LEFT[position] and r[3] == 12]
    if len(starts) > 1:
        assert position == "bottom", case
        assert length * 7.2 > 6.8 * 72, case
        return
    rest = sorted(r for r in runs if r not in pieces)
    old_rest = sorted(r for r in old if r not in old_pieces)
    assert rest == old_rest, case


def _assert_fallback_font_names_clear_the_box():
    """Circled digits print from a fallback font, about 1 em a glyph, far
    wider than the face's letters: such a name is cut at the box like any
    other, and a short one prints whole. (Called from the PDF test below,
    so it counts as no skip of its own.)"""
    circled = "".join(chr(0x2460 + k) for k in range(10)) * 13
    amount = Decimal("1234.56")
    for position in _POSITIONS:
        for fill in (False, True):
            settings = _settings(position, fill, False)
            lengths = [3, 30, 44, 47, 50, 120]
            checks = [
                _check(circled[:length], amount, 4000 + n)
                for n, length in enumerate(lengths)
            ]
            pages = _runs(pdf_service.render_pdf(render_checks_html(checks, settings)))
            text = check_amount_figures(amount, False, fill)
            for runs, length in zip(pages, lengths):
                case = f"{position}, {text}, {length} circled digits"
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
                    and r[0] >= _PAYEE_LEFT[position]
                    and abs(r[2] - box[2]) < 14
                ]
                assert payee, (case, runs)
                assert max(r[1] for r in payee) < box_left, (case, payee, box)
                if length == 3:
                    assert sum(r[4] for r in payee) == 3, (case, payee)


def test_no_payee_reaches_the_amount_box_and_nothing_else_moves():
    pytest.importorskip("pypdf")
    before_template = _before_template()
    reached_before = 0
    for position in _POSITIONS:
        for fill in (False, True):
            for no_sign in (False, True):
                settings = _settings(position, fill, no_sign)
                pages = _render(settings)
                assert len(pages) == len(_cases())
                # the page as it printed before, for the dollar sign on (the
                # sign only moves the box by a letter, measured above)
                before = (
                    _render(settings, before_template)
                    if not no_sign
                    else [None] * len(pages)
                )
                for runs, old, (amount, kind, length) in zip(pages, before, _cases()):
                    text = check_amount_figures(amount, no_sign, fill)
                    case = f"{position}, {text}, {length} {kind} letters"
                    _assert_clears_the_box(runs, position, text, length, case)
                    if old is None:
                        continue
                    _assert_nothing_else_moved(runs, old, position, text, length, case)
                    old_payee, old_box, _ = _face(old, position, text)
                    if old_payee[1] >= old_box[0] - _BOX_LEFT_PAD:
                        reached_before += 1
    # what this guards against: before, long names reached the box
    assert reached_before, "no case reached the amount box before the cut"
    # the per-field layout's offsets and sizes are taken into the room
    layout = json.dumps(
        {"amount": {"x": -0.4, "size": 16}, "payee": {"x": 0.2, "size": 13}}
    )
    for position in _POSITIONS:
        settings = _settings(
            position, True, False, check_field_layout=layout, **_ADDRESS
        )
        checks = [_check("W" * 70, Decimal("98765.43"), 3000)]
        runs = _runs(pdf_service.render_pdf(render_checks_html(checks, settings)))[0]
        text = check_amount_figures(Decimal("98765.43"), False, True)
        amount = [r for r in runs if r[4] == len(text) and r[3] == 16]
        payee = [r for r in runs if r[3] == 13]
        assert len(amount) == 1 and payee, (position, runs)
        # moved 0.2 in right, and cut
        assert payee[0][0] == _PAYEE_LEFT[position] + 0.2 * 72, (position, payee)
        assert sum(r[4] for r in payee) < 70, (position, payee)
        right = max(r[1] for r in payee)
        assert right < amount[0][0] - _BOX_LEFT_PAD, (position, payee, amount)
    # a name in a fallback font's glyphs is cut at the box too
    _assert_fallback_font_names_clear_the_box()
