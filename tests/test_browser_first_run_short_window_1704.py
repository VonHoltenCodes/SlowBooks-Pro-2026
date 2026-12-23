"""The first-run screens in a short window (#1704), in a real browser.

On a 1080p laptop at 125% scaling the splash's "I understand" and Setup's
"Set up & continue" were below the window's bottom edge. What each screen
says now scrolls inside its own box, with the button under it always in
view, for the mouse and for the keyboard.
"""

import json

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_ui import ORIGIN, _open_raw, browser  # noqa: E402,F401

# 1280x600; then a 1920x1080 screen at 200% and a 1366x768 one at 150%, less
# the taskbar and the window's title bar
SIZES = [(1280, 600), (960, 460), (910, 430)]

# The button whole in the window and on top there; the box around it inside
# the window; and the part that scrolls, with its last line reached.
STATE = """([button, box, scroller]) => {
    const rect = el => { const r = el.getBoundingClientRect();
        return [r.left, r.top, r.right, r.bottom]; };
    const inside = r => r[0] >= 0 && r[1] >= 0 && r[2] <= innerWidth && r[3] <= innerHeight;
    const b = document.querySelector(button), s = document.querySelector(scroller);
    const r = rect(b);
    const hit = document.elementFromPoint((r[0] + r[2]) / 2, (r[1] + r[3]) / 2);
    const last = s.lastElementChild.getBoundingClientRect();
    const view = s.getBoundingClientRect();
    return { button: inside(r), onTop: hit === b, box: inside(rect(document.querySelector(box))),
             scrolls: s.scrollHeight > s.clientHeight + 1, top: s.scrollTop,
             lastInView: last.bottom <= view.bottom + 1, clear: view.bottom <= r[1],
             focused: document.activeElement === b }; }"""

SPLASH = ["#splash-dismiss", ".splash-box", ".splash-scroll"]
SETUP = ["#auth-submit", "#auth-form", "#auth-setup-fields"]


def _in_view(page, which):
    got = page.evaluate(STATE, which)
    assert got["button"] and got["onTop"] and got["box"] and got["clear"], got
    return got


def _wheel_to_the_end(page, which):
    """Turn the wheel over the heading until the last line is in view: the
    screen scrolls in its own box, and the button does not move."""
    x, y = page.evaluate(
        """(s) => { const r = document.querySelector(s).getBoundingClientRect();
            return [r.left + r.width / 2, r.top + 8]; }""",
        which[2],
    )
    page.mouse.move(x, y)
    page.mouse.wheel(0, 5000)
    page.wait_for_function(f"(w) => ({STATE})(w).lastInView", arg=which)
    assert _in_view(page, which)["top"] > 0


def _splash(browser, width, height):  # noqa: F811
    page = _open_raw(browser, width, height)
    page.goto(f"{ORIGIN}/")
    page.wait_for_function(
        "() => !document.getElementById('splash-whatsnew').hidden"
        " && !document.getElementById('splash-terms').hidden"
    )
    return page


def _setup(browser, width, height):  # noqa: F811
    page = _open_raw(browser, width, height)
    status = {
        "authenticated": False,
        "setup_needed": True,
        "multi_user": False,
        "desktop": True,
        "company_name": "Cedar Bend Bakery",
    }
    page.route(
        "**/api/auth/status",
        lambda r: r.fulfill(content_type="application/json", body=json.dumps(status)),
    )
    page.goto(f"{ORIGIN}/")
    page.wait_for_selector("#auth-overlay #auth-setup-fields")
    return page


@pytest.mark.parametrize("width, height", SIZES)
def test_the_splash_button_is_in_view(browser, width, height):  # noqa: F811
    page = _splash(browser, width, height)
    try:
        got = _in_view(page, SPLASH)
        assert got["scrolls"] and got["top"] == 0, got
        assert page.inner_text("#splash-dismiss") == "I understand"
        _wheel_to_the_end(page, SPLASH)
        page.click("#splash-dismiss")
        assert not page.is_visible("#splash")
    finally:
        page.close()


def test_the_keyboard_scrolls_the_splash(browser):  # noqa: F811
    """The text is a tab stop with a name, so the Page and arrow keys move
    it: with a link inside it, the web view gives it none by itself."""
    page = _splash(browser, 1280, 600)
    try:
        box = page.locator(".splash-scroll")
        assert box.get_attribute("role") == "region"
        assert box.get_attribute("aria-label") == "About SlowBooks Pro"
        box.focus()
        assert box.evaluate("e => document.activeElement === e && e.scrollTop") == 0
        page.keyboard.press("End")
        page.wait_for_function(
            "() => { const e = document.querySelector('.splash-scroll');"
            " return e.scrollTop > 0"
            " && e.scrollTop + e.clientHeight >= e.scrollHeight - 1; }"
        )
    finally:
        page.close()


def test_the_keyboard_reaches_the_splash_button(browser):  # noqa: F811
    page = _splash(browser, 1280, 600)
    try:
        page.focus("#splash-support-link")  # the last stop before it
        page.keyboard.press("Tab")
        assert _in_view(page, SPLASH)["focused"]
        page.keyboard.press("Enter")
        assert not page.is_visible("#splash")
    finally:
        page.close()


def test_tab_stays_on_the_splash_while_it_is_up(browser):  # noqa: F811
    """The splash covers the page, so Tab goes round the splash's own stops
    and never on to a control behind it; once it is shut, Tab is the page's
    again. The scroll box's ring is drawn inside it, where the frame cannot
    cut its sides off (PM1-3, the 2.33.3 gate)."""
    page = _splash(browser, 1280, 600)
    try:
        inside = (
            "() => document.getElementById('splash')"
            ".contains(document.activeElement)"
        )
        on_box = (
            "() => document.activeElement === document.querySelector('.splash-scroll')"
        )
        page.focus("#splash-dismiss")  # the last stop
        page.keyboard.press("Tab")
        assert page.evaluate(on_box)  # round to the first
        assert (
            page.evaluate(
                "() => getComputedStyle(document.activeElement).outlineOffset"
            )
            == "-3px"
        )
        # and it has no halo: outside the ring, the frame cut its sides and
        # left two white bands above and below (PM2-2, the 2.33.3 gate)
        assert (
            page.evaluate("() => getComputedStyle(document.activeElement).boxShadow")
            == "none"
        )
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("() => document.activeElement.id") == "splash-dismiss"
        # from the page itself, Tab lands on the splash, either way round
        page.evaluate("() => document.activeElement.blur()")
        page.keyboard.press("Tab")
        assert page.evaluate(on_box)
        page.evaluate("() => document.activeElement.blur()")
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("() => document.activeElement.id") == "splash-dismiss"
        # every stop on the way round is the splash's own
        for _ in range(8):
            page.keyboard.press("Tab")
            assert page.evaluate(inside)
        page.click("#splash-dismiss")
        assert not page.is_visible("#splash")
        page.keyboard.press("Tab")
        assert not page.evaluate(inside)
    finally:
        page.close()


def test_setup_over_the_splash_keeps_its_own_tab(browser):  # noqa: F811
    """First-run Setup opens over the splash; Tab walks Setup's fields then,
    and never drops to the splash underneath: not from its last control
    either, where six Tabs never got (2.33.3 round 2, P2-1)."""
    page = _setup(browser, 1280, 600)
    try:
        assert page.evaluate(
            "() => !document.getElementById('splash').classList.contains('hidden')"
        ), "the splash is up under Setup, which is the case this guards"
        on_setup = (
            "() => document.getElementById('auth-overlay')"
            ".contains(document.activeElement)"
        )
        seen = []
        for _ in range(30):  # more than twice round
            page.keyboard.press("Tab")
            assert page.evaluate(on_setup)
            seen.append(page.evaluate("() => document.activeElement.id"))
        assert seen.count("auth-submit") >= 2, seen  # it went round
        # the stop after the last is the first, and back again
        page.focus("#auth-submit")
        page.keyboard.press("Tab")
        first = page.evaluate("() => document.activeElement.id")
        assert page.evaluate(on_setup) and first != "auth-submit"
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("() => document.activeElement.id") == "auth-submit"
        # from nowhere, Tab lands on Setup, not on what it covers
        page.evaluate("() => document.activeElement.blur()")
        page.keyboard.press("Tab")
        assert page.evaluate(on_setup)
    finally:
        page.close()


@pytest.mark.parametrize("width, height", SIZES)
def test_the_setup_button_is_in_view(browser, width, height):  # noqa: F811
    page = _setup(browser, width, height)
    try:
        assert _in_view(page, SETUP)["scrolls"]
        _wheel_to_the_end(page, SETUP)
    finally:
        page.close()


def test_the_keyboard_walks_setup_with_each_field_in_view(browser):  # noqa: F811
    page = _setup(browser, 1280, 600)
    try:
        page.focus("#operator_name")
        for _ in range(30):
            _in_view(page, SETUP)
            where = page.evaluate("""() => { const a = document.activeElement;
                const r = a.getBoundingClientRect();
                const v = document.getElementById('auth-setup-fields').getBoundingClientRect();
                return { id: a.id, seen: a.id === 'auth-submit'
                         || (r.top >= v.top - 1 && r.bottom <= v.bottom + 1) }; }""")
            assert where["seen"], where
            if where["id"] == "auth-submit":
                break
            page.keyboard.press("Tab")
        assert where["id"] == "auth-submit"
        # what is wrong is said beside the button, in view
        page.fill("#operator_name", "Rosa Lindqvist")
        page.fill("#operator_email", "rosa@cedarbend.test")
        for field, letters in (("password", "a" * 9), ("password-confirm", "b" * 9)):
            page.fill(f"#auth-{field}", letters)
        page.click("#auth-submit")
        page.wait_for_function(
            """() => { const e = document.getElementById('auth-error');
                return e.textContent.includes('do not match')
                    && e.getBoundingClientRect().bottom <= innerHeight; }"""
        )
    finally:
        page.close()


def test_the_recovery_key_that_follows_setup_keeps_its_button(browser):  # noqa: F811
    """It takes the setup form's place, in the same box."""
    page = _setup(browser, 960, 360)
    try:
        page.route(
            "**/api/auth/setup",
            lambda r: r.fulfill(json={"recovery_key": "EXAMPLE-ONLY"}),
        )
        page.fill("#operator_name", "Rosa Lindqvist")
        page.fill("#operator_email", "rosa@cedarbend.test")
        for field in ("password", "password-confirm"):
            page.fill(f"#auth-{field}", "a" * 9)
        page.click("#auth-submit")
        page.wait_for_selector("#auth-kept-key")
        page.click("#auth-copy-key")
        page.click("#auth-kept-key", no_wait_after=True)
    finally:
        page.close()


def test_a_tall_window_shows_the_whole_setup_and_splash(browser):  # noqa: F811
    for opened, which in ((_splash, SPLASH), (_setup, SETUP)):
        page = opened(browser, 1280, 1400)
        try:
            got = _in_view(page, which)
            assert not got["scrolls"] and got["lastInView"], got
        finally:
            page.close()
