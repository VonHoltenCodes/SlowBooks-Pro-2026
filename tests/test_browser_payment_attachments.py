"""Attaching files from payments and previewing attachments across record views.

Reuses the contrast sweep's books and harness (tests/test_theme_contrast.py).
Skipped, as one module, where playwright or its Chromium is not installed.
"""

from urllib.parse import urlsplit

import pytest

pytest.importorskip("playwright.sync_api")

from tests.splash import NO_SPLASH  # noqa: E402
from tests.test_field_tickets import LABOR, _construction, _ticket  # noqa: E402
from tests.test_incoming_lien_waivers_1569 import _waiver  # noqa: E402
from tests.test_register_edit_entry import _entry  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _open,
    _served_by,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def test_a_file_attaches_from_a_payment_view(browser, company, client, books, tmp_path):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": books["customer"],
            "date": "2026-09-10",
            "amount": "75.00",
            "method": "Check",
            "check_number": "8801",
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    doc = tmp_path / "cheque-8801.pdf"
    doc.write_bytes(b"%PDF-1.4 cheque")
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/payments")
        page.evaluate(f"async () => {{ await PaymentsPage.view({pid}); }}")
        settle(page, handled)
        box = page.locator("#modal-body .record-attachments")
        assert box.count() == 1
        page.wait_for_function(
            "() => /No attachments/.test(document.querySelector('.record-attachments-list').textContent)"
        )
        box.locator("input[type=file]").set_input_files(str(doc))
        box.locator("button", has_text="Attach").evaluate("b => b.click()")
        page.wait_for_function(
            "() => /cheque-8801\\.pdf/.test(document.querySelector('.record-attachments-list').textContent)"
        )
        listed = client.get(f"/api/attachments/payment/{pid}").json()
        assert [a["filename"] for a in listed] == ["cheque-8801.pdf"]
        page.evaluate("() => closeModal()")
    finally:
        page.close()


def test_bill_preview(browser, company, books):
    page, handled = _open(browser, company)
    try:
        page.evaluate(NO_SPLASH)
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
        page.evaluate("document.documentElement.dataset.textSize = '150'")
        assert panel.bounding_box()["width"] == pytest.approx(width, abs=1)
        panel.locator("input").press("ArrowRight")
        resized = panel.bounding_box()["width"]
        assert resized > width
        page.evaluate("delete document.documentElement.dataset.textSize")
        assert panel.bounding_box()["width"] == pytest.approx(resized, abs=1)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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


def test_preview_from_each_record_view(browser, company, books, seed_accounts):
    _construction(company)
    job = books["job"]
    entry = _entry(company, seed_accounts)
    ticket = _ticket(company, job, [LABOR])
    waiver = _waiver(company, books["vendor"], job_id=job)
    assert waiver.status_code == 201, waiver.text
    notice = company.post(
        "/api/lien-notices",
        json={
            "job_id": job,
            "sender_name": "Gravel & Stone Supply",
            "notice_kind": "preliminary",
        },
    )
    assert notice.status_code == 201, notice.text
    cases = [
        ("bill", books["bill"], "#/bills", "id => BillsPage.view(id)"),
        ("invoice", books["sent"], "#/invoices", "id => InvoicesPage.view(id)"),
        ("payment", books["payment"], "#/payments", "id => PaymentsPage.view(id)"),
        (
            "expense",
            books["expense"],
            "#/expenses",
            "id => ExpensesPage.showDetail(id)",
        ),
        (
            "cc_charge",
            books["cc_charge"],
            "#/cc-charges",
            "id => CCChargesPage.showFiles(id)",
        ),
        ("journal_entry", books["journal"], "#/journal", "id => JournalPage.view(id)"),
        (
            "bank_entry",
            entry["id"],
            "#/banking",
            f"id => BankingPage.editEntry(id, {books['checking']})",
        ),
        (
            "incoming_lien_waiver",
            waiver.json()["id"],
            f"#/jobs/{job}",
            "id => LienPapers.waiverForm(id)",
        ),
        (
            "lien_notice",
            notice.json()["id"],
            f"#/jobs/{job}",
            f"id => LienPapers.noticeForm(id, {job})",
        ),
        (
            "field_ticket",
            ticket["id"],
            f"#/jobs/{job}",
            """async id => {
            await JobsPage.setTab('fieldtickets');
            await FieldTickets.edit(id);
        }""",
        ),
    ]
    page, handled = _open(browser, company)
    try:
        page.evaluate(NO_SPLASH)
        image = page.screenshot(clip={"x": 0, "y": 0, "width": 64, "height": 64})
        for kind, record_id, route, open_record in cases:
            name = f"{kind} receipt.png"
            upload = company.post(
                f"/api/attachments/{kind}/{record_id}",
                files={"file": (name, image, "image/png")},
            )
            assert upload.status_code == 201, upload.text
            _visit(page, handled, route)
            page.evaluate(open_record, record_id)
            settle(page, handled)
            link = page.get_by_role("link", name=name, exact=True)
            expected_path = f"/api/attachments/download/{upload.json()['id']}"
            assert link.get_attribute("href", timeout=5000) == expected_path
            link.click(timeout=5000)
            panel = page.locator(".file-preview")
            assert panel.locator("strong").text_content(timeout=5000) == name
            assert panel.get_by_text("Download").get_attribute("href") == link.evaluate(
                "a => a.href"
            )
            page.wait_for_function(
                "() => document.querySelector('.file-preview img')?.naturalWidth === 64",
                timeout=5000,
            )
            page.keyboard.press("Escape")
            assert panel.count() == 0, kind
            assert link.evaluate("a => a === document.activeElement"), kind
    finally:
        page.close()


PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff\xff\x7f\x00"
    b"\t\xfb\x03\xfd\x05CE\xca\x00\x00\x00\x00IEND\xaeB`\x82"
)
DRAWN = "() => document.querySelector('.file-preview img')?.naturalWidth > 0"


def _attach(company, kind, record, *names):
    for name in names:
        pdf = name.endswith(".pdf")
        file = (
            name,
            b"%PDF-1.4\n%%EOF" if pdf else PNG,
            "application/pdf" if pdf else "image/png",
        )
        r = company.post(f"/api/attachments/{kind}/{record}", files={"file": file})
        assert r.status_code == 201, r.text


def _open_bill(page, handled, bill):
    page.evaluate(NO_SPLASH)
    _visit(page, handled, "#/bills")
    page.evaluate("id => BillsPage.view(id)", bill)
    settle(page, handled)


def test_the_desktop_window_previews_images_and_hands_pdfs_to_its_viewer(
    browser, company, books
):
    """The desktop window's web view takes an attachment answer without the
    desktop header as a download, can't frame a PDF on every system, and
    hands a new tab to a browser that can't open this page's blob:."""
    page, handled = _open(browser, company)
    try:
        _attach(company, "bill", books["bill"], "Receipt.png", "Invoice.pdf")
        _open_bill(page, handled, books["bill"])
        page.evaluate("""() => {
            window.viewed = [];
            window.pywebview = {api: {
                open_document_pdf: async (...args) => { viewed.push(args); return {}; },
            }};
        }""")

        def download(route):
            # the test server's stand-in drops the request's own headers
            sent = route.request.headers.get("x-slowbooks-desktop")
            r = company.get(
                urlsplit(route.request.url).path,
                headers={"X-Slowbooks-Desktop": sent} if sent else {},
            )
            route.fulfill(status=200, headers=dict(r.headers), body=r.content)

        page.route("**/api/attachments/download/*", download)
        panel = page.locator(".file-preview")
        with page.expect_request("**/api/attachments/download/*") as sent:
            page.get_by_text("Receipt.png", exact=True).click()
        assert sent.value.headers.get("x-slowbooks-desktop") == "1"
        page.wait_for_function(DRAWN)
        assert panel.get_by_text("New tab").is_hidden()
        assert panel.get_by_text("Download", exact=True).is_visible()
        page.keyboard.press("Escape")

        page.get_by_text("Invoice.pdf", exact=True).focus()
        page.keyboard.press("Enter")
        page.wait_for_function("() => viewed.length === 1")
        assert page.evaluate("viewed[0][0]") == "Invoice.pdf"
        assert page.evaluate("viewed[0][2]") == "Documents"
        assert panel.count() == 0
    finally:
        page.close()


def test_a_pdf_frame_the_browser_refuses_says_so(browser, company, books):
    """WebKit reports a PDF viewer and still refuses the frame. The refusal
    here is this browser's own, by a policy added to the page."""
    page, handled = _open(browser, company)
    try:
        _attach(company, "bill", books["bill"], "Invoice.pdf")
        _open_bill(page, handled, books["bill"])
        page.evaluate(
            "Object.defineProperty(navigator, 'pdfViewerEnabled', {value: true})"
        )
        panel = page.locator(".file-preview")
        pdf = page.get_by_text("Invoice.pdf", exact=True)
        pdf.click()
        frame = panel.locator("[role=status] iframe")
        frame.wait_for(timeout=4000)
        assert panel.locator("iframe").count() == 1  # the trial frame is gone
        page.keyboard.press("Escape")

        page.evaluate("""() => {
            const rule = document.createElement('meta');
            rule.httpEquiv = 'Content-Security-Policy';
            rule.content = "frame-src 'none'";
            document.head.append(rule);
        }""")
        pdf.click()
        panel.get_by_text("PDF preview unavailable", exact=False).wait_for(timeout=4000)
        assert panel.locator("iframe").count() == 0
        assert panel.get_by_text("Download", exact=True).is_visible()
    finally:
        page.close()


def test_a_pdf_viewer_never_keeps_the_keyboard(browser, company, books):
    page, handled = _open(browser, company)
    try:
        _attach(company, "bill", books["bill"], "Invoice.pdf")
        _open_bill(page, handled, books["bill"])
        page.evaluate(
            "Object.defineProperty(navigator, 'pdfViewerEnabled', {value: true})"
        )
        panel = page.locator(".file-preview")
        page.get_by_text("Invoice.pdf", exact=True).click()
        frame = panel.locator("[role=status] iframe")
        frame.wait_for(timeout=4000)
        # no key pressed in a PDF viewer reaches the app: Tab passes it by,
        # and a viewer that takes the focus by itself gives it back
        stops = page.evaluate(
            "() => _tabStops(document.getElementById('modal'), null).map(el => el.tagName)"
        )
        assert "IFRAME" not in stops and "BUTTON" in stops
        page.mouse.move(2, 2)
        frame.evaluate("el => el.focus()")
        page.wait_for_function(
            "() => document.activeElement === document.querySelector('.file-preview button')"
        )
        page.keyboard.press("Escape")
        assert panel.count() == 0
    finally:
        page.close()


def test_deleting_the_file_on_show_closes_its_preview(browser, company, books):
    page, handled = _open(browser, company)
    try:
        _attach(company, "bill", books["bill"], "Kept.png", "Other.png")
        _open_bill(page, handled, books["bill"])
        panel = page.locator(".file-preview")
        page.get_by_text("Kept.png", exact=True).click()
        page.wait_for_function(DRAWN)

        def delete(name):
            row = page.locator("#bill-attachments-list > div", has_text=name)
            # by the keyboard's way in: the preview may lie over the row
            row.get_by_role("button", name="Delete attachment").focus()
            page.keyboard.press("Enter")
            page.locator(".choice-overlay .btn-danger").click()
            row.wait_for(state="detached", timeout=4000)

        delete("Other.png")
        assert panel.locator("strong").inner_text() == "Kept.png"
        delete("Kept.png")
        assert panel.count() == 0
        assert page.locator("#modal-overlay").is_visible()
    finally:
        page.close()


def test_escape_closes_an_open_list_before_the_preview(
    browser, company, books, seed_accounts
):
    entry = _entry(company, seed_accounts)
    page, handled = _open(browser, company)
    try:
        _attach(company, "bank_entry", entry["id"], "Receipt.png")
        page.evaluate(NO_SPLASH)
        _visit(page, handled, "#/banking")
        page.evaluate(
            "ids => BankingPage.editEntry(ids[0], ids[1])",
            [entry["id"], books["checking"]],
        )
        settle(page, handled)
        page.get_by_text("Receipt.png", exact=True).click()
        page.wait_for_function(DRAWN)
        panel = page.locator(".file-preview")
        box = page.locator("#modal-body [role=combobox]:visible").first
        box.focus()
        page.keyboard.press("ArrowDown")
        assert box.get_attribute("aria-expanded") == "true"
        page.keyboard.press("Escape")
        assert box.get_attribute("aria-expanded") == "false"
        assert panel.count() == 1
        page.keyboard.press("Escape")
        assert panel.count() == 0
        assert page.locator("#modal-overlay").is_visible()
        page.keyboard.press("Escape")
        assert page.locator("#modal-overlay").is_hidden()
    finally:
        page.close()
