// Returned Check on a payment (#1841): the form sends one keyed request with
// the fees that were entered, and the payment's window says it was returned
// and offers to void the return, not the payment.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const PAYMENT = {
    id: 5, customer_id: 1, customer_name: 'Test <Customer>', date: '2026-03-10', amount: '100.00',
    unapplied: '0.00', allocations: [{ invoice_id: 3, invoice_number: '1003', amount: '100.00', can_take_discount: true }],
};
const RETURNED = {
    id: 40, date: '2026-03-20', amount: '100.00', account_name: 'Checking', bank_fee: '12.00',
    fee_invoice_id: 9, fee_invoice_number: '1009',
};

function load({ payment = PAYMENT, confirmed = true, fail = null } = {}) {
    const seen = { modals: [], posts: [], toasts: [], problems: [], viewed: [] };
    const ctx = {
        console, window: {}, document: { addEventListener() {}, querySelectorAll: () => [] },
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;'),
        accountLabel: a => a.name, todayISO: () => '2026-03-20', T: s => s, $: () => null,
        formatCurrency: n => `$${Number(n).toFixed(2)}`, formatDate: s => s,
        hint: () => '', Terms: { text: s => s, isNonprofit: () => false }, ClassPick: { said: () => '' },
        toast: m => seen.toasts.push(m), toastPosted: m => seen.toasts.push(m),
        askConfirm: async () => confirmed,
        openModal: (title, html) => seen.modals.push([title, html]),
        App: { requestKey: () => 'key-1' },
        AmountProblem: { show: (form, err) => seen.problems.push(err.message) },
        API: {
            get: async url => (url === '/accounts' ? [
                { id: 1, name: 'Checking', bank_kind: 'bank', account_type: 'asset' },
                { id: 2, name: 'Card', bank_kind: 'credit_card', account_type: 'liability' },
                { id: 3, name: 'Bank Charges', account_type: 'expense' },
                { id: 4, name: 'Late Fees', account_type: 'income' },
                { id: 5, name: 'Old Charges', account_type: 'expense', is_active: false },
            ] : payment),
            post: async (...args) => {
                seen.posts.push(args);
                if (fail) throw new Error(fail);
                return { notice: 'Invoice 1009 was voided.' };
            },
        },
    };
    vm.createContext(ctx);
    const read = name => fs.readFileSync(path.join(JS, name), 'utf8');
    vm.runInContext(`${read('returned_checks.js')}\n${read('payments.js')}
        this.R = ReturnedChecks; this.P = PaymentsPage;`, ctx);
    const view = ctx.P.view;
    return { R: ctx.R, P: ctx.P, view, seen };
}

const form = (over = {}) => {
    const values = {
        date: '2026-03-20', bank_account_id: '', bank_fee: '', bank_fee_account_id: '',
        customer_fee: '', customer_fee_account_id: '', ...over,
    };
    return { preventDefault() {}, target: Object.fromEntries(Object.entries(values).map(([k, value]) => [k, { value }])) };
};
const plain = x => JSON.parse(JSON.stringify(x));

test('the form offers bank, expense and income accounts for what each is for', async () => {
    const { R, seen } = load();
    await R.show(5);
    const [title, html] = seen.modals[0];
    assert.equal(title, 'Returned Check');
    assert.match(html, /\$100\.00 payment of 2026-03-10 from Test &lt;Customer>/);
    const select = name => html.match(new RegExp(`name="${name}">(.*?)</select>`, 's'))[1];
    assert.match(select('bank_account_id'), /Checking/);
    assert.doesNotMatch(select('bank_account_id'), /Card/);
    assert.match(select('bank_fee_account_id'), /Bank Charges/);
    assert.doesNotMatch(select('bank_fee_account_id'), /Old Charges|Late Fees/);
    assert.match(select('customer_fee_account_id'), /Default income account.*Late Fees/s);
});

test('saving sends the fees that were entered, once, with the key', async () => {
    const { R, P, seen } = load();
    P.view = id => seen.viewed.push(id);
    await R.show(5);
    await R.save(form({ bank_fee: '12', bank_fee_account_id: '3', customer_fee_account_id: '4' }), 5);
    assert.deepEqual(plain(seen.posts), [['/payments/5/return', {
        date: '2026-03-20', bank_account_id: null, bank_fee: 12, bank_fee_account_id: 3,
        customer_fee: null, customer_fee_account_id: null,
    }, null, { 'Idempotency-Key': 'key-1' }]]);
    assert.deepEqual(seen.viewed, [5]);
});

test('a refusal stays on the form', async () => {
    const { R, P, seen } = load({ fail: 'This payment is still in Undeposited Funds' });
    P.view = id => seen.viewed.push(id);
    await R.save(form(), 5);
    assert.deepEqual(seen.problems, ['This payment is still in Undeposited Funds']);
    assert.deepEqual(seen.viewed, []);
});

test('a payment offers Returned Check; a returned one offers only Void Return', async () => {
    const open = load();
    await open.view.call(open.P, 5);
    assert.match(open.seen.modals[0][1], /ReturnedChecks\.show\(5\).*PaymentsPage\.void\(5/s);
    assert.match(open.seen.modals[0][1], /Take discount/);

    const back = load({ payment: { ...PAYMENT, unapplied: '20.00', returned: RETURNED } });
    await back.view.call(back.P, 5);
    const html = back.seen.modals[0][1];
    assert.match(html, /returned this payment on 2026-03-20: \$100\.00 out of Checking\. The bank charged \$12\.00/);
    assert.match(html, /#\/invoices\/9"[^>]*>#1009</);
    assert.match(html, /ReturnedChecks\.void\(5\)/);
    assert.doesNotMatch(html, /ReturnedChecks\.show|PaymentsPage\.void|Take discount|CustomerRefunds|showApplyCredit/);
});

test('voiding the return asks first and says what became of the fee', async () => {
    const no = load({ confirmed: false });
    await no.R.void(5);
    assert.deepEqual(no.seen.posts, []);
    const { R, P, seen } = load();
    P.view = id => seen.viewed.push(id);
    await R.void(5);
    assert.equal(seen.posts[0][0], '/payments/5/return/void');
    assert.deepEqual(seen.toasts, ['Return voided. Invoice 1009 was voided.']);
    assert.deepEqual(seen.viewed, [5]);
});
