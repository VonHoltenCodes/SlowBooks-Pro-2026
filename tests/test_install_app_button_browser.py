"""The Install app entry in Settings, run in playwright's Chromium: the fake
beforeinstallprompt, the iPhone steps, an installed app and the desktop
window. Skipped, as one module, where playwright or its Chromium is not
installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_theme_contrast import (  # noqa: E402
    ORIGIN,
    SERVED,
    _served_by,
    new_page,
    browser_fixture,  # noqa: F401
    company_fixture,  # noqa: F401
    settle,
)

# http://slowbooks.test is not a secure context, so the tests that need one
# make it one with an init script before the page loads.
SECURE = "Object.defineProperty(window, 'isSecureContext', { value: true });"

# A fake beforeinstallprompt: cancelable, with a prompt() that counts presses
# and a userChoice that resolves 'accepted'. Returns e.defaultPrevented, so a
# browser that listened says True and one that did not (the desktop window)
# says False.
FIRE = (
    "() => { const e = new Event('beforeinstallprompt', { cancelable: true });"
    " window.__asked = 0;"
    " e.prompt = () => { window.__asked++; return Promise.resolve(); };"
    " e.userChoice = Promise.resolve({ outcome: 'accepted' });"
    " window.dispatchEvent(e);"
    " return e.defaultPrevented; }"
)
# The same event fired from an init script on DOMContentLoaded: pwa.js loads
# in <head> and registers its listener before DOMContentLoaded, so this is the
# event that arrives before Settings is open.
FIRE_ON_LOAD = "document.addEventListener('DOMContentLoaded', " + FIRE + ");"

# The installed-app stub from test_install_as_app_browser.py: matchMedia that
# reports display-mode standalone, so SlowBooksInstall.state() says 'none'.
CHROME_APP = (
    "window.matchMedia = (query) => {"
    " return { matches: query === '(display-mode: standalone)',"
    " addEventListener() {}, removeEventListener() {} }; };"
)

IOS_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"
    " AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0"
    " Mobile/15E148 Safari/604.1"
)
IOS_UA_JS = (
    "Object.defineProperty(navigator, 'userAgent', { get: () => '" + IOS_UA + "' });"
)

# Chrome on iOS (CriOS): an iPhone, but not Safari, so no Add to Home Screen
# steps and no install button either.
CRIOS_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"
    " AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/126.0"
    " Mobile/15E148 Safari/604.1"
)
CRIOS_UA_JS = (
    "Object.defineProperty(navigator, 'userAgent', { get: () => '" + CRIOS_UA + "' });"
)

DESKTOP = "window.pywebview = {};"

VISIBILITY = (
    "() => { const s = document.getElementById('settings-install-app');"
    " return { shown: !!s && s.getClientRects().length > 0,"
    " ask: !!document.getElementById('install-app-prompt')"
    " && document.getElementById('install-app-prompt').getClientRects().length > 0,"
    " steps: !!document.getElementById('install-app-ios')"
    " && document.getElementById('install-app-ios').getClientRects().length > 0 }; }"
)


def _open_settings(browser, company, init_script):
    """_open_at's steps (the new page, the routes, the goto) with one more
    step first: the init script, before navigating. The origin
    http://slowbooks.test is not a secure context, so the tests that need one
    make it one here."""
    handled = []
    page = new_page(browser, viewport={"width": 1280, "height": 800}, bypass_csp=True)
    if init_script:
        page.add_init_script(init_script)
    page.route("**/*", _served_by(company, handled, SERVED))
    page.goto(f"{ORIGIN}/#/settings")
    page.wait_for_function("window.App && document.readyState === 'complete'")
    page.evaluate(
        "() => { const s = document.getElementById('splash'); "
        "if (s) s.classList.add('hidden'); }"
    )
    page._sb_handled = handled
    _settle(page)
    return page


def _settle(page):
    """A moment in which the page asks for nothing more."""
    settle(page, page._sb_handled)


def test_a_plain_browser_tab_shows_no_install_entry(browser, company, books):
    page = _open_settings(browser, company, SECURE)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        state = page.evaluate(VISIBILITY)
        assert state["shown"] is False
    finally:
        page.close()


def test_chrome_shows_the_button_when_the_browser_fires_the_event(
    browser, company, books
):
    page = _open_settings(browser, company, SECURE)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        assert page.evaluate(FIRE) is True
        _settle(page)
        state = page.evaluate(VISIBILITY)
        assert state["shown"] is True
        assert state["ask"] is True
        assert state["steps"] is False
        page.click("#install-app-btn")
        _settle(page)
        assert page.evaluate("window.__asked") == 1
        state = page.evaluate(VISIBILITY)
        assert state["shown"] is False
    finally:
        page.close()


def test_the_event_before_settings_opens_is_kept(browser, company, books):
    page = _open_settings(browser, company, SECURE + "\n" + FIRE_ON_LOAD)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        state = page.evaluate(VISIBILITY)
        assert state["shown"] is True
        assert state["ask"] is True
    finally:
        page.close()


def test_the_appinstalled_event_hides_it(browser, company, books):
    page = _open_settings(browser, company, SECURE)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        assert page.evaluate(FIRE) is True
        _settle(page)
        assert page.evaluate(VISIBILITY)["shown"] is True
        page.evaluate("() => window.dispatchEvent(new Event('appinstalled'))")
        _settle(page)
        assert page.evaluate(VISIBILITY)["shown"] is False
    finally:
        page.close()


def test_an_installed_app_shows_nothing(browser, company, books):
    page = _open_settings(browser, company, SECURE + "\n" + CHROME_APP)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        assert page.evaluate(FIRE) is True
        _settle(page)
        assert page.evaluate(VISIBILITY)["shown"] is False
    finally:
        page.close()


def test_safari_on_an_iphone_shows_the_steps_not_the_button(browser, company, books):
    page = _open_settings(browser, company, SECURE + "\n" + IOS_UA_JS)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        state = page.evaluate(VISIBILITY)
        assert state["shown"] is True
        assert state["ask"] is False
        assert state["steps"] is True
        steps = page.text_content("#install-app-ios")
        assert "Tap Share, then View More, then Add to Home Screen." in steps
    finally:
        page.close()


def test_chrome_on_an_iphone_is_not_told_the_safari_steps(browser, company, books):
    page = _open_settings(browser, company, SECURE + "\n" + CRIOS_UA_JS)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        assert page.evaluate(VISIBILITY)["shown"] is False
    finally:
        page.close()


def test_the_desktop_window_shows_nothing(browser, company, books):
    page = _open_settings(browser, company, SECURE + "\n" + DESKTOP)
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        page.evaluate(FIRE)
        _settle(page)
        assert page.evaluate(VISIBILITY)["shown"] is False
    finally:
        page.close()


def test_an_install_prompt_on_plain_http_shows_nothing(browser, company, books):
    page = _open_settings(browser, company, "")
    try:
        page.click("#settings-tab-preferences")
        _settle(page)
        page.evaluate(FIRE)
        _settle(page)
        assert page.evaluate(VISIBILITY)["shown"] is False
    finally:
        page.close()
