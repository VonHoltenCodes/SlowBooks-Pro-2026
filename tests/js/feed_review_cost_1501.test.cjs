// The To review row's and the bank rule dialog's cost code and cost type
// (#1501): the row sends its pair with its job (none with no job), keeps it
// on the line with the row's other picks, starts from its own picks or else
// the rule's on the rule's job; the rule dialog shows the pair beside its
// Job and sends it, none with no job, nothing without the boxes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

const plain = (o) => JSON.parse(JSON.stringify(o));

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
            request: async (method, url, body) => { calls.patch.push([method, url, body]); return body; },
        },
    };
    vm.createContext(context);
    vm.runInContext(JS('banking.js') + '\nthis.BankingPage = BankingPage;', context);
    const BP = context.BankingPage;
    BP._payeeVendorId = () => null;
    return { BP, calls, context };
}

function rowEls(id, { job = '', code, type } = {}) {
    const els = {
        [`rv-job-${id}`]: { value: job },
    };
    if (code !== undefined) els[`rv-cost-code-${id}`] = { value: code, style: {} };
    if (type !== undefined) els[`rv-cost-type-${id}`] = { value: type, style: {} };
    return els;
}

test('the row sends its pair with its job', () => {
    const els = rowEls(7, { job: '4', code: '12', type: 'labor' });
    const { BP } = loadBanking(els);
    BP._reviewLines = { 7: { id: 7 } };
    const picks = BP._reviewPicks(7);
    assert.equal(picks.job_id, 4);
    assert.equal(picks.cost_code_id, 12);
    assert.equal(picks.cost_type, 'labor');
});

test('with no job the row sends no pair, whatever the boxes hold', () => {
    const els = rowEls(7, { job: '', code: '12', type: 'labor' });
    const { BP } = loadBanking(els);
    BP._reviewLines = { 7: { id: 7 } };
    const picks = BP._reviewPicks(7);
    assert.ok(!('cost_code_id' in picks));
    assert.ok(!('cost_type' in picks));
});

test('with no Cost Type box, the type the row carried stays while its code does', () => {
    const els = rowEls(7, { job: '4', code: '12' });
    const { BP } = loadBanking(els);
    BP._reviewLines = { 7: { id: 7, pick_cost_code_id: 12, pick_cost_type: 'equipment' } };
    assert.equal(BP._reviewPicks(7).cost_type, 'equipment');
    els['rv-cost-code-7'].value = '15';
    const other = BP._reviewPicks(7);
    assert.equal(other.cost_code_id, 15);
    assert.ok(!('cost_type' in other));
});

test('setPicks keeps the pair with the rest of the row, clearing what is blank', async () => {
    const els = rowEls(7, { job: '4', code: '12', type: '' });
    const { BP, calls } = loadBanking(els);
    BP._reviewLines = { 7: { id: 7 } };
    await BP.setPicks(7);
    const [method, url, body] = calls.patch[0];
    assert.equal(method, 'PATCH');
    assert.equal(url, '/banking/transactions/7');
    assert.equal(body.job_id, 4);
    assert.equal(body.cost_code_id, 12);
    assert.equal(body.cost_type, null);
    // the boxes show while the job is chosen, and hide when it is not
    assert.equal(els['rv-cost-code-7'].style.display, 'block');
    els['rv-job-7'].value = '';
    await BP.setPicks(7);
    const cleared = calls.patch[1][2];
    assert.equal(cleared.cost_code_id, null);
    assert.equal(cleared.cost_type, null);
    assert.equal(els['rv-cost-code-7'].style.display, 'none');
});

test('the row starts from its own pair, else the rule\'s on the rule\'s job', () => {
    const { BP } = loadBanking({});
    const rule = { rule_job_id: 4, rule_cost_code_id: 12, rule_cost_type: 'labor' };
    assert.deepEqual(plain(BP._rowCosts({ ...rule })), { code: 12, type: 'labor' });
    // the row's job is the rule's: the rule's pair
    assert.deepEqual(plain(BP._rowCosts({ ...rule, pick_job_id: 4 })), { code: 12, type: 'labor' });
    // another job picked: none of the rule's
    assert.deepEqual(plain(BP._rowCosts({ ...rule, pick_job_id: 9 })), { code: null, type: null });
    // its own pick wins
    assert.deepEqual(plain(BP._rowCosts({ ...rule, pick_cost_code_id: 15, pick_cost_type: null })), { code: 15, type: null });
});

test('an archived code on the row, the entry and its split lines reads by its code and name, never its id', () => {
    const { BP, context } = loadBanking({});
    BP._costsOn = () => true;
    BP._typesOn = () => false;
    // the cost code list holds the active codes only
    context.CostCodes = { _list: [{ id: 12 }], optionsHtml: () => '<option value="">—</option>' };
    context.escapeHtml = (x) => String(x ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const own = BP._reviewCostHtml({ id: 7, pick_cost_code_id: 30, pick_cost_code_name: '09-900 Paint' }, 4, '', '');
    assert.match(own, /<option value="30" selected>09-900 Paint \(archived\)<\/option>/);
    const ruled = BP._reviewCostHtml({ id: 8, rule_job_id: 4, rule_cost_code_id: 31, rule_cost_code_name: '02-200 Demo' }, 4, '', '');
    assert.match(ruled, /<option value="31" selected>02-200 Demo \(archived\)<\/option>/);
    assert.doesNotMatch(own + ruled, /Cost code 3[01]/);
    // the entry's and a split line's box: the label the Edit dialog adds
    assert.equal(BP._archivedCode('09-900 Paint'), '09-900 Paint (archived)');
    assert.equal(BP._archivedCode(null), 'Cost code (archived)');
    const src = JS('banking.js');
    assert.ok(src.includes("_setCostBox(form.cost_code_id, entry.cost_code_id, BankingPage._archivedCode((entry.cost_code_names || {})[entry.cost_code_id]))"));
    assert.ok(src.includes("_setCostBox(row.querySelector('.split-cost-code'), sp.cost_code_id, BankingPage._archivedCode((entry.cost_code_names || {})[sp.cost_code_id]))"));
    assert.doesNotMatch(src, /Cost code \$\{/);
});

// ---- the bank rule dialog ------------------------------------------------

function loadRules() {
    const calls = { modal: null, post: [], put: [] };
    const context = {
        window: {},
        console,
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        T: (s) => s,
        Terms: { isConstruction: () => true },
        hint: () => '',
        accountLabel: (a) => a.name,
        customerLabel: (c) => c.name,
        AccountQuickAdd: { picker: (html) => html, register: () => {} },
        App: { isLocked: () => true, navigate: () => {}, refresh: () => {} },
        toast: () => {},
        closeModal: () => {},
        openModal: (title, html) => { calls.modal = html; },
        document: { getElementById: () => null, querySelectorAll: () => [] },
        API: {
            get: async (url) => (url === '/jobs?include_inactive=true' ? [{ id: 4, name: 'Deck', is_active: true }] : []),
            post: async (url, body) => { calls.post.push([url, body]); return { id: 1, ...body }; },
            put: async (url, body) => { calls.put.push([url, body]); return body; },
        },
    };
    vm.createContext(context);
    vm.runInContext(JS('utils.js').match(/const CostCodes = \{[\s\S]*?\n\};\n/)[0] + '\nthis.CostCodes = CostCodes;', context);
    vm.runInContext(JS('utils.js').match(/const CostTypes = \{[\s\S]*?\n\};\n/)[0] + '\nthis.CostTypes = CostTypes;', context);
    context.CostCodes.load = async () => { context.CostCodes._list = [{ id: 12, code: '06-100', name: 'Framing labor', label: '06-100 Framing labor' }]; };
    context.CostTypes.load = async () => { context.CostTypes._list = [{ code: 'labor', name: 'Labor' }, { code: 'equipment', name: 'Equipment' }]; };
    vm.runInContext(JS('bank_rules.js') + '\nthis.BankRulesPage = BankRulesPage;', context);
    return { BR: context.BankRulesPage, ctx: context, calls };
}

test('the rule dialog shows the pair beside its Job, with the rule\'s own picked', async () => {
    const { BR, calls } = loadRules();
    await BR.showForm(null, { name: 'Sawmill', pattern: 'SAWMILL', job_id: 4, cost_code_id: 12, cost_type: 'equipment' });
    const html = calls.modal;
    assert.match(html, /<select id="bank-rule-job" name="job_id" onchange="BankRulesPage\.syncCosts\(\)">/);
    assert.match(html, /<select id="bank-rule-cost-code" name="cost_code_id"[^>]*>[\s\S]*<option value="12" selected>/);
    assert.match(html, /<select id="bank-rule-cost-type" name="cost_type">[\s\S]*<option value="equipment" selected>/);
    // after the Job box, shown since the rule has a job
    assert.ok(html.indexOf('bank-rule-job') < html.indexOf('bank-rule-cost-code'));
    assert.doesNotMatch(html, /bank-rule-cost-group" style="display:none;"/);
});

test('a rule with no job draws the pair hidden; an archived code stays a choice', async () => {
    const { BR, calls } = loadRules();
    await BR.showForm(null, { name: 'Sawmill', pattern: 'SAWMILL', job_id: '' });
    assert.match(calls.modal, /class="form-group bank-rule-cost-group" style="display:none;"/);
    await BR.showForm(null, { name: 'Old', pattern: 'OLD', job_id: 4, cost_code_id: 30, cost_code_name: '09-900 Paint' });
    assert.match(calls.modal, /<option value="30" selected>09-900 Paint \(archived\)<\/option>/);
});

test('a save sends the pair with the job, none without, nothing with no boxes', () => {
    const { BR } = loadRules();
    assert.deepEqual(plain(BR.costsData({ job_id: 4, cost_code_id: '12', cost_type: 'labor' }, {})),
        { job_id: 4, cost_code_id: 12, cost_type: 'labor' });
    assert.deepEqual(plain(BR.costsData({ job_id: null, cost_code_id: '12', cost_type: 'labor' }, {})),
        { job_id: null, cost_code_id: null, cost_type: null });
    // no Cost Code box (no cost codes): the rule keeps its own
    assert.deepEqual(plain(BR.costsData({ job_id: 4 }, { costCodeId: '12', costType: 'labor' })), { job_id: 4 });
    // no Cost Type box: the rule's type stays while its code does
    assert.equal(BR.costsData({ job_id: 4, cost_code_id: '12' }, { costCodeId: '12', costType: 'labor' }).cost_type, 'labor');
    assert.equal(BR.costsData({ job_id: 4, cost_code_id: '15' }, { costCodeId: '12', costType: 'labor' }).cost_type, null);
});

test('the dialog\'s save posts the pair', async () => {
    const { BR, ctx, calls } = loadRules();
    await BR.showForm(null, { name: 'Sawmill', pattern: 'SAWMILL', job_id: 4 });
    ctx.FormData = class {
        entries() {
            return Object.entries({
                name: 'Sawmill', pattern: 'SAWMILL', rule_type: 'contains', account_id: '', vendor_id: '',
                customer_id: '', memo: '', job_id: '4', cost_code_id: '12', cost_type: '', priority: '0', is_active: 'true',
            });
        }
    };
    await BR.save({ preventDefault() {}, target: { querySelector: () => null } }, null);
    const [url, body] = calls.post[0];
    assert.equal(url, '/bank-rules');
    assert.equal(body.job_id, 4);
    assert.equal(body.cost_code_id, 12);
    assert.equal(body.cost_type, null);
});
