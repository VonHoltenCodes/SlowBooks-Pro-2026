// Round 16, P16-1 and P16-2: Bill Quick Entry's closed Job box
// (Combobox.shortName, data-cbx-fit).
//
// P16-1: two jobs that differ only in their middle ("Maple Court Unit 12
// Kitchen" and "… Unit 14 Kitchen") read alike in every box of about 155px
// or less: a cut that keeps both ends drops the part that differs. The cut
// is now read against the other names in the box's list and keeps as much
// of the start or the end as tells the job apart, where the width allows.
//
// P16-2: the middle cut kept whole words at neither end, so a narrow box
// showed little of each ("Harbo…se 1", "Ashfi…ition"). It now cuts after
// and before whole words where such a cut fits, inside a word only where
// none does.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = path.join(__dirname, '../../app/static/js/combobox.js');

function load() {
    const context = { console, escapeHtml: (s) => String(s ?? '') };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(SRC, 'utf8') + '\nthis.Combobox = Combobox;', context);
    return context.Combobox;
}

// One unit a character: a width of N fits N characters.
const measure = s => s.length;

const CUSTOMER = 'Maple Homes: ';
const MAPLE = [CUSTOMER + 'Maple Court Unit 12 Kitchen', CUSTOMER + 'Maple Court Unit 14 Kitchen'];
const RIVERSIDE = [CUSTOMER + 'Riverside Kitchen East Wing Remodel', CUSTOMER + 'Riverside Kitchen West Wing Remodel'];
// the box's list: "None" is left out by the page (no value); another job
// of another customer is in it too
const LIST = [...MAPLE, ...RIVERSIDE, 'Harlow Construction: Ashfield Mudroom Addition'];

test('P16-1: jobs that differ in the middle read apart where the width allows', () => {
    const Combobox = load();
    // "M…12 Kitchen" is the least that tells the Maple pair apart (12)
    for (let w = 12; w <= 40; w++) {
        const [a, b] = MAPLE.map(n => Combobox.shortName(n, measure, w, LIST));
        assert.notEqual(a, b, `${w}: ${a}`);
        assert.ok(a.includes('12') && b.includes('14'), `${w}: ${a} / ${b}`);
        assert.ok(a.length <= w && b.length <= w, `${w}: ${a} / ${b}`);
    }
    // "R…East Wing Remodel" is the Riverside pair's least (19)
    for (let w = 19; w <= 40; w++) {
        const [e, x] = RIVERSIDE.map(n => Combobox.shortName(n, measure, w, LIST));
        assert.notEqual(e, x, `${w}: ${e}`);
        assert.ok(e.includes('East') && x.includes('West'), `${w}: ${e} / ${x}`);
        assert.ok(e.length <= w && x.length <= w, `${w}: ${e} / ${x}`);
    }
});

test('P16-1: the part that differs is kept with whole words where that fits', () => {
    const Combobox = load();
    assert.equal(Combobox.shortName(MAPLE[0], measure, 16, LIST), 'Maple…12 Kitchen');
    assert.equal(Combobox.shortName(MAPLE[1], measure, 16, LIST), 'Maple…14 Kitchen');
    // without the list there is nothing to tell apart: whole words at both
    // ends, as the most letters as fit, "Maple…Kitchen" at 14
    assert.equal(Combobox.shortName(MAPLE[0], measure, 14), 'Maple…Kitchen');
    // with the list the same box keeps the unit number
    assert.equal(Combobox.shortName(MAPLE[0], measure, 14, LIST), 'Map…12 Kitchen');
    assert.equal(Combobox.shortName(RIVERSIDE[0], measure, 27, LIST), 'Riverside…East Wing Remodel');
    assert.equal(Combobox.shortName(RIVERSIDE[1], measure, 27, LIST), 'Riverside…West Wing Remodel');
});

test('P16-1: a name the same as the chosen one in the list does not change the cut', () => {
    const Combobox = load();
    // the chosen name is in the list too, and another customer's job of
    // the same name: no cut could tell those apart, so they are not asked to
    const same = [...MAPLE, 'Other Builder: Maple Court Unit 12 Kitchen'];
    assert.equal(Combobox.shortName(MAPLE[0], measure, 16, same), 'Maple…12 Kitchen');
});

test('P16-2: the middle cut keeps whole words at both ends where they fit', () => {
    const Combobox = load();
    // round 16 read these "Ashfi…ition" and "Harbo…se 1"
    assert.equal(Combobox.shortName('Harlow Construction: Ashfield Mudroom Addition', measure, 17), 'Ashfield…Addition');
    assert.equal(Combobox.shortName('Harlow Construction: Ashfield Mudroom Addition', measure, 20), 'Ashfield…Addition');
    assert.equal(Combobox.shortName('Seawall Partners: Harbor Street Phase 1', measure, 11), 'Harbor…1');
    assert.equal(Combobox.shortName('Seawall Partners: Harbor Street Phase 1', measure, 14), 'Harbor…Phase 1');
    // a whole word at one end where both do not fit
    assert.equal(Combobox.shortName('Harlow Construction: Ashfield Mudroom Addition', measure, 12), 'Ashfield…ion');
});

test('P16-2: inside a word only where no whole-word cut fits, both ends kept evenly', () => {
    const Combobox = load();
    assert.equal(Combobox.shortName('Q: Supercalifragilistic', measure, 10), 'Super…stic');
    assert.equal(Combobox.shortName('Q: Supercalifragilistic', measure, 2), 'S…');
});

test('P16-2: the customer and a name with no job are cut after a whole word where one fits', () => {
    const Combobox = load();
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 24), 'Riverfront…: O1 Job A');
    // no whole word of the customer fits: its letters, as before
    assert.equal(Combobox.shortName('Riverfront Arcade: O1 Job A', measure, 18), 'Riverfr…: O1 Job A');
    assert.equal(Combobox.shortName('Arcade Marquee Rebuild', measure, 16), 'Arcade Marquee…');
});

test('every cut fits its width, with the list and without', () => {
    const Combobox = load();
    for (const name of LIST) {
        for (let w = 1; w <= name.length + 2; w++) {
            for (const others of [undefined, LIST]) {
                const cut = Combobox.shortName(name, measure, w, others);
                assert.ok(cut.length <= w || cut === '…', `${name} at ${w}: ${cut}`);
            }
        }
    }
});

test('the closed box reads its cut against the list\'s other names', () => {
    const src = fs.readFileSync(SRC, 'utf8');
    assert.match(src, /const others = \[\.\.\.this\.sel\.options\]\.filter\(o => o\.value !== ''\)\.map\(_cbxText\);/);
    assert.match(src, /Combobox\.shortName\(text, Combobox\._measurer\(font\), room, others\)/);
});
