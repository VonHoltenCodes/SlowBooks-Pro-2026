// Settings → Check Printing → Deposit slips (#1010): Print an office copy
// (off by default) with its own left/right and up/down offset, kept in the
// hidden deposit_slip_layout field with the rest of the layout; Save layout
// to a file (the form's layout and nudges, saved or not); and Load a layout
// file, which the server checks and answers the values the block is drawn
// again with, nothing saved until Save Settings.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function settingsPage(document = { getElementById: () => null, querySelectorAll: () => [] }, extra = {}) {
    const context = {
        API: { get: async () => ({}), responseError: async (_res, fallback) => fallback }, setTimeout() {}, T: v => v,
        Terms: { text: v => v, isNonprofit: () => false, isConstruction: () => false },
        escapeHtml: v => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        toast() {}, document, ...extra,
    };
    // the page's own uploads go through API.fetch, which is fetch() here
    if (context.API && !context.API.fetch) context.API.fetch = (...a) => context.fetch(...a);
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'payment_terms.js'), 'utf8'), context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'settings.js'), 'utf8') + '\nthis.page = SettingsPage;', context);
    return context.page;
}

function tag(html, id) {
    const m = html.match(new RegExp(`<input[^>]*id="${id}"[^>]*>`));
    assert.ok(m, `no input #${id}`);
    return m[0];
}

test('the block offers the office copy, off, with its offsets and the file controls', () => {
    const html = settingsPage()._depositSlipHtml({});
    const show = tag(html, 'deposit-slip-office-show');
    assert.match(show, /type="checkbox"/);
    assert.doesNotMatch(show, / checked/);
    assert.match(html, /<label for="deposit-slip-office-show"[^>]*>.*Print an office copy<\/label>/s);
    const x = tag(html, 'deposit-slip-office-x');
    assert.match(x, /data-default="0"[^>]*min="-11" max="11" step="0\.01"[^>]*value="0"/);
    const y = tag(html, 'deposit-slip-office-y');
    assert.match(y, /data-default="3\.5"[^>]*value="3\.5"/);
    assert.match(html, /<label for="deposit-slip-office-x"[^>]*>Office copy left\/right offset \(in\)/);
    assert.match(html, /<label for="deposit-slip-office-y"[^>]*>Office copy up\/down offset \(in\)/);
    for (const t of [show, x, y]) {
        assert.match(t, /data-admin/);
        assert.match(t, /aria-describedby="settings-deposit-slip-office-help"/);
        assert.doesNotMatch(t, / name="/);
    }
    assert.match(html, /onclick="SettingsPage\.saveDepositSlipLayoutFile\(\)">Save layout to a file<\/button>/);
    const load = tag(html, 'deposit-slip-layout-load');
    assert.match(load, /type="file"[^>]*accept="\.json,application\/json"[^>]*data-admin/);
    assert.match(html, /<label for="deposit-slip-layout-load"[^>]*>Load a layout file/);
});

test('a saved office copy fills its boxes', () => {
    const html = settingsPage()._depositSlipHtml({ deposit_slip_layout: '{"office_copy":{"show":true,"x":0.5,"y":5}}' });
    assert.match(tag(html, 'deposit-slip-office-show'), / checked/);
    assert.match(tag(html, 'deposit-slip-office-x'), /value="0.5"/);
    assert.match(tag(html, 'deposit-slip-office-y'), /value="5"/);
});

function officeTable(values) {
    const els = ['show', 'x', 'y'].map(attr => {
        const d = { x: '0', y: '3.5' }[attr];
        const el = {
            attrs: { 'data-slip-office': attr },
            getAttribute(n) { return this.attrs[n]; },
        };
        if (attr === 'show') el.checked = !!values.show;
        else {
            el.attrs['data-default'] = d;
            el.value = values[attr] === undefined ? d : String(values[attr]);
        }
        return el;
    });
    const hidden = { value: 'stale' };
    const document = {
        getElementById: id => (id === 'settings-deposit-slip-layout' ? hidden : null),
        querySelectorAll: sel => (sel === '#settings-deposit-slip-fields [data-slip-office]' ? els : []),
    };
    return { els, hidden, document };
}

test('the office copy is kept in the hidden field as only what differs', () => {
    const on = officeTable({ show: true, y: '5.25' });
    settingsPage(on.document).syncDepositSlipLayout();
    assert.equal(on.hidden.value, '{"office_copy":{"show":true,"y":5.25}}');
    const off = officeTable({});
    settingsPage(off.document).syncDepositSlipLayout();
    assert.equal(off.hidden.value, '');
});

test('Reset turns the office copy off and puts its offsets back', () => {
    const t = officeTable({ show: true, x: '1', y: '6' });
    const page = settingsPage(t.document);
    page._updateDirty = () => {};
    page.resetDepositSlipLayout();
    assert.equal(t.els[0].checked, false);
    assert.equal(t.els[1].value, '0');
    assert.equal(t.els[2].value, '3.5');
    assert.equal(t.hidden.value, '');
});

function formWith(values) {
    const fields = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, { value: v }]));
    return { querySelector: sel => fields[sel.match(/name="(\w+)"/)[1]] || null };
}

test('Save layout to a file asks for the form\'s values, inline, and saves the answer', async () => {
    const form = formWith({ deposit_slip_layout: '{"total":{"x":6}}', deposit_slip_nudge_x_in: '0.1', deposit_slip_nudge_y_in: '0' });
    const asked = [];
    const saved = [];
    const document = { getElementById: id => (id === 'settings-form' ? form : null), querySelectorAll: () => [] };
    const page = settingsPage(document, {
        URLSearchParams,
        fetch: async (url, opts) => { asked.push([url, opts]); return { ok: true, blob: async () => 'BLOB' }; },
        window: { SlowbooksDesktop: { saveFile: async (blob, name) => { saved.push([blob, name]); return true; } } },
    });
    await page.saveDepositSlipLayoutFile();
    assert.equal(asked.length, 1);
    const [url, opts] = asked[0];
    assert.ok(url.startsWith('/api/settings/deposit-slip-layout-file?'), url);
    const q = new URLSearchParams(url.split('?')[1]);
    assert.equal(q.get('deposit_slip_layout'), '{"total":{"x":6}}');
    assert.equal(q.get('deposit_slip_nudge_x_in'), '0.1');
    assert.equal(opts.headers['X-Slowbooks-Desktop'], '1');
    assert.deepEqual(saved, [['BLOB', 'Deposit slip layout.json']]);
});

test('Load a layout file draws the block again with what the server answers, and leaves saving to the form', async () => {
    const block = { outerHTML: 'old' };
    const stock = { value: 'preprinted' };
    const posted = [];
    const toasts = [];
    let dirty = 0;
    const document = {
        getElementById: id => ({ 'settings-deposit-slip': block, 'settings-deposit-slip-stock': stock })[id] || null,
        querySelectorAll: () => [],
    };
    class FormData { constructor() { this.parts = []; } append(k, v) { this.parts.push([k, v]); } }
    const page = settingsPage(document, {
        FormData,
        toast: (msg, kind) => toasts.push([msg, kind]),
        fetch: async (url, opts) => {
            posted.push([url, opts]);
            return { ok: true, json: async () => ({ deposit_slip_layout: '{"office_copy":{"show":true},"date":{"x":2}}', deposit_slip_nudge_x_in: '0.1', deposit_slip_nudge_y_in: '0' }) };
        },
    });
    page._updateDirty = () => { dirty += 1; };
    await page.loadDepositSlipLayoutFile({ files: ['FILE'], value: 'layout.json' });
    assert.equal(posted.length, 1);
    assert.equal(posted[0][0], '/api/settings/deposit-slip-layout-file');
    assert.equal(posted[0][1].method, 'POST');
    assert.deepEqual(posted[0][1].body.parts, [['file', 'FILE']]);
    assert.match(block.outerHTML, /<option value="preprinted" selected>/);
    assert.match(tag(block.outerHTML, 'deposit-slip-office-show'), / checked/);
    assert.match(tag(block.outerHTML, 'deposit-slip-date-x'), /value="2"/);
    assert.match(tag(block.outerHTML, 'settings-deposit-slip-nudge-x'), /value="0.1"/);
    assert.equal(dirty, 1);
    assert.match(toasts[0][0], /Save Settings to keep it/);
});

test('a refused file says why and changes nothing', async () => {
    const block = { outerHTML: 'old' };
    const toasts = [];
    const input = { files: ['FILE'], value: 'bad.json' };
    const document = { getElementById: id => (id === 'settings-deposit-slip' ? block : null), querySelectorAll: () => [] };
    class FormData { append() {} }
    const page = settingsPage(document, {
        FormData,
        API: { responseError: async () => 'This file was not loaded: it is not JSON.' },
        toast: (msg, kind) => toasts.push([msg, kind]),
        fetch: async () => ({ ok: false, status: 422 }),
    });
    await page.loadDepositSlipLayoutFile(input);
    assert.equal(block.outerHTML, 'old');
    assert.equal(input.value, '');
    assert.deepEqual(toasts, [['This file was not loaded: it is not JSON.', 'error']]);
});
