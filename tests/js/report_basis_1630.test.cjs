// A report's Basis box (#1630): two choices, Accrual and Cash, with the
// basis the report will use picked: the one chosen on the report (the
// address or the saved report carries it), else the company's own
// (App.settings.report_basis). Left untouched, the report sends no basis
// and keeps none, so it follows the company's choice if that changes; a
// pick is sent and kept. A report names its basis either way.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function loadReports(settings) {
    const context = {
        console, JSON, URLSearchParams, Date,
        window: {},
        $: () => null,
        document: { querySelector: () => null, querySelectorAll: () => [] },
        escapeHtml: (s) => String(s ?? ''),
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        App: { settings },
        API: { get: async () => ({}) },
    };
    vm.createContext(context);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/reports.js'), 'utf8');
    vm.runInContext(src + '\nthis.ReportsPage = ReportsPage;', context);
    return { R: context.ReportsPage, context };
}

const choices = (html) => [...html.matchAll(/<option value="([^"]*)"/g)].map(m => m[1]);
const picked = (html) => [...html.matchAll(/<option value="([^"]*)"\s*selected/g)].map(m => m[1]);

test('the box has two choices, Accrual and Cash, and no "Company default"', () => {
    const { R } = loadReports({ report_basis: 'accrual' });
    const html = R._basisSelect('report-basis-select', '', "ReportsPage.setParam('basis', this.value)", true);
    assert.deepEqual(choices(html), ['accrual', 'cash']);
    assert.doesNotMatch(html, /Company default/i);
    assert.match(html, />Accrual</);
    assert.match(html, />Cash</);
});

test('untouched, the box picks the company\'s basis', () => {
    for (const [settings, want] of [
        [{ report_basis: 'cash' }, 'cash'],
        [{ report_basis: 'accrual' }, 'accrual'],
        [{}, 'accrual'],           // never set: the accrual default
        [null, 'accrual'],         // settings not read yet
    ]) {
        const { R } = loadReports(settings);
        for (const id of ['report-basis-select', 'drill-basis', 'gl-basis']) {
            assert.deepEqual(picked(R._basisSelect(id, '', 'x()')), [want], `${JSON.stringify(settings)} ${id}`);
        }
        // a toolbar with no basis given sends none and keeps none
        const opts = R._basisOpts({});
        assert.deepEqual({ ...opts.params }, {});
        assert.deepEqual(picked(opts.toolbar), [want]);
        assert.equal(R._basisQs(opts.params), '');
    }
});

test('a basis the address or saved report carries is the one picked, whatever the company\'s', () => {
    const { R } = loadReports({ report_basis: 'cash' });
    const opts = R._basisOpts({ basis: 'accrual' });
    assert.deepEqual({ ...opts.params }, { basis: 'accrual' });
    assert.deepEqual(picked(opts.toolbar), ['accrual']);
    assert.equal(R._basisQs(opts.params), '&basis=accrual');
    assert.deepEqual(picked(R._basisSelect('drill-basis', 'accrual', 'x()')), ['accrual']);
    const { R: R2 } = loadReports({ report_basis: 'accrual' });
    assert.deepEqual(picked(R2._basisOpts({ basis: 'cash' }).toolbar), ['cash']);
    // anything else in the address is no choice at all
    assert.deepEqual({ ...R2._basisOpts({ basis: 'modified' }).params }, {});
});

test('a pick is sent and kept on the report', () => {
    const { R } = loadReports({ report_basis: 'accrual' });
    let drawn = 0;
    R._live = { params: {}, render: () => { drawn += 1; } };
    R.setParam('basis', 'accrual');   // the company's own, picked on purpose
    assert.equal(R._live.params.basis, 'accrual');
    assert.equal(R._basisQs(R._live.params), '&basis=accrual');
    R.setParam('basis', 'cash');
    assert.equal(R._live.params.basis, 'cash');
    assert.equal(drawn, 2);
    // the General Ledger keeps its own
    R.glBasis('cash');
    assert.equal(R._gl.basis, 'cash');
});

test('the box follows a change of the company\'s basis on its next draw', () => {
    const { R, context } = loadReports({ report_basis: 'accrual' });
    assert.deepEqual(picked(R._basisOpts({}).toolbar), ['accrual']);
    context.App.settings = { report_basis: 'cash' };
    assert.deepEqual(picked(R._basisOpts({}).toolbar), ['cash']);
});

test('a report names its basis, the accrual one too', () => {
    const { R } = loadReports({});
    assert.equal(R._basisWords({ basis: 'cash' }), ' &middot; cash basis');
    assert.equal(R._basisWords({ basis: 'accrual' }), ' &middot; accrual basis');
    assert.equal(R._basisWords({ basis: 'accrual' }, ', '), ', accrual basis');
    assert.equal(R._basisName({ basis: 'cash' }), 'cash basis');
    // a report with no basis says nothing
    for (const data of [{}, null, undefined, { basis: 'ledger' }]) {
        assert.equal(R._basisWords(data), '');
        assert.equal(R._basisName(data), '');
    }
});
