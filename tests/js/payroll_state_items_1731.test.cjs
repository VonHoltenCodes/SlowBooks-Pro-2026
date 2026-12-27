// Settings → Payroll Accounts draws a picker per state item (#1731): the
// states the company pays people in are in view, the others are behind one
// line but still in the form, so a Save keeps what they hold.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ctx = { escapeHtml: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;') };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/settings.js'), 'utf8')
    + '\nthis.SettingsPage = SettingsPage;', ctx);

const piece = (key, label, in_use, chosen = '') => ({
    key, label, in_use, chosen, hint: '', problem: '', kinds: ['liability'], default: { id: 7, label: '2370 Other' },
});
const choices = { liability: [{ id: 9, label: '2371 L&I Payable' }] };
const draw = (state_pieces) => ctx.SettingsPage._payrollStateItemsHtml({ pieces: [], state_pieces, choices });

test('used states are in view and the rest are folded, all of them in the form', () => {
    const html = draw([piece('wa', 'Washington L&I', true, '9'), piece('ny', 'New York SDI', false)]);
    const fold = html.indexOf('<details');
    assert.ok(html.indexOf('name="wa"') < fold && html.indexOf('name="ny"') > fold);
    assert.match(html, /<summary>Other states<\/summary>/);
    assert.match(html, /value="9" selected>2371 L&amp;I Payable/);
    assert.match(html, /selected>Default \(2370 Other\)/);
    // the section's note describes the group
    const [entry] = ctx.SettingsPage._payrollStateItemsEntry({ state_pieces: [piece('wa', 'Washington L&I', true)] });
    assert.ok(html.includes(`aria-describedby="${entry.id}"`));
    assert.equal(html.match(/ data-admin>/g).length, 2);
});

test('with no state in use, one line opens them all; with nothing loaded, nothing is drawn', () => {
    assert.match(draw([piece('ny', 'New York SDI', false)]), /<summary>Every state<\/summary>/);
    assert.equal(ctx.SettingsPage._payrollStateItemsHtml(null), '');
    assert.equal(ctx.SettingsPage._payrollStateItemsEntry(null).length, 0);
});
