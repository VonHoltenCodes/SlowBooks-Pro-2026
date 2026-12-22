// Sales Tax Rate and the Sales tax exempt switch (#1649): the document forms
// call the rate "Sales Tax Rate (%)", and the rate box is grayed out (disabled)
// while the sale is exempt, coming back when it is taxed again.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (f) => fs.readFileSync(path.join(JS, f), 'utf8');

function loadTaxExempt() {
    const utils = read('utils.js');
    const src = utils.slice(utils.indexOf('const TaxExempt = {'), utils.indexOf('window.TaxExempt = TaxExempt;'));
    const ctx = {};
    vm.createContext(ctx);
    vm.runInContext(src + '\nthis.TaxExempt = TaxExempt;', ctx);
    return ctx.TaxExempt;
}

const box = (checked) => ({ checked, disabled: false, dataset: {}, title: '' });

function tbodyOf(boxes) {
    return { querySelectorAll: (sel) => (sel === '.line-taxable' ? boxes : []) };
}

function formOf({ on = false, customerTaxable = true } = {}) {
    const sw = { checked: on, disabled: false, dataset: {}, title: '' };
    const rate = { value: '8.875', disabled: false, title: '' };
    const customer = { id: 1, name: 'Shop', is_taxable: customerTaxable };
    const form = {
        sw,
        rate,
        customer,
        querySelector: (sel) => (sel === '[name="tax_exempt"]' ? sw : sel === '[name="tax_rate"]' ? rate : null),
    };
    return form;
}

const customers = [{ id: 1, name: 'Shop', is_taxable: true }, { id: 2, name: 'County', is_taxable: false }];

test('the Sales Tax Rate box is grayed out while Sales tax exempt is checked', () => {
    const TaxExempt = loadTaxExempt();
    const boxes = [box(true)];
    const form = formOf({ on: true });
    assert.equal(TaxExempt.enforce(customers, 1, tbodyOf(boxes), form), true);
    assert.equal(form.rate.disabled, true);
    assert.match(form.rate.title, /exempt/);
    assert.equal(form.rate.value, '8.875');
    form.sw.checked = false;
    assert.equal(TaxExempt.enforce(customers, 1, tbodyOf(boxes), form), false);
    assert.equal(form.rate.disabled, false);
    assert.equal(form.rate.title, '');
});

test('a non-taxable customer also grays the rate, and a taxable one brings it back', () => {
    const TaxExempt = loadTaxExempt();
    const boxes = [box(true)];
    const form = formOf({ on: false });
    TaxExempt.enforce(customers, 2, tbodyOf(boxes), form);
    assert.equal(form.rate.disabled, true);
    TaxExempt.enforce(customers, 1, tbodyOf(boxes), form);
    assert.equal(form.rate.disabled, false);
});

test('every document form labels the box Sales Tax Rate (%)', () => {
    for (const file of [
        'invoices.js',
        'estimates.js',
        'sales_receipts.js',
        'credit_memos.js',
        'recurring.js',
        'app.js',
        'purchase_orders.js',
        'vendor_credits.js',
    ]) {
        const src = read(file);
        assert.match(src, /Sales Tax Rate \(%\)/, file);
        assert.doesNotMatch(src, /<label[^>]*>\s*(?:Default )?Tax Rate \(%\)<\/label>/, file);
    }
    assert.match(read('settings.js'), /Default Sales Tax Rate \(%\)/);
});

test('the forms with a Sales tax exempt switch pass their form to enforce', () => {
    for (const file of ['invoices.js', 'estimates.js', 'sales_receipts.js']) {
        assert.match(read(file), /TaxExempt\.enforce\([^\n]*\$\(['"]#[a-z-]+-form['"]\)\)/, file);
    }
});
