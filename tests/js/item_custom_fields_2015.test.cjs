// Custom fields on items (#2015). The item form shows a labeled text box for
// each field the company has named in Settings and nothing for the others;
// the list's search box reads what is in them; and Settings has a section
// where the five fields are named and where each, and the item's Code, is
// ticked to print on purchase orders and on bills.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '..', '..', 'app', 'static', 'js');
const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function items(settings) {
    const ctx = { console, window: {}, escapeHtml, App: { settings }, T: (s) => s };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'items.js'), 'utf8') + '\nthis.ItemsPage = ItemsPage;', ctx);
    return ctx.ItemsPage;
}

function settingsSection(settings) {
    const ctx = {
        console, escapeHtml,
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        document: { getElementById: () => null },
        setTimeout() {},
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'hint.js'), 'utf8') + '\nthis.hintList = hintList;', ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'settings.js'), 'utf8') + '\nthis.page = SettingsPage;', ctx);
    return ctx.page._itemCustomFieldsHtml(settings);
}

const inputs = (html) => [...html.matchAll(/<input\b[^>]*>/g)].map((m) => {
    const attr = (name) => (m[0].match(new RegExp(`\\b${name}="([^"]*)"`)) || [])[1];
    return { name: attr('name'), id: attr('id'), value: attr('value'), max: attr('maxlength'), checked: /\bchecked\b/.test(m[0]), tag: m[0] };
});

test('a company that names no field has no custom group on the item form', () => {
    const P = items({});
    assert.equal(P.customFields().length, 0);
    assert.equal(P.customFieldsHtml({ custom1: 'A-14-3' }), '');
});

test('the item form shows a labeled box for each named field, and only those', () => {
    const P = items({ item_custom1_name: 'Bin', item_custom2_name: '   ', item_custom4_name: 'Shelf <top>' });
    // (the page's own arrays belong to its context: compared as text)
    assert.equal(P.customFields().map((f) => `${f.key}=${f.name}`).join('|'), 'custom1=Bin|custom4=Shelf <top>');
    const html = P.customFieldsHtml({ custom1: 'A-14-3', custom2: 'hidden', custom4: 'Row "9"' });
    assert.match(html, /<fieldset id="item-custom-fields"/);
    assert.match(html, /<legend[^>]*>Custom fields<\/legend>/);
    const boxes = inputs(html);
    assert.deepEqual(boxes.map((b) => [b.name, b.id, b.value, b.max]), [
        ['custom1', 'item-custom1', 'A-14-3', '200'],
        ['custom4', 'item-custom4', 'Row &quot;9&quot;', '200'],
    ]);
    // each box is labeled with the company's name for it, escaped
    assert.match(html, /<label for="item-custom1">Bin<\/label>/);
    assert.match(html, /<label for="item-custom4">Shelf &lt;top&gt;<\/label>/);
    assert.ok(!html.includes('hidden'), 'a field with no name shows nothing of its value');
});

test('a new item starts with the named boxes empty', () => {
    const P = items({ item_custom3_name: 'Aisle' });
    assert.deepEqual(inputs(P.customFieldsHtml({})).map((b) => [b.name, b.value]), [['custom3', '']]);
});

test('the search box finds what is in a named field, and not in one without a name', () => {
    const item = { name: 'Widget', code: 'WID-100', custom1: 'A-14-3', custom2: 'Zebra' };
    const named = items({ item_custom1_name: 'Bin' });
    assert.equal(named._matches(item, 'a-14'), true);
    assert.equal(named._matches(item, 'wid-1'), true);
    assert.equal(named._matches(item, 'zebra'), false);
    const plain = items({});
    assert.equal(plain._matches(item, 'a-14'), false);
    assert.equal(plain._matches(item, 'widget'), true);
});

test('Settings names five fields and ticks each, and the Code, for each document', () => {
    const html = settingsSection({ item_custom1_name: 'Bin "A"', item_custom1_print_po: 'true', item_code_print_bill: 'true' });
    assert.match(html, /<div class="settings-section" data-group="lists" id="settings-item-custom-fields"/);
    assert.match(html, /<h3 id="settings-h-item-custom-fields">Item Custom Fields<\/h3>/);
    const boxes = inputs(html);
    const names = boxes.filter((b) => /_name$/.test(b.name));
    assert.deepEqual(names.map((b) => [b.name, b.value, b.max]), [
        ['item_custom1_name', 'Bin &quot;A&quot;', '40'],
        ['item_custom2_name', '', '40'],
        ['item_custom3_name', '', '40'],
        ['item_custom4_name', '', '40'],
        ['item_custom5_name', '', '40'],
    ]);
    for (const b of names) assert.match(html, new RegExp(`<label for="${b.id}">Field \\d</label>`));
    const ticks = boxes.filter((b) => /_print_/.test(b.name));
    assert.deepEqual(ticks.map((b) => b.name), ['code', 'custom1', 'custom2', 'custom3', 'custom4', 'custom5']
        .flatMap((k) => [`item_${k}_print_po`, `item_${k}_print_bill`]));
    // only the two that were saved on are ticked; every other box is off
    assert.deepEqual(ticks.filter((b) => b.checked).map((b) => b.name), ['item_code_print_bill', 'item_custom1_print_po']);
    for (const b of ticks) {
        // saved as "true" or "false" by the form's own rule for a box
        assert.match(b.tag, /type="checkbox"/);
        assert.match(b.tag, /value="true" data-bool/);
        assert.match(b.tag, /aria-label="Print (the item's Code|custom field \d) on (purchase orders|bills)"/);
    }
});

test('with nothing saved, no field is named and no box is ticked', () => {
    const boxes = inputs(settingsSection({}));
    assert.equal(boxes.length, 17);
    assert.ok(boxes.every((b) => !b.checked && !b.value.replace('true', '')));
});

test('the section says that nothing prints until a box is ticked', () => {
    const html = settingsSection({});
    assert.match(html, /Unticked, as every box starts, purchase orders print exactly as they always have\./);
    assert.match(html, /Unticked, as every box starts, bills print exactly as they always have\./);
});
