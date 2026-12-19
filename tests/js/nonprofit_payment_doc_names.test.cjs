// Receive Payments and the Sales Receipts window name one document by its
// own name on a nonprofit: a program-fee invoice is an Invoice, a flagged
// pledge a Pledge, a sales receipt a Donation Receipt, as each prints. A
// business and a construction company read exactly as before. Drives the
// real terms.js, utils.js, payments.js and sales_receipts.js with a small
// fake DOM.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

const FEE = { id: 5, invoice_number: '1013', is_pledge: false, is_sales_receipt: false, date: '2026-03-02', status: 'sent', balance_due: '31.00', currency: 'USD' };
const PLEDGE = { id: 6, invoice_number: '1014', is_pledge: true, is_sales_receipt: false, date: '2026-03-03', status: 'sent', balance_due: '31.00', currency: 'USD' };

function page(mode) {
    const toasts = [], modals = [];
    const dom = {};
    const ctx = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null },
        location: { hash: '#/payments' },
        App: { settings: { home_currency: 'USD' }, refresh() {}, navigate() {} },
        escapeHtml: (s) => String(s ?? ''),
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    ctx.Terms.init({ company_type: mode });
    vm.runInContext(read('utils.js'), ctx);
    // the sentence at the box (#1442) needs a DOM this probe has not got;
    // the toast it reads says the same words
    vm.runInContext('AmountProblem.say = () => {};', ctx);
    // utils.js's own page helpers, replaced by what the test reads
    ctx.toast = (m, kind) => toasts.push([m, kind || 'ok']);
    ctx.toastPosted = (m) => toasts.push([m, 'posted']);
    ctx.openModal = (title, html) => modals.push({ title, html });
    ctx.closeModal = () => {};
    ctx.formatCurrency = (v) => '$' + Number(v || 0).toFixed(2);
    ctx.formatDate = (s) => s;
    ctx.statusBadge = (s) => s;
    ctx.$ = (sel) => dom[sel] || null;
    ctx.$$ = (sel) => dom['all ' + sel] || [];
    vm.runInContext(read('payments.js') + '\nthis.PaymentsPage = PaymentsPage;', ctx);
    vm.runInContext(read('sales_receipts.js') + '\nthis.SalesReceiptsPage = SalesReceiptsPage;', ctx);
    return { ctx, toasts, modals, dom, P: ctx.PaymentsPage, T: ctx.T };
}

const input = (inv, value, extra = {}) => ({
    value,
    dataset: { invoice: String(inv.id), number: inv.invoice_number, max: inv.balance_due, ...extra },
});

// Receive Payments with one Apply amount ($999) over its document's $31.00
function overBalance(p, inv) {
    const amount = input(inv, '999');
    p.P._invoices = [inv];
    p.dom['[name="amount"]'] = { value: '999' };
    p.dom['#payment-invoices'] = { querySelectorAll: () => [amount] };
    p.dom['#alloc-status'] = { style: {}, textContent: '' };
    p.dom['all #payment-invoices .alloc-amount'] = [amount];
    return amount;
}

function statusLine(p, inv, discount) {
    overBalance(p, inv);
    if (discount) {
        p.dom[`#payment-invoices .alloc-discount[data-invoice="${inv.id}"]`] = { value: discount };
    }
    p.P._updateAllocStatus();
    return p.dom['#alloc-status'].textContent;
}

async function saveRefusal(p, inv) {
    overBalance(p, inv);
    await p.P.save({ preventDefault() {}, target: { deposit_to_account_id: { value: '' } } });
    return p.toasts.at(-1);
}

const CASES = [
    ['nonprofit', FEE, 'Invoice'],
    ['nonprofit', PLEDGE, 'Pledge'],
    ['business', FEE, 'Invoice'],
    ['construction', FEE, 'Invoice'],
];

for (const [mode, inv, word] of CASES) {
    const n = inv.invoice_number;
    test(`${mode}: Receive Payments names ${word} #${n} over its balance`, async () => {
        let p = page(mode);
        assert.equal(
            statusLine(p, inv),
            `The Apply amount for ${word.toLowerCase()} #${n} is more than its balance of $31.00. ` +
            'Apply at most the balance; money left over can be kept as a credit.',
        );
        p = page(mode);
        assert.equal(
            statusLine(p, inv, '1'),
            `The Apply amount and discount for ${word.toLowerCase()} #${n} are more than its balance of $31.00. Lower one of them.`,
        );
        p = page(mode);
        assert.deepEqual(await saveRefusal(p, inv), [
            `${word} #${n}: $999.00 is more than its $31.00 balance. Nothing was recorded.`, 'error',
        ]);
    });

    test(`${mode}: Apply Credit names ${word} #${n} in its row, its status and its refusals`, async () => {
        const p = page(mode);
        const credit = { kind: 'credit_memo', id: 1, date: '2026-03-01', number: 'CM-1', currency: 'USD', available: 50 };
        p.ctx.API = {
            get: async () => ({ customer_name: 'A Party', home_currency: 'USD', credits: [credit] }),
            post: async () => {},
        };
        p.ctx.fetchAllPages = async () => [inv];
        await p.P.showApplyCredit('credit_memo', 1, 3);
        assert.match(p.modals.at(-1).html, new RegExp(`data-number="${n}" data-noun="${word}"`));
        // the dialog's row, as drawn, over its balance
        const row = input(inv, '40', { noun: word });
        p.dom['all .credit-alloc'] = [row];
        p.dom['#credit-status'] = { style: {}, textContent: '' };
        p.P._creditStatus(5000);
        assert.equal(p.dom['#credit-status'].textContent,
            `The Apply amount for ${word.toLowerCase()} #${n} is more than its balance of $31.00.`);
        await p.P.saveApplyCredit({ preventDefault() {} }, 'credit_memo', 1, 3, false);
        assert.deepEqual(p.toasts.at(-1), [
            `${word} #${n}: $40.00 is more than its $31.00 balance. Nothing was applied.`, 'error',
        ]);
        // refused on the second row: each row named by its own document
        const other = { ...inv, id: 7, invoice_number: '1015' };
        p.dom['all .credit-alloc'] = [input(inv, '1', { noun: word }), input(other, '2', { noun: word })];
        let sent = 0;
        p.ctx.API.post = async () => { sent += 1; if (sent === 2) throw new Error('No'); };
        await p.P.saveApplyCredit({ preventDefault() {} }, 'credit_memo', 1, 3, false);
        const said = p.toasts.find(([m]) => m.includes('was applied before it'));
        assert.equal(said[0],
            `${word} #1015: No. $1.00 to ${word.toLowerCase()} #${n} was applied before it; the dialog shows what remains now.`);
    });
}

test('a nonprofit names a pledge and a program-fee invoice apart in one Apply Credit', async () => {
    const p = page('nonprofit');
    p.dom['all .credit-alloc'] = [input(PLEDGE, '1', { noun: 'Pledge' }), input(FEE, '2', { noun: 'Invoice' })];
    let sent = 0;
    p.ctx.API = { get: async () => ({ credits: [] }), post: async () => { sent += 1; if (sent === 2) throw new Error('No'); } };
    p.ctx.fetchAllPages = async () => [];
    await p.P.saveApplyCredit({ preventDefault() {} }, 'credit_memo', 1, 3, false);
    assert.equal(p.toasts[0][0],
        'Invoice #1013: No. $1.00 to pledge #1014 was applied before it; the dialog shows what remains now.');
});

test('an Apply Credit row drawn without a name takes the company word', () => {
    assert.equal(page('nonprofit').P._rowNoun({ dataset: {} }), 'Pledge');
    assert.equal(page('business').P._rowNoun({ dataset: {} }), 'Invoice');
});

// ---- the Sales Receipts window ----

async function receiptWindow(mode, status = 'paid') {
    const p = page(mode);
    const sr = {
        id: 9, invoice_number: '1021', customer_id: 3, customer_name: 'A Party', date: '2026-03-02',
        status, is_sales_receipt: true, currency: 'USD', lines: [],
        subtotal: '10', tax_amount: '0', total: '10', amount_paid: '10',
    };
    p.ctx.API = {
        get: async (url) => {
            if (url === '/invoices/9') return sr;
            throw new Error('no acknowledgment here');
        },
        post: async () => ({}),
    };
    p.ctx.fetchAllPages = async () => [];
    p.ctx.SalesLines = { money: (v) => '$' + Number(v || 0).toFixed(2), rate: (v) => String(v) };
    p.ctx.InvoicesPage = { attachmentsPanelHtml: () => '', loadAttachments() {} };
    await p.ctx.SalesReceiptsPage.view(9);
    return p.modals.at(-1);
}

test('nonprofit: the Sales Receipts window names a Donation Receipt as it prints', async () => {
    const w = await receiptWindow('nonprofit');
    assert.equal(w.title, 'Donation Receipt #1021');
    assert.match(w.html, />Void Donation Receipt<\/button>/);
    assert.doesNotMatch(w.html, />Void Receipt</);
    const p = page('nonprofit');
    assert.equal(p.ctx.SalesReceiptsPage.docName(), 'Donation Receipt');
});

for (const mode of ['business', 'construction']) {
    test(`${mode}: the Sales Receipts window reads as before`, async () => {
        const w = await receiptWindow(mode);
        assert.equal(w.title, 'Sales Receipt #1021');
        assert.match(w.html, />Void Receipt<\/button>/);
        assert.equal(page(mode).ctx.SalesReceiptsPage.docName(), 'Sales Receipt');
    });
}

test('a void receipt has no Void button on any company', async () => {
    for (const mode of ['nonprofit', 'business']) {
        assert.doesNotMatch((await receiptWindow(mode, 'void')).html, /Void (Donation )?Receipt/);
    }
});

test('a recorded receipt is toasted by the same name', () => {
    assert.match(read('sales_receipts.js'), /toastPosted\(`\$\{SalesReceiptsPage\.docName\(\)\} #\$\{result\.invoice\.invoice_number\} recorded`\)/);
});
