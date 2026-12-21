// #1646: the invoice detail window names the item sold on each line, in a
// first column before Description, so a line can be told apart from its
// description alone.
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
    status: 'sent',
    currency: 'USD',
    subtotal: '190.00',
    tax_amount: '10.00',
    total: '200.00',
    amount_paid: '0.00',
    balance_due: '0.00',
    linked_purchase_orders: [],
    lines: [
        { id: 1, item_id: 11, description: 'Install sink', quantity: '2', rate: '50.00', amount: '100.00' },
        { id: 2, item_id: 12, description: 'Site work', quantity: '1', rate: '90.00', amount: '90.00' },
        { id: 3, item_id: null, description: 'Miscellaneous fee', quantity: '1', rate: '0.00', amount: '0.00' },
    ],
};

const items = [
    { id: 11, code: 'FA-1', name: 'Faucet install' },
    { id: 12, name: 'Permit & inspection' },
];

function fixture(inv = invoice) {
    let shown = '';
    const context = {
        console,
        window: {},
        App: {
            settings: { home_currency: 'USD' },
            role: 'admin',
            documentAddress() {},
            refresh() {},
        },
        API: {
            get: async (url) => {
                if (url === '/invoices/5') return inv;
                if (url === '/settings') return {};
                if (url === '/items?active_only=true') return items;
                throw new Error(`unexpected GET ${url}`);
            },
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
        $: () => null,
        $$: () => [],
    };
    vm.createContext(context);
    vm.runInContext(
        fs.readFileSync(path.join(__dirname, '../../app/static/js/invoices.js'), 'utf8'),
        context,
    );
    return { page: context.window.InvoicesPage, html: () => shown };
}

const cells = (html) => {
    const body = html.match(/<tbody>([\s\S]*?)<\/tbody>/)[1];
    return [...body.matchAll(/<tr>([\s\S]*?)<\/tr>/g)].map((row) =>
        [...row[1].matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map((cell) => cell[1]));
};

test('invoice detail puts Item first and names each line item', async () => {
    const f = fixture();
    await f.page.view(5);
    const html = f.html();
    const head = html.match(/<thead><tr>([\s\S]*?)<\/tr><\/thead>/)[1];
    assert.match(
        head,
        /^<th scope="col">Item<\/th><th scope="col">Description<\/th><th scope="col" class="amount">Qty<\/th><th scope="col" class="amount">Rate<\/th><th scope="col" class="amount">Amount<\/th>$/,
    );
    const rows = cells(html);
    assert.deepEqual(rows.map((row) => row.slice(0, 2)), [
        ['FA-1 — Faucet install', 'Install sink'],
        ['Permit &amp; inspection', 'Site work'],
        ['', 'Miscellaneous fee'],
    ]);
    assert.equal(rows.every((row) => row.length === 5), true);
});

test('a pay application invoice with no lines keeps the columns aligned', async () => {
    const inv = {
        ...invoice,
        lines: [],
        retainage_lines: [{ description: 'Retainage release', amount: '500.00' }],
        subtotal: '0.00',
        total: '0.00',
        balance_due: '0.00',
    };
    const f = fixture(inv);
    await f.page.view(5);
    const rows = cells(f.html());
    assert.deepEqual(rows, [['', 'Retainage release', '1', '$500.00', '$500.00']]);
});
