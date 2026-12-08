"""The window's shell never scrolls (#1293). A bank register long enough to
scroll, with split entries (each one's "2 accounts" cell carries hidden
text for a screen reader, an absolutely placed span), and an entry posted
from the quick row: the cursor goes back to Payee, centered, and the whole
app moved up about half the window, the status bar left in the middle and
a blank band under it. Every shell box stays at scrollTop 0 and the status
bar at the window's foot, by Enter and by the Post button, in Chromium and,
where it is installed, in WebKit (the macOS window's engine). The API is
stubbed; the page is the real one (tests/test_browser_ui.py's fixtures).

Skipped where playwright's browsers are not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_register_quick_add import CHART  # noqa: E402
from tests.test_browser_ui import _open  # noqa: E402

SHELL = """() => {
    const boxes = { window: document.scrollingElement.scrollTop };
    for (let a = document.getElementById('content').parentElement; a; a = a.parentElement) {
        boxes[a.id || a.tagName.toLowerCase()] = a.scrollTop;
    }
    const bar = document.getElementById('statusbar').getBoundingClientRect();
    return { boxes, bar: Math.round(bar.bottom), window: window.innerHeight,
             content: document.getElementById('content').scrollTop };
}"""


def _entries(n):
    split = [
        {"account_number": "6100", "account_name": "Automobile", "amount": 2},
        {"account_number": "6200", "account_name": "Supplies", "amount": 3},
    ]
    return [
        {
            "transaction_id": 100 + i,
            "date": f"2026-10-{1 + i % 28:02d}",
            "description": f"Entry {i}",
            "reference": "",
            "payee": f"Payee {i}",
            "source_type": "manual",
            "source_link": None,
            "amount": -5,
            "debit": 0,
            "credit": 5,
            "balance": -5 * (i + 1),
            "editable": True,
            "printable": False,
            "voided": False,
            "category_lines": split if i % 10 == 3 else [],
        }
        for i in range(n)
    ]


@pytest.fixture(scope="module", params=["chromium", "webkit"], name="engine")
def engine_fixture(request):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            browser = getattr(p, request.param).launch()
        except Exception as exc:  # the browser is not installed here
            pytest.skip(f"playwright's {request.param} is not available: {exc}")
        yield browser
        browser.close()


@pytest.mark.parametrize("by", ["enter", "post"])
def test_posting_on_a_long_register_leaves_the_shell_where_it_is(engine, by):
    count = {"n": 60}

    def register(route):
        route.fulfill(
            json={
                "account_name": "Checking",
                "account_number": "1000",
                "bank_kind": "bank",
                "entries": _entries(count["n"]),
                "balance": 0,
                "opening_balance": 0,
                "class_name": None,
            }
        )

    def post(route):
        count["n"] += 1
        route.fulfill(status=201, json={"id": count["n"]})

    page = _open(engine, 1920, 1080, "#/")
    try:
        page.route("**/api/banking/check-register*", register)
        page.route("**/api/accounts*", lambda r: r.fulfill(json=CHART))
        page.route(
            "**/api/vendors*", lambda r: r.fulfill(json=[{"id": 1, "name": "Acme"}])
        )
        page.route("**/api/customers*", lambda r: r.fulfill(json=[]))
        page.route("**/api/banking/transactions", post)
        page.goto(page.url.split("#")[0] + "#/banking/1")
        page.wait_for_selector("#qe-category")
        assert page.evaluate(SHELL)["content"] > 0, "the register scrolls"

        for n in range(2):
            page.fill("#qe-payee", "Acme")
            page.select_option("#qe-category", "2")
            page.fill("#qe-out", "25")
            if by == "enter":
                page.press("#qe-out", "Enter")
            else:
                page.click("#reg-quick-entry button:has-text('Post')")
            page.wait_for_function(
                "() => document.getElementById('qe-out').value === ''"
                " && document.activeElement"
                " && document.activeElement.id === 'qe-payee'"
            )
            shell = page.evaluate(SHELL)
            assert set(shell["boxes"].values()) == {0}, (n, shell)
            assert shell["bar"] == shell["window"], (n, shell)
    finally:
        page.close()


def test_a_placed_element_outside_the_shell_gives_the_window_nothing_to_scroll(
    engine,
):
    """<body> holds an absolutely placed element appended to it outside #app
    the way #app holds one inside: scrolled to, it leaves the window still."""
    page = _open(engine, 1280, 600, "#/")
    try:
        page.evaluate(
            "() => { const d = document.createElement('div');"
            " d.style.cssText = 'position:absolute;top:4000px;width:1px;height:1px';"
            " document.body.appendChild(d); d.scrollIntoView(); }"
        )
        shell = page.evaluate(SHELL)
        assert set(shell["boxes"].values()) == {0}, shell
        assert shell["bar"] == shell["window"], shell
    finally:
        page.close()
