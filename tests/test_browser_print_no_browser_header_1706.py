"""Chromium's own header and footer stay off every print page (#1706), and
nothing on the sheet moves for it.

Printed from the window, a document carried the web view's date and title
above it and http://127.0.0.1:<port>/print/<token> below. The print page's
four empty corner boxes keep them off. Each printed template is laid out by
Chromium three ways: as it was, with its own header and footer switched off
in the print dialog (the sheet as it should be); as it is now, with them on;
and as it is now, with them off. The three have the same pages, pixel for
pixel.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import base64
import shutil
import subprocess

import pytest

pytest.importorskip("playwright.sync_api")
pytest.importorskip("weasyprint")

from playwright.sync_api import sync_playwright  # noqa: E402

from app.routes._print import print_html  # noqa: E402
from tests import test_print_text_never_widens as text  # noqa: E402

RULE = (
    '<style>@page{@top-left-corner{content:""}@top-right-corner{content:""}'
    '@bottom-left-corner{content:""}@bottom-right-corner{content:""}}</style>'
)
# the kind of address the desktop window opens a sheet at (#823)
ADDRESS = "http://127.0.0.1:3001/print/" + "Zq" * 21
TITLE = "Zqtitlezq"


@pytest.fixture(scope="module")
def printer():
    if not shutil.which("pdftoppm") or not shutil.which("pdftotext"):
        pytest.skip("poppler's pdftoppm and pdftotext are not installed")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # no browser installed on this machine
            pytest.skip(f"Chromium is not available: {exc}")
        page = browser.new_page()
        sheet = {}
        page.route(
            "**/*",
            lambda route: (
                route.fulfill(content_type="text/html", body=sheet["html"])
                if route.request.url == ADDRESS
                else route.abort()
            ),
        )
        session = page.context.new_cdp_session(page)

        def printed(html, headers):
            """The sheet as a PDF. With empty templates Chromium prints its
            own header and footer, as the print dialog does."""
            sheet["html"] = html.replace("window.print()", "void 0")
            page.goto(ADDRESS)
            page.evaluate("(title) => { document.title = title; }", TITLE)
            made = session.send(
                "Page.printToPDF",
                {
                    "displayHeaderFooter": headers,
                    "headerTemplate": "",
                    "footerTemplate": "",
                    "preferCSSPageSize": True,
                    "printBackground": True,
                },
            )
            return base64.b64decode(made["data"])

        yield printed
        browser.close()


def _pixels(pdf, folder):
    """Each page of the PDF as a picture, 100 dots to the inch."""
    for old in folder.glob("sheet*"):
        old.unlink()
    subprocess.run(
        ["pdftoppm", "-r", "100", "-", str(folder / "sheet")],
        input=pdf,
        capture_output=True,
        check=True,
    )
    pages = [f.read_bytes() for f in sorted(folder.glob("sheet*.ppm"))]
    assert pages and all(len(set(page[20:])) > 1 for page in pages[:1])
    return pages


def _words(pdf):
    return subprocess.run(
        ["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, check=True
    ).stdout.decode()


@pytest.mark.parametrize("kind", list(text.MAKERS))
def test_a_print_page_has_no_browser_header_and_nothing_moves(
    client, seed_accounts, db_session, printer, monkeypatch, tmp_path, kind
):
    from app.services import pdf_service

    drawn = {"html": []}
    monkeypatch.setattr(
        pdf_service, "_write_pdf", lambda html: drawn["html"].append(html) or b"%PDF-"
    )
    text._settings(client, text._ordinary)
    pages = text._draw(
        client, drawn, text.MAKERS[kind], seed_accounts, db_session, text._ordinary
    )
    assert pages
    for what, html in pages:
        now = print_html(html)
        assert now.count(RULE) == 1
        before = now.replace(RULE, "")
        sheet = _pixels(printer(before, headers=False), tmp_path)
        shown = printer(now, headers=True)
        assert TITLE not in _words(shown), f"{what}: the browser's header prints"
        assert "127.0.0.1" not in _words(shown), f"{what}: its footer prints"
        assert _pixels(shown, tmp_path) == sheet, f"{what}: the printed sheet changed"
        assert (
            _pixels(printer(now, headers=False), tmp_path) == sheet
        ), f"{what}: it moved"


def test_the_browser_header_would_print_without_the_rule(printer, tmp_path):
    """What the test above looks for is what Chromium prints, and its
    pictures tell a sheet with the header from one without, and one whose
    margin moved by a hundredth of an inch from one whose did not."""
    html = print_html(
        "<html><head><style>@page{size:letter;margin:0.6in 0.75in}</style></head>"
        "<body><p>A sheet</p></body></html>"
    )
    said = _words(printer(html.replace(RULE, ""), headers=True))
    assert TITLE in said and "127.0.0.1" in said
    said = _words(printer(html, headers=True))
    assert TITLE not in said and "127.0.0.1" not in said and "A sheet" in said
    sheet = _pixels(printer(html, headers=False), tmp_path)
    assert _pixels(printer(html.replace(RULE, ""), headers=True), tmp_path) != sheet
    moved = html.replace("margin:0.6in", "margin:0.61in")
    assert _pixels(printer(moved, headers=False), tmp_path) != sheet
