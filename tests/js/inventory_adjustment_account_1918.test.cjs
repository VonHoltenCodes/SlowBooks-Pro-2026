// Settings → Inventory → "Inventory adjustments post to" (#1918): the picker
// offers the chart's active expense and cost of goods sold accounts, its
// blank choice names where adjustments post with none chosen, and a saved
// choice that no longer stands stays selected, marked, with a line in the
// open saying adjustments post as if none were chosen.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ctx = {
    escapeHtml: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
    accountWords: (a) => (a.account_number ? `${a.account_number} - ${a.name}` : a.name),
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/settings.js'), 'utf8')
    + '\nthis.SettingsPage = SettingsPage;', ctx);

const CHART = [
    { id: 1, account_number: '1100', name: 'Accounts Receivable', account_type: 'asset', is_active: true },
    { id: 2, account_number: '1200', name: 'Undeposited Funds', account_type: 'asset', is_active: true },
    { id: 3, account_number: '1300', name: 'Inventory', account_type: 'asset', is_active: true },
    { id: 4, account_number: '2000', name: 'Accounts Payable', account_type: 'liability', is_active: true },
    { id: 5, account_number: '4000', name: 'Sales', account_type: 'income', is_active: true },
    { id: 6, account_number: '5000', name: 'Cost of Goods Sold', account_type: 'cogs', is_active: true },
    { id: 7, account_number: '6000', name: 'Advertising', account_type: 'expense', is_active: true },
    { id: 8, account_number: '', name: '6xxx <Shrinkage>', account_type: 'expense', is_active: true },
    { id: 9, account_number: '6900', name: 'Old Shrinkage', account_type: 'expense', is_active: false },
];
const draw = (chosen, chart = CHART) => ctx.SettingsPage._inventoryAdjustmentAccountHtml(
    { inventory_adjustment_account_id: chosen }, chart);
const options = (html) => [...html.matchAll(/<option value="([^"]*)"( selected)?>([^<]*)<\/option>/g)]
    .map((m) => ({ value: m[1], selected: !!m[2], text: m[3] }));

test('only active expense and cost of goods sold accounts are offered', () => {
    const opts = options(draw(''));
    assert.deepEqual(opts.map((o) => o.value), ['', '6', '7', '8']);
    assert.ok(opts[0].selected);
    assert.equal(opts[3].text, '6xxx &lt;Shrinkage>');
});

test('the blank choice says where adjustments post with none chosen', () => {
    assert.equal(options(draw(''))[0].text, 'None chosen: each item’s own cost of goods sold account');
    const with5900 = [...CHART, { id: 10, account_number: '5900', name: 'Inventory Adjustments', account_type: 'expense', is_active: true }];
    assert.equal(options(draw('', with5900))[0].text, 'None chosen: 5900 - Inventory Adjustments');
});

test('the chosen account is selected, with no warning', () => {
    const html = draw('8');
    assert.deepEqual(options(html).filter((o) => o.selected).map((o) => o.value), ['8']);
    assert.ok(!html.includes('settings-inventory-adjustment-account-gone'));
    assert.match(html, /<label for="settings-inventory-adjustment-account">Inventory adjustments post to<\/label>/);
    assert.match(html, /name="inventory_adjustment_account_id" id="settings-inventory-adjustment-account" aria-describedby="settings-inventory-adjustment-account-help" data-admin>/);
});

for (const [chosen, why, words] of [
    ['9', 'is inactive', '6900 - Old Shrinkage'],
    ['3', 'is no longer an expense or cost of goods sold account', '1300 - Inventory'],
    ['77', 'is no longer in the chart', '#77'],
]) {
    test(`a choice that no longer stands (${why}) stays selected and the page says so`, () => {
        const html = draw(chosen);
        const [sel] = options(html).filter((o) => o.selected);
        assert.equal(sel.value, chosen);
        assert.equal(sel.text, `(unavailable) ${words}`);
        const line = /id="settings-inventory-adjustment-account-gone"[^>]*>([^<]*)</.exec(html)[1];
        assert.ok(line.includes(`The account chosen (${words}) ${why}, so the choice no longer stands`));
        assert.ok(line.includes('post as if none were chosen, to each item’s own cost of goods sold account'));
    });
}

test('with no chart loaded the picker still draws, and keeps a saved choice', () => {
    assert.deepEqual(options(draw('', null)).map((o) => o.value), ['']);
    assert.deepEqual(options(draw('8', null)).map((o) => o.value), ['', '8']);
});
