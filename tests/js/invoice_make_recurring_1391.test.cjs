// #1391: an invoice's view opens the recurring invoice form filled in from
// that invoice. Nothing is sent until Save. Drives the real invoices.js,
// recurring.js, item_quick_add.js and payment_terms.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

const invoice = {
    id: 5, customer_id: 3, date: '2026-12-31', terms: 'Net 15', payment_term_id: 2, tax_rate: 0.0825,
    notes: 'Thank you', class_id: 4, job_id: 9, no_online_payment: true, currency: 'USD', status: 'sent',
    lines: [
        { item_id: 11, description: 'Lawn care', quantity: '2', rate: '50.00', is_taxable: false },
        { item_id: null, description: 'Loyalty discount', quantity: '1', rate: '-10.00', is_taxable: true },
    ],
};

function fixture(inv = invoice) {
    const seen = { html: '', title: '', sent: [], asked: {} };
    const answers = {
        '/invoices/5': inv,
        '/customers?active_only=true&tree=1': [{ id: 3, name: 'Acme Diner', terms: 'Net 60' }],
        '/items?active_only=true': [{ id: 11, name: 'Lawn' }],
        '/settings': { default_terms: 'Net 30', default_tax_rate: '5' },
        '/payment-terms': [{ id: 1, name: 'Net 30' }, { id: 2, name: 'Net 15' }],
    };
    const ctx = {
        console, window: {}, location: { hash: '#/invoices/5' },
        document: { getElementById: () => null, querySelector: () => null },
        App: { settings: { home_currency: 'USD' }, role: 'admin', navigate() {} },
        API: {
            get: async (url) => {
                const key = url.split('?')[0] === '/payment-terms' ? '/payment-terms' : url;
                if (!(key in answers)) throw new Error('unexpected ' + url);
                return JSON.parse(JSON.stringify(answers[key]));
            },
            post: async (url, body) => { seen.sent.push([url, body]); return {}; },
        },
        T: (s) => s, Terms: { text: (s) => s, isNonprofit: () => false },
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        customerLabel: (c) => c.name,
        todayISO: () => '2026-12-26',
        toast: (m) => { seen.toast = m; },
        openModal: (title, html) => { seen.title = title; seen.html = html; },
        closeModal() {},
        classFormGroupHtml: async (id) => { seen.asked.class_id = id; return ''; },
        jobFormGroupHtml: async (id, select) => { seen.asked.job = [id, select]; return '<select name="job_id"></select>'; },
        noOnlinePaymentGroupHtml: (on) => { seen.asked.offline = on; return ''; },
        classIdFromForm: () => 4,
        jobIdFromForm: (form) => Number(form.job_id.value) || null,
        ZeroTotal: { ask: async () => true },
        ClassWarn: { ok: async () => true },
        TaxExempt: { enforce() {} },
        TaxDefault: { checked: (l) => (l && l.is_taxable === false ? '' : 'checked') },
        $: () => null, $$: () => [],
    };
    vm.createContext(ctx);
    for (const [file, name] of [['payment_terms.js', 'PaymentTerms'], ['item_quick_add.js', 'ItemQuickAdd'], ['invoices.js', 'InvoicesPage'], ['recurring.js', 'RecurringPage']]) {
        vm.runInContext(read(file) + `\nthis.${name} = ${name};`, ctx);
    }
    ctx.RecurringPage.recalc = () => ({ total: 100 });
    return { ctx, seen };
}

test('the form opens filled in from the invoice, and nothing is sent', async () => {
    const { ctx, seen } = fixture();
    await ctx.InvoicesPage.makeRecurring(5);
    assert.equal(seen.toast, undefined);
    assert.equal(seen.title, 'New Recurring Invoice');
    assert.match(seen.html, /<option value="3" selected>Acme Diner/);
    // the invoice's terms, tied to the list, not the customer's or the company's
    assert.match(seen.html, /<option value="Net 15" selected data-term-id="2">/);
    assert.match(seen.html, /name="tax_rate"[^>]*value="8.25"/);
    assert.match(seen.html, />Thank you<\/textarea>/);
    assert.match(seen.html, /<option value="11" selected>/);
    assert.match(seen.html, /class="line-desc" value="Lawn care"/);
    assert.match(seen.html, /class="line-qty"[^>]*value="2"/);
    assert.match(seen.html, /class="line-rate money"[^>]*value="50"/);
    assert.doesNotMatch(seen.html, /class="line-taxable"[^>]*checked/);
    assert.deepEqual(seen.asked, { class_id: 4, job: [9, 'rec-customer-select'], offline: true });
    // a month on from the invoice, which has billed its own month
    assert.match(seen.html, /name="start_date"[^>]*value="2027-01-31"/);
    assert.deepEqual(seen.sent, []);
});

test('a line below zero is left off, and the form names it', async () => {
    const { ctx, seen } = fixture();
    await ctx.InvoicesPage.makeRecurring(5);
    assert.equal(seen.html.match(/data-recline=/g).length, 1);
    assert.match(seen.html, /id="rec-left-off">[^<]*Loyalty discount/);
});

test('Save sends the job with the new schedule', async () => {
    const { ctx, seen } = fixture();
    await ctx.InvoicesPage.makeRecurring(5);
    ctx.PaymentTerms.selection = () => ({ terms: 'Net 15', payment_term_id: 2 });
    const value = (v) => ({ value: v });
    const target = {
        frequency: value('monthly'), end_date: value(''), terms: value('Net 15'), tax_rate: value('8.25'),
        notes: value(''), customer_id: value('3'), start_date: value('2027-01-31'), job_id: value('9'),
    };
    await ctx.RecurringPage.save({ preventDefault() {}, target }, null);
    const [[url, body]] = seen.sent;
    assert.equal(url, '/recurring');
    assert.equal(body.job_id, 9);
    assert.equal(body.customer_id, 3);
});

test('the start date: a short month, a year end, and an old invoice', () => {
    const { ctx } = fixture();
    assert.equal(ctx.RecurringPage.monthAfter('2027-01-31'), '2027-02-28');
    assert.equal(ctx.RecurringPage.monthAfter('2026-12-15'), '2027-01-15');
    assert.equal(ctx.RecurringPage.monthAfter('2025-03-01'), '2026-12-26');
});

test('a new schedule from the list still starts from the company defaults', async () => {
    const { ctx, seen } = fixture();
    await ctx.RecurringPage.showForm();
    assert.match(seen.html, /<option value="Net 30" selected/);
    assert.match(seen.html, /name="start_date"[^>]*value="2026-12-26"/);
    assert.doesNotMatch(seen.html, /name="job_id"|rec-left-off/);
});

test('which documents offer it', () => {
    const { ctx } = fixture();
    const can = (over) => ctx.InvoicesPage.canRecur({ ...invoice, ...over });
    assert.equal(can({}), true);
    assert.equal(can({ is_sales_receipt: true }), false);
    assert.equal(can({ pay_application_id: 1 }), false);
    assert.equal(can({ currency: 'EUR' }), false);
    assert.equal(can({ lines: [] }), false);
});
