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
    assert.deepEqual(made.rate, { effective_date: '2026-01-01', resident_rate: '1.5', nonresident_rate: '0', lst_annual: '0', lst_exempt_under: null });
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

// ---- the state's register --------------------------------------------------
// A line as /api/payroll/local-tax/register/search answers. Made up: no real
// municipality's figures.
const LINE = {
    state: 'PA', code: '999902', name: 'Work Borough', county: 'Sample', school_district: 'Sample Area S D',
    tax_collection_district: 'Sample Tcd', resident_rate: '1.5', nonresident_rate: '1',
    municipal_resident_rate: '1', school_district_rate: '0.5', lst_annual: '52', municipal_lst: '47',
    school_district_lst: '5', lst_exempt_under: '12000', lst_exempt_amounts_differ: true,
    municipal_lst_exempt_under: '12000', school_district_lst_exempt_under: '0',
    eit_collector: { name: 'Test <Tax> Bureau', address1: '1 Main St', address2: '', address3: '', city: 'Sampleton', state: 'PA', zip: '19999', web: '' },
    municipal_lst_collector: { name: 'Other Office', address1: '2 Side St', address2: '', address3: '', city: 'Sampleton', state: 'PA', zip: '19999', web: '' },
    school_district_lst_collector: null,
    register: { title: 'EIT / PIT / LST Tax Register (Official)', publisher: 'A State Department', year: 2027, effective: '2027-01-01', retrieved: '2026-12-22' },
};

test('the Add form searches the register; an Edit form and its saved boxes do not', () => {
    const P = load();
    const box = P.registerFindHtml();
    assert.match(box, /<label for="lt-find">Find it in Pennsylvania's register/);
    // not one of the form's values: it has no name
    assert.doesNotMatch(box, /id="lt-find"[^>]*\sname=/);
    assert.match(box, /id="lt-find-results" role="status" aria-live="polite"/);
});

test('a line found fills the name, code, rates, the services tax and its exemption amount', () => {
    const P = load();
    assert.deepEqual(plain(P.registerValues(LINE, [LINE])), {
        name: 'Work Borough', state: 'PA', code: '999902', effective_date: '2027-01-01',
        resident_rate: '1.5', nonresident_rate: '1', lst_annual: '52', lst_exempt_under: '12000',
    });
    // no Local Services Tax there: the exemption box stays blank
    assert.equal(P.registerValues({ ...LINE, lst_exempt_under: null }).lst_exempt_under, '');
    // no exemption there is 0, not blank
    assert.equal(P.registerValues({ ...LINE, lst_exempt_under: '0' }).lst_exempt_under, '0');
});

test('a municipality in two school districts is saved under a name for each', () => {
    const P = load();
    const other = { ...LINE, code: '999903', school_district: 'Other S D' };
    assert.equal(P.registerName(LINE, [LINE, other]), 'Work Borough (Sample Area S D)');
    assert.equal(P.registerName(other, [LINE, other]), 'Work Borough (Other S D)');
    assert.equal(P.registerName(LINE, [LINE]), 'Work Borough');
});

test('what a search found is a button a line, escaped, or a sentence for nothing', () => {
    const P = load();
    const html = P.registerResultsHtml([{ ...LINE, name: 'A <b> Twp' }, LINE], 'work');
    assert.equal((html.match(/<button type="button"/g) || []).length, 2);
    assert.match(html, /A &lt;b&gt; Twp · Sample County · Sample Area S D · 999902/);
    assert.match(html, /onclick="LocalTaxPage\.useRegister\(1\)"/);
    assert.match(P.registerResultsHtml([], 'x<y'), /Nothing in the register matches “x&lt;y”\. Type the jurisdiction in below\./);
});

test('the note says where the figures came from, how they add up and who collects', () => {
    const P = load();
    const note = P.registerNoteHtml(LINE);
    assert.match(note, /Filled from EIT \/ PIT \/ LST Tax Register \(Official\) for 2027, published by A State Department: rates in effect 2027-01-01, read 2026-12-22\./);
    assert.match(note, /The resident rate, 1\.50%, is the municipality's 1\.00% and the school district's 0\.50%\./);
    assert.match(note, /The Local Services Tax, \$52\.00 a year, is the municipality's \$47\.00 and the school district's \$5\.00\./);
    assert.match(note, /a low-income exemption of \$12000\.00 for the municipality's part and \$0\.00 for the school district's\. SlowBooks Pro uses one amount for the whole tax: the municipality's\./);
    assert.match(note, /Earned income tax collector in the register: Test &lt;Tax&gt; Bureau, 1 Main St, Sampleton, PA 19999\./);
    assert.match(note, /Local Services Tax collector in the register: Other Office, 2 Side St, Sampleton, PA 19999\./);
    // one collector for both, no school district share, one exemption amount: none of those sentences
    const plainLine = { ...LINE, school_district_rate: '0', school_district_lst: '0', lst_exempt_amounts_differ: false, municipal_lst_collector: LINE.eit_collector };
    const short = P.registerNoteHtml(plainLine);
    assert.doesNotMatch(short, /school district|Local Services Tax collector/);
});

test('the rates carry the exemption amount, blank when not typed', () => {
    const P = load();
    assert.match(P.rateFieldsHtml({ lst_exempt_under: 15600 }), /name="lst_exempt_under" class="money" type="number" step="any" value="15600"/);
    assert.equal(P.ratePayload({ effective_date: '2027-01-01', lst_exempt_under: '' }).lst_exempt_under, null);
    assert.equal(P.ratePayload({ effective_date: '2027-01-01', lst_exempt_under: '0' }).lst_exempt_under, '0');
});

test('saved Pennsylvania rates can be filled from the register; another state has no button', () => {
    const P = load();
    assert.match(P.ratesHtml(PLACE), /data-state="PA" data-code="999902" onclick="LocalTaxPage\.fillRatesFromRegister\(this\.dataset\.state, this\.dataset\.code\)">Fill from Pennsylvania's register<\/button>/);
    assert.doesNotMatch(P.ratesHtml({ ...PLACE, state: 'OH', code: 'X1' }), /Fill from/);
    // changing saved rates keeps what was typed: no button
    assert.doesNotMatch(P.ratesHtml(PLACE, 7), /Fill from/);
});

test('the search box names the edition of the register it searches', () => {
    const P = load();
    assert.doesNotMatch(P.registerFindHtml(), /register: rates in effect/);
    P._registers = [{ state: 'PA', year: 2027, effective: '2027-01-01', retrieved: '2026-12-22' }];
    assert.equal(P.registerEditionWords('PA'), 'The 2027 register: rates in effect 2027-01-01, read 2026-12-22.');
    assert.equal(P.registerEditionWords('OH'), '');
    assert.match(P.registerFindHtml(), /The 2027 register: rates in effect 2027-01-01, read 2026-12-22\./);
});

// 2.33.2 gate, P1-7: a work location with no home chosen gets the work
// location's nonresident rate, and the form says so; and the work state's
// line stops asking for a local rate once a jurisdiction is chosen.
test('a work location with no home says which rate is withheld', () => {
    const P = load();
    assert.equal(P.whoNote('', ''), '');
    assert.equal(P.whoNote(2, 2), '');
    assert.equal(P.whoNote(2, ''), '');
    assert.match(P.whoNote('', 2), /work location's nonresident rate is withheld\. Choose Lives in/);
    const only = P.employeeFields({ work_tax_jurisdiction_id: 2 }, [PLACE]);
    assert.match(only, /<select id="emp-work-tax"[^>]*aria-describedby="emp-local-who"/);
    assert.match(only, /<small id="emp-local-who" role="status"[^>]*>No home is chosen/);
    const both = P.employeeFields({ work_tax_jurisdiction_id: 2, resident_tax_jurisdiction_id: 2 }, [PLACE]);
    assert.match(both, /<small id="emp-local-who" role="status"[^>]*><\/small>/);
});

test('choosing a jurisdiction refreshes the notes and the work state line', () => {
    const els = {
        'emp-resident-tax': { value: '' }, 'emp-work-tax': { value: '2' },
        'emp-local-note': { textContent: '' }, 'emp-local-who': { textContent: '' },
        'emp-lst-reason': { disabled: false }, 'emp-lst-exempt': { checked: false },
        'state-hint': { textContent: 'Testland: Flat 3% · needs a local rate' },
    };
    const ctx = {
        console, escapeHtml: esc, hint: t => t,
        document: { getElementById: id => els[id] || null, querySelector: () => ({ value: 'pa' }) },
    };
    vm.createContext(ctx);
    vm.runInContext(`${read('employees.js')};${read('local_tax.js')};this.P = LocalTaxPage;this.E = EmployeesPage;`, ctx);
    ctx.E._states = [{ code: 'PA', name: 'Testland', summary: 'Flat 3%', uses_local_rate: true, uses_rate_election: false },
        { code: 'IL', name: 'Otherland', summary: 'Flat 4%', uses_local_rate: false, uses_rate_election: false }];
    ctx.P.employeeChanged();
    assert.match(els['emp-local-note'].textContent, /Not used/);
    assert.match(els['emp-local-who'].textContent, /nonresident rate is withheld/);
    assert.equal(els['state-hint'].textContent, 'Testland: Flat 3% · local tax from the jurisdictions chosen');
    assert.equal(els['emp-lst-reason'].disabled, true);
    // both cleared: back to asking for a rate
    els['emp-work-tax'].value = '';
    ctx.P.employeeChanged();
    assert.equal(els['emp-local-who'].textContent, '');
    assert.equal(els['state-hint'].textContent, 'Testland: Flat 3% · needs a local rate');
    // typing a state reads the pickers as they stand
    els['emp-resident-tax'].value = '2';
    assert.equal(ctx.E._stateHint('PA'), 'Testland: Flat 3% · local tax from the jurisdictions chosen');
    assert.equal(ctx.E._stateHint('IL'), 'Otherland: Flat 4%');
    assert.equal(ctx.E._stateHint('zz'), 'Type a 2-letter code; every state + DC is supported');
});

// ---- 2.33.2 gate, the Mac's round 3 ----------------------------------------
test('before the first rates start the row shows them with their date (PM3-6)', () => {
    const P = load();
    const first = { id: 8, effective_date: '2027-01-01', resident_rate: 3.4, nonresident_rate: 1, lst_annual: 156 };
    const later = { ...first, id: 9, effective_date: '2028-01-01', resident_rate: 5, lst_annual: 0 };
    // the server sends them newest first; the earliest is the one to start
    // the row's own HTML is read: the date stands in a <small> after its figure
    const from = day => `<small style="white-space:nowrap;">from ${day}</small>`;
    const soon = P.rowHtml({ ...PLACE, current: null, rates: [later, first] });
    assert.ok(soon.includes(`3.40% ${from('2027-01-01')}`));
    assert.ok(soon.includes(`1.00% ${from('2027-01-01')}`));
    assert.ok(soon.includes(`$156.00 ${from('2027-01-01')}`));
    assert.doesNotMatch(soon, /5\.00%|2028/);
    // no services tax then: a dash, with no date
    assert.equal(P.rowHtml({ ...PLACE, current: null, rates: [later] }).split(from('2028-01-01')).length - 1, 2);
    // rates in force today are shown as before, with no date
    const now = P.rowHtml({ ...PLACE, rates: [first, RATE] });
    assert.match(now, /1\.125%/);
    assert.doesNotMatch(now, /from|3\.40%/);
    assert.match(P.rowHtml({ ...PLACE, current: null, rates: [] }), /—/);
});

test('the note in the Rates dialog says where the collector is set (PM3-4)', () => {
    const P = load();
    const add = P.registerNoteHtml(LINE);
    assert.match(add, /Choose that vendor below, adding it under Vendors first if it is new\./);
    const rates = P.registerNoteHtml(LINE, true);
    assert.doesNotMatch(rates, /below/);
    assert.match(rates, /The jurisdiction's tax collector is set on its Edit form: choose that vendor there, adding it under Vendors first if it is new\./);
});

test('a name or code already taken is said on the form and in the toast (PM3-8)', () => {
    const run = (err, shown) => {
        const said = [], toasts = [];
        const ctx = {
            console, toast: t => toasts.push(t),
            AmountProblem: { show: () => shown, say: (form, box, text) => said.push([form, box, text]) },
        };
        vm.createContext(ctx);
        vm.runInContext(`${read('local_tax.js')};this.P = LocalTaxPage;`, ctx);
        ctx.P._refused('form', err);
        return { said, toasts };
    };
    const taken = run({ status: 409, message: 'There is already a jurisdiction named A.' }, false);
    assert.deepEqual(taken, { said: [['form', null, 'There is already a jurisdiction named A.']], toasts: ['There is already a jurisdiction named A.'] });
    // a 422 AmountProblem has shown is not said twice
    assert.deepEqual(run({ status: 422, message: 'No.' }, true), { said: [], toasts: ['No.'] });
    // a lost connection is the toast's alone
    assert.deepEqual(run({ status: 500, message: 'Down.' }, false), { said: [], toasts: ['Down.'] });
});
