// A report on the cash basis that is still working after a moment says why
// (#1843): the cash basis is worked out from the accrual entries, and on a
// very large company the first report after a change takes a few seconds.
// A report that answers at once, and one on the accrual basis, say nothing.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load({ pick = null, company = 'accrual', loading = true } = {}) {
    const timers = [];
    const els = {
        'report-loading': loading ? { textContent: 'Loading report...' } : null,
        'report-refreshed': { textContent: '' },
    };
    const context = {
        console, JSON, URLSearchParams, Date, parseInt,
        setTimeout: (fn, ms) => { timers.push({ fn, ms, live: true }); return timers.length; },
        clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].live = false; },
        window: {}, location: { hash: '#/' },
        document: {
            querySelector: (sel) => (/report-basis-select/.test(sel) && pick !== null ? { value: pick } : null),
            querySelectorAll: () => [], addEventListener() {},
            getElementById: (id) => els[id] || null,
        },
        escapeHtml: (s) => String(s ?? ''), formatCurrency: (v) => String(v), formatDate: (s) => s || '',
        T: (s) => s, Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        App: { settings: { report_basis: company }, isAdmin: () => false, navigate() {} },
        API: {}, $: () => null, $$: () => [], openModal() {}, closeModal() {}, toast() {},
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'reports.js'), 'utf8') + '\nthis.ReportsPage = ReportsPage;', context);
    const fire = () => timers.filter((t) => t.live).forEach((t) => t.fn());
    return { R: context.ReportsPage, els, timers, fire };
}

test('a report with no Basis choice has no cash reading and says nothing', () => {
    const { R, timers } = load({ pick: null, company: 'cash' });
    assert.equal(R._onCash(), false);
    R._cashNotice()();
    assert.equal(timers.length, 0);
});

test('the basis is the report\'s own choice, or the company\'s when none is chosen', () => {
    assert.equal(load({ pick: 'cash' }).R._onCash(), true);
    assert.equal(load({ pick: 'accrual', company: 'cash' }).R._onCash(), false);
    assert.equal(load({ pick: '', company: 'cash' }).R._onCash(), true);
    assert.equal(load({ pick: '', company: 'accrual' }).R._onCash(), false);
});

test('a cash report that answers at once says nothing', () => {
    const { R, els, timers, fire } = load({ pick: 'cash' });
    const calm = R._cashNotice();
    assert.equal(timers.length, 1);
    assert.equal(timers[0].ms, 1500);
    calm();
    fire();
    assert.equal(els['report-loading'].textContent, 'Loading report...');
    assert.equal(els['report-refreshed'].textContent, '');
});

test('a cash report still working after a moment says why, in place of "Loading report..."', () => {
    const { R, els, fire } = load({ pick: 'cash' });
    R._cashNotice();
    fire();
    assert.equal(els['report-loading'].textContent, R._CASH_WORKING);
    assert.match(R._CASH_WORKING, /^Working out the cash basis\. /);
});

test('a refresh keeps the figures on screen and says it beside the buttons, then clears it', () => {
    const { R, els, fire } = load({ pick: 'cash', loading: false });
    const calm = R._cashNotice();
    fire();
    assert.equal(els['report-refreshed'].textContent, R._CASH_WORKING);
    calm();
    assert.equal(els['report-refreshed'].textContent, '');
});

test('the time a refresh finished is not wiped by calling the notice off', () => {
    const { R, els, fire } = load({ pick: 'cash', loading: false });
    const calm = R._cashNotice();
    fire();
    els['report-refreshed'].textContent = 'Refreshed 9:41 AM';
    calm();
    assert.equal(els['report-refreshed'].textContent, 'Refreshed 9:41 AM');
});
