// The About box is not drawn while the page loads once its terms have been
// read on this computer (start_splash.js): <html> is marked before the first
// paint, and only then. The key is the one bootstrap.js records the terms
// under.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function run(localStorage) {
    const html = { className: 'pwa-standalone' };
    const window = {};
    if (localStorage !== undefined) {
        Object.defineProperty(window, 'localStorage', typeof localStorage === 'function'
            ? { get: localStorage }
            : { value: localStorage });
    }
    vm.runInNewContext(fs.readFileSync(path.join(JS, 'start_splash.js'), 'utf8'),
        { window, document: { documentElement: html } });
    return html.className;
}

test('the terms read on this computer: the page is marked', () => {
    const store = { getItem: k => (k === 'slowbooks.license_ack' ? '2.0' : null) };
    assert.equal(run(store), 'pwa-standalone start-splash-seen');
});

test('an older version of the terms still marks it: bootstrap.js opens the box for the new one', () => {
    assert.equal(run({ getItem: () => '1.0' }), 'pwa-standalone start-splash-seen');
});

test('the terms never read: no mark, and the box is drawn as before', () => {
    assert.equal(run({ getItem: () => null }), 'pwa-standalone');
});

test('no storage at all, or storage that refuses: no mark and no error', () => {
    assert.equal(run(undefined), 'pwa-standalone');
    assert.equal(run(() => { throw new Error('refused'); }), 'pwa-standalone');
});

test('the key is the one bootstrap.js keeps, and bootstrap.js takes the mark off', () => {
    const boot = fs.readFileSync(path.join(JS, 'bootstrap.js'), 'utf8');
    assert.ok(boot.includes("const ACK_KEY = 'slowbooks.license_ack';"));
    const hides = boot.indexOf("splash.classList.add('hidden');");
    const off = boot.indexOf("document.documentElement.classList.remove('start-splash-seen');");
    assert.ok(hides > 0 && off > hides, 'the mark comes off after the box is put away');
});
