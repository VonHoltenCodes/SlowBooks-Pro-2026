// Someone is at the screen (#1991): while a key is pressed or the pointer
// is used, with the tab showing and someone signed in, the page tells the
// server with one small read, at most every five minutes. AtTheScreen is
// run as app.js has it, with a stand-in document, clock and fetch.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const APP = fs.readFileSync(path.join(__dirname, '../../app/static/js/app.js'), 'utf8');

function page() {
    const start = APP.indexOf('const AtTheScreen = {');
    assert.ok(start >= 0, 'AtTheScreen is in app.js');
    const source = APP.slice(start, APP.indexOf('\n};\n', start) + 4);
    const world = { now: 1_000_000, asked: [], listeners: {}, visible: 'visible', fail: false };
    const context = {
        document: {
            get visibilityState() { return world.visible; },
            addEventListener: (name, fn) => { (world.listeners[name] = world.listeners[name] || []).push(fn); },
        },
        Date: { now: () => world.now },
        fetch: (url, options) => {
            world.asked.push({ url, options });
            if (world.fail) return Promise.reject(new Error('offline'));
            return Promise.resolve({ ok: true });
        },
    };
    vm.createContext(context);
    vm.runInContext(`${source}\nthis.AtTheScreen = AtTheScreen;`, context);
    world.at = context.AtTheScreen;
    world.press = (name = 'keydown') => world.listeners[name].forEach((fn) => fn({}));
    return world;
}

const MINUTE = 60 * 1000;

test('nothing is sent before someone is signed in', () => {
    const w = page();
    assert.deepEqual(w.listeners, {});
    w.at.note();
    assert.equal(w.asked.length, 0);
});

test('a key or the pointer sends one read, with the sign-in', () => {
    const w = page();
    w.at.start();
    assert.deepEqual(Object.keys(w.listeners).sort(), ['keydown', 'pointerdown']);
    w.press('keydown');
    assert.equal(w.asked.length, 1);
    assert.equal(w.asked[0].url, '/api/system/activity');
    assert.equal(w.asked[0].options.credentials, 'same-origin');
    assert.equal(w.asked[0].options.method, undefined);
});

test('at most once every five minutes, however much is typed', () => {
    const w = page();
    w.at.start();
    for (let i = 0; i < 500; i++) { w.press(i % 2 ? 'keydown' : 'pointerdown'); w.now += 500; }
    assert.equal(w.asked.length, 1);
    w.now += 2 * MINUTE;
    w.press();
    assert.equal(w.asked.length, 2);
    w.now += 5 * MINUTE - 1;
    w.press();
    assert.equal(w.asked.length, 2);
    w.now += 1;
    w.press('pointerdown');
    assert.equal(w.asked.length, 3);
});

test('no input, no request: an open page left alone says nothing', () => {
    const w = page();
    w.at.start();
    w.now += 60 * MINUTE;
    assert.equal(w.asked.length, 0);
});

test('a tab that is not showing sends nothing', () => {
    const w = page();
    w.at.start();
    w.visible = 'hidden';
    w.press();
    assert.equal(w.asked.length, 0);
    w.visible = 'visible';
    w.press();
    assert.equal(w.asked.length, 1);
});

test('signed out again, nothing is sent; starting twice listens once', () => {
    const w = page();
    w.at.start();
    w.at.start();
    assert.equal(w.listeners.keydown.length, 1);
    w.at.stop();
    w.press();
    assert.equal(w.asked.length, 0);
    w.at.start();
    w.press();
    assert.equal(w.asked.length, 1);
});

test('a request that fails is nobody\'s concern', async () => {
    const w = page();
    w.fail = true;
    w.at.start();
    w.press();
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(w.asked.length, 1);
});
