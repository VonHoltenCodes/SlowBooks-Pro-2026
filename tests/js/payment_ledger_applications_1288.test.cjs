// A payment applied to a journal line as well as to an invoice (#1288): the
// screens count that part, show the entry, and an edit keeps it.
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
    const notes = [];
    const form = el({ insertAdjacentHTML(at, html) { notes.push(html); }, querySelectorAll: () => [] });
    for (const name of ['customer_id', 'date', 'amount', 'method', 'check_number', 'reference', 'deposit_to_account_id', 'notes']) form[name] = el();
    form.querySelector = sel => { const m = /^\[name="(\w+)"\]$/.exec(sel); return (m && form[m[1]]) || null; };
    const byId = {
        '#payment-form': form, '#payment-invoices': host, '#payment-credits': el(),
        '#keep-credit': el(), '#keep-credit-row': el(), '#keep-credit-text': el(),
        '#alloc-status': el(), '#discount-account': el({ value: '41' }), '#discount-account-row': el({ hidden: true }),
        '[name="amount"]': form.amount, '#payment-form [name="customer_id"]': form.customer_id, '#payment-form [name="date"]': form.date,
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
        page: ctx.page, form, posts, toasts, byId, notes,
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

const onEntry = {
    transaction_line_id: 31, transaction_id: 12, date: '2026-01-10',
    reference: 'OB-1', description: 'Opening balance', amount: '20.00',
};

test('an edit counts what is on journal entries, and offers it to no invoice', async () => {
    const invoices = [inv(1, '2026-08-01', '60.00'), inv(2, '2026-08-15', '0.00', { status: 'paid', total: '80.00' })];
    const p = page(pay({ allocations: [{ invoice_id: 2, amount: '80.00' }], ledger_applications: [onEntry] }), invoices);
    await p.page.replace(7);
    assert.match(p.notes.join(''), /\$20\.00 of this payment is applied to journal entries/);
    assert.deepEqual(p.applied(), { 1: '', 2: '80.00' });
    assert.match(p.byId['#alloc-status'].textContent, /^Fully allocated/);
    await p.save();
    assert.deepEqual(p.toasts, []);
    assert.deepEqual(p.posts[0][1].allocations, [{ invoice_id: 2, amount: 80 }]);
    // left out, so the server keeps it; [] would take it off
    assert.equal('ledger_applications' in p.posts[0][1], false);
    // another customer's payment holds none of it
    p.form.customer_id.value = '4';
    assert.equal(p.page._ledgerCents(), 0);
});

// The views, drawn whole.
async function view(file, name, open, record, others = {}) {
    const dialogs = [];
    const ctx = {
        window: {}, document: { addEventListener() {}, querySelector: () => null, getElementById: () => null },
        location: { hash: '' }, $: () => null, $$: () => [],
        T: s => s, Terms: { text: s => s, isNonprofit: () => false }, hint: () => '',
        escapeHtml: String, formatDate: s => s, formatCurrency: n => '$' + Number(n || 0).toFixed(2),
        statusBadge: s => s, rowAction: label => label, featureOn: () => true,
        ClassPick: { said: () => '' }, invoiceDocName: () => 'Invoice', toast() {}, closeModal() {},
        App: { settings: {}, navigate() {}, refresh() {} },
        API: { get: async url => others[url] || (url.endsWith(`/${record.id}`) ? record : null) },
        openModal: (title, html) => dialogs.push(html),
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, file), 'utf8') + `\nthis.page = ${name};`, ctx);
    await ctx.page[open](record.id);
    assert.equal(dialogs.length, 1);
    return dialogs[0];
}

test('the payment names the entry, and says only what is left', async () => {
    const p = pay({ customer_name: 'Test Customer', unapplied: '5.00', allocations: [], ledger_applications: [onEntry] });
    const html = await view('payments.js', 'PaymentsPage', 'view', p);
    assert.match(html, /Applied to Journal Entries/);
    assert.match(html, /href="#\/journal\/12"[^>]*>OB-1</);
    assert.match(html, /\$5\.00/);
    assert.match(html, /or journal entry yet/);
    const plain = await view('payments.js', 'PaymentsPage', 'view', { ...p, ledger_applications: [] });
    assert.doesNotMatch(plain, /[Jj]ournal/);
});

test('a bill payment names the entry and is not called paid ahead', async () => {
    const p = {
        id: 7, vendor_id: 3, vendor_name: 'Test Vendor', date: '2026-09-10', amount: '100.00', method: 'check',
        is_voided: false, allocations: [{ bill_id: 5, amount: '80.00' }], ledger_applications: [onEntry],
    };
    const others = { '/bills/5': { id: 5, bill_number: 'B-5', date: '2026-08-01' } };
    const html = await view('bills.js', 'BillsPage', 'viewPayment', p, others);
    assert.match(html, /href="#\/journal\/12"[^>]*>OB-1</);
    assert.doesNotMatch(html, /paid ahead/);
    const ahead = await view('bills.js', 'BillsPage', 'viewPayment', { ...p, ledger_applications: [] }, others);
    assert.match(ahead, /\$20\.00 paid ahead/);
});
