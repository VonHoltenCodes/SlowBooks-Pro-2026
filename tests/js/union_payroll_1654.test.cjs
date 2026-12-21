// Union Payroll, piece 1 (#1654): the rate sheet editor's logic. The grid
// is read into the API's wage rows and cells, the options against the
// server's registry, the extras by row; every input of the grid says where
// it sits; a name typed by the user is escaped; the employee form asks for
// a home local only with the area on. The server side is
// tests/test_union_rate_sheets_1654.py. Every name and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load(extra = {}) {
    const ctx = {
        console,
        escapeHtml: s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]),
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2027-06-01',
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        hintList: (about) => `<span class="hint-list" data-about="${about}"></span>`,
        Terms: { text: s => s },
        T: s => s,
        window: {},
        document: { querySelectorAll: () => [], getElementById: () => null },
        ...extra,
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'union_payroll.js'), 'utf8') + '\nthis.UnionPage = UnionPage;', ctx);
    return ctx;
}

const LOCAL = {
    id: 1, name: 'Carpenters Local 100',
    classifications: [
        { id: 10, name: 'Journeyman', kind: 'journeyman', sort_order: 10, is_active: true },
        { id: 11, name: 'Foreman <A>', kind: 'foreman', sort_order: 20, is_active: true },
        { id: 12, name: 'Retired step', kind: 'apprentice', sort_order: 30, is_active: false },
    ],
    funds: [
        { id: 20, name: 'Test Fund', basis: 'hours_worked', paid_by: 'employer', is_active: true },
        { id: 21, name: 'Dues', basis: 'percent_gross', paid_by: 'member', is_active: true },
        { id: 22, name: 'Old Fund', basis: 'flat_monthly', paid_by: 'employer', is_active: false },
    ],
};

const SHEET = {
    id: 5, local_id: 1, label: 'June sheet', effective_from: '2027-06-01', effective_from_time: null, effective_to: null,
    options: { daily_minimum_hours: 4 },
    wages: [
        { classification_id: 10, method: 'amount', value: 40, base_classification_id: null, second_wage: 44 },
        { classification_id: 11, method: 'dollars_over', value: 3, base_classification_id: 10, second_wage: null },
    ],
    cells: [
        { fund_id: 20, classification_id: null, rate: 10, flat_amount: null, at_overtime_multiplier: false },
        { fund_id: 21, classification_id: 11, rate: 2.5, flat_amount: 0.25, at_overtime_multiplier: true },
    ],
    resolved: [{ classification_id: 10, wage: 40, second_wage: 44 }, { classification_id: 11, wage: 43, second_wage: 47 }],
    extras: [],
};

test('the grid reads into wage rows and cells, blanks left out', () => {
    const { UnionPage } = load();
    const values = {
        'w-10-method': 'amount', 'w-10-value': '40.00', 'w-10-base': '11', 'w-10-second': '44',
        'w-11-method': 'percent_of', 'w-11-value': '50', 'w-11-base': '10', 'w-11-adv-hours': '1000', 'w-11-adv-to': '10',
        'w-12-method': 'amount', 'w-12-value': '',
        'c-20-all-rate': '10.0000', 'c-20-all-flat': '', 'c-20-all-ot': '',
        'c-20-11-rate': '', 'c-20-11-flat': '0.25', 'c-20-11-ot': 'on',
        'c-21-10-rate': ' ', 'c-21-10-flat': '',
    };
    const got = UnionPage.gridPayload(values, [10, 11, 12], [20, 21]);
    assert.deepEqual(JSON.parse(JSON.stringify(got)), {
        wages: [
            // an amount names no base, whatever the hidden box holds
            { classification_id: 10, method: 'amount', value: '40.00', base_classification_id: null, second_wage: '44', advance_after_hours: null, advance_to_classification_id: null },
            { classification_id: 11, method: 'percent_of', value: '50', base_classification_id: 10, second_wage: null, advance_after_hours: '1000', advance_to_classification_id: 10 },
        ],
        cells: [
            { fund_id: 20, classification_id: null, rate: '10.0000', flat_amount: null, at_overtime_multiplier: false },
            { fund_id: 20, classification_id: 11, rate: '0', flat_amount: '0.25', at_overtime_multiplier: true },
        ],
    });
});

test('the options read against the registry: only what is set is sent', () => {
    const { UnionPage } = load();
    const registry = [
        { key: 'round_partial_hours', kind: 'switch' },
        { key: 'no_contribution_hours', kind: 'switch' },
        { key: 'daily_minimum_hours', kind: 'number' },
        { key: 'overtime_rule', kind: 'group', fields: [{ key: 'daily_after_hours' }, { key: 'saturday_multiplier' }] },
    ];
    assert.deepEqual(JSON.parse(JSON.stringify(UnionPage.optionsPayload({}, registry))), {});
    const got = UnionPage.optionsPayload({
        'opt-round_partial_hours': 'on', 'opt-no_contribution_hours': '',
        'opt-daily_minimum_hours': '4', 'opt-overtime_rule-daily_after_hours': '8', 'opt-overtime_rule-saturday_multiplier': '',
    }, registry);
    assert.deepEqual(JSON.parse(JSON.stringify(got)), {
        round_partial_hours: true, daily_minimum_hours: 4, overtime_rule: { daily_after_hours: 8 },
    });
});

test('the extras read by row; a row with no name is dropped', () => {
    const { UnionPage } = load();
    const got = UnionPage.extrasPayload({
        'x-0-name': 'Height premium', 'x-0-kind': 'premium_per_hour', 'x-0-amount': '1.50', 'x-0-taxable': 'on',
        'x-1-name': '  ', 'x-1-kind': 'daily_allowance', 'x-1-amount': '9', 'x-1-taxable': 'on',
        'x-2-name': 'Parking', 'x-2-kind': 'daily_allowance', 'x-2-amount': '', 'x-2-taxable': '',
    });
    assert.deepEqual(JSON.parse(JSON.stringify(got)), [
        { name: 'Height premium', kind: 'premium_per_hour', amount: '1.50', taxable: true },
        { name: 'Parking', kind: 'daily_allowance', amount: '0', taxable: false },
    ]);
});

test('units, dates and names for the screen reader', () => {
    const { UnionPage } = load();
    assert.equal(UnionPage.rateUnit('hours_paid'), '$/hour');
    assert.equal(UnionPage.rateUnit('percent_straight_rate'), '%');
    assert.equal(UnionPage.rateUnit('flat_monthly'), '$/month');
    assert.equal(UnionPage.sheetDates(SHEET), 'From 2027-06-01, with no end');
    assert.equal(UnionPage.sheetDates({ effective_from: '2027-06-01', effective_from_time: '07:00:00', effective_to: '2028-05-31' }),
        'From 2027-06-01 at 07:00 to 2028-05-31');
    const fund = LOCAL.funds[1];
    assert.equal(UnionPage.cellName(fund, 'Journeyman'), 'Dues rate, Journeyman (%)');
    assert.equal(UnionPage.cellName(fund, 'Journeyman', 'flat'), 'Dues, Journeyman, flat part ($/hour)');
});

test('the grid: classifications down, funds across, wages first, every input named', () => {
    const { UnionPage } = load();
    const html = UnionPage.gridHtml(SHEET, LOCAL);
    // the inactive classification and fund with nothing on the sheet stay off it
    assert.doesNotMatch(html, /Retired step/);
    assert.doesNotMatch(html, /Old Fund/);
    const heads = [...html.matchAll(/<th scope="col"[^>]*>(?:<div[^>]*>)?([^<]+)/g)].map(m => m[1]);
    assert.deepEqual(heads, ['Classification', 'Wage', 'Shift wage', 'Next step after hours', 'Test Fund', 'Dues']);
    const rows = [...html.matchAll(/<th scope="row"[^>]*>([^<]+)/g)].map(m => m[1]);
    assert.deepEqual(rows, ['Every classification', 'Journeyman', 'Foreman &lt;A&gt;']);
    assert.doesNotMatch(html, /Foreman <A>/);
    // every field in the grid has an accessible name
    const fields = [...html.matchAll(/<(input|select)\b[^>]*>/g)].map(m => m[0]);
    assert.ok(fields.length > 10);
    // (the two boxes under the grid are named by their labels)
    for (const f of fields) assert.match(f, /aria-label="[^"]+"|id="union-show-(more|adv)"/, f);
    assert.match(html, /<label for="union-show-more"/);
    assert.match(html, /<label for="union-show-adv"/);
    assert.match(html, /aria-label="Test Fund rate, every classification \(\$\/hour\)"/);
    assert.match(html, /aria-label="Dues rate, Foreman &lt;A&gt; \(%\)"/);
    // the saved values are in place, and a figured wage shows its dollars
    assert.match(html, /name="c-20-all-rate"[^>]*value="10"/);
    assert.match(html, /name="w-11-value"[^>]*value="3"/);
    assert.match(html, /= \$43\.00/);
    // a two-part cell shows the flat part and the OT box from the start
    assert.match(html, /id="union-show-more"[^>]*\schecked\s/);
    assert.match(html, /name="c-21-11-ot"[^>]*checked/);
    assert.match(html, /onsubmit="UnionPage\.saveGrid\(event, 5\)"/);
});

test('the apprentice columns are off the sheet until a row needs them, and their values stay in the form', () => {
    const { UnionPage } = load();
    const adv = html => [...html.matchAll(/<(th|td)\b[^>]*class="union-adv"[^>]*>/g)].map(m => m[0]);
    // no apprentice step and no next step typed: heading, the defaults row's
    // cell and each row's cell are hidden, the box under the grid is clear
    let html = UnionPage.gridHtml(SHEET, LOCAL);
    let cells = adv(html);
    assert.equal(cells.length, 4);
    for (const c of cells) assert.match(c, /\bhidden\b/, c);
    assert.doesNotMatch(html, /id="union-show-adv"[^>]*\schecked\s/);
    // the inputs are still in the form, so a save sends what was there
    assert.match(html, /name="w-10-adv-hours"/);
    assert.match(html, /name="w-10-adv-to"/);
    // an apprentice classification on the sheet shows them
    const withStep = { ...LOCAL, classifications: [...LOCAL.classifications, { id: 13, name: 'Step 1', kind: 'apprentice', sort_order: 40, is_active: true }] };
    html = UnionPage.gridHtml(SHEET, withStep);
    cells = adv(html);
    assert.equal(cells.length, 5);
    for (const c of cells) assert.doesNotMatch(c, /\bhidden\b/, c);
    assert.match(html, /id="union-show-adv"[^>]*\schecked\s/);
    // so does a next step typed on any row
    const typed = { ...SHEET, wages: [{ ...SHEET.wages[0], advance_after_hours: 1000, advance_to_classification_id: 11 }, SHEET.wages[1]] };
    html = UnionPage.gridHtml(typed, LOCAL);
    for (const c of adv(html)) assert.doesNotMatch(c, /\bhidden\b/, c);
    assert.match(html, /name="w-10-adv-hours"[^>]*value="1000"/);
});

test('a sheet with no classifications says to add them first', () => {
    const { UnionPage } = load();
    const html = UnionPage.gridHtml({ ...SHEET, wages: [], cells: [] }, { ...LOCAL, classifications: [] });
    assert.match(html, /Add the local&#39;s classifications first/);
});

test('the options form draws from the registry and shows what is set', () => {
    const { UnionPage } = load();
    const registry = [
        { key: 'round_partial_hours', kind: 'switch', label: 'Count a partial hour', help: 'h' },
        { key: 'daily_minimum_hours', kind: 'number', label: 'Daily minimum paid hours', help: 'h', low: 0.25, high: 24, fields: [] },
        { key: 'overtime_rule', kind: 'group', label: 'Overtime rule', help: 'h', fields: [{ key: 'daily_after_hours', label: 'After hours in a day', low: 1, high: 24 }] },
    ];
    const html = UnionPage.headerHtml(SHEET, registry);
    assert.match(html, /name="opt-round_partial_hours"(?![^>]*checked)/);
    assert.match(html, /name="opt-daily_minimum_hours"[^>]*value="4"/);
    assert.match(html, /name="opt-overtime_rule-daily_after_hours"[^>]*value=""/);
    assert.match(html, /<legend>Overtime rule/);
});

test('the employee form asks for a home local only with Union Payroll on', async () => {
    const off = load({ App: { featureOn: () => false }, API: { get: async () => { throw new Error('not asked'); } } });
    vm.runInContext('App = this.App; API = this.API;', off);
    assert.equal(await off.UnionPage.employeeFieldsHtml({}), '');
    const asked = [];
    const on = load({
        App: { featureOn: k => k === 'union_payroll' },
        API: {
            get: async (p) => {
                asked.push(p);
                if (p === '/union/locals') return [{ id: 1, name: 'Carpenters Local 100', is_active: true }, { id: 2, name: 'Closed Local', is_active: false }];
                return LOCAL;
            },
        },
    });
    vm.runInContext('App = this.App; API = this.API;', on);
    const html = await on.UnionPage.employeeFieldsHtml({ union_local_id: 1, union_classification_id: 11 });
    assert.deepEqual(asked, ['/union/locals', '/union/locals/1']);
    assert.match(html, /<label for="emp-union-local">Home local<\/label>/);
    assert.match(html, /<option value="1" selected>Carpenters Local 100/);
    assert.doesNotMatch(html, /Closed Local/);
    assert.match(html, /<option value="11" selected>Foreman &lt;A&gt;/);
    assert.doesNotMatch(html, /Retired step/);
});

test('the page is wired: route, sidebar, script, feature, administrator', () => {
    const app = fs.readFileSync(path.join(JS, 'app.js'), 'utf8');
    const html = fs.readFileSync(path.join(__dirname, '../../index.html'), 'utf8');
    assert.match(app, /'\/hr\/union':\s+\{ page: 'hr-union'/);
    assert.match(app, /'\/hr\/union\/:id':\s+\{ page: 'hr-union'/);
    assert.match(app, /'\/hr\/union\/sheets\/:id': \{ page: 'hr-union'/);
    assert.match(app, /ADMIN_ONLY_PAGES: \[[^\]]*'hr-union'/);
    assert.match(html, /data-page="hr-union"/);
    assert.match(html, /<script src="\/static\/js\/union_payroll\.js"><\/script>/);
});
