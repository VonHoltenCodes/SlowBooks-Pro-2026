// Save As on a report (#1693): in the desktop app a report's toolbar offers
// it, and the PDF or CSV goes to the bridge with save_as set. Save PDF and
// Save CSV call the bridge exactly as before, a dismissed dialog says
// nothing, and a browser has no such button.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const source = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

function load({ type = 'application/pdf', name = 'TrialBalance.pdf', answer, desktop = true } = {}) {
    const calls = [], said = [];
    const bridge = (method) => async (...args) => { calls.push([method, ...args]); return answer; };
    const listen = () => {};
    const window = {
        open() {}, addEventListener: listen,
        location: { href: 'http://127.0.0.1:3001/', origin: 'http://127.0.0.1:3001' },
    };
    if (desktop) {
        window.pywebview = { api: {
            open_document_pdf: bridge('pdf'), save_document_file: bridge('file'), reveal_path() {},
        } };
    }
    const bytes = new TextEncoder().encode('data').buffer;
    const context = {
        window, URL, URLSearchParams, Uint8Array, btoa, console, JSON, Date,
        navigator: { userAgent: desktop ? 'WebView2' : 'Firefox' },
        document: {
            addEventListener: listen, documentElement: { style: {} },
            querySelector: () => null, querySelectorAll: () => [],
        },
        localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
        setTimeout() {},
        toast: (message) => said.push(message),
        toastAction: (message) => said.push(message),
        fetch: async () => ({
            ok: true,
            headers: { get: (h) => (h === 'Content-Type' ? type : `inline; filename="${name}"`) },
            arrayBuffer: async () => bytes,
            blob: async () => ({ arrayBuffer: async () => bytes }),
        }),
        escapeHtml: (s) => String(s ?? ''),
        T: (s) => s,
        App: { settings: {} },
        API: {},
        // utils.js's menu button and item (#1647), as this page calls them
        rowMenuItem: (label, onclick) => `<button role="menuitem" onclick="${onclick}">${label}</button>`,
        rowMore: (items, label) => `<menu aria-label="${label}">${items.join('')}</menu>`,
    };
    vm.createContext(context);
    vm.runInContext(source('desktop_shim.js'), context);
    vm.runInContext(source('reports.js') + '\nthis.ReportsPage = ReportsPage;', context);
    return { calls, said, window, R: context.ReportsPage };
}

const saved = { success: true, path: 'C:\\Clients\\Smith\\TB.pdf' };
const b64 = Buffer.from('data').toString('base64');

test('a PDF and a CSV go to the bridge with save_as, and the message says where', async () => {
    const pdf = load({ answer: saved });
    await pdf.window.SlowbooksDesktop.saveAs('/api/reports/trial-balance/pdf?as_of_date=2026-12-31');
    assert.deepEqual(pdf.calls, [['pdf', 'TrialBalance.pdf', b64, '', true]]);
    assert.deepEqual(pdf.said, ['Saved to C:\\Clients\\Smith\\TB.pdf']);

    const csv = load({ answer: saved, type: 'text/csv', name: 'trial-balance.csv' });
    await csv.window.SlowbooksDesktop.saveAs('/api/reports/trial-balance/csv?as_of_date=2026-12-31');
    assert.deepEqual(csv.calls, [['file', 'trial-balance.csv', b64, '', true]]);
});

test('Save PDF and Save CSV call the bridge as before', async () => {
    const pdf = load({ answer: saved });
    pdf.window.open('/api/reports/trial-balance/pdf?x=1', '_blank');
    await new Promise(setImmediate);
    assert.deepEqual(pdf.calls, [['pdf', 'TrialBalance.pdf', b64]]);

    const csv = load({ answer: saved, type: 'text/csv', name: 'trial-balance.csv' });
    csv.window.open('/api/reports/trial-balance/csv?x=1', '_blank');
    await new Promise(setImmediate);
    assert.deepEqual(csv.calls, [['file', 'trial-balance.csv', b64]]);
});

test('a dismissed dialog says nothing; a refused write says why', async () => {
    for (const [type, kind] of [['application/pdf', 'pdf'], ['text/csv', 'csv']]) {
        const gone = load({ type, answer: { success: false, cancelled: true } });
        await gone.window.SlowbooksDesktop.saveAs(`/api/reports/trial-balance/${kind}?x=1`);
        assert.equal(gone.calls.length, 1);
        assert.deepEqual(gone.said, []);
        const refused = load({ type, answer: { success: false, error: 'the file is open' } });
        await refused.window.SlowbooksDesktop.saveAs(`/api/reports/trial-balance/${kind}?x=1`);
        assert.match(refused.said[0], /the file is open/);
    }
});

test('the button is the desktop app\'s only, with the kinds the report has', () => {
    const { R } = load();
    const both = R._exportButtons('trial-balance', 'as_of_date=2026-12-31');
    assert.match(both, /<menu aria-label="Save As">/);
    for (const kind of ['pdf', 'csv']) {
        assert.ok(both.includes(`saveAs('/api/reports/trial-balance/${kind}?as_of_date=2026-12-31')`), kind);
    }
    const one = R._exportButtons('books-check', 'as_of=2026-12-31', ['csv']);
    assert.ok(one.includes("saveAs('/api/reports/books-check/csv?as_of=2026-12-31')"));
    assert.ok(!one.includes('<menu') && !one.includes('/pdf?'));
    assert.doesNotMatch(load({ desktop: false }).R._exportButtons('trial-balance', 'x=1'), /Save As/);
});
