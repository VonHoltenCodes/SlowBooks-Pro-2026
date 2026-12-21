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
    // the Email dialog asks the customer's contacts for its recipients (#1231)
    // and the forms and views their Attention box and line (#1231)
    context.ContactsPanel = {
        sendTo: async () => ({ to: '', cc: '' }),
        attnGroupHtml: () => '', attnViewHtml: () => '', attnPayload: () => ({}), async watchAttn() {},
    };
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

test('nonprofit: the form\'s sentences name the document by the box', async () => {
    const f = pageContext('nonprofit');
    await f.page.showForm(null, 7, { jobId: 3, openJobCosts: true });
    let d = f.dialogs.at(-1);
    // Bill grant costs opens unticked: an invoice in every sentence
    assert.equal(d.title, 'New Invoice');
    assert.match(d.html, /Creating this <span data-doc-noun>invoice<\/span> posts it/);
    assert.match(d.html, /title="Save this invoice and start the next one"/);
    assert.doesNotMatch(d.html, /this pledge/);

    await f.page.showForm();
    d = f.dialogs.at(-1);
    assert.match(d.html, /Creating this <span data-doc-noun>pledge<\/span> posts it/);
    assert.match(d.html, /title="Save this pledge and start the next one"/);

    assert.equal(f.page.noun(false), 'invoice');
    assert.equal(f.page.noun(true), 'pledge');
    assert.equal(f.page.formPledge({ is_pledge: { checked: true } }), true);
    assert.equal(f.page.formPledge({ is_pledge: { checked: false } }), false);
});

test('nonprofit: toggling the box renames the create note and Save & New', () => {
    const f = pageContext('nonprofit');
    const said = { textContent: 'pledge' };
    const andNew = { title: 'Save this pledge and start the next one' };
    f.elements['#inv-create-note [data-doc-noun]'] = said;
    f.elements['#invoice-form [data-save-new]'] = andNew;
    f.page.pledgeToggled(false, null);
    assert.equal(said.textContent, 'invoice');
    assert.equal(andNew.title, 'Save this invoice and start the next one');
    f.page.pledgeToggled(true, null);
    assert.equal(said.textContent, 'pledge');
    assert.equal(andNew.title, 'Save this pledge and start the next one');
});

test('the $0.00 question names a nonprofit document as said; a business as before', () => {
    const zt = (mode) => vm.runInContext('ZeroTotal', pageContext(mode).context);
    const np = zt('nonprofit');
    assert.equal(np.question('Invoice', true), 'This invoice adds up to $0.00. Save it anyway?');
    assert.equal(np.question('Pledge', true), 'This pledge adds up to $0.00. Save it anyway?');
    // without asSaid the dictionary still rewords, as every other form relies on
    assert.equal(np.question('Invoice'), 'This pledge adds up to $0.00. Save it anyway?');
    assert.equal(zt('business').question('Invoice'), 'This invoice adds up to $0.00. Save it anyway?');
});

test('the credit-limit question takes the form\'s word; left out, the dictionary\'s', async () => {
    for (const [mode, noun, expected] of [
        ['nonprofit', 'invoice', 'With this invoice'],
        ['nonprofit', null, 'With this pledge'],
        ['business', null, 'With this invoice'],
    ]) {
        const f = pageContext(mode);
        const asked = [];
        f.context.fetchAllPages = async () => [];
        f.context.confirm = (q) => { asked.push(q); return false; };
        const ok = await f.page.creditLimitOk({ id: 7, name: 'Hall renter', credit_limit: '10' }, 50, null, noun);
        assert.equal(ok, false, mode);
        assert.match(asked[0], new RegExp(expected), `${mode} ${noun}`);
    }
});

test('the Tax exempt switch follows the job only on a nonprofit form opened from a grant', async () => {
    for (const [mode, opts, calls] of [
        ['nonprofit', { jobId: 3 }, 1],
        ['nonprofit', undefined, 0],
        ['business', { jobId: 3 }, 0],
        ['construction', { jobId: 3 }, 0],
    ]) {
        const f = pageContext(mode);
        let followed = 0;
        // utils.js's own TaxExempt (its const is what invoices.js reaches)
        vm.runInContext('TaxExempt', f.context).followJob = () => { followed += 1; };
        await f.page.showForm(null, 7, opts);
        assert.equal(followed, calls, `${mode} ${JSON.stringify(opts)}`);
    }
});

// The view window as InvoicesPage.view draws it for invoice 42 (is_pledge as given)
async function viewWindow(mode, isPledge) {
    const f = pageContext(mode);
    f.context.API.get = async (url) => (url === '/settings' ? {} : {
        id: 42, invoice_number: '1042', customer_id: 7, customer_name: 'Hall renter', is_pledge: isPledge,
        status: 'sent', po_number: 'A-77', tax_rate: '0', tax_amount: '0', subtotal: '0', total: '0',
        amount_paid: '0', balance_due: '10', lines: [],
    });
    f.context.App.documentAddress = () => {};
    Object.assign(f.page, {
        logoOptionHtml: () => '', linkedPOsPanelHtml: () => '', attachmentsPanelHtml: () => '',
        loadCreditNote: () => {}, loadLinkedPOs: () => {},
    });
    await f.page.view(42);
    return f.dialogs.at(-1);
}

test('nonprofit: the view window names the document by its printed face', async () => {
    let d = await viewWindow('nonprofit', false);
    assert.equal(d.title, 'Invoice #1042');
    assert.match(d.html, />Email Invoice</);
    assert.match(d.html, />Void Invoice</);
    d = await viewWindow('nonprofit', true);
    assert.equal(d.title, 'Pledge #1042');
    assert.match(d.html, />Email Pledge</);
    assert.match(d.html, />Void Pledge</);
});

test('business: the view window keeps its words', async () => {
    const d = await viewWindow('business', false);
    assert.equal(d.title, 'Invoice #1042');
    assert.match(d.html, />Email Invoice</);
    assert.match(d.html, />Void Invoice</);
});

// Void, Mark Sent, Duplicate and Email from the view window: the confirm, the
// dialog's title and every toast name the same document the window does.
async function windowActions(mode, doc) {
    const f = pageContext(mode);
    const asked = [], toasts = [];
    Object.assign(f.context, {
        confirm: (q) => { asked.push(q); return true; },
        toast: (m) => toasts.push(m),
        toastAction: () => {},
        closeModal: () => {},
        hint: () => '',
    });
    f.context.App.refresh = () => {};
    f.context.App.navigate = () => {};
    f.context.API.get = async (url) => (url === '/invoices/42'
        ? { id: 42, invoice_number: '1042', customer_id: 7, ...doc }
        : (url === '/customers/7' ? { email: '' } : {}));
    f.context.API.post = async (url) => (url.endsWith('/duplicate')
        ? { id: 43, invoice_number: '1043', ...doc }
        : {});
    // invoices.js's own SalesLines (its const is what duplicate reaches)
    vm.runInContext('SalesLines', f.context).sendAllowingZero = async (send) => send({});
    f.page.refreshEmailPreview = () => {};
    const noun = f.page.viewNoun(doc);
    await f.page.void(42, noun);
    await f.page.markSent(42, noun);
    await f.page.duplicate(42);
    await f.page.emailInvoice(42);
    const dialog = f.dialogs.at(-1);
    const form = { recipient: { value: 'a@example.com' }, cc: { value: '' }, bcc: { value: '' }, subject: { value: '' }, message: { value: '' } };
    await f.page.sendEmail({ preventDefault() {}, target: form }, 42, noun);
    return { asked, toasts, dialog };
}

for (const [mode, doc, word] of [
    ['nonprofit', { is_pledge: false }, 'Invoice'],
    ['nonprofit', { is_pledge: true }, 'Pledge'],
    ['nonprofit', { is_sales_receipt: true }, 'Donation Receipt'],
    ['business', { is_pledge: false }, 'Invoice'],
    ['construction', { is_pledge: false }, 'Invoice'],
]) {
    test(`${mode}: the window's actions name its ${word}`, async () => {
        const got = await windowActions(mode, doc);
        assert.deepEqual(got.asked, [`Void this ${word.toLowerCase()}? This cannot be undone.`]);
        assert.equal(got.dialog.title, `Email ${word}`);
        assert.match(got.dialog.html, new RegExp(`InvoicesPage\\.sendEmail\\(event, 42, &quot;${word}&quot;\\)`));
        assert.deepEqual(got.toasts, [`${word} voided`, `${word} marked as sent`, `Duplicated as ${word} #1043`, `${word} emailed`]);
    });
}

test('the view window hands its document name to Void and Mark Sent', async () => {
    const d = await viewWindow('nonprofit', false);
    assert.match(d.html, /onclick="InvoicesPage\.void\(42, &quot;Invoice&quot;\)"/);
    const p = await viewWindow('nonprofit', true);
    assert.match(p.html, /onclick="InvoicesPage\.void\(42, &quot;Pledge&quot;\)"/);
});

test('invoiceDocName: a nonprofit names each document, any other company its word', () => {
    for (const [mode, doc, word] of [
        ['nonprofit', { is_pledge: true }, 'Pledge'],
        ['nonprofit', { is_pledge: false }, 'Invoice'],
        ['nonprofit', { is_sales_receipt: true }, 'Donation Receipt'],
        ['business', { is_sales_receipt: true }, 'Invoice'],
        ['construction', { is_pledge: false }, 'Invoice'],
    ]) {
        const f = pageContext(mode);
        assert.equal(vm.runInContext('invoiceDocName', f.context)(doc), word, `${mode} ${JSON.stringify(doc)}`);
    }
});
