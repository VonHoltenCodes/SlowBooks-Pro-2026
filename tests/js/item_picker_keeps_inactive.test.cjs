// A line keeps the item it was saved with when that item has been made
// inactive since (found in the 2.33.1 gate's third round). The entry forms
// offer active items only, so the line's select fell back to "--" and
// saving the document dropped the item from the line. The shared picker
// now adds the line's own item, for that line alone, selected and marked
// inactive. Names and numbers are made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load(api) {
    const ctx = { console, escapeHtml: esc, API: api || { get: async () => { throw new Error('no read expected'); } }, window: {}, document: {} };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'item_quick_add.js'), 'utf8'), ctx);
    vm.runInContext('this.ItemQuickAdd = ItemQuickAdd;', ctx);
    return ctx.ItemQuickAdd;
}

const ACTIVE = [{ id: 1, name: 'Test Item A', code: '' }, { id: 2, name: 'Test Item B', code: 'TB-2' }];
const selected = html => [...html.matchAll(/<option value="([^"]*)"[^>]* selected[^>]*>([^<]*)<\/option>/g)].map(m => [m[1], m[2]]);

test('a listed item is selected as before and nothing is added', () => {
    const Q = load();
    const html = Q.options(ACTIVE, 2);
    assert.deepEqual(selected(html), [['2', 'TB-2 — Test Item B']]);
    assert.ok(!html.includes('(inactive)'));
    assert.equal((html.match(/<option /g) || []).length, 4);  // --, + Add item, two items
    assert.ok(!Q.options(ACTIVE).includes(' selected'));
    assert.ok(!Q.options(ACTIVE, '').includes(' selected'));
});

test("a line's own item the list no longer offers stays selected, named and marked", async () => {
    const reads = [];
    const Q = load({ get: async url => { reads.push(url); return { id: 7, name: 'Retired <Item>', code: 'R-7', is_active: false }; } });
    await Q.hold(ACTIVE, [{ item_id: 7 }, { item_id: 2 }, { item_id: '' }, { item_id: null }, { item_id: 7 }]);
    assert.deepEqual(reads, ['/items/7']);  // only the one the list lacks, once
    const html = Q.options(ACTIVE, 7);
    assert.deepEqual(selected(html), [['7', 'R-7 — Retired &lt;Item&gt; (inactive)']]);
    // offered to that line only: another line's picker does not list it
    assert.ok(!Q.options(ACTIVE, 1).includes('value="7"'));
    assert.ok(!Q.options(ACTIVE).includes('value="7"'));
    // the id the form saves is the line's own
    assert.equal(Q.itemId({ value: selected(html)[0][0] }), 7);
});

test('with the name unread the item is still kept, by its number', async () => {
    const Q = load({ get: async () => { throw new Error('offline'); } });
    await Q.hold(ACTIVE, [{ item_id: 9 }]);
    assert.deepEqual(selected(Q.options(ACTIVE, 9)), [['9', 'Item #9 (inactive)']]);
    // and where hold() was never called
    assert.deepEqual(selected(load().options(ACTIVE, 12)), [['12', 'Item #12 (inactive)']]);
});

test('every form that edits a saved document reads the items its lines hold', () => {
    for (const [file, doc] of [['invoices.js', 'inv'], ['estimates.js', 'est'], ['recurring.js', 'rec'], ['purchase_orders.js', 'po'], ['bills.js', 'bill']]) {
        const src = fs.readFileSync(path.join(JS, file), 'utf8');
        assert.ok(src.includes(`await ItemQuickAdd.hold(items, ${doc}.lines)`), file);
    }
});
