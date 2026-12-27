// The Weekly Review dialog (#1805) offers what the server allows for the
// week as it stands, and says why when it allows nothing.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function page(extra = {}) {
    const ctx = { T: s => s, escapeHtml: s => String(s ?? ''), ...extra };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'time_entries.js'), 'utf8') + '\nthis.P = TimeEntriesPage;', ctx);
    return ctx.P;
}
const entry = (status, more = {}) => ({ portal_entered: true, locked: false, status, ...more });

test('a submitted week is approved or returned, an approved one returned', () => {
    const P = page();
    const submitted = P.reviewActionsHtml([entry('submitted'), entry('submitted')]);
    assert.match(submitted, /Approve week/);
    assert.match(submitted, /Return week/);
    const approved = P.reviewActionsHtml([entry('approved')]);
    assert.doesNotMatch(approved, /Approve week/);
    assert.match(approved, /Return week/);
    assert.match(approved, /id="ts-return-reason"/);
});

test('a paid or job-costed week says what to void first', () => {
    const html = page().reviewActionsHtml([entry('approved', { locked: true })]);
    assert.doesNotMatch(html, /<button/);
    assert.match(html, /void the pay run/);
});

test('a draft week, or one with no portal time, is not approved or returned', () => {
    for (const rows of [[entry('draft')], [entry('approved', { portal_entered: false })]]) {
        assert.doesNotMatch(page().reviewActionsHtml(rows), /Approve week|Return week/);
    }
});

test('a draft or returned week can be deleted, whatever else the week holds', () => {
    const P = page();
    for (const status of ['draft', 'rejected']) assert.match(P.reviewActionsHtml([entry(status)]), /Delete week/);
    const paidStaff = entry('approved', { portal_entered: false, locked: true });
    assert.match(P.reviewActionsHtml([entry('draft'), paidStaff]), /Delete week/);
    for (const status of ['submitted', 'approved']) assert.doesNotMatch(P.reviewActionsHtml([entry(status)]), /Delete week/);
});

test('the coding form sends what the office decides, cleared boxes included', () => {
    const ctx = { window: {}, T: s => s, escapeHtml: s => String(s ?? '') };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'union_payroll.js'), 'utf8') + '\nthis.U = UnionPage;', ctx);
    const plain = v => JSON.parse(JSON.stringify(v));
    const form = { employee_id: '7', date: '2026-09-14', job_id: '3', union_classification_id: '11' };
    // no option fields drawn: none sent, so the row keeps what it has
    assert.deepEqual(plain(ctx.U.timeEntryCodingPayload(form)), { union_classification_id: 11, union_second_wage: false });
    ctx.U._teCtx = { extras: [] };
    assert.deepEqual(plain(ctx.U.timeEntryCodingPayload({ ...form, union_classification_id: '', union_extra_5: 'true' })), {
        union_classification_id: null, union_second_wage: false, union_no_contribution: false, union_extra_ids: [5],
    });
    // Union Payroll off: nothing of the union's
    assert.deepEqual(plain(ctx.U.timeEntryCodingPayload({ employee_id: '7' })), {});
    // the day's hours are not asked for while coding an employee's time
    const rule = { overtime_rule: 'over 8 hours', no_contribution_hours: true, work_sheet: { label: 'S' } };
    assert.match(ctx.U.entryOptionsHtml(rule, {}), /te-union-total/);
    const coding = ctx.U.entryOptionsHtml(rule, { codingOnly: true });
    assert.doesNotMatch(coding, /te-union-total|te-union-hand/);
    assert.match(coding, /te-union-nocontrib/);
});

test('the Weekly Review button goes with the switch, while portal time is left to review', async () => {
    const draw = (on, entries) => {
        let head = '';
        const P = page({
            App: { role: 'admin', featureOn: k => (k === 'portal_timesheets' ? on : false) },
            API: { get: async p => (p.startsWith('/employees') ? [] : entries) },
            CostCodes: { load: async () => [], any: () => false },
            renderListPage: o => { head = o.headerHtml; },
        });
        return P.render().then(() => head);
    };
    assert.match(await draw(true, []), /Weekly Review.*Hours Report/);
    const off = await draw(false, []);
    assert.doesNotMatch(off, /Weekly Review/);
    assert.match(off, /Hours Report/);
    assert.match(await draw(false, [entry('submitted')]), /Weekly Review/);
});
