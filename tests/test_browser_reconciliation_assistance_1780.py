"""Real SPA evidence and exception views, with deterministic API fixtures."""

import json
import shutil

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from tests.test_browser_reconcile_sort import _page  # noqa: E402


@pytest.fixture
def browser():
    with sync_api.sync_playwright() as playwright:
        try:
            chromium = playwright.chromium.launch()
        except Exception:
            executable = shutil.which("chromium") or shutil.which("chromium-browser")
            if not executable:
                pytest.skip("Chromium not installed")
            try:
                chromium = playwright.chromium.launch(executable_path=executable)
            except Exception as exc:
                pytest.skip(f"Chromium cannot start: {exc}")
        yield chromium
        chromium.close()


def test_exceptions_and_evidence_review(browser):
    page, posted = _page(browser)
    page.route(
        "**/api/banking/reconciliations/7/exceptions",
        lambda r: r.fulfill(
            json={
                "statement_date": "2026-09-30",
                "register_balance": "23.50",
                "difference": "1.50",
                "cleared_count": 2,
                "ledger_count": 3,
                "outstanding_count": 1,
                "outstanding": [
                    {
                        "age_days": 30,
                        "payee": "<Check Vendor>",
                        "reference": "1002",
                        "amount": "-10.00",
                        "source_link": "/#/journal/1",
                    }
                ],
                "unmatched_count": 1,
                "unmatched": [
                    {
                        "id": 9,
                        "date": "2026-09-01",
                        "payee": "Check Vendor",
                        "reference": "1002",
                        "amount": "-10.00",
                    }
                ],
                "potential_duplicate_count": 1,
                "potential_duplicate_statement_ids": [9],
                "missing_check_image_count": 1,
            }
        ),
    )
    page.get_by_role("button", name="Review exceptions").click()
    page.get_by_text("Reconciliation exception review", exact=True).wait_for()
    assert page.get_by_text("<Check Vendor>", exact=True).is_visible()
    assert page.get_by_text("1002 · Possible duplicate", exact=True).is_visible()
    assert page.get_by_text("Register balance", exact=True).is_visible()
    assert posted == []
    page.evaluate("() => closeModal()")
    suggestion = {
        "candidates": [
            {
                "line_id": 5,
                "date": "2026-09-01",
                "payee": "<Vendor>",
                "reference": "1002",
                "score": 95,
                "reasons": ["Exact amount and direction", "Matching reference"],
                "image_attachment_ids": [8],
            }
        ],
        "ambiguous": True,
        "truncated": False,
        "groups_truncated": False,
        "groups": [
            {"statement_ids": [9], "ledger_line_ids": [5, 6], "amount": "10.00"}
        ],
    }
    page.route(
        "**/api/banking/transactions/9/assisted-matches?*",
        lambda r: r.fulfill(json=suggestion),
    )

    def decide(route):
        posted.append(json.loads(route.request.post_data))
        route.fulfill(json={"decision": "reject", "line_id": 5})

    page.route("**/api/banking/transactions/9/assisted-decision", decide)
    page.evaluate(
        "() => { window.askConfirm = async () => true; return BankingPage.showAssistedMatches(9,1); }"
    )
    page.get_by_text("Evidence-assisted suggestions", exact=True).wait_for()
    assert page.get_by_text("<Vendor>", exact=False).is_visible()
    assert (
        page.get_by_role("link", name="Image #8").get_attribute("href")
        == "/api/attachments/download/8"
    )
    assert page.get_by_text(
        "Possible grouped matches — advisory only", exact=True
    ).is_visible()
    assert posted == []
    with page.expect_response("**/api/banking/transactions/9/assisted-decision"):
        page.get_by_role("button", name="Record rejection").click()
    assert posted == [{"line_id": 5, "days": "30", "decision": "reject"}]
    page.close()
