// An upload sent after the sign-in has ended opens the sign-in box.
//
// A page sends an upload (FormData) and reads a file with fetch() itself, not
// through API.request, so a 401 there never opened the sign-in box as every
// other action does: Import on Interoperability showed "Not authenticated" in
// red and left the person to work out that the sign-in had ended. Those
// requests now go through API.fetch, which opens the box. The upload is not
// sent again by itself afterwards: the page reloads once the person is in,
// who may be someone else or may have opened another company.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = name => fs.readFileSync(path.join(JS, name), 'utf8');

function api({ status, auth }) {
    const sent = [];
    let prompts = 0;
    const ctx = {
        console, URLSearchParams, setTimeout,
        localStorage: { getItem: () => null },
        window: {},
        fetch: async (url, opts) => { sent.push([url, opts]); return { status, ok: status >= 200 && status < 300 }; },
    };
    if (auth !== undefined) ctx.window.SlowbooksAuth = { promptAuth: async () => { prompts++; return auth; } };
    vm.createContext(ctx);
    vm.runInContext(read('api.js') + '\nthis.API = API;', ctx);
    return { API: ctx.API, sent, prompts: () => prompts };
}

const PENDING = {};
const settled = call => Promise.race([call, new Promise(r => setTimeout(() => r(PENDING), 200))]);

test('an upload that is let in is answered as fetch answers it, and nothing is asked', async () => {
    const page = api({ status: 200, auth: true });
    const body = { form: 'data' };
    const res = await page.API.fetch('/api/iif/import', { method: 'POST', body });
    assert.equal(res.ok, true);
    assert.deepEqual(page.sent, [['/api/iif/import', { method: 'POST', body }]]);
    assert.equal(page.prompts(), 0);
});

test('an upload refused because the sign-in ended opens the sign-in box and is not answered', async () => {
    const page = api({ status: 401, auth: true });
    const got = await settled(page.API.fetch('/api/csv/import/qb-report?dry_run=1', { method: 'POST', body: {} }));
    assert.equal(got, PENDING, 'the page reloads once the person is in; nothing reports a failure behind the box');
    assert.equal(page.prompts(), 1);
    assert.equal(page.sent.length, 1, 'the upload is not sent again by itself');
});

test('a 401 with the session signed in after all is handed back, for the page to say', async () => {
    const page = api({ status: 401, auth: false });
    const res = await page.API.fetch('/api/iif/import', { method: 'POST', body: {} });
    assert.equal(res.status, 401);
    assert.equal(page.prompts(), 1);
});

test('any other refusal is handed back as it is', async () => {
    for (const status of [400, 403, 413, 422, 500]) {
        const page = api({ status, auth: true });
        const res = await page.API.fetch('/api/iif/import', { method: 'POST', body: {} });
        assert.equal(res.status, status);
        assert.equal(page.prompts(), 0);
    }
});

test('a page with no sign-in box (the sign-in script not loaded) gets the 401 back', async () => {
    const page = api({ status: 401 });
    const res = await page.API.fetch('/api/iif/import', { method: 'POST', body: {} });
    assert.equal(res.status, 401);
});

// Every page script. These send fetch() themselves for reasons of their own
// and are left alone: the request helper and the sign-in box (they are what
// API.fetch is made of), the first paint, and the desktop window's printing.
const OWN = new Set(['api.js', 'auth.js', 'bootstrap.js', 'desktop_shim.js']);
// Reads in the background of a page, sent with fetch() so that a refusal
// stays quiet: a sound setting or a saved list layout must not put the
// sign-in box over the page by itself.
const QUIET = [
    "/static/artists.json", "/api/preferences/", "/api/system'", "/api/auth/status", "/api/system/update-check",
    // "someone is at the screen" (#1991), sent while a person types
    "/api/system/activity",
];

test('no page sends an upload or reads a file past the sign-in box', () => {
    const bare = [];
    for (const name of fs.readdirSync(JS).filter(n => n.endsWith('.js') && !OWN.has(n)).sort()) {
        read(name).split('\n').forEach((line, i) => {
            if (!/(^|[^.\w])fetch\(/.test(line) || /^\s*(\/\/|\*)/.test(line)) return;
            if (QUIET.some(q => line.includes(q))) return;
            bare.push(`${name}:${i + 1}: ${line.trim().slice(0, 90)}`);
        });
    }
    assert.deepEqual(bare, []);
});

test('the uploads on Interoperability go through it', () => {
    const iif = read('iif.js');
    for (const url of ['/api/csv/import/qb-report', '/api/iif/validate', '/api/iif/import']) {
        assert.ok(iif.includes(`await API.fetch(\`${url}`) || iif.includes(`await API.fetch('${url}'`), url);
    }
});
