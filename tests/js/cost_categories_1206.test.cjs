// Cost categories (#1206): the lines the panel of job costs makes, group by
// group, and what a form's row says of its category. Drives the real
// invoices.js and cost_categories.js; every name and figure is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function fixture(categories, items = [{ id: 1, name: 'Billed costs' }, { id: 2, name: 'Fees', is_taxable: false }]) {
    const seen = { asked: 0 };
    const ctx = {
        console, window: {},
        App: { settings: {} },
        API: { get: async () => { seen.asked += 1; if (categories === null) throw new Error('away'); return categories; } },
        T: (s) => s, Terms: { text: (s) => s, isNonprofit: () => false },
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        hint: () => '',
        $: () => null, $$: () => [],
    };
    vm.createContext(ctx);
    for (const name of ['cost_categories.js', 'invoices.js']) vm.runInContext(read(name), ctx);
    vm.runInContext('this.C = CostCategories; this.I = InvoicesPage;', ctx);
    ctx.I._items = items;
    return { C: ctx.C, I: ctx.I, seen };
}

const plain = (x) => JSON.parse(JSON.stringify(x));
const OUTSIDE = { id: 5, name: 'Outside <consultants>', posting: 'item', markup_account_id: null };
const cost = (id, over = {}) => ({ bill_line_id: id, transaction_line_id: null, source: 'bill', number: 'A-1',
    vendor_name: 'Surveyor', description: 'Survey', job_id: 9, item_id: null, ...over });
const pick = (group, ...rows) => rows.map(([c, now]) => ({ cost: c, now, group }));

test('the costs of a category stand together, its markup after them, job by job', () => {
    const { I } = fixture([OUTSIDE]);
    const none = { markup: 10, ownLine: false, category: null };
    const outside = { markup: 7.5, ownLine: true, category: OUTSIDE };
    const picked = [...pick(outside, [cost(1), 100], [cost(2, { job_id: 8 }), 33.33]), ...pick(none, [cost(3), 50])];
    const lines = plain(I.jobCostLines(picked, [none, outside], '1', '2'));
    assert.deepEqual(lines.map(l => [l.rate, l.cost_category_id ?? null, !!l.is_category_markup, l.job_id]), [
        [55, null, false, 9],
        [100, 5, false, 9],
        [33.33, 5, false, 8],
        [7.5, 5, true, 9],
        [2.5, 5, true, 8],
    ]);
    assert.equal(lines[3].description, 'Markup 7.5%');
    assert.equal(lines[3].is_taxable, false, "the markup item's own");
    assert.equal(lines[3].billed_costs, undefined);
    // a line in none is what it was before there were categories
    assert.ok(!('cost_category_id' in lines[0]) && !('is_category_markup' in lines[0]));
});

test('a line needs an item only where the item says where it posts', () => {
    const { I } = fixture([OUTSIDE]);
    const own = (over) => ({ ...OUTSIDE, ...over });
    const needs = (c) => [I.needsItem(c), I.needsItem(c, true)];
    assert.deepEqual(needs(null), [true, true]);
    assert.deepEqual(needs(OUTSIDE), [true, true]);
    assert.deepEqual(needs(own({ markup_account_id: 3 })), [true, false]);
    assert.deepEqual(needs(own({ posting: 'cost_account' })), [false, true]);
    assert.deepEqual(needs(own({ posting: 'income_account', income_account_id: 4 })), [false, false]);
    const back = { markup: 0, ownLine: false, category: own({ posting: 'cost_account' }) };
    assert.equal(I.jobCostLines(pick(back, [cost(1), 10]), [back], '', '')[0].item_id, '');
    const item = { markup: 0, ownLine: false, category: OUTSIDE };
    assert.equal(I.jobCostLines(pick(item, [cost(1), 10]), [item], '', ''), null);
});

test('a row says its category only where the company has one', async () => {
    const row = (data) => ({ dataset: data });
    const off = fixture([]);
    await off.C.load();
    assert.deepEqual(plain(off.I.rowCategory(row({}))), {});
    // a line that has one keeps it, though none is in use now
    assert.deepEqual(plain(off.I.rowCategory(row({ costCategoryId: '5', categoryMarkup: '1' }))),
        { cost_category_id: 5, is_category_markup: true });
    const on = fixture([OUTSIDE]);
    await on.C.load();
    assert.deepEqual(plain(on.I.rowCategory(row({}))), { cost_category_id: null, is_category_markup: false });
    assert.ok(on.I.categoryBadge(OUTSIDE.name).includes('Outside &lt;consultants>'));
    assert.equal(on.I.categoryBadge(null), '');
});

test('a form has the field where there is a category to choose or one stored', async () => {
    const off = fixture([]);
    await off.C.load();
    assert.equal(off.C.fieldHtml('x', null, ''), '');
    assert.ok(off.C.fieldHtml('x', 7, '').includes('<option value="7" selected>A category no longer in use'));
    const on = fixture([OUTSIDE]);
    await on.C.load();
    await on.C.load();
    assert.equal(on.seen.asked, 1);
    assert.ok(on.C.fieldHtml('x', 5, '').includes('<option value="5" selected>Outside &lt;consultants>'));
    // a list that cannot be read is none, and is asked for again
    const away = fixture(null);
    assert.deepEqual(plain(await away.C.load()), []);
    assert.equal(away.C.on(), false);
    await away.C.load();
    assert.equal(away.seen.asked, 2);
});
