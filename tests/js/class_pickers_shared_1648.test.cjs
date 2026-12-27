// Every class picker, class column and class filter goes through ClassPick
// (utils.js, #1648, discussion #1647), and drawing them there changed
// nothing a person sees or a form sends: each page below draws its class
// parts as it drew them before (tests/js/fixtures/class_pickers_1648_before.json,
// recorded from the pages as they were, by class_pickers_render.cjs) — the
// same ids, names, aria-labels, options in the same order, the same one
// chosen, the same handlers, the same headings and cells. Whitespace between
// and inside tags and the order of a tag's attributes are not compared:
// neither draws. tests/test_class_pickers_shared.py fails a page that draws
// one by hand. The Transfer History rows in the recording carry the Actions
// column as it is now (#1647): that column is beside the class cell, not of it.
// Make Deposits' recording also holds the fee line's class picker and its
// table (#1689), added to the page after the recording; every part recorded
// before is still there, in the same order.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const { context, renderAll, renderPages, classFragments } = require('./class_pickers_render.cjs');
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

function pick(on = true) {
    const ctx = {
        featureOn: (key) => key !== 'classes' || on,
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

// ---- Classes turned off (#1648) ---------------------------------------------

test('off: each helper draws no class field, heading or filter; a form keeps the record\'s class unseen', () => {
    const P = pick(false);
    assert.equal(P.shown(), false);
    assert.equal(pick(true).shown(), true);
    const o = { id: 'x-class', name: 'class_id', cls: 'x', list: LIST, selected: 3, aria: 'Line 1 class', attrs: ' onchange="f()"' };
    // a field: hidden, the record's own class in it, nothing else
    assert.equal(P.group(o), '<input type="hidden" id="x-class" name="class_id" class="x" value="3">');
    assert.equal(P.picker(o), P.group(o));
    assert.equal(P.group({ ...o, bare: true, label: 'Class:' }), P.group(o));
    assert.equal(P.group({ ...o, selected: null }), '<input type="hidden" id="x-class" name="class_id" class="x" value="">');
    assert.equal(P.group({ ...o, kept: '' }), '<input type="hidden" id="x-class" name="class_id" class="x" value="">');
    // a line: a hidden cell under a hidden heading, so the columns after it keep theirs
    assert.equal(P.lineHead(' style="width:9em"'), '<th scope="col" hidden></th>');
    assert.equal(P.lineCell({ ...o, tdAttrs: ' class="c"' }), '<td class="c" hidden><input type="hidden" id="x-class" name="class_id" class="x" value="3"></td>');
    // a filter, a read-only column and a view's line: nothing
    assert.equal(P.filter({ ...o, group: true }), '');
    assert.equal(P.head(), '');
    assert.equal(P.text('Retail'), '');
    assert.equal(JSON.stringify(P.column('class_name')), '[]');
    assert.equal(JSON.stringify(P.column()), '[]');
    assert.equal(P.said('Retail'), '');
    // on, each draws as before
    const On = pick(true);
    assert.match(On.group(o), /^<div class="form-group"><label for="x-class">Class<\/label>\s*<select id="x-class"/);
    assert.equal(On.head(), '<th scope="col">Class</th>');
    assert.equal(JSON.stringify(On.column('class_name')), JSON.stringify([{ label: 'Class', key: 'class_name' }]));
});

test('off: no page draws a class picker, heading, filter or view line, and each form carries its record\'s class', async () => {
    const pages = await renderPages(JS, ['classes']);
    // what the on pages draw shows (the before/after test), off draws none of it
    const on = await renderAll(JS);
    for (const [page, html] of Object.entries(pages)) {
        assert.ok(on[page].length, page);
        assert.doesNotMatch(html, /<label[^>]*>\s*(Class|Fund)\b/, `${page}: a label`);
        assert.doesNotMatch(html, /<th[^>]*>\s*(Class|Fund)\s*</, `${page}: a heading`);
        assert.doesNotMatch(html, /<strong>Class:<\/strong>/, `${page}: a view line`);
        for (const m of html.matchAll(/<select\b[^>]*>/g)) {
            assert.doesNotMatch(m[0], /(id|name|class)="[^"]*(class|fund)\b/i, `${page}: ${m[0]}`);
        }
        // every heading row and its first row have as many cells (the
        // line cells' table is the probe's own: three cells under one head;
        // the Classes page is not drawn at all while off, its address says
        // the area is turned off)
        if (page === 'Nonprofit line cells' || page === 'Views and the Classes page') continue;
        for (const t of html.matchAll(/<thead>\s*<tr>([\s\S]*?)<\/tr>\s*<\/thead>\s*<tbody[^>]*>\s*<tr[^>]*>([\s\S]*?)<\/tr>/g)) {
            const heads = (t[1].match(/<th\b[^>]*>/g) || []).map(h => Number((h.match(/colspan="(\d+)"/) || [0, 1])[1])).reduce((a, b) => a + b, 0);
            const cells = (t[2].match(/<td\b[^>]*>/g) || []).map(h => Number((h.match(/colspan="(\d+)"/) || [0, 1])[1])).reduce((a, b) => a + b, 0);
            if (cells > 1) assert.equal(cells, heads, `${page}: ${t[1].replace(/\s+/g, ' ').slice(0, 120)}`);
        }
    }
    // the class an existing record has rides along, unseen
    const kept = (page) => [...pages[page].matchAll(/<input type="hidden"([^>]*)>/g)].map(m => m[1].replace(/\s+/g, ' ').trim());
    assert.ok(kept('classFormGroupHtml').includes('name="class_id" value="4"'), kept('classFormGroupHtml').join(' | '));
    assert.ok(kept('Bank Rules').includes('id="bank-rule-class" name="class_id" value="3"'), kept('Bank Rules').join(' | '));
    assert.ok(kept('Make Deposits').includes('class="dep-other-class" value="4"'), kept('Make Deposits').join(' | '));
    assert.ok(kept('Nonprofit line cells').includes('class="line-class-fund" value="2"'), kept('Nonprofit line cells').join(' | '));
    // and a new one sends none
    assert.ok(kept('PaymentClass.groupHtml').every(a => a.endsWith('value=""')));
});

test('off: the warning about a blank class says nothing, whatever Settings asks', async () => {
    for (const [off, warns] of [[[], true], [['classes'], false]]) {
        const { ctx, run } = context(JS, { settings: { class_warn_blank: 'true' } });
        ctx.FEATURES_OFF.push(...off);
        let asked = 0;
        ctx.askConfirm = () => { asked += 1; return false; };
        run('askConfirm = this.askConfirm');
        assert.equal(run('ClassWarn.enabled()'), warns, String(off));
        // a form whose field is blank (a new record) saves without asking
        ctx.F = { class_id: { value: '' } };
        assert.equal(await run('ClassWarn.ok(F)'), !warns);
        assert.equal(await run('ClassWarn.okValue(null)'), !warns);
        assert.equal(asked, warns ? 2 : 0);
    }
});
