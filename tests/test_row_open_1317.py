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
        # dialog_frame.js: a double-click on a dialog's title bar fills the
        # window (#1835); that is the dialog's frame, not a row of a list
        if path.name in ("row_open.js", "chart.umd.js", "dialog_frame.js"):
            continue
        assert "dblclick" not in path.read_text(encoding="utf-8"), path.name


def test_view_comes_before_edit_and_a_row_can_name_its_opener():
    row_open = _js("row_open.js")
    labels = re.search(r"LABELS: \[(.*?)\],", row_open, re.S).group(1)
    assert labels.index("View") < labels.index("Details") < labels.index("Edit")
    assert labels.index("Open") < labels.index("Edit")
    assert "data-row-open" in row_open
    # a list's one Tab stop among its rows (a roving tabindex): its selected
    # row, else its first that opens; set again before every Tab, in the
    # capture, ahead of the dialog's own Tab
    rove = row_open[row_open.index("    rove(body) {") :]
    rove = rove[: rove.index("\n    },")]
    assert (
        "stop = chosen && RowOpen.opens(chosen) ? chosen\n"
        "                : RowOpen._from(body.firstElementChild, 'nextElementSibling');"
        in rove
    )
    assert "RowOpen._tab(was, '-1')" in rove and "RowOpen._tab(stop, '0')" in rove
    # one or two rows a Tab, never every row (#663): a list keeps its stop,
    # and one nothing has changed in (a MutationObserver says) is not read
    assert "for (const r of body.children)" not in row_open
    assert "[...body.children]" not in row_open
    assert "RowOpen._known.has(body)" in rove
    assert "new MutationObserver(RowOpen._changed)" in row_open
    # a press on a row leaves the focus where it lands (2.22.0): the row is
    # not focusable for the press, and the release gives its stop back
    press = row_open[row_open.index("    onMouseDown(e) {") :]
    press = press[: press.index("\n    },")]
    assert "row.removeAttribute('tabindex');" in press
    assert "document.addEventListener('mouseup', RowOpen.onMouseUp, true);" in row_open
    assert "document.addEventListener('keydown', RowOpen.onTabKey, true);" in row_open
    assert (
        "if (e.key === 'Tab' && !e.altKey && !e.ctrlKey && !e.metaKey) RowOpen.roveAll();"
        in (row_open)
    )
    # the keys are the row's while the row itself has the focus, or the
    # page's after a click on the row (the click leaves the focus there)
    keys = row_open[row_open.index("    onKeydown(e) {") :]
    keys = keys[: keys.index("\n    },")]
    assert (
        "e.target && e.target.tagName === 'TR' ? RowOpen.row(e.target) : null" in keys
    )
    assert "RowOpen._clickedFor(e.target)" in keys
    for key in (
        "ArrowDown: () => RowOpen._from(row.nextElementSibling, 'nextElementSibling')",
        "ArrowUp: () => RowOpen._from(row.previousElementSibling, 'previousElementSibling')",
        "Home: () => RowOpen._from(body.firstElementChild, 'nextElementSibling')",
        "End: () => RowOpen._from(body.lastElementChild, 'previousElementSibling')",
    ):
        assert key in keys, key
    # the keyboard's choice draws the ring; a click's does not
    assert "row.focus({ focusVisible: !!keyboard })" in row_open


def test_only_a_button_is_read_for_its_word_and_the_lists_name_their_links():
    """A plain link's text is the record's own (an account's name, a memo):
    matched for "View", it made a row's opener depend on its data (the
    review of #1335). The lists whose way in is a link name it."""
    row_open = _js("row_open.js")
    assert "const buttons = own.filter(RowOpen._button);" in row_open
    assert "buttons.find(el => label.test(said(el)))" in row_open
    assert "own.find(el => label.test(" not in row_open
    banking = _js("banking.js")
    memo = banking[banking.index("    _memoCell(e) {") :]
    memo = memo[: memo.index("\n    },")]
    entry, posting = memo.split("return `", 2)[1:]
    # the entry link, whatever its memo; never the bank entry's Posting link
    assert entry.startswith('<a href="${href}" data-row-open onclick=')
    assert "data-row-open" not in posting
    # a completed reconciliation opens its report from Banking too, as in
    # the Report Center (whose button is View); an unfinished one's Report is
    # drawn unavailable (#1647) and is not the row's way in
    assert (
        "rowAction('Report', `BankingPage.showReconReport(${r.id})`, "
        "{ attrs: done ? 'data-row-open' : ''" in banking
    )
    # a report line opens the document its own link opens, beside TxnEdit's Edit
    reports = _js("reports.js")
    lines = [line for line in reports.splitlines() if "TxnEdit.button(e)" in line]
    assert len(lines) == 4
    links = [
        line
        for line in reports.splitlines()
        if '<a href="${escapeHtml(link)}"' in line and 'data-row-key="line:' in line
    ]
    assert len(links) == 4
    for link in links:
        assert " data-row-open data-row-key=" in link, link


def test_a_vendor_credit_row_has_a_view_button():
    """The list had Apply and Void only: no way to open a credit (#1317)."""
    js = _js("vendor_credits.js")
    row = js[js.index("row: c =>") : js.index("async view(id)")]
    view = 'onclick="VendorCreditsPage.view(${c.id})">View</button>'
    assert row.count(view) == 1
    # first among the row's buttons, on a void credit too
    assert row.index(view) < row.index("VendorCreditsPage.showApply(")
    # (a void credit's Void is drawn unavailable since #1647; View stays first)
    assert row.index(view) < row.index("VendorCreditsPage.void(")
    # View reads; a read-only sign-in keeps it
    app = _js("app.js")
    writes = app[app.index("WRITE_ACTIONS") : app.index("hideWriteControls(root)")]
    assert "'VendorCreditsPage.view'" not in writes


def test_the_rows_that_open_on_one_click_keep_their_own_click():
    """Customers, Vendors and Jobs open on the first click, as before; a job
    row still opens the job's own page, not a dialog."""
    assert 'onclick="CustomersPage.showDetails(${c.id})"' in _js("customers.js")
    assert 'onclick="VendorsPage.showDetails(${v.id})"' in _js("vendors.js")
    assert (
        '<tr class="clickable" data-id="${Number(j.id)}" '
        "onclick=\"App.navigate('#/jobs/${j.id}')\">"
    ) in _js("jobs.js")
    # and RowOpen leaves a row with a click of its own alone
    assert "!row.hasAttribute('onclick')" in _js("row_open.js")


def test_a_card_charge_row_has_a_view_button_and_a_collections_row_names_its_link():
    """Credit Card Charges had Files and Void only, Vendor Credits' gap; a
    Collections row opens its invoice by the invoice number's link (#1317)."""
    js = _js("cc_charges.js")
    row = js[js.index("row: c =>") : js.index("async showForm(")]
    view = 'onclick="CCChargesPage.view(${c.id})">View</button>'
    assert row.count(view) == 1
    assert row.index(view) < row.index("CCChargesPage.showFiles(")
    # a void charge has it too (its Void is drawn unavailable, #1647)
    assert row.index(view) < row.index("CCChargesPage.voidCharge(")
    opened = js[js.index("    async view(id) {") :]
    opened = opened[: opened.index("\n    },")]
    assert "await JournalPage.view(id);" in opened
    assert "App.documentAddress(`#/cc-charges/${Number(id)}`)" in opened
    app = _js("app.js")
    writes = app[app.index("WRITE_ACTIONS") : app.index("hideWriteControls(root)")]
    assert "'CCChargesPage.view'" not in writes
    assert (
        '<td><a href="#/invoices/${r.invoice_id}" data-row-open>${escapeHtml(num)}</a></td>'
        in _js("collections.js")
    )


def test_a_ready_to_invoice_row_names_its_job_link_as_its_opener():
    """The dashboard's Ready to Invoice card (#1090) lists a milestone a row,
    with a link to its job's Billing schedule tab and no button. The link
    is the row's opener, so a double-click on the row, or Enter on it once
    it is selected, opens the job as a row of any other list does."""
    js = _js("dashboard.js")
    card = js[js.index("        ready_to_invoice(d) {") :]
    card = card[: card.index("\n        },")]
    links = re.findall(r"<a [^>]*>", card)
    assert links == [
        '<a href="#/jobs/${Number(r.job_id)}?tab=billing" data-row-open'
        """ title="${Terms.text("Open this job's billing schedule")}">"""
    ]
    # the row itself has no click of its own, so RowOpen opens it
    assert "<tbody>${d.items.map(r => `<tr><td>" in card


def test_the_selected_row_is_drawn_in_both_themes():
    light = (CSS / "style.css").read_text(encoding="utf-8")
    dark = (CSS / "dark.css").read_text(encoding="utf-8")
    # by its class, not by the focus: a list keeps its selected row unfocused
    assert "tbody tr.row-selected { background: #e8f0f8; }" in light
    assert '[data-theme="dark"] tbody tr.row-selected { background: #222838; }' in dark
    assert "row-open:focus" not in light + dark
    # as the row under the pointer: the same grounds, the same status colors
    assert "tbody tr:hover { background: #e8f0f8; }" in light
    assert '[data-theme="dark"] tbody tr:hover { background: #222838; }' in dark
    # the keyboard's focus draws the keyboard's ring and halo, inside the
    # cells, on :focus-visible only (a click draws none)
    ring = light[light.index("tbody tr[data-row-tab]:focus-visible > td,") :]
    ring = ring[: ring.index("}")]
    assert "inset 0 4px 0 var(--focus-ring)" in ring
    assert (
        "inset 0 2px 0 var(--focus-halo)" in ring
        and "inset 0 6px 0 var(--focus-halo)" in ring
    )
    own = light[light.index("tbody tr[data-row-tab]:focus-visible {") :]
    own = own[: own.index("}")]
    assert "outline: none;" in own and "box-shadow: none;" in own
    # unfocused, the selected row stands apart from the row under the
    # pointer: a line of the ring's color over and under it
    band = light[light.index("tbody tr.row-selected > td,") :]
    band = band[: band.index("}")]
    assert (
        "box-shadow: inset 0 2px 0 var(--focus-ring), inset 0 -2px 0 var(--focus-ring);"
        in band
    )
    # forced colors draw no shadow: an outline in the system's highlight,
    # dashed for the selection, solid for the focus (WebView2 honors the
    # system's high contrast)
    forced = light[
        light.index("@media (forced-colors: active) {\n    tbody tr.row-selected") :
    ]
    forced = forced[: forced.index("\n}\n")]
    assert "outline: 2px dashed Highlight;" in forced
    sel = forced[forced.index("tbody tr[data-row-tab]:focus-visible > td,") :]
    assert "outline: 2px solid Highlight;" in sel and "outline-offset: -2px;" in sel
