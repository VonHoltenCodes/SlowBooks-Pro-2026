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
        // the form's hints (#1570): the words only, as hint.js draws them
        hint: (text) => `<span class="hint">${text}</span>`,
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

// #1570: the pending change order log on the job's screens.
test('a draft or pending change order offers Withdraw, and the log shows where it was sent', () => {
    const page = jobsContext(true).JobsPage;
    const log = page.coLogHtml([
        { id: 6, number: '1-PCO-002', kind: 'pco', status: 'pending', funding: 'contract', sent_to: 'Owner rep', sent_on: '2026-10-02', cost_total: 500, markup_total: 75, sell_total: 575 },
        { id: 7, number: '1-SCO-001', kind: 'sub', status: 'draft', funding: 'contract', cost_total: 1, markup_total: 0, sell_total: 1 },
        { id: 8, number: '1-PCO-003', kind: 'pco', status: 'withdrawn', funding: 'contract', cost_total: 1, markup_total: 0, sell_total: 1 },
    ]);
    // every row draws Withdraw in its place (#1647): live on the open one,
    // grayed with the reason where the change order rules it out
    const withdraw = id => (new RegExp(`<button[^>]*onclick="JobsPage\\.coWithdraw\\(${id}\\)"[^>]*>`).exec(log) || [''])[0];
    assert.doesNotMatch(withdraw(6), /aria-disabled/);
    assert.match(withdraw(7), /aria-disabled="true"[^>]*title="A sub change order is rejected, not withdrawn"/);
    assert.match(withdraw(8), /aria-disabled="true"[^>]*title="This change order is already withdrawn"/);
    assert.match(log, /Owner rep<div[^>]*>2026-10-02<\/div>/);
    assert.match(log, /Withdrawn/);
    assert.match(log, /<th scope="col">Sent<\/th>/);
});

test('the pending line says the count, price, cost and contract if all approved', () => {
    const page = jobsContext(true).JobsPage;
    page._job = { id: 3 };
    const line = page.pendingCoLineHtml({ count: 2, cost: 2500, price: 2775, contract_price: 2775, contract: 100000, contract_if_all_approved: 102775 });
    assert.match(line, /Pending change orders: <strong>2, \$2,775\.00<\/strong>/);
    assert.match(line, /cost estimate \$2,500\.00/);
    assert.match(line, /Contract if all approved <strong>\$102,775\.00<\/strong>/);
    assert.match(line, /#\/reports\/pending-change-order-log\?job_id=3/);
    // a job with no contract sum has no "if all approved" figure
    const none = page.pendingCoLineHtml({ count: 1, cost: 1, price: 1, contract_price: 1, contract: null, contract_if_all_approved: null });
    assert.doesNotMatch(none, /if all approved <strong>/);
    assert.equal(page.pendingCoLineHtml(null), '');
});

test('the form keeps Sent to, Sent on and Notes, each with a label', () => {
    const page = jobsContext(true).JobsPage;
    page._coCodes = []; page._coAllowances = []; page._coCommitments = [];
    const form = page.coFormHtml({ id: 2, number: '1-PCO-001', kind: 'pco', status: 'draft', funding: 'contract', sent_to: 'Architect', sent_on: '2026-10-01', notes: 'Walk-through', lines: [] });
    assert.match(form, /<label for="co-sent-to">/);
    assert.match(form, /id="co-sent-to"[^>]*value="Architect"/);
    assert.match(form, /<label for="co-sent-on">Sent on<\/label><input id="co-sent-on"[^>]*value="2026-10-01"/);
    assert.match(form, /<label for="co-notes">Notes<\/label><textarea id="co-notes"[^>]*>Walk-through<\/textarea>/);
});
