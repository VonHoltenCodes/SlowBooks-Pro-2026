// fix/budget-seed: the job budget screen shows one line per cost code that
// stands for every non-change row on the code (estimate rows carry the
// code's cost type), leaves out an old Save Budget twin, and names a truthful
// source. The save compares what is sent against the same sum, so these
// figures are what keeps an untouched Save Budget from changing anything.
// Drives the real JobsPage.budgetHtml().
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function budgetContext(rows) {
    const context = {
        console,
        window: {},
        document: { addEventListener() {} },
        API: {
            get: async (p) => {
                if (p === '/jobs/1/budgets') return rows;
                // the screen asks for inactive codes too (#1412)
                if (p === '/cost-codes?include_inactive=true') return [
                    { id: 10, code: '03 30 00', name: 'Concrete', cost_type: 'material', is_active: true },
                    { id: 11, code: '06 10 00', name: 'Framing', cost_type: 'material', is_active: true },
                    { id: 12, code: '09 90 00', name: 'Painting', cost_type: 'labor', is_active: true },
                    { id: 13, code: '03 10 00', name: 'Old forms', cost_type: 'material', is_active: false },
                    { id: 14, code: '03 20 00', name: 'Old rebar', cost_type: 'material', is_active: false },
                ];
                if (p === '/cost-types') return [{ code: 'labor', name: 'Labor' }];
                return [];
            },
        },
        Terms: { mode: 'construction', isConstruction() { return true; }, text: (s) => s },
        escapeHtml: (s) => String(s ?? ''),
        T: (s) => s,
        hint: () => '',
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
    context.JobsPage._job = { id: 1, customer_id: 2 };
    return context;
}

// {cost, revenue, source} as rendered on one data-budget-code row
function shown(html, codeId) {
    const m = html.match(new RegExp(`<tr data-budget-code="${codeId}">([\\s\\S]*?)</tr>`));
    assert.ok(m, `row for code ${codeId}`);
    const vals = [...m[1].matchAll(/value="([^"]*)"/g)].map(x => x[1]);
    const cells = [...m[1].matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map(x => x[1].trim());
    return { cost: vals[0], revenue: vals[1], source: cells[3] };
}

const row = (o) => ({ cost_code_id: null, cost_type: null, amount: '0', revenue_amount: '0', source: 'manual', locked: false, ...o });

test('a code shows the sum of its estimate rows, leaves out a twin and a change row', async () => {
    const html = await budgetContext([
        row({ cost_code_id: 10, cost_type: 'material', amount: '600.00', revenue_amount: '1000.00', source: 'estimate' }),
        row({ cost_code_id: 10, cost_type: 'labor', amount: '400.00', revenue_amount: '800.00', source: 'estimate' }),
        // the twin an older Save Budget wrote: equal to the code's other rows
        row({ cost_code_id: 10, amount: '1000.00', revenue_amount: '1800.00' }),
        // a change order's row is its own and stays out
        row({ cost_code_id: 10, cost_type: 'material', amount: '250.00', source: 'change', locked: true }),
        row({ cost_code_id: 11, cost_type: 'material', amount: '300.00', revenue_amount: '500.00', source: 'estimate', locked: true }),
    ]).JobsPage.budgetHtml();
    assert.deepEqual({ ...shown(html, 10) }, { cost: '1000.00', revenue: '1800.00', source: 'estimate' });
    assert.deepEqual({ ...shown(html, 11) }, { cost: '300.00', revenue: '500.00', source: 'estimate · locked' });
    assert.deepEqual({ ...shown(html, 12) }, { cost: '', revenue: '', source: '' });
});

test('a manual row that is not a twin is counted, and the source says mixed', async () => {
    const html = await budgetContext([
        row({ cost_code_id: 10, cost_type: 'material', amount: '600.00', revenue_amount: '600.00', source: 'estimate', locked: true }),
        row({ cost_code_id: 10, amount: '1.00', revenue_amount: '0.00' }),
        row({ cost_code_id: 11, amount: '700.00', revenue_amount: '0.00' }),
    ]).JobsPage.budgetHtml();
    assert.deepEqual({ ...shown(html, 10) }, { cost: '601.00', revenue: '600.00', source: 'mixed · locked' });
    assert.deepEqual({ ...shown(html, 11) }, { cost: '700.00', revenue: '0.00', source: 'manual' });
});

// #1412: a job budgeted on a code that was later made inactive keeps that
// line on the Budget tab, marked in words, with inputs, so Save Budget sends
// it; an inactive code the job has no budget on stays off the screen.
test('an inactive code with a budget on the job shows, marked inactive; one without stays hidden', async () => {
    const html = await budgetContext([
        row({ cost_code_id: 13, amount: '450.00', revenue_amount: '500.00' }),
        // a change order's row alone does not bring an inactive code back
        row({ cost_code_id: 14, cost_type: 'material', amount: '90.00', source: 'change', locked: true }),
    ]).JobsPage.budgetHtml();
    assert.deepEqual({ ...shown(html, 13) }, { cost: '450.00', revenue: '500.00', source: 'manual' });
    const tr13 = html.match(/<tr data-budget-code="13">([\s\S]*?)<\/tr>/)[1];
    assert.match(tr13, /\(inactive code\)/);
    assert.match(tr13, /class="bud-cost"/);
    assert.ok(!html.includes('data-budget-code="14"'), 'inactive code with only a change-order row stays hidden');
    // active codes show as before, without the word
    const tr12 = html.match(/<tr data-budget-code="12">([\s\S]*?)<\/tr>/)[1];
    assert.doesNotMatch(tr12, /inactive/);
});

test('Save Budget sends the inactive code line it shows', async () => {
    const ctx = budgetContext([row({ cost_code_id: 13, amount: '450.00', revenue_amount: '500.00' })]);
    const html = await ctx.JobsPage.budgetHtml();
    const codeIds = [...html.matchAll(/data-budget-code="(\d+)"/g)].map(m => m[1]);
    const values = (id) => [...html.match(new RegExp(`<tr data-budget-code="${id}">([\\s\\S]*?)</tr>`))[1]
        .matchAll(/value="([^"]*)"/g)].map(x => x[1]);
    // a fake page: one element per rendered code row, read by saveBudget()
    const rowEl = (id) => {
        const [cost, rev] = values(id);
        return { dataset: { budgetCode: id }, querySelector: (sel) => ({ value: sel === '.bud-cost' ? cost : rev }) };
    };
    let sent = null;
    ctx.$$ = (sel) => (sel === '[data-budget-code]' ? codeIds.map(rowEl) : []);
    ctx.document.querySelector = () => null;
    ctx.API.put = async (p, body) => { sent = body; return []; };
    ctx.toast = () => {};
    ctx.JobsPage.setTab = async () => {};
    await ctx.JobsPage.saveBudget();
    assert.deepEqual(codeIds, ['10', '11', '12', '13']);
    const r13 = sent.rows.find(r => r.cost_code_id === 13);
    assert.deepEqual({ ...r13 }, { cost_code_id: 13, amount: 450, revenue_amount: 500 });
});
