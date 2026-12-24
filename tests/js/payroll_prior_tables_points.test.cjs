// The pay run form and the run's sentences around the prior-year state
// tables choice (#1590 QA points): changing the pay date or who is paid
// takes away the caution card AND the red refusal under the table; a
// refusal is brought into view at the foot of a tall form; the box shown
// when a run is made says the choice (first, once) with the run's other
// cautions; and the list's badge reads the choice or the older sentence.
// Drives the real payroll.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/payroll.js'), 'utf8');
const CHOICE = 'Georgia figured with 2026 tables (chosen when the run was made).';
const OLDER = "This run is dated 2025. SlowBooks Pro keeps 2025's federal schedules but not every state's 2025 tables: this run used 2026's tables for Georgia. Check those figures against the state's 2025 publications before relying on them.";

function element(id) {
    return {
        id, hidden: id === 'pr-prior-tables', innerHTML: '', textContent: '', className: '',
        style: {}, scrolled: [], checked: false, value: '',
        setAttribute() {},
        scrollIntoView(opts) { this.scrolled.push(opts); },
    };
}

function context({ post } = {}) {
    const els = { 'pr-prior-tables': element('pr-prior-tables'), 'pr-error': element('pr-error') };
    const modals = [];
    const toasts = [];
    const ctx = {
        console,
        window: {},
        location: { hash: '' },
        els, modals, toasts,
        $: (sel) => {
            if (sel.startsWith('#')) return els[sel.slice(1)] || null;
            return null;
        },
        $$: (sel) => (sel === '.pr-check:checked' ? [{ dataset: { emp: '1' } }] : []),
        API: { post: post || (async () => ({})), get: async () => [] },
        App: { navigate() {}, settings: {} },
        openModal: (title, body) => modals.push({ title, body }),
        closeModal: () => {},
        toast: (m, kind) => toasts.push([m, kind]),
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        statusBadge: (v) => v,
        hint: () => '',
        todayISO: () => '2027-01-08',
    };
    vm.createContext(ctx);
    vm.runInContext(SRC + '\nthis.PayrollPage = PayrollPage;', ctx);
    ctx.$ = ((orig) => (sel) => (sel.startsWith('.pr-hours') ? { value: '80' } : orig(sel)))(ctx.$);
    return ctx;
}

const FORM = { period_start: { value: '2027-01-01' }, period_end: { value: '2027-01-07' }, pay_date: { value: '2027-01-08' } };
const submit = (ctx) => ctx.PayrollPage.createRun({ preventDefault() {}, target: FORM });

test('changing the pay date takes away the card and the red sentence together', () => {
    const ctx = context();
    ctx.PayrollPage._showPriorTables(2027, [{ state: 'GA', name: 'Georgia', year: 2026 }]);
    ctx.els['pr-error'].textContent = 'SlowBooks Pro does not yet have 2027 payroll tables for Georgia.';
    assert.equal(ctx.els['pr-prior-tables'].hidden, false);
    ctx.PayrollPage._clearPriorTables();
    assert.equal(ctx.els['pr-prior-tables'].hidden, true);
    assert.equal(ctx.els['pr-prior-tables'].innerHTML, '');
    assert.equal(ctx.els['pr-error'].textContent, '');
});

test('the card and the tick say whose published figures are used', () => {
    const ctx = context();
    ctx.PayrollPage._showPriorTables(2027, [
        { state: 'RI', name: 'Rhode Island', year: 2026, published: true },
        { state: 'TN', name: 'Tennessee', year: 2026, published: false },
    ]);
    const words = 'Tennessee with its 2026 tables, and Rhode Island with its 2026 tables, '
        + 'using its published 2027 figures in place of the matching 2026 ones';
    const html = ctx.els['pr-prior-tables'].innerHTML;
    assert.ok(html.includes(`To run payroll now, figure ${words}; federal taxes stay 2027's.`));
    assert.match(html, new RegExp(`id="pr-prior-state-tables">\\s*Figure ${words}\\s*</label>`));
    // a state with nothing published yet is not said to use any
    ctx.PayrollPage._showPriorTables(2027, [{ state: 'TN', name: 'Tennessee', year: 2026, published: false }]);
    assert.ok(!ctx.els['pr-prior-tables'].innerHTML.includes('published'));
    ctx.PayrollPage._showPriorTables(2027, [
        { state: 'GA', name: 'Georgia', year: 2026, published: true },
        { state: 'LA', name: 'Louisiana', year: 2026, published: true },
    ]);
    assert.ok(ctx.els['pr-prior-tables'].innerHTML.includes(
        'Georgia and Louisiana with their 2026 tables, using their published 2027 figures in place of the matching 2026 ones'));
});

test('with no card shown, a change leaves another refusal alone', () => {
    const ctx = context();
    ctx.els['pr-error'].textContent = 'Ann Lee has time not approved.';
    ctx.PayrollPage._clearPriorTables();
    assert.equal(ctx.els['pr-error'].textContent, 'Ann Lee has time not approved.');
});

test('a refusal with the card is brought into view', async () => {
    const refusal = Object.assign(new Error('SlowBooks Pro does not yet have 2027 payroll tables for Georgia.'), {
        body: { pay_date_year: 2027, prior_state_tables: [{ state: 'GA', name: 'Georgia', year: 2026 }] },
    });
    const ctx = context({ post: async () => { throw refusal; } });
    await submit(ctx);
    assert.equal(ctx.els['pr-prior-tables'].hidden, false);
    assert.equal(ctx.els['pr-error'].textContent, refusal.message);
    assert.deepEqual(JSON.parse(JSON.stringify(ctx.els['pr-error'].scrolled)), [{ block: 'nearest' }]);
});

test('the box shown when a ticked run is made says the choice, once', async () => {
    const ctx = context({ post: async () => ({ id: 7, tables_choice: [CHOICE], warnings: [] }) });
    await submit(ctx);
    assert.equal(ctx.modals.length, 1);
    const { title, body } = ctx.modals[0];
    assert.equal(title, 'Pay run created: read this before processing');
    assert.equal(body.split(CHOICE).length - 1, 1);
    assert.ok(!body.includes('publications'));
});

test('the choice comes first, with the run\'s other cautions after it', async () => {
    const other = 'Ann Lee: 2.0 hours not approved were not paid.';
    const ctx = context({ post: async () => ({ id: 7, tables_choice: [CHOICE], warnings: [other] }) });
    await submit(ctx);
    const body = ctx.modals[0].body;
    assert.ok(body.indexOf(CHOICE) < body.indexOf(other));
});

test('a run with nothing to say opens no box', async () => {
    const ctx = context({ post: async () => ({ id: 7, tables_choice: [], warnings: [] }) });
    await submit(ctx);
    assert.equal(ctx.modals.length, 0);
});

test('the list badge reads the choice, or the older sentence, or nothing', () => {
    const { PayrollPage } = context();
    const chose = PayrollPage._tablesBadge({ tables_choice: [CHOICE], warnings: [] });
    assert.match(chose, /figured with another year's tables/);
    assert.ok(chose.includes(`title="${CHOICE}"`));
    const older = PayrollPage._tablesBadge({ tables_choice: [], warnings: [OLDER] });
    assert.ok(older.includes(`title="${OLDER}"`));
    assert.equal(PayrollPage._tablesBadge({ tables_choice: [], warnings: [] }), '');
    assert.equal(PayrollPage._tablesBadge({}), '');
});

test('the card says what such a run leaves out', () => {
    const ctx = context();
    const leftOut = "An employer at Rhode Island's highest unemployment tax rate pays on a wage base of $33,500, not the $32,000 used here.";
    ctx.PayrollPage._showPriorTables(2027, [
        { state: 'RI', name: 'Rhode Island', year: 2026, published: true, not_figured: leftOut },
        { state: 'VT', name: 'Vermont', year: 2026, published: true, not_figured: null },
    ]);
    const html = ctx.els['pr-prior-tables'].innerHTML;
    assert.equal(html.split('not the $32,000 used here.').length, 2, 'said once');
    assert.ok(html.indexOf('used here.') < html.indexOf('pr-prior-state-tables'), 'before the tick');
    // nothing of the kind for states that leave nothing out
    ctx.PayrollPage._showPriorTables(2027, [{ state: 'VT', name: 'Vermont', year: 2026, published: true, not_figured: null }]);
    assert.ok(!ctx.els['pr-prior-tables'].innerHTML.includes('used here'));
});

