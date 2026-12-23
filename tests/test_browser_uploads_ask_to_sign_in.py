"""An upload sent after the sign-in has ended opens the sign-in box, in a browser.

Dry Run and Import on Interoperability send their file with fetch()
itself, and when the sign-in had ended the page showed "Not authenticated"
in red and nothing else. The page is the real one
(tests/test_browser_ui.py's fixtures); the server's answers to the upload
and to the sign-in status are the ones an ended sign-in gets.
"""

import json

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_ui import _open  # noqa: E402
from tests.test_browser_ui import browser  # noqa: E402,F401

REPORT = "Type,Date,Num,Name,Memo,Split,Debit,Credit\n"


def test_dry_run_with_an_ended_sign_in_opens_the_sign_in_box(browser):  # noqa: F811
    page = _open(browser, 1280, 800, "#/iif")
    try:
        page.wait_for_selector("#qbcsv-dry-run-btn")
        sent = []

        def refused(route):
            sent.append(route.request.url)
            route.fulfill(
                status=401,
                content_type="application/json",
                body=json.dumps({"detail": "Not authenticated"}),
            )

        page.route("**/api/csv/import/qb-report*", refused)
        page.route(
            "**/api/auth/status",
            lambda r: r.fulfill(
                content_type="application/json",
                body=json.dumps(
                    {
                        "authenticated": False,
                        "setup_needed": False,
                        "multi_user": False,
                        "company_name": "Lantern Hill Arts",
                    }
                ),
            ),
        )
        page.set_input_files(
            "#qbcsv-file-input",
            {"name": "report.csv", "mimeType": "text/csv", "buffer": REPORT.encode()},
        )
        page.click("#qbcsv-dry-run-btn")
        page.wait_for_selector("#auth-overlay #auth-form")
        assert len(sent) == 1, "the upload is sent once, and not again by itself"
        said = page.evaluate(
            "() => [...document.querySelectorAll('.toast')].map(t => t.textContent)"
        )
        assert not [t for t in said if "authenticated" in t.lower()], said
        assert page.evaluate(
            "() => !document.getElementById('qbcsv-import-result').textContent.trim()"
        )
    finally:
        page.close()
