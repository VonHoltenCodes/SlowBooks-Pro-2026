// #1647 (Grid UI tweaks): one pager under every record list. Rows per
// page (50, 100, 200, 500, All), "Records 1–100 of 432", First / Previous /
// Next / Last; the count, the filter and the sort cover the whole list; a
// sort or a filter goes back to the first page; coming back keeps the
// page, the sort and the filter; the rows-per-page choice is remembered;
// only the page in view is drawn. Drives the real list code in utils.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const UTILS = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
const LIST = UTILS.slice(UTILS.indexOf('const _listSortState = {};'), UTILS.indexOf('function filterRows('));

function context({ get = async () => [], stored = {} } = {}) {
    const asked = [];
    const saved = { ...stored };
    const ctx = {
        console,
        window: {},
        setTimeout: (fn) => { ctx._timers.push(fn); return 0; },
        _timers: [],
        document: { getElementById: () => null, activeElement: null, querySelector: () => null },
        App: { _navSeq: 1 },
        Store: { get: (k, d) => (k in saved ? saved[k] : d), set: (k, v) => { saved[k] = v; } },
        API: { get: async (url) => { asked.push(url); return get(url); } },
    };
    vm.createContext(ctx);
    vm.runInContext(LIST + '\nthis.listViewHtml = listViewHtml; this.listSource = listSource;'
        + ' this.ListView = ListView; this.sortListRows = sortListRows; this._listSortState = _listSortState;'
        + ' this._listPageOf = _listPageOf; this.renderListPage = renderListPage;', ctx);
    return { ctx, asked, saved };
}

const rows = (n, from = 1) => Array.from({ length: n }, (_, i) => ({
    id: from + i, number: `N-${String(from + i).padStart(4, '0')}`, status: (from + i) % 3 ? 'open' : 'paid', total: from + i,
}));
const COLUMNS = [{ label: 'Number', key: 'number' }, { label: 'Total', cls: 'amount', key: 'total' }, 'Actions'];
const row = (r) => `<tr data-id="${r.id}"><td>${r.number}</td><td>${r.total}</td><td class="actions"></td></tr>`;
const drawn = (html) => (html.match(/<tr data-id=/g) || []).length;

test('432 rows: 100 drawn, the count names the whole list, Next and Last offered', () => {
    const { ctx } = context();
    const html = ctx.listViewHtml({ id: 'l', columns: COLUMNS, items: rows(432), row, sort: { id: 'l' } });
    assert.equal(drawn(html), 100);
    assert.match(html, /Records 1–100 of 432/);
    assert.match(html, /data-pager="next"[^>]*>/);
    assert.match(html, /<button[^>]*data-pager="first"[^>]*disabled/);
    assert.match(html, /<button[^>]*data-pager="last"(?![^>]*disabled)/);
    // the Actions column is only as wide as its buttons
    assert.match(html, /<th scope="col" class="actions">Actions<\/th>/);
});

test('a list shorter than a page shows no page buttons', () => {
    const { ctx } = context();
    const html = ctx.listViewHtml({ id: 's', columns: COLUMNS, items: rows(12), row });
    assert.equal(drawn(html), 12);
    assert.match(html, /Records 1–12 of 12/);
    assert.doesNotMatch(html, /data-pager="next"/);
    assert.doesNotMatch(html, /data-pager="rows"/);
});

test('turning pages, the last page, and rows per page remembered', () => {
    const { ctx, saved } = context();
    ctx.listViewHtml({ id: 'p', columns: COLUMNS, items: rows(432), row, sort: { id: 'p' } });
    ctx.ListView.go('p', 'last');
    let view = ctx._listPageOf(ctx._listSortState.p);
    assert.equal(view.page, 4);
    assert.deepEqual([view.start, view.end, view.total], [400, 432, 432]);
    ctx.ListView.go('p', 'prev');
    assert.equal(ctx._listPageOf(ctx._listSortState.p).start, 300);
    ctx.ListView.setRows('p', '500');
    view = ctx._listPageOf(ctx._listSortState.p);
    assert.equal(view.shown.length, 432);
    assert.equal(saved['slowbooks.list.rows'], '500');
    // the next list opens with the choice
    const again = context({ stored: { 'slowbooks.list.rows': 50 } }).ctx;
    assert.equal(drawn(again.listViewHtml({ id: 'q', columns: COLUMNS, items: rows(432), row })), 50);
    const all = context({ stored: { 'slowbooks.list.rows': 'all' } }).ctx;
    assert.equal(drawn(all.listViewHtml({ id: 'a', columns: COLUMNS, items: rows(432), row })), 432);
});

test('the sort and the filter cover every page and go back to the first page', () => {
    const { ctx } = context();
    const filter = { id: 'p-filter', options: [['open', 'Open'], ['paid', 'Paid']] };
    ctx.listViewHtml({ id: 'f', columns: COLUMNS, items: rows(432), row, sort: { id: 'f' }, filter });
    ctx.ListView.go('f', 'next');
    ctx.sortListRows('f', 'total');  // ascending
    ctx.sortListRows('f', 'total');  // descending
    let view = ctx._listPageOf(ctx._listSortState.f);
    assert.equal(view.page, 0);
    assert.equal(view.shown[0].total, 432);  // the largest of all 432, not of the page
    ctx.ListView.go('f', 'next');
    ctx.ListView.setFilter('f', 'paid');
    view = ctx._listPageOf(ctx._listSortState.f);
    assert.equal(view.page, 0);
    assert.equal(view.total, 144);
    assert.ok(view.rows.every(r => r.status === 'paid'));
    assert.equal(view.shown[0].total, 432);
});

test('coming back to the list keeps its page, sort and filter', () => {
    const { ctx } = context();
    const filter = { id: 'k-filter', options: [['open', 'Open']] };
    const draw = () => ctx.listViewHtml({ id: 'k', columns: COLUMNS, items: rows(432), row, sort: { id: 'k' }, filter });
    draw();
    ctx.ListView.setFilter('k', 'open');
    ctx.sortListRows('k', 'number');
    ctx.ListView.go('k', 'next');
    const html = draw();
    assert.match(html, /Records 101–200 of 288/);
    const state = ctx._listSortState.k;
    assert.deepEqual([state.filterValue, state.sort.column, state.page], ['open', 'number', 1]);
});

// NEW-317 (2.33.1 gate round 2): a list left on its third page or later
// came back on its second. The list opened on the first rows read (200),
// the page was cut to the last of those, and the rows read after never
// moved it back.
const endpoint = (all) => async (url) => {
    const limit = Number(/limit=(\d+)/.exec(url)[1]);
    const skip = Number((/(?:skip|offset)=(\d+)/.exec(url) || [0, 0])[1]);
    return all.slice(skip, skip + limit);
};

test('coming back to page 3 reads on until it is there and opens on it', async () => {
    const { ctx, asked } = context({ get: endpoint(rows(336)) });
    const first = await ctx.listSource('/bills');
    ctx.listViewHtml({ id: 'b3', columns: COLUMNS, items: first.rows, row, source: first, sort: { id: 'b3' } });
    await ctx.ListView.whole('b3');
    ctx.ListView.go('b3', 'next');
    ctx.ListView.go('b3', 'next');
    assert.equal(ctx._listPageOf(ctx._listSortState.b3).start, 200);
    // away and back
    asked.length = 0;
    const again = await ctx.listSource('/bills');
    assert.deepEqual(asked, ['/bills?limit=200', '/bills?skip=200&limit=1000']);
    const html = ctx.listViewHtml({ id: 'b3', columns: COLUMNS, items: again.rows, row, source: again, sort: { id: 'b3' } });
    // the first rows drawn are already page 3, and the whole list was read
    assert.match(html, /Records 201–300 of 336</);
    assert.match(html, /<tr data-id="201">/);
    assert.equal(ctx._listSortState.b3.likelyMore, false);
});

test('page 5 of the audit log: read 500 at a time until it is there, no further', async () => {
    const { ctx, asked } = context({ get: endpoint(rows(3000)) });
    const first = await ctx.listSource('/audit', { chunk: 500, skipParam: 'offset' });
    ctx.listViewHtml({ id: 'a5', columns: COLUMNS, items: first.rows, row, source: first });
    ctx._listSortState.a5.page = 4;  // records 401–500, left there
    ctx.App._navSeq = 2;  // another page opened before the rest was read
    asked.length = 0;
    const again = await ctx.listSource('/audit', { chunk: 500, skipParam: 'offset' });
    assert.deepEqual(asked, ['/audit?limit=200', '/audit?offset=200&limit=500']);
    const html = ctx.listViewHtml({ id: 'a5', columns: COLUMNS, items: again.rows, row, source: again });
    assert.match(html, /Records 401–500 of 700 so far, more loading/);
});

test('the page kept is not lost while the rest is read; a page gone settles on the last', async () => {
    // the first rows did not reach the page (a read ahead that failed):
    // the page shows the last it can, and moves to the one asked for when
    // its rows arrive; the same list under other filters starts at page 1
    const { ctx } = context({ get: endpoint(rows(700)) });
    const first = await ctx.listSource('/invoices');
    ctx.listViewHtml({ id: 'i4', columns: COLUMNS, items: first.rows, row, source: first, sort: { id: 'i4' } });
    ctx._listSortState.i4.page = 3;
    const source = { path: '/other', asked: 200, rows: rows(200) };  // read no further
    ctx.listViewHtml({ id: 'i4', columns: COLUMNS, items: source.rows, row, source, sort: { id: 'i4' } });
    assert.equal(ctx._listPageOf(ctx._listSortState.i4).start, 0);  // another query: page 1
    ctx._listSortState.i4.page = 3;
    const same = { path: '/other', asked: 200, rows: rows(200) };
    const html1 = ctx.listViewHtml({ id: 'i4', columns: COLUMNS, items: same.rows, row, source: same, sort: { id: 'i4' } });
    assert.match(html1, /Records 101–200 of 200 so far/);
    const state = ctx._listSortState.i4;
    assert.equal(state.page, 3);  // kept while loading, though page 2 is shown
    assert.equal(ctx._listPageOf(state).start, 100);
    await ctx.ListView._more(state);
    assert.equal(ctx._listPageOf(state).start, 300);
    // the list shrank meanwhile: 336 rows, so page 5 is gone: the last
    const small = context({ get: endpoint(rows(336)) }).ctx;
    const s1 = await small.listSource('/bills');
    small.listViewHtml({ id: 's5', columns: COLUMNS, items: s1.rows, row, source: s1 });
    small._listSortState.s5.page = 4;
    const s2 = await small.listSource('/bills');
    const html = small.listViewHtml({ id: 's5', columns: COLUMNS, items: s2.rows, row, source: s2 });
    assert.match(html, /Records 301–336 of 336</);
    await small.ListView.whole('s5');
    assert.equal(small._listPageOf(small._listSortState.s5).page, 3);
});

test('a filter that leaves nothing says so in the list', () => {
    const { ctx } = context();
    ctx.listViewHtml({ id: 'n', columns: COLUMNS, items: rows(5), row, filter: { id: 'n-f', options: [] } });
    ctx.ListView.setFilter('n', 'void');
    const view = ctx._listPageOf(ctx._listSortState.n);
    assert.equal(view.total, 0);
});

test('a paged endpoint: the first page at once, every row read in the background', async () => {
    const all = rows(2350);
    const { ctx, asked } = context({
        get: async (url) => {
            const limit = Number(/limit=(\d+)/.exec(url)[1]);
            const skip = Number((/skip=(\d+)/.exec(url) || [0, 0])[1]);
            return all.slice(skip, skip + limit);
        },
    });
    const source = await ctx.listSource('/invoices?is_sales_receipt=false');
    assert.equal(asked[0], '/invoices?is_sales_receipt=false&limit=200');
    const html = ctx.listViewHtml({ id: 'inv', columns: COLUMNS, items: source.rows, row, source, sort: { id: 'inv' } });
    assert.match(html, /Records 1–100 of 200 so far, more loading/);
    // Print all asks for the whole list: it waits for every row
    const whole = await ctx.ListView.whole('inv');
    assert.equal(whole.length, 2350);
    assert.deepEqual(asked.slice(1), [
        '/invoices?is_sales_receipt=false&skip=200&limit=1000',
        '/invoices?is_sales_receipt=false&skip=1200&limit=1000',
        '/invoices?is_sales_receipt=false&skip=2200&limit=1000',
        '/invoices?is_sales_receipt=false&skip=2350&limit=1000',
    ]);
    assert.equal(ctx._listSortState.inv.loading, false);
});

test('a list left before its rows are read stops reading', async () => {
    let calls = 0;
    const { ctx } = context({ get: async () => { calls++; return rows(1000, calls * 1000); } });
    const source = { path: '/bills', asked: 200, rows: rows(200) };
    ctx.listViewHtml({ id: 'b', columns: COLUMNS, items: source.rows, row, source });
    ctx.App._navSeq = 2;  // another page was opened
    await ctx.ListView._more(ctx._listSortState.b);
    assert.equal(calls, 1);
    assert.equal(ctx._listSortState.b.items.length, 200);
});

test('the audit log reads 500 at a time by offset', async () => {
    const { ctx, asked } = context({ get: async () => [] });
    const source = await ctx.listSource('/audit?action=UPDATE', { chunk: 500, skipParam: 'offset' });
    ctx.listViewHtml({ id: 'au', columns: COLUMNS, items: source.rows, row, source });
    await ctx.ListView.whole('au');
    assert.deepEqual(asked, ['/audit?action=UPDATE&limit=200', '/audit?action=UPDATE&offset=0&limit=500']);
});

test('the status filter sits in the heading row, not a toolbar', () => {
    const { ctx } = context();
    const html = ctx.renderListPage({
        title: 'Invoices', columns: COLUMNS, items: rows(3), row, sort: { id: 'h' },
        filter: { id: 'h-status', options: [['open', 'Open']] }, empty: 'none',
    });
    assert.match(html, /class="page-header page-header--filters"/);
    assert.match(html, /<div class="page-header__filters"><select id="h-status" aria-label="Status"/);
    assert.doesNotMatch(html, /class="toolbar"/);
});

// The record lists the 2.33.1 features added draw through the same list:
// union payroll's locals, a local's rate sheets, classifications and funds,
// certified payroll's jobs and plan credits, and a job's change orders.
// Each page's own code, with the real list and row-button helpers.
const JS = path.join(__dirname, '../../app/static/js');
function pageContext(files, extra = {}) {
    const { ctx } = context();
    Object.assign(ctx, {
        escapeHtml: (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]),
        formatDate: (d) => String(d), formatCurrency: (n) => `$${Number(n).toFixed(2)}`, todayISO: () => '2027-06-01',
        hint: () => '', hintList: () => '', T: (s) => s, Terms: { text: (s) => s, isConstruction: () => true },
        ...extra,
    });
    // (the list's code above carries rowAction too)
    for (const f of files) vm.runInContext(fs.readFileSync(path.join(JS, f), 'utf8'), ctx);
    return ctx;
}
const listOf = (html, id) => {
    const at = html.indexOf(`id="${id}-view"`);
    assert.ok(at >= 0, `${id} is a shared record list`);
    return html.slice(at, html.indexOf(`id="${id}-count"`, at) + 200);
};

test('Union Payroll: the locals are a record list with the shared pager and sortable headings', () => {
    const ctx = pageContext(['union_payroll.js'], { setTimeout: () => 0 });
    const locals = Array.from({ length: 120 }, (_, i) => ({
        id: i + 1, name: `Test Local ${i + 1}`, kind: 'union', is_active: true, member_count: i, sheet_count: 1,
    }));
    const html = vm.runInContext('UnionPage', ctx).pageHtml(locals, '', true);
    const list = listOf(html, 'union-locals');
    assert.equal((list.match(/<tr data-id=/g) || []).length, 100);
    assert.match(list, /Records 1–100 of 120/);
    assert.match(list, /<th scope="col" class="amount sortable"[^>]*><button[^>]*>Members/);
    // the list sits in a box of its own, so the sections under it keep their room
    assert.match(html, /<div class="union-list"><div class="list-view/);
});

test("Union Payroll: a local's rate sheets, classifications and funds, each named by its heading", async () => {
    const local = {
        id: 1, name: 'Test Local 1', is_active: true, kind: 'union',
        sheets: [{ id: 5, label: 'June 2027', effective_from: '2027-06-01' }],
        classifications: [{ id: 10, name: 'Journeyman', kind: 'journeyman', sort_order: 10, is_active: true }],
        funds: [{ id: 20, name: 'Test Fund', paid_by: 'employer', basis: 'hours_worked', is_active: false }],
    };
    const ctx = pageContext(['union_payroll.js'], {
        API: { get: async (p) => (p.includes('in-force') ? null : local) },
    });
    const html = await vm.runInContext('UnionPage', ctx).renderLocal(1);
    for (const [id, name] of [['union-sheets', 'rate sheets'], ['union-classes', 'classifications'], ['union-funds', 'funds']]) {
        const list = listOf(html, id);
        assert.match(list, new RegExp(`<table aria-labelledby="${id}-h">`));
        assert.match(list, /<th scope="col" class="actions">Actions<\/th>/);
        assert.match(list, new RegExp(`aria-label="Pages of ${name}"`));
        assert.match(list, /Records 1–1 of 1/);
    }
});

test('Certified Payroll: the jobs and the plan credits are record lists', () => {
    const ctx = pageContext(['certified_payroll.js']);
    const html = vm.runInContext('CertifiedPayrollPage', ctx).sectionBodyHtml(
        [{ job_id: 7, job_full_name: 'Test Owner: Test School', required: true, role: 'prime' }],
        [{ employee_id: 2, employee_name: 'Pat Example', hourly_credit: 4 }],
    );
    assert.match(listOf(html, 'cp-jobs'), /Records 1–1 of 1/);
    const credits = listOf(html, 'cp-credits');
    assert.match(credits, /<th scope="col" class="amount sortable"[^>]*><button[^>]*>Credit per hour/);
    assert.match(credits, /<th scope="col" class="actions">Actions<\/th>/);
});

test("A job's change orders: the shared pager, and a tick to roll up is kept across its pages", () => {
    const ctx = pageContext(['jobs.js']);
    const J = vm.runInContext('JobsPage', ctx);
    const cos = Array.from({ length: 130 }, (_, i) => ({
        id: i + 1, number: `1-PCO-${String(i + 1).padStart(3, '0')}`, kind: 'pco', status: 'draft', funding: 'contract',
        cost_total: 100, markup_total: 10, sell_total: 110,
    }));
    J._coPicks = new Set([125]);
    const html = J.coLogHtml(cos);
    const list = listOf(html, 'co-log-list');
    assert.match(list, /<table id="co-log" class="data-table">/);
    assert.match(list, /Records 1–100 of 130/);
    assert.match(list, /<th scope="col" class="actions">Actions<\/th>/);
    // the tick on the second page is drawn there, and Promote selected reads every page's
    ctx.ListView.go('co-log-list', 'next');
    J.coPick({ value: '7', checked: true });
    assert.deepEqual([...J._coPicks].sort((a, b) => a - b), [7, 125]);
    const again = vm.runInContext('_listTableHtml(_listSortState["co-log-list"])', ctx);
    assert.match(again, /value="125" checked/);
});
