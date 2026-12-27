/**
 * Budget vs Actual — spreadsheet-style budget entry with variance reporting
 * Phase 10: Quick Wins + Medium Effort Features
 */
const BudgetsPage = {
    _year: new Date().getFullYear(),
    // On a period fiscal calendar (#1504) the year is the fiscal year's name
    // (FY2026 is 2026): set from the company's fiscal year on the first
    // draw unless a year was chosen (the arrows, a saved report's year).
    _fyChosen: false,
    // A period company looking at its monthly budgets from before the
    // calendar changed (read only), rather than its budgets by period.
    _showMonthly: false,

    // The company's fiscal calendar as GET /api/settings gives it, or null.
    _calendarInfo() {
        return (typeof App !== 'undefined' && App.settings && App.settings.fiscal_calendar_info) || null;
    },

    // True on a period fiscal calendar (13 four-week periods, 4-4-5, ...).
    byPeriod() {
        const info = BudgetsPage._calendarInfo();
        return !!(info && info.is_weeks);
    },

    // The first month of the fiscal year on a Months calendar, 1-12: the
    // month the company's fiscal year starts on (Settings), 1 when unknown.
    fiscalStartMonth() {
        const info = BudgetsPage._calendarInfo();
        const start = info && info.this_year && info.this_year.start;
        let m = start ? parseInt(String(start).split('-')[1], 10) : NaN;
        if (!Number.isFinite(m)) m = parseInt((typeof App !== 'undefined' && App.settings && App.settings.fiscal_year_start_month) || '1', 10);
        return m >= 1 && m <= 12 ? m : 1;
    },

    // True for a company on Months whose fiscal year starts after January
    // (#1517): its budgets are read by fiscal year, in place by month.
    byFiscalMonths() {
        return !BudgetsPage.byPeriod() && BudgetsPage.fiscalStartMonth() !== 1;
    },

    // The year's name as the page and its dialogs say it: "FY2027" on a
    // fiscal-year company, the calendar year ("2026") otherwise.
    yearLabel(year = BudgetsPage._year) {
        return BudgetsPage.byFiscalMonths() ? `FY${year}` : String(year);
    },

    // The fiscal year this is, by its name: "FY2026" is 2026.
    thisFiscalYear(info) {
        const label = info && info.this_year && info.this_year.label;
        const n = parseInt(String(label || '').replace(/^FY/, ''), 10);
        return Number.isFinite(n) ? n : new Date().getFullYear();
    },

    _pickFiscalYear() {
        if (!BudgetsPage._fyChosen) {
            BudgetsPage._year = BudgetsPage.thisFiscalYear(BudgetsPage._calendarInfo());
            BudgetsPage._fyChosen = true;
        }
        return BudgetsPage._year;
    },

    // A period's dates without the years, for the second header line:
    // "Feb 22–Mar 21", "Mar 1–28". start, end: "YYYY-MM-DD".
    shortDates(start, end) {
        const MON = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
        const [, sm, sd] = String(start).split('-').map(Number);
        const [, em, ed] = String(end).split('-').map(Number);
        return sm === em ? `${MON[sm - 1]} ${sd}–${ed}` : `${MON[sm - 1]} ${sd}–${MON[em - 1]} ${ed}`;
    },

    // What one period cell saves: {account_id, year, period, amount}, or
    // null when there is nothing to save. A cell that held an amount and was
    // cleared saves 0, so a budget can be taken back out; an empty cell that
    // held nothing saves nothing.
    periodItem(cell, year) {
        const raw = String(cell.value == null ? '' : cell.value).trim();
        const had = String(cell.dataset.was || '').trim() !== '';
        let val = raw === '' ? 0 : parseFloat(raw);
        if (isNaN(val)) return null;
        if (val === 0 && !had) return null;
        return {
            account_id: parseInt(cell.dataset.acct, 10),
            year,
            period: parseInt(cell.dataset.period, 10),
            amount: val,
        };
    },

    // What one month cell saves: {account_id, year, month, amount}, or
    // null when there is nothing to save. A cell that held an amount and was
    // cleared or set to 0 saves 0, so a budget can be taken back out; an
    // empty cell that held nothing saves nothing. A cell of a fiscal year
    // (#1517) carries the calendar year of its own month (data-year), and
    // that is the year it saves under.
    monthItem(cell, year) {
        if (cell.dataset.year) year = parseInt(cell.dataset.year, 10);
        const raw = String(cell.value == null ? '' : cell.value).trim();
        const had = String(cell.dataset.was || '').trim() !== '';
        let val = raw === '' ? 0 : parseFloat(raw);
        if (isNaN(val)) return null;
        if (val === 0 && !had) return null;
        return {
            account_id: parseInt(cell.dataset.acct, 10),
            year,
            month: parseInt(cell.dataset.month, 10),
            amount: val,
        };
    },

    // A row's total: the sum of its cells' amounts, to the cent.
    rowTotal(values) {
        let cents = 0;
        for (const v of values) {
            const n = parseFloat(v);
            if (!isNaN(n)) cents += Math.round(n * 100);
        }
        return cents / 100;
    },

    retotal(input) {
        const acct = input.dataset.acct;
        const cells = [...document.querySelectorAll(`.budget-cell[data-acct="${acct}"]`)];
        const out = document.querySelector(`.budget-total[data-total-for="${acct}"]`);
        if (out) out.textContent = formatCurrency(BudgetsPage.rowTotal(cells.map(c => c.value)));
    },

    async render() {
        if (BudgetsPage.byPeriod()) return BudgetsPage.renderPeriods();
        if (BudgetsPage.byFiscalMonths()) return BudgetsPage.renderFiscalMonths();
        const year = BudgetsPage._year;
        const accounts = await API.get('/accounts');
        const budgetAccounts = accounts.filter(a => ['expense', 'income', 'cogs'].includes(a.account_type));
        const budgets = await API.get(`/budgets?year=${year}`);

        // Build lookup: account_id -> { month: amount }
        const budgetMap = {};
        for (const b of budgets) {
            if (!budgetMap[b.account_id]) budgetMap[b.account_id] = {};
            budgetMap[b.account_id][b.month] = b.amount;
        }

        const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];

        // A sub-account by its path, "Payroll Expenses: Taxes", as the
        // reports name it: a QuickBooks import names it by its leaf (#813).
        const path = App._accountTree(accounts).path;
        let rows = '';
        for (const acct of budgetAccounts) {
            const words = accountLabel(acct, path(acct), ' ');
            rows += `<tr data-acct="${acct.id}">
                <td class="budget-acct" title="${words}">${words}</td>`;
            for (let m = 1; m <= 12; m++) {
                const val = budgetMap[acct.id]?.[m] || '';
                rows += `<td><input type="number" step="0.01" class="budget-cell" data-write data-acct="${acct.id}" data-month="${m}" data-was="${val}"
                    value="${val}" style="width:70px; padding:2px 4px; font-size:11px; text-align:right;"></td>`;
            }
            rows += '</tr>';
        }

        return `
            <div class="page-header">
                <h2>Budget vs Actual</h2>
                <div class="btn-group">
                    <button class="btn btn-secondary" onclick="BudgetsPage.changeYear(-1)">&laquo; ${year-1}</button>
                    <span style="padding:6px 12px; font-weight:700;">${year}</span>
                    <button class="btn btn-secondary" onclick="BudgetsPage.changeYear(1)">${year+1} &raquo;</button>
                    <button type="button" class="btn btn-secondary" id="budgets-print-btn" onclick="BudgetsPage.print()"
                        title="Print the ${year} budgets: every account, all twelve months">Print</button>
                    <button class="btn btn-primary" onclick="BudgetsPage.saveAll()">Save All</button>
                    <button class="btn btn-secondary" onclick="BudgetsPage.showVariance()">View Variance</button>
                </div>
            </div>
            <p class="budget-hint" style="font-size:11px; color:var(--text-muted); margin-bottom:8px;">
                Enter monthly budget amounts for each account. Click "Save All" to persist changes.
            </p>
            <div class="table-container table-container--frozen">
                <table class="table--frozen budget-grid">
                    <thead><tr>
                        <th scope="col">Account</th>
                        ${months.map(m => `<th scope="col" class="amount" style="min-width:80px;">${m}</th>`).join('')}
                    </tr></thead>
                    <tbody>${rows || '<tr><td colspan="13">No budgetable accounts found</td></tr>'}</tbody>
                </table>
            </div>`;
    },

    // The Budgets page on a period fiscal calendar (#1504): one column per
    // fiscal period of the fiscal year, headed by its name with its dates on
    // a second line (and in full on hover), and the row's total. Monthly
    // budgets from before the calendar changed are kept as entered: a note
    // says so and shows them, read only.
    async renderPeriods() {
        const year = BudgetsPage._pickFiscalYear();
        if (BudgetsPage._showMonthly) return BudgetsPage.renderMonthlyKept(year);
        const [accounts, cal, budgets] = await Promise.all([
            API.get('/accounts'),
            API.get(`/budgets/calendar?year=${encodeURIComponent(year)}`),
            API.get(`/budgets?year=${encodeURIComponent(year)}&basis=period`),
        ]);
        const budgetAccounts = accounts.filter(a => ['expense', 'income', 'cogs'].includes(a.account_type));
        const budgetMap = {};
        for (const b of budgets) {
            if (b.period == null) continue;
            if (!budgetMap[b.account_id]) budgetMap[b.account_id] = {};
            budgetMap[b.account_id][b.period] = b.amount;
        }
        const periods = cal.periods || [];
        const path = App._accountTree(accounts).path;
        let rows = '';
        for (const acct of budgetAccounts) {
            const words = accountLabel(acct, path(acct), ' ');
            const mine = budgetMap[acct.id] || {};
            rows += `<tr data-acct="${acct.id}">
                <td class="budget-acct" title="${words}">${words}</td>`;
            for (const p of periods) {
                const val = mine[p.number] ?? '';
                rows += `<td><input type="number" step="0.01" class="budget-cell" data-write data-acct="${acct.id}" data-period="${p.number}" data-was="${val}"
                    aria-label="${words}, ${p.name} (${p.dates})" oninput="BudgetsPage.retotal(this)"
                    value="${val}" style="width:70px; padding:2px 4px; font-size:11px; text-align:right;"></td>`;
            }
            const total = BudgetsPage.rowTotal(periods.map(p => mine[p.number]));
            rows += `<td class="amount budget-total" data-total-for="${acct.id}" style="font-weight:600;">${formatCurrency(total)}</td>`;
            rows += '</tr>';
        }
        const head = periods.map(p => {
            const full = `${p.name}: ${p.dates} (${p.weeks} weeks)`;
            return `<th scope="col" class="amount" style="min-width:80px;" title="${full}">${p.name}<br><span class="budget-period-dates" style="font-weight:400; font-size:10px;">${BudgetsPage.shortDates(p.start_date, p.end_date)}</span></th>`;
        }).join('');
        const label = cal.label;
        const monthly = cal.monthly_in_year
            ? `<p class="budget-monthly-note" role="note" style="font-size:12px; margin-bottom:8px;">
                Monthly budgets for January to December ${year} were entered before this company's fiscal calendar changed to ${cal.scheme_name}.
                They are kept as entered, by calendar month, and are not converted into periods; the grid below is ${label}'s budget by period.
                <button type="button" class="btn btn-sm btn-secondary" id="budgets-show-monthly" onclick="BudgetsPage.showMonthly(true)">Show the ${year} monthly budgets</button>
            </p>`
            : '';
        return `
            <div class="page-header">
                <h2>Budget vs Actual</h2>
                <div class="btn-group">
                    <button class="btn btn-secondary" onclick="BudgetsPage.changeYear(-1)" aria-label="Previous fiscal year, FY${year - 1}">&laquo; FY${year - 1}</button>
                    <span style="padding:6px 12px; font-weight:700;">${label}</span>
                    <button class="btn btn-secondary" onclick="BudgetsPage.changeYear(1)" aria-label="Next fiscal year, FY${year + 1}">FY${year + 1} &raquo;</button>
                    <button type="button" class="btn btn-secondary" id="budgets-print-btn" onclick="BudgetsPage.print()"
                        title="Print the ${label} budgets: every account, all ${periods.length} periods">Print</button>
                    <button class="btn btn-primary" onclick="BudgetsPage.saveAll()">Save All</button>
                    <button class="btn btn-secondary" onclick="BudgetsPage.showVariance()">View Variance</button>
                </div>
            </div>
            <p class="budget-hint" style="font-size:11px; color:var(--text-muted); margin-bottom:8px;">
                ${escapeHtml(cal.sentence || '')} Enter a budget amount for each account and fiscal period. Click "Save All" to persist changes.
            </p>
            ${monthly}
            <div class="table-container table-container--frozen">
                <table class="table--frozen budget-grid">
                    <thead><tr>
                        <th scope="col">Account</th>
                        ${head}
                        <th scope="col" class="amount" style="min-width:90px;">Total</th>
                    </tr></thead>
                    <tbody>${rows || `<tr><td colspan="${periods.length + 2}">No budgetable accounts found</td></tr>`}</tbody>
                </table>
            </div>`;
    },

    // The Budgets page for a company on Months whose fiscal year starts
    // after January (#1517): the fiscal year by its name on the arrows, its
    // twelve months in fiscal order, each headed by its month with the
    // calendar year it is stored under on a second line, and the row's
    // total. Budgets stay stored by calendar month: each box reads and
    // saves its own month of its own calendar year, so a budget entered by
    // calendar year shows up in the fiscal years its months belong to.
    async renderFiscalMonths() {
        const year = BudgetsPage._pickFiscalYear();
        const [accounts, cal, budgets] = await Promise.all([
            API.get('/accounts'),
            API.get(`/budgets/calendar?fiscal_year=${encodeURIComponent(year)}`),
            API.get(`/budgets?fiscal_year=${encodeURIComponent(year)}`),
        ]);
        const budgetAccounts = accounts.filter(a => ['expense', 'income', 'cogs'].includes(a.account_type));
        const budgetMap = {};
        for (const b of budgets) {
            if (b.month == null) continue;
            if (!budgetMap[b.account_id]) budgetMap[b.account_id] = {};
            budgetMap[b.account_id][`${b.year}-${b.month}`] = b.amount;
        }
        const months = cal.months || [];
        const path = App._accountTree(accounts).path;
        let rows = '';
        for (const acct of budgetAccounts) {
            const words = accountLabel(acct, path(acct), ' ');
            const mine = budgetMap[acct.id] || {};
            rows += `<tr data-acct="${acct.id}">
                <td class="budget-acct" title="${words}">${words}</td>`;
            for (const mo of months) {
                const val = mine[`${mo.year}-${mo.month}`] ?? '';
                rows += `<td><input type="number" step="0.01" class="budget-cell" data-write data-acct="${acct.id}" data-year="${mo.year}" data-month="${mo.month}" data-was="${val}"
                    aria-label="${words}, ${mo.label}" oninput="BudgetsPage.retotal(this)"
                    value="${val}" style="width:70px; padding:2px 4px; font-size:11px; text-align:right;"></td>`;
            }
            const total = BudgetsPage.rowTotal(months.map(mo => mine[`${mo.year}-${mo.month}`]));
            rows += `<td class="amount budget-total" data-total-for="${acct.id}" style="font-weight:600;">${formatCurrency(total)}</td>`;
            rows += '</tr>';
        }
        const head = months.map(mo => `<th scope="col" class="amount" style="min-width:80px;" title="${mo.label}">${mo.name}<br><span class="budget-period-dates" style="font-weight:400; font-size:10px;">${mo.year}</span></th>`).join('');
        const label = cal.label || `FY${year}`;
        const first = months[0];
        const last = months[months.length - 1];
        const span = first && last ? `${first.label} to ${last.label}` : label;
        return `
            <div class="page-header">
                <h2>Budget vs Actual</h2>
                <div class="btn-group">
                    <button class="btn btn-secondary" onclick="BudgetsPage.changeYear(-1)" aria-label="Previous fiscal year, FY${year - 1}">&laquo; FY${year - 1}</button>
                    <span style="padding:6px 12px; font-weight:700;">${escapeHtml(label)}</span>
                    <button class="btn btn-secondary" onclick="BudgetsPage.changeYear(1)" aria-label="Next fiscal year, FY${year + 1}">FY${year + 1} &raquo;</button>
                    <button type="button" class="btn btn-secondary" id="budgets-print-btn" onclick="BudgetsPage.print()"
                        title="Print the ${escapeHtml(label)} budgets: every account, all twelve months">Print</button>
                    <button class="btn btn-primary" onclick="BudgetsPage.saveAll()">Save All</button>
                    <button class="btn btn-secondary" onclick="BudgetsPage.showVariance()">View Variance</button>
                </div>
            </div>
            <p class="budget-hint" style="font-size:11px; color:var(--text-muted); margin-bottom:8px;">
                ${escapeHtml(cal.sentence || '')} Enter monthly budget amounts for each account, ${escapeHtml(span)}. Click "Save All" to persist changes.
                Budgets are kept by calendar month: each column reads and saves the month and year at its head, so a budget entered for a calendar year shows up in the fiscal years its months belong to.
            </p>
            <div class="table-container table-container--frozen">
                <table class="table--frozen budget-grid">
                    <thead><tr>
                        <th scope="col">Account</th>
                        ${head}
                        <th scope="col" class="amount" style="min-width:90px;">Total</th>
                    </tr></thead>
                    <tbody>${rows || `<tr><td colspan="${months.length + 2}">No budgetable accounts found</td></tr>`}</tbody>
                </table>
            </div>`;
    },

    // A period company's monthly budgets from before the calendar changed,
    // for calendar year `year`: read only, as entered (#1504).
    async renderMonthlyKept(year) {
        const accounts = await API.get('/accounts');
        const budgetAccounts = accounts.filter(a => ['expense', 'income', 'cogs'].includes(a.account_type));
        const budgets = await API.get(`/budgets?year=${encodeURIComponent(year)}&basis=month`);
        const budgetMap = {};
        for (const b of budgets) {
            if (!budgetMap[b.account_id]) budgetMap[b.account_id] = {};
            budgetMap[b.account_id][b.month] = b.amount;
        }
        const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
        const path = App._accountTree(accounts).path;
        let rows = '';
        for (const acct of budgetAccounts) {
            const words = accountLabel(acct, path(acct), ' ');
            rows += `<tr data-acct="${acct.id}"><td class="budget-acct" title="${words}">${words}</td>`;
            for (let m = 1; m <= 12; m++) {
                const val = budgetMap[acct.id]?.[m];
                rows += `<td class="amount">${val ? formatCurrency(val) : ''}</td>`;
            }
            rows += '</tr>';
        }
        return `
            <div class="page-header">
                <h2>Monthly budgets, ${year}</h2>
                <div class="btn-group">
                    <button type="button" class="btn btn-secondary" id="budgets-back-to-periods" onclick="BudgetsPage.showMonthly(false)">Back to budgets by period</button>
                    <button type="button" class="btn btn-secondary" id="budgets-print-btn" onclick="BudgetsPage.print()"
                        title="Print the ${year} monthly budgets">Print</button>
                    <button class="btn btn-secondary" onclick="BudgetsPage.showVariance()">View Variance</button>
                </div>
            </div>
            <p class="budget-monthly-note" role="note" style="font-size:12px; margin-bottom:8px;">
                These are the monthly budgets for January to December ${year}, entered before this company's fiscal calendar changed to periods.
                They are kept as entered and are read only: they are not converted into periods. A fiscal year on the period calendar takes its own budget by period.
            </p>
            <div class="table-container table-container--frozen">
                <table class="table--frozen budget-grid">
                    <thead><tr>
                        <th scope="col">Account</th>
                        ${months.map(m => `<th scope="col" class="amount" style="min-width:80px;">${m}</th>`).join('')}
                    </tr></thead>
                    <tbody>${rows || '<tr><td colspan="13">No budgetable accounts found</td></tr>'}</tbody>
                </table>
            </div>`;
    },

    showMonthly(on) {
        BudgetsPage._showMonthly = !!on;
        App.navigate('#/budgets');
    },

    // Print (NEW-208): the desktop app has no print menu, so the sheet
    // opens as a page of its own that brings up the print dialog, as a
    // report's Print does (#683) -- the app's document window in the
    // desktop shell, a tab in a browser. Printing reads only: every role.
    printUrl(variance = false) {
        const year = encodeURIComponent(BudgetsPage._year);
        // on a period calendar (#1504): the monthly budgets kept from before
        // it, or Budget vs Actual by quarter, when that is what is showing
        // a fiscal-year company's year is its fiscal year by name (#1517)
        if (BudgetsPage.byFiscalMonths()) {
            return variance ? `/api/budgets/variance/print?fiscal_year=${year}` : `/api/budgets/print?fiscal_year=${year}`;
        }
        let more = '';
        if (BudgetsPage.byPeriod()) {
            if (BudgetsPage._showMonthly) more = '&basis=month';
            else if (variance && BudgetsPage._columns === 'quarter') more = '&columns=quarter';
        }
        return variance ? `/api/budgets/variance/print?year=${year}${more}` : `/api/budgets/print?year=${year}${more}`;
    },

    print(variance = false) {
        window.open(BudgetsPage.printUrl(variance), '_blank');
    },

    _variancePrintButton() {
        return `<div style="text-align:right; margin-bottom:6px; margin-left:auto;">
            <button type="button" class="btn btn-sm btn-secondary" id="budget-variance-print-btn" onclick="BudgetsPage.print(true)"
                title="Print Budget vs Actual for ${BudgetsPage.yearLabel()}">Print</button>
        </div>`;
    },

    changeYear(delta) {
        BudgetsPage._year += delta;
        BudgetsPage._fyChosen = true;
        App.navigate('#/budgets');
    },

    async saveAll() {
        const items = [];
        const sent = [];
        $$('.budget-cell').forEach(input => {
            // a cell of the budget by period (#1504)
            if (input.dataset.period) {
                const item = BudgetsPage.periodItem(input, BudgetsPage._year);
                if (item) { items.push(item); sent.push([input, item]); }
                return;
            }
            const item = BudgetsPage.monthItem(input, BudgetsPage._year);
            if (item) { items.push(item); sent.push([input, item]); }
        });
        try {
            const result = await API.post('/budgets/bulk', items);
            // each saved cell now holds what was saved, so a cell cleared
            // later on the same visit is sent as a clear (#1522)
            for (const [input, item] of sent) {
                input.dataset.was = item.amount === 0 ? '' : String(item.amount);
            }
            toast(`Saved ${result.saved} budget entries`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async showVariance(prefill) {
        if (BudgetsPage.byPeriod() && !BudgetsPage._showMonthly) return BudgetsPage.showPeriodVariance(prefill);
        if (BudgetsPage.byFiscalMonths()) return BudgetsPage.showFiscalMonthsVariance(prefill);
        const year = BudgetsPage._year;
        // the wide dialog (#797): in the 700px one only January to June
        // showed, at any window; twelve months and the Total fit the wide
        // one at a normal window, and scroll under the account column below
        await ReportsPage.openPeriodModal(`Budget vs Actual — ${year}`, 'this_year', async () => {
            const data = await API.get(`/budgets/variance?year=${year}${BudgetsPage.byPeriod() ? '&basis=month' : ''}`);
            // on a period calendar, the kept monthly budgets' note says what
            // they are (#1504); a months calendar's has none
            const note = data.note ? `<p class="budget-variance-note" style="font-size:11px; color:var(--text-muted); margin-bottom:6px;">${escapeHtml(data.note)}</p>` : '';
            if (data.accounts.length === 0) {
                return BudgetsPage._variancePrintButton() + note + '<div class="empty-state"><p>No budgets set for this year. Enter budgets first.</p></div>';
            }
            const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
            // the same frozen account column and month row as the budget grid
            let html = BudgetsPage._variancePrintButton() + note + '<div class="table-container table-container--frozen budget-variance"><div class="budget-variance__sheet">';
            for (const acct of data.accounts) {
                html += `<h3 class="budget-variance__acct">${accountLabel(acct, acct.account_path || acct.account_name, ' — ')}</h3>`;
                html += `<table class="table--frozen budget-variance__table"><thead><tr><th scope="col"></th>`;
                html += months.map(m => `<th scope="col" class="amount">${m}</th>`).join('');
                html += '<th scope="col" class="amount" style="font-weight:700;">Total</th></tr></thead><tbody>';
                html += '<tr><td>Budget</td>';
                html += acct.months.map(m => `<td class="amount">${formatCurrency(m.budget)}</td>`).join('');
                html += `<td class="amount" style="font-weight:700;">${formatCurrency(acct.total_budget)}</td></tr>`;
                html += '<tr><td>Actual</td>';
                html += acct.months.map(m => `<td class="amount">${formatCurrency(m.actual)}</td>`).join('');
                html += `<td class="amount" style="font-weight:700;">${formatCurrency(acct.total_actual)}</td></tr>`;
                html += '<tr style="font-weight:600;"><td>Variance</td>';
                html += acct.months.map(m => {
                    const color = m.variance >= 0 ? 'var(--success)' : 'var(--danger)';
                    return `<td class="amount" style="color:${color}">${formatCurrency(m.variance)}</td>`;
                }).join('');
                const totalColor = acct.total_variance >= 0 ? 'var(--success)' : 'var(--danger)';
                html += `<td class="amount" style="font-weight:700; color:${totalColor}">${formatCurrency(acct.total_variance)}</td></tr>`;
                html += '</tbody></table>';
            }
            html += '</div></div>';
            return html;
        }, "Dates", false, { view: 'budget-vs-actual', params: { year }, prefill, step: false, wide: true, hideDates: true });
    },

    // Budget vs Actual for a fiscal-year company on Months (#1517): the
    // fiscal year's twelve months in fiscal order, each month's budget
    // beside the actuals dated in that month, and the year's total.
    async showFiscalMonthsVariance(prefill) {
        const year = BudgetsPage._pickFiscalYear();
        await ReportsPage.openPeriodModal(`Budget vs Actual — FY${year}`, 'this_year', async () => {
            const data = await API.get(`/budgets/variance?fiscal_year=${encodeURIComponent(year)}`);
            const intro = `<p class="budget-variance-note" style="font-size:11px; color:var(--text-muted); margin-bottom:6px;">${escapeHtml(data.sentence || '')} Each month's budget is compared with the actuals dated in that month.</p>`;
            if (data.accounts.length === 0) {
                return BudgetsPage._variancePrintButton() + intro + '<div class="empty-state"><p>No budgets set for this year. Enter budgets first.</p></div>';
            }
            const head = (data.columns || []).map(c => `<th scope="col" class="amount" title="${c.label}">${c.name}<br><span class="budget-period-dates" style="font-weight:400; font-size:10px;">${c.year}</span></th>`).join('');
            let html = BudgetsPage._variancePrintButton() + intro + '<div class="table-container table-container--frozen budget-variance"><div class="budget-variance__sheet">';
            for (const acct of data.accounts) {
                html += `<h3 class="budget-variance__acct">${accountLabel(acct, acct.account_path || acct.account_name, ' — ')}</h3>`;
                html += `<table class="table--frozen budget-variance__table"><thead><tr><th scope="col"></th>${head}`;
                html += '<th scope="col" class="amount" style="font-weight:700;">Total</th></tr></thead><tbody>';
                html += BudgetsPage.varianceRows({ ...acct, cells: acct.months });
                html += '</tbody></table>';
            }
            html += '</div></div>';
            return html;
        }, "Dates", false, { view: 'budget-vs-actual', params: { fiscal_year: year }, prefill, step: false, wide: true, hideDates: true });
    },

    // The columns Budget vs Actual shows on a period calendar: period or
    // quarter (a scheme with quarters only).
    _columns: 'period',

    // One account's Budget, Actual and Variance rows over the columns.
    varianceRows(acct) {
        const color = (v) => (v >= 0 ? 'var(--success)' : 'var(--danger)');
        let html = '<tr><td>Budget</td>';
        html += acct.cells.map(c => `<td class="amount">${formatCurrency(c.budget)}</td>`).join('');
        html += `<td class="amount" style="font-weight:700;">${formatCurrency(acct.total_budget)}</td></tr>`;
        html += '<tr><td>Actual</td>';
        html += acct.cells.map(c => `<td class="amount">${formatCurrency(c.actual)}</td>`).join('');
        html += `<td class="amount" style="font-weight:700;">${formatCurrency(acct.total_actual)}</td></tr>`;
        html += '<tr style="font-weight:600;"><td>Variance</td>';
        html += acct.cells.map(c => `<td class="amount" style="color:${color(c.variance)}">${formatCurrency(c.variance)}</td>`).join('');
        html += `<td class="amount" style="font-weight:700; color:${color(acct.total_variance)}">${formatCurrency(acct.total_variance)}</td></tr>`;
        return html;
    },

    // Budget vs Actual on a period fiscal calendar (#1504): each period's
    // budget beside the actuals dated in that period, or by fiscal quarter
    // where the scheme has quarters, with the year's total.
    async showPeriodVariance(prefill) {
        const year = BudgetsPage._pickFiscalYear();
        const info = BudgetsPage._calendarInfo() || {};
        const params = { year };
        const asked = prefill && prefill.columns;
        if (asked === 'quarter' || asked === 'period') BudgetsPage._columns = asked;
        if (!info.has_quarters) BudgetsPage._columns = 'period';
        if (BudgetsPage._columns === 'quarter') params.columns = 'quarter';
        const toolbar = info.has_quarters ? `
            <div class="form-group"><label for="budget-variance-columns">Columns</label>
                <select id="budget-variance-columns" data-no-search onchange="BudgetsPage._columns = this.value; ReportsPage.setParam('columns', this.value === 'quarter' ? 'quarter' : '')">
                    <option value="period"${BudgetsPage._columns === 'period' ? ' selected' : ''}>Period</option>
                    <option value="quarter"${BudgetsPage._columns === 'quarter' ? ' selected' : ''}>Quarter</option>
                </select></div>` : '';
        await ReportsPage.openPeriodModal(`Budget vs Actual — FY${year}`, 'this_year', async (_period, _range, p) => {
            const cols = p && p.columns === 'quarter' ? '&columns=quarter' : '';
            const data = await API.get(`/budgets/variance?year=${encodeURIComponent(year)}${cols}`);
            const intro = `<p style="font-size:11px; color:var(--text-muted); margin-bottom:6px;">${escapeHtml(data.sentence || '')} Each period's budget is compared with the actuals dated in that period.</p>`;
            if (data.accounts.length === 0) {
                return BudgetsPage._variancePrintButton() + intro + '<div class="empty-state"><p>No budgets set for this year. Enter budgets first.</p></div>';
            }
            const head = data.columns.map(c => `<th scope="col" class="amount" title="${c.name}: ${c.dates}">${c.name}<br><span class="budget-period-dates" style="font-weight:400; font-size:10px;">${BudgetsPage.shortDates(c.start_date, c.end_date)}</span></th>`).join('');
            let html = BudgetsPage._variancePrintButton() + intro + '<div class="table-container table-container--frozen budget-variance"><div class="budget-variance__sheet">';
            for (const acct of data.accounts) {
                html += `<h3 class="budget-variance__acct">${accountLabel(acct, acct.account_path || acct.account_name, ' — ')}</h3>`;
                html += `<table class="table--frozen budget-variance__table"><thead><tr><th scope="col"></th>${head}`;
                html += '<th scope="col" class="amount" style="font-weight:700;">Total</th></tr></thead><tbody>';
                html += BudgetsPage.varianceRows(acct);
                html += '</tbody></table>';
            }
            html += '</div></div>';
            return html;
        }, "Dates", false, { view: 'budget-vs-actual', params, prefill, step: false, wide: true, toolbar, hideDates: true });
    },
};
