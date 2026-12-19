// A bank entry's cost code and cost type (#1501): the register's + Entry and
// Edit send them from the boxes beside the Job box, a split line from its own
// pair, nothing while the line is on no job, and what an edit carried in when
// the form has no box for it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function loadBankingPage() {
    const context = {
        window: {},
        console,
        T: s => s,
        Terms: { isNonprofit: () => false },
        classIdFromForm: () => null,
        jobIdFromForm: f => (f.job_id && f.job_id.value ? parseInt(f.job_id.value, 10) : null),
        document: {
            querySelector: () => null,
            getElementById: () => null,
            createElement: () => ({}),
        },
    };
    vm.createContext(context);
    const js = fs.readFileSync(path.join(__dirname, '../../app/static/js/banking.js'), 'utf8');
    vm.runInContext(js + '\nthis.BankingPage = BankingPage;', context);
    const BP = context.BankingPage;
    BP._payeeVendorId = () => null;
    return BP;
}

function form({ job = '', code, type, dataset = {} } = {}) {
    const f = {
        dataset,
        date: { value: '2026-09-02' },
        amount: { value: '-50.00' },
        category_account_id: { value: '7' },
        payee: { value: 'Yard Supply' },
        description: { value: '' },
        check_number: { value: '' },
        customer_id: { value: '' },
        job_id: { value: job },
    };
    if (code !== undefined) f.cost_code_id = { value: code };
    if (type !== undefined) f.cost_type = { value: type };
    return f;
}

test('a plain entry on a job sends the two boxes', () => {
    const BP = loadBankingPage();
    BP._splitLines = () => null;
    const body = BP._entryData(form({ job: '4', code: '12', type: 'labor' }), 1);
    assert.equal(body.cost_code_id, 12);
    assert.equal(body.cost_type, 'labor');
    // blank boxes send nulls, which clear an edit's
    const blank = BP._entryData(form({ job: '4', code: '', type: '' }), 1);
    assert.equal(blank.cost_code_id, null);
    assert.equal(blank.cost_type, null);
});

test('on no job the entry sends none, whatever the boxes hold', () => {
    const BP = loadBankingPage();
    BP._splitLines = () => null;
    const body = BP._entryData(form({ job: '', code: '12', type: 'labor' }), 1);
    assert.equal(body.cost_code_id, null);
    assert.equal(body.cost_type, null);
});

test('a form with no cost boxes sends nothing, so an edit keeps its own', () => {
    const BP = loadBankingPage();
    BP._splitLines = () => null;
    const body = BP._entryData(form({ job: '4', dataset: { entryId: '9', costCodeId: '12', costType: 'labor' } }), 1);
    assert.ok(!('cost_code_id' in body));
    assert.ok(!('cost_type' in body));
});

test('with no Cost Type box, the type carried in stays while the code does', () => {
    const BP = loadBankingPage();
    BP._splitLines = () => null;
    const opened = { entryId: '9', costCodeId: '12', costType: 'equipment' };
    const same = BP._entryData(form({ job: '4', code: '12', dataset: opened }), 1);
    assert.equal(same.cost_type, 'equipment');
    const other = BP._entryData(form({ job: '4', code: '15', dataset: opened }), 1);
    assert.equal(other.cost_code_id, 15);
    assert.equal(other.cost_type, null);
});

test('a split sends no entry-level pair; each line sends its own', () => {
    const BP = loadBankingPage();
    BP._splitLines = () => [{ category_account_id: 7, amount: '-50.00', cost_code_id: 12, cost_type: null }];
    const body = BP._entryData(form({ job: '4', code: '3', type: 'labor' }), 1);
    assert.ok(!('cost_code_id' in body));
    assert.equal(body.splits[0].cost_code_id, 12);
});

test('a split line: from its boxes on a job, none off one, carried with no boxes', () => {
    const BP = loadBankingPage();
    const code = { value: '12' };
    const type = { value: 'labor' };
    assert.deepEqual({ ...BP._costsFrom(code, type, {}, true) }, { cost_code_id: 12, cost_type: 'labor' });
    assert.deepEqual({ ...BP._costsFrom(code, type, {}, false) }, { cost_code_id: null, cost_type: null });
    assert.deepEqual(
        { ...BP._costsFrom(null, null, { costCodeId: '5', costType: 'material' }, true) },
        { cost_code_id: 5, cost_type: 'material' },
    );
});
