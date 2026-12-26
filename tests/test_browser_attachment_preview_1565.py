import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_keyboard import _no_splash  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401
    _open,
    _served_by,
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


def test_preview_failures_and_desktop_keyboard(browser, company, books):
    """Unavailable files never take the bill away, even on a failed image decode."""
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/bills")
        bill = books["bill"]
        for file in [
            ("Missing.pdf", page.pdf(), "application/pdf"),
            ("Scanned.pdf", page.pdf(), "application/pdf"),
            ("Broken.gif", b"GIF89a", "image/gif"),
        ]:
            r = company.post(f"/api/attachments/bill/{bill}", files={"file": file})
            assert r.status_code == 201, r.text

        page.evaluate("id => BillsPage.view(id)", bill)
        settle(page, handled)
        panel = page.locator(".file-preview")
        missing = page.get_by_text("Missing.pdf", exact=True)
        page.route(
            missing.evaluate("a => a.href"), lambda route: route.fulfill(status=404)
        )
        missing.click()
        panel.get_by_text("Preview unavailable", exact=False).wait_for(timeout=4000)
        assert panel.get_by_text("New tab").is_hidden()
        assert panel.get_by_text("Download", exact=True).is_visible()
        page.keyboard.press("Escape")
        assert missing.evaluate("a => a === document.activeElement")

        page.get_by_text("Broken.gif", exact=True).click()
        panel.get_by_text("Preview unavailable", exact=False).wait_for(timeout=4000)
        assert not panel.locator("img").count()
        page.keyboard.press("Escape")

        page.evaluate(
            "Object.defineProperty(navigator, 'pdfViewerEnabled', {value: false})"
        )
        pdf = page.get_by_text("Scanned.pdf", exact=True)
        pdf.click()
        panel.get_by_text("PDF preview unavailable", exact=False).wait_for(timeout=4000)
        assert not panel.locator("iframe").count()
        page.keyboard.press("Tab")
        assert panel.get_by_text("New tab").evaluate(
            "a => a === document.activeElement"
        )
        # Tab still reaches Download when the optional toast
        # container is absent.
        page.locator("#toast-container").evaluate("el => el.remove()")
        page.keyboard.press("Tab")
        download = panel.get_by_text("Download", exact=True)
        assert download.evaluate("a => a === document.activeElement")
        # The download link targets a fresh tab outside the page route.
        page.context.route("**/*", _served_by(company, handled, {}))
        with page.expect_download(timeout=5000) as saved:
            download.click()
        assert saved.value.suggested_filename == "Scanned.pdf"
        assert saved.value.path().read_bytes().startswith(b"%PDF-")
    finally:
        page.close()


def test_preview_replacement_and_page_navigation(browser, company):
    """An old request finishing after a newer one must never replace its preview."""
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/bills")
        # Model a page-level attachment list with downloads that can finish
        # out of order, even after the response has started and was aborted.
        page.evaluate("""() => {
            const list = document.createElement('section');
            list.innerHTML = [1, 2, 3].map(id => AttachmentPreview.link({
                id, filename: 'Receipt ' + id, mime_type: 'image/gif'
            })).join('');
            document.body.append(list);
            window.files = list.querySelectorAll('a');
            window.requests = [];
            const fetchFile = API.fetch.bind(API);
            API.fetch = (url, options) => {
                if (![...files].some(a => a.href === url)) return fetchFile(url, options);
                return new Promise((resolve, reject) => {
                    requests.push({resolve, reject, signal: options.signal});
                });
            };
        }""")
        # A modified click must pass through to the browser unchanged.
        assert page.evaluate("""() => {
            let passed = false;
            files[0].addEventListener('click', e => {
                passed = !e.defaultPrevented;
                e.preventDefault();
            }, {once: true});
            files[0].dispatchEvent(new MouseEvent('click', {
                bubbles: true, cancelable: true, ctrlKey: true
            }));
            return passed && !requests.length;
        }""")
        page.evaluate("""() => {
            window.opens = [...files].map(a => AttachmentPreview.open(a));
            window.gif = () => new Response(Uint8Array.from(atob(
                'R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='
            ), c => c.charCodeAt(0)), {headers: {'Content-Type': 'image/gif'}});
            requests[2].resolve(gif());
            return opens[2];
        }""")
        panel = page.locator("body > .file-preview")
        page.wait_for_function(
            "() => document.querySelector('.file-preview img')?.naturalWidth === 1"
        )
        assert page.evaluate("requests.map(r => r.signal.aborted)") == [
            True,
            True,
            False,
        ]
        current = panel.locator("img").get_attribute("src")
        page.evaluate("""() => {
            requests[0].resolve(gif());
            requests[1].reject(new DOMException('Cancelled', 'AbortError'));
            return Promise.all(opens);
        }""")
        assert panel.locator("strong").inner_text() == "Receipt 3"
        assert panel.locator("img").get_attribute("src") == current
        page.evaluate("location.hash = '#/customers'")
        panel.wait_for(state="detached", timeout=4000)
        assert not page.evaluate("document.body.classList.contains('has-file-preview')")
        assert page.evaluate("url => fetch(url).then(() => false, () => true)", current)
    finally:
        page.close()
