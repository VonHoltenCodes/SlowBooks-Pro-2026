// Budget vs Actual reads a year, not a date range (#1516): its report window
// shows no Dates choice and no custom date boxes, on months and on a period
// fiscal calendar, while the period calendar's Columns picker stays.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const { FiscalCalendar } = require('../../app/static/js/fiscal_calendar.js');

const REPORTS = fs.readFileSync(path.join(__dirname, '../../app/static/js/reports.js'), 'utf8');
const BUDGETS = fs.readFileSync(path.join(__dirname, '../../app/static/js/budgets.js'), 'utf8');

const MONTHS_INFO = {
    scheme: 'months', is_weeks: false, period_count: 12, has_quarters: true,
    this_year: { label: '2026', start: '2026-01-01', end: '2026-12-31' },
};
const P445_INFO = {
    scheme: '445', is_weeks: true, period_count: 12, has_quarters: true,
    this_year: { label: 'FY2026', start: '2025-12-28', end: '2026-12-26' },
};
const RULE = {
    fiscal_year_end_weekday: 'saturday', fiscal_year_end_month: '12',
    fiscal_year_end_rule: 'last', fiscal_extra_week_period: 'last',
    fiscal_year_start_month: '1',
};
const MONTHS_SETTINGS = {
    ...RULE, fiscal_calendar: 'months', fiscal_calendar_info: MONTHS_INFO,
};
const P445_SETTINGS = {
    ...RULE, fiscal_calendar: '445', fiscal_calendar_info: P445_INFO,
};

function fakeElement() {
    return {
        innerHTML: '', textContent: '', value: '', style: {}, attributes: {},
        scrollTop: 0,
        setAttribute(key, value) { this.attributes[key] = value; },
        removeAttribute(key) { delete this.attributes[key]; },
        addEventListener() {},
        querySelectorAll() { return []; },
        querySelector() { return null; },
        contains() { return false; },
        closest() { return null; },
    };
}

// Load reports.js and budgets.js together; openModal captures the dialog
// markup (and with stop: true ends the call there, before render).
function mount(settings, { stop = false, variance = { year: 2026, accounts: [] } } = {}) {
    let modal = null;
    const halt = new Error('modal-opened');
    const content = fakeElement();
    const elements = { '#report-content': content };
    const location = { hash: '#/budgets' };
    const context = {
        console, JSON, URLSearchParams, Date, Number, Math, String, parseInt,
        parseFloat, isNaN, Promise, setTimeout, clearTimeout, FiscalCalendar,
        window: {},
        document: {
            activeElement: null,
            querySelector: (sel) => elements[sel] || null,
            querySelectorAll: () => [],
            getElementById: (id) => (id === 'report-content' ? content : null),
            addEventListener: () => {},
        },
        location,
        history: {
            state: null,
            replaceState(state, _title, url) { this.state = state; if (url) location.hash = url; },
            pushState(state, _title, url) { this.state = state; if (url) location.hash = url; },
        },
        openModal(title, html, opts) {
            modal = { title, html, opts };
            if (stop) throw halt;
        },
        closeModal() {},
        $: (sel) => elements[sel] || null,
        $$: () => [],
        stickyScrollbars() {},
        toast() {},
        escapeHtml: (s) => String(s ?? ''),
        accountLabel: (_a, words) => words,
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        datesFromQuery: (q) => ({
            start_date: (q && q.start_date) || '',
            end_date: (q && q.end_date) || '',
        }),
        todayISO: () => '2026-01-01',
        reversedRangeRefused: () => false,
        App: {
            settings,
            _accountTree: () => ({ path: (a) => a.name }),
            parseHash: (hash) => ({
                path: String(hash || '#/').replace(/^#/, '').split('?')[0],
            }),
            entryState: () => null,
            navigate() {},
            lockForms() {},
            hideWriteControls() {},
            dialogAddressed() {},
        },
        API: {
            get: async (url) => (url.startsWith('/budgets/variance') ? variance : []),
        },
    };
    vm.createContext(context);
    vm.runInContext(REPORTS + '\nthis.ReportsPage = ReportsPage;', context);
    vm.runInContext(BUDGETS + '\nthis.BudgetsPage = BudgetsPage;', context);
    return {
        ctx: context,
        halt,
        content,
        location,
        get modal() { return modal; },
    };
}

async function captureModal(settings, run) {
    const m = mount(settings, { stop: true });
    await run(m.ctx).then(
        () => { throw new Error('the report window was not opened'); },
        (err) => { if (err !== m.halt) throw err; },
    );
    return m.modal;
}

test('Budget vs Actual shows no Dates choice on a months company', async () => {
    const modal = await captureModal(MONTHS_SETTINGS, (ctx) => {
        ctx.BudgetsPage._year = 2026;
        ctx.BudgetsPage._fyChosen = true;
        return ctx.BudgetsPage.showVariance();
    });
    assert.match(modal.title, /Budget vs Actual/);
    assert.doesNotMatch(modal.html, /report-period-select/);
    assert.doesNotMatch(modal.html, /report-custom-(?:range|start|end)/);
    assert.doesNotMatch(modal.html, />Dates<\/label>/);
});

test('Budget vs Actual by period hides Dates and keeps its Columns picker', async () => {
    const modal = await captureModal(P445_SETTINGS, (ctx) => {
        ctx.BudgetsPage._year = 2026;
        ctx.BudgetsPage._fyChosen = true;
        return ctx.BudgetsPage.showPeriodVariance();
    });
    assert.match(modal.title, /Budget vs Actual — FY2026/);
    assert.doesNotMatch(modal.html, /report-period-select/);
    assert.doesNotMatch(modal.html, /report-custom-(?:range|start|end)/);
    assert.doesNotMatch(modal.html, />Dates<\/label>/);
    assert.match(modal.html, /id="budget-variance-columns"/);
});

test('Budget vs Actual renders and refreshes without a date choice, keeping dates off its address', async () => {
    const m = mount(MONTHS_SETTINGS);
    m.ctx.BudgetsPage._year = 2026;
    m.ctx.BudgetsPage._fyChosen = true;
    await m.ctx.BudgetsPage.showVariance();
    assert.match(m.content.innerHTML, /No budgets set for this year/);
    assert.equal(m.location.hash, '#/reports/budget-vs-actual?year=2026');
    await m.ctx.ReportsPage.refresh();
    assert.match(m.content.innerHTML, /No budgets set for this year/);
    assert.equal(m.location.hash, '#/reports/budget-vs-actual?year=2026');
    m.ctx.ReportsPage._live.step(1);
    assert.equal(m.location.hash, '#/reports/budget-vs-actual?year=2026');
});

test('an older Budget vs Actual address with dates opens on its year, saying nothing of dates', async () => {
    const m = mount(MONTHS_SETTINGS);
    const said = [];
    let read = 0;
    m.ctx.toast = (msg) => { said.push(msg); };
    m.ctx.datesFromQuery = () => { read++; return { start_date: '', end_date: '' }; };
    m.ctx.BudgetsPage._year = 2026;
    m.ctx.BudgetsPage._fyChosen = true;
    await m.ctx.BudgetsPage.showVariance({ year: '2026', period: 'this_year', start_date: '2026-02-30', end_date: '2026-01-01' });
    assert.equal(read, 0);
    assert.deepEqual(said, []);
    assert.equal(m.location.hash, '#/reports/budget-vs-actual?year=2026');
});
