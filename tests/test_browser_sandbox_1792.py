"""The developer sandbox on the Companies page (#1792), in Chromium: the
button beside the sample company's, the construction sandbox's beside it
(#1897), the badge and Reset on a sandbox's card and on no other, the
question before a reset, and the line at the top of the page while a sandbox
is the company open.

The company list and the two POSTs are answered here: what the routes do is
tests/test_sandbox_1792.py's."""

import json
from urllib.parse import urlsplit

import pytest

from app.models.settings import Settings
from app.seed.sandbox_books import SANDBOX_KEY

sync_api = pytest.importorskip("playwright.sync_api")

SANDBOX = "Developer sandbox: Example Property Services"
LIST = [
    {"name": "Harbor Books", "file": "harbor.db", "is_current": True},
    {"name": "Smith Plumbing", "file": "smith.db", "is_current": False},
    {
        "name": SANDBOX,
        "file": "developer-sandbox.db",
        "is_current": False,
        "sandbox": True,
    },
]


@pytest.fixture
def page(client):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.posted = []

        def serve(route):
            url, asked = urlsplit(route.request.url), route.request
            if url.hostname != "testserver":
                return route.abort()
            if url.path == "/api/companies":
                return route.fulfill(json=LIST)
            if url.path.startswith("/api/companies/sandbox"):
                page.posted.append((url.path, json.loads(asked.post_data or "{}")))
                return route.fulfill(json={"success": True, "name": SANDBOX})
            answer = client.request(
                asked.method,
                url.path + (f"?{url.query}" if url.query else ""),
                content=asked.post_data_buffer,
                headers={
                    "Content-Type": asked.headers.get(
                        "content-type", "application/json"
                    )
                },
            )
            route.fulfill(
                status=answer.status_code,
                body=answer.content,
                content_type=answer.headers.get(
                    "content-type", "application/octet-stream"
                ),
            )

        page.route("**/*", serve)
        yield page
        browser.close()


def _open(page):
    page.goto("http://testserver/#/companies")
    if page.locator("#splash-dismiss").is_visible():
        page.locator("#splash-dismiss").click()
    page.wait_for_selector("text=Make a developer sandbox")


def test_make_and_reset_from_the_companies_page(page, seed_accounts):
    _open(page)
    assert page.locator("#sandbox-banner").count() == 0
    assert page.locator("[data-sandbox]").count() == 1
    reset = page.get_by_role("button", name=f"Reset {SANDBOX}")
    assert page.get_by_role("button", name="Reset").count() == 1

    # Cancel leaves it alone
    reset.click()
    page.wait_for_selector("text=Everything entered in it is erased")
    page.get_by_role("button", name="Cancel").click()
    assert page.posted == []

    reset.click()
    page.get_by_role("button", name="OK", exact=True).click()
    page.wait_for_selector("text=is back to its starting state")
    page.get_by_role("button", name="Make a developer sandbox").click()
    page.wait_for_selector(f"text={SANDBOX} was created")
    # the construction one (#1897) is asked for by its kind, from its own
    # button beside the first
    with page.expect_response("**/api/companies/sandbox"):
        page.get_by_role("button", name="Make a construction sandbox").click()
    page.wait_for_selector("text=Entering a made-up contractor's books")
    # the page is drawn again with both buttons as they were
    page.get_by_role("button", name="Make a construction sandbox").wait_for()
    assert page.get_by_role("button", name="Make a developer sandbox").count() == 1
    assert page.posted == [
        ("/api/companies/sandbox/reset", {"company": "developer-sandbox.db"}),
        ("/api/companies/sandbox", {}),
        ("/api/companies/sandbox", {"kind": "construction"}),
    ]


def test_the_banner_is_on_a_sandbox(page, db_session, seed_accounts):
    db_session.add(Settings(key=SANDBOX_KEY, value="1"))
    db_session.commit()
    _open(page)
    said = page.locator("#sandbox-banner").inner_text()
    assert said.startswith("Developer sandbox:")
