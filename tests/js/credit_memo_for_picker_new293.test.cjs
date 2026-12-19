// NEW-293: the New Credit Memo form's document picker. On a nonprofit its
// list holds program-fee invoices as well as pledges, so the label names both
// ("For Pledge or Invoice", the words of the nonprofit's "New Pledge or
// Invoice") and each option names its own document. A business and a
// construction company read exactly as before. Drives the real terms.js,
// utils.js (invoiceDocName) and credit_memos.js.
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
    vm.runInContext(read('utils.js'), ctx);
    vm.runInContext(read('credit_memos.js') + '\nthis.CreditMemosPage = CreditMemosPage;', ctx);
    return ctx;
}

test('nonprofit: the picker is labeled for both kinds it lists', () => {
    const page = context('nonprofit').CreditMemosPage;
    assert.equal(page.forLabel(), 'For Pledge or Invoice');
    assert.notEqual(page.forLabel(), 'For Pledge');
});

test('nonprofit: each option names its own document', () => {
    const page = context('nonprofit').CreditMemosPage;
    assert.equal(page.optionLead({ is_pledge: true }), 'Pledge ');
    assert.equal(page.optionLead({ is_pledge: false }), 'Invoice ');
});

for (const mode of ['business', 'construction']) {
    test(`${mode}: the label and options read as before`, () => {
        const ctx = context(mode);
        assert.equal(ctx.CreditMemosPage.forLabel(), `For ${ctx.T('Invoice')}`);
        assert.equal(ctx.CreditMemosPage.forLabel(), 'For Invoice');
        assert.equal(ctx.CreditMemosPage.optionLead({ is_pledge: true }), '');
        assert.equal(ctx.CreditMemosPage.optionLead({ is_pledge: false }), '');
    });
}

test('the form draws the label and the options that way', () => {
    const memos = read('credit_memos.js');
    assert.match(memos, /<label>\$\{escapeHtml\(CreditMemosPage\.forLabel\(\)\)\}<\/label>\s*<select name="original_invoice_id"/);
    assert.doesNotMatch(memos, /<label>For \$\{T\('Invoice'\)\}<\/label>/);
    assert.match(memos, /<option value="\$\{i\.id\}">\$\{escapeHtml\(CreditMemosPage\.optionLead\(i\)\)\}#\$\{escapeHtml\(i\.invoice_number\)\}/);
});
