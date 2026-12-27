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
// a row's More and its items (rowMore, rowMenuItem): the drawing, not the
// menu's keys (row_more_1647.test.cjs)
const MORE = UTILS.slice(UTILS.indexOf('let _rowMoreSeq = 0;'), UTILS.indexOf('const RowMore = {'));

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
    vm.runInContext(ESCAPE + HELPER + MORE + '\nthis.rowAction = rowAction;', ctx);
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
// is drawn through rowAction (or rowMenuItem, the same action under the
// row's More), and no button of that label is left in the row as plain
// markup (which a state condition could leave out).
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
    // the short tables whose buttons column took the list's look (#1647,
    // "a list fix goes to every list")
    ['app.js', 'const showPath = parent && (depth === 0 || tree.collides(a));', ['Delete']],
    ['tax.js', 'const lineRows = sheet.lines.map', ['Remove']],
    ['journal.js', 'rowEditHtml(e) {', ['Edit']],
    ['journal.js', 'rowVoidHtml(e) {', ['Void']],
    ['benefits.js', 'async showRates(codeId) {', ['Delete']],
    ['employees.js', 'for (const doc of docs) {', ['Download']],
    ['settings.js', 'classes.map(c => `<tr>', ['Rename']],
    ['settings.js', 'const rows = tokens.map(t => `<tr>', ['Revoke']],
    ['deposits.js', 'const rows = recent.map(d => {', ['Print', 'Void']],
    ['bills.js', '_paymentsHtml(bill, payments) {', ['Print Check', 'Void']],
    ['bills.js', 'const rows = allocations.map(a => {', ['Take discount']],
    ['banking.js', 'async showTransfers() {', ['Void']],
    ['banking.js', '_reconRowActions(r) {', ['Report', 'Print', 'Save PDF', 'Continue']],
    ['field_tickets.js', 'rowActions(t) {', ['Sign', 'Post', 'Delete', 'Void']],
    ['billing_schedule.js', 'rowActions(m) {', ['Mark complete', 'Reopen', 'View invoice']],
    ['jobs.js', 'paRowActions(a) {', ['Delete', 'Submit', 'Approve', 'Void', 'Waivers']],
    ['jobs.js', 'depositsBlockHtml(data) {', ['Void']],
    ['earnings_types.js', 'const typeRow = t =>', ['Delete']],
];

for (const [file, marker, labels] of LISTS) {
    test(`${file} (${marker}) grays ${labels.join(', ')} rather than leaving them out`, () => {
        const src = read(file);
        const at = src.indexOf(marker);
        assert.ok(at >= 0, marker);
        const end = marker.endsWith('{') ? src.indexOf('\n    },', at) : src.indexOf('</tr>', at);
        const row = src.slice(at, end);
        for (const label of labels) {
            assert.ok(row.includes(`rowAction('${label}'`) || row.includes(`rowMenuItem('${label}'`),
                `${file}: ${label} drawn by rowAction or rowMenuItem`);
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

test('Invoices: Mark Sent past open, Write Off with nothing open', () => {
    const P = page('invoices.js', 'InvoicesPage');
    assert.equal(P.markSentOff({ status: 'open' }), '');
    assert.equal(P.markSentOff({ status: 'draft' }), 'A draft invoice is not in the books. Post it before marking it sent');
    assert.equal(P.markSentOff({ status: 'sent' }), 'This invoice is already sent');
    assert.equal(P.markSentOff({ status: 'void' }), 'A void invoice cannot be marked sent');
    assert.equal(P.writeOffOff({ status: 'sent', balance_due: '12.50' }), '');
    assert.equal(P.writeOffOff({ status: 'draft', balance_due: '12.50' }), 'A draft invoice is not in the books, so there is nothing to write off');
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

test('Change orders: the next step on the row, every step under More, grayed where the change order rules it out', () => {
    const J = page('jobs.js', 'JobsPage');
    // each button's words and, where it is unavailable, why: the row's own,
    // then its More's items (the menu's words are its first span's)
    const said = (co) => [...J.coRowActions({ id: 1, ...co }).matchAll(/<button([^>]*)>([\s\S]*?)<\/button>/g)]
        .map(m => [/aria-labelledby/.test(m[1]) ? /^<span[^>]*>([^<]*)</.exec(m[2])[1] : m[2],
            /aria-disabled/.test(m[1]) ? /title="([^"]*)"/.exec(m[1])[1] : '']);
    // on the row: Edit or View, the next step the change order can take
    // (if any), PDF and More, four at most (NEW-319: six ran past the
    // table at 1280 in the Mac's wider fonts); under More, every step on
    // every row (#1647)
    const steps = ['Submit', 'Approve', 'Reject', 'Withdraw', 'Promote', 'Revise', 'Make sub order', 'Void'];
    const menu = (co) => J.coRowActions({ id: 1, ...co }).split('role="menu"')[1];
    assert.deepEqual([...menu({ kind: 'pco', status: 'draft' }).matchAll(/role="menuitem"/g)].length, 8);
    assert.match(menu({ kind: 'owner', status: 'approved' }), /class="row-more-item row-more-item--danger" data-destructive onclick="JobsPage\.coVoid\(1\)">Void</);
    const onRow = (co) => said(co).slice(0, -steps.length);
    for (const [co, step] of [
        [{ kind: 'pco', status: 'draft' }, ['Submit']],
        [{ kind: 'owner', status: 'draft' }, ['Submit']],
        [{ kind: 'owner', status: 'pending' }, ['Approve']],
        [{ kind: 'sub', status: 'pending' }, ['Approve']],
        [{ kind: 'pco', status: 'pending' }, ['Promote']],
        [{ kind: 'owner', status: 'approved' }, []],
        [{ kind: 'pco', status: 'promoted' }, []],
        [{ kind: 'sub', status: 'void' }, []],
    ]) {
        const row = onRow(co);
        const open = co.status === 'draft' || co.status === 'pending';
        assert.deepEqual(row.map(([l]) => l), [open ? 'Edit' : 'View', ...step, 'PDF', 'More'], JSON.stringify(co));
        assert.ok(row.length <= 4);
        // the step on the row is live, and a write the read-only pass hides
        if (step.length) {
            assert.equal(row[1][1], '');
            assert.match(J.coRowActions({ id: 1, ...co }), new RegExp(`<button class="btn btn-sm btn-secondary" data-write data-co-step onclick="JobsPage\\.co(Submit|Approve|Promote)\\(1\\)">${step[0]}</button>`));
        }
        assert.deepEqual(said(co).slice(-steps.length).map(([l]) => l), steps);
    }
    const off = (co) => Object.fromEntries(said(co).slice(-steps.length).filter(([, why]) => why));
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
    // NEW-322: that sign-in's row opens with View, a call of its own: the
    // edit's is a write's, which the role pass hides, and hid View with it
    for (const status of ['draft', 'pending', 'approved', 'void']) {
        const first = /<button[^>]*onclick="([^"]*)"[^>]*>([^<]*)</.exec(ro._page.coRowActions({ id: 2, kind: 'owner', status }));
        assert.deepEqual([first[1], first[2]], ['JobsPage.coView(2)', 'View'], status);
    }
    const writes = /WRITE_ACTIONS: new Set\(\[([\s\S]*?)\]\)/.exec(read('app.js'))[1];
    assert.match(writes, /'JobsPage\.coEdit'/);
    assert.doesNotMatch(writes, /'JobsPage\.coView'/);
    // the form it opens is not marked a write (that would hide it whole),
    // has no Save and saves nothing; the form an edit opens is as it was
    ro.hint = () => '';
    const viewed = ro._page.coFormHtml({ id: 2, kind: 'owner', funding: 'contract', status: 'draft', lines: [] }, true);
    assert.match(viewed, /^<form id="co-form" onsubmit="event\.preventDefault\(\)">/);
    assert.doesNotMatch(viewed, /Save Change Order|coSave/);
    assert.match(viewed, /<input id="co-title" disabled /);
    const edited = page('jobs.js', 'JobsPage', { hint: () => '' }).coFormHtml({ id: 2, kind: 'owner', funding: 'contract', status: 'draft', lines: [] });
    assert.match(edited, /^<form id="co-form" data-write onsubmit="JobsPage\.coSave\(event, 2\)">/);
    assert.match(edited, /Save Change Order/);
    // every other sign-in's row is as it was
    assert.match(J.coRowActions({ id: 2, kind: 'owner', status: 'draft' }), /^<button class="btn btn-sm btn-secondary" onclick="JobsPage\.coEdit\(2\)">Edit</);
    assert.match(J.coRowActions({ id: 2, kind: 'owner', status: 'approved' }), /^<button class="btn btn-sm btn-secondary" onclick="JobsPage\.coEdit\(2\)">View</);
});

test('Journal: Edit and Void on every entry, each saying why it is unavailable', () => {
    const J = page('journal.js', 'JournalPage', { formatDate: (d) => d, formatCurrency: (v) => `$${v}` });
    const said = (e) => [J.rowEditHtml({ id: 1, ...e }), J.rowVoidHtml({ id: 1, ...e })]
        .map(h => (/aria-disabled/.test(h) ? /title="([^"]*)"/.exec(h)[1] : ''));
    assert.deepEqual(said({ source_type: 'manual', editable: true, voidable: true }), ['', '']);
    assert.deepEqual(said({ source_type: 'manual', voided: true, voidable: false }), ['A void entry cannot be edited', 'This entry is already void']);
    assert.deepEqual(said({ source_type: 'invoice', voidable: false }), [
        'Only a hand-entered entry is edited here: an imported entry or a document&#39;s posting is corrected where it came from',
        'A document&#39;s posting is voided from its document']);
    assert.equal(said({ source_type: 'manual_void', voidable: false })[1], 'This entry is a reversal: it voids another entry');
    // the accountant's sign-in: no Edit, and no grayed Void
    const A = page('journal.js', 'JournalPage', { App: { ...ADMIN, isAccountant: () => true, username: 'cpa' } });
    assert.equal(A.rowEditHtml({ id: 1, editable: true }), '');
    assert.equal(A.rowVoidHtml({ id: 1, source_type: 'manual', voidable: true, posted_by: 'admin' }), '');
});

test('Field tickets and billing milestones: every button, each reason', () => {
    const F = page('field_tickets.js', 'FieldTickets');
    const labels = (html) => [...html.matchAll(/<button[^>]*>([^<]+)<\/button>/g)].map(m => m[1]);
    assert.deepEqual(labels(F.rowActions({ id: 1, kind: 'tm', status: 'draft' })), ['Edit', 'Sign', 'Delete', 'Void']);
    assert.deepEqual(labels(F.rowActions({ id: 1, kind: 'material', status: 'closed' })), ['View', 'Post', 'Delete', 'Void']);
    assert.equal(F.rowOff({ kind: 'tm', status: 'signed', can_void: true }, 'void'), '');
    assert.equal(F.rowOff({ kind: 'tm', status: 'signed', can_void: false }, 'void'), 'What this ticket led to is approved or billed, or its date is in a closed period');
    assert.equal(F.rowOff({ kind: 'tm', status: 'draft' }, 'void'), 'A draft is deleted, not voided');
    assert.equal(F.rowOff({ kind: 'tm', status: 'signed' }, 'delete'), 'Only a draft is deleted: void this ticket instead');
    assert.equal(F.rowOff({ kind: 'material', status: 'closed' }, 'post'), 'This slip is already posted');
    assert.equal(F.rowOff({ kind: 'tm', status: 'void' }, 'sign'), 'This ticket is void');
    const B = page('billing_schedule.js', 'BillingSchedulePage');
    assert.deepEqual(labels(B.rowActions({ id: 1, status: 'pending' })), ['Mark complete', 'Invoice', 'Reopen', 'View invoice']);
    assert.deepEqual(['complete', 'invoice', 'reopen', 'view'].map(a => B.rowOff({ status: 'ready', completed_on: '2026-04-01' }, a)),
        ['This milestone is already complete', '', '', 'This milestone is not on an invoice yet']);
    assert.deepEqual(['complete', 'invoice', 'reopen', 'view'].map(a => B.rowOff({ status: 'invoiced', invoice_id: 4 }, a)),
        ['This milestone is already on an invoice', 'This milestone is already on an invoice', 'This milestone is already on an invoice', '']);
    const Bills = page('bills.js', 'BillsPage');
    assert.equal(Bills.takeDiscountOff({ discounts: [] }, { bill_id: 1, can_take_discount: true }), '');
    assert.equal(Bills.takeDiscountOff({ is_voided: true }, { bill_id: 1 }), 'This payment is void');
    assert.equal(Bills.takeDiscountOff({ discounts: [{ bill_id: 1 }] }, { bill_id: 1 }), 'A discount is already taken on this bill');
});
