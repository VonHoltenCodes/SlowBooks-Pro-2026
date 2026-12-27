// Union Payroll, piece 2 (#1654): the time entry form's union fields and
// the pay run's union breakdown. A time entry names a classification of
// the home local or of another local (grouped, the home local first; blank
// is the employee's own), with a shift mark; the form asks only with the
// area on and shows the fields only for an employee with a home local; the
// list shows the classification only with the area on. The pay run shows
// a union stub's hours by classification with the wage used and each fund
// line. The server side is tests/test_union_pay_runs_1654.py. Every name
// and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load(extra = {}, files = ['union_payroll.js']) {
    const elements = {};
    const ctx = {
        console,
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-07-06',
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        hintList: (about) => `<span class="hint-list" data-about="${about}"></span>`,
        statusBadge: s => `[${s}]`,
        Terms: { text: s => s },
        T: s => s,
        window: {},
        elements,
        document: { querySelectorAll: () => [], getElementById: id => elements[id] || null },
        ...extra,
    };
    vm.createContext(ctx);
    for (const f of files) vm.runInContext(fs.readFileSync(path.join(JS, f), 'utf8'), ctx);
    vm.runInContext('this.UnionPage = UnionPage; if (typeof TimeEntriesPage !== "undefined") this.TimeEntriesPage = TimeEntriesPage;', ctx);
    return ctx;
}

const HOME = {
    id: 1, name: 'Test Local 10',
    classifications: [
        { id: 10, name: 'Journeyman', kind: 'journeyman', is_active: true },
        { id: 11, name: 'Foreman <A>', kind: 'foreman', is_active: true },
        { id: 12, name: 'Retired step', kind: 'apprentice', is_active: false },
    ],
};
const AWAY = { id: 2, name: 'Test Local 20', classifications: [{ id: 20, name: 'Wireman', kind: 'journeyman', is_active: true }] };
const EMP = { id: 7, first_name: 'Uma', last_name: 'Example', union_local_id: 1, union_classification_id: 10 };
const PLAIN = { id: 8, first_name: 'Pat', last_name: 'Plain', union_local_id: null, union_classification_id: null };

test('a time entry names a classification of the home local or another, the home local first', () => {
    const { UnionPage } = load();
    const html = UnionPage.timeEntryClassOptions([AWAY, HOME], EMP, null);
    // blank is the employee's own, named
    assert.match(html, /^<option value="">Journeyman \(the employee's own\)<\/option>/);
    const groups = [...html.matchAll(/<optgroup label="([^"]*)">/g)].map(m => m[1]);
    assert.deepEqual(groups, [
        'Test Local 10 (home local)',
        'Test Local 20 (work in its area: wage from its sheet, funds to the home local)',
    ]);
    assert.match(html, /<option value="11" >Foreman &lt;A&gt;<\/option>/);
    assert.doesNotMatch(html, /Retired step/); // inactive, unless chosen
    assert.match(UnionPage.timeEntryClassOptions([AWAY, HOME], EMP, 12), /<option value="12" selected>Retired step/);
    assert.match(UnionPage.timeEntryClassOptions([AWAY, HOME], EMP, 20), /<option value="20" selected>Wireman/);
    assert.match(UnionPage.timeEntryClassOptions([HOME], null, null), /^<option value="">The employee's own<\/option>/);
});

test('the form sends the classification and the shift mark as the API takes them', () => {
    const { UnionPage } = load();
    assert.deepEqual(
        { ...UnionPage.timeEntryPayload({ union_classification_id: '11', union_second_wage: 'true' }) },
        { union_classification_id: 11, union_second_wage: true },
    );
    assert.deepEqual(
        { ...UnionPage.timeEntryPayload({ union_classification_id: '' }) },
        { union_classification_id: null, union_second_wage: false },
    );
    // the area off: the form has neither field and sends neither
    assert.deepEqual({ ...UnionPage.timeEntryPayload({ hours_regular: 8 }) }, { hours_regular: 8 });
});

test('the union fields are asked for only with the area on, and shown for a union employee', async () => {
    const off = load({ App: { featureOn: () => false }, API: { get: async () => { throw new Error('not asked'); } } });
    vm.runInContext('App = this.App; API = this.API;', off);
    assert.equal(await off.UnionPage.timeEntryFieldsHtml([EMP]), '');

    const asked = [];
    const on = load({
        App: { featureOn: k => k === 'union_payroll' },
        API: {
            get: async (p) => {
                asked.push(p);
                if (p.startsWith('/union/locals?')) return [{ id: 1 }, { id: 2 }];
                return p.endsWith('/1') ? HOME : AWAY;
            },
        },
    });
    vm.runInContext('App = this.App; API = this.API;', on);
    const html = await on.UnionPage.timeEntryFieldsHtml([EMP, PLAIN]);
    assert.deepEqual(asked, ['/union/locals?include_inactive=false', '/union/locals/1', '/union/locals/2']);
    assert.match(html, /<fieldset id="te-union" class="form-group" hidden/);
    assert.match(html, /<label for="te-union-class">Union classification/);
    assert.match(html, /name="union_second_wage" value="true"> Shift or off-hours work \(the second wage\)/);

    const box = { hidden: true }, sel = { innerHTML: '' }, second = { checked: true };
    Object.assign(on.elements, { 'te-union': box, 'te-union-class': sel, 'te-union-second': second });
    on.UnionPage.timeEntryEmployeeChanged('7');
    assert.equal(box.hidden, false);
    assert.match(sel.innerHTML, /^<option value="">Journeyman \(the employee's own\)/);
    on.UnionPage.timeEntryEmployeeChanged('8');
    assert.equal(box.hidden, true);
    assert.equal(second.checked, false);
});

test('the time entry list shows the classification only with the area on', async () => {
    const entries = [
        { id: 1, employee_id: 7, date: '2026-07-06', hours_regular: 8, hours_overtime: 0, hours_doubletime: 0, status: 'draft', pay_run_id: null, union_classification_name: 'Wireman (Test Local 20)', union_second_wage: true },
    ];
    const api = { get: async (p) => (p.startsWith('/employees') ? [EMP] : entries) };
    for (const on of [true, false]) {
        // the shared list (#1647) is stood in for by its headings and rows
        const list = {
            renderListPage: o => o.columns.map(c => `<th scope="col">${c.label || c}</th>`).join('') + o.items.map(o.row).join(''),
            rowAction: (label, call) => `<button onclick="${call}">${label}</button>`,
        };
        const ctx = load({ API: api, App: { featureOn: k => on && k === 'union_payroll' }, ...list }, ['union_payroll.js', 'time_entries.js']);
        vm.runInContext('App = this.App; API = this.API;', ctx);
        const html = await ctx.TimeEntriesPage.render();
        assert.equal(html.includes('<th scope="col">Classification</th>'), on);
        assert.equal(html.includes('Wireman (Test Local 20) <span class="badge" style="font-size:9px">shift wage</span>'), on);
    }
});

test("the pay run shows a union stub's hours by classification, the wage used and each fund", () => {
    const { UnionPage } = load();
    assert.equal(UnionPage.payBreakdownHtml({ union_wages: [] }, 'Pat Plain'), '');
    const html = UnionPage.payBreakdownHtml({
        union_wages: [
            { classification_name: 'Foreman <A>', local_name: 'Test Local 10', sheet_label: 'Sheet 1', second_wage: false, wage: 45, hours_regular: 8, hours_overtime: 2, hours_doubletime: 0, amount: 495 },
            { classification_name: 'Journeyman', local_name: 'Test Local 10', sheet_label: 'Sheet 2', second_wage: true, wage: 46, hours_regular: 6, hours_overtime: 0, hours_doubletime: 1, amount: 368 },
        ],
        union_funds: [
            { fund_name: 'Health', paid_by: 'employer', basis: 'hours_worked', classification_name: 'Journeyman', sheet_label: 'Sheet 1', hours_worked: 16, hours_reported: 16, base: 16, rate: 10, flat_amount: null, employee_amount: 0, employer_amount: 160 },
            { fund_name: 'Dues', paid_by: 'member', basis: 'percent_gross', classification_name: 'Journeyman', sheet_label: 'Sheet 1', hours_worked: 16, hours_reported: 16, base: 720, rate: 2, flat_amount: 0.25, employee_amount: 18.4, employer_amount: 0 },
            { fund_name: 'Assessment', paid_by: 'member', basis: 'flat_monthly', classification_name: 'Journeyman', sheet_label: 'Sheet 2', hours_worked: 33, hours_reported: 33, base: 1, rate: 25, flat_amount: null, employee_amount: 25, employer_amount: 0, charge_month: '2026-07' },
            { fund_name: 'Vacation', paid_by: 'taxed_then_deducted', basis: 'hours_worked', classification_name: 'Foreman <A>', sheet_label: 'Sheet 1', hours_worked: 10, hours_reported: 10, base: 10, rate: 3, flat_amount: null, employee_amount: 30, employer_amount: 0 },
        ],
    }, 'Uma <Example>');
    assert.match(html, /aria-label="Union pay: Uma &lt;Example&gt;"/);
    assert.match(html, /the employee's own pay rate is not used/);
    assert.match(html, /<td>Foreman &lt;A&gt;<\/td>\s*<td>Test Local 10, Sheet 1<\/td>/);
    assert.match(html, /<td>Journeyman \(shift wage\)<\/td>/);
    assert.match(html, /<td class="amount">\$45\.00<\/td><td class="amount">\$495\.00<\/td>/);
    assert.match(html, /<td>Health<\/td><td>Employer<\/td>/);
    assert.match(html, /\$10\.00\/hr/);
    assert.match(html, /<td class="amount">\$720\.00<\/td><td class="amount">2% \+ \$0\.25\/hr<\/td>/);
    assert.match(html, /<td class="amount">2026-07<\/td><td class="amount">\$25\.00 a month<\/td>/);
    assert.match(html, /<td>Taxed as wages, then deducted<\/td>/);
    assert.match(html, /<td>Dues<\/td><td>Deducted after tax<\/td>/);
});

// The form asks the server again on each change, and the answers can come
// back out of order (a slow one for the employee picked before). Only the
// newest question's answer is drawn.
test('a slow answer for the employee picked before never lands on the one picked now', async () => {
    const waiting = [];
    const api = { get: (p) => new Promise((resolve) => waiting.push({ p, resolve })) };
    const form = {
        employee_id: { value: '7' }, date: { value: '2026-07-07' },
        querySelectorAll: () => [], querySelector: () => null,
    };
    const box = { innerHTML: '', closest: () => form };
    const ctx = load({ API: api, URLSearchParams });
    vm.runInContext('API = this.API;', ctx);
    ctx.elements['te-union-options'] = box;
    ctx.UnionPage._teEmps = { 7: { id: 7, union_local_id: 1 }, 8: { id: 8, union_local_id: null } };
    const extras = { extras: [{ id: 3, name: 'Height', kind: 'premium_per_hour', amount: 2, taxable: true }] };

    // the union employee: asked, not yet answered
    const first = ctx.UnionPage.timeEntryContextChanged();
    assert.equal(waiting.length, 1);
    // then an employee with no home local: cleared at once, nothing asked
    form.employee_id.value = '8';
    await ctx.UnionPage.timeEntryContextChanged();
    assert.equal(waiting.length, 1);
    assert.equal(box.innerHTML, '');
    // the first answer arrives late: it is not drawn
    waiting[0].resolve(extras);
    await first;
    assert.equal(box.innerHTML, '');
    assert.equal(ctx.UnionPage._teCtx, null);

    // two questions for the union employee, answered newest first: the
    // newest answer stays
    form.employee_id.value = '7';
    const older = ctx.UnionPage.timeEntryContextChanged();
    const newer = ctx.UnionPage.timeEntryContextChanged();
    waiting[2].resolve(extras);
    await newer;
    assert.match(box.innerHTML, /Height/);
    waiting[1].resolve({ extras: [] });
    await older;
    assert.match(box.innerHTML, /Height/);
});
