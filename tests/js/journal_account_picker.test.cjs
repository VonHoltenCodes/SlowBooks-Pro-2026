// The journal entry's account picker names each account by its path and
// leaves inactive accounts out. A QuickBooks import names a sub-account by
// its leaf, so a chart with "Insurance" under several parents offered a
// row of identical "Insurance" options, retired ones among them, and
// nothing said which was which. A line that already uses an inactive
// account (an edit, a memorized entry) still shows it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../../app/static/js', file), 'utf8');

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[character]);

function page(accounts) {
    const context = {
        window: {},
        document: { addEventListener: () => {} },
        escapeHtml,
        // utils.js's, with account numbers on
        accountLabel: (a, name = null) => escapeHtml(
            (a.account_number ? `${a.account_number} - ` : '') + (name !== null ? name : a.name)),
    };
    vm.createContext(context);
    vm.runInContext(read('app.js') + '\nthis.App = App;', context);
    vm.runInContext(read('journal.js') + '\nthis.JournalPage = JournalPage;', context);
    context.JournalPage._accounts = accounts;
    return context.JournalPage;
}

const acct = (id, name, parent_id = null, extra = {}) => ({
    id, name, parent_id, account_number: null, account_type: 'expense', is_active: true, ...extra,
});

// the API's order: by number, then name
const CHART = [
    acct(1, 'Accounts Payable', null, { account_number: '2000', account_type: 'liability' }),
    acct(2, 'Insurance', 1, { account_type: 'liability', is_active: false }),
    acct(3, 'Insurance'),
    acct(4, 'Rental One'),
    acct(5, 'Insurance', 4),
    acct(6, 'Old Rentals', null, { is_active: false }),
    acct(7, 'Insurance', 6, { is_active: false }),
];

const options = html => [...html.matchAll(/<option value="(\d+)">([^<]*)<\/option>/g)]
    .map(([, id, label]) => [Number(id), label]);

test('each account is named by its path, in tree order', () => {
    assert.deepEqual(options(page(CHART)._accountOptions()), [
        [1, '2000 - Accounts Payable'],
        [3, 'Insurance'],
        [4, 'Rental One'],
        [5, 'Rental One: Insurance'],
    ]);
});

test('inactive accounts are left out, a sub-account of an inactive parent too', () => {
    const ids = options(page(CHART)._accountOptions()).map(([id]) => id);
    for (const gone of [2, 6, 7]) assert.ok(!ids.includes(gone), `account ${gone} offered`);
});

// a <select> as fillLine uses it: setting its value chooses the option,
// and its title is an attribute
// &amp; last, so "&amp;lt;" reads "&lt;" and is not unescaped twice
const decode = text => text.replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
function row(html) {
    const option = ([id, label]) => ({ value: String(id), label, text: decode(label) });
    const select = {
        options: [{ value: '', label: '--', text: '--' }, ...options(html).map(option)],
        selectedIndex: 0,
        get value() { return this.options[this.selectedIndex]?.value ?? ''; },
        set value(v) { this.selectedIndex = this.options.findIndex(o => o.value === String(v)); },
        attrs: {},
        get title() { return this.attrs.title ?? ''; },
        set title(v) { this.attrs.title = String(v); },
        insertAdjacentHTML(_where, more) {
            for (const o of options(more)) select.options.push(option(o));
        },
    };
    const inputs = {};
    return {
        select,
        querySelector: sel => (sel === '.je-account' ? select
            : ['.je-desc', '.je-debit', '.je-credit'].includes(sel) ? (inputs[sel] = inputs[sel] || { value: '' }) : null),
    };
}

test('a line that uses an inactive account still shows it, named and marked', () => {
    const journal = page(CHART);
    const r = row(journal._accountOptions());
    journal.fillLine(r, { account_id: 2, debit: 20.98, credit: 0 });
    const added = r.select.options.find(o => o.value === '2');
    assert.equal(added.label, 'Accounts Payable: Insurance (inactive)');
    assert.equal(r.select.value, '2');
});

test('a line on an active account adds nothing', () => {
    const journal = page(CHART);
    const r = row(journal._accountOptions());
    const before = r.select.options.length;
    journal.fillLine(r, { account_id: 5, debit: 0, credit: 10 });
    assert.equal(r.select.options.length, before);
});

test('the form and an added line both use the same list', () => {
    const src = read('journal.js');
    assert.equal((src.match(/JournalPage\._accountOptions\(\)/g) || []).length, 2);
    assert.doesNotMatch(src, /_accounts\.map\(a =>/);
    assert.doesNotMatch(src, /accounts\.map\(a =>\s*`<option/);
});

// #1502: with Job and Class columns the closed Account box was about 112px
// in the 700px dialog, "Rental One: Ins…", the "(inactive)" mark cut off
// and no tooltip. The chosen account's whole name is the box's tooltip,
// kept in step with the choice; the grid opens wide when it shows more
// than the four plain columns; and the entry's view names an account by
// its path, as the form's list does.

test('a filled line\'s Account box has the whole name as its tooltip, the mark included', () => {
    const journal = page(CHART);
    const r = row(journal._accountOptions());
    journal.fillLine(r, { account_id: 2, debit: 20.98, credit: 0 });
    assert.equal(r.select.title, 'Accounts Payable: Insurance (inactive)');
    const active = row(journal._accountOptions());
    journal.fillLine(active, { account_id: 5, debit: 0, credit: 10 });
    assert.equal(active.select.title, 'Rental One: Insurance');
});

test('the tooltip follows a new choice, and goes with no account chosen', () => {
    const journal = page(CHART);
    const r = row(journal._accountOptions());
    journal.fillLine(r, { account_id: 5, debit: 0, credit: 10 });
    r.select.value = '1';
    journal.titleAccount(r.select);
    assert.equal(r.select.title, '2000 - Accounts Payable');
    r.select.value = '';
    journal.titleAccount(r.select);
    assert.equal(r.select.title, '', 'a blank choice keeps a tooltip');
});

test('every line\'s Account box retitles itself on a change, the form\'s first rows and an added line alike', () => {
    const selects = read('journal.js').match(/<select class="je-account"[^>]*>/g) || [];
    assert.equal(selects.length, 3);
    for (const tag of selects) assert.match(tag, /onchange="JournalPage\.titleAccount\(this\)"/);
});

// JournalPage.wideLines() with the line columns the company shows
function wide({ jobs = [], classes = false, nonprofit = false, costCodes = false, costTypes = false, classesOff = false } = {}) {
    const context = {
        window: {},
        document: { addEventListener: () => {} },
        escapeHtml,
        T: word => word,
        // utils.js's heads, as the company's columns draw them
        // (with Classes turned off, #1648, the Class heading stays in the row, hidden)
        Nonprofit: { headHtml: () => (classesOff ? '<th scope="col" hidden></th>' : classes || nonprofit ? '<th scope="col">Class</th>' : '') + (nonprofit ? '<th scope="col">Function</th>' : '') },
        CostCodes: { headHtml: () => (costCodes ? '<th scope="col">Cost Code</th>' : '') },
        CostTypes: { headHtml: () => (costTypes ? '<th scope="col">Cost Type</th>' : '') },
    };
    vm.createContext(context);
    vm.runInContext(read('app.js') + '\nthis.App = App;', context);
    vm.runInContext(read('journal.js') + '\nthis.JournalPage = JournalPage;', context);
    context.JournalPage._jobs = jobs;
    return context.JournalPage.wideLines();
}

test('the line grid opens wide when it shows a column beyond the plain four', () => {
    assert.equal(wide({}), false);
    assert.equal(wide({ jobs: [{ id: 1, name: 'Kitchen' }] }), true);
    assert.equal(wide({ classes: true }), true);
    assert.equal(wide({ jobs: [{ id: 1, name: 'Kitchen' }], classes: true }), true);
    assert.equal(wide({ nonprofit: true }), true);
    assert.equal(wide({ costCodes: true }), true);
    // a Class heading that is not drawn is not a column beyond the four
    assert.equal(wide({ classesOff: true }), false);
    assert.equal(wide({ classesOff: true, costTypes: true }), true);
});

test('the journal entry form and the memorized journal entry form both ask for the wide dialog', () => {
    const journal = read('journal.js');
    assert.match(journal, /\{ wide: JournalPage\.wideLines\(\), onClose: \(\) => PendingFiles\.discard\(\) \}/);
    const memorized = read('memorized.js');
    const form = memorized.slice(memorized.indexOf('async showJournalForm('), memorized.indexOf('async saveJournal('));
    assert.match(form, /\{ wide: JournalPage\.wideLines\(\) \}/);
    // both grids carry the class the stylesheet's Account share is set on
    assert.match(journal, /class="line-items-table je-lines-table"/);
    assert.match(form, /class="line-items-table je-lines-table"/);
    const css = fs.readFileSync(path.join(__dirname, '../../app/static/css/style.css'), 'utf8');
    assert.match(css, /\.modal--wide \.je-lines-table th:first-child \{ width: 30%; \}/);
    assert.match(css, /\.modal--wide \.je-lines-table \.cbx--je-account \{ min-width: 240px; \}/);
});

test('the type-ahead box takes a tooltip set on its select after it was made', () => {
    const context = { console, escapeHtml };
    vm.createContext(context);
    vm.runInContext(read('combobox.js') + '\nthis.ComboBox = ComboBox;', context);
    const attrs = {};
    const box = {
        attrs: {},
        setAttribute(n, v) { this.attrs[n] = String(v); },
        removeAttribute(n) { delete this.attrs[n]; },
    };
    const sel = { getAttribute: n => (n in attrs ? attrs[n] : null) };
    const proto = context.ComboBox.prototype;
    // nothing chosen: with the select's tooltip gone the box has none
    // (with a choice it would be the chosen name, round 14 NEW-309)
    const cbx = { sel, box, sync() {}, _mirrorHidden() { throw new Error('not a hide'); }, _mirrorTitle: proto._mirrorTitle,
        _chosenText: () => '' };
    attrs.title = 'Rental One: Insurance (inactive)';
    proto._changed.call(cbx, [{ type: 'attributes', target: sel, attributeName: 'title' }]);
    assert.equal(box.attrs.title, 'Rental One: Insurance (inactive)');
    delete attrs.title;
    proto._changed.call(cbx, [{ type: 'attributes', target: sel, attributeName: 'title' }]);
    assert.ok(!('title' in box.attrs));
    // and the observer is told to watch it
    assert.match(read('combobox.js'), /attributeFilter: \[[^\]]*'title'[^\]]*\]/);
});

test('the entry\'s view names each account by its path, as the form\'s list does', () => {
    const src = read('journal.js');
    const view = src.slice(src.indexOf('async view(id)'), src.indexOf('openModal(`Journal Entry #'));
    assert.match(view, /accountLabel\(l, l\.account_path \|\| l\.account_name\)/);
});
