// A To review row a bank rule filled with a Job and a Cost Code (#1521):
// changing the row's Job to another job drops the rule's cost code and
// cost type from the boxes, so the row keeps and posts none of them; a
// code or type picked by hand stays; back on the rule's job with empty
// boxes, the rule's pair shows again.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

function loadBanking(els) {
    const calls = { patch: [] };
    const context = {
        window: {},
        console,
        setTimeout,
        T: s => s,
        Terms: { isNonprofit: () => false, isConstruction: () => true, text: s => s },
        toast: () => {},
        document: {
            querySelector: () => null,
            querySelectorAll: () => [],
            getElementById: (id) => els[id] || null,
            createElement: () => ({}),
        },
        API: {
            request: async (method, url, body) => { calls.patch.push([method, url, body]); return {}; },
        },
    };
    vm.createContext(context);
    vm.runInContext(JS('banking.js') + '\nthis.BankingPage = BankingPage;', context);
    const BP = context.BankingPage;
    BP._payeeVendorId = () => null;
    return { BP, calls };
}

// a row drawn as the rule filled it: job 4, code 12, type labor
function ruledRow({ type = true } = {}) {
    const els = {
        'rv-job-7': { value: '4' },
        'rv-cost-code-7': { value: '12', style: {} },
    };
    if (type) els['rv-cost-type-7'] = { value: 'labor', style: {} };
    const line = { id: 7, rule_job_id: 4, rule_cost_code_id: 12, rule_cost_type: 'labor' };
    return { els, line };
}

test('another job on a rule-filled row takes none of the rule\'s pair', async () => {
    const { els, line } = ruledRow();
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: line };
    els['rv-job-7'].value = '9';
    await BP.setPicks(7);
    assert.equal(els['rv-cost-code-7'].value, '');
    assert.equal(els['rv-cost-type-7'].value, '');
    const body = calls.patch[0][2];
    assert.equal(body.job_id, 9);
    assert.equal(body.cost_code_id, null);
    assert.equal(body.cost_type, null);
    // and Add sends none either
    const picks = BP._reviewPicks(7);
    assert.equal(picks.job_id, 9);
    assert.ok(!('cost_code_id' in picks));
    assert.ok(!('cost_type' in picks));
});

test('the rule\'s pair kept on the line by an earlier save is still the rule\'s', async () => {
    const { els, line } = ruledRow();
    // a memo typed earlier saved the rule's job and pair as the row's picks
    Object.assign(line, { pick_job_id: 4, pick_cost_code_id: 12, pick_cost_type: 'labor' });
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: line };
    els['rv-job-7'].value = '9';
    await BP.setPicks(7);
    assert.equal(calls.patch[0][2].cost_code_id, null);
    assert.equal(calls.patch[0][2].cost_type, null);
});

test('with no Cost Type box the rule\'s type goes with its code', async () => {
    const { els, line } = ruledRow({ type: false });
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: line };
    els['rv-job-7'].value = '9';
    await BP.setPicks(7);
    assert.equal(calls.patch[0][2].cost_code_id, null);
    assert.equal(calls.patch[0][2].cost_type, null);
});

test('a code or type picked by hand stays when the job changes', async () => {
    const { els, line } = ruledRow();
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: line };
    // the user picks another code on the rule's job, keeping the rule's type
    els['rv-cost-code-7'].value = '15';
    await BP.setPicks(7);
    els['rv-job-7'].value = '9';
    await BP.setPicks(7);
    assert.equal(els['rv-cost-code-7'].value, '15');
    // the rule's type is still the rule's: it goes
    assert.equal(els['rv-cost-type-7'].value, '');
    const body = calls.patch[1][2];
    assert.equal(body.cost_code_id, 15);
    assert.equal(body.cost_type, null);
    // a pick made on the new job stays through the next job change
    els['rv-cost-code-7'].value = '12';
    els['rv-cost-type-7'].value = 'equipment';
    await BP.setPicks(7);
    els['rv-job-7'].value = '11';
    await BP.setPicks(7);
    assert.equal(els['rv-cost-code-7'].value, '12');
    assert.equal(calls.patch[3][2].cost_code_id, 12);
    assert.equal(calls.patch[3][2].cost_type, 'equipment');
});

test('no job between the two changes still drops the rule\'s pair', async () => {
    const { els, line } = ruledRow();
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: line };
    els['rv-job-7'].value = '';
    await BP.setPicks(7);
    assert.equal(calls.patch[0][2].cost_code_id, null);
    els['rv-job-7'].value = '9';
    await BP.setPicks(7);
    assert.equal(els['rv-cost-code-7'].value, '');
    assert.equal(calls.patch[1][2].cost_code_id, null);
    assert.equal(calls.patch[1][2].cost_type, null);
});

test('back on the rule\'s job with empty boxes, the rule\'s pair shows again', async () => {
    const { els, line } = ruledRow();
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: line };
    els['rv-job-7'].value = '9';
    await BP.setPicks(7);
    els['rv-job-7'].value = '4';
    await BP.setPicks(7);
    assert.equal(els['rv-cost-code-7'].value, '12');
    assert.equal(els['rv-cost-type-7'].value, 'labor');
    assert.equal(calls.patch[1][2].cost_code_id, 12);
    assert.equal(calls.patch[1][2].cost_type, 'labor');
});

test('a row with no rule, or the same job again, is left alone', async () => {
    const els = {
        'rv-job-8': { value: '4' },
        'rv-cost-code-8': { value: '12', style: {} },
    };
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 8: { id: 8, pick_job_id: 4, pick_cost_code_id: 12 } };
    els['rv-job-8'].value = '9';
    await BP.setPicks(8);
    assert.equal(calls.patch[0][2].cost_code_id, 12);
    const { els: ruled, line } = ruledRow();
    const again = loadBanking(ruled);
    again.BP._reviewLines = { 7: line };
    await again.BP.setPicks(7);
    assert.equal(again.calls.patch[0][2].cost_code_id, 12);
    assert.equal(again.calls.patch[0][2].cost_type, 'labor');
});
