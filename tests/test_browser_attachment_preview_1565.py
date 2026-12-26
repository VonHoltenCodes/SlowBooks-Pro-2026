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


def test_bill_preview(browser, company, books):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/bills")
        bill = books["bill"]
        for file in [
            ("Receipt.png", page.screenshot(), "image/png"),
            ("Invoice.pdf", page.pdf(), "application/pdf"),
            ("Unknown.pdf", b"<html>bad</html>", "application/pdf"),
            ("Items.csv", b"cost", "text/csv"),
        ]:
            r = company.post(f"/api/attachments/bill/{bill}", files={"file": file})
            assert r.status_code == 201, r.text
        page.evaluate("id => BillsPage.view(id)", bill)
        settle(page, handled)
        links = page.locator("#bill-attachments-list a")
        assert links.count() == 4
        assert page.locator("#bill-attachments-list a[data-preview-file]").count() == 3
        image = links.filter(has_text="Receipt.png")
        image.focus()
        page.keyboard.press("Enter")
        page.wait_for_function(
            "() => document.querySelector('.file-preview img')?.naturalWidth > 0"
        )
        panel = page.locator(".file-preview")
        assert panel.locator("button").evaluate("b => b === document.activeElement")
        assert panel.get_by_text("Download").get_attribute("href") == image.evaluate(
            "a => a.href"
        )
        assert panel.get_by_text("New tab").get_attribute("href").startswith("blob:")
        width = panel.bounding_box()["width"]
        panel.locator("input").press("ArrowRight")
        assert panel.bounding_box()["width"] > width
        page.keyboard.press("Escape")
        assert panel.count() == 0
        assert image.evaluate("a => a === document.activeElement")
        page.set_viewport_size({"width": 600, "height": 700})
        image.click()
        panel.get_by_text("New tab").wait_for(timeout=4000)
        page.keyboard.press("Shift+Tab")
        assert panel.evaluate("el => el.contains(document.activeElement)")
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1500, "height": 980})
        page.evaluate("App.toggleTheme()")
        links.filter(has_text="Unknown.pdf").click()
        panel.get_by_text("Preview unavailable", exact=False).wait_for(timeout=4000)
        assert not panel.locator("iframe").count()
        panel.locator("button").click()
        links.filter(has_text="Invoice.pdf").click()
        page.wait_for_function(
            "() => document.querySelector('.file-preview iframe') || navigator.pdfViewerEnabled === false"
        )
        page.evaluate("closeModal()")
        assert panel.count() == 0
    finally:
        page.close()
