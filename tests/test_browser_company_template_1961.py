"""Start from a template in the New Company dialog (#1961), in Chromium: the
box lists the companies the person may start from, choosing one sets the
Company Type to the template's and stops it taking a choice, and the
request names the template and leaves the type out.

And New companies from a spreadsheet: the preview table with each row's
problems, nothing sent before the confirm, one request a row in order, a
refused row beside the made ones, and the report.

The company list, the templates, the preview and the POSTs are answered
here: what the routes do is tests/test_company_template_1961.py's and
tests/test_company_bulk_1961.py's."""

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


def _row(row, name, **more):
    out = {
        "row": row,
        "name": name,
        "file": "",
        "entity_type": "",
        "entity_label": "",
        "company_type": "",
        "company_type_label": "Business",
        "month": "",
        "month_label": "",
        "template": "",
        "template_name": "",
        "problems": [],
        "ok": True,
    }
    out.update(more)
    return out


PREVIEW = {
    "columns": [
        "Company Name",
        "Legal Entity",
        "Company Type",
        "First Month of Fiscal Year",
        "Start From",
    ],
    "unknown_columns": ["Notes"],
    "rows": [
        _row(
            2,
            "Juniper Row Bakery",
            entity_type="s_corp",
            entity_label="S corporation",
            month="7",
            month_label="July",
            template="firm-standard.db",
            template_name="Firm Standard",
        ),
        _row(3, "Alder Street Toys", company_type="nonprofit"),
        _row(
            4,
            "Firm Standard",
            problems=["A company named 'Firm Standard' already exists."],
            ok=False,
        ),
        _row(5, "Cedar Point Arts"),
    ],
    "ready": 3,
    "refused": 1,
    "limit": 500,
}


@pytest.fixture
def page(client):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.posted = []
        page.reports = []
        page.templates = TEMPLATES

        def serve(route):
            url, asked = urlsplit(route.request.url), route.request
            if url.hostname != "testserver":
                return route.abort()
            if url.path == "/api/companies/templates":
                return route.fulfill(json=page.templates)
            if url.path == "/api/companies" and asked.method == "GET":
                return route.fulfill(json=LIST)
            if url.path == "/api/companies/bulk/preview":
                return route.fulfill(json=PREVIEW)
            if url.path == "/api/companies/bulk/report":
                page.reports.append(json.loads(asked.post_data or "{}"))
                return route.fulfill(
                    body="Row,Company Name,Result,File,Details\n",
                    content_type="text/csv",
                )
            if url.path == "/api/companies" and asked.method == "POST":
                body = json.loads(asked.post_data or "{}")
                page.posted.append(body)
                if body.get("name") == "Alder Street Toys":
                    return route.fulfill(
                        status=400,
                        json={"detail": "The company could not be filled in."},
                    )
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


def _open_bulk(page):
    page.goto("http://testserver/#/companies/bulk")
    if page.locator("#splash-dismiss").is_visible():
        page.locator("#splash-dismiss").click()
    page.wait_for_selector("#bulk-companies-file")


def test_the_button_on_company_files_opens_the_page(page, seed_accounts):
    page.goto("http://testserver/#/companies")
    if page.locator("#splash-dismiss").is_visible():
        page.locator("#splash-dismiss").click()
    page.get_by_role("link", name="New companies from a spreadsheet…").click()
    page.wait_for_selector("#bulk-companies-file")
    assert "at most 500 companies" in page.locator("#page-content").inner_text()
    assert (
        page.get_by_role("link", name="Blank sheet (Excel)")
        .get_attribute("href")
        .endswith("/api/companies/bulk/blank.xlsx")
    )


def test_preview_confirm_run_and_report(page, seed_accounts):
    _open_bulk(page)
    page.locator("#bulk-companies-file").set_input_files(
        {"name": "clients.csv", "mimeType": "text/csv", "buffer": b"Company Name\n"}
    )
    page.get_by_role("button", name="Preview").click()
    page.wait_for_selector("text=Nothing has been made yet.")
    results = page.locator("#bulk-companies-results")
    said = results.inner_text()
    assert "3 companies are ready to make" in said
    assert "1 row has a problem and will not be made" in said
    assert "Not read (no such column in the blank sheet): Notes." in said
    rows = results.locator("tbody tr")
    assert rows.count() == 4
    assert "A company named 'Firm Standard' already exists." in rows.nth(2).inner_text()
    assert "Firm Standard" in rows.nth(0).inner_text()  # the template's name
    assert page.posted == []

    # Cancel at the confirm sends nothing
    page.get_by_role("button", name="Make 3 companies").click()
    page.get_by_role("button", name="Cancel").click()
    assert page.posted == []

    page.get_by_role("button", name="Make 3 companies").click()
    page.get_by_role("button", name="OK", exact=True).click()
    page.wait_for_selector("text=Done.")
    assert page.posted == [
        {
            "name": "Juniper Row Bakery",
            "template": "firm-standard.db",
            "fiscal_year_start_month": 7,
            "entity_type": "s_corp",
        },
        {"name": "Alder Street Toys", "company_type": "nonprofit"},
        {"name": "Cedar Point Arts"},
    ]
    said = results.inner_text()
    assert "2 made, 2 refused" in said
    assert "The company could not be filled in." in rows.nth(1).inner_text()
    assert "Made" in rows.nth(3).inner_text()
    # the run is over: no second Make button
    assert page.get_by_role("button", name="Make 3 companies").count() == 0

    with page.expect_response("**/api/companies/bulk/report"):
        page.get_by_role("button", name="Save report (CSV)").click()
    sent = page.reports[0]["rows"]
    assert [(r["row"], r["result"]) for r in sent] == [
        (2, "made"),
        (3, "refused"),
        (4, "refused"),
        (5, "made"),
    ]
    assert sent[0]["details"] == "Started from Firm Standard."
    assert "already exists" in sent[2]["details"]
