// A record's edit form sends the version it was opened with (#1949):
// API.put with opts.version sends it in If-Match with the page's clock
// offset, and a refused stale save is said in a notice that stays. A put
// with no version sends neither, so it is saved as it always was. Through
// the real api.js; and each of the six forms passes its record's version.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path_ = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const SRC = fs.readFileSync(path_.join(__dirname, '../../app/static/js/api.js'), 'utf8');

function page(responses) {
    const requests = [];
    const notices = [];
    const toasts = [];
    const ctx = {
        console, URLSearchParams, setTimeout,
        localStorage: { getItem: () => null },
        window: {},
        sayNotice: (message) => { notices.push(message); },
        toast: (message, type) => { toasts.push([message, type]); },
        fetch: async (url, opts) => {
            requests.push({ url, method: opts.method, headers: { ...opts.headers }, body: opts.body || null });
            const r = responses.shift();
            assert.ok(r, 'a response is left for ' + url);
            return {
                status: r.status, ok: r.status >= 200 && r.status < 300, statusText: '',
                headers: { get: () => null }, json: async () => r.body,
            };
        },
    };
    vm.createContext(ctx);
    vm.runInContext(SRC + '\nthis.API = API;', ctx);
    return { API: ctx.API, requests, notices, toasts };
}

const SENTENCE = 'This invoice was changed by Dana Reyes on 2026-12-31 at 14:05 after you opened it. '
    + 'Reload it and make your change again.';

test('a save sends the version the form was opened with', async () => {
    const p = page([{ status: 200, body: { id: 7, version: 'def456' } }]);
    const saved = await p.API.put('/invoices/7', { notes: 'x' }, { version: 'abc123' });
    assert.equal(saved.version, 'def456');
    const sent = p.requests[0];
    assert.equal(sent.method, 'PUT');
    assert.equal(sent.headers['If-Match'], '"abc123"');
    const url = new URL('http://page' + sent.url);
    assert.equal(url.pathname, '/api/invoices/7');
    assert.equal(url.searchParams.get('tz_offset'), String(new Date().getTimezoneOffset()));
});

test('a save keeps the query it was given, in opts or on the path', async () => {
    const p = page([{ status: 200, body: {} }, { status: 200, body: {} }]);
    await p.API.put('/customers/3', {}, { query: { force: true }, version: 'v1' });
    await p.API.put('/customers/3?with_subs=true', {}, { version: 'v1' });
    const first = new URL('http://page' + p.requests[0].url);
    assert.equal(first.searchParams.get('force'), 'true');
    assert.ok(first.searchParams.has('tz_offset'));
    const second = new URL('http://page' + p.requests[1].url);
    assert.equal(second.pathname, '/api/customers/3');
    assert.equal(second.searchParams.get('with_subs'), 'true');
    assert.ok(second.searchParams.has('tz_offset'));
    assert.equal(p.requests[1].headers['If-Match'], '"v1"');
});

test('a put with no version sends none', async () => {
    const p = page([{ status: 200, body: {} }, { status: 200, body: {} }, { status: 200, body: {} }]);
    await p.API.put('/vendors/4', { notes: 'x' });
    await p.API.put('/vendors/4', { notes: 'x' }, { version: null });
    await p.API.put('/vendors/4', { notes: 'x' }, { query: { force: true }, version: undefined });
    for (const sent of p.requests) {
        assert.ok(!('If-Match' in sent.headers));
        assert.ok(!sent.url.includes('tz_offset'));
    }
    assert.equal(p.requests[2].url, '/api/vendors/4?force=true');
});

test('a refused stale save is said in a notice that stays, once', async () => {
    const detail = { code: 'record_changed', message: SENTENCE, version: 'new' };
    const p = page([{ status: 409, body: { detail } }]);
    let err = null;
    try { await p.API.put('/invoices/7', { notes: 'x' }, { version: 'old' }); } catch (e) { err = e; }
    assert.ok(err);
    assert.equal(err.status, 409);
    assert.equal(err.message, SENTENCE);
    assert.equal(err.alreadySaid, true);
    assert.deepEqual(p.notices, [SENTENCE]);
    assert.deepEqual(p.toasts, []);
});

test('another refusal is left to the form', async () => {
    const p = page([{ status: 409, body: { detail: { duplicates: [], message: 'A similar name exists' } } }]);
    let err = null;
    try { await p.API.put('/vendors/4', { name: 'x' }, { version: 'old' }); } catch (e) { err = e; }
    assert.equal(err.status, 409);
    assert.ok(!err.alreadySaid);
    assert.deepEqual(p.notices, []);
});

// each form keeps the version of the record it opened, sends it with its
// save, and says nothing more once the refusal has been said
for (const [file, pageName, path] of [
    ['invoices.js', 'InvoicesPage', '/invoices/'],
    ['estimates.js', 'EstimatesPage', '/estimates/'],
    ['bills.js', 'BillsPage', '/bills/'],
    ['customers.js', 'CustomersPage', '/customers/'],
    ['vendors.js', 'VendorsPage', '/vendors/'],
    ['items.js', 'ItemsPage', '/items/'],
]) {
    test(`${file}: the form's save carries the version it opened with`, () => {
        const src = fs.readFileSync(path_.join(__dirname, '../../app/static/js', file), 'utf8');
        assert.match(src, new RegExp(`${pageName}\\._openedVersion = \\(\\w+ && \\w+\\.version\\) \\|\\| null;`));
        const puts = src.split('\n').filter(l => l.includes('version: ' + pageName + '._openedVersion'));
        assert.ok(puts.length >= 1, 'a save sends the version');
        assert.ok(src.includes("API.put(`" + path) || src.includes("API.put('" + path));
        assert.ok(src.includes('if (err.alreadySaid) return;'));
    });
}
