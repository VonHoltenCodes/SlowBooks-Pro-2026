// #1647 (Grid UI tweaks), stage 2: a record list's action buttons sit in
// the same places on every row. A button the row's own state rules out (a
// paid invoice's Write Off) is drawn in its place, unavailable, with the
// reason as its tooltip and accessible description; one the sign-in may not
// use is never drawn grayed. Drives rowAction() in utils.js, then each list
// that uses it: its row draws the button through rowAction (none is left
// out by a state condition any more), and its reasons.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (f) => fs.readFileSync(path.join(JS, f), 'utf8');
const UTILS = read('utils.js');
const ESCAPE = UTILS.slice(UTILS.indexOf('function escapeHtml('), UTILS.indexOf('\n}\n', UTILS.indexOf('function escapeHtml(')) + 3);
const HELPER = UTILS.slice(UTILS.indexOf('let _rowActionSeq = 0;'), UTILS.indexOf('// An unavailable row action (rowAction) does nothing'));

function context(app) {
    const ctx = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] },
        T: (k) => k,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
    };
    if (app) ctx.App = app;
    vm.createContext(ctx);
    vm.runInContext(ESCAPE + HELPER + '\nthis.rowAction = rowAction;', ctx);
    return ctx;
}

const ADMIN = { isLocked: () => false, isAdmin: () => true };
const READ_ONLY = { isLocked: () => true, isAdmin: () => false };
const BOOKKEEPER = { isLocked: () => false, isAdmin: () => false };

test('a live action is the button the row always had', () => {
    const { rowAction } = context(ADMIN);
    assert.equal(
        rowAction('Write Off', 'InvoicesPage.showWriteOff(7, 100)', {}),
        '<button class="btn btn-sm btn-secondary" onclick="InvoicesPage.showWriteOff(7, 100)">Write Off</button>');
    assert.equal(
        rowAction('Void', 'BillsPage.void(3)', { cls: 'btn-danger', attrs: 'data-destructive title="Void it"' }),
        '<button class="btn btn-sm btn-danger" data-destructive title="Void it" onclick="BillsPage.void(3)">Void</button>');
});

test('an unavailable action is in its place, grayed, saying why, and keeps its call', () => {
    const { rowAction } = context(ADMIN);
    const html = rowAction('Void', 'BillsPage.void(3)', {
        cls: 'btn-danger', attrs: 'data-destructive title="Void it"', off: "This bill's payment <first>",
    });
    assert.match(html, /^<button class="btn btn-sm btn-danger btn-unavailable" data-destructive onclick="BillsPage\.void\(3\)" aria-disabled="true" data-unavailable/);
    // the reason replaces the live title, escaped, and is the description
    assert.doesNotMatch(html, /title="Void it"/);
    assert.match(html, /title="This bill&#39;s payment &lt;first&gt;"/);
    const id = /aria-describedby="([^"]+)"/.exec(html)[1];
    assert.match(html, new RegExp(`<span hidden id="${id}">This bill&#39;s payment &lt;first&gt;</span>$`));
    // not `disabled`: it stays a Tab stop that can say why
    assert.doesNotMatch(html, /\sdisabled[\s>]/);
    // each has its own description
    const again = rowAction('Void', 'BillsPage.void(4)', { off: 'x' });
    assert.notEqual(/aria-describedby="([^"]+)"/.exec(again)[1], id);
});

test('an action the sign-in may not use is never drawn grayed', () => {
    const ro = context(READ_ONLY).rowAction;
    assert.equal(ro('Write Off', 'InvoicesPage.showWriteOff(7, 0)', { off: 'Nothing is open on this invoice' }), '');
    assert.equal(ro('Edit', 'BillsPage.showForm(3)', { attrs: 'data-write', off: 'A void bill cannot be edited' }), '');
    // a live one is drawn and the read-only rules hide it, as always
    assert.match(ro('Write Off', 'InvoicesPage.showWriteOff(7, 100)', {}), /^<button /);
    // a read (History) is not a write: shown grayed to a read-only sign-in too
    assert.match(ro('History', 'ItemsPage.showMovements(2)', { off: 'No count', read: true }), /aria-disabled="true"/);
    // the administrator's: never grayed for a bookkeeper
    const bk = context(BOOKKEEPER).rowAction;
    assert.equal(bk('Make Active', 'ActiveLists.set(1)', { attrs: 'data-write data-admin', off: 'x' }), '');
    assert.match(bk('Void', 'BillsPage.void(3)', { off: 'This bill is already void' }), /aria-disabled="true"/);
});

// Every list whose row had a button left out by the row's state: the label
// is drawn through rowAction, and no button of that label is left in the
// row as plain markup (which a state condition could leave out).
const LISTS = [
    ['invoices.js', 'row: inv =>', ['Mark Sent', 'Write Off']],
    ['bills.js', 'row: b =>', ['Edit', 'Void']],
    ['credit_memos.js', 'row: m =>', ['Apply', 'Void']],
    ['vendor_credits.js', 'row: c =>', ['Apply', 'Void']],
    ['cc_charges.js', 'row: c =>', ['Void']],
    ['expenses.js', 'row: x =>', ['Edit', 'Void']],
    ['estimates.js', 'row: est =>', ['Edit', 'Convert']],
    ['estimates.js', 'constructionActionsHtml(est) {', ['Accept', 'Convert', 'Mark lost']],
    ['payroll.js', 'row: r =>', ['Process', 'Discard draft', 'Void']],
    ['time_entries.js', 'row: en =>', ['Approve', 'Reject']],
    ['pto.js', 'const requestRow = r =>', ['Approve', 'Reject', 'Cancel']],
    ['purchase_orders.js', 'row: po =>', ['Issue', 'Sub pay app', 'To Bill', 'Release retainage']],
    ['fixed_assets.js', 'row: a =>', ['Post purchase…', 'Dispose']],
    ['benefits.js', 'const codeRow = c =>', ['Retire']],
    ['deductions.js', 'row: g =>', ['End order']],
    ['memorized.js', 'rowHtml(r) {', ['Enter now', 'Resume', 'Pause']],
    ['items.js', 'row: item =>', ['Adjust', 'History']],
    // the lists the 2.33.1 features added (union payroll, construction)
    ['jobs.js', 'coRowActions(co) {', ['Submit', 'Approve', 'Reject', 'Withdraw', 'Promote', 'Revise', 'Void', 'Make sub order', 'PDF']],
];

for (const [file, marker, labels] of LISTS) {
    test(`${file} (${marker}) grays ${labels.join(', ')} rather than leaving them out`, () => {
        const src = read(file);
        const at = src.indexOf(marker);
        assert.ok(at >= 0, marker);
        const end = marker.endsWith('{') ? src.indexOf('\n    },', at) : src.indexOf('</tr>', at);
        const row = src.slice(at, end);
        for (const label of labels) {
            assert.ok(row.includes(`rowAction('${label}'`), `${file}: ${label} drawn by rowAction`);
            assert.ok(!row.includes(`>${label}</button>`), `${file}: ${label} not drawn by hand`);
        }
    });
}

// The lists whose rows have no button the row's state rules out: none may
// leave one out by a condition, so their rows stay alike (a button the
// sign-in may not use is hidden by the read-only rules, not by the row).
const NO_STATE_BUTTONS = [
    ['union_payroll.js', 'const classRow = c =>'],
    ['union_payroll.js', 'const fundRow = f =>'],
    ['union_payroll.js', 'const sheetRow = s =>'],
    ['union_payroll.js', 'const row = l =>'],
    ['certified_payroll.js', 'const jobRow = j =>'],
    ['certified_payroll.js', 'const creditRow = c =>'],
    ['settings.js', 'list.map(q => `<tr>'],
    ['settings.js', 'backups.map(b => `<tr>'],
    ['settings.js', 'templates.map(t => `<tr>'],
];

for (const [file, marker] of NO_STATE_BUTTONS) {
    test(`${file} (${marker}) leaves no button out by the row's state`, () => {
        const src = read(file);
        const at = src.indexOf(marker);
        assert.ok(at >= 0, marker);
        const row = src.slice(at, src.indexOf('</tr>', at));
        assert.doesNotMatch(row, /\?\s*[`'"]\s*<button/, `${file}: a button drawn on a condition`);
        assert.doesNotMatch(row, /:\s*[`'"]\s*<button/, `${file}: a button drawn on a condition`);
    });
}

// The reasons, from the pages' own code.
function page(file, name, extra = {}) {
    const ctx = context(ADMIN);
    Object.assign(ctx, extra);
    vm.runInContext(read(file) + `\nthis._page = ${name};`, ctx);
    return ctx._page;
}

test('Invoices: Mark Sent past draft, Write Off with nothing open', () => {
    const P = page('invoices.js', 'InvoicesPage');
    assert.equal(P.markSentOff({ status: 'draft' }), '');
    assert.equal(P.markSentOff({ status: 'sent' }), 'This invoice is already sent');
    assert.equal(P.markSentOff({ status: 'void' }), 'A void invoice cannot be marked sent');
    assert.equal(P.writeOffOff({ status: 'sent', balance_due: '12.50' }), '');
    assert.equal(P.writeOffOff({ status: 'paid', balance_due: '0.00' }), 'Nothing is open on this invoice');
    assert.equal(P.writeOffOff({ status: 'void', balance_due: '0.00' }), 'A void invoice has nothing to write off');
});

test('Invoices: a nonprofit names the document the row is', () => {
    const P = page('invoices.js', 'InvoicesPage', {
        Terms: { text: (s) => s, isNonprofit: () => true, isConstruction: () => false },
    });
    assert.equal(P.writeOffOff({ status: 'paid', balance_due: '0', is_pledge: true }), 'Nothing is open on this pledge');
});

test('Bills, credits, payroll, time, purchase orders: each reason', () => {
    const B = page('bills.js', 'BillsPage');
    assert.equal(B.voidOff({ status: 'unpaid' }), '');
    assert.equal(B.voidOff({ status: 'void' }), 'This bill is already void');
    assert.equal(B.voidOff({ status: 'paid' }), 'This bill is paid: void its payment first, then the bill');
    const CM = page('credit_memos.js', 'CreditMemosPage');
    assert.equal(CM.applyOff({ status: 'issued' }), '');
    assert.equal(CM.applyOff({ status: 'applied' }), 'Nothing is left on this credit memo to apply');
    const VC = page('vendor_credits.js', 'VendorCreditsPage');
    assert.equal(VC.applyOff({ status: 'void' }), 'A void vendor credit cannot be applied');
    const PR = page('payroll.js', 'PayrollPage');
    assert.deepEqual(['process', 'discard', 'void'].map(a => PR.rowOff({ status: 'draft' }, a)),
        ['', '', 'A draft pay run is discarded, not voided']);
    assert.deepEqual(['process', 'discard', 'void'].map(a => PR.rowOff({ status: 'processed' }, a)),
        ['This pay run is already processed', 'A processed pay run is voided, not discarded', '']);
    assert.deepEqual(['process', 'discard', 'void'].map(a => PR.rowOff({ status: 'void' }, a)),
        ['This pay run is void', 'This pay run is void', 'This pay run is already void']);
    const TE = page('time_entries.js', 'TimeEntriesPage');
    assert.equal(TE.decidedWhy({ status: 'approved', pay_run_id: 4 }), 'A pay run has paid this time');
    assert.equal(TE.decidedWhy({ status: 'rejected' }), 'This time was rejected');
    const PO = page('purchase_orders.js', 'PurchaseOrdersPage');
    assert.equal(PO.issueOff({ status: 'draft' }), '');
    assert.equal(PO.issueOff({ status: 'sent' }), 'This purchase order is already issued');
    assert.equal(PO.closedOff({ status: 'closed' }), 'This purchase order is closed');
});

test('Estimates (construction): Accept, Convert and Mark lost on every row', () => {
    const E = page('estimates.js', 'EstimatesPage');
    const cells = (est) => [...E.constructionActionsHtml(est).matchAll(/<button[^>]*>([^<]+)<\/button>/g)]
        .map(m => [m[1], (/title="([^"]*)"/.exec(m[0]) || [])[1] || '']);
    assert.deepEqual(cells({ id: 1, status: 'pending', job_id: 2 }), [['Accept', ''], ['Convert', ''], ['Mark lost', '']]);
    assert.deepEqual(cells({ id: 1, status: 'pending', job_id: null }),
        [['Accept', 'This estimate needs a job to accept: Edit and pick one'], ['Convert', ''], ['Mark lost', '']]);
    assert.deepEqual(cells({ id: 1, status: 'converted', job_id: 2 }), [
        ['Accept', 'This estimate is already converted'], ['Convert', 'This estimate is already converted'],
        ['Mark lost', 'This estimate is already converted']]);
    assert.deepEqual(cells({ id: 1, status: 'accepted', job_id: 2, bills_by_pay_app: true }), [
        ['Accept', 'This estimate is already accepted'],
        ['Convert', 'Its job bills by pay application, not from this estimate'],
        ['Mark lost', 'This estimate is already accepted']]);
    assert.equal(E.convertOff({ status: 'void' }), 'A void estimate cannot be converted');
    assert.equal(E.convertOff({ status: 'rejected' }), '');
});

test('Memorized: Enter now and Pause on an ended or paused schedule', () => {
    const M = page('memorized.js', 'MemorizedPage', { formatDate: (d) => d, formatCurrency: (v) => `$${v}` });
    const said = (r) => [...M.rowHtml({ kind: 'bill', id: 1, name: 'Rent', frequency_label: 'Monthly', amount: 10, ...r })
        .matchAll(/<button[^>]*>([^<]+)<\/button>/g)].map(m => [m[1], (/aria-disabled/.test(m[0]) ? /title="([^"]*)"/.exec(m[0])[1] : '')]);
    assert.deepEqual(said({ status: 'active' }), [['Enter now', ''], ['Pause', ''], ['Edit', ''], ['Delete', '']]);
    assert.deepEqual(said({ status: 'paused' }), [['Enter now', 'This schedule is paused: resume it first'], ['Resume', ''], ['Edit', ''], ['Delete', '']]);
    assert.deepEqual(said({ status: 'ended' }), [['Enter now', 'This schedule has ended'], ['Pause', 'This schedule has ended'], ['Edit', ''], ['Delete', '']]);
});

test('Change orders: every button on every row, grayed where the change order rules it out', () => {
    const J = page('jobs.js', 'JobsPage');
    const said = (co) => [...J.coRowActions({ id: 1, ...co }).matchAll(/<button[^>]*>([^<]+)<\/button>/g)]
        .map(m => [m[1], /aria-disabled/.test(m[0]) ? /title="([^"]*)"/.exec(m[0])[1] : '']);
    const labels = ['Submit', 'Approve', 'Reject', 'Withdraw', 'Promote', 'Revise', 'Void', 'Make sub order', 'PDF'];
    const off = (co) => Object.fromEntries(said(co).slice(1).filter(([, why]) => why));
    // the same buttons in the same order on every row
    for (const co of [{ kind: 'pco', status: 'draft' }, { kind: 'owner', status: 'approved' }, { kind: 'sub', status: 'void' }]) {
        assert.deepEqual(said(co).map(([l]) => l), [co.status === 'draft' ? 'Edit' : 'View', ...labels]);
    }
    assert.deepEqual(off({ kind: 'pco', status: 'draft' }), {
        Approve: 'A potential change order is promoted to an owner change order, not approved',
        Void: 'Only an approved change order can be voided',
        'Make sub order': 'A sub change order is made from an owner change order',
    });
    assert.deepEqual(off({ kind: 'owner', status: 'pending' }), {
        Submit: 'This change order is already submitted',
        Promote: 'Only a potential change order can be promoted',
        Revise: 'Only a potential change order can be revised',
        Void: 'Only an approved change order can be voided',
        'Make sub order': 'Approve this change order first',
    });
    assert.deepEqual(off({ kind: 'owner', status: 'approved' }), {
        Submit: 'This change order is approved',
        Approve: 'This change order is already approved',
        Reject: 'This change order is approved',
        Withdraw: 'This change order is approved',
        Promote: 'Only a potential change order can be promoted',
        Revise: 'Only a potential change order can be revised',
    });
    assert.deepEqual(off({ kind: 'pco', status: 'promoted' }), {
        Submit: 'This change order is promoted',
        Approve: 'A potential change order is promoted to an owner change order, not approved',
        Reject: 'This change order is promoted',
        Withdraw: 'This change order is promoted',
        Promote: 'This change order is already promoted',
        Revise: 'This change order is promoted',
        Void: 'Only an approved change order can be voided',
        'Make sub order': 'A sub change order is made from an owner change order',
    });
    assert.equal(J.coRowOff({ kind: 'owner', status: 'withdrawn' }, 'withdraw'), 'This change order is already withdrawn');
    assert.equal(J.coRowOff({ kind: 'sub', status: 'draft' }, 'withdraw'), 'A sub change order is rejected, not withdrawn');
    assert.equal(J.coRowOff({ kind: 'sub', status: 'approved' }, 'pdf'), "A sub change order has no owner's document");
    assert.equal(J.coRowOff({ kind: 'owner', status: 'void' }, 'void'), 'This change order is already void');
    assert.equal(J.coRowOff({ kind: 'owner', status: 'draft' }, 'approve'), 'Submit this change order first');
    // a read-only sign-in: no write grayed, the PDF (a read) still says why
    const ro = context(READ_ONLY);
    vm.runInContext(read('jobs.js') + '\nthis._page = JobsPage;', ro);
    const html = ro._page.coRowActions({ id: 2, kind: 'sub', status: 'void' });
    assert.deepEqual([...html.matchAll(/aria-disabled[^>]*>([^<]+)</g)].map(m => m[1]), ['PDF']);
});
