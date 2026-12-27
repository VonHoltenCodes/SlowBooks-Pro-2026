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
    const doc = { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], activeElement: null };
    const $ = (sel) => (els[sel] = els[sel] || { innerHTML: '', style: {}, focus() { doc.activeElement = this; } });
    const ctx = {
        console, Promise, setTimeout,
        FormData: class { constructor() { this.parts = {}; } append(k, v) { this.parts[k] = v; } },
        Blob: class {},
        document: doc,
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
    // the page's own uploads go through API.fetch, which is fetch() here
    if (ctx.API && !ctx.API.fetch) ctx.API.fetch = (...a) => ctx.fetch(...a);
    vm.createContext(ctx);
    vm.runInContext(read('app/static/js/hint.js'), ctx);
    vm.runInContext(read('app/static/js/iif.js') + '\nthis.IIFPage = IIFPage;', ctx);
    return { P: ctx.IIFPage, els, sent, toasts, doc, $ };
}

const rows = (html) => [...html.matchAll(/<div class="result-row[^"]*">([\s\S]*?)<\/div>/g)]
    // each tag becomes a space, as budgets_by_period_1504 reads a heading: what is
    // left can hold no tag, whatever was nested in what
    .map((m) => m[1].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim());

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

// ── Import from Report CSV: a dry run first ───────────────────────────────

const dry = (more) => ({ dry_run: true, detected: 'deposits', deposits: 2, errors: [], warnings: [], ...more });
const out = '#qbcsv-import-result';

function report(answers, file = { name: 'deposits.csv' }) {
    const p = iif(answers);
    p.els['#qbcsv-file-input'] = { files: [file] };
    p.locked = () => p.els['#qbcsv-import-btn'].disabled;
    return p;
}

test('the buttons are Dry Run, then Import, which starts locked', async () => {
    const html = (await iif().P.render()).split('Import from Report CSV</h3>')[1];
    const buttons = [...html.matchAll(/<button[^>]*id="(qbcsv-[^"]*)"[^>]*>([^<]*)</g)];
    assert.deepEqual(buttons.map((b) => [b[1], b[2]]), [['qbcsv-dry-run-btn', 'Dry Run'], ['qbcsv-import-btn', 'Import']]);
    assert.match(buttons[1][0], / disabled>/);
});

test('Import sends nothing before a dry run', async () => {
    const p = report([]);
    await p.P.importQbReportCsv();
    assert.equal(p.sent.length, 0);
    assert.deepEqual(p.toasts, ['Run a passing dry run first']);
});

test('a dry run says what would come in; Import then sends the same file once', async () => {
    const file = { name: 'deposits.csv' };
    const p = report([dry({ duplicates_skipped: 1 }), { ...dry(), dry_run: false }], file);
    await p.P.dryRunQbReport();
    assert.match(p.sent[0].url, /qb-report\?dry_run=1$/);
    assert.deepEqual(rows(p.els[out].innerHTML), [
        'Dry run passed. Nothing has been written yet.',
        'Detected report Deposits',
        'Deposits 2 ready to import',
        'Duplicates, to be skipped 1',
    ]);
    assert.equal(p.locked(), false);
    // the input's file is not read again: what was looked at is what is sent
    p.els['#qbcsv-file-input'].files = [{ name: 'other.csv' }];
    await Promise.all([p.P.importQbReportCsv(), p.P.importQbReportCsv()]);
    assert.equal(p.sent.length, 2);
    assert.match(p.sent[1].url, /qb-report\?dry_run=0$/);
    assert.equal(p.sent[1].file, file);
    assert.deepEqual(rows(p.els[out].innerHTML), ['Detected report Deposits', 'Deposits 2 imported']);
    assert.equal(p.locked(), true);
});

test('another file, or a changed box, asks for a new dry run', async () => {
    const p = report([dry()]);
    await p.P.dryRunQbReport();
    p.P.resetQbReport();
    assert.equal(p.locked(), true);
    assert.equal(p.els[out].innerHTML, '');
    await p.P.importQbReportCsv();
    assert.equal(p.sent.length, 1);
    const html = await p.P.render();
    for (const id of ['qbcsv-file-input', 'qbcsv-outflow-positive', 'qbcsv-adjusting-only', 'qbcsv-add-employees']) {
        assert.match(html.match(new RegExp(`<input[^>]*id="${id}"[^>]*>`))[0], /onchange="IIFPage\.resetQbReport\(\)"/, id);
    }
});

test('a dry run answered after the file changed does not unlock Import', async () => {
    let answer;
    const p = report([{ wait: new Promise((r) => { answer = r; }) }]);
    const running = p.P.dryRunQbReport();
    p.P.resetQbReport();
    answer(dry());
    await running;
    assert.equal(p.locked(), true);
    assert.equal(p.els[out].innerHTML, '');
});

test('problems: the rest may be imported; with nothing to import it stays locked', async () => {
    let p = report([dry({ errors: ['Deposit block at row 9: x'] })]);
    await p.P.dryRunQbReport();
    assert.equal(rows(p.els[out].innerHTML)[0],
        'Dry run found 1 problem: what the list below names is left out, and the rest is ready to import. Nothing has been written yet.');
    assert.equal(p.locked(), false);

    p = report([dry({ deposits: 0, errors: ['x'] })]);
    await p.P.dryRunQbReport();
    assert.equal(rows(p.els[out].innerHTML)[0], 'Dry run failed: nothing in this file can be imported.');
    assert.equal(p.locked(), true);

    p = report([dry({ deposits: 0, duplicates_skipped: 2 })]);
    await p.P.dryRunQbReport();
    assert.equal(rows(p.els[out].innerHTML)[0], 'Nothing to import: everything in this file is already here.');
    assert.equal(p.locked(), true);

    // invoices here already that the report marks paid are something to import
    p = report([dry({ deposits: 0, invoices_updated: 1 })]);
    await p.P.dryRunQbReport();
    assert.ok(rows(p.els[out].innerHTML).includes('Already here, to be marked paid or partly paid from Open Balance 1'));
    assert.equal(p.locked(), false);
});

test('an import that failed may be tried again', async () => {
    const p = report([dry(), { detail: 'The server is busy.' }]);
    await p.P.dryRunQbReport();
    await p.P.importQbReportCsv();
    assert.equal(p.toasts.at(-1), 'The server is busy.');
    assert.equal(p.locked(), false);
});

// Import locks itself, and a locked button cannot keep the keyboard's place:
// focus fell to the page (the 2.33.3 gate, skytech W1-2)
test('Import by keyboard leaves the keyboard on the result', async () => {
    const p = report([dry(), { ...dry(), dry_run: false }]);
    await p.P.dryRunQbReport();
    p.$('#qbcsv-import-btn').focus();
    await p.P.importQbReportCsv();
    assert.match(p.els[out].innerHTML, /<h4 id="qbcsv-result-title" tabindex="-1">Results<\/h4>/);
    assert.equal(p.doc.activeElement, p.els['#qbcsv-result-title']);
});

test('Import by mouse from elsewhere moves the keyboard nowhere', async () => {
    const p = report([dry(), { ...dry(), dry_run: false }]);
    await p.P.dryRunQbReport();
    p.$('#qbcsv-file-input').focus = function () { p.doc.activeElement = this; };
    p.$('#qbcsv-file-input').focus();
    await p.P.importQbReportCsv();
    assert.equal(p.doc.activeElement, p.els['#qbcsv-file-input']);
});
