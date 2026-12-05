"""A list row opens on a double-click and on Enter (#1317): how it is wired.

One delegated handler (app/static/js/row_open.js) opens a row by clicking
the row's own View button, or its Edit button where it has no View, so no
list page wires a double-click of its own. What the handler does is tried in
tests/js/row_open_1317.test.cjs and, in a real browser, in
tests/test_browser_row_open_1317.py; here, the page's side of it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"
CSS = ROOT / "app" / "static" / "css"


def _js(name):
    return (JS / name).read_text(encoding="utf-8")


def test_the_page_loads_row_open_after_utils_and_before_the_app():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    script = '<script src="/static/js/row_open.js"></script>'
    assert html.count(script) == 1
    # it asks utils.js whether a button is drawn (_drawn)
    assert html.index("/static/js/utils.js") < html.index(script)
    assert html.index(script) < html.index("/static/js/app.js")
    assert "typeof _drawn === 'function'" in _js("row_open.js")
    assert re.search(r"^function _drawn\(", _js("utils.js"), re.M)


def test_one_handler_for_every_list_and_no_page_wires_its_own():
    row_open = _js("row_open.js")
    for wired in (
        "document.addEventListener('click', RowOpen.onClick)",
        "document.addEventListener('dblclick', RowOpen.onDblClick)",
        "document.addEventListener('keydown', RowOpen.onKeydown)",
    ):
        assert wired in row_open, wired
    # the row's own button is clicked: the row opens as the button opens it
    assert "opener.click();" in row_open
    for path in sorted(JS.glob("*.js")):
        if path.name in ("row_open.js", "chart.umd.js"):
            continue
        assert "dblclick" not in path.read_text(encoding="utf-8"), path.name


def test_view_comes_before_edit_and_a_row_can_name_its_opener():
    row_open = _js("row_open.js")
    labels = re.search(r"LABELS: \[(.*?)\],", row_open, re.S).group(1)
    assert labels.index("View") < labels.index("Details") < labels.index("Edit")
    assert labels.index("Open") < labels.index("Edit")
    assert "data-row-open" in row_open
    # a selected row is focused by script, never a Tab stop of its own
    assert "row.setAttribute('tabindex', '-1')" in row_open
    assert "'tabindex', '0'" not in row_open


def test_a_vendor_credit_row_has_a_view_button():
    """The list had Apply and Void only: no way to open a credit (#1317)."""
    js = _js("vendor_credits.js")
    row = js[js.index("row: c =>") : js.index("async view(id)")]
    view = 'onclick="VendorCreditsPage.view(${c.id})">View</button>'
    assert row.count(view) == 1
    # first among the row's buttons, on a void credit too
    assert row.index(view) < row.index("VendorCreditsPage.showApply(")
    assert row.index(view) < row.index("c.status !== 'void'")
    # View reads; a read-only sign-in keeps it
    app = _js("app.js")
    writes = app[app.index("WRITE_ACTIONS") : app.index("hideWriteControls(root)")]
    assert "'VendorCreditsPage.view'" not in writes


def test_the_rows_that_open_on_one_click_keep_their_own_click():
    """Customers, Vendors and Jobs open on the first click, as before; a job
    row still opens the job's own page, not a dialog."""
    assert 'onclick="CustomersPage.showDetails(${c.id})"' in _js("customers.js")
    assert 'onclick="VendorsPage.showDetails(${v.id})"' in _js("vendors.js")
    assert '<tr class="clickable" onclick="App.navigate(\'#/jobs/${j.id}\')">' in _js(
        "jobs.js"
    )
    # and RowOpen leaves a row with a click of its own alone
    assert "!row.hasAttribute('onclick')" in _js("row_open.js")


def test_the_selected_row_is_drawn_in_both_themes():
    light = (CSS / "style.css").read_text(encoding="utf-8")
    dark = (CSS / "dark.css").read_text(encoding="utf-8")
    assert "tbody tr.row-open:focus { background: #e8f0f8; }" in light
    assert (
        '[data-theme="dark"] tbody tr.row-open:focus { background: #222838; }' in dark
    )
    # as the row under the pointer: the same grounds, the same status colors
    assert "tbody tr:hover { background: #e8f0f8; }" in light
    assert '[data-theme="dark"] tbody tr:hover { background: #222838; }' in dark
    band = light[light.index("tbody tr.row-open:focus > td") :]
    assert "var(--focus-ring)" in band[: band.index("}")]
