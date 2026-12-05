"""The pickers on the sign-in and setup screens, in a browser.

The sign-in and setup screen (app/static/js/auth.js) is a full-window
layer over everything. A type-ahead list (combobox.js) lives on <body>,
fixed to the window; it opened at its own stylesheet layer, behind that
screen, so a picker there showed its arrow and took typing but a click
showed no list. The setup screen's Legal entity, a short list of kinds,
was taken for a payee picker by its id ("entity") and had that fault on
every install; the sign-in screen's Who is signing in? and Company had it
once they listed 15 or more, and so did the administrator picker under
Forgot your password?. Now Legal entity stays the system's own
dropdown, and a type-ahead list opens one layer above the screen its box
is on. The page is the real one (tests/test_browser_ui.py's fixtures).
"""

import json

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_ui import _open_raw, ORIGIN  # noqa: E402
from tests.test_browser_ui import browser  # noqa: E402,F401

USERS = [f"user{n:02d}" for n in range(1, 21)]
COMPANIES = [
    {"file": f"company{n:02d}.db", "name": f"Company {n:02d}", "current": n == 1}
    for n in range(1, 21)
]

# The middle of an option, and whether the element drawn there is in the
# type-ahead's list: a list behind the screen gives the screen instead.
ON_TOP = """(id) => { const li = document.getElementById(id);
    const r = li.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!hit && li.contains(hit) && !!hit.closest('.cbx-popup'); }"""
OPEN_LIST = (
    "() => { const p = document.querySelector('.cbx-popup'); return !!p && !p.hidden; }"
)


def _auth_page(browser, status, init_script=None):  # noqa: F811
    page = _open_raw(browser, 1280, 800)
    if init_script:
        page.add_init_script(init_script)
    page.route(
        "**/api/auth/status",
        lambda r: r.fulfill(content_type="application/json", body=json.dumps(status)),
    )
    page.goto(f"{ORIGIN}/")
    page.wait_for_selector("#auth-overlay #auth-form")
    return page


def _sign_in(browser):  # noqa: F811
    return _auth_page(
        browser,
        {
            "authenticated": False,
            "setup_needed": False,
            "multi_user": True,
            "usernames": USERS,
            "companies": COMPANIES,
            "company_name": "Company 01",
        },
    )


def test_a_long_user_list_opens_on_top_of_the_sign_in_screen(browser):  # noqa: F811
    page = _sign_in(browser)
    try:
        page.wait_for_selector("#auth-overlay #auth-username-box")
        page.click("#auth-username-box")
        page.wait_for_function(OPEN_LIST)
        assert page.evaluate(ON_TOP, "cbx-opt-0"), "the list is drawn behind the screen"
        # a click on a name chooses it (Playwright clicks only what is on top)
        page.click("#cbx-opt-2")
        assert (
            page.evaluate("() => document.getElementById('auth-username').value")
            == USERS[2]
        )
        assert page.input_value("#auth-username-box") == USERS[2]
        assert not page.evaluate(OPEN_LIST)
        assert (
            page.evaluate("() => document.querySelector('.cbx-popup').style.zIndex")
            == ""
        )
        # the keyboard works as before: Down opens, Down moves, Enter takes
        page.focus("#auth-username-box")
        page.keyboard.press("ArrowDown")
        page.wait_for_function(OPEN_LIST)
        assert page.evaluate(ON_TOP, "cbx-opt-0")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        assert (
            page.evaluate("() => document.getElementById('auth-username').value")
            == USERS[3]
        )
        assert not page.evaluate(OPEN_LIST)
        # and a press outside closes it
        page.click("#auth-username-box")
        page.wait_for_function(OPEN_LIST)
        page.mouse.click(5, 5)
        assert not page.evaluate(OPEN_LIST)
    finally:
        page.close()


def test_a_long_company_list_opens_on_top_and_a_click_chooses(browser):  # noqa: F811
    page = _sign_in(browser)
    try:
        page.route(
            "**/api/auth/company",
            lambda r: r.fulfill(json={"status": "ok", "authenticated": False}),
        )
        page.wait_for_selector("#auth-overlay #auth-company-box")
        page.click("#auth-company-box")
        page.wait_for_function(OPEN_LIST)
        assert page.evaluate(ON_TOP, "cbx-opt-0"), "the list is drawn behind the screen"
        with page.expect_request("**/api/auth/company") as sent:
            page.click("#cbx-opt-4")
        assert sent.value.post_data_json["file"] == COMPANIES[4]["file"]
    finally:
        page.close()


def test_setup_legal_entity_is_the_systems_own_dropdown(browser):  # noqa: F811
    page = _auth_page(
        browser,
        {"authenticated": False, "setup_needed": True, "multi_user": False},
    )
    try:
        page.wait_for_selector("#auth-overlay #entity_choice")
        page.click("#entity_choice")
        shape = page.evaluate(
            """() => { const s = document.getElementById('entity_choice');
                return { tag: s.tagName, wrapped: !!s.closest('.cbx'),
                         box: !!document.getElementById('entity_choice-box'),
                         hidden: s.getAttribute('aria-hidden'),
                         visible: s.offsetParent !== null }; }"""
        )
        assert shape == {
            "tag": "SELECT",
            "wrapped": False,
            "box": False,
            "hidden": None,
            "visible": True,
        }
        page.keyboard.press("Escape")
        page.select_option("#entity_choice", "s_corp")
        assert page.input_value("#entity_choice") == "s_corp"
    finally:
        page.close()


ADMINS = [f"admin{n:02d}" for n in range(1, 21)]

# The launcher's bridge, as tests/test_browser_forgot_password.py stubs it:
# it names the administrators whose password can be set.
BRIDGE = """(admins) => {
    window.pywebview = { api: {
        reset_admins: () => Promise.resolve({ success: true, admins: admins,
                                              multi_user: true }),
        reset_admin_password: (user) => Promise.resolve({ success: true,
                                              username: user, multi_user: true }),
    } };
}"""


def test_a_long_administrator_list_opens_on_top_of_the_reset_screen(
    browser,  # noqa: F811
):
    page = _auth_page(
        browser,
        {
            "authenticated": False,
            "setup_needed": False,
            "multi_user": True,
            "usernames": ADMINS,
            "company_name": "Company 01",
            "desktop": True,
            "forgot": {
                "kind": "recovery_reset",
                "message": "Set a new password.",
                "elsewhere": "Open the company in the app.",
            },
        },
        init_script=f"({BRIDGE})({json.dumps(ADMINS)})",
    )
    try:
        page.wait_for_selector("#auth-reset-open")
        page.click("#auth-reset-open")
        page.wait_for_selector("#auth-overlay #auth-reset-user-box")
        page.click("#auth-reset-user-box")
        page.wait_for_function(OPEN_LIST)
        assert page.evaluate(ON_TOP, "cbx-opt-0"), "the list is drawn behind the screen"
        page.click("#cbx-opt-5")
        assert (
            page.evaluate("() => document.getElementById('auth-reset-user').value")
            == ADMINS[5]
        )
        assert not page.evaluate(OPEN_LIST)
    finally:
        page.close()
