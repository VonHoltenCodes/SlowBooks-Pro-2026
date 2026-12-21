// Union Payroll, piece 3 (#1654): the Fund Reports section on the Union
// Payroll page, the shortfall in the pay run's breakdown, and Benefits →
// Remittance showing what is billed. The server side is
// tests/test_union_fund_reports_1654.py. Every name and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load(files = ['union_payroll.js']) {
    const ctx = {
        console,
        URLSearchParams,
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-08-06',
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        hintList: about => `<span class="hint-list" data-about="${about}"></span>`,
        setTimeout: () => 0,
        window: {},
        document: { querySelectorAll: () => [], getElementById: () => null },
    };
    vm.createContext(ctx);
    for (const f of files) vm.runInContext(fs.readFileSync(path.join(JS, f), 'utf8'), ctx);
    vm.runInContext('this.UnionPage = typeof UnionPage !== "undefined" ? UnionPage : undefined; this.BenefitsPage = typeof BenefitsPage !== "undefined" ? BenefitsPage : undefined;', ctx);
    return ctx;
}

const REPORT = {
    local_id: 1, local_name: 'Test Local 10', vendor_id: 5, vendor_name: 'Test Fund Office <B>',
    vendor_address: [], no_office_note: '', account_number: 'ER-12345',
    month: '2026-07', month_words: 'July 2026', basis: 'period_end', basis_words: 'pay periods ending in the month',
    prepared: '2026-08-06',
    runs: [{ id: 9, period_start: '2026-07-01', period_end: '2026-07-14', pay_date: '2026-07-17' }],
    columns: [
        { fund_id: 1, name: 'Health', paid_by: 'employer', paid_by_words: 'Employer', basis: 'hours_worked', rate_words: '$10.00/hr', total: 330 },
        { fund_id: 2, name: 'Dues', paid_by: 'member', paid_by_words: 'Member', basis: 'percent_gross', rate_words: 'varies', total: 20 },
    ],
    hours_columns: [{ title: 'Hours reported', funds: ['Health', 'Dues'] }],
    rows: [
        { kind: 'line', employee_id: 3, name: 'Example, Uma', ssn_masked: '•••-••-1300', member_number: 'M-100', classification: 'Journeyman', hours_worked: 23, hours_reported: [23], wages: 1088, amounts: [230, 12], total: 242, short: true },
        { kind: 'line', employee_id: 3, name: 'Example, Uma', ssn_masked: '•••-••-1300', member_number: 'M-100', classification: 'Foreman', hours_worked: 10, hours_reported: [10], wages: 495, amounts: [100, 8], total: 108, short: false },
        { kind: 'subtotal', employee_id: 3, name: 'Example, Uma', ssn_masked: '', member_number: '', classification: 'Member total', hours_worked: 33, hours_reported: [33], wages: 1583, amounts: [330, 20], total: 350, short: true },
    ],
    hours_reported_totals: [33], total_hours_worked: 33, total_wages: 1583, total_due: 350,
    shortfalls: [{ employee_id: 3, employee_name: 'Uma Example', fund_name: 'Dues', classification_name: 'Journeyman', withheld: 12, figured: 31.91, short: 19.91, pay_date: '2026-07-17' }],
    members: 1, missing_full_ssn: 0,
    billing: { billed: 0, unbilled: 350, bills: [], problem: '' },
};

test('the report address carries the office, the month, the basis and full_ssn when asked', () => {
    const { UnionPage } = load();
    assert.equal(UnionPage.fundReportQuery({ local_id: 1, vendor_id: 5, month: '2026-07', basis: 'pay_date' }),
        'local_id=1&month=2026-07&basis=pay_date&vendor_id=5');
    // no fund office: the funds with none
    assert.equal(UnionPage.fundReportQuery({ local_id: 1, vendor_id: '', month: '2026-07' }),
        'local_id=1&month=2026-07&basis=period_end');
    assert.match(UnionPage.fundReportQuery({ local_id: 1, vendor_id: 5, month: '2026-07' }, { full_ssn: true }), /&full_ssn=true$/);
    assert.equal(UnionPage.lastMonth('2026-08-06'), '2026-07');
    assert.equal(UnionPage.lastMonth('2027-01-03'), '2026-12');
});

test('the fund offices are choices with their funds, the funds with no office last', () => {
    const { UnionPage } = load();
    const html = UnionPage.fundOfficeOptions([
        { vendor_id: 5, vendor_name: 'Test Fund Office', funds: [{ name: 'Health' }, { name: 'Dues' }] },
        { vendor_id: null, vendor_name: 'No fund office set', funds: [{ name: 'Pension <P>' }] },
    ], '');
    assert.match(html, /<option value="5" >Test Fund Office \(Health, Dues\)<\/option>/);
    assert.match(html, /<option value="" selected>No fund office set \(Pension &lt;P&gt;\)<\/option>/);
});

test('the report is a frozen wide table with the member as the row heading and the last four only', () => {
    const { UnionPage } = load();
    const html = UnionPage.fundReportHtml(REPORT);
    assert.match(html, /class="table-container table-container--frozen" data-page-wide/);
    assert.match(html, /<table class="table--frozen"/);
    assert.equal((html.match(/<th scope="row"/g) || []).length, 3 + 3); // rows + rate, who pays, totals
    assert.match(html, /•••-••-1300/);
    assert.match(html, /Test Fund Office &lt;B&gt;/);
    assert.match(html, /<th scope="col" class="amount">Health<\/th><th scope="col" class="amount">Dues<\/th>/);
    assert.match(html, /\$10\.00\/hr/);
    assert.match(html, /varies/);
    assert.match(html, /Employer account number: ER-12345/);
    assert.match(html, /href="#\/payroll\/9"/);
    // the short line is marked and the shortfall listed
    assert.equal((html.match(/>short<\/span>/g) || []).length, 1);
    assert.match(html, /\$12\.00 withheld of \$31\.91, \$19\.91 short/);
    // every row has the columns of the heading: member, SSN, member no.,
    // classification, hours worked, 1 reported, wages, 2 funds, total
    const firstRow = html.split('<tbody>')[1].split('</tr>')[0];
    assert.equal((firstRow.match(/<t[hd][ >]/g) || []).length, 10);
    const rateRow = html.split('<tfoot>')[1].split('</tr>')[0];
    assert.equal((rateRow.match(/<t[hd][ >]/g) || []).length, 10);
    // print and CSV, masked and full
    assert.match(html, /fund-reports\/print\?local_id=1&month=2026-07&basis=period_end&vendor_id=5'/);
    assert.match(html, /fund-reports\/csv\?local_id=1&month=2026-07&basis=period_end&vendor_id=5&full_ssn=true'/);
});

test('Make Bill shows while some is unbilled, and a billed month links its bill', () => {
    const { UnionPage } = load();
    assert.match(UnionPage.fundBillingHtml(REPORT), /Make Bill for \$350\.00/);
    const billed = { ...REPORT, billing: { billed: 350, unbilled: 0, bills: [{ bill_id: 44, bill_number: 'FUNDS-202607-L10', amount: 350 }], problem: '' } };
    const html = UnionPage.fundBillingHtml(billed);
    assert.doesNotMatch(html, /Make Bill/);
    assert.match(html, /Already billed: <a href="#\/bills\/44">FUNDS-202607-L10<\/a>/);
    const part = { ...REPORT, billing: { billed: 300, unbilled: 50, bills: [{ bill_id: 44, bill_number: 'B-1', amount: 300 }], problem: '' } };
    assert.match(UnionPage.fundBillingHtml(part), /Part billed/);
    assert.match(UnionPage.fundBillingHtml(part), /Make Bill for \$50\.00/);
    const odd = { ...REPORT, billing: { ...REPORT.billing, problem: 'These amounts cannot be billed exactly.' } };
    assert.doesNotMatch(UnionPage.fundBillingHtml(odd), /Make Bill/);
    assert.match(UnionPage.fundBillingHtml(odd), /cannot be billed exactly/);
    const none = { ...REPORT, vendor_id: null, vendor_name: 'No fund office set' };
    assert.doesNotMatch(UnionPage.fundBillingHtml(none), /Make Bill/);
    assert.match(UnionPage.fundBillingHtml(none), /Set a fund office/);
    assert.equal(UnionPage.fundBillingHtml({ ...REPORT, rows: [] }), '');
});

test('the pay run breakdown shows a short member line with what it figured', () => {
    const { UnionPage } = load();
    const stub = {
        employee_id: 3, employee_name: 'Uma Example',
        union_wages: [{ classification_name: 'Journeyman', local_name: 'Test Local 10', sheet_label: 'Sheet 1', hours_regular: 8, hours_overtime: 0, hours_doubletime: 0, wage: 40, amount: 320 }],
        union_funds: [
            { fund_name: 'Dues', paid_by: 'member', classification_name: 'Journeyman', sheet_label: 'Sheet 1', hours_worked: 8, hours_reported: 8, basis: 'percent_gross', base: 320, rate: 2, employee_amount: 4.5, employee_amount_figured: 6.4, employer_amount: 0 },
            { fund_name: 'Health', paid_by: 'employer', classification_name: 'Journeyman', sheet_label: 'Sheet 1', hours_worked: 8, hours_reported: 8, basis: 'hours_worked', base: 8, rate: 10, employee_amount: 0, employee_amount_figured: null, employer_amount: 80 },
        ],
    };
    const html = UnionPage.payBreakdownHtml(stub);
    assert.match(html, /\$4\.50 <span class="union-short-of">of \$6\.40 figured<\/span>/);
    assert.match(html, /Withheld short:.*one fund line was.*\(\$1\.90 short\)/s);
    const full = { ...stub, union_funds: [stub.union_funds[1]] };
    assert.doesNotMatch(UnionPage.payBreakdownHtml(full), /Withheld short/);
});

test('the employee form asks for the member number', async () => {
    const ctx = load();
    ctx.App = { featureOn: () => true };
    ctx.API = { get: async url => (url === '/union/locals' ? [] : {}) };
    const html = await ctx.UnionPage.employeeFieldsHtml({ union_member_number: 'M-<1>' });
    assert.match(html, /name="union_member_number" maxlength="40"[^>]*value="M-&lt;1&gt;"/);
});

test('Benefits → Remittance shows what is billed and offers a bill only for the rest', () => {
    const { BenefitsPage } = load(['benefits.js']);
    const row = (over = {}) => ({ vendor_id: 5, vendor_name: 'Test Fund Office', code: 'UN1', name: 'Health', employee_amount: 0, employer_amount: 330, total: 330, stub_count: 1, billed_total: 0, unbilled_total: 330, bills: [], ...over });
    let html = BenefitsPage.remittanceSectionsHtml([row()], '2026-07-01', '2026-07-31');
    assert.match(html, /Create bill/);
    html = BenefitsPage.remittanceSectionsHtml([row({ billed_total: 330, unbilled_total: 0, bills: [{ bill_id: 44, bill_number: 'FUNDS-202607-L10', amount: 330 }] })], '2026-07-01', '2026-07-31');
    assert.doesNotMatch(html, /Create bill/);
    assert.match(html, /Already billed/);
    assert.match(html, /<a href="#\/bills\/44">FUNDS-202607-L10<\/a>/);
    html = BenefitsPage.remittanceSectionsHtml([row({ vendor_id: null, vendor_name: null })], '2026-07-01', '2026-07-31');
    assert.match(html, /\(no vendor set\)/);
    assert.match(html, /set a remittance vendor/);
});

test('two ways of counting hours: short lettered headings and a key, never fund names in a heading', () => {
    const { UnionPage } = load();
    const rep = JSON.parse(JSON.stringify(REPORT));
    rep.hours_columns = [
        { title: 'Hours reported A', funds: ['Health'], key: 'Hours reported A: Health' },
        { title: 'Hours reported B', funds: ['Dues'], key: 'Hours reported B: Dues (overtime hours counted at the overtime multiplier)' },
    ];
    rep.rows = rep.rows.map(r => ({ ...r, hours_reported: [r.hours_worked, r.hours_worked + 1] }));
    rep.hours_reported_totals = [33, 35];
    const html = UnionPage.fundReportHtml(rep);
    assert.match(html, /<th scope="col" class="amount">Hours reported A<\/th>/);
    assert.match(html, /<th scope="col" class="amount">Hours reported B<\/th>/);
    assert.doesNotMatch(html, /<th[^>]*>Hours reported: /);
    assert.match(html, /<li>Hours reported B: Dues \(overtime hours counted at the overtime multiplier\)<\/li>/);
});

test('Benefits → Remittance: pay from before billing was tracked is never "Not yet billed"', () => {
    const { BenefitsPage } = load(['benefits.js']);
    const row = (over = {}) => ({ vendor_id: 5, vendor_name: 'Test Fund Office', code: 'UN1', name: 'Health', employee_amount: 0, employer_amount: 330, total: 330, stub_count: 1, billed_total: 0, unbilled_total: 0, untracked_total: 330, bills: [], ...over });
    let html = BenefitsPage.remittanceSectionsHtml([row()], '2026-07-01', '2026-07-31', '2026-12-20');
    assert.doesNotMatch(html, /Not yet billed/);
    assert.match(html, /Billing was not tracked for pay processed before 2026-12-20/);
    assert.match(html, /Create bill/);  // as it always was, behind the confirm
    assert.match(html, /<th scope="col" class="amount">Stubs<\/th>/);
    // pay processed since: as the last commit built it
    html = BenefitsPage.remittanceSectionsHtml([row({ untracked_total: 0, unbilled_total: 330 })], '2026-07-01', '2026-07-31', '2026-12-20');
    assert.match(html, /Not yet billed/);
    assert.doesNotMatch(html, /not tracked/);
    // a fresh company: no date, nothing untracked
    html = BenefitsPage.remittanceSectionsHtml([row({ untracked_total: undefined, unbilled_total: 330 })], '2026-07-01', '2026-07-31', null);
    assert.match(html, /Not yet billed/);
});
