// #1391: the customer page's Account history lists every document in date
// order with the balance after each, and a row opens its document. Drives
// the real customers.js and the shared list.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function page() {
    const ctx = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
        location: { hash: '' },
        history: { replaceState() {} },
        App: { settings: {} },
        API: {},
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        hint: (text) => `<span class="hint-icon">${text}</span>`,
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    const utils = read('utils.js');
    vm.runInContext(utils.slice(utils.indexOf('const _listSortState = {};'), utils.indexOf('function filterRows(')), ctx);
    ctx.Terms.init({ company_type: 'business' });
    vm.runInContext(read('customers.js') + '\nthis.CustomersPage = CustomersPage;', ctx);
    return ctx.CustomersPage;
}

const line = (kind, document_id, date, type, number, amount, balance, description = '') =>
    ({ kind, document_id, date, type, number, amount, balance, description });

const rows = [
    line('invoice', 11, '2026-03-01', 'Invoice', '1001', 100, 100, '<b>Sink</b>'),
    line('payment', 21, '2026-03-10', 'Payment', '', -150, -50),
    line('payment', 21, '2026-03-20', 'Refund', '2001', 30, -20),
    line('credit_memo', 31, '2026-04-10', 'Credit Memo', 'CM-1', -5, -25),
    line('journal', 41, '2026-04-11', 'Journal Entry', 'OB-1', 25, 0),
];

test('every row, in order, with its balance and its document address', () => {
    const html = page()._historyHtml(7, { rows, ending_balance: 0, open_balance: 0 });
    assert.match(html, /Account history \(5\)/);
    const hrefs = [...html.matchAll(/<a href="([^"]+)" data-row-key="history:/g)].map((m) => m[1]);
    assert.deepEqual(hrefs, ['#/invoices/11', '#/payments/21', '#/payments/21', '#/credit-memos/31', '#/journal/41']);
    const amounts = [...html.matchAll(/<td class="amount">([^<]*)<\/td>/g)].map((m) => m[1]);
    assert.deepEqual(amounts, ['$100.00', '$100.00', '$-150.00', '$-50.00', '$30.00', '$-20.00', '$-5.00', '$-25.00', '$25.00', '$0.00']);
    assert.match(html, /&lt;b&gt;Sink/);
    assert.doesNotMatch(html, /These documents come to/);
});

// The list and the balance above it are one figure now, read from one
// definition (#1843), so there is no second total to set beside the first.
test('the list sets no second total beside the balance', () => {
    const html = page()._historyHtml(7, { rows, ending_balance: 0, open_balance: 0 });
    assert.doesNotMatch(html, /These documents come to/);
});

test('nothing to list, or no answer, draws nothing', () => {
    const p = page();
    assert.equal(p._historyHtml(7, { rows: [], ending_balance: 0, open_balance: 0 }), '');
    assert.equal(p._historyHtml(7, null), '');
});
