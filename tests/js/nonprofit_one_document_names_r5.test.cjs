// Round 5 of the 2.32.2 gate: the questions that name the one document being
// saved or converted read its own name on a nonprofit (a Quick Entry or an
// estimate's conversion makes a program-fee Invoice; a sales receipt is a
// Donation Receipt), and a credit memo's Edit form names its original
// invoice as it prints. A business and a construction company read exactly
// as before. Drives the real terms.js and utils.js (ZeroTotal,
// invoiceDocName); the pages are pinned at their lines.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function context(mode) {
    const ctx = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null },
        App: { settings: {} },
        escapeHtml: (s) => String(s ?? ''),
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    ctx.Terms.init({ company_type: mode });
    vm.runInContext(read('utils.js') + '\nthis.ZeroTotal = ZeroTotal;', ctx);
    return {
        ctx,
        name: vm.runInContext('invoiceDocName', ctx),
        // the sales receipt page's own name for its document (sales_receipts.js)
        receiptName: () => (ctx.Terms.isNonprofit() ? 'Donation Receipt' : ctx.T('Sales Receipt')),
    };
}

test('nonprofit: Quick Entry and an estimate conversion ask about the Invoice they make', () => {
    const { ctx, name } = context('nonprofit');
    // as the pages now call it: the document's own name, said as it is
    assert.equal(ctx.ZeroTotal.question(name({ customer_id: 1, lines: [] }), true), 'This invoice adds up to $0.00. Save it anyway?');
    // the old call reworded it: the reason for the change
    assert.equal(ctx.ZeroTotal.question(name({}), false), 'This pledge adds up to $0.00. Save it anyway?');
    // the credit limit's noun for an estimate conversion
    assert.equal(name({}).toLowerCase(), 'invoice');
});

test('nonprofit: a sales receipt\'s $0.00 question names the donation receipt', () => {
    const { ctx, receiptName } = context('nonprofit');
    assert.equal(ctx.ZeroTotal.question(receiptName(), ctx.Terms.isNonprofit()), 'This donation receipt adds up to $0.00. Save it anyway?');
});

for (const mode of ['business', 'construction']) {
    test(`${mode}: the same questions read as before`, () => {
        const { ctx, name, receiptName } = context(mode);
        const T = ctx.T;
        // Quick Entry: before, ZeroTotal.ask(invoiceDocName(..)) without asSaid
        assert.equal(
            ctx.ZeroTotal.question(name({ customer_id: 1 }), true),
            ctx.ZeroTotal.question(name({ customer_id: 1 })),
        );
        assert.equal(ctx.ZeroTotal.question(name({}), true), 'This invoice adds up to $0.00. Save it anyway?');
        // a sales receipt: before, ZeroTotal.ask(T('Sales Receipt'))
        assert.equal(
            ctx.ZeroTotal.question(receiptName(), ctx.Terms.isNonprofit()),
            ctx.ZeroTotal.question(T('Sales Receipt')),
        );
        assert.equal(ctx.ZeroTotal.question(receiptName(), false), 'This sales receipt adds up to $0.00. Save it anyway?');
        // an estimate conversion's credit-limit noun: before, T('invoice')
        assert.equal(name({}).toLowerCase(), T('invoice'));
        // a credit memo's Edit fallback option: before, T('Invoice')
        assert.equal(T('Invoice'), 'Invoice');
    });
}

test('the pages call them that way', () => {
    const app = read('app.js');
    assert.match(app, /ZeroTotal\.ask\(invoiceDocName\(App\.qeInvoiceData\(form\)\), App\.qeRecalc\(\)\.total, true\)/);
    assert.match(app, /ZeroTotal\.ask\(invoiceDocName\(entry\), total, true\)/);
    assert.match(
        read('estimates.js'),
        /InvoicesPage\.creditLimitOk\(customer, parseFloat\(est\.total\) \|\| 0, null, invoiceDocName\(\{\}\)\.toLowerCase\(\)\)/,
    );
    const receipts = read('sales_receipts.js');
    assert.match(receipts, /ZeroTotal\.ask\(SalesReceiptsPage\.docName\(\), SalesReceiptsPage\.recalc\(\)\.total, Terms\.isNonprofit\(\)\)/);
    assert.doesNotMatch(receipts, /ZeroTotal\.ask\(T\('Sales Receipt'\)/);
    // the credit memo's Edit form: the original invoice no longer open is
    // named by invoiceDocName on a nonprofit, T('Invoice') elsewhere
    const memos = read('credit_memos.js');
    assert.match(memos, /let label = T\('Invoice'\);\s*if \(Terms\.isNonprofit\(\)\) \{\s*try \{ label = invoiceDocName\(await API\.get\(`\/invoices\/\$\{cm\.original_invoice_id\}`\)\); \}/);
    assert.match(memos, /<option value="\$\{Number\(cm\.original_invoice_id\)\}">\$\{escapeHtml\(label\)\} #\$\{Number\(cm\.original_invoice_id\)\}<\/option>/);
    assert.doesNotMatch(memos, /\$\{T\('Invoice'\)\} #\$\{Number\(cm\.original_invoice_id\)\}/);
});

test('nonprofit: the credit memo\'s Edit fallback names a program-fee invoice Invoice', () => {
    const { name } = context('nonprofit');
    assert.equal(name({ is_pledge: false }), 'Invoice');
    assert.equal(name({ is_pledge: true }), 'Pledge');
    assert.equal(name({ is_sales_receipt: true }), 'Donation Receipt');
});
