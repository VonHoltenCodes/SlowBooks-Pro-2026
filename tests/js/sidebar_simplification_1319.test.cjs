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
        [...App.hiddenMenuKeys(['payroll', 'section:Manage', 'section:Vendors & Payables', 7])],
        ['payroll', 'items', 'employees', 'section:Vendors & Payables', '7'],
    );
    // marked or not, a retired section is its pages
    assert.deepEqual([...App.hiddenMenuKeys(['section:Manage', App.HIDDEN_MENU_LAYOUT])], ['items', 'employees', 'payroll']);
    assert.deepEqual([...App.hiddenMenuKeys(null)], []);
    assert.deepEqual([...App.hiddenMenuKeys('section:Manage')], []);
});

// The sidebar as the pages sit now: what a stored list leaves showing.
function shownWith(App, ctx, stored) {
    const html = fs.readFileSync(path.join(__dirname, '../../index.html'), 'utf8');
    const nav = html.slice(html.indexOf('<ul class="nav-links"'), html.indexOf('</ul>', html.indexOf('<ul class="nav-links"')));
    const lis = [];
    for (const m of nav.matchAll(/<li([^>]*)>([\s\S]*?)<\/li>/g)) {
        const section = /class="nav-section"/.test(m[1]);
        const page = (m[2].match(/data-page="([^"]+)"/) || [])[1];
        const li = {
            dataset: {},
            hidden: false,
            textContent: section ? m[2].replace(/&amp;/g, '&') : '',
            classList: { contains: c => section && c === 'nav-section' },
            querySelector: () => (page ? { dataset: { page } } : null),
        };
        lis.push({ li, section, page });
    }
    assert.ok(lis.length > 50);
    ctx.$$ = () => lis.map(x => x.li);
    vm.runInContext('$$ = this.$$;', ctx);
    App.applyHiddenMenu({ hidden_menu: JSON.stringify(stored) });
    const out = {};
    let cur = null;
    for (const x of lis) {
        if (x.section) { cur = x.li.hidden ? null : (out[x.li.textContent.trim()] = []); continue; }
        if (cur && x.page && !x.li.hidden) cur.push(x.page);
    }
    return out;
}

// Earnings Types (#1690) is one of the HR pages a company that hid them has no use for
const OLD_HR = ['hr-onboarding', 'hr-time-entries', 'hr-pto', 'hr-benefits', 'hr-earnings', 'hr-deductions', 'hr-tax-forms', 'reseller-permits'];

test('a section hidden whole before the move hides what it held then, not what moved in', () => {
    const ctx = load();
    const { App } = ctx;
    // the HR pages hidden, Employees and Payroll (then under Manage) shown
    let shown = shownWith(App, ctx, ['section:Payroll & HR']);
    // Union Payroll (#1654) came later than the move; its own switch, off
    // until turned on, decides whether it shows
    assert.deepEqual(shown['Payroll & HR'], ['employees', 'payroll', 'hr-union', 'hr-local-tax']);
    // Accounting hidden: Items & Services, which came from Manage, stays;
    // Fixed Assets and Opening Balances came from Banking, shown there
    shown = shownWith(App, ctx, ['section:Accounting']);
    assert.deepEqual(shown.Accounting, ['items', 'fixed-assets', 'opening-balances']);
    // Banking hidden: the three pages that left it stay hidden where they went
    shown = shownWith(App, ctx, ['section:Banking']);
    assert.equal(shown.Banking, undefined);
    assert.ok(!shown.Accounting.includes('fixed-assets') && !shown.Accounting.includes('opening-balances'));
    assert.ok(shown.Accounting.includes('items'));
    assert.deepEqual(shown.System, ['settings', 'audit', 'companies', 'iif', 'csv']);
    // System hidden: the pages that moved in show, and Settings with them
    shown = shownWith(App, ctx, ['section:System']);
    assert.deepEqual(shown.System, ['settings', 'migrate', 'iif', 'csv']);
    // a section nothing moved into or out of is as it was
    shown = shownWith(App, ctx, ['section:Vendors & Payables']);
    assert.equal(shown['Vendors & Payables'], undefined);
});

test('a section hidden since the move is the whole section', () => {
    const ctx = load();
    const { App } = ctx;
    const mark = App.HIDDEN_MENU_LAYOUT;
    let shown = shownWith(App, ctx, ['section:Payroll & HR', mark]);
    assert.equal(shown['Payroll & HR'], undefined);
    shown = shownWith(App, ctx, ['section:Banking', mark]);
    assert.ok(shown.Accounting.includes('fixed-assets') && shown.System.includes('migrate'));
    assert.deepEqual([...App.hiddenMenuKeys(['section:Accounting', mark, 'jobs'])], ['section:Accounting', 'jobs']);
});

test('the list Settings stores is marked where a key would read differently without it', () => {
    const { App } = load();
    const mark = App.HIDDEN_MENU_LAYOUT;
    // nothing whose meaning changed: stored as it always was
    assert.deepEqual([...App.hiddenMenuToStore(['jobs', 'in-kind-gifts'])], ['jobs', 'in-kind-gifts']);
    assert.deepEqual([...App.hiddenMenuToStore([])], []);
    assert.deepEqual([...App.hiddenMenuToStore(['jobs', mark])], ['jobs']);
    assert.deepEqual([...App.hiddenMenuToStore(['section:Payroll & HR', 'jobs'])], ['section:Payroll & HR', 'jobs', mark]);
    assert.deepEqual([...App.hiddenMenuToStore(['memorized', mark, 'memorized'])], ['memorized', mark]);
    // an old list, read and stored, reads the same from then on
    for (const old of [['section:Payroll & HR'], ['section:Banking', 'jobs'], ['section:Accounting'], ['section:System'], ['memorized', 'recurring']]) {
        const read = [...App.hiddenMenuKeys(old)];
        const again = [...App.hiddenMenuKeys(App.hiddenMenuToStore(read))];
        assert.deepEqual(again, read, old.join());
    }
    assert.deepEqual([...App.hiddenMenuKeys(['section:Payroll & HR'])], OLD_HR);
    // the mark hides nothing by itself
    assert.ok(!Object.keys(App.routes).some(k => App.routes[k].page === mark));
});

test('hiding Memorized Transactions before the move does not hide the way to Recurring Invoices', () => {
    const ctx = load();
    const { App } = ctx;
    const mark = App.HIDDEN_MENU_LAYOUT;
    // Recurring Invoices was shown: the entry that now leads to it shows
    assert.deepEqual([...App.hiddenMenuKeys(['memorized', 'jobs'])], ['jobs']);
    assert.ok(shownWith(App, ctx, ['memorized'])['Customers & Sales'].includes('memorized'));
    // both were hidden: it stays hidden, and the key with no entry left is dropped
    assert.deepEqual([...App.hiddenMenuKeys(['recurring', 'memorized'])], ['memorized']);
    assert.ok(!shownWith(App, ctx, ['recurring', 'memorized'])['Customers & Sales'].includes('memorized'));
    assert.deepEqual([...App.hiddenMenuKeys(['recurring'])], []);
    // hidden since the move: hidden
    assert.deepEqual([...App.hiddenMenuKeys(['memorized', mark])], ['memorized']);
    assert.ok(!shownWith(App, ctx, ['memorized', mark])['Customers & Sales'].includes('memorized'));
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
