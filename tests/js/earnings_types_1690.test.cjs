// Earnings types (#1690): the words of the list, the lines the New Pay Run
// form sends, the card in a run's own window and the payroll register's
// columns. The server side is tests/test_earnings_types_1690.py, the pages
// in a browser tests/test_browser_earnings_types_1690.py. Every name and
// number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(JS, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load(extra = {}) {
    const ctx = {
        console,
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-09-30',
        hint: () => '',
        rowAction: (label, onclick, { off = '' } = {}) => `[${label}${off ? ` off: ${off}` : ''}]`,
        listViewHtml: o => { ctx.list = o; return `<table>${o.items.map(o.row).join('')}</table>`; },
        accountLabel: a => `${a.account_number} - ${a.name}`,
        $$: () => [],
        window: {},
        ...extra,
    };
    vm.createContext(ctx);
    vm.runInContext(read('earnings_types.js'), ctx);
    vm.runInContext('this.Types = EarningsTypesPage; this.Register = PayrollRegisterPage;', ctx);
    return ctx;
}

const every = { subject_federal: true, subject_state: true, subject_local: true, subject_ss: true, subject_medicare: true, subject_futa: true, subject_suta: true };
const TYPES = [
    { id: 1, name: 'Holiday <A>', calc_method: 'hours_rate', ...every, is_active: true, used: true, expense_account_id: 5 },
    { id: 2, name: 'Call-In', calc_method: 'hours_multiplier', multiplier: 1.5, ...every, subject_ss: false, is_active: true, used: false, counts_overtime: true },
    { id: 3, name: 'Phone', calc_method: 'flat', flat_amount: 25, ...every, is_active: false, used: false },
    { id: 4, name: 'Commission', calc_method: 'typed', ...Object.fromEntries(Object.keys(every).map(k => [k, false])), is_active: true, used: false },
];

test('the list says how each type is figured, taxed and posted, and grays Delete once used', async () => {
    const ctx = load({ API: { get: async url => (url === '/accounts' ? [{ id: 5, account_number: '6112', name: 'Holiday Pay' }] : TYPES) } });
    const html = await ctx.Types.render();
    const rows = html.split('</tr>');
    assert.match(rows[0], /Holiday &lt;A&gt;/);
    assert.match(rows[0], /Hours × rate<[^]*Every tax[^]*6112 - Holiday Pay/);
    assert.match(rows[0], /\[Delete off: This type is on a pay run/);
    assert.match(rows[1], /Hours × rate × 1.5[^]*Not subject to: Social Security[^]*Gross wages account[^]*<td>Yes<\/td>[^]*\[Delete\]/);
    assert.match(rows[2], /row--dim[^]*inactive[^]*\$25.00 flat[^]*Make active/);
    assert.match(rows[3], /Typed on the pay run[^]*No tax/);
    assert.deepEqual([...ctx.list.columns].at(-1), 'Actions');
});

function row(emp, type, hours, amount) {
    const els = { '.pr-earn-emp': emp, '.pr-earn-type': type, '.pr-earn-hours': hours, '.pr-earn-amount': amount };
    return { querySelector: s => ({ value: String(els[s] ?? '') }) };
}

test('a run line sends the hours or the amount its type takes', () => {
    const lines = [row(7, 1, 8, 99), row(7, 4, 5, 300.1), row(8, 3, 1, 1), row(8, 2, '', '')];
    const { Types } = load({ $$: () => lines });
    Types._runTypes = TYPES;
    Types._runEmps = [{ id: 7, first_name: 'Hal', last_name: 'Example' }, { id: 8, first_name: 'Ida', last_name: 'Example' }];
    const sent = JSON.parse(JSON.stringify(Types.runLines([7, 8])));
    assert.deepEqual(sent, {
        7: [{ earnings_type_id: 1, hours: 8 }, { earnings_type_id: 4, amount: 300.1 }],
        // hours left blank go as 0, which the run refuses by name
        8: [{ earnings_type_id: 3 }, { earnings_type_id: 2, hours: 0 }],
    });
    // an employee not being paid: said, not dropped
    assert.throws(() => Types.runLines([7]), /Ida Example has a Phone line but is not ticked/);
});

test('with no type set up the New Pay Run form is as it was', () => {
    const { Types } = load();
    Types._runTypes = [];
    assert.equal(Types.runFormHtml(), '');
    assert.deepEqual({ ...Types.runLines([7]) }, {});
    Types._runTypes = TYPES;
    assert.match(Types.runFormHtml(), /Add Earnings/);
});

// 2.33.2 gate: the holiday-hours hint is where the lines are entered, on New
// Pay Run, not only on the Earnings Types page; and a register's name, date
// and period keep to one line.
test('New Pay Run says to leave holiday hours out of the hours entered', () => {
    const { Types } = load();
    Types._runTypes = TYPES;
    const html = Types.runFormHtml();
    assert.match(html, /<h3 id="pr-earnings-title"[^>]*>Other Earnings<\/h3>/);
    assert.match(html, /aria-labelledby="pr-earnings-title"/);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/earnings_types.js'), 'utf8');
    const form = src.slice(src.indexOf('runFormHtml()'), src.indexOf('addRunLine()'));
    assert.match(form, /hint\("Each line is added to the employee's regular pay\. Leave an hourly employee's holiday hours out of the hours entered above; a salary already pays a holiday\.", 'Other Earnings'\)/);
    const table = src.slice(src.indexOf('_table(data)'));
    assert.match(table, /const name = r => `<td style="white-space:nowrap">\$\{escapeHtml\(r\.employee_name\)\}<\/td>`/);
    assert.equal(table.slice(table.indexOf('const dates'), table.indexOf('const name')).split('white-space:nowrap').length - 1, 2);
});

test("the run's card lists the lines, and is not there without any", () => {
    const { Types } = load();
    const who = s => s.employee_name;
    assert.equal(Types.runCardHtml({ stubs: [{ employee_name: 'Hal', earnings: [] }, { employee_name: 'Ida' }] }, who), '');
    const html = Types.runCardHtml({ stubs: [{ employee_name: 'Hal <B>', earnings: [
        { ...TYPES[1], hours: 2, rate: 24.0385, amount: 72.12 }, { ...TYPES[3], hours: null, rate: null, amount: 10 }] }] }, who);
    assert.match(html, /Hal &lt;B&gt;[^]*Call-In[^]*2\.00[^]*\$24\.0385 × 1\.5[^]*\$72\.12/);
    assert.match(html, /Commission[^]*—[^]*—[^]*\$10\.00[^]*No tax/);
    assert.equal(Types.rateWords(20), '$20.00');
});

test('the register has columns only for what was paid', () => {
    const ctx = load();
    const zero = Object.fromEntries(ctx.Register.MONEY.map(([k]) => [k, '0.00']));
    const r = { ...zero, employee_name: 'Hal', paychecks: 1, hours: '40.00', wages: '800.00', gross: '960.00', net: '900.00', federal_tax: '60.00', earnings: [{ earnings_type_id: 1, hours: '8.00', amount: '160.00' }] };
    const data = { paychecks: [r], employees: [r], total: r, earnings_types: [{ id: 1, name: 'Holiday <A>', has_hours: true }] };
    const labels = () => ctx.list.columns.map(c => c.label || c);
    ctx.Register._table(data);
    assert.deepEqual([...labels()], ['Employee', 'Paychecks', 'Hours', 'Wages', 'Holiday &lt;A&gt; Hours', 'Holiday &lt;A&gt;', 'Gross Pay', 'Federal', 'Net Pay']);
    // as many cells in a row and in the total as there are columns
    assert.equal((ctx.list.row(r).match(/<td/g) || []).length, labels().length);
    assert.equal((ctx.list.foot().match(/<td|<th scope/g) || []).length, labels().length);
    ctx.Register._table({ ...data, earnings_types: [], employees: [{ ...r, earnings: [] }], total: { ...r, earnings: [] } });
    assert.ok(!labels().some(l => l.includes('Holiday')));
    assert.match(ctx.Register._table({ paychecks: [] }), /No processed pay run/);
});

test("the pages are an administrator's, in Payroll & HR, and leave with the area", () => {
    const app = read('app.js');
    const html = fs.readFileSync(path.join(__dirname, '../../index.html'), 'utf8');
    assert.match(app, /'\/hr\/earnings-types': \{ page: 'hr-earnings'/);
    assert.match(app, /'\/payroll\/register': \{ page: 'payroll'/);
    assert.match(app, /ADMIN_ONLY_PAGES: \[[^\]]*'hr-earnings'/);
    assert.match(app, /pages: \['employees', 'payroll'[^\]]*'hr-earnings'/);
    assert.match(html, /data-page="hr-earnings"/);
});

// 2.33.2 gate, PM3-9: the box is marked while its table is wider than it,
// and the bar it then always has is the screen's only
test('a register wider than its box is marked, one that fits is not', () => {
    const marks = [];
    const box = { scrollWidth: 1400, clientWidth: 1000, classList: { toggle: (c, on) => marks.push([c, on]) } };
    const { Register } = load({ document: { getElementById: id => (id === 'payroll-register-employees-table' ? box : null) } });
    Register._fit();
    box.scrollWidth = 1000;
    Register._fit();
    assert.deepEqual(marks, [['list-scroll--wide', true], ['list-scroll--wide', false]]);
    const css = fs.readFileSync(path.join(__dirname, '../../app/static/css/style.css'), 'utf8');
    assert.match(css, /@media screen \{\s*\.list-view > \.table-container\.list-scroll--wide \{ overflow-x: scroll; \}/);
});

// 2.33.3 round 2, PN2-1: a run processed ahead of its pay date was not in the
// register until Through was moved, because the range ended today
test('the register opens on the whole of this year, so a pay date after today is in it', async () => {
    const asked = [];
    const { Register } = load({
        API: { get: async url => { asked.push(url); throw new Error('stop here'); } },
        document: { getElementById: () => null },
    });
    await Register.render().catch(() => {});
    assert.equal(asked[0], '/payroll/register?start_date=2026-01-01&end_date=2026-12-31');
    assert.equal(Register._start, '2026-01-01');
    assert.equal(Register._end, '2026-12-31');
});
