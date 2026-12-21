// Union Payroll, piece 5 (#1654): the Certified Payroll page's logic. The
// section on the Union Payroll page, the job's settings form, the week's
// report table (frozen, wide, the employee's money once), the statement's
// fringe choice and exceptions as the API takes them, and the time entry's
// classification choices for an employee with no home local. The server
// side is tests/test_certified_payroll_1654.py. Every name and number is
// made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// the shared record list (#1647): the section's lists draw through it
const UTILS = fs.readFileSync(path.join(JS, 'utils.js'), 'utf8');
const LIST = UTILS.slice(UTILS.indexOf('const _listSortState = {};'), UTILS.indexOf('function filterRows('));

function load(files = ['certified_payroll.js']) {
    const ctx = {
        console,
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        URLSearchParams,
        window: {},
    };
    vm.createContext(ctx);
    vm.runInContext(LIST, ctx);
    // the page's business words go through the company's terms (T, Terms.text)
    for (const f of ['terms.js', ...files]) vm.runInContext(fs.readFileSync(path.join(JS, f), 'utf8'), ctx);
    vm.runInContext('globalThis.CertifiedPayrollPage = CertifiedPayrollPage;'
        + (files.includes('union_payroll.js') ? 'globalThis.UnionPage = UnionPage;' : ''), ctx);
    return ctx;
}

const LINE = {
    employee_id: 1, name: 'Example, Ned', ssn_masked: '•••-••-1234', classification: 'Laborer',
    needs_classification: false, first: true,
    st: [0, 8, 8, 0, 0, 0, 0], ot: [0, 0, 2, 0, 0, 0, 0], total_st: 16, total_ot: 2,
    rate_st: 30, rate_ot: 45, rate_dt: null, plan_fringe: null, cash_fringe: 10, gross_project: 750,
    money: {
        gross_all_work: 1574, fica: 120.41, federal: 100, state: 0, other: [{ name: 'Dues', amount: 5 }],
        total_deductions: 225.41, net: 1348.59, covers_more_than_week: true,
        periods: [{ period_start: '2026-07-05', period_end: '2026-07-18', pay_date: '2026-07-24' }],
    },
};
const REP = {
    job_id: 7, week_ending: '2026-07-11', week_start: '2026-07-05', payroll_number: 2, saved: false,
    printed_at: null, changed_since_printed: false, no_work: false, role_words: 'Subcontractor',
    determination_name: 'Test Determination 1',
    settings: { project_name: 'Test School', project_location: '100 Example Road', project_number: 'P-100', awarding_party: 'Test Agency' },
    days: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((name, i) => ({ name, date: `2026-07-0${5 + i}`.replace('0-', '') })),
    lines: [LINE, { ...LINE, classification: 'Operator', first: false, money: null, st: [0, 0, 0, 0, 4, 0, 0], ot: [0, 0, 0, 0, 0, 0, 0], total_st: 4, total_ot: 0, rate_st: 40, rate_ot: 60, cash_fringe: 12, gross_project: 208 }],
    total_st: 20, total_ot: 2, total_gross_project: 958,
    unpaid: [{ employee_name: 'Example, Ned', date: '2026-07-10', hours: 6, reason: 'not on a pay run yet' }],
    needs_classification: [],
    statement: { signer_name: 'Sam Example', signer_title: 'Payroll Manager', fringe_choice: 'cash', exceptions: [], remarks: '', deductions: ['Social Security and Medicare'] },
};

test('the report is a frozen, wide table: the name a row header, the money once', () => {
    const { CertifiedPayrollPage: P } = load();
    const html = P.reportHtml(REP);
    assert.match(html, /class="table-container table-container--frozen" data-page-wide/);
    assert.match(html, /<table class="table--frozen" aria-label="Certified payroll: Test School, week ending 2026-07-11">/);
    const rows = [...html.matchAll(/<th scope="row"[^>]*>(.*?)<\/th>/g)].map(m => m[1]);
    assert.deepEqual(rows, ['Example, Ned', '<span class="visually-hidden">Example, Ned</span>', 'Totals']);
    assert.equal((html.match(/\$1574\.00/g) || []).length, 1);
    assert.match(html, /8\.00<span style="display:block;font-size:11px;">OT 2\.00<\/span>/);
    assert.match(html, /\$10\.00 cash in lieu/);
    assert.match(html, /\$958\.00/);
    assert.match(html, /Example, Ned: 2026-07-05 to 2026-07-18, paid 2026-07-24/);
    assert.match(html, /Left off: time on this job not yet on a processed pay run/);
    assert.match(html, /6\.00 hours: not on a pay run yet/);
    assert.doesNotMatch(html, /changed since it was printed/);
    assert.match(P.reportHtml({ ...REP, changed_since_printed: true, printed_at: '2026-07-20T10:00:00' }), /role="alert".*changed since it was printed on 2026-07-20/s);
});

test('a no-work week says so and still prints', () => {
    const { CertifiedPayrollPage: P } = load();
    const html = P.reportHtml({ ...REP, no_work: true, lines: [], unpaid: [] });
    assert.match(html, /No work performed this week/);
    assert.doesNotMatch(html, /table--frozen/);
    assert.match(html, /report\/print\?job_id=7&amp;week_ending=2026-07-11|report\/print\?job_id=7&week_ending=2026-07-11/);
});

test('the print and CSV buttons, with and without full numbers', () => {
    const { CertifiedPayrollPage: P } = load();
    const html = P.buttonsHtml(REP);
    for (const k of ['print', 'csv']) {
        assert.ok(html.includes(`/api/union/certified/report/${k}?job_id=7&week_ending=2026-07-11'`), k);
        assert.ok(html.includes(`/api/union/certified/report/${k}?job_id=7&week_ending=2026-07-11&full_ssn=true'`), k);
    }
});

test('the statement: the three fringe choices, labeled fields, exceptions as the API takes them', () => {
    const { CertifiedPayrollPage: P } = load();
    const html = P.statementFormHtml(REP);
    const radios = [...html.matchAll(/value="(plans|cash|exceptions)"[^>]*?( checked)?>/g)].map(m => [m[1], !!m[2]]);
    assert.deepEqual(radios, [['plans', false], ['cash', true], ['exceptions', false]]);
    for (const id of ['cp-signer', 'cp-title', 'cp-number', 'cp-remarks']) assert.match(html, new RegExp(`<label for="${id}">`));
    assert.match(html, /aria-label="Exception 1: classification"/);
    assert.match(html, /<legend[^>]*>Fringe benefits<\/legend>/);
    assert.deepEqual(
        JSON.parse(JSON.stringify(P.statementPayload({
            signer_name: 'Sam Example', signer_title: '', payroll_number: '7', fringe_choice: 'exceptions', remarks: '',
            'x-0-classification': 'Operator', 'x-0-explanation': 'Test plan', 'x-1-classification': ' ', 'x-1-explanation': '',
        }, 7, '2026-07-11'))),
        {
            job_id: 7, week_ending: '2026-07-11', signer_name: 'Sam Example', signer_title: null,
            fringe_choice: 'exceptions', exceptions: [{ classification: 'Operator', explanation: 'Test plan' }],
            remarks: null, payroll_number: 7,
        },
    );
});

test('the job settings: labeled, the determination offered, the payload', () => {
    const { CertifiedPayrollPage: P } = load();
    const s = { job_id: 7, marked: false, required: true, project_name: 'Test School', project_location: '', project_number: '', awarding_party: '', role: 'prime', first_week_ending: '2026-07-04', determination_local_id: null };
    const html = P.settingsFormHtml(s, [{ id: 3, name: 'Test Determination 1', is_active: true }, { id: 4, name: 'Old Determination', is_active: false }]);
    for (const id of ['cp-required', 'cp-pname', 'cp-pnum', 'cp-ploc', 'cp-award', 'cp-role', 'cp-first', 'cp-det']) assert.match(html, new RegExp(`<label for="${id}"`));
    assert.match(html, /<option value="3" >Test Determination 1<\/option>/);
    assert.doesNotMatch(html, /Old Determination/);
    assert.match(html, /<details class="card" open/);
    assert.deepEqual({ ...P.settingsPayload({ required: 'on', project_name: 'Test School', role: 'sub', first_week_ending: '2026-07-04', determination_local_id: '3' }) }, {
        required: true, project_name: 'Test School', project_location: null, project_number: null, awarding_party: null,
        role: 'sub', first_week_ending: '2026-07-04', determination_local_id: 3,
    });
});

test('the section lists the jobs and the plan credits', () => {
    const { CertifiedPayrollPage: P } = load();
    const html = P.sectionBodyHtml(
        [{ job_id: 7, job_full_name: 'Test Owner: Test School', required: true, project_number: 'P-100', determination_name: 'Test Determination 1', role: 'sub' }],
        [{ employee_id: 2, employee_name: 'Pat Example', hourly_credit: 4, note: 'Test plan' }],
    );
    assert.match(html, /<a href="#\/hr\/union\/certified\/7">Test Owner: Test School<\/a>/);
    assert.match(html, /<td>Subcontractor<\/td>/);
    assert.match(html, /<td class="amount">\$4\.00<\/td>/);
    assert.match(html, /aria-label="Edit plan credit Pat Example"/);
    // each a record list like every other (#1647): the shared pager under
    // it, the plan credits named by their heading, Actions as wide as its buttons
    assert.match(html, /id="cp-jobs-pager"/);
    assert.match(html, /id="cp-credits-pager"[^>]*aria-label="Pages of plan credits"/);
    assert.match(html, /<table aria-labelledby="cp-credits-h">/);
    assert.match(html, /<th scope="col" class="actions">Actions<\/th>/);
    assert.match(P.sectionBodyHtml([], []), /No job is marked for certified payroll yet/);
});

test('a time entry for an employee with no home local offers only the determinations', () => {
    const { UnionPage } = load(['union_payroll.js', 'certified_payroll.js']);
    const locals = [
        { id: 1, name: 'Test Local 10', kind: 'union', is_active: true, classifications: [{ id: 11, name: 'Journeyman', is_active: true }] },
        { id: 3, name: 'Test Determination 1', kind: 'prevailing_wage', is_active: true, classifications: [{ id: 31, name: 'Laborer', is_active: true }] },
    ];
    const none = UnionPage.timeEntryClassOptions(locals, { id: 5, union_local_id: null }, null);
    assert.match(none, /^<option value="">None \(the one chosen for the employee on the job\)<\/option>/);
    assert.match(none, /<optgroup label="Test Determination 1 \(wage determination: for the job it governs\)">/);
    assert.doesNotMatch(none, /Journeyman/);
    const union = UnionPage.timeEntryClassOptions(locals, { id: 6, union_local_id: 1, union_classification_id: 11 }, null);
    assert.match(union, /Journeyman/);
    assert.doesNotMatch(union, /Test Determination 1/);
});

test('with Union Payroll off nothing of it shows on the job, employee or time entry form', async () => {
    const off = load(['union_payroll.js', 'certified_payroll.js']);
    const asked = [];
    off.App = { featureOn: () => false, isAdmin: () => true };
    off.API = { get: async (p) => { asked.push(p); throw new Error('not asked'); } };
    vm.runInContext('App = this.App; API = this.API;', off);
    assert.equal(off.CertifiedPayrollPage.jobButtonHtml({ id: 4 }), '');
    assert.equal(await off.UnionPage.employeeFieldsHtml({ id: 5, union_local_id: null }), '');
    assert.equal(await off.UnionPage.timeEntryFieldsHtml([{ id: 5 }]), '');
    assert.deepEqual(asked, []);
    // a stub paid with no union lines has no union breakdown
    assert.equal(off.UnionPage.payBreakdownHtml({ union_wages: [], union_funds: [] }, 'Pat Example'), '');
    // and with it on, the job's button is there
    off.App.featureOn = k => k === 'union_payroll';
    assert.match(off.CertifiedPayrollPage.jobButtonHtml({ id: 4 }), /href="#\/hr\/union\/certified\/4"/);
    // a sign-in that is not an administrator is offered it too: the page it
    // opens tells them it is for administrators, as Payroll's does
    off.App.isAdmin = () => false;
    assert.match(off.CertifiedPayrollPage.jobButtonHtml({ id: 4 }), /href="#\/hr\/union\/certified\/4"/);
});

test('the Union Payroll page puts its sections in order and leaves out what does not apply', () => {
    const ctx = load(['union_payroll.js', 'certified_payroll.js']);
    Object.assign(ctx, { setTimeout: () => 0, todayISO: () => '2026-07-20', hintList: (about) => `<span class="hint" data-about="${about}"></span>` });
    const { UnionPage } = ctx;
    const order = html => ['union-reports-h', 'cp-h', 'union-labor-h', 'union-stub-h'].filter(id => html.includes(`id="${id}"`))
        .sort((a, b) => html.indexOf(`id="${a}"`) - html.indexOf(`id="${b}"`));
    const cp = '<section aria-labelledby="cp-h"><h3 id="cp-h">Certified Payroll</h3></section>';
    const union = { id: 1, name: 'Test Local 30', kind: 'union', is_active: true, member_count: 1, sheet_count: 1 };
    const det = { id: 2, name: 'Test Determination 1', kind: 'prevailing_wage', is_active: true, member_count: 0, sheet_count: 1 };
    const none = UnionPage.pageHtml([], cp, true);
    assert.deepEqual(order(none), ['cp-h']);
    assert.match(none, /adds the prevailing wage determination for a covered project here/);
    // only a determination: no fund reports and no union pay stub setting
    assert.deepEqual(order(UnionPage.pageHtml([det], cp, true)), ['cp-h', 'union-labor-h']);
    assert.deepEqual(order(UnionPage.pageHtml([union], cp, true)), ['union-reports-h', 'cp-h', 'union-labor-h', 'union-stub-h']);
    assert.deepEqual(order(UnionPage.pageHtml([union, det], cp, false)), ['union-reports-h', 'cp-h', 'union-labor-h', 'union-stub-h']);
});

test("the section speaks the company's words: a contractor's Sub, a nonprofit's Grant", () => {
    const ctx = load();
    const P = ctx.CertifiedPayrollPage;
    const job = { job_id: 3, job_full_name: 'Test Owner: Test School', required: true, project_number: 'P-100', determination_name: 'Test Determination 1', role: 'sub' };
    assert.match(P.sectionBodyHtml([job], []), />Job<\/button><\/th>[\s\S]*<td>Subcontractor<\/td>/);
    vm.runInContext("Terms.mode = 'construction';", ctx);
    assert.match(P.sectionBodyHtml([job], []), /<td>Sub<\/td>/);
    vm.runInContext("Terms.mode = 'nonprofit';", ctx);
    const html = P.sectionBodyHtml([], []);
    assert.match(html, /No grant is marked for certified payroll yet/);
    assert.match(html, /Mark a Grant</);
});
