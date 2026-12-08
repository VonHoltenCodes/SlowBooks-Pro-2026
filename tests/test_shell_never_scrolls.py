"""The window's shell holds no scroll offset (#1293): #app is placed and
clipped on screen, so an absolutely placed element inside a long page no
longer gives the window room to scroll, and #main-area clips without being
a scroll box, its least height kept at 0 so the shell stays the window's
height. <body> is held the same way for anything placed outside #app.
tests/test_browser_register_shell_scroll.py checks it in a browser.
"""

import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "app/static/css/style.css").read_text(
    encoding="utf-8"
)


def _rule(selector):
    found = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert found, selector
    return found.group(1)


def test_app_is_placed_and_clipped_on_screen():
    screen = CSS[CSS.index("@media screen {\n    html { overflow: hidden; }") :][:200]
    assert "#app { position: relative; overflow: clip; }" in screen


def test_body_holds_what_is_placed_outside_the_shell_on_screen():
    screen = CSS[CSS.index("@media screen {\n    html { overflow: hidden; }") :][:200]
    assert "body { position: relative; overflow: clip; }" in screen


def test_main_area_clips_without_scrolling_and_keeps_to_the_window():
    rule = _rule("#main-area")
    assert "overflow: clip;" in rule
    assert "min-height: 0;" in rule
    # clip comes after the hidden fallback, so it wins where it is known
    assert rule.index("overflow: hidden;") < rule.index("overflow: clip;")
