"""An account's To Review has its own Apply rules (#1577), in playwright's
Chromium on the bakery's books: named for a screen reader, reached and
pressed from the keyboard, it runs the rules on that account only and says
what changed; a read-only or accountant sign-in is not offered it.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

BUTTON = "button:text-is('Apply rules')"


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_apply_rules_runs_on_this_account_from_the_keyboard(browser, company, books):
    # the bakery's SHELL line was filled by its Fuel rule; a rule above it
    # for another account changes it on the next run
    supplies = next(
        x["id"]
        for x in _ok(company.get("/api/accounts"))
        if x.get("account_number") == "6400"
    )
    _ok(
        company.post(
            "/api/bank-rules",
            json={
                "name": "Shell supplies",
                "pattern": "SHELL",
                "account_id": supplies,
                "priority": 5,
            },
        )
    )
    page, handled = _open_at(browser, company, f"#/banking/{books['checking']}")
    settle(page, handled)
    sent = []
    page.on(
        "request",
        lambda r: sent.append(r.url) if "/api/bank-rules/apply" in r.url else None,
    )
    try:
        button = page.get_by_role("button", name="Apply rules", exact=True)
        assert button.count() == 1
        button.focus()
        assert page.evaluate("() => document.activeElement.textContent.trim()") == (
            "Apply rules"
        )
        page.keyboard.press("Enter")
        page.wait_for_selector(
            "#toast-container .toast:has-text('Categories changed on 1 line in')"
        )
        assert len(sent) == 1
        assert sent[0].endswith(
            f"/api/bank-rules/apply?bank_account_id={books['bank']}"
        )
    finally:
        page.close()


@pytest.mark.parametrize("role", ["readonly", "accountant"])
def test_a_locked_sign_in_is_not_offered_apply_rules(browser, company, books, role):
    page, handled = _open_at(browser, company, f"#/banking/{books['checking']}")
    settle(page, handled)
    try:
        assert page.locator(BUTTON).is_visible()
        hidden = page.evaluate(
            """(role) => {
                App.role = role;
                App.hideWriteControls(document.getElementById('page-content'));
                const b = [...document.querySelectorAll('button')]
                    .find(x => x.textContent.trim() === 'Apply rules');
                return !!b && b.offsetParent === null;
            }""",
            role,
        )
        assert hidden
    finally:
        page.close()
