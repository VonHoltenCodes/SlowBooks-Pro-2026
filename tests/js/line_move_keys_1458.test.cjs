// #1458: a line moves up or down from the keyboard, beside the insert
// keys (#1411). Alt+Shift+ArrowUp moves the line the keyboard is on up one
// place and Alt+Shift+ArrowDown down one, on any field or button of a line
// of an attached grid; the move buttons carry the keys too. At the ends,
// on a locked/read-only line, or where the key is another's (Alt+ArrowDown
// and Alt+ArrowUp without Shift open and close a type-ahead picker's list),
// nothing happens.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/line_order.js'), 'utf8');

function module_(extra = {}) {
    const context = { document: {}, setTimeout, ...extra };
    vm.createContext(context);
    return vm.runInContext(SRC + '\n;({ LineOrder, LineDesc })', context);
}

function button() {
    return {
        disabled: false, offsetParent: {}, attrs: {},
        setAttribute(k, v) { this.attrs[k] = v; },
    };
}

function body(names) {
    const tbody = {
        children: [],
        get lastElementChild() { return this.children[this.children.length - 1] || null; },
        removeChild(node) { this.children = this.children.filter(c => c !== node); },
        insertBefore(node, ref) {
            this.children = this.children.filter(c => c !== node);
            const at = ref ? this.children.indexOf(ref) : this.children.length;
            this.children.splice(at, 0, node);
        },
    };
    const make = name => {
        const buttons = {
            up: button(),
            down: button(),
            'insert-above': button(),
            insert: button(),
        };
        const row = {
            name, parentNode: tbody, tagName: 'TR', buttons,
            get previousElementSibling() { return tbody.children[tbody.children.indexOf(this) - 1] || null; },
            get nextElementSibling() { return tbody.children[tbody.children.indexOf(this) + 1] || null; },
            querySelector(sel) {
                const m = /data-line-order="([\w-]+)"/.exec(sel);
                if (m) return buttons[m[1]] || null;
                if (sel === '.line-order-cell') return {};
                return null;
            },
            querySelectorAll() { return []; },
        };
        return row;
    };
    tbody.make = make;
    tbody.children = names.map(make);
    return tbody;
}
const names = tbody => tbody.children.map(r => r.name);

function key(row, opts = {}) {
    const e = {
        key: 'ArrowUp', code: 'ArrowUp', altKey: true, shiftKey: true, ctrlKey: false,
        metaKey: false, isComposing: false, defaultPrevented: false, repeat: false,
        prevented: false, stopped: false,
        preventDefault() { this.prevented = true; },
        stopPropagation() { this.stopped = true; },
        ...opts,
    };
    e.target = e.target || {
        closest: sel => (sel === 'tr' ? row : null),
        getAttribute: () => null,
    };
    return e;
}

function ready(names_, extra = {}) {
    const mod = module_(extra);
    const t = body(names_);
    LineOrder = mod.LineOrder;
    let changed = 0;
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')), changed: () => { changed++; } });
    LineOrder.refresh(t);
    return { LineOrder, t, changed: () => changed };
}

// `LineOrder` is reassigned for each ready() tree by the caller.
let LineOrder;

test('the move buttons carry Alt+Shift+ArrowUp and Alt+Shift+ArrowDown, named in title and aria', () => {
    const { LineOrder } = module_();
    const html = LineOrder.cellHtml();
    assert.match(html, /data-line-order="up" aria-label="Move line up" aria-keyshortcuts="Alt\+Shift\+ArrowUp" title="Move line up \(Alt\+Shift\+↑\)"/);
    assert.match(html, /data-line-order="down" aria-label="Move line down" aria-keyshortcuts="Alt\+Shift\+ArrowDown" title="Move line down \(Alt\+Shift\+↓\)"/);
});

test('on a Mac the move keys read as Option+Shift arrows; the ARIA token stays Alt', () => {
    const { LineOrder } = module_({ App: { isMac: () => true } });
    const html = LineOrder.cellHtml();
    assert.match(html, /aria-keyshortcuts="Alt\+Shift\+ArrowUp" title="Move line up \(⌥⇧↑\)"/);
    assert.match(html, /aria-keyshortcuts="Alt\+Shift\+ArrowDown" title="Move line down \(⌥⇧↓\)"/);
});

test('Alt+Shift+ArrowUp moves the line up and Alt+Shift+ArrowDown moves it down, keeping the keyboard on its row', () => {
    const { LineOrder, t, changed } = ready(['a', 'b', 'c']);
    const e = key(t.children[1], { key: 'ArrowUp' });
    assert.equal(LineOrder.onKey(e), true);
    assert.deepEqual(names(t), ['b', 'a', 'c']);
    assert.ok(e.prevented && e.stopped);
    assert.equal(changed(), 1);
    const down = key(t.children[0], { key: 'ArrowDown', code: 'ArrowDown' });
    assert.equal(LineOrder.onKey(down), true);
    assert.deepEqual(names(t), ['a', 'b', 'c']);
    // a key held down does one move, not one for every repeat
    assert.equal(LineOrder.onKey(key(t.children[1], { key: 'ArrowUp', repeat: true })), true);
    assert.deepEqual(names(t), ['a', 'b', 'c']);
    assert.equal(changed(), 2);
});

test('the move keys do nothing at the ends, where the button cannot be pressed, or where the key is another\'s', () => {
    const { LineOrder, t, changed } = ready(['a', 'b']);
    const untouched = (e, why) => {
        assert.equal(LineOrder.onKey(e), false, why);
        assert.equal(e.prevented, false, why);
        assert.deepEqual(names(t), ['a', 'b'], why);
    };
    // the arrows refreshed disabled at the ends
    untouched(key(t.children[0], { key: 'ArrowUp' }), 'top line');
    untouched(key(t.children[1], { key: 'ArrowDown', code: 'ArrowDown' }), 'bottom line');
    // a locked document's lines (disabled) and a read-only sign-in's (hidden)
    t.children[1].buttons.up.disabled = true;
    untouched(key(t.children[1], { key: 'ArrowUp' }), 'disabled');
    t.children[1].buttons.up.disabled = false;
    t.children[1].buttons.up.offsetParent = null;
    untouched(key(t.children[1], { key: 'ArrowUp' }), 'hidden');
    t.children[1].buttons.up.offsetParent = {};
    // the save key, Ctrl/⌘+Alt, and arrows without Alt are not these keys
    untouched(key(t.children[1], { altKey: false }), 'Shift+ArrowUp');
    // Alt+ArrowUp / Alt+ArrowDown without Shift are a type-ahead picker's
    // (open its list; take the highlighted name and close it)
    untouched(key(t.children[1], { shiftKey: false }), 'Alt+ArrowUp');
    untouched(key(t.children[0], { key: 'ArrowDown', code: 'ArrowDown', shiftKey: false }), 'Alt+ArrowDown');
    untouched(key(t.children[1], { ctrlKey: true }), 'Ctrl+Alt+ArrowUp');
    untouched(key(t.children[1], { metaKey: true }), 'Alt+⌘ArrowUp');
    untouched(key(t.children[1], { altKey: false, key: 'Enter', code: 'Enter' }), 'plain Enter');
    untouched(key(t.children[1], { key: 'ArrowUp', isComposing: true }), 'an input method at work');
    untouched(key(t.children[1], { key: 'ArrowUp', defaultPrevented: true }), 'taken already');
    // a grid the module was not attached to
    const other = body(['x', 'y']);
    const e = key(other.children[1]);
    assert.equal(LineOrder.onKey(e), false);
    assert.deepEqual(names(other), ['x', 'y']);
    assert.equal(changed(), 0);
});

test('#1486: move keys work from a line\'s type-ahead, its list open or not', () => {
    const calls = [];
    const box = { closest: () => null, getAttribute: n => (n === 'aria-expanded' ? 'true' : null) };
    const picker = {
        box, active: -1, shown: [{ name: 'Labor' }],
        _accept(it) { calls.push(['accept', it.name]); box.getAttribute = () => null; },
        _revert() { calls.push(['revert']); box.getAttribute = () => null; },
    };
    const { LineOrder, t } = ready(['a', 'b'], { Combobox: { _open: picker } });
    box.closest = sel => (sel === 'tr' ? t.children[1] : null);
    assert.equal(LineOrder.onKey(key(t.children[1], { key: 'ArrowUp', target: box })), true);
    assert.deepEqual(names(t), ['b', 'a']);
    assert.deepEqual(calls, [['revert']]);
    box.getAttribute = n => (n === 'aria-expanded' ? 'true' : null);
    picker.active = 0;
    box.closest = sel => (sel === 'tr' ? t.children[0] : null);
    assert.equal(LineOrder.onKey(key(t.children[0], { key: 'ArrowDown', code: 'ArrowDown', target: box })), true);
    assert.deepEqual(names(t), ['a', 'b']);
    assert.deepEqual(calls, [['revert'], ['accept', 'Labor']]);
});
