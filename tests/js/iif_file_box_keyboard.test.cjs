// Import from IIF by keyboard (NEW-329 and PM1-2, 2.33.3 gate): the file box
// is a button Enter and Space press, and the result takes focus.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '../..', f), 'utf8');
const SOURCE = read('app/static/js/iif.js');

function iif() {
    const els = {};
    const clicks = [];
    const focused = [];
    const $ = (sel) => (els[sel] = els[sel] || { innerHTML: '', style: {}, focus() { focused.push(sel); } });
    const ctx = {
        console, Promise, setTimeout,
        document: {
            getElementById: (id) => (id === 'iif-file-input' ? { click: () => clicks.push(id) } : null),
            querySelector: () => null, querySelectorAll: () => [],
        },
        $, $$: () => [],
        escapeHtml: (s) => String(s ?? ''),
        T: (w) => w, toast() {},
        App: { setStatus() {}, isAdmin: () => true },
    };
    vm.createContext(ctx);
    vm.runInContext(read('app/static/js/hint.js'), ctx);
    vm.runInContext(SOURCE + '\nthis.IIFPage = IIFPage;', ctx);
    return { P: ctx.IIFPage, els, clicks, focused };
}

const key = (k) => ({ key: k, prevented: false, preventDefault() { this.prevented = true; } });

test('the file box is a button the keyboard reaches, with a name', () => {
    const box = SOURCE.match(/<div id="iif-dropzone"[^>]*>/)[0];
    assert.match(box, /role="button"/);
    assert.match(box, /tabindex="0"/);
    assert.match(box, /aria-label="Choose an \.iif file to import"/);
    assert.match(box, /onkeydown="IIFPage\.dropzoneKey\(event\)"/);
    // the mouse's way is as it was
    assert.match(box, /onclick="document\.getElementById\('iif-file-input'\)\.click\(\)"/);
});

test('Enter and Space open the file chooser, and no other key does', () => {
    for (const k of ['Enter', ' ']) {
        const { P, clicks } = iif();
        const e = key(k);
        P.dropzoneKey(e);
        assert.deepEqual(clicks, ['iif-file-input'], `key ${JSON.stringify(k)}`);
        assert.equal(e.prevented, true, 'Space must not scroll the page');
    }
    for (const k of ['Tab', 'a', 'Escape', 'ArrowDown']) {
        const { P, clicks } = iif();
        const e = key(k);
        P.dropzoneKey(e);
        assert.deepEqual(clicks, []);
        assert.equal(e.prevented, false, `${k} is left to the page`);
    }
});

test('the import result takes focus, on a heading that is not a tab stop', () => {
    const { P, els, focused } = iif();
    P._showImportResult({ accounts: 2, records: {}, errors: [] });
    assert.match(els['#iif-import-result'].innerHTML, /<h4 id="iif-result-title" tabindex="-1">Import Results<\/h4>/);
    assert.deepEqual(focused, ['#iif-result-title']);
});
