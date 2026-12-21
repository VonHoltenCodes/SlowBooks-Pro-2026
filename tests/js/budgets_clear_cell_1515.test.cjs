// Budgets on a months calendar (#1515): clearing an amount or typing 0 and
// saving sets that month's budget to nothing, as the budget grid by fiscal
// period (#1504) already does.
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

test('a months grid box knows the amount it was drawn with', async () => {
    const accounts = [{ id: 7, name: 'Supplies', account_type: 'expense' }];
    const { B } = load(MONTHS_INFO, {
        '/accounts': accounts,
        '/budgets?': [{ account_id: 7, year: 2026, month: 2, amount: '40.00' }],
    });
    B._year = 2026;
    const html = await B.render();
    const boxes = [...html.matchAll(/<input [^>]*class="budget-cell"[^>]*>/gs)].map(m => m[0]);
    assert.equal(boxes.length, 12);
    const feb = boxes.find(b => /data-month="2"/.test(b));
    assert.match(feb, /data-was="40\.00"/);
});

test('Save All clears a month cell that held an amount, and sends 0 typed over one', async () => {
    const cells = [
        { value: '12', dataset: { acct: '7', month: '1', was: '12' } },
        { value: '', dataset: { acct: '7', month: '2', was: '40.00' } },
        { value: '0', dataset: { acct: '7', month: '3', was: '9.00' } },
        { value: '', dataset: { acct: '7', month: '4', was: '' } },
        { value: '0', dataset: { acct: '7', month: '5', was: '' } },
    ];
    const { B, posted } = load(MONTHS_INFO, {}, cells);
    B._year = 2026;
    await B.saveAll();
    assert.equal(posted.length, 1);
    assert.equal(posted[0][0], '/budgets/bulk');
    assert.deepEqual(JSON.parse(JSON.stringify(posted[0][1])), [
        { account_id: 7, year: 2026, month: 1, amount: 12 },
        { account_id: 7, year: 2026, month: 2, amount: 0 },
        { account_id: 7, year: 2026, month: 3, amount: 0 },
    ]);
});

test('a month amount cleared after Save All on the same visit is saved as cleared', async () => {
    const cells = [{ value: '30', dataset: { acct: '7', month: '2', was: '30' } }];
    const { B, posted } = load(MONTHS_INFO, {}, cells);
    B._year = 2026;
    await B.saveAll();
    assert.deepEqual(JSON.parse(JSON.stringify(posted[0][1])), [
        { account_id: 7, year: 2026, month: 2, amount: 30 },
    ]);
    cells[0].value = '';
    await B.saveAll();
    assert.deepEqual(JSON.parse(JSON.stringify(posted[1][1])), [
        { account_id: 7, year: 2026, month: 2, amount: 0 },
    ]);
    await B.saveAll();
    assert.deepEqual(JSON.parse(JSON.stringify(posted[2][1])), []);
});
