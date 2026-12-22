// Local Taxes (#1691): the page's own logic: the list, the rates, the
// quarterly report and Make Bill, the employee's fields. The server side is
// tests/test_local_tax_1691.py. Every name, code and rate is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(STATIC, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load() {
    const ctx = {
        console, URLSearchParams, escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-08-06',
        hint: text => `<span class="hint">${text}</span>`,
        hintList: () => '',
        rowAction: (label, onclick, { attrs = '', off = '' } = {}) => `<button ${attrs} onclick="${onclick}"${off ? ` data-unavailable title="${esc(off)}"` : ''}>${label}</button>`,
        listViewHtml: o => `<table>${o.items.map(o.row).join('')}</table>`,
        document: { getElementById: () => null },
    };
    vm.createContext(ctx);
    vm.runInContext(`${read('local_tax.js')};this.P = LocalTaxPage;`, ctx);
    return ctx.P;
}
const plain = x => JSON.parse(JSON.stringify(x));

const RATE = { id: 7, effective_date: '2026-01-01', resident_rate: 1.125, nonresident_rate: 1, lst_annual: 52 };
const PLACE = {
    id: 2, name: 'Work <Borough>', state: 'PA', code: '999902', is_active: true, current: RATE, rates: [RATE],
    collector_name: 'Test Tax Bureau', lst_collector_name: null, employee_count: 1,
    can_delete: false, cannot_delete_reason: 'It is on pay stubs',
};

test('a rate reads with two decimals, or all of them', () => {
    const P = load();
    assert.deepEqual([1, 1.25, 0, 3.7625, null].map(P.rateWords), ['1.00%', '1.25%', '0.00%', '3.7625%', '0.00%']);
});

test('the report opens on the quarter whose return is due', () => {
    const P = load();
    assert.deepEqual(plain(P.lastQuarter('2026-08-06')), { year: 2026, quarter: 2 });
    assert.deepEqual(plain(P.lastQuarter('2027-02-01')), { year: 2026, quarter: 4 });
});

test('a jurisdiction row escapes its name and grays a Delete it cannot do', () => {
    const html = load().rowHtml(PLACE);
    assert.match(html, /Work &lt;Borough&gt;/);
    assert.doesNotMatch(html, /<Borough>/);
    assert.match(html, /1\.125%/);
    assert.match(html, /\$52\.00/);
    assert.match(html, /data-unavailable title="It is on pay stubs">Delete/);
    assert.equal((html.match(/data-write/g) || []).length, 3);
});

test('the only rates cannot be deleted, and new ones start without a date', () => {
    const P = load();
    const html = P.ratesHtml(PLACE);
    assert.match(html, /data-unavailable[^>]*>Delete/);
    assert.match(html, /name="effective_date" type="date" required value=""/);
    assert.match(html, /name="resident_rate"[^>]*value="1\.125"/);
    assert.match(P.ratesHtml(PLACE, 7), /Change the rates from 2026-01-01/);
});

test('the form goes to the server as its schema takes it', () => {
    const P = load();
    const v = { name: 'A', state: 'PA', code: ' ', collector_vendor_id: '5', lst_collector_vendor_id: '', liability_account_id: '', w2_locality: '', notes: '', effective_date: '2026-01-01', resident_rate: '1.5', nonresident_rate: '', lst_annual: '' };
    const made = plain(P.payload(v, null));
    assert.deepEqual(made.rate, { effective_date: '2026-01-01', resident_rate: '1.5', nonresident_rate: '0', lst_annual: '0' });
    assert.equal(made.code, null);
    assert.equal(made.collector_vendor_id, 5);
    assert.ok(!('is_active' in made));
    const saved = plain(P.payload({ ...v, is_active: false }, 2));
    assert.equal(saved.is_active, false);
    assert.ok(!('rate' in saved));
});

test('the report asks for a quarter, or for the two dates', () => {
    const P = load();
    assert.equal(P.reportQuery({ year: 2026, quarter: 1, collector_id: '', start: '', end: '' }), 'year=2026&quarter=1');
    assert.equal(P.reportQuery({ year: 2026, quarter: 1, collector_id: '5', start: '2026-02-01', end: '2026-02-28' }, { full_ssn: true }),
        'start=2026-02-01&end=2026-02-28&collector_id=5&full_ssn=true');
});

const collector = billing => ({
    vendor_id: 5, name: 'Test Tax Bureau', how: '', total: 42, lst_tax: 2, billing,
    eit: {
        people: 1, wages: 2000, tax: 40,
        rows: [{ name: 'Avery Sample', ssn_masked: '•••-••-0000', resident_code: '999901', resident_name: 'Home Township', work_code: '999902', work_name: 'Work Borough', rate: 2, rate_basis: 'resident', wages: 2000, tax: 40 }],
        residents: [{ resident_code: '999901', resident_name: 'Home Township', people: 1, wages: 2000, tax: 40 }],
    },
    lst: [{ name: 'Work Borough', code: '999902', people: 1, tax: 2, rows: [{ name: 'Avery Sample', ssn_masked: '', pays: 1, exempt_pays: 0, wages: 2000, tax: 2 }] }],
});

test('the report shows each collector, both taxes and Make Bill for what is left', () => {
    const P = load();
    const rep = { period_words: 'Quarter 1, 2026', total: 42, collectors: [collector({ billed: 0, unbilled: 42, bills: [] })] };
    const html = P.reportHtml(rep);
    assert.match(html, /999901 Home Township/);
    assert.match(html, /2\.00% resident/);
    assert.match(html, /Local Services Tax: 999902 Work Borough/);
    assert.match(html, /<button data-write[^>]*>Make Bill for \$42\.00/);
    const done = P.collectorHtml(collector({ billed: 42, unbilled: 0, bills: [{ bill_id: 3, bill_number: 'LOCALTAX-2026Q1', amount: 42 }] }));
    assert.match(done, /Already billed: <a href="#\/bills\/3">LOCALTAX-2026Q1<\/a>/);
    assert.match(done, /data-unavailable title="Everything here is on a bill already"/);
    const none = P.collectorHtml({ ...collector({ billed: 0, unbilled: 42, bills: [] }), vendor_id: null });
    assert.match(none, /data-unavailable title="Choose the tax collector/);
    assert.match(P.reportHtml({ period_words: 'Quarter 2, 2026', total: 0, collectors: [] }), /No local tax was withheld/);
});

test('the employee keeps the one rate until jurisdictions are set up', () => {
    const P = load();
    const html = P.employeeFields({ local_tax_rate: 1.5 }, []);
    assert.match(html, /name="local_tax_rate"[^>]*value="1\.5"/);
    assert.doesNotMatch(html, /tax_jurisdiction_id/);
    const data = { local_tax_rate: 1.5 };
    P.takeEmployeeFields(data);
    assert.deepEqual(data, { local_tax_rate: 1.5 });
});

test('with jurisdictions chosen the form says the one rate is not used', () => {
    const P = load();
    const off = { ...PLACE, id: 3, name: 'Old Place', is_active: false };
    const html = P.employeeFields({ work_tax_jurisdiction_id: 2, lst_exempt: false }, [PLACE, off]);
    assert.match(html, /<option value="2" selected>Work &lt;Borough&gt;, PA, 999902/);
    assert.doesNotMatch(html, /Old Place/);
    assert.match(html, /Not used: this employee(&#39;|')s local tax comes from the jurisdictions/);
    assert.match(P.employeeFields({}, [PLACE]), /Used only while no jurisdiction is chosen/);
    // every control has its label
    for (const [, id] of html.matchAll(/<(?:input|select)[^>]* id="([^"]+)"/g)) assert.ok(html.includes(`for="${id}"`), id);
});

test('the exemption is saved with its reason, and dropped without it', () => {
    const P = load();
    const take = d => { P.takeEmployeeFields(d); return plain(d); };
    assert.deepEqual(take({ resident_tax_jurisdiction_id: '', work_tax_jurisdiction_id: '2', lst_exempt: 'on', lst_exempt_reason: 'withheld_elsewhere' }),
        { resident_tax_jurisdiction_id: null, work_tax_jurisdiction_id: 2, lst_exempt: true, lst_exempt_reason: 'withheld_elsewhere' });
    assert.deepEqual(take({ resident_tax_jurisdiction_id: '1', work_tax_jurisdiction_id: '' }),
        { resident_tax_jurisdiction_id: 1, work_tax_jurisdiction_id: null, lst_exempt: false, lst_exempt_reason: null });
});

test('a pay run says what was withheld and for whom, only when something was', () => {
    const P = load();
    assert.equal(P.runLinesHtml({ stubs: [{ employee_name: 'A', local_taxes: [] }] }), '');
    const html = P.runLinesHtml({ stubs: [{ employee_name: 'Avery Sample', local_taxes: [
        { kind: 'eit', amount: 40, rate: 2, rate_basis: 'resident', wages: 2000, jurisdiction_name: 'Work Borough' },
        { kind: 'lst', amount: 0, jurisdiction_name: 'Work Borough' }] }] });
    assert.match(html, /earned income tax \$40\.00, 2\.00% resident rate on \$2000\.00, owed to Work Borough/);
    assert.match(html, /no Local Services Tax for Work Borough \(exempt\)/);
});

test('the page is routed, in the sidebar, and an administrator page', () => {
    const app = read('app.js');
    assert.match(app, /'\/hr\/local-taxes':\s+\{ page: 'hr-local-tax'/);
    assert.match(app, /ADMIN_ONLY_PAGES: \[[^\]]*'hr-local-tax'/);
    const html = fs.readFileSync(path.join(__dirname, '../../index.html'), 'utf8');
    assert.match(html, /data-page="hr-local-tax"/);
    assert.match(html, /local_tax\.js/);
});
