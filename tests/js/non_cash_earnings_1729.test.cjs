// Wages not paid in cash (#1729) on the pages: the list's words, the
// ready-made type, the form's fields, the run's own card, the register's
// column, and a benefit code's employer-side taxes. The server side is
// tests/test_non_cash_earnings_1729.py. Every name and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(JS, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const plain = x => JSON.parse(JSON.stringify(x));

function load(file, names, extra = {}) {
    const ctx = {
        console,
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-09-30',
        hint: text => `[?${text}]`,
        rowAction: label => `[${label}]`,
        listViewHtml: o => { ctx.list = o; return `<table>${o.items.map(o.row).join('')}</table>`; },
        accountLabel: a => a.name,
        openModal: (title, html) => { ctx.modal = { title, html }; },
        closeModal: () => {},
        toast: () => {},
        $: () => null,
        $$: () => [],
        window: {},
        ...extra,
    };
    vm.createContext(ctx);
    vm.runInContext(read(file), ctx);
    vm.runInContext(names.map(n => `this.${n} = ${n};`).join(''), ctx);
    return ctx;
}
const types = extra => load('earnings_types.js', ['EarningsTypesPage', 'PayrollRegisterPage'], extra);

const every = { subject_federal: true, subject_state: true, subject_local: true, subject_ss: true, subject_medicare: true, subject_futa: true, subject_suta: true };
const CAR = { id: 9, name: 'Car', calc_method: 'typed', ...every, is_active: true, used: false, non_cash: true };

test('the ready-made type is typed, federal income tax only, box 14 SCorp MP, shareholders only', () => {
    const p = plain(types().EarningsTypesPage.SHAREHOLDER_HEALTH);
    assert.deepEqual(p, {
        name: '2% Shareholder Health', calc_method: 'typed', multiplier: null, flat_amount: null, counts_overtime: false,
        expense_account_id: null, w2_box14_label: 'SCorp MP', non_cash: true, shareholders_only: true,
        subject_federal: true, subject_state: false, subject_local: false, subject_ss: false,
        subject_medicare: false, subject_futa: false, subject_suta: false,
    });
});

test('the page offers it until a type has its name, and the list marks both kinds', async () => {
    const page = async list => {
        const ctx = types({ API: { get: async url => (url === '/accounts' ? [] : list) } });
        return ctx.EarningsTypesPage.render();
    };
    assert.match(await page([]), /Add 2% Shareholder Health/);
    const html = await page([{ ...CAR, name: '2% shareholder health', shareholders_only: true }, { ...CAR, non_cash: false }]);
    assert.ok(!html.includes('Add 2% Shareholder Health'));
    const [marked, ordinary] = html.slice(html.indexOf('<table>')).split('</tr>');
    assert.match(marked, /Not paid in cash · 2% shareholders only/);
    assert.match(marked, /None: posts nothing/);
    assert.ok(!/Not paid|2% shareholders|posts nothing/.test(ordinary));
});

test('its form is filled in, says states differ, and saves as a new type', () => {
    const ctx = types({ $: () => ({ form: null }) });
    ctx.EarningsTypesPage.calcChanged = () => {};  // the browser test has it
    ctx.EarningsTypesPage.showForm(null, ctx.EarningsTypesPage.SHAREHOLDER_HEALTH);
    const { html } = ctx.modal;
    assert.match(html, /value="2% Shareholder Health"/);
    assert.match(html, /name="non_cash" checked/);
    assert.match(html, /name="shareholders_only" checked/);
    assert.match(html, /States differ: tick State income tax and Local income tax below if yours tax these premiums/);
    assert.match(html, /EarningsTypesPage\.save\(event, null\)/);
    // an ordinary new type has neither ticked, and no such note
    ctx.EarningsTypesPage.showForm();
    assert.ok(!/name="(non_cash|shareholders_only)" checked/.test(ctx.modal.html));
    assert.ok(!ctx.modal.html.includes('States differ'));
    assert.match(ctx.modal.html, /S corporation pays for a more than 2% shareholder, or the cost of group-term life insurance over \$50,000/);
});

test("a run line says which type is not cash, and the run's window has it on a card of its own", () => {
    const { EarningsTypesPage: T } = types();
    const who = s => s.employee_name;
    const stub = {
        employee_name: 'Lena <B>',
        earnings: [{ ...CAR, amount: 500 }, { ...CAR, name: 'Award', non_cash: false, amount: 40, subject_futa: false }],
        benefits: [
            { name: 'Group Life', employer_taxable: true, employer_amount: 12.5, ...Object.fromEntries(Object.keys(every).map(k => [`employer_${k}`, k !== 'subject_futa'])) },
            { name: 'Health', employer_taxable: false, employer_amount: 300 },
        ],
    };
    const html = T.runCardHtml({ stubs: [stub] }, who);
    const at = html.indexOf('aria-label="Taxable, not paid in cash"');
    const [cash, taxed] = [html.slice(0, at), html.slice(at)];
    assert.match(cash, /Award/);
    assert.ok(!cash.includes('Car'));
    assert.match(taxed, /Lena &lt;B&gt;[^]*Car[^]*\$500\.00[^]*Every tax[^]*Group Life[^]*\$12\.50[^]*Not subject to: Federal unemployment/);
    assert.ok(!html.includes('Health') && !taxed.includes('Award'));
    // only cash lines: the one card there was
    const only = T.runCardHtml({ stubs: [{ ...stub, earnings: [stub.earnings[1]], benefits: [] }] }, who);
    assert.ok(only.includes('Award') && !only.includes('not paid in cash'));
});

test('the register has its column after Net Pay, with a cell in every row', () => {
    const ctx = types();
    const R = ctx.PayrollRegisterPage;
    const zero = Object.fromEntries(R.MONEY.map(([k]) => [k, '0.00']));
    const r = { ...zero, employee_name: 'Lena', paychecks: 1, hours: '0.00', wages: '800.00', gross: '800.00', net: '700.00', earnings: [], non_cash: [{ key: 'type-9', amount: '500.00' }] };
    const other = { ...r, employee_name: 'Omar', non_cash: undefined };
    R._table({ paychecks: [r], employees: [r, other], total: r, earnings_types: [], non_cash: [{ key: 'type-9', name: 'Car' }] });
    const labels = ctx.list.columns.map(c => c.label || c);
    assert.deepEqual([...labels].slice(-2), ['Net Pay', 'Car (not paid in cash)']);
    assert.match(ctx.list.row(r), /\$500\.00<\/td>\s*(<\/tr>)?\s*$/);
    for (const x of [r, other]) assert.equal((ctx.list.row(x).match(/<td/g) || []).length, labels.length);
    assert.equal((ctx.list.foot().match(/<td|<th scope/g) || []).length, labels.length);
});

test("a benefit code's employer-side taxes show only when it is taxable to the employee", () => {
    const { BenefitsPage: B } = load('benefits.js', ['BenefitsPage']);
    const fresh = Object.fromEntries(B.EMPLOYER_TAXES.map(([k, , on]) => [k, on]));
    assert.deepEqual(fresh, {
        employer_subject_federal: true, employer_subject_state: true, employer_subject_local: true, employer_subject_ss: true,
        employer_subject_medicare: true, employer_subject_futa: false, employer_subject_suta: false,
    });
    assert.match(B._employerTaxHtml({ ...fresh, employer_taxable: false }), /^<fieldset id="ben-employer-tax"[^>]* hidden>/);
    const html = B._employerTaxHtml({ ...fresh, employer_taxable: true, employer_box14_label: 'G<TL' });
    assert.match(html, /^<fieldset id="ben-employer-tax" style="[^"]*">/);
    assert.equal((html.match(/type="checkbox"/g) || []).length, 7);
    assert.equal((html.match(/ checked/g) || []).length, 5);
    assert.match(html, /name="employer_box14_label" maxlength="20" value="G&lt;TL"/);
});
