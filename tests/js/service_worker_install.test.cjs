// The install-as-an-app service worker (static/sw.js) is network-only: it
// stores the offline page and one icon and nothing else, and answers only a
// page load. Run here on a fake service-worker scope, cache and network.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const DISK = fs.readFileSync(path.join(__dirname, '../../app/static/sw.js'), 'utf8');
// The server writes the shell's digest in place of 'dev' (app/main.py).
const stamp = (version) => DISK.replace("const VERSION = 'dev';", `const VERSION = '${version}';`);
const ORIGIN = 'https://books.example.com';

function load({ online, version = 'dev' }) {
    const listeners = {};
    const stored = {}; // cache name -> { url: response }
    const fetched = [];
    const caches = {
        open: async (name) => {
            stored[name] = stored[name] || {};
            return {
                addAll: async (urls) => urls.forEach((u) => { stored[name][u] = { cached: u }; }),
                put: async () => { throw new Error('the worker must not put anything in a cache'); },
            };
        },
        match: async (req, opts) => {
            const url = typeof req === 'string' ? req : req.url.replace(ORIGIN, '');
            const c = stored[opts && opts.cacheName] || {};
            return c[url];
        },
        keys: async () => Object.keys(stored),
        delete: async (name) => { delete stored[name]; return true; },
    };
    const self = {
        location: { origin: ORIGIN },
        addEventListener: (type, fn) => { listeners[type] = fn; },
        skipWaiting: async () => {},
        clients: { claim: async () => {} },
    };
    const ctx = {
        self,
        caches,
        URL,
        Response: { error: () => ({ error: true }) },
        fetch: async (req) => {
            fetched.push(req.url);
            if (!online) throw new TypeError('network down');
            return { fromNetwork: req.url, status: 401 };
        },
    };
    vm.runInNewContext(stamp(version), ctx);
    return { listeners, stored, fetched };
}

function dispatch(listeners, req) {
    let answer;
    listeners.fetch({ request: req, respondWith: (p) => { answer = p; } });
    return answer;
}

const nav = (p) => ({ mode: 'navigate', method: 'GET', url: ORIGIN + p });
const get = (p) => ({ mode: 'cors', method: 'GET', url: ORIGIN + p });

test('install stores only the offline page and one icon', async () => {
    const w = load({ online: true });
    let done;
    w.listeners.install({ waitUntil: (p) => { done = p; } });
    await done;
    assert.deepEqual(Object.keys(w.stored), ['slowbooks-shell-dev']);
    assert.deepEqual(Object.keys(w.stored['slowbooks-shell-dev']).sort(), [
        '/static/img/pwa-icon-192.png',
        '/static/offline.html',
    ]);
});

test('a page load goes to the network and an HTTP error passes through', async () => {
    const w = load({ online: true });
    const r = await dispatch(w.listeners, nav('/'));
    assert.equal(r.fromNetwork, ORIGIN + '/');
    assert.equal(r.status, 401);
});

test('a page load with the network down shows the offline page', async () => {
    const w = load({ online: true });
    let done;
    w.listeners.install({ waitUntil: (p) => { done = p; } });
    await done;
    const off = load({ online: false });
    off.stored['slowbooks-shell-dev'] = w.stored['slowbooks-shell-dev'];
    const r = await dispatch(off.listeners, nav('/'));
    assert.deepEqual(r, { cached: '/static/offline.html' });
});

test('an API call, a script, a report and a download are never intercepted', () => {
    const w = load({ online: true });
    for (const p of [
        '/api/customers',
        '/api/invoices/12/pdf',
        '/api/reports/profit-loss',
        '/static/js/app.js',
        '/static/css/style.css',
        '/static/uploads/logo.png',
        '/print/abc123',
    ]) {
        assert.equal(dispatch(w.listeners, get(p)), undefined, p);
    }
    assert.deepEqual(w.fetched, [], 'nothing was fetched by the worker');
});

test('a POST to the icon path is not intercepted', () => {
    const w = load({ online: true });
    const req = { mode: 'cors', method: 'POST', url: ORIGIN + '/static/img/pwa-icon-192.png' };
    assert.equal(dispatch(w.listeners, req), undefined);
});

test('activate drops any cache but its own', async () => {
    const w = load({ online: true });
    w.stored['old-cache'] = { '/x': 1 };
    w.stored['slowbooks-shell-dev'] = {};
    let done;
    w.listeners.activate({ waitUntil: (p) => { done = p; } });
    await done;
    assert.deepEqual(Object.keys(w.stored), ['slowbooks-shell-dev']);
});

test('the cache is named by the version the server writes in', async () => {
    assert.match(DISK, /const VERSION = 'dev';/);
    const w = load({ online: true, version: '0123456789abcdef' });
    let done;
    w.listeners.install({ waitUntil: (p) => { done = p; } });
    await done;
    assert.deepEqual(Object.keys(w.stored), ['slowbooks-shell-0123456789abcdef']);
});

test('an upgraded worker drops the old offline page and keeps its own', async () => {
    // The old worker stored its offline page under its version's name.
    const w = load({ online: true, version: 'aaaaaaaaaaaaaaaa' });
    w.stored['slowbooks-shell-1111111111111111'] = { '/static/offline.html': { cached: 'old page' } };
    let done;
    w.listeners.install({ waitUntil: (p) => { done = p; } });
    await done;
    w.listeners.activate({ waitUntil: (p) => { done = p; } });
    await done;
    assert.deepEqual(Object.keys(w.stored), ['slowbooks-shell-aaaaaaaaaaaaaaaa']);
    // Offline, the page shown is the new worker's copy, never the old one.
    const off = load({ online: false, version: 'aaaaaaaaaaaaaaaa' });
    off.stored['slowbooks-shell-aaaaaaaaaaaaaaaa'] = w.stored['slowbooks-shell-aaaaaaaaaaaaaaaa'];
    off.stored['slowbooks-shell-1111111111111111'] = { '/static/offline.html': { cached: 'old page' } };
    const r = await dispatch(off.listeners, nav('/'));
    assert.deepEqual(r, { cached: '/static/offline.html' });
});
