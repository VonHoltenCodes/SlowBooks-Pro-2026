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
        assert "just one more company" in page.inner_text("#auth-firm-own-books")
        assert not page.is_visible("#company_name")
        page.fill("#firm_name", "Lantern Hill Bookkeeping")
        page.fill("#firm_display_name", "Morgan Reyes")
        page.fill("#firm_username", "m")
        secret = page.evaluate("() => crypto.randomUUID()")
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
        page.fill("#auth-password", page.evaluate("() => crypto.randomUUID()"))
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
        secret = page.evaluate("() => crypto.randomUUID()")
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
        page.wait_for_selector(
            "#settings-firm-staff:not([hidden]) #firm-staff-list table"
        )
        settle(page, handled)
        rows = page.locator("#firm-staff-list tbody tr")
        assert rows.count() == 2
        assert "one-time password, not yet replaced" in rows.nth(0).inner_text()
        assert "(you)" in rows.nth(1).inner_text()
        # in Users: the firm's note, who is not here yet, and leaving the firm
        assert "Lantern Hill Bookkeeping" in page.inner_text("#firm-company-note")
        assert page.locator("#firm-here-person option").all_inner_texts() == [
            "Kim Osei (kim)"
        ]
        assert page.input_value("#firm-here-role") == "accountant"
        assert "Admin role and a password" in page.inner_text("#firm-leaving-note")
        assert page.is_visible("text=Make the Address")
        # add a person: the one-time password is shown once, in a dialog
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
