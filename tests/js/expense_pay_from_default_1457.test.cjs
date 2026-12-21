// Enter Expense's Paid From follows the default pay-from account (#1457):
// a new expense opens on it when it is set and active, ahead of the default
// deposit account (#1005); with none, or one made inactive, the #1005 rules
// stand. Run against the page's own function and utils.js's PayFromAccounts.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..');
const src = fs.readFileSync(path.join(ROOT, 'app', 'static', 'js', 'expenses.js'), 'utf8');
const utils = fs.readFileSync(path.join(ROOT, 'app', 'static', 'js', 'utils.js'), 'utf8');
const pick = (text, name) => {
    const start = text.indexOf(name + '(');
    const open = text.indexOf('{', start);
    let depth = 0, i = open;
    for (; i < text.length; i++) { if (text[i] === '{') depth++; else if (text[i] === '}') { depth--; if (!depth) break; } }
    return 'function ' + text.slice(start, i + 1);
};
// utils.js's PayFromAccounts object, whole
const payFromSrc = (() => {
    const start = utils.indexOf('const PayFromAccounts = {');
    const end = utils.indexOf('\n};', start);
    return utils.slice(start, end + 3);
})();

const ctx = {
    String,
    DepositAccounts: { startId: (banks, s) => { const d = String((s || {}).default_deposit_account_id || ''); return banks.some(a => String(a.id) === d && a.is_active !== false) ? d : ''; } },
};
vm.createContext(ctx);
vm.runInContext(payFromSrc + ';this.PayFromAccounts = PayFromAccounts;' + pick(src, 'startPaidFrom') + '; this.startPaidFrom = startPaidFrom;', ctx);

const list = [
    { id: 2, name: 'Savings', bank_kind: 'bank', is_active: true },
    { id: 3, name: 'Main Checking', bank_kind: 'bank', is_active: true },
    { id: 4, name: 'Visa', bank_kind: 'credit_card', is_active: true },
];

test('a new expense opens on the default pay-from account', () => {
    assert.strictEqual(ctx.startPaidFrom(list, { default_pay_from_account_id: '4' }).id, 4);
    // ahead of the default deposit account
    assert.strictEqual(ctx.startPaidFrom(list, { default_pay_from_account_id: '4', default_deposit_account_id: 2 }).id, 4);
});

test('with none, or one not on the list, the #1005 rules stand', () => {
    assert.strictEqual(ctx.startPaidFrom(list, { default_pay_from_account_id: '' }).id, 3);
    assert.strictEqual(ctx.startPaidFrom(list, { default_pay_from_account_id: '', default_deposit_account_id: 2 }).id, 2);
    // made inactive or deleted since: not on the list
    assert.strictEqual(ctx.startPaidFrom(list, { default_pay_from_account_id: '9' }).id, 3);
    const inactive = list.map(a => (a.id === 4 ? { ...a, is_active: false } : a));
    assert.strictEqual(ctx.startPaidFrom(inactive, { default_pay_from_account_id: '4' }).id, 3);
});

test('the setting\'s hint names every place that follows it', () => {
    const settings = fs.readFileSync(path.join(ROOT, 'app', 'static', 'js', 'settings.js'), 'utf8');
    const line = settings.split('\n').find(l => l.includes("id: 'settings-default-pay-from-account-help'"));
    assert.ok(line);
    for (const place of ['Pay Bills', 'Enter Expense', 'Paid From', 'through the API', 'says which account it used']) {
        assert.ok(line.includes(place), place);
    }
});
