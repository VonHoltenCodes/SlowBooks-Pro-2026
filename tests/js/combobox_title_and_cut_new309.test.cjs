// Round 14, NEW-309: Bill Quick Entry's line Job box (110px at a 1280-wide
// window) read "Riverfront Arca…" for each of a customer's jobs, with no
// tooltip to read the rest.
//
// 1. Every type-ahead box's tooltip is the chosen name in full (none with
//    nothing chosen, none while the box has the keyboard, where the name is
//    the box's value); a tooltip the page set on the select (a hint, an
//    explanation) is kept instead.
// 2. Combobox.shortName, the closed Job box's cut: the customer is cut and
//    the job kept, a name that fits is left alone, and a name with no ": "
//    or a job too long for the box is cut at its end.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function load() {
    const context = { console, escapeHtml: (s) => String(s ?? '') };
    vm.createContext(context);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/combobox.js'), 'utf8');
    vm.runInContext(src + '\nthis.ComboBox = ComboBox; this.Combobox = Combobox;', context);
    return context;
}

const opt = (value, text, attrs = []) => ({
    value, textContent: text, disabled: false, hidden: false, style: {},
    classList: { contains: () => false }, parentElement: null, hasAttribute: a => attrs.includes(a),
});

// A box over a select with `options`, the `selected` one chosen, the select
// carrying `title` (or none), and the box focused or not.
function boxOver(options, selected, { title = null, focused = false } = {}) {
    const { ComboBox } = load();
    const doc = { activeElement: null };
    const attrs = {};
    const box = {
        value: '', placeholder: '', ownerDocument: doc, setCustomValidity() {},
        setAttribute: (a, v) => { attrs[a] = String(v); },
        removeAttribute: (a) => { delete attrs[a]; },
    };
    if (focused) doc.activeElement = box;
    const sel = { options, selectedIndex: selected, required: false, value: options[selected]?.value ?? '',
        getAttribute: a => (a === 'title' ? title : null) };
    const me = { sel, box, editing: false, _items: null };
    for (const m of ['sync', '_mirrorTitle', '_chosenText']) me[m] = (...a) => ComboBox.prototype[m].apply(me, a);
    me.sync();
    return { me, attrs, sel, box, doc };
}

const JOBS = [opt('', 'None'), opt('1', 'Riverfront Arcade: O1 Job A'), opt('2', 'Riverfront Arcade: O1 Job B')];

test('the box\'s tooltip is the chosen name in full', () => {
    const { attrs } = boxOver(JOBS, 1);
    assert.equal(attrs.title, 'Riverfront Arcade: O1 Job A');
});

test('the tooltip follows the choice and goes with no choice', () => {
    const { me, attrs, sel } = boxOver(JOBS, 1);
    sel.selectedIndex = 2;
    me.sync();
    assert.equal(attrs.title, 'Riverfront Arcade: O1 Job B');
    sel.selectedIndex = 0;  // "None", the blank
    me.sync();
    assert.equal('title' in attrs, false);
});

test('a blank that is a choice (data-choice) is a tooltip too', () => {
    const { attrs } = boxOver([opt('', 'Undeposited Funds (deposit later)', ['data-choice']), opt('1', 'Checking')], 0);
    assert.equal(attrs.title, 'Undeposited Funds (deposit later)');
});

test('a tooltip the page put on the select is kept, not the chosen name', () => {
    const terms = [opt('Net 15', 'Net 15'), opt('Net 30', 'Net 30')];
    const { attrs } = boxOver(terms, 1, { title: "The vendor's terms; the due date follows from them" });
    assert.equal(attrs.title, "The vendor's terms; the due date follows from them");
    // and a hint shows with nothing chosen as well
    const empty = boxOver([opt('', 'Choose...'), opt('1', '6000 - Rent')], 0, { title: 'Stock items are recorded in Inventory' });
    assert.equal(empty.attrs.title, 'Stock items are recorded in Inventory');
});

test('no tooltip of its own while the box has the keyboard; back when it leaves', () => {
    const { me, attrs, doc } = boxOver(JOBS, 1, { focused: true });
    assert.equal('title' in attrs, false);
    doc.activeElement = null;
    me.sync();
    assert.equal(attrs.title, 'Riverfront Arcade: O1 Job A');
    // a hint of the page's stays while focused
    const hinted = boxOver(JOBS, 1, { title: 'A hint', focused: true });
    assert.equal(hinted.attrs.title, 'A hint');
});

// One unit a character: a width of N fits N characters.
const measure = s => s.length;

test('shortName: a name that fits is left as it is', () => {
    const { Combobox } = load();
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 40), 'Riverfront Arcade: O1 Job A');
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 27), 'Riverfront Arcade: O1 Job A');
});

test('shortName: the customer is cut and the job kept', () => {
    const { Combobox } = load();
    // 18 = "Riverfr" + "…" + ": O1 Job A"
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 18), 'Riverfr…: O1 Job A');
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job B', measure, 18), 'Riverfr…: O1 Job B');
    // a cut at a space keeps no space before the mark
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 22), 'Riverfront…: O1 Job A');
    // at least the customer's first letter
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 12), 'R…: O1 Job A');
});

test('shortName: no ": " in the name is a plain end cut', () => {
    const { Combobox } = load();
    assert.equal(Combobox.shortName('Arcade Marquee Rebuild', measure, 10), 'Arcade Ma…');
});

test('shortName: a job too long for the box is a plain end cut', () => {
    const { Combobox } = load();
    assert.equal(Combobox.shortName('Riverfront Arcade: Arcade Marquee Rebuild', measure, 16), 'Riverfront Arca…');
    // the trailing space of the cut is dropped
    assert.equal(Combobox.shortName('Riverfront Arcade: Arcade Marquee Rebuild', measure, 12), 'Riverfront…');
});

test('shortName: empty is empty; a box too narrow for anything gets the mark', () => {
    const { Combobox } = load();
    assert.equal(Combobox.shortName('', measure, 10), '');
    assert.equal(Combobox.shortName(null, measure, 10), '');
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 0), '…');
});

test('the cut is opt-in: only a select marked data-cbx-fit gets it', () => {
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/combobox.js'), 'utf8');
    assert.match(src, /if \(sel\.hasAttribute\('data-cbx-fit'\)\) this\._fitSetUp\(\);/);
    const marked = [];
    const dir = path.join(__dirname, '../../app/static/js');
    for (const f of fs.readdirSync(dir)) {
        if (f.endsWith('.js') && f !== 'combobox.js' && fs.readFileSync(path.join(dir, f), 'utf8').includes('data-cbx-fit')) marked.push(f);
    }
    assert.deepEqual(marked, ['bill_quick_entry.js']);
    const bqe = fs.readFileSync(path.join(dir, 'bill_quick_entry.js'), 'utf8');
    assert.match(bqe, /<select class="line-job" data-cbx-fit>/);
});
