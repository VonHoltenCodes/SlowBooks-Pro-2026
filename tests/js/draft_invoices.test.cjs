// A draft invoice's window (Save As Draft): it says it is not in the books,
// offers Post Invoice and Delete Draft, and nothing a posted invoice alone
// can have done to it. A posted one that is not marked sent reads Open.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const invoice = {
    id: 5,
    invoice_number: '1005',
    customer_name: 'Acme Diner',
    date: '2026-03-01',
    due_date: '2026-03-31',
    terms: 'Net 30',
    status: 'draft',
    currency: 'USD',
    subtotal: '190.00',
    tax_amount: '10.00',
    total: '200.00',
    amount_paid: '0.00',
    balance_due: '200.00',
    linked_purchase_orders: [],
    lines: [
        { id: 1, item_id: 11, item_code: 'FA-1', item_name: 'Faucet install', description: 'Install sink', quantity: '2', rate: '50.00', amount: '100.00' },
        { id: 2, item_id: 12, item_code: null, item_name: 'Permit & inspection', description: 'Site work', quantity: '1', rate: '90.00', amount: '90.00' },
        { id: 3, item_id: null, description: 'Miscellaneous fee', quantity: '1', rate: '0.00', amount: '0.00' },
    ],
};

function fixture(inv = invoice) {
    let shown = '';
    const calls = [];
    const context = {
        console,
        window: {},
        App: {
            settings: { home_currency: 'USD' },
            role: 'admin',
            documentAddress() {},
            refresh() {},
            navigate(to) { calls.push(['go', to]); },
        },
        API: {
            get: async (url) => {
                if (url === '/invoices/5') return inv;
                if (url === '/settings') return {};
                throw new Error(`unexpected GET ${url}`);
            },
            post: async (url, body) => { calls.push(['POST', url, body]); return { invoice_number: '1005', warnings: ['Low stock'] }; },
            del: async (url) => { calls.push(['DELETE', url]); return {}; },
        },
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false },
        escapeHtml: (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
        })[c]),
        formatDate: (s) => String(s),
        formatCurrency: (v) => '$' + (Number(v) || 0).toFixed(2),
        statusBadge: (s) => String(s),
        hint: () => '',
        featureOn: () => false,
        PaymentTerms: { viewHtml: () => '' },
        openModal: (_title, html) => { shown = html; },
        SalesLines: { sendAllowingZero: (send) => send({}), money: (v) => String(v) },
        toast: (m) => calls.push(['toast', m]),
        toastPosted: (m) => calls.push(['toast', m]),
        askConfirm: async (m) => { calls.push(['ask', m]); return true; },
        closeModal() {},
        $: () => null,
        $$: () => [],
    };
    vm.createContext(context);
    vm.runInContext(
        fs.readFileSync(path.join(__dirname, '../../app/static/js/invoices.js'), 'utf8'),
        context,
    );
    return { page: context.window.InvoicesPage, html: () => shown, calls };
}

const POSTED_ONLY = [/>Email Invoice</, />Mark Sent</, />Write Off</, />Void Invoice</];

test('a draft offers posting and deleting, and nothing for the books', async () => {
    const f = fixture();
    await f.page.view(5);
    assert.match(f.html(), /id="inv-draft-note"/);
    assert.match(f.html(), />Post Invoice</);
    assert.match(f.html(), />Delete Draft</);
    for (const not of POSTED_ONLY) assert.doesNotMatch(f.html(), not);
});

test('an open invoice keeps what a posted invoice always had', async () => {
    const f = fixture({ ...invoice, status: 'open' });
    await f.page.view(5);
    for (const has of POSTED_ONLY) assert.match(f.html(), has);
    assert.doesNotMatch(f.html(), /inv-draft-note|>Post Invoice<|>Delete Draft</);
});

test('Post Invoice posts it and shows what the posting warned of', async () => {
    const f = fixture();
    await f.page.postDraft(5);
    assert.deepEqual(f.calls, [
        ['POST', '/invoices/5/post', undefined],
        ['toast', 'Invoice #1005 posted'],
        ['toast', 'Low stock'],
    ]);
});

test('Delete Draft asks first', async () => {
    const f = fixture();
    await f.page.deleteDraft(5, '1005');
    assert.equal(f.calls[0][0], 'ask');
    assert.match(f.calls[0][1], /never in the books.*number is not used again/);
    assert.deepEqual(f.calls.slice(1).map(c => c.slice(0, 2)), [
        ['DELETE', '/invoices/5'],
        ['toast', 'Draft invoice 1005 deleted'],
        ['go', '#/invoices'],
    ]);
});
