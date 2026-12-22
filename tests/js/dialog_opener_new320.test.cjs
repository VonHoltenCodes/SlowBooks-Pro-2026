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
const KEEP_START = UTILS.indexOf('function _confirmKeepsOpener(');
const KEEP = UTILS.slice(KEEP_START, UTILS.indexOf('\n}\n', KEEP_START) + 3);
const CODE = UTILS.slice(START, END) + KEEP;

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
    vm.runInContext(CODE + '\nthis.dialogOpener = dialogOpener; this.confirmKeepsOpener = _confirmKeepsOpener;', ctx);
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

// NEW-324 (round 3, the Mac): the browser's own question, asked from a
// button the mouse pressed and answered Cancel, left the keyboard on the
// page. Every confirm() goes through _confirmKeepsOpener.
function asking(t, answer) {
    const later = [];
    const focused = [];
    const confirm = t.ctx.confirmKeepsOpener((message) => { asking.said = message; return answer; }, (fn) => later.push(fn));
    const button = (opts) => {
        const b = t.add('button', { parent: t.body, control: true, ...opts });
        b.focus = () => { focused.push(b); t.document.activeElement = b; };
        return b;
    };
    return { confirm, later, focused, button };
}

test("the browser's question gives the keyboard to the button the mouse pressed, whatever the answer", () => {
    for (const answer of [false, true]) {
        const t = context();
        const a = asking(t, answer);
        const voidBtn = a.button();
        t.fire('pointerdown', { target: voidBtn });
        t.fire('click', { target: voidBtn, isTrusted: true });
        assert.equal(a.confirm('Void this bill?'), answer);
        assert.equal(asking.said, 'Void this bill?');
        assert.deepEqual(a.focused, [voidBtn]);
        // the later look finds it focused and does nothing more
        a.later.forEach(fn => fn());
        assert.deepEqual(a.focused, [voidBtn]);
    }
});

test('the Mac app: the window takes the keyboard a moment after the answer, and the button gets it then', () => {
    const t = context();
    const a = asking(t, false);
    const voidBtn = a.button();
    t.fire('pointerdown', { target: voidBtn });
    a.confirm('Void this bill?');
    t.document.activeElement = t.body;  // the panel's closing took it away again
    a.later.forEach(fn => fn());
    assert.deepEqual(a.focused, [voidBtn, voidBtn]);
});

test('a focused control keeps the keyboard, a control gone gets none, and a question nothing pressed leaves the page alone', () => {
    // Chromium focused the clicked button: nothing is moved
    let t = context();
    let a = asking(t, false);
    const voidBtn = a.button();
    t.fire('pointerdown', { target: voidBtn });
    t.document.activeElement = voidBtn;
    a.confirm('Void this bill?');
    a.later.forEach(fn => fn());
    assert.deepEqual(a.focused, []);
    // answered Yes, the list was drawn again without the button
    t = context();
    a = asking(t, true);
    const gone = a.button();
    t.fire('pointerdown', { target: gone });
    const confirm = t.ctx.confirmKeepsOpener(() => { t.inDoc.delete(gone); return true; }, (fn) => a.later.push(fn));
    assert.equal(confirm('Void this bill?'), true);
    a.later.forEach(fn => fn());
    assert.deepEqual(a.focused, []);
    // something else took the keyboard meanwhile (a dialog the answer opened)
    t = context();
    a = asking(t, true);
    const btn = a.button();
    const field = a.button();
    t.fire('pointerdown', { target: btn });
    const moved = t.ctx.confirmKeepsOpener(() => { t.document.activeElement = field; return true; }, (fn) => a.later.push(fn));
    moved('Go on?');
    a.later.forEach(fn => fn());
    assert.deepEqual(a.focused, []);
    // no press at all (a question a timer asks)
    t = context();
    a = asking(t, false);
    a.confirm('Still there?');
    a.later.forEach(fn => fn());
    assert.deepEqual(a.focused, []);
});

test("the page's confirm is the wrapped one, installed once", () => {
    assert.match(UTILS, /window\.confirm = kept;/);
    assert.match(UTILS, /!window\.confirm\._keepsOpener/);
    assert.match(UTILS, /_confirmKeepsOpener\(window\.confirm\.bind\(window\), \(fn\) => setTimeout\(fn, 0\)\)/);
});
