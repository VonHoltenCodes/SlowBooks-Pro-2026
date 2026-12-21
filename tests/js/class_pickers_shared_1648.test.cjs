// Every class picker, class column and class filter goes through ClassPick
// (utils.js, #1648, discussion #1647), and drawing them there changed
// nothing a person sees or a form sends: each page below draws its class
// parts as it drew them before (tests/js/fixtures/class_pickers_1648_before.json,
// recorded from the pages as they were, by class_pickers_render.cjs) — the
// same ids, names, aria-labels, options in the same order, the same one
// chosen, the same handlers, the same headings and cells. Whitespace between
// and inside tags and the order of a tag's attributes are not compared:
// neither draws. tests/test_class_pickers_shared.py fails a page that draws
// one by hand.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const { renderAll, classFragments } = require('./class_pickers_render.cjs');
const classPickSource = require('./class_pick_source.cjs');

const JS = path.join(__dirname, '../../app/static/js');
const BEFORE = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures/class_pickers_1648_before.json'), 'utf8'));

test('each page draws its class pickers, columns and filters as it did before', async () => {
    const now = await renderAll(JS);
    assert.deepEqual(Object.keys(now), Object.keys(BEFORE));
    for (const [page, parts] of Object.entries(BEFORE)) {
        assert.ok(parts.length, `${page}: something to compare`);
        assert.deepEqual(now[page], parts, page);
    }
});

test('the comparison sees a change: an option, a name or a heading', () => {
    const was = classFragments('<label for="x-class">Class</label><select id="x-class"><option value="1" selected>A</option></select>');
    assert.deepEqual(classFragments('<label  for="x-class" >Class</label>\n  <select id="x-class"><option selected value="1">A</option></select>'), was);
    assert.notDeepEqual(classFragments('<label for="x-class">Class</label><select id="x-class"><option value="1">A</option></select>'), was);
    assert.notDeepEqual(classFragments('<label for="x-class">Class</label><select id="x-class" name="class_id"><option value="1" selected>A</option></select>'), was);
    assert.equal(classFragments('<table><thead><tr><th scope="col">Memo</th></tr></thead></table>').length, 0);
    assert.equal(classFragments('<table><thead><tr><th scope="col">Class</th></tr></thead><tbody><tr><td>A</td></tr></tbody></table>').length, 2);
});

function pick() {
    const ctx = {
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        T: s => s,
        document: { createElement: () => ({}) },
    };
    vm.createContext(ctx);
    vm.runInContext(classPickSource(), ctx);
    return ctx.ClassPick;
}

const LIST = [
    { id: 1, name: 'Uncategorized', is_system_default: true, is_archived: false },
    { id: 2, name: 'Retail', is_archived: false },
    { id: 3, name: 'Old Shop', is_archived: true },
];

test('options: the archived ones as asked, the one chosen, the default where none is', () => {
    const P = pick();
    const ids = (html) => [...html.matchAll(/value="(\d*)"/g)].map(m => m[1]);
    assert.deepEqual(ids(P.options(LIST)), ['1', '2', '3']);
    assert.deepEqual(ids(P.options(LIST, { archived: 'none', selected: 3 })), ['1', '2']);
    assert.deepEqual(ids(P.options(LIST, { archived: 'own' })), ['1', '2']);
    assert.deepEqual(ids(P.options(LIST, { archived: 'own', selected: 3 })), ['1', '2', '3']);
    assert.match(P.options(LIST, { archived: 'own', selected: '3', mark: true }), /<option value="3" selected>Old Shop \(archived\)<\/option>$/);
    assert.match(P.options(LIST, { pickDefault: true }), /^<option value="1" selected>Uncategorized/);
    // a class chosen wins over the default
    assert.doesNotMatch(P.options(LIST, { pickDefault: true, selected: 2 }), /value="1" selected/);
    assert.match(P.options(LIST, { lead: '<option value="">All</option>' }), /^<option value="">All<\/option>/);
});

test('keep: a class a picker does not list is added and chosen; a field without options takes the value', () => {
    const P = pick();
    const added = [];
    const select = { tagName: 'SELECT', value: '', options: [{ value: '' }, { value: '2' }], appendChild: (o) => { added.push(o); select.options.push(o); } };
    P.keep(select, 3, 'Old Shop (archived)');
    assert.equal(select.value, '3');
    assert.deepEqual(added.map(o => [o.value, o.textContent]), [['3', 'Old Shop (archived)']]);
    P.keep(select, 2, 'Retail');
    assert.equal(added.length, 1);
    // no words: nothing added
    P.keep(select, 9, '');
    assert.equal(added.length, 1);
    const box = { tagName: 'INPUT', value: '' };
    P.keep(box, 5, 'x');
    assert.equal(box.value, '5');
    P.keep(null, 5, 'x');
});
