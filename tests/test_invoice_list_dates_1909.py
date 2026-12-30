"""Invoices list: From and To dates, which Print all follows (#1909).

Print all prints what the Invoices list holds, as filtered and sorted, and
the list filtered by status only: the invoices of one week could not be
printed without the rest. The list has From and To dates beside its status
filter now. They are the shared record list's own (`dates` on
renderListPage), kept with the list's page, sort and status filter, so
Print all follows them as it follows the others. A list in the server's
order reads oldest first once a range is set, the invoices of one day in
the order entered. Void invoices stay out of a printed range unless the
status filter asks for them.

GET /api/invoices takes the same range as `start_date` and `end_date`, the
names the journal's list uses.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _js(name):
    return (ROOT / "app/static/js" / name).read_text(encoding="utf-8")


def _invoice(client, cid, on, rate=100):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cid,
            "date": on,
            "tax_rate": 0,
            "lines": [{"description": "Service call", "quantity": 1, "rate": rate}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


DAYS = ("2026-10-31", "2026-11-01", "2026-11-15", "2026-11-30", "2026-12-01")


@pytest.fixture
def five(client, seed_accounts, seed_customer):
    """One invoice on each of DAYS, by its date."""
    return {day: _invoice(client, seed_customer.id, day) for day in DAYS}


def _dates(client, query):
    r = client.get(f"/api/invoices?{query}")
    assert r.status_code == 200, r.text
    return [inv["date"] for inv in r.json()]


def test_the_range_takes_both_its_ends(client, five):
    got = _dates(client, "start_date=2026-11-01&end_date=2026-11-30")
    # newest first, as the list always answers
    assert got == ["2026-11-30", "2026-11-15", "2026-11-01"]
    # one day is a range of its own
    assert _dates(client, "start_date=2026-11-15&end_date=2026-11-15") == ["2026-11-15"]


def test_one_end_alone_is_open_on_the_other_side(client, five):
    assert _dates(client, "start_date=2026-11-15") == [
        "2026-12-01",
        "2026-11-30",
        "2026-11-15",
    ]
    assert _dates(client, "end_date=2026-11-01") == ["2026-11-01", "2026-10-31"]
    # and neither is every invoice, as before
    assert len(_dates(client, "is_sales_receipt=false")) == 5


def test_a_range_that_ends_before_it_starts_holds_nothing(client, five):
    assert _dates(client, "start_date=2026-11-30&end_date=2026-11-01") == []


@pytest.mark.parametrize(
    "query",
    ["start_date=November", "end_date=2026-13-01", "start_date=11/01/2026"],
)
def test_a_date_that_is_not_one_is_refused(client, five, query):
    r = client.get(f"/api/invoices?{query}")
    assert r.status_code == 422, r.text
    assert query.split("=")[0] in r.text


def test_the_range_works_with_the_other_filters_and_the_paging(client, five):
    voided = five["2026-11-15"]
    assert client.post(f"/api/invoices/{voided['id']}/void").status_code == 200
    # a void invoice is in the range like any other: the status says which
    rng = "start_date=2026-11-01&end_date=2026-11-30"
    assert _dates(client, rng) == ["2026-11-30", "2026-11-15", "2026-11-01"]
    assert _dates(client, f"{rng}&status=void") == ["2026-11-15"]
    assert _dates(client, f"{rng}&open_only=true") == ["2026-11-30", "2026-11-01"]
    assert _dates(client, f"{rng}&is_sales_receipt=false") == [
        "2026-11-30",
        "2026-11-15",
        "2026-11-01",
    ]
    assert _dates(client, f"{rng}&is_sales_receipt=true") == []
    # paged inside the range, as the list reads it
    assert _dates(client, f"{rng}&limit=2") == ["2026-11-30", "2026-11-15"]
    assert _dates(client, f"{rng}&skip=2&limit=2") == ["2026-11-01"]


def test_the_sales_receipts_list_still_answers(client, five):
    # it reads through the same function, called with no range
    r = client.get("/api/sales-receipts")
    assert r.status_code == 200, r.text


# ----------------------------------------------------------------------
# The shared record list's From and To
# ----------------------------------------------------------------------


def _helper_source():
    utils = _js("utils.js")
    start = utils.index("const _listSortState = {};")
    end = utils.index("function filterRows(")
    return utils[start:end]


def _run(script):
    out = subprocess.run(
        ["node", "-"],
        input=script,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(out.stdout)


# a list as the server sends it: newest first, a day's invoices newest first
_ITEMS = """
const escapeHtml = s => String(s);
const items = [
  { id: 6, n: '1006', date: '2026-12-01', status: 'sent' },
  { id: 5, n: '1005', date: '2026-11-30', status: 'sent' },
  { id: 4, n: '1004', date: '2026-11-15', status: 'void' },
  { id: 3, n: '1003', date: '2026-11-15', status: 'paid' },
  { id: 2, n: '1002', date: '2026-11-01', status: 'sent' },
  { id: 1, n: '1001', date: '2026-10-31', status: 'sent' },
];
const base = () => ({ items, perPage: 0, dates: { key: 'date' },
  filter: { options: [] }, filterValue: '', sort: { id: 'x', column: null, direction: 'asc' } });
const ns = state => _listPageOf(state).rows.map(r => r.n);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_list_holds_the_rows_dated_in_the_range():
    got = _run(_helper_source() + _ITEMS + """
const out = {};
out.all = ns(base());
out.both = ns({ ...base(), dateFrom: '2026-11-01', dateTo: '2026-11-30' });
out.from = ns({ ...base(), dateFrom: '2026-11-30' });
out.to = ns({ ...base(), dateTo: '2026-11-01' });
out.day = ns({ ...base(), dateFrom: '2026-11-15', dateTo: '2026-11-15' });
out.backwards = ns({ ...base(), dateFrom: '2026-11-30', dateTo: '2026-11-01' });
out.withStatus = ns({ ...base(), dateFrom: '2026-11-01', dateTo: '2026-11-30', filterValue: 'void' });
// a list that has no dates ignores them
out.noDates = ns({ ...base(), dates: null, dateFrom: '2026-11-01', dateTo: '2026-11-30' });
console.log(JSON.stringify(out));
""")
    assert got["all"] == ["1006", "1005", "1004", "1003", "1002", "1001"]
    # both ends included
    assert got["both"] == ["1005", "1004", "1003", "1002"]
    assert got["from"] == ["1006", "1005"]
    assert got["to"] == ["1002", "1001"]
    assert got["day"] == ["1004", "1003"]
    assert got["backwards"] == []
    assert got["withStatus"] == ["1004"]
    assert got["noDates"] == got["all"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_by_date_a_days_invoices_keep_the_order_entered():
    got = _run(_helper_source() + _ITEMS + """
const sorted = direction => ns({ ...base(), sort: { id: 'x', column: 'date', direction } });
console.log(JSON.stringify({ asc: sorted('asc'), desc: sorted('desc') }));
""")
    # oldest first: 1003 before 1004, both of the 15th
    assert got["asc"] == ["1001", "1002", "1003", "1004", "1005", "1006"]
    assert got["desc"] == ["1006", "1005", "1004", "1003", "1002", "1001"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_range_reads_oldest_first_until_a_heading_is_pressed():
    got = _run(_helper_source() + _ITEMS + """
// no page here: the list's state changes, nothing is drawn
globalThis.document = { getElementById: () => null, activeElement: null };
const state = base();
state.id = 'x';
_listSortState.x = state;
const out = {};
ListView.setDates('x', 'from', '2026-11-01');
out.from = [state.sort.column, state.sort.direction, ns(state)];
ListView.setDates('x', 'to', '2026-11-30');
out.both = [state.sort.column, state.sort.direction, ns(state)];
out.chosen = ListView.chosen('x');
// the range taken off: the server's order again
ListView.setDates('x', 'from', '');
ListView.setDates('x', 'to', '');
out.cleared = [state.sort.column, ns(state)];
// a heading pressed is the person's own order: a range leaves it alone,
// and taking the range off leaves it too
sortListRows('x', 'n');
sortListRows('x', 'n');
ListView.setDates('x', 'from', '2026-11-01');
out.own = [state.sort.column, state.sort.direction, ns(state)];
ListView.setDates('x', 'from', '');
out.ownKept = [state.sort.column, state.sort.direction];
// a range's own order, then a heading: the heading stays when the range goes
ListView.setDates('x', 'to', '2026-11-30');
state.sort.column = null; state.rangeSort = false;
ListView.setDates('x', 'to', '2026-11-15');
sortListRows('x', 'status');
ListView.setDates('x', 'to', '');
out.pressed = [state.sort.column, state.sort.direction];
console.log(JSON.stringify(out));
""")
    assert got["from"] == ["date", "asc", ["1002", "1003", "1004", "1005", "1006"]]
    assert got["both"] == ["date", "asc", ["1002", "1003", "1004", "1005"]]
    assert got["chosen"] == {
        "column": "date",
        "direction": "asc",
        "filter": "",
        "from": "2026-11-01",
        "to": "2026-11-30",
    }
    assert got["cleared"] == [None, ["1006", "1005", "1004", "1003", "1002", "1001"]]
    assert got["own"] == ["n", "desc", ["1006", "1005", "1004", "1003", "1002"]]
    assert got["ownKept"] == ["n", "desc"]
    assert got["pressed"] == ["status", "asc"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_dates_are_drawn_beside_the_status_filter_and_kept():
    got = _run(_helper_source() + _ITEMS + """
const setTimeout = () => {};
const opts = () => ({ title: 'Invoices', empty: '', columns: [{ label: '#', key: 'n' }],
  items, row: i => `<tr><td>${i.n}</td></tr>`, sort: { id: 'x' },
  filter: { id: 'x-status', options: [['void', 'Void']] }, dates: { key: 'date' } });
const first = renderListPage(opts());
_listSortState.x.dateFrom = '2026-11-01';
_listSortState.x.dateTo = '2026-11-30';
const again = renderListPage(opts());
const plain = renderListPage({ ...opts(), id: 'y', sort: { id: 'y' }, dates: null });
console.log(JSON.stringify({ first, again, plain,
  kept: [_listSortState.x.dateFrom, _listSortState.x.dateTo] }));
""")
    first, again = got["first"], got["again"]
    # in the heading row's filters, after the status filter, each with its
    # own label
    filters = first[first.index('<div class="page-header__filters">') :]
    filters = filters[: filters.index("</div>")]
    assert filters.index('id="x-status"') < filters.index('id="x-from"')
    assert '<label for="x-from">From</label>' in filters
    assert '<label for="x-to">To</label>' in filters
    assert (
        '<input type="date" id="x-from" value=""'
        " onchange=\"ListView.setDates('x', 'from', this.value)\">" in filters
    )
    assert (
        '<input type="date" id="x-to" value=""'
        " onchange=\"ListView.setDates('x', 'to', this.value)\">" in filters
    )
    # drawn again (back from another page, or after a save): the range is
    # kept with the list's other choices, in the boxes and in the rows
    assert got["kept"] == ["2026-11-01", "2026-11-30"]
    assert 'id="x-from" value="2026-11-01"' in again
    assert 'id="x-to" value="2026-11-30"' in again
    assert "<td>1002</td>" in again and "<td>1001</td>" not in again
    # a list without dates has none
    assert 'type="date"' not in got["plain"]


def test_the_invoices_list_has_the_dates_and_print_all_follows_them():
    js = _js("invoices.js")
    render = js[js.index("    async render() {") :]
    render = render[: render.index("\n    },")]
    assert "dates: { key: 'date' }," in render
    body = js[js.index("    async printAll() {") :]
    body = body[: body.index("\n    },")]
    # the list as it shows, every page of it: the range is the list's own
    assert "let rows = await ListView.whole('inv-list');" in body
    # a range leaves its void invoices out unless the status filter asks
    assert "const on = ListView.chosen('inv-list');" in body
    assert "if ((on.from || on.to) && !on.filter) {" in body
    assert "rows = rows.filter(inv => inv.status !== 'void');" in body
    # and still 200 at a time
    assert "const max = InvoicesPage.PRINT_ALL_MAX;" in body


def test_the_docs_say_so():
    features = (ROOT / "docs/features.md").read_text(encoding="utf-8")
    assert "#1909" in features
