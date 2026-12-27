// Attn (#1231): a document's picker lists its customer's (or vendor's)
// active contacts from the list the form already read, keeps the one saved
// on the document by the name saved with it (inactive or not), lists a saved
// name whose contact row is gone as "kept" and does not send it back.
// ContactsPanel.contactOptions and contactPayload.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function panel() {
    const context = {
        window: {},
        hint: () => '',
        escapeHtml: value => String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        Terms: { text: s => s },
        API: {},
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/contacts.js'), 'utf8'), context);
    return context.window.ContactsPanel;
}

const options = html => [...html.matchAll(/<option value="([^"]*)" ?(selected)?>([^<]*)</g)].map(m => [m[1], !!m[2], m[3]]);
const plain = v => JSON.parse(JSON.stringify(v));

const OWNERS = [
    { id: 7, contacts: [
        { id: 3, display_name: 'Avery Quill', is_active: true },
        { id: 4, display_name: 'Blake Ward', is_active: false },
        { id: 5, display_name: 'Casey Lin', is_active: true },
    ] },
    { id: 8, contacts: [{ id: 9, display_name: 'Drew Park', is_active: true }] },
];

test('the picker lists the active contacts, none picked', () => {
    const P = panel();
    assert.deepEqual(options(P.contactOptions(OWNERS, '7')), [
        ['', false, 'None'], ['3', false, 'Avery Quill'], ['5', false, 'Casey Lin'],
    ]);
    // another owner, or none at all
    assert.deepEqual(options(P.contactOptions(OWNERS, 8)), [['', false, 'None'], ['9', false, 'Drew Park']]);
    assert.deepEqual(options(P.contactOptions(OWNERS, '')), [['', false, 'None']]);
    assert.deepEqual(options(P.contactOptions(null, '7')), [['', false, 'None']]);
});

test('the saved pick is listed by its saved name, inactive or not', () => {
    const P = panel();
    assert.deepEqual(options(P.contactOptions(OWNERS, '7', 4, 'Blake Ward-Old')), [
        ['', false, 'None'], ['3', false, 'Avery Quill'], ['4', true, 'Blake Ward-Old (inactive)'], ['5', false, 'Casey Lin'],
    ]);
    // a pick saved with no name shows the contact's own
    assert.deepEqual(options(P.contactOptions(OWNERS, '7', 5)).find(o => o[1]), ['5', true, 'Casey Lin']);
});

test('a saved name whose contact is gone is kept, and a save leaves it', () => {
    const P = panel();
    assert.deepEqual(options(P.contactOptions(OWNERS, '7', '', 'Pat Old')), [
        ['', false, 'None'], ['3', false, 'Avery Quill'], ['5', false, 'Casey Lin'], ['kept', true, 'Pat Old'],
    ]);
    assert.deepEqual(plain(P.contactPayload({ contact_id: { value: 'kept' } })), {});
    assert.deepEqual(plain(P.contactPayload({ contact_id: { value: '5' } })), { contact_id: 5 });
    assert.deepEqual(plain(P.contactPayload({ contact_id: { value: '' } })), { contact_id: null });
    // a form with no picker sends nothing
    assert.deepEqual(plain(P.contactPayload({})), {});
});

test('a name is escaped', () => {
    const P = panel();
    const html = P.contactOptions([{ id: 1, contacts: [{ id: 2, display_name: '<b>"Q"</b>', is_active: true }] }], 1);
    assert.ok(!html.includes('<b>'));
    assert.ok(html.includes('&lt;b>&quot;Q&quot;&lt;/b>'));
});
