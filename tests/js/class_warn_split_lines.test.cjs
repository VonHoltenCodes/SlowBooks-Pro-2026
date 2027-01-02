// "Warn when a transaction is saved without a class" (#243) on the two
// forms that split money across classes: a split register entry and Make
// Deposits' other lines. A class on every line answers the question, as it
// does on a bill; a line with none (and none on the header) still asks.
// The pages run with utils.js's own ClassWarn, and what is counted is the
// question and what is sent.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(JS, f), 'utf8');

function classWarnSource() {
    const utils = read('utils.js');
    const start = utils.indexOf('const ClassWarn = {');
    return utils.slice(start, utils.indexOf('\n};', start) + 3);
}

// `$` and `$$` answer from `one` and `many`; the person answers `answer`
function load(file, page, { one = {}, many = {}, answer = false, setting = 'true' } = {}) {
    const asked = [];
    const sent = [];
    const context = {
        console, window: {}, location: { hash: '' },
        document: {
            addEventListener() {}, querySelector: () => null,
            getElementById: id => one[`#${id}`] || null,
        },
        App: { settings: { class_warn_blank: setting }, navigate() {} },
        ClassPick: { shown: () => true },
        Terms: { text: s => s },
        T: s => s,
        formatCurrency: n => '$' + Number(n).toFixed(2),
        TxnWarn: { ok: async () => true },
        ZeroTotal: { ask: async () => true },
        AmountProblem: { rows: () => false, show() {}, say() {} },
        CheckNumberWarn: { send: async send => send(null) },
        PendingFiles: { ids: () => [], saved() {} },
        ListView: { chosen: () => ({}) },
        Nonprofit: { fundFromRow: (r, cls) => parseInt(r.querySelector(`.${cls}-fund`).value, 10) || null },
        classIdFromForm: f => parseInt(f.class_id.value, 10) || null,
        jobIdFromForm: () => null,
        toast() {}, toastPosted() {},
        askConfirm: async message => { asked.push(message); return answer; },
        $: sel => one[sel] || null,
        $$: sel => many[sel] || [],
        API: { post: async (url, body) => { sent.push([url, body]); return { id: 1 }; } },
    };
    vm.createContext(context);
    vm.runInContext(`${classWarnSource()}\n${read(file)}\nthis.page = ${page};`, context);
    return { page: context.page, asked, sent };
}

// ── a split register entry ────────────────────────────────────────────────

function splitRow([account, amount, classId]) {
    const els = {
        '.split-cat': { value: account }, '.split-amt': { value: amount }, '.split-fund': { value: classId },
        '.split-memo': { value: '' }, '.split-fee': { checked: false },
    };
    return { dataset: {}, querySelector: sel => els[sel] || null };
}

async function saveEntry(lines, { header = '', open = true, ...o } = {}) {
    const rows = lines.map(splitRow);
    const { page, asked, sent } = load('banking.js', 'BankingPage', {
        one: { '#entry-splits': { style: { display: open ? '' : 'none' } } },
        many: { '#entry-split-rows tr': rows },
        ...o,
    });
    page.nameFromRow = () => null;
    page._payeeVendorId = () => null;
    page._costsFrom = () => ({});
    page._outsideFilter = () => null;
    page.payeeTyped = () => {};
    page._showSaved = async () => {};
    const form = {
        dataset: {}, date: { value: '2026-11-15' }, amount: { value: '1500.00' },
        category_account_id: { value: '6' }, payee: { value: '' }, description: { value: '' },
        check_number: { value: '' }, class_id: { value: header }, customer_id: { value: '' },
        querySelectorAll: sel => (sel === '#entry-split-rows tr' ? rows : []),
    };
    await page.saveEntry({ preventDefault() {}, target: form }, 1);
    return { asked, sent };
}

test('a split entry with a class on every line is saved without the question', async () => {
    const { asked, sent } = await saveEntry([['6', '1000.00', '41'], ['6', '500.00', '42']]);
    assert.deepEqual(asked, []);
    assert.deepEqual(sent.map(([url, body]) => [url, body.class_id, [...body.splits].map(s => s.class_id)]),
        [['/banking/transactions', null, [41, 42]]]);
});

test('an empty split line is not posted, so it has no class to ask for', async () => {
    const { asked, sent } = await saveEntry([['6', '1500.00', '41'], ['', '', '']]);
    assert.deepEqual([asked.length, sent.length], [0, 1]);
});

test('a split line with no class is asked about, and Cancel saves nothing', async () => {
    const lines = [['6', '1000.00', '41'], ['6', '500.00', '']];
    const no = await saveEntry(lines);
    assert.match(no.asked[0], /^No class is chosen/);
    assert.deepEqual([no.asked.length, no.sent.length], [1, 0]);
    const yes = await saveEntry(lines, { answer: true });
    assert.deepEqual([yes.asked.length, yes.sent.length], [1, 1]);
});

test('a split entry with a class on the entry, or the setting off, is not asked about', async () => {
    const lines = [['6', '1000.00', '41'], ['6', '500.00', '']];
    assert.equal((await saveEntry(lines, { header: '41' })).asked.length, 0);
    assert.equal((await saveEntry(lines, { setting: 'false' })).asked.length, 0);
});

test('a split undone is a plain entry: its hidden lines do not answer for it', async () => {
    const { asked } = await saveEntry([['6', '1500.00', '41']], { open: false });
    assert.equal(asked.length, 1);
});

// ── Make Deposits ─────────────────────────────────────────────────────────

async function makeDeposit({ lines = [], ticked = [], fee = null, header = '', ...o }) {
    const { page, asked, sent } = load('deposits.js', 'DepositsPage', {
        one: {
            '#deposit-class': { value: header }, '#deposit-bank-acct': { value: '1' },
            '#deposit-date': { value: '2026-11-15' },
        },
        ...o,
    });
    page._ctx = {};
    page._tickedRows = () => ticked;
    page._otherRows = () => lines.map(([amount, classId]) => ({ account_id: '6', amount, class_id: classId }));
    page._feeRow = () => (fee ? { amount: fee[0], class_id: fee[1] } : null);
    await page.makeDeposit();
    return { asked, sent };
}

test('a deposit whose lines and fee each have a class is saved without the question', async () => {
    const { asked, sent } = await makeDeposit({ lines: [['100.00', '41'], ['50.00', '42']], fee: ['3.00', '41'] });
    assert.deepEqual(asked, []);
    assert.equal(sent.length, 1);
    const [url, body] = sent[0];
    assert.deepEqual([url, body.class_id, [...body.other_lines].map(ln => ln.class_id), body.fee.class_id],
        ['/deposits', null, [41, 42], 41]);
});

test('a deposit line, or the fee, with no class is asked about', async () => {
    const line = await makeDeposit({ lines: [['100.00', '41'], ['50.00', '']] });
    assert.deepEqual([line.asked.length, line.sent.length], [1, 0]);
    const fee = await makeDeposit({ lines: [['100.00', '41']], fee: ['3.00', ''] });
    assert.deepEqual([fee.asked.length, fee.sent.length], [1, 0]);
});

test('a payment ticked asks for the deposit\'s class as before; a class there answers', async () => {
    const ticked = [{ id: 9, amount: '25.00' }];
    assert.equal((await makeDeposit({ ticked, lines: [['100.00', '41']] })).asked.length, 1);
    assert.equal((await makeDeposit({ ticked, header: '41' })).asked.length, 0);
});
