// Budget vs Actual goes by the budget's year, not by dates (#1516): it
// opens the shared report window with no Dates choice (opts.dates false), on
// a calendar of months and on a period fiscal calendar alike, and the report
// window draws neither the Dates select nor the range boxes for it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const SRC = fs.readFileSync(path.join(ROOT, 'app/static/js/budgets.js'), 'utf8');
const REPORTS = fs.readFileSync(path.join(ROOT, 'app/static/js/reports.js'), 'utf8');

function load(info) {
    const opened = [];
    const context = {
        console, JSON, Number, Math, String, parseInt, parseFloat, isNaN, Promise,
        App: { settings: { fiscal_calendar_info: info }, _accountTree: () => ({ path: (a) => a.name }), navigate: () => {} },
        API: { get: async () => ({ accounts: [], columns: [] }), post: async () => ({}) },
        accountLabel: (a, words) => words,
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        escapeHtml: (s) => String(s ?? ''),
        toast: () => {},
        $$: () => [],
        document: { querySelector: () => null, querySelectorAll: () => [] },
        window: {},
        ReportsPage: {
            openPeriodModal: async (title, period, render, label, asOf, opts) => {
                opened.push({ title, opts, body: await render(null, null, opts.params) });
            },
        },
    };
    vm.createContext(context);
    vm.runInContext(SRC + '\nthis.BudgetsPage = BudgetsPage;', context);
    return { B: context.BudgetsPage, opened };
}

test('a months company\'s Budget vs Actual has no Dates choice', async () => {
    const { B, opened } = load({ scheme: 'months', is_weeks: false, has_quarters: true, this_year: { label: '2026' } });
    B._year = 2026;
    await B.showVariance();
    assert.equal(opened.length, 1);
    assert.equal(opened[0].opts.dates, false);
    assert.equal(opened[0].opts.params.year, 2026);
    assert.match(opened[0].title, /2026/);
});

test('a period company\'s Budget vs Actual has no Dates choice', async () => {
    const { B, opened } = load({ scheme: '445', is_weeks: true, has_quarters: true, this_year: { label: 'FY2027' } });
    await B.showVariance();
    assert.equal(opened[0].opts.dates, false);
    assert.match(opened[0].title, /FY2027/);
});

test('the report window draws no Dates select or range boxes for a report without dates', () => {
    const start = REPORTS.indexOf('async openPeriodModal(');
    const body = REPORTS.slice(start, REPORTS.indexOf('\n    refresh()', start));
    assert.match(body, /const noDates = opts\.dates === false;/);
    assert.match(body, /\$\{noDates \? '' : `<div class="form-group">\s*<label for="report-period-select">/);
    assert.match(body, /\$\{noDates \? '' : ReportsPage\.customRangeHtml\(/);
    assert.match(body, /if \(noDates\) \{\s*currentParams = \{\};/);
});
