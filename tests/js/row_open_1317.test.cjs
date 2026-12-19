// A list row opens on a double-click and on Enter (#1317). RowOpen
// (row_open.js) is one delegated set of handlers: a double-click on a row,
// off the row's own controls, clicks the row's View button, or its Edit
// button where it has no View; a click selects the row (and leaves the
// focus where it was), each list has one Tab stop among its rows (its selected row, or its
// first), the arrows, Home and End move the selection and the stop, and
// Enter opens it. Tried here against stand-in rows.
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
    get firstElementChild() { return this.children[0] || null; }
    get lastElementChild() { return this.children[this.children.length - 1] || null; }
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
        querySelectorAll: (sel) => body.querySelectorAll(sel),
        // the Tab handler goes in the capture, the other keys' after it
        addEventListener(type, fn, capture) { listeners[capture ? `${type}:capture` : type] = fn; },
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
    assert.equal(RowOpen.selectedIn(row.parentElement), null);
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
    assert.equal(RowOpen.selectedIn(line.parentElement), null);
    assert.equal(document.activeElement, null);
    // a right or middle button's, or one already answered, is not a double-click to open
    const [row] = table(document, [['INV-2', [view]]]);
    listeners.dblclick(event(row.children[0], { button: 2 }));
    listeners.dblclick(event(row.children[0], { defaultPrevented: true }));
    assert.equal(view.clicks, 0);
});

// --- the selected row and the list's one Tab stop ----------------------

// a press and its click, as the browser sends them: the press gives the
// focus to the row where the row can take it then (it has a tabindex),
// and the page has it otherwise
function press(listeners, document, target) {
    const row = target.closest ? target.closest('tr') : null;
    listeners['mousedown:capture'](event(target));
    if (row && row.hasAttribute('tabindex') && target === row.children[0]) row.focus();
    else if (target.tagName !== 'BUTTON') document.activeElement = document.body;
    if (document.activeElement === row && row) listeners.focusin(event(row));
    listeners['mouseup:capture'](event(target));
    listeners.click(event(target));
}

const tab = (listeners) => listeners['keydown:capture'](event(null, { key: 'Tab' }));
const stops = (rows) => rows.map(r => r.getAttribute('tabindex'));

test('before Tab, a list\'s first row that opens is its one Tab stop', () => {
    const { listeners, document } = load();
    const rows = table(document, [['no way in', [button('Void')]], ['one', [button('View')]], ['two', [button('View')]]]);
    const lines = table(document, [[new El('input', { type: 'text' }), [button('Remove')]]]);
    assert.deepEqual(stops(rows), [null, null, null]);  // nothing until Tab
    tab(listeners);
    assert.deepEqual(stops(rows), [null, '0', null]);
    assert.equal(lines[0].hasAttribute('tabindex'), false);  // a line table: no row opens
    // the stop moves when the first row is filtered out of the list
    rows[1].hidden = true;
    rows[1].children.forEach(td => td.children.forEach(b => { b.hidden = true; }));
    tab(listeners);
    assert.deepEqual(stops(rows), [null, '-1', '0']);
    // a list that is not drawn is left as it is
    rows[0].parentElement.hidden = true;
    rows[1].hidden = false;
    rows[1].children.forEach(td => td.children.forEach(b => { b.hidden = false; }));
    tab(listeners);
    assert.deepEqual(stops(rows), [null, '-1', '0']);
});

test('a row that opens on one click, or a row of no list, is never a stop', () => {
    const { RowOpen, listeners, document } = load();
    const rows = [['A job', [button('Edit')]]];
    rows[0].attrs = { class: 'clickable', onclick: "App.navigate('#/jobs/3')" };
    const [own] = table(document, rows);
    tab(listeners);
    assert.equal(own.hasAttribute('tabindex'), false);
    listeners.focusin(event(own));
    assert.equal(RowOpen.selectedIn(own.parentElement), null);
});

test('Tab to the stop selects it; the arrows, Home and End move the selection and the stop', () => {
    const { RowOpen, listeners, document } = load();
    const views = [button('View'), button('View'), button('View'), button('View')];
    const rows = table(document, [['one', [views[0]]], ['no way in', [button('Void')]], ['two', [views[1]]],
        ['hidden', [views[2]]], ['three', [views[3]]]]);
    rows[3].hidden = true;
    views[2].hidden = true;  // filtered out of the list
    tab(listeners);
    rows[0].focus();
    listeners.focusin(event(rows[0]));  // Tab landed on the stop
    assert.equal(RowOpen.selectedIn(rows[0].parentElement), rows[0]);
    const down = event(rows[0], { key: 'ArrowDown' });
    listeners.keydown(down);
    assert.equal(down.defaultPrevented, true);  // the page does not scroll under it
    assert.equal(document.activeElement, rows[2]);  // over the row it cannot open
    assert.equal(rows[2].focusedWith.focusVisible, true);  // the keyboard's: the ring
    assert.equal(RowOpen.selectedIn(rows[0].parentElement), rows[2]);
    assert.equal(rows[0].classList.contains('row-selected'), false);
    assert.deepEqual(stops(rows), ['-1', null, '0', null, null]);
    listeners.keydown(event(rows[2], { key: 'End' }));
    assert.equal(document.activeElement, rows[4]);  // over the hidden one
    listeners.keydown(event(rows[4], { key: 'ArrowDown' }));
    assert.equal(document.activeElement, rows[4]);  // the last row: it stays
    listeners.keydown(event(rows[4], { key: 'Home' }));
    assert.equal(document.activeElement, rows[0]);
    listeners.keydown(event(rows[0], { key: 'ArrowUp' }));
    assert.equal(document.activeElement, rows[0]);  // the first: it stays
    assert.deepEqual(stops(rows), ['0', null, '-1', null, '-1']);
    // Enter opens the row with the focus
    const enter = event(rows[0], { key: 'Enter' });
    listeners.keydown(enter);
    assert.equal(enter.defaultPrevented, true);
    assert.deepEqual(views.map(v => v.clicks), [1, 0, 0, 0]);
});

test('a list keeps its selected row as its stop while the focus is elsewhere', () => {
    const { RowOpen, listeners, document } = load();
    const views = [button('View'), button('View')];
    const search = new El('input', { type: 'search' });
    document.body.append(search);
    const [one, two] = table(document, [['one', [views[0]]], ['two', [views[1]]]]);
    const [other] = table(document, [['another list', [button('Edit')]]]);
    tab(listeners);
    assert.deepEqual(stops([one, two]), ['0', null]);
    one.focus();
    listeners.focusin(event(one));  // the keyboard on the first row
    // a click selects the row and leaves the focus where a click on a row's
    // words leaves it (the page), so Tab goes on from the point clicked
    press(listeners, document, two.children[0]);
    assert.equal(document.activeElement, document.body);
    assert.equal(RowOpen.selectedIn(two.parentElement), two);
    assert.deepEqual(stops([one, two]), ['-1', '0']);  // the stop back after the press
    listeners.focusin(event(search));  // Tab, or a click, to a field
    listeners.focusin(event(views[0]));  // or to a button of another row
    assert.equal(RowOpen.selectedIn(two.parentElement), two);
    tab(listeners);
    assert.deepEqual(stops([one, two, other]), ['-1', '0', '0']);  // each list its own
    // a click on another row of the list moves it: the row that is the
    // stop is not focusable for the press, so the page keeps the focus
    press(listeners, document, one.children[0]);
    assert.equal(document.activeElement, document.body);
    assert.equal(RowOpen.selectedIn(one.parentElement), one);
    assert.deepEqual(stops([one, two]), ['0', '-1']);
    assert.equal(two.classList.contains('row-selected'), false);
    // a click on the row's button is the button's, not a selection
    press(listeners, document, views[1]);
    assert.equal(RowOpen.selectedIn(one.parentElement), one);
});

test('the keys are the row\'s while the row has the focus, or the page after a click on it', () => {
    const { listeners, document } = load();
    const view = button('View'), other = button('Void');
    const [row, below] = table(document, [['INV-4', [view, other]], ['INV-5', [button('View')]]]);
    press(listeners, document, row.children[0]);
    // a dialog over the row, or another control: the keys are theirs
    document.overlay.classList.remove('hidden');
    for (const key of ['Enter', 'ArrowDown', 'Home']) {
        const e = event(document.body, { key });
        listeners.keydown(e);
        assert.equal(e.defaultPrevented, false, `${key} under a dialog`);
    }
    document.overlay.classList.add('hidden');
    for (const target of [document.overlay, other]) {
        for (const key of ['Enter', 'ArrowDown', 'Home']) {
            const e = event(target, { key });
            listeners.keydown(e);
            assert.equal(e.defaultPrevented, false, `${key} on ${target.tagName}`);
        }
    }
    for (const mod of ['altKey', 'ctrlKey', 'metaKey', 'shiftKey']) {
        listeners.keydown(event(row, { key: 'Enter', [mod]: true }));
    }
    listeners.keydown(event(row, { key: 'Enter', defaultPrevented: true }));
    listeners.keydown(event(row, { key: ' ' }));
    assert.equal(view.clicks, 0);
    // on the page, after the click: the clicked row's
    listeners.keydown(event(document.body, { key: 'Enter' }));
    assert.equal(view.clicks, 1);
    listeners.keydown(event(row, { key: 'Enter' }));
    assert.equal(view.clicks, 2);
    // an arrow on the page moves to the row below, which takes the focus
    listeners.keydown(event(document.body, { key: 'ArrowDown' }));
    assert.equal(document.activeElement, below);
    assert.equal(below.focusedWith.focusVisible, true);
    // the focus elsewhere: the page's keys are no row's
    listeners.focusin(event(other));
    press(listeners, document, row.children[0]);
    listeners.focusin(event(other));
    const e = event(document.body, { key: 'Enter' });
    listeners.keydown(e);
    assert.equal(e.defaultPrevented, false);
    assert.equal(view.clicks, 2);
});

test('a row whose opener is a link opens by the link: a Collections row\'s invoice number', () => {
    const { listeners, document } = load();
    const number = new El('a', { href: '#/invoices/7', 'data-row-open': '' }, ['1007']);
    const [row] = table(document, [[new El('a', { href: '#/customers/2' }, ['A customer']), number,
        [button('Remind now')]]]);
    tab(listeners);
    assert.equal(row.getAttribute('tabindex'), '0');
    row.focus();
    listeners.focusin(event(row));
    listeners.keydown(event(row, { key: 'Enter' }));
    assert.equal(number.clicks, 1);
});

// --- a Tab reads one or two rows of a list, not every row (#663) --------

test('a Tab touches the stop alone, and a list nothing changed in is not read again', () => {
    let records = [];
    let reads = 0;
    const count = (proto, name) => {
        const was = proto[name];
        proto[name] = function (...args) { if (this.tagName === 'TR') reads += 1; return was.apply(this, args); };
    };
    count(El.prototype, 'querySelectorAll');
    count(El.prototype, 'getAttribute');
    try {
        const { RowOpen, listeners, document } = load();
        RowOpen._watch = { takeRecords: () => records.splice(0) };
        // a long report whose rows open nothing, and a long list that opens
        const report = table(document, Array.from({ length: 3000 }, (_, i) => [`line ${i}`, [button('Void')]]));
        const list = table(document, Array.from({ length: 3000 }, (_, i) => [`row ${i}`, [button('View')]]));
        tab(listeners);
        assert.ok(reads > 3000, `the first Tab reads the report once: ${reads}`);
        assert.equal(list[0].getAttribute('tabindex'), '0');
        reads = 0;
        tab(listeners);
        assert.ok(reads < 20, `nothing changed: nothing read again (${reads})`);
        // a row selected far down the list: the old stop and the new alone
        list[2500].focus();
        listeners.focusin(event(list[2500]));
        reads = 0;
        tab(listeners);
        assert.ok(reads < 20, `${reads}`);
        assert.equal(list[2500].getAttribute('tabindex'), '0');
        assert.equal(list[0].getAttribute('tabindex'), '-1');
        assert.equal(list.filter(r => r.attrs.tabindex === '0').length, 1);
        // a change in the report: it is read again, and a row that opens now is its stop
        report[1700].children[1].children[0].text = 'View';
        records.push({ target: report[1700].children[1].children[0] });
        reads = 0;
        tab(listeners);
        assert.ok(reads > 1700, `${reads}`);
        assert.equal(report[1700].getAttribute('tabindex'), '0');
    } finally {
        records = [];
    }
});
