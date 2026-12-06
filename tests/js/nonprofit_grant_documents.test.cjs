// A nonprofit's grant page and the invoice form name each document by what
// it is: the form's title, Save button and saved toast follow the "This is a
// pledge" box; the grant page's header button opens the form on that grant;
// the Cost Detail and Transactions rows call an invoice by its own doc_label;
// a sales receipt reads Donation; the job picker's blank reads "— No grant —".
// A business sees every word as before. Drives the real terms.js, utils.js,
// jobs.js and invoices.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function pageContext(mode) {
    const dialogs = [];
    const elements = {};
    const jobPicks = [];
    const context = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null },
        App: { settings: {} },
        API: {
            get: async (url) => {
                if (url === '/settings') return {};
                if (url === '/jobs') return [{ id: 3, customer_id: 7, name: 'Literacy grant' }];
                if (url === '/invoices/42') {
                    return { id: 42, customer_id: 7, is_pledge: false, tax_rate: '0', tax_amount: '0', total: '0', amount_paid: '0', lines: [] };
                }
                return [];
            },
        },
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        statusBadge: (v) => v,
        todayISO: () => '2026-12-06',
        reversedRangeRefused: () => false,
    };
    vm.createContext(context);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', context);
    context.Terms.init({ company_type: mode });
    vm.runInContext(read('utils.js') + '\nthis.jobFormGroupHtml = jobFormGroupHtml;', context);
    vm.runInContext(read('jobs.js') + '\nthis.JobsPage = JobsPage;', context);
    // the dialog and the page, as the form sees them
    context.openModal = (title, html) => dialogs.push({ title, html });
    context.$ = (sel) => elements[sel] || null;
    context.$$ = () => [];
    // the form's neighbours, not under test here
    const realJobGroup = context.jobFormGroupHtml;
    context.jobFormGroupHtml = async (selected, bind) => { jobPicks.push(selected); return ''; };
    context.classFormGroupHtml = async () => '';
    context.currencyFormGroupsHtml = () => '';
    context.TaxExempt = { enforce() {}, switchHtml: () => '', watchJob() {}, followJob() {}, value: () => undefined };
    context.PendingFiles = { reset() {}, stripHtml: () => '', ids: () => [], saved() {}, render() {}, discard() {} };
    vm.runInContext(read('item_quick_add.js'), context);
    vm.runInContext(read('payment_terms.js'), context);
    vm.runInContext(read('invoices.js'), context);
    const page = context.window.InvoicesPage;
    page.loadAttachments = () => {};
    page._recomputeDueDate = () => {};
    page.customerSelected = () => {};
    page.recalc = () => ({});
    return { context, page, dialogs, elements, jobPicks, realJobGroup };
}

test('nonprofit: the form is titled, saved and toasted by the pledge box', async () => {
    const f = pageContext('nonprofit');
    await f.page.showForm();
    let d = f.dialogs.at(-1);
    // a new nonprofit document starts with the box ticked
    assert.equal(d.title, 'New Pledge');
    assert.match(d.html, />Save Pledge</);
    assert.match(d.html, /name="is_pledge"[^>]*onchange="InvoicesPage\.pledgeToggled\(this\.checked, null\)"/);

    // an unticked document is an invoice everywhere the form names it
    await f.page.showForm(42);
    d = f.dialogs.at(-1);
    assert.equal(d.title, 'Edit Invoice');
    assert.match(d.html, />Save Invoice</);
    assert.equal(f.page.savedToast(true, { is_pledge: { checked: false } }), 'Invoice updated');
    assert.equal(f.page.savedToast(false, { is_pledge: { checked: true } }), 'Pledge created');
    assert.equal(f.page.savedToast(false, { is_pledge: { checked: false } }), 'Invoice created');
});

test('nonprofit: toggling the box renames the title and the Save button', () => {
    const f = pageContext('nonprofit');
    const title = { textContent: 'New Pledge' };
    const button = { textContent: 'Save Pledge' };
    f.elements['#modal-title'] = title;
    f.elements['#invoice-form .form-actions button[type="submit"]:not([data-save-new])'] = button;
    f.page.pledgeToggled(false, null);
    assert.equal(title.textContent, 'New Invoice');
    assert.equal(button.textContent, 'Save Invoice');
    f.page.pledgeToggled(true, null);
    assert.equal(title.textContent, 'New Pledge');
    assert.equal(button.textContent, 'Save Pledge');
    f.page.pledgeToggled(false, 42);
    assert.equal(title.textContent, 'Edit Invoice');
    assert.equal(button.textContent, 'Save Invoice');
});

test('business: the form keeps its words and has no pledge box', async () => {
    const f = pageContext('business');
    await f.page.showForm();
    const d = f.dialogs.at(-1);
    assert.equal(d.title, 'New Invoice');
    assert.match(d.html, />Save Invoice</);
    assert.doesNotMatch(d.html, /is_pledge/);
    assert.equal(f.page.savedToast(false, {}), 'Invoice created');
    assert.equal(f.page.savedToast(true, {}), 'Invoice updated');
});

test('a job passed to the form is the one its picker starts on', async () => {
    for (const mode of ['business', 'nonprofit', 'construction']) {
        const f = pageContext(mode);
        await f.page.showForm(null, 7, { jobId: 3 });
        assert.equal(f.jobPicks.at(-1), 3, mode);
        await f.page.showForm(null, 7);
        // no job: the picker starts on its blank
        assert.equal(f.jobPicks.at(-1) ?? null, null, mode);
    }
});

// The header button as renderDetail draws it, for a company of `mode`.
function headerButton(mode) {
    const src = read('jobs.js');
    const line = src.split('\n').find((l) => l.includes('InvoicesPage.showForm(null, ${job.customer_id}'));
    assert.ok(line, 'the header button opens the invoice form');
    const ctx = pageContext(mode).context;
    ctx.job = { id: 5, customer_id: 7 };
    return vm.runInContext('`' + line.trim() + '`', ctx);
}

test('the grant page button opens the form on its grant, named for what it makes', () => {
    const np = headerButton('nonprofit');
    assert.match(np, /onclick="InvoicesPage\.showForm\(null, 7, \{jobId: 5\}\)"/);
    assert.match(np, />New Pledge or Invoice<\/button>/);
});

test('a business or construction job page button is unchanged', () => {
    for (const mode of ['business', 'construction']) {
        const b = headerButton(mode);
        assert.match(b, /onclick="InvoicesPage\.showForm\(null, 7\)"/, mode);
        assert.match(b, />New Invoice<\/button>/, mode);
    }
});

test('cost rows name an invoice by its doc_label on a nonprofit only', () => {
    const np = pageContext('nonprofit').context.JobsPage;
    assert.equal(np.sourceLabel('invoice', 'Invoice'), 'Invoice');
    assert.equal(np.sourceLabel('invoice', 'Pledge'), 'Pledge');
    assert.equal(np.sourceLabel('invoice', 'Donation Receipt'), 'Donation Receipt');
    assert.equal(np.sourceLabel('invoice'), 'Pledge');
    assert.equal(np.sourceLabel('sales_receipt'), 'Donation');
    assert.equal(np.sourceLabel('job_cost'), 'Grant cost');

    const biz = pageContext('business').context.JobsPage;
    assert.equal(biz.sourceLabel('invoice', 'Sales Receipt'), 'Invoice');
    assert.equal(biz.sourceLabel('invoice', 'Invoice'), 'Invoice');
    assert.equal(biz.sourceLabel('sales_receipt'), 'Sales receipt');
    assert.equal(biz.sourceLabel('job_cost'), 'Job cost');
});

test('the job picker blank reads "— No grant —" on a nonprofit', async () => {
    const np = pageContext('nonprofit');
    assert.match(await np.realJobGroup(undefined, 'inv-customer-select'), /<option value="">— No grant —<\/option>/);
    const biz = pageContext('business');
    assert.match(await biz.realJobGroup(undefined, 'inv-customer-select'), /<option value="">— No job —<\/option>/);
});
