// The journal entry's account picker names each account by its path and
// leaves inactive accounts out. A QuickBooks import names a sub-account by
// its leaf, so a chart with "Insurance" under several parents offered a
// row of identical "Insurance" options, retired ones among them, and
// nothing said which was which. A line that already uses an inactive
// account (an edit, a memorized entry) still shows it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../app/static/js', file), 'utf8');

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[character]);

function page(accounts) {
    const context = {
        window: {},
        document: { addEventListener: () => {} },
        escapeHtml,
        // utils.js's, with account numbers on
        accountLabel: (a, name = null) => escapeHtml(
            (a.account_number ? `${a.account_number} - ` : '') + (name !== null ? name : a.name)),
    };
    vm.createContext(context);
    vm.runInContext(read('app.js') + '\nthis.App = App;', context);
    vm.runInContext(read('journal.js') + '\nthis.JournalPage = JournalPage;', context);
    context.JournalPage._accounts = accounts;
    return context.JournalPage;
}

const acct = (id, name, parent_id = null, extra = {}) => ({
    id, name, parent_id, account_number: null, account_type: 'expense', is_active: true, ...extra,
});

// the API's order: by number, then name
const CHART = [
    acct(1, 'Accounts Payable', null, { account_number: '2000', account_type: 'liability' }),
    acct(2, 'Insurance', 1, { account_type: 'liability', is_active: false }),
    acct(3, 'Insurance'),
    acct(4, 'Rental One'),
    acct(5, 'Insurance', 4),
    acct(6, 'Old Rentals', null, { is_active: false }),
    acct(7, 'Insurance', 6, { is_active: false }),
];

const options = html => [...html.matchAll(/<option value="(\d+)">([^<]*)<\/option>/g)]
    .map(([, id, label]) => [Number(id), label]);

test('each account is named by its path, in tree order', () => {
    assert.deepEqual(options(page(CHART)._accountOptions()), [
        [1, '2000 - Accounts Payable'],
        [3, 'Insurance'],
        [4, 'Rental One'],
        [5, 'Rental One: Insurance'],
    ]);
});

test('inactive accounts are left out, a sub-account of an inactive parent too', () => {
    const ids = options(page(CHART)._accountOptions()).map(([id]) => id);
    for (const gone of [2, 6, 7]) assert.ok(!ids.includes(gone), `account ${gone} offered`);
});

// a <select> as fillLine uses it
function row(html) {
    const select = {
        options: options(html).map(([id, label]) => ({ value: String(id), label })),
        value: '',
        insertAdjacentHTML(_where, more) {
            for (const [id, label] of options(more)) select.options.push({ value: String(id), label });
        },
    };
    const inputs = {};
    return {
        select,
        querySelector: sel => (sel === '.je-account' ? select
            : ['.je-desc', '.je-debit', '.je-credit'].includes(sel) ? (inputs[sel] = inputs[sel] || { value: '' }) : null),
    };
}

test('a line that uses an inactive account still shows it, named and marked', () => {
    const journal = page(CHART);
    const r = row(journal._accountOptions());
    journal.fillLine(r, { account_id: 2, debit: 20.98, credit: 0 });
    const added = r.select.options.find(o => o.value === '2');
    assert.equal(added.label, 'Accounts Payable: Insurance (inactive)');
    assert.equal(r.select.value, 2);
});

test('a line on an active account adds nothing', () => {
    const journal = page(CHART);
    const r = row(journal._accountOptions());
    const before = r.select.options.length;
    journal.fillLine(r, { account_id: 5, debit: 0, credit: 10 });
    assert.equal(r.select.options.length, before);
});

test('the form and an added line both use the same list', () => {
    const src = read('journal.js');
    assert.equal((src.match(/JournalPage\._accountOptions\(\)/g) || []).length, 2);
    assert.doesNotMatch(src, /_accounts\.map\(a =>/);
    assert.doesNotMatch(src, /accounts\.map\(a =>\s*`<option/);
});
