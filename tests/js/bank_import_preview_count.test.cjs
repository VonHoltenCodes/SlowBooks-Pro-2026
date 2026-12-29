// The bank file preview counts what it found in words that agree with the
// count: "1 transaction found" and "Import 1 Transaction", not "1 transactions".
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');

async function preview(count) {
    const pane = { innerHTML: '' };
    const transactions = Array.from({ length: count }, (_, i) => (
        { date: '2026-12-01', payee: `Payee ${i}`, amount: -12.5, fitid: `ID-${i}` }));
    const ctx = {
        console, window: {}, location: { origin: 'https://books.example.test', protocol: 'https:', hash: '#/banking' },
        document: { addEventListener() {}, getElementById: () => null, activeElement: null, querySelectorAll: () => [] },
        setTimeout: () => 0, clearTimeout() {},
        FormData: class { append() {} },
        App: { isAdmin: () => true },
        API: { fetch: async () => ({ ok: true, json: async () => ({ transactions }) }) },
    };
    vm.createContext(ctx);
    vm.runInContext(read('utils.js') + '\n' + read('hint.js') + '\n' + read('banking.js')
        + '\nthis.B = BankingPage;', ctx);
    ctx.$ = s => (s === '#ofx-file' ? { files: [{ name: 'december.ofx' }] } : s === '#ofx-preview' ? pane : null);
    ctx.toast = () => {};
    await ctx.B.previewOFX({ preventDefault() {}, target: { querySelector: () => null } }, 3, 7);
    return pane.innerHTML.replace(/\s+/g, ' ');
}

test('one line found is one transaction', async () => {
    const html = await preview(1);
    assert.match(html, /<strong>1<\/strong> transaction found\./);
    assert.match(html, />Import 1 Transaction<\/button>/);
    assert.doesNotMatch(html, /1 Transactions|<\/strong> transactions/);
});

test('two lines found are two transactions, and none is no transactions', async () => {
    const two = await preview(2);
    assert.match(two, /<strong>2<\/strong> transactions found\./);
    assert.match(two, />Import 2 Transactions<\/button>/);
    assert.match(await preview(0), /<strong>0<\/strong> transactions found\./);
});
