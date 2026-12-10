"""The installed app's top bar, in playwright's Chromium on the bakery's
books of tests/test_theme_contrast.py.

iOS 26 fades and blurs a band at the top of an installed app that reaches
below the status bar, so css/pwa.css draws the top bar opaque and sticky,
under max(safe-area-inset-top, 20px) + 28px of the sidebar's navy (or the
dark theme's own dark), and only when the page runs as an installed app
on an iPhone or iPad (html.pwa-ios, set by js/pwa.js before the first
paint). Chromium has no installed mode here, so the page is told it is one
the way Safari on an iPad does (navigator.standalone, and touch points on a
desktop user agent), and the notch is the DevTools safe-area override. A
browser tab, with or without that notch, must be as it was, and so must an
app installed from Chrome or Edge (display-mode: standalone alone).

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    ORIGIN,
    SERVED,
    _served_by,
    browser_fixture,
    company_fixture,
    new_page,
    settle,
)

STANDALONE = (
    "Object.defineProperty(Navigator.prototype, 'standalone', { get: () => true });"
    "Object.defineProperty(Navigator.prototype, 'maxTouchPoints', { get: () => 5 });"
)
# Chrome or Edge's installed app: display-mode: standalone, and no
# navigator.standalone (Safari's alone).
CHROME_APP = """(() => {
  const real = window.matchMedia.bind(window);
  window.matchMedia = (q) => q === '(display-mode: standalone)'
    ? { matches: true, media: q, onchange: null,
        addListener() {}, removeListener() {},
        addEventListener() {}, removeEventListener() {} }
    : real(q);
})();"""
TAB_LIGHT = "#e8edf2"  # style.css #topbar's top stop
LIGHT_BAND = ("#003366", "rgb(0, 51, 102)")  # style.css --qb-navy = theme-color
DARK_BAND = ("#2a2e38", "rgb(42, 46, 56)")  # dark.css's top bar, its top stop

MEASURE = """() => {
  const css = (el) => getComputedStyle(el);
  const bar = document.getElementById('topbar');
  const chain = [];
  for (let el = bar; el; el = el.parentElement) chain.push(el);
  const kids = [...bar.querySelectorAll('*')];
  const first = [...bar.querySelectorAll('button, a, input')]
    .filter((b) => b.getClientRects().length)[0];
  const box = bar.getBoundingClientRect();
  return {
    standalone: document.documentElement.classList.contains('pwa-standalone'),
    ios: document.documentElement.classList.contains('pwa-ios'),
    position: css(bar).position,
    height: box.height,
    top: box.top,
    firstTop: first.getBoundingClientRect().top,
    barBg: css(bar).backgroundImage,
    band: css(document.documentElement).getPropertyValue('--pwa-band').trim(),
    htmlBg: css(document.documentElement).backgroundColor,
    bodyPad: [css(document.body).paddingLeft, css(document.body).paddingRight,
              css(document.body).paddingTop, css(document.body).paddingBottom],
    bodyHeight: document.body.getBoundingClientRect().height,
    viewport: innerHeight,
    status: { pad: css(document.getElementById('statusbar')).paddingBottom,
              bottom: document.getElementById('statusbar').getBoundingClientRect().bottom },
    translucent: chain.concat(kids).filter((el) => {
      const c = css(el);
      return c.opacity !== '1' || c.filter !== 'none'
        || (c.backdropFilter && c.backdropFilter !== 'none');
    }).filter((el) => !(el.matches && el.matches('#topbar .tb-btn:disabled, #topbar [hidden]')
        || el.closest('[hidden]') || css(el).display === 'none'))
      .map((el) => el.tagName + (el.id ? '#' + el.id : '') + '.' + el.className),
    theme: document.querySelector('meta[name="theme-color"]').content,
    viewportMeta: document.querySelector('meta[name="viewport"]').content,
  };
}"""


def _open(
    browser,
    client,
    standalone,
    insets=None,
    dark=False,
    size=(393, 852),
    chrome_app=False,
):
    handled = []
    page = new_page(browser, viewport={"width": size[0], "height": size[1]})
    if standalone:
        page.add_init_script(STANDALONE)
    if chrome_app:
        page.add_init_script(CHROME_APP)
    if dark:
        page.add_init_script("localStorage.setItem('slowbooks-theme', 'dark')")
    page.route("**/*", _served_by(client, handled, SERVED))
    if insets:
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setSafeAreaInsetsOverride", {"insets": insets})
    page.goto(f"{ORIGIN}/")
    page.wait_for_function("window.App && document.readyState === 'complete'")
    page.evaluate(
        "() => { const s = document.getElementById('splash'); if (s) s.classList.add('hidden'); }"
    )
    settle(page, handled)
    return page


def _measure(page):
    return page.evaluate(MEASURE)


def test_a_browser_tab_is_not_marked_and_keeps_the_stock_top_bar(browser, company):
    page = _open(browser, company, standalone=False)
    try:
        m = _measure(page)
        assert m["standalone"] is False and m["ios"] is False
        assert m["position"] != "sticky"
        assert m["height"] == 40  # --topbar-height
        assert m["top"] == 0
        assert m["bodyPad"] == ["0px", "0px", "0px", "0px"]
        assert m["status"]["pad"] == "0px"
        assert "linear-gradient" in m["barBg"]
        # the stock bar, not one with a band above it
        assert "rgb(0, 51, 102)" not in m["barBg"]
        # the browser's bar is the top bar's color, not the sidebar's navy
        assert m["theme"] == TAB_LIGHT
    finally:
        page.close()


def test_a_browser_tab_in_the_dark_theme_gets_the_dark_bars_color(browser, company):
    page = _open(browser, company, standalone=False, dark=True)
    try:
        m = _measure(page)
        assert m["standalone"] is False
        assert m["theme"] == DARK_BAND[0]
    finally:
        page.close()


def test_an_app_installed_from_chrome_keeps_the_stock_top_bar(browser, company):
    """display-mode: standalone without Safari's navigator.standalone: a
    computer's or an Android phone's installed app has no iOS status bar to
    draw under, so no band and no taller bar."""
    page = _open(
        browser,
        company,
        standalone=False,
        chrome_app=True,
        insets={"top": 24, "bottom": 0, "left": 0, "right": 0},
    )
    try:
        m = _measure(page)
        assert m["standalone"] is True and m["ios"] is False
        assert m["band"] == ""
        assert m["position"] != "sticky"
        assert m["height"] == 40
        assert m["status"]["pad"] == "0px"
        assert "rgb(0, 51, 102)" not in m["barBg"]
        assert m["theme"] == TAB_LIGHT
    finally:
        page.close()


def test_a_browser_tab_on_a_notched_phone_is_kept_out_from_under_the_notch(
    browser, company
):
    """viewport-fit=cover draws the page to the screen's edges; the sides are
    padded by the notch, the top and bottom are as they were."""
    page = _open(
        browser,
        company,
        standalone=False,
        insets={"top": 0, "bottom": 0, "left": 47, "right": 47},
        size=(852, 393),
    )
    try:
        m = _measure(page)
        assert m["standalone"] is False
        assert m["bodyPad"] == ["47px", "47px", "0px", "0px"]
        assert m["position"] != "sticky" and m["height"] == 40
        assert "viewport-fit=cover" in m["viewportMeta"]
    finally:
        page.close()


def test_the_installed_app_has_an_opaque_sticky_bar_below_the_status_bar(
    browser, company
):
    page = _open(
        browser,
        company,
        standalone=True,
        insets={"top": 59, "bottom": 34, "left": 0, "right": 0},
    )
    try:
        m = _measure(page)
        assert m["standalone"] is True and m["ios"] is True
        assert m["position"] == "sticky"
        assert m["top"] == 0
        band = 59 + 28  # max(inset, 20px) + 28px
        assert m["height"] >= 40 + band
        assert m["firstTop"] >= band, "the buttons start below the band"
        assert (m["band"], m["htmlBg"]) == LIGHT_BAND
        assert m["theme"] == "#003366"
        # opaque: a gradient of solid stops, nothing transparent in it
        assert "linear-gradient" in m["barBg"]
        assert "rgba" not in m["barBg"] and "transparent" not in m["barBg"]
        assert m["translucent"] == [], m["translucent"]
        # the bottom bar pads the home indicator and the page is the whole screen
        assert m["status"]["pad"] == "34px"
        assert m["status"]["bottom"] == pytest.approx(m["viewport"], abs=1)
        assert m["bodyPad"][2:] == ["0px", "0px"]
        assert m["bodyHeight"] == pytest.approx(m["viewport"], abs=1)
    finally:
        page.close()


def test_the_installed_app_keeps_the_20px_floor_without_a_notch(browser, company):
    page = _open(browser, company, standalone=True)
    try:
        m = _measure(page)
        assert m["standalone"] is True and m["position"] == "sticky"
        assert m["firstTop"] >= 20 + 28
        assert m["translucent"] == []
    finally:
        page.close()


def test_the_installed_app_in_the_dark_theme_is_one_solid_dark(browser, company):
    page = _open(
        browser,
        company,
        standalone=True,
        dark=True,
        insets={"top": 59, "bottom": 34, "left": 0, "right": 0},
    )
    try:
        m = _measure(page)
        assert (m["band"], m["htmlBg"]) == DARK_BAND
        assert m["theme"] == "#2a2e38"
        assert m["position"] == "sticky" and m["translucent"] == []
        assert "rgba" not in m["barBg"]
    finally:
        page.close()


def test_the_installed_app_in_landscape_pads_the_sides_and_bleeds_the_bars(
    browser, company
):
    page = _open(
        browser,
        company,
        standalone=True,
        insets={"top": 0, "bottom": 21, "left": 47, "right": 47},
        size=(852, 393),
    )
    try:
        m = _measure(page)
        assert m["bodyPad"][:2] == ["47px", "47px"]
        assert m["position"] == "sticky" and m["translucent"] == []
        full = page.evaluate(
            "() => { const r = document.getElementById('topbar').getBoundingClientRect();"
            " return [r.left, r.right, innerWidth]; }"
        )
        assert full[0] == 0 and full[1] == full[2], full
    finally:
        page.close()


@pytest.mark.parametrize("width", [360, 393])
def test_the_installed_app_on_a_phone_fits_the_bar_and_starts_with_the_sidebar_hidden(
    browser, company, width
):
    """The phone-width rules (the sidebar starts hidden, the bar's controls
    fit a 360px window) hold under the installed app's taller, padded bar."""
    from tests.test_browser_text_size import (
        LONG_COMPANY,
        LONG_NAME,
        _check_bar,
        _signed_in_as,
    )

    handled = []
    page = new_page(browser, viewport={"width": width, "height": 800})
    page.add_init_script(STANDALONE)
    page.route("**/*", _signed_in_as(company, handled, SERVED, LONG_NAME))
    page.goto(f"{ORIGIN}/")
    page.wait_for_function("window.App && document.readyState === 'complete'")
    page.evaluate(
        "() => { const s = document.getElementById('splash'); if (s) s.classList.add('hidden'); }"
    )
    settle(page, handled)
    try:
        page.evaluate(
            "(n) => { document.getElementById('topbar-company').textContent = n; }",
            LONG_COMPANY,
        )
        page.wait_for_function("() => !!document.getElementById('user-chip')")
        page.evaluate("() => new Promise((done) => requestAnimationFrame(done))")
        m = _measure(page)
        assert m["standalone"] is True and m["position"] == "sticky"
        _check_bar(page, ("installed phone", width))
        assert page.locator("#sidebar-toggle").is_visible()
        assert not page.locator("#sidebar").is_visible()
        page.click("#sidebar-toggle")
        assert page.locator("#sidebar").is_visible()
    finally:
        page.close()
