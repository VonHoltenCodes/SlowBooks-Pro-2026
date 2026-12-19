"""Two CSS defects found by the marketing agent building the training videos
against the installed 2.10.3 bundle, and reproduced here behaviourally.

Both are guarded at the stylesheet, because both were invisible to every
test we had: the JS was correct in each case, and no assertion looked at
what the browser actually computed.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "app/static/css/style.css").read_text(encoding="utf-8")
DARK = (ROOT / "app/static/css/dark.css").read_text(encoding="utf-8")


def test_a_generic_hidden_rule_exists():
    """The JS hides elements by adding `.hidden` in ten places across three
    files. There was no generic rule — only `.modal-overlay.hidden` and
    `.splash-overlay.hidden` — so everything else kept the class and stayed
    on screen. The global search dropdown never closed, and at rest it
    painted a 2 px sliver under the toolbar in every session."""
    import re

    assert re.search(r"^\.hidden\s*\{[^}]*display:\s*none", STYLE, re.M), (
        "no generic `.hidden` rule — an element hidden from JS will stay "
        "visible unless it happens to have its own .x.hidden rule"
    )


def test_every_element_hidden_from_js_is_actually_hideable():
    """The tripwire for the class, not the instance: whatever the JS hides
    must be covered by a rule that hides it."""
    import re

    js = ""
    for f in (ROOT / "app/static/js").glob("*.js"):
        js += f.read_text(encoding="utf-8")
    uses = re.findall(r"classList\.add\(['\"]hidden['\"]\)", js)
    assert uses, "no JS hides anything with .hidden any more — update this test"
    # a generic rule covers all of them at once
    assert re.search(r"^\.hidden\s*\{", STYLE, re.M)


def test_the_hidden_class_wins_over_a_component_display():
    """`.search-dropdown` sets its own box; without !important the utility
    loses to it and the trap is simply reset for the next component."""
    import re

    m = re.search(r"^\.hidden\s*\{([^}]*)\}", STYLE, re.M)
    assert m and "!important" in m.group(1)


def test_quick_entry_log_uses_a_theme_token_not_a_hardcoded_white():
    """It was `background: white`, which the dark theme could not override.
    The log text is near-white there, so the running confirmation of what you
    just saved was invisible — about 1.1:1 against a documented AA product."""
    import re

    m = re.search(r"#qe-log\s*\{([^}]*)\}", STYLE)
    assert m, "#qe-log rule is gone — update this test"
    body = m.group(1)
    assert "background: white" not in body and "background:#fff" not in body.replace(
        " ", ""
    )
    assert "var(--panel-bg)" in body, "the log background must follow the theme"
    assert "var(--text-primary)" in body, "and so must its text"


@pytest.mark.parametrize("token", ["--panel-bg", "--text-primary"])
def test_the_tokens_the_log_relies_on_are_themed(token):
    assert (
        token in STYLE and token in DARK
    ), f"{token} must be defined in both themes for #qe-log to follow them"


# ---------------------------------------------------------------------------
# Dark-theme contrast (issue #41, macbase1's sweep)
# ---------------------------------------------------------------------------


def _ratio(fg, bg):
    def lum(c):
        def ch(v):
            v /= 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

        return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])

    hi, lo = max(lum(fg), lum(bg)), min(lum(fg), lum(bg))
    return (hi + 0.05) / (lo + 0.05)


def _hex(s):
    s = s.lstrip("#")
    return tuple(int(s[i : i + 2], 16) for i in (0, 2, 4))


def _token(css, name):
    import re

    m = re.search(rf"{name}:\s*(#[0-9a-fA-F]{{6}})", css)
    assert m, f"{name} is not defined"
    return _hex(m.group(1))


def test_a_bare_link_has_a_rule_at_all():
    """There was no rule for a bare `<a>` anywhere, so the browser chose —
    and its default #0000EE is 1.73:1 on the dark panel. Attachment
    filenames are bare anchors, which made this release's own feature hard
    to read in dark theme."""
    import re

    assert re.search(
        r"^a\s*\{[^}]*color:\s*var\(--text-link\)", STYLE, re.M
    ), "no bare `a` rule — the user agent picks the link colour again"


def test_link_and_success_tokens_pass_AA_in_both_themes():
    """The product documents WCAG AA. These are the colours #41 measured
    below it; pin the ratios so a future palette change cannot quietly undo
    the fix."""
    checks = [
        ("--text-link", STYLE, (255, 255, 255), "light"),
        ("--text-link", DARK, (30, 32, 40), "dark"),
        ("--text-success", STYLE, (255, 255, 255), "light"),
        ("--text-success", DARK, (30, 32, 40), "dark"),
    ]
    for name, css, bg, theme in checks:
        r = _ratio(_token(css, name), bg)
        assert r >= 4.5, f"{name} in {theme} is {r:.2f}:1, below AA's 4.5"


def test_a_green_amount_passes_AA_on_every_row_it_sits_on():
    """2.22.1 gate, NEW-50: Analytics' A/P aging TOTAL is a green amount on
    the totals row's tint, and #2b8055 was 4.36:1 there in the light theme.
    The rows a green amount sits on, read from the stylesheet: white, the
    striped row, the hovered row, and the totals row's tint over the striped
    and the hovered row."""
    import re

    green = _token(STYLE, "--sb-green")
    striped = _hex(
        re.search(
            r"tbody tr:nth-child\(even\) \{ background: (#[0-9a-f]{6})", STYLE
        ).group(1)
    )
    hovered = _hex(
        re.search(r"tbody tr:hover \{ background: (#[0-9a-f]{6})", STYLE).group(1)
    )
    tint = re.search(
        r"\.totals-row td \{[^}]*background: rgba\((\d+), (\d+), (\d+), ([\d.]+)\)",
        STYLE,
    )
    r, g, b, a = (*map(int, tint.groups()[:3]), float(tint.group(4)))

    def under_tint(base):
        return tuple(round(a * c + (1 - a) * x) for c, x in zip((r, g, b), base))

    for name, bg in (
        ("white", (255, 255, 255)),
        ("a striped row", striped),
        ("a hovered row", hovered),
        ("a totals row", under_tint(striped)),
        ("a hovered totals row", under_tint(hovered)),
    ):
        ratio = _ratio(green, bg)
        assert ratio >= 4.5, f"--sb-green on {name} is {ratio:.2f}:1, below AA's 4.5"


def test_the_dark_sidebar_footer_is_readable():
    """It carries the running version and the feedback link at 2.53:1."""
    import re

    m = re.search(
        r'\[data-theme="dark"\]\s*\.sidebar-footer\s*\{[^}]*color:\s*(#[0-9a-fA-F]{6})',
        DARK,
    )
    assert m, "the dark sidebar-footer rule is gone — update this test"
    r = _ratio(_hex(m.group(1)), (20, 22, 28))
    assert r >= 4.5, f"the dark sidebar footer is {r:.2f}:1, below AA"


def test_no_inline_style_uses_the_low_contrast_blue_for_a_link():
    """`style="color:var(--qb-blue)"` beat the stylesheet's link rule and is
    3.86:1 in dark. Inline styles win, so they have to use the token too."""
    js = ""
    for f in (ROOT / "app/static/js").glob("*.js"):
        js += f.read_text(encoding="utf-8")
    assert 'style="color:var(--qb-blue)' not in js.replace(" ", "")


def test_dark_green_and_red_amounts_keep_their_colour_and_read_at_aa():
    """[data-theme="dark"] .amount loaded after .amount.green / .amount.red
    at the same specificity, so Analytics' cash-flow and expense figures
    read as plain text in the dark theme (2.23.1 gate, W-2 / NEW-101)."""

    plain = DARK.index('[data-theme="dark"] .amount { color: var(--text-primary); }')
    green = DARK.index('[data-theme="dark"] .amount.green { color: var(--sb-green); }')
    red = DARK.index('[data-theme="dark"] .amount.red   { color: var(--qb-red); }')
    assert plain < green and plain < red  # the coloured rules win by order
    panel = _token(DARK, "--panel-bg")
    for name in ("--sb-green", "--qb-red"):
        assert _ratio(_token(DARK, name), panel) >= 4.5, name


def test_the_dark_success_toast_is_the_leaf_green():
    """It kept 2.23.0's #2b8055 (4.86:1 under white) after the light theme
    moved to #257321 (2.23.1 gate, W-3 / NEW-98)."""
    import re

    m = re.search(
        r'\[data-theme="dark"\] \.toast-success \{ background: (#[0-9a-f]{6});', DARK
    )
    assert m and _hex(m.group(1)) == _token(STYLE, "--sb-green"), (
        m.group(1) if m else None
    )
    assert _ratio((255, 255, 255), _hex(m.group(1))) >= 4.5


def test_the_line_class_box_is_wide_enough_for_a_name():
    """The bill form's cell squeezed the shared class box to 73 px, so
    "North LLC" read "North LL" (2.23.1 gate, NEW-99)."""
    assert 'td > select[class$="-fund"] { min-width: 124px; }' in STYLE


def test_dark_bold_and_amber_amounts_keep_their_colour_too():
    """[data-theme="dark"] td strong coloured the bold figure itself, so the
    aging totals and the cash forecast's net read plain; amber amounts had
    no dark rule (2.23.1 gate, W-4 / NEW-102)."""
    bold = DARK.index('[data-theme="dark"] td strong { color: #e0e4ec; }')
    inherit = DARK.index('[data-theme="dark"] .amount.amber strong { color: inherit; }')
    assert bold < inherit
    assert '[data-theme="dark"] .amount.green strong,' in DARK
    assert '[data-theme="dark"] .amount.red strong,' in DARK
    assert '[data-theme="dark"] .amount.amber { color: var(--qb-orange); }' in DARK
    panel = _token(DARK, "--panel-bg")
    assert _ratio(_token(DARK, "--qb-orange"), panel) >= 4.5


def test_the_bill_forms_line_table_scrolls_sideways_with_room_for_every_box():
    """The 124 px Class box took its room from the bill form's Account and
    Item boxes on a company with cost codes, so an account read "600…"
    (2.23.1 gate, NEW-103). The table scrolls in its container, as the job
    cost entry's does, and the boxes keep widths that show their names."""
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "app/static/js/bills.js").read_text(
        encoding="utf-8"
    )
    assert (
        '<div class="table-container table-container--scroll"><table class="line-items-table bill-lines-table">'
        in js
    )
    assert "</table></div>\n" in js
    for rule in (
        ".bill-lines-table .cbx--line-item { min-width: 110px; }",
        ".bill-lines-table .cbx--line-account { min-width: 200px; }",
        ".bill-lines-table .cbx--line-cost-code { min-width: 110px; }",
        ".bill-lines-table .line-desc { min-width: 140px; }",
        ".bill-lines-table .line-qty { min-width: 64px; }",
        ".bill-lines-table .line-rate { min-width: 84px; }",
    ):
        assert rule in STYLE, rule
    # the widths reach the visible picker because combobox.js mirrors the
    # select's classes onto it (a rule on the 1px select did nothing)
    cbx = (Path(__file__).resolve().parents[1] / "app/static/js/combobox.js").read_text(
        encoding="utf-8"
    )
    assert "wrap.classList.add(`cbx--${c}`)" in cbx
    # with those widths the table outgrew the 700px dialog on every company
    # (NEW-105): the bill form opens wide, as the estimate's and the job
    # cost entry's do, so the table fits whole where the window has room
    assert (
        "SaveAndNew.html('bill')}\n                </div>\n            </form></div>"
        in js
        and "</aside></div>`, { wide: true" in js
    )
    # and under a scrolling table there is a classic bar's room, so
    # "+ Add Line" clears a bar an engine draws below the box (WebKit, NEW-104)
    scroll = STYLE[STYLE.index(".table-container--scroll {") :]
    scroll = scroll[: scroll.index("}")]
    assert "margin-bottom: 12px;" in scroll, scroll


def test_status_text_on_a_hovered_row_meets_aa_in_both_themes():
    """W-227: "Failed" in Recent sends was #cc3333 on the hover blue,
    4.46:1. The status colours a hovered row's text is drawn in (red,
    orange, green, amber, the greys), each as that row defines it (or as
    the theme does, where the row leaves it), on the hovered row, in both
    themes."""
    import re

    def block(css, selector):
        m = re.search(re.escape(selector) + r" \{([^}]*--danger[^}]*)\}", css)
        assert m, f"no status colours on {selector}"
        return m.group(1)

    light_bg = _hex(
        re.search(r"tbody tr:hover \{ background: (#[0-9a-f]{6})", STYLE).group(1)
    )
    dark_bg = _hex(
        re.search(
            r'\[data-theme="dark"\] tbody tr:hover \{ background: (#[0-9a-f]{6})', DARK
        ).group(1)
    )
    light_row = block(STYLE, "\ntbody tr:hover")
    dark_row = block(DARK, '[data-theme="dark"] tbody tr:hover')
    names = (
        "--danger",
        "--qb-red",
        "--qb-orange",
        "--success",
        "--warning",
        "--sb-green",
        "--text-muted",
        "--text-light",
        "--text-secondary",
        "--gray-500",
    )
    for theme, row, css, bg in (
        ("light", light_row, STYLE, light_bg),
        ("dark", dark_row, DARK, dark_bg),
    ):
        for name in names:
            colour = _token(row, name) if f"{name}:" in row else _token(css, name)
            r = _ratio(colour, bg)
            assert r >= 4.5, f"{name} on a hovered row in {theme} is {r:.2f}:1"
