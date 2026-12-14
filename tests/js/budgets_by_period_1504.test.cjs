// Budgets by fiscal period (#1504, part 4): app/static/js/budgets.js on a
// period fiscal calendar draws one column per fiscal period (its name, its
// dates on a second line and in full on hover) and the row's total, saves
// each cell by period, and says plainly when monthly budgets from before
// the calendar changed are kept; a company on months gets the page it
// always had (tests/test_budgets_by_period_1504.py pins the server side).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/budgets.js'), 'utf8');

const P13_INFO = {
    scheme: 'periods_13', is_weeks: true, period_count: 13, has_quarters: false,
    this_year: { label: 'FY2027', start: '2026-12-27', end: '2027-12-25' },
};
const MONTHS_INFO = {
    scheme: 'months', is_weeks: false, period_count: 12, has_quarters: true,
    this_year: { label: '2026', start: '2026-01-01', end: '2026-12-31' },
};

const PERIODS = Array.from({ length: 13 }, (_, i) => ({
    number: i + 1, name: `Period ${i + 1}`, weeks: 4, quarter: null,
    start_date: '2025-12-28', end_date: '2026-01-24', dates: 'Dec 28, 2025–Jan 24, 2026',
}));

function load(info, answers = {}, cells = []) {
    const calls = [];
    const posted = [];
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
        ReportsPage: {},
    };
    vm.createContext(context);
    vm.runInContext(SRC + '\nthis.BudgetsPage = BudgetsPage;', context);
    return { B: context.BudgetsPage, calls, posted, ctx: context };
}

const ACCOUNTS = [
    { id: 7, name: 'Supplies', account_type: 'expense' },
    { id: 8, name: 'Checking', account_type: 'asset' },
];

test('a months company draws the page it always had', async () => {
    const { B, calls } = load(MONTHS_INFO, { '/accounts': ACCOUNTS });
    assert.equal(B.byPeriod(), false);
    const year = new Date().getFullYear();
    const html = await B.render();
    assert.deepEqual(calls, ['/accounts', `/budgets?year=${year}`]);
    for (const m of ['Jan', 'Jun', 'Dec']) assert.match(html, new RegExp(`>${m}</th>`));
    assert.doesNotMatch(html, /Period|budget-total|data-period/);
    assert.match(html, /all twelve months/);
    assert.equal(B.printUrl(), `/api/budgets/print?year=${year}`);
    assert.equal(B.printUrl(true), `/api/budgets/variance/print?year=${year}`);
    // no settings at all reads as months too
    assert.equal(load(null).B.byPeriod(), false);
});

test('the year on a period calendar is the fiscal year by its name', () => {
    const { B } = load(P13_INFO);
    assert.equal(B.byPeriod(), true);
    assert.equal(B.thisFiscalYear(P13_INFO), 2027);
    assert.equal(B._pickFiscalYear(), 2027);
    B.changeYear(-1);
    assert.equal(B._year, 2026);
    assert.equal(B._pickFiscalYear(), 2026);  // a chosen year stays chosen
});

test('a period\'s dates on its second header line', () => {
    const { B } = load(P13_INFO);
    assert.equal(B.shortDates('2025-12-28', '2026-01-24'), 'Dec 28–Jan 24');
    assert.equal(B.shortDates('2026-03-01', '2026-03-28'), 'Mar 1–28');
});

test('what a period cell saves', () => {
    const { B } = load(P13_INFO);
    const cell = (value, was = '') => ({ value, dataset: { acct: '7', period: '3', was } });
    assert.deepEqual({ ...B.periodItem(cell('125.5'), 2026) }, { account_id: 7, year: 2026, period: 3, amount: 125.5 });
    assert.equal(B.periodItem(cell(''), 2026), null);  // empty, and never held one
    assert.equal(B.periodItem(cell('0'), 2026), null);
    assert.equal(B.periodItem(cell('abc'), 2026), null);
    // a cleared cell that held an amount saves 0, so it can be taken out
    assert.equal(B.periodItem(cell('', '40.00'), 2026).amount, 0);
    assert.equal(B.rowTotal(['0.1', '0.2', '', null, 'x', '10']), 10.3);
});

test('the grid by period: a column per period, its dates, the total and names for every box', async () => {
    const cal = {
        basis: 'period', year: 2026, label: 'FY2026', periods: PERIODS, has_quarters: false,
        scheme_name: '13 four-week periods', monthly_in_year: false,
        sentence: 'Fiscal year FY2026 runs from Sunday, December 28, 2025 through Saturday, December 26, 2026: 52 weeks in 13 four-week periods.',
    };
    const { B, calls } = load(P13_INFO, {
        '/accounts': ACCOUNTS, '/budgets/calendar': cal,
        '/budgets?': [{ account_id: 7, year: 2026, period: 1, amount: '100.00' }, { account_id: 7, year: 2026, period: 13, amount: '5.25' }],
    });
    B._year = 2026; B._fyChosen = true;
    const html = await B.render();
    assert.deepEqual(calls.sort(), ['/accounts', '/budgets/calendar?year=2026', '/budgets?year=2026&basis=period']);
    const heads = [...html.matchAll(/<th scope="col"[^>]*>(.*?)<\/th>/gs)].map(m => m[1].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());
    assert.equal(heads.length, 15);
    assert.equal(heads[0], 'Account');
    assert.equal(heads[1], 'Period 1 Dec 28–Jan 24');
    assert.equal(heads[14], 'Total');
    assert.match(html, /title="Period 1: Dec 28, 2025–Jan 24, 2026 \(4 weeks\)"/);
    const boxes = [...html.matchAll(/<input [^>]*class="budget-cell"[^>]*>/gs)].map(m => m[0]);
    assert.equal(boxes.length, 13);  // the one budgetable account
    for (const box of boxes) assert.match(box, /aria-label="Supplies, Period \d+ \(/);
    assert.match(boxes[0], /data-period="1"/);
    assert.match(boxes[0], /value="100.00"/);
    assert.match(html, /data-total-for="7"[^>]*>\$105\.25</);
    assert.match(html, />FY2026</);
    assert.match(html, /all 13 periods/);
    assert.doesNotMatch(html, /budget-monthly-note/);
});

test('monthly budgets from before the calendar changed are said, and shown read only', async () => {
    const cal = { basis: 'period', year: 2026, label: 'FY2026', periods: PERIODS, has_quarters: false, scheme_name: '13 four-week periods', monthly_in_year: true, sentence: '' };
    const { B } = load(P13_INFO, { '/accounts': ACCOUNTS, '/budgets/calendar': cal });
    B._year = 2026; B._fyChosen = true;
    const html = await B.render();
    assert.match(html, /Monthly budgets for January to December 2026 were entered before this company's fiscal calendar changed to 13 four-week periods/);
    assert.match(html, /not converted into periods/);
    assert.match(html, /id="budgets-show-monthly"[^>]*>Show the 2026 monthly budgets</);

    const kept = load(P13_INFO, { '/accounts': ACCOUNTS, '/budgets?': [{ account_id: 7, year: 2026, month: 2, amount: '30.00' }] });
    kept.B._year = 2026; kept.B._fyChosen = true; kept.B._showMonthly = true;
    const page = await kept.B.render();
    assert.deepEqual(kept.calls, ['/accounts', '/budgets?year=2026&basis=month']);
    assert.match(page, /read only/);
    assert.doesNotMatch(page, /<input/);  // nothing to type into
    assert.match(page, /\$30\.00/);
    assert.match(page, /Back to budgets by period/);
    assert.equal(kept.B.printUrl(), '/api/budgets/print?year=2026&basis=month');
    assert.equal(kept.B.printUrl(true), '/api/budgets/variance/print?year=2026&basis=month');
});

test('Save All sends each period cell by period', async () => {
    const cells = [
        { value: '12', dataset: { acct: '7', period: '1', was: '' } },
        { value: '', dataset: { acct: '7', period: '2', was: '' } },
        { value: '', dataset: { acct: '7', period: '3', was: '9.00' } },
    ];
    const { B, posted } = load(P13_INFO, {}, cells);
    B._year = 2026;
    await B.saveAll();
    assert.equal(posted.length, 1);
    assert.equal(posted[0][0], '/budgets/bulk');
    assert.deepEqual(JSON.parse(JSON.stringify(posted[0][1])), [
        { account_id: 7, year: 2026, period: 1, amount: 12 },
        { account_id: 7, year: 2026, period: 3, amount: 0 },
    ]);
});

test('an amount cleared after Save All on the same visit is saved as cleared (#1522)', async () => {
    const cells = [
        { value: '12', dataset: { acct: '7', period: '1', was: '' } },
        { value: '30', dataset: { acct: '7', period: '2', was: '' } },
    ];
    const { B, posted } = load(P13_INFO, {}, cells);
    B._year = 2026;
    await B.saveAll();
    assert.deepEqual(JSON.parse(JSON.stringify(posted[0][1])), [
        { account_id: 7, year: 2026, period: 1, amount: 12 },
        { account_id: 7, year: 2026, period: 2, amount: 30 },
    ]);
    // without leaving the page, clear one amount and save again
    cells[1].value = '';
    await B.saveAll();
    assert.deepEqual(JSON.parse(JSON.stringify(posted[1][1])), [
        { account_id: 7, year: 2026, period: 1, amount: 12 },
        { account_id: 7, year: 2026, period: 2, amount: 0 },
    ]);
    // once the clear is saved, the empty cell sends nothing more
    await B.saveAll();
    assert.deepEqual(JSON.parse(JSON.stringify(posted[2][1])), [
        { account_id: 7, year: 2026, period: 1, amount: 12 },
    ]);
    // a failed save leaves the cells as they were, so the next one retries
    const failing = load(P13_INFO, {}, [{ value: '', dataset: { acct: '7', period: '1', was: '5.00' } }]);
    failing.ctx.API.post = async () => { throw new Error('offline'); };
    failing.B._year = 2026;
    await failing.B.saveAll();
    assert.equal(failing.ctx.$$()[0].dataset.was, '5.00');
});

test('Budget vs Actual prints by quarter when it shows quarters', () => {
    const { B } = load({ ...P13_INFO, scheme: '445', period_count: 12, has_quarters: true });
    B._year = 2026;
    B._columns = 'quarter';
    assert.equal(B.printUrl(true), '/api/budgets/variance/print?year=2026&columns=quarter');
    assert.equal(B.printUrl(), '/api/budgets/print?year=2026');
});

test('Budget vs Actual for the kept monthly budgets shows its note; a months company\'s shows none', async () => {
    const NOTE = 'Monthly budgets for January to December 2026, entered before this company\'s fiscal calendar changed to <13 four-week periods>.';
    const acct = {
        account_id: 7, account_name: 'Supplies',
        months: Array.from({ length: 12 }, () => ({ budget: 1, actual: 0, variance: 1 })),
        total_budget: 12, total_actual: 0, total_variance: 12,
    };
    const open = (B, ctx) => {
        let html = null;
        ctx.ReportsPage.openPeriodModal = async (_t, _p, render) => { html = await render(); };
        return B.showVariance().then(() => html);
    };
    const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    for (const accounts of [[acct], []]) {
        const kept = load(P13_INFO, { '/budgets/variance': { year: 2026, basis: 'month', note: NOTE, accounts } });
        kept.ctx.escapeHtml = esc;
        kept.B._year = 2026; kept.B._fyChosen = true; kept.B._showMonthly = true;
        const html = await open(kept.B, kept.ctx);
        assert.deepEqual(kept.calls, ['/budgets/variance?year=2026&basis=month']);
        assert.ok(html.includes(`<p class="budget-variance-note" style="font-size:11px; color:var(--text-muted); margin-bottom:6px;">${esc(NOTE)}</p>`));
        assert.doesNotMatch(html, /<13 four-week/);  // escaped
    }
    const months = load(MONTHS_INFO, { '/budgets/variance': { year: 2026, accounts: [acct] } });
    months.B._year = 2026;
    const html = await open(months.B, months.ctx);
    assert.deepEqual(months.calls, ['/budgets/variance?year=2026']);
    assert.doesNotMatch(html, /budget-variance-note/);
    assert.ok(html.startsWith(months.B._variancePrintButton() + '<div class="table-container'));
});
