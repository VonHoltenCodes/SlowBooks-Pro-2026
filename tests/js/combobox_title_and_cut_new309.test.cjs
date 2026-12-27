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
//    is cut at its end.
//
// Round 15, NEW-312: with a Class column the box (110px) had no room for
// "R…: O1 Job A" and a job of fifteen characters overflowed the wider box,
// and either fell back to the end cut, "Riverfront…", the customer alone on
// every line. The cut now gives up the customer first: "…: Job", then the
// job alone, then the job cut at its end.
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
    // after a whole word since round 16 (P16-2); it read "Arcade Ma…"
    assert.equal(Combobox.shortName('Arcade Marquee Rebuild', measure, 10), 'Arcade…');
    // inside the first word where no whole word fits
    assert.equal(Combobox.shortName('Arcade Marquee Rebuild', measure, 6), 'Arcad…');
});

test('shortName: with no room for a letter of the customer, "…: Job"', () => {
    const { Combobox } = load();
    // 11 = "…" + ": O1 Job A"; "R…: O1 Job A" is 12 (Windows: 59px for 67)
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 11), '…: O1 Job A');
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job B', measure, 11), '…: O1 Job B');
});

test('shortName: with no room for "…: Job", the job alone', () => {
    const { Combobox } = load();
    for (const w of [8, 9, 10]) {
        assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, w), 'O1 Job A');
        assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job B', measure, w), 'O1 Job B');
    }
});

test('shortName: a job too long for the box is cut in the job\'s middle, never the customer alone', () => {
    const { Combobox } = load();
    // the Mac's round 14 case: "H…: Ridgeway Kitchen" (20) in a box of 14
    const a = Combobox.shortName('Harlow Construction: Ridgeway Kitchen', measure, 14);
    const b = Combobox.shortName('Harlow Construction: Ashfield Mudroom', measure, 14);
    // a whole word at one end where no cut with whole words at both fits
    // (round 16, P16-2); these read "Ridgewa…itchen" and "Ashfiel…udroom",
    // cut inside both words
    assert.equal(a, 'Ridgew…Kitchen');
    assert.equal(b, 'Ashfie…Mudroom');
    assert.notEqual(a, b);
    // a space beside the mark is dropped; whole words at both ends where
    // they fit (round 16: at 16 this read "Arcade M…Rebuild")
    assert.equal(Combobox.shortName('Riverfront Arcade: Arcade Marquee Rebuild', measure, 16), 'Arcade…Rebuild');
    assert.equal(Combobox.shortName('Riverfront Arcade: Arcade Marquee Rebuild', measure, 14), 'Arcade…Rebuild');
    // round 14 read these "Riverfront Arca…" and "Riverfront…"
    for (const w of [4, 8, 12, 16, 20]) {
        const cut = Combobox.shortName('Riverfront Arcade: Arcade Marquee Rebuild', measure, w);
        assert.ok(!cut.startsWith('Riverfront'), `${w}: ${cut}`);
    }
});

// Round 16, NEW-314: cut at the end, two jobs that start alike read the same.
test('shortName: jobs that start alike read apart, and so do jobs that end alike', () => {
    const { Combobox } = load();
    for (const w of [4, 8, 10, 12, 14, 16, 20]) {
        // Windows' pair, and the Mac's
        const p1 = Combobox.shortName('Riverfront Arcade: Harbor Street Phase 1', measure, w);
        const p2 = Combobox.shortName('Riverfront Arcade: Harbor Street Phase 2', measure, w);
        assert.notEqual(p1, p2, `${w}: ${p1}`);
        assert.ok(p1.endsWith('1') && p2.endsWith('2'), `${w}: ${p1} / ${p2}`);
        const ra = Combobox.shortName('Q2 Gate Customer: Riverside Kitchen Remodel A', measure, w);
        const rb = Combobox.shortName('Q2 Gate Customer: Riverside Kitchen Remodel B', measure, w);
        assert.notEqual(ra, rb, `${w}: ${ra}`);
        // round 15's pair, which differs at the start
        const k = Combobox.shortName('Harlow Construction: Ridgeway Kitchen Remodel', measure, w);
        const m = Combobox.shortName('Harlow Construction: Ashfield Mudroom Addition', measure, w);
        assert.notEqual(k, m, `${w}: ${k}`);
        assert.ok(k.startsWith('R') && m.startsWith('A'), `${w}: ${k} / ${m}`);
    }
    assert.equal(Combobox.shortName('Riverfront Arcade: Harbor Street Phase 1', measure, 14), 'Harbor…Phase 1');
    assert.equal(Combobox.shortName('Riverfront Arcade: Harbor Street Phase 2', measure, 14), 'Harbor…Phase 2');
    // the least it reads: the first letter and the mark
    assert.equal(Combobox.shortName('Riverfront Arcade: Harbor Street Phase 1', measure, 2), 'H…');
    assert.equal(Combobox.shortName('Riverfront Arcade: Harbor Street Phase 1', measure, 3), 'H…1');
});

test('shortName: the Mac\'s long job without a Class column reads its job', () => {
    const { Combobox } = load();
    // "Q2 Gate Customer: Q2 Gate Kitchen" read "Q2 Gate Customer…"
    const kitchen = Combobox.shortName('Q2 Gate Customer: Q2 Gate Kitchen', measure, 16);
    const bath = Combobox.shortName('Q2 Gate Customer: Q2 Gate Bath', measure, 16);
    assert.equal(kitchen, 'Q2 Gate Kitchen');
    assert.equal(bath, 'Q…: Q2 Gate Bath');
    assert.notEqual(kitchen, bath);
    assert.ok(!kitchen.startsWith('Q2 Gate Customer'), kitchen);
});

test('shortName: each rung fits the width it was given', () => {
    const { Combobox } = load();
    const names = ['Riverfront Arcade: O1 Job A', 'Harlow Construction: Ridgeway Kitchen', 'Arcade Marquee Rebuild', 'A: B'];
    for (const name of names) {
        for (let w = 1; w <= name.length + 2; w++) {
            const cut = Combobox.shortName(name, measure, w);
            assert.ok(cut.length <= w, `${name} at ${w}: ${cut}`);
        }
    }
});

test('shortName: a name ending in ": " has no job and is cut at its end', () => {
    const { Combobox } = load();
    assert.equal(Combobox.shortName('Riverfront Arcade: ', measure, 8), 'Riverfr…');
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
