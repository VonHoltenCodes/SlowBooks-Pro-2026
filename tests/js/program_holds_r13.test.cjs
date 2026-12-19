// Round 13 on the holds from the paperwork (#1569).
//
// NEW-307: a hold SlowBooks Pro placed is stored with "Placed by SlowBooks
// Pro:" in front of its reason. The bill's own sentence and the Pay Bills
// row's note both take it off, and neither ends with two full stops.
//
// Lien papers: each row's Open and Delete buttons are named for the paper
// they act on, the visible word first.
//
// Drives the real bills.js and lien_papers.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '../../app/static/js', f), 'utf8');

function context() {
    const ctx = {
        console,
        window: {},
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'),
        formatDate: (d) => d,
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        T: (s) => s,
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
    };
    vm.createContext(ctx);
    vm.runInContext(read('bills.js') + '\nthis.BillsPage = BillsPage;', ctx);
    vm.runInContext(read('lien_papers.js') + '\nthis.LienPapers = LienPapers;', ctx);
    return ctx;
}

const program = (reason) => ({
    on_hold: true, status: 'unpaid', hold_placed_by: 'program', hold_reason: reason,
});
const person = (reason) => ({ on_hold: true, status: 'unpaid', hold_placed_by: null, hold_reason: reason });

test('a program hold reads without its stored lead, with one full stop', () => {
    const { BillsPage } = context();
    const b = program('Placed by SlowBooks Pro: No W-9 on file for Lakeview Masonry.');
    assert.equal(BillsPage.holdReason(b), 'No W-9 on file for Lakeview Masonry.');
    assert.equal(
        BillsPage.holdSentence(b, false),
        'SlowBooks Pro put this bill on payment hold: No W-9 on file for Lakeview Masonry.',
    );
    assert.equal(BillsPage.holdNote(b), 'On hold by SlowBooks Pro: No W-9 on file for Lakeview Masonry.');
    // a reason cut short at the column's length keeps its ellipsis alone
    const cut = program('Placed by SlowBooks Pro: No W-9 on file for Lakeview Mas…');
    assert.equal(BillsPage.holdNote(cut), 'On hold by SlowBooks Pro: No W-9 on file for Lakeview Mas…');
});

test("a person's hold keeps its words; a reason with its own full stop gets no second", () => {
    const { BillsPage } = context();
    assert.equal(BillsPage.holdNote(person('Price dispute')), 'On hold: Price dispute.');
    assert.equal(BillsPage.holdNote(person('Price dispute.')), 'On hold: Price dispute.');
    assert.equal(BillsPage.holdSentence(person('Price dispute.'), false), 'This bill is on payment hold: Price dispute.');
    // a person who typed the program's words keeps them: only a program hold loses the lead
    assert.equal(BillsPage.holdNote(person('Placed by SlowBooks Pro: mine')), 'On hold: Placed by SlowBooks Pro: mine.');
    assert.equal(BillsPage.holdNote(person('')), '');
});

test('the Pay Bills row shows the note, never the stored reason', () => {
    const src = read('bills.js');
    assert.doesNotMatch(src, /On hold: \$\{escapeHtml\(b\.hold_reason\)\}/);
    assert.match(src, /<div class="hold-note">\$\{escapeHtml\(BillsPage\.holdNote\(b\)\)\}<\/div>/);
});

test("lien papers' row buttons say which paper", () => {
    const { LienPapers } = context();
    const w = {
        id: 7, received_date: '2026-12-01', vendor_name: 'Ridgeline Framing', job_name: 'Harbor St',
        bill_number: 'D-1', waiver_type: 'unconditional_progress', amount: '1000.00', attachment_count: 1,
    };
    const html = LienPapers.waiversTableHtml([w]);
    const name = 'Unconditional progress lien waiver from Ridgeline Framing, bill D-1, received 2026-12-01, $1000.00';
    assert.ok(html.includes(`aria-label="Open ${name}"`), html);
    assert.ok(html.includes(`aria-label="Delete ${name}"`), html);
    // the visible words stay
    assert.match(html, />Open<\/button>/);
    assert.match(html, />Delete<\/button>/);

    const n = {
        id: 3, received_date: '2026-12-02', vendor_name: '', sender_name: 'Pacific "Supply"',
        notice_kind: 'preliminary', amount: '1200.00', attachment_count: 0,
    };
    const nh = LienPapers.noticesTableHtml([n]);
    const nn = 'Preliminary notice from Pacific &quot;Supply&quot;, received 2026-12-02, $1200.00';
    assert.ok(nh.includes(`aria-label="Open ${nn}"`), nh);
    assert.ok(nh.includes(`aria-label="Delete ${nn}"`), nh);
});

// P12-1: the save that turns "Hold bills for missing paperwork" on says what
// it did, in the save notice itself (the server's sentence, after "Settings
// saved"). The server side is tests/test_program_holds_r13.py.
function settingsPage(answer) {
    const toasts = [];
    const ctx = {
        API: { get: async () => ({}), put: async () => answer },
        setTimeout() {}, T: (v) => v, Terms: { text: (v) => v, isNonprofit: () => false, isConstruction: () => true },
        escapeHtml: (v) => String(v ?? ''),
        toast(message, type) { toasts.push([message, type || 'success']); },
        document: { getElementById: () => null },
        FormData: class { constructor(form) { this.form = form; } entries() { return Object.entries(this.form.fields); } },
    };
    vm.createContext(ctx);
    vm.runInContext(read('payment_terms.js'), ctx);
    vm.runInContext(read('hint.js'), ctx);
    vm.runInContext(read('settings.js') + '\nthis.page = SettingsPage;', ctx);
    ctx.page._afterFeaturesSaved = () => {};
    ctx.page.loadUnreadableSecrets = () => {};
    ctx.page.showClosingState = () => {};
    return { page: ctx.page, toasts };
}

const holdsForm = { fields: { program_payment_holds: 'true' }, querySelector: () => null };

test('turning the holds on says how many bills were held, and their total, as it saves', async () => {
    const note = 'SlowBooks Pro put 48 open bills on payment hold ($157,108.82) for missing paperwork. To pay one, open the bill and choose Release hold.';
    const f = settingsPage({ program_holds_placed: 48, program_holds_total: '157108.82', program_holds_note: note });
    await f.page.save({ preventDefault() {}, target: holdsForm });
    assert.deepEqual(f.toasts, [[`Settings saved. ${note}`, 'success']]);
});

test('turning the holds on with nothing to hold says so', async () => {
    const note = 'No open bill needed a hold for missing paperwork.';
    const f = settingsPage({ program_holds_placed: 0, program_holds_total: '0', program_holds_note: note });
    await f.page.save({ preventDefault() {}, target: holdsForm });
    assert.deepEqual(f.toasts, [[`Settings saved. ${note}`, 'success']]);
});
