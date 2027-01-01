// The company's optional areas (#1320): what an area turned off under
// Settings → Company → Features hides from the window, and that it hides
// nothing by default. The server side (the setting, the notes, the
// refusals) is tests/test_features_1320.py.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const JS = path.join(ROOT, 'app/static/js');
const read = (f) => fs.readFileSync(path.join(JS, f), 'utf8');

function load(settings, kind = 'business') {
    const ctx = {
        console, setTimeout, clearTimeout, Promise, JSON,
        window: { addEventListener() {}, dispatchEvent() {} },
        document: { addEventListener() {}, querySelectorAll: () => [], getElementById: () => null, title: '' },
        location: { hash: '#/' },
        history: { state: null, pushState() {}, replaceState() {} },
        $: () => null,
        $$: () => [],
        escapeHtml: s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]),
        toast: () => {},
        T: s => s,
        Terms: { init: () => {}, text: s => s, isNonprofit: () => kind === 'nonprofit', isConstruction: () => kind === 'construction', isRealEstate: () => kind === 'real_estate', mode: kind },
        API: { get: async () => ({}) },
    };
    vm.createContext(ctx);
    vm.runInContext(read('app.js') + '\nthis.App = App;', ctx);
    vm.runInContext(read('fast_rack.js') + '\nthis.FastRack = FastRack;', ctx);
    ctx.App.settings = settings || {};
    ctx.App.role = 'admin';
    return ctx;
}

const OFF_UNTIL_ON = ['union_payroll', 'portal_timesheets', 'brokerage', 'property_management'];
const OFF = (keys) => Object.fromEntries(keys.map(k => [`feature_${k}`, 'false']));

test('every area is on by default, and on for a setting left out', () => {
    const { App } = load({});
    // Union Payroll (#1654), Employee Timesheets (#1805), Brokerage (#1696) and Property Management (#1631) are off until turned on
    for (const key of Object.keys(App.FEATURES)) assert.equal(App.featureOn(key), !OFF_UNTIL_ON.includes(key), key);
    for (const key of OFF_UNTIL_ON) assert.equal(App.FEATURES[key].offByDefault, true);
    assert.equal(load({ feature_union_payroll: 'true' }).App.featureOn('union_payroll'), true);
    assert.equal(App.featureOn('no_such_area'), true);
    const { App: App2 } = load({ feature_budgets: 'true' });
    assert.equal(App2.featureOn('budgets'), true);
});

test('the table names the switches the server has, each with its words', () => {
    const { App } = load({});
    const server = fs.readFileSync(path.join(ROOT, 'app/services/features.py'), 'utf8').replace(/\s+/g, ' ');
    const found = {};
    // Feature("key", "Label"[, _kept("company type", "why" ...)][, on_by_default=False][, only_for="company type"])
    for (const m of server.matchAll(/Feature\( ?"([a-z_]+)", "([^"]+)",?( _kept\( ?"([a-z]+)",(?: "[^"]*")+,? ?\),?)?( on_by_default=False,?)?(?: only_for="([a-z_]+)",?)? ?\)/g)) {
        found[m[1]] = { label: m[2], kept: m[4] || '', offByDefault: !!m[5], only: m[6] || '' };
    }
    assert.deepEqual(Object.keys(found).sort(), Object.keys(App.FEATURES).sort());
    for (const [key, f] of Object.entries(App.FEATURES)) {
        assert.equal(f.setting, `feature_${key}`);
        assert.equal(f.label, found[key].label, key);
        assert.equal(!!f.construction, found[key].kept === 'construction', key);
        assert.equal(!!f.nonprofit, found[key].kept === 'nonprofit', key);
        assert.equal(!!f.offByDefault, found[key].offByDefault, key);
        assert.equal(f.only || '', found[key].only, key);
        assert.ok(f.hides && f.hides.endsWith('.'), key);
    }
});

test('what each area names is real: pages, Fast Rack ids, report views, search sections, Home cards', () => {
    const { App, FastRack } = load({});
    const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
    const reports = read('reports.js');
    const app = read('app.js');
    const widgets = fs.readFileSync(path.join(ROOT, 'app/services/dashboard_widgets.py'), 'utf8');
    for (const [key, f] of Object.entries(App.FEATURES)) {
        for (const page of f.pages || []) {
            assert.ok(html.includes(`data-page="${page}"`), `${key}: sidebar ${page}`);
            assert.ok(Object.values(App.routes).some(r => r.page === page), `${key}: route ${page}`);
        }
        for (const id of f.rack || []) assert.ok(FastRack.byId(id), `${key}: rack ${id}`);
        for (const view of f.reports || []) assert.ok(reports.includes(`'${view}':`), `${key}: report ${view}`);
        for (const sec of f.search || []) assert.ok(app.includes(`{ key: '${sec}', label:`), `${key}: search ${sec}`);
        for (const w of f.widgets || []) assert.ok(widgets.includes(`"${w}": (`), `${key}: widget ${w}`);
    }
    // Tax Forms is not Payroll & HR's: it prints vendors' 1099s too
    assert.ok(!App.FEATURES.payroll.pages.includes('hr-tax-forms'));
});

test('an area off: its pages, its Fast Rack buttons, its report cards and its search results', () => {
    const { App, FastRack } = load(OFF(['estimates', 'payroll', 'reseller_permits']));
    assert.equal(App.featureOn('estimates'), false);
    assert.equal(App.featureOfPage('estimates', true), 'estimates');
    assert.equal(App.featureOfPage('payroll', true), 'payroll');
    assert.equal(App.featureOfPage('hr-tax-forms', true), null);
    assert.equal(App.featureOfPage('budgets', true), null);  // on
    assert.equal(App.featureOfPage('budgets'), 'budgets');   // its area, on or off
    assert.equal(App.featureOff('reports', 'estimate-closing-rate'), true);
    assert.equal(App.featureOff('reports', 'budget-vs-actual'), false);
    assert.equal(App.featureOff('search', 'estimates'), true);
    const allowed = (id) => FastRack.allowed(FastRack.byId(id));
    for (const id of ['estimates', 'new_estimate', 'employees', 'payroll', 'new_employee', 'new_time_entry', 'hr_pto', 'reseller_permits', 'new_reseller_permit']) {
        assert.equal(allowed(id), false, id);
    }
    for (const id of ['budgets', 'purchase_orders', 'new_purchase_order', 'hr_tax_forms', 'create_invoice']) {
        assert.equal(allowed(id), true, id);
    }
});

test('Brokerage is a real estate company\'s, once turned on (#1696)', () => {
    const on = { feature_brokerage: 'true' };
    for (const kind of ['business', 'nonprofit', 'construction']) {
        const { App, FastRack } = load(on, kind);
        assert.equal(App.featureOn('brokerage'), false, kind);
        for (const id of ['brokerage_deals', 'brokerage_agents', 'brokerage_plans', 'brokerage_trust', 'new_deal']) assert.equal(FastRack.allowed(FastRack.byId(id)), false, `${kind} ${id}`);
    }
    assert.equal(load({}, 'real_estate').App.featureOn('brokerage'), false);
    const { App, FastRack } = load(on, 'real_estate');
    assert.equal(App.featureOn('brokerage'), true);
    assert.equal(FastRack.allowed(FastRack.byId('new_deal')), true);
    App.role = 'bookkeeper';
    assert.equal(FastRack.allowed(FastRack.byId('new_deal')), false);
    assert.equal(FastRack.allowed(FastRack.byId('brokerage_deals')), false);
});

test('Property Management is a real estate company\'s too, apart from Brokerage (#1631)', () => {
    const on = { feature_property_management: 'true' };
    const ids = ['leases', 'rent_roll', 'new_lease'];
    for (const kind of ['business', 'nonprofit', 'construction']) {
        const { App, FastRack } = load(on, kind);
        assert.equal(App.featureOn('property_management'), false, kind);
        for (const id of ids) assert.equal(FastRack.allowed(FastRack.byId(id)), false, `${kind} ${id}`);
    }
    // the other area's switch does not turn it on
    assert.equal(load({ feature_brokerage: 'true' }, 'real_estate').App.featureOn('property_management'), false);
    const { App, FastRack } = load(on, 'real_estate');
    assert.equal(App.featureOn('property_management'), true);
    assert.equal(App.featureOn('brokerage'), false);
    App.role = 'bookkeeper';
    for (const id of ids) assert.equal(FastRack.allowed(FastRack.byId(id)), true, id);
});

test('a construction company keeps its contractor areas, whatever is stored', () => {
    const settings = OFF(['estimates', 'purchase_orders', 'payroll', 'budgets']);
    const { App, FastRack } = load(settings, 'construction');
    for (const key of ['estimates', 'purchase_orders', 'payroll']) assert.equal(App.featureOn(key), true, key);
    assert.equal(App.featureOn('budgets'), false);
    assert.equal(FastRack.allowed(FastRack.byId('new_estimate')), true);
    const { App: business } = load(settings, 'business');
    assert.equal(business.featureOn('estimates'), false);
});

// The sidebar as index.html has it, after the start-up marks.
function sidebarWith(ctx, settings) {
    const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
    const nav = html.slice(html.indexOf('<ul class="nav-links"'), html.indexOf('</ul>', html.indexOf('<ul class="nav-links"')));
    const lis = [];
    for (const m of nav.matchAll(/<li([^>]*)>([\s\S]*?)<\/li>/g)) {
        const section = /class="nav-section"/.test(m[1]);
        const page = (m[2].match(/data-page="([^"]+)"/) || [])[1];
        lis.push({
            page, section,
            li: {
                dataset: {}, hidden: false,
                textContent: section ? m[2].replace(/&amp;/g, '&') : '',
                classList: { contains: c => section && c === 'nav-section' },
                querySelector: () => (page ? { dataset: { page } } : null),
            },
        });
    }
    ctx.$$ = () => lis.map(x => x.li);
    vm.runInContext('$$ = this.$$;', ctx);
    ctx.App.showCompany(settings);
    return Object.fromEntries(lis.filter(x => x.page).map(x => [x.page, x.li.hidden]));
}

test('the sidebar leaves out an area off, and shows it again when it is back on', () => {
    const ctx = load({});
    let shown = sidebarWith(ctx, OFF(['payroll', 'fixed_assets']));
    for (const p of ['employees', 'payroll', 'hr-onboarding', 'hr-time-entries', 'hr-pto', 'hr-benefits', 'hr-deductions', 'fixed-assets']) {
        assert.equal(shown[p], true, p);
    }
    for (const p of ['hr-tax-forms', 'reseller-permits', 'estimates', 'budgets', 'customers']) assert.equal(shown[p], false, p);
    // Union Payroll (#1654) is off until turned on
    const brokerage = ['brokerage-deals', 'brokerage-agents', 'brokerage-plans', 'brokerage-trust'];
    const leases = ['leases', 'rent-roll'];
    shown = sidebarWith(ctx, {});
    assert.equal(shown['hr-union'], true);
    assert.ok(Object.entries(shown).every(([p, h]) => h === ['hr-union', ...brokerage, ...leases].includes(p)));
    shown = sidebarWith(ctx, { feature_union_payroll: 'true' });
    // the brokerage pages are a real estate company's (#1696), and the leases (#1631)
    assert.ok(Object.entries(shown).every(([p, h]) => h === [...brokerage, ...leases].includes(p)));
    shown = sidebarWith(load({}, 'real_estate'), { feature_brokerage: 'true' });
    assert.ok(brokerage.every(p => shown[p] === false));
    assert.ok(leases.every(p => shown[p] === true));
    shown = sidebarWith(load({}, 'real_estate'), { feature_property_management: 'true' });
    assert.ok(brokerage.every(p => shown[p] === true));
    assert.ok(leases.every(p => shown[p] === false));
});

test('a turned-off page says so, with Settings for an administrator only', () => {
    const { App } = load({});
    App.role = 'admin';
    const admin = App._featureOffHtml('Create Estimates', 'Estimates');
    assert.match(admin, /Create Estimates is turned off for this company/);
    assert.match(admin, /Settings → Company → Features/);
    assert.match(admin, /href="#\/settings"/);
    App.role = 'bookkeeper';
    const other = App._featureOffHtml('Create Estimates', 'Estimates');
    assert.doesNotMatch(other, /href="#\/settings"/);
    assert.match(other, /An administrator can turn it on\./);
});

test('the router guards an area off by any address, a posting\'s own address excepted', () => {
    const app = read('app.js');
    const guard = app.slice(app.indexOf('const offArea ='), app.indexOf('// Payroll and HR are the administrator'));
    assert.match(guard, /route\.document \|\| route\.posting \? null : App\.featureOfPage\(route\.page, true\)/);
    assert.match(guard, /_featureOffHtml\(route\.label/);
});

test('Foreign currencies off: the form keeps the document\'s currency and rate, unseen', () => {
    const ctx = { escapeHtml: s => String(s ?? '').replace(/"/g, '&quot;'), App: undefined };
    vm.createContext(ctx);
    const utils = read('utils.js');
    const start = utils.indexOf('function featureOn(key)');
    const end = utils.indexOf('async function prefillFxRate');
    vm.runInContext(utils.slice(start, end) + '\nthis.f = currencyFormGroupsHtml; this.CURRENCIES = CURRENCIES;', ctx);
    // no shell (a probe): the fields as always
    assert.match(ctx.f('EUR', '1.1'), /<select name="currency"/);
    ctx.App = { featureOn: (k) => k !== 'foreign_currency' };
    const off = ctx.f('EUR', '1.1');
    assert.doesNotMatch(off, /<select|Exchange Rate/);
    assert.match(off, /type="hidden" name="currency" value="EUR"/);
    assert.match(off, /type="hidden" name="exchange_rate" value="1.1"/);
    const blank = ctx.f(null, null);
    assert.match(blank, /name="currency" value=""/);
    assert.match(blank, /name="exchange_rate" value=""/);
});

test('Purchase Orders off: an invoice draws no Linked purchase orders section (#1636)', () => {
    const src = read('invoices.js');
    const start = src.indexOf('    linkedPOsPanelHtml(inv) {');
    const body = src.slice(start, src.indexOf('\n    },\n', start) + 7);
    const ctx = { escapeHtml: s => String(s ?? ''), formatCurrency: n => String(n), on: true };
    ctx.featureOn = (key) => key !== 'purchase_orders' || ctx.on;
    ctx.PurchaseOrdersPage = { statusBadge: s => String(s) };
    vm.createContext(ctx);
    vm.runInContext(`const InvoicesPage = {\n    viewWord: () => 'invoice',\n${body}\n};\nthis.f = (inv) => InvoicesPage.linkedPOsPanelHtml(inv);`, ctx);
    const bare = { id: 7, status: 'sent', linked_purchase_orders: [] };
    const linked = { id: 8, status: 'sent', linked_purchase_orders: [{ id: 3, po_number: 'PO-0003', vendor_name: 'Harbor Supply', status: 'open', total: 120 }] };
    // on: the section, its list and the two buttons
    assert.match(ctx.f(bare), /id="inv-po-links"/);
    assert.match(ctx.f(bare), /Create PO/);
    assert.match(ctx.f(bare), /Link a PO/);
    assert.match(ctx.f(linked), /PO-0003/);
    // off: nothing, with or without links; the links themselves are kept
    ctx.on = false;
    assert.equal(ctx.f(bare), '');
    assert.equal(ctx.f(linked), '');
    assert.equal(linked.linked_purchase_orders.length, 1);
    // and what the switch says it hides names the section
    assert.match(load({}).App.FEATURES.purchase_orders.hides, /Linked purchase orders section/);
});

test('the Settings page draws one box per area, ticked while it shows', () => {
    const settings = read('settings.js');
    assert.match(settings, /id="settings-h-features">Features<\/h3>/);
    const ctx = load({});
    const body = settings.slice(settings.indexOf('    _featureTable() {'), settings.indexOf('    // what the server said of each area'));
    vm.runInContext(`const SettingsPage = {\n${body}\n};\nthis.SettingsPage = SettingsPage;`, ctx);
    const { SettingsPage } = ctx;
    const html = SettingsPage._featureSwitches({ feature_budgets: 'false' });
    // Brokerage (#1696) and Property Management (#1631) are offered to a real estate company only
    assert.doesNotMatch(html, /feature-brokerage|feature-property_management/);
    assert.match(SettingsPage._featureSwitches({ company_type: 'real_estate' }), /<input type="checkbox" id="feature-property_management"/);
    assert.match(SettingsPage._featureSwitches({ company_type: 'real_estate' }), /<input type="checkbox" id="feature-brokerage"/);
    for (const [key, f] of Object.entries(ctx.App.FEATURES).filter(([, f]) => !f.only)) {
        const box = html.match(new RegExp(`<input type="checkbox" id="feature-${key}"[^>]*>`))[0];
        assert.match(box, new RegExp(`name="${f.setting}"`));
        assert.match(box, /data-bool/);
        assert.equal(/ checked /.test(box), key !== 'budgets' && !OFF_UNTIL_ON.includes(key), key);
        assert.doesNotMatch(box, /disabled/);
    }
    // a construction company's contractor areas are ticked and locked
    const con = SettingsPage._featureSwitches({ company_type: 'construction', feature_estimates: 'false' });
    const est = con.match(/<input type="checkbox" id="feature-estimates"[^>]*>/)[0];
    assert.match(est, / checked /);
    assert.match(est, /disabled/);
    assert.doesNotMatch(con.match(/<input type="checkbox" id="feature-budgets"[^>]*>/)[0], /disabled/);
    // the payroll sections of Settings go with Payroll & HR (Pay Stub
    // Emails is the fourth, #1950; Pay Runs the fifth, #1966)
    assert.equal(SettingsPage._featureHidden({ feature_payroll: 'false' }, 'payroll'), ' hidden');
    assert.equal(SettingsPage._featureHidden({}, 'payroll'), '');
    assert.equal((settings.match(/data-feature="payroll"\$\{SettingsPage\._featureHidden\(s, 'payroll'\)\}/g) || []).length, 5);
});

// ---- Online Payments and Email Reminders (#1648) ---------------------------

test('Email Reminders off: the Collections page, its Fast Rack button and its sidebar entry', () => {
    const { App, FastRack } = load(OFF(['email_reminders']));
    assert.equal(App.featureOfPage('collections', true), 'email_reminders');
    assert.equal(FastRack.allowed(FastRack.byId('collections')), false);
    assert.equal(FastRack.allowed(FastRack.byId('create_invoice')), true);
    const shown = sidebarWith(load({}), OFF(['email_reminders']));
    assert.equal(shown.collections, true);
    assert.equal(shown.customers, false);
    assert.equal(load({}).App.featureOfPage('collections', true), null);
});

test('Email Reminders off: the window asks for no reminder run', () => {
    for (const [settings, asked] of [[{}, 1], [OFF(['email_reminders']), 0]]) {
        const ctx = load(settings);
        const calls = [];
        ctx.sessionStorage = { getItem: () => null, setItem() {} };
        ctx.API = { post: (url) => { calls.push(url); return Promise.resolve({ ran: false }); } };
        vm.runInContext('sessionStorage = this.sessionStorage; API = this.API;', ctx);
        ctx.App.checkReminders();
        assert.equal(calls.length, asked, JSON.stringify(settings));
        if (asked) assert.equal(calls[0], '/collections/reminders/run-if-due');
    }
});

test('Online Payments off: the No online payment box is kept, unseen, with the document\'s choice', () => {
    const ctx = { escapeHtml: s => String(s ?? '').replace(/"/g, '&quot;'), App: undefined };
    vm.createContext(ctx);
    const utils = read('utils.js');
    const start = utils.indexOf('function featureOn(key)');
    const end = utils.indexOf('// Multi-currency:');
    vm.runInContext(utils.slice(start, end) + '\nthis.f = noOnlinePaymentGroupHtml;', ctx);
    const on = ctx.f(true, 'Paid some other way');
    assert.match(on, /<label>Online payment<\/label>/);
    assert.match(on, /name="no_online_payment" title="Paid some other way" checked/);
    ctx.App = { featureOn: (k) => k !== 'online_payments' };
    const kept = ctx.f(true, 'Paid some other way');
    assert.doesNotMatch(kept, /<label|form-group/);
    assert.match(kept, /type="checkbox" name="no_online_payment"[^>]* hidden checked>/);
    assert.doesNotMatch(ctx.f(false, 'x'), /checked/);
    // the invoice and the recurring schedule both draw it there
    assert.match(read('invoices.js'), /const onlineGroup = noOnlinePaymentGroupHtml\(/);
    assert.match(read('recurring.js'), /\$\{noOnlinePaymentGroupHtml\(rec\.no_online_payment,/);
    assert.doesNotMatch(read('invoices.js') + read('recurring.js'), /<input type="checkbox" name="no_online_payment"/);
    // the invoice view's Copy Payment Link follows the switch
    assert.match(read('invoices.js'), /inv\.no_online_payment \|\| !featureOn\('online_payments'\) \? '' : `<button[^`]*copyPaymentLink/);
});

test('the Online Payments and Collections sections of Settings go with their switches', () => {
    const settings = read('settings.js');
    assert.match(settings, /data-feature="online_payments"\$\{SettingsPage\._featureHidden\(s, 'online_payments'\)\} role="group" aria-labelledby="settings-h-online-payments"/);
    assert.match(settings, /id="settings-collections" data-feature="email_reminders"\$\{SettingsPage\._featureHidden\(s, 'email_reminders'\)\}/);
});

// ---- Classes (#1648) --------------------------------------------------------
// Every class field, column and filter goes through ClassPick (utils.js),
// tests/js/class_pickers_shared_1648.test.cjs; here, the area's own parts.

test('Classes off: the Classes page, its Fast Rack button, search section, reports and sidebar entry', () => {
    const { App, FastRack } = load(OFF(['classes']));
    assert.equal(App.featureOn('classes'), false);
    assert.equal(App.featureOfPage('classes', true), 'classes');
    assert.equal(FastRack.allowed(FastRack.byId('classes')), false);
    for (const view of ['profit-loss-by-class', 'profit-loss-unclassified', 'reclassify']) {
        assert.equal(App.featureOff('reports', view), true, view);
    }
    assert.equal(App.featureOff('reports', 'profit-loss'), false);
    assert.equal(App.featureOff('search', 'classes'), true);
    assert.equal(App.featureOff('search', 'customers'), false);
    const shown = sidebarWith(load({}), OFF(['classes']));
    assert.equal(shown.classes, true);
    assert.equal(shown.accounts, false);
    assert.equal(load({}).App.featureOfPage('classes', true), null);
});

test('a nonprofit keeps Classes, its funds, whatever is stored; a construction company does not', () => {
    const settings = OFF(['classes', 'budgets']);
    const { App, FastRack } = load(settings, 'nonprofit');
    assert.equal(App.featureOn('classes'), true);
    assert.equal(App.featureOn('budgets'), false);
    assert.equal(FastRack.allowed(FastRack.byId('classes')), true);
    // the contractor areas are a construction company's, not a nonprofit's
    assert.equal(load(OFF(['estimates']), 'nonprofit').App.featureOn('estimates'), false);
    assert.equal(load(settings, 'construction').App.featureOn('classes'), false);
    assert.equal(load(settings, 'business').App.featureOn('classes'), false);
});

test('Settings: a nonprofit\'s Classes box is ticked and locked with its reason; the Classes section goes with the switch', () => {
    const settings = read('settings.js');
    const body = settings.slice(settings.indexOf('    _featureTable() {'), settings.indexOf('    // what the server said of each area'));
    for (const kind of ['nonprofit', 'construction', 'business']) {
        const ctx = load({}, kind);
        vm.runInContext(`const SettingsPage = {\n${body}\n};\nthis.SettingsPage = SettingsPage;`, ctx);
        const html = ctx.SettingsPage._featureSwitches({ company_type: kind, feature_classes: 'false' });
        const box = html.match(/<input type="checkbox" id="feature-classes"[^>]*>/)[0];
        const note = html.match(/<div class="hint" id="feature-classes-note"[^>]*>([^<]*)<\/div>/);
        if (kind === 'nonprofit') {
            assert.match(box, / checked /);
            assert.match(box, /disabled/);
            assert.equal(note[1], 'Classes stays on for a nonprofit company.');
            assert.doesNotMatch(note[0], / hidden/);
            assert.equal(ctx.SettingsPage._featureHidden({ company_type: kind, feature_classes: 'false' }, 'classes'), '');
        } else {
            assert.doesNotMatch(box, / checked /, kind);
            assert.doesNotMatch(box, /disabled/, kind);
            assert.equal(note[1], '', kind);
            assert.equal(ctx.SettingsPage._featureHidden({ company_type: kind, feature_classes: 'false' }, 'classes'), ' hidden');
        }
        // the construction lock is as it was
        const est = html.match(/<div class="hint" id="feature-estimates-note"[^>]*>([^<]*)<\/div>/)[1];
        assert.equal(est, kind === 'construction' ? 'Estimates stays on for a construction company.' : '', kind);
    }
    assert.match(settings, /data-group="lists" data-feature="classes"\$\{SettingsPage\._featureHidden\(s, 'classes'\)\} role="group" aria-labelledby="settings-h-classes"/);
});
