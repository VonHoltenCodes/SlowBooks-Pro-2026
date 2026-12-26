import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_keyboard import _no_splash  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401
    _open,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def test_search_actions_and_records(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.keyboard.press("Control+k")
        search = page.locator("#global-search")
        assert search.evaluate("el => el === document.activeElement")
        with page.expect_response(lambda r: "/api/search?q=invoice" in r.url):
            search.fill("invoice")
            results = page.locator("#search-results")
            hits = results.locator(".search-item")
            assert "Invoices" in hits.all_text_contents()
            assert "Create Invoice" in hits.all_text_contents()
            page.keyboard.press("ArrowDown")

        settle(page, handled)
        assert page.evaluate("document.activeElement.textContent") == "Invoices"
        page.keyboard.press("Enter")
        page.wait_for_url("**/#/invoices")
        settle(page, handled)
        search.fill("enter bill")
        search.press("ArrowDown")
        page.keyboard.press("Enter")
        page.locator("#modal-body form").wait_for(timeout=5000)
        page.evaluate("closeModal()")
        search.fill("Harbor")
        results.locator(".search-item[tabindex]").first.wait_for(timeout=5000)
        search.press("ArrowDown")
        page.keyboard.press("Escape")
        assert results.is_hidden()
        assert search.evaluate("el => el === document.activeElement")
    finally:
        page.close()


def test_permissions_are_rechecked(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        search = page.locator("#global-search")
        search.fill("enter bill")
        page.evaluate("App.setRole('readonly')")
        page.locator("#search-results").get_by_text("Enter Bill", exact=True).click()
        settle(page, handled)
        assert page.locator("#modal-overlay").is_hidden()
        page.evaluate("App.toggleTheme()")
        labels = page.evaluate("App.searchCommands().map(c => c.label)")
        assert "Bills" in labels and "Toggle Sidebar" in labels
        assert not set(labels).intersection(
            {
                "Enter Bill",
                "Create Invoice",
                "Receive Payment",
                "Audit Log",
                "Employees",
                "Quick Entry",
            }
        )
        page.evaluate(
            """App.applyHiddenMenu({hidden_menu: JSON.stringify(['bills'])})"""
        )
        search.fill("bills")
        assert (
            "Bills"
            not in page.locator("#search-results .search-item").all_text_contents()
        )
    finally:
        page.close()


def test_late_response_keeps_search_closed(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.evaluate("""() => {
            const get = API.get.bind(API);
            API.get = url => url.startsWith('/search?')
                ? new Promise(resolve => { window.reply = resolve;
                    document.body.dataset.waiting = 'yes'; }) : get(url);
        }""")
        search = page.locator("#global-search")
        search.fill("toggle")
        page.locator('body[data-waiting="yes"]').wait_for(timeout=5000)
        search.press("Escape")
        page.evaluate("window.reply({})")
        assert page.locator("#search-results").is_hidden()
    finally:
        page.close()
