// A nonprofit's own menus never show it "job" where it keeps grants: the
// To review line's grant picker leaves its blank as "— No grant —", and the
// empty states of the grant page (Cost Detail, Transactions, Time), its
// link back when a grant will not open, Grant Cost Entries, a donor's grant
// list, the dashboard tile's hover and the Grant Budget vs Actual and Grant
// Cost by Vendor reports name grants. A business reads every word as before. Drives the real terms.js and each
// page's own file.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function context(mode, api = {}) {
    const ctx = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
        location: { hash: '' },
        history: { replaceState() {} },
        App: { settings: {} },
        API: { get: async (url) => (url in api ? api[url] : []) },
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        statusBadge: (v) => v,
        hint: () => '',
        customerLabel: (c) => c.name,
        todayISO: () => '2026-12-06',
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    ctx.Terms.init({ company_type: mode });
    return ctx;
}

function load(ctx, file, name) {
    vm.runInContext(read(file) + `\nthis.${name} = ${name};`, ctx);
    return ctx[name];
}

const CASES = [
    ['nonprofit', 'grant', 'Grant', 'donor', 'pledges'],
    ['business', 'job', 'Job', 'customer', 'invoices'],
];

for (const [mode, word, Word, person, docs] of CASES) {
    test(`${mode}: the To review line's ${word} picker leaves its blank as "— No ${Word.toLowerCase()} —"`, () => {
        const ctx = context(mode);
        const page = load(ctx, 'banking.js', 'BankingPage');
        page._lineClassShown = () => false;
        page._jobs = [{ id: 3, customer_id: 7, name: 'Literacy' }];
        page._customers = [];
        for (const amount of ['-25.00', '25.00']) {
            const html = page._reviewDimCells({ id: 11, amount });
            const select = html.match(/<select id="rv-job-11"[^]*?<\/select>/)[0];
            assert.match(select, new RegExp(`<option value="">— No ${word} —</option>`));
            // what the person reads: the options' text and the box's name
            const shown = [...select.matchAll(/>([^<]*)</g)].map(m => m[1]).join('|')
                + '|' + select.match(/aria-label="([^"]*)"/)[1];
            assert.doesNotMatch(shown, mode === 'nonprofit' ? /\bjob\b/i : /\bgrant\b/i);
        }
    });

    test(`${mode}: the ${word} page's empty Cost Detail, Transactions and Time name the ${word}`, async () => {
        const ctx = context(mode, { '/jobs/5/transactions': [], '/time-entries': [] });
        const page = load(ctx, 'jobs.js', 'JobsPage');
        page._job = { id: 5, name: 'Literacy' };
        page.loadTree = async () => ({ types: [], hide_zero: false });
        const costs = await page.costsHtml();
        assert.match(costs, new RegExp(`<p>Nothing budgeted or posted to this ${word} yet\\.</p>`));
        assert.match(costs, new RegExp(`time entry or ${word} cost entry to it, or set a budget`));
        assert.match(await page.transactionsHtml(), new RegExp(`<p>Nothing posted to this ${word} in the period\\.</p>`));
        assert.match(
            await page.timeHtml(),
            new RegExp(`<p>No time entries tagged to this ${word}\\. Pick the ${word} on a time entry to bring labor cost here\\.</p>`),
        );
    });

    test(`${mode}: a ${word} that will not open links back to the ${word}s`, async () => {
        const ctx = context(mode);
        ctx.datesFromQuery = () => ({ start_date: null, end_date: null });
        ctx.API.get = async () => { throw new Error('Not found'); };
        const page = load(ctx, 'jobs.js', 'JobsPage');
        const html = await page.renderDetail(99, {});
        assert.match(html, new RegExp(`<a href="#/jobs">Back to ${word}s</a>`));
    });

    test(`${mode}: an empty ${Word} Cost Entries list says "No ${word} cost entries yet."`, async () => {
        const ctx = context(mode, { '/job-costs': [] });
        const page = load(ctx, 'job_costs.js', 'JobCostsPage');
        assert.match(await page.render(), new RegExp(`<p>No ${word} cost entries yet\\.</p>`));
    });

    test(`${mode}: the dashboard tile's hover with nothing by ${word} says "No ${word}s"`, () => {
        const page = load(context(mode), 'dashboard.js', 'DashboardPage');
        assert.equal(page._byJob([]), `No ${word}s`);
        assert.equal(page._byJob([], true), '');
    });

    test(`${mode}: a ${person} with no ${word}s says so in its own words`, () => {
        // the sentence is drawn inline in CustomersPage.showDetails; it is
        // the real line from customers.js, run through the page's Terms
        const src = read('customers.js');
        const line = src.match(/jobs\.length === 0 \? ('[^\n]*?') :\n/)[1];
        const ctx = context(mode);
        const html = vm.runInContext(line, ctx);
        assert.match(
            html,
            new RegExp(`>No ${word}s\\. A ${word} is a project for this ${person} — ${docs}, bills, expenses and time can be tagged to it\\.</p>$`),
        );
    });

    for (const [report, url] of [
        ['jobBudgetVsActual', '/jobs/budget-vs-actual'],
        ['jobCostByVendor', '/reports/job-cost-by-vendor'],
    ]) {
        test(`${mode}: ${report} with nothing in it says "No ${word}s"`, async () => {
            const ctx = context(mode);
            // the report's neighbours (export buttons, row links), not under
            // test here, draw nothing
            const own = {};
            ctx.ReportsPage = new Proxy(own, {
                get: (o, k) => (k in o ? o[k] : () => ''),
                set: (o, k, v) => { o[k] = v; return true; },
            });
            vm.runInContext('var ReportsPage = this.ReportsPage;', ctx);
            const src = read('reports.js');
            const start = src.indexOf(`ReportsPage.${report} = async function`);
            const end = src.indexOf('\n};\n', start) + 4;
            vm.runInContext(src.slice(start, end), ctx);
            let html = null;
            ctx.ReportsPage.defaultPeriod = () => 'this-year';
            ctx.ReportsPage._money = (v) => String(v);
            ctx.ReportsPage.openPeriodModal = async (_title, _period, draw) => {
                html = await draw('this-year', { start: '2026-01-01', end: '2026-12-31' });
            };
            ctx.API.get = async (u) => (u.startsWith(url) ? (report === 'jobBudgetVsActual' ? [] : { jobs: [], totals: {} }) : []);
            await ctx.ReportsPage[report]();
            assert.match(html, new RegExp(`<tbody><tr><td colspan="\\d+">No ${word}s</td></tr></tbody>`));
        });
    }
}
