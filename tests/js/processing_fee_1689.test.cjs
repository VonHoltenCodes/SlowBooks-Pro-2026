// A processing fee on the two forms that take one (#1689): Make Deposits'
// Less a fee row (on a new slip, a deposit's view and its edit), and the
// fee beside the invoices in Receive payment from a bank line, which adds to
// what there is to apply. deposits.js and banking.js are each loaded alone.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');
const classPickSource = require('./class_pick_source.cjs');

const JS = path.join(__dirname, '../../app/static/js');
const read = (f) => fs.readFileSync(path.join(JS, f), 'utf8');

const ACCOUNTS = [
    { id: 1, account_number: '1000', name: 'Checking', account_type: 'asset', is_active: true, bank_kind: 'bank', balance: 0 },
    { id: 6, account_number: '4900', name: 'Other Income', account_type: 'income', is_active: true, bank_kind: null },
    { id: 7, account_number: '6210', name: 'Merchant Account Fees', account_type: 'expense', is_active: true, bank_kind: null },
    { id: 8, account_number: '6990', name: 'Old Fees', account_type: 'expense', is_active: false, bank_kind: null },
];

function deposits({ routes = {}, elements = {}, checks = [] } = {}) {
    const seen = { modal: '', posts: [], toasts: [], said: [] };
    const context = {
        console, window: {}, location: { hash: '#/deposits' },
        document: { addEventListener() {}, getElementById: id => elements[id] || null, querySelector: () => null },
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        formatCurrency: n => '$' + (Number(n) || 0).toFixed(2),
        formatDate: s => s || '', todayISO: () => '2026-12-21', T: s => s,
        Terms: { isConstruction: () => false },
        App: { settings: {}, navigate() {} },
        ClassWarn: { enabled: () => false, okValue: () => true },
        TxnWarn: { ok: async () => true },
        ZeroTotal: { ask: () => ({}) },
        AmountProblem: { rows: () => false, say: (_h, box, text) => seen.said.push([box, text]), show() {} },
        toast: t => seen.toasts.push(t), toastPosted: t => seen.toasts.push(t), closeModal() {}, askConfirm: () => true,
        openModal: (_t, html) => { seen.modal = html; },
        $: s => elements[s.slice(1)] || null,
        $$: s => s === '.dep-check' ? checks : [],
        API: {
            get: async url => {
                for (const [prefix, value] of Object.entries(routes)) if (url.startsWith(prefix)) return JSON.parse(JSON.stringify(value));
                return url.startsWith('/accounts') ? JSON.parse(JSON.stringify(ACCOUNTS)) : [];
            },
            post: async (url, body) => { seen.posts.push([url, JSON.parse(JSON.stringify(body))]); return {}; },
        },
    };
    vm.createContext(context);
    vm.runInContext(classPickSource(), context);
    vm.runInContext(read('hint.js'), context);
    // Make Deposits keeps its payments waiting, and which are ticked, in the
    // shared list of utils.js (#1908)
    const utils = read('utils.js');
    context.Store = { get: (_k, d) => d, set() {} };
    context.setTimeout = () => 0;
    vm.runInContext(utils.slice(utils.indexOf('const _listSortState = {};'), utils.indexOf('function filterRows(')), context);
    vm.runInContext(read('deposits.js') + '\nthis.DepositsPage = DepositsPage;', context);
    // the payments a test ticks: drawn as the waiting list, then ticked
    if (checks.length) {
        context.DepositsPage._pendingHtml(checks.map(c => ({
            transaction_line_id: Number(c.dataset.lineid), amount: c.dataset.amount,
            date: '2026-12-01', description: 'Payment',
        })));
        checks.filter(c => c.checked).forEach(c => context.DepositsPage._ticked.add(Number(c.dataset.lineid)));
    }
    return { page: context.DepositsPage, seen };
}

const DEPOSIT = {
    id: 9, date: '2026-12-01', account_name: 'Checking', amount: '388.00', payments: [], other_lines: [],
    payments_total: 400, other_total: 0, voided: false, reconciled: false,
    fee: { account_id: 8, account_name: 'Old Fees', memo: 'September batch', amount: 12 },
};

// The text of a piece of markup: tags are taken out until none is left, so
// text that only reads as a tag once another is gone goes too.
const textOf = (html) => { let was; let s = String(html); do { was = s; s = s.replace(/<[^>]*>/g, ''); } while (s !== was); return s; };

test('the new slip has a labeled Less a fee row, its accounts expenses only', async () => {
    const { page } = deposits();
    const html = await page.render();
    assert.match(html, /<h3[^>]*>Less a fee /);
    assert.match(html, /id="dep-fee-amount"[^>]*aria-label="Fee taken off the deposit"/);
    const select = html.match(/<select id="dep-fee-account"[\s\S]*?<\/select>/)[0];
    assert.match(select, /aria-label="Fee expense account"/);
    assert.match(select, /<option value="">Default \(Merchant Account Fees\)<\/option>/);
    assert.match(select, /6210 · Merchant Account Fees/);
    assert.doesNotMatch(select, /Other Income|Old Fees|Checking/);
    // inside the part a read-only sign-in does not get
    assert.ok(html.indexOf('id="dep-other" data-write') < html.indexOf('id="dep-fee-amount"'));
});

test('the row becomes the fee, or the sentence that says what to fix', () => {
    const { page } = deposits();
    const plain = v => JSON.parse(JSON.stringify(v));
    assert.deepEqual(plain(page.buildFee({ amount: '', account_id: '', memo: '' }, 40000)), { fee: null, cents: 0 });
    assert.deepEqual(plain(page.buildFee({ amount: '12', account_id: '7', memo: ' Batch ', class_id: '4', job_id: '' }, 40000)),
        { fee: { amount: '12.00', account_id: 7, memo: 'Batch', class_id: 4 }, cents: 1200 });
    assert.match(page.buildFee({ amount: '', account_id: '7' }, 40000).error,
        /the Fee box is empty\. Enter what the processor kept .* set the account back to Default and clear the memo/);
    assert.match(page.buildFee({ amount: '', account_id: '', memo: 'Batch' }, 40000).error, /the Fee box is empty/);
    assert.match(page.buildFee({ amount: '400' }, 40000).error, /nothing would reach the bank/);
});

test('emptying the Fee box of a saved fee takes the fee off (2.33.2 gate, W1-2)', () => {
    const { page } = deposits();
    const plain = v => JSON.parse(JSON.stringify(v));
    // a deposit saved with Default comes back with the account the server
    // found for it, so the edit form has it selected
    const saved = { amount: '7.50', account_id: 7, account_name: 'Merchant Account Fees', memo: null };
    assert.deepEqual(plain(page.buildFee({ amount: '', account_id: '7', memo: '' }, 25000, saved)), { fee: null, cents: 0 });
    assert.deepEqual(plain(page.buildFee({ amount: '0', account_id: '7', memo: '' }, 25000, saved)), { fee: null, cents: 0 });
    // with its memo as saved, too
    assert.deepEqual(plain(page.buildFee({ amount: '', account_id: '7', memo: ' Batch 12 ' }, 25000,
        { ...saved, memo: 'Batch 12' })), { fee: null, cents: 0 });
    // an account or memo changed with the box left empty is a fee half entered
    assert.match(page.buildFee({ amount: '', account_id: '9', memo: '' }, 25000, saved).error, /the Fee box is empty/);
    assert.match(page.buildFee({ amount: '', account_id: '7', memo: 'New' }, 25000, saved).error, /the Fee box is empty/);
    // a new slip has no saved fee: an account with no amount is still refused
    assert.match(page.buildFee({ amount: '', account_id: '7', memo: '' }, 25000).error, /the Fee box is empty/);
    assert.match(page.buildFee({ amount: '', account_id: '7', memo: '' }, 25000, null).error, /the Fee box is empty/);
    // the amount put back is the fee again
    assert.deepEqual(plain(page.buildFee({ amount: '7.5', account_id: '7', memo: '' }, 25000, saved)),
        { fee: { amount: '7.50', account_id: 7 }, cents: 750 });
});

test('the edit form remembers the fee it opened with and hands it to the save', () => {
    const src = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'static', 'js', 'deposits.js'), 'utf8');
    assert.match(src, /DepositsPage\._editFee = d\.fee \|\| null;/);
    const save = src.slice(src.indexOf('async saveEdit('));
    assert.match(save.slice(0, save.indexOf('API.put(')), /buildFee\(DepositsPage\._feeRow\('dep-edit-fee'\),[\s\S]*?DepositsPage\._editFee\)/);
});

test('the total takes the fee off, and says nothing of one when there is none', () => {
    const { page } = deposits();
    assert.equal(page._totalText(40000, 2, 0, 1200), 'Selected: $400.00 (2 items) · Less fee: $12.00 · Deposit total: $388.00');
    assert.equal(page._totalText(40000, 2, 0), 'Selected: $400.00 (2 items) · Deposit total: $400.00');
});

const el = (value) => ({ value });
const ticked = [{ checked: true, dataset: { lineid: '5', amount: '400.00' } }];

test('Make Deposit sends the net total and the fee', async () => {
    const elements = { 'deposit-bank-acct': el('1'), 'deposit-date': el('2026-12-21'), 'dep-fee-amount': el('12') };
    const { page, seen } = deposits({ elements, checks: ticked });
    await page.makeDeposit();
    const [url, body] = seen.posts[0];
    assert.equal(url, '/deposits');
    assert.equal(body.total, 388);
    assert.deepEqual(body.fee, { amount: '12.00' });
    assert.ok(seen.toasts.includes('Deposited $388.00'));
});

test('with no fee the request is as it was; a fee over the deposit is said at its box', async () => {
    const elements = { 'deposit-bank-acct': el('1'), 'deposit-date': el('2026-12-21'), 'dep-fee-amount': el('') };
    const a = deposits({ elements, checks: ticked });
    await a.page.makeDeposit();
    assert.equal(a.seen.posts[0][1].total, 400);
    assert.ok(!('fee' in a.seen.posts[0][1]));
    const b = deposits({ elements: { ...elements, 'dep-fee-amount': el('400'), 'dep-other': {} }, checks: ticked });
    await b.page.makeDeposit();
    assert.equal(b.seen.posts.length, 0);
    assert.equal(b.seen.said[0][0].value, '400');
});

test("the deposit's view says the fee, its account and the net", async () => {
    const { page, seen } = deposits({ routes: { '/deposits/9': DEPOSIT } });
    await page.view(9);
    const line = textOf(seen.modal.match(/<p id="deposit-fee"[\s\S]*?<\/p>/)[0]);
    assert.equal(line, 'Less a fee: $12.00 to Old Fees September batch, so $400.00 came to $388.00 at the bank.');
});

test('the edit fills the fee in, keeps its inactive account, and locks it when reconciled', async () => {
    const { page, seen } = deposits({ routes: { '/deposits/9': DEPOSIT } });
    await page.editDeposit(9);
    assert.match(seen.modal, /id="dep-edit-fee-amount"[^>]*value="12.00"/);
    assert.match(seen.modal, /<option value="8" selected>Old Fees/);
    const r = deposits({ routes: { '/deposits/9': { ...DEPOSIT, reconciled: true } } });
    await r.page.editDeposit(9);
    for (const part of ['account', 'memo', 'amount']) {
        assert.match(r.seen.modal, new RegExp(`id="dep-edit-fee-${part}"[^>]* disabled`), part);
    }
});

function banking(ctx, fee, boxes) {
    const elements = { 'feed-pay-fee': el(fee), 'feed-pay-sum': {} };
    const context = {
        window: {}, console, T: s => s,
        document: { getElementById: id => elements[id] || null, querySelectorAll: () => boxes, addEventListener() {} },
        escapeHtml: s => String(s), formatCurrency: n => '$' + Number(n).toFixed(2),
        AccountQuickAdd: { picker: h => h, register() {} },
        sessionStorage: { getItem: () => null, setItem() {} },
    };
    vm.createContext(context);
    vm.runInContext(read('hint.js'), context);
    vm.runInContext(read('banking.js') + '\nthis.BankingPage = BankingPage;', context);
    context.BankingPage._feedPayCtx = ctx;
    return { page: context.BankingPage, elements };
}

const box = (doc, value) => ({ dataset: { doc: String(doc), due: '100.00' }, value });
const LINE = () => ({ lineId: 7, amount: 97, moneyIn: true, docs: [{ id: 21, balance_due: '100.00' }] });

test('a fee typed fills the invoice to its full amount, and the sum says how', () => {
    const boxes = [box(21, '97.00')];
    const { page, elements } = banking(LINE(), '3', boxes);
    page.feedPayFeeChanged();
    assert.equal(boxes[0].value, '100.00');
    assert.equal(elements['feed-pay-sum'].textContent, "Applying $100.00: this line's $97.00 plus the $3.00 fee.");
});

test('an amount the person typed is left alone when the fee changes', () => {
    const boxes = [box(21, '50.00')];
    const { page, elements } = banking(LINE(), '3', boxes);
    page.feedPayTyped();
    page.feedPayFeeChanged();
    assert.equal(boxes[0].value, '50.00');
    assert.match(elements['feed-pay-sum'].textContent, /the \$50\.00 left over stays a credit on the customer/);
    boxes[0].value = '101';
    page._feedPaySum();
    assert.match(elements['feed-pay-sum'].textContent, /more than this line's \$97\.00 plus the \$3\.00 fee, \$100\.00\. Lower an amount\./);
});

test('with no fee the sum reads as it did', () => {
    const { page, elements } = banking(LINE(), '', [box(21, '97.00')]);
    page._feedPaySum();
    assert.equal(elements['feed-pay-sum'].textContent, "Applying all of this line's $97.00.");
});
