// A nonprofit's own menus never show it "job" where it keeps grants: the
// To review line's grant picker leaves its blank as "— No grant —", and the
// empty states of the grant page (Cost Detail, Transactions, Time), its
// link back when a grant will not open, Grant Cost Entries, a donor's grant
// list, the dashboard tile's hover and the Grant Budget vs Actual and Grant
// Cost by Vendor reports name grants. A business reads every word as before. Drives the real terms.js and each
// page's own file.
//
// Round 2: the rest of the words a nonprofit reads on its grants — a
// donor's grant list heading, Grant Cost Entries' allocation rows, void
// question, entry window and forms, the grant page's Time tab, Budget tab
// and Cost Detail, its Sales tax setting, an estimate's Accept question,
// the Banking bulk bar, Grant Budget vs Actual's note, Past customers and
// the long tail of labels and notes on the screens a nonprofit opens.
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
    // the shared list the pages draw their tables with (#1647)
    const utils = read('utils.js');
    vm.runInContext(utils.slice(utils.indexOf('const _listSortState = {};'), utils.indexOf('function filterRows(')), ctx);
    ctx.Terms.init({ company_type: mode });
    return ctx;
}

function load(ctx, file, name) {
    vm.runInContext(read(file) + `\nthis.${name} = ${name};`, ctx);
    return ctx[name];
}

// What a person reads in rendered markup: its text and the attributes a
// browser shows (a tooltip, a placeholder, an accessible name), read by
// walking the markup a character at a time. Tags, their handlers and
// class names are skipped whole, quoted values included, so the page's own
// code (JobsPage.post, class="job-row") is never mistaken for words on it.
const SHOWN_ATTRS = new Set(['title', 'placeholder', 'aria-label', 'alt']);

function shownWords(html) {
    const out = [];
    let i = 0;
    while (i < html.length) {
        const lt = html.indexOf('<', i);
        if (lt < 0) {
            out.push(html.slice(i));
            break;
        }
        out.push(html.slice(i, lt));
        i = lt + 1;
        // the tag's name, then each attribute up to the closing '>'
        while (i < html.length && !/[\s>]/.test(html[i])) i++;
        while (i < html.length && html[i] !== '>') {
            if (/\s|\//.test(html[i])) {
                i++;
                continue;
            }
            let name = '';
            while (i < html.length && !/[\s=>]/.test(html[i])) name += html[i++];
            while (i < html.length && /\s/.test(html[i])) i++;
            let value = '';
            if (html[i] === '=') {
                i++;
                while (i < html.length && /\s/.test(html[i])) i++;
                const quote = html[i] === '"' || html[i] === "'" ? html[i++] : null;
                while (i < html.length && (quote ? html[i] !== quote : !/[\s>]/.test(html[i]))) value += html[i++];
                if (quote) i++;
            }
            if (SHOWN_ATTRS.has(name.toLowerCase())) out.push(value);
        }
        i++;
        out.push(' ');
    }
    return out.join(' ');
}

test('shownWords reads text and tooltips, never markup or handlers', () => {
    const html = '<tr class="job-row" onclick="JobsPage.open(1)"><td title="the grant\'s total">Grant > 5</td>'
        + '<td data-x=\'a>b\'><button onclick="JobsPage.post(\'job\')">Post</button></td></tr>';
    const shown = shownWords(html);
    assert.match(shown, /the grant's total/);
    assert.match(shown, /Grant > 5/);
    assert.match(shown, /Post/);
    assert.doesNotMatch(shown, /job|JobsPage|onclick|class|a>b/);
});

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

// ---- round 2 ---------------------------------------------------------------

const MODAL = (ctx) => {
    const seen = {};
    ctx.openModal = (title, html) => { seen.title = title; seen.html = html; };
    ctx.closeModal = () => {};
    ctx.toast = (m) => { seen.toast = m; };
    ctx.accountWords = (a) => a.name;
    return seen;
};

for (const [mode, word, Word, person] of [
    ['nonprofit', 'grant', 'Grant', 'Donor'],
    ['business', 'job', 'Job', 'Customer'],
]) {
    const other = mode === 'nonprofit' ? /\bjobs?\b/i : /\bgrants?\b/i;

    test(`${mode}: a ${person.toLowerCase()}'s list heading reads "${Word}s (2)"`, () => {
        const src = read('customers.js');
        const head = src.match(/<h4 [^\n]*\$\{T\('Jobs'\)\} \(\$\{jobs\.length\}\)<\/h4>/)[0];
        const ctx = context(mode);
        ctx.jobs = [{}, {}];
        const html = vm.runInContext('`' + head + '`', ctx);
        assert.match(html, new RegExp(`>${Word}s \\(2\\)</h4>$`));
    });

    test(`${mode}: ${Word} Cost Entries' allocation row, void question and entry window`, async () => {
        const jc = { id: 4, number: 'JC-000004', date: '2026-12-01', job_name: null, source: 'allocation',
            lines: [{ amount: 5, quantity: 1, rate: 5 }, { amount: 5, quantity: 1, rate: 5 }],
            memo: '', total: 10, status: 'posted', accrued: '0' };
        const ctx = context(mode, { '/job-costs': [jc], '/job-costs/4': jc });
        const seen = MODAL(ctx);
        const page = load(ctx, 'job_costs.js', 'JobCostsPage');
        const list = await page.render();
        assert.match(list, new RegExp(`<td>2 ${word}s \\(allocation\\)</td>`));
        await page.view(4);
        assert.match(seen.html, new RegExp(` · allocation across ${word}s · `));
        let asked = null;
        ctx.askConfirm = (m) => { asked = m; return false; };
        await page.voidEntry(4);
        assert.equal(asked, `Void this ${word} cost entry? A reversing entry is posted; the original stays in the ledger.`);
    });

    test(`${mode}: the ${Word} Cost Entry form and Allocate name the ${word}`, async () => {
        const ctx = context(mode, { '/jobs': [{ id: 5, full_name: 'Fund: Literacy' }], '/accounts': [] });
        const seen = MODAL(ctx);
        ctx.todayISO = () => '2026-12-06';
        const page = load(ctx, 'job_costs.js', 'JobCostsPage');
        await page.showForm();
        assert.match(seen.html, new RegExp(`<select name="job_id" required><option value="">Select a ${word}…</option>`));
        ctx.API.get = async (u) => (u === '/accounts' ? [] : []);
        await page.showAllocate();
        assert.match(seen.html, new RegExp(`<em>No active ${word}s</em>`));
    });

    test(`${mode}: the ${word} page's Time, Budget and Cost Detail tabs name the ${word}`, async () => {
        const ctx = context(mode, {
            '/time-entries': [
                { id: 1, job_id: 5, status: 'approved', date: '2026-12-01', hours_regular: 2, hours_overtime: 0, hours_doubletime: 0 },
                { id: 2, job_id: 5, status: 'approved', date: '2026-12-02', hours_regular: 1, hours_overtime: 0, hours_doubletime: 0 },
            ],
            '/jobs/5/budgets': [], '/cost-codes': [], '/cost-types': [],
            '/estimates?customer_id=7': [{ id: 9, job_id: 5, estimate_number: 'E-9', date: '2026-11-01', total: 10 }],
        });
        const page = load(ctx, 'jobs.js', 'JobsPage');
        page._job = { id: 5, customer_id: 7, name: 'Literacy' };
        const time = await page.timeHtml();
        assert.match(time, new RegExp(`>Post 2 approved entries to this ${word}</button>`));
        assert.match(time, new RegExp(`>Post to ${word}</button>`));
        const budget = await page.budgetHtml();
        assert.match(budget, new RegExp(` \\(this ${word}\\)</option>`));
        assert.match(budget, new RegExp(`<em>Whole ${word} \\(not by code or type\\)</em>`));
        page.loadTree = async () => ({
            types: [], hide_zero: true, start_date: '2026-01-01',
            totals: { cost_before_period: 5 },
            job_level_budget: { original: 100, changes: 0, est_revenue: 0 },
        });
        const costs = await page.costsHtml();
        assert.match(costs, new RegExp(`title="Cost posted before the period: projected final cost is the whole ${word}'s"`));
        assert.match(costs, new RegExp(`<em>Whole-${word} budget \\(not by code\\)</em>`));
        for (const html of [time, budget, costs]) {
            assert.doesNotMatch(shownWords(html), other);
        }
    });

    test(`${mode}: the ${word} list's Actual column and the Sales tax setting name the ${word}`, () => {
        const ctx = context(mode);
        const page = load(ctx, 'jobs.js', 'JobsPage');
        page._jobs = [{ id: 5, customer_id: 7, customer_name: 'Fund', name: 'Literacy', status: 'in_progress', is_active: true }];
        page._bva = {};
        ctx.ActiveLists = { shows: () => true, buttonHtml: () => '' };
        assert.match(page._tableHtml(), new RegExp(`title="Posted ${word}-to-date cost">Actual</th>`));
        const tax = page.salesTaxGroupHtml({ is_taxable: false });
        assert.match(tax, new RegExp(`change orders for this ${word} start with every line untaxed`));
        const cert = page.certificateTitle({ exempt_certificate_kind: 'nonprofit', exempt_certificate_number: 'X1', exempt_certificate_state: 'IL' });
        assert.match(cert, new RegExp(`New documents for this ${word} start with every line untaxed\\.$`));
    });

    test(`${mode}: an estimate's Accept question names the ${word} budget`, () => {
        const page = load(context(mode), 'estimates.js', 'EstimatesPage');
        assert.equal(page.acceptConfirmText({}), `Accepting locks the ${word} budget to this estimate.`);
        assert.match(page.acceptConfirmText({ totals: { budget_cost: 5, bid_total: 9 } }),
            new RegExp(`^Accepting locks the ${word} budget to this estimate: \\$5\\.00 of cost`));
    });

    test(`${mode}: Grant Budget vs Actual's note and Past customers' dates name the ${word}`, async () => {
        const src = read('reports.js');
        const ctx = context(mode);
        const own = {};
        ctx.ReportsPage = new Proxy(own, {
            get: (o, k) => (k in o ? o[k] : () => ''),
            set: (o, k, v) => { o[k] = v; return true; },
        });
        vm.runInContext('var ReportsPage = this.ReportsPage;', ctx);
        const start = src.indexOf('ReportsPage.jobBudgetVsActual = async function');
        vm.runInContext(src.slice(start, src.indexOf('\n};\n', start) + 4), ctx);
        let html = null;
        ctx.ReportsPage.defaultPeriod = () => 'this-year';
        ctx.ReportsPage.openPeriodModal = async (_t, _p, draw) => {
            html = await draw('this-year', { start: '2026-01-01', end: '2026-12-31' });
        };
        ctx.API.get = async () => [];
        await ctx.ReportsPage.jobBudgetVsActual();
        assert.match(html, new RegExp(`; budgets and committed cost are ${word}-to-date\\.`));
        // Past customers: the filters and the columns, as the report draws them
        for (const label of ['Last job from', 'Last job to', 'First job', 'Last job']) {
            assert.ok(src.includes(`\${Terms.text('${label}')}`), label);
            assert.equal(vm.runInContext(`Terms.text(${JSON.stringify(label)})`, ctx), label.replace('job', word));
        }
    });

    test(`${mode}: every Past customers column heading reads ${word}`, () => {
        const src = read('reports.js');
        const ctx = context(mode);
        const head = src.match(/<thead><tr><th scope="col">\$\{T\('Customer'\)\}<\/th><th scope="col">Company<\/th>[^\n]*?Lifetime sales[^\n]*?<\/thead>/)[0];
        const html = vm.runInContext('`' + head + '`', ctx);
        const cols = [...html.matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map(m => m[1]);
        const P = person[0].toUpperCase() + person.slice(1);
        assert.deepEqual(cols, [P, 'Company', 'Phone', 'Service address', `First ${word}`, `Last ${word}`,
            `${Word}s`, 'Lifetime sales', `Last ${word}`]);
    });

    test(`${mode}: the pay run's labor burden link names the ${word} cost entry in sentence case`, () => {
        const src = read('payroll.js');
        const ctx = context(mode);
        const link = src.match(/<a href="#\/job-costs">([^\n]*?)<\/a>/)[1];
        ctx.run = { burden_job_cost_id: 12 };
        assert.equal(vm.runInContext('`' + link + '`', ctx), `${Word} cost entry #12`);
    });

    test(`${mode}: ${Word} Cost Entries name 2010 as the chart does`, () => {
        const utils = read('utils.js');
        const ctx = context(mode);
        ctx.accountNumbersOn = () => true;
        const at = utils.indexOf('function accountWords(');
        vm.runInContext(utils.slice(at, utils.indexOf('\n}\n', at) + 3), ctx);
        const page = load(ctx, 'job_costs.js', 'JobCostsPage');
        const fallback = mode === 'nonprofit' ? '2010 Accrued Grant Costs' : '2010 Accrued Job Costs';
        // no 2010 in the chart: the name the first accrual makes
        page._accounts = [];
        assert.equal(page._accruedWords(), fallback);
        assert.match(page.offsetOptions(), new RegExp(`<option value="accrue">${fallback} \\(bill not in yet\\)</option>`));
        // the accrual account (flagged is_control as the accounts API flags
        // it) is named as the chart names it, on every company type (#1454)
        page._accounts = [{ id: 9, account_number: '2010', account_type: 'liability', name: 'Accrued Job Costs', is_control: true }];
        assert.equal(page._accruedWords(), '2010 Accrued Job Costs');
        const jc = { id: 4, accrued: '300', reversed_on: '2026-11-01' };
        assert.match(page.accrualHtml(jc), /Accrued \$300\.00 to 2010 Accrued Job Costs; reversed on 2026-11-01\./);
        page._accounts = [{ id: 9, account_number: '2010', account_type: 'liability', name: 'Accrued Grant Costs', is_control: mode === 'nonprofit' }];
        assert.equal(page._accruedWords(), mode === 'nonprofit' ? '2010 Accrued Grant Costs' : '2010 Accrued Job Costs');
        // renamed: still the accrual account (#1369), read by its new name
        page._accounts = [{ id: 9, account_number: '2010', account_type: 'liability', name: 'Accrued Subcontract Costs', is_control: true }];
        assert.equal(page._accruedWords(), '2010 Accrued Subcontract Costs');
        assert.match(page.accrualHtml(jc), /Accrued \$300\.00 to 2010 Accrued Subcontract Costs; reversed on 2026-11-01\./);
        assert.doesNotMatch(page.offsetOptions(), /value="accrue"/);
        // an older chart's own 2010 under another name is not the accrual
        // account (the server makes and names 2010 Accrued Grant Costs), so
        // the page never tells a nonprofit to pick it
        page._accounts = [{ id: 9, account_number: '2010', account_type: 'liability', name: 'Board Member Loan' }];
        assert.equal(page._accruedWords(), fallback);
    });

    test(`${mode}: the Banking bulk bar's refusal names the ${word}`, async () => {
        const ctx = context(mode);
        const page = load(ctx, 'banking.js', 'BankingPage');
        const said = [];
        ctx.toast = (m) => said.push(m);
        // a line is ticked and the bar holds nothing
        page._tickedIds = () => [11];
        ctx.document.getElementById = () => ({ value: '' });
        assert.equal(await page.applyToTicked(), 0);
        const fund = mode === 'nonprofit' ? 'fund' : 'class';
        assert.ok(said.includes(`Choose a category, ${fund}, ${word} or name in the bar to set on the ticked lines.`), said.join(' | '));
    });

    // The long tail: each sentence as its page passes it to Terms.text (the
    // page's own source), read in the company's words.
    const TAIL = [
        ['bills.js', "Billable to the job's customer", `Billable to the ${word}'s ${person.toLowerCase()}`],
        ['expenses.js', "Billable to the job's customer", `Billable to the ${word}'s ${person.toLowerCase()}`],
        ['memorized.js', "Billable to the job's customer", `Billable to the ${word}'s ${person.toLowerCase()}`],
        ['benefits.js', 'job burden', `${word} burden`],
        ['benefits.js', 'Burden routing (job costing)', `Burden routing (${word} costing)`],
        ['benefits.js', 'Distribute to jobs as labor burden', `Distribute to ${word}s as labor burden`],
        ['employees.js', 'Job cost rate ($/hr)', `${Word} cost rate ($/hr)`],
        ['employees.js', 'Loaded hourly cost used when time posts to a job', `Loaded hourly cost used when time posts to a ${word}`],
        ['employees.js', 'Job cost rate', `${Word} cost rate`],
        ['estimates.js', 'Estimate accepted; job budget locked', `Estimate accepted; ${word} budget locked`],
        ['job_costs.js', 'No active jobs', `No active ${word}s`],
        ['reports.js', 'bills, paid, retainage and open A/P are job-to-date.', `bills, paid, retainage and open A/P are ${word}-to-date.`],
        ['reports.js', 'Click a job to drill down.', `Click a ${word} to drill down.`],
        ['settings.js', 'Offset accounts ready — job cost entries and time postings can post', `Offset accounts ready — ${word} cost entries and time postings can post`],
        ['dashboard.js', 'All active jobs', `All active ${word}s`],
        ['app.js', 'or a job in the settings stay.', `or a ${word} in the settings stay.`],
    ];
    for (const [file, text, want] of TAIL) {
        test(`${mode}: ${file} says "${want}"`, () => {
            const src = read(file);
            const ctx = context(mode);
            // the sentence is wrapped where the page draws it
            const at = src.indexOf(text);
            assert.ok(at > 0, text);
            const before = src.slice(Math.max(0, src.lastIndexOf('Terms.text(', at)), at);
            assert.ok(before.startsWith('Terms.text(') && !/[;\n]\s*(const|let|return)\b/.test(before), `${file}: ${text} is not wrapped`);
            assert.ok(vm.runInContext(`Terms.text(${JSON.stringify(text)})`, ctx).includes(want));
        });
    }

    test(`${mode}: the journal names an inactive ${word} by number, the IIF note says what a name becomes`, () => {
        const ctx = context(mode);
        assert.ok(read('journal.js').includes("escapeHtml(l.job_name || `${T('Job')} ${l.job_id}`)"));
        assert.equal(vm.runInContext("`${T('Job')} 12`", ctx), `${Word} 12`);
        const iif = read('iif.js');
        assert.ok(iif.includes("Customer:Job is a ${T('job')} under the ${T('customer')}."));
        assert.equal(vm.runInContext("`Customer:Job is a ${T('job')} under the ${T('customer')}.`", ctx),
            `Customer:Job is a ${word} under the ${person.toLowerCase()}.`);
        const n = 2;
        ctx.n = n;
        const line = iif.match(/The \$\{n\} Customer:Job name[^\n]*<\/label>/)[0];
        assert.equal(vm.runInContext('`' + line + '`', ctx),
            `The 2 Customer:Job names in this file are sub-${person.toLowerCase()}s, not ${word}s</label>`);
    });
}
