// #1411: on every line grid, a line can be inserted above or below the line
// the keyboard is on (a button on each line, and Alt+Enter / Alt+Shift+Enter),
// and a long description can be read whole while its box has the keyboard.
// The page's rows are stood in for by a small tree.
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

// a table body of rows named by a letter, each with its insert buttons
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
            'insert-above': { disabled: false, offsetParent: {}, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } },
            insert: { disabled: false, offsetParent: {}, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } },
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
        };
        return row;
    };
    tbody.make = make;
    tbody.children = names.map(make);
    return tbody;
}
const names = tbody => tbody.children.map(r => r.name);

// a key press from a field on `row`
function key(row, opts = {}) {
    const e = {
        key: 'Enter', altKey: true, shiftKey: false, ctrlKey: false, metaKey: false,
        isComposing: false, defaultPrevented: false, repeat: false, prevented: false, stopped: false,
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

test('a new line is slotted in above the line it was asked for, under that line\'s neighbour', () => {
    const { LineOrder } = module_();
    const t = body(['a', 'b', 'c']);
    const handed = [];
    LineOrder._opts.set(t, { add: (under) => { handed.push(under && under.name); t.children.push(t.make('new')); } });
    LineOrder.insertAbove(t, t.children[1]);
    assert.deepEqual(names(t), ['a', 'new', 'b', 'c']);
    // at the top: the line goes first, and the add function is handed the
    // line it goes before (there is none above it)
    LineOrder.insertAbove(t, t.children[0]);
    assert.deepEqual(names(t), ['new', 'a', 'new', 'b', 'c']);
    assert.deepEqual(handed, ['a', 'a']);
    // above the last line
    LineOrder.insertAbove(t, t.children[4]);
    assert.deepEqual(names(t), ['new', 'a', 'new', 'b', 'new', 'c']);
    // a grid with no add function inserts nothing
    const bare = body(['x']);
    assert.equal(LineOrder.insertAbove(bare, bare.children[0]), null);
    assert.deepEqual(names(bare), ['x']);
});

test('a line inserted above goes above the line, not between it and the rows that belong to it', () => {
    const { LineOrder } = module_();
    const t = body(['a', 'b', 'b-part', 'c']);
    t.children[2].hasAttribute = n => n === 'data-line-part';
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')) });
    LineOrder.insertAbove(t, t.children[1]);
    assert.deepEqual(names(t), ['a', 'new', 'b', 'b-part', 'c']);
    // above the line after the part: under the part, which stays with b
    LineOrder.insertAbove(t, t.children[4]);
    assert.deepEqual(names(t), ['a', 'new', 'b', 'b-part', 'new', 'c']);
    assert.deepEqual(Array.from(LineOrder.rows(t), r => r.name), ['a', 'new', 'b', 'new', 'c']);
});

test('each line has Insert line above and Insert line below, with their keys, offered only to an edit', () => {
    const { LineOrder } = module_();
    const html = LineOrder.cellHtml();
    assert.match(html, /data-write data-line-order="insert-above" aria-label="Insert line above" aria-keyshortcuts="Alt\+Shift\+Enter" title="Insert line above \(Alt\+Shift\+Enter\)"/);
    assert.match(html, /data-write data-line-order="insert" aria-label="Insert line below" aria-keyshortcuts="Alt\+Enter" title="Insert line below \(Alt\+Enter\)"/);
    // the same button style as the move buttons; the glyph is for the eye
    assert.equal((html.match(/class="btn btn-sm btn-secondary line-order-insert"/g) || []).length, 2);
    assert.match(html, /<span aria-hidden="true">\+&#8593;<\/span>/);
    assert.match(html, /<span aria-hidden="true">\+&#8595;<\/span>/);
    // above comes before below, and Remove line stays last
    const withRemove = LineOrder.cellHtml(true);
    assert.ok(withRemove.indexOf('insert-above') < withRemove.indexOf('"insert"'));
    assert.ok(withRemove.indexOf('"insert"') < withRemove.indexOf('"remove"'));
});

test('on a Mac the insert keys read as Option keys; the ARIA token stays Alt', () => {
    const { LineOrder } = module_({ App: { isMac: () => true } });
    const html = LineOrder.cellHtml();
    assert.match(html, /aria-keyshortcuts="Alt\+Shift\+Enter" title="Insert line above \(⌥⇧Return\)"/);
    assert.match(html, /aria-keyshortcuts="Alt\+Enter" title="Insert line below \(⌥Return\)"/);
});

test('the insert buttons are named by the line they are on, after every change', () => {
    const { LineOrder } = module_();
    const t = body(['a', 'b', 'c']);
    LineOrder.refresh(t);
    assert.deepEqual(t.children.map(r => r.buttons['insert-above'].attrs['aria-label']),
        ['Insert line above, line 1', 'Insert line above, line 2', 'Insert line above, line 3']);
    assert.deepEqual(t.children.map(r => r.buttons.insert.attrs['aria-label']),
        ['Insert line below, line 1', 'Insert line below, line 2', 'Insert line below, line 3']);
    LineOrder.moveRow(t.children[2], -1);
    LineOrder.refresh(t);
    assert.equal(t.children[1].name, 'c');
    assert.equal(t.children[1].buttons.insert.attrs['aria-label'], 'Insert line below, line 2');
});

test('Alt+Enter inserts below the line the keyboard is on, Alt+Shift+Enter above it', () => {
    const { LineOrder } = module_();
    const t = body(['a', 'b', 'c']);
    let changed = 0;
    const focused = [];
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')) });
    LineOrder._changed = () => { changed++; };
    LineOrder.focusFirst = row => focused.push(row && row.name);
    const below = key(t.children[1]);
    assert.equal(LineOrder.onKey(below), true);
    assert.deepEqual(names(t), ['a', 'b', 'new', 'c']);
    assert.ok(below.prevented && below.stopped);
    const above = key(t.children[0], { shiftKey: true });
    assert.equal(LineOrder.onKey(above), true);
    assert.deepEqual(names(t), ['new', 'a', 'b', 'new', 'c']);
    assert.equal(changed, 2);
    assert.deepEqual(focused, ['new', 'new']);
    // a key held down inserts one line, not one for every repeat
    assert.equal(LineOrder.onKey(key(t.children[0], { repeat: true })), true);
    assert.equal(t.children.length, 5);
});

test('the insert keys do nothing where the line\'s button cannot be pressed, or where the key is another\'s', () => {
    const { LineOrder } = module_();
    const t = body(['a', 'b']);
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')) });
    LineOrder._changed = () => {};
    LineOrder.focusFirst = () => {};
    const untouched = (e, why) => {
        assert.equal(LineOrder.onKey(e), false, why);
        assert.equal(e.prevented, false, why);
        assert.deepEqual(names(t), ['a', 'b'], why);
    };
    // a locked document's lines (disabled) and a read-only sign-in's (hidden)
    t.children[0].buttons.insert.disabled = true;
    untouched(key(t.children[0]), 'disabled');
    t.children[0].buttons.insert.disabled = false;
    t.children[0].buttons['insert-above'].offsetParent = null;
    untouched(key(t.children[0], { shiftKey: true }), 'hidden');
    t.children[0].buttons['insert-above'].offsetParent = {};
    // the save key, plain Enter, and Enter with Ctrl or ⌘ are not these keys
    untouched(key(t.children[0], { altKey: false }), 'plain Enter');
    untouched(key(t.children[0], { ctrlKey: true }), 'Ctrl+Alt+Enter');
    untouched(key(t.children[0], { metaKey: true }), 'Alt+⌘Return');
    untouched(key(t.children[0], { key: 'ArrowDown' }), 'Alt+↓ opens a picker');
    untouched(key(t.children[0], { isComposing: true }), 'an input method at work');
    untouched(key(t.children[0], { defaultPrevented: true }), 'taken already');
    // something else open on the line (a Split chooser's button) keeps its keys
    const open = key(t.children[0]);
    open.target = { closest: () => t.children[0], getAttribute: n => (n === 'aria-expanded' ? 'true' : null) };
    untouched(open, 'open control');
    // a key that is neither Return nor Enter, whatever it types
    untouched(key(t.children[0], { key: 'Dead', code: 'KeyE' }), 'Option+E');
    // a grid the module was not attached to (an expense's lines)
    const other = body(['x']);
    const e = key(other.children[0]);
    assert.equal(LineOrder.onKey(e), false);
    assert.deepEqual(names(other), ['x']);
});

test('#1486: both insert keys work from a line\'s type-ahead, its list open or not', () => {
    // a click in the Item box opens its list (combobox.js); the keys used to
    // do nothing from it then
    const calls = [];
    const box = { closest: () => null, getAttribute: n => (n === 'aria-expanded' ? 'true' : null) };
    const picker = {
        box, active: -1, shown: [{ name: 'Labor' }],
        _accept(it) { calls.push(['accept', it.name]); box.getAttribute = () => null; },
        _revert() { calls.push(['revert']); box.getAttribute = () => null; },
    };
    const Combobox = { _open: picker };
    const { LineOrder } = module_({ Combobox });
    const t = body(['a', 'b']);
    box.closest = sel => (sel === 'tr' ? t.children[1] : null);
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')) });
    LineOrder._changed = () => {};
    LineOrder.focusFirst = () => {};
    // Alt+Shift+Enter (⌥⇧Return) with the list open: the list closes as Tab
    // closes it, going back to what was chosen, and a line goes in above
    const above = key(t.children[1], { shiftKey: true, target: box });
    assert.equal(LineOrder.onKey(above), true);
    assert.ok(above.prevented && above.stopped);
    assert.deepEqual(names(t), ['a', 'new', 'b']);
    assert.deepEqual(calls, [['revert']]);
    // a name highlighted in the list is taken, as Tab takes it
    box.getAttribute = n => (n === 'aria-expanded' ? 'true' : null);
    picker.active = 0;
    const below = key(t.children[2], { target: box });
    box.closest = sel => (sel === 'tr' ? t.children[2] : null);
    assert.equal(LineOrder.onKey(below), true);
    assert.deepEqual(names(t), ['a', 'new', 'b', 'new']);
    assert.deepEqual(calls, [['revert'], ['accept', 'Labor']]);
    // the list closed (no Combobox._open): the keys work as from any field
    Combobox._open = null;
    assert.equal(LineOrder.onKey(key(t.children[2], { shiftKey: true, target: box })), true);
    assert.deepEqual(names(t), ['a', 'new', 'new', 'b', 'new']);
    // a key held down closes nothing and inserts nothing more
    Combobox._open = picker;
    box.getAttribute = n => (n === 'aria-expanded' ? 'true' : null);
    assert.equal(LineOrder.onKey(key(t.children[3], { shiftKey: true, target: box, repeat: true })), true);
    assert.equal(t.children.length, 5);
    assert.equal(calls.length, 2);
});

test('#1486: the insert keys are known by the Return key itself, whatever Option and Shift make it type', () => {
    const { LineOrder } = module_();
    const t = body(['a', 'b']);
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')) });
    LineOrder._changed = () => {};
    LineOrder.focusFirst = () => {};
    // the key reports the Return key by its code, not as "Enter"
    assert.equal(LineOrder.onKey(key(t.children[1], { shiftKey: true, key: 'Unidentified', code: 'Enter' })), true);
    assert.deepEqual(names(t), ['a', 'new', 'b']);
    // the keypad's Enter is the same key
    assert.equal(LineOrder.onKey(key(t.children[0], { key: 'Unidentified', code: 'NumpadEnter' })), true);
    assert.deepEqual(names(t), ['a', 'new', 'new', 'b']);
});

test('the amount calculator\'s tape keeps Alt+Enter', () => {
    const tape = { closest: () => null, getAttribute: () => null };
    const { LineOrder } = module_({ QuickMath: { _open: { input: tape } } });
    const t = body(['a']);
    LineOrder._opts.set(t, { add: () => t.children.push(t.make('new')) });
    const e = key(t.children[0], { target: tape });
    assert.equal(LineOrder.onKey(e), false);
    assert.equal(t.children.length, 1);
});

// ---- a long description, read whole --------------------------------------

function page() {
    const made = [];
    const document = {
        activeElement: null,
        createElement(tag) {
            const el = {
                tag, attrs: {}, textContent: '', removed: false, className: '',
                classList: { contains(c) { return el.className.split(' ').includes(c); } },
                setAttribute(k, v) { this.attrs[k] = v; },
                addEventListener() {},
                remove() { this.removed = true; box._next = null; },
            };
            made.push(el);
            return el;
        },
    };
    const rowClasses = new Set();
    const row = {
        classList: { add: c => rowClasses.add(c), remove: c => rowClasses.delete(c) },
        querySelector: () => (box._next ? box._next : null),
    };
    const box = {
        value: '', title: '', dataset: {}, disabled: false, scrollWidth: 100, clientWidth: 100, _next: null,
        get nextElementSibling() { return this._next; },
        insertAdjacentElement(where, el) { this._next = el; },
        closest: sel => (sel === 'tr' ? row : null),
        removeAttribute(k) { if (k === 'title') this.title = ''; },
        focus() { document.activeElement = this; },
    };
    return { document, box, made, rowClasses };
}

test('a description that fits shows no copy and no tooltip', () => {
    const { document, box } = page();
    const { LineDesc } = module_({ document });
    box.value = 'Labor';
    LineDesc.show(box);
    assert.equal(box._next, null);
    LineDesc.tip(box);
    assert.equal(box.title, '');
});

test('a description wider than its box is shown whole under it while it has the keyboard', () => {
    const { document, box, rowClasses } = page();
    const { LineDesc } = module_({ document });
    box.value = 'Remove and replace the water heater, haul away the old unit, permit included';
    box.scrollWidth = 420;
    box.focus();
    LineDesc.show(box);
    const full = box._next;
    assert.ok(full, 'the copy is drawn');
    assert.equal(full.className, 'line-desc-full');
    assert.equal(full.attrs['aria-hidden'], 'true');  // the box's value is what a screen reader reads
    assert.equal(full.textContent, box.value);
    assert.ok(rowClasses.has('line-desc-open'));
    // the copy follows the typing
    box.value += ' (two trips)';
    LineDesc.show(box);
    assert.equal(box._next, full);
    assert.equal(full.textContent, box.value);
    // cut back to fit: the copy goes
    box.value = 'Water heater';
    box.scrollWidth = 100;
    LineDesc.show(box);
    assert.equal(full.removed, true);
    assert.ok(!rowClasses.has('line-desc-open'));
    // leaving the box takes it away
    box.value = 'Remove and replace the water heater, haul away the old unit, permit included';
    box.scrollWidth = 420;
    LineDesc.show(box);
    LineDesc.hide(box);
    assert.equal(box._next, null);
    assert.ok(!rowClasses.has('line-desc-open'));
});

test('a pointer on a long description gets it whole as a tooltip, never over the page\'s own', () => {
    const { document, box } = page();
    const { LineDesc } = module_({ document });
    box.value = 'Remove and replace the water heater, haul away the old unit, permit included';
    box.scrollWidth = 420;
    LineDesc.tip(box);
    assert.equal(box.title, box.value);
    assert.equal(box.dataset.descTip, '1');
    // once it fits, the tooltip goes
    box.value = 'Water heater';
    box.scrollWidth = 100;
    LineDesc.tip(box);
    assert.equal(box.title, '');
    // a tooltip the page wrote is left alone
    box.title = 'From the estimate';
    box.value = 'Remove and replace the water heater, haul away the old unit, permit included';
    box.scrollWidth = 420;
    LineDesc.tip(box);
    assert.equal(box.title, 'From the estimate');
    // a disabled box (a locked document) shows no copy, but keeps its tooltip
    const other = page();
    const mod = module_({ document: other.document });
    other.box.disabled = true;
    other.box.value = box.value;
    other.box.scrollWidth = 420;
    mod.LineDesc.show(other.box);
    assert.equal(other.box._next, null);
    mod.LineDesc.tip(other.box);
    assert.equal(other.box.title, box.value);
});

test('the description box stays a one-line box on every grid; no form draws a text area for it', () => {
    const dir = path.join(__dirname, '../../app/static/js');
    for (const f of fs.readdirSync(dir).filter(n => n.endsWith('.js'))) {
        const src = fs.readFileSync(path.join(dir, f), 'utf8');
        assert.doesNotMatch(src, /<textarea[^>]*class="line-desc/, f);
    }
    assert.match(SRC, /SEL: 'input\.line-desc'/);
});
