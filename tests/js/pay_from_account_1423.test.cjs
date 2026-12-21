// Pay Bills' default pay-from account (#1423). Settings → Connections → Bill
// Payments has "Default pay-from account" (default_pay_from_account_id), a
// picker of the accounts Pay Bills itself offers: the chart's active bank and
// credit card accounts. Pay Bills opens with it in Pay From Account; it can
// still be changed for a run. None chosen, or one made inactive or deleted
// since, and Pay Bills opens on Select... as before. bills.js and settings.js
// are loaded alone, as the other probes load them, with PayFromAccounts taken
// from utils.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

const CHECKING = { id: 1, account_number: '1000', name: 'Checking', account_type: 'asset', is_control: true, bank_kind: 'bank', is_active: true };
const SAVINGS = { id: 2, account_number: '1010', name: 'Savings', account_type: 'asset', is_control: false, bank_kind: 'bank', is_active: true };
const UF = { id: 4, account_number: '1200', name: 'Undeposited Funds', account_type: 'asset', is_control: true, bank_kind: null, is_active: true };
const CARD = { id: 5, account_number: '2100', name: 'Visa', account_type: 'liability', is_control: false, bank_kind: 'credit_card', is_active: true };
const RENT = { id: 7, account_number: '6100', name: 'Rent', account_type: 'expense', is_control: false, bank_kind: null, is_active: true };
const CLOSED = { id: 6, account_number: '1030', name: 'Old Reserve', account_type: 'asset', is_control: false, bank_kind: 'bank', is_active: false };

const escapeHtml = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// utils.js in a context of its own, sharing the page's App (one global in
// the browser)
function payFromAccounts(App) {
    const ctx = { window: {}, App, document: { addEventListener() {} } };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'utils.js'), 'utf8') + '\nthis.PayFromAccounts = PayFromAccounts;', ctx);
    return ctx.PayFromAccounts;
}

// Pay Bills drawn as the app draws it. `offered` is what
// /accounts?bank=1&active_only=true answers: the server leaves inactive
// accounts out, so a deactivated default is not on it.
async function payBills(settings, offered = [CHECKING, SAVINGS, CARD]) {
    let modal = '';
    const App = { settings: JSON.parse(JSON.stringify(settings)), navigate() {} };
    const context = {
        console, window: {}, location: { hash: '#/' }, App,
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
        escapeHtml,
        formatCurrency: n => '$' + (Number(n) || 0).toFixed(2),
        formatDate: s => s || '',
        todayISO: () => '2026-12-11',
        T: s => s,
        hint: () => '',
        Terms: { text: s => s, isNonprofit: () => false, isConstruction: () => false },
        PaymentClass: { load: async () => {}, groupHtml: () => '' },
        PaymentTerms: { discountAccountOptions: () => '' },
        PayFromAccounts: payFromAccounts(App),
        openModal: (_title, html) => { modal = html; },
        $: () => null,
        $$: () => [],
        API: {
            get: async url => {
                if (url.startsWith('/vendors')) return [{ id: 9, name: 'Paper Supply' }];
                if (url.startsWith('/accounts?bank=1')) return JSON.parse(JSON.stringify(offered));
                if (url.startsWith('/accounts')) return [CHECKING, SAVINGS, UF, CARD, RENT];
                return [];
            },
        },
    };
    context.fetchAllPages = async url => (url.startsWith('/bills')
        ? [{ id: 31, bill_number: 'B-31', vendor_id: 9, vendor_name: 'Paper Supply', due_date: '2026-12-20', balance_due: 80 }]
        : []);
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'bills.js'), 'utf8') + '\nthis.BillsPage = BillsPage;', context);
    await context.BillsPage.showPayForm();
    return modal;
}

// a <select>'s options, in order: [value, text, selected]
function options(html, marker) {
    const at = html.indexOf(marker);
    assert.ok(at >= 0, `no ${marker}`);
    const select = html.slice(at, html.indexOf('</select>', at));
    return [...select.matchAll(/<option value="([^"]*)"([^>]*)>([^<]*)<\/option>/g)]
        .map(m => [m[1], m[3], /\bselected\b/.test(m[2])]);
}
const payFrom = html => options(html, 'name="pay_from_account_id"');

test('Pay Bills opens with the default pay-from account chosen', async () => {
    const opts = payFrom(await payBills({ default_pay_from_account_id: '2' }));
    assert.deepEqual(opts.filter(o => o[2]).map(o => o[0]), ['2']);
    // the list and its order are as before: only where it starts moves, so
    // the person can still pick another account for this run
    assert.deepEqual(opts.map(o => o[0]), ['', '1', '2', '5']);
});

test('a credit card account Pay Bills offers can be the default', async () => {
    const opts = payFrom(await payBills({ default_pay_from_account_id: '5' }));
    assert.deepEqual(opts.filter(o => o[2]).map(o => o[0]), ['5']);
});

test('with no default Pay Bills is as today: Select..., nothing marked', async () => {
    for (const settings of [{}, { default_pay_from_account_id: '' }]) {
        const opts = payFrom(await payBills(settings));
        assert.deepEqual(opts.map(o => o[0]), ['', '1', '2', '5']);
        assert.deepEqual(opts[0], ['', 'Select...', false]);
        assert.ok(!opts.some(o => o[2]), 'nothing is marked');
    }
});

test('a default deleted since opens Pay Bills as with none, without an error', async () => {
    const opts = payFrom(await payBills({ default_pay_from_account_id: '99' }));
    assert.ok(!opts.some(o => o[2]));
    assert.deepEqual(opts.map(o => o[0]), ['', '1', '2', '5']);
});

test('a default made inactive since opens Pay Bills as with none', async () => {
    // the server's active-only list leaves it out
    let opts = payFrom(await payBills({ default_pay_from_account_id: '6' }));
    assert.ok(!opts.some(o => o[2]));
    // and were it listed, an inactive one is still not where it starts
    opts = payFrom(await payBills({ default_pay_from_account_id: '6' }, [CHECKING, SAVINGS, CLOSED]));
    assert.ok(!opts.some(o => o[2]));
});

test('a default that is not a number is ignored', async () => {
    const opts = payFrom(await payBills({ default_pay_from_account_id: 'checking' }));
    assert.ok(!opts.some(o => o[2]));
});

test('the Make Deposits default does not choose the pay-from account', async () => {
    const opts = payFrom(await payBills({ default_deposit_account_id: '2' }));
    assert.ok(!opts.some(o => o[2]));
});

function expensePaidFrom(settings) {
    const src = fs.readFileSync(path.join(JS, 'expenses.js'), 'utf8');
    const pick = (name) => {
        const start = src.indexOf(name + '(');
        const open = src.indexOf('{', start);
        let depth = 0, i = open;
        for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}') { depth--; if (!depth) break; } }
        return 'function ' + src.slice(start, i + 1);
    };
    const context = {
        App: { settings },
        PayFromAccounts: payFromAccounts({ settings }),
        DepositAccounts: { startId: (banks, s) => { const d = String((s || {}).default_deposit_account_id || ''); return banks.some(a => String(a.id) === d && a.is_active !== false) ? d : ''; } },
    };
    vm.createContext(context);
    vm.runInContext(pick('startPaidFrom') + '; this.startPaidFrom = startPaidFrom;', context);
    const list = [CHECKING, SAVINGS, CARD];
    const start = context.startPaidFrom(list, settings);
    return list.map(a => [String(a.id), a.name, start && String(start.id) === String(a.id)]);
}

test('Enter Expense opens Paid From on the default pay-from account', () => {
    const opts = expensePaidFrom({ default_pay_from_account_id: '2' });
    assert.deepEqual(opts.filter(o => o[2]).map(o => o[0]), ['2']);
});

// Settings → Connections → Bill Payments
function settingsPage() {
    const context = {
        API: { get: async () => ({}) }, setTimeout() {}, T: v => v,
        Terms: { text: v => v, isNonprofit: () => false, isConstruction: () => false },
        escapeHtml,
        accountWords: a => `${a.account_number} - ${a.name}`,
        toast() {}, document: { getElementById: () => null },
    };
    vm.createContext(context);
    context.PendingFiles = { reset() {}, stripHtml: () => '', ids: () => [], saved() {}, render() {}, discard() {} };
    vm.runInContext(fs.readFileSync(path.join(JS, 'payment_terms.js'), 'utf8'), context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'settings.js'), 'utf8') + '\nthis.page = SettingsPage;', context);
    return context.page;
}
const ALL = [CHECKING, SAVINGS, UF, CARD, RENT, CLOSED];
const setting = html => options(html, 'name="default_pay_from_account_id"');

test('Settings: Default pay-from account is a labelled picker of what Pay Bills offers', () => {
    const html = settingsPage()._payFromAccountsHtml({ default_pay_from_account_id: '5' }, ALL);
    assert.match(html, /<label for="settings-default-pay-from-account">Default pay-from account<\/label>/);
    assert.match(html, /<select name="default_pay_from_account_id" id="settings-default-pay-from-account"[^>]*aria-describedby="settings-default-pay-from-account-help"/);
    const opts = setting(html);
    // active bank and credit card accounts, as Pay Bills lists them: no
    // Undeposited Funds, no expense account, no inactive account
    assert.deepEqual(opts.map(o => o[0]), ['', '1', '2', '5']);
    assert.deepEqual(opts.filter(o => o[2]).map(o => o[0]), ['5']);
    assert.deepEqual(opts[0], ['', 'None: choose the account each time', false]);
});

test('Settings: none saved selects None', () => {
    const opts = setting(settingsPage()._payFromAccountsHtml({}, ALL));
    assert.deepEqual(opts.filter(o => o[2]).map(o => o[0]), ['']);
});

test('Settings: a saved default that is no longer offered stays chosen and says so', () => {
    const opts = setting(settingsPage()._payFromAccountsHtml({ default_pay_from_account_id: '6' }, ALL));
    assert.deepEqual(opts.filter(o => o[2]), [['6', '(unavailable) 1030 - Old Reserve', true]]);
    const gone = setting(settingsPage()._payFromAccountsHtml({ default_pay_from_account_id: '99' }, ALL));
    assert.deepEqual(gone.filter(o => o[2]), [['99', '(unavailable) #99', true]]);
});

test('Settings: an account name reaches the page escaped', () => {
    const html = settingsPage()._payFromAccountsHtml({}, [{ ...CHECKING, name: '<b>Chk</b>' }]);
    assert.ok(!html.includes('<b>Chk</b>'));
    assert.ok(html.includes('&lt;b&gt;Chk&lt;/b&gt;'));
});

test('Settings: the default pay-from hint says Enter Expense and the API follow it', () => {
    const src = fs.readFileSync(path.join(JS, 'settings.js'), 'utf8');
    const line = src.split('\n').find(l => l.includes("id: 'settings-default-pay-from-account-help'"));
    assert.ok(line, 'the hint is on the Settings page');
    assert.match(line, /Enter Expense/);
    assert.match(line, /API/);
});
