"""A report's grid in a dialog scrolls on to the dialog at its last row.

Profit & Loss by month or by quarter, P&L by Class and P&L by Job open in
a dialog: the report's filters and the grid's toolbar, then the grid, which
scrolls in a box of its own up to 68% of the window. Together they are
taller than the dialog on a short window, so the dialog scrolls too. The
grid's `overscroll-behavior: contain` kept a wheel or a swipe over the grid
from ever reaching the dialog: the grid came to its last row and stopped,
and Net Income stayed below the dialog's edge. In a dialog the grid now
hands the scroll on downwards; sideways it keeps it.
"""

import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "style.css"


def _rule(css, selector):
    m = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert m, selector
    return m.group(1)


def test_a_grid_in_a_dialog_passes_the_scroll_on_downwards():
    css = CSS.read_text(encoding="utf-8")
    assert "overscroll-behavior-y: auto;" in _rule(css, ".modal .grid-scroll")


def test_the_grid_keeps_its_scroll_elsewhere():
    css = CSS.read_text(encoding="utf-8")
    # the grid's own rule is unchanged, and sideways it still keeps its
    # scroll in a dialog (a swipe at a wide grid's edge goes nowhere else)
    assert "overscroll-behavior: contain;" in _rule(css, ".grid-scroll")
    assert "overscroll-behavior-x" not in _rule(css, ".modal .grid-scroll")
    # the dialog's rule comes after the grid's, so it is the one that holds
    assert css.index(".modal .grid-scroll {") > css.index(".grid-scroll {")
