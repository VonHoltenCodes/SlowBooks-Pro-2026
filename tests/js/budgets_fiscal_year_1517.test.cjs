// Budgets by fiscal year on a Months calendar (#1517): a company whose
// fiscal year starts in July sees FY2027 on the Budgets page as July 2026
// to June 2027, each column saving the month and calendar year it is
// headed with, and Budget vs Actual reads the same fiscal year; a company
// whose fiscal year is the calendar year gets the page it always had
// (tests/test_budgets_fiscal_year_1517.py pins the server side).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/budgets.js'), 'utf8');

const JULY_INFO = {
    scheme: 'months', is_weeks: false, period_count: 12, has_quarters: true,
    this_year: { label: 'FY2027', start: '2026-07-01', end: '2027-06-30' },
};
const JANUARY_INFO = {
    scheme: 'months', is_weeks: false, period_count: 12, has_quarters: true,
    this_year: { label: '2026', start: '2026-01-01', end: '2026-12-31' },
};
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const FY2027 = [7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6].map(m => {
    const year = m >= 7 ? 2026 : 2027;
    return { key: `${year}-${String(m).padStart(2, '0')}`, year, month: m, name: MON[m - 1], label: `${MON[m - 1]} ${year}` };
});
const CAL = {
    basis: 'month', fiscal_year: 2027, label: 'FY2027', start_month: 7,
    start_date: '2026-07-01', end_date: '2027-06-30', months: FY2027,
    sentence: 'Fiscal year FY2027 runs from Wednesday, July 1, 2026 through Wednesday, June 30, 2027.',
};
const ACCOUNTS = [
    { id: 7, name: 'Supplies', account_type: 'expense' },
    { id: 8, name: 'Checking', account_type: 'asset' },
];

function load(info, answers = {}, cells = []) {
    const calls = [];
    const posted = [];
    const opened = [];
    const context = {
        console, JSON, Number, Math, String, parseInt, parseFloat, isNaN, Promise,
        App: {
            settings: info ? { fiscal_calendar_info: info } : {},
            _accountTree: () => ({ path: (a) => a.name }),
            navigate: () => {},
        },
        API: {
            get: async (url) => {
                calls.push(url);
                for (const [k, v] of Object.entries(answers)) if (url.startsWith(k)) return v;
                return [];
            },
            post: async (url, body) => { posted.push([url, body]); return { saved: body.length }; },
        },
        accountLabel: (a, words) => words,
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        escapeHtml: (s) => String(s ?? ''),
        toast: () => {},
        $$: () => cells,
        document: { querySelector: () => null, querySelectorAll: () => [] },
        window: {},
        ReportsPage: {
            async openPeriodModal(title, _initial, loadContent, _label, _asOf, opts) {
                const html = await loadContent('this_year', {}, opts.params);
                opened.push({ title, opts, html });
            },
        },
    };
    vm.createContext(context);
    vm.runInContext(SRC + '\nthis.BudgetsPage = BudgetsPage;', context);
    return { B: context.BudgetsPage, calls, posted, opened };
}

test('a July company reads the budget by fiscal year, a January one by calendar year', () => {
    const july = load(JULY_INFO).B;
    assert.equal(july.fiscalStartMonth(), 7);
    assert.equal(july.byFiscalMonths(), true);
    assert.equal(july._pickFiscalYear(), 2027);
    assert.equal(july.yearLabel(), 'FY2027');
    assert.equal(july.printUrl(), '/api/budgets/print?fiscal_year=2027');
    assert.equal(july.printUrl(true), '/api/budgets/variance/print?fiscal_year=2027');
    july.changeYear(-1);
    assert.equal(july._year, 2026);

    const jan = load(JANUARY_INFO).B;
    assert.equal(jan.byFiscalMonths(), false);
    assert.equal(jan.yearLabel(2026), '2026');
    // no fiscal calendar info at all: the start month setting, else January
    assert.equal(load(null).B.byFiscalMonths(), false);
});

test('the fiscal grid runs July to June, each box saving its own month and year', async () => {
    const { B, calls } = load(JULY_INFO, {
        '/accounts': ACCOUNTS,
        '/budgets/calendar': CAL,
        '/budgets?': [
            { account_id: 7, year: 2026, month: 7, amount: '100.00' },
            { account_id: 7, year: 2027, month: 6, amount: '5.25' },
            // the same month a year later belongs to another fiscal year
            { account_id: 7, year: 2027, month: 7, amount: '999.00' },
        ],
    });
    const html = await B.render();
    assert.deepEqual(calls.sort(), ['/accounts', '/budgets/calendar?fiscal_year=2027', '/budgets?fiscal_year=2027']);
    const heads = [...html.matchAll(/<th scope="col"[^>]*>(.*?)<\/th>/gs)].map(m => m[1].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
    assert.deepEqual(heads, ['Account', ...FY2027.map(m => `${m.name} ${m.year}`), 'Total']);
    const boxes = [...html.matchAll(/<input [^>]*class="budget-cell"[^>]*>/gs)].map(m => m[0]);
    assert.equal(boxes.length, 12);
    const slots = boxes.map(b => [Number(/data-year="(\d+)"/.exec(b)[1]), Number(/data-month="(\d+)"/.exec(b)[1])]);
    assert.deepEqual(slots, FY2027.map(m => [m.year, m.month]));
    assert.match(boxes[0], /aria-label="Supplies, Jul 2026"/);
    assert.match(boxes[0], /value="100.00"/);
    assert.match(boxes[11], /value="5.25"/);
    assert.match(html, /data-total-for="7"[^>]*>\$105\.25</);
    assert.match(html, />FY2027</);
    assert.match(html, /FY2026/);
    assert.match(html, /FY2028/);
    // the hint says where the budget is kept
    assert.match(html, /Jul 2026 to Jun 2027/);
    assert.match(html, /shows up in the fiscal years its months belong to/);
});

test('Save All sends each fiscal column under its own calendar year', async () => {
    const cell = (year, month, value, was = '') => ({ value, dataset: { acct: '7', year: String(year), month: String(month), was } });
    const cells = [cell(2026, 7, '10'), cell(2026, 12, '20'), cell(2027, 1, '30'), cell(2027, 6, '', '8.00'), cell(2027, 5, '')];
    const { B, posted } = load(JULY_INFO, {}, cells);
    B._pickFiscalYear();
    await B.saveAll();
    const [[url, body]] = posted;
    assert.equal(url, '/budgets/bulk');
    assert.deepEqual(JSON.parse(JSON.stringify(body)), [
        { account_id: 7, year: 2026, month: 7, amount: 10 },
        { account_id: 7, year: 2026, month: 12, amount: 20 },
        { account_id: 7, year: 2027, month: 1, amount: 30 },
        // a cleared month saves 0 in its own year
        { account_id: 7, year: 2027, month: 6, amount: 0 },
    ]);
    // a calendar-year box (no data-year) saves under the page's year, as before
    const plain = { value: '5', dataset: { acct: '7', month: '3', was: '' } };
    assert.deepEqual({ ...B.monthItem(plain, 2026) }, { account_id: 7, year: 2026, month: 3, amount: 5 });
});

test('Budget vs Actual reads the fiscal year: twelve months in fiscal order and the total', async () => {
    const variance = {
        fiscal_year: 2027, label: 'FY2027', basis: 'month', columns: FY2027,
        sentence: CAL.sentence,
        accounts: [{
            account_id: 7, account_name: 'Supplies', account_path: 'Supplies',
            months: FY2027.map(m => ({ year: m.year, month: m.month, budget: 100, actual: m.month === 7 ? 40 : 0, variance: m.month === 7 ? 60 : 100 })),
            total_budget: 1200, total_actual: 40, total_variance: 1160,
        }],
    };
    const { B, calls, opened } = load(JULY_INFO, { '/budgets/variance': variance });
    await B.showVariance();
    assert.deepEqual(calls, ['/budgets/variance?fiscal_year=2027']);
    const [{ title, opts, html }] = opened;
    assert.equal(title, 'Budget vs Actual — FY2027');
    assert.deepEqual({ ...opts.params }, { fiscal_year: 2027 });
    assert.equal(opts.hideDates, true);
    const heads = [...html.matchAll(/<th scope="col"[^>]*>(.*?)<\/th>/gs)].map(m => m[1].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
    assert.deepEqual(heads, ['', ...FY2027.map(m => `${m.name} ${m.year}`), 'Total']);
    assert.match(html, /\$1200\.00/);
    assert.match(html, /\$1160\.00/);
    assert.match(html, /Print Budget vs Actual for FY2027/);
});

test('a calendar-year company keeps its page and its Budget vs Actual', async () => {
    const { B, calls, opened } = load(JANUARY_INFO, { '/accounts': ACCOUNTS, '/budgets/variance': { year: 2026, accounts: [] } });
    B._year = 2026;
    const html = await B.render();
    assert.deepEqual(calls, ['/accounts', '/budgets?year=2026']);
    assert.doesNotMatch(html, /data-year|budget-total|FY20/);
    await B.showVariance();
    assert.equal(calls[2], '/budgets/variance?year=2026');
    assert.equal(opened[0].title, 'Budget vs Actual — 2026');
    assert.deepEqual({ ...opened[0].opts.params }, { year: 2026 });
    assert.match(opened[0].html, /Print Budget vs Actual for 2026/);
});
