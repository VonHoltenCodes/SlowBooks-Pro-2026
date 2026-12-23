// Editing a saved payment (#1710): the form opens with the payment's own
// Apply and Discount amounts and nothing on the customer's other open
// invoices, and saving it unchanged posts those same amounts.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const el = (props = {}) => ({ style: {}, dataset: {}, value: '', textContent: '', hidden: false, checked: false, ...props });

// The page with a payment to edit. The invoice table's inputs are read out
// of the HTML loadInvoices writes.
function page(payment, invoices) {
    const posts = [], toasts = [];
    let rows = [];
    const pick = sel => rows.filter(i => sel.includes('.' + i.cls)
        && (!/data-invoice="/.test(sel) || sel.includes(`data-invoice="${i.dataset.invoice}"`)));
    const host = el({ querySelectorAll: pick });
    Object.defineProperty(host, 'innerHTML', {
        set(html) {
            rows = [...html.matchAll(/<input class="(alloc-\w+) money" data-invoice="(\d+)"(?: data-max="([^"]*)")?/g)]
                .map(m => el({ cls: m[1], dataset: { invoice: m[2], ...(m[3] === undefined ? {} : { max: m[3] }) } }));
        },
    });
    const form = el({ insertAdjacentHTML() {}, querySelectorAll: () => [] });
    for (const name of ['customer_id', 'date', 'amount', 'method', 'check_number', 'reference', 'deposit_to_account_id', 'notes']) form[name] = el();
    form.querySelector = sel => { const m = /^\[name="(\w+)"\]$/.exec(sel); return (m && form[m[1]]) || null; };
    const byId = {
        '#payment-form': form, '#payment-invoices': host, '#payment-credits': el(),
        '#keep-credit': el(), '#keep-credit-row': el(), '#keep-credit-text': el(),
        '#alloc-status': el(), '#discount-account': el({ value: '41' }), '#discount-account-row': el({ hidden: true }),
        '[name="amount"]': form.amount, '#payment-form [name="date"]': form.date,
    };
    const $ = sel => byId[sel] || (sel.includes('.alloc-') ? pick(sel)[0] || null : null);
    const ctx = {
        window: {}, $, $$: pick,
        document: { querySelector: $, getElementById: () => null },
        location: { hash: '#/payments' },
        T: s => s, Terms: { text: s => s }, hint: () => '', escapeHtml: String,
        formatDate: s => s, formatCurrency: n => '$' + Number(n || 0).toFixed(2),
        fetchAllPages: async () => invoices.map(i => ({ ...i })),
        toast: (m, kind) => toasts.push([m, kind]), toastPosted() {}, closeModal() {},
        App: { settings: {}, requestKey: () => 'k', refresh() {} },
        AmountProblem: { show: () => false, say() {}, rows: () => false },
        TxnWarn: { ok: async () => true }, ClassWarn: { ok: async () => true },
        classIdFromForm: () => null, invoiceDocName: () => 'Invoice',
        Replace: {
            set(f, name, value) { if (f[name] && value !== null && value !== undefined) f[name].value = String(value); },
            mark(f, kind, id) { f.dataset.replaceOf = String(id); },
            suffix: f => `/${f.dataset.replaceOf}/replace`,
            replacing: () => true,
        },
        API: {
            get: async url => (url === `/payments/${payment.id}` ? payment
                : url.startsWith('/invoices/') ? { ...invoices.paid } : null),
            post: async (url, data) => { posts.push([url, JSON.parse(JSON.stringify(data))]); return { id: 9 }; },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'payment_terms.js'), 'utf8') + '\nthis.PaymentTerms = PaymentTerms;', ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'payments.js'), 'utf8') + '\nthis.page = PaymentsPage;', ctx);
    ctx.page.showForm = async () => {};
    const figures = cls => Object.fromEntries(pick('.' + cls).map(i => [i.dataset.invoice, i.value]));
    return {
        page: ctx.page, form, posts, toasts, byId,
        applied: () => figures('alloc-amount'), discounts: () => figures('alloc-discount'),
        save: () => ctx.page.save({ preventDefault() {}, target: form }),
    };
}

const inv = (id, date, balance, extra = {}) => ({
    id, invoice_number: String(1000 + id), date, due_date: date, status: 'sent',
    balance_due: balance, total: balance, ...extra,
});
const pay = (extra) => ({
    id: 7, customer_id: 3, date: '2026-09-10', amount: '100.00', unapplied: '0.00',
    is_voided: false, discounts: [], ...extra,
});

test('only the payment\'s own invoice is filled, and saving unchanged posts it', async () => {
    const invoices = [inv(1, '2026-08-01', '60.00'), inv(2, '2026-08-15', '80.00')];
    invoices.paid = inv(5, '2026-09-01', '0.00', { status: 'paid', total: '100.00' });
    const p = page(pay({ allocations: [{ invoice_id: 5, amount: '100.00' }] }), invoices);
    await p.page.replace(7);
    assert.deepEqual(p.applied(), { 1: '', 2: '', 5: '100.00' });
    assert.match(p.byId['#alloc-status'].textContent, /^Fully allocated/);
    await p.save();
    assert.deepEqual(p.toasts, []);
    assert.equal(p.posts.length, 1);
    assert.equal(p.posts[0][0], '/payments/7/replace');
    assert.deepEqual(p.posts[0][1].allocations, [{ invoice_id: 5, amount: 100 }]);
});

test('money the payment left unapplied stays a credit', async () => {
    const invoices = [inv(1, '2026-08-01', '60.00'), inv(2, '2026-08-15', '50.00')];
    const p = page(pay({ unapplied: '70.00', allocations: [{ invoice_id: 2, amount: '30.00' }] }), invoices);
    await p.page.replace(7);
    assert.deepEqual(p.applied(), { 1: '', 2: '30.00' });
    assert.equal(p.byId['#keep-credit'].checked, true);
    await p.save();
    assert.deepEqual(p.toasts, []);
    assert.deepEqual(p.posts[0][1].allocations, [{ invoice_id: 2, amount: 30 }]);
});

test('a discount the terms offer is not added, and a new date keeps the amounts', async () => {
    const terms = { discount_percent: '2.00', discount_date: '2026-09-30' };
    const invoices = [inv(1, '2026-08-01', '60.00', terms), inv(2, '2026-08-15', '20.00', { ...terms, total: '100.00' })];
    const p = page(pay({ amount: '80.00', allocations: [{ invoice_id: 2, amount: '80.00' }] }), invoices);
    await p.page.replace(7);
    const same = () => {
        assert.deepEqual(p.applied(), { 1: '', 2: '80.00' });
        assert.deepEqual(p.discounts(), { 1: '', 2: '' });
        assert.equal(p.byId['#discount-account-row'].hidden, true);
    };
    same();
    for (const day of ['2026-10-05', '2026-09-12']) {
        p.form.date.value = day;
        p.page._dateChanged();
        same();
    }
});

test('the discount the payment took is filled in with its account', async () => {
    const invoices = [inv(1, '2026-08-01', '60.00'), inv(2, '2026-08-15', '0.00', { total: '100.00' })];
    const p = page(pay({
        amount: '98.00', allocations: [{ invoice_id: 2, amount: '98.00' }], discounts: [{ invoice_id: 2, amount: '2.00' }],
    }), invoices);
    await p.page.replace(7);
    assert.deepEqual(p.applied(), { 1: '', 2: '98.00' });
    assert.deepEqual(p.discounts(), { 1: '', 2: '2.00' });
    assert.equal(p.byId['#discount-account-row'].hidden, false);
    await p.save();
    assert.deepEqual(p.toasts, []);
    assert.deepEqual(p.posts[0][1].allocations, [{ invoice_id: 2, amount: 98, discount: 2 }]);
});
