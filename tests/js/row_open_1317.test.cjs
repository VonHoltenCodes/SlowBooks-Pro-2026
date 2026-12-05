// A list row opens on a double-click and on Enter (#1317). RowOpen
// (row_open.js) is one delegated set of handlers: a double-click on a row,
// off the row's own controls, clicks the row's View button, or its Edit
// button where it has no View; a click selects the row, the arrows move
// the selection and Enter opens it. Tried here against stand-in rows.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

// --- a stand-in for the few parts of the DOM RowOpen asks -----------------

function one(el, sel) {
    // tag, [attr], [attr="value"] and :not([attr="value"]), as CONTROLS has them
    const m = /^([a-z]*)((?:\[[^\]]+\])*)(?::not\(\[([a-z-]+)="([^"]*)"\]\))?$/.exec(sel.trim());
    if (!m) throw new Error(`selector not understood: ${sel}`);
    if (m[1] && el.tagName !== m[1].toUpperCase()) return false;
    for (const a of m[2].match(/\[[^\]]+\]/g) || []) {
        const [, name, value] = /^\[([a-z-]+)(?:="([^"]*)")?\]$/.exec(a);
        if (!el.hasAttribute(name)) return false;
        if (value !== undefined && el.getAttribute(name) !== value) return false;
    }
    if (m[3] && el.getAttribute(m[3]) === m[4]) return false;
    return true;
}

class El {
    constructor(tag, attrs = {}, kids = []) {
        this.tagName = tag.toUpperCase();
        this.attrs = { ...attrs };
        this.children = [];
        this.parentElement = null;
        this.clicks = 0;
        this.hidden = false;
        this.disabled = false;
        this.text = '';
        this.classList = {
            set: new Set(),
            add: (c) => this.classList.set.add(c),
            contains: (c) => this.classList.set.has(c),
        };
        for (const k of kids) this.append(k);
    }
    append(k) {
        if (typeof k === 'string') { this.text += k; return this; }
        k.parentElement = this;
        this.children.push(k);
        return this;
    }
    get textContent() { return this.text + this.children.map(c => c.textContent).join(''); }
    hasAttribute(n) { return Object.hasOwn(this.attrs, n); }
    getAttribute(n) { return this.hasAttribute(n) ? this.attrs[n] : null; }
    setAttribute(n, v) { this.attrs[n] = String(v); }
    matches(sel) { return sel.split(',').some(s => one(this, s)); }
    closest(sel) {
        for (let el = this; el; el = el.parentElement) if (el.matches(sel)) return el;
        return null;
    }
    querySelectorAll(sel) {
        const out = [];
        const walk = (el) => { for (const c of el.children) { if (c.matches(sel)) out.push(c); walk(c); } };
        walk(this);
        return out;
    }
    get nextElementSibling() { return this._beside(1); }
    get previousElementSibling() { return this._beside(-1); }
    _beside(step) {
        const all = this.parentElement ? this.parentElement.children : [];
        return all[all.indexOf(this) + step] || null;
    }
    click() { this.clicks += 1; }
    focus(how) { this.ownerDocument.activeElement = this; this.focusedWith = how; }
}

function load() {
    const listeners = {};
    const document = {
        activeElement: null,
        addEventListener(type, fn) { listeners[type] = fn; },
    };
    const cleared = [];
    const context = {
        document,
        window: { getSelection: () => ({ removeAllRanges: () => cleared.push(1) }) },
        _drawn: (el) => !el.hidden,
    };
    vm.createContext(context);
    const js = fs.readFileSync(path.join(__dirname, '../../app/static/js/row_open.js'), 'utf8');
    vm.runInContext(js + '\nthis.RowOpen = RowOpen;', context);
    return { RowOpen: context.RowOpen, listeners, document, cleared };
}

const button = (label, attrs = {}) => new El('button', attrs, [label]);

// a list of `rows` (each an array of cells' children), in a table body
function table(document, rows) {
    const trs = rows.map(cells => new El('tr', cells.attrs || {}, cells.map(c => new El('td', {}, [].concat(c)))));
    const body = new El('tbody', {}, trs);
    new El('table', {}, [body]);
    const own = (el) => { el.ownerDocument = document; el.children.forEach(own); };
    own(body);
    return trs;
}

function event(target, more = {}) {
    return Object.assign({
        target, button: 0, defaultPrevented: false,
        preventDefault() { this.defaultPrevented = true; },
    }, more);
}

// --- the row's opener -----------------------------------------------------

test('the opener is the View button, and Edit where the row has no View', () => {
    const { RowOpen, document } = load();
    const view = button('View'), edit = button('Edit'), del = button('Delete');
    const [both, editOnly, neither] = table(document, [
        ['INV-1', [edit, view]],
        ['Widget', [button(' Edit '), button('Make inactive')]],
        ['Asset', [del]],
    ]);
    assert.equal(RowOpen.opener(both), view);  // View first, wherever it sits
    assert.equal(RowOpen.opener(editOnly).textContent.trim(), 'Edit');
    assert.equal(RowOpen.opener(neither), null);
    assert.equal(RowOpen.opens(neither), false);
});

test('Details, Open and a longer View label open a row too; a marked control wins', () => {
    const { RowOpen, document } = load();
    const details = button('Details'), open = button('Open'), checklist = button('View Checklist');
    const marked = button('Rates', { 'data-row-open': '' });
    const [emp, saved, onb, own, near] = table(document, [
        ['Employee', [button('Edit'), details]],
        ['Saved report', [open, button('Delete')]],
        ['New hire', [checklist]],
        ['Code', [button('Edit'), marked]],
        ['Not a view', [button('Viewer'), button('Editor')]],
    ]);
    assert.equal(RowOpen.opener(emp), details);
    assert.equal(RowOpen.opener(saved), open);
    assert.equal(RowOpen.opener(onb), checklist);
    assert.equal(RowOpen.opener(own), marked);
    assert.equal(RowOpen.opener(near), null);  // whole words only
});

test('a hidden or disabled button opens nothing: a read-only sign-in keeps its limits', () => {
    const { RowOpen, document } = load();
    const view = button('View'), edit = button('Edit'), locked = button('Edit');
    edit.hidden = true;     // App.hideWriteControls: Edit beside View
    locked.hidden = true;   // an Edit that is the row's only way in
    const off = button('View');
    off.disabled = true;
    const [a, b, c] = table(document, [['Bill', [view, edit]], ['Rule', [locked]], ['Run', [off]]]);
    assert.equal(RowOpen.opener(a), view);
    assert.equal(RowOpen.opener(b), null);
    assert.equal(RowOpen.opener(c), null);
});

test('a button of a table inside the row is not the row\'s own', () => {
    const { RowOpen, document } = load();
    const inner = button('View');
    const nested = new El('table', {}, [new El('tbody', {}, [new El('tr', {}, [new El('td', {}, [inner])])])]);
    const [outer] = table(document, [['Group', [nested]]]);
    assert.equal(RowOpen.opener(outer), null);
    assert.equal(RowOpen.opener(inner.closest('tr')), inner);
});

// --- the double-click -----------------------------------------------------

test('a double-click on a row clicks its opener once', () => {
    const { RowOpen, listeners, document, cleared } = load();
    const view = button('View');
    const name = new El('strong', {}, ['VC-0001']);
    const [row] = table(document, [[name, 'A vendor', [view, button('Void')]]]);
    const e = event(name);
    listeners.dblclick(e);
    assert.equal(view.clicks, 1);
    assert.equal(e.defaultPrevented, true);
    assert.equal(cleared.length, 1);  // the word the second click selected
    listeners.dblclick(event(row.children[1]));  // a bare cell
    assert.equal(view.clicks, 2);
    assert.ok(RowOpen);
});

test('a double-click on a button, link, tick box or field of the row is that control\'s alone', () => {
    const { listeners, document } = load();
    const view = button('View'), other = button('Void');
    const icon = new El('span', {}, ['x']);
    other.append(icon);
    const link = new El('a', { href: '#/vendors/3' }, ['A vendor']);
    const tick = new El('input', { type: 'checkbox' });
    const label = new El('label', {}, [new El('span', {}, ['pick'])]);
    const field = new El('select');
    const own = new El('span', { onclick: 'something()' }, ['more']);
    const plain = new El('span', {}, ['plain words']);
    table(document, [[[link, tick, label, field, own, plain], [view, other]]]);
    for (const target of [view, other, icon, link, tick, label, label.children[0], field, own]) {
        listeners.dblclick(event(target));
        assert.equal(view.clicks, 0, target.tagName);
    }
    listeners.dblclick(event(plain));
    assert.equal(view.clicks, 1);
});

test('a row that opens on one click is left to its own clicks', () => {
    const { RowOpen, listeners, document } = load();
    const edit = button('Edit', { onclick: 'event.stopPropagation(); JobsPage.showForm(3)' });
    const rows = [['A customer', 'A job', [edit]]];
    rows[0].attrs = { class: 'clickable', onclick: "App.navigate('#/jobs/3')" };
    const [row] = table(document, rows);
    assert.equal(RowOpen.opens(row), false);
    listeners.dblclick(event(row.children[0]));
    listeners.click(event(row.children[0]));
    assert.equal(edit.clicks, 0);          // never the job's Edit form
    assert.equal(row.hasAttribute('tabindex'), false);
    assert.equal(document.activeElement, null);
});

test('rows outside a table body, and rows with nothing to open, are left alone', () => {
    const { RowOpen, listeners, document } = load();
    const view = button('View');
    const head = new El('tr', {}, [new El('th', {}, [view])]);
    new El('thead', {}, [head]);
    listeners.dblclick(event(head.children[0]));
    assert.equal(view.clicks, 0);
    assert.equal(RowOpen.row(head.children[0]), null);
    const [line] = table(document, [[new El('input', { type: 'text' }), [button('Remove')]]]);
    const e = event(line.children[1]);
    listeners.dblclick(e);
    listeners.click(e);
    assert.equal(e.defaultPrevented, false);
    assert.equal(document.activeElement, null);
    // a right or middle button's, or one already answered, is not a double-click to open
    const [row] = table(document, [['INV-2', [view]]]);
    listeners.dblclick(event(row.children[0], { button: 2 }));
    listeners.dblclick(event(row.children[0], { defaultPrevented: true }));
    assert.equal(view.clicks, 0);
});

// --- the selected row -----------------------------------------------------

test('a click selects the row without making it a Tab stop; Enter opens it', () => {
    const { listeners, document } = load();
    const view = button('View');
    const [row] = table(document, [['INV-3', [view]]]);
    listeners.click(event(row.children[0]));
    assert.equal(document.activeElement, row);
    assert.equal(row.getAttribute('tabindex'), '-1');
    assert.equal(row.classList.contains('row-open'), true);
    assert.equal(view.clicks, 0);  // one click selects; it does not open
    const enter = event(row, { key: 'Enter' });
    listeners.keydown(enter);
    assert.equal(view.clicks, 1);
    assert.equal(enter.defaultPrevented, true);
    // a click on the row's button is the button's: no selection
    document.activeElement = null;
    listeners.click(event(view));
    assert.equal(document.activeElement, null);
});

test('Enter with a modifier, or on a control inside the row, is not the row\'s', () => {
    const { listeners, document } = load();
    const view = button('View'), other = button('Void');
    const [row] = table(document, [['INV-4', [view, other]]]);
    listeners.click(event(row.children[0]));
    for (const mod of ['altKey', 'ctrlKey', 'metaKey', 'shiftKey']) {
        listeners.keydown(event(row, { key: 'Enter', [mod]: true }));
    }
    listeners.keydown(event(other, { key: 'Enter' }));  // the button's own Enter
    listeners.keydown(event(row, { key: 'Enter', defaultPrevented: true }));
    listeners.keydown(event(row, { key: ' ' }));
    assert.equal(view.clicks, 0);
});

test('the arrows move the selection over rows that open, by the keyboard', () => {
    const { listeners, document } = load();
    const views = [button('View'), button('View'), button('View')];
    const rows = table(document, [['one', [views[0]]], ['no way in', [button('Void')]], ['hidden', [button('View')]], ['two', [views[1]]]]);
    rows[2].hidden = true;  // filtered out of the list
    listeners.click(event(rows[0].children[0]));
    const down = event(rows[0], { key: 'ArrowDown' });
    listeners.keydown(down);
    assert.equal(document.activeElement, rows[3]);      // over the two it cannot open
    assert.equal(down.defaultPrevented, true);           // the page does not scroll under it
    assert.equal(rows[3].focusedWith.focusVisible, true);
    assert.equal(rows[3].getAttribute('tabindex'), '-1');
    listeners.keydown(event(rows[3], { key: 'ArrowDown' }));
    assert.equal(document.activeElement, rows[3]);      // the last row: it stays
    listeners.keydown(event(rows[3], { key: 'ArrowUp' }));
    assert.equal(document.activeElement, rows[0]);
    listeners.keydown(event(rows[0], { key: 'Enter' }));
    assert.deepEqual(views.map(v => v.clicks), [1, 0, 0]);
});
