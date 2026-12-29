// + New Bank Account opens on an account already in the chart, and saving
// put the bank details there without a word: someone expecting a new account
// saw nothing appear, and the name typed was shown nowhere (#1708). The form
// says what Save will do, the message after it names the account, and the
// account's row shows the name typed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load({ confirmed = true, overview = [] } = {}) {
    const seen = { modals: [], posts: [], toasts: [], asked: [] };
    const nodes = {
        '#acct-choice-note': { textContent: '' },
        '#new-acct-fields': { style: {} },
        '#acct-ledger-note': { textContent: '' },
    };
    const field = (value) => ({ value, dataset: {} });
    const form = {
        account_id: field('7'), name: field('Prairie Operating'), bank_name: field('Example Bank'),
        last_four: field('0000'), opening_balance: field('0'), opening_date: field('2026-12-22'),
        new_name: field('Holiday Savings'), new_number: field(''), new_kind: field('bank'),
    };
    const select = { value: '7', form };
    const ctx = {
        console, setTimeout, clearTimeout, Promise, URLSearchParams,
        window: {}, location: { hash: '#/banking' },
        document: { addEventListener() {}, querySelector: () => select, querySelectorAll: () => [], getElementById: () => null },
        $: (s) => nodes[s] || null, $$: () => [],
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;'),
        accountLabel: (a, name = null) => (name !== null ? name : a.name), todayISO: () => '2026-12-22',
        formatCurrency: n => String(n), formatDate: s => s,
        T: s => s, Terms: { text: s => s, isNonprofit: () => false, isConstruction: () => false },
        toast: (m) => seen.toasts.push(m), closeModal() {},
        confirm: (m) => { seen.asked.push(m); return confirmed; },
        // on the release candidate a question is the app's own box (#1706)
        askConfirm: async (m) => { seen.asked.push(m); return confirmed; },
        openModal: (title, html) => seen.modals.push([title, html]),
        App: { navigate: async () => {}, settings: {} },
        AmountProblem: { show() {} },
        API: {
            get: async (url) => (url === '/banking/overview' ? overview
                : url.startsWith('/banking/accounts') ? []
                : url.startsWith('/accounts') ? [
                    { id: 7, name: 'Checking', bank_kind: 'bank' }, { id: 8, name: 'Savings', bank_kind: 'bank' }]
                : {}),
            post: async (url, body) => { seen.posts.push([url, body]); return { id: 31 }; },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'hint.js'), 'utf8'), ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'banking.js'), 'utf8') + '\nthis.BankingPage = BankingPage;', ctx);
    const choose = (value) => { select.value = value; form.account_id.value = value; ctx.BankingPage._toggleNewAcct(select); };
    return { B: ctx.BankingPage, seen, form, nodes, choose };
}

test('the form says which account the bank details will go to', async () => {
    const { B, seen, nodes, choose } = load();
    await B.showAccountForm();
    const [, html] = seen.modals[0];
    assert.match(html, /<select name="account_id" aria-describedby="acct-choice-note"/);
    assert.match(html, /<div id="acct-choice-note"[^>]*role="status">/);
    const note = nodes['#acct-choice-note'];
    assert.equal(note.textContent, 'These bank details will be added to your existing account: Checking. No new account is created.');
    choose('8');
    assert.equal(note.textContent, 'These bank details will be added to your existing account: Savings. No new account is created.');
    choose('__new__');
    assert.equal(note.textContent, 'A new account will be created with these bank details.');
});

test('the message after saving names the existing account', async () => {
    const { B, seen, form } = load();
    await B.showAccountForm();
    await B.saveAccount({ preventDefault() {}, target: form });
    assert.deepEqual(seen.toasts, ['Bank details added to your existing account: Checking.']);
    // what is saved is as it was: one post, to the account chosen
    assert.deepEqual(seen.posts.map(p => p[0]), ['/banking/accounts']);
    assert.equal(seen.posts[0][1].account_id, 7);
});

test('the message after saving names a new account', async () => {
    const { B, seen, form, choose } = load();
    await B.showAccountForm();
    choose('__new__');
    await B.saveAccount({ preventDefault() {}, target: form });
    assert.deepEqual(seen.toasts, ['New account created: Holiday Savings. Its bank details are saved.']);
    assert.deepEqual(seen.posts.map(p => p[0]), ['/accounts', '/banking/accounts']);
});

test("the account's row on Bank Accounts shows the name typed, beside the bank and last four", async () => {
    const { B } = load({ overview: [{
        account_id: 7, name: 'Checking', bank_kind: 'bank', balance: 0, to_review: 0, last_reconciled: null,
        feed: { bank_account_id: 3, name: 'Prairie Operating', bank_name: 'Example Bank', last_four: '0000', legacy_balance: null },
    }] });
    const page = await B.render();
    assert.match(page, /id="bank-card-7-feed"[^>]*>\s*Prairie Operating · Example Bank \*\*\*\*0000\s*</);
    const row = (feed) => B._bankDetails({ name: 'Checking', feed });
    assert.equal(row({ name: 'Prairie Operating', bank_name: 'Example Bank', last_four: '0000' }),
        'Prairie Operating · Example Bank ****0000');
    assert.equal(row({ name: 'Prairie <Operating>', bank_name: null, last_four: null }), 'Prairie &lt;Operating>');
    // a name that only repeats the bank's or the account's is not said twice
    assert.equal(row({ name: 'Example Bank', bank_name: 'Example Bank', last_four: '0000' }), 'Example Bank ****0000');
    assert.equal(row({ name: 'Checking', bank_name: 'Example Bank', last_four: null }), 'Example Bank');
    assert.equal(row({ name: 'Checking', bank_name: null, last_four: null }), 'Checking');
});

test('importing the first file asks for the bank details in plain words', async () => {
    const { B, seen } = load({ confirmed: false });
    B._ctx = { accountId: 7, accountName: 'Checking' };
    await B.showOFXImport(7);
    B._ctx = null;
    await B.showOFXImport(8);
    assert.deepEqual(seen.asked, [
        "Before the first file goes into Checking, SlowBooks Pro asks for the account's bank details. It keeps them, so you are asked only once. Enter them now?",
        "Before the first file goes into this account, SlowBooks Pro asks for the account's bank details. It keeps them, so you are asked only once. Enter them now?",
    ]);
    assert.deepEqual(seen.modals, []);  // Cancel leaves everything as it was
});

test('"statement identity" is nowhere on a page', () => {
    for (const f of fs.readdirSync(JS).filter(n => n.endsWith('.js'))) {
        assert.doesNotMatch(fs.readFileSync(path.join(JS, f), 'utf8'), /statement identit/i, f);
    }
});
