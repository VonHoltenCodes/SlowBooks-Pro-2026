// Editing a saved payment or bill payment (#1710): the Class box opens on
// the class the payment was saved with and keeps it. It follows the
// documents applied only on a new payment (#686), so before this an edit
// saved with nothing changed could give the payment another class.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = name => fs.readFileSync(path.join(JS, name), 'utf8');

function paymentClass() {
    const utils = read('utils.js');
    const start = utils.indexOf('const PaymentClass = {');
    const end = utils.indexOf('\n};', start) + 3;
    assert.ok(start > 0 && end > start);
    const ctx = { ClassWarn: { enabled: () => false } };
    vm.createContext(ctx);
    vm.runInContext(utils.slice(start, end) + '\nthis.PaymentClass = PaymentClass;', ctx);
    ctx.PaymentClass._classes = [{ id: 1, is_system_default: true }, { id: 2 }, { id: 3 }];
    return ctx.PaymentClass;
}
const select = (...values) => ({ tagName: 'SELECT', dataset: {}, value: '', options: values.map(value => ({ value })) });

test('the saved class is put in the box, and the documents applied no longer move it', () => {
    const P = paymentClass();
    const box = select('', '1', '2', '3');
    P.keep(box, 3);
    assert.equal(box.value, '3');
    P.follow(box, [2]);
    assert.equal(box.value, '3');
    P.follow(box, [1, 2]);
    assert.equal(box.value, '3');
});

test('a payment saved with no class stays with none', () => {
    const P = paymentClass();
    const box = select('', '1', '2');
    P.follow(box, [2]);
    assert.equal(box.value, '2');
    P.keep(box, null);
    assert.equal(box.value, '');
    P.follow(box, [2]);
    assert.equal(box.value, '');
});

test('a class the list does not offer leaves the box following, as before', () => {
    const P = paymentClass();
    const box = select('', '1', '2');
    P.keep(box, 9);
    assert.equal(box.dataset.edited, undefined);
    P.follow(box, [2]);
    assert.equal(box.value, '2');
    // Classes turned off draws no select (#1648): nothing to keep
    const hidden = { tagName: 'INPUT', dataset: {}, value: '' };
    P.keep(hidden, 2);
    assert.deepEqual(hidden, { tagName: 'INPUT', dataset: {}, value: '' });
    P.keep(null, 2);
});

// Each edit form gives the box its class before its rows are filled in,
// which is when the box would follow them.
test('both edit forms keep the class before their rows are filled', () => {
    const pay = read('payments.js');
    const body = pay.slice(pay.indexOf('async replace(id) {'), pay.indexOf('_giveBack: null,'));
    const kept = body.indexOf("PaymentClass.keep(document.getElementById('payment-class'), p.class_id)");
    assert.ok(kept > 0 && kept < body.indexOf('await PaymentsPage.loadInvoices(p.customer_id)'));
    const bills = read('bills.js');
    const edit = bills.slice(bills.indexOf('async replacePayment(id) {'), bills.indexOf('async showPayForm('));
    const keptBill = edit.indexOf("PaymentClass.keep(document.getElementById('pay-class'), p.class_id)");
    assert.ok(keptBill > 0 && keptBill < edit.indexOf('.pay-check[data-bill='));
    assert.ok(keptBill > edit.indexOf('await BillsPage.showPayForm(p.vendor_id)'));
});
