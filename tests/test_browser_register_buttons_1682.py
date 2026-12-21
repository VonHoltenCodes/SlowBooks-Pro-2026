"""Register row buttons stay in view at 150% text size with the sidebar open
(#1682): the action column is pinned to the right edge of its scrolling box."""

import copy

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_register_hide_voided import _row  # noqa: E402
from tests.test_browser_register_quick_add import CHART, REGISTER  # noqa: E402
from tests.test_browser_ui import _open  # noqa: E402
from tests.test_theme_contrast import browser_fixture  # noqa: E402,F401


def _register():
    reg = copy.deepcopy(REGISTER)
    reg["entries"] = [
        _row(71, 105836.72, 28000, reconciliation_id=4, cleared=True),
        _row(72, 77836.72, -28000, reference="1042", editable=True, printable=True),
    ]
    return reg


FIT = """() => {
    const box = document.querySelector('#page-content .table-container');
    const edge = box.getBoundingClientRect().right;
    const buttons = [...box.querySelectorAll('tr td:last-child button, tr td:last-child a')]
        .filter(b => b.offsetParent !== null);
    return { buttons: buttons.length,
             past: buttons.filter(b => b.getBoundingClientRect().right > edge + 0.5).length,
             scrolls: box.scrollWidth > box.clientWidth + 1,
             sidebar: !!document.querySelector('#sidebar') && document.querySelector('#sidebar').offsetParent !== null };
}"""


def test_register_actions_stay_in_view_at_150_text_size(browser):
    page = _open(browser, 1024, 768, "#/")
    try:
        reg = _register()
        page.route("**/api/banking/check-register*", lambda r: r.fulfill(json=reg))
        page.route("**/api/accounts*", lambda r: r.fulfill(json=CHART))
        page.goto(page.url.split("#")[0] + "#/banking/1")
        page.wait_for_selector("#page-content tr[data-txn]")
        page.evaluate(
            "() => document.documentElement.setAttribute('data-text-size', '150')"
        )
        page.evaluate(
            "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
        )
        fit = page.evaluate(FIT)
        assert fit["buttons"] >= 3, fit
        assert fit["past"] == 0, fit
        assert fit["sidebar"], fit
    finally:
        page.close()
