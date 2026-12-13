/**
 * The company's fiscal year in the browser (#1504): a mirror of the year
 * bounds in app/services/fiscal_calendar.py, so a report's fiscal presets
 * and a Balance Sheet drill-down agree with the server on any date, and
 * Settings can say what a year-end rule gives before it is saved.
 *
 * The year is mirrored (its first and last day, its weeks, its name and the
 * sentence Settings shows), and since #1504 part 2 its periods and quarters
 * too, which the report presets and Prev / Next read for any year.
 * tests/js/fiscal_calendar_1504.test.cjs and tests/test_fiscal_periods_1504.py
 * pin the two to the same table, tests/fixtures/fiscal_periods_1504.json; the
 * periods and quarters to tests/fixtures/fiscal_report_periods_1504.json
 * (tests/js/reports_by_period_1504.test.cjs, tests/test_reports_by_period_1504.py).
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
    // Each scheme's name: fiscal_calendar.SCHEME_NAMES word for word
    // (tests/test_fiscal_periods_1504.py pins the two equal). Settings'
    // choices and its locked sentence read them.
    SCHEME_NAMES: {
        months: 'Months',
        periods_13: '13 four-week periods',
        '445': '4-4-5 (12 periods, quarters of 4, 4 and 5 weeks)',
        '454': '4-5-4 (12 periods, quarters of 4, 5 and 4 weeks)',
        '544': '5-4-4 (12 periods, quarters of 5, 4 and 4 weeks)',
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

    // ── periods and quarters (#1504, part 2) ──────────────────────────
    // The report presets (This Period, Last Fiscal Quarter, …) and Prev /
    // Next read these. They mirror fiscal_calendar.periods and quarters,
    // pinned to them by tests/fixtures/fiscal_report_periods_1504.json.

    // The periods of the fiscal year containing `on`: [{number, start,
    // end, quarter, weeks}] (fiscal_calendar.periods). In a 53-week year
    // the period that takes the extra week is a week longer.
    periods(cal, on) {
        const [ys, ye] = FiscalCalendar.yearBounds(cal, on);
        const out = [];
        if (!FiscalCalendar.isWeeks(cal)) {
            for (let n = 1; n <= 12; n++) {
                const s = new Date(ys.getFullYear(), ys.getMonth() + n - 1, 1);
                const e = new Date(s.getFullYear(), s.getMonth() + 1, 0);
                out.push({ number: n, start: s, end: e, quarter: Math.floor((n - 1) / 3) + 1, weeks: null });
            }
            return out;
        }
        const weeks = FiscalCalendar.PERIOD_WEEKS[cal.scheme].slice();
        if (Math.floor((FiscalCalendar._days(ys, ye) + 1) / 7) === 53) weeks[(cal.extraWeek || weeks.length) - 1] += 1;
        const quarters = weeks.length === 12;
        let s = ys;
        weeks.forEach((w, i) => {
            const e = FiscalCalendar._addDays(s, 7 * w - 1);
            out.push({ number: i + 1, start: s, end: e, quarter: quarters ? Math.floor(i / 3) + 1 : null, weeks: w });
            s = FiscalCalendar._addDays(e, 1);
        });
        return out;
    },

    // The period containing `on` (fiscal_calendar.period_of).
    periodOf(cal, on) {
        const day = new Date(on.getFullYear(), on.getMonth(), on.getDate());
        return FiscalCalendar.periods(cal, day).find(p => p.start <= day && day <= p.end);
    },

    // The fiscal year's quarters as [{number, start, end}], or null on a
    // scheme without them, 13 four-week periods (fiscal_calendar.quarters).
    quarters(cal, on) {
        const ps = FiscalCalendar.periods(cal, on);
        if (ps.length !== 12) return null;
        return [0, 1, 2, 3].map(q => ({ number: q + 1, start: ps[3 * q].start, end: ps[3 * q + 2].end }));
    },

    // [first day, last day] of the period, fiscal quarter or fiscal year
    // (unit 'period', 'quarter', 'year') containing `on`; null for a
    // quarter on a scheme without quarters.
    unitBounds(cal, on, unit) {
        if (unit === 'year') return FiscalCalendar.yearBounds(cal, on);
        if (unit === 'quarter') {
            const day = new Date(on.getFullYear(), on.getMonth(), on.getDate());
            const qs = FiscalCalendar.quarters(cal, day);
            const q = qs && qs.find(x => x.start <= day && day <= x.end);
            return q ? [q.start, q.end] : null;
        }
        const p = FiscalCalendar.periodOf(cal, on);
        return [p.start, p.end];
    },

    // `on` moved `n` periods, fiscal quarters or fiscal years (negative
    // back): the same count of days into the unit it lands in, a unit's
    // last day staying its last, and a day past a shorter unit's end
    // stopping at that end (a 4-week period next to a 5-week one).
    shift(cal, on, unit, n) {
        let [s, e] = FiscalCalendar.unitBounds(cal, on, unit);
        const offset = FiscalCalendar._days(s, on);
        const atEnd = FiscalCalendar._days(on, e) === 0;
        for (let i = 0; i < Math.abs(n); i++) {
            [s, e] = FiscalCalendar.unitBounds(cal, n > 0 ? FiscalCalendar._addDays(e, 1) : FiscalCalendar._addDays(s, -1), unit);
        }
        if (atEnd) return e;
        const moved = FiscalCalendar._addDays(s, offset);
        return moved > e ? e : moved;
    },

    // How many whole periods or fiscal quarters `start`..`end` (Dates)
    // is, as a step for Prev / Next: {unit, count}, or null when the range
    // is not whole units. Quarters and years are tried first, so a fiscal
    // quarter steps a quarter and a fiscal year a year.
    wholeUnits(cal, start, end) {
        for (const unit of ['year', 'quarter', 'period']) {
            const first = FiscalCalendar.unitBounds(cal, start, unit);
            if (!first || FiscalCalendar._days(first[0], start) !== 0) continue;
            let count = 0;
            let b = first;
            while (b && FiscalCalendar._days(b[1], end) > 0) {
                b = FiscalCalendar.unitBounds(cal, FiscalCalendar._addDays(b[1], 1), unit);
                count++;
            }
            if (b && FiscalCalendar._days(b[1], end) === 0) return { unit, count: count + 1 };
        }
        return null;
    },
};

if (typeof module !== 'undefined' && module.exports) module.exports = { FiscalCalendar };
