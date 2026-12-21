// Attention (#1231): a document's box lists its customer's (or vendor's)
// active contacts and keeps the one saved on it, by the name saved; a change
// of customer lists the new one's and picks none; a saved name whose contact
// row is gone is kept and not sent back. ContactsPanel's watchAttn and
// attnPayload, on a stand-in form.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function panel(contactsByOwner) {
    const asked = [];
    const context = {
        window: {},
        hint: () => '',
        escapeHtml: value => String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        Terms: { text: s => s },
        API: { get: async url => { asked.push(url); return contactsByOwner[url] || []; } },
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/contacts.js'), 'utf8'), context);
    return { P: context.window.ContactsPanel, asked };
}

// a select and an owner select as the form holds them
function form(owner, data) {
    const listeners = {};
    const select = {
        dataset: { ...data }, value: '', innerHTML: '',
        addEventListener: (ev, f) => { listeners['attn:' + ev] = f; },
    };
    // the value follows the option marked selected, as a browser's does
    Object.defineProperty(select, 'innerHTML', {
        set(html) { this._html = html; const m = html.match(/<option value="([^"]*)" selected>/); this.value = m ? m[1] : ''; },
        get() { return this._html; },
    });
    const ownerSelect = { value: owner, dataset: {}, addEventListener: (ev, f) => { listeners['owner:' + ev] = f; } };
    return {
        select, ownerSelect, listeners,
        querySelector: sel => (sel === '[name="attn_contact_id"]' ? select : ownerSelect),
    };
}

const plain = v => JSON.parse(JSON.stringify(v));
const options = html => [...html.matchAll(/<option value="([^"]*)"( selected)?>([^<]*)</g)].map(m => [m[1], !!m[2], m[3]]);

const HARBOR = [
    { id: 3, display_name: 'Avery Quill', is_active: true },
    { id: 4, display_name: 'Blake Ward', is_active: false },
    { id: 5, display_name: 'Casey Lin', is_active: true },
];

test('the box lists the active contacts and keeps the saved one by its saved name', async () => {
    const { P, asked } = panel({ '/customers/7/contacts': HARBOR });
    const f = form('7', { attnOwner: '7', attnId: '4', attnName: 'Blake Ward-Old' });
    await P.watchAttn(f, 'customer_id', 'customers');
    assert.deepEqual(asked, ['/customers/7/contacts']);
    assert.deepEqual(options(f.select.innerHTML), [
        ['', false, 'None'], ['3', false, 'Avery Quill'], ['4', true, 'Blake Ward-Old'], ['5', false, 'Casey Lin'],
    ]);
    assert.deepEqual(plain(P.attnPayload(f)), { attn_contact_id: 4 });
});

test('another customer lists its own contacts and picks none; back again, the saved one', async () => {
    const { P } = panel({ '/customers/7/contacts': HARBOR, '/customers/9/contacts': [{ id: 8, display_name: 'Drew', is_active: true }] });
    const f = form('7', { attnOwner: '7', attnId: '3', attnName: 'Avery Quill' });
    await P.watchAttn(f, 'customer_id', 'customers');
    f.ownerSelect.value = '9';
    await f.listeners['owner:change']();
    assert.deepEqual(options(f.select.innerHTML), [['', false, 'None'], ['8', false, 'Drew']]);
    assert.equal(f.select.value, '');
    assert.deepEqual(plain(P.attnPayload(f)), { attn_contact_id: null });
    f.ownerSelect.value = '7';
    await f.listeners['attn:focus']();  // changed by the form itself: read as the box opens
    assert.equal(f.select.value, '3');
});

test('a saved name whose contact is gone stays, and is not sent back', async () => {
    const { P } = panel({ '/vendors/2/contacts': [] });
    const f = form('2', { attnOwner: '2', attnId: '', attnName: 'Lee Rep' });
    await P.watchAttn(f, 'vendor_id', 'vendors');
    assert.deepEqual(options(f.select.innerHTML), [['', false, 'None'], ['kept', true, 'Lee Rep']]);
    assert.deepEqual(plain(P.attnPayload(f)), {});
});

test('the view line is there only when a contact was picked', () => {
    const { P } = panel({});
    assert.equal(P.attnViewHtml({ attn_name: null }), '');
    assert.equal(P.attnViewHtml({ attn_name: 'A & B' }), '<strong>Attention:</strong> A &amp; B<br>');
});
