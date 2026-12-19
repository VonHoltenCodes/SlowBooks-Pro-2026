// Round 15: the Bills list behind a bill's Lien waivers dialog.
//
// A waiver deleted (or recorded) from that dialog can put another bill of
// the Sub on hold, or free it. The list behind the dialog kept its old ON
// HOLD marks after Close, and pressing Bills again did not draw it again.
// A waiver saved or deleted there now redraws the list before the dialog
// comes back; Cancel, and the dialog opened from a vendor, redraw nothing.
//
// Drives the real bills.js and lien_papers.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '../../app/static/js', f), 'utf8');

function context(hash = '#/bills') {
    const calls = [];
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
        confirm: () => true,
        openModal: (title) => calls.push(`dialog: ${title}`),
        closeModal: () => calls.push('close'),
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
        App: { navigate: async (h) => { calls.push(`draw ${h}`); } },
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
    return { ...ctx, calls };
}

const form = () => ({
    preventDefault() {},
    target: { elements: { vendor_id: { value: '3' }, waiver_type: { value: 'unconditional_progress' }, amount: { value: '100' } } },
});

test('a waiver deleted from a bill draws the Bills list again, then the dialog', async () => {
    const { BillsPage, LienPapers, calls } = context();
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, [
        'delete /incoming-lien-waivers/5',
        'draw #/bills',
        'dialog: Lien waivers for bill D-2',
    ]);
    // and again: the dialog drawn again still tells the page
    calls.length = 0;
    await LienPapers.deleteWaiver(6);
    assert.deepEqual(calls.slice(0, 2), ['delete /incoming-lien-waivers/6', 'draw #/bills']);
});

test('a waiver recorded from a bill does the same', async () => {
    const { BillsPage, LienPapers, calls } = context();
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers.saveWaiver(form(), null);
    assert.deepEqual(calls, ['draw #/bills', 'dialog: Lien waivers for bill D-2']);
});

test('Cancel draws nothing again but the dialog', async () => {
    const { BillsPage, LienPapers, calls } = context();
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers._return();
    assert.deepEqual(calls, ['dialog: Lien waivers for bill D-2']);
});

test('over another page the list is not gone to', async () => {
    const { BillsPage, LienPapers, calls } = context('#/vendors/3');
    await BillsPage.lienWaivers(7);
    calls.length = 0;
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, ['delete /incoming-lien-waivers/5', 'dialog: Lien waivers for bill D-2']);
});

test("a vendor's own list of waivers has no page to tell", async () => {
    const { LienPapers, calls } = context('#/vendors');
    await LienPapers.openWaivers({ vendor_id: 3 }, 'Lien waivers from a vendor', null);
    calls.length = 0;
    await LienPapers.deleteWaiver(5);
    assert.deepEqual(calls, ['delete /incoming-lien-waivers/5', 'dialog: Lien waivers from a vendor']);
});
