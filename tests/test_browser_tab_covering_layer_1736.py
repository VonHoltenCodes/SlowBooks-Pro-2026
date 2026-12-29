"""Tab stays on Setup, sign-in and the splash whatever the browser's Tab
stops on (#1736), in Chromium and in playwright's WebKit.

On a Mac with Full Keyboard Access off, WebKit Tabs to fields and lists only.
No browser here has that setting, so SKIPS stands in for it: it moves the
focus of a Tab nothing has claimed to the next field or list of the whole
page, passing over buttons, links and the rest. The guard by itself is
tests/js/keep_focus_on_1736.test.cjs (tests/test_keyboard_paths.py).
"""

import json

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_ui import ORIGIN, _open_raw  # noqa: E402

# On window, so it runs after the page's own handlers, as the browser's does
SKIPS = """() => window.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab' || e.defaultPrevented) return;
    e.preventDefault();
    const at = document.activeElement;
    const fields = [...document.querySelectorAll('input, select, textarea')]
        .filter(f => !f.disabled && f.tabIndex >= 0 && f.checkVisibility());
    const after = f => at.compareDocumentPosition(f) & Node.DOCUMENT_POSITION_FOLLOWING;
    const others = fields.filter(f => f !== at);
    const to = at === document.body ? (e.shiftKey ? others.at(-1) : others[0])
        : e.shiftKey ? (others.filter(f => !after(f)).at(-1) || others.at(-1))
        : (others.find(after) || others[0]);
    if (to) to.focus();
})"""

# the layer's own stops, in order, and where focus is among them (-1: off it)
STOPS = """(layer) => { window.__stops = _tabStops(document.querySelector(layer), null);
    return __stops.map(s => s.id || s.className || s.textContent.trim()); }"""
AT = "() => __stops.indexOf(document.activeElement)"


@pytest.fixture(scope="module", params=["chromium", "webkit"])
def browser(request):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            # ".webkit.launch(" is what CI looks for to install WebKit
            engine = (
                p.webkit.launch() if request.param == "webkit" else p.chromium.launch()
            )
        except Exception as exc:  # the browser is not installed here
            pytest.skip(f"playwright's {request.param} is not available: {exc}")
        yield engine
        engine.close()


def _layer(browser, which):
    page = _open_raw(browser, 1280, 800)
    if which != "splash":
        status = {
            "authenticated": False,
            "setup_needed": which == "setup",
            "multi_user": False,
            "company_name": "Cedar Bend Bakery",
        }
        page.route(
            "**/api/auth/status",
            lambda r: r.fulfill(
                content_type="application/json", body=json.dumps(status)
            ),
        )
    page.goto(f"{ORIGIN}/")
    page.wait_for_function(
        "() => !document.getElementById('splash-whatsnew').hidden"
        " && !document.getElementById('splash-terms').hidden"
    )
    if which != "splash":
        page.wait_for_selector("#auth-overlay #auth-submit")
        return page, "#auth-overlay"
    return page, "#splash"


@pytest.mark.parametrize("which", ["setup", "login", "splash"])
def test_tab_never_leaves_the_layer(browser, which):
    page, layer = _layer(browser, which)
    try:
        page.evaluate(SKIPS)
        stops = page.evaluate(STOPS, layer)
        assert len(stops) >= 2, stops
        # focus given to the covered search box, by anything, goes back
        page.evaluate("() => document.getElementById('global-search').focus()")
        assert page.evaluate(AT) >= 0
        for key in ("Tab", "Shift+Tab"):
            seen = set()
            for _ in range(2 * len(stops)):
                page.keyboard.press(key)
                at = page.evaluate(AT)
                assert at >= 0, (key, page.evaluate("document.activeElement.id"))
                seen.add(at)
            if which == "splash":  # no field on it: every stop is reached
                assert seen == set(range(len(stops))), key
        assert page.input_value("#global-search") == ""
    finally:
        page.close()


def test_shift_tab_from_your_name_stays_on_setup(browser):
    page, layer = _layer(browser, "setup")
    try:
        page.evaluate(SKIPS)
        page.evaluate(STOPS, layer)
        page.focus("#operator_name")
        at = page.evaluate(AT)
        page.keyboard.press("Shift+Tab")
        assert page.evaluate(AT) == at - 1
        page.keyboard.type("x")
        assert page.input_value("#global-search") == ""
    finally:
        page.close()


def test_sign_in_over_an_open_dialog_is_walked_in_order(browser):
    """The dialog under sign-in takes the Tab key first; focus still goes on
    to sign-in's next stop, and reaches every one."""
    page, layer = _layer(browser, "login")
    try:
        page.evaluate("() => openModal('Note', '<input id=\"under\"><input>')")
        page.evaluate("() => new Promise(done => setTimeout(done, 50))")
        stops = page.evaluate(STOPS, layer)
        page.evaluate("() => __stops[0].focus()")
        for key, step in (("Tab", 1), ("Shift+Tab", -1)):
            at = page.evaluate(AT)
            for _ in range(len(stops) + 1):
                page.keyboard.press(key)
                at = (at + step) % len(stops)
                assert page.evaluate(AT) == at, key
    finally:
        page.close()
