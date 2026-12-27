// NEW-320 (2.33.1 gate round 2): a dialog opened with the mouse gives the
// keyboard back to its button on the Mac too. WebKit does not focus a
// clicked button, so openModal found the page's body focused and closing
// the dialog left the keyboard there. dialogOpener() in utils.js answers
// with the control last pressed in that case. Drives the real code.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const UTILS = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
const START = UTILS.indexOf('let _pressed = null;');
const END = UTILS.indexOf('\n}\n', UTILS.indexOf('function dialogOpener()')) + 3;
const CODE = UTILS.slice(START, END);

// a tiny document: elements with closest / contains / matches enough for
// the code's questions
function el(tag, { parent = null, control = false } = {}) {
    const e = {
        tag, parent, control,
        closest(sel) {
            for (let n = this; n; n = n.parent) if (n.control && sel.includes('button')) return n;
            return null;
        },
        contains(other) {
            for (let n = other; n; n = n.parent) if (n === this) return true;
            return false;
        },
        matches() { return this.control; },
    };
    return e;
}

function context() {
    const listeners = {};
    const body = el('body');
    const html = el('html');
    const inDoc = new Set([body, html]);
    let now = 1000;
    const document = {
        body, documentElement: html, activeElement: body,
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
        contains: (n) => inDoc.has(n),
    };
    const ctx = { document, Date: { now: () => now } };
    vm.createContext(ctx);
    vm.runInContext(CODE + '\nthis.dialogOpener = dialogOpener;', ctx);
    const fire = (type, ev) => (listeners[type] || []).forEach(fn => fn(ev));
    const add = (tag, opts) => { const e = el(tag, opts); inDoc.add(e); return e; };
    return { ctx, document, body, fire, add, inDoc, tick: (ms) => { now += ms; } };
}

test('a clicked button WebKit left unfocused opens the dialog', () => {
    const t = context();
    const row = t.add('tr', { parent: t.body });
    const view = t.add('button', { parent: row, control: true });
    const word = t.add('span', { parent: view });  // the press lands on its words
    t.fire('pointerdown', { target: word });
    t.fire('click', { target: word, isTrusted: true });
    assert.equal(t.ctx.dialogOpener(), view);
    // one press, one dialog
    assert.equal(t.ctx.dialogOpener(), t.body);
});

test('where the browser focused the control (Chromium), it is the opener as before', () => {
    const t = context();
    const view = t.add('button', { parent: t.body, control: true });
    const other = t.add('button', { parent: t.body, control: true });
    t.fire('pointerdown', { target: view });
    t.document.activeElement = view;
    assert.equal(t.ctx.dialogOpener(), view);
    // a focused control is never overruled by a press elsewhere
    t.fire('pointerdown', { target: other });
    t.document.activeElement = view;
    assert.equal(t.ctx.dialogOpener(), view);
});

test('a scrolling box that took focus around the control gives way to it; a focused field does not', () => {
    const t = context();
    const box = t.add('div', { parent: t.body });
    const view = t.add('button', { parent: box, control: true });
    t.fire('pointerdown', { target: view });
    t.document.activeElement = box;
    assert.equal(t.ctx.dialogOpener(), view);
    const field = t.add('input', { parent: t.body, control: true });
    t.fire('pointerdown', { target: view });
    t.document.activeElement = field;
    assert.equal(t.ctx.dialogOpener(), field);
});

test('a stale press, a key since, or a control gone: as before', () => {
    const t = context();
    const view = t.add('button', { parent: t.body, control: true });
    t.fire('pointerdown', { target: view });
    t.tick(10000);
    assert.equal(t.ctx.dialogOpener(), t.body);
    t.fire('pointerdown', { target: view });
    t.fire('keydown', { key: 'Tab' });
    assert.equal(t.ctx.dialogOpener(), t.body);
    // a modifier alone is no key
    t.fire('pointerdown', { target: view });
    t.fire('keydown', { key: 'Shift' });
    assert.equal(t.ctx.dialogOpener(), view);
    t.fire('pointerdown', { target: view });
    t.inDoc.delete(view);
    assert.equal(t.ctx.dialogOpener(), t.body);
    // a press on no control (a table's cell) remembers nothing
    const cell = t.add('td', { parent: t.body });
    t.fire('pointerdown', { target: cell });
    assert.equal(t.ctx.dialogOpener(), t.body);
});

test("a script's click does not replace a person's press; a screen reader's click counts", () => {
    const t = context();
    const view = t.add('button', { parent: t.body, control: true });
    const hidden = t.add('input', { parent: t.body, control: true });
    t.fire('pointerdown', { target: view });
    t.fire('click', { target: hidden, isTrusted: false });
    assert.equal(t.ctx.dialogOpener(), view);
    // VoiceOver's VO-Space: a click with no press, nothing focused
    t.fire('click', { target: view, isTrusted: true });
    assert.equal(t.ctx.dialogOpener(), view);
});
