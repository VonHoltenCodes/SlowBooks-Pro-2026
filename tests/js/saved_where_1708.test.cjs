// The notice after Save PDF: the full place and Show in folder, and, when
// the launcher says the folder is synced, one sentence about it (#1708).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ORIGIN = 'http://127.0.0.1:3001';
const FILE = 'C:\\Users\\pat\\Documents\\SlowBooks Pro\\Documents\\Invoice_1002.pdf';

async function save(result) {
    const notices = [];
    const revealed = [];
    const bytes = Buffer.from('%PDF-1.7');
    const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length);
    const headers = { 'content-type': 'application/pdf', 'content-disposition': 'inline; filename=Invoice_1002.pdf' };
    const win = {
        location: { href: ORIGIN + '/#/', origin: ORIGIN }, open: () => null, addEventListener() {},
        pywebview: { api: {
            open_document_pdf: async () => result,
            save_document_file: async () => result,
            reveal_path: async (p) => { revealed.push(p); },
        } },
    };
    const ctx = {
        console, URL, Promise, Uint8Array, String, btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
        window: win, navigator: { userAgent: 'node' }, setTimeout: () => 0,
        document: { addEventListener() {} },
        fetch: async () => ({ ok: true, status: 200, headers: { get: (k) => headers[k.toLowerCase()] || null }, arrayBuffer: async () => buffer }),
        toast() {}, toastAction: (message, label, act, ms) => { notices.push([message, label, ms]); act(); },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/desktop_shim.js'), 'utf8'), ctx);
    win.open('/api/invoices/2/pdf', '_blank');
    await new Promise((r) => setTimeout(r, 20));
    await win.SlowbooksDesktop.saveFile({ arrayBuffer: async () => buffer }, 'customers.csv');
    return { notices, revealed };
}

test('a synced folder is said after the full place', async () => {
    const { notices, revealed } = await save({ success: true, path: FILE, synced_by: 'OneDrive' });
    const said = [`Saved to ${FILE}. This folder is synced to the cloud by OneDrive.`, 'Show in folder', 20000];
    assert.deepEqual(notices, [said, said]);  // a PDF, and an exported file
    assert.deepEqual(revealed, [FILE, FILE]);
});

test('a folder that is not synced: the full place and nothing more', async () => {
    const { notices } = await save({ success: true, path: FILE });
    assert.deepEqual(notices[0], [`Saved to ${FILE}`, 'Show in folder', 10000]);
});

test("the launcher's note still takes the place of the path", async () => {
    const { notices } = await save({ success: true, path: FILE, note: 'Saved somewhere else instead.' });
    assert.deepEqual(notices[0], ['Saved somewhere else instead.', 'Show in folder', 20000]);
});
