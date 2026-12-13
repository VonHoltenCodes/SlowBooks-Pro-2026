// The fiscal calendar in the browser (#1504): app/static/js/fiscal_calendar.js
// gives the same fiscal year as app/services/fiscal_calendar.py on every case
// of tests/fixtures/fiscal_periods_1504.json (tests/test_fiscal_periods_1504.py
// pins the server to the same table), and the report presets follow it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const { FiscalCalendar } = require('../../app/static/js/fiscal_calendar.js');
const table = JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures/fiscal_periods_1504.json'), 'utf8'));

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const parse = (t) => { const [y, m, d] = t.split('-').map(Number); return new Date(y, m - 1, d); };

test('the browser gives the server\'s fiscal year on every case of the shared table', () => {
    assert.ok(table.cases.length >= 60);
    assert.ok(table.cases.some(c => c.weeks === 53), 'the table has a 53-week year');
    for (const c of table.cases) {
        const cal = FiscalCalendar.fromSettings(c.settings);
        const [s, e] = FiscalCalendar.yearBounds(cal, parse(c.on));
        const what = `${JSON.stringify(c.settings)} on ${c.on}`;
        assert.equal(iso(s), c.start, what);
        assert.equal(iso(e), c.end, what);
        assert.equal(FiscalCalendar.yearWeeks(cal, parse(c.on)), c.weeks, what);
        assert.equal(FiscalCalendar.yearLabel(s, e), c.label, what);
        assert.equal(FiscalCalendar.describeYear(cal, parse(c.on)), c.sentence, what);
    }
});

function loadReports(settings) {
    const context = {
        console, JSON, URLSearchParams, Date, FiscalCalendar,
        window: {},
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
    return context.ReportsPage;
}

const PERIODS = {
    fiscal_calendar: 'periods_13', fiscal_year_end_weekday: 'saturday',
    fiscal_year_end_month: '12', fiscal_year_end_rule: 'last', fiscal_extra_week_period: 'last',
    fiscal_year_start_month: '1',
};

test('on a period calendar the reports open on the fiscal year to date, with its presets', () => {
    const R = loadReports(PERIODS);
    assert.equal(R.defaultPeriod(), 'this_fiscal_year_to_date');
    assert.match(R.periodOptions(''), /this_fiscal_year_to_date/);
    const cal = FiscalCalendar.fromSettings(PERIODS);
    const [s, e] = FiscalCalendar.yearBounds(cal, new Date());
    assert.deepEqual({ ...R.getDateRange('this_fiscal_year') }, { start: iso(s), end: iso(e) });
    assert.equal(R.getDateRange('this_fiscal_year_to_date').start, iso(s));
    // last fiscal year ends the day before this one starts
    const last = R.getDateRange('last_fiscal_year');
    assert.equal(last.end, iso(new Date(s.getFullYear(), s.getMonth(), s.getDate() - 1)));
    // a Balance Sheet date in 2022 (a 53-week year) starts on its own year's first day
    assert.equal(iso(R._fiscalYearStart(parse('2022-12-31'))), '2021-12-26');
});

test('stepping a fiscal year on a period calendar keeps a year end a year end across a 53-week year', () => {
    const R = loadReports(PERIODS);
    // FY2022 is 53 weeks: Dec 26, 2021 - Dec 31, 2022
    assert.equal(R._shiftDate('2021-12-25', { fiscalYears: 1 }, 1), '2022-12-31');
    assert.equal(R._shiftDate('2022-12-31', { fiscalYears: 1 }, -1), '2021-12-25');
    assert.equal(R._shiftDate('2023-01-01', { fiscalYears: 1 }, -1), '2021-12-26');
});

test('on months the reports read exactly as before', () => {
    const R = loadReports({ fiscal_year_start_month: '1' });
    assert.equal(R.defaultPeriod(), 'this_year_to_date');
    assert.doesNotMatch(R.periodOptions(''), /fiscal/);
    const July = loadReports({ fiscal_year_start_month: '7' });
    assert.equal(July.defaultPeriod(), 'this_fiscal_year_to_date');
    assert.equal(iso(July._fiscalYearStart(parse('2026-03-01'))), '2025-07-01');
});

test('Settings names each scheme by FiscalCalendar.SCHEME_NAMES, choices and locked sentence alike', () => {
    const context = {
        console, FiscalCalendar, window: {}, T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        escapeHtml: (s) => String(s ?? ''),
        document: { getElementById: () => null },
        setTimeout() {},
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/settings.js'), 'utf8') + '\nthis.page = SettingsPage;', context);
    const page = context.page;
    assert.deepEqual(JSON.parse(JSON.stringify(page._fiscalSchemes())), [
        ['months', 'Months'],
        ['periods_13', '13 four-week periods'],
        ['445', '4-4-5 (12 periods, quarters of 4, 4 and 5 weeks)'],
        ['454', '4-5-4 (12 periods, quarters of 4, 5 and 4 weeks)'],
        ['544', '5-4-4 (12 periods, quarters of 5, 4 and 4 weeks)'],
    ]);
    const html = page._fiscalCalendarFields({ fiscal_calendar: '445' });
    assert.match(html, /The fiscal calendar is set to 4-4-5 \(12 periods, quarters of 4, 4 and 5 weeks\) and cannot be changed\./);
    // a months company: the same choices, nothing locked
    assert.match(page._fiscalCalendarFields({ fiscal_calendar: 'months' }), /<option value="months" selected>Months<\/option>/);
});
