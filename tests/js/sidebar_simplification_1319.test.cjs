// Sidebar simplification (#1319): pages moved between sections, two sections
// retired, Recurring Invoices folded into Memorized Transactions. What must
// not move with them: every address, the Fast Rack's entries, and what a
// company hid in Settings → Sidebar.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load() {
    const ctx = {
        console, setTimeout, clearTimeout, Promise, JSON,
        window: { addEventListener() {}, dispatchEvent() {} },
        document: { addEventListener() {}, querySelectorAll: () => [], getElementById: () => null, title: '' },
        location: { hash: '#/' },
        history: { state: null, pushState() {}, replaceState() {} },
        $: () => null,
        $$: () => [],
        escapeHtml: s => String(s ?? ''),
        toast: () => {},
        T: s => s,
        Terms: { init: () => {}, text: s => s, isNonprofit: () => false, isConstruction: () => false },
        API: { get: async () => ({}) },
        RecurringPage: { render: () => 'the recurring invoices page' },
        MemorizedPage: { render: () => 'the memorized transactions page' },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'app.js'), 'utf8') + '\nthis.App = App;', ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'fast_rack.js'), 'utf8') + '\nthis.FastRack = FastRack;', ctx);
    return ctx;
}

// the pages the change moved or folded, and the address each always had
const MOVED = {
    '/employees': 'employees',
    '/payroll': 'payroll',
    '/items': 'items',
    '/migrate': 'migrate',
    '/iif': 'iif',
    '/csv': 'csv',
    '/fixed-assets': 'fixed-assets',
    '/opening-balances': 'opening-balances',
    '/memorized': 'memorized',
};

test('every moved page keeps its address and its page name', () => {
    const { App } = load();
    for (const [address, page] of Object.entries(MOVED)) {
        assert.ok(App.routes[address], address);
        assert.equal(App.routes[address].page, page, address);
    }
});

test('the Recurring Invoices address still opens its page, under Memorized Transactions', () => {
    const { App } = load();
    const route = App.routes['/recurring'];
    assert.ok(route);
    assert.equal(route.label, 'Recurring Invoices');
    assert.equal(route.render(), 'the recurring invoices page');
    // the sidebar entry it lights, and the section it opens
    assert.equal(route.page, 'memorized');
    // Memorized Transactions' own address is still the page's first
    const base = Object.keys(App.routes).find(k => !k.includes('/:') && App.routes[k].page === 'memorized');
    assert.equal(base, '/memorized');
    assert.equal(App.routes['/memorized'].render(), 'the memorized transactions page');
});

test('the role lists still name the moved pages', () => {
    const { App } = load();
    for (const page of ['employees', 'payroll', 'migrate']) assert.ok(App.ADMIN_ONLY_PAGES.includes(page), page);
    assert.ok(App.NOT_FOR_READONLY_PAGES.includes('audit'));
});

test('a retired section a company hid reads as the pages it held', () => {
    const { App } = load();
    assert.deepEqual([...App.hiddenMenuKeys(['section:Manage'])], ['items', 'employees', 'payroll']);
    assert.deepEqual([...App.hiddenMenuKeys(['section:Interop', 'jobs'])], ['iif', 'csv', 'jobs']);
    // a page named twice is listed once, and the rest is as stored
    assert.deepEqual(
        [...App.hiddenMenuKeys(['payroll', 'section:Manage', 'section:Banking', 7])],
        ['payroll', 'items', 'employees', 'section:Banking', '7'],
    );
    assert.deepEqual([...App.hiddenMenuKeys(null)], []);
    assert.deepEqual([...App.hiddenMenuKeys('section:Manage')], []);
});

test('the Fast Rack keeps every entry, with its id and its address', () => {
    const { App, FastRack } = load();
    const nav = FastRack.CATALOG.filter(c => c.kind === 'nav');
    const byId = Object.fromEntries(nav.map(c => [c.id, c]));
    const kept = {
        recurring: '#/recurring', memorized: '#/memorized', items: '#/items', employees: '#/employees',
        payroll: '#/payroll', fixed_assets: '#/fixed-assets', opening_balances: '#/opening-balances',
        migrate: '#/migrate', iif: '#/iif', csv: '#/csv',
    };
    for (const [id, target] of Object.entries(kept)) {
        assert.ok(byId[id], id);
        assert.equal(byId[id].target, target, id);
    }
    // each one's address is a route
    for (const c of nav) assert.ok(App.routes[c.target.slice(1)], c.target);
    // the marks that decide who is offered one are as they were
    assert.equal(byId.migrate.write, true);
    assert.equal(byId.opening_balances.write, true);
    assert.equal(FastRack.CATALOG.find(c => c.id === 'new_recurring').target, 'RecurringPage.showForm');
    assert.equal(new Set(FastRack.CATALOG.map(c => c.id)).size, FastRack.CATALOG.length);
});
