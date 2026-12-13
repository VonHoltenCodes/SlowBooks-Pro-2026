// Reports by fiscal period (#1504, part 2): app/static/js/fiscal_calendar.js
// gives the server's periods and quarters on every case of
// tests/fixtures/fiscal_report_periods_1504.json (tests/test_reports_by_period_1504.py
// pins app/services/fiscal_calendar.py to the same table), and the report
// presets, Prev / Next and the P&L's column choices follow it on a period
// calendar while a company on months sees none of it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const { FiscalCalendar } = require('../../app/static/js/fiscal_calendar.js');
const table = JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures/fiscal_report_periods_1504.json'), 'utf8'));

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const parse = (t) => { const [y, m, d] = t.split('-').map(Number); return new Date(y, m - 1, d); };

test('the browser gives the server\'s periods and quarters on every case of the shared table', () => {
    assert.ok(table.cases.length >= 40);
    for (const c of table.cases) {
        const cal = FiscalCalendar.fromSettings(c.settings);
        const on = parse(c.on);
        const what = `${JSON.stringify(c.settings)} on ${c.on}`;
        const got = FiscalCalendar.periods(cal, on).map(p => [p.number, iso(p.start), iso(p.end), p.quarter, p.weeks]);
        assert.deepEqual(got, c.periods, what);
        assert.equal(FiscalCalendar.periodOf(cal, on).number, c.period_of, what);
        const qs = FiscalCalendar.quarters(cal, on);
        assert.deepEqual(qs && qs.map(q => [q.number, iso(q.start), iso(q.end)]), c.quarters, what);
    }
});

// reports.js in a sandbox, with `now` as today
function loadReports(settings, now, extra = {}) {
    const RealDate = Date;
    class FixedDate extends RealDate {
        constructor(...args) { if (args.length) super(...args); else super(now.getTime()); }
        static now() { return now.getTime(); }
    }
    const context = {
        console, JSON, URLSearchParams, Date: now ? FixedDate : Date, FiscalCalendar,
        window: {},
        document: { querySelector: () => null, querySelectorAll: () => [] },
        escapeHtml: (s) => String(s ?? ''),
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        App: { settings },
        API: { get: async () => ({}) },
        ...extra,
    };
    vm.createContext(context);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/reports.js'), 'utf8');
    vm.runInContext(src + '\nthis.ReportsPage = ReportsPage;', context);
    return context.ReportsPage;
}

const RULE = {
    fiscal_year_end_weekday: 'saturday', fiscal_year_end_month: '12',
    fiscal_year_end_rule: 'last', fiscal_extra_week_period: 'last', fiscal_year_start_month: '1',
};
const P13 = { ...RULE, fiscal_calendar: 'periods_13' };
const Q445 = { ...RULE, fiscal_calendar: '445' };
// FY2022 is 53 weeks under RULE: Dec 26, 2021 - Dec 31, 2022; its period
// 13 (periods_13) is Nov 27 - Dec 31, 2022, five weeks.
const DEC_10_2022 = new Date(2022, 11, 10);

test('a 13-period company gets the period presets and no fiscal quarters', () => {
    const R = loadReports(P13, DEC_10_2022);
    const html = R.periodOptions('');
    for (const v of ['this_period', 'last_period', 'period_to_date', 'this_fiscal_year_to_date']) assert.match(html, new RegExp(`value="${v}"`));
    assert.doesNotMatch(html, /fiscal_quarter/);
    assert.deepEqual({ ...R.getDateRange('this_period') }, { start: '2022-11-27', end: '2022-12-31' });
    assert.deepEqual({ ...R.getDateRange('last_period') }, { start: '2022-10-30', end: '2022-11-26' });
    assert.deepEqual({ ...R.getDateRange('period_to_date') }, { start: '2022-11-27', end: '2022-12-10' });
    assert.deepEqual([...R._plColumnChoices()], ['period', 'month', 'week']);
});

test('a 4-4-5 company gets its fiscal quarters too', () => {
    const R = loadReports(Q445, DEC_10_2022);
    const html = R.periodOptions('');
    assert.match(html, /value="this_fiscal_quarter"/);
    assert.match(html, /value="last_fiscal_quarter"/);
    // the fourth quarter holds the 53rd week (in period 12): 14 weeks
    assert.deepEqual({ ...R.getDateRange('this_fiscal_quarter') }, { start: '2022-09-25', end: '2022-12-31' });
    assert.deepEqual({ ...R.getDateRange('last_fiscal_quarter') }, { start: '2022-06-26', end: '2022-09-24' });
    assert.deepEqual({ ...R.getDateRange('this_period') }, { start: '2022-11-20', end: '2022-12-31' });
    assert.deepEqual([...R._plColumnChoices()], ['period', 'month', 'quarter', 'week']);
});

test('a saved report that names a period preset opens on the period of the day it is opened', () => {
    const early = loadReports(P13, new Date(2023, 0, 5));
    assert.deepEqual({ ...early.getDateRange('this_period') }, { start: '2023-01-01', end: '2023-01-28' });
    assert.deepEqual({ ...early.getDateRange('last_period') }, { start: '2022-11-27', end: '2022-12-31' });
});

test('Prev / Next step by period when the range is exactly one', () => {
    const R = loadReports(P13, DEC_10_2022);
    const step = { fiscalPeriods: 1 };
    // period 13 (5 weeks) back to period 12 (4 weeks): a period's end stays its end
    assert.equal(R._shiftDate('2022-11-27', step, -1), '2022-10-30');
    assert.equal(R._shiftDate('2022-12-31', step, -1), '2022-11-26');
    // forward across the year end into FY2023's period 1
    assert.equal(R._shiftDate('2022-11-27', step, 1), '2023-01-01');
    assert.equal(R._shiftDate('2022-12-31', step, 1), '2023-01-28');
    // period to date in the 53rd week: a day past the shorter period stops at its end
    assert.equal(R._shiftDate('2022-12-29', step, -1), '2022-11-26');
    // a custom range that is exactly a period, or several, steps by them
    assert.deepEqual({ ...R._rangeStep({ start: '2022-10-30', end: '2022-11-26' }) }, { fiscalPeriods: 1 });
    assert.deepEqual({ ...R._rangeStep({ start: '2022-09-04', end: '2022-11-26' }) }, { fiscalPeriods: 3 });
    assert.deepEqual({ ...R._rangeStep({ start: '2021-12-26', end: '2022-12-31' }) }, { fiscalYears: 1 });
    // any other range keeps its old step
    assert.deepEqual({ ...R._rangeStep({ start: '2022-11-01', end: '2022-11-30' }) }, { months: 1 });
    assert.deepEqual({ ...R._rangeStep({ start: '2022-11-02', end: '2022-11-08' }) }, { days: 7 });
});

test('Prev / Next step by fiscal quarter on a 4-4-5 company', () => {
    const R = loadReports(Q445, DEC_10_2022);
    assert.deepEqual({ ...R._rangeStep({ start: '2022-06-26', end: '2022-09-24' }) }, { fiscalQuarters: 1 });
    const step = { fiscalQuarters: 1 };
    assert.equal(R._shiftDate('2022-06-26', step, 1), '2022-09-25');
    assert.equal(R._shiftDate('2022-09-24', step, 1), '2022-12-31');
    assert.equal(R._shiftDate('2022-12-31', step, -1), '2022-09-24');
    assert.equal(R._FISCAL_UNIT_STEPS.this_fiscal_quarter.fiscalQuarters, 1);
    assert.equal(R._FISCAL_UNIT_STEPS.period_to_date.fiscalPeriods, 1);
});

test('a company on months sees none of it', () => {
    for (const settings of [{ fiscal_year_start_month: '1' }, { fiscal_year_start_month: '7' }, { ...RULE, fiscal_calendar: 'months' }]) {
        const R = loadReports(settings, DEC_10_2022);
        const html = R.periodOptions('');
        assert.doesNotMatch(html, /period"|fiscal_quarter/);
        assert.deepEqual([...R._plColumnChoices()], ['month', 'quarter', 'week']);
        assert.deepEqual({ ...R._rangeStep({ start: '2022-11-01', end: '2022-11-30' }) }, { months: 1 });
        assert.deepEqual({ ...R._rangeStep({ start: '2022-01-01', end: '2022-12-31' }) }, { months: 12 });
        assert.deepEqual({ ...R._rangeStep({ start: '2022-11-02', end: '2022-11-08' }) }, { days: 7 });
    }
});

test('Columns: Fiscal quarter is titled by Fiscal Quarter; a months company\'s stays by Quarter', async () => {
    const data = { start_date: '2022-01-01', end_date: '2022-12-31', columns: [], accounts: {}, tree: {} };
    const title = async (settings) => {
        const R = loadReports(settings, DEC_10_2022, {
            $: () => null,
            hint: (_text, label) => `<hint ${label}>`,
            API: { get: async () => data },
        });
        R._exportButtons = () => '';
        R._basisNote = () => '';
        R._cmpSync = () => {};
        R._cmpKeep = () => ({});
        R._gridTotals = () => ({});
        R._sortQs = () => '';
        R._pivotGrid = (o) => `<grid ${o.title}>`;
        return R._plByPeriod({ start: '2022-01-01', end: '2022-12-31' }, { columns: 'quarter' });
    };
    const fiscal = await title(Q445);
    assert.match(fiscal, /<grid Profit & Loss by Fiscal Quarter>/);
    assert.match(fiscal, /<hint Profit & Loss by Fiscal Quarter>/);
    for (const settings of [{ fiscal_year_start_month: '1' }, { ...RULE, fiscal_calendar: 'months' }]) {
        const months = await title(settings);
        assert.match(months, /<grid Profit & Loss by Quarter>/);
        assert.match(months, /<hint Profit & Loss by Quarter>/);
        assert.doesNotMatch(months, /Fiscal/);
    }
});
