// Can run payroll on a Bookkeeper's sign-in (#2010): the page opens Payroll
// & HR by the server's answer (/api/auth/status, can_run_payroll), and every
// place that opens or hides a page asks one function, App.pageClosed. What
// stays an administrator's stays closed: onboarding, the brokerage pages,
// Users and Migrate Data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function load() {
    const ctx = {
        console, setTimeout, clearTimeout, Promise, JSON,
        window: { addEventListener() {}, dispatchEvent() {} },
        document: {
            addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null,
            title: '', body: { classList: { toggle() {} } },
        },
        location: { hash: '#/' },
        history: { state: null, pushState() {}, replaceState() {} },
        $: () => null,
        $$: () => [],
        escapeHtml: s => String(s ?? ''),
        toast: () => {},
        T: s => s,
        Terms: { init: () => {}, text: s => s, isNonprofit: () => false, isConstruction: () => false, isRealEstate: () => false },
        API: { get: async () => ({}) },
    };
    vm.createContext(ctx);
    vm.runInContext(read('app.js') + '\nthis.App = App;', ctx);
    vm.runInContext(read('fast_rack.js') + '\nthis.FastRack = FastRack;', ctx);
    ctx.window.App = ctx.App;
    return ctx;
}

function as(role, box) {
    const ctx = load();
    ctx.App.role = role;
    ctx.App.canRunPayroll = box;
    return ctx;
}

const STAYS = ['hr-onboarding', 'brokerage-deals', 'brokerage-agents', 'brokerage-plans', 'brokerage-trust', 'users', 'migrate'];

test('the payroll pages are some of the administrator\'s pages, and not all', () => {
    const { App } = load();
    for (const page of App.PAYROLL_PAGES) assert.ok(App.ADMIN_ONLY_PAGES.includes(page), page);
    for (const page of STAYS) {
        assert.ok(App.ADMIN_ONLY_PAGES.includes(page), page);
        assert.ok(!App.PAYROLL_PAGES.includes(page), page);
    }
    assert.deepEqual([...App.ADMIN_ONLY_PAGES].sort(), [...App.PAYROLL_PAGES, ...STAYS].sort());
});

test('an administrator has every page, box or no box', () => {
    for (const box of [false, true]) {
        const { App } = as('admin', box);
        assert.equal(App.mayRunPayroll(), true);
        for (const page of App.ADMIN_ONLY_PAGES) assert.equal(App.pageClosed(page), false, page);
    }
});

test('a Bookkeeper without the box is as before: every administrator\'s page is closed', () => {
    const { App } = as('bookkeeper', false);
    assert.equal(App.mayRunPayroll(), false);
    for (const page of App.ADMIN_ONLY_PAGES) assert.equal(App.pageClosed(page), true, page);
    assert.equal(App.pageClosed('invoices'), false);
});

test('a Bookkeeper with the box opens the payroll pages and no other administrator\'s page', () => {
    const { App } = as('bookkeeper', true);
    assert.equal(App.mayRunPayroll(), true);
    assert.equal(App.isAdmin(), false);
    for (const page of App.PAYROLL_PAGES) assert.equal(App.pageClosed(page), false, page);
    for (const page of STAYS) assert.equal(App.pageClosed(page), true, page);
});

test('only the server\'s own yes counts', () => {
    const { App } = as('bookkeeper', 'yes');
    assert.equal(App.mayRunPayroll(), false);
    assert.equal(App.pageClosed('payroll'), true);
});

test('the Fast Rack follows the same decision', () => {
    const pages = (ctx) => ctx.FastRack.CATALOG.filter(c => c.page && ctx.App.ADMIN_ONLY_PAGES.includes(c.page));
    let ctx = as('bookkeeper', false);
    assert.ok(pages(ctx).length > 0);
    for (const item of pages(ctx)) assert.equal(ctx.FastRack.allowed(item), false, item.id);
    assert.equal(ctx.FastRack.allowed(ctx.FastRack.byId('new_employee')), false);

    ctx = as('bookkeeper', true);
    // what an administrator is offered of them (a company type or a feature
    // switch turns some off for everyone), less the pages that stay theirs
    const admin = as('admin', false);
    let opened = 0;
    for (const item of pages(ctx)) {
        const expected = admin.FastRack.allowed(admin.FastRack.byId(item.id))
            && ctx.App.PAYROLL_PAGES.includes(item.page);
        assert.equal(ctx.FastRack.allowed(item), expected, item.id);
        opened += expected ? 1 : 0;
    }
    assert.ok(opened >= 2, 'Employees and Payroll at least');
    assert.equal(ctx.FastRack.allowed(ctx.FastRack.byId('new_employee')), true);
    // a new deal is the brokerage's, an administrator's still
    assert.equal(ctx.FastRack.allowed(ctx.FastRack.byId('new_deal')), false);
});

test('no page keeps a copy of the rule', () => {
    for (const name of ['app.js', 'fast_rack.js']) {
        const source = read(name);
        const uses = source.split('\n').filter(line => /ADMIN_ONLY_PAGES\s*(\|\|\s*\[\]\))?\.includes/.test(line));
        // the one place the list is asked: pageClosed itself
        assert.equal(uses.length, name === 'app.js' ? 1 : 0, `${name}: ${uses.join(' | ')}`);
    }
    assert.match(read('app.js'), /App\.canRunPayroll = !!\(a\.user && a\.user\.can_run_payroll\)/);
});

test('the parts of an employee that stay an administrator\'s are not asked for', () => {
    const employees = read('employees.js');
    const start = employees.indexOf("for (const part of ['portal', 'everify', 'bank', 'docs'])");
    assert.ok(start > 0);
    // before the four loads, and returning ahead of them
    const loads = employees.indexOf('EmployeesPage._loadPortal(id);', start);
    assert.ok(loads > start);
    assert.match(employees.slice(start, loads), /return;/);
    // the direct deposit file is offered to an administrator and to a
    // Bookkeeper who can run payroll, and to no one else
    assert.match(read('payroll.js'), /App\.isAdmin\(\) \|\| \(typeof App\.mayRunPayroll === 'function' && App\.mayRunPayroll\(\)\)\s*\n\s*\? `<button class="btn btn-primary" onclick="PayrollPage\.downloadDirectDeposit/);
    // ... and the weekly timesheets' review on Time Entries the same
    assert.match(read('time_entries.js'), /const admin = typeof App !== 'undefined' && \(App\.role === 'admin' \|\| \(typeof App\.mayRunPayroll === 'function' && App\.mayRunPayroll\(\)\)\);/);
});
