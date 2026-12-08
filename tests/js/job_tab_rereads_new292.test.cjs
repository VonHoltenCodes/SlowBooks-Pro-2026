// NEW-292: a job's page kept the figures it first read. Invoicing a
// milestone, approving a change order or billing a pay app on one tab left
// Overview showing the revenue, cost and contract sum from before, until the
// page was opened again. A tab opened from another now reads the job and its
// cost tree again; drawing the same tab again keeps what was read.
// Drives the real JobsPage.setTab() and overviewHtml().
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const tree = (revenue) => ({
    totals: { revised: 0, committed: 0, actual: 0, projected: 0, variance: 0, act_revenue: revenue },
    types: [],
});

function jobContext(mode) {
    const body = { innerHTML: '' };
    const state = { revenue: 250, contract: '10000.00', calls: [], failJob: false };
    const context = {
        console,
        window: {},
        document: {
            addEventListener() {},
            querySelector: (sel) => (sel === '#job-tab-body' ? body : null),
            querySelectorAll: () => [],
        },
        API: {
            get: async (p) => {
                state.calls.push(p);
                if (p === '/jobs/1') {
                    if (state.failJob) throw new Error('offline');
                    return { id: 1, customer_id: 2, name: 'Gate Literacy Grant', contract_amount: state.contract };
                }
                if (p.startsWith('/jobs/1/cost-tree')) return tree(state.revenue);
                if (p.startsWith('/jobs/1/transactions')) return { rows: [], transactions: [] };
                return [];
            },
        },
        Terms: {
            mode,
            isConstruction() { return mode === 'construction'; },
            isNonprofit() { return mode === 'nonprofit'; },
            text: (s) => s,
        },
        escapeHtml: (s) => String(s ?? ''),
        T: (s) => s,
        hint: () => '',
        todayISO: () => '2026-12-07',
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        reversedRangeRefused: () => false,
    };
    vm.createContext(context);
    vm.runInContext(
        fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8') +
            '\nthis.TradePackages = TradePackages;\nthis.CostTypes = CostTypes;',
        context,
    );
    vm.runInContext(
        fs.readFileSync(path.join(__dirname, '../../app/static/js/jobs.js'), 'utf8') +
            '\nthis.JobsPage = JobsPage;',
        context,
    );
    const J = context.JobsPage;
    J._job = { id: 1, customer_id: 2, name: 'Gate Literacy Grant', contract_amount: '10000.00' };
    J._tab = 'overview';
    J._tree = null;
    J._period = { start: '', end: '' };
    J._open = new Set();
    J._showLines = new Set();
    // the other tab stands for any tab an invoice is made on
    J.budgetHtml = async () => 'budget';
    return { J, body, state };
}

// the figure under a tile's label on Overview (the label as a pattern: a
// nonprofit's grant may say award where a business says contract)
function tile(html, label) {
    const m = html.match(new RegExp(`>(?:${label})</div>\\s*<div style="font-size:18px;font-weight:700;[^>]*>([^<]*)<`));
    assert.ok(m, `tile ${label}`);
    return m[1];
}

const VS = 'Billed vs award|Billed vs contract';
const SUM = 'Award|Contract';

for (const mode of ['nonprofit', 'business']) {
    test(`${mode}: Overview shows what was invoiced on another tab`, async () => {
        const { J, body, state } = jobContext(mode);
        body.innerHTML = await J.tabHtml();
        const before = tile(body.innerHTML, 'Revenue');
        assert.match(tile(body.innerHTML, VS), /^2\.5/);

        await J.setTab('budget');
        state.revenue = 9250; // both milestones invoiced over there
        await J.setTab('overview');

        assert.notEqual(tile(body.innerHTML, 'Revenue'), before);
        assert.match(tile(body.innerHTML, 'Revenue'), /9,?250/);
        assert.match(tile(body.innerHTML, VS), /^92\.5/);
        assert.equal(tile(body.innerHTML, SUM), '$10,000.00');
    });
}

test('Overview shows a contract sum a change order moved on another tab', async () => {
    const { J, body, state } = jobContext('business');
    body.innerHTML = await J.tabHtml();
    assert.equal(tile(body.innerHTML, SUM), '$10,000.00');

    await J.setTab('budget');
    state.contract = '12500.00'; // an approved change order's sell price
    await J.setTab('overview');

    assert.equal(tile(body.innerHTML, SUM), '$12,500.00');
});

test('drawing the same tab again reads nothing twice', async () => {
    const { J, body, state } = jobContext('business');
    body.innerHTML = await J.tabHtml();
    state.calls.length = 0;

    await J.setTab('overview');

    assert.deepEqual(state.calls, []);
});

test('a job that cannot be read again keeps the one on the page', async () => {
    const { J, state } = jobContext('business');
    state.failJob = true;

    await J.setTab('budget');

    assert.equal(J._job.id, 1);
    assert.equal(J._job.contract_amount, '10000.00');
    assert.equal(J._tab, 'budget');
});

test('two tabs clicked quickly leave the last one drawn', async () => {
    const { J, body } = jobContext('business');
    J.timeHtml = async () => 'time';

    const first = J.setTab('budget');
    const second = J.setTab('time');
    await Promise.all([first, second]);

    assert.equal(J._tab, 'time');
    assert.equal(body.innerHTML, 'time');
});
