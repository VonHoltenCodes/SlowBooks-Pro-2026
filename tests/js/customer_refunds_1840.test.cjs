// Refund on a payment, a credit memo and a customer's credit (#1840): the
// form opens on all that is left, sends one keyed request to the document's
// own route, and the refunds that stand can be voided or printed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load({ confirmed = true, fail = null } = {}) {
    const seen = { modals: [], posts: [], toasts: [], asked: [], viewed: [], problems: [] };
    const docs = {
        '/payments/5': { id: 5, customer_name: 'Test <Customer>', date: '2026-03-10', unapplied: '50.00' },
        '/payments/6': { id: 6, customer_name: 'Test Customer', date: '2026-03-10', unapplied: '0.00' },
        '/credit-memos/9': { id: 9, memo_number: 'CM-0009', customer_name: 'Test Customer', balance_remaining: 107 },
        '/accounts': [
            { id: 1, name: 'Checking', bank_kind: 'bank' },
            { id: 2, name: 'Card', bank_kind: 'credit_card' },
            { id: 3, name: 'Old Checking', bank_kind: 'bank', is_active: false },
            { id: 4, name: 'Office Supplies', bank_kind: null },
        ],
    };
    const ctx = {
        console, window: {}, document: { addEventListener() {}, querySelectorAll: () => [] },
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;'),
        accountLabel: a => a.name, todayISO: () => '2026-03-20',
        formatCurrency: n => `$${Number(n).toFixed(2)}`, formatDate: s => s,
        hint: () => '', Terms: { text: s => s },
        toast: m => seen.toasts.push(m), toastPosted: m => seen.toasts.push(m),
        askConfirm: async (m) => { seen.asked.push(m); return confirmed; },
        openModal: (title, html) => seen.modals.push([title, html]),
        App: { requestKey: () => 'key-1' },
        AmountProblem: { show: (form, err) => seen.problems.push(err.message) },
        CheckNumberWarn: { send: (send) => send(undefined) },
        PaymentsPage: { view: id => seen.viewed.push(['payment', id]) },
        CreditMemosPage: { view: id => seen.viewed.push(['credit_memo', id]) },
        API: {
            get: async url => docs[url],
            post: async (...args) => {
                seen.posts.push(args);
                if (fail) throw new Error(fail);
                return {};
            },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'customer_refunds.js'), 'utf8') + '\nthis.R = CustomerRefunds;', ctx);
    const form = {
        amount: { value: '20' }, date: { value: '2026-03-20' },
        account_id: { value: '1' }, reference: { value: ' 2001 ' },
    };
    return { R: ctx.R, seen, event: { preventDefault() {}, target: form } };
}

const plain = x => JSON.parse(JSON.stringify(x));

test('the form opens on all of the credit, with the accounts money is paid from', async () => {
    const { R, seen } = load();
    await R.show('payment', 5);
    const [title, html] = seen.modals[0];
    assert.equal(title, 'Refund Test &lt;Customer>');
    assert.match(html, /name="amount" class="money" type="number" step="any" required value="50\.00"/);
    assert.match(html, /name="date" type="date" required value="2026-03-20"/);
    assert.match(html, />Checking<.*>Card \(credit card\)</s);
    assert.doesNotMatch(html, /Old Checking|Office Supplies/);
    await R.show('credit_memo', 9);
    assert.match(seen.modals[1][1], /\$107\.00 of credit memo CM-0009/);
    assert.match(seen.modals[1][1], /value="107\.00"/);
});

test('a credit with nothing left opens no form', async () => {
    const { R, seen } = load();
    await R.show('payment', 6);
    assert.deepEqual(seen.modals, []);
    assert.deepEqual(seen.toasts, ['Nothing is left of this credit to refund']);
});

test('saving posts once to the document and shows it again', async () => {
    for (const [kind, id, url] of [['payment', 5, '/payments/5/refund'], ['credit_memo', 9, '/credit-memos/9/refund']]) {
        const { R, seen, event } = load();
        await R.show(kind, id);
        await R.save(event, kind, id);
        assert.deepEqual(plain(seen.posts), plain([[url,
            { date: '2026-03-20', amount: 20, account_id: 1, reference: '2001' }, null,
            { 'Idempotency-Key': 'key-1' }]]));
        assert.deepEqual(seen.viewed, [[kind, id]]);
    }
});

test('a refusal stays on the form', async () => {
    const { R, seen, event } = load({ fail: 'More than is left' });
    await R.show('payment', 5);
    await R.save(event, 'payment', 5);
    assert.deepEqual(seen.problems, ['More than is left']);
    assert.deepEqual(seen.viewed, []);
});

test('each refund that stands is listed; a check prints, a card payment does not', async () => {
    const { R, seen } = load();
    const doc = { id: 9, refunds: [
        { id: 70, date: '2026-03-20', account_name: 'Checking', reference: '<b>', amount: 20, printable: true },
        { id: 71, date: '2026-03-21', account_name: 'Card', reference: '', amount: 5, printable: false },
    ] };
    const html = R.listHtml('credit_memo', doc);
    assert.equal(html.match(/transaction_id=/g).length, 1);
    assert.match(html, /transaction_id=70/);
    assert.match(html, /CustomerRefunds\.void\('credit_memo', 9, 71\)/);
    assert.doesNotMatch(html, /<b>/);
    assert.equal(R.listHtml('payment', { id: 5 }), '');
    await R.void('credit_memo', 9, 70);
    await R.void('payment', 5, 71);
    assert.deepEqual(seen.posts.map(p => p[0]), ['/credit-memos/9/refunds/70/void', '/payments/5/refunds/71/void']);
});

test('answering no leaves the refund standing', async () => {
    const { R, seen } = load({ confirmed: false });
    await R.void('payment', 5, 70);
    assert.equal(seen.asked.length, 1);
    assert.deepEqual(seen.posts, []);
});
