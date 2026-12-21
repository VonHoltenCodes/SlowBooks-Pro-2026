// Budgets on a calendar of months (#1515): a month's amount that is
// cleared, or set to 0, and saved is sent as 0 so the budget is taken back
// out, as the grid by fiscal period already does (#1504, #1522). An empty
// month that never held an amount sends nothing.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/budgets.js'), 'utf8');

const MONTHS_INFO = {
    scheme: 'months', is_weeks: false, period_count: 12, has_quarters: true,
    this_year: { label: '2026', start: '2026-01-01', end: '2026-12-31' },
};

function load(cells, answers = {}) {
    const posted = [];
    const context = {
        console, JSON, Number, Math, String, parseInt, parseFloat, isNaN, Promise,
        App: {
            settings: { fiscal_calendar_info: MONTHS_INFO },
            _accountTree: () => ({ path: (a) => a.name }),
            navigate: () => {},
        },
        API: {
            get: async (url) => {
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
    return { B: context.BudgetsPage, posted };
}

const plain = (v) => JSON.parse(JSON.stringify(v));

test('each month cell remembers the amount it was drawn with', async () => {
    const { B } = load([], {
        '/accounts': [{ id: 7, name: 'Supplies', account_type: 'expense' }],
        '/budgets': [{ account_id: 7, month: 3, amount: 40 }],
    });
    const html = await B.render();
    assert.match(html, /data-month="3" data-was="40"/);
    assert.match(html, /data-month="4" data-was=""/);
});

test('a month cleared or set to 0 is saved as 0; an empty month sends nothing', async () => {
    const cells = [
        { value: '12', dataset: { acct: '7', month: '1', was: '' } },
        { value: '', dataset: { acct: '7', month: '2', was: '' } },
        { value: '', dataset: { acct: '7', month: '3', was: '40' } },
        { value: '0', dataset: { acct: '7', month: '4', was: '25.5' } },
        { value: '0', dataset: { acct: '7', month: '5', was: '' } },
    ];
    const { B, posted } = load(cells);
    B._year = 2026;
    await B.saveAll();
    assert.equal(posted[0][0], '/budgets/bulk');
    assert.deepEqual(plain(posted[0][1]), [
        { account_id: 7, year: 2026, month: 1, amount: 12 },
        { account_id: 7, year: 2026, month: 3, amount: 0 },
        { account_id: 7, year: 2026, month: 4, amount: 0 },
    ]);
    // once saved, a cleared month sends nothing more; one cleared later on
    // the same visit is sent as a clear
    cells[0].value = '';
    await B.saveAll();
    assert.deepEqual(plain(posted[1][1]), [
        { account_id: 7, year: 2026, month: 1, amount: 0 },
    ]);
});
