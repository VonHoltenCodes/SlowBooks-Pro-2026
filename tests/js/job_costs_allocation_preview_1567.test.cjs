// Allocate a Cost Across Jobs shows what each job would get, by every way of
// spreading the amount, before anything posts (#1567). Drives the real
// terms.js and job_costs.js with a stand-in form and API.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

const PREVIEW = {
    amount: '1000.00',
    jobs: [{ job_id: 1, job_name: 'Alder' }, { job_id: 2, job_name: 'Birch' }],
    methods: [
        { method: 'hours', label: 'Labor hours in the period', shares: [], total: '0',
          refusal: 'None of the chosen jobs has labor hours to date, so there is nothing to spread the amount by. Pick another way to spread it, or another period.' },
        { method: 'costs', label: 'Costs to date in the period', total: '1000.00', refusal: null,
          shares: [{ job_id: 1, base: '3000', share: '750.00' }, { job_id: 2, base: '1000', share: '250.00' }] },
        { method: 'equal', label: 'Equally', total: '1000.00', refusal: null,
          shares: [{ job_id: 1, base: '1', share: '500.00' }, { job_id: 2, base: '1', share: '500.00' }] },
    ],
};

function box(value, extra = {}) {
    return { value, ...extra };
}

// A stand-in for the allocation form: its named boxes, two ticked jobs
// with their weights, and an element for the preview and its status line.
function setup(mode = 'business') {
    const els = {
        '#alloc-preview': { innerHTML: '' }, '#alloc-preview-status': { textContent: '' },
        '#alloc-self-performed': { hidden: true }, '#alloc-type-weights': { hidden: true },
    };
    const calls = { get: [], post: [] };
    const ctx = {
        console, JSON, URLSearchParams, Object, Array, parseInt, parseFloat,
        window: {},
        document: { addEventListener() {} },
        location: { hash: '' },
        App: { settings: {}, navigate() {} },
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        hint: () => '',
        todayISO: () => '2026-07-31',
        $: (sel) => els[sel] || null,
        $$: () => [],
        toast: (m) => { calls.toast = m; },
        closeModal: () => { calls.closed = true; },
        TxnWarn: { ok: async () => true },
        AmountProblem: { show: () => {} },
        API: {
            get: async (url) => { calls.get.push(url); return PREVIEW; },
            post: async (url, body) => { calls.post.push([url, body]); return { number: 'JC-000001', total: 1000, lines: [{}, {}] }; },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    ctx.Terms.init({ company_type: mode });
    vm.runInContext(read('job_costs.js') + '\nthis.JobCostsPage = JobCostsPage;', ctx);
    const job = (id, weight) => {
        const w = box(String(weight));
        return { checked: true, value: String(id), parentElement: { querySelector: () => w } };
    };
    const form = {
        date: box('2026-07-31'), amount: box('1000'), method: box('costs'),
        start_date: box('2026-07-01'), end_date: box('2026-07-31'),
        cost_code_id: box(''), cost_type: box('other'), debit_account_id: box(''),
        credit_account_id: box(''), memo: box(''),
        leave_out_material: { checked: false },
    };
    const jobs = [job(1, 1), job(2, 4)];
    const typeBoxes = [['labor', '100'], ['material', '35'], ['subcontract', '10']].map(
        ([type, value]) => ({ value, dataset: { type }, focus() { calls.focused = type; } }),
    );
    form.querySelectorAll = (sel) => (sel === '.alloc-job' ? jobs : sel === '.alloc-type-weight' ? typeBoxes : []);
    ctx.JobCostsPage._types = [
        { code: 'labor', name: 'Labor' }, { code: 'material', name: 'Material' }, { code: 'subcontract', name: 'Subcontract' },
    ];
    return { ctx, page: ctx.JobCostsPage, form, els, calls, typeBoxes };
}

test('the preview asks for the amount, the period, each ticked job and its weight', () => {
    const { page, form } = setup();
    const query = page.previewQuery(page.allocRequest(form));
    assert.equal(
        query,
        'amount=1000&start_date=2026-07-01&end_date=2026-07-31'
        + '&job_ids=1&weights=1%3A1&job_ids=2&weights=2%3A4'
        + '&type_weights=labor%3A100&type_weights=material%3A35&type_weights=subcontract%3A10',
    );
    form.leave_out_material.checked = true;
    assert.match(page.previewQuery(page.allocRequest(form)), /&leave_out_material=true$/);
});

test('the table puts every method side by side and marks the chosen one', () => {
    const { page } = setup();
    const html = page.previewHtml(PREVIEW, 'costs');
    // the chosen way comes first, beside the Job column (round 13: at a
    // 1280-wide window it was behind a sideways scroll)
    assert.match(html, /<th scope="col">Job<\/th><th scope="col" class="amount alloc-chosen">Costs to date in the period \(chosen\)<\/th><th scope="col" class="amount">Labor hours in the period<\/th>/);
    assert.match(html, /<th scope="col" class="amount">Equally<\/th>/);
    assert.match(html, /Alder<\/th><td class="amount alloc-chosen">\$750\.00<\/td><td class="amount">—<\/td><td class="amount">\$500\.00<\/td>/);
    assert.match(html, /<tfoot><tr><th scope="row">Total<\/th><td class="amount alloc-chosen">\$1000\.00<\/td><td class="amount">—<\/td>/);
    // a way with nothing to spread by says why
    assert.match(html, /<li><strong>Labor hours in the period:<\/strong> None of the chosen jobs has labor hours/);
});

test('a nonprofit reads grants in the preview', () => {
    const { page } = setup('nonprofit');
    const html = page.previewHtml(PREVIEW, 'equal');
    assert.match(html, /What each grant would get/);
    assert.match(html, /<th scope="col">Grant<\/th>/);
});

test('the first Allocate shows the preview and posts nothing; the second posts', async () => {
    const { page, form, els, calls } = setup();
    const submit = () => page.saveAllocate({ preventDefault() {}, target: form });
    await submit();
    assert.equal(calls.post.length, 0);
    assert.equal(calls.get.length, 1);
    assert.ok(calls.get[0].startsWith('/job-costs/allocation-preview?amount=1000&'));
    assert.match(els['#alloc-preview'].innerHTML, /Costs to date in the period \(chosen\)/);
    assert.equal(els['#alloc-preview-status'].textContent, 'Check what each job gets, then press Allocate to post it.');
    await submit();
    assert.equal(calls.post.length, 1);
    const [url, body] = calls.post[0];
    assert.equal(url, '/job-costs/allocate');
    assert.equal(body.method, 'costs');
    assert.deepEqual(JSON.parse(JSON.stringify(body.targets)), [{ job_id: 1, weight: 1 }, { job_id: 2, weight: 4 }]);
});

test('a change to what the shares are figured from takes the preview away', async () => {
    const { page, form, els, calls } = setup();
    await page.previewAllocate(form);
    // the memo is not part of the shares: the table stays
    form.memo.value = 'July overhead';
    page.allocChanged(form);
    assert.notEqual(els['#alloc-preview'].innerHTML, '');
    form.amount.value = '1200';
    page.allocChanged(form);
    assert.equal(els['#alloc-preview'].innerHTML, '');
    // so Allocate previews again before it posts
    await page.saveAllocate({ preventDefault() {}, target: form });
    assert.equal(calls.post.length, 0);
    assert.equal(calls.get.length, 2);
});

test('the self-performed and cost-type choices show only for their way', () => {
    const { page, form, els } = setup();
    form.method.value = 'cost_type';
    page.methodChanged(form);
    assert.equal(els['#alloc-type-weights'].hidden, false);
    assert.equal(els['#alloc-self-performed'].hidden, true);
    form.method.value = 'self_performed';
    page.methodChanged(form);
    assert.equal(els['#alloc-type-weights'].hidden, true);
    assert.equal(els['#alloc-self-performed'].hidden, false);
});

test('Allocate by cost type sends the percents; self-performed sends the material choice', async () => {
    const { page, form, calls } = setup();
    const submit = () => page.saveAllocate({ preventDefault() {}, target: form });
    form.method.value = 'cost_type';
    await submit();
    await submit();
    let body = calls.post[0][1];
    assert.deepEqual(JSON.parse(JSON.stringify(body.type_weights)), { labor: '100', material: '35', subcontract: '10' });
    assert.equal('leave_out_material' in body, false);
    form.method.value = 'self_performed';
    form.leave_out_material.checked = true;
    await submit();
    await submit();
    body = calls.post[1][1];
    assert.equal(body.leave_out_material, true);
    assert.equal('type_weights' in body, false);
});

test('a blank cost-type percent is named and nothing is asked of the server', async () => {
    const { page, form, els, calls, typeBoxes } = setup();
    form.method.value = 'cost_type';
    typeBoxes[1].value = '';
    await page.saveAllocate({ preventDefault() {}, target: form });
    assert.equal(calls.get.length, 0);
    assert.equal(calls.post.length, 0);
    assert.equal(els['#alloc-preview-status'].textContent, "Material's percent is empty. Give each cost type a percent from 0 to 100.");
    assert.equal(calls.focused, 'material');
});

// ---- Round 13: a refusal said once; the job boxes' names; preview only ----

const REFUSED = {
    amount: '1000.00',
    jobs: PREVIEW.jobs,
    methods: [
        { method: 'costs', label: 'Costs to date in the period', total: '1000.00', refusal: null,
          shares: [{ job_id: 1, base: '3000', share: '750.00' }, { job_id: 2, base: '1000', share: '250.00' }] },
        { method: 'cost_type', label: 'Costs weighted by cost type in the period', shares: [], total: '0',
          refusal: "Labor's weight is 150%: a cost type's weight is a percent from 0 to 100." },
    ],
};
const SAID = "Labor's weight is 150%: a cost type's weight is a percent from 0 to 100.";
const count = (text, part) => text.split(part).length - 1;

test("a refused weighting is said once, and Allocate then sends nothing", async () => {
    const { page, form, els, calls, ctx } = setup();
    ctx.API.get = async (url) => { calls.get.push(url); return REFUSED; };
    let toasts = 0;
    ctx.toast = () => { toasts += 1; };
    let shown = 0;
    ctx.AmountProblem.show = () => { shown += 1; };
    form.method.value = 'cost_type';
    const submit = () => page.saveAllocate({ preventDefault() {}, target: form });
    await submit();
    // not in the list under the table: the status line says it
    assert.equal(count(els['#alloc-preview'].innerHTML, SAID), 0);
    assert.equal(els['#alloc-preview-status'].textContent, SAID);
    // the column still shows the dash
    assert.match(els['#alloc-preview'].innerHTML, /class="amount alloc-chosen">—</);
    // a second press posts nothing, so the server's 422 is not said again
    // in red and in a toast
    await submit();
    assert.equal(calls.post.length, 0);
    assert.equal(toasts, 0);
    assert.equal(shown, 0);
    assert.equal(els['#alloc-preview-status'].textContent, SAID);
    // another way's refusal is still said under the table
    form.method.value = 'costs';
    page.allocChanged(form);
    await submit();
    assert.equal(count(els['#alloc-preview'].innerHTML, SAID), 1);
    assert.equal(els['#alloc-preview-status'].textContent, 'Check what each job gets, then press Allocate to post it.');
    await submit();
    assert.equal(calls.post.length, 1);
});

test("each job's weight box is named for its job, not with its value", () => {
    const { page } = setup();
    const html = page.allocJobsHtml([{ id: 7, full_name: 'O1 Customer: O1 Job A' }]);
    // the tick's label holds the job's name and nothing else
    assert.match(html, /<input type="checkbox" class="alloc-job" id="alloc-job-7" value="7" checked> <label for="alloc-job-7"[^>]*>O1 Customer: O1 Job A<\/label>/);
    // the weight box is outside that label, named for what it is
    const weight = /<input type="number" class="alloc-weight"[^>]*>/.exec(html)[0];
    assert.match(weight, /aria-label="Weight for O1 Customer: O1 Job A"/);
    assert.doesNotMatch(html, /<label[^>]*>[^<]*<input/);
    assert.equal(page.allocWeightName({ full_name: 'Alder' }), 'Weight for Alder');
});

test('a sign-in that cannot post opens a form that only previews', async () => {
    const seen = {};
    const { page, ctx, form, calls, els } = setup();
    ctx.openModal = (title, html) => { seen.html = html; };
    ctx.accountWords = (a) => String(a.name || '');
    ctx.API.get = async (url) => (url.startsWith('/job-costs/allocation-preview') ? (calls.get.push(url), PREVIEW) : []);
    ctx.App.isLocked = () => true;
    ctx.App.isReadOnly = () => true;
    await page.showAllocate();
    assert.match(seen.html, /A read-only sign-in can preview an allocation but not post it\./);
    assert.equal(count(seen.html, 'can preview an allocation but not post it'), 1);
    assert.match(seen.html, /<form onsubmit="JobCostsPage\.previewSubmit\(event\)"[^>]*data-readonly-ok/);
    assert.doesNotMatch(seen.html, /saveAllocate/);
    assert.doesNotMatch(seen.html, />Allocate<\/button>/);
    assert.match(seen.html, /<button type="submit" class="btn btn-primary">Preview<\/button>/);
    // the posting choices are not offered: only what the shares come from
    for (const name of ['date', 'cost_code_id', 'cost_type', 'debit_account_id', 'credit_account_id', 'memo']) {
        assert.doesNotMatch(seen.html, new RegExp(`name="${name}"`), name);
    }
    for (const name of ['amount', 'method', 'start_date', 'end_date']) {
        assert.match(seen.html, new RegExp(`name="${name}"`), name);
    }
    // Enter or Preview draws the table and says nothing about Allocate
    await page.previewSubmit({ preventDefault() {}, target: form });
    assert.equal(calls.get.length, 1);
    assert.match(els['#alloc-preview'].innerHTML, /\(chosen\)/);
    assert.doesNotMatch(els['#alloc-preview'].innerHTML, /Allocate/);
    assert.equal(els['#alloc-preview-status'].textContent, 'Check what each job gets.');
    assert.equal(calls.post.length, 0);
});

test('an administrator still gets Allocate and the posting choices', async () => {
    const seen = {};
    const { page, ctx } = setup();
    ctx.openModal = (title, html) => { seen.html = html; };
    ctx.accountWords = (a) => String(a.name || '');
    ctx.API.get = async () => [];
    ctx.App.isLocked = () => false;
    await page.showAllocate();
    assert.match(seen.html, /<form onsubmit="JobCostsPage\.saveAllocate\(event\)"[^>]*data-amount-form>/);
    assert.match(seen.html, />Allocate<\/button>/);
    assert.match(seen.html, /name="memo"/);
    assert.doesNotMatch(seen.html, /can preview an allocation but not post it/);
});

// Round 13 (NEW-311): a weight of 0 went to the server as 1, so weights of
// 3 and 0 previewed and posted 750 and 250, and the server's refusal for
// every weight at 0 could not be reached from the page.
test('a weight of 0 is sent as 0, to the preview and to the posting', async () => {
    const { page, form, calls } = setup();
    form.method.value = 'percent';
    const [first, second] = form.querySelectorAll('.alloc-job');
    first.parentElement.querySelector().value = '3';
    second.parentElement.querySelector().value = '0';
    const req = page.allocRequest(form);
    assert.deepEqual(JSON.parse(JSON.stringify(req.targets)), [{ job_id: 1, weight: 3 }, { job_id: 2, weight: 0 }]);
    assert.match(page.previewQuery(req), /&job_ids=1&weights=1%3A3&job_ids=2&weights=2%3A0&/);
    // the first Allocate previews, the second posts what was previewed
    const submit = { preventDefault() {}, target: form };
    await page.saveAllocate(submit);
    await page.saveAllocate(submit);
    assert.equal(calls.post.length, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.post[0][1].targets)), [{ job_id: 1, weight: 3 }, { job_id: 2, weight: 0 }]);
});

test('every weight at 0 reaches the server, whose refusal is then on the page', async () => {
    const { page, form, calls, els, ctx } = setup();
    form.method.value = 'percent';
    form.querySelectorAll('.alloc-job').forEach((job) => { job.parentElement.querySelector().value = '0'; });
    const refusal = "Every job's weight is 0, so there is nothing to spread the amount by. Give at least one job a weight above 0.";
    ctx.API.get = async (url) => {
        calls.get.push(url);
        return { ...PREVIEW, methods: [{ method: 'percent', label: 'Weights below', shares: [], total: '0', refusal }] };
    };
    const submit = { preventDefault() {}, target: form };
    await page.saveAllocate(submit);
    assert.match(calls.get[0], /weights=1%3A0&job_ids=2&weights=2%3A0/);
    assert.equal(els['#alloc-preview-status'].textContent, refusal);
    await page.saveAllocate(submit);
    assert.equal(calls.post.length, 0);
});

test('an empty weight box still weighs 1, and a decimal weight is kept', () => {
    const { page, form } = setup();
    const [first, second] = form.querySelectorAll('.alloc-job');
    first.parentElement.querySelector().value = '';
    second.parentElement.querySelector().value = '0.25';
    assert.deepEqual(
        JSON.parse(JSON.stringify(page.allocRequest(form).targets)),
        [{ job_id: 1, weight: 1 }, { job_id: 2, weight: 0.25 }],
    );
    assert.equal(page.allocWeight(null), 1);
    assert.equal(page.allocWeight({ value: ' 0 ' }), 0);
    // a weight below 0 goes as typed: the server counts it as none, and the
    // preview shows that job getting nothing
    assert.equal(page.allocWeight({ value: '-2' }), -2);
});

// Round 15: the list's Job cell for an allocation to one job read "1 jobs".
test("an allocation's Job cell counts one job as one", () => {
    const { page } = setup();
    assert.equal(page.allocationJobs(1), '1 job (allocation)');
    assert.equal(page.allocationJobs(3), '3 jobs (allocation)');
    assert.match(read('job_costs.js'), /JobCostsPage\.allocationJobs\(jc\.lines\.length\)/);
});
