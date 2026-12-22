// What an import's screen says it did (#1707).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '../..', f), 'utf8');
const escapeHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function iif(answers = []) {
    const els = {};
    const sent = [];
    const toasts = [];
    const $ = (sel) => (els[sel] = els[sel] || { innerHTML: '', style: {}, focus() {} });
    const ctx = {
        console, Promise, setTimeout,
        FormData: class { constructor() { this.parts = {}; } append(k, v) { this.parts[k] = v; } },
        Blob: class {},
        document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] },
        $, $$: () => [], escapeHtml,
        T: (w) => w,
        toast: (m) => toasts.push(m),
        App: { setStatus() {}, isAdmin: () => true },
        API: { responseError: async (r) => r.detail },
        fetch: async (url, opts) => {
            sent.push({ url, ...opts.body.parts });
            const a = answers.shift();
            return a.detail ? { ok: false, detail: a.detail } : { ok: true, json: async () => (a.wait ? a.wait : a) };
        },
    };
    vm.createContext(ctx);
    vm.runInContext(read('app/static/js/hint.js'), ctx);
    vm.runInContext(read('app/static/js/iif.js') + '\nthis.IIFPage = IIFPage;', ctx);
    return { P: ctx.IIFPage, els, sent, toasts };
}

const rows = (html) => [...html.matchAll(/<div class="result-row[^"]*">([\s\S]*?)<\/div>/g)]
    .map((m) => m[1].replaceAll('<', ' <').replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim());

const rec = (in_file, imported, already_here = 0, skipped = 0, failed = 0) => ({ in_file, imported, already_here, skipped, failed });

test('Import from IIF accounts for every record of every list', () => {
    const { P, els } = iif();
    P._showImportResult({
        accounts: 8, vendors: 0, items: 3,
        records: { ACCNT: rec(12, 8, 2, 1, 1), VEND: rec(4, 0, 4), INVITEM: rec(3, 3) },
        errors: [{ row: 1, message: 'x' }],
    });
    assert.deepEqual(rows(els['#iif-import-result'].innerHTML), [
        'Accounts 8 imported, 2 already here, 1 skipped, 1 failed',
        'Vendors 0 imported, 4 already here',
        'Items 3 imported',
    ]);
});

test('the transaction sentence counts its own failures, not a list\'s', () => {
    const { P, els } = iif();
    P._showImportResult({
        invoices: 1, transaction_blocks: 2, duplicates_skipped: 1,
        records: { ACCNT: rec(1, 0, 0, 0, 1), TRNS: rec(2, 1, 1) },
        errors: [{ row: 1, message: 'x' }],
    });
    const said = rows(els['#iif-import-result'].innerHTML);
    assert.ok(said.includes('Transactions already here, skipped 1'), said);
    assert.ok(said.includes('2 transaction blocks in the file: 1 imported, 1 already here, 0 not imported, 0 failed'), said);
});

test('a file of lists already here says how many', () => {
    const { P } = iif();
    assert.equal(P._importedWords({ records: { ACCNT: rec(10, 0, 10), VEND: rec(2, 0, 2) } }),
        'Nothing imported, 12 already here');
});
