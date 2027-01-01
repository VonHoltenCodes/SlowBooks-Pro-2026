"""Start from a template in the New Company dialog (#1961), in Chromium: the
box lists the companies the person may start from, choosing one sets the
Company Type to the template's and stops it taking a choice, and the
request names the template and leaves the type out.

The company list, the templates and the POST are answered here: what the
routes do is tests/test_company_template_1961.py's."""

import json
from urllib.parse import urlsplit

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

LIST = [
    {"name": "Firm Standard", "file": "firm-standard.db", "is_current": True},
    {"name": "Firm Standard Builders", "file": "firm-builders.db", "is_current": False},
]
TEMPLATES = [
    {
        "name": "Firm Standard",
        "file": "firm-standard.db",
        "current": True,
        "company_type": "business",
        "fiscal_calendar": "months",
    },
    {
        "name": "Firm Standard Builders",
        "file": "firm-builders.db",
        "current": False,
        "company_type": "construction",
        "fiscal_calendar": "months",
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
        page.templates = TEMPLATES

        def serve(route):
            url, asked = urlsplit(route.request.url), route.request
            if url.hostname != "testserver":
                return route.abort()
            if url.path == "/api/companies/templates":
                return route.fulfill(json=page.templates)
            if url.path == "/api/companies" and asked.method == "GET":
                return route.fulfill(json=LIST)
            if url.path == "/api/companies" and asked.method == "POST":
                page.posted.append(json.loads(asked.post_data or "{}"))
                return route.fulfill(
                    status=201,
                    json={
                        "success": True,
                        "name": "Juniper Row Bakery",
                        "file": "x.db",
                    },
                )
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


def _open_dialog(page):
    page.goto("http://testserver/#/companies")
    if page.locator("#splash-dismiss").is_visible():
        page.locator("#splash-dismiss").click()
    page.get_by_role("button", name="+ New Company").click()
    page.wait_for_selector("#new-company-type")


def test_start_from_sets_the_type_and_names_the_template(page, seed_accounts):
    _open_dialog(page)
    start = page.locator("#new-company-template")
    assert start.locator("option").all_inner_texts() == [
        "The standard starter for the company type",
        "Firm Standard (this company)",
        "Firm Standard Builders",
    ]
    kind = page.locator("#new-company-type")
    assert kind.is_enabled()

    start.select_option("firm-builders.db")
    assert kind.is_disabled()
    assert kind.input_value() == "construction"
    assert (
        "company it starts from" in page.locator("#new-company-type-note").inner_text()
    )

    # back to the standard starter: the type takes a choice again
    start.select_option("")
    assert kind.is_enabled()

    start.select_option("firm-builders.db")
    page.locator('#modal-body input[name="name"]').fill("Juniper Row Bakery")
    page.get_by_role("button", name="Create Company").click()
    page.wait_for_selector("text=Company created")
    assert page.posted == [
        {
            "name": "Juniper Row Bakery",
            "template": "firm-builders.db",
            "description": "",
        }
    ]


def test_the_standard_starter_sends_the_type_as_before(page, seed_accounts):
    _open_dialog(page)
    page.locator('#modal-body input[name="name"]').fill("Alder Street Toys")
    page.locator("#new-company-type").select_option("nonprofit")
    page.get_by_role("button", name="Create Company").click()
    page.wait_for_selector("text=Company created")
    assert page.posted == [
        {"name": "Alder Street Toys", "company_type": "nonprofit", "description": ""}
    ]


def test_with_no_company_to_start_from_the_box_is_not_drawn(page, seed_accounts):
    page.templates = []
    _open_dialog(page)
    assert page.locator("#new-company-template").count() == 0
    assert page.locator("#new-company-type").is_enabled()
