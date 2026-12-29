// What the update from an older version corrected (#1843): Books Check links
// its two rows to the whole list, the list says what each figure said and
// says now, and the app tells an administrator once.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');
const escapeHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');

const DONE = { version: '2.34.0', at: '2026-12-27T10:00:00+00:00', changed: 3, paid_with_nothing_behind: 1, notice: true };
const change = (id, number, was, now) => ({
    id, type: 'invoice', type_label: 'Invoice', document_id: id, number, date: '2026-03-01',
    figures: [{ field: 'balance_due', label: 'Balance due', was, now }],
});

function reports(done) {
    const asked = [];
    const opened = [];
    const lists = [];
    const context = {
        console, JSON, URLSearchParams, Date, Promise,
        window: {},
        document: { querySelector: () => null, querySelectorAll: () => [] },
        escapeHtml, formatDate: (s) => s, formatCurrency: (v) => `$${v}`, T: (s) => s,
        Terms: { text: (s) => s, isConstruction: () => false },
        App: { navigate: () => {} },
        API: { get: async (url) => { asked.push(url); return done; } },
        listSource: async (url) => {
            asked.push(url);
            return { rows: url.endsWith('=true') ? [change(1, '1001', '$0.00', '$100.00')] : [change(2, '1002', '$9.00', '$<b>')] };
        },
        listViewHtml: (o) => { lists.push(o); return o.items.map(o.row).join(''); },
        openModal: (title, html) => opened.push({ title, html }),
        closeModal: () => {},
    };
    vm.createContext(context);
    vm.runInContext(read('reports.js') + '\nthis.ReportsPage = ReportsPage;', context);
    context.ReportsPage.setAddress = () => {};
    return { R: context.ReportsPage, asked, opened, lists };
}

test('the list: those stored as paid under their own heading, then the rest', async () => {
    const { R, asked, opened, lists } = reports(DONE);
    await R._view('books-check-update').open({});
    assert.deepEqual(asked, [
        '/reports/books-check/update',
        '/reports/books-check/update/changes?paid_with_nothing_behind=true',
        '/reports/books-check/update/changes?paid_with_nothing_behind=false',
    ]);
    const { html } = opened[0];
    const paid = html.indexOf('Stored as paid, with no payment on record (1)');
    assert.ok(paid > 0 && paid < html.indexOf('Other figures corrected (2)'));
    assert.ok(html.includes('Balance due: $0.00') && html.includes('Balance due: $100.00'));
    assert.ok(html.includes('Invoice 1001') && html.includes('#/invoices/1'));
    assert.ok(html.includes('$&lt;b>') && !html.includes('$<b>'));
    assert.ok(html.includes('data-back-to="books-check"'));
    assert.ok(!html.includes('Adjust Quantity'), 'no item moved');
    // what the update did to the counts of items is said as the server says it (2.34.1)
    const items = reports({ ...DONE, items: 1, about_items: ['The update put back the count of 1 item & <b>.'] });
    await items.R.booksCheckUpdate();
    assert.ok(items.opened[0].html.includes('<p style="margin-bottom:6px;">The update put back the count of 1 item &amp; &lt;b>.</p>'));
    assert.ok(!items.opened[0].html.includes('Adjust Quantity'));
    assert.deepEqual(lists.map(l => l.id), ['books-update-unpaid', 'books-update-others']);
});

test('nothing moved: no lists are asked for', async () => {
    const { R, asked, opened } = reports({ version: null, changed: 0, paid_with_nothing_behind: 0, notice: false });
    await R.booksCheckUpdate();
    assert.equal(asked.length, 1);
    assert.ok(opened[0].html.includes('There is nothing to list'));
});

test('a record deleted since has no link', () => {
    const { R } = reports(DONE);
    const row = R.booksCheckUpdateRow({ ...change(5, '', '$1.00', '$2.00'), document_id: null, date: null });
    assert.ok(row.includes('Invoice') && !row.includes('<a '));
});

test('Books Check links the update rows, and no other, to the whole list', () => {
    const { R } = reports(DONE);
    const row = (key) => ({ key, name: key, status: 'pass', ok: true, subledger_label: '', control_label: '', difference: 0, sentence: '', documents: [], more_documents: 0 });
    const html = R.booksCheckBody({ as_of: '2026-12-27', differences: 0, summary: '', rows: [row('ar_aging'), row('update_corrected')] });
    assert.equal(html.split('Open the whole list').length, 2);
    assert.ok(html.indexOf('data-check="update_corrected"') < html.indexOf('Open the whole list'));
});

function app(answer) {
    const posted = [];
    const shown = [];
    const at = {};
    const element = () => {
        const el = { listeners: {}, style: {}, setAttribute() {}, remove() { shown.splice(shown.indexOf(el), 1); } };
        el.addEventListener = (type, fn) => { el.listeners[type] = fn; };
        return el;
    };
    at['page-content'] = { parentElement: { insertBefore: (el) => { shown.push(el); at['books-update-dismiss'] = element(); at['books-update-open'] = element(); } } };
    const source = read('app.js');
    const body = source.slice(source.indexOf('    async showUpdateNotice() {'), source.indexOf('\n    },\n', source.indexOf('    async showUpdateNotice() {')) + 6);
    const context = {
        document: { getElementById: (id) => at[id] || null, createElement: element },
        API: { get: async () => answer, post: async (url) => { posted.push(url); } },
        escapeHtml, toast: () => {},
    };
    vm.createContext(context);
    vm.runInContext(`this.App = {${body}};`, context);
    return { App: context.App, posted, shown, at };
}

test('the notice says what moved, and either way out puts it away', async () => {
    for (const way of ['books-update-dismiss', 'books-update-open']) {
        const { App, posted, shown, at } = app(DONE);
        await App.showUpdateNotice();
        assert.equal(shown.length, 1);
        assert.ok(shown[0].innerHTML.includes('3 records') && shown[0].innerHTML.includes('1 of them stored as paid'));
        assert.ok(shown[0].innerHTML.includes('#/reports/books-check-update'));
        await at[way].listeners.click();
        assert.deepEqual(posted, ['/reports/books-check/update/seen']);
        assert.equal(shown.length, 0);
    }
});

test('no notice once read, or when nothing moved', async () => {
    const { App, shown } = app({ ...DONE, notice: false });
    await App.showUpdateNotice();
    assert.equal(shown.length, 0);
});
