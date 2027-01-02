"""The firm profile's screens in a real browser (#1961, stage 1): the two
first-run questions, the firm profile form, the who-first sign-in and the
company list on the sign-in overlay, and Firm Staff under Settings.

The overlay's screens are drawn from a given /api/auth/status answer, as
tests/test_browser_first_run_short_window_1704.py does; Settings is the
bakery's books of tests/test_theme_contrast.py with the firm's answers put
in front of them. What the server itself answers is pinned without a
browser in tests/test_firm_sign_in_1961.py, test_firm_first_run_1961.py and
test_firm_staff_1961.py.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import json
import secrets

import pytest

pytest.importorskip("playwright.sync_api")

from tests import made_up  # noqa: E402
from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_browser_ui import ORIGIN, _open_raw  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

FRESH = {
    "authenticated": False,
    "setup_needed": True,
    "multi_user": False,
    "desktop": True,
    "company_name": "",
    "has_data": False,
}

BEFORE = {
    "authenticated": False,
    "setup_needed": False,
    "multi_user": False,
    "desktop": False,
    "company_name": "",
    "accountants_copy": None,
    "firm": {"sign_in": True},
}

COMPANIES = [
    {"file": "alpha-hardware.db", "name": "Alpha Hardware"},
    {"file": "bravo-food-pantry.db", "name": "Bravo Food Pantry"},
]


def _json(body, status=200):
    return lambda route: route.fulfill(
        status=status, content_type="application/json", body=json.dumps(body)
    )


def _overlay(browser, status, offer=None, width=1280, height=800):
    page = _open_raw(browser, width, height)
    page.route("**/api/auth/status", _json(status))
    page.route(
        "**/api/auth/firm/offer",
        _json(offer or {"offered": False, "supported": True}),
    )
    page.goto(f"{ORIGIN}/")
    page.wait_for_selector("#auth-overlay #auth-form")
    return page


def test_first_run_asks_the_two_questions_before_setup(browser):
    page = _overlay(browser, FRESH, {"offered": True, "supported": True})
    try:
        assert page.inner_text("#auth-title") == "Set up SlowBooks Pro 2026"
        legends = page.locator("#auth-form legend").all_inner_texts()
        assert legends == [
            "One business, or many clients?",
            "Just me on this computer, or several people?",
        ]
        # the answers a single business gives are the ones already chosen
        assert page.is_checked("#auth-clients-one") and page.is_checked(
            "#auth-people-me"
        )
        assert not page.is_visible("#operator_name")
        # several people: one paragraph and the guide; nothing is turned on
        assert not page.is_visible("#auth-serving-note")
        page.check("#auth-people-several")
        assert page.is_visible("#auth-serving-note")
        link = page.locator("#auth-serving-note a")
        assert link.get_attribute("href") == (
            "https://www.slowbookspro.com/docs/server-edition/"
        )
        page.check("#auth-people-me")
        assert not page.is_visible("#auth-serving-note")
        # one business, just me: the setup it always was
        page.click("#auth-submit")
        page.wait_for_selector("#auth-overlay #operator_name")
        assert page.is_visible("#auth-password-confirm")
        assert page.inner_text("#auth-submit") == "Set up & continue"
    finally:
        page.close()


def test_the_questions_fit_a_short_window_and_keep_tab_inside(browser):
    page = _overlay(browser, FRESH, {"offered": True, "supported": True}, 960, 460)
    try:
        page.check("#auth-people-several")
        box = page.evaluate("""() => {
            const b = document.getElementById('auth-submit').getBoundingClientRect();
            return b.top >= 0 && b.bottom <= innerHeight && b.left >= 0 && b.right <= innerWidth;
        }""")
        assert box, "Continue is outside the window"
        for _ in range(12):
            page.keyboard.press("Tab")
            inside = page.evaluate(
                "() => document.getElementById('auth-overlay').contains(document.activeElement)"
            )
            assert inside
    finally:
        page.close()


def test_many_clients_asks_for_the_firm_and_its_first_person(browser):
    page = _overlay(browser, FRESH, {"offered": True, "supported": True})
    sent = []

    def setup(route):
        sent.append(json.loads(route.request.post_data))
        route.fulfill(
            status=400,
            content_type="application/json",
            body=json.dumps(
                {"detail": "Username must be 3-50 characters: letters, digits, . _ -"}
            ),
        )

    page.route("**/api/auth/firm/setup", setup)
    try:
        page.check("#auth-clients-many")
        page.click("#auth-submit")
        page.wait_for_selector("#auth-overlay #firm_name")
        assert page.inner_text("#auth-title") == "Your firm"
        assert "You start in a sample company" in page.inner_text(
            "#auth-firm-own-books"
        )
        # the firm's own books are made only when the box is ticked
        assert not page.is_checked("#firm_own_books")
        assert not page.is_visible("#firm-own-books-fields")
        assert not page.is_visible("#company_name")
        page.fill("#firm_name", "Lantern Hill Bookkeeping")
        page.fill("#firm_display_name", "Morgan Reyes")
        page.fill("#firm_username", "m")
        secret = secrets.token_urlsafe(16)
        page.fill("#auth-password", secret)
        page.fill("#auth-password-confirm", secret + "x")
        page.click("#auth-submit")
        assert page.inner_text("#auth-error") == "Passwords do not match."
        assert sent == []
        page.fill("#auth-password-confirm", secret)
        page.click("#auth-submit")
        page.wait_for_function(
            "() => document.getElementById('auth-error').textContent.startsWith('Username must')"
        )
        assert sent == [
            {
                "firm_name": "Lantern Hill Bookkeeping",
                "display_name": "Morgan Reyes",
                "username": "m",
                "password": secret,
            }
        ]
        # Back is the questions again
        page.click("#auth-firm-back")
        page.wait_for_selector("#auth-overlay #auth-clients-one")
    finally:
        page.close()


def test_a_firms_sign_in_asks_who_you_are_and_names_no_company(browser):
    page = _overlay(browser, BEFORE)
    page.route(
        "**/api/auth/firm/login",
        _json({"detail": "Incorrect username or password"}, 401),
    )
    try:
        assert page.inner_text("#auth-title") == "Sign in to SlowBooks Pro"
        assert page.locator("#auth-form select").count() == 0
        assert page.get_attribute("#auth-username", "type") == "text"
        text = page.inner_text("#auth-form")
        assert "Alpha" not in text and "Bravo" not in text
        assert page.evaluate("() => document.activeElement.id") == "auth-username"
        page.fill("#auth-username", "lee")
        page.fill("#auth-password", secrets.token_urlsafe(16))
        page.click("#auth-submit")
        page.wait_for_function(
            "() => document.getElementById('auth-error').textContent !== ''"
        )
        assert page.inner_text("#auth-error") == "Incorrect username or password"
        assert page.inner_text("#auth-submit") == "Sign in"
        # Forgot your password? says who resets it
        page.click("#auth-forgot")
        assert "firm administrator" in page.inner_text("#auth-forgot-panel")
        # Change your password asks for the one in use first
        page.click("#auth-firm-change")
        page.wait_for_selector("#auth-overlay #auth-new-password-confirm")
        assert page.inner_text("#auth-title") == "Change your password"
    finally:
        page.close()


def test_after_the_sign_in_only_that_persons_companies_are_offered(browser):
    status = dict(
        BEFORE,
        firm={
            "sign_in": True,
            "signed_in": True,
            "username": "lee",
            "display_name": "Lee Ortiz",
            "must_change_password": False,
            "companies": COMPANIES,
        },
    )
    page = _overlay(browser, status)
    chosen = []

    def choose(route):
        chosen.append(json.loads(route.request.post_data))
        route.fulfill(
            status=404,
            content_type="application/json",
            body=json.dumps(
                {
                    "detail": "This server does not serve that company for this request. Nothing was done."
                }
            ),
        )

    page.route("**/api/auth/company", choose)
    try:
        assert page.inner_text("#auth-title") == "Choose a company"
        assert "Signed in as Lee Ortiz." in page.inner_text("#auth-lead")
        options = page.locator("#auth-company option").all_inner_texts()
        assert options == ["Alpha Hardware", "Bravo Food Pantry"]
        assert page.locator("#auth-password").count() == 0
        page.select_option("#auth-company", "bravo-food-pantry.db")
        page.click("#auth-submit")
        page.wait_for_function(
            "() => document.getElementById('auth-error').textContent !== ''"
        )
        assert chosen == [{"file": "bravo-food-pantry.db"}]
        assert page.is_visible("#auth-firm-sign-out")
    finally:
        page.close()


def test_a_companys_own_address_asks_for_that_companys_sign_in(browser):
    page = _open_raw(browser, 1280, 800)
    page.route("**/api/auth/status", _json(BEFORE))
    sent = []

    def login(route):
        sent.append(json.loads(route.request.post_data))
        route.fulfill(
            status=401,
            content_type="application/json",
            body=json.dumps({"detail": "Incorrect username or password"}),
        )

    page.route("**/api/auth/firm/company-login", login)
    try:
        code = made_up._word()
        page.goto(f"{ORIGIN}/?company={code}")
        page.wait_for_selector("#auth-overlay #auth-form")
        assert page.inner_text("#auth-title") == "Sign in to your books"
        assert page.locator("#auth-form select").count() == 0
        page.fill("#auth-username", "client")
        secret = secrets.token_urlsafe(16)
        page.fill("#auth-password", secret)
        page.click("#auth-submit")
        page.wait_for_function(
            "() => document.getElementById('auth-error').textContent !== ''"
        )
        assert sent == [
            {
                "username": "client",
                "password": secret,
                "link": code,
            }
        ]
    finally:
        page.close()


PEOPLE = [
    {
        "username": "lee",
        "display_name": "Lee Ortiz",
        "role": "bookkeeper",
        "is_active": True,
        "must_change_password": True,
        "locked": False,
        "locked_until": None,
        "created_at": "2027-01-01T12:00:00+00:00",
        "last_login_at": None,
    },
    {
        "username": "morgan",
        "display_name": "Morgan Reyes",
        "role": "admin",
        "is_active": True,
        "must_change_password": False,
        "locked": False,
        "locked_until": None,
        "created_at": "2027-01-01T12:00:00+00:00",
        "last_login_at": "2027-01-01T12:05:00+00:00",
    },
]


RUN_ADD = {
    "id": "run-one",
    "kind": "add",
    "subject": "kim",
    "state": "finished",
    "total": 3,
    "done": 3,
    "counts": {"done": 1, "already": 1, "skipped": 1},
    "results": [
        {
            "file": "a.db",
            "name": "Alpha Hardware",
            "outcome": "done",
            "here": "in",
            "role": "accountant",
            "note": "Added.",
        },
        {
            "file": "b.db",
            "name": "Bravo Food Pantry",
            "outcome": "already",
            "here": "in",
            "role": "readonly",
        },
        {
            "file": "c.db",
            "name": "Cedar Dental",
            "outcome": "skipped",
            "note": "The company file is missing from the company folder.",
        },
    ],
}

RUN_LOOK = {
    "id": "run-look",
    "kind": "look",
    "subject": "lee",
    "state": "finished",
    "total": 3,
    "done": 3,
    "counts": {"done": 3, "already": 0, "skipped": 0},
    "results": [
        {
            "file": "a.db",
            "name": "Alpha Hardware",
            "outcome": "done",
            "here": "in",
            "role": "bookkeeper",
        },
        {"file": "b.db", "name": "Bravo Food Pantry", "outcome": "done", "here": "out"},
        {
            "file": "c.db",
            "name": "Cedar Dental",
            "outcome": "done",
            "here": "off",
            "role": "readonly",
        },
    ],
}


def _firm_settings(browser, company, extra=None):
    """Settings, Users and security, on an install with a firm profile, as
    a firm administrator: the bakery's books with the firm's answers put in
    front of them."""
    page, handled = _open_at(browser, company, "#/settings", width=1280, height=900)

    def status(route):
        answer = company.get("/api/auth/status").json()
        answer["firm"] = {
            "staff": True,
            "name": "Lantern Hill Bookkeeping",
            "admin": True,
        }
        route.fulfill(
            status=200, content_type="application/json", body=json.dumps(answer)
        )

    page.route("**/api/auth/status", status)
    page.route(
        "**/api/auth/firm/staff",
        _json(
            {
                "firm": "Lantern Hill Bookkeeping",
                "you": "morgan",
                "people": PEOPLE,
                "log": "firm-audit.log",
            }
        ),
    )
    page.route("**/api/users/firm-staff", _json([]))
    page.route("**/api/auth/firm/company-link", _json({"code": None, "path": None}))
    for pattern, handler in (extra or {}).items():
        page.route(pattern, handler)
    page.click("#settings-tab-security")
    page.evaluate("() => SettingsPage.loadUsers()")
    # the firm's things are a group of their own (Settings, Firm)
    page.wait_for_selector("#settings-tab-firm")
    page.click("#settings-tab-firm")
    page.wait_for_selector("#settings-firm-staff:not([hidden]) #firm-staff-list table")
    settle(page, handled)
    return page, handled


def test_a_persons_companies_and_every_company_in_one_step(browser, company, books):
    sent = []

    def runs(route):
        sent.append(("POST", json.loads(route.request.post_data)))
        body = json.loads(route.request.post_data)
        run = "run-look" if body["action"] == "look" else "run-one"
        route.fulfill(
            status=202, content_type="application/json", body=json.dumps({"run": run})
        )

    def one(route):
        sent.append(
            (
                "PUT",
                route.request.url.rsplit("/", 1)[1],
                json.loads(route.request.post_data),
            )
        )
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "file": "b.db",
                    "name": "Bravo Food Pantry",
                    "outcome": "done",
                    "here": "in",
                    "role": "bookkeeper",
                }
            ),
        )

    page, _handled = _firm_settings(
        browser,
        company,
        {
            "**/api/auth/firm/staff/lee/companies": runs,
            "**/api/auth/firm/staff/lee/companies/*": one,
            "**/api/auth/firm/runs/run-look": _json(RUN_LOOK),
            "**/api/auth/firm/runs/run-one": _json(dict(RUN_ADD, subject="lee")),
        },
    )
    try:
        page.locator("#firm-staff-list tbody tr").nth(0).get_by_text(
            "Companies…"
        ).click()
        page.wait_for_selector("#firm-person-companies table")
        rows = page.locator("#firm-person-companies tbody tr")
        assert rows.count() == 3
        assert rows.nth(0).locator("select").input_value() == "bookkeeper"
        assert "Not in this company" in rows.nth(1).inner_text()
        assert "Taken out of this company" in rows.nth(2).inner_text()
        # one company: put in
        rows.nth(1).get_by_text("Put In").click()
        page.wait_for_function(
            "() => document.querySelectorAll('#firm-person-companies select').length === 2"
        )
        assert sent[-1] == ("PUT", "b.db", {"is_active": True})
        # every company: asked first, then each company's answer
        page.select_option("#firm-every-role", "readonly")
        page.get_by_text("Add to Every Company").click()
        page.wait_for_selector(".choice-overlay")
        assert "keeps the role it gave them" in page.inner_text(".choice-overlay")
        page.locator(".choice-overlay button", has_text="OK").click()
        page.wait_for_selector("#firm-run-counts")
        assert ("POST", {"action": "add", "role": "readonly"}) in sent
        assert page.locator("#firm-run-box tbody tr").count() == 3
    finally:
        page.close()


def test_firm_staff_under_settings_lists_adds_and_shows_the_password_once(
    browser, company, books
):
    page, handled = _open_at(browser, company, "#/settings", width=1280, height=900)
    added = []
    one_time = made_up.password()

    def status(route):
        answer = company.get("/api/auth/status").json()
        answer["firm"] = {
            "staff": True,
            "name": "Lantern Hill Bookkeeping",
            "admin": True,
        }
        route.fulfill(
            status=200, content_type="application/json", body=json.dumps(answer)
        )

    def staff(route):
        if route.request.method == "POST":
            body = json.loads(route.request.post_data)
            added.append(body)
            made = dict(PEOPLE[0], username=body["username"], display_name="Kim Osei")
            made["password"] = one_time
            made["run"] = "run-one"
            return route.fulfill(
                status=201, content_type="application/json", body=json.dumps(made)
            )
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "firm": "Lantern Hill Bookkeeping",
                    "you": "morgan",
                    "people": PEOPLE,
                    "log": "firm-audit.log",
                }
            ),
        )

    page.route("**/api/auth/status", status)
    page.route("**/api/auth/firm/staff", staff)
    page.route("**/api/auth/firm/runs/run-one", _json(RUN_ADD))
    page.route(
        "**/api/users/firm-staff",
        _json([{"username": "kim", "display_name": "Kim Osei", "role": "accountant"}]),
    )
    page.route("**/api/users/firm", _json({"id": 99, "username": "kim"}, 201))
    page.route("**/api/auth/firm/company-link", _json({"code": None, "path": None}))
    try:
        page.click("#settings-tab-security")
        page.evaluate("() => SettingsPage.loadUsers()")
        page.wait_for_selector("#settings-tab-firm")
        page.click("#settings-tab-firm")
        page.wait_for_selector(
            "#settings-firm-staff:not([hidden]) #firm-staff-list table"
        )
        settle(page, handled)
        rows = page.locator("#firm-staff-list tbody tr")
        assert rows.count() == 2
        assert "one-time password, not yet replaced" in rows.nth(0).inner_text()
        assert "(you)" in rows.nth(1).inner_text()
        # in Users, under Users and security: the firm's note, who is not
        # here yet, and leaving the firm
        page.click("#settings-tab-security")
        page.wait_for_selector("#firm-company-note")
        assert "Lantern Hill Bookkeeping" in page.inner_text("#firm-company-note")
        assert page.locator("#firm-here-person option").all_inner_texts() == [
            "Kim Osei (kim)"
        ]
        assert page.input_value("#firm-here-role") == "accountant"
        assert "Admin role and a password" in page.inner_text("#firm-leaving-note")
        assert page.is_visible("text=Make the Address")
        # add a person, back under Firm: the one-time password is shown
        # once, in a dialog
        page.click("#settings-tab-firm")
        page.wait_for_selector("#settings-firm-staff:not([hidden]) #firm-new-username")
        page.fill("#firm-new-username", "kim")
        page.fill("#firm-new-display", "Kim Osei")
        page.select_option("#firm-new-role", "accountant")
        page.click("button:has-text('Add Person')")
        page.wait_for_selector("#firm-shown-password")
        # the box "Add to every existing company" is ticked to begin with
        assert added == [
            {
                "username": "kim",
                "display_name": "Kim Osei",
                "role": "accountant",
                "every_company": True,
            }
        ]
        # each company's answer, what was skipped first and why
        page.wait_for_selector("#firm-run-counts")
        assert page.inner_text("#firm-run-counts").startswith(
            "Added to 1, already in 1, skipped 1, of 3 companies."
        )
        rows = page.locator("#firm-run-box tbody tr").all_inner_texts()
        assert rows[0].split("\t") == [
            "Cedar Dental",
            "Skipped. The company file is missing from the company folder.",
        ]
        assert "Already in this company, as readonly" in rows[2]
        assert page.inner_text("#firm-shown-password") == one_time
        assert page.inner_text("#firm-shown-username") == "kim"
        assert page.input_value("#firm-new-username") == ""
    finally:
        page.close()


# ---- an install that already has companies (stage 2) -------------------------

CONVERT = {
    "offered": True,
    "refusal": "",
    "companies": 3,
    "what_changes": [
        "The sign-in page changes for everyone, at once: it asks for a firm "
        "username and password, and names no company.",
        "No company is changed.",
    ],
    "what_others_see": "The next time anyone else opens SlowBooks Pro here they "
    "see the firm's sign-in, which their own username and password do not open.",
    "what_undoes_it": "It can be undone: Remove the firm profile.",
}


def test_setting_a_firm_profile_up_says_what_changes_before_it_asks(
    browser, company, books
):
    page, handled = _open_at(browser, company, "#/settings", width=1280, height=900)
    sent = []

    def convert(route):
        if route.request.method == "GET":
            return _json(CONVERT)(route)
        sent.append(json.loads(route.request.post_data))
        # refused, so the page stays to be looked at
        return _json({"detail": "Current password is incorrect"}, status=403)(route)

    page.route("**/api/auth/firm/convert", convert)
    try:
        page.click("#settings-tab-security")
        page.evaluate("() => SettingsPage.loadUsers()")
        # several companies: the offer is in the Firm group
        page.wait_for_selector("#settings-tab-firm")
        page.click("#settings-tab-firm")
        page.wait_for_selector(
            "#settings-firm-profile:not([hidden]) #firm-convert-start"
        )
        settle(page, handled)
        assert "none is changed" in page.inner_text("#firm-profile-panel")
        page.click("#firm-convert-start")
        page.wait_for_selector("#firm-convert-form")
        said = page.inner_text("#firm-convert-form")
        # what every other user sees next, and that it can be undone, are
        # on the screen before the button
        assert "Read this first." in said
        assert "names no company" in said
        assert "their own username and password do not open" in said
        assert "Remove the firm profile" in said
        first, second, current = (
            made_up.password(),
            made_up.password(),
            made_up.password(),
        )
        page.fill("#firm-convert-name", "Lantern Hill Bookkeeping")
        page.fill("#firm-convert-username", "morgan")
        page.fill("#firm-convert-password", first)
        page.fill("#firm-convert-password2", second)
        page.fill("#firm-convert-current", current)
        page.click("#firm-convert-go")
        assert page.inner_text("#firm-convert-error") == (
            "The two firm passwords do not match."
        )
        assert sent == []
        page.fill("#firm-convert-password2", first)
        page.click("#firm-convert-go")
        page.wait_for_function(
            "() => document.getElementById('firm-convert-error').textContent.includes('incorrect')"
        )
        assert sent == [
            {
                "firm_name": "Lantern Hill Bookkeeping",
                "display_name": None,
                "username": "morgan",
                "password": first,
                "current_password": current,
                # no other administrator's sign-in: asked for only on a
                # server serving several companies
                "also": [],
            }
        ]
    finally:
        page.close()


def test_on_a_server_the_form_takes_other_administrators_sign_ins(
    browser, company, books
):
    """Where several companies are served, setting a firm profile up takes
    an administrator's sign-in for every company: the form says so and has
    rows for the others', and a row left half filled is not sent."""
    page, handled = _open_at(browser, company, "#/settings", width=1280, height=900)
    sent = []
    rule = "It takes an administrator's sign-in for every company."
    refusal = "Nothing was changed. No administrator's sign-in given here opens: Bravo."

    def convert(route):
        if route.request.method == "GET":
            return _json(dict(CONVERT, every_company=rule))(route)
        sent.append(json.loads(route.request.post_data))
        return _json({"detail": refusal}, status=403)(route)

    page.route("**/api/auth/firm/convert", convert)
    try:
        page.click("#settings-tab-security")
        page.evaluate("() => SettingsPage.loadUsers()")
        # several companies: the offer is in the Firm group
        page.wait_for_selector("#settings-tab-firm")
        page.click("#settings-tab-firm")
        page.wait_for_selector(
            "#settings-firm-profile:not([hidden]) #firm-convert-start"
        )
        settle(page, handled)
        page.click("#firm-convert-start")
        page.wait_for_selector("#firm-convert-also")
        assert rule in page.inner_text("#firm-convert-also")
        assert page.locator(".firm-convert-also-row").count() == 0
        page.click("#firm-convert-also-add")
        page.click("#firm-convert-also-add")
        assert page.locator(".firm-convert-also-row").count() == 2
        # each box has a label of its own, and a new row takes the keyboard
        assert page.evaluate("() => document.activeElement.id") == (
            "firm-convert-also-u2"
        )
        # (labels are drawn in capitals: read the words as written)
        assert page.locator('label[for="firm-convert-also-p1"]').text_content() == (
            "Their password (1)"
        )
        firm_word, current, other = (
            made_up.password(),
            made_up.password(),
            made_up.password(),
        )
        page.fill("#firm-convert-name", "Lantern Hill Bookkeeping")
        page.fill("#firm-convert-username", "morgan")
        page.fill("#firm-convert-password", firm_word)
        page.fill("#firm-convert-password2", firm_word)
        page.fill("#firm-convert-current", current)
        page.fill("#firm-convert-also-u1", " bravo-admin ")
        page.fill("#firm-convert-also-p1", other)
        # the second row has a name and no password: it is left out
        page.fill("#firm-convert-also-u2", "charlie-admin")
        page.click("#firm-convert-go")
        page.wait_for_function(
            "() => document.getElementById('firm-convert-error').textContent.includes('Bravo')"
        )
        assert [body["also"] for body in sent] == [
            [{"username": "bravo-admin", "password": other}]
        ]
        assert page.inner_text("#firm-convert-error") == refusal
        # no more than ten rows, and the button goes when they are there
        for _ in range(8):
            page.click("#firm-convert-also-add")
        assert page.locator(".firm-convert-also-row").count() == 10
        assert not page.is_visible("#firm-convert-also-add")
    finally:
        page.close()


SURVEY = {
    "id": "run-survey",
    "kind": "survey",
    "subject": "",
    "state": "finished",
    "total": 3,
    "done": 3,
    "counts": {"done": 3, "already": 0, "skipped": 0},
    "results": [
        {
            "file": "a.db",
            "name": "Alpha Hardware",
            "outcome": "done",
            "here": "firm",
            "path": "/?company=codeAAAAAAAA",
            "own_admins": 0,
        },
        {
            "file": "b.db",
            "name": "Bravo Food Pantry",
            "outcome": "done",
            "here": "own",
            "path": "/?company=codeBBBBBBBB",
        },
        {
            "file": "c.db",
            "name": "Cedar Dental",
            "outcome": "done",
            "here": "own",
            "path": "/?company=codeCCCCCCCC",
        },
    ],
}

PROVED = {
    "id": "run-prove",
    "kind": "prove",
    "subject": "",
    "state": "finished",
    "total": 2,
    "done": 2,
    "counts": {"done": 1, "already": 0, "skipped": 1},
    "results": [
        {
            "file": "b.db",
            "name": "Bravo Food Pantry",
            "outcome": "done",
            "here": "own",
            "users": [
                {
                    "username": "admin",
                    "display_name": "",
                    "role": "admin",
                    "is_active": True,
                },
                {
                    "username": "client",
                    "display_name": "",
                    "role": "readonly",
                    "is_active": True,
                },
            ],
        },
        {
            "file": "c.db",
            "name": "Cedar Dental",
            "outcome": "skipped",
            "note": "That username and password are not an administrator's in this company. It was left as it is.",
        },
    ],
}

BROUGHT = {
    "id": "run-bring",
    "kind": "bring-in",
    "subject": "",
    "state": "finished",
    "total": 1,
    "done": 1,
    "counts": {"done": 1, "already": 0, "skipped": 0},
    "results": [
        {
            "file": "b.db",
            "name": "Bravo Food Pantry",
            "outcome": "done",
            "added": 1,
            "matched": [{"was": "admin", "is": "morgan"}],
            "not_added": [],
        },
    ],
}

LEAVE_CHECK = {
    "id": "run-check",
    "kind": "leave-check",
    "subject": "",
    "state": "finished",
    "total": 3,
    "done": 3,
    "counts": {"done": 2, "already": 0, "skipped": 1},
    "results": [
        {
            "file": "a.db",
            "name": "Alpha Hardware",
            "outcome": "skipped",
            "here": "firm",
            "note": "It has no active administrator of its own with a password. Give one in this step, or add one in the company first.",
        },
        {
            "file": "b.db",
            "name": "Bravo Food Pantry",
            "outcome": "done",
            "here": "firm",
            "own_admins": 1,
        },
        {"file": "c.db", "name": "Cedar Dental", "outcome": "already", "here": "own"},
    ],
}


def test_the_firms_page_from_the_company_list(browser):
    """A firm administrator with no company open: Firm Staff, each
    company's standing and address, bringing a company in on its own
    administrator's word, and what removing the firm profile needs."""
    status = dict(
        BEFORE,
        firm={
            "sign_in": True,
            "signed_in": True,
            "username": "morgan",
            "display_name": "Morgan Reyes",
            "must_change_password": False,
            "companies": COMPANIES[:1],
            "admin": True,
        },
    )
    page = _overlay(browser, status)
    sent = []

    def run(name):
        def answer(route):
            body = route.request.post_data
            sent.append(
                (
                    route.request.url.split("/api/auth/firm/")[1],
                    json.loads(body) if body else None,
                )
            )
            route.fulfill(
                status=202,
                content_type="application/json",
                body=json.dumps({"run": name}),
            )

        return answer

    def remove(route):
        if route.request.method == "GET":
            return _json(
                {"what_it_does": ["Every company goes back to its own sign-in page."]}
            )(route)
        return run("run-check")(route)

    page.route(
        "**/api/auth/firm/staff",
        _json(
            {
                "firm": "Lantern Hill Bookkeeping",
                "you": "morgan",
                "people": PEOPLE,
                "log": "firm-audit.log",
            }
        ),
    )
    page.route("**/api/auth/firm/companies/survey", run("run-survey"))
    page.route("**/api/auth/firm/companies/prove", run("run-prove"))
    page.route("**/api/auth/firm/companies/bring-in", run("run-bring"))
    page.route("**/api/auth/firm/remove", remove)
    page.route("**/api/auth/firm/runs/run-survey", _json(SURVEY))
    page.route("**/api/auth/firm/runs/run-prove", _json(PROVED))
    page.route("**/api/auth/firm/runs/run-bring", _json(BROUGHT))
    page.route("**/api/auth/firm/runs/run-check", _json(LEAVE_CHECK))
    try:
        assert page.inner_text("#auth-title") == "Choose a company"
        page.click("#auth-firm-page")
        page.wait_for_selector("#firm-page #firm-staff-list table")
        assert page.locator("#auth-overlay").count() == 0
        # no company is open, so the start-up screen is still up: it is put
        # away while this page is, or it would cover it and take its clicks
        assert not page.is_visible("#splash")
        # every company, where it stands, and its own address in full
        page.wait_for_selector("#firm-page-companies table")
        rows = page.locator("#firm-page-companies tbody tr").all_inner_texts()
        assert rows[0].split("\t")[:3] == [
            "Alpha Hardware",
            "In the firm",
            f"{ORIGIN}/?company=codeAAAAAAAA",
        ]
        assert "Not in the firm: its own sign-in" in rows[1]
        assert "2 companies are not in the firm." in page.inner_text("#firm-page-bring")
        # a company administrator's word
        password = made_up.password()
        page.fill("#firm-prove-username", "admin")
        page.fill("#firm-prove-password", password)
        page.click("#firm-prove-go")
        page.wait_for_selector("#firm-bring-go")
        assert ("companies/prove", {"username": "admin", "password": password}) in sent
        assert page.input_value("#firm-prove-password") == ""
        assert "Proved for 1 company." in page.inner_text("#firm-prove-box")
        # each of its own users stays the company's own unless chosen
        assert page.input_value("#firm-match-0-0") == ""
        assert page.input_value("#firm-match-0-1") == ""
        page.select_option("#firm-match-0-0", "morgan")
        page.click("#firm-bring-go")
        page.wait_for_selector("#firm-bring-result")
        assert (
            "companies/bring-in",
            {"proof": "run-prove", "companies": {"b.db": {"admin": "morgan"}}},
        ) in sent
        assert "Matched: admin is morgan." in page.inner_text("#firm-bring-result")
        # removing: what it does, and what stops it, before anything
        page.click("#firm-remove-start")
        page.wait_for_selector("#firm-remove-stops")
        assert "Every company goes back to its own sign-in page." in page.inner_text(
            "#firm-remove-form"
        )
        assert "1 company needs something first:" in page.inner_text(
            "#firm-remove-stops"
        )
        assert page.is_visible("#firm-remove-admin-name")
        assert ("remove", {"check": True}) in sent
        page.click("#firm-remove-form .btn-secondary")
        # and back to the list of companies
        page.click("#firm-page-close")
        page.wait_for_selector("#auth-overlay #auth-form")
        assert page.locator("#firm-page").count() == 0
    finally:
        page.close()


def test_a_firms_sign_in_says_where_a_companys_own_users_sign_in(browser):
    page = _overlay(
        browser, dict(BEFORE, desktop=True, firm={"sign_in": True, "own_sign_in": True})
    )
    sent = []

    def sign_in(route):
        sent.append(json.loads(route.request.post_data))
        _json({"detail": "Incorrect username or password"}, status=401)(route)

    page.route("**/api/auth/firm/company-login", sign_in)
    try:
        assert not page.is_visible("#auth-own-company-panel")
        page.click("#auth-own-company")
        assert "Your company has a sign-in address of its own" in page.inner_text(
            "#auth-own-company-panel"
        )
        page.click("#auth-own-here")
        page.wait_for_function(
            "() => document.getElementById('auth-title').textContent === 'Sign in to your books'"
        )
        password = made_up.password()
        page.fill("#auth-username", "admin")
        page.fill("#auth-password", password)
        page.click("#auth-submit")
        page.wait_for_function(
            "() => document.getElementById('auth-error').textContent !== ''"
        )
        # no code: the window's one company
        assert sent == [{"username": "admin", "password": password}]
    finally:
        page.close()
    # another computer is told of the address, and offered no such link
    page = _overlay(browser, BEFORE)
    try:
        page.click("#auth-own-company")
        assert page.is_visible("#auth-own-company-panel")
        assert page.locator("#auth-own-here").count() == 0
    finally:
        page.close()


# ---- "Several people": Serve this office from this computer (stage 4) -------

OFFICE = {
    "platform": "win32",
    "served": False,
    "refusal": "",
    "warning": "",
    "needs_sign_in": False,
    "sign_in_first": "Open a company and sign in as an administrator first.",
    "what_will_happen": ["Windows asks for permission once.", "The books are copied."],
    "what_stopping_does": [],
    "addresses": ["http://office-pc:3001"],
    "local_address": "http://localhost:3001",
    "guide": "https://www.slowbookspro.com/docs/server-edition/",
    "served_since": None,
}

PICKER_BRIDGE = """(given) => {
    window.calls = [];
    const kept = (name, value) => (...args) => {
        window.calls.push([name, ...args]); return Promise.resolve(value); };
    window.pywebview = { api: {
        list_companies: () => Promise.resolve({ companies: [], last_opened: null, auto_open: false }),
        startup_status: () => Promise.resolve({}),
        text_size: () => Promise.resolve({ size: 100 }),
        closing: () => Promise.resolve({}),
        office_serving_state: kept('state', given.state),
        serve_office: kept('serve', given.result),
        open_served_office: kept('open', { success: true }),
        open_external: kept('external', { success: true }),
    } };
    window.dispatchEvent(new Event('pywebviewready'));
}"""


def _picker(browser, state, result=None):
    import desktop_launcher as dl
    from tests.test_browser_ui import new_page

    page = new_page(browser, viewport={"width": 900, "height": 900})
    page.set_content(dl.PICKER_HTML)
    page.evaluate(PICKER_BRIDGE, {"state": state, "result": result})
    page.wait_for_selector("#office:not([hidden])")
    return page


def test_the_picker_with_no_company_offers_to_serve_the_office(browser):
    result = {
        "state": "serving",
        "message": "This computer now serves the office.",
        "notes": ["The firewall was opened for the office network."],
        "addresses": ["http://office-pc:3001"],
        "local_address": "http://localhost:3001",
        "window_closed_company": True,
    }
    page = _picker(browser, OFFICE, result)
    try:
        assert page.is_visible("#office-btn")
        assert not page.is_visible("#office-refusal")
        page.click("#office-btn")
        # what happens is said before the one button that does it
        assert (
            page.locator("#office-what li").all_inner_texts()
            == OFFICE["what_will_happen"]
        )
        assert page.evaluate("() => window.calls.filter(c => c[0] === 'serve')") == []
        page.click("#office-no")
        assert page.is_visible("#office-btn")
        page.click("#office-btn")
        page.click("#office-yes")
        page.wait_for_selector("#office-done:not([hidden])")
        # no ticket: before any company exists Windows' prompt is the permission
        assert page.evaluate("() => window.calls.filter(c => c[0] === 'serve')") == [
            ["serve", ""]
        ]
        assert page.inner_text("#office-said") == result["message"]
        assert page.locator("#office-addresses code").all_inner_texts() == [
            "http://office-pc:3001"
        ]
        assert page.inner_text("#office-local") == "http://localhost:3001"
        page.click("#office-open")
        page.wait_for_function("() => window.calls.some(c => c[0] === 'open')")
    finally:
        page.close()


def test_the_picker_says_why_when_this_computer_cannot_serve(browser):
    """A Mac, Linux, a copy installed for one user: the launcher's own
    sentence and the guide, never a button that does nothing."""
    refusal = "On a Mac, an office is served with the steps in the guide."
    page = _picker(browser, dict(OFFICE, platform="darwin", refusal=refusal))
    try:
        assert page.inner_text("#office-refusal-text") == refusal
        assert not page.is_visible("#office-btn")
        assert not page.is_visible("#office-yes")
        page.click("#office-guide")
        page.wait_for_function("() => window.calls.some(c => c[0] === 'external')")
        assert page.evaluate("() => window.calls.filter(c => c[0] === 'external')") == [
            ["external", OFFICE["guide"]]
        ]
    finally:
        page.close()
    # declined at Windows' prompt: said, and the offer is as it was
    declined = {
        "state": "declined",
        "message": "Windows was not given permission, so nothing was changed.",
    }
    page = _picker(browser, OFFICE, declined)
    try:
        page.click("#office-btn")
        page.click("#office-yes")
        page.wait_for_function(
            "() => document.getElementById('office-said').textContent.includes('not given permission')"
        )
        assert page.is_visible("#office-btn")
        assert not page.is_visible("#office-done")
    finally:
        page.close()


def test_several_people_is_answered_by_serve_this_office_after_setup(browser):
    page = _overlay(browser, FRESH, offer={"offered": True, "supported": True})
    try:
        page.check("#auth-people-several")
        note = page.inner_text("#auth-serving-note")
        assert (
            "When setup is done, SlowBooks Pro shows how this office is served" in note
        )
        page.click("#auth-submit")
        page.wait_for_selector("#auth-overlay #operator_name")
        assert (
            page.evaluate("() => sessionStorage.getItem('slowbooks-serve-after-setup')")
            == "1"
        )
    finally:
        page.close()
    # this computer cannot: the launcher's sentence now, nothing after setup
    refusal = "This copy is installed for you only."
    page = _open_raw(browser, 1280, 800)
    page.add_init_script(
        "window.pywebview = { api: { office_serving_state: () => Promise.resolve({ refusal: %s }) } };"
        % json.dumps(refusal)
    )
    page.route("**/api/auth/status", _json(FRESH))
    page.route("**/api/auth/firm/offer", _json({"offered": True, "supported": True}))
    page.goto(f"{ORIGIN}/")
    page.wait_for_selector("#auth-overlay #auth-form")
    try:
        page.check("#auth-people-several")
        page.wait_for_function(
            "(said) => document.getElementById('auth-serving-how').textContent === said",
            arg=refusal,
        )
        assert page.locator("#auth-serving-note a").get_attribute("href") == (
            "https://www.slowbookspro.com/docs/server-edition/"
        )
        page.click("#auth-submit")
        page.wait_for_selector("#auth-overlay #operator_name")
        assert (
            page.evaluate("() => sessionStorage.getItem('slowbooks-serve-after-setup')")
            is None
        )
    finally:
        page.close()


def test_a_firm_administrator_sets_a_new_password_in_the_apps_window(browser):
    """Offered only where the launcher can send it; the page never sends
    the reset itself."""
    page = _open_raw(browser, 1280, 800)
    page.add_init_script("""
        window.calls = [];
        window.pywebview = { api: {
            reset_firm_admins: () => Promise.resolve({ success: true, admins: ['morgan', 'pat'] }),
            reset_firm_admin_password: (who, pw) => {
                window.calls.push([who, pw]);
                return Promise.resolve({ success: false, error: 'That is not an active administrator of the firm.' });
            },
        } };
    """)
    page.route("**/api/auth/status", _json(dict(BEFORE, desktop=True)))
    page.route("**/api/auth/firm/offer", _json({"offered": False, "supported": True}))
    sent = []
    page.on("request", lambda r: sent.append(r.url))
    page.goto(f"{ORIGIN}/")
    page.wait_for_selector("#auth-overlay #auth-form")
    try:
        page.click("#auth-forgot")
        page.wait_for_selector("#auth-firm-reset-offer:not([hidden])")
        page.click("#auth-firm-reset")
        page.wait_for_selector("#auth-reset-user")
        assert page.inner_text("#auth-title") == "Set a new firm administrator password"
        assert page.locator("#auth-reset-user option").all_inner_texts() == [
            "morgan",
            "pat",
        ]
        word = made_up.password()
        page.select_option("#auth-reset-user", "pat")
        page.fill("#auth-new-password", word)
        page.fill("#auth-new-password-confirm", word + "x")
        page.click("#auth-submit")
        assert page.inner_text("#auth-error") == "Passwords do not match."
        page.fill("#auth-new-password-confirm", word)
        page.click("#auth-submit")
        page.wait_for_function(
            "() => document.getElementById('auth-error').textContent.includes('not an active administrator')"
        )
        assert page.evaluate("() => window.calls") == [["pat", word]]
        assert not any("reset-at-computer" in url for url in sent)
        page.click("#auth-firm-back")
        page.wait_for_selector("#auth-username")
    finally:
        page.close()
    # in a browser, with no launcher behind the page: not offered
    page = _overlay(browser, BEFORE)
    try:
        page.click("#auth-forgot")
        assert "Ask a firm administrator" in page.inner_text("#auth-forgot-panel")
        assert not page.is_visible("#auth-firm-reset-offer")
    finally:
        page.close()
