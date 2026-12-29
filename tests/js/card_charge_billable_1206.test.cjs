// A credit card charge on a job has the Billable box a bill or an expense
// line has (#1206), and Add job costs names the charge as one.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load(file, name, extra = {}) {
    const context = { window: {}, console, ...extra };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(JS, file), 'utf8') + `\nthis.page = ${name};`, context);
    return context;
}

function charges({ jobs = true, entry = null } = {}) {
    const posts = [];
    const opened = [];
    const box = { checked: false };
    const form = { querySelector: s => (s === '[name="is_billable"]' && jobs ? box : null) };
    const ctx = load('cc_charges.js', 'CCChargesPage', {
        API: {
            get: async url => (url.startsWith('/journal/') ? entry : []),
            post: async (url, data) => { posts.push(data); return { transaction_id: 1 }; },
        },
        App: { navigate: async () => {} },
        PurchaseAccounts: { withBalanceSheet: a => a, options: () => '' },
        classFormGroupHtml: async () => '',
        jobFormGroupHtml: async () => (jobs ? '<select name="job_id"></select>' : ''),
        Nonprofit: { functionFormGroupHtml: () => '', formPayload: () => ({}) },
        PendingFiles: { reset() {}, stripHtml: () => '', ids: () => [], saved() {}, discard() {} },
        Terms: { text: s => s },
        Replace: { set() {}, mark() {}, replacing: () => false, suffix: () => '' },
        accountLabel: a => a.name,
        todayISO: () => '2026-11-17',
        openModal: (title, html) => opened.push(html),
        closeModal() {}, toast() {}, toastPosted() {},
        TxnWarn: { ok: async () => true },
        ClassWarn: { ok: async () => true },
        classIdFromForm: () => null,
        jobIdFromForm: () => 4,
        document: { querySelector: () => form },
    });
    return { ...ctx, page: ctx.page, posts, opened, box };
}

test('the box sits beside the job, and only where there are jobs', async () => {
    const withJobs = charges();
    await withJobs.page.showForm();
    assert.match(withJobs.opened[0], /name="job_id"[\s\S]*type="checkbox" name="is_billable"/);
    const without = charges({ jobs: false });
    await without.page.showForm();
    assert.doesNotMatch(without.opened[0], /is_billable/);
});

test('the save says whether it is ticked', async () => {
    const ctx = charges();
    const v = value => ({ value });
    const form = ticked => ({
        date: v('2026-11-17'), payee: v(''), account_id: v('1'), card_account_id: v('2'), amount: v('5'),
        reference: v(''), memo: v(''), dataset: {}, ...(ticked === null ? {} : { is_billable: { checked: ticked } }),
    });
    for (const ticked of [true, false, null]) await ctx.page.save({ preventDefault() {}, target: form(ticked) });
    assert.deepEqual(ctx.posts.map(p => p.is_billable), [true, false, false]);
});

test('an edit opens with the box as the charge has it', async () => {
    for (const is_billable of [true, false]) {
        const ctx = charges({ entry: { date: '2026-11-05', lines: [{ debit: 5, account_id: 1, is_billable }, { credit: 5, account_id: 2 }] } });
        await ctx.page.replace(9);
        assert.equal(ctx.box.checked, is_billable);
    }
});

test('Add job costs names each cost by its document', () => {
    const { page } = load('invoices.js', 'InvoicesPage');
    assert.equal(page.jobCostDoc({ source: 'cc_charge', number: 'CC-9' }), 'Card charge CC-9');
    assert.equal(page.jobCostDoc({ source: 'cc_charge', number: '' }), 'Card charge');
    assert.equal(page.jobCostDoc({ source: 'expense', number: '1042' }), 'Expense 1042');
    assert.equal(page.jobCostDoc({ source: 'bill', number: 'SC-77' }), 'Bill SC-77');
});
