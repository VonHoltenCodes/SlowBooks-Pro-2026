// Payments and credit memos applied to an invoice open their own documents
// from the invoice view, and the invoice links on a payment and a credit
// memo open the invoice (#1653).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');
const classPickSource = require('./class_pick_source.cjs');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

const base = {
    console,
    window: {},
    document: { addEventListener() {}, getElementById: () => null },
    location: { hash: '#/invoices' },
    T: (s) => s,
    Terms: { text: (s) => s, isNonprofit: () => false },
    escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
    formatDate: (s) => s,
    formatCurrency: (n) => '$' + Number(n || 0).toFixed(2),
    statusBadge: (s) => s,
    App: { settings: { home_currency: 'USD' }, navigate() {}, refresh() {}, documentAddress() {} },
    // utils.js's helper: every optional area on
    featureOn: () => true,
};

function pageContext(extra = {}) {
    const dialogs = [];
    const context = {
        ...base,
        ...extra,
        openModal: (title, html) => dialogs.push({ title, html }),
        $: () => null,
        $$: () => [],
    };
    vm.createContext(context);
    // the class pickers the pages draw through (#1648)
    vm.runInContext(classPickSource(), context);
    return { context, dialogs };
}

test('the invoice view lists applied payments and credit memos as links', async () => {
    const invoice = {
        id: 5,
        invoice_number: '1005',
        customer_id: 7,
        customer_name: 'Acme Diner',
        status: 'partial',
        date: '2026-09-01',
        due_date: '2026-10-01',
        subtotal: '100.00',
        tax_amount: '0.00',
        total: '100.00',
        amount_paid: '70.00',
        balance_due: '30.00',
        currency: 'USD',
        lines: [],
        applied_money: [
            { kind: 'payment', id: 21, number: '4420', customer_id: 7, customer_name: 'Acme Diner', date: '2026-09-02', amount: '50.00' },
            { kind: 'credit_memo', id: 9, number: 'CM-0009', customer_id: 7, customer_name: 'Acme Diner', date: '2026-09-03', amount: '20.00' },
        ],
    };
    const f = pageContext({
        PaymentTerms: { viewHtml: () => '' },
        API: { get: async (url) => (url === '/settings' ? {} : invoice) },
    });
    vm.runInContext(read('invoices.js') + '\nthis.InvoicesPage = InvoicesPage;', f.context);
    const page = f.context.InvoicesPage;
    Object.assign(page, {
        logoOptionHtml: () => '',
        linkedPOsPanelHtml: () => '',
        attachmentsPanelHtml: () => '',
        loadAttachments: () => {},
        loadLinkedPOs: () => {},
        loadCreditNote: () => {},
    });
    await page.view(5);
    const html = f.dialogs.at(-1).html;
    assert.match(html, /href="#\/payments\/21"/);
    assert.match(html, /href="#\/credit-memos\/9"/);
    assert.match(html, /4420/);
    assert.match(html, /CM-0009/);
    assert.match(html, /\$50\.00/);
    assert.match(html, /\$20\.00/);
});

test('a payment view links its invoices and early-payment discounts', async () => {
    const payment = {
        id: 21,
        customer_id: 7,
        customer_name: 'Acme Diner',
        date: '2026-09-02',
        amount: '50.00',
        method: 'check',
        allocations: [
            { id: 1, invoice_id: 5, invoice_number: '1005', amount: '50.00' },
        ],
        discounts: [
            { invoice_id: 6, invoice_number: '1006', amount: '2.00', credit_memo_id: 9, memo_number: 'CM-0009' },
        ],
    };
    const f = pageContext({
        API: { get: async () => payment },
    });
    vm.runInContext(read('payments.js') + '\nthis.PaymentsPage = PaymentsPage;', f.context);
    await f.context.PaymentsPage.view(21);
    const html = f.dialogs.at(-1).html;
    assert.match(html, /href="#\/invoices\/5"[^>]*data-row-open/);
    assert.match(html, /href="#\/invoices\/6"[^>]*data-row-open/);
    assert.match(html, /href="#\/credit-memos\/9"/);
});

test('a credit memo view links the invoices it was applied to', async () => {
    const memo = {
        id: 9,
        memo_number: 'CM-0009',
        customer_id: 7,
        customer_name: 'Acme Diner',
        status: 'applied',
        original_invoice_id: 5,
        date: '2026-09-03',
        subtotal: '20.00',
        tax_amount: '0.00',
        total: '20.00',
        amount_applied: '20.00',
        balance_remaining: '0.00',
        lines: [],
        applied_invoices: [
            { invoice_id: 5, invoice_number: '1005', amount: '20.00' },
        ],
    };
    const f = pageContext({
        SalesLines: { rate: (v) => '$' + Number(v || 0).toFixed(2) },
        API: { get: async (url) => (url === '/credit-memos/9' ? memo : { id: 5, invoice_number: '1005' }) },
    });
    vm.runInContext(read('credit_memos.js') + '\nthis.CreditMemosPage = CreditMemosPage;', f.context);
    await f.context.CreditMemosPage.view(9);
    const html = f.dialogs.at(-1).html;
    assert.match(html, /href="#\/invoices\/5"/);
    assert.match(html, /#1005/);
    assert.match(html, /Applied to Invoices/);
});
