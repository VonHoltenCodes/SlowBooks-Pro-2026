// A nonprofit's grant page names the grant's award and bills its costs on an
// invoice: "Bill grant costs" opens the form with "This is a pledge"
// unticked (its tooltip keeps "invoice"); the Overview reads Award, Billed vs
// award and Award remaining (in place of Margin); the edit modal reads Award
// amount with nonprofit examples; the page's own sentences say grant; the
// invoice form and view label the PO field "PO / Award #"; the dashboard's
// Ready to Invoice card heads its column "Award #". A business or
// construction company sees every word as before. Drives the real terms.js,
// utils.js, jobs.js, invoices.js and dashboard.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');
const MODES = ['business', 'construction', 'nonprofit'];

function pageContext(mode, api = {}) {
    const dialogs = [];
    const opened = [];
    const context = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null },
        App: { settings: {} },
        API: {
            get: async (url) => {
                if (url in api) return api[url];
                if (url === '/settings') return {};
                if (url === '/jobs') return [{ id: 3, customer_id: 7, name: 'Literacy grant' }];
                if (url === '/invoices/43') {
                    return { id: 43, customer_id: 7, is_pledge: true, tax_rate: '0', tax_amount: '0', total: '0', amount_paid: '0', lines: [] };
                }
                return [];
            },
        },
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        statusBadge: (v) => v,
        todayISO: () => '2026-12-06',
        reversedRangeRefused: () => false,
        hint: () => '',
        customerLabel: (c) => c.name,
        toast() {},
    };
    vm.createContext(context);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', context);
    context.Terms.init({ company_type: mode });
    vm.runInContext(read('utils.js'), context);
    vm.runInContext(read('jobs.js') + '\nthis.JobsPage = JobsPage;', context);
    vm.runInContext(read('dashboard.js') + '\nthis.DashboardPage = DashboardPage;', context);
    context.hint = () => '';
    context.openModal = (title, html) => dialogs.push({ title, html });
    context.$ = () => null;
    context.$$ = () => [];
    context.jobFormGroupHtml = async () => '';
    context.classFormGroupHtml = async () => '';
    context.currencyFormGroupsHtml = () => '';
    context.TaxExempt = { enforce() {}, switchHtml: () => '', watchJob() {}, followJob() {}, value: () => undefined };
    context.PendingFiles = { reset() {}, stripHtml: () => '', ids: () => [], saved() {}, render() {}, discard() {} };
    vm.runInContext(read('item_quick_add.js'), context);
    vm.runInContext(read('payment_terms.js'), context);
    vm.runInContext(read('invoices.js'), context);
    const page = context.window.InvoicesPage;
    page.loadAttachments = () => {};
    page._recomputeDueDate = () => {};
    page.customerSelected = () => {};
    page.recalc = () => ({});
    page.refreshJobCosts = async () => {};
    page.openJobCosts = () => opened.push(true);
    return { context, page, dialogs, opened };
}

const pledgeBox = (html) => {
    const m = html.match(/<input type="checkbox" name="is_pledge"[^>]*>/);
    return m ? m[0] : null;
};
const settle = () => new Promise((resolve) => setImmediate(resolve));

test('nonprofit: Bill grant costs opens an invoice, not a pledge', async () => {
    const f = pageContext('nonprofit');
    await f.page.showForm(null, 7, { jobId: 3, openJobCosts: true });
    await settle();
    const d = f.dialogs.at(-1);
    assert.equal(d.title, 'New Invoice');
    assert.match(d.html, />Save Invoice</);
    assert.ok(pledgeBox(d.html), 'the pledge box is drawn');
    assert.doesNotMatch(pledgeBox(d.html), /name="is_pledge" checked /);
    assert.equal(f.opened.length, 1, 'the job costs panel opens');

    // the header button's form still starts as a pledge
    await f.page.showForm(null, 7, { jobId: 3 });
    const fromHeader = f.dialogs.at(-1);
    assert.equal(fromHeader.title, 'New Pledge');
    assert.match(pledgeBox(fromHeader.html), /name="is_pledge" checked /);

    // an edit shows the saved flag, whatever opened it
    await f.page.showForm(43, null, { openJobCosts: true });
    const edit = f.dialogs.at(-1);
    assert.equal(edit.title, 'Edit Pledge');
    assert.match(pledgeBox(edit.html), /name="is_pledge" checked /);
});

test('business and construction: Bill job costs opens the same form as before', async () => {
    for (const mode of ['business', 'construction']) {
        const f = pageContext(mode);
        await f.page.showForm(null, 7, { jobId: 3, openJobCosts: true });
        await settle();
        const d = f.dialogs.at(-1);
        assert.equal(d.title, 'New Invoice', mode);
        assert.match(d.html, />Save Invoice</, mode);
        assert.equal(pledgeBox(d.html), null, mode);
        assert.equal(f.opened.length, 1, mode);
    }
});

// A line of jobs.js holding `marker`, drawn as a template in `vars`.
function drawLine(file, marker, mode, vars) {
    const line = read(file).split('\n').find((l) => l.includes(marker));
    assert.ok(line, `${file} has ${marker}`);
    const ctx = pageContext(mode).context;
    Object.assign(ctx, vars);
    return vm.runInContext('`' + line.trim() + '`', ctx);
}

test('the Bill costs button: its tooltip keeps "invoice" on a nonprofit', () => {
    const vars = { waiting: 2, job: { id: 5, customer_id: 7 } };
    const np = drawLine('jobs.js', 'openJobCosts:true', 'nonprofit', vars);
    assert.match(np, /title="Open a new invoice for this grant with its billable costs ready to add"/);
    assert.match(np, />Bill grant costs \(2\)<\/button>/);
    for (const mode of ['business', 'construction']) {
        const b = drawLine('jobs.js', 'openJobCosts:true', mode, vars);
        assert.match(b, /title="Open a new invoice for this job with its billable costs ready to add"/, mode);
        assert.match(b, />Bill job costs \(2\)<\/button>/, mode);
        assert.match(b, /onclick="InvoicesPage\.showForm\(null,7,\{jobId:5,openJobCosts:true\}\)"/, mode);
    }
});

test('the invoice form and view label the PO field "PO / Award #" on a nonprofit', async () => {
    for (const mode of MODES) {
        const f = pageContext(mode);
        await f.page.showForm(null, 7);
        const html = f.dialogs.at(-1).html;
        const want = mode === 'nonprofit' ? 'PO / Award #' : 'PO #';
        assert.ok(html.includes(`<div class="form-group"><label>${want}</label>\n                        <input name="po_number"`), mode);
        const view = drawLine('invoices.js', "inv.po_number ? `<strong>", mode, { inv: { po_number: '4410' } });
        assert.equal(view, mode === 'nonprofit' ? '<strong>PO / Award #:</strong> 4410<br>' : '<strong>PO#:</strong> 4410<br>', mode);
    }
});

// The Overview's tiles, label -> {value, title}, for a job of `contract`.
async function overview(mode, contract, totals = {}, period = null, wholeTotals = null) {
    const api = { '/reports/retainage?as_of=2026-12-06&job_id=1': { jobs: [] } };
    const asked = [];
    if (wholeTotals) api['/jobs/1/cost-tree'] = { totals: wholeTotals, types: [] };
    const { context } = pageContext(mode, api);
    const get = context.API.get;
    context.API.get = async (url) => { asked.push(url); return get(url); };
    const J = context.JobsPage;
    if (period) J._period = period;
    J._job = { id: 1, customer_id: 7, contract_amount: contract };
    J._tree = { totals: { revised: 0, committed: 0, actual: 600, projected: 600, variance: 0, act_revenue: 500, ...totals }, types: [] };
    const html = await J.overviewHtml();
    const tiles = {};
    for (const m of html.matchAll(/<div style="min-width:130px;" title="([^"]*)">\s*<div[^>]*>([^<]*)<\/div>\s*<div style="font-size:18px;font-weight:700;([^"]*)">([^<]*)<\/div>/g)) {
        tiles[m[2]] = { title: m[1], value: m[4], color: m[3] };
    }
    Object.defineProperty(tiles, 'asked', { value: asked });
    return tiles;
}

test('nonprofit Overview: Award, Billed vs award and Award remaining in place of Margin', async () => {
    const t = await overview('nonprofit', '1000');
    assert.equal(t['Award'].value, '$1,000.00');
    assert.equal(t['Billed vs award'].value, '50.0%');
    assert.deepEqual(t['Award remaining'], { title: 'Award amount less actual cost to date, whatever the period', value: '$400.00', color: '' });
    for (const gone of ['Contract', 'Margin', 'Billed vs contract', 'Billed margin']) assert.ok(!(gone in t), gone);

    // spent past the award: the remainder is negative and shown in red
    const over = await overview('nonprofit', '500');
    assert.equal(over['Award remaining'].value, '-$100.00');
    assert.equal(over['Award remaining'].color, 'color:var(--text-danger)');

    // no award amount: a dash, never a figure
    const none = await overview('nonprofit', null);
    assert.equal(none['Award'].value, '—');
    assert.equal(none['Award remaining'].value, '—');
});

test('nonprofit Award remaining is the whole award\'s, whatever the period', async () => {
    // the period's cost is 600; the grant has spent 900 to date
    const t = await overview('nonprofit', '1000', {}, { start: '2026-07-01', end: '' }, { actual: 900 });
    assert.equal(t['Award remaining'].value, '$100.00');
    assert.ok(t.asked.includes('/jobs/1/cost-tree'));
    // no period: the tree already holds the grant to date, asked for nothing more
    const all = await overview('nonprofit', '1000');
    assert.equal(all['Award remaining'].value, '$400.00');
    assert.ok(!all.asked.includes('/jobs/1/cost-tree'));
    // a business with a period reads no whole-job tree
    const b = await overview('business', '1000', {}, { start: '2026-07-01', end: '' }, { actual: 900 });
    assert.ok(!b.asked.includes('/jobs/1/cost-tree'));
});

test('business and construction Overview keep Contract and their Margin', async () => {
    const b = await overview('business', '1000');
    assert.equal(b['Contract'].value, '$1,000.00');
    assert.equal(b['Billed vs contract'].value, '50.0%');
    assert.deepEqual(b['Margin'], { title: '(revenue − cost) / revenue', value: '-20.0%', color: 'color:var(--text-danger)' });
    assert.ok(!('Award' in b) && !('Award remaining' in b));
    const c = await overview('construction', '1000');
    assert.equal(c['Contract'].value, '$1,000.00');
    assert.ok('Billed margin' in c && !('Award remaining' in c));
});

async function jobForm(mode) {
    const f = pageContext(mode);
    f.context.JobsPage._pickerCustomers = async () => [];
    await f.context.JobsPage.showForm(null, 7);
    return f.dialogs.at(-1).html;
}

test('the grant edit modal reads Award amount with a grant\'s examples', async () => {
    const np = await jobForm('nonprofit');
    assert.match(np, /<label>Award amount<\/label>\s*<input name="contract_amount"/);
    assert.match(np, /name="name"[^>]*placeholder="After-school literacy program"/);
    assert.match(np, /name="job_type"[^>]*placeholder="Operating, Program, Capital…"/);
    for (const mode of ['business', 'construction']) {
        const b = await jobForm(mode);
        assert.match(b, /<label>Contract amount<\/label>\s*<input name="contract_amount"/, mode);
        assert.match(b, /name="name"[^>]*placeholder="Kitchen remodel"/, mode);
        assert.match(b, /name="job_type"[^>]*placeholder="Remodel, New build, Service…"/, mode);
    }
});

test('the grant page\'s own sentences say grant on a nonprofit only', async () => {
    const draw = async (mode) => {
        const { context } = pageContext(mode, {
            '/jobs/1/transactions': [],
            '/time-entries': [],
        });
        const J = context.JobsPage;
        J._job = { id: 1, customer_id: 7 };
        J._periodQs = () => '';
        J._tree = { totals: {}, types: [], hide_zero: false };
        const time = await (async () => {
            context.API.get = async (url) => (url === '/time-entries'
                ? [{ id: 9, job_id: 1, status: 'approved', date: '2026-12-01', hours_regular: 2 }] : []);
            return J.timeHtml();
        })();
        context.API.get = async () => [];
        return {
            costs: await J.costsHtml(),
            txns: await J.transactionsHtml(),
            noTime: await J.timeHtml(),
            time,
            cert: J.certificateTitle({ exempt_certificate_number: 'E-1', exempt_certificate_state: 'IL', exempt_certificate_kind: 'resale', exempt_certificate_expires: null }),
        };
    };
    const np = await draw('nonprofit');
    assert.match(np.costs, /<p>Nothing budgeted or posted to this grant yet\.<\/p>/);
    assert.match(np.costs, />Tag a bill, expense, time entry or grant cost entry to it, or set a budget on the Budget tab\.<\/p>/);
    assert.match(np.txns, /<p>Nothing posted to this grant in the period\.<\/p>/);
    assert.match(np.noTime, /<p>No time entries tagged to this grant\. Pick the grant on a time entry to bring labor cost here\.<\/p>/);
    assert.match(np.time, />Post to grant<\/button>/);
    assert.match(np.time, />Post 1 approved entry to this grant<\/button>/);
    assert.match(np.cert, /\. New documents for this grant start with every line untaxed\.$/);

    for (const mode of ['business', 'construction']) {
        const b = await draw(mode);
        assert.match(b.costs, /<p>Nothing budgeted or posted to this job yet\.<\/p>/, mode);
        assert.match(b.costs, />Tag a bill, expense, time entry or job cost entry to it, or set a budget on the Budget tab\.<\/p>/, mode);
        assert.match(b.txns, /<p>Nothing posted to this job in the period\.<\/p>/, mode);
        assert.match(b.noTime, /<p>No time entries tagged to this job\. Pick the job on a time entry to bring labor cost here\.<\/p>/, mode);
        assert.match(b.time, />Post to job<\/button>/, mode);
        assert.match(b.time, />Post 1 approved entry to this job<\/button>/, mode);
        assert.match(b.cert, /\. New documents for this job start with every line untaxed\.$/, mode);
    }
});

// The template literal on the line of jobs.js holding `marker`, drawn.
function drawTemplate(marker, mode, vars) {
    const line = read('jobs.js').split('\n').find((l) => l.includes(marker));
    assert.ok(line, `jobs.js has ${marker}`);
    const ctx = pageContext(mode).context;
    Object.assign(ctx, vars);
    return vm.runInContext(line.slice(line.indexOf('`'), line.lastIndexOf('`') + 1), ctx);
}

test('the budget tab and the load-error link say grant on a nonprofit only', async () => {
    for (const [mode, word] of [['nonprofit', 'grant'], ['business', 'job'], ['construction', 'job']]) {
        const { context } = pageContext(mode, {
            '/jobs/1/budgets': [],
            '/estimates?customer_id=7': [{ id: 2, estimate_number: 'E-2', date: '2026-11-01', total: 10, job_id: 1 }],
        });
        context.JobsPage._job = { id: 1, customer_id: 7 };
        const budget = await context.JobsPage.budgetHtml();
        assert.ok(budget.includes(`<option value="2">E-2 · 2026-11-01 · $10.00 (this ${word})</option>`), mode);
        assert.ok(budget.includes(`<td><em>Whole ${word} (not by code or type)</em></td>`), mode);
        assert.equal(drawTemplate('Whole-job budget (not by code)', mode, {}), `<em>Whole-${word} budget (not by code)</em>`, mode);
        assert.match(drawTemplate('Back to jobs', mode, { err: { message: 'Not found' } }), new RegExp(`<a href="#/jobs">Back to ${word}s</a>`), mode);
    }
});

test('the Ready to Invoice card heads its column Award # on a nonprofit', () => {
    const d = {
        count: 1, total: 500,
        items: [{ customer: 'River Fund', job: 'Literacy grant', job_id: 4, po_number: '4410', milestone: 'Milestone 1 (Year 1 payment)', amount: 500, ready_on: '2026-12-01' }],
    };
    const np = pageContext('nonprofit').context.DashboardPage.renderers.ready_to_invoice(d);
    assert.match(np, /<th scope="col">Donor<\/th><th scope="col">Grant<\/th><th scope="col">Award #<\/th><th scope="col">Milestone<\/th>/);
    assert.match(np, /data-row-open title="Open this grant's billing schedule">/);
    for (const mode of ['business', 'construction']) {
        const b = pageContext(mode).context.DashboardPage.renderers.ready_to_invoice(d);
        assert.match(b, /<th scope="col">Customer<\/th><th scope="col">Job<\/th><th scope="col">PO<\/th><th scope="col">Milestone<\/th>/, mode);
        assert.match(b, /data-row-open title="Open this job's billing schedule">/, mode);
    }
});
