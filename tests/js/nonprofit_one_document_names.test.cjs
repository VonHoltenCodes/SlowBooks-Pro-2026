// A dialog, toast or label about one invoice names it by its own document on
// a nonprofit (a program-fee invoice is an Invoice, a flagged pledge a
// Pledge), through invoiceDocName; a business and a construction company
// read exactly as before. Drives the real terms.js, utils.js and the Apply
// Credit dialog's CreditApply; the other pages are pinned at their lines.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function context(mode) {
    const toasts = [];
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
    vm.runInContext(read('utils.js'), ctx);
    // utils.js's own toast and figures, replaced by what the test reads
    ctx.toast = (m, kind) => toasts.push([m, kind || 'ok']);
    ctx.formatCurrency = (v) => '$' + Number(v || 0).toFixed(2);
    vm.runInContext(read('credit_memos.js') + '\nthis.CreditApply = CreditApply;', ctx);
    return { ctx, toasts, name: vm.runInContext('invoiceDocName', ctx) };
}

// an Apply Credit row as the dialog draws it: data-noun is the row's document
const row = (id, value, noun, balance = '10') => ({
    value,
    dataset: { inv: String(id), label: String(id), balance, ...(noun ? { noun } : {}) },
});

test('nonprofit: each Apply Credit row is named by its own document', () => {
    const { ctx, toasts, name } = context('nonprofit');
    const T = ctx.T;
    const pledge = name({ is_pledge: true });
    const fee = name({ is_pledge: false });
    assert.equal(pledge, 'Pledge');
    assert.equal(fee, 'Invoice');
    // over its balance: the toast names that row's document
    assert.equal(ctx.CreditApply.rows([row(1001, '1', pledge), row(1002, '20', fee)], null, T('Invoice')), null);
    assert.equal(toasts.at(-1)[0], 'Invoice 1002: $20.00 is more than its $10.00 balance. Nothing was applied.');
    const rows = ctx.CreditApply.rows([row(1001, '1', pledge), row(1002, '2', fee)], null, T('Invoice'));
    // refused on the second: what went before is named as its own document
    const said = ctx.CreditApply.failed(rows[1], new Error('Amount exceeds credit balance'), [rows[0]], T('invoice'));
    assert.equal(said, 'Invoice 1002: Amount exceeds credit balance. $1.00 to pledge 1001 was applied before it; the dialog shows what remains now.');
});

for (const mode of ['business', 'construction']) {
    test(`${mode}: Apply Credit rows read as before`, () => {
        const { ctx, toasts, name } = context(mode);
        const T = ctx.T;
        const noun = name({ is_pledge: false });
        assert.equal(noun, T('Invoice'));
        assert.equal(ctx.CreditApply.rows([row(7, '20', noun)], null, T('Invoice')), null);
        assert.equal(toasts.at(-1)[0], `${T('Invoice')} 7: $20.00 is more than its $10.00 balance. Nothing was applied.`);
        const rows = ctx.CreditApply.rows([row(7, '1', noun), row(8, '2', noun)], null, T('Invoice'));
        assert.equal(
            ctx.CreditApply.failed(rows[1], new Error('No'), [rows[0]], T('invoice')),
            `${T('Invoice')} 8: No. $1.00 to ${T('invoice')} 7 was applied before it; the dialog shows what remains now.`,
        );
    });
}

test('a row with no document name of its own takes the dialog word (vendor credits)', () => {
    const { ctx } = context('nonprofit');
    const rows = ctx.CreditApply.rows([{ value: '1', dataset: { bill: '51', label: 'B-51', balance: '20' } }], null, 'Bill');
    assert.equal(rows[0].noun, 'Bill');
    assert.equal(
        ctx.CreditApply.failed({ ...rows[0], label: 'B-52' }, new Error('No'), rows, 'bill'),
        'Bill B-52: No. $1.00 to bill B-51 was applied before it; the dialog shows what remains now.',
    );
});

test('the credit memo dialog gives each row its document name', () => {
    assert.match(read('credit_memos.js'), /data-label="\$\{escapeHtml\(inv\.invoice_number\)\}" data-noun="\$\{escapeHtml\(invoiceDocName\(inv\)\)\}"/);
});

test('Take a discount, the bank feed rows, Write Off and Quick Entry name the document', () => {
    assert.match(read('payments.js'), /openModal\(`Take a discount on \$\{escapeHtml\(invoiceDocName\(inv\)\)\} #/);
    assert.match(read('banking.js'), /aria-label="Amount to apply to \$\{escapeHtml\(\(ctx\.moneyIn \? invoiceDocName\(d\) : word\)\.toLowerCase\(\)\)\}/);
    assert.match(read('reports.js'), /aria-label="Write off \$\{escapeHtml\(invoiceDocName\(r\)\.toLowerCase\(\)\)\}/);
    const app = read('app.js');
    // Quick Entry sends no is_pledge: its question names the Invoice it makes,
    // as said (round 5: without asSaid ZeroTotal reworded it to "pledge")
    assert.match(app, /ZeroTotal\.ask\(invoiceDocName\(App\.qeInvoiceData\(form\)\), App\.qeRecalc\(\)\.total, true\)/);
    assert.match(app, /ZeroTotal\.ask\(invoiceDocName\(entry\), total, true\)/);
    assert.doesNotMatch(app, /ZeroTotal\.ask\(T\('Invoice'\)/);
});

test('a Quick Entry document is an Invoice on a nonprofit and the company word elsewhere', () => {
    assert.equal(context('nonprofit').name({ customer_id: 1, lines: [] }), 'Invoice');
    for (const mode of ['business', 'construction']) {
        const { ctx, name } = context(mode);
        assert.equal(name({ customer_id: 1, lines: [] }), ctx.T('Invoice'));
    }
});
