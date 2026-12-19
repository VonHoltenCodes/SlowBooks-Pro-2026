// The dashboard's month cards and the Analytics period choices on a period
// fiscal calendar (#1504, part 5), and the same cards on months as before.
// Run with: node --test tests/js/period_cards_1504.test.cjs
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const vm = require('vm');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const stripTags = (s) => { let prev; s = String(s); do { prev = s; s = s.replace(/<[^>]*>/g, ''); } while (s !== prev); return s; };

function load(file, extra) {
  const ctx = {
    console,
    window: {},
    document: { addEventListener: () => {}, documentElement: { getAttribute: () => 'light' } },
    escapeHtml: (s) => String(s), T: (s) => s,
    Terms: { text: (s) => s, isNonprofit: () => false },
    formatCurrency: (n) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n || 0),
    compactMoney: (n) => '$' + Math.round(n),
    todayISO: () => '2026-06-20',
    setTimeout: () => {},
    ReportsPage: {
      viewUrl: (name, params) => {
        const q = new URLSearchParams();
        for (const [k, v] of Object.entries(params || {})) if (v && !(k === 'period' && v === 'custom')) q.set(k, v);
        return `#/reports/${name}?${q}`;
      },
      getDateRange: () => ({ start: '2026-06-01', end: '2026-06-30' }),
      defaultPeriod: () => 'this_year_to_date',
    },
    ...extra,
  };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(ROOT, file), 'utf8') + '\nthis.__page = typeof DashboardPage !== "undefined" ? DashboardPage : AnalyticsPage;', ctx);
  return ctx.__page;
}

const pt = (n, fy, extra) => ({ month: `P${n}`, year: fy, label: `Period ${n}, ${fy}`, start: '2026-06-14', end: '2026-07-11', ...extra });

test('the P&L card on a period calendar: this period, last, and last year', () => {
  const D = load('app/static/js/dashboard.js');
  const html = D.renderers.pnl_month({
    unit: 'period',
    this_period: pt(7, 'FY2026', { income: 400, expenses: 25, net: 375 }),
    last_period: pt(6, 'FY2026', { income: 300, expenses: 50, net: 250 }),
    same_period_last_year: pt(7, 'FY2025', { income: 80, expenses: 5, net: 75 }),
    net_change: 125,
    net_change_from_last_year: 300,
  });
  const text = stripTags(html);
  for (const label of ['Period 7, FY2026', 'Period 6, FY2026', 'Period 7, FY2025']) assert.ok(text.includes(label), label);
  assert.ok(text.includes('▲ $125.00 vs last period'));
  assert.ok(text.includes('▲ $300.00 vs the same period last year'));
  assert.ok(!/month/i.test(text), text);
  // the link is the period's own dates
  assert.ok(html.includes('#/reports/profit-loss?start_date=2026-06-14&end_date=2026-07-11'), html);
});

test('the P&L card on months reads as before', () => {
  const D = load('app/static/js/dashboard.js');
  const html = D.renderers.pnl_month({
    this_month: { label: 'June 2026', income: 1, expenses: 0, net: 1 },
    last_month: { label: 'May 2026', income: 0, expenses: 0, net: 0 },
    net_change: 1,
  });
  assert.ok(stripTags(html).includes('vs last month'));
  assert.ok(html.includes('start_date=2026-06-01&end_date=2026-06-30'));
});

test('the trend strips and the balance sheet trend name periods', () => {
  const D = load('app/static/js/dashboard.js');
  const ytd = D.renderers.pnl_ytd({
    unit: 'period', year: 'FY2026', income: 1, expenses: 0, net: 1,
    months: [pt(1, 'FY2026', { net: 1, cumulative: 1 })],
  });
  assert.ok(stripTags(ytd).includes('cumulative net by period'));
  assert.ok(ytd.includes('title="Period 1, FY2026 cumulative: $1.00"'));
  const months = D.renderers.pnl_ytd({ year: '2026', income: 1, expenses: 0, net: 1, months: [{ month: 'Jan', net: 1, cumulative: 1 }] });
  assert.ok(stripTags(months).includes('cumulative net by month'));
  assert.ok(months.includes('title="Jan cumulative: $1.00"'));

  const rev = D.renderers.monthly_revenue({ unit: 'period', months: [pt(13, 'FY2025', { amount: 5 })] });
  assert.ok(rev.includes('title="Period 13, FY2025: $5.00"'));
  assert.ok(stripTags(rev).includes('P13'));
  const revMonths = D.renderers.monthly_revenue({ months: [{ month: 'Jun', year: 2026, amount: 5 }] });
  assert.ok(revMonths.includes('title="Jun 2026: $5.00"'));

  const point = { assets: 1, liabilities: 0, equity: 1 };
  const bs = D.renderers.balance_sheet_trend({ unit: 'period', months: Array.from({ length: 13 }, (_, i) => pt(i + 1, 'FY2026', point)) });
  assert.ok(stripTags(bs).includes('Period-end balances, last 13 periods (this period to date)'));
  const bsMonths = D.renderers.balance_sheet_trend({ months: [{ month: 'Jun', year: 2026, ...point }] });
  assert.ok(stripTags(bsMonths).includes('Month-end balances, last 12 months (this month to date)'));
});

test('Analytics offers the fiscal period, and the fiscal quarter only where there are quarters', () => {
  const info = (extra) => ({ App: { settings: { fiscal_calendar_info: extra } } });
  const values = (html) => [...html.matchAll(/<option value="([a-z_]+)"(?: selected)?>([^<]+)</g)].map((m) => `${m[1]}=${m[2]}`);

  const months = load('app/static/js/analytics.js', info(null));
  assert.deepStrictEqual(values(months._periodOptions('month')), ['month=Month to Date', 'quarter=Quarter to Date', 'year=Year to Date']);
  assert.strictEqual(months._weeksCalendar(), false);

  const p13 = load('app/static/js/analytics.js', info({ is_weeks: true, has_quarters: false }));
  assert.deepStrictEqual(values(p13._periodOptions('period')), [
    'period=Period to Date', 'year=Fiscal Year to Date',
    'month=Calendar Month to Date', 'quarter=Calendar Quarter to Date',
  ]);
  assert.ok(p13._periodOptions('period').includes('<option value="period" selected>'));

  const q445 = load('app/static/js/analytics.js', info({ is_weeks: true, has_quarters: true }));
  assert.ok(values(q445._periodOptions('period')).includes('fiscal_quarter=Fiscal Quarter to Date'));
  assert.strictEqual(q445._weeksCalendar(), true);
  assert.strictEqual(q445._trendSpan({ revenue_trend_unit: 'period', revenue_trend: { a: 1, b: 2 } }), 'Last 2 Periods');
  assert.strictEqual(q445._trendSpan({ revenue_trend: {} }), 'Last 12 Months');
});
