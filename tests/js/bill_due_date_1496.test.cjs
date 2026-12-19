// A bill's Due Date box (#1496), shared with the invoice form: filled from
// the date and terms, recalculated while the person has not typed their own,
// kept once they have, and handed back to the terms when cleared or reset.
// An Edit whose stored date is not the one its terms give opens as set by
// hand. Drives the real payment_terms.js, bills.js and bill_quick_entry.js
// against a stand-in for the server's terms parser (Net N days).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '../../app/static/js', f), 'utf8');

// Net N from an ISO date, as the server's parser answers for "Net N"
function netDue(date, terms) {
    const n = Number((/Net (\d+)/.exec(terms) || [])[1] || 30);
    const d = new Date(`${date}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
}

function el(id, value = '') {
    return { id, value, dataset: {}, hidden: false, textContent: '', innerHTML: '', focused: false, focus() { this.focused = true; } };
}

// A form's Due Date box with its "how" line under it.
function dueBox(id, value = '') {
    const box = el(id, value);
    const text = el(`${id}-text`, '');
    text.textContent = 'From the terms';
    const reset = el(`${id}-reset`);
    reset.hidden = true;
    const how = el(`${id}-how`);
    how.querySelector = (sel) => (sel === '.due-how' ? text : sel === '.due-reset' ? reset : null);
    return { box, how, text, reset };
}

function context(elements, asked) {
    const ctx = {
        console,
        window: {},
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        formatDate: (d) => d,
        document: {
            addEventListener() {},
            getElementById: (id) => elements[id] || null,
            querySelector: () => null,
        },
        API: {
            get: async (url) => {
                const q = new URL(`http://x${url}`).searchParams;
                asked.push(Object.fromEntries(q));
                return { due_date: netDue(q.get('date'), q.get('terms')) };
            },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(read('payment_terms.js') + '\nthis.PaymentTerms = PaymentTerms;', ctx);
    return ctx;
}

// Enter Bill (or the bill's Edit form) with its date, terms and Due Date box.
function billForm({ date = '2026-10-01', terms = 'Net 30', due = '', billId = null } = {}) {
    const { box, how, text, reset } = dueBox('bill-due-date', due);
    const hint = el('bill-terms-hint');
    const form = {
        date: { value: date },
        terms: { value: terms },
        due_date: box,
        querySelector: (sel) => (sel === '[name="due_date"]' ? box : null),
    };
    const elements = { 'bill-due-date': box, 'bill-due-date-how': how, 'bill-terms-hint': hint };
    const asked = [];
    const ctx = context(elements, asked);
    ctx.$ = (sel) => (sel === '#bill-form' ? form : sel === '#bill-terms-hint' ? hint : null);
    ctx.$$ = () => [];
    vm.runInContext(read('bills.js') + '\nthis.BillsPage = BillsPage;', ctx);
    ctx.BillsPage._formBillId = billId;
    const refill = () => ctx.BillsPage.termsHint();
    return { B: ctx.BillsPage, PT: ctx.PaymentTerms, form, box, text, reset, hint, asked, refill };
}

const settle = () => new Promise((r) => setImmediate(r));

test('a new bill opens with the terms\' due date in the box', async () => {
    const f = billForm();
    await f.B.termsHint(true);
    assert.equal(f.box.value, '2026-10-31');
    assert.equal(f.box.dataset.byHand, undefined);
    assert.equal(f.text.textContent, 'From the terms');
    assert.equal(f.reset.hidden, true);
    // the hint under Terms still says the terms' date
    assert.match(f.hint.innerHTML, /Due 2026-10-31/);
    assert.equal(f.asked[0].document, 'bill');
});

test('untouched, it follows the date and the terms', async () => {
    const f = billForm();
    await f.B.termsHint(true);
    f.form.date.value = '2026-10-10';
    await f.B.termsHint();
    assert.equal(f.box.value, '2026-11-09');
    f.form.terms.value = 'Net 15';
    await f.B.termsHint();
    assert.equal(f.box.value, '2026-10-25');
});

test('a date typed in the box stays through a new date, terms or vendor', async () => {
    const f = billForm();
    await f.B.termsHint(true);
    f.box.value = '2026-11-14';
    f.PT.dueTyped(f.box, f.refill);
    assert.equal(f.box.dataset.byHand, '1');
    assert.equal(f.text.textContent, 'Set by hand');
    assert.equal(f.reset.hidden, false);
    f.form.terms.value = 'Net 60';
    await f.B.termsHint();
    f.form.date.value = '2026-10-05';
    await f.B.termsHint();
    assert.equal(f.box.value, '2026-11-14');
    // the hint under Terms says what the terms would give, never as a
    // second due date: the bill is due on the box's date
    assert.equal(f.hint.innerHTML, 'Terms give 2026-12-04');
    assert.doesNotMatch(f.hint.innerHTML, /Due /);
});

test('the line under Terms follows the box: set by hand it says what the terms give', async () => {
    const f = billForm();
    await f.B.termsHint(true);
    assert.equal(f.hint.innerHTML, 'Due 2026-10-31');
    // a date typed: the box's input redraws the line, with no new question
    f.box.value = '2026-11-14';
    f.PT.dueTyped(f.box, f.refill);
    f.B.drawTermsHint();
    assert.equal(f.hint.innerHTML, 'Terms give 2026-10-31');
    assert.equal(f.asked.length, 1);
    // "Use terms date": the box is the terms' again, and so is the line
    f.PT.dueReset('bill-due-date', f.refill);
    await settle();
    assert.equal(f.hint.innerHTML, 'Due 2026-10-31');
    // an Edit opening with a stored date its terms don't give
    const e = billForm({ due: '2026-11-06', billId: 7 });
    await e.B.termsHint(true);
    assert.equal(e.hint.innerHTML, 'Terms give 2026-10-31');
    assert.match(read('bills.js'), /addEventListener\('input', \(\) => BillsPage\.drawTermsHint\(\)\)/);
});

test('"Use terms date" hands the box back to the terms', async () => {
    const f = billForm({ terms: 'Net 15' });
    await f.B.termsHint(true);
    f.box.value = '2026-11-14';
    f.PT.dueTyped(f.box, f.refill);
    f.PT.dueReset('bill-due-date', f.refill);
    await settle();
    assert.equal(f.box.value, '2026-10-16');
    assert.equal(f.box.dataset.byHand, undefined);
    assert.equal(f.reset.hidden, true);
    assert.equal(f.box.focused, true);
    // and it follows them again
    f.form.date.value = '2026-10-02';
    await f.B.termsHint();
    assert.equal(f.box.value, '2026-10-17');
});

test('a cleared box goes back to the terms and is filled again', async () => {
    const f = billForm();
    await f.B.termsHint(true);
    f.box.value = '2026-11-14';
    f.PT.dueTyped(f.box, f.refill);
    f.box.value = '';
    f.PT.dueTyped(f.box, f.refill);
    await settle();
    assert.equal(f.box.value, '2026-10-31');
    assert.equal(f.box.dataset.byHand, undefined);
});

test('Edit: a stored date its terms don\'t give opens as set by hand', async () => {
    const f = billForm({ due: '2026-11-06', billId: 7 });
    await f.B.termsHint(true);
    assert.equal(f.box.value, '2026-11-06');
    assert.equal(f.box.dataset.byHand, '1');
    assert.equal(f.reset.hidden, false);
    // asked by the bill's own rule
    assert.equal(f.asked[0].bill_id, '7');
    f.form.date.value = '2026-10-03';
    await f.B.termsHint();
    assert.equal(f.box.value, '2026-11-06');
});

test('Edit: a stored date that is the terms\' own follows them', async () => {
    const f = billForm({ due: '2026-10-31', billId: 7 });
    await f.B.termsHint(true);
    assert.equal(f.box.dataset.byHand, undefined);
    f.form.date.value = '2026-10-03';
    await f.B.termsHint();
    assert.equal(f.box.value, '2026-11-02');
});

test('the box is labelled and described, and every form draws the same one', () => {
    const f = billForm();
    const html = f.PT.dueHtml('bill-due-date', '2026-10-31', 'BillsPage.termsHint()');
    assert.match(html, /<label for="bill-due-date">Due Date<\/label>/);
    assert.match(html, /<input name="due_date" id="bill-due-date" type="date" value="2026-10-31"/);
    assert.match(html, /aria-describedby="bill-due-date-how"/);
    assert.match(html, /oninput="PaymentTerms\.dueTyped\(this, \(\) => BillsPage\.termsHint\(\)\)"/);
    assert.match(html, /onclick="PaymentTerms\.dueReset\('bill-due-date', \(\) => BillsPage\.termsHint\(\)\)"/);
    assert.match(read('bills.js'), /PaymentTerms\.dueHtml\('bill-due-date', bill \? bill\.due_date : '', 'BillsPage\.termsHint\(\)'\)/);
    assert.match(read('invoices.js'), /PaymentTerms\.dueHtml\('invoice-due-date', inv\.due_date, 'InvoicesPage\._recomputeDueDate\(\)'\)/);
    assert.match(read('bill_quick_entry.js'), /PaymentTerms\.dueHtml\('bqe-due-date', '', 'BillQuickEntry\.dueFollow\(\)'\)/);
});

test('Bill Quick Entry fills the box, keeps a typed date, and saves what it holds', async () => {
    const { box, how } = dueBox('bqe-due-date');
    const form = {
        date: { value: '2026-10-01' },
        terms: { value: 'Net 30' },
        bill_number: { value: 'FL-9', trim() { return this.value; } },
        due_date: box,
        dataset: {},
        querySelector: (sel) => (sel === '[name="due_date"]' ? box : null),
    };
    const asked = [];
    const ctx = context({ 'bqe-due-date': box, 'bqe-due-date-how': how }, asked);
    const posted = [];
    ctx.API.post = async (url, body) => { posted.push({ url, body }); return { id: 1, bill_number: 'FL-9', total: 55 }; };
    ctx.$ = (sel) => (sel === '#bqe-form' ? form : sel === '#bqe-terms' ? form.terms : null);
    ctx.$$ = () => [];
    ctx.VendorQuickAdd = { NEW: '__new__', ensure: async () => 4 };
    vm.runInContext(read('bill_quick_entry.js') + '\nthis.BillQuickEntry = BillQuickEntry;', ctx);
    const B = ctx.BillQuickEntry;
    await B.dueFollow();
    assert.equal(box.value, '2026-10-31');
    // a vendor's terms move it while untouched
    B._vendors = [{ id: 4, terms: 'Net 10' }];
    ctx.PaymentTerms.choose = (sel, terms) => { sel.value = terms; };
    B.vendorSelected(4);
    await settle();
    assert.equal(box.value, '2026-10-11');
    // typed: it stays
    box.value = '2026-10-20';
    ctx.PaymentTerms.dueTyped(box, () => B.dueFollow());
    form.date.value = '2026-10-04';
    await B.dueFollow();
    assert.equal(box.value, '2026-10-20');

    // the save sends the box's date
    Object.assign(ctx, {
        AmountProblem: { rows: () => false, show() {} },
        ZeroTotal: { ask: () => true },
        TxnWarn: { ok: async () => true },
        PendingFiles: { ids: () => [], saved() {}, render() {} },
        toastPosted() {},
        toast() {},
    });
    B._lines = () => ({ lines: [{ account_id: 1, description: 'Linen', amount: 55, line_order: 0 }], missing: null });
    B.recalc = () => 55;
    B._logged = () => {};
    B._next = () => {};
    await B.save({ preventDefault() {}, target: form });
    assert.equal(posted.length, 1);
    assert.equal(posted[0].url, '/bills');
    assert.equal(posted[0].body.due_date, '2026-10-20');
    assert.equal(posted[0].body.date, '2026-10-04');
    // an emptied box sends none, and the server works it out from the terms
    box.value = '';
    await B.save({ preventDefault() {}, target: form });
    assert.equal(posted[1].body.due_date, null);
});
