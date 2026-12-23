// #1237: Record Payment and a payment deposited to an account that is not a
// bank account. Edit opens the form with the payment's own Deposit To and
// Method; both used to be dropped when the form's lists lacked them (a
// liability such as Customer Deposits or Retainer Payable, a method such as
// "Retainer" written by an import), so Save sent a blank Deposit To and
// moved the payment to Undeposited Funds. payments.js is loaded alone, as
// the other probes load it, with DepositAccounts taken from utils.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');
const { execFileSync } = require('node:child_process');

const JS = path.join(__dirname, '../../app/static/js');

const CHECKING = { id: 1, account_number: '1000', name: 'Checking', account_type: 'asset', is_control: true, bank_kind: 'bank', balance: 0, is_active: true };
const SAVINGS = { id: 2, account_number: '1010', name: 'Savings', account_type: 'asset', is_control: false, bank_kind: 'bank', balance: 0, is_active: true };
const UF = { id: 4, account_number: '1200', name: 'Undeposited Funds', account_type: 'asset', is_control: true, bank_kind: null, balance: 0, is_active: true };
const CARD = { id: 5, account_number: '2100', name: 'Visa', account_type: 'liability', is_control: true, bank_kind: 'credit_card', balance: 0, is_active: true };
const RETAINER = { id: 7, account_number: '2290', name: 'Retainer Payable', account_type: 'liability', is_control: false, bank_kind: null, balance: '500.00', is_active: true };
const DEPOSITS = { id: 8, account_number: '2210', name: 'Customer Deposits', account_type: 'liability', is_control: false, bank_kind: null, balance: '0.00', is_active: true };
const ALL = [CHECKING, SAVINGS, UF, CARD, RETAINER, DEPOSITS];

function depositAccounts(App) {
    const ctx = { window: {}, App, document: { addEventListener() {} } };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'utils.js'), 'utf8') + '\nthis.DepositAccounts = DepositAccounts;', ctx);
    return ctx.DepositAccounts;
}

function loadPayments({ accounts = ALL, settings = {}, source = null } = {}) {
    let modal = '';
    const App = { settings: JSON.parse(JSON.stringify(settings)), navigate() {} };
    const context = {
        console, window: {}, location: { hash: '#/' },
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        customerLabel: c => (c && c.name) || '',
        formatCurrency: n => '$' + (Number(n) || 0).toFixed(2),
        todayISO: () => '2026-11-27',
        T: s => s,
        Terms: { text: s => s, isNonprofit: () => false, isConstruction: () => false },
        App,
        toast() {}, closeModal() {}, askConfirm: () => true,
        openModal: (_title, html) => { modal = html; },
        PaymentClass: { load: async () => {}, groupHtml: () => '' },
        DepositAccounts: depositAccounts(App),
        $: () => null,
        $$: () => [],
        API: { get: async url => (url.startsWith('/accounts') ? JSON.parse(JSON.stringify(accounts)) : []) },
    };
    context.fetchAllPages = url => context.API.get(url);
    vm.createContext(context);
    vm.runInContext((source || fs.readFileSync(path.join(JS, 'payments.js'), 'utf8')) + '\nthis.PaymentsPage = PaymentsPage;', context);
    return { page: context.PaymentsPage, modal: () => modal, context, App };
}

// a <select>'s options, in order: [value, text]; an <option> with no value
// attribute has its text as its value, as in the browser
function options(html, name) {
    const at = html.indexOf(`name="${name}"`);
    assert.ok(at >= 0, `no ${name}`);
    const select = html.slice(at, html.indexOf('</select>', at));
    return [...select.matchAll(/<option(?: value="([^"]*)")?([^>]*)>([^<]*)<\/option>/g)]
        .map(m => [m[1] === undefined ? m[3] : m[1], m[3]]);
}
const depositTo = html => options(html, 'deposit_to_account_id');
const method = html => options(html, 'method');

test('a new payment: Deposit To is today\'s list, no liability in it', async () => {
    const p = loadPayments();
    await p.page.showForm();
    assert.deepEqual(depositTo(p.modal()).map(o => o[0]), ['', '1', '2']);
    assert.deepEqual(method(p.modal()).map(o => o[0]), ['', 'Check', 'Cash', 'Credit Card', 'ACH/EFT', 'Other']);
});

test('Edit of a payment deposited to a liability keeps that account', async () => {
    for (const acct of [RETAINER, DEPOSITS]) {
        const p = loadPayments();
        await p.page.showForm(null, null, acct.id, null);
        const opts = depositTo(p.modal());
        assert.deepEqual(opts.map(o => o[0]), ['', '1', '2', String(acct.id)]);
        assert.equal(opts[3][1], acct.name);
    }
});

test('Edit keeps a method the list lacks, once, escaped', async () => {
    const p = loadPayments();
    await p.page.showForm(null, null, RETAINER.id, 'Retainer');
    assert.deepEqual(method(p.modal()).map(o => o[0]), ['', 'Check', 'Cash', 'Credit Card', 'ACH/EFT', 'Other', 'Retainer']);
    const q = loadPayments();
    await q.page.showForm(null, null, null, 'Check');
    assert.deepEqual(method(q.modal()).map(o => o[0]), ['', 'Check', 'Cash', 'Credit Card', 'ACH/EFT', 'Other']);
    const r = loadPayments();
    await r.page.showForm(null, null, null, '<b>x"</b>');
    assert.ok(!r.modal().includes('<b>x"</b>'));
    assert.ok(r.modal().includes('&lt;b&gt;x&quot;&lt;/b&gt;'));
});

test('Edit of a bank or Undeposited Funds payment adds nothing', async () => {
    for (const keep of [SAVINGS.id, UF.id, null, 999]) {
        const p = loadPayments();
        await p.page.showForm(null, null, keep, null);
        assert.deepEqual(depositTo(p.modal()).map(o => o[0]), ['', '1', '2']);
    }
});

test('Edit sends the kept account back: replace() sets the select to it', () => {
    // the form's own source: replace() opens showForm with the payment's
    // Deposit To and Method, then sets both selects to them
    const src = fs.readFileSync(path.join(JS, 'payments.js'), 'utf8');
    const body = src.slice(src.indexOf('async replace(id)'), src.indexOf('_giveBack: null'));
    assert.match(body, /showForm\(null, null, p\.deposit_to_account_id \|\| null, p\.method \|\| null\)/);
    assert.match(body, /Replace\.set\(form, 'deposit_to_account_id', p\.deposit_to_account_id \|\| ''\)/);
    assert.match(body, /Replace\.set\(form, 'method', p\.method \|\| ''\)/);
});

// --- Customer deposits and retainers (Settings → Deposits) ----------------

const LISTED = { customer_deposit_account_ids: '[7]' };

test('DepositAccounts.customerDeposits: none listed is none', () => {
    const DA = depositAccounts({ settings: {} });
    for (const s of [{}, { customer_deposit_account_ids: '' }, { customer_deposit_account_ids: '[]' }, { customer_deposit_account_ids: 'nonsense' }]) {
        assert.equal(DA.customerDeposits(ALL, s).length, 0);
    }
});

test('DepositAccounts.customerDeposits: only listed, active liabilities that are no bank or card', () => {
    const DA = depositAccounts({ settings: {} });
    const held = { id: 16, account_number: '2280', name: 'Client Deposits Held', account_type: 'liability', is_control: false, bank_kind: null, balance: '0.00', is_active: true };
    const s = { customer_deposit_account_ids: '[7, 16, 1, 5, 4]' };
    assert.deepEqual(DA.customerDeposits([...ALL, held], s).map(a => a.id), [7, 16]);
    const closed = { ...held, is_active: false };
    assert.deepEqual(DA.customerDeposits([RETAINER, closed], s).map(a => a.id), [7]);
    // an edit keeps its own account, even deactivated since
    assert.deepEqual(DA.customerDeposits([RETAINER, closed], s, 16).map(a => a.id), [7, 16]);
    // read from App.settings when none is passed
    const fromApp = depositAccounts({ settings: LISTED });
    assert.deepEqual(fromApp.customerDeposits(ALL).map(a => a.id), [7]);
});

test('DepositAccounts.customerDeposits: never a control or payroll account, even listed', () => {
    const DA = depositAccounts({ settings: {} });
    const ap = { id: 9, account_number: '2000', name: 'Accounts Payable', account_type: 'liability', is_control: true, bank_kind: null, is_active: true };
    const payroll = { id: 12, account_number: '2300', name: 'Payroll Liabilities', account_type: 'liability', is_control: false, bank_kind: null, is_active: true };
    const held = { id: 13, account_number: '2296', name: 'Withholding Held', account_type: 'liability', is_control: false, bank_kind: null, is_active: true };
    const accounts = [...ALL, ap, payroll, held];
    const s = { customer_deposit_account_ids: '[7, 9, 12, 13]' };
    assert.deepEqual(DA.customerDeposits(accounts, s).map(a => a.id), [7, 13]);
    // an account a payroll setting names is a payroll account too
    const named = { ...s, payroll_state_withholding_account_id: '13' };
    assert.deepEqual(DA.customerDeposits(accounts, named).map(a => a.id), [7]);
    assert.deepEqual([...DA.payrollIds(accounts, named)].sort(), ['12', '13']);
});

// payments.js as it was before #1237: the merge base with origin/main.
// Null when git or the base is not there (a shallow CI checkout), and once
// this is merged the base is this code itself; it pins the change in review.
function basePayments() {
    const root = path.join(__dirname, '../..');
    try {
        const base = execFileSync('git', ['merge-base', 'HEAD', 'origin/main'], { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
        return execFileSync('git', ['show', `${base}:app/static/js/payments.js`], { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], maxBuffer: 1 << 26 });
    } catch (err) {
        return null;
    }
}
const squeeze = html => html.replace(/>\s+</g, '><').replace(/\s+/g, ' ').trim();

test('an empty list leaves Record Payment exactly as it is today', async () => {
    const html = async (settings, keep = null, source = null) => {
        const p = loadPayments({ settings, source });
        await p.page.showForm(null, null, keep);
        return p.modal();
    };
    const today = await html({});
    assert.equal(await html({ customer_deposit_account_ids: '[]' }), today);
    assert.ok(!today.includes('optgroup'));
});

test('an empty list renders the form the code before #1237 rendered', async (t) => {
    const before = basePayments();
    if (!before) { t.skip('no git merge base with origin/main here'); return; }
    const html = async (keep, source) => {
        const p = loadPayments({ settings: {}, source });
        await p.page.showForm(null, null, keep);
        return squeeze(p.modal());
    };
    // a new payment, and Edit of a bank, Undeposited Funds or blank payment
    for (const keep of [null, SAVINGS.id, UF.id]) {
        // the main button's words and the key moved off Save & New are
        // #1316's changes, not #1237's
        const was = (await html(keep, before))
            .replace('>Record Payment</button>', '>Save Payment</button>')
            .replace(' onkeydown="PaymentsPage._keys(event)"', '')
            .replace('title="Record this payment and start the next one (Ctrl+Enter)" aria-keyshortcuts="Control+Enter"',
                'title="Save this payment and start the next one"')
            // and the amount box, #1442's: the app's own sentence, not the browser's
            .replace('onsubmit="PaymentsPage.save(event)">', 'onsubmit="PaymentsPage.save(event)" data-amount-form>')
            .replace('class="money" type="number" step="0.01" min="0.01" required', 'class="money" type="number" step="any" required')
            // and the date box, #1639's: a date change keeps what was typed in Apply
            .replace('onchange="PaymentsPage._suggestDiscounts()"', 'onchange="PaymentsPage._dateChanged()"');
        assert.equal(await html(keep, null), was, String(keep));
    }
});

test('a listed account is in its own labelled group, worded as no bank', async () => {
    const p = loadPayments({ settings: LISTED });
    await p.page.showForm();
    const html = p.modal();
    assert.deepEqual(depositTo(html).map(o => o[0]), ['', '1', '2', '7']);
    const at = html.indexOf('<optgroup');
    assert.ok(at > html.indexOf('>Savings<'), 'after the bank accounts');
    assert.match(html, /<optgroup label="Apply a customer deposit or retainer \(no money moves\)"><option value="7" data-retainer>Retainer Payable<\/option><\/optgroup>/);
    // the option does not repeat its group's words
    assert.ok(!html.includes('(apply a deposit or retainer)'));
    // Edit of a payment on it: once, in the group
    const q = loadPayments({ settings: LISTED });
    await q.page.showForm(null, null, 7, 'Retainer');
    assert.deepEqual(depositTo(q.modal()).map(o => o[0]), ['', '1', '2', '7']);
});

test('only Record Payment offers them: Sales Receipts and Make Deposits do not', async () => {
    for (const [file, name, open, marker] of [
        ['sales_receipts.js', 'SalesReceiptsPage', async page => { page.lineRowHtml = () => ''; page.recalc = () => {}; await page.showForm(); }, 'name="deposit_to_account_id"'],
        ['deposits.js', 'DepositsPage', async page => page.render(), 'id="deposit-bank-acct"'],
    ]) {
        const html = async settings => {
            const App = { settings, navigate() {} };
            let modal = '';
            const ctx = {
                console, window: {}, location: { hash: '#/' },
                document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
                escapeHtml: s => String(s ?? ''), customerLabel: c => (c && c.name) || '',
                formatCurrency: n => String(n), formatDate: s => s || '', todayISO: () => '2026-11-27',
                T: s => s, Terms: { text: s => s, isNonprofit: () => false, isConstruction: () => false }, App,
                ClassWarn: { enabled: () => false, okValue: () => true }, toast() {}, closeModal() {}, askConfirm: () => true,
                openModal: (_t, h) => { modal = h; }, classFormGroupHtml: async () => '', jobFormGroupHtml: async () => '',
                currencyFormGroupsHtml: () => '', TaxExempt: { enforce() {}, switchHtml: () => '', watchJob() {}, value: () => undefined },
                PaymentClass: { load: async () => {}, groupHtml: () => '' }, ScanHelper: { scanRowHtml: () => '', wire() {} },
                DepositAccounts: depositAccounts(App), $: () => null, $$: () => [],
                PendingFiles: { reset() {}, stripHtml: () => '', ids: () => [], saved() {}, render() {}, discard() {} },
                API: { get: async url => (url.startsWith('/accounts') ? JSON.parse(JSON.stringify(ALL)) : (url === '/settings' ? settings : [])) },
            };
            ctx.fetchAllPages = url => ctx.API.get(url);
            vm.createContext(ctx);
            vm.runInContext(fs.readFileSync(path.join(JS, 'hint.js'), 'utf8'), ctx);
            vm.runInContext(fs.readFileSync(path.join(JS, file), 'utf8') + `\nthis.page = ${name};`, ctx);
            const out = await open(ctx.page);
            const all = (typeof out === 'string' ? out : '') + modal;
            const sel = all.slice(all.indexOf(marker), all.indexOf('</select>', all.indexOf(marker)));
            assert.ok(all.indexOf(marker) >= 0, `${file}: no ${marker}`);
            return sel;
        };
        const listed = await html(LISTED);
        assert.ok(!listed.includes('Retainer Payable'), file);
        assert.equal(listed, await html({}), file);
    }
});

// Save, with the form's pieces faked: the payment's numbers, the account
// chosen, and what is sent
function saving({ settings = LISTED, depositTo, remaining = 0, amount = '300.00', answer = true, giveBack = null } = {}) {
    const p = loadPayments({ settings });
    const sent = [];
    const toasts = [];
    const asked = [];
    Object.assign(p.context, {
        toast: (m, kind) => toasts.push([m, kind]),
        askConfirm: m => { asked.push(m); return answer; },
        TxnWarn: { ok: async () => true }, ClassWarn: { ok: async () => true },
        PaymentTerms: { asksOverride: () => false, rememberDiscountAccount() {} },
        Replace: { suffix: () => '', replacing: () => false },
        toastPosted() {}, classIdFromForm: () => null,
        AmountProblem: { show: () => false, say() {}, clear() {}, rows: () => false },
    });
    p.context.App.refresh = () => {};
    let post = null;
    p.context.API.post = async (url, data) => {
        if (post) return post(url, data, sent);
        sent.push([url, data]); return { id: 1 };
    };
    const form = {
        customer_id: { value: '3' }, date: { value: '2026-10-20' }, amount: { value: amount },
        method: { value: 'Retainer' }, check_number: { value: '' }, reference: { value: '' },
        deposit_to_account_id: { value: depositTo }, notes: { value: '' },
    };
    return {
        async run(poster = null) {
            post = poster;
            await p.page.showForm();
            p.page._remainingCents = () => ({ total: 0, allocated: 0, remaining });
            p.page._giveBackDeposit = giveBack;
            await p.page.save({ preventDefault() {}, target: form });
            return { sent, toasts, asked };
        },
    };
}

test('Save: a retainer payment with money left over is refused, nothing sent', async () => {
    const { sent, toasts } = await saving({ depositTo: '7', remaining: 5000 }).run();
    assert.equal(sent.length, 0);
    assert.match(toasts[0][0], /Retainer Payable, a customer deposit or retainer account, so the whole payment must be applied/);
    assert.equal(toasts[0][1], 'error');
});

test('Save: within what the account holds is sent as today, no override', async () => {
    const { sent, asked } = await saving({ depositTo: '7', amount: '300.00' }).run();
    assert.equal(asked.length, 0);
    assert.equal(sent.length, 1);
    assert.equal(sent[0][1].deposit_to_account_id, 7);
    assert.ok(!('allow_overdraw' in sent[0][1]));
});

test('Save: more than the account holds asks first; No sends nothing, Yes sends the override', async () => {
    const no = await saving({ depositTo: '7', amount: '600.00', answer: false }).run();
    assert.equal(no.sent.length, 0);
    assert.match(no.asked[0], /Retainer Payable holds \$500\.00, less than the \$600\.00 applied from it/);
    const yes = await saving({ depositTo: '7', amount: '600.00', answer: true }).run();
    assert.equal(yes.sent.length, 1);
    assert.equal(yes.sent[0][1].allow_overdraw, true);
});

test('Save: an edit keeping its own retainer account that changes nothing saves as it was', async () => {
    // saved before the account was ticked: $100 left over, more than it holds
    // (money left over then takes the keep-as-credit box, as any payment's)
    const left = await saving({ depositTo: '7', remaining: 10000, giveBack: { id: '7', unapplied: 10000, home: 70000 } }).run();
    assert.ok(!left.toasts.some(x => /customer deposit or retainer/.test(x[0])), JSON.stringify(left.toasts));
    assert.match(left.toasts[0][0], /tick the box to keep it as a credit/);
    const r = await saving({ depositTo: '7', amount: '600.00', giveBack: { id: '7', unapplied: 0, home: 60000 } }).run();
    assert.equal(r.asked.length, 0);
    assert.equal(r.sent.length, 1);
    assert.ok(!('allow_overdraw' in r.sent[0][1]));
});

test('Save: an edit keeping its own retainer account may not leave more unapplied', async () => {
    // $300 applied in full, raised to $5,000 with $300 applied
    const r = await saving({ depositTo: '7', amount: '5000.00', remaining: 470000, giveBack: { id: '7', unapplied: 0, home: 30000 } }).run();
    assert.equal(r.sent.length, 0);
    assert.match(r.toasts[0][0], /must be applied to invoices; \$4700\.00 is not applied/);
    const more = await saving({ depositTo: '7', remaining: 20000, giveBack: { id: '7', unapplied: 10000, home: 40000 } }).run();
    assert.equal(more.sent.length, 0);
    assert.match(more.toasts[0][0], /must be applied to invoices/);
});

test('Save: an edit keeping its own retainer account counts its own money back, then asks', async () => {
    // $500 held, the payment took $300: up to $800 is within what its void gives back
    const within = await saving({ depositTo: '7', amount: '800.00', giveBack: { id: '7', unapplied: 0, home: 30000 } }).run();
    assert.equal(within.asked.length, 0);
    assert.equal(within.sent.length, 1);
    const over = await saving({ depositTo: '7', amount: '900.00', answer: false, giveBack: { id: '7', unapplied: 0, home: 30000 } }).run();
    assert.equal(over.sent.length, 0);
    assert.match(over.asked[0], /Retainer Payable holds \$800\.00, less than the \$900\.00 applied from it/);
    const yes = await saving({ depositTo: '7', amount: '900.00', answer: true, giveBack: { id: '7', unapplied: 0, home: 30000 } }).run();
    assert.equal(yes.sent[0][1].allow_overdraw, true);
});

test('_asksOverdraw: the server\'s "holds less" answer is the form\'s own question, asked once', async () => {
    // the form rounded a foreign amount a cent apart and did not ask
    const msg = 'Retainer Payable holds $500.00, less than the $500.01 applied from it. Lower the amount, or confirm applying more than it holds. Nothing was recorded.';
    const p = loadPayments({ settings: LISTED });
    const asked = [];
    p.context.askConfirm = m => { asked.push(m); return true; };
    const err = Object.assign(new Error(msg), { status: 422 });
    const data = {};
    assert.equal(await p.page._asksOverdraw(err, data), true);
    assert.equal(asked[0], 'Retainer Payable holds $500.00, less than the $500.01 applied from it. Apply it anyway?');
    // once the override was sent, or for any other refusal, never asked
    assert.equal(await p.page._asksOverdraw(err, { allow_overdraw: true }), false);
    assert.equal(await p.page._asksOverdraw(Object.assign(new Error('Customer not found'), { status: 404 }), {}), false);
    assert.equal(asked.length, 1);
});

test('Save: on the server\'s "holds less" answer the form asks and sends again', async () => {
    const msg = 'Retainer Payable holds $500.00, less than the $500.01 applied from it. Lower the amount, or confirm applying more than it holds. Nothing was recorded.';
    for (const answer of [true, false]) {
        const s = saving({ depositTo: '7', amount: '300.00', answer });
        const r = await s.run(async (url, data, sent) => {
            sent.push([url, JSON.parse(JSON.stringify(data))]);
            if (!data.allow_overdraw) throw Object.assign(new Error(msg), { status: 422 });
            return { id: 2 };
        });
        assert.equal(r.asked.length, 1, String(answer));
        assert.match(r.asked[0], /Apply it anyway\?$/);
        if (answer) {
            assert.equal(r.sent.length, 2);
            assert.ok(!('allow_overdraw' in r.sent[0][1]));
            assert.equal(r.sent[1][1].allow_overdraw, true);
            assert.equal(r.toasts.length, 0, JSON.stringify(r.toasts));
        } else {
            assert.equal(r.sent.length, 1);
            assert.match(r.toasts[0][0], /confirm applying more than it holds/);
        }
    }
});

test('Edit remembers what the payment left unapplied and its home amount', () => {
    const src = fs.readFileSync(path.join(JS, 'payments.js'), 'utf8');
    const body = src.slice(src.indexOf('async replace(id)'), src.indexOf('_giveBack: null'));
    assert.match(body, /unapplied: PaymentsPage\._cents\(p\.unapplied\)/);
    assert.match(body, /home: foreignPay \? null : PaymentsPage\._cents\(p\.amount\)/);
});

test('Save: an edit moving a payment onto a retainer account is checked as new', async () => {
    const left = await saving({ depositTo: '7', remaining: 5000, giveBack: { id: '1' } }).run();
    assert.equal(left.sent.length, 0);
    assert.match(left.toasts[0][0], /must be applied to invoices/);
    const over = await saving({ depositTo: '7', amount: '600.00', answer: false, giveBack: { id: '1' } }).run();
    assert.equal(over.sent.length, 0);
    assert.equal(over.asked.length, 1);
});

test('Save: a bank account is never asked about, leftover or not', async () => {
    const { sent, asked } = await saving({ depositTo: '1', amount: '9000.00' }).run();
    assert.equal(asked.length, 0);
    assert.equal(sent.length, 1);
    assert.ok(!('allow_overdraw' in sent[0][1]));
});

// Settings → Connections → Deposits
function settingsPage() {
    const context = {
        API: { get: async () => ({}) }, setTimeout() {}, T: v => v,
        Terms: { text: v => v, isNonprofit: () => false, isConstruction: () => false },
        escapeHtml: v => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        accountWords: a => `${a.account_number} - ${a.name}`,
        toast() {}, document: { getElementById: () => null },
        PendingFiles: { reset() {}, stripHtml: () => '', ids: () => [], saved() {}, render() {}, discard() {} },
        DepositAccounts: depositAccounts({ settings: {} }),
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'payment_terms.js'), 'utf8'), context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'settings.js'), 'utf8') + '\nthis.page = SettingsPage;', context);
    return context.page;
}
const AP = { id: 9, account_number: '2000', name: 'Accounts Payable', account_type: 'liability', is_control: true, bank_kind: null, is_active: true };
const INCOME = { id: 10, account_number: '4000', name: 'Sales', account_type: 'income', is_control: true, bank_kind: null, is_active: true };
const OLD = { id: 11, account_number: '2295', name: 'Old Retainers', account_type: 'liability', is_control: false, bank_kind: null, is_active: false };

test('Settings: a box per active plain liability, none ticked by default', () => {
    const html = settingsPage()._customerDepositAccountsHtml({}, [...ALL, AP, INCOME, OLD]);
    assert.match(html, /<legend[^>]*>Customer deposits and retainers<\/legend>/);
    assert.match(html, /aria-describedby="settings-customer-deposit-accounts-help"/);
    const boxes = [...html.matchAll(/data-customer-deposit-account="(\d+)"( checked)?/g)].map(m => [m[1], !!m[2]]);
    // 8 is Customer Deposits, which job deposits post to: no box
    assert.deepEqual(boxes, [['7', false]]);
});

test('Settings: a saved account that no longer qualifies stays ticked and named', () => {
    const html = settingsPage()._customerDepositAccountsHtml({ customer_deposit_account_ids: '[7,11]' }, [...ALL, OLD]);
    const boxes = [...html.matchAll(/data-customer-deposit-account="(\d+)"( checked)?/g)].map(m => [m[1], !!m[2]]);
    assert.deepEqual(boxes, [['7', true], ['11', true]]);
    assert.ok(html.includes('(unavailable) 2295 - Old Retainers'));
    const page = settingsPage();
    const box = (id, checked) => ({ checked, getAttribute: () => id });
    assert.deepEqual([...page._customerDepositAccountsToSave([box('7', true), box('8', false), box('11', true)])], [7, 11]);
});

test('Settings: no box for a payroll account, seeded or named by a payroll setting', () => {
    const payroll = { id: 12, account_number: '2300', name: 'Payroll Liabilities', account_type: 'liability', is_control: false, bank_kind: null, is_active: true };
    const ss = { id: 14, account_number: '2330', name: 'Social Security Payable', account_type: 'liability', is_control: false, bank_kind: null, is_active: true };
    const held = { id: 13, account_number: '2296', name: 'Withholding Held', account_type: 'liability', is_control: false, bank_kind: null, is_active: true };
    const accounts = [...ALL, payroll, ss, held];
    const boxes = s => [...settingsPage()._customerDepositAccountsHtml(s, accounts).matchAll(/data-customer-deposit-account="(\d+)"/g)].map(m => m[1]);
    assert.deepEqual(boxes({}), ['7', '13']);
    assert.deepEqual(boxes({ payroll_futa_account_id: '13' }), ['7']);
});

// --- Pre-release review: the accounts the app posts to on its own -----------

// the construction liabilities, by the name the posting code finds them by
const CONSTRUCTION = [
    { id: 20, account_number: '2050', name: 'Retainage Payable' },
    { id: 21, account_number: '2060', name: 'Billings in Excess of Costs and Estimated Earnings' },
    { id: 22, account_number: '2070', name: 'Provision for Loss on Uncompleted Contracts' },
    { id: 23, account_number: '2220', name: 'Use Tax Payable' },
    { id: 24, account_number: '2299', name: 'Customer Deposits' },
].map(a => ({ ...a, account_type: 'liability', is_control: false, bank_kind: null, balance: '0.00', is_active: true }));

test('Customer Deposits and the construction accounts are never a customer deposit account, even listed', () => {
    const DA = depositAccounts({ settings: {} });
    const accounts = [...ALL, ...CONSTRUCTION];
    for (const a of [DEPOSITS, ...CONSTRUCTION]) assert.equal(DA.canHoldCustomerDeposits(a, {}, accounts), false, a.name);
    // a company that ticked 2210 before it was refused: not offered in Deposit To
    const s = { customer_deposit_account_ids: '[7, 8, 20, 21, 22, 23, 24]' };
    assert.deepEqual(DA.customerDeposits(accounts, s).map(a => a.id), [7]);
    // the number alone decides nothing: an unrelated 2050 of the company's own is a plain liability
    const loan = { id: 25, account_number: '2050', name: 'Loan From Owner', account_type: 'liability', is_control: false, bank_kind: null, is_active: true };
    assert.equal(DA.canHoldCustomerDeposits(loan, {}, [loan]), true);
});

test('Settings: no box for them; one ticked before stays ticked as (unavailable)', () => {
    const accounts = [...ALL, ...CONSTRUCTION];
    const html = settingsPage()._customerDepositAccountsHtml({ customer_deposit_account_ids: '[7, 8]' }, accounts);
    const boxes = [...html.matchAll(/data-customer-deposit-account="(\d+)"( checked)?/g)].map(m => [m[1], !!m[2]]);
    assert.deepEqual(boxes, [['7', true], ['8', true]]);
    assert.ok(html.includes('(unavailable) 2210 - Customer Deposits'));
});

test('Settings help says which accounts cannot be ticked and what (unavailable) means', () => {
    const src = fs.readFileSync(path.join(JS, 'settings.js'), 'utf8');
    const at = src.indexOf("id: 'settings-customer-deposit-accounts-help'");
    const help = src.slice(at, src.indexOf("') }", at));
    for (const words of ['Bank, credit card, control and payroll accounts cannot be ticked', 'Retainage Payable', "'Customer Deposits'", '(job deposits are applied on the pay application)', '(unavailable)']) {
        assert.ok(help.includes(words), words);
    }
    // the account's name is its name, never put in a nonprofit's words
    assert.ok(help.includes("') + 'Customer Deposits' + Terms.text('"));
});
