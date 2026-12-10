// js/pwa.js on a fake window: which page is marked the iPhone and iPad app,
// where the service worker is registered (never in the desktop app), and the
// theme-color the browser's bar is given in each theme.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/pwa.js'), 'utf8');

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148';
const IPAD_AS_MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15';
const CHROME = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36';

function load({
    ua = CHROME, standalone, displayStandalone = false, touch = 0,
    secure = true, pywebview = false, pywebviewAtLoad = false,
}) {
    const classes = new Set();
    const attrs = {};
    const meta = { content: '#e8edf2', setAttribute(k, v) { this[k] = v; } };
    const observers = [];
    const registered = [];
    const onLoad = [];
    const root = {
        classList: { add: (c) => classes.add(c) },
        style: { setProperty: () => {} },
        getAttribute: (k) => (k in attrs ? attrs[k] : null),
    };
    const navigator = {
        userAgent: ua,
        maxTouchPoints: touch,
        serviceWorker: { register: (url, opts) => { registered.push([url, opts]); return Promise.resolve(); } },
    };
    if (standalone !== undefined) navigator.standalone = standalone;
    const window = {
        navigator,
        isSecureContext: secure,
        matchMedia: (q) => ({ matches: q === '(display-mode: standalone)' && displayStandalone }),
        addEventListener: (type, fn) => { if (type === 'load') onLoad.push(fn); },
    };
    if (pywebview) window.pywebview = { api: {} };
    const ctx = {
        window,
        navigator,
        document: {
            documentElement: root,
            readyState: 'complete',
            querySelector: (s) => (s === 'meta[name="theme-color"]' ? meta : null),
            getElementById: () => null,
            addEventListener: () => {},
        },
        MutationObserver: function (fn) { this.observe = () => observers.push(fn); },
    };
    window.MutationObserver = ctx.MutationObserver;
    vm.runInNewContext(SRC, ctx);
    return {
        classes,
        meta,
        registered,
        fireLoad() {
            if (pywebviewAtLoad) window.pywebview = { api: {} };
            onLoad.forEach((fn) => fn());
        },
        setTheme(t) { attrs['data-theme'] = t; observers.forEach((fn) => fn()); },
    };
}

test('a browser tab is not marked, and its bar is the top bar\'s color in each theme', () => {
    const p = load({});
    assert.deepEqual([...p.classes], []);
    assert.equal(p.meta.content, '#e8edf2');
    p.setTheme('dark');
    assert.equal(p.meta.content, '#2a2e38');
    p.setTheme('light');
    assert.equal(p.meta.content, '#e8edf2');
});

test('the iPhone home-screen app is marked iOS and its bar is the navy band', () => {
    const p = load({ ua: IPHONE, standalone: true, displayStandalone: true, touch: 5 });
    assert.deepEqual([...p.classes].sort(), ['pwa-ios', 'pwa-standalone']);
    assert.equal(p.meta.content, '#003366');
    p.setTheme('dark');
    assert.equal(p.meta.content, '#2a2e38');
});

test('an iPad asking for pages as a Mac is still the iPad app', () => {
    const p = load({ ua: IPAD_AS_MAC, standalone: true, touch: 5 });
    assert.ok(p.classes.has('pwa-ios'));
});

test('a Mac web app with no touch screen is not marked iOS', () => {
    const p = load({ ua: IPAD_AS_MAC, standalone: true, touch: 0 });
    assert.ok(!p.classes.has('pwa-ios'));
});

test('an app installed from Chrome or Edge is standalone but not iOS', () => {
    for (const touch of [0, 10]) { // a computer, an Android phone
        const p = load({ ua: CHROME, displayStandalone: true, touch });
        assert.deepEqual([...p.classes], ['pwa-standalone']);
        assert.equal(p.meta.content, '#e8edf2');
        p.setTheme('dark');
        assert.equal(p.meta.content, '#2a2e38');
    }
});

test('the worker registers in a secure browser page', () => {
    const p = load({});
    p.fireLoad();
    assert.equal(JSON.stringify(p.registered), JSON.stringify([['/sw.js', { scope: '/' }]]));
});

test('no worker on a plain http address', () => {
    const p = load({ secure: false });
    p.fireLoad();
    assert.deepEqual(p.registered, []);
});

test('no worker in the desktop app, its bridge there from the start', () => {
    const p = load({ pywebview: true });
    p.fireLoad();
    assert.deepEqual(p.registered, []);
});

test('no worker in the desktop app on Windows (WebView2)', () => {
    const p = load({ ua: CHROME + ' Edg/140.0.0.0 WebView2' });
    p.fireLoad();
    assert.deepEqual(p.registered, []);
});

test('no worker in the desktop app when its bridge arrives just before load', () => {
    const p = load({ pywebviewAtLoad: true });
    p.fireLoad();
    assert.deepEqual(p.registered, []);
});
