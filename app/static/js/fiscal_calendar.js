/**
 * The company's fiscal year in the browser (#1504): a mirror of the year
 * bounds in app/services/fiscal_calendar.py, so a report's fiscal presets
 * and a Balance Sheet drill-down agree with the server on any date, and
 * Settings can say what a year-end rule gives before it is saved.
 *
 * Only the year is mirrored (its first and last day, its weeks, its name and
 * the sentence Settings shows). The periods of the current year come from
 * the server, in GET /api/settings' fiscal_calendar_info.
 * tests/js/fiscal_calendar_1504.test.cjs and tests/test_fiscal_periods_1504.py
 * pin the two to the same table, tests/fixtures/fiscal_periods_1504.json.
 *
 * Dates are local Date objects at midnight, built from their parts, so a
 * daylight-saving change never moves a day.
 */
const FiscalCalendar = {
    WEEKDAYS: ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'],
    PERIOD_WEEKS: {
        periods_13: [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4],
        '445': [4, 4, 5, 4, 4, 5, 4, 4, 5, 4, 4, 5],
        '454': [4, 5, 4, 4, 5, 4, 4, 5, 4, 4, 5, 4],
        '544': [5, 4, 4, 5, 4, 4, 5, 4, 4, 5, 4, 4],
    },
    MONTH_NAMES: ['January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December'],
    DAY_NAMES: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],

    // The rule from the settings (strings), forgiving as from_settings is.
    fromSettings(s) {
        s = s || {};
        const whole = (v, lo, hi, d) => {
            const n = parseInt(String(v == null ? '' : v).trim(), 10);
            return (n >= lo && n <= hi) ? n : d;
        };
        let scheme = String(s.fiscal_calendar || 'months').trim();
        if (!(scheme in FiscalCalendar.PERIOD_WEEKS)) scheme = 'months';
        const wd = FiscalCalendar.WEEKDAYS.indexOf(String(s.fiscal_year_end_weekday || '').trim().toLowerCase());
        const rule = String(s.fiscal_year_end_rule || '').trim().toLowerCase();
        const count = scheme === 'months' ? 12 : FiscalCalendar.PERIOD_WEEKS[scheme].length;
        const extra = whole(s.fiscal_extra_week_period, 1, count, null);
        return {
            scheme,
            startMonth: whole(s.fiscal_year_start_month, 1, 12, 1),
            endWeekday: wd >= 0 ? wd : 5,  // 0 = Monday, as Python's weekday()
            endMonth: whole(s.fiscal_year_end_month, 1, 12, 12),
            endRule: rule === 'nearest' ? 'nearest' : 'last',
            extraWeek: extra,
        };
    },

    isWeeks(cal) { return cal.scheme in FiscalCalendar.PERIOD_WEEKS; },

    _addDays(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); },
    _pyWeekday(d) { return (d.getDay() + 6) % 7; },
    _days(a, b) { return Math.round((Date.UTC(b.getFullYear(), b.getMonth(), b.getDate()) - Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())) / 86400000); },

    // The last day of the period year named `year` (fiscal_calendar.year_end_in).
    yearEndIn(cal, year) {
        const last = new Date(year, cal.endMonth, 0);  // the month's last day
        if (cal.endRule === 'nearest') {
            const ahead = (cal.endWeekday - FiscalCalendar._pyWeekday(last) + 7) % 7;
            return FiscalCalendar._addDays(last, ahead > 3 ? ahead - 7 : ahead);
        }
        return FiscalCalendar._addDays(last, -((FiscalCalendar._pyWeekday(last) - cal.endWeekday + 7) % 7));
    },

    // [first day, last day] of the fiscal year containing `on` (a Date).
    yearBounds(cal, on) {
        const day = new Date(on.getFullYear(), on.getMonth(), on.getDate());
        if (!FiscalCalendar.isWeeks(cal)) {
            const m0 = cal.startMonth - 1;
            const y = day.getMonth() >= m0 ? day.getFullYear() : day.getFullYear() - 1;
            return [new Date(y, m0, 1), new Date(y + 1, m0, 0)];
        }
        for (const y of [day.getFullYear() - 1, day.getFullYear(), day.getFullYear() + 1]) {
            const end = FiscalCalendar.yearEndIn(cal, y);
            const start = FiscalCalendar._addDays(FiscalCalendar.yearEndIn(cal, y - 1), 1);
            if (start <= day && day <= end) return [start, end];
        }
        throw new Error('unreachable');
    },

    yearWeeks(cal, on) {
        if (!FiscalCalendar.isWeeks(cal)) return null;
        const [s, e] = FiscalCalendar.yearBounds(cal, on);
        return Math.floor((FiscalCalendar._days(s, e) + 1) / 7);
    },

    // fiscal_calendar.year_label
    yearLabel(start, end) {
        const days = FiscalCalendar._days(start, end) + 1;
        if (days === 364 || days === 371) return `FY${FiscalCalendar._addDays(end, -3).getFullYear()}`;
        return start.getFullYear() === end.getFullYear() ? String(end.getFullYear()) : `FY${end.getFullYear()}`;
    },

    _long(d) {
        return `${FiscalCalendar.DAY_NAMES[d.getDay()]}, ${FiscalCalendar.MONTH_NAMES[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
    },

    // fiscal_calendar.describe_year, word for word.
    describeYear(cal, on) {
        const [s, e] = FiscalCalendar.yearBounds(cal, on);
        const head = `Fiscal year ${FiscalCalendar.yearLabel(s, e)} runs from ${FiscalCalendar._long(s)} through ${FiscalCalendar._long(e)}`;
        if (!FiscalCalendar.isWeeks(cal)) return head + '.';
        const weeks = FiscalCalendar.yearWeeks(cal, on);
        const cut = cal.scheme === 'periods_13'
            ? '13 four-week periods'
            : `12 periods (${cal.scheme.split('').join('-')}) in four quarters`;
        let sentence = `${head}: ${weeks} weeks in ${cut}.`;
        if (weeks === 53) {
            const extra = cal.extraWeek || FiscalCalendar.PERIOD_WEEKS[cal.scheme].length;
            sentence += ` Period ${extra} has the 53rd week.`;
        }
        return sentence;
    },
};

if (typeof module !== 'undefined' && module.exports) module.exports = { FiscalCalendar };
