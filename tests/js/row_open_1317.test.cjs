// A list row opens on a double-click and on Enter (#1317). RowOpen
// (row_open.js) is one delegated set of handlers: a double-click on a row,
// off the row's own controls, clicks the row's View button, or its Edit
// button where it has no View; a click selects the row (the focus stays
// where it was), the arrows move the selection and Enter opens it. Tried
// here against stand-in rows.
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
            set: new Set((attrs.class || '').split(' ').filter(Boolean)),
            add: (c) => this.classList.set.add(c),
            remove: (c) => this.classList.set.delete(c),
            contains: (c) => this.classList.set.has(c),
        };
        this.isConnected = true;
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
    removeAttribute(n) { delete this.attrs[n]; }
    contains(other) {
        for (let el = other; el; el = el.parentElement) if (el === this) return true;
        return false;
    }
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
    // the page: what holds every list, and takes a key when nothing has the focus
    const body = new El('body');
    const overlay = new El('div', { id: 'modal-overlay', class: 'hidden' });
    const document = {
        activeElement: null,
        body,
        overlay,
        getElementById: (id) => (id === 'modal-overlay' ? overlay : null),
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
    (rows.within || document.body).append(new El('table', {}, [body]));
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

test('a plain link is the row\'s data, whatever it says: only a button\'s word is read (#1317 review)', () => {
    const { RowOpen, document } = load();
    const link = (text, attrs = {}) => new El('a', { href: '#/accounts/9/register', ...attrs }, [text]);
    const edit = button('Edit');
    const drawn = link('View', { class: 'btn btn-sm btn-secondary' });
    const [named, exact, bare, asButton, mixed] = table(document, [
        [link('View Ridge Escrow'), [edit]],          // an account whose name starts with "View"
        [link('Details'), [button('Edit')]],          // a record named as an opener is named
        [link('View Street rent'), [button('Void')]], // a customer or a memo, on a row with no way in
        ['A duplicate', [drawn]],                     // a link drawn as a button is an action
        [link('Open'), [button('View')]],
    ]);
    assert.equal(RowOpen.opener(named), edit);
    assert.equal(RowOpen.opener(exact).tagName, 'BUTTON');
    assert.equal(RowOpen.opener(bare), null);
    assert.equal(RowOpen.opens(bare), false);
    assert.equal(RowOpen.opener(asButton), drawn);
    assert.equal(RowOpen.opener(mixed).textContent, 'View');
});

test('a link the list marks is the opener, whatever its words, and before the row\'s Edit', () => {
    const { RowOpen, document } = load();
    const mark = (text) => new El('a', { href: '#/journal/4', 'data-row-open': '' }, [text]);
    const memo = mark('Check 1042'), blank = mark('View entry'), typed = mark('Invoice');
    const hidden = button('Edit');
    hidden.hidden = true;  // a read-only sign-in: the line's link is still its way in
    const [a, b, c, d] = table(document, [
        [memo, [button('Void')]],
        [blank, [button('Edit')]],
        [typed, [button('Edit')]],
        [mark('Bill'), [hidden]],
    ]);
    assert.equal(RowOpen.opener(a), memo);
    assert.equal(RowOpen.opener(b), blank);
    assert.equal(RowOpen.opener(c), typed);
    assert.equal(RowOpen.opener(d).textContent, 'Bill');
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
    assert.equal(RowOpen.selected, null);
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
    assert.equal(RowOpen.selected, null);
    assert.equal(document.activeElement, null);
    // a right or middle button's, or one already answered, is not a double-click to open
    const [row] = table(document, [['INV-2', [view]]]);
    listeners.dblclick(event(row.children[0], { button: 2 }));
    listeners.dblclick(event(row.children[0], { defaultPrevented: true }));
    assert.equal(view.clicks, 0);
});

// --- the selected row -----------------------------------------------------

// a press and its click, as the browser sends them
function press(listeners, target) {
    listeners.mousedown(event(target));
    listeners.click(event(target));
}

test('a click selects the row and moves the focus nowhere; Enter opens it', () => {
    const { RowOpen, listeners, document } = load();
    const view = button('View');
    const [row] = table(document, [['INV-3', [view]]]);
    press(listeners, row.children[0]);
    assert.equal(RowOpen.selected, row);
    assert.equal(row.classList.contains('row-selected'), true);
    // Tab after the click goes on from the point clicked, as before: the
    // row neither has the focus nor can take it
    assert.equal(document.activeElement, null);
    assert.equal(row.hasAttribute('tabindex'), false);
    assert.equal(view.clicks, 0);  // one click selects; it does not open
    const enter = event(document.body, { key: 'Enter' });  // nothing has the focus
    listeners.keydown(enter);
    assert.equal(view.clicks, 1);
    assert.equal(enter.defaultPrevented, true);
    // a click on the row's button is the button's: the selection ends
    press(listeners, view);
    assert.equal(RowOpen.selected, null);
    assert.equal(row.classList.contains('row-selected'), false);
    const after = event(document.body, { key: 'Enter' });
    listeners.keydown(after);
    assert.equal(view.clicks, 1);
    assert.equal(after.defaultPrevented, false);
});

test('the selection ends with a click elsewhere, a focus elsewhere and a redraw', () => {
    const { RowOpen, listeners, document } = load();
    const views = [button('View'), button('View')];
    const search = new El('input', { type: 'search' });
    document.body.append(search);
    const [one, two] = table(document, [['one', [views[0]]], ['two', [views[1]]]]);
    const enter = () => listeners.keydown(event(document.body, { key: 'Enter' }));
    press(listeners, one.children[0]);
    press(listeners, two.children[0]);            // another row: the selection moves
    assert.equal(RowOpen.selected, two);
    assert.equal(one.classList.contains('row-selected'), false);
    press(listeners, document.body);              // the blank page
    assert.equal(RowOpen.selected, null);
    press(listeners, one.children[0]);
    listeners.focusin(event(search));             // Tab, or a click, to a field
    assert.equal(RowOpen.selected, null);
    press(listeners, one.children[0]);
    listeners.focusin(event(document.body));      // what holds the row: still selected
    assert.equal(RowOpen.selected, one);
    listeners.keydown(event(search, { key: 'Enter' }));  // Enter in a field is the field's
    assert.deepEqual(views.map(v => v.clicks), [0, 0]);
    one.isConnected = false;                      // the list was drawn again
    enter();
    assert.equal(RowOpen.selected, null);
    assert.deepEqual(views.map(v => v.clicks), [0, 0]);
});

test('a dialog over the page keeps Enter from a row under it; a row in the dialog answers', () => {
    const { listeners, document } = load();
    const under = button('View'), inside = button('View');
    const [row] = table(document, [['on the page', [under]]]);
    press(listeners, row.children[0]);
    document.overlay.classList.remove('hidden');
    listeners.keydown(event(document.body, { key: 'Enter' }));
    assert.equal(under.clicks, 0);
    const rows = [['in the dialog', [inside]]];
    rows.within = document.overlay;
    const [listed] = table(document, rows);
    press(listeners, listed.children[0]);
    listeners.keydown(event(document.overlay, { key: 'Enter' }));  // the dialog has the focus
    assert.equal(inside.clicks, 1);
    assert.equal(under.clicks, 0);
});

test('Enter with a modifier, or on a control inside the row, is not the row\'s', () => {
    const { listeners, document } = load();
    const view = button('View'), other = button('Void');
    const [row] = table(document, [['INV-4', [view, other]]]);
    press(listeners, row.children[0]);
    for (const mod of ['altKey', 'ctrlKey', 'metaKey', 'shiftKey']) {
        listeners.keydown(event(document.body, { key: 'Enter', [mod]: true }));
    }
    listeners.keydown(event(other, { key: 'Enter' }));  // the button's own Enter
    listeners.keydown(event(document.body, { key: 'Enter', defaultPrevented: true }));
    listeners.keydown(event(document.body, { key: ' ' }));
    assert.equal(view.clicks, 0);
});

test('the arrows move the selection over rows that open, and that row takes the focus', () => {
    const { RowOpen, listeners, document } = load();
    const views = [button('View'), button('View'), button('View')];
    const rows = table(document, [['one', [views[0]]], ['no way in', [button('Void')]], ['hidden', [button('View')]], ['two', [views[1]]]]);
    rows[2].hidden = true;  // filtered out of the list
    press(listeners, rows[0].children[0]);
    const down = event(document.body, { key: 'ArrowDown' });
    listeners.keydown(down);
    assert.equal(document.activeElement, rows[3]);      // over the two it cannot open
    assert.equal(RowOpen.selected, rows[3]);
    assert.equal(rows[0].classList.contains('row-selected'), false);
    assert.equal(down.defaultPrevented, true);           // the page does not scroll under it
    assert.equal(rows[3].focusedWith.focusVisible, true);
    assert.equal(rows[3].getAttribute('tabindex'), '-1');  // never a Tab stop
    listeners.keydown(event(rows[3], { key: 'ArrowDown' }));
    assert.equal(document.activeElement, rows[3]);      // the last row: it stays
    listeners.keydown(event(rows[3], { key: 'ArrowUp' }));
    assert.equal(document.activeElement, rows[0]);
    // the row left is no longer focusable: a click on it leaves the focus alone
    assert.equal(rows[3].hasAttribute('tabindex'), false);
    listeners.keydown(event(rows[0], { key: 'Enter' }));
    assert.deepEqual(views.map(v => v.clicks), [1, 0, 0]);
    // a press on the focused row's plain cell: it stops being focusable
    // before the browser places the focus, and stays selected
    listeners.mousedown(event(rows[0].children[0]));
    assert.equal(rows[0].hasAttribute('tabindex'), false);
    assert.equal(RowOpen.selected, rows[0]);
    // the focus leaving the row for one of its buttons ends the selection
    listeners.keydown(event(document.body, { key: 'ArrowDown' }));
    listeners.focusout(event(rows[3]));
    listeners.focusin(event(views[1]));
    assert.equal(rows[3].hasAttribute('tabindex'), false);
    assert.equal(RowOpen.selected, null);
});
