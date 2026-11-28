// #554: in construction mode the job detail grows a Change orders tab, after
// Buyout. The line form prices material and labor separately with markup
// (none under an allowance or on a sub CO), and the SOV grid shows a
// change_order-kind line read-only (its value is owned by the CO). Drives the
// real JobsPage helpers.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function jobsContext(construction) {
    const context = {
        console,
        window: {},
        document: { addEventListener() {} },
        API: { get: async () => [] },
        Terms: {
            mode: construction ? 'construction' : 'business',
            isConstruction() { return this.mode === 'construction'; },
            text: (s) => s,
        },
        escapeHtml: (s) => String(s ?? ''),
        T: (s) => s,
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
    context.TradePackages._list = [{ id: 7, name: 'Concrete' }];
    context.CostTypes._list = [
        { code: 'labor', name: 'Labor' },
        { code: 'material', name: 'Material' },
        { code: 'subcontract', name: 'Subcontract' },
    ];
    return context;
}

test('the Change orders tab shows only in construction mode, after Buyout', () => {
    const labels = jobsContext(true).JobsPage.tabLabels();
    assert.ok('changeorders' in labels);
    const keys = Object.keys(labels);
    assert.ok(keys.indexOf('changeorders') > keys.indexOf('buyout'));
    assert.ok(!('changeorders' in jobsContext(false).JobsPage.tabLabels()));
});

test('the line form math prices with markup and forces zero under an allowance', () => {
    const page = jobsContext(true).JobsPage;
    // labor 10h × 50 at 15% → cost 500, sell 575
    let r = page.coLineMath(10, 50, 15, null, null, 'contract', 'owner');
    assert.equal(r.cost, 500);
    assert.equal(r.sell, 575);
    // an allowance pays for it → no markup, sell = cost
    r = page.coLineMath(10, 50, 15, null, null, 'allowance', 'owner');
    assert.equal(r.sell, 500);
    // a sub CO carries no markup either
    r = page.coLineMath(10, 50, 15, null, null, 'contract', 'sub');
    assert.equal(r.sell, 500);
    // markup falls back to the CO's then the job's
    assert.equal(page.coLineMath(1, 1000, '', 10, 20, 'contract', 'owner').sell, 1100);
    assert.equal(page.coLineMath(1, 1000, '', '', 20, 'contract', 'owner').sell, 1200);
});

test('markup is off for allowance and contingency unless the CO applies it', () => {
    const page = jobsContext(true).JobsPage;
    assert.equal(page.coLineMath(10, 50, 15, null, null, 'contingency', 'owner', false).sell, 500);
    assert.equal(page.coLineMath(10, 50, 15, null, null, 'contingency', 'owner', true).sell, 575);
    assert.equal(page.coLineMath(10, 50, 15, null, null, 'allowance', 'owner', true).sell, 575);
});

test('a PCO row offers revise and roll-up, and shows its revision and markup', () => {
    const page = jobsContext(true).JobsPage;
    const log = page.coLogHtml([
        { id: 4, number: '1-PCO-001-R2', revision: 2, kind: 'pco', status: 'draft', funding: 'contingency', apply_markup: true, cost_total: 1, markup_total: 0, sell_total: 1 },
    ]);
    assert.match(log, /rev 2/);
    assert.match(log, /co-pick/);
    assert.match(log, /coRevise\(4\)/);
    assert.match(log, /\+ markup/);
    assert.match(log, /coPromoteSelected/);
});

test('the change-order log carries its columns and the New button is guarded', () => {
    const page = jobsContext(true).JobsPage;
    const log = page.coLogHtml([
        { id: 1, number: 'CO-0001', kind: 'owner', status: 'pending', title: 'Extra', funding: 'contract', cost_total: 1500, markup_total: 175, sell_total: 1675, date: '2026-03-01' },
    ]);
    for (const col of ['Number', 'Kind', 'Status', 'Title', 'Funding', 'Cost', 'Markup', 'Total']) {
        assert.match(log, new RegExp(col));
    }
    // the New button sits inside a write-guarded action bar
    assert.match(log, /data-write[\s\S]*onclick="JobsPage\.coNew\(\)"/);
    assert.match(log, /JobsPage\.coApprove\(1\)/);
    assert.match(log, /change-orders\/1\/pdf/);
});

test('the SOV grid shows a change_order line read-only', () => {
    const page = jobsContext(true).JobsPage;
    const grid = page.sovGridHtml(
        [
            { id: 1, item_no: '01', description: 'Base', kind: 'work', scheduled_value: 100000 },
            { id: 2, item_no: '02', description: 'CO-0001 Extra', kind: 'change_order', scheduled_value: 1675 },
        ],
        { contract_amount: 101675, allowances: [] },
        [], [], true,
    );
    assert.match(grid, /sov-co-row/);
    assert.match(grid, /read-only/);
    // the read-only row carries no editable value input
    assert.match(grid, /sov-covalue/);
});

test('an allowance SOV line shows its change-order draw-down', () => {
    const page = jobsContext(true).JobsPage;
    const grid = page.sovGridHtml(
        [{ id: 5, description: 'Finishes', kind: 'allowance', scheduled_value: 2000 }],
        { contract_amount: 2000, allowances: [{ sov_line_id: 5, used: 1500, remaining: 500 }] },
        [], [], false,
    );
    assert.match(grid, /Used \$1,500\.00/);
    assert.match(grid, /\$500\.00 left/);
});

test('the line form draws cost types from CostTypes._list and a sub commitment picker', () => {
    const page = jobsContext(true).JobsPage;
    page._coCodes = [{ id: 1, code: '03 30 00', label: '03 30 00' }];
    page._coAllowances = [];
    page._coCommitments = [{ id: 9, number: 'SUB-0001', vendor_name: 'Ace' }];
    const form = page.coFormHtml({ kind: 'sub', funding: 'contract', lines: [{ cost_type: 'material', quantity: 1, unit_cost: 100 }] });
    // cost-type options are the loaded CostTypes, not a hardcoded list
    assert.match(form, /value="labor"/);
    assert.match(form, /value="subcontract"/);
    // the commitment picker lists number · vendor
    assert.match(form, /id="co-commitment"/);
    assert.match(form, /SUB-0001 · Ace/);
});

test('the change-order write actions are registered', () => {
    const app = fs.readFileSync(path.join(__dirname, '../../app/static/js/app.js'), 'utf8');
    const block = app.slice(app.indexOf('WRITE_ACTIONS:'), app.indexOf('hideWriteControls(root)'));
    for (const fn of ['coNew', 'coSave', 'coApprove', 'coVoid', 'coPromote', 'coMakeSub', 'coSubmitSubOrder']) {
        assert.match(block, new RegExp(`'JobsPage\\.${fn}'`));
    }
});

test('a change order from field tickets names the line not at the bill, outside the form', () => {
    const page = jobsContext(true).JobsPage;
    page.coLineRowHtml = () => '';
    const note = '2604-PCO-001 sells for 600.00 but the tickets bill 695.00. '
        + '2604-TM-001: Trip charge has no cost to mark up. Give a line with no cost '
        + 'a unit cost on the Change orders tab, or settle the difference with the owner.';
    const co = { id: 9, number: '2604-PCO-001', kind: 'pco', status: 'approved', funding: 'contract', lines: [], ticket_bill_notes: [note] };
    const html = page.coFormHtml(co);
    // the server's sentence, word for word, in a status region with words of its own
    assert.match(html, /id="co-bill-notes"[^>]*role="status"/);
    assert.match(html, /Not at the tickets' bill\./);
    assert.ok(html.includes(note));
    // before the data-write form, which a read-only user does not see
    assert.ok(html.indexOf('co-bill-notes') < html.indexOf('<form id="co-form"'));
    assert.ok(!/<div id="co-bill-notes"[^>]*data-write/.test(html));
    // the list says it too, in words
    assert.match(page.coLogHtml([{ ...co, cost_total: 400, markup_total: 200, sell_total: 600 }]), /not at the tickets' bill/);
});

test('a change order with nothing to say about the tickets shows no note', () => {
    const page = jobsContext(true).JobsPage;
    page.coLineRowHtml = () => '';
    const co = { id: 3, number: 'CO-0003', kind: 'owner', status: 'draft', funding: 'contract', lines: [], ticket_bill_notes: [] };
    assert.ok(!page.coFormHtml(co).includes('co-bill-notes'));
    assert.ok(!page.coFormHtml(null).includes('co-bill-notes'));
    assert.ok(!page.coLogHtml([{ ...co, cost_total: 0, markup_total: 0, sell_total: 0 }]).includes('tickets\' bill'));
});

test('a line name with markup in the bill note is shown as text', () => {
    const ctx = jobsContext(true);
    ctx.escapeHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    const page = ctx.JobsPage;
    page.coLineRowHtml = () => '';
    const note = '2604-PCO-001 sells for 0.00 but the tickets bill 95.00. '
        + '2604-TM-001: <img src=x onerror=alert(1)> has no cost to mark up. Settle the difference with the owner.';
    const html = page.coFormHtml({ id: 9, number: '2604-PCO-001', kind: 'pco', status: 'draft', funding: 'contract', lines: [], ticket_bill_notes: [note] });
    assert.ok(!html.includes('<img src=x'));
    assert.ok(html.includes('2604-TM-001: &lt;img src=x onerror=alert(1)&gt; has no cost to mark up'));
});
