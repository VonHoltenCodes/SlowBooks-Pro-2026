// The Bills list behind a bill's own dialogs (rounds 15 and 16, NEW-313).
//
// A waiver deleted or recorded from a bill's Lien waivers dialog can hold
// or free another bill of the Sub, and a hold placed or released from the
// bill changes its own mark. The list behind kept its old ON HOLD marks.
// Round 15 drew it again only at the list's own address, but View opens a
// bill at the bill's address (#/bills/12), so that never ran. The list is
// now drawn again in place whenever it is the page under the dialog, with
// the address, the dialog, the status filter and Show all as they were.
// Since #1647 the list keeps its own filter, sort and page (the shared
// list in utils.js), so drawing it again is all listBehind does.
//
// Drives the real bills.js and lien_papers.js with a stand-in page;
// tests/test_browser_bills_list_behind_r16.py does it in a browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '../../app/static/js', f), 'utf8');

// `hash` is the bar's address; `under` what the dialog was opened over
// (App.documentAddress records it when View opens a bill from the list).
function context({ hash = '#/bills/7', under = '#/bills' } = {}) {
    const calls = [];
    const box = { innerHTML: '<old list>' };
    const filter = { value: '' };
    const ctx = {
        console,
        window: {},
        location: { hash },
        escapeHtml: (s) => String(s ?? ''),
        formatDate: (d) => d,
        formatCurrency: (n) => String(n),
        T: (s) => s,
        hint: () => '',
        toast: () => {},
        askConfirm: () => true,
        $: (sel) => ({ '#page-content': box, '#bill-status-filter': filter }[sel] || null),
        filterRows: (id, rows) => calls.push(`filter ${id} ${rows} = ${filter.value}`),
        openModal: (title) => calls.push(`dialog: ${title}`),
        closeModal: () => { ctx.closes++; calls.push('close'); },
        closes: 0,
        modalCloseCount: () => ctx.closes,
        modalOpener: () => null,
        setModalOpener: () => {},
        focusFor: () => true,
        _byKeyboard: () => false,
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null, activeElement: null },
        App: {
            _navSeq: 1,
            _overtaken: (seq) => seq !== ctx.App._navSeq,
            _dialogUnder: under,
            // the list route of a document's address, as app.js has it
            pageUnder: (h) => (/^#\/bills\/\d+$/.test(h) ? '#/bills' : h),
            navigate: async (h) => { calls.push(`go to ${h}`); },
        },
        API: {
            get: async (url) => {
                if (url.startsWith('/bills/')) return { id: 7, vendor_id: 3, job_id: null, bill_number: 'D-2' };
                return [];
            },
            del: async (url) => { calls.push(`delete ${url}`); },
            post: async () => ({ id: 11 }),
            put: async () => ({ id: 11 }),
        },
        AmountProblem: { show() {} },
    };
    vm.createContext(ctx);
    vm.runInContext(read('bills.js') + '\nthis.BillsPage = BillsPage;', ctx);
    vm.runInContext(read('lien_papers.js') + '\nthis.LienPapers = LienPapers;', ctx);
    ctx.LienPapers._paperAfterSave = async () => {};
    ctx.BillsPage.render = async () => {
        calls.push('read the list');
        return '<new list>';
    };
    return { ...ctx, calls, box, filter };
}

const form = () => ({
    preventDefault() {},
    target: { elements: { vendor_id: { value: '3' }, waiver_type: { value: 'unconditional_progress' }, amount: { value: '100' } } },
});

test('a waiver deleted from a bill opened with View draws the list again in place', async () => {
    const { BillsPage, LienPapers, calls, box, location } = context();
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, [
        'delete /incoming-lien-waivers/5',
        'read the list',
        'dialog: Lien waivers for bill D-2',
    ]);
    assert.equal(box.innerHTML, '<new list>');
    // the address is the bill's still: nothing moved
    assert.equal(location.hash, '#/bills/7');
    assert.ok(!calls.some(c => c.startsWith('go to')));
    // and again: the dialog drawn again still tells the page
    calls.length = 0;
    await LienPapers.deleteWaiver(6);
    assert.deepEqual(calls.slice(0, 2), ['delete /incoming-lien-waivers/6', 'read the list']);
});

test('a waiver recorded from a bill does the same', async () => {
    const { BillsPage, LienPapers, calls, box } = context();
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers.saveWaiver(form(), null);
    assert.deepEqual(calls, ['read the list', 'dialog: Lien waivers for bill D-2']);
    assert.equal(box.innerHTML, '<new list>');
});

test('a bill opened by its own address has the list under it too', async () => {
    // App.withDocument drew the list and left no "opened over" behind
    const { BillsPage, calls, box } = context({ under: null });
    await BillsPage.listBehind();
    assert.deepEqual(calls, ['read the list']);
    assert.equal(box.innerHTML, '<new list>');
});

test('the list at its own address is drawn again as well', async () => {
    const { BillsPage, box } = context({ hash: '#/bills', under: null });
    await BillsPage.listBehind();
    assert.equal(box.innerHTML, '<new list>');
});

test('Cancel draws nothing again but the dialog', async () => {
    const { BillsPage, LienPapers, calls, box } = context();
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers._return();
    assert.deepEqual(calls, ['dialog: Lien waivers for bill D-2']);
    assert.equal(box.innerHTML, '<old list>');
});

test('a bill opened over another page leaves that page alone', async () => {
    // a register line: the bill's address on the bar, the register under it
    const { BillsPage, LienPapers, calls, box } = context({ under: '#/registers/12' });
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, ['delete /incoming-lien-waivers/5', 'dialog: Lien waivers for bill D-2']);
    assert.equal(box.innerHTML, '<old list>');
});

test('the list is drawn again whole, its filter left to the shared list', async () => {
    const { BillsPage, calls, box } = context();
    await BillsPage.listBehind();
    assert.deepEqual(calls, ['read the list']);
    assert.equal(box.innerHTML, '<new list>');
    // no hand-made filter pass over hidden rows: the kept list state does it
    assert.ok(!read('bills.js').includes('_allShown'));
});

test('a list that cannot be read stays as it was', async () => {
    const { BillsPage, box } = context();
    BillsPage.render = async () => { throw new Error('offline'); };
    await BillsPage.listBehind();
    assert.equal(box.innerHTML, '<old list>');
});

test('a hold placed or released from the bill draws the list again, then the bill', async () => {
    const src = read('bills.js');
    const after = src.slice(src.indexOf('async afterHold(id, turn) {'), src.indexOf('async afterHold(id, turn) {') + 200);
    assert.match(after, /await BillsPage\.listBehind\(\);\s+if \(turn !== undefined && modalCloseCount\(\) !== turn\) return;\s+await BillsPage\.view\(id\);/);
});

// 2.33.1 (P16-3): Close while the list behind is read. Close puts the
// list's own address on the bar; that is not a move to another page.
test('a dialog closed while the list is read: the list is drawn, the dialog stays closed', async () => {
    const ctx = context();
    const { BillsPage, LienPapers, calls, box } = ctx;
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    const render = BillsPage.render;
    BillsPage.render = async () => {
        // Close, as App.dialogClosed leaves it
        ctx.closeModal();
        ctx.location.hash = '#/bills';
        return render();
    };
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, ['delete /incoming-lien-waivers/5', 'close', 'read the list']);
    assert.equal(box.innerHTML, '<new list>');
});

test('a move to another page while the list is read draws nothing over it', async () => {
    const ctx = context();
    const { BillsPage, box } = ctx;
    const render = BillsPage.render;
    BillsPage.render = async () => { ctx.App._navSeq++; ctx.location.hash = '#/invoices'; return render(); };
    await BillsPage.listBehind();
    assert.equal(box.innerHTML, '<old list>');
});

test('a hold saved after the dialog was closed does not open the bill again', async () => {
    const ctx = context();
    const { BillsPage, calls } = ctx;
    const turn = ctx.modalCloseCount();
    ctx.closeModal();
    calls.length = 0;
    await BillsPage.afterHold(7, turn);
    assert.deepEqual(calls, ['read the list']);
});

test("a vendor's own list of waivers has no page to tell", async () => {
    const { LienPapers, calls, box } = context({ hash: '#/vendors', under: null });
    await LienPapers.openWaivers({ vendor_id: 3 }, 'Lien waivers from a vendor', null);
    calls.length = 0;
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, ['delete /incoming-lien-waivers/5', 'dialog: Lien waivers from a vendor']);
    assert.equal(box.innerHTML, '<old list>');
});

// The Record waiver form's Bill box (round 16): the vendor's bills are read
// after the form is shown, and a Save pressed before they came in recorded
// the waiver with no bill.
test('the form opened from a bill has that bill in its Bill box from the start', () => {
    const src = read('lien_papers.js');
    assert.match(src, /const billPick = String\(cur\.bill_id \|\| preset\.bill_id \|\| ''\);/);
    assert.match(src, /<select id="lw-bill" name="bill_id" data-no-search><option value="">None<\/option>\$\{billOpt\}<\/select>/);
});

test('bills that cannot be read leave the Bill box as it is', async () => {
    const { LienPapers, document } = context();
    const sel = { innerHTML: '<option value="7" selected>D-2</option>' };
    document.getElementById = (id) => (id === 'lw-bill' ? sel : null);
    LienPapers._billPick = '7';
    // fetchAllPages is not defined in the stand-in: the read fails
    await LienPapers.loadBills(3);
    assert.equal(sel.innerHTML, '<option value="7" selected>D-2</option>');
});
