/**
 * Reports — every report is plain SQL on the backend; this viewer
 * renders the tables, print/PDF is WeasyPrint server-side.
 */
const ReportsPage = {
    // Every report view by its address name: #/reports/<name>?<params>
    // (R7, docs/dev/report-views.md). `open(params)` is what the address
    // runs, with the query as a plain object of strings; `label` names the
    // view on a "Back to …" button (a string, or a function returning the
    // term, where nonprofit vocabulary renames it); `asOf: true` marks a
    // view dated by one as_of_date rather
    // than a range; `keep` lists the drill-down params (beyond the dates)
    // that ride on the way back to the view. A saved report's report_type
    // is the name with underscores (profit_loss ↔ profit-loss), so saving
    // and reopening round-trip through the same address.
    _VIEWS: {
        'profit-loss':          { label: () => T('Profit & Loss'),      open: (p) => ReportsPage.profitLoss(p) },
        'balance-sheet':        { label: () => T('Balance Sheet'),      open: (p) => ReportsPage.balanceSheet(p), asOf: true },
        'profit-loss-detail':   { label: () => `${T('Profit & Loss')} Detail`, open: (p) => ReportsPage.profitLossDetail(p) },
        'profit-loss-by-class': { label: () => T('P&L by Class'),       open: (p) => ReportsPage.profitLossByClass(p) },
        'profit-loss-class':    { label: () => T('Profit & Loss'),      open: (p) => ReportsPage.profitLossOfClass(p.class_id, null, p, p.from || null), keep: ['class_id'] },
        'profit-loss-unclassified': { label: () => `${T('P&L')} Unclassified`, open: (p) => ReportsPage.profitLossUnclassified(p) },
        'profit-loss-by-job':   { label: () => `${T('P&L')} by ${T('Job')}`, open: (p) => ReportsPage.profitLossByJob(p) },
        // Combined reports (#1983): a column for each company file this
        // install keeps; offered only where there are several
        'combined-profit-loss': { label: () => `Combined ${T('Profit & Loss')}`, open: (p) => ReportsPage.combinedProfitLoss(p) },
        'combined-balance-sheet': { label: () => `Combined ${T('Balance Sheet')}`, open: (p) => ReportsPage.combinedBalanceSheet(p), asOf: true },
        'account-transactions': { label: 'Drill-down',         open: (p) => (p.section || p.family)
            ? ReportsPage.openSetDrillDown({ section: p.section, family: p.family }, null, p.start_date, p.end_date, p.class_id || null, null, p.from || null, { job_id: p.job_id, period: p.period || null, exclude_adjusting: p.exclude_adjusting, basis: p.basis || '' })
            : (ReportsPage._addrBasis = p.basis || '', ReportsPage.openDrillDown(p.account_id, null, p.start_date, p.end_date, p.class_id || null, null, p.from || null, { job_id: p.job_id, period: p.period || null })) },
        'ar-aging':             { label: () => T('Accounts Receivable Aging'), open: (p) => ReportsPage.arAging(p), asOf: true },
        'ap-aging':             { label: 'Accounts Payable Aging',    open: (p) => ReportsPage.apAging(p), asOf: true },
        'sales-tax':            { label: 'Sales Tax Report',   open: (p) => ReportsPage.salesTax(p) },
        'general-ledger':       { label: 'General Ledger',     open: (p) => ReportsPage.generalLedger(p), keep: ['class_id'] },
        'income-by-customer':   { label: () => T('Income by Customer'), open: (p) => ReportsPage.incomeByCustomer(p) },
        'past-customers':       { label: () => Terms.text('Past customers'), open: (p) => ReportsPage.pastCustomers(p) },
        'sales-by-item':        { label: 'Sales by Item',      open: (p) => ReportsPage.salesByItem(p) },
        'purchases-by-item':    { label: 'Purchases by Item',  open: (p) => ReportsPage.purchasesByItem(p) },
        'item-lines':           { label: 'Item Lines',         open: (p) => ReportsPage.itemLines(p) },
        'trial-balance':        { label: 'Trial Balance',      open: (p) => ReportsPage.trialBalance(p) },
        'books-check':          { label: 'Books Check',        open: (p) => ReportsPage.booksCheck(p), asOf: true },
        'books-check-update':   { label: 'Corrected by the update', open: () => ReportsPage.booksCheckUpdate() },
        'adjusting-entries':    { label: 'Adjusting Journal Entries', open: (p) => ReportsPage.adjustingEntries(p) },
        'closing-date-exceptions': { label: 'Closing Date Exceptions', open: (p) => ReportsPage.closingDateExceptions(p) },
        'accountants-package':  { label: "Accountant's Package", open: (p) => ReportsPage.accountantsPackage(p) },
        'reclassify':           { label: 'Reclassify Transactions', open: (p) => ReportsPage.reclassify(p) },
        'possible-duplicates':  { label: 'Possible Duplicates', open: (p) => ReportsPage.possibleDuplicates(p) },
        'cash-flow':            { label: 'Cash Flow Statement', open: (p) => ReportsPage.cashFlow(p) },
        'job-profitability':    { label: () => T('Job Profitability'),  open: (p) => ReportsPage.jobProfitability(p) },
        'job-budget-vs-actual': { label: () => T('Job Budget vs Actual'), open: (p) => ReportsPage.jobBudgetVsActual(p) },
        'unbilled-job-costs':   { label: () => `Unbilled ${T('Job')} Costs`, open: (p) => ReportsPage.unbilledJobCosts(p), asOf: true },
        'wip-schedule':         { label: 'WIP Schedule',       open: (p) => ReportsPage.wipSchedule(p), asOf: true, construction: true },
        'cost-to-complete':     { label: 'Cost to Complete',   open: (p) => ReportsPage.costToComplete(p), asOf: true, construction: true },
        'change-order-log':     { label: 'Change Order Log',   open: (p) => ReportsPage.changeOrderLog(p), asOf: true, construction: true },
        'pending-change-order-log': { label: 'Pending Change Order Log', open: (p) => ReportsPage.pendingChangeOrderLog(p), asOf: true, construction: true, keep: ['job_id', 'log_status'] },
        'buyout':               { label: 'Buyout Report',      open: (p) => ReportsPage.buyoutReport(p), asOf: true, construction: true },
        'job-cost-by-vendor':   { label: () => `${T('Job')} Cost by Vendor`, open: (p) => ReportsPage.jobCostByVendor(p) },
        'equipment-earnings':   { label: 'Equipment Earnings and Cost', open: (p) => ReportsPage.equipmentEarnings(p), construction: true, keep: ['equipment_id', 'include_inactive'] },
        'cost-to-complete-forecast': { label: 'Cost-to-Complete Forecast', open: (p) => ReportsPage.costToCompleteForecast(p), asOf: true, construction: true },
        'commitment-status':    { label: 'Commitment Status',  open: (p) => ReportsPage.commitmentStatus(p), asOf: true, construction: true },
        'field-ticket-log':     { label: 'Field Ticket Log',   open: (p) => ReportsPage.fieldTicketLog(p), asOf: true, construction: true },
        'retainage':            { label: 'Retainage',          open: (p) => ReportsPage.retainage(p), asOf: true, construction: true },
        'compliance':           { label: 'Sub Compliance',     open: (p) => ReportsPage.subCompliance(p), asOf: true, construction: true },
        // Brokerage (#1696): a real estate company's
        'brokerage-agents':     { label: 'Agent Production',   open: (p) => ReportsPage.brokerageAgents(p), realEstate: true },
        'brokerage-pending':    { label: 'Pending Closings',   open: (p) => ReportsPage.brokeragePending(p), realEstate: true },
        'brokerage-sources':    { label: 'Commission by Lead Source or Office', open: (p) => ReportsPage.brokerageSources(p), realEstate: true, keep: ['by'] },
        'brokerage-agent-statement': { label: 'Agent Statement', open: (p) => ReportsPage.brokerageAgentStatement(p), realEstate: true, keep: ['agent_id'] },
        'brokerage-earnest-money': { label: 'Earnest Money by Holder', open: (p) => ReportsPage.brokerageEarnestMoney(p), asOf: true, realEstate: true },
        'brokerage-trust-balances': { label: 'Trust Balances by Deal', open: (p) => ReportsPage.brokerageTrustBalances(p), asOf: true, realEstate: true, keep: ['account_id', 'include_zero'] },
        'brokerage-trust-ledger': { label: 'Trust Ledger', open: (p) => ReportsPage.brokerageTrustLedger(p), realEstate: true, keep: ['deal_id'] },
        'brokerage-trust-reconciliation': { label: 'Three-Way Reconciliation', open: (p) => ReportsPage.brokerageTrustReconciliation(p), asOf: true, realEstate: true, keep: ['account_id'] },
        'brokerage-state-record': { label: 'State Trust Records', open: (p) => ReportsPage.brokerageStateRecord(p), realEstate: true, keep: ['record', 'account_id', 'full_numbers'] },
        'estimate-closing-rate': { label: 'Estimate Closing Rate', open: (p) => ReportsPage.estimateClosingRate(p), keep: ['customer_id', 'job_type', 'before_tax'] },
        'budget-vs-actual':     { label: 'Budget vs Actual',   open: (p) => { if (/^\d{4}$/.test(p.year || '')) { BudgetsPage._year = parseInt(p.year, 10); BudgetsPage._fyChosen = true; } else if (/^\d{4}$/.test(p.fiscal_year || '')) { BudgetsPage._year = parseInt(p.fiscal_year, 10); BudgetsPage._fyChosen = true; } return BudgetsPage.showVariance(p); } },
        'financial-statements': { label: 'Financial Statements Pack', open: (p) => ReportsPage.financialStatementsPdf(p) },
        'fixed-asset-reconciliation': { label: 'Fixed Asset Reconciliation', open: () => ReportsPage.fixedAssetReconciliation() },
        'reconciliation-reports': { label: 'Reconciliation Reports', open: () => ReportsPage.reconciliationReports() },
        'reconciliation-report': { label: 'Reconciliation', open: (p) => ReportsPage.reconciliationReport(p) },
        'customer-statement':   { label: () => T('Customer Statement'), open: () => ReportsPage.customerStatementPicker() },
        '1099-summary':         { label: '1099 Summary',       open: (p) => ReportsPage.report1099(p) },
        'statement-of-financial-position': { label: 'Statement of Financial Position', open: (p) => ReportsPage.statementOfFinancialPosition(p), asOf: true },
        'statement-of-activities':         { label: 'Statement of Activities', open: (p) => ReportsPage.statementOfActivities(p) },
        'fund-balances':        { label: 'Fund Balances',      open: (p) => ReportsPage.fundBalances(p) },
        'functional-expenses':  { label: 'Statement of Functional Expenses', open: (p) => ReportsPage.functionalExpenses(p) },
        'pledges':              { label: 'Pledge Report',      open: (p) => ReportsPage.pledges(p) },
        'giving-statements':    { label: 'Year-End Giving Statements', open: (p) => ReportsPage.givingStatements(p) },
    },

    // The address of a view: '#/reports/<name>?<params>'. Empty values are
    // left out, and so is period=custom — dates alone mean custom, and a
    // preset period (this_month) names what to recompute on a later day.
    viewUrl(name, params) {
        const qs = new URLSearchParams();
        for (const [k, v] of Object.entries(params || {})) {
            if (v === null || v === undefined || v === '') continue;
            if (k === 'period' && v === 'custom') continue;
            qs.set(k, String(v));
        }
        const q = qs.toString();
        return `#/reports/${name}${q ? `?${q}` : ''}`;
    },

    // The registered view of that name, or null. Own names only: a name
    // the registry never had but Object.prototype does ('constructor',
    // '__proto__') opened a drill-down with a "Back to " button going
    // nowhere (R7 review).
    _view(name) {
        return Object.hasOwn(ReportsPage._VIEWS, String(name ?? '')) ? ReportsPage._VIEWS[name] : null;
    },

    // Put the view on the address bar. The same view with other params
    // (the period changed, a filter set) replaces the entry, so Back never
    // walks through every period a user tried; a different view (the
    // Report Center to a report, a report to its drill-down) pushes, so
    // Back returns to it. The pushed entry carries the address it was
    // pushed from in its history.state ({from}), as App.navigate's push
    // does: the entry itself knows where it came from, so Back, Forward,
    // Close and a reload cannot leave a stale note in memory (R7 review),
    // and a replace keeps the state the entry has.
    setAddress(name, params) {
        const url = ReportsPage.viewUrl(name, params);
        const here = location.hash || '#/';
        if (here === url) return;
        if (App.parseHash(here).path === `/reports/${name}`) history.replaceState(history.state, '', url);
        else {
            ReportsPage._leaveFrom();
            history.pushState(App.entryState(here), '', url);
            // the view is a dialog over the page it was pushed from (the
            // Report Center, the Budgets page) — or over whatever the view
            // it hopped from was over: closing it puts that page on the
            // bar (App.dialogClosed, NEW-23)
            App._dialogUnder = App._dialogUnder || here;
        }
        App.dialogAddressed();  // the view's own address: the toolbar's Back follows, live over it (NEW-30)
    },

    // The row a hop leaves from, noted on the view's own history entry
    // (history.state.focus) so that Back puts the keyboard back on it (R9):
    // the row's data-row-key, else its place among the dialog's controls.
    // A page's own row carries a key too (the chart's account links,
    // App.renderAccounts: W-7); the place among the controls is a dialog's
    // alone. Nothing is kept in memory, so Back, Forward and a reload agree.
    // The row left is the element clicked, not the focused one: a click with
    // the mouse does not put focus on a link in WebKit, so focus named
    // whatever had it before (W-7 review). A link or a row that hops passes
    // itself (`from`, its `this`); a hop reached from a click without it
    // (openDrillDown's links) is the element whose click is being handled,
    // the same `this`; anything else (a key, a script) the focused one. A
    // row passed is left from by its keyed link. A click that has the
    // browser open its link somewhere else (Ctrl, ⌘, Shift or Alt held, or
    // not the main button: a new tab or window, a download) leaves nothing
    // here: this page stays, and the note would have pulled focus onto
    // the link at the page's next draw (review).
    _leaveFrom(from) {
        const ev = window.event;
        if (ReportsPage._opensElsewhere(ev)) return;
        let el = (from && from.nodeType === 1) ? from
            : (ev && ev.type === 'click' && ev.currentTarget && ev.currentTarget.nodeType === 1) ? ev.currentTarget
            : document.activeElement;
        if (el && el.tagName === 'TR') el = el.querySelector('[data-row-key]') || el;
        if (!el || !el.closest) return;
        const inDialog = !!el.closest('#modal-body');
        const n = inDialog ? [...document.querySelectorAll('#modal-body a[href], #modal-body button')].indexOf(el) : -1;
        const key = el.getAttribute('data-row-key') || (n >= 0 ? `n:${n}` : null);
        if (!key) return;  // a select, a date, a page's unkeyed control: not a row left from
        history.replaceState({ ...(history.state || {}), focus: key }, '', location.hash || '#/');
    },

    // The click's link is followed by the browser, not here: a modifier
    // or a button other than the main one, on a real link (not the
    // javascript: links whose own click does the hop) whose following no
    // click handler has stopped (the customer page's row links stop it and
    // hop from the row). A new tab is ⌘-click on a Mac and Ctrl-click
    // elsewhere: a Windows or Super key click follows the link here, and
    // on a Mac a Ctrl-click is the context menu's.
    _opensElsewhere(ev) {
        if (!ev || (ev.type !== 'click' && ev.type !== 'auxclick')) return false;
        const newTab = App.isMac() ? ev.metaKey : ev.ctrlKey;
        if (!(newTab || ev.shiftKey || ev.altKey || ev.button !== 0)) return false;
        const a = ev.target && ev.target.closest ? ev.target.closest('a[href]') : null;
        return !!a && !/^\s*javascript:/i.test(a.getAttribute('href')) && !ev.defaultPrevented;
    },

    // Focus back on the row the view was left from, once; a later render
    // of the same view (a period change) leaves focus where the user has
    // it. True when it did. A page's render asks too (App.navigate, with
    // #page-content): a key that is a place among a dialog's controls is
    // not its to use, and is left for the dialog that opens over it.
    _refocusRow(root) {
        const key = history.state && history.state.focus;
        if (!key || !root) return false;
        if (key.startsWith('n:') && !root.closest('#modal-body')) return false;
        const el = key.startsWith('n:')
            ? document.querySelectorAll('#modal-body a[href], #modal-body button')[parseInt(key.slice(2), 10)]
            : root.querySelector(`[data-row-key="${CSS.escape(key)}"]`);
        if (!el) return false;
        history.replaceState({ ...history.state, focus: null }, '', location.hash || '#/');
        focusFor(el, _byKeyboard());  // the ring by keyboard, also on WebKit (NEW-43, round 3)
        return true;
    },

    // A report opened for one customer or vendor from their page (#238):
    // the row is marked and scrolled to, and takes focus on the view's
    // first render only (takeFocus) — not when Back just put focus on a
    // row, and not on a later render of the same view: a period change
    // from the keyboard was throwing focus off the period select onto the
    // row, so every next period needed Shift+Tab first (R8 review). The
    // report is still the whole company's — only the row is picked out —
    // so nothing about its totals changes.
    _spotlight(root, params, takeFocus) {
        const key = params.customer_id ? `customer:${params.customer_id}`
            : params.vendor_id ? `vendor:${params.vendor_id}` : null;
        if (!key || !root) return;
        const el = root.querySelector(`[data-row-key="${CSS.escape(key)}"]`);
        const row = el && el.closest('tr');
        if (!row) return;
        row.setAttribute('aria-current', 'true');
        row.style.background = 'var(--primary-light)';
        row.scrollIntoView({ block: 'center' });
        if (takeFocus) focusFor(el, _byKeyboard());
    },

    // A change inside the open period report that is not its dates — a
    // filter dropped, the drill-down's class or account — goes into the
    // address's params and re-renders in place (the address is replaced,
    // not pushed, as a period change is).
    _params: null,

    // A row's link to where it goes: the onclick payload is built outside
    // the template and HTML-escaped (JSON.stringify's quotes would break
    // the attribute); data-row-key is where focus returns on Back.
    _rowLink(call, text, key) {
        return `<a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" data-row-key="${escapeHtml(key)}" onclick="${escapeHtml(call)}">${escapeHtml(text)}</a>`;
    },

    // A customer's or a vendor's page is a dialog over its list, with an
    // address of its own (#/customers/12, #/vendors/3: App.routes): one
    // history entry, so browser Back returns to the report, and the row
    // it left from.
    // (App.navigate closes the report itself, keeping its address on the
    // entry left behind, so Back returns to it.)
    // `from` is the row's link (its onclick's `this`), so the row noted is
    // the one clicked (ReportsPage._leaveFrom).
    openCustomer(id, from) {
        ReportsPage._leaveFrom(from);
        App.navigate(`#/customers/${id}`);
    },
    openVendor(id, from) {
        ReportsPage._leaveFrom(from);
        App.navigate(`#/vendors/${id}`);
    },

    // Back to a view, as its "Back to …" button does: through the browser's
    // history when this entry was pushed from that view (so Back and the
    // button agree, however deep the chain), otherwise by opening the
    // address. A view reached by its address alone (typed, pasted, a hash
    // set by hand) was pushed from no view, and goes forward.
    backTo(name, params) {
        const from = history.state && history.state.from;
        if (from && App.parseHash(from).path === `/reports/${name}`) {
            closeModal({ keepAddress: true });
            history.back();
            return;
        }
        App.navigate(ReportsPage.viewUrl(name, params));
    },

    // Back to a page with an address of its own (#/classes/:id, #234), by
    // the same rule: through history when this entry was pushed from that
    // page (its "from" is the page as it was left — its tab, its period),
    // else by opening the page on the dates the view was on.
    backToPage(path, params) {
        const from = history.state && history.state.from;
        if (from && App.parseHash(from).path === path) {
            history.back();
            return;
        }
        const qs = new URLSearchParams();
        for (const [k, v] of Object.entries(params || {})) if (v !== null && v !== undefined && v !== '') qs.set(k, String(v));
        const q = qs.toString();
        App.navigate(`#${path}${q ? `?${q}` : ''}`);
    },

    _backPageButton(key, path, params, label) {
        const call = escapeHtml(`ReportsPage.backToPage(${JSON.stringify(path)}, ${JSON.stringify(params || {})})`);
        return `<button type="button" class="btn btn-secondary" data-back-to="${escapeHtml(key)}" onclick="${call}">Back to ${escapeHtml(label)}</button>`;
    },

    // `detail` names which one, after the view's label, where the view is
    // a filtered one ("Back to Profit & Loss — Side Gig").
    _backButton(name, params, detail = '', cls = 'btn btn-secondary') {
        const view = ReportsPage._view(name);
        if (!view) return '';
        const call = escapeHtml(`ReportsPage.backTo(${JSON.stringify(name)}, ${JSON.stringify(params || {})})`);
        return `<button type="button" class="${cls}" data-back-to="${escapeHtml(name)}" onclick="${call}">${escapeHtml(ReportsPage._backText(name, detail))}</button>`;
    },

    _backText(name, detail) {
        const view = ReportsPage._view(name);
        const label = typeof view.label === 'function' ? view.label() : view.label;
        return `Back to ${label}${detail ? ` — ${detail}` : ''}`;
    },

    // The '/reports/:view' route: the view named in the address, opened
    // over the Report Center from its query. A name nobody registered, or a
    // view that cannot open, leaves the Report Center showing and says so;
    // the address falls back to the Report Center's.
    async openView(name, params) {
        const view = ReportsPage._view(name);
        if (!view) {
            ReportsPage._addressReportCenter();
            toast(`There is no report called "${name}"`, 'error');
            return;
        }
        // A construction report by address in a Business or Nonprofit company:
        // the Report Center, with a sentence (the server answers 409 too).
        if (view.construction && !Terms.isConstruction()) {
            ReportsPage._addressReportCenter();
            toast(`${typeof view.label === 'function' ? view.label() : view.label} is a construction-mode report. Set Company Type to Construction under Settings → Company to use it.`, 'error');
            return;
        }
        // Likewise a brokerage report outside a Real Estate company (#1696).
        if (view.realEstate && !Terms.isRealEstate()) {
            ReportsPage._addressReportCenter();
            toast(`${view.label} is for real estate companies. Set Company Type to Real Estate under Settings → Company to use it.`, 'error');
            return;
        }
        try {
            await view.open(params || {});
        } catch (err) {
            ReportsPage._addressReportCenter();
            throw err;
        }
        // Opened nothing (a drill-down with no account, say, which says so
        // in a notice): the address is the Report Center's.
        const overlay = $('#modal-overlay');
        if (overlay && overlay.classList.contains('hidden')) ReportsPage._addressReportCenter();
    },

    // The Report Center's address in place of a view's that opened nothing.
    // The entry keeps its state (what it was pushed from), so the toolbar's
    // Back still knows what is behind it, and follows (NEW-30 review); no
    // dialog is under it any more (NEW-23).
    _addressReportCenter() {
        App._dialogUnder = null;
        history.replaceState(history.state, '', '#/reports');
        App.addressShown();
    },

    async render() {
        // Fetch saved reports separately so the page still renders if the
        // call fails (network blip, table missing, etc.).
        let savedHtml = '';
        try {
            const saved = await API.get('/saved-reports');
            if (saved && saved.length) {
                // A list, not a wall of cards: thirty saved reports must not
                // push the Report Center off the screen. Collapsed by default
                // once there are more than a handful; the choice sticks.
                let collapsed = false;
                try { collapsed = localStorage.getItem('sb_saved_reports_collapsed') === '1'; } catch (e) { /* ignore */ }
                let chosen = null;
                try { chosen = window.localStorage ? window.localStorage.getItem('sb_saved_reports_collapsed') : null; } catch (e) { chosen = null; }
                if (saved.length > 6 && chosen === null) collapsed = true;
                const period = (p) => !p ? '' : (p.as_of_date ? `as of ${escapeHtml(p.as_of_date)}` : (p.start_date ? `${escapeHtml(p.start_date)} → ${escapeHtml(p.end_date || '')}` : (p.period ? escapeHtml(String(p.period).replace(/_/g, ' ')) : '')));
                const names = await ReportsPage._savedNames(saved);
                const rows = saved.slice().sort((a, b) => a.name.localeCompare(b.name)).map(s => `
                    <tr class="saved-report-row">
                        <td><a href="javascript:void(0)" onclick="ReportsPage.openSaved(${s.id})" style="font-weight:600;">${escapeHtml(s.name)}</a></td>
                        <td>${escapeHtml(ReportsPage._savedTitle(s, names))}</td>
                        <td style="color:var(--text-muted);">${period(s.parameters)}</td>
                        <td class="actions">
                            <button class="btn btn-sm btn-secondary" onclick="ReportsPage.openSaved(${s.id})">Open</button>
                            <button data-destructive class="btn btn-sm btn-secondary" aria-label="Delete saved report" onclick="ReportsPage.deleteSaved(${s.id})">Delete</button>
                        </td>
                    </tr>`).join('');
                savedHtml = `
                    <div style="display:flex; align-items:center; gap:10px; margin:0 0 8px;">
                        <button type="button" class="btn btn-sm btn-secondary" id="saved-reports-toggle" aria-expanded="${collapsed ? 'false' : 'true'}" aria-controls="saved-reports-list" onclick="ReportsPage.toggleSaved()">${collapsed ? '▸' : '▾'}</button>
                        <h3 style="font-size:13px; text-transform:uppercase; letter-spacing:0.5px; color:var(--text-muted); margin:0;">Saved Reports (${saved.length})</h3>
                        ${saved.length > 8 ? `<input type="text" id="saved-reports-filter" placeholder="Filter…" style="width:160px;" oninput="ReportsPage.filterSaved(this.value)">` : ''}
                    </div>
                    <div id="saved-reports-list" ${collapsed ? 'hidden' : ''} style="margin-bottom:20px;">
                        <div class="table-container"><table>
                            <thead><tr><th scope="col">Name</th><th scope="col">Report</th><th scope="col">Period</th><th scope="col" class="actions">Actions</th></tr></thead>
                            <tbody>${rows}</tbody>
                        </table></div>
                    </div>`;
            }
        } catch (e) { /* render anyway */ }

        // Combined reports (#1983): whether this install keeps several
        // company files, and the ones this sign-in opens. A failed read is
        // no card.
        ReportsPage._combined = null;
        try { ReportsPage._combined = await API.get('/reports/combined-companies'); } catch (e) { /* no cards */ }

        // The starred cards (#395, #794): the preference report_center_pins,
        // read beside the saved reports. Never set is the company's starting
        // stars (_defaultPins); an empty list is none; a failed read is none.
        // A name no view has (a nonprofit's, in a business) is left out.
        ReportsPage._pins = [];
        try {
            const pref = await API.get('/preferences/report_center_pins');
            const pinned = pref && pref.value ? pref.value.pinned : ReportsPage._defaultPins();
            if (Array.isArray(pinned)) ReportsPage._pins = pinned.filter(v => typeof v === 'string' && ReportsPage._view(v));
        } catch (e) { /* none starred */ }

        // All reports is folded while there are stars to open on (#794),
        // unless it was left open, or Back returns to a card inside it.
        // by the starred cards this company type shows: a star saved under
        // another type (a construction report, in a business) stays saved
        // but opens nothing here, so it does not fold the list
        const shownStars = ReportsPage._pins.filter(v => ReportsPage._cards().some(c => c.view === v));
        let open = !shownStars.length;
        try { if (localStorage.getItem('sb_all_reports_open') === '1') open = true; } catch (e) { /* ignore */ }
        const back = history.state && history.state.focus;
        if (back && back.startsWith('report:') && !shownStars.includes(back.slice(7))) open = true;

        return `
            <div class="page-header"><h2>Reports</h2></div>
            <div class="card-grid" id="starred-reports" style="margin-bottom:20px;">${ReportsPage._starredGrid()}</div>
            ${savedHtml}
            <div style="display:flex; align-items:center; gap:10px; margin:0 0 8px;">
                <button type="button" class="btn btn-sm btn-secondary" id="all-reports-toggle" aria-expanded="${open}" aria-controls="all-reports" onclick="ReportsPage.toggleAll()">${open ? '▾' : '▸'} All reports</button>
            </div>
            <div id="all-reports" ${open ? '' : 'hidden'}>${ReportsPage._allGrid()}</div>`;
    },

    // The views starred, in the order they were starred (render reads them;
    // togglePin writes them).
    _pins: [],

    // A fresh company's stars (#794): the statements and agings most people
    // run, Job Profitability in construction mode, a nonprofit's own two
    // statements in place of the P&L and Balance Sheet.
    _defaultPins() {
        const statements = Terms.isNonprofit()
            ? ['statement-of-activities', 'statement-of-financial-position']
            : ['profit-loss', 'balance-sheet'];
        return [...statements, 'ar-aging', 'ap-aging', ...(Terms.isConstruction() ? ['job-profitability'] : [])];
    },

    // The Report Center's cards, each as its view, section, title and html
    // (ReportsPage._pick), in their sections' order and alphabetical within
    // each (#936): the nonprofit's own statements in place of the P&L and
    // Balance Sheet.
    _cards() {
        const card = ReportsPage._pick;
        const cards = [
            ...(Terms.isNonprofit() ? ReportsPage._nonprofitCards() : [card('profit-loss', T('Profit & Loss'), Terms.text('Income vs expenses for a period'))]),
            card('profit-loss-detail', `${T('Profit & Loss')} Detail`, Terms.text('Every transaction under each income and expense account, totals that match the P&L')),
            card('profit-loss-by-class', T('P&L by Class'), Terms.text('Income vs expenses split by class')),
            card('profit-loss-unclassified', `${T('P&L')} Unclassified`, Terms.text('Income and expenses with no class yet — the end-of-month cleanup list')),
            card('job-budget-vs-actual', T('Job Budget vs Actual'), Terms.text('Budget, committed, actual, projected, variance per job')),
            card('job-profitability', T('Job Profitability'), Terms.text('Income, costs and margin per job')),
            card('unbilled-job-costs', `Unbilled ${T('Job')} Costs`, Terms.text('Costs marked billable to a job and not yet on an invoice')),
            card('profit-loss-by-job', `${T('P&L')} by ${T('Job')}`, Terms.text('Every account down the side, a column per job')),
            card('financial-statements', 'Financial Statements Pack (PDF)', Terms.text('Profit & Loss + Balance Sheet + Trial Balance, one audit-ready PDF')),
            card('fixed-asset-reconciliation', 'Fixed Asset Reconciliation', 'Register totals vs GL by asset type'),
            card('reconciliation-reports', 'Reconciliation Reports', 'Each completed bank reconciliation by account and statement date, on screen or as PDF'),
            ...(Terms.isNonprofit() ? [] : [card('balance-sheet', T('Balance Sheet'), Terms.text('Assets, liabilities, and equity'))]),
            card('ar-aging', T('A/R Aging'), 'Outstanding receivables by age'),
            card('ap-aging', 'A/P Aging', 'Outstanding payables by age'),
            card('sales-tax', 'Sales Tax', 'Tax collected by invoice'),
            card('general-ledger', 'General Ledger', 'All journal entries by account'),
            card('income-by-customer', T('Income by Customer'), Terms.isNonprofit() ? 'Contribution totals per donor' : 'Sales totals per customer'),
            card('past-customers', Terms.text('Past customers'), Terms.text('Past customers: a mailing list by service address and last job date')),
            card('sales-by-item', 'Sales by Item', 'What sold, by item: quantity, amount, margin'),
            card('estimate-closing-rate', 'Estimate Closing Rate', Terms.text('Estimates won, lost and still open, by count and dollars, per customer and job type, with the days to a decision')),
            card('purchases-by-item', 'Purchases by Item', 'What was bought, by item: quantity, amount, average cost'),
            card('customer-statement', T('Customer Statement'), Terms.text('Invoice/payment history PDF')),
            card('trial-balance', 'Trial Balance', 'Debits and credits by account'),
            card('books-check', 'Books Check', Terms.text('Every subledger beside its control account: the agings, deposits, inventory, payroll and sales tax tied to the ledger, with the documents behind a difference')),
            card('adjusting-entries', 'Adjusting Journal Entries', 'The accountant\'s adjustments for a period, with who posted each'),
            card('closing-date-exceptions', 'Closing Date Exceptions', 'Every change made into a closed period, with the password or past the warning, before and after'),
            card('accountants-package', "Accountant's Package", 'One zip: statements, ledger, agings, reconciliations, adjustments, exceptions and the audit log'),
            card('reclassify', 'Reclassify Transactions', 'Move many lines from one account to another, or onto a class, as one audited change'),
            card('possible-duplicates', 'Possible Duplicates', 'Bank and card entries that look entered twice: same amount, same or similar payee, a few days apart'),
            card('cash-flow', 'Cash Flow', 'Operating, investing, financing'),
            card('1099-summary', '1099 Summary', 'Vendor payments for 1099 filing'),
            card('budget-vs-actual', 'Budget vs Actual', 'Monthly budget variance analysis'),
        ];
        // Combined reports (#1983), where this install keeps several company
        // files; a server that serves one company has no card for them.
        if (ReportsPage._combined && ReportsPage._combined.available) {
            cards.push(
                card('combined-profit-loss', `Combined ${T('Profit & Loss')}`, Terms.text('Each company\'s Profit & Loss side by side, with a total. Amounts between the companies are not eliminated')),
                card('combined-balance-sheet', `Combined ${T('Balance Sheet')}`, Terms.text('Each company\'s Balance Sheet side by side, with a total. Amounts between the companies are not eliminated')),
            );
        }
        // The job reports are construction-only cards (a Business or
        // Nonprofit company never sees them). Mirrors the nonprofit swap above.
        if (Terms.isConstruction()) {
            cards.push(
                card('wip-schedule', 'WIP Schedule', Terms.text('Work in progress: revised contract, cost to date, percent complete, earned vs billed and over/under billing per job')),
                card('cost-to-complete', 'Cost to Complete', Terms.text('Per job and cost code: budget, committed, actual, cost to complete, projected final and variance')),
                card('change-order-log', 'Change Order Log', Terms.text('Every change order per job — kind, status, funding, cost, markup, sell — with the running approved total')),
                card('pending-change-order-log', 'Pending Change Order Log', Terms.text('Change orders priced but not yet approved, per job: sent to and when, status, cost estimate and proposed price, and the contract if all are approved')),
                card('buyout', 'Buyout Report', Terms.text('Each job\'s trade packages: bid vs bought, variance, committed-remaining and billed to date')),
                card('job-cost-by-vendor', `${T('Job')} Cost by Vendor`, Terms.text('Posted job cost grouped by vendor, with bills, paid to date, retainage held and open A/P')),
                card('equipment-earnings', 'Equipment Earnings and Cost', Terms.text('What each piece of equipment earned from jobs against what it cost (bills coded to the unit and its depreciation): hours, cost per hour and net')),
                card('cost-to-complete-forecast', 'Cost-to-Complete Forecast', Terms.text('Enter the cost still to come per section and cost type; the WIP schedule uses it for estimated cost')),
                card('commitment-status', 'Commitment Status', Terms.text('Each PO and subcontract: committed, billed to date, retainage held and remaining')),
                card('field-ticket-log', 'Field Ticket Log', Terms.text('T&M tickets not yet billed, per job: unsigned and signed, at their bill rates')),
                card('retainage', 'Retainage', Terms.text('Per job: retainage owners hold from you and you hold from each sub, held, released and outstanding, tied to the Balance Sheet')),
                card('compliance', 'Sub Compliance', Terms.text('Subs with an expired or expiring certificate of insurance, no W-9 on file, or a paid bill with no lien waiver')),
            );
        }
        // Brokerage's (#1696), a real estate company's; the server keeps
        // them, as it keeps Brokerage, for an administrator.
        if (Terms.isRealEstate && Terms.isRealEstate() && (typeof App === 'undefined' || !App.isAdmin || App.isAdmin())) {
            cards.push(
                card('brokerage-agents', 'Agent Production', 'Each agent\'s sides, volume and commission earned, the company\'s share and progress toward the cap'),
                card('brokerage-pending', 'Pending Closings', 'Deals not closed yet, by expected closing date, with the commission each would bring'),
                card('brokerage-sources', 'Commission by Lead Source or Office', 'Commission on closed deals and the company\'s share, by where the client came from or by office'),
                card('brokerage-agent-statement', 'Agent Statement', 'One agent\'s commissions, charges and payments for a period'),
                card('brokerage-earnest-money', 'Earnest Money by Holder', 'Who holds earnest money on which deals: your trust accounts and everyone else'),
                card('brokerage-trust-balances', 'Trust Balances by Deal', 'What each deal has in a trust account on a day'),
                card('brokerage-trust-ledger', 'Trust Ledger', 'One deal\'s receipts and payments in trust, with a running balance'),
                card('brokerage-trust-reconciliation', 'Three-Way Reconciliation', 'A trust account\'s bank statement, its book balance and the deals\' ledgers side by side, with every difference explained'),
                card('brokerage-state-record', 'State Trust Records', 'The trust account records your state\'s rule requires, to print, for the states that are here'),
            );
        }
        // In their sections (#936), the sections in their fixed order, each
        // section's cards alphabetical by the title shown (the company's
        // own words), ignoring case. A report of an area the company turned
        // off (#1320) has no card; a star on it stays saved.
        const order = ReportsPage._sections().map(s => s.key);
        const rank = (c) => order.indexOf(c.section);
        const off = (c) => typeof App !== 'undefined' && typeof App.featureOff === 'function' && App.featureOff('reports', c.view);
        return cards.filter(c => !off(c)).sort((a, b) => (rank(a) - rank(b))
            || a.title.localeCompare(b.title, undefined, { sensitivity: 'base', numeric: true }));
    },

    // The sections All reports is in (#936), in their fixed order, each
    // headed in the company's own words. A card's section is its view's in
    // _sectionOf; a view not listed there is a books tool.
    _sections() {
        return [
            { key: 'statements', head: 'Statements' },
            { key: 'customers', head: T('Customers & Sales') },
            { key: 'vendors', head: 'Vendors & Purchases' },
            { key: 'jobs', head: T('Jobs') },
            { key: 'brokerage', head: 'Brokerage' },
            { key: 'payroll', head: 'Payroll & Tax' },
            { key: 'books', head: 'Books Tools' },
        ];
    },

    _sectionOf: {
        'profit-loss': 'statements', 'profit-loss-detail': 'statements',
        'profit-loss-by-class': 'statements', 'profit-loss-unclassified': 'statements',
        'profit-loss-by-job': 'statements', 'balance-sheet': 'statements',
        'combined-profit-loss': 'statements', 'combined-balance-sheet': 'statements',
        'cash-flow': 'statements', 'financial-statements': 'statements',
        'statement-of-activities': 'statements', 'statement-of-financial-position': 'statements',
        'fund-balances': 'statements', 'functional-expenses': 'statements',
        'ar-aging': 'customers', 'sales-tax': 'payroll', 'income-by-customer': 'customers',
        'past-customers': 'customers', 'sales-by-item': 'customers',
        'estimate-closing-rate': 'customers', 'customer-statement': 'customers',
        'pledges': 'customers', 'giving-statements': 'customers',
        'ap-aging': 'vendors', 'purchases-by-item': 'vendors', '1099-summary': 'payroll',
        'job-budget-vs-actual': 'jobs', 'job-profitability': 'jobs', 'unbilled-job-costs': 'jobs',
        'wip-schedule': 'jobs', 'cost-to-complete': 'jobs', 'change-order-log': 'jobs',
        'pending-change-order-log': 'jobs',
        'buyout': 'jobs', 'job-cost-by-vendor': 'jobs', 'equipment-earnings': 'jobs', 'cost-to-complete-forecast': 'jobs',
        'commitment-status': 'jobs', 'field-ticket-log': 'jobs', 'retainage': 'jobs',
        'compliance': 'jobs',
        'brokerage-agents': 'brokerage', 'brokerage-pending': 'brokerage', 'brokerage-sources': 'brokerage',
        'brokerage-agent-statement': 'brokerage', 'brokerage-earnest-money': 'brokerage',
        'brokerage-trust-balances': 'brokerage', 'brokerage-trust-ledger': 'brokerage',
        'brokerage-trust-reconciliation': 'brokerage', 'brokerage-state-record': 'brokerage',
    },

    // A card and its view, for arranging: its section (#936), its title as
    // shown (the sort key; every card's title is plain text of our own, so
    // it is taken as it is) and its html (ReportsPage._card's).
    _pick(view, title, text) {
        return {
            view,
            section: ReportsPage._sectionOf[view] || 'books',
            title: String(title).trim(),
            html: ReportsPage._card(view, title, text),
        };
    },

    // The starred cards, in the order they were starred (#395, #794).
    _starredGrid() {
        const cards = ReportsPage._cards();
        const pinned = ReportsPage._pins.map(v => cards.find(c => c.view === v)).filter(Boolean);
        return pinned.length ? pinned.map(c => c.html).join('')
            : '<p style="color:var(--text-muted); margin:0;">Star a report under All reports to keep it here.</p>';
    },

    // All reports: every card not starred, in its section under the
    // section's heading (#936), alphabetical within it. A section with no
    // card left in it (none for this company type, or every one starred)
    // has no heading.
    _allGrid() {
        const rest = ReportsPage._cards().filter(c => !ReportsPage._pins.includes(c.view));
        return ReportsPage._sections().map(s => {
            const mine = rest.filter(c => c.section === s.key);
            if (!mine.length) return '';
            return `<div class="report-section" data-section="${s.key}">
                <h3 id="report-section-${s.key}" class="report-section-head" style="font-size:13px; text-transform:uppercase; letter-spacing:0.5px; color:var(--text-muted); margin:16px 0 8px;">${escapeHtml(s.head)}</h3>
                <div class="card-grid" aria-labelledby="report-section-${s.key}">${mine.map(c => c.html).join('')}</div>
            </div>`;
        }).join('');
    },

    // Fold or open All reports; the choice sticks.
    toggleAll() {
        const grid = $('#all-reports');
        const btn = $('#all-reports-toggle');
        if (!grid || !btn) return;
        grid.hidden = !grid.hidden;
        btn.textContent = `${grid.hidden ? '▸' : '▾'} All reports`;
        btn.setAttribute('aria-expanded', grid.hidden ? 'false' : 'true');
        try { localStorage.setItem('sb_all_reports_open', grid.hidden ? '0' : '1'); } catch (e) { /* ignore */ }
    },

    // Star or unstar a card (#395): the list is saved as the preference
    // report_center_pins ({ pinned: [view, …] }), the card moved between
    // the starred grid and All reports, focus back on the same star. A refused save (a read-only role: the
    // star is data-write, hidden for one, and the server refuses the PUT)
    // puts the list back and says so.
    async togglePin(view) {
        const was = ReportsPage._pins.slice();
        ReportsPage._pins = was.includes(view) ? was.filter(v => v !== view) : [...was, view];
        try {
            await API.put('/preferences/report_center_pins', { value: { pinned: ReportsPage._pins } });
        } catch (err) {
            ReportsPage._pins = was;
            toast(err.message, 'error');
            return;
        }
        const starred = $('#starred-reports');
        const all = $('#all-reports');
        if (!starred || !all) return;
        starred.innerHTML = ReportsPage._starredGrid();
        all.innerHTML = ReportsPage._allGrid();
        const star = document.querySelector(`#page-content .card-pin[data-pin="${view}"]`);
        // unstarred into a folded All reports: focus its toggle instead
        if (star && !star.closest('[hidden]')) star.focus();
        else $('#all-reports-toggle').focus();
    },

    // A report's card on the Report Center. The cards were a <div> with a
    // click alone: neither the keyboard nor a screen reader could open a
    // report from here (review). Each is a link to its report's own address
    // (its view, with the view's own default period), so Tab reaches it
    // and Enter opens it, Space too, as on a button; named by its title as
    // written (the heading's capitals are the stylesheet's, and reached the
    // name), the line under it its description; and its key, noted on its
    // click (ReportsPage._leaveFrom), puts focus back on it when Back
    // returns here. It looks as the card did (.card-link). Its pin (#395)
    // is a star beside the link, not in it (a button in a link is neither):
    // a toggle button, named for the card, pressed while pinned, reached by
    // Tab after the card; the next Tab is the next card.
    _card(view, title, text) {
        const id = `report-card-${view}`;
        const pinned = ReportsPage._pins.includes(view);
        return `<div class="card-slot">
                <a class="card card-link" href="${ReportsPage.viewUrl(view, {})}" data-row-key="report:${view}"
                    aria-label="${escapeHtml(title)}" aria-describedby="${id}-text"
                    onclick="ReportsPage._leaveFrom(this)" onkeydown="ReportsPage._cardKey(event)">
                    <div class="card-header">${title}</div>
                    <p id="${id}-text" style="font-size:13px; color:var(--gray-500);">${text}</p>
                </a>
                <button type="button" class="card-pin" data-write data-pin="${view}" aria-pressed="${pinned}"
                    aria-label="${pinned ? 'Unstar' : 'Star'} ${escapeHtml(title)}" title="${pinned ? 'Unstar' : 'Star: show at the top'}"
                    onclick="ReportsPage.togglePin('${view}')">${pinned ? '★' : '☆'}</button>
            </div>`;
    },

    // Space on a card opens it, as Enter does (a link takes Enter alone).
    _cardKey(e) {
        if (e.key !== ' ' || e.altKey || e.ctrlKey || e.metaKey) return;
        e.preventDefault();
        if (!e.repeat) e.currentTarget.click();
    },

    // ----- Saved Reports (Phase 11) -----

    // A saved report's row names its view by the view's own title (the
    // "Back to …" label, in the company's vocabulary) and, from the saved
    // parameters, what it was saved on: "Profit & Loss — Lighting",
    // "Drill-down — Checking · Lighting", "P&L by Job — No job", "P&L by
    // Class — 2 classes chosen". The type's code ("profit loss class",
    // "account transactions") said neither (NEW-27).
    _savedTitle(s, names) {
        const type = String(s.report_type || '');
        const view = ReportsPage._view(type.replace(/_/g, '-'));
        const label = view
            ? (typeof view.label === 'function' ? view.label() : view.label)
            : Terms.text(type.replace(/_/g, ' '));
        const p = s.parameters || {};
        const given = (v) => v !== undefined && v !== null && v !== '';
        const parts = [];
        if (given(p.account_id)) parts.push(names.account(p.account_id));
        if (given(p.section)) parts.push(ReportsPage._setLabel(p.section));
        if (given(p.family)) parts.push(`Total ${names.account(p.family)}`);
        if (given(p.class_id)) parts.push(names.cls(p.class_id));
        if (given(p.job_id)) parts.push(`${T('Job')}: ${names.job(p.job_id)}`);
        for (const [key, one, many] of [['class_ids', names.cls, T('classes')], ['job_ids', names.job, T('jobs')]]) {
            const ids = String(p[key] || '').split(',').filter(Boolean);
            if (ids.length === 1) parts.push(one(ids[0]));
            else if (ids.length) parts.push(`${ids.length} ${many} chosen`);
        }
        return parts.length ? `${label} — ${parts.join(' · ')}` : label;
    },

    // The names the saved rows need, asked for once, and only when a row
    // has something to name; a name since deleted falls back to the id.
    async _savedNames(saved) {
        const has = (key) => saved.some(s => s.parameters && s.parameters[key] !== undefined && s.parameters[key] !== null && s.parameters[key] !== '');
        const lists = { cls: [], account: [], job: [] };
        try {
            [lists.cls, lists.account, lists.job] = await Promise.all([
                has('class_id') || has('class_ids') ? API.get('/classes?include_archived=true').catch(() => []) : [],
                has('account_id') || has('family') ? API.get('/accounts').catch(() => []) : [],
                has('job_id') || has('job_ids') ? API.get('/jobs?include_inactive=true').catch(() => []) : [],
            ]);
        } catch (e) { /* the ids stand */ }
        const find = (list, id) => list.find(x => String(x.id) === String(id));
        return {
            cls: (id) => { const c = find(lists.cls, id); return c ? c.name : `${T('class')} #${id}`; },
            account: (id) => { const a = find(lists.account, id); return a ? a.name : `account #${id}`; },
            job: (id) => { if (String(id) === '0') return Terms.text('No job'); const j = find(lists.job, id); return j ? j.name : `${T('job')} #${id}`; },
        };
    },

    toggleSaved() {
        const list = $('#saved-reports-list');
        const btn = $('#saved-reports-toggle');
        if (!list || !btn) return;
        const nowHidden = !list.hidden;
        list.hidden = nowHidden;
        btn.textContent = nowHidden ? '▸' : '▾';
        btn.setAttribute('aria-expanded', nowHidden ? 'false' : 'true');
        try { localStorage.setItem('sb_saved_reports_collapsed', nowHidden ? '1' : '0'); } catch (e) { /* ignore */ }
    },

    filterSaved(q) {
        const needle = (q || '').trim().toLowerCase();
        $$('.saved-report-row').forEach(tr => { tr.hidden = needle !== '' && !tr.textContent.toLowerCase().includes(needle); });
    },

    async openSaved(id) {
        try {
            const all = await API.get('/saved-reports');
            const saved = all.find(s => s.id === id);
            if (!saved) { toast('Saved report not found', 'error'); return; }
            // Through the view's address, as a bookmark would open it: the
            // report is then on the address bar and a step back in history.
            const name = String(saved.report_type).replace(/_/g, '-');
            if (!ReportsPage._view(name)) {
                toast(`No opener registered for "${saved.report_type}"`, 'error');
                return;
            }
            await App.navigate(ReportsPage.viewUrl(name, saved.parameters || {}));
        } catch (err) { toast(err.message || 'Failed to open', 'error'); }
    },

    async saveCurrent(reportType, params) {
        const name = await askText('Name for this saved report:');
        if (!name || !name.trim()) return;
        try {
            await API.post('/saved-reports', {
                name: name.trim(),
                report_type: reportType,
                parameters: params || {},
            });
            toast(`Saved as "${name.trim()}" — it is listed under Saved Reports at the top of the Report Center`);
            // Refresh the page so the new one shows in the Saved section
            App.navigate(location.hash);
        } catch (err) { toast(err.message || 'Save failed', 'error'); }
    },

    async deleteSaved(id) {
        if (!(await askConfirm('Delete this saved report?', { danger: true }))) return;
        try {
            await API.del(`/saved-reports/${id}`);
            toast('Deleted');
            App.navigate(location.hash);
        } catch (err) { toast(err.message || 'Delete failed', 'error'); }
    },

    // ----- Drill-down (Phase 11) -----
    // Hits /api/reports/account-transactions for one account in the date
    // range and shows the journal entries that rolled up into the row the
    // user clicked. Each entry's source_link routes to the originating
    // invoice / bill / payment / journal entry.
    // With `classId`, only that class's lines (#213). `from` names the view
    // that opened it (a ReportsPage._VIEWS key: 'profit-loss',
    // 'general-ledger' (#224), 'profit-loss-by-class', …): the "Back to …"
    // button returns there for the same dates, and the browser's Back does
    // the same. The view has an address of its own
    // (#/reports/account-transactions?account_id=…&from=…), so it is
    // rebuilt from the address after a reload, or on Back from a source
    // document (R7): the names are then taken from what the server says.
    // `extra` carries a job (#242): { job_id, job_name }, job_id 0 being
    // the lines with no job; the server names the job when only the id
    // is known; `extra.period` is the address's period preset (#241).
    // The basis a drill-down opens on: the one the caller names (the
    // address, a saved report), else the one the view it came from was on,
    // so the lines add up to the figure that was clicked (#483).
    // (An address or a saved report names it in _addrBasis, read once.)
    _drillBasis(extra, from) {
        let given = extra && extra.basis !== undefined ? extra.basis : ReportsPage._addrBasis;
        ReportsPage._addrBasis = undefined;
        if (given === undefined) given = (ReportsPage._viewReturn[from] || {}).basis;
        return ['cash', 'accrual'].includes(given) ? given : '';
    },
    async openDrillDown(accountId, accountName, startDate, endDate, classId = null, className = null, from = null, extra = {}) {
        accountId = parseInt(accountId, 10);
        if (!accountId) { toast('No account_id on this row', 'error'); return; }
        // A Balance Sheet line gives only its as-of date: the list starts on
        // the first day of that date's fiscal year (#444), not of this year —
        // a date in an earlier year (a prior-year comparison) otherwise has
        // its start after its end, and the dates are refused.
        if (!startDate && /^\d{4}-\d{2}-\d{2}$/.test(endDate || '')) {
            const [y, m, d] = endDate.split('-').map(Number);
            startDate = ReportsPage._isoDate(ReportsPage._fiscalYearStart(new Date(y, m - 1, d)));
        }
        classId = classId ? parseInt(classId, 10) || null : null;
        const jobGiven = extra && extra.job_id !== undefined && extra.job_id !== null && extra.job_id !== '';
        const jobId = jobGiven ? parseInt(extra.job_id, 10) : null;
        const jobOn = jobGiven && !Number.isNaN(jobId);
        let jobName = (extra && extra.job_name) || null;
        const period = (extra && extra.period) || null;
        if (classId && !from) from = 'profit-loss-by-class';
        if (jobOn && !from) from = 'profit-loss-by-job';
        const back = ReportsPage._view(from) ? from : null;
        // The class's own page (#/classes/:id, #234) opens a drill-down for
        // its class too: `from=classes` names it as the way back, so the
        // button says "Back to Site Prep" and returns to the page as it was
        // left, not to a report the user never opened.
        const backPage = !back && from === 'classes' && classId ? `/classes/${classId}` : null;
        // The address's params ahead of the dates: the account, the class
        // and the way back. The toolbar's selects change the first two in
        // place (ReportsPage.setParam), and a saved drill-down keeps all
        // three with its period (#241).
        // (The period and dates fill their places, so the address reads
        // account, dates, class, from — as a link to it is written.)
        const params = { account_id: accountId, period: undefined, start_date: undefined, end_date: undefined, class_id: classId, job_id: jobOn ? String(jobId) : undefined, basis: ReportsPage._drillBasis(extra, back) || undefined, from: back || (backPage ? 'classes' : undefined) };
        ReportsPage._leaveFrom();
        // The account and class lists are asked for afresh each time the
        // drill-down opens: a class made, or an account first posted to,
        // since the last one is then in the selects and the Previous/Next
        // walk (R11 review). Within one open they are kept per key.
        ReportsPage._drillList = null;
        ReportsPage._classList = null;

        // The way back carries the dates the view was on (one as-of date
        // for a balance sheet) and whatever the view says it keeps. Back to
        // a class's own P&L says which class ("Back to Profit & Loss —
        // Side Gig"): the same words as the company P&L would mislead.
        let backBtn = '';
        const backToClass = back === 'profit-loss-class' && !!classId;
        if (back) {
            const v = ReportsPage._view(back);
            const backParams = v.asOf ? { as_of_date: endDate } : { start_date: startDate, end_date: endDate };
            if ((v.keep || []).includes('class_id') && classId) backParams.class_id = classId;
            // Back to the P&L or Balance Sheet returns to the dates and
            // choices it was showing — a prior-year drill-down runs on last
            // year's dates, which are not the report's own.
            if (ReportsPage._viewReturn[back]) Object.assign(backParams, ReportsPage._viewReturn[back]);
            backBtn = ReportsPage._backButton(back, backParams, backToClass ? (className || T('Class')) : '');
        } else if (backPage) {
            backBtn = ReportsPage._backPageButton('classes', backPage, { start_date: startDate, end_date: endDate }, className || T('Class'));
        }

        const title = (name, cls) => `Drill-down — ${name || `account ${accountId}`}${cls ? ` · ${cls}` : ''}${jobOn && jobName ? ` · ${T('Job')}: ${jobName}` : ''}`;
        // The toolbar beside the dates: the class, the account (the
        // report's accounts, in its order, so Previous/Next walk the report)
        // and the way back. Filled from the server on each render.
        const toolbar = `
            ${ClassPick.filter({ id: 'drill-class', group: true, attrs: ` data-no-search onchange="ReportsPage.setParam('class_id', this.value)"`,
                list: classId ? [{ id: classId, name: className || T('Class') }] : [], selected: classId,
                lead: `<option value="">All ${T('classes')}</option>` })}
            <div class="form-group"><label for="drill-account">Account</label>
                <select id="drill-account" data-no-search onchange="ReportsPage.setParam('account_id', this.value)">
                    <option value="${accountId}" selected>${escapeHtml(accountName || `account ${accountId}`)}</option>
                </select></div>
            ${ReportsPage._basisSelect('drill-basis', params.basis || '', "ReportsPage.setParam('basis', this.value)", true)}
            <div style="grid-column:1 / -1; display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                <button type="button" class="btn btn-sm btn-secondary" id="drill-prev" aria-label="Previous account" onclick="ReportsPage._drillStep(-1)">‹ Previous</button>
                <button type="button" class="btn btn-sm btn-secondary" id="drill-next" aria-label="Next account" onclick="ReportsPage._drillStep(1)">Next ›</button>
                <span id="drill-position" class="grid-live" role="status" aria-live="polite" style="font-size:11px; color:var(--text-muted);"></span>
            </div>`;

        await ReportsPage.openPeriodModal(title(accountName, className), ReportsPage.defaultPeriod(), async (_period, range) => {
            const q = new URLSearchParams({ account_id: params.account_id, start_date: range.start, end_date: range.end });
            if (params.class_id) q.set('class_id', params.class_id);
            if (params.job_id !== undefined && params.job_id !== null && params.job_id !== '') q.set('job_id', params.job_id);
            if (params.basis) q.set('basis', params.basis);
            // The report's account list first (kept per dates and class, so
            // once), then the transactions: the one request a watcher of
            // this view sees last is the view's own.
            const accounts = await ReportsPage._drillAccounts(back, range, params.class_id, params.basis);
            const data = await API.get(`/reports/account-transactions?${q.toString()}`);
            if (jobOn && !jobName) jobName = data.job_name;
            // the title reads as the row that opened it (a statement's row
            // says "4000 - Service Income", W-8) while it shows that account;
            // once the toolbar re-scopes it, the server's name
            $('#modal-title').textContent = title(accountName && data.account.id === accountId ? accountName : data.account.name, data.class_name);
            // Rebuilt from the address, the class's name arrives now
            if (backToClass && !className && data.class_name) {
                const btn = $('#modal-body [data-back-to="profit-loss-class"]');
                if (btn) btn.textContent = ReportsPage._backText(back, data.class_name);
            }
            if (backPage && !className && data.class_name) {
                const btn = $('#modal-body [data-back-to="classes"]');
                if (btn) btn.textContent = `Back to ${data.class_name}`;
            }
            await ReportsPage._fillDrillToolbar(data, accounts);

            // Every field the register sends: payee, the cleared mark (✓
            // cleared, R reconciled), a void struck through and badged; a
            // line with no document of its own opens its journal entry, as
            // the bank register does.
            const rows = (data.entries || []).map(e => {
                const link = e.source_link || (e.transaction_id ? `/#/journal/${e.transaction_id}` : null);
                // The line is named in the app's words and numbered by the
                // document its link opens (the last segment of the address):
                // an expense's source_id is its vendor, so two of Deb's
                // expenses both read "expense #6" (NEW-40).
                const m = link ? /\/(\d+)$/.exec(link) : null;
                const num = m ? m[1] : e.transaction_id;
                // The line's key is noted on the way out (ReportsPage._leaveFrom)
                // so that Back from the document puts focus on this link,
                // not on the period select (W-7).
                const src = link
                    ? `<a href="${escapeHtml(link)}" data-row-open data-row-key="line:${escapeHtml(String(e.line_id || e.transaction_id || ''))}" onclick="ReportsPage._leaveFrom(this)" style="color:var(--text-link); text-decoration:none;">${escapeHtml(sourceWord(e.source_type || 'journal', e.source_kind, e.doc_label))} #${num}</a>`
                    : (e.source_type ? escapeHtml(sourceWord(e.source_type, e.source_kind, e.doc_label)) : '');
                const mark = e.reconciliation_id ? 'R' : (e.cleared ? '✓' : '');
                return `<tr${e.voided ? ' class="row--void" style="color:var(--text-muted); text-decoration:line-through;"' : ''}>
                    <td>${formatDate(e.date)}</td>
                    <td>${escapeHtml(e.payee || '')}</td>
                    <td>${escapeHtml(e.reference || '')}</td>
                    <td>${escapeHtml(e.memo || e.description || '')}</td>
                    <td>${src}${e.voided ? ' <span class="badge badge-void" style="text-decoration:none;">void</span>' : ''}${TxnEdit.button(e)}</td>
                    <td class="amount">${e.debit > 0 ? formatCurrency(e.debit) : ''}</td>
                    <td class="amount">${e.credit > 0 ? formatCurrency(e.credit) : ''}</td>
                    <td class="amount">${formatCurrency(e.running_balance)}</td>
                    ${data.from_zero ? '' : `<td style="text-align:center;">${mark ? `<span title="${mark === 'R' ? 'Reconciled' : 'Cleared'}">${mark}</span>` : ''}</td>`}
                </tr>`;
            }).join('');
            const entries = data.entries || [];
            const closing = entries.length ? entries[entries.length - 1].running_balance : data.opening_balance;
            // An income or expense account (#1635, `from_zero`): no opening
            // figure, no balance brought forward and no cleared column; the
            // running total starts at zero and ends on the statement's figure.
            const fromZero = !!data.from_zero;
            // Save CSV / Save PDF, as the other reports have (#333): the
            // account and range on the screen, the class and job with them
            const exportQs = q.toString();
            return `<div id="drilldown-body" style="font-size:11px; color:var(--gray-500);">
                ${ReportsPage._exportButtons('account-transactions', exportQs)}
                <p style="margin-bottom:8px; color:var(--gray-500); font-size:12px;">
                    ${accountLabel({ account_number: data.account.number, name: data.account.name }, null, ' · ')}
                    ${data.class_name ? `&middot; ${T('Class')}: <strong>${escapeHtml(data.class_name)}</strong>` : ''}
                    ${jobOn && data.job_name ? `&middot; ${T('Job')}: <strong>${escapeHtml(data.job_name)}</strong>` : ''}
                    &middot; ${formatDate(data.start_date)} → ${formatDate(data.end_date)}${ReportsPage._basisWords(data)}
                    ${fromZero ? '' : `&middot; Opening: <strong>${formatCurrency(data.opening_balance)}</strong>`}
                    &middot; Net: <strong>${formatCurrency(data.period_net)}</strong>
                </p>${ReportsPage._basisNote(data)}
                <div class="table-container"><table>
                    <thead><tr>
                        <th scope="col">Date</th><th scope="col">Payee</th><th scope="col">Ref</th><th scope="col">Memo</th><th scope="col">Source</th>
                        <th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th><th scope="col" class="amount">Running</th>
                        ${fromZero ? '' : '<th scope="col" aria-label="Cleared" title="✓ cleared · R reconciled">✓</th>'}
                    </tr></thead>
                    <tbody>
                        ${fromZero ? '' : `<tr style="color:var(--text-muted);"><td></td><td colspan="6">Balance brought forward</td><td class="amount">${formatCurrency(data.opening_balance)}</td><td></td></tr>`}
                        ${rows || `<tr><td colspan="${fromZero ? 8 : 9}" style="text-align:center; color:var(--gray-400);">No entries in range</td></tr>`}
                        <tr style="font-weight:600; background:var(--gray-50);">
                            <td colspan="5">Period total</td>
                            <td class="amount">${formatCurrency(data.period_debit)}</td>
                            <td class="amount">${formatCurrency(data.period_credit)}</td>
                            <td class="amount">${formatCurrency(closing)}</td>${fromZero ? '' : '<td></td>'}
                        </tr>
                    </tbody>
                </table></div></div>`;
        }, 'Dates', false, { reportType: 'account_transactions', view: 'account-transactions', params, toolbar, actions: backBtn, wide: true, prefill: { period, start_date: startDate, end_date: endDate } });
    },

    // The P&L's total rows by the key their figure is under, and the set
    // of accounts behind each (#479).
    _PL_TOTAL_SETS: {
        total_operating_income: 'income', total_cogs: 'cogs', operating_gross_profit: 'gross_profit',
        total_operating_expenses: 'expenses', net_operating_income: 'net_operating_income',
        total_other_income: 'other_income', total_other_expense: 'other_expense',
        net_other_income: 'net_other_income', net_income: 'net_income',
    },
    // the grid's column keys for the same rows (P&L by Class / by Job)
    _GRID_TOTAL_SETS: {
        operating_income: 'income', cogs: 'cogs', operating_gross_profit: 'gross_profit',
        operating_expenses: 'expenses', net_operating_income: 'net_operating_income',
        other_income: 'other_income', other_expense: 'other_expense',
        net_other_income: 'net_other_income', net_income: 'net_income',
    },

    // A P&L total's own words (#479): what its row says on the statement.
    _SET_WORDS: {
        income: () => T('Total Income'), cogs: 'Total Cost of Goods Sold', expenses: 'Total Expenses',
        other_income: () => T('Total Other Income'), other_expense: 'Total Other Expense',
        gross_profit: 'Gross Profit', net_operating_income: () => T('Net Operating Income'),
        net_other_income: () => T('Net Other Income'), net_income: () => T('Net Income'),
    },
    _setLabel(section) {
        const w = Object.hasOwn(ReportsPage._SET_WORDS, String(section || '')) ? ReportsPage._SET_WORDS[section] : null;
        return w ? (typeof w === 'function' ? w() : w) : String(section || '');
    },

    // A statement total's link (#479): the row's own words, and its
    // drill-down for the accounts behind it. `set` is { section } or
    // { family } (a parent's id); `scope` the class, job and adjusting
    // choice the statement is on; `from` the view to go back to.
    _setLink(text, set, label, range, scope, from) {
        const s = scope || {};
        const key = set.family ? `family:${set.family}` : `set:${set.section}`;
        const call = `ReportsPage.openSetDrillDown(${JSON.stringify(set)},${JSON.stringify(label)},${JSON.stringify(range.start)},${JSON.stringify(range.end)},${JSON.stringify(s.class_id || null)},${JSON.stringify(s.class_name || null)},${JSON.stringify(from)},${JSON.stringify({ job_id: s.job_id, job_name: s.job_name, exclude_adjusting: s.exclude_adjusting })})`;
        return `<a href="javascript:void(0)" class="pl-total-link" style="color:var(--text-link); text-decoration:none;" data-row-key="${escapeHtml(key)}" title="The transactions behind ${escapeHtml(label)}" onclick="${escapeHtml(call)}">${text}</a>`;
    },

    // The drill-down for a set of accounts (#479): a P&L total (Total
    // Income, Gross Profit, Net Income, …) or a sub-account family, on the
    // statement's dates, class, job and adjusting-entries choice. Every
    // line of the set in date order with its account, signed toward the
    // total, and a running total that ends on the statement's figure. Its
    // address is the drill-down's with section= or family= in place of
    // account_id; Back returns to the statement that opened it.
    async openSetDrillDown(set, label, startDate, endDate, classId = null, className = null, from = null, extra = {}) {
        const section = set && set.section ? String(set.section) : null;
        const family = set && set.family ? parseInt(set.family, 10) || null : null;
        if (!section && !family) { toast('No total on this row', 'error'); return; }
        if (section && !Object.hasOwn(ReportsPage._SET_WORDS, section)) { toast(`There is no total called "${section}"`, 'error'); return; }
        classId = classId ? parseInt(classId, 10) || null : null;
        extra = extra || {};
        const jobGiven = extra.job_id !== undefined && extra.job_id !== null && extra.job_id !== '';
        const jobId = jobGiven ? parseInt(extra.job_id, 10) : null;
        const jobOn = jobGiven && !Number.isNaN(jobId);
        const adj = ['1', 'true', true].includes(extra.exclude_adjusting);
        const back = ReportsPage._view(from) ? from : null;
        const params = {
            section: section || undefined, family: family || undefined,
            period: undefined, start_date: undefined, end_date: undefined,
            class_id: classId, job_id: jobOn ? String(jobId) : undefined,
            exclude_adjusting: adj ? 'true' : undefined, basis: ReportsPage._drillBasis(extra, back) || undefined, from: back || undefined,
        };
        ReportsPage._leaveFrom();
        let backBtn = '';
        if (back) {
            const v = ReportsPage._view(back);
            const backParams = { start_date: startDate, end_date: endDate };
            if ((v.keep || []).includes('class_id') && classId) backParams.class_id = classId;
            if (ReportsPage._viewReturn[back]) Object.assign(backParams, ReportsPage._viewReturn[back]);
            backBtn = ReportsPage._backButton(back, backParams, back === 'profit-loss-class' ? (className || T('Class')) : '');
        }
        let name = label || (section ? ReportsPage._setLabel(section) : '');
        const title = (n, cls, job) => `Drill-down — ${n || 'Total'}${cls ? ` · ${cls}` : ''}${job ? ` · ${T('Job')}: ${job}` : ''}`;
        await ReportsPage.openPeriodModal(title(name, className, extra.job_name), ReportsPage.defaultPeriod(), async (_period, range, p) => {
            const q = new URLSearchParams({ start_date: range.start, end_date: range.end });
            if (p.section) q.set('section', p.section);
            if (p.family) q.set('family', p.family);
            if (p.class_id) q.set('class_id', p.class_id);
            if (p.job_id !== undefined && p.job_id !== null && p.job_id !== '') q.set('job_id', p.job_id);
            if (p.exclude_adjusting) q.set('exclude_adjusting', 'true');
            if (p.basis) q.set('basis', p.basis);
            const data = await API.get(`/reports/account-transactions?${q.toString()}`);
            name = data.set.label;
            $('#modal-title').textContent = title(name, data.class_name, data.job_name);
            if (back === 'profit-loss-class' && !className && data.class_name) {
                const btn = $('#modal-body [data-back-to="profit-loss-class"]');
                if (btn) btn.textContent = ReportsPage._backText(back, data.class_name);
            }
            const rows = (data.entries || []).map(e => {
                const link = e.source_link || `/#/journal/${e.transaction_id}`;
                const words = `${e.type}${e.num ? ` ${e.num}` : ''}, ${formatDate(e.date)}`;
                return `<tr${e.voided ? ' class="row--void" style="color:var(--text-muted); text-decoration:line-through;"' : ''}>
                    <td>${formatDate(e.date)}</td>
                    <td>${escapeHtml(e.account_label || '')}</td>
                    <td><a href="${escapeHtml(link)}" data-row-open data-row-key="line:${escapeHtml(String(e.line_id))}" aria-label="${escapeHtml(words)}" onclick="ReportsPage._leaveFrom(this)" style="color:var(--text-link); text-decoration:none;">${escapeHtml(e.type)}</a>${e.voided ? ' <span class="badge badge-void" style="text-decoration:none;">void</span>' : ''}${TxnEdit.button(e)}</td>
                    <td>${escapeHtml(e.num || '')}</td>
                    <td>${escapeHtml(e.name || '')}</td>
                    <td>${escapeHtml(e.memo || '')}</td>
                    <td class="amount">${formatCurrency(e.amount)}</td>
                    <td class="amount">${formatCurrency(e.running_balance)}</td>
                </tr>`;
            }).join('');
            const scope = [
                data.class_name ? `${T('Class')}: <strong>${escapeHtml(data.class_name)}</strong>` : '',
                data.job_name ? `${T('Job')}: <strong>${escapeHtml(data.job_name)}</strong>` : '',
                data.exclude_adjusting ? 'adjusting entries left out' : '',
                ReportsPage._basisName(data),
            ].filter(Boolean).join(' &middot; ');
            const signed = ['gross_profit', 'net_operating_income', 'net_other_income', 'net_income'].includes(data.set.section);
            return `<div id="drilldown-body" style="font-size:11px; color:var(--gray-500);">
                ${ReportsPage._exportButtons('account-transactions', q.toString())}
                <p style="margin-bottom:8px; color:var(--gray-500); font-size:12px;">
                    ${escapeHtml(data.set.label)} &middot; ${data.account_ids.length} ${data.account_ids.length === 1 ? 'account' : 'accounts'}
                    ${scope ? `&middot; ${scope}` : ''}
                    &middot; ${formatDate(data.start_date)} → ${formatDate(data.end_date)}
                    &middot; Total: <strong>${formatCurrency(data.period_net)}</strong>
                    ${signed ? `<br>${T('Income')} adds and costs subtract, so the running total ends on the statement's figure.` : ''}
                </p>${ReportsPage._basisNote(data)}
                <div class="table-container"><table>
                    <caption class="visually-hidden">${escapeHtml(data.set.label)}, ${escapeHtml(data.start_date)} to ${escapeHtml(data.end_date)}</caption>
                    <thead><tr>
                        <th scope="col">Date</th><th scope="col">Account</th><th scope="col">Type</th><th scope="col">Num</th><th scope="col">Name</th><th scope="col">Memo</th>
                        <th scope="col" class="amount">Amount</th><th scope="col" class="amount">Running</th>
                    </tr></thead>
                    <tbody>
                        ${rows || '<tr><td colspan="8" style="text-align:center; color:var(--gray-400);">No entries in range</td></tr>'}
                        <tr style="font-weight:600; background:var(--gray-50);">
                            <td colspan="6">${escapeHtml(data.set.label)}</td>
                            <td class="amount">${formatCurrency(data.period_net)}</td><td></td>
                        </tr>
                    </tbody>
                </table></div></div>`;
        }, 'Dates', false, { reportType: 'account_transactions', view: 'account-transactions', params, actions: backBtn, wide: true, spotlight: false, prefill: { period: extra.period || null, start_date: startDate, end_date: endDate } });
    },

    // The accounts the drill-down steps through: the report's own, in its
    // order, for the dates and class in use; every active account when it
    // came from no report (a vendor's page, a saved report). Kept for the
    // same key so a render asks once.
    _drillList: null,
    async _drillAccounts(from, range, classId, basis) {
        const key = `${from}|${range.start}|${range.end}|${classId || ''}|${basis || ''}`;
        const bq = ReportsPage._basisQs({ basis });
        if (ReportsPage._drillList && ReportsPage._drillList.key === key) return ReportsPage._drillList.list;
        const dates = `start_date=${range.start}&end_date=${range.end}`;
        const label = (a) => accountWords(a, a.account_name || a.name);
        const pick = (groups) => groups.flat().filter(a => a && a.account_id).map(a => ({ id: a.account_id, label: label(a) }));
        let list = [];
        try {
            let d;
            switch (from) {
                case 'profit-loss': case 'profit-loss-class': case 'profit-loss-by-class':
                    d = await API.get(`/reports/profit-loss?${dates}${classId ? `&class_id=${classId}` : ''}${bq}`);
                    list = pick([d.income, d.cogs, d.expenses]); break;
                case 'balance-sheet':
                    d = await API.get(`/reports/balance-sheet?as_of_date=${range.end}${bq}`);
                    list = pick([d.assets, d.liabilities, d.equity]); break;
                case 'statement-of-financial-position':
                    d = await API.get(`/reports/statement-of-financial-position?as_of_date=${range.end}${bq}`);
                    list = pick([d.assets, d.liabilities, d.net_assets]); break;
                case 'general-ledger':
                    d = await API.get(`/reports/general-ledger?${dates}${bq}`);
                    list = pick([d.accounts]); break;
                case 'trial-balance':
                    d = await API.get(`/reports/trial-balance?${dates}${bq}`);
                    list = pick([d.items]); break;
                case 'cash-flow':
                    d = await API.get(`/reports/cash-flow?${dates}`);
                    list = pick([d.adjustments || [], d.working_capital || [], d.investing, d.financing]); break;
                default:
                    d = await API.get('/accounts');
                    list = d.map(a => ({ id: a.id, label: accountWords(a) }));
            }
        } catch (e) { list = []; }
        ReportsPage._drillList = { key, list };
        return list;
    },

    // The toolbar's selects, from what the server said: the account list
    // with the one shown (added if the report lacks it), the classes
    // (archived ones included, so the one shown is there), and
    // Previous/Next disabled at the ends. Where in the walk, "3 of 23:
    // 1000 - Checking", is a status (role=status, aria-live), so a screen
    // reader hears where Next landed, as it hears the grid's "Column n of
    // m" (macOS gate NEW-39): the title changes with it but is not live.
    _classList: null,
    async _fillDrillToolbar(data, accounts) {
        const acct = $('#drill-account');
        const cls = $('#drill-class');   // none while Classes is turned off (#1648)
        if (!acct) return;
        const list = accounts.some(a => a.id === data.account.id) ? accounts
            : [{ id: data.account.id, label: accountWords({ account_number: data.account.number, name: data.account.name }) }, ...accounts];
        acct.innerHTML = list.map(a => `<option value="${a.id}" ${a.id === data.account.id ? 'selected' : ''}>${escapeHtml(a.label)}</option>`).join('');
        const i = list.findIndex(a => a.id === data.account.id);
        const prev = $('#drill-prev'), next = $('#drill-next'), pos = $('#drill-position');
        const focused = document.activeElement;
        if (prev) prev.disabled = i <= 0;
        if (next) next.disabled = i < 0 || i >= list.length - 1;
        // A button disabled under the keyboard (Next at the last account)
        // drops focus to the page; the other one takes it instead.
        if (focused === next && next.disabled && prev && !prev.disabled) focusFor(prev, _byKeyboard());
        else if (focused === prev && prev.disabled && next && !next.disabled) focusFor(next, _byKeyboard());
        if (pos) pos.textContent = list.length > 1 && i >= 0 ? `${i + 1} of ${list.length}: ${list[i].label}` : '';
        if (!ReportsPage._classList) {
            try { ReportsPage._classList = await API.get('/classes?include_archived=true'); } catch (e) { ReportsPage._classList = []; }
        }
        const classes = ReportsPage._classList.slice();
        if (data.class_id && !classes.some(c => c.id === data.class_id)) classes.push({ id: data.class_id, name: data.class_name });
        if (cls) cls.innerHTML = ClassPick.options(classes, { selected: data.class_id, mark: true, lead: `<option value="">All ${T('classes')}</option>` });
    },

    // Previous / Next account: the select's neighbour, applied in place.
    _drillStep(dir) {
        const sel = $('#drill-account');
        if (!sel) return;
        const i = sel.selectedIndex + dir;
        if (i < 0 || i >= sel.options.length) return;
        sel.selectedIndex = i;
        ReportsPage.setParam('account_id', sel.value);
    },

    // opts.allDates false leaves All dates out: an as-of report (the
    // Balance Sheet) reads one date, and All dates has no end of its own.
    periodOptions(selected, opts = {}) {
        const options = [
            ...(opts.allDates === false ? [] : [["all_dates", "All dates"]]),
            ["this_month", "This Month"],
            ["this_quarter", "This Quarter"],
            ["this_year", "This Year"],
            ["this_year_to_date", "This Year to Date"],
            ["last_month", "Last Month"],
            ["last_quarter", "Last Quarter"],
            ["last_year", "Last Year"],
            ["last_year_to_date", "Last Year to Date"],
        ];
        // Fiscal-year presets only when the company has a non-January fiscal
        // year set (#444); a January start IS the calendar year, so the
        // calendar presets already cover it.
        // A period calendar's year (#1504) never is the calendar year.
        const fym = App.settings && App.settings.fiscal_year_start_month;
        // A period calendar's periods and fiscal quarters (#1504), the
        // quarters only where the scheme has them (13 four-week periods
        // have none); the dates come from fiscal_calendar.js.
        if (ReportsPage._weeksCalendar()) {
            options.push(
                ["this_period", "This Period"],
                ["last_period", "Last Period"],
                ["period_to_date", "Period to Date"],
            );
            if (ReportsPage._fiscalQuarters()) {
                options.push(
                    ["this_fiscal_quarter", "This Fiscal Quarter"],
                    ["last_fiscal_quarter", "Last Fiscal Quarter"],
                );
            }
        }
        if ((fym && String(fym) !== "1") || ReportsPage._weeksCalendar()) {
            options.push(
                ["this_fiscal_year", "This Fiscal Year"],
                ["this_fiscal_year_to_date", "This Fiscal Year to Date"],
                ["last_fiscal_year", "Last Fiscal Year"],
                ["last_fiscal_year_to_date", "Last Fiscal Year to Date"],
            );
        }
        options.push(["custom", "Custom Date"]);
        return options.map(([value, label]) =>
            `<option value="${value}" ${value === selected ? "selected" : ""}>${label}</option>`
        ).join("");
    },

    // First month of the fiscal year, 1-12 (1 = calendar year). Mirrors
    // app/services/fiscal_year.start_month (#444).
    _fiscalYearStartMonth() {
        const m = parseInt((App.settings && App.settings.fiscal_year_start_month) || "1", 10);
        return (m >= 1 && m <= 12) ? m : 1;
    },

    // The date of the first transaction in the books, for All dates (#707):
    // a QuickBooks Online export's reports are "All Dates", and a missing
    // start date means the fiscal year to the report routes. Read again on
    // every All dates render (an import moves it); null with no books yet.
    _firstDate: null,

    async loadFirstDate() {
        const data = await API.get('/reports/first-date');
        ReportsPage._firstDate = (data && data.first_date) || null;
        return ReportsPage._firstDate;
    },

    // The company's fiscal calendar (#1504), read from its settings by
    // fiscal_calendar.js; null where that file is not loaded (a page probe),
    // which then reads the start month alone, as before.
    _fiscalCal() {
        return typeof FiscalCalendar !== 'undefined'
            ? FiscalCalendar.fromSettings((typeof App !== 'undefined' && App.settings) || {})
            : null;
    },

    // True when the company is on a 52/53-week period calendar (#1504).
    _weeksCalendar() {
        const cal = ReportsPage._fiscalCal();
        return !!(cal && FiscalCalendar.isWeeks(cal));
    },

    // True on a period calendar whose year has fiscal quarters (4-4-5,
    // 4-5-4, 5-4-4); false on 13 four-week periods and on months (#1504).
    _fiscalQuarters() {
        const cal = ReportsPage._fiscalCal();
        return !!(cal && FiscalCalendar.isWeeks(cal) && FiscalCalendar.PERIOD_WEEKS[cal.scheme].length === 12);
    },

    // [first day, last day] of the fiscal year containing `on` (a Date).
    // Mirrors app/services/fiscal_calendar.year_bounds (#444, #1504).
    _fiscalYearBounds(on) {
        const cal = ReportsPage._fiscalCal();
        if (cal) return FiscalCalendar.yearBounds(cal, on);
        const m0 = ReportsPage._fiscalYearStartMonth() - 1;  // JS 0-based month
        const year = on.getMonth() >= m0 ? on.getFullYear() : on.getFullYear() - 1;
        return [new Date(year, m0, 1), new Date(year + 1, m0, 0)];
    },

    // First day of the fiscal year containing `today` (a Date): the most
    // recent first-of-start-month on months, the day after the last year
    // end on a period calendar. Mirrors app/services/fiscal_year (#444).
    _fiscalYearStart(today) {
        return ReportsPage._fiscalYearBounds(today)[0];
    },

    // A fiscal year back (dir -1) or on (1) from `dt`, on a period
    // calendar (#1504): the same day of the year, a year's last day staying
    // its last (a 52-week year next to a 53-week one differs by a week).
    _shiftFiscalYear(dt, dir) {
        const [s, e] = ReportsPage._fiscalYearBounds(dt);
        const [ts, te] = ReportsPage._fiscalYearBounds(
            dir > 0 ? new Date(e.getFullYear(), e.getMonth(), e.getDate() + 1)
                : new Date(s.getFullYear(), s.getMonth(), s.getDate() - 1));
        if (dt.getTime() === e.getTime()) return te;
        const offset = Math.round((Date.UTC(dt.getFullYear(), dt.getMonth(), dt.getDate()) - Date.UTC(s.getFullYear(), s.getMonth(), s.getDate())) / 86400000);
        const moved = new Date(ts.getFullYear(), ts.getMonth(), ts.getDate() + offset);
        return moved > te ? te : moved;
    },

    // The period a report opens on: the fiscal year to date (#444). A
    // January start on months is the calendar year, whose own preset says
    // so; a period calendar's year never is (#1504).
    defaultPeriod() {
        return ReportsPage._fiscalYearStartMonth() === 1 && !ReportsPage._weeksCalendar()
            ? "this_year_to_date" : "this_fiscal_year_to_date";
    },

    // How far Previous / Next period move a preset, in months: a month, a
    // quarter, or a year — the fiscal presets a fiscal year, which from a
    // fiscal-year start is twelve months to the next one (#444). Custom
    // has none of its own (see _rangeStep).
    _PERIOD_MONTHS: {
        this_month: 1, last_month: 1,
        this_quarter: 3, last_quarter: 3,
        this_year: 12, this_year_to_date: 12, last_year: 12, last_year_to_date: 12,
        this_fiscal_year: 12, this_fiscal_year_to_date: 12,
        last_fiscal_year: 12, last_fiscal_year_to_date: 12,
    },

    _parseIso(text) {
        const [y, m, d] = String(text).split('-').map(Number);
        return new Date(y, m - 1, d);
    },

    _isMonthEnd(dt) {
        return new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() + 1).getDate() === 1;
    },

    // The step of a period preset on a period calendar (#1504): a period,
    // or a fiscal quarter; null for any other choice.
    _FISCAL_UNIT_STEPS: {
        this_period: { fiscalPeriods: 1 }, last_period: { fiscalPeriods: 1 }, period_to_date: { fiscalPeriods: 1 },
        this_fiscal_quarter: { fiscalQuarters: 1 }, last_fiscal_quarter: { fiscalQuarters: 1 },
    },

    // A custom range's own step: whole months (first of a month to the end
    // of one) step by their count of months, any other range by its days.
    // On a period calendar (#1504) a range of whole fiscal years, quarters
    // or periods steps by them first: a period is not a month.
    _rangeStep(range) {
        const s = ReportsPage._parseIso(range.start), e = ReportsPage._parseIso(range.end);
        if (ReportsPage._weeksCalendar()) {
            const whole = FiscalCalendar.wholeUnits(ReportsPage._fiscalCal(), s, e);
            if (whole && whole.unit === 'year') return { fiscalYears: whole.count };
            if (whole && whole.unit === 'quarter') return { fiscalQuarters: whole.count };
            if (whole && whole.unit === 'period') return { fiscalPeriods: whole.count };
        }
        if (s.getDate() === 1 && ReportsPage._isMonthEnd(e)) {
            return { months: (e.getFullYear() - s.getFullYear()) * 12 + e.getMonth() - s.getMonth() + 1 };
        }
        return { days: Math.round((e - s) / 86400000) + 1 };
    },

    // One date moved by a step; a month end stays a month end and a day
    // past the shorter month's last is its last (Aug 31 back a month is
    // Jul 31, Mar 31 back is Feb 28).
    _shiftDate(iso, step, dir) {
        const dt = ReportsPage._parseIso(iso);
        if (step.fiscalYears > 1) return ReportsPage._isoDate(FiscalCalendar.shift(ReportsPage._fiscalCal(), dt, 'year', dir * step.fiscalYears));
        if (step.fiscalYears) return ReportsPage._isoDate(ReportsPage._shiftFiscalYear(dt, dir));
        // a period or fiscal quarter on a period calendar (#1504)
        if (step.fiscalPeriods) return ReportsPage._isoDate(FiscalCalendar.shift(ReportsPage._fiscalCal(), dt, 'period', dir * step.fiscalPeriods));
        if (step.fiscalQuarters) return ReportsPage._isoDate(FiscalCalendar.shift(ReportsPage._fiscalCal(), dt, 'quarter', dir * step.fiscalQuarters));
        if (step.days) return ReportsPage._isoDate(new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() + dir * step.days));
        const first = new Date(dt.getFullYear(), dt.getMonth() + dir * step.months, 1);
        const last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
        const day = ReportsPage._isMonthEnd(dt) ? last : Math.min(dt.getDate(), last);
        return ReportsPage._isoDate(new Date(first.getFullYear(), first.getMonth(), day));
    },

    // Whether Prev / Next has a period to step to: All dates is every
    // date there is, so both are disabled on it rather than left looking
    // live and doing nothing (#813).
    periodSteps(period) {
        return period !== "all_dates";
    },

    // Previous / Next period on the open report (-1 / 1).
    stepPeriod(dir) {
        if (ReportsPage._live && ReportsPage._live.step) ReportsPage._live.step(dir);
    },

    _pad(value) {
        return String(value).padStart(2, "0");
    },

    _isoDate(dateObj) {
        return `${dateObj.getFullYear()}-${ReportsPage._pad(dateObj.getMonth() + 1)}-${ReportsPage._pad(dateObj.getDate())}`;
    },

    _quarterStart(monthIndex) {
        return Math.floor(monthIndex / 3) * 3;
    },

    getDateRange(period, customStart = null, customEnd = null) {
        const today = new Date();
        const year = today.getFullYear();
        const month = today.getMonth();
        const day = today.getDate();
        let start;
        let end;

        switch (period) {
            case "this_month":
                start = new Date(year, month, 1);
                end = new Date(year, month + 1, 0);
                break;
            case "this_quarter": {
                const qStart = ReportsPage._quarterStart(month);
                start = new Date(year, qStart, 1);
                end = new Date(year, qStart + 3, 0);
                break;
            }
            case "this_year":
                start = new Date(year, 0, 1);
                end = new Date(year, 11, 31);
                break;
            case "this_year_to_date":
                start = new Date(year, 0, 1);
                end = today;
                break;
            case "last_month":
                start = new Date(year, month - 1, 1);
                end = new Date(year, month, 0);
                break;
            case "last_quarter": {
                const thisQuarterStart = ReportsPage._quarterStart(month);
                start = new Date(year, thisQuarterStart - 3, 1);
                end = new Date(year, thisQuarterStart, 0);
                break;
            }
            case "last_year":
                start = new Date(year - 1, 0, 1);
                end = new Date(year - 1, 11, 31);
                break;
            case "last_year_to_date":
                start = new Date(year - 1, 0, 1);
                end = new Date(year - 1, month, Math.min(day, new Date(year - 1, month + 1, 0).getDate()));
                break;
            case "this_fiscal_year":
                [start, end] = ReportsPage._fiscalYearBounds(today);
                break;
            case "this_fiscal_year_to_date":
                start = ReportsPage._fiscalYearStart(today);
                end = today;
                break;
            case "last_fiscal_year": {
                const s = ReportsPage._fiscalYearStart(today);
                [start, end] = ReportsPage._fiscalYearBounds(new Date(s.getFullYear(), s.getMonth(), s.getDate() - 1));
                break;
            }
            case "last_fiscal_year_to_date": {
                const s = ReportsPage._fiscalYearStart(today);
                if (ReportsPage._weeksCalendar()) {
                    // the same day of last year's period year (#1504)
                    start = ReportsPage._shiftFiscalYear(s, -1);
                    end = ReportsPage._shiftFiscalYear(today, -1);
                    break;
                }
                start = new Date(s.getFullYear() - 1, s.getMonth(), 1);
                // the same point one year earlier, as Last Year to Date does
                end = new Date(year - 1, month, Math.min(day, new Date(year - 1, month + 1, 0).getDate()));
                break;
            }
            // a period calendar's periods and fiscal quarters (#1504)
            case "this_period":
            case "last_period":
            case "period_to_date": {
                const cal = ReportsPage._fiscalCal();
                let p = FiscalCalendar.periodOf(cal, today);
                if (period === "last_period") p = FiscalCalendar.periodOf(cal, FiscalCalendar._addDays(p.start, -1));
                start = p.start;
                end = period === "period_to_date" ? today : p.end;
                break;
            }
            case "this_fiscal_quarter":
            case "last_fiscal_quarter": {
                const cal = ReportsPage._fiscalCal();
                let q = FiscalCalendar.unitBounds(cal, today, 'quarter');
                if (q && period === "last_fiscal_quarter") q = FiscalCalendar.unitBounds(cal, FiscalCalendar._addDays(q[0], -1), 'quarter');
                if (!q) { start = ReportsPage._fiscalYearStart(today); end = today; break; }
                [start, end] = q;
                break;
            }
            case "all_dates":
                // from the first transaction to today; with no books yet,
                // the fiscal year to date (there is nothing before it)
                return {
                    start: ReportsPage._firstDate || ReportsPage._isoDate(ReportsPage._fiscalYearStart(today)),
                    end: ReportsPage._isoDate(today),
                };
            case "custom":
                return {
                    start: customStart || ReportsPage._isoDate(ReportsPage._fiscalYearStart(today)),
                    end: customEnd || ReportsPage._isoDate(today),
                };
            default:
                start = ReportsPage._fiscalYearStart(today);
                end = today;
                break;
        }

        return {
            start: ReportsPage._isoDate(start),
            end: ReportsPage._isoDate(end),
        };
    },

    getAsOfDate(period, customEnd = null) {
        if (period === "custom") return customEnd || todayISO();
        return ReportsPage.getDateRange(period).end;
    },

    // A report of one day (a balance sheet, an aging, Books Check) has one
    // date box, named for what it is. It used to show From and To, and only
    // To was read (#1882). The From box stays in the page, out of sight and
    // out of the tab order, for the code that reads both.
    customRangeHtml(initialStart, initialEnd, oneDay = false) {
        return `
            <div id="report-custom-range" style="display:none; margin:4px 0 12px 0; font-size:11px; align-items:center; gap:8px;">
                <label for="report-custom-start"${oneDay ? ' style="display:none;"' : ''}>From:</label>
                <input id="report-custom-start" type="date" value="${initialStart}"${oneDay ? ' style="display:none;"' : ''}>
                <label for="report-custom-end">${oneDay ? 'As of:' : 'To:'}</label>
                <input id="report-custom-end" type="date" value="${initialEnd}">
            </div>`;
    },

    toggleCustomRange() {
        const select = $("#report-period-select");
        const row = $("#report-custom-range");
        if (!select || !row) return;
        row.style.display = select.value === "custom" ? "flex" : "none";
    },

    // A report's window fills the app window when asked (#1785). A report
    // opens in a dialog 700px wide at most, which on a laptop is a small
    // window in the middle of the screen to read a Cash Flow statement
    // through. Fill window makes it as large as the window allows, and
    // Smaller window puts it back. Kept on this computer, like Text size
    // (text_size.js), so the next report opens the same way; the choice is
    // about this screen, not the sign-in or the company. Screen only:
    // nothing printed or saved as a PDF changes.
    _FILL_KEY: 'slowbooks.reports.fill',
    _FILL_HELP: 'Make this report as large as the window allows, or put it back. Kept on this computer.',
    _fills() {
        try { return !!window.localStorage && window.localStorage.getItem(ReportsPage._FILL_KEY) === '1'; }
        catch (e) { return false; }
    },
    _fillLabel(fills) { return fills ? 'Smaller window' : 'Fill window'; },
    // The button, for a report's row of buttons: the shared shell's, and
    // the few reports that draw their own dialog (the 1099 Summary, Past
    // customers, Reconciliation Reports and a reconciliation's own report,
    // Fixed Asset Reconciliation, Year-End Giving Statements). Each passes
    // { fill: _fills() } to openModal beside it.
    _fillButton(fills) {
        return `<button type="button" class="btn btn-secondary" id="report-fill-btn" onclick="ReportsPage.toggleFill()"
                    title="${ReportsPage._FILL_HELP}">${ReportsPage._fillLabel(fills)}</button>`;
    },
    // The dialog's own fill (dialog_frame.js), which the button in its title
    // bar and a double-click there use too; it calls keepFill for a report.
    toggleFill() { DialogFrame.toggleFill(); },
    keepFill(fills) {
        try {
            if (fills) window.localStorage.setItem(ReportsPage._FILL_KEY, '1');
            else window.localStorage.removeItem(ReportsPage._FILL_KEY);
        } catch (e) {
            // storage refused (private mode): the size lasts this report only
        }
        const btn = document.getElementById('report-fill-btn');
        if (btn) btn.textContent = ReportsPage._fillLabel(fills);
    },

    // A wide report's sticky scrollbar (stickyScrollbars, utils.js) is
    // sized to the table; the window's size changes it, so it is redone
    // (wired when the app starts, App.init, like _gridFit).
    _resizeSticky() {
        const content = document.getElementById('report-content');
        if (content) stickyScrollbars(content);
    },

    async openPeriodModal(title, initialPeriod, loadContent, label = "Dates", useAsOfOnly = false, opts = {}) {
        // opts.reportType (string) — when set, adds an "Add to Saved Reports" button
        // that captures the current period/range as parameters.
        // opts.prefill ({period?, start_date?, end_date?, as_of_date?}) —
        // used when reopening a saved report or a view's address; overrides
        // initialPeriod and pre-populates the date inputs. Dates with no
        // period mean a custom range; a period nobody knows is ignored.
        // opts.view (string) — the view's address name (ReportsPage._VIEWS):
        // each render puts the period and dates on the address bar, with
        // opts.params (an object: class_id, account_id, …) ahead of them.
        // opts.params is kept by reference and read on every render: a
        // control in the toolbar changes it through ReportsPage.setParam
        // and the view redraws on the new address. It rides into a saved
        // report's parameters too, so a class, a job or a column choice
        // reopens with the dates. A function as opts.params is called on
        // every render instead, for a view whose pickers keep their own
        // state (the General Ledger's, #236); setParam has nothing to
        // write to then.
        // opts.toolbar (html) — controls drawn once, beside the period
        // select, that stay as the report redraws (a class picker, Prev /
        // Next, a column chooser); the report's own body is redrawn by
        // loadContent(period, range, params) on every change.
        // opts.actions (html) — buttons ahead of Save and Close (a
        // "Back to …"). opts.wide — the wide dialog (openModal's), for a
        // grid with a column per class or job. opts.fileOnly — the body
        // is choices for a file made by a button (the statements pack),
        // with no figures of its own: it is drawn again when asked, never
        // by Refresh reports automatically, which would redraw the choices
        // under the user's hands. opts.hideDates — the report reads a period
        // chosen elsewhere (a year on Budget vs Actual, #1516): draw no
        // Dates choice or date boxes, and keep dates out of the view's
        // address and saved params.
        const reportType = opts.reportType || null;
        // The dates of the address or the saved report: a date that is not
        // one, or From after To (NEW-35), is said so and ignored — the view
        // starts on its usual period — and the address is then rewritten
        // to the dates in use (datesFromQuery). An as-of view has one date,
        // checked below once its box has refused or taken it. A report with
        // hideDates has no date to check: an older address's dates are
        // ignored without a word about boxes it does not draw (#1516).
        const prefill = (useAsOfOnly || opts.hideDates) ? { ...(opts.prefill || {}) } : { ...(opts.prefill || {}), ...datesFromQuery(opts.prefill) };
        const view = opts.view || null;
        const paramsObj = typeof opts.params === 'function' ? null : (opts.params || {});
        const params = () => (paramsObj ? paramsObj : opts.params());
        ReportsPage._params = paramsObj;

        const showDates = !opts.hideDates;
        const defaultCustomStart = prefill.start_date || ReportsPage._isoDate(ReportsPage._fiscalYearStart(new Date()));
        const defaultCustomEnd = prefill.end_date || prefill.as_of_date || todayISO();
        const periodChoices = { allDates: !useAsOfOnly };
        const known = showDates && ReportsPage.periodOptions('', periodChoices).includes(`value="${prefill.period}"`);
        const dated = showDates && !!(prefill.start_date || prefill.end_date || prefill.as_of_date);
        const startingPeriod = (prefill.period && known) ? prefill.period : (dated ? 'custom' : initialPeriod);

        const saveBtn = reportType
            ? `<button class="btn btn-secondary" id="report-save-btn" data-write>Add to Saved Reports…</button>`
            : '';
        const datesToolbar = showDates ? `
                <div class="form-group">
                    <label for="report-period-select">${label}</label>
                    <span style="display:inline-flex; gap:6px; align-items:center; flex-wrap:wrap;">
                        <select id="report-period-select">${ReportsPage.periodOptions(startingPeriod, periodChoices)}</select>
                        ${opts.step === false ? '' : `<button type="button" class="btn btn-sm btn-secondary" id="report-period-prev" aria-label="Previous period" onclick="ReportsPage.stepPeriod(-1)">&lsaquo; Prev</button>
                        <button type="button" class="btn btn-sm btn-secondary" id="report-period-next" aria-label="Next period" onclick="ReportsPage.stepPeriod(1)">Next &rsaquo;</button>`}
                    </span>
                </div>` : '';
        const toolbarRow = `
            <div class="form-grid report-toolbar" style="margin-bottom:4px;">
                ${datesToolbar}
                ${opts.toolbar || ''}
            </div>`;

        // as large as the window allows, when this computer asked (#1785)
        const fills = ReportsPage._fills();
        openModal(title, `
            ${toolbarRow}
            ${showDates ? ReportsPage.customRangeHtml(defaultCustomStart, defaultCustomEnd, useAsOfOnly) : ''}
            <div id="report-content">
                <div id="report-loading" style="font-size:11px; color:var(--gray-500);">Loading report...</div>
            </div>
            <div class="form-actions">
                <span id="report-refreshed" role="status" aria-live="polite" style="margin-right:auto; align-self:center; font-size:11px; color:var(--text-muted);"></span>
                ${opts.actions || ''}
                ${ReportsPage._fillButton(fills)}
                <button type="button" class="btn btn-secondary" id="report-refresh-btn" onclick="ReportsPage.refresh()"
                    title="Run the report again on the books as they are now">Refresh</button>
                ${saveBtn}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`, { wide: !!opts.wide, fill: fills });

        const select = showDates ? $("#report-period-select") : null;
        const startInput = showDates ? $("#report-custom-start") : null;
        const endInput = showDates ? $("#report-custom-end") : null;
        const content = $("#report-content");

        // A pasted as-of date that is not one: the date input refuses it
        // and the default stands. Said, rather than another date quietly
        // shown (R7 review); the address is then rewritten to the date in
        // use, and the box shows it (NEW-24).
        if (useAsOfOnly && endInput) {
            const asOfKey = prefill.end_date ? 'end_date' : 'as_of_date';
            if (prefill[asOfKey] && endInput.value !== prefill[asOfKey]) toast(`${asOfKey} in the address is not a date (${prefill[asOfKey]}) — ignored`, 'error');
        }
        if (showDates && prefill.period && !known) toast(`period in the address is not one of the choices (${prefill.period}) — ignored`, 'error');

        // Track current params so the Save button captures fresh values.
        let currentParams = {};
        // The range the report last ran on. From after To typed into the
        // boxes is refused — said, and the boxes go back to this range,
        // which the report still shows (NEW-35); on the first render, with
        // no range yet, the view's own period stands in.
        let lastRange = null;
        // The first render of the view: the only one that may move focus
        // to a spotlighted row (ReportsPage._spotlight). opts.spotlight
        // false leaves the row alone altogether — a view the server has
        // already filtered to the customer has no one row to pick out.
        let first = true;

        // how.again: the same report run again on the books as they are now
        // (Refresh, or after a change, #482): the figures change in place,
        // with no "Loading" in between; the dialog keeps its scroll, and
        // focus on a link in the report comes back to the same link.
        const render = async (how = {}) => {
            const again = !first && how && how.again === true;
            const modal = document.getElementById('modal');
            const scroll = modal ? modal.scrollTop : 0;
            const stops = () => [...content.querySelectorAll('a[href], button, input, select, [tabindex]')];
            const focusAt = again && content.contains(document.activeElement) ? stops().indexOf(document.activeElement) : -1;
            ReportsPage.toggleCustomRange();
            const steps = select ? ReportsPage.periodSteps(select.value) : true;
            for (const id of ['report-period-prev', 'report-period-next']) {
                const b = document.getElementById(id);
                if (b) b.disabled = !steps;
            }
            const custom = !!select && select.value === 'custom';
            if (!useAsOfOnly && custom) {
                const keep = lastRange || ReportsPage.getDateRange(initialPeriod);
                if (reversedRangeRefused(startInput.value, endInput.value, keep)) {
                    startInput.value = keep.start;
                    endInput.value = keep.end;
                    if (lastRange) return;  // the report on it is already showing
                }
            }
            if (again) content.setAttribute('aria-busy', 'true');
            else content.innerHTML = `<div id="report-loading" style="font-size:11px; color:var(--gray-500);">Loading report...</div>`;
            const calm = ReportsPage._cashNotice();
            try {
                const period = select ? select.value : initialPeriod;
                if (useAsOfOnly) {
                    const asOfDate = ReportsPage.getAsOfDate(period, (endInput && endInput.value) || todayISO());
                    // the box shows the date the report runs on (NEW-24)
                    if (custom && endInput && endInput.value !== asOfDate) endInput.value = asOfDate;
                    currentParams = select ? { period, as_of_date: asOfDate } : {};
                    if (view) ReportsPage.setAddress(view, { ...params(), ...currentParams });
                    content.innerHTML = await loadContent(period, { as_of_date: asOfDate }, params());
                    stickyScrollbars(content);
                } else {
                    if (select && select.value === 'all_dates') await ReportsPage.loadFirstDate();
                    const range = select
                        ? ReportsPage.getDateRange(select.value, startInput.value, endInput.value)
                        : ReportsPage.getDateRange(initialPeriod);
                    // the boxes show the dates the report runs on: a date the
                    // address had that the box refused is replaced by the
                    // one used, not left blank (NEW-24)
                    if (custom) { startInput.value = range.start; endInput.value = range.end; }
                    lastRange = range;
                    currentParams = select ? { period, start_date: range.start, end_date: range.end } : {};
                    if (view) ReportsPage.setAddress(view, { ...params(), ...currentParams });
                    content.innerHTML = await loadContent(period, range, params());
                    stickyScrollbars(content);
                }
                const restored = ReportsPage._refocusRow(content);
                if (opts.spotlight !== false && !again) ReportsPage._spotlight(content, params(), first && !restored);
                if (typeof opts.afterRender === 'function') opts.afterRender(content, first);
                if (again) {
                    if (modal) modal.scrollTop = scroll;
                    const back = focusAt >= 0 ? stops()[focusAt] : null;
                    if (back) { try { back.focus({ preventScroll: true }); } catch (e) { /* gone */ } }
                    const said = document.getElementById('report-refreshed');
                    if (said) said.textContent = `Refreshed ${new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
                }
            } catch (err) {
                content.innerHTML = `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`;
            } finally {
                calm();
                content.removeAttribute('aria-busy');
            }
            first = false;
        };
        // Previous / Next period: the dates in use moved by the period's
        // own length (a fiscal year on a fiscal preset, #444), shown as a
        // Custom range, or as the preset it lands on (This Fiscal Year back
        // one is Last Fiscal Year). Stepped once, a Custom range keeps
        // stepping by the preset's length until its dates are typed.
        let stepUnit = null;
        const step = (dir) => {
            if (!select) return;
            // All dates is every date there is: no earlier or later one
            if (select.value === 'all_dates') return;
            const months = ReportsPage._PERIOD_MONTHS[select.value];
            // a fiscal preset on a period calendar steps a period year (#1504)
            if (months) stepUnit = (/fiscal_year/.test(select.value) && ReportsPage._weeksCalendar()) ? { fiscalYears: 1 } : { months };
            // and a period preset a period, a fiscal quarter's a quarter
            const fiscalUnit = ReportsPage._FISCAL_UNIT_STEPS[select.value];
            if (fiscalUnit && ReportsPage._weeksCalendar()) stepUnit = fiscalUnit;
            if (useAsOfOnly) {
                const asOf = ReportsPage.getAsOfDate(select.value, endInput.value || todayISO());
                endInput.value = ReportsPage._shiftDate(asOf, stepUnit || { months: 12 }, dir);
            } else {
                const range = lastRange || ReportsPage.getDateRange(select.value, startInput.value, endInput.value);
                const unit = stepUnit || ReportsPage._rangeStep(range);
                stepUnit = unit;
                const next = { start: ReportsPage._shiftDate(range.start, unit, dir), end: ReportsPage._shiftDate(range.end, unit, dir) };
                startInput.value = next.start;
                endInput.value = next.end;
                const preset = Array.from(select.options).map(o => o.value).find(v => {
                    if (v === 'custom' || v === 'all_dates') return false;
                    const r = ReportsPage.getDateRange(v);
                    return r.start === next.start && r.end === next.end;
                });
                if (preset) { select.value = preset; render(); return; }
            }
            select.value = 'custom';
            render();
        };
        // The open report, for its toolbar's controls (ReportsPage.setParam,
        // ReportsPage.refresh): one period dialog is open at a time.
        ReportsPage._live = { view, params: paramsObj, render, select, step, content, fileOnly: !!opts.fileOnly };

        if (select) select.addEventListener("change", () => { stepUnit = null; render(); });
        // not on a date half typed (#1866)
        if (startInput) startInput.addEventListener("change", () => { if (dateStillTyped(startInput)) return; stepUnit = null; if (select.value === "custom" && !useAsOfOnly) render(); });
        if (endInput) endInput.addEventListener("change", () => { if (dateStillTyped(endInput)) return; stepUnit = null; if (select.value === "custom") render(); });

        if (reportType) {
            const sb = $("#report-save-btn");
            if (sb) sb.addEventListener("click", () => {
                ReportsPage.saveCurrent(reportType, { ...params(), ...currentParams });
            });
        }

        await render();
    },

    // Run the open report again on its current period and params, on the
    // books as they are now: the Refresh button, an action from the report
    // (a void, a dismissal), and Refresh reports automatically (#482).
    refresh() {
        clearTimeout(ReportsPage._refreshSoon);
        if (ReportsPage._live) return ReportsPage._live.render({ again: true });
    },

    // The open report, when it is the dialog showing (not one closed, or
    // left under another dialog).
    _liveShown() {
        const live = ReportsPage._live;
        const overlay = document.getElementById('modal-overlay');
        return !!live && !!live.content && live.content.isConnected
            && !!overlay && !overlay.classList.contains('hidden');
    },

    // "Refresh reports automatically" (#482): a per-user preference, on
    // unless turned off (the preference reports, auto_refresh false).
    // App.init reads it once (setAutoRefresh); Settings keeps it current.
    autoRefresh: true,
    setAutoRefresh(value) {
        ReportsPage.autoRefresh = !(value && value.auto_refresh === false);
    },

    // Something in the books changed (a save on this page, or in another
    // window or tab of these books): the open report runs again, once,
    // when it is showing and the preference is on.
    _changed() {
        if (!ReportsPage.autoRefresh || !ReportsPage._liveShown()) return;
        if (ReportsPage._live.fileOnly) return;  // choices for a file, no figures
        clearTimeout(ReportsPage._refreshSoon);
        ReportsPage._refreshSoon = setTimeout(() => {
            if (ReportsPage._liveShown()) ReportsPage.refresh();
        }, 150);
    },

    // Set one of the open report's params (a class, a job, a column
    // choice) and redraw; an empty value removes it from the address.
    setParam(key, value, redraw = true) {
        const live = ReportsPage._live;
        if (!live || !live.params) return;
        if (value === null || value === undefined || value === '') delete live.params[key];
        else live.params[key] = value;
        if (redraw) live.render();
    },

    async profitLoss(prefill) {
        // A P&L saved or addressed with a class is that class's own (#235):
        // the address is replaced by the class view's, so Back is not a
        // loop through the redirect.
        if (prefill && parseInt(prefill.class_id, 10)) {
            if (App.parseHash(location.hash || '#/').path === '/reports/profit-loss') {
                history.replaceState(history.state, '', ReportsPage.viewUrl('profit-loss-class', prefill));
            }
            await ReportsPage.profitLossOfClass(prefill.class_id, null, prefill);
            return;
        }
        // Compare to the same period a year earlier, with the $ and %
        // change columns on or off: toolbar checkboxes whose choices ride on
        // the address, saved reports and the PDF / CSV links.
        const opts = { ...ReportsPage._statementOpts(prefill) };
        const plParams = { ...opts.params, ...ReportsPage._compareParams(prefill) };
        // One column per month or quarter (#478): a param like the others,
        // and the grid of P&L by Class in place of the statement's table.
        // On a period calendar (#1504) a column per fiscal Period too, and
        // Quarter is the fiscal quarter, left out where the year has none.
        const choices = ReportsPage._plColumnChoices();
        const by = prefill && choices.includes(prefill.columns) ? prefill.columns : '';
        if (by) { plParams.columns = by; delete plParams.compare; delete plParams.hide_changes; }
        const columnsBox = `<div class="form-group">
                    <label for="report-columns-select">Columns</label>
                    <select id="report-columns-select" data-no-search onchange="ReportsPage.setParam('columns', this.value)">
                        <option value="" ${by ? '' : 'selected'}>Total only</option>
                        ${choices.includes('period') ? `<option value="period" ${by === 'period' ? 'selected' : ''}>Period</option>
                        ` : ''}<option value="month" ${by === 'month' ? 'selected' : ''}>Month</option>
                        ${choices.includes('quarter') ? `<option value="quarter" ${by === 'quarter' ? 'selected' : ''}>${ReportsPage._weeksCalendar() ? 'Fiscal quarter' : 'Quarter'}</option>
                        ` : ''}<option value="week" ${by === 'week' ? 'selected' : ''}>Week (Sunday–Saturday)</option>
                    </select>
                </div>`;
        await ReportsPage.openPeriodModal(T("Profit & Loss"), ReportsPage.defaultPeriod(), async (_period, range, params) => {
            if (params.columns) return ReportsPage._plByPeriod(range, params);
            const cmpBox = $('#cmp-prior');
            if (cmpBox) { cmpBox.disabled = false; cmpBox.title = ''; }
            const cmp = params.compare === 'prior_year';
            const show = !params.hide_changes;
            ReportsPage._cmpSync(params);
            const data = await API.get(`/reports/profit-loss?start_date=${range.start}&end_date=${range.end}${ReportsPage._sortQs(params)}${cmp ? '&compare=prior_year' : ''}`);
            const prior = cmp ? data.prior : null;
            ReportsPage._viewReturn['profit-loss'] = { ...ReportsPage._cmpKeep(params), start_date: range.start, end_date: range.end };
            const pdfBtn = ReportsPage._exportButtons('profit-loss', `start_date=${range.start}&end_date=${range.end}${ReportsPage._sortQs(params)}${ReportsPage._cmpQs(params)}`);
            // Build the onclick payload outside the template so we can
            // HTML-escape the embedded double quotes from JSON.stringify().
            // Otherwise the inner " breaks the outer onclick="…" attribute.
            const drillCall = (i, start, end) => escapeHtml(
                `ReportsPage.openDrillDown(${i.account_id},${JSON.stringify(i.account_label || i.account_name)},${JSON.stringify(start)},${JSON.stringify(end)},null,null,'profit-loss')`
            );
            const cols = ReportsPage._cmpCols(prior, show);
            const figures = (cur, before, item) => ReportsPage._cmpCells(cur, before, prior, show,
                item && prior ? drillCall(item, prior.start_date, prior.end_date) : null);
            // Sub-accounts beneath their parents, a total per family (#416):
            // the server's tree for the section, else its flat lines.
            const section = (items, key) => {
                const rows = (data.tree || {})[key];
                if (!items.length && !(rows && rows.length)) return `<tr><td colspan="${cols}" style="color:var(--gray-400);">None</td></tr>`;
                return ReportsPage._treeRows(rows || items, {
                    blank: '<td></td>'.repeat(cols - 1),
                    cells: (r) => figures(r.amount, r.prior_amount, r.kind === 'total' ? null : r),
                    call: (r) => drillCall(r, range.start, range.end),
                    total: (r, text) => ReportsPage._setLink(text, { family: r.account_id }, r.label, range, scope, 'profit-loss'),
                });
            };
            // a total opens the transactions behind it (#479), on the
            // statement's dates and its adjusting-entries choice
            const scope = { exclude_adjusting: params.exclude_adjusting };
            const totalLabel = (label, key) => ReportsPage._PL_TOTAL_SETS[key]
                ? ReportsPage._setLink(label, { section: ReportsPage._PL_TOTAL_SETS[key] }, label, range, scope, 'profit-loss')
                : label;
            const head = (label) => `<tr><td><strong>${label}</strong></td>${'<td></td>'.repeat(cols - 1)}</tr>`;
            const total = (label, key, style) => `<tr style="${style}"><td>${totalLabel(label, key)}</td>${figures(data[key], prior ? prior[key] : 0)}</tr>`;
            const sub = 'font-weight:600; background:var(--gray-50);';
            return `${pdfBtn}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${prior ? ` &nbsp;vs&nbsp; ${formatDate(prior.start_date)} &mdash; ${formatDate(prior.end_date)}` : ''}${ReportsPage._basisWords(data)}${ReportsPage._hideZeroWords(data)}</p>${ReportsPage._basisNote(data)}
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Account</th>${ReportsPage._cmpHead(prior, show)}</tr></thead>
                    <tbody>
                        ${head(T('Income'))}
                        ${section(data.income, 'income')}
                        ${total(T('Total Income'), 'total_operating_income', sub)}
                        ${head('Cost of Goods Sold')}
                        ${section(data.cogs, 'cogs')}
                        ${total('Gross Profit', 'operating_gross_profit', sub)}
                        ${head('Expenses')}
                        ${section(data.expenses, 'expenses')}
                        ${total('Total Expenses', 'total_operating_expenses', sub)}
                        ${ReportsPage._plOther(data, head, section, (label, key) => total(label, key, sub))}
                        ${total(T('Net Income'), 'net_income', 'font-weight:700; font-size:15px; background:var(--primary-light);')}
                    </tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'profit_loss', view: 'profit-loss', prefill, params: plParams, toolbar: opts.toolbar + columnsBox + ReportsPage._compareToolbar(plParams, 'Compare to same period last year'), wide: plParams.compare === 'prior_year' || !!plParams.columns, afterRender: () => { if (plParams.columns) ReportsPage._gridFit(); } });
    },

    // The P&L's column choices: month, quarter and week; on a period
    // calendar (#1504) period too, and quarter only where its year has
    // fiscal quarters. The server refuses the others in a sentence.
    _plColumnChoices() {
        if (!ReportsPage._weeksCalendar()) return ['month', 'quarter', 'week'];
        return ReportsPage._fiscalQuarters() ? ['period', 'month', 'quarter', 'week'] : ['period', 'month', 'week'];
    },

    // The P&L by month or quarter (#478): the period run once per column
    // and once for the Total, on P&L by Class's grid (frozen Account column,
    // Go to, ‹ Prev / Next ›, ←/→). An amount opens that account's lines
    // for that column's dates; a subtotal the lines behind it for those
    // dates (#479); a family's total its family's. The prior-year
    // comparison is off while the columns are on: one or the other.
    async _plByPeriod(range, params) {
        const by = params.columns;
        delete params.compare;
        delete params.hide_changes;
        ReportsPage._cmpSync(params);
        const box = $('#cmp-prior');
        const per = ReportsPage._weeksCalendar() ? 'period, month, quarter or week' : 'month, quarter or week';
        if (box) { box.checked = false; box.disabled = true; box.title = `Off while the ${T('P&L')} has a column per ${per}`; }
        const modal = $('#modal');
        if (modal) modal.classList.add('modal--wide');
        // _cmpSync measured the dialog narrow and raised the sidebar over
        // it; measured again wide, the sidebar stays under the grid.
        if (window.App && App.syncBack) App.syncBack();
        const qs = `start_date=${range.start}&end_date=${range.end}${ReportsPage._sortQs(params)}&columns=${by}`;
        const data = await API.get(`/reports/profit-loss?${qs}`);
        ReportsPage._viewReturn['profit-loss'] = { ...ReportsPage._cmpKeep(params), start_date: range.start, end_date: range.end };
        const args = (...xs) => xs.map(x => JSON.stringify(x)).join(',');
        const scope = params.exclude_adjusting ? { exclude_adjusting: 'true' } : {};
        const noun = { month: 'month', quarter: 'quarter', week: 'week', period: 'period' }[by] || 'quarter';
        // on a period calendar the quarters are fiscal quarters (#1504)
        const byName = by === 'quarter' && ReportsPage._weeksCalendar() ? 'Fiscal Quarter' : noun.charAt(0).toUpperCase() + noun.slice(1);
        const set = (section, c) => `ReportsPage.openSetDrillDown(${args({ section }, null, c.start_date, c.end_date, null, null, 'profit-loss', scope)})`;
        return `${ReportsPage._exportButtons('profit-loss', qs)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                ${escapeHtml(data.start_date)} — ${escapeHtml(data.end_date)}, a column per ${noun}${params.exclude_adjusting ? ', adjusting entries left out' : ''}${ReportsPage._basisWords(data, ', ')}${data.hide_zero ? ', zero balances hidden' : ''}.
                ${hint(`Click an amount for the transactions behind it; the Total column is the ${escapeHtml(T('Profit & Loss'))} for the whole period.`, `${T('Profit & Loss')} by ${byName}`)}
            </div>
            ${ReportsPage._basisNote(data)}
            ${ReportsPage._pivotGrid({
                title: `${T('Profit & Loss')} by ${byName}`,
                noun,
                kind: 'period',
                columns: data.columns.map(c => ({ ...c, id: c.key })),
                accounts: data.accounts,
                tree: data.tree,
                totals: ReportsPage._gridTotals(data), hasOther: !!data.has_other,
                totalLabel: 'Total',
                drill: (a, c) => `ReportsPage.openDrillDown(${args(a.account_id, a.account_label || a.account_path || a.account_name, c.start_date, c.end_date, null, null, 'profit-loss')})`,
                family: (r, c) => `ReportsPage.openSetDrillDown(${args({ family: r.account_id }, r.label, c ? c.start_date : range.start, c ? c.end_date : range.end, null, null, 'profit-loss', scope)})`,
                sum: (c, key) => ReportsPage._GRID_TOTAL_SETS[key] ? set(ReportsPage._GRID_TOTAL_SETS[key], c) : null,
                total: (key) => ReportsPage._GRID_TOTAL_SETS[key] ? set(ReportsPage._GRID_TOTAL_SETS[key], { start_date: range.start, end_date: range.end }) : null,
            })}`;
    },

    // Profit & Loss Detail (#477): every posted line under each P&L
    // account, QuickBooks Desktop's columns (Type, Date, Num, Name, Memo,
    // Split, Amount, Balance), a running balance and a total per account,
    // sub-accounts beneath their parents, and the P&L's section totals for
    // the same dates and filters. A line's Type opens its document; Back
    // returns here with focus on it. Class, job, sort and the adjusting
    // entries ride on the address, a saved report and the exports.
    async profitLossDetail(prefill) {
        prefill = prefill || {};
        const opts = ReportsPage._statementOpts(prefill);
        const given = (v) => v !== undefined && v !== null && v !== '';
        const params = {
            ...opts.params,
            class_id: /^\d+$/.test(prefill.class_id || '') ? prefill.class_id : undefined,
            job_id: /^\d+$/.test(String(given(prefill.job_id) ? prefill.job_id : '')) ? String(prefill.job_id) : undefined,
        };
        let classes = [], jobs = [];
        try { classes = await API.get('/classes?include_archived=true'); } catch (e) { classes = []; }
        try { jobs = await API.get('/jobs?include_inactive=true'); } catch (e) { jobs = []; }
        const jobItems = [{ id: 0, name: Terms.text('No job') }].concat(jobs.map(j => ({ id: j.id, name: j.name })));
        const toolbar = ClassPick.filter({ id: 'pld-class', group: true, attrs: ` onchange="ReportsPage.setParam('class_id', this.value)"`,
            list: classes, selected: params.class_id, mark: true, lead: '<option value="">All</option>' })
            + ReportsPage._itemPicker('pld-job', T('Job'), jobItems, params.job_id, 'job_id')
            + opts.toolbar;
        const title = `${T('Profit & Loss')} Detail`;
        await ReportsPage.openPeriodModal(title, ReportsPage.defaultPeriod(), async (_period, range, p) => {
            let qs = `start_date=${range.start}&end_date=${range.end}${ReportsPage._sortQs(p)}`;
            if (given(p.class_id)) qs += `&class_id=${encodeURIComponent(p.class_id)}`;
            if (given(p.job_id)) qs += `&job_id=${encodeURIComponent(p.job_id)}`;
            const data = await API.get(`/reports/profit-loss-detail?${qs}`);
            return ReportsPage._plDetailHtml(data, qs);
        }, "Dates", false, { reportType: 'profit_loss_detail', view: 'profit-loss-detail', prefill, params, toolbar, wide: true });
    },

    // The P&L Detail's body from the server's reply (the view's, and
    // anything else that shows it).
    _plDetailHtml(data, qs) {
        const COLS = 8;
        const pad = (depth) => 8 + 18 * depth;
        const money = (v) => `<td class="amount">${formatCurrency(v)}</td>`;
        const totalRow = (label, amount, depth, style) =>
            `<tr class="pl-detail-total" style="${style || 'font-weight:600;'}"><td colspan="6" style="padding-left:${pad(depth)}px;">${escapeHtml(label)}</td>${money(amount)}<td></td></tr>`;
        const headRow = (label, depth, em) =>
            `<tr class="pl-family"><td colspan="${COLS}" style="padding-left:${pad(depth)}px; font-weight:600;">${em ? `<em>${escapeHtml(label)}</em>` : escapeHtml(label)}</td></tr>`;
        const entryRow = (e, depth) => {
            const link = e.source_link || `/#/journal/${e.transaction_id}`;
            const name = `${e.type}${e.num ? ` ${e.num}` : ''}, ${formatDate(e.date)}`;
            const type = `<a href="${escapeHtml(link)}" data-row-open data-row-key="line:${escapeHtml(String(e.line_id))}" aria-label="${escapeHtml(name)}" onclick="ReportsPage._leaveFrom(this)" style="color:var(--text-link); text-decoration:none;">${escapeHtml(e.type)}</a>`;
            return `<tr${e.voided ? ' class="row--void" style="color:var(--text-muted); text-decoration:line-through;"' : ''}>
                <td style="padding-left:${pad(depth)}px;">${type}${e.voided ? ' <span class="badge badge-void" style="text-decoration:none;">void</span>' : ''}${TxnEdit.button(e)}</td>
                <td>${formatDate(e.date)}</td>
                <td>${escapeHtml(e.num || '')}</td>
                <td>${escapeHtml(e.name || '')}</td>
                <td>${escapeHtml(e.memo || '')}</td>
                <td>${escapeHtml(e.split || '')}</td>
                ${money(e.amount)}${money(e.balance)}
            </tr>`;
        };
        const account = (r) => headRow(r.label, r.depth + 1, r.kind === 'direct')
            + (r.entries || []).map(e => entryRow(e, r.depth + 2)).join('')
            + totalRow(`Total ${r.label}`, r.amount, r.depth + 1);
        const section = (key) => {
            const rows = (data.tree || {})[key] || [];
            if (!rows.length) return `<tr><td colspan="${COLS}" style="padding-left:${pad(1)}px; color:var(--gray-400);">None</td></tr>`;
            return rows.map(r => {
                if (r.kind === 'heading') return headRow(r.label, r.depth + 1);
                if (r.kind === 'total') return totalRow(r.label, r.amount, r.depth + 1);
                return account(r);
            }).join('');
        };
        const head = (label) => `<tr class="grid-section"><td colspan="${COLS}"><strong>${escapeHtml(label)}</strong></td></tr>`;
        const sub = 'font-weight:600; background:var(--gray-50);';
        const total = (label, key) => totalRow(label, data[key], 0, sub);
        let body = head(T('Income')) + section('income') + total(T('Total Income'), 'total_operating_income')
            + head('Cost of Goods Sold') + section('cogs') + total('Total Cost of Goods Sold', 'total_cogs')
            + total('Gross Profit', 'operating_gross_profit')
            + head('Expenses') + section('expenses') + total('Total Expenses', 'total_operating_expenses');
        if (data.has_other) {
            body += total(T('Net Operating Income'), 'net_operating_income');
            if (data.has_other_income) body += head(T('Other Income')) + section('other_income') + total(T('Total Other Income'), 'total_other_income');
            if (data.has_other_expense) body += head('Other Expense') + section('other_expense') + total('Total Other Expense', 'total_other_expense');
            body += total(T('Net Other Income'), 'net_other_income');
        }
        body += totalRow(T('Net Income'), data.net_income, 0, 'font-weight:700; font-size:15px; background:var(--primary-light);');
        const scope = [
            data.class_name ? `${T('Class')}: <strong>${escapeHtml(data.class_name)}</strong> only` : '',
            data.job_name ? `${T('Job')}: <strong>${escapeHtml(data.job_name)}</strong> only` : '',
            data.exclude_adjusting ? 'adjusting entries left out' : '',
            data.hide_zero ? 'zero balances hidden' : '',
        ].filter(Boolean).join(' &middot; ');
        return `${ReportsPage._exportButtons('profit-loss-detail', qs)}
            <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${scope ? ` &middot; ${scope}` : ''}${ReportsPage._basisWords(data)} &middot; ${data.line_count} ${data.line_count === 1 ? 'line' : 'lines'}. ${hint("A line's type opens its document.", `${T('Profit & Loss')} Detail`)}</p>${ReportsPage._basisNote(data)}
            <div class="table-container"><table class="pl-detail">
                <caption class="visually-hidden">${escapeHtml(`${T('Profit & Loss')} Detail`)}, ${escapeHtml(data.start_date)} to ${escapeHtml(data.end_date)}</caption>
                <thead><tr><th scope="col">Type</th><th scope="col">Date</th><th scope="col">Num</th><th scope="col">Name</th><th scope="col">Memo</th><th scope="col">Split</th><th scope="col" class="amount">Amount</th><th scope="col" class="amount">Balance</th></tr></thead>
                <tbody>${body}</tbody>
            </table></div>`;
    },

    // A statement section's rows, sub-accounts indented beneath their
    // parents (#416): the server's tree rows (kind account / heading /
    // direct / total, with a depth) or a flat list. `opts.cells(r)` writes
    // a row's amount cells, `opts.call(r)` its drill-down onclick (escaped),
    // `opts.blank` the empty cells of a heading. A family's total opens the
    // family's lines when the view gives `opts.total(r, text)` (#479): it
    // is several accounts, so a drill-down for the set. `opts.pad` is the
    // top level's indent (24px; the Balance Sheet's groups sit deeper).
    _treeRows(rows, opts) {
        return rows.map(r => {
            const depth = r.depth || 0;
            const pad = (opts.pad || 24) + 18 * depth;
            const label = escapeHtml(r.label || r.account_label || r.account_name);
            const link = (text) => r.account_id && opts.call
                ? `<a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" onclick="${opts.call(r)}">${text}</a>`
                : text;
            if (r.kind === 'heading') {
                return `<tr class="pl-family"><td style="padding-left:${pad}px; font-weight:600;">${label}</td>${opts.blank}</tr>`;
            }
            if (r.kind === 'total') {
                const text = r.account_id && opts.total ? opts.total(r, label) : label;
                return `<tr class="pl-family-total" style="font-weight:600;"><td style="padding-left:${pad}px;">${text}</td>${opts.cells(r)}</tr>`;
            }
            const text = r.kind === 'direct' ? `<em>${label}</em>` : label;
            return `<tr><td style="padding-left:${pad}px;">${link(text)}</td>${opts.cells(r)}</tr>`;
        }).join('');
    },

    // Other Income / Other Expense below Net Operating Income (#390): only
    // when either has a figure (the server's flags), so a section with just
    // a $0 account prints no heading and a P&L without them reads as it did.
    // `head`, `section` and `total` are the calling view's own row writers.
    _plOther(data, head, section, total) {
        if (!data.has_other) return '';
        let html = total(T('Net Operating Income'), 'net_operating_income');
        if (data.has_other_income) {
            html += head(T('Other Income')) + section(data.other_income, 'other_income') + total(T('Total Other Income'), 'total_other_income');
        }
        if (data.has_other_expense) {
            html += head('Other Expense') + section(data.other_expense, 'other_expense') + total('Total Other Expense', 'total_other_expense');
        }
        return html + total(T('Net Other Income'), 'net_other_income');
    },

    // The accounts' order on the two statements (#326): by number, then
    // name, as the Trial Balance lists them (the server's default), or by
    // name; a sub-account under its parent either way. The choice is a
    // report param, so it rides on the address, into a saved report and
    // into the PDF and CSV, and the toolbar's select is drawn once beside
    // Dates.
    _sortOpts(prefill) {
        const sort = prefill && prefill.sort === 'name' ? 'name' : '';
        const params = sort ? { sort } : {};
        const toolbar = `<div class="form-group">
                    <label for="report-sort-select">Sort by</label>
                    <select id="report-sort-select" data-no-search onchange="ReportsPage.setParam('sort', this.value === 'name' ? 'name' : '')">
                        <option value="number" ${sort ? '' : 'selected'}>Account number</option>
                        <option value="name" ${sort ? 'selected' : ''}>Account name</option>
                    </select>
                </div>`;
        return { params, toolbar };
    },
    _sortQs(params) {
        return (params && params.sort === 'name' ? '&sort=name' : '') + ReportsPage._adjQs(params) + ReportsPage._basisQs(params) + ReportsPage._hideZeroQs(params);
    },
    // The statement's basis (#483): accrual, cash, or (sent as nothing)
    // the company default when nothing is chosen. A report param like
    // Sort by, so it rides on the address, the saved report and the
    // PDF / CSV links.
    _basisQs(params) {
        const b = params && params.basis;
        return b === 'cash' || b === 'accrual' ? `&basis=${b}` : '';
    },
    // The cash basis is worked out from the accrual entries each time the
    // books change (#1843). On a very large company the first cash report
    // after a change takes a few seconds, so a report still working after a
    // moment says why. Nothing is said for a report that answers at once,
    // or for one on the accrual basis.
    _CASH_WORKING: 'Working out the cash basis. On a large company the first report after a change can take a few seconds.',
    _CASH_WORKING_AFTER_MS: 1500,
    // Whether the report in the dialog runs on the cash basis: its own
    // Basis choice, or the company's when nothing is chosen. A report with
    // no Basis choice has no cash reading.
    _onCash() {
        const pick = document.querySelector('#report-basis-select, #gl-basis, #drill-basis');
        if (!pick) return false;
        return (pick.value || ReportsPage._companyBasis()) === 'cash';
    },
    // Starts the notice for a report being drawn; the function it returns
    // calls it off, and is called when the report has answered or failed.
    _cashNotice() {
        if (!ReportsPage._onCash()) return () => {};
        const said = () => document.getElementById('report-loading') || document.getElementById('report-refreshed');
        const timer = setTimeout(() => {
            const line = said();
            if (line) line.textContent = T(ReportsPage._CASH_WORKING);
        }, ReportsPage._CASH_WORKING_AFTER_MS);
        return () => {
            clearTimeout(timer);
            const line = document.getElementById('report-refreshed');
            if (line && line.textContent === T(ReportsPage._CASH_WORKING)) line.textContent = '';
        };
    },
    // The company's own basis (Settings → Company → Reports), which a
    // report with no basis chosen runs on. The shell re-reads the settings
    // before each page draws (App.refreshSettings), so this is current.
    _companyBasis() {
        const s = (typeof App !== 'undefined' && App && App.settings) || {};
        return s.report_basis === 'cash' ? 'cash' : 'accrual';
    },
    // The Basis select itself: a toolbar group, or (id, current value,
    // change handler) wherever a view draws its own pickers. Two choices,
    // the basis the report will use picked (#1630): the one chosen, or the
    // company's when none is. Untouched, the report sends no basis and
    // keeps none in its address or saved report, so it follows the
    // company's choice if that changes; a pick is sent and kept.
    _basisSelect(id, basis, onchange, group = false) {
        const shown = basis === 'cash' || basis === 'accrual' ? basis : ReportsPage._companyBasis();
        const select = `<label for="${id}" style="font-size:11px;">Basis</label>
                    <select id="${id}" data-no-search onchange="${onchange}">
                        <option value="accrual" ${shown === 'accrual' ? 'selected' : ''}>Accrual</option>
                        <option value="cash" ${shown === 'cash' ? 'selected' : ''}>Cash</option>
                    </select>`;
        return group ? `<div class="form-group">${select}</div>` : select;
    },
    _basisOpts(prefill) {
        const basis = prefill && ['cash', 'accrual'].includes(prefill.basis) ? prefill.basis : '';
        const params = basis ? { basis } : {};
        const toolbar = ReportsPage._basisSelect('report-basis-select', basis, "ReportsPage.setParam('basis', this.value)", true);
        return { params, toolbar };
    },
    // Columns by day, week, month or year on Income by Customer and Sales
    // by Item (#1907): the Profit & Loss's Columns choice (#478), a param
    // like Basis, so it rides on the address, the saved report and the
    // PDF / CSV links. A year is the company's fiscal year.
    _SALES_COLUMNS: { day: 'Day', week: 'Week (Sunday–Saturday)', month: 'Month', year: 'Year' },
    _salesColumnsOpts(prefill) {
        const by = prefill && Object.keys(ReportsPage._SALES_COLUMNS).includes(prefill.columns) ? prefill.columns : '';
        const params = by ? { columns: by } : {};
        const toolbar = `<div class="form-group">
                    <label for="report-columns-select">Columns</label>
                    <select id="report-columns-select" data-no-search onchange="ReportsPage.setParam('columns', this.value)">
                        <option value="" ${by ? '' : 'selected'}>Total only</option>
                        ${Object.entries(ReportsPage._SALES_COLUMNS).map(([k, label]) => `<option value="${k}" ${by === k ? 'selected' : ''}>${label}</option>`).join('')}
                    </select>
                </div>`;
        return { params, toolbar };
    },
    _salesColumnsQs(params) {
        const by = params && params.columns;
        return Object.keys(ReportsPage._SALES_COLUMNS).includes(by) ? `&columns=${by}` : '';
    },
    // The dialog is wide while the report has a column per period, as the
    // P&L's is, and its usual width without.
    _salesColumnsWide(on) {
        const modal = $('#modal');
        if (modal) modal.classList.toggle('modal--wide', !!on);
        if (window.App && App.syncBack) App.syncBack();
    },
    // The grid: `first` (the name column's heading) | a column per period |
    // Total. `lines` are [{ name (html), amounts, total }], `total` the
    // report's own; the columns carry theirs. It scrolls sideways inside
    // its container when the columns are many.
    _salesColumnsGrid(data, first, lines, total, empty) {
        const cols = data.columns || [];
        const money = (v) => (v ? formatCurrency(v) : '');
        const rows = lines.map(l => `<tr${l.cls ? ` class="${l.cls}"` : ''}>
                <td>${l.name}</td>
                ${l.amounts.map(v => `<td class="amount">${money(v)}</td>`).join('')}
                <td class="amount" style="font-weight:600;">${formatCurrency(l.total)}</td>
            </tr>`).join('');
        const foot = `<tr style="font-weight:700; background:var(--gray-50);">
                <td>TOTAL</td>
                ${cols.map(c => `<td class="amount">${formatCurrency(c.total)}</td>`).join('')}
                <td class="amount">${formatCurrency(total)}</td>
            </tr>`;
        return `<div class="table-container" style="overflow-x:auto;"><table class="sales-columns-grid">
                <thead><tr><th scope="col">${first}</th>${cols.map(c => `<th scope="col" class="amount" style="white-space:nowrap;">${escapeHtml(c.name)}</th>`).join('')}<th scope="col" class="amount">Total</th></tr></thead>
                <tbody>${lines.length ? rows + foot : `<tr><td colspan="${cols.length + 2}" style="text-align:center; color:var(--gray-400);">${empty}</td></tr>`}</tbody>
            </table></div>`;
    },
    // What a drill-down opened from a view takes from it: the basis the
    // view was on, so the lines behind a figure are the figure's own.
    _basisKeep(params) {
        const b = params && params.basis;
        return b === 'cash' || b === 'accrual' ? { basis: b } : {};
    },
    glBasis(value) {
        ReportsPage._gl.basis = value === 'cash' || value === 'accrual' ? value : '';
        const select = $('#report-period-select');
        if (select) select.dispatchEvent(new Event('change'));
    },
    // Cash basis with A/R or A/P left over from journal-entry history (#483)
    _basisNote(data) {
        return data && data.basis_note
            ? `<p class="basis-note" style="margin-bottom:12px; font-size:12px; color:var(--gray-600);">${escapeHtml(data.basis_note)}</p>`
            : '';
    },
    // The basis a report ran on, in words (#1630): "cash basis" or
    // "accrual basis", and nothing for a report with no basis. Only the
    // cash basis was named before; the PDF and CSV say the same words
    // (cash_basis.basis_words).
    _basisName(data) {
        const b = data && data.basis;
        return b === 'cash' || b === 'accrual' ? `${b} basis` : '';
    },
    // " · cash basis" after a report's dates (or ", cash basis" where the
    // line runs on with commas).
    _basisWords(data, sep = ' &middot; ') {
        const name = ReportsPage._basisName(data);
        return name ? sep + name : '';
    },
    // "Without adjusting entries" (#341): the statement before the
    // accountant's corrections. Rides on the address and the exports.
    _adjQs(params) {
        return params && params.exclude_adjusting ? '&exclude_adjusting=true' : '';
    },
    _adjOpts(prefill) {
        const on = !!(prefill && (prefill.exclude_adjusting === 'true' || prefill.exclude_adjusting === true || prefill.exclude_adjusting === '1'));
        const params = on ? { exclude_adjusting: 'true' } : {};
        const toolbar = `<div class="form-group">
                    <label style="display:flex; align-items:center; gap:6px; font-weight:400;">
                        <input type="checkbox" id="report-exclude-adjusting" ${on ? 'checked' : ''} onchange="ReportsPage.setParam('exclude_adjusting', this.checked ? 'true' : '')">
                        Without adjusting entries
                    </label>
                </div>`;
        return { params, toolbar };
    },
    // Hide zero balances (#625): an account that had activity but nets to
    // nothing for the period, or a Balance Sheet account that ends at zero,
    // is left off; the totals are the same. A report param like Basis, so
    // it rides on the address (hide_zero=1), the saved report and the PDF /
    // CSV links.
    _hideZeroQs(params) {
        return params && params.hide_zero ? '&hide_zero=1' : '';
    },
    _hideZeroOpts(prefill) {
        const on = !!(prefill && (prefill.hide_zero === '1' || prefill.hide_zero === 'true' || prefill.hide_zero === true));
        const params = on ? { hide_zero: '1' } : {};
        const toolbar = `<div class="form-group">
                    <label style="display:flex; align-items:center; gap:6px; font-weight:400;">
                        <input type="checkbox" id="report-hide-zero" ${on ? 'checked' : ''} onchange="ReportsPage.setParam('hide_zero', this.checked ? '1' : '')">
                        Hide zero balances
                    </label>
                </div>`;
        return { params, toolbar };
    },
    _hideZeroWords(data) {
        return data && data.hide_zero ? ' &middot; zero balances hidden' : '';
    },
    // the two statements' toolbar: the sort choice, the basis, the
    // adjusting box and the zero-balances box
    _statementOpts(prefill) {
        const sort = ReportsPage._sortOpts(prefill);
        const basis = ReportsPage._basisOpts(prefill);
        const adj = ReportsPage._adjOpts(prefill);
        const zero = ReportsPage._hideZeroOpts(prefill);
        return { params: { ...sort.params, ...basis.params, ...adj.params, ...zero.params }, toolbar: sort.toolbar + basis.toolbar + adj.toolbar + zero.toolbar };
    },

    async balanceSheet(prefill) {
        // Compare to the same date a year earlier, as the P&L does.
        const sortOpts = ReportsPage._sortOpts(prefill);
        const basisOpts = ReportsPage._basisOpts(prefill);
        const zeroOpts = ReportsPage._hideZeroOpts(prefill);
        const opts = { params: { ...sortOpts.params, ...basisOpts.params, ...zeroOpts.params }, toolbar: sortOpts.toolbar + basisOpts.toolbar + zeroOpts.toolbar };
        const bsParams = { ...opts.params, ...ReportsPage._compareParams(prefill) };
        await ReportsPage.openPeriodModal(T("Balance Sheet"), ReportsPage.defaultPeriod(), async (_period, params, live) => {
            const cmp = live.compare === 'prior_year';
            const show = !live.hide_changes;
            ReportsPage._cmpSync(live);
            const asOf = params.as_of_date;
            const data = await API.get(`/reports/balance-sheet?as_of_date=${asOf}${ReportsPage._sortQs(live)}${cmp ? '&compare=prior_year' : ''}`);
            const prior = cmp ? data.prior : null;
            ReportsPage._viewReturn['balance-sheet'] = { ...ReportsPage._cmpKeep(live), as_of_date: asOf };
            const pdfBtn = ReportsPage._exportButtons('balance-sheet', `as_of_date=${asOf}${ReportsPage._sortQs(live)}${ReportsPage._cmpQs(live)}`);
            const drillCall = (i, date) => escapeHtml(
                `ReportsPage.openDrillDown(${i.account_id},${JSON.stringify(i.account_label || i.account_name)},null,${JSON.stringify(date)},null,null,'balance-sheet')`
            );
            const cols = ReportsPage._cmpCols(prior, show);
            const figures = (cur, before, item) => ReportsPage._cmpCells(cur, before, prior, show,
                item && prior && item.account_id ? drillCall(item, prior.as_of_date) : null);
            // Sub-accounts beneath their parents, a total per family (#565,
            // as the P&L since #416): the server's tree for the group, else
            // its flat lines. A computed line (net income to date) has no
            // account to open, and a family's total no link: the #479 set
            // drill-down reads a period, not a balance to date.
            const section = (items, rows, pad = 24) => {
                if (!items.length && !(rows && rows.length)) return `<tr><td colspan="${cols}" style="color:var(--gray-400);">None</td></tr>`;
                return ReportsPage._treeRows(rows || items, {
                    pad,
                    blank: '<td></td>'.repeat(cols - 1),
                    cells: (r) => figures(r.amount, r.prior_amount, r.kind === 'total' ? null : r),
                    call: (r) => drillCall(r, asOf),
                });
            };
            const head = (label) => `<tr><td><strong>${label}</strong></td>${'<td></td>'.repeat(cols - 1)}</tr>`;
            const total = (label, cur, before, style) => `<tr style="${style}"><td>${label}</td>${figures(cur, before)}</tr>`;
            const sub = 'font-weight:600; background:var(--gray-50);';
            const p = prior || {};
            // Current / Fixed / Other Assets, Current / Long Term
            // Liabilities (#390): the server hands the groups down ready-made.
            const grouped = (side) => {
                const groups = (data.groups || {})[side];
                if (!groups) return section(data[side]);
                if (!groups.length) return section([]);
                return groups.map(g => `<tr class="bs-group"><td style="padding-left:16px; font-weight:600;">${escapeHtml(g.heading)}</td>${'<td></td>'.repeat(cols - 1)}</tr>`
                    + section(g.lines, g.tree, 36)
                    + `<tr style="font-weight:600;"><td style="padding-left:16px;">Total ${escapeHtml(g.heading)}</td>${figures(data[g.total_key], p[g.total_key])}</tr>`
                ).join('');
            };
            return `${pdfBtn}
                <p style="margin-bottom:12px; color:var(--gray-500);">As of ${formatDate(data.as_of_date)}${prior ? ` &nbsp;vs&nbsp; ${formatDate(prior.as_of_date)}` : ''}${ReportsPage._basisWords(data)}${ReportsPage._hideZeroWords(data)}</p>${ReportsPage._basisNote(data)}
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Account</th>${ReportsPage._cmpHead(prior, show)}</tr></thead>
                    <tbody>
                        ${head('Assets')}
                        ${grouped('assets')}
                        ${total('Total Assets', data.total_assets, p.total_assets, sub)}
                        ${head('Liabilities')}
                        ${grouped('liabilities')}
                        ${total('Total Liabilities', data.total_liabilities, p.total_liabilities, sub)}
                        ${head(T('Equity'))}
                        ${section(data.equity, (data.tree || {}).equity)}
                        ${total(T('Total Equity'), data.total_equity, p.total_equity, sub)}
                        ${total(T('Liabilities + Equity'), data.total_liabilities + data.total_equity, (p.total_liabilities || 0) + (p.total_equity || 0), 'font-weight:700; background:var(--primary-light);')}
                    </tbody>
                </table></div>`;
        }, "As Of", true, { reportType: 'balance_sheet', view: 'balance-sheet', prefill, params: bsParams, toolbar: opts.toolbar + ReportsPage._compareToolbar(bsParams, 'Compare to same date last year'), wide: bsParams.compare === 'prior_year' });
    },

    async salesTax(prefill) {
        const basisOpts = ReportsPage._basisOpts(prefill);
        await ReportsPage.openPeriodModal("Sales Tax Report", ReportsPage.defaultPeriod(), async (_period, range, params) => {
            const data = await API.get(`/reports/sales-tax?start_date=${range.start}&end_date=${range.end}${ReportsPage._basisQs(params)}`);
            // Credit memos come back as negative rows; a document with
            // nothing taxable shows no rate rather than "8.25%, $0.00".
            const rows = data.items.map(i =>
                `<tr>
                    <td>${formatDate(i.date)}</td>
                    <td>${escapeHtml(i.number)}${i.type === 'credit_memo' ? ` <span class="badge" style="font-size:9px">Credit Memo</span>` : ''}</td>
                    <td>${escapeHtml(i.customer_name)}</td>
                    <td class="amount">${formatCurrency(i.subtotal)}</td>
                    <td class="amount">${formatCurrency(i.taxable)}</td>
                    <td class="amount">${i.tax_worked_out_by ? escapeHtml(i.tax_worked_out_by) : i.tax_rate == null ? '—' : SalesLines.taxPercent(i.tax_rate) + '%'}</td>
                    <td class="amount">${formatCurrency(i.tax_amount)}</td>
                </tr>`
            ).join("");
            const ledger = data.ledger;
            const agrees = ledger && Math.abs(ledger.difference) < 0.005;
            const reconcile = ledger ? `
                    <div style="font-size:12px; margin-top:8px; border-top:1px solid var(--gray-200); padding-top:6px;">
                        ${accountLabel(ledger, ledger.account_name, ' ')}: tax posted this period <strong>${formatCurrency(ledger.tax_posted)}</strong>
                        ${agrees
                            ? '— agrees with this report.'
                            : `— <span style="color:var(--danger); font-weight:700;">differs from this report by ${formatCurrency(ledger.difference)}</span>. Something other than a sale or credit memo posted to the account in these dates (tax on a bill, a journal entry, a void of an earlier sale).`}
                        <div>Paid this period: ${formatCurrency(ledger.payments)}${Math.abs(ledger.collection_allowance || 0) >= 0.005 ? ` · Collection allowance kept: ${formatCurrency(ledger.collection_allowance)}` : ''} · Owed at ${formatDate(data.end_date)}: <strong>${formatCurrency(ledger.balance)}</strong></div>
                        ${Math.abs(ledger.purchase_tax_to_date || 0) >= 0.005 ? `<div style="margin-top:6px;">
                            Sales tax paid to suppliers on bills entered before SlowBooks Pro 2.18 was posted to ${escapeHtml(ledger.account_name)}, lowering that balance by <strong>${formatCurrency(ledger.purchase_tax)}</strong> this period; since 2.18 that tax is part of what the purchase cost. To correct it, post one journal entry: debit the expense or cost-of-goods account those purchases used, and credit ${accountLabel(ledger, ledger.account_name, ' ')} <strong>${formatCurrency(ledger.purchase_tax_to_date)}</strong> (the total to ${formatDate(data.end_date)}).</div>` : ''}
                    </div>` : '';
            return `${ReportsPage._exportButtons('sales-tax', `start_date=${range.start}&end_date=${range.end}${ReportsPage._basisQs(params)}`)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${ReportsPage._basisWords(data)}</p>${ReportsPage._basisNote(data)}
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Date</th><th scope="col">${T('Invoice')} / Credit Memo</th><th scope="col">${T('Customer')}</th><th scope="col" class="amount">Sales</th><th scope="col" class="amount">Taxable</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Tax</th></tr></thead>
                    <tbody>${rows || '<tr><td colspan="7" style="text-align:center; color:var(--gray-400);">No taxable sales</td></tr>'}</tbody>
                </table></div>
                <div style="margin-top:12px; padding:8px; background:var(--gray-50); border:1px solid var(--gray-200);">
                    <div style="display:flex; justify-content:space-between; font-size:12px; margin-bottom:4px;">
                        <span>Total Sales: <strong>${formatCurrency(data.total_sales)}</strong></span>
                        <span>Taxable: <strong>${formatCurrency(data.total_taxable)}</strong></span>
                        <span>Non-Taxable: <strong>${formatCurrency(data.total_non_taxable)}</strong></span>
                    </div>
                    <div style="font-size:12px;">Tax on sales ${formatCurrency(data.tax_on_sales)} less tax on credit memos ${formatCurrency(data.tax_credited)}</div>
                    <div style="font-size:14px; font-weight:700; color:var(--qb-navy);">Tax Collected: ${formatCurrency(data.total_tax)}</div>
                    ${reconcile}
                </div>${ReportsPage.exemptSalesHtml(data)}${ReportsPage.useTaxHtml(data.use_tax, data.end_date)}`;
        }, "Dates", false, { reportType: 'sales_tax', view: 'sales-tax', prefill, ...basisOpts });
    },

    // The Use tax section of the Sales Tax report (construction): the use tax
    // material bills accrued on Use Tax Payable, what was paid, what is owed.
    // Paying it is a check or bill to the tax agency on that account.
    useTaxHtml(u, endDate) {
        if (!u) return '';
        const rows = (u.items || []).map(i => `<tr>
                <td>${formatDate(i.date)}</td>
                <td>${escapeHtml(i.bill_number || '')}${i.type === 'bill_void' ? ' <span class="badge" style="font-size:9px">Void</span>' : ''}</td>
                <td>${escapeHtml(i.vendor_name || '')}</td>
                <td>${escapeHtml(i.job_name || '')}</td>
                <td>${escapeHtml(i.description || '')}</td>
                <td class="amount">${i.rate === null || i.rate === undefined ? '' : SalesLines.taxPercent(i.rate) + '%'}</td>
                <td class="amount">${formatCurrency(i.amount)}</td>
            </tr>`).join('');
        const name = u.account_number ? `${escapeHtml(u.account_number)} ${escapeHtml(u.account_name)}` : escapeHtml(u.account_name);
        return `
            <h3 style="margin:18px 0 6px; font-size:14px;">Use tax ${hint(`Tax the company owes on materials bought untaxed for a job whose contractor pays the tax, each at the rate it was booked at (the setting today is ${SalesLines.taxPercent(u.rate)}%). Pay it as a check or bill to the tax agency on ${name}.`, 'Use tax')}</h3>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Date</th><th scope="col">Bill</th><th scope="col">Vendor</th><th scope="col">${T('Job')}</th><th scope="col">Line</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Use tax</th></tr></thead>
                <tbody>${rows || '<tr><td colspan="7" style="text-align:center; color:var(--gray-400);">No use tax accrued</td></tr>'}</tbody>
            </table></div>
            <div style="margin-top:8px; padding:8px; background:var(--gray-50); border:1px solid var(--gray-200); font-size:12px;">
                Accrued ${formatCurrency(u.accrued)} · Paid ${formatCurrency(u.paid)} · Owed at ${formatDate(endDate)}: <strong>${formatCurrency(u.balance)}</strong>
            </div>`;
    },

    // The Sales Tax report's Exempt sales (#864): the non-taxable sales by
    // the reason they are untaxed, as the state returns ask for them. The
    // rows add up to the Non-Taxable figure above.
    exemptSalesHtml(data) {
        const rows = (data.exempt_sales || []).map(e => `<tr>
                <td>${escapeHtml(e.label)}</td>
                <td class="amount">${formatCurrency(e.amount)}</td>
            </tr>`).join('');
        if (!rows) return '';
        return `
            <h3 style="margin:18px 0 6px; font-size:14px;">Exempt sales ${hint(`Sales with no tax, by why: the kind of certificate the document carries from its ${T('job').toLowerCase()} when the whole sale is exempt, exempt with no certificate on file, or lines left untaxed on a taxed sale.`, 'Exempt sales')}</h3>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Reason</th><th scope="col" class="amount">Sales</th></tr></thead>
                <tbody>${rows}
                    <tr class="total-row"><td><strong>Total exempt sales</strong></td><td class="amount"><strong>${formatCurrency(data.total_non_taxable)}</strong></td></tr>
                </tbody>
            </table></div>`;
    },

    // The General Ledger's filters (#236): one account, one class, or both,
    // chosen in the report and carried on its address, its exports and a
    // saved report. The class test is P&L by Class's (a line's own class,
    // else its transaction's, else Uncategorized), applied to the balance
    // brought forward as well, so the running balances are that class's.
    _gl: { account_id: '', class_id: '', basis: '' },
    _glLists: null,

    async generalLedger(prefill) {
        const p = prefill || {};
        ReportsPage._gl = {
            account_id: /^\d+$/.test(p.account_id || '') ? p.account_id : '',
            // no class filter while Classes is turned off (#1648)
            class_id: ClassPick.shown() && /^\d+$/.test(p.class_id || '') ? p.class_id : '',
            basis: ['cash', 'accrual'].includes(p.basis) ? p.basis : '',
        };
        ReportsPage._glLists = null;
        await ReportsPage.openPeriodModal("General Ledger", ReportsPage.defaultPeriod(), async (_period, range) => {
            if (!ReportsPage._glLists) {
                const [accounts, classes] = await Promise.all([
                    API.get('/accounts').catch(() => []),
                    API.get('/classes?include_archived=true').catch(() => []),
                ]);
                ReportsPage._glLists = { accounts, classes };
            }
            const f = ReportsPage._gl;
            const qs = `start_date=${range.start}&end_date=${range.end}${f.account_id ? `&account_id=${f.account_id}` : ''}${f.class_id ? `&class_id=${f.class_id}` : ''}${ReportsPage._basisQs(f)}`;
            ReportsPage._viewReturn['general-ledger'] = ReportsPage._basisKeep(f);
            const data = await API.get(`/reports/general-ledger?${qs}`);
            const { accounts, classes } = ReportsPage._glLists;
            const acctOpts = accounts.map(a => `<option value="${a.id}"${String(a.id) === f.account_id ? ' selected' : ''}>${accountLabel(a, null, ' ')}${a.is_active === false ? ' (inactive)' : ''}</option>`).join('');
            const cls = data.class_name;
            let html = `
                <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:6px;">
                    <label for="gl-account" style="font-size:11px;">Account</label>
                    <select id="gl-account" data-no-search style="max-width:220px;" onchange="ReportsPage.glFilter('account_id', this.value)"><option value="">All accounts</option>${acctOpts}</select>
                    ${ClassPick.filter({ id: 'gl-class', labelAttrs: ' style="font-size:11px;"', attrs: ` data-no-search style="max-width:200px;" onchange="ReportsPage.glFilter('class_id', this.value)"`,
                        list: classes, selected: f.class_id, mark: true, lead: `<option value="">All ${T('classes').toLowerCase()}</option>` })}
                    ${ReportsPage._basisSelect('gl-basis', f.basis, "ReportsPage.glBasis(this.value)")}
                    ${ReportsPage._exportButtons('general-ledger', qs)}
                </div>
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${ReportsPage._basisWords(data)}${cls ? ` &middot; ${T('Class')}: <strong>${escapeHtml(cls)}</strong> &mdash; <span id="gl-class-note">this ${T('class').toLowerCase()}'s lines only; each balance brought forward and running balance counts them alone, not the account's whole balance</span>` : ''}</p>${ReportsPage._basisNote(data)}`;
            if (data.accounts.length === 0) {
                html += `<div class="empty-state"><p>No journal entries found</p></div>`;
            } else {
                // An account's name opens its register for these dates, as the
                // P&L's and Balance Sheet's do (#224), for the class shown when
                // one is. The onclick payload is built outside the template and
                // HTML-escaped, as profitLoss does, so JSON.stringify's quotes
                // can't break the attribute.
                // each account's heading: its number, then its path, a
                // sub-account under its parents ("8610 — Automobile: Fuel"),
                // as the statements' rows read (2.23.4 gate, W-12)
                const drillCall = (acct) => escapeHtml(
                    `ReportsPage.openDrillDown(${acct.account_id},${JSON.stringify(acct.account_path || acct.account_name)},${JSON.stringify(range.start)},${JSON.stringify(range.end)},${data.class_id || null},${JSON.stringify(cls || null)},'general-ledger')`
                );
                for (const acct of data.accounts) {
                    const words = acct.account_path || acct.account_name;
                    const name = acct.account_id
                        ? `<a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" onclick="${drillCall(acct)}">${escapeHtml(words)}</a>`
                        : escapeHtml(words);
                    const number = accountWords(acct, '', '');
                    html += `<h3 style="margin:12px 0 4px; font-size:12px; color:var(--qb-navy);">${number ? `${escapeHtml(number)} &mdash; ` : ''}${name}</h3>`;
                    html += `<div class="table-container"><table>
                        <thead><tr><th scope="col">Date</th><th scope="col">Description</th><th scope="col">Reference</th><th scope="col">Source</th>${ClassPick.head()}<th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th><th scope="col" class="amount">Balance</th></tr></thead><tbody>`;
                    html += `<tr style="color:var(--gray-500);"><td></td><td colspan="${ClassPick.shown() ? 6 : 5}">Balance brought forward</td><td class="amount">${formatCurrency(acct.opening_balance)}</td></tr>`;
                    for (const e of acct.entries) {
                        // the line opens its transaction and edits it (#689)
                        const word = sourceWord(e.source_type, e.source_kind, e.doc_label);
                        const link = e.source_link || (e.transaction_id ? `/#/journal/${e.transaction_id}` : '');
                        const src = link
                            ? `<a href="${escapeHtml(link)}" class="gl-line-link" data-row-open data-row-key="line:${escapeHtml(String(e.line_id || e.transaction_id || ''))}" onclick="ReportsPage._leaveFrom(this)" style="color:var(--text-link); text-decoration:none;">${escapeHtml(word)}</a>`
                            : escapeHtml(word);
                        html += `<tr${e.voided ? ' class="row--void" style="color:var(--text-muted);"' : ''}>
                            <td>${formatDate(e.date)}</td>
                            <td>${escapeHtml(e.description)}</td>
                            <td>${escapeHtml(e.reference)}</td>
                            <td style="font-size:10px; color:var(--gray-500);">${src}${e.voided ? ' <span class="badge badge-void">void</span>' : ''}${TxnEdit.button(e)}</td>
                            ${ClassPick.text(e.class_name, { attrs: ' style="font-size:10px;"' })}
                            <td class="amount">${e.debit > 0 ? formatCurrency(e.debit) : ""}</td>
                            <td class="amount">${e.credit > 0 ? formatCurrency(e.credit) : ""}</td>
                            <td class="amount">${formatCurrency(e.running_balance)}</td>
                        </tr>`;
                    }
                    html += `<tr style="font-weight:600; background:var(--gray-50);">
                        <td colspan="${ClassPick.shown() ? 5 : 4}">Period total</td>
                        <td class="amount">${formatCurrency(acct.total_debit)}</td>
                        <td class="amount">${formatCurrency(acct.total_credit)}</td>
                        <td class="amount">${formatCurrency(acct.closing_balance)}</td>
                    </tr></tbody></table></div>`;
                }
            }
            return html;
        }, "Dates", false, { reportType: 'general_ledger', view: 'general-ledger', params: () => ReportsPage._gl, prefill });
    },

    // A picker changed: the report re-renders on its period, and the
    // address, the exports and a saved report carry the filter (replaced
    // in place, as a period change is).
    glFilter(key, value) {
        ReportsPage._gl[key] = /^\d+$/.test(value || '') ? value : '';
        const select = $('#report-period-select');
        if (select) select.dispatchEvent(new Event('change'));
    },

    async incomeByCustomer(prefill) {
        // the Basis switch the P&L has (#1062): on the cash basis a sale
        // counts when it is paid, in the proportion paid
        const basisOpts = ReportsPage._basisOpts(prefill);
        // Sales by day, week, month or year across the dates (#1907)
        const columnsOpts = ReportsPage._salesColumnsOpts(prefill);
        await ReportsPage.openPeriodModal(T("Income by Customer"), ReportsPage.defaultPeriod(), async (_period, range, p) => {
            // the basis rides on the PDF and the CSV too (W-197), and so
            // does the Columns choice
            const qs = `start_date=${range.start}&end_date=${range.end}${ReportsPage._basisQs(p)}${ReportsPage._salesColumnsQs(p)}`;
            ReportsPage._salesColumnsWide(ReportsPage._salesColumnsQs(p));
            const data = await API.get(`/reports/income-by-customer?${qs}`);
            if (data.columns_by) {
                // a customer's Sales in each column and the Total, which is
                // the Sales column of the report without columns
                const noun = data.columns_by;
                const lines = data.items.map(i => ({
                    name: i.customer_id ? ReportsPage._rowLink(`ReportsPage.openCustomer(${i.customer_id}, this)`, i.customer_name, `customer:${i.customer_id}`) : escapeHtml(i.customer_name),
                    amounts: i.amounts, total: i.total_sales,
                }));
                return `${ReportsPage._exportButtons('income-by-customer', qs)}
                    <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}, a column per ${noun}${ReportsPage._basisWords(data, ', ')}. ${hint(escapeHtml(Terms.text('Each column is Sales for its own dates: what was sold, before tax. The Total column is Sales for the whole period, and ties to the income on the Profit & Loss for the same dates.')), `${T('Income by Customer')} by ${noun}`)}</p>
                    ${ReportsPage._salesColumnsGrid(data, escapeHtml(T('Customer')), lines, data.total_sales, 'No sales data')}`;
            }
            // Sales is income only, before tax; a line on an item that posts
            // to a balance-sheet account (a security deposit) is Not income,
            // a column shown only when the period has one (W-195). Paid
            // includes money not yet applied to an invoice, and Balance is
            // net of it. The server's row_rule says which sum a row holds
            // on its basis (W-204: on cash, Sales + Not income + Sales Tax =
            // Paid, and the Balance owed now stands apart). A customer's
            // name opens the customer's page (R9). The count column counts
            // invoices and sales receipts alike (a nonprofit's pledges,
            // invoices and donations), and its heading names them all:
            // "Invoices" ("Pledges") was true of only some of them
            const other = !!data.total_other || data.items.some(i => i.total_other);
            const otherCell = (v) => other ? `<td class="amount">${formatCurrency(v || 0)}</td>` : '';
            let rows = data.items.map(i =>
                `<tr>
                    <td>${i.customer_id ? ReportsPage._rowLink(`ReportsPage.openCustomer(${i.customer_id}, this)`, i.customer_name, `customer:${i.customer_id}`) : escapeHtml(i.customer_name)}</td>
                    <td class="amount">${i.invoice_count}</td>
                    <td class="amount">${formatCurrency(i.total_sales)}</td>
                    ${otherCell(i.total_other)}
                    <td class="amount">${formatCurrency(i.total_tax || 0)}</td>
                    <td class="amount">${formatCurrency(i.total_paid)}</td>
                    <td class="amount">${formatCurrency(i.total_balance)}</td>
                </tr>`
            ).join("");
            rows += `<tr style="font-weight:700; background:var(--gray-50);">
                <td>TOTAL</td>
                <td class="amount">${data.items.reduce((sum, item) => sum + item.invoice_count, 0)}</td>
                <td class="amount">${formatCurrency(data.total_sales)}</td>
                ${otherCell(data.total_other)}
                <td class="amount">${formatCurrency(data.total_tax || 0)}</td>
                <td class="amount">${formatCurrency(data.total_paid)}</td>
                <td class="amount">${formatCurrency(data.total_balance)}</td>
            </tr>`;
            const otherHead = other
                ? `<th scope="col" class="amount">Not income ${hint(escapeHtml(Terms.text('What was billed on an item that posts to a balance-sheet account, such as a security deposit. It is owed, but it is not a sale, so it is not in Sales or on the Profit & Loss.')), 'Not income')}</th>`
                : '';
            const cols = other ? 7 : 6;
            return `${ReportsPage._exportButtons('income-by-customer', qs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${ReportsPage._basisWords(data)}. ${hint(escapeHtml(Terms.text('Sales is what was sold, before tax, and ties to the income on the Profit & Loss for the same dates. On the accrual basis a credit memo takes its credit off Sales on its date.')), T('Income by Customer'))}</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">${T('Customer')}</th><th scope="col" class="amount">${escapeHtml(T('Invoices & Receipts'))}</th><th scope="col" class="amount">Sales</th>${otherHead}<th scope="col" class="amount">Sales Tax</th><th scope="col" class="amount">Paid</th><th scope="col" class="amount">${escapeHtml(data.balance_heading || 'Balance')}</th></tr></thead>
                    <tbody>${rows || `<tr><td colspan="${cols}" style="text-align:center; color:var(--gray-400);">No sales data</td></tr>`}</tbody>
                </table></div>
                ${data.row_rule ? `<p class="report-note" style="margin-top:8px; color:var(--gray-500);">${escapeHtml(Terms.text(data.row_rule))}</p>` : ''}`;
        }, "Dates", false, { reportType: 'income_by_customer', view: 'income-by-customer', params: { customer_id: (prefill || {}).customer_id || null, ...basisOpts.params, ...columnsOpts.params }, prefill, toolbar: basisOpts.toolbar + columnsOpts.toolbar, wide: !!columnsOpts.params.columns });
    },

    // Past Customers (#436): a mailing list built from the books — one row
    // per customer, the service address (the job's site_address, else
    // ship-to, else bill-to) and the last job date, filterable, with a
    // mail-merge CSV and Avery 5160 labels. Not a period report: the filter
    // bar is the whole of it, so it does not go through openPeriodModal; the
    // address carries every filter so a view can be bookmarked and saved (R7).
    // The order is one of those params (#1958): the server sorts, so the
    // rows, Save CSV and Labels PDF come in one order.
    _pastFilters: null,
    _pastSeq: 0,

    // The columns, by the key the server sorts them by.
    _pastColumns() {
        return [
            { label: T('Customer'), key: 'name' },
            { label: 'Company', key: 'company' },
            { label: 'Phone', key: 'phone' },
            { label: 'Service address', key: 'service_address' },
            { label: Terms.text('First job'), key: 'first_job' },
            { label: Terms.text('Last job'), key: 'last_job' },
            { label: T('Jobs'), cls: 'amount', key: 'job_count' },
            { label: 'Lifetime sales', cls: 'amount', key: 'lifetime_sales' },
            { label: Terms.text('Last job'), key: 'last_job_name' },
        ];
    },

    _pastHead() {
        const f = ReportsPage._pastFilters || {};
        return ReportsPage._pastColumns().map(c =>
            sortableTh(c, { column: f.sort, direction: f.direction }, `ReportsPage.sortPastCustomers('${c.key}')`)).join('');
    },

    async pastCustomers(prefill) {
        const p = prefill || {};
        const sort = ReportsPage._pastColumns().some(c => c.key === p.sort) ? p.sort : '';
        ReportsPage._pastFilters = {
            last_job_from: p.last_job_from || '',
            last_job_to: p.last_job_to || '',
            city: p.city || '',
            zip: p.zip || '',
            state: p.state || '',
            job_type: p.job_type || '',
            customer_type: p.customer_type || '',
            min_sales: p.min_sales || '',
            active: ['all', 'active', 'inactive'].includes(p.active) ? p.active : 'all',
            include_do_not_contact: ['1', 'true'].includes(String(p.include_do_not_contact)) ? '1' : '',
            sort,
            direction: sort ? (p.direction === 'desc' ? 'desc' : 'asc') : '',
        };
        ReportsPage.setAddress('past-customers', ReportsPage._pastFilters);
        const f = ReportsPage._pastFilters;
        openModal(Terms.text('Past customers'), `
            <div class="report-hint-row" style="margin-bottom:6px;">${hint(Terms.text('A mailing list by service address and last job date. A customer marked Do not contact in their notes is flagged here and left out of the export.'), Terms.text('Past customers'))}</div>
            <div class="form-grid" style="grid-template-columns: repeat(4, minmax(0,1fr)); gap:8px; margin-bottom:12px;">
                <div class="form-group"><label for="pc-from">${Terms.text('Last job from')}</label>
                    <input id="pc-from" type="date" value="${escapeHtml(f.last_job_from)}" onchange="ReportsPage.setPastParam('last_job_from', this.value)"></div>
                <div class="form-group"><label for="pc-to">${Terms.text('Last job to')}</label>
                    <input id="pc-to" type="date" value="${escapeHtml(f.last_job_to)}" onchange="ReportsPage.setPastParam('last_job_to', this.value)"></div>
                <div class="form-group"><label for="pc-city">City</label>
                    <input id="pc-city" type="text" value="${escapeHtml(f.city)}" placeholder="one or several, comma-joined" onchange="ReportsPage.setPastParam('city', this.value)"></div>
                <div class="form-group"><label for="pc-zip">Zip</label>
                    <input id="pc-zip" type="text" value="${escapeHtml(f.zip)}" placeholder="prefix, e.g. 787" onchange="ReportsPage.setPastParam('zip', this.value)"></div>
                <div class="form-group"><label for="pc-state">State</label>
                    <input id="pc-state" type="text" value="${escapeHtml(f.state)}" onchange="ReportsPage.setPastParam('state', this.value)"></div>
                <div class="form-group"><label for="pc-jtype">${Terms.text('Job type')}</label>
                    <input id="pc-jtype" type="text" value="${escapeHtml(f.job_type)}" onchange="ReportsPage.setPastParam('job_type', this.value)"></div>
                <div class="form-group"><label for="pc-ctype">${Terms.text('Customer type')}</label>
                    <input id="pc-ctype" type="text" value="${escapeHtml(f.customer_type)}" onchange="ReportsPage.setPastParam('customer_type', this.value)"></div>
                <div class="form-group"><label for="pc-min">Lifetime sales at least</label>
                    <input id="pc-min" type="number" step="0.01" value="${escapeHtml(f.min_sales)}" onchange="ReportsPage.setPastParam('min_sales', this.value)"></div>
                <div class="form-group"><label for="pc-active">Status</label>
                    <select id="pc-active" data-no-search onchange="ReportsPage.setPastParam('active', this.value)">
                        <option value="all"${f.active === 'all' ? ' selected' : ''}>All</option>
                        <option value="active"${f.active === 'active' ? ' selected' : ''}>Active only</option>
                        <option value="inactive"${f.active === 'inactive' ? ' selected' : ''}>Inactive only</option>
                    </select></div>
                <div class="form-group" style="align-self:end;"><label style="display:inline-flex; gap:6px; align-items:center; font-weight:normal; text-transform:none;">
                    <input type="checkbox" ${f.include_do_not_contact ? 'checked' : ''} onchange="ReportsPage.setPastParam('include_do_not_contact', this.checked ? '1' : '')"> Include do-not-contact in export</label></div>
            </div>
            <div id="pc-content"><div style="font-size:11px; color:var(--gray-500);">Loading…</div></div>
            <div class="form-actions">${ReportsPage._fillButton(ReportsPage._fills())}
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`, { wide: true, fill: ReportsPage._fills() });
        await ReportsPage.loadPastCustomers();
    },

    setPastParam(key, value) {
        if (!ReportsPage._pastFilters) return;
        ReportsPage._pastFilters[key] = value;
        ReportsPage.setAddress('past-customers', ReportsPage._pastFilters);
        ReportsPage.loadPastCustomers();
    },

    // A heading pressed: that column, or the other way if it is the one
    // sorted by already. As on every list, a date starts newest first and
    // the rest ascending.
    sortPastCustomers(column) {
        const f = ReportsPage._pastFilters;
        if (!f || !ReportsPage._pastColumns().some(c => c.key === column)) return;
        if (f.sort === column) {
            f.direction = f.direction === 'asc' ? 'desc' : 'asc';
        } else {
            f.sort = column;
            f.direction = ['first_job', 'last_job'].includes(column) ? 'desc' : 'asc';
        }
        ReportsPage.setAddress('past-customers', f);
        return ReportsPage.loadPastCustomers({ sorted: true });
    },

    _pastQs() {
        const qs = new URLSearchParams();
        for (const [k, v] of Object.entries(ReportsPage._pastFilters || {})) {
            if (v !== '' && v != null) qs.set(k, v);
        }
        return qs.toString();
    },

    async loadPastCustomers({ sorted = false } = {}) {
        const content = $('#pc-content');
        if (!content) return;
        const seq = ++ReportsPage._pastSeq;
        // sorting keeps the rows up until they come back in their new order
        if (!sorted) content.innerHTML = '<div style="font-size:11px; color:var(--gray-500);">Loading…</div>';
        try {
            const qs = ReportsPage._pastQs();
            const data = await API.get(`/customers/past${qs ? '?' + qs : ''}`);
            if (seq !== ReportsPage._pastSeq) return;  // asked again since: the last press wins
            // The keyboard stays on the control it is on by now, the heading
            // pressed or one Tab has reached since: a row's link is found
            // again by its row, which moves, and the buttons above the rows
            // by their place, which does not. Focus outside is left alone.
            const stops = () => [...content.querySelectorAll('a[href], button')];
            const held = content.contains(document.activeElement) ? document.activeElement : null;
            const heldRow = held && held.getAttribute('data-row-key');
            const heldAt = held ? stops().indexOf(held) : -1;
            if (!data.rows.length) {
                content.innerHTML = '<div class="empty-state"><p>Nothing in the books matches these filters.</p></div>';
                return;
            }
            const rows = data.rows.map(r => `<tr>
                <td>${ReportsPage._rowLink(`ReportsPage.openCustomer(${r.customer_id}, this)`, r.name, `customer:${r.customer_id}`)}${r.do_not_contact ? ` <span class="badge badge-draft" title="Marked from the customer's notes">do not contact</span>` : ''}</td>
                <td>${escapeHtml(r.company)}</td>
                <td>${escapeHtml(r.phone)}</td>
                <td>${escapeHtml(r.service_address)}</td>
                <td>${r.first_job ? formatDate(r.first_job) : ''}</td>
                <td>${r.last_job ? formatDate(r.last_job) : ''}</td>
                <td class="amount">${r.job_count}</td>
                <td class="amount">${formatCurrency(r.lifetime_sales)}</td>
                <td>${escapeHtml(r.last_job_name)}${r.last_job_type ? ` (${escapeHtml(r.last_job_type)})` : ''}</td>
            </tr>`).join('');
            content.innerHTML = `
                <div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">
                    <span style="color:var(--gray-500); font-size:12px;">${data.total_rows} rows · ${formatCurrency(data.total_sales)} lifetime</span>
                    <span style="margin-left:auto;"></span>
                    <button class="btn btn-sm btn-secondary" onclick="window.open('/api/customers/past.csv${qs ? '?' + qs : ''}','_blank')">Save CSV</button>
                    <button class="btn btn-sm btn-secondary" onclick="window.open('/api/customers/past/labels.pdf${qs ? '?' + qs : ''}','_blank')">Labels PDF</button>
                </div>
                <div class="table-container"><table>
                    <thead><tr>${ReportsPage._pastHead()}</tr></thead>
                    <tbody>${rows}</tbody>
                </table></div>`;
            if (!ReportsPage._refocusRow(content) && held) {
                const back = heldRow ? content.querySelector(`[data-row-key="${CSS.escape(heldRow)}"]`) : stops()[heldAt];
                // a row gone since leaves it on the heading sorted by
                focusFor(back || content.querySelector('th.sort-active .th-sort'), _byKeyboard());
            }
        } catch (err) {
            if (seq !== ReportsPage._pastSeq) return;
            content.innerHTML = `<div style="color:var(--danger);">${escapeHtml(err.message)}</div>`;
        }
    },

    // The address of a document behind an item line, by its {type, id}, the
    // existing openers (bank_register._LINKS): an invoice at #/invoices/<id>,
    // a credit memo at #/credit-memos/<id>, a bill at #/bills/<id>, a vendor
    // credit at #/vendor-credits/<id>.
    _ITEM_DOC: { invoice: '#/invoices/', credit_memo: '#/credit-memos/', bill: '#/bills/', vendor_credit: '#/vendor-credits/', payment: '#/payments/' },

    // start/end plus whichever narrowing params the report carries.
    _itemQs(range, p, idKey) {
        let qs = `start_date=${range.start}&end_date=${range.end}`;
        if (p[idKey]) qs += `&${idKey}=${encodeURIComponent(p[idKey])}`;
        if (p.class_id) qs += `&class_id=${encodeURIComponent(p.class_id)}`;
        if (p.job_id) qs += `&job_id=${encodeURIComponent(p.job_id)}`;
        return qs;
    },

    // An "All / pick one" select for a narrowing dimension.
    _itemPicker(id, label, listItems, selected, param) {
        const opts = ['<option value="">All</option>'].concat(
            listItems.map(o => `<option value="${o.id}" ${String(o.id) === String(selected || '') ? 'selected' : ''}>${escapeHtml(o.name)}</option>`)
        ).join('');
        return `<div class="form-group"><label for="${id}">${label}</label>
            <select id="${id}" onchange="ReportsPage.setParam('${param}', this.value)">${opts}</select></div>`;
    },

    // The documents behind one item row: a view with an address of its own
    // (#/reports/item-lines?kind=sales&item_id=12&start_date=…), opened
    // through the router as a row's hop to a customer's page is
    // (ReportsPage.openCustomer). It was a plain dialog drawn over the
    // report with no address, so the toolbar's Back did nothing over it and
    // Close left the report as well as the lines (#1790's check of the other
    // reports). `kind` is 'sales' or 'purchases', `itemKey` an id, 'none'
    // (the No item row) or 'unapplied' (cash basis: payments not applied
    // yet); `qs` the report's own dates and narrowing, which the lines keep;
    // `from` the row's link, where Back puts focus.
    openItemLines(kind, itemKey, qs, from) {
        ReportsPage._leaveFrom(from);
        App.navigate(ReportsPage.viewUrl('item-lines', { kind, item_id: itemKey, ...Object.fromEntries(new URLSearchParams(qs || '')) }));
    },

    // What the address may carry besides the kind and the item: the dates
    // and the narrowing its report has (a customer for sales, a vendor for
    // purchases), each kept only when it is one.
    _itemLinesParams(kind, p) {
        const day = (v) => (/^\d{4}-\d{2}-\d{2}$/.test(v || '') ? v : null);
        const id = (v) => (/^[1-9]\d*$/.test(v || '') ? v : null);
        const out = { start_date: day(p.start_date), end_date: day(p.end_date) };
        if (kind === 'sales') out.customer_id = id(p.customer_id); else out.vendor_id = id(p.vendor_id);
        out.class_id = id(p.class_id);
        out.job_id = id(p.job_id);
        if (kind === 'sales' && (p.basis === 'cash' || p.basis === 'accrual')) out.basis = p.basis;
        // the report's Columns choice (#1907): not the lines' own, kept so
        // Back returns to the report as it was
        if (kind === 'sales' && Object.keys(ReportsPage._SALES_COLUMNS).includes(p.columns)) out.columns = p.columns;
        return out;
    },

    async itemLines(p) {
        p = p || {};
        const kind = p.kind === 'sales' || p.kind === 'purchases' ? p.kind : null;
        const itemKey = /^([1-9]\d*|none|unapplied)$/.test(p.item_id || '') && (kind === 'sales' || p.item_id !== 'unapplied') ? p.item_id : null;
        if (!kind || !itemKey) {
            toast('Choose an item from Sales by Item or Purchases by Item', 'error');
            return;
        }
        const report = kind === 'sales' ? 'sales-by-item' : 'purchases-by-item';
        const partyHead = kind === 'sales' ? T('Customer') : 'Vendor';
        const keep = ReportsPage._itemLinesParams(kind, p);
        const qs = new URLSearchParams({ item_id: itemKey });
        for (const [k, v] of Object.entries(keep)) if (v && k !== 'columns') qs.set(k, v);
        const data = await API.get(`/reports/${report}/lines?${qs.toString()}`);
        // a line's document opens at its own address; the lines keep
        // theirs on the entry left behind, so Back returns to them
        const rows = (data.lines || []).map((l, n) => {
            const href = (ReportsPage._ITEM_DOC[l.link.type] || '#/') + l.link.id;
            const open = escapeHtml(`ReportsPage._leaveFrom(this);App.navigate(${JSON.stringify(href)})`);
            return `<tr>
                <td>${formatDate(l.date)}</td>
                <td><a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" data-row-key="line:${n}" onclick="${open}">${escapeHtml(l.doc_type)} ${escapeHtml(l.number || '')}</a></td>
                <td>${escapeHtml(l.party || '')}</td>
                <td>${escapeHtml(l.description || '')}</td>
                <td class="amount">${l.quantity === null || l.quantity === undefined ? '' : l.quantity}</td>
                <td class="amount">${l.rate === null || l.rate === undefined ? '' : formatCurrency(l.rate)}</td>
                <td class="amount">${formatCurrency(l.amount)}</td>
            </tr>`;
        }).join('');
        // The dates the server ran on are the address's (an address with
        // none gets the report's default dates), put there in the task
        // that opens the dialog so the mark is the view's own
        // (App.dialogAddressed).
        const shown = { ...keep, start_date: data.start_date, end_date: data.end_date };
        ReportsPage.setAddress('item-lines', { kind, item_id: itemKey, ...shown });
        const fills = ReportsPage._fills();
        // openModal sets the title as text: the name as it is ("Nuts & Bolts")
        openModal(data.item_name || 'Item', `
            <div class="table-container"><table>
                <thead><tr><th scope="col">Date</th><th scope="col">Document</th><th scope="col">${partyHead}</th><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${rows || '<tr><td colspan="7" style="text-align:center; color:var(--gray-400);">No lines</td></tr>'}</tbody>
            </table></div>
            <div class="form-actions">${ReportsPage._backButton(report, shown)}
                ${ReportsPage._fillButton(fills)}
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`, { wide: true, fill: fills });
    },

    async salesByItem(prefill) {
        prefill = prefill || {};
        // the Basis switch the P&L has (#1062)
        const basisOpts = ReportsPage._basisOpts(prefill);
        // Amount by day, week, month or year across the dates (#1907)
        const columnsOpts = ReportsPage._salesColumnsOpts(prefill);
        const params = { customer_id: prefill.customer_id || null, class_id: prefill.class_id || null, job_id: prefill.job_id || null, ...basisOpts.params, ...columnsOpts.params };
        let customers = [], classes = [], jobs = [];
        try { customers = (await API.get('/customers?active_only=true&tree=1')).map(c => ({ ...c, name: customerLabel(c) })); } catch (e) { customers = []; }
        try { classes = await API.get('/classes?include_archived=true'); } catch (e) { classes = []; }
        try { jobs = await API.get('/jobs?include_inactive=true'); } catch (e) { jobs = []; }
        const toolbar =
            ReportsPage._itemPicker('sbi-customer', T('Customer'), customers, params.customer_id, 'customer_id')
            + ClassPick.filter({ id: 'sbi-class', group: true, attrs: ` onchange="ReportsPage.setParam('class_id', this.value)"`,
                list: classes, selected: params.class_id, lead: '<option value="">All</option>' })
            + ReportsPage._itemPicker('sbi-job', T('Job'), jobs, params.job_id, 'job_id')
            + basisOpts.toolbar;
        await ReportsPage.openPeriodModal('Sales by Item', ReportsPage.defaultPeriod(), async (_period, range, p) => {
            // the basis rides on the lines, the PDF and the CSV too, and
            // the Columns choice on the PDF and the CSV; the lines behind a
            // row keep it for the way back
            const dated = ReportsPage._itemQs(range, p, 'customer_id') + ReportsPage._basisQs(p);
            const qs = dated + ReportsPage._salesColumnsQs(p);
            ReportsPage._salesColumnsWide(ReportsPage._salesColumnsQs(p));
            const data = await API.get(`/reports/sales-by-item?${qs}`);
            if (data.columns_by) {
                // an item's Amount in each column and the Total, which is
                // the Amount column of the report without columns; a name
                // opens the lines behind the row for the whole period
                const noun = data.columns_by;
                const nameLink = (key, name) => {
                    const open = escapeHtml(`ReportsPage.openItemLines('sales', ${JSON.stringify(key)}, ${JSON.stringify(qs)}, this)`);
                    return `<a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" data-row-key="item:${key}" onclick="${open}">${escapeHtml(name)}</a>`;
                };
                const lines = data.items.map(i => ({
                    name: nameLink(i.item_id === null ? 'none' : i.item_id, i.item_name),
                    amounts: i.amounts, total: i.amount,
                }));
                if (data.unapplied_amount !== null && data.unapplied_amount !== undefined) {
                    lines.push({ name: nameLink('unapplied', data.unapplied_label), amounts: data.unapplied_amounts, total: data.unapplied_amount, cls: 'sbi-unapplied' });
                }
                return `${ReportsPage._exportButtons('sales-by-item', qs)}
                    <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}, a column per ${noun}${ReportsPage._basisWords(data, ', ')}. ${hint('Each column is the Amount sold in its own dates. The Total column is the Amount for the whole period. Click an item for the lines behind it.', `Sales by Item by ${noun}`)}</p>
                    ${ReportsPage._salesColumnsGrid(data, 'Item', lines, data.total_amount, 'No sales in this period')}`;
            }
            const money = (v) => v === null || v === undefined ? '—' : formatCurrency(v);
            const pct = (v) => v === null || v === undefined ? '—' : `${v.toFixed(1)}%`;
            let rows = data.items.map(i => {
                const key = i.item_id === null ? 'none' : i.item_id;
                const open = escapeHtml(`ReportsPage.openItemLines('sales', ${JSON.stringify(key)}, ${JSON.stringify(qs)}, this)`);
                return `<tr>
                    <td><a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" data-row-key="item:${key}" onclick="${open}">${escapeHtml(i.item_name)}</a></td>
                    <td>${escapeHtml(i.item_type || '')}</td>
                    <td class="amount">${i.quantity}</td>
                    <td class="amount">${formatCurrency(i.amount)}</td>
                    <td class="amount">${money(i.average_price)}</td>
                    <td class="amount">${money(i.cogs)}</td>
                    <td class="amount">${money(i.gross_margin)}</td>
                    <td class="amount">${pct(i.margin_pct)}</td>
                </tr>`;
            }).join('');
            // cash basis: money received and not applied to an invoice yet,
            // income on the cash P&L that no item sold, on its own row in
            // the total (W-194)
            if (data.unapplied_amount !== null && data.unapplied_amount !== undefined) {
                const open = escapeHtml(`ReportsPage.openItemLines('sales', 'unapplied', ${JSON.stringify(qs)}, this)`);
                rows += `<tr class="sbi-unapplied">
                    <td><a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" data-row-key="item:unapplied" onclick="${open}">${escapeHtml(data.unapplied_label)}</a>
                        ${hint(escapeHtml(Terms.text('Money a customer paid that is not applied to an invoice yet. The cash Profit & Loss counts it as income on the day it came in, and no item sold it, so it has a row of its own.')), data.unapplied_label)}</td>
                    <td></td><td class="amount"></td>
                    <td class="amount">${formatCurrency(data.unapplied_amount)}</td>
                    <td class="amount"></td><td class="amount"></td><td class="amount"></td><td class="amount"></td>
                </tr>`;
            }
            rows += `<tr style="font-weight:700; background:var(--gray-50);">
                <td>TOTAL</td><td></td>
                <td class="amount">${data.total_quantity}</td>
                <td class="amount">${formatCurrency(data.total_amount)}</td>
                <td class="amount"></td>
                <td class="amount">${formatCurrency(data.total_cogs)}</td>
                <td class="amount">${formatCurrency(data.total_margin)}</td>
                <td class="amount"></td>
            </tr>`;
            return `${ReportsPage._exportButtons('sales-by-item', qs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${ReportsPage._basisWords(data)}. ${hint('Click an item for the lines behind it.', 'Sales by Item')}</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Item</th><th scope="col">Type</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Amount</th><th scope="col" class="amount">Avg price</th><th scope="col" class="amount">COGS</th><th scope="col" class="amount">Margin</th><th scope="col" class="amount">Margin %</th></tr></thead>
                    <tbody>${rows || '<tr><td colspan="8" style="text-align:center; color:var(--gray-400);">No sales in this period</td></tr>'}</tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'sales_by_item', view: 'sales-by-item', params, prefill, toolbar: toolbar + columnsOpts.toolbar, wide: !!columnsOpts.params.columns });
    },

    async purchasesByItem(prefill) {
        prefill = prefill || {};
        const params = { vendor_id: prefill.vendor_id || null, class_id: prefill.class_id || null, job_id: prefill.job_id || null };
        let vendors = [], classes = [], jobs = [];
        try { vendors = await API.get('/vendors?active_only=true'); } catch (e) { vendors = []; }
        try { classes = await API.get('/classes?include_archived=true'); } catch (e) { classes = []; }
        try { jobs = await API.get('/jobs?include_inactive=true'); } catch (e) { jobs = []; }
        const toolbar =
            ReportsPage._itemPicker('pbi-vendor', 'Vendor', vendors, params.vendor_id, 'vendor_id')
            + ClassPick.filter({ id: 'pbi-class', group: true, attrs: ` onchange="ReportsPage.setParam('class_id', this.value)"`,
                list: classes, selected: params.class_id, lead: '<option value="">All</option>' })
            + ReportsPage._itemPicker('pbi-job', T('Job'), jobs, params.job_id, 'job_id');
        await ReportsPage.openPeriodModal('Purchases by Item', ReportsPage.defaultPeriod(), async (_period, range, p) => {
            const qs = ReportsPage._itemQs(range, p, 'vendor_id');
            const data = await API.get(`/reports/purchases-by-item?${qs}`);
            const money = (v) => v === null || v === undefined ? '—' : formatCurrency(v);
            let rows = data.items.map(i => {
                const key = i.item_id === null ? 'none' : i.item_id;
                const open = escapeHtml(`ReportsPage.openItemLines('purchases', ${JSON.stringify(key)}, ${JSON.stringify(qs)}, this)`);
                return `<tr>
                    <td><a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" data-row-key="item:${key}" onclick="${open}">${escapeHtml(i.item_name)}</a></td>
                    <td>${escapeHtml(i.item_type || '')}</td>
                    <td class="amount">${i.quantity}</td>
                    <td class="amount">${formatCurrency(i.amount)}</td>
                    <td class="amount">${money(i.average_cost)}</td>
                </tr>`;
            }).join('');
            rows += `<tr style="font-weight:700; background:var(--gray-50);">
                <td>TOTAL</td><td></td>
                <td class="amount">${data.total_quantity}</td>
                <td class="amount">${formatCurrency(data.total_amount)}</td>
                <td class="amount"></td>
            </tr>`;
            return `${ReportsPage._exportButtons('purchases-by-item', qs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}. Bills and vendor credits only. ${hint('Click an item for the lines behind it.', 'Purchases by Item')}</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Item</th><th scope="col">Type</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Amount</th><th scope="col" class="amount">Avg cost</th></tr></thead>
                    <tbody>${rows || '<tr><td colspan="5" style="text-align:center; color:var(--gray-400);">No purchases in this period</td></tr>'}</tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'purchases_by_item', view: 'purchases-by-item', params, prefill, toolbar });
    },

    async customerStatementPicker() {
        ReportsPage.setAddress('customer-statement', {});
        const customers = await API.get("/customers?active_only=true&tree=1");
        const custOpts = customers.map(c => `<option value="${c.id}">${escapeHtml(customerLabel(c))}</option>`).join("");
        openModal(T("Customer Statement"), `
            <form onsubmit="ReportsPage.openStatement(event)" data-readonly-ok>
                <!-- minmax(0, …) and width:100%: a select sizes itself to its
                     longest option, and a 120-character customer name pushed
                     As of past the dialog's edge (macbase1, F22). The picked
                     name still shows in full in the open list. -->
                <div class="form-grid" style="grid-template-columns:minmax(0, 2fr) minmax(0, 1fr);">
                    <div class="form-group" style="min-width:0;"><label>${T('Customer')} *</label>
                        <select name="customer_id" required style="width:100%; min-width:0; max-width:100%;"><option value="">Select...</option>${custOpts}</select></div>
                    <div class="form-group"><label>As of Date</label>
                        <input name="as_of_date" type="date" value="${todayISO()}"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="button" class="btn btn-secondary" onclick="ReportsPage.openStatement(event, 'print')">Print</button>
                    <button type="submit" class="btn btn-primary">Generate PDF</button>
                </div>
            </form>`);
    },

    // Generate PDF submits the form; Print (#683) opens the same statement
    // as a page that brings up the print dialog.
    openStatement(e, kind = 'pdf') {
        e.preventDefault();
        const form = e.target.form || e.target;
        if (!form.reportValidity()) return;
        const cid = form.customer_id.value;
        const asOf = form.as_of_date.value || todayISO();
        if (kind === 'print') window.open(`/api/reports/customer-statement/${cid}/print?as_of_date=${asOf}`, "_blank");
        else window.open(`/api/reports/customer-statement/${cid}/pdf?as_of_date=${asOf}`, "_blank");
        closeModal();
    },

    async arAging(prefill) {
        await ReportsPage.openPeriodModal(T("Accounts Receivable Aging"), ReportsPage.defaultPeriod(), async (_period, params) => {
            const data = await API.get(`/reports/ar-aging?as_of_date=${params.as_of_date}`);
            // Save CSV writes the file the Accountant's Package carries (#393),
            // Print and Save PDF the same sheet (#808): the whole company, as
            // the screen shows it.
            const csvQs = `as_of_date=${params.as_of_date}`;
            // The API nets a customer's credits (unapplied payments and
            // credit memos) into Current; show Current gross and the
            // credits on their own, so the row still adds up to Total and
            // Total is what account 1100 says.
            const credit = (r) => r.unapplied_credits || 0;
            const agingRow = (r, name, style = '') => `<tr style="${style}">
                    <td>${name}</td>
                    <td class="amount">${formatCurrency(r.current + credit(r))}</td>
                    <td class="amount">${formatCurrency(r.over_30)}</td>
                    <td class="amount">${formatCurrency(r.over_60)}</td>
                    <td class="amount">${formatCurrency(r.over_90)}</td>
                    <td class="amount">${credit(r) ? formatCurrency(-credit(r)) : ''}</td>
                    <td class="amount" style="font-weight:600;">${formatCurrency(r.total)}</td>
                </tr>`;
            // A customer's name opens the customer's page (R9)
            const name = (i) => i.customer_id
                ? ReportsPage._rowLink(`ReportsPage.openCustomer(${i.customer_id}, this)`, i.customer_name, `customer:${i.customer_id}`)
                : escapeHtml(i.customer_name);
            // A sub-customer billed with its parent (#638) is on the
            // parent's row; what each such sub contributed shows under it,
            // muted, and is not added again (the parent's row has it).
            const subRow = (s) => agingRow(s, `<span style="padding-left:18px;">${name(s)}</span>`, 'color:var(--text-muted); font-size:12px;');
            let rows = data.items.map(i => agingRow(i, name(i)) + (i.subs || []).map(subRow).join("")).join("");
            const t = data.totals;
            rows += agingRow(t, 'TOTAL', 'font-weight:700; background:var(--gray-50);');
            return `${ReportsPage._exportButtons('ar-aging', csvQs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">As of ${formatDate(data.as_of_date)}</p>
                <div style="margin-bottom:12px; display:flex; gap:8px;" data-write>
                    <button class="btn btn-sm btn-secondary" onclick="ReportsPage.applyLateFees()">Apply Late Fees</button>
                    <button class="btn btn-sm btn-secondary" onclick="ReportsPage.batchEmailStatements()">Email All Overdue</button>
                    <select id="collection-letter-type" aria-label="Collection letter" style="font-size:11px; padding:2px 6px;">
                        <option value="30">30-Day Letter</option>
                        <option value="60">60-Day Letter</option>
                        <option value="90">90-Day Letter</option>
                    </select>
                    <button class="btn btn-sm btn-secondary" onclick="ReportsPage.sendCollectionLetters()">Send Collection Letters</button>
                    <span style="display:inline-flex; align-items:center; gap:4px; margin-left:auto;">
                        <label for="write-off-under" style="font-size:11px;">Write off balances under</label>
                        <input id="write-off-under" type="number" step="0.01" min="0.01" value="5.00" style="width:76px; font-size:11px; padding:2px 6px;">
                        <button class="btn btn-sm btn-secondary" onclick="ReportsPage.writeOffSmall('${params.as_of_date}')">List them…</button>
                    </span>
                </div>
                ${typeof AutomaticEmails !== 'undefined' ? AutomaticEmails.noticeHtml('letters') : ''}
                <div class="table-container"><table>
                    <thead><tr>
                        <th scope="col">${T('Customer')}</th><th scope="col" class="amount">Current</th><th scope="col" class="amount">1-30</th>
                        <th scope="col" class="amount">31-60</th><th scope="col" class="amount">61-90+</th><th scope="col" class="amount">Credits</th><th scope="col" class="amount">Total</th>
                    </tr></thead>
                    <tbody>${rows || '<tr><td colspan="7" style="text-align:center; color:var(--gray-400);">No outstanding receivables</td></tr>'}</tbody>
                </table></div>`;
        }, "As Of", true, { reportType: 'ar_aging', view: 'ar-aging', params: { customer_id: (prefill || {}).customer_id || null }, prefill });
    },

    async apAging(prefill) {
        await ReportsPage.openPeriodModal("Accounts Payable Aging", ReportsPage.defaultPeriod(), async (_period, params) => {
            const data = await API.get(`/reports/ap-aging?as_of_date=${params.as_of_date}`);
            const csvQs = `as_of_date=${params.as_of_date}`;
            // A vendor's name opens the vendor's page (R9)
            let rows = data.items.map(i =>
                `<tr>
                    <td>${i.vendor_id ? ReportsPage._rowLink(`ReportsPage.openVendor(${i.vendor_id}, this)`, i.vendor_name, `vendor:${i.vendor_id}`) : escapeHtml(i.vendor_name)}</td>
                    <td class="amount">${formatCurrency(i.current)}</td>
                    <td class="amount">${formatCurrency(i.over_30)}</td>
                    <td class="amount">${formatCurrency(i.over_60)}</td>
                    <td class="amount">${formatCurrency(i.over_90)}</td>
                    <td class="amount" style="font-weight:600;">${formatCurrency(i.total)}</td>
                </tr>`
            ).join("");
            const t = data.totals;
            rows += `<tr style="font-weight:700; background:var(--gray-50);">
                <td>TOTAL</td>
                <td class="amount">${formatCurrency(t.current)}</td>
                <td class="amount">${formatCurrency(t.over_30)}</td>
                <td class="amount">${formatCurrency(t.over_60)}</td>
                <td class="amount">${formatCurrency(t.over_90)}</td>
                <td class="amount">${formatCurrency(t.total)}</td>
            </tr>`;
            return `${ReportsPage._exportButtons('ap-aging', csvQs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">As of ${formatDate(data.as_of_date)}</p>
                <div class="table-container"><table>
                    <thead><tr>
                        <th scope="col">Vendor</th><th scope="col" class="amount">Current</th><th scope="col" class="amount">1-30</th>
                        <th scope="col" class="amount">31-60</th><th scope="col" class="amount">61-90+</th><th scope="col" class="amount">Total</th>
                    </tr></thead>
                    <tbody>${rows || '<tr><td colspan="6" style="text-align:center; color:var(--gray-400);">No outstanding payables</td></tr>'}</tbody>
                </table></div>`;
        }, "As Of", true, { reportType: 'ap_aging', view: 'ap-aging', params: { vendor_id: (prefill || {}).vendor_id || null }, prefill });
    },

    async trialBalance(prefill) {
        // the adjusting box, with the Basis select ahead of it and the
        // zero-balances box after (#625)
        const tbOpts = { ...ReportsPage._adjOpts(prefill) };
        const tbBasis = ReportsPage._basisOpts(prefill);
        const tbZero = ReportsPage._hideZeroOpts(prefill);
        tbOpts.params = { ...tbBasis.params, ...tbOpts.params, ...tbZero.params };
        tbOpts.toolbar = tbBasis.toolbar + tbOpts.toolbar + tbZero.toolbar;
        await ReportsPage.openPeriodModal("Trial Balance", ReportsPage.defaultPeriod(), async (_period, range, live) => {
            ReportsPage._viewReturn['trial-balance'] = { ...ReportsPage._basisKeep(live), ...(live.hide_zero ? { hide_zero: '1' } : {}) };
            const tbQs = `start_date=${range.start}&end_date=${range.end}${ReportsPage._adjQs(live)}${ReportsPage._basisQs(live)}${ReportsPage._hideZeroQs(live)}`;
            const data = await API.get(`/reports/trial-balance?${tbQs}`);
            // An account's name opens its register for the report's dates
            // (R9), with "Back to Trial Balance"
            const drill = (i) => i.account_id
                ? ReportsPage._rowLink(`ReportsPage.openDrillDown(${i.account_id},${JSON.stringify(i.account_path || i.account_name)},${JSON.stringify(range.start)},${JSON.stringify(range.end)},null,null,'trial-balance')`, i.account_path || i.account_name, `drill:${i.account_id}`)
                : escapeHtml(i.account_path || i.account_name);
            // the Number column goes when the company does not use account numbers (#567)
            const numbers = accountNumbersOn();
            let rows = data.items.map(i =>
                `<tr>
                    ${numbers ? `<td>${escapeHtml(i.account_number)}</td>` : ''}
                    <td>${drill(i)}</td>
                    <td style="font-size:10px; color:var(--gray-400);">${i.account_type}</td>
                    <td class="amount">${i.total_debit > 0 ? formatCurrency(i.total_debit) : ''}</td>
                    <td class="amount">${i.total_credit > 0 ? formatCurrency(i.total_credit) : ''}</td>
                    <td class="amount">${formatCurrency(i.net_balance)}</td>
                </tr>`
            ).join('');
            const diffColor = Math.abs(data.difference) < 0.01 ? 'var(--text-success)' : 'var(--text-danger)';
            rows += `<tr style="font-weight:700; background:var(--gray-50);">
                <td colspan="${numbers ? 3 : 2}">TOTALS</td>
                <td class="amount">${formatCurrency(data.total_debit)}</td>
                <td class="amount">${formatCurrency(data.total_credit)}</td>
                <td class="amount" style="color:${diffColor}">${formatCurrency(data.difference)}</td>
            </tr>`;
            return `${ReportsPage._exportButtons('trial-balance', tbQs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}${data.exclude_adjusting ? ' · without adjusting entries' : ''}${ReportsPage._basisWords(data)}${ReportsPage._hideZeroWords(data)}</p>${ReportsPage._basisNote(data)}
                <div class="table-container"><table>
                    <thead><tr>${numbers ? '<th scope="col">Number</th>' : ''}<th scope="col">Account</th><th scope="col">Type</th><th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th><th scope="col" class="amount">Net</th></tr></thead>
                    <tbody>${rows}</tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'trial_balance', view: 'trial-balance', prefill, ...tbOpts });
    },

    // The accountant's adjusting entries for a period (#341): each with its
    // lines and who posted it; the totals tie to the General Ledger.
    async adjustingEntries(prefill) {
        await ReportsPage.openPeriodModal("Adjusting Journal Entries", ReportsPage.defaultPeriod(), async (_period, range) => {
            const qs = `start_date=${range.start}&end_date=${range.end}`;
            const data = await API.get(`/reports/adjusting-entries?${qs}`);
            const entries = data.entries.map(e => {
                const lines = e.lines.map(l =>
                    `<tr><td style="padding-left:24px;">${accountLabel(l, l.account_name, ' ')}${l.description ? ` <span style="color:var(--gray-500);">— ${escapeHtml(l.description)}</span>` : ''}</td>
                         <td class="amount">${l.debit > 0 ? formatCurrency(l.debit) : ''}</td>
                         <td class="amount">${l.credit > 0 ? formatCurrency(l.credit) : ''}</td></tr>`).join('');
                return `<tr style="font-weight:600; background:var(--gray-50);">
                        <td><a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" onclick="JournalPage.view(${e.id})">#${e.id}</a>
                            · ${formatDate(e.date)} · ${escapeHtml(e.description)}${e.reference ? ` (${escapeHtml(e.reference)})` : ''}
                            ${e.posted_by ? `<span style="color:var(--gray-500); font-weight:400;"> · posted by ${escapeHtml(e.posted_by)}</span>` : ''}
                            ${e.voided ? '<span class="journal-voided" style="color:var(--danger);"> · Voided</span>' : ''}
                            ${e.is_reversal ? '<span style="color:var(--gray-500); font-weight:400;"> · reversal</span>' : ''}</td>
                        <td class="amount">${formatCurrency(e.total_debit)}</td>
                        <td class="amount">${formatCurrency(e.total_credit)}</td>
                    </tr>${lines}`;
            }).join('');
            return `${ReportsPage._exportButtons('adjusting-entries', qs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)} · ${data.count} ${data.count === 1 ? 'entry' : 'entries'}</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Entry</th><th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th></tr></thead>
                    <tbody>${entries || '<tr><td colspan="3" style="text-align:center; color:var(--gray-400);">No adjusting entries in this period</td></tr>'}
                    <tr style="font-weight:700; background:var(--gray-50);"><td>TOTALS</td><td class="amount">${formatCurrency(data.total_debit)}</td><td class="amount">${formatCurrency(data.total_credit)}</td></tr>
                    </tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'adjusting_entries', view: 'adjusting-entries', prefill });
    },

    // What moved inside a closed period (#342): each use of the
    // closing-date password, or each save confirmed at the closed-period
    // warning (#1277), with the rows it changed before and after.
    async closingDateExceptions(prefill) {
        await ReportsPage.openPeriodModal("Closing Date Exceptions", ReportsPage.defaultPeriod(), async (_period, range) => {
            // the period's days and every time shown are the page's clock's:
            // the log keeps UTC, and an evening override was dated tomorrow
            // and missing from "this year to date" (NEW-152 / W-19)
            const qs = `start_date=${range.start}&end_date=${range.end}&tz_offset=${new Date().getTimezoneOffset()}`;
            const data = await API.get(`/reports/closing-date-exceptions?${qs}`);
            const when = (ev) => ev.when_local ? `${formatDate(ev.when_local.slice(0, 10))} ${ev.when_local.slice(11, 16)}` : (ev.when ? `${formatDate(ev.when.slice(0, 10))} ${ev.when.slice(11, 16)}` : '');
            const events = data.events.map(ev => {
                const changes = ev.changes.map(c => {
                    const record = `${c.action} ${c.record} ${c.record_id}${c.label ? ` (${escapeHtml(c.label)})` : ''}`;
                    if (!c.fields.length) return `<tr><td style="padding-left:24px;">${record}</td><td></td><td></td><td></td></tr>`;
                    return c.fields.map((f, i) =>
                        `<tr><td style="padding-left:24px;">${i === 0 ? record : ''}</td>
                             <td>${escapeHtml(f.field)}</td><td>${escapeHtml(f.before)}</td><td>${escapeHtml(f.after)}</td></tr>`).join('');
                }).join('') || `<tr><td colspan="4" style="padding-left:24px; color:var(--gray-500);">${ev.how === 'warning' ? 'No changed rows were recorded for this save.' : 'The password was used; the rows it changed were not marked before 2.24.0.'}</td></tr>`;
                return `<tr style="font-weight:600; background:var(--gray-50);">
                        <td colspan="4">${when(ev)} · ${escapeHtml(ev.who)} · closing date ${formatDate(ev.closing_date)} · a ${formatDate(ev.transaction_date)} change · ${ev.how === 'warning' ? 'confirmed at the warning (no password set)' : 'with the password'}</td>
                    </tr>${changes}`;
            }).join('');
            return `${ReportsPage._exportButtons('closing-date-exceptions', qs)}
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)} · ${data.count} ${data.count === 1 ? 'override' : 'overrides'}, ${data.changes} ${data.changes === 1 ? 'change' : 'changes'}${data.closing_date ? ` · closing date now ${formatDate(data.closing_date)}` : ' · no closing date set'}${data.timezone ? ` · times in ${escapeHtml(data.timezone)}` : ''}</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Change</th><th scope="col">Field</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>
                    <tbody>${events || '<tr><td colspan="4" style="text-align:center; color:var(--gray-400);">Nothing was changed inside a closed period, with the password or past the warning, in this period</td></tr>'}</tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'closing_date_exceptions', view: 'closing-date-exceptions', prefill });
    },

    // One zip for the accountant (#343): what the dialog lists, then the
    // download. The zip is built once to list its files.
    async accountantsPackage(prefill) {
        await ReportsPage.openPeriodModal("Accountant's Package", "last_year", async (_period, range) => {
            const qs = `start_date=${range.start}&end_date=${range.end}&tz_offset=${new Date().getTimezoneOffset()}`;
            const m = await API.get(`/reports/accountants-package/manifest?${qs}`);
            const files = m.files.map(f => `<li style="font-family:var(--mono, monospace); font-size:12px;">${escapeHtml(f)}</li>`).join('');
            const notes = (m.notes || []).map(n => `<li>${escapeHtml(n)}</li>`).join('');
            return `<p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(m.start_date)} &mdash; ${formatDate(m.end_date)}${m.closing_date ? ` · closing date ${formatDate(m.closing_date)}` : ''}</p>
                <p style="margin-bottom:8px;">${Terms.text('Everything an outside reviewer asks for, in one file: the Financial Statements Pack, the General Ledger and Trial Balance, the A/R and A/P agings, each bank reconciliation completed in the period, the Adjusting Journal Entries and Closing Date Exceptions reports, and the audit log since the closing date. Each file is the same report run on its own.')}</p>
                <ul style="margin:0 0 12px 18px;">${files}</ul>
                ${notes ? `<ul style="margin:0 0 12px 18px; color:var(--gray-500);">${notes}</ul>` : ''}
                <button class="btn btn-primary" onclick="window.open('/api/reports/accountants-package?${qs}','_blank')">Download the package (zip)</button>`;
        }, "Dates", false, { view: 'accountants-package', prefill });
    },

    // Reclassify (#337): an account's lines for a period, the ticked ones
    // moved to another account and/or class as one audited change. The
    // account rides on the address (params.account_id), so Back and a
    // saved address reopen the same list. Ticks are kept across redraws by
    // line id; the move sends only the ticked lines still listed.
    async reclassify(prefill) {
        const p = prefill || {};
        const params = {};
        if (/^\d+$/.test(p.account_id || '')) params.account_id = p.account_id;
        // one payee's lines (#394): the vendor, and a free-text payee, ride
        // on the address like the account
        if (/^\d+$/.test(p.vendor_id || '')) params.vendor_id = p.vendor_id;
        if (p.payee) params.payee = p.payee;
        ReportsPage._rc = { lists: null, lines: [], ticked: new Set(), plan: null, range: null };
        await ReportsPage.openPeriodModal('Reclassify Transactions', ReportsPage.defaultPeriod(), async (_period, range, prm) => {
            const rc = ReportsPage._rc;
            rc.range = range;
            rc.plan = null;
            if (!rc.lists) {
                const [accounts, classes, vendors, jobs] = await Promise.all([
                    API.get('/accounts').catch(() => []),
                    API.get('/classes').catch(() => []),
                    API.get('/vendors').catch(() => []),
                    API.get('/jobs').catch(() => []),
                ]);
                rc.lists = { accounts, classes, vendors, jobs };
            }
            const accountId = String(prm.account_id || '');
            const vendorId = String(prm.vendor_id || '');
            const payeeText = String(prm.payee || '');
            const acctOpt = (a, selected) => `<option value="${a.id}"${String(a.id) === String(selected) ? ' selected' : ''}>${accountLabel(a, null, ' ')}${a.is_active === false ? ' (inactive)' : ''}</option>`;
            const picker = `<div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:8px;">
                    <label for="rc-account" style="font-size:11px;">Lines on</label>${accountId ? '' : hint('Pick the account the lines are parked on: a holding account, or one chosen by mistake. Tick the lines to move, choose where they belong, preview the move, then post it as one change. Every moved line is listed in the result and in the audit log.', 'Lines on')}
                    <select id="rc-account" data-no-search style="max-width:300px;" onchange="ReportsPage.setParam('account_id', this.value)"><option value="">Choose an account…</option>${rc.lists.accounts.map(a => acctOpt(a, accountId)).join('')}</select>
                    <label for="rc-vendor" style="font-size:11px;">Vendor</label>
                    <select id="rc-vendor" data-no-search style="max-width:260px;" onchange="ReportsPage.setParam('vendor_id', this.value)"><option value="">All payees</option>${rc.lists.vendors.map(v => `<option value="${v.id}"${String(v.id) === vendorId ? ' selected' : ''}>${escapeHtml(v.name)}${v.is_active === false ? ' (inactive)' : ''}</option>`).join('')}</select>
                    <label for="rc-payee" style="font-size:11px;">Payee</label>
                    <input type="text" id="rc-payee" placeholder="any part of the payee" style="max-width:220px;" value="${escapeHtml(payeeText)}" onchange="ReportsPage.setParam('payee', this.value.trim())">
                </div>`;
            if (!accountId) {
                rc.lines = [];
                return picker;
            }
            const data = await API.get(`/reclassify/lines?account_id=${accountId}&start_date=${range.start}&end_date=${range.end}${vendorId ? `&vendor_id=${vendorId}` : ''}${payeeText ? `&payee=${encodeURIComponent(payeeText)}` : ''}`);
            rc.lines = data.lines;
            // the Job column and picker (#674) once the company has jobs
            const hasJobs = rc.lists.jobs.length > 0;
            const listed = new Set(data.lines.map(l => l.id));
            rc.ticked.forEach(id => { if (!listed.has(id)) rc.ticked.delete(id); });
            const rows = data.lines.map(l => {
                const tick = l.movable
                    ? `<input type="checkbox" class="rc-tick" data-write data-line="${l.id}" ${rc.ticked.has(l.id) ? 'checked' : ''} aria-label="Move the ${escapeHtml(l.source_label.toLowerCase())} of ${formatDate(l.date)}, ${escapeHtml(l.description || 'no memo')}" onchange="ReportsPage.rcTick(${l.id}, this.checked)">`
                    : `<span class="sr-only">Stays: </span>`;
                // a document names itself ("Bill UT-20"), the rest by their
                // type and reference ("Bill Bill UT-20" read the type twice: NEW-163)
                const what = l.document ? escapeHtml(l.document) : `${escapeHtml(l.source_label)}${l.reference ? ` <span style="color:var(--gray-500);">${escapeHtml(l.reference)}</span>` : ''}`;
                const muted = l.movable ? '' : ' style="color:var(--gray-400);"';
                return `<tr${muted}>
                        <td style="width:28px;">${tick}</td>
                        <td>${formatDate(l.date)}</td>
                        <td>${what}</td>
                        <td>${escapeHtml(l.payee || '')}</td>
                        <td>${escapeHtml(l.description || '')}${l.movable ? '' : ` <span style="font-size:11px;">(stays: ${escapeHtml(l.reason)})</span>`}</td>
                        ${ClassPick.text(l.class_name)}
                        ${hasJobs ? `<td>${escapeHtml(l.job_name || '')}</td>` : ''}
                        <td class="amount">${formatCurrency(l.amount)}</td>
                    </tr>`;
            }).join('');
            const targets = rc.lists.accounts.filter(a => a.is_active !== false && !a.bank_kind && !a.is_control && String(a.id) !== accountId);
            const jobOpts = rc.lists.jobs.map(j => `<option value="${j.id}">${escapeHtml(j.full_name || j.name)}</option>`).join('');
            const empty = `<tr><td colspan="${(hasJobs ? 8 : 7) - (ClassPick.shown() ? 0 : 1)}" style="text-align:center; color:var(--gray-400);">No lines${data.vendor ? ` for ${escapeHtml(data.vendor.name)}` : ''} on ${escapeHtml(data.account.label)} in this period</td></tr>`;
            return `${picker}
                <p style="margin-bottom:8px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)} · ${data.count} ${data.count === 1 ? 'line' : 'lines'}, ${data.movable} can move${data.count ? ` · lines that can move total ${formatCurrency(data.movable_total)}` : ''}</p>
                <div class="table-container"><table id="rc-table">
                    <thead><tr>
                        <th scope="col" style="width:28px;">${data.movable ? `<input type="checkbox" id="rc-all" data-write aria-label="Tick every line that can move" onchange="ReportsPage.rcTickAll(this.checked)">` : ''}</th>
                        <th scope="col">Date</th><th scope="col">Type</th><th scope="col">Payee</th><th scope="col">Memo</th>${ClassPick.head()}${hasJobs ? `<th scope="col">${T('Job')}</th>` : ''}<th scope="col" class="amount">Amount</th>
                    </tr></thead>
                    <tbody>${rows || empty}</tbody>
                </table></div>
                <div id="rc-move" data-accountant-ok data-write style="margin-top:12px; padding:10px; border:1px solid var(--gray-200); border-radius:4px;">
                    <div style="display:flex; gap:8px; align-items:flex-end; flex-wrap:wrap;">
                        <div class="form-group" style="margin:0;">
                            <label for="rc-to-account" style="font-size:11px;">Move the ticked lines to</label>
                            <select id="rc-to-account" data-no-search data-write style="max-width:300px;"><option value="">Leave the account as it is</option>${targets.map(a => acctOpt(a, '')).join('')}</select>
                        </div>
                        ${ClassPick.group({ id: 'rc-to-class', groupAttrs: ' style="margin:0;"', labelAttrs: ' style="font-size:11px;"',
                            attrs: ' data-no-search data-write style="max-width:220px;"', list: rc.lists.classes, archived: 'none', kept: '',
                            lead: `<option value="">Leave as it is</option><option value="none">No ${T('class').toLowerCase()}</option>` })}
                        ${hasJobs ? `<div class="form-group" style="margin:0;">
                            <label for="rc-to-job" style="font-size:11px;">${T('Job')}</label>
                            <select id="rc-to-job" data-no-search data-write style="max-width:260px;"><option value="">Leave as it is</option><option value="none">No ${T('job').toLowerCase()}</option>${jobOpts}</select>
                        </div>` : ''}
                        <button type="button" class="btn btn-secondary" data-write onclick="ReportsPage.rcPreview()">Preview the move</button>
                    </div>
                    <div id="rc-plan" style="margin-top:8px;" aria-live="polite"></div>
                </div>`;
        }, 'Dates', false, { view: 'reclassify', prefill, params });
    },

    rcTick(id, on) {
        const rc = ReportsPage._rc;
        if (on) rc.ticked.add(id); else rc.ticked.delete(id);
        const all = $('#rc-all');
        if (all) all.checked = rc.lines.filter(l => l.movable).every(l => rc.ticked.has(l.id));
        const plan = $('#rc-plan');
        if (plan && rc.plan) { rc.plan = null; plan.innerHTML = '<p style="color:var(--gray-500);">The ticks changed; preview the move again.</p>'; }
    },

    rcTickAll(on) {
        const rc = ReportsPage._rc;
        rc.lines.filter(l => l.movable).forEach(l => { if (on) rc.ticked.add(l.id); else rc.ticked.delete(l.id); });
        $$('#rc-table .rc-tick').forEach(cb => { cb.checked = on; });
        ReportsPage.rcTick(null, false);
    },

    _rcRequest(dryRun) {
        const rc = ReportsPage._rc;
        const ids = rc.lines.filter(l => l.movable && rc.ticked.has(l.id)).map(l => l.id);
        const toAccount = ($('#rc-to-account') || {}).value || '';
        const toClass = ($('#rc-to-class') || {}).value || '';
        const toJob = ($('#rc-to-job') || {}).value || '';
        const body = { line_ids: ids, dry_run: dryRun };
        if (toAccount) body.account_id = parseInt(toAccount, 10);
        if (toClass === 'none') body.clear_class = true;
        else if (toClass) body.class_id = parseInt(toClass, 10);
        if (toJob === 'none') body.clear_job = true;
        else if (toJob) body.job_id = parseInt(toJob, 10);
        return body;
    },

    _rcPlanHtml(r, done) {
        const where = [
            r.to_account ? `to <strong>${escapeHtml(r.to_account.label)}</strong>` : '',
            r.clear_class ? `with no ${T('class').toLowerCase()}` : (r.to_class ? `under ${T('class').toLowerCase()} <strong>${escapeHtml(r.to_class.name)}</strong>` : ''),
            r.clear_job ? `off its ${T('job').toLowerCase()}` : (r.to_job ? `onto ${T('job').toLowerCase()} <strong>${escapeHtml(r.to_job.name)}</strong>` : ''),
        ].filter(Boolean).join(', ');
        // the Job column when the move names a job, or a line is on one
        const showJob = r.clear_job || !!r.to_job || r.moved.some(m => m.from_job);
        const rows = r.moved.map(m => `<tr>
                <td>${formatDate(m.date)}</td>
                <td>${m.document ? escapeHtml(m.document) : `${escapeHtml(m.source_label)}${m.reference ? ` <span style="color:var(--gray-500);">${escapeHtml(m.reference)}</span>` : ''}`}</td>
                <td>${escapeHtml(m.description || '')}</td>
                <td>${escapeHtml(m.from_account ? m.from_account.label : '')} → ${escapeHtml(m.to_account ? m.to_account.label : '')}</td>
                ${ClassPick.text(`${m.from_class ? m.from_class.name : ''} → ${m.to_class ? m.to_class.name : ''}`)}
                ${showJob ? `<td>${escapeHtml(m.from_job ? m.from_job.name : '')} → ${escapeHtml(m.to_job ? m.to_job.name : '')}</td>` : ''}
                <td class="amount">${formatCurrency(m.amount)}</td>
            </tr>`).join('');
        const skipped = r.skipped.length ? `<p style="font-size:11px; color:var(--gray-500);">${r.skipped.length} ${r.skipped.length === 1 ? 'line stays' : 'lines stay'}: ${r.skipped.map(s => escapeHtml(s.reason)).filter((v, i, a) => a.indexOf(v) === i).join('; ')}.</p>` : '';
        const verb = done ? 'Moved' : 'This moves';
        return `<p style="margin:0 0 6px;"><strong>${verb} ${r.count} ${r.count === 1 ? 'line' : 'lines'}</strong> ${where}.${done ? ' Each is in the audit log.' : ''}</p>
            ${skipped}
            ${r.count ? `<div class="table-container"><table><thead><tr><th scope="col">Date</th><th scope="col">Type</th><th scope="col">Memo</th><th scope="col">Account</th>${ClassPick.head()}${showJob ? `<th scope="col">${T('Job')}</th>` : ''}<th scope="col" class="amount">Amount</th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}
            ${(!done && r.count) ? `<div style="margin-top:8px;"><button type="button" class="btn btn-primary" data-write onclick="ReportsPage.rcMove()">Move ${r.count} ${r.count === 1 ? 'line' : 'lines'}</button></div>` : ''}`;
    },

    async rcPreview() {
        const body = ReportsPage._rcRequest(true);
        const plan = $('#rc-plan');
        if (!body.line_ids.length) { plan.innerHTML = '<p style="color:var(--gray-500);">Tick the lines to move first.</p>'; return; }
        if (!body.account_id && !body.class_id && !body.clear_class && !body.job_id && !body.clear_job) { plan.innerHTML = `<p style="color:var(--gray-500);">Choose the account to move them to, a ${T('class').toLowerCase()}, or a ${T('job').toLowerCase()}.</p>`; return; }
        try {
            // a dry run: it changes nothing, so the list is not drawn again
            const r = await API.post('/reclassify', body, { readOnly: true });
            ReportsPage._rc.plan = r;
            plan.innerHTML = ReportsPage._rcPlanHtml(r, false);
        } catch (err) {
            plan.innerHTML = `<p style="color:var(--danger);">${escapeHtml(err.message)}</p>`;
        }
    },

    async rcMove() {
        const body = ReportsPage._rcRequest(false);
        const plan = $('#rc-plan');
        const btn = plan.querySelector('button');
        if (btn) { btn.disabled = true; btn.textContent = 'Moving…'; }
        try {
            const r = await API.post('/reclassify', body);
            // The move is announced (other windows hear it); this one
            // redraws the list itself below and keeps the result under it,
            // so the automatic rerun the announcement queued is dropped.
            clearTimeout(ReportsPage._refreshSoon);
            ReportsPage._rc.ticked.clear();
            toast(`Moved ${r.count} ${r.count === 1 ? 'line' : 'lines'}.`);
            // the list redraws without the moved lines; the result stays
            // under it until the next preview
            const live = ReportsPage._live;
            if (live && live.render) await live.render();
            const after = $('#rc-plan');
            if (after) after.innerHTML = ReportsPage._rcPlanHtml(r, true);
        } catch (err) {
            plan.innerHTML = `<p style="color:var(--danger);">${escapeHtml(err.message)}</p>`;
        }
    },

    async cashFlow(prefill) {
        await ReportsPage.openPeriodModal("Cash Flow Statement", ReportsPage.defaultPeriod(), async (_period, range) => {
            const data = await API.get(`/reports/cash-flow?start_date=${range.start}&end_date=${range.end}`);
            // Indirect method (banking, exploratory 2.17.3 W-M6/F18): net
            // income, what moved no cash, the change in working capital;
            // then investing and financing; the net change is the bank's.
            // An account's row opens its register for the report's dates
            // (R9); a row the statement makes up (no account_id) stays text.
            const name = (i) => i.account_id
                ? ReportsPage._rowLink(`ReportsPage.openDrillDown(${i.account_id},${JSON.stringify(i.account_name)},${JSON.stringify(range.start)},${JSON.stringify(range.end)},null,null,'cash-flow')`, i.account_name, `drill:${i.account_id}`)
                : escapeHtml(i.account_name);
            const rows = (items, indent) => items.length
                ? items.map(i => `<tr><td style="padding-left:${indent}px;">${name(i)}</td><td class="amount">${formatCurrency(i.amount)}</td></tr>`).join('')
                : `<tr><td style="padding-left:${indent}px; color:var(--gray-400);">None</td><td></td></tr>`;
            const head = (title, indent = 0) => `<tr><td style="padding-left:${indent}px;"><strong>${title}</strong></td><td></td></tr>`;
            const total = (title, amount) => `<tr style="font-weight:600; background:var(--gray-50);"><td>Total ${title}</td><td class="amount">${formatCurrency(amount)}</td></tr>`;
            const adjustments = data.adjustments || [];
            const workingCapital = data.working_capital || [];
            // what moved no cash (equipment bought on a loan), below the
            // statement and in none of its totals (#1796); its rows are the
            // statement's own words, with no account to open
            const noncash = data.noncash || [];
            const operating = `${head('Operating Activities')}
                <tr><td style="padding-left:24px;">${T('Net Income')}</td><td class="amount">${formatCurrency(data.net_income)}</td></tr>
                ${adjustments.length ? head('Adjustments for non-cash items', 24) + rows(adjustments, 48) : ''}
                ${workingCapital.length ? head('Changes in working capital', 24) + rows(workingCapital, 48) : ''}
                ${total('Operating Activities', data.total_operating)}`;
            return `
                <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)}</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Account</th><th scope="col" class="amount">Amount</th></tr></thead>
                    <tbody>
                        ${operating}
                        ${head('Investing Activities')}${rows(data.investing, 24)}${total('Investing Activities', data.total_investing)}
                        ${head('Financing Activities')}${rows(data.financing, 24)}${total('Financing Activities', data.total_financing)}
                        <tr style="font-weight:700; font-size:15px; background:var(--primary-light);">
                            <td>Net Change in Cash</td><td class="amount">${formatCurrency(data.net_change)}</td>
                        </tr>
                        <tr><td>Cash at beginning of period</td><td class="amount">${formatCurrency(data.beginning_cash)}</td></tr>
                        <tr style="font-weight:700;"><td>Cash at end of period</td><td class="amount">${formatCurrency(data.ending_cash)}</td></tr>
                        ${noncash.length ? `<tr class="cf-noncash-head"><td><strong>Noncash investing and financing activities</strong>
                            ${hint('What changed a long-term asset and a loan or equity without money moving: equipment bought on a loan, for one. It is in none of the totals above.', 'Noncash investing and financing activities')}</td><td></td></tr>${rows(noncash, 24)}` : ''}
                    </tbody>
                </table></div>`;
        }, "Dates", false, { reportType: 'cash_flow', view: 'cash-flow', prefill });
    },

    // #/reports/1099-summary?year=2025 opens the year's summary straight
    // away (R7); the address takes the year when Generate is clicked.
    // With vendor_id (from the vendor's page, #238) that vendor's row is
    // picked out; it rides on the content element and in the address.
    async report1099(prefill) {
        const currentYear = new Date().getFullYear();
        const year = /^\d{4}$/.test((prefill || {}).year || '') ? prefill.year : null;
        const vendorId = parseInt((prefill || {}).vendor_id, 10) || null;
        ReportsPage.setAddress('1099-summary', { year, vendor_id: vendorId });
        openModal('1099 Summary', `
            <div class="form-grid" style="margin-bottom:12px;">
                <div class="form-group"><label for="report-1099-year">Year</label>
                    <input id="report-1099-year" type="number" value="${year || currentYear}" style="width:100px;"></div>
                <div class="form-group" style="align-self:end;">
                    <button type="button" class="btn btn-primary" onclick="ReportsPage.load1099()">Generate</button></div>
            </div>
            <div id="report-1099-content" ${vendorId ? `data-vendor-id="${vendorId}"` : ''}><div style="font-size:11px; color:var(--gray-500);">Select year and click Generate</div></div>
            <div class="form-actions">${ReportsPage._fillButton(ReportsPage._fills())}
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`, { fill: ReportsPage._fills() });
        if (year) await ReportsPage.load1099(true);
    },

    // first: the view's opening render, the one that may move focus to a
    // spotlighted vendor row; Generate re-renders with focus left where
    // it is (R8 review).
    async load1099(first = false) {
        const year = $('#report-1099-year').value;
        const content = $('#report-1099-content');
        const vendorId = content.getAttribute('data-vendor-id') || null;
        ReportsPage.setAddress('1099-summary', { year, vendor_id: vendorId });
        content.innerHTML = '<div style="font-size:11px; color:var(--gray-500);">Loading...</div>';
        try {
            const data = await API.get(`/reports/1099-summary?year=${year}`);
            if (data.items.length === 0) {
                content.innerHTML = '<div class="empty-state"><p>No 1099 vendors found. Flag vendors as 1099 in the Vendors page.</p></div>';
                return;
            }
            // A vendor's name opens the vendor's page (R9)
            let rows = data.items.map(i =>
                `<tr${i.above_threshold ? ' style="background:var(--primary-light);"' : ''}>
                    <td>${i.vendor_id ? ReportsPage._rowLink(`ReportsPage.openVendor(${i.vendor_id}, this)`, i.vendor_name, `vendor:${i.vendor_id}`) : escapeHtml(i.vendor_name)}</td>
                    <td>${escapeHtml(i.tax_id)}</td>
                    <td>${(i.vendor_1099_type || '').toUpperCase() === 'MISC' && i.vendor_1099_misc_box ? escapeHtml(`MISC · Box ${i.vendor_1099_misc_box}${i.vendor_1099_misc_box_title ? ' ' + i.vendor_1099_misc_box_title : ''}`) : escapeHtml(i.vendor_1099_type)}</td>
                    <td class="amount">${formatCurrency(i.total_paid)}</td>
                    <td>${i.w9_on_file ? 'On file' : (i.above_threshold ? '<span style="color:var(--danger); font-weight:700;">No W-9</span>' : 'No')}</td>
                    <td>${i.above_threshold ? '<span style="color:var(--danger); font-weight:700;">REPORT</span>' : ''}</td>
                </tr>`
            ).join('');
            // each 1099-MISC box has its own threshold, so with one listed no
            // single figure describes the count
            const misc = data.items.some(i => (i.vendor_1099_type || '').toUpperCase() === 'MISC');
            // records of one payee are counted together, so a vendor to report
            // may be under the figure by itself: the sentences say which
            const together = data.counted_together || [];
            const reportable = `${data.vendors_above_threshold} vendor(s) ${misc || together.length ? 'to report' : `above $${data.threshold}`}`;
            rows += `<tr style="font-weight:700; background:var(--gray-50);">
                <td colspan="3">TOTAL</td><td class="amount">${formatCurrency(data.total)}</td>
                <td>${data.vendors_missing_w9 ? `${data.vendors_missing_w9} with no W-9` : ''}</td>
                <td>${reportable}</td></tr>`;
            content.innerHTML = `
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Vendor</th><th scope="col">Tax ID</th><th scope="col">Type</th><th scope="col" class="amount">Total Paid</th><th scope="col">W-9</th><th scope="col">Status</th></tr></thead>
                    <tbody>${rows}</tbody>
                </table></div>${together.map(said => `
                <p style="font-size:11px; margin:8px 0 0;">${escapeHtml(said)}</p>`).join('')}`;
            const restored = ReportsPage._refocusRow(content);
            ReportsPage._spotlight(content, { vendor_id: vendorId }, first && !restored);
        } catch (err) { content.innerHTML = `<div style="color:var(--danger);">${escapeHtml(err.message)}</div>`; }
    },

    // Small balances written off from A/R Aging (#255): the open invoices
    // under the figure typed, listed first with a tick each, then one
    // write-off credit memo per invoice to Bad Debt Expense, posted together.
    async writeOffSmall(asOf) {
        const under = parseFloat(document.getElementById('write-off-under').value);
        if (!(under > 0)) { toast('Enter the figure: balances under it are listed.', 'error'); return; }
        let rows;
        try {
            rows = await API.get(`/invoices/write-offs/candidates?under=${under}&as_of_date=${asOf}`);
        } catch (err) { toast(err.message, 'error'); return; }
        if (!rows.length) { toast(`No open balance under ${formatCurrency(under)} as of ${formatDate(asOf)}.`); return; }
        const list = rows.map(r => `<tr>
                <td><input type="checkbox" class="write-off-pick" value="${r.id}" checked aria-label="Write off ${escapeHtml(invoiceDocName(r).toLowerCase())} ${escapeHtml(r.invoice_number)}, ${escapeHtml(r.customer_name)}"></td>
                <td>${escapeHtml(r.customer_name)}</td><td>${escapeHtml(r.invoice_number)}</td>
                <td>${formatDate(r.date)}</td><td class="amount">${r.days_overdue || 0}</td>
                <td class="amount">${formatCurrency(r.balance_due)}</td></tr>`).join('');
        openModal(`Write Off Balances Under ${formatCurrency(under)}`, `
            <form onsubmit="ReportsPage.saveWriteOffSmall(event, ${under})">
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Write off</th><th scope="col">${T('Customer')}</th><th scope="col">#</th><th scope="col">Date</th><th scope="col" class="amount">Days over</th><th scope="col" class="amount">Balance</th></tr></thead>
                    <tbody>${list}</tbody>
                </table></div>
                <div class="form-grid" style="margin-top:8px;">
                    <div class="form-group"><label>Date *</label><input name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Memo</label><input name="memo" placeholder="e.g. too small to collect"></div>
                </div>
                <div style="font-size:11px;color:var(--gray-500);margin-top:6px">Posts one credit memo per ${T('invoice')} to Bad Debt Expense, applied at once; a balance that changed since this list was made is left alone. Void a credit memo to undo it.</div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="App.refresh()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Write Off</button>
                </div>
            </form>`);
    },

    async saveWriteOffSmall(e, under) {
        e.preventDefault();
        const form = e.target;
        const ids = [...form.querySelectorAll('.write-off-pick:checked')].map(c => Number(c.value));
        if (!ids.length) { toast('Tick at least one.', 'error'); return; }
        try {
            const res = await API.post('/invoices/write-offs', { date: form.date.value, under, invoice_ids: ids, memo: form.memo.value || null });
            const n = res.written_off.length;
            let msg = `Wrote off ${n} balance${n === 1 ? '' : 's'} as credit memo${n === 1 ? '' : 's'}.`;
            if (res.skipped.length) msg += ` Left alone: ${res.skipped.map(s => `#${s.invoice_number || s.invoice_id} (${s.reason})`).join('; ')}.`;
            toast(msg, res.skipped.length ? 'warning' : 'success');
            App.refresh();  // the aging report again, at its address, without these balances
        } catch (err) { toast(err.message, 'error'); }
    },

    async applyLateFees() {
        if (!(await askConfirm('Apply late fees to all overdue invoices past the grace period?'))) return;
        try {
            const result = await API.post('/invoices/apply-late-fees');
            toast(`Late fees applied to ${result.applied} of ${result.total_overdue} overdue invoices`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async batchEmailStatements() {
        const ask = 'Email statements to all customers with overdue invoices?';
        // while test mode is on (#1556) the question says where they will go
        if (!(await askConfirm(typeof EmailTestMode !== 'undefined' ? EmailTestMode.confirmText(ask) : ask))) return;
        try {
            const result = await API.post('/reports/batch-email-statements');
            if (!result.sent && !result.failed) {
                toast(Terms.text('No customer has an overdue invoice, so there was nothing to send.'));
                return;
            }
            // Only what actually went out is "sent"; a customer who didn't
            // get one is named, with the reason (explore 2.17.3, W-H7).
            ReportsPage._sendResult('Statements',
                ReportsPage._withTestMode(`Sent ${result.sent} statement${result.sent === 1 ? '' : 's'}.`, result),
                result.errors || [], result.notes || []);
        } catch (err) { toast(err.message, 'error'); }
    },

    // What stands over the lines of a batch that did not go through. Some
    // of them may read "… may or may not have been sent." (the message was
    // handed over and the connection lost), so the heading never says
    // flatly that they were not sent; it reads the same for one and many.
    // a batch's headline, with where the emails went while test mode is on
    // (#1556: the run's test_mode_note)
    _withTestMode(headline, res) {
        const note = res && res.test_mode_note;
        return note ? `${headline} ${note}` : headline;
    },

    _notSentHeading(count) {
        return Terms.text(`Not sent, or not confirmed (${count}):`);
    },

    // `notes`: sends that went out though the mail server refused a copy
    // (each "Name: The mail server refused a copy to: …")
    _sendResult(title, headline, errors, notes = []) {
        if (!errors.length && !notes.length) { toast(headline); return; }
        // Each failed send is in the email_log; the Recent sends section under
        // Settings → Email (SMTP) shows the reason (#447). It is an
        // administrator's section, so only an administrator gets the link;
        // anyone else's error lines already say an administrator can see why.
        const recentSends = App.isAdmin()
            ? `<a href="#/settings" class="btn btn-secondary" onclick="closeModal(); try { sessionStorage.setItem('settings_focus', 'settings-h-email-recent-sends'); } catch (e) {}">Recent sends</a>`
            : '';
        openModal(title, `
            <p>${escapeHtml(headline)}${errors.length ? ` ${escapeHtml(ReportsPage._notSentHeading(errors.length))}` : ''}</p>
            ${errors.length ? `<ul style="margin:8px 0 12px 20px;">${errors.map(e => `<li>${escapeHtml(e)}</li>`).join('')}</ul>` : ''}
            ${notes.length ? `<p>Sent, with a copy the mail server refused:</p>
            <ul style="margin:8px 0 12px 20px;">${notes.map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul>` : ''}
            <div class="form-actions">
                ${recentSends}
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
    },

    async sendCollectionLetters() {
        const letterType = $('#collection-letter-type')?.value || '30';
        const ask = `Send ${letterType}-day collection letters to all qualifying customers?`;
        if (!(await askConfirm(typeof EmailTestMode !== 'undefined' ? EmailTestMode.confirmText(ask) : ask))) return;
        try {
            const result = await API.post('/reports/collection-letters', {
                letter_type: letterType,
                send_email: true,
            });
            ReportsPage._sendResult('Collection Letters',
                ReportsPage._withTestMode(`Generated ${result.generated} letter${result.generated === 1 ? '' : 's'}, emailed ${result.emailed}.`, result),
                result.errors || [], result.notes || []);
        } catch (err) { toast(err.message, 'error'); }
    },
};

// ---------------------------------------------------------------------------
// The wide grid: P&L accounts down the side, one column per class (or job)
// across, a Total column (R1, #231; R13, #242). The Account column and the
// header row stay put while the rest scrolls sideways inside its container,
// so the Total column is reachable however many columns there are. Above
// the table: a "Go to" picker (the type-ahead attaches to it), ‹ Prev /
// Next ›, and a status line a screen reader hears ("Column 4 of 12: Site
// Prep"). With the grid or the picker focused, ←/→ move one column, Home
// and End go to the first and last, Enter opens the column's own report.
// Nothing of the jump state reaches the address, a saved report or an
// export: it is a place in the table, not a filter.
// ---------------------------------------------------------------------------
ReportsPage._grid = { current: -1, count: 0, names: [] };

// spec: { title, noun (lowercase, T()'d), kind ('class' | 'job': the
// picker's name, so the type-ahead knows it lists them), columns
// [{id, name, income, cogs, gross_profit, expenses, net_income}], accounts
// {income, cogs, expenses} with amounts[] aligned to columns, totals
// {income, cogs, gross_profit, expenses, net_income}, drill(account, col)
// → call for an amount, head(col) → call for a heading, sum(col, key) →
// call for a subtotal cell (or null), note (html above the table),
// totalLabel }
// The grid's Total column, by the column keys the rows read (#390: the
// Other Income / Other Expense rows the P&L has).
ReportsPage._gridTotals = function (data) {
    return {
        income: data.total_income, cogs: data.total_cogs, gross_profit: data.total_gross_profit,
        operating_gross_profit: data.total_operating_gross_profit,
        expenses: data.total_expenses, net_operating_income: data.total_net_operating_income,
        operating_income: data.total_operating_income, operating_expenses: data.total_operating_expenses,
        other_income: data.total_other_income, other_expense: data.total_other_expense,
        net_other_income: data.total_net_other_income, net_income: data.total_net_income,
    };
};

ReportsPage._pivotGrid = function (spec) {
    const cols = spec.columns;
    const n = cols.length;
    const totals = spec.totals;
    const link = (call, text) => `<a href="javascript:void(0)" class="grid-link" style="color:var(--text-link); text-decoration:none;" onclick="${escapeHtml(call)}">${text}</a>`;
    const empties = cols.map((_, i) => `<td data-col="${i}"></td>`).join('') + '<td></td>';
    // the number and full path, as the P&L flat list prints a line (#416);
    // a row without the label (an older reply) still reads number - name
    const label = a => a.account_label ? escapeHtml(a.account_label) : accountLabel(a, a.account_name);
    const cell = (a, i) => {
        const amount = a.amounts[i];
        if (!amount) return `<td class="amount" data-col="${i}"></td>`;
        return `<td class="amount" data-col="${i}">${link(spec.drill(a, cols[i]), formatCurrency(amount))}</td>`;
    };
    // spec.tree (the P&L by month or quarter, #478): a section's rows as
    // the P&L prints them, sub-accounts beneath their parents, a parent's
    // own postings and a total per family in every column; a family's
    // cells open its lines for that column (spec.family(row, col)).
    const treeRow = (r) => {
        const pad = 24 + 18 * (r.depth || 0);
        const words = escapeHtml(r.label);
        if (r.kind === 'heading') return `<tr class="pl-family"><th scope="row" style="padding-left:${pad}px; font-weight:600;">${words}</th>${empties}</tr>`;
        if (r.kind === 'total') {
            const fam = (c) => spec.family ? spec.family(r, c) : null;
            return `<tr class="pl-family-total" style="font-weight:600;"><th scope="row" style="padding-left:${pad}px;">${words}</th>${cols.map((c, i) => {
                const amount = r.amounts[i];
                return `<td class="amount" data-col="${i}">${amount ? (fam(c) ? link(fam(c), formatCurrency(amount)) : formatCurrency(amount)) : ''}</td>`;
            }).join('')}<td class="amount">${fam(null) ? link(fam(null), formatCurrency(r.total)) : formatCurrency(r.total)}</td></tr>`;
        }
        const name = r.kind === 'direct' ? `<em>${words}</em>` : words;
        return `<tr><th scope="row" style="padding-left:${pad}px;">${name}</th>${cols.map((_, i) => cell(r, i)).join('')}<td class="amount">${formatCurrency(r.total)}</td></tr>`;
    };
    const section = (title, rows, key) => {
        const tree = spec.tree && key ? spec.tree[key] : null;
        const body = tree ? tree.map(treeRow).join('') : rows.map(a => `<tr><th scope="row" style="padding-left:24px;">${label(a)}</th>${cols.map((_, i) => cell(a, i)).join('')}<td class="amount">${formatCurrency(a.total)}</td></tr>`).join('');
        return `<tr class="grid-section"><th scope="row">${title}</th>${empties}</tr>`
            + (body || `<tr><td style="padding-left:24px; color:var(--gray-400);">None</td>${empties}</tr>`);
    };
    // the Total column's subtotals open the transactions behind them when
    // the view gives spec.total(key) (#479)
    const sum = (title, key, style) => `<tr style="${style}"><th scope="row">${title}</th>${cols.map((c, i) => {
        const text = formatCurrency(c[key]);
        const call = spec.sum ? spec.sum(c, key) : null;
        return `<td class="amount" data-col="${i}">${call ? link(call, text) : text}</td>`;
    }).join('')}<td class="amount">${spec.total && spec.total(key) ? link(spec.total(key), formatCurrency(totals[key])) : formatCurrency(totals[key])}</td></tr>`;
    const subtotal = 'font-weight:600; background:var(--gray-50);';
    const heads = cols.map((c, i) => {
        const call = spec.head ? spec.head(c) : null;
        return `<th scope="col" class="amount" data-col="${i}">${call ? link(call, escapeHtml(c.name)) : escapeHtml(c.name)}</th>`;
    }).join('');
    const jumpOpts = cols.map((c, i) => `<option value="${i}">${escapeHtml(c.name)}</option>`).join('');
    ReportsPage._grid = { current: -1, count: n, names: cols.map(c => c.name), ids: cols.map(c => c.id) };
    return `
        <div class="grid-toolbar" id="grid-toolbar" onkeydown="ReportsPage.gridKey(event)">
            <label for="grid-jump">Go to ${escapeHtml(spec.noun)}</label>
            <select id="grid-jump" name="${spec.kind}_jump" onchange="if (this.value !== '') ReportsPage.gridGo(parseInt(this.value, 10))"><option value="">Type a ${escapeHtml(spec.noun)}…</option>${jumpOpts}</select>
            <button type="button" class="btn btn-sm btn-secondary" aria-label="Previous ${escapeHtml(spec.noun)}" onclick="ReportsPage.gridStep(-1)">&lsaquo; Prev</button>
            <button type="button" class="btn btn-sm btn-secondary" aria-label="Next ${escapeHtml(spec.noun)}" onclick="ReportsPage.gridStep(1)">Next &rsaquo;</button>
            <span id="grid-live" class="grid-live" role="status" aria-live="polite"></span>
        </div>
        ${spec.note || ''}
        <div class="table-container table-container--scroll grid-scroll" id="grid-scroll" tabindex="0" role="region" aria-label="${escapeHtml(spec.title)}" onkeydown="ReportsPage.gridKey(event)">
            <table class="pivot-grid">
                <thead><tr><th scope="col">Account</th>${heads}<th scope="col" class="amount">${escapeHtml(spec.totalLabel || 'Total')}</th></tr></thead>
                <tbody>
                    ${section(T('Income'), spec.accounts.income, 'income')}
                    ${sum(T('Total Income'), 'operating_income', subtotal)}
                    ${section('Cost of Goods Sold', spec.accounts.cogs, 'cogs')}
                    ${sum('Gross Profit', 'operating_gross_profit', subtotal)}
                    ${section('Expenses', spec.accounts.expenses, 'expenses')}
                    ${sum('Total Expenses', 'operating_expenses', subtotal)}
                    ${spec.hasOther ? sum(T('Net Operating Income'), 'net_operating_income', subtotal)
                        + ((spec.accounts.other_income || []).length ? section(T('Other Income'), spec.accounts.other_income, 'other_income') + sum(T('Total Other Income'), 'other_income', subtotal) : '')
                        + ((spec.accounts.other_expense || []).length ? section('Other Expense', spec.accounts.other_expense, 'other_expense') + sum('Total Other Expense', 'other_expense', subtotal) : '')
                        + sum(T('Net Other Income'), 'net_other_income', subtotal) : ''}
                    ${sum(T('Net Income'), 'net_income', 'font-weight:700; background:var(--primary-light);')}
                </tbody>
            </table>
        </div>`;
};

// The grid scrolls under its frozen header row and Account column: a cell
// Tab moved to was scrolled only into the grid, not out from under them
// (13 of 85 stops forward on P&L by Class sat under the Account column).
// Its scroll padding (style.css .grid-scroll) is the header row's height
// and the Account column's width, measured (layout sizes, not the
// dialog's transform) once the grid is drawn and when the window changes.
ReportsPage._gridFit = function () {
    const g = document.getElementById('grid-scroll');
    const corner = g && g.querySelector('thead th:first-child');
    const head = g && g.querySelector('thead');
    if (!corner || !head) return;
    g.style.setProperty('--grid-frozen', `${corner.offsetWidth}px`);
    g.style.setProperty('--grid-head', `${head.offsetHeight}px`);
};
// And Chromium's focus leaves a link it finds partly in view where it is:
// the Roofing heading and its column's cells, a pixel past the grid's
// right edge, rings and all, counted as in view. The keyboard's stop is
// brought in whole, its ring and halo with it (its scroll-margin); not a
// mouse's, which must stay under the pointer that pressed it. (App.init
// hands every focusin here, and every resize to _gridFit.)
ReportsPage._gridReveal = function (e) {
    const a = e.target, g = a && a.closest && a.closest('#grid-scroll');
    if (g && a !== g && App.keyboardFocus()) a.scrollIntoView({ block: 'nearest', inline: 'nearest' });
};

// Column i of the open grid: scrolled into view (the frozen Account
// column allowed for), highlighted, named in the picker and said aloud.
// Land on a column by its class's (job's) id: the class page's link to
// the grid says which column it means (#238). Not part of the address.
ReportsPage.gridJumpTo = function (id) {
    const k = (ReportsPage._grid.ids || []).indexOf(parseInt(id, 10));
    if (k >= 0) ReportsPage.gridGo(k);
};

ReportsPage.gridGo = function (i) {
    const g = ReportsPage._grid;
    if (!g.count) return;
    i = Math.max(0, Math.min(g.count - 1, i));
    g.current = i;
    $$('#report-content .pivot-grid .is-current').forEach(el => el.classList.remove('is-current'));
    $$(`#report-content .pivot-grid [data-col="${i}"]`).forEach(el => el.classList.add('is-current'));
    const th = $(`#report-content .pivot-grid thead th[data-col="${i}"]`);
    const box = $('#grid-scroll');
    if (th && box) {
        // the last column brings the Total column beside it into view
        const fixed = box.querySelector('thead th:first-child');
        const edgeCell = i === g.count - 1 ? box.querySelector('thead th:last-child') : th;
        const b = box.getBoundingClientRect();
        const edge = b.left + (fixed ? fixed.getBoundingClientRect().width : 0);
        const right = edgeCell.getBoundingClientRect().right;
        if (right > b.right) box.scrollLeft += right - b.right;
        const left = th.getBoundingClientRect().left;
        if (left < edge) box.scrollLeft += left - edge;
    }
    const sel = $('#grid-jump');
    if (sel && sel.value !== String(i)) {
        sel.value = String(i);
        if (sel._cbx) sel._cbx.sync();
    }
    const live = $('#grid-live');
    if (live) live.textContent = `Column ${i + 1} of ${g.count}: ${g.names[i]}`;
};

ReportsPage.gridStep = function (delta) {
    const g = ReportsPage._grid;
    if (!g.count) return;
    if (g.current < 0) ReportsPage.gridGo(delta < 0 ? g.count - 1 : 0);
    else ReportsPage.gridGo(g.current + delta);
};

// ←/→ one column, Home/End the first and last, Enter the column's own
// report. In the picker's box the arrows are the caret's while its list
// is open; closed, they move the column.
ReportsPage.gridKey = function (e) {
    const g = ReportsPage._grid;
    if (!g.count) return;
    const t = e.target;
    if (t && t.getAttribute && t.getAttribute('aria-expanded') === 'true') return;
    const inText = t && t.tagName === 'INPUT' && t.getAttribute('role') !== 'combobox';
    if (inText) return;
    switch (e.key) {
        case 'ArrowLeft': e.preventDefault(); ReportsPage.gridStep(-1); return;
        case 'ArrowRight': e.preventDefault(); ReportsPage.gridStep(1); return;
        case 'Home': e.preventDefault(); ReportsPage.gridGo(0); return;
        case 'End': e.preventDefault(); ReportsPage.gridGo(g.count - 1); return;
        case 'Enter': {
            if (t && t.getAttribute && t.getAttribute('role') === 'combobox') return;
            if (t && (t.tagName === 'BUTTON' || t.tagName === 'A')) return;
            if (g.current < 0) return;
            const a = $(`#report-content .pivot-grid thead th[data-col="${g.current}"] a`);
            if (a) { e.preventDefault(); a.click(); }
            return;
        }
        default:
    }
};

// Choosing the grid's columns (R3, #233; the same for jobs, #242): the
// toolbar's "Classes: All / Active only" select, "show classes with no
// activity", and a "Choose classes…" panel of checkboxes. Each choice is a
// param on the address (show=active, include_empty=true, class_ids=3,5)
// and rides into the saved report and the export links. `items` are every
// value, inactive ones marked; `key` is the ids' param name.
ReportsPage._columnChooser = function (spec) {
    const chosen = new Set(String(spec.params[spec.key] || '').split(',').filter(Boolean).map(Number));
    const nouns = escapeHtml(spec.nouns);
    const picks = spec.items.map(i => `<label><input type="checkbox" name="${spec.kind}_pick" value="${i.id}" ${chosen.has(i.id) ? 'checked' : ''}> ${escapeHtml(i.name)}${i.inactive ? ` <span style="color:var(--text-muted)">(${escapeHtml(spec.inactiveWord)})</span>` : ''}</label>`).join('');
    return `
        <div class="form-group">
            <label for="grid-show">${escapeHtml(spec.Nouns)}</label>
            <select id="grid-show" name="${spec.kind}_show" data-no-search onchange="ReportsPage.setParam('show', this.value === 'all' ? '' : this.value)">
                <option value="all" ${spec.params.show !== 'active' ? 'selected' : ''}>All (${escapeHtml(spec.inactiveWord)} too)</option>
                <option value="active" ${spec.params.show === 'active' ? 'selected' : ''}>Active only</option>
            </select>
        </div>
        <div class="form-group full-width">
            <div class="grid-step__buttons">
                <label style="font-weight:normal; text-transform:none; font-size:11px; display:inline-flex; gap:4px; align-items:center;"><input type="checkbox" id="grid-empty" ${spec.params.include_empty ? 'checked' : ''} onchange="ReportsPage.setParam('include_empty', this.checked ? 'true' : '')"> Show ${nouns} with no activity</label>
                <button type="button" class="btn btn-sm btn-secondary" id="grid-choose-btn" aria-expanded="false" aria-controls="grid-chooser" onclick="ReportsPage.toggleChooser()">Choose ${nouns}…</button>
                <span id="grid-choice" class="grid-live">${chosen.size ? `${chosen.size} chosen` : ''}</span>
            </div>
            <fieldset id="grid-chooser" class="grid-chooser" hidden>
                <legend>${escapeHtml(spec.Nouns)} to show</legend>
                <div class="grid-chooser__list">${picks}</div>
                <div class="grid-chooser__actions">
                    <button type="button" class="btn btn-sm btn-primary" onclick="ReportsPage.applyChooser('${spec.key}')">Apply</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.checkAll(true)">All</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.checkAll(false)">None</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.checkAll(false); ReportsPage.applyChooser('${spec.key}')">Show every ${escapeHtml(spec.noun)}</button>
                </div>
            </fieldset>
        </div>`;
};

ReportsPage.toggleChooser = function () {
    const panel = $('#grid-chooser');
    const btn = $('#grid-choose-btn');
    if (!panel || !btn) return;
    panel.hidden = !panel.hidden;
    btn.setAttribute('aria-expanded', panel.hidden ? 'false' : 'true');
    if (!panel.hidden) focusFor(panel.querySelector('input'), _byKeyboard());
};

ReportsPage.checkAll = function (on) {
    $$('#grid-chooser input[type="checkbox"]').forEach(c => { c.checked = on; });
};

// The ticked ids become the address's class_ids (job_ids); none ticked
// means every column, as before. The count beside the button is of the
// ticks alone ("2 chosen"): the grid's note counts the columns with
// activity in the period, and "2 of 15 chosen" beside "2 of 11 classes
// shown" read as two counts of one thing (NEW-28).
ReportsPage.applyChooser = function (key) {
    const ids = $$('#grid-chooser input[type="checkbox"]:checked').map(c => c.value);
    const where = $('#grid-choice');
    if (where) where.textContent = ids.length ? `${ids.length} chosen` : '';
    // the panel folds away and the button has the focus back
    const panel = $('#grid-chooser');
    const btn = $('#grid-choose-btn');
    if (panel) panel.hidden = true;
    if (btn) { btn.setAttribute('aria-expanded', 'false'); focusFor(btn, _byKeyboard()); }
    ReportsPage.setParam(key, ids.join(','));
};

// The column-choice params of an address or a saved report, as the
// toolbar and the query string carry them.
ReportsPage._columnParams = function (prefill, key) {
    const p = prefill || {};
    const params = {};
    if (p.show === 'active') params.show = 'active';
    if (p.include_empty === true || p.include_empty === 'true') params.include_empty = 'true';
    if (p[key]) params[key] = String(p[key]);
    if (['cash', 'accrual'].includes(p.basis)) params.basis = p.basis;
    return params;
};

ReportsPage._columnQs = function (params, key) {
    let qs = '';
    if (params.show === 'active') qs += '&show=active';
    if (params.include_empty) qs += '&include_empty=true';
    if (params[key]) qs += `&${key}=${encodeURIComponent(params[key])}`;
    return qs + ReportsPage._basisQs(params);
};

// Said above a grid that shows part of the company (R3): which part, and
// the company's own figure for the dates.
// A grid with no column: either nothing was posted in the period, or the
// chooser named classes (jobs) that have nothing in it — said, with the way
// out, rather than "No activity" under a note that counts the columns.
// (The server leaves a chosen class with nothing in the period out of the
// columns unless "show with no activity" is on, and names it in
// chosen_empty, NEW-26.)
// A few names, then "and n more": a dozen chosen-and-empty classes would
// otherwise fill the note (NEW-26 review).
ReportsPage._someNames = function (xs) {
    const names = (xs || []).map(escapeHtml);
    return names.length > 4 ? `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` : names.join(', ');
};

ReportsPage._emptyGrid = function (data, key, noun, nouns) {
    if (!data.filtered) return `<div class="empty-state"><p>No activity in this period</p></div>`;
    const names = ReportsPage._someNames(data.chosen_empty);
    // the way out unticks the chooser too, so its count agrees (NEW-28)
    return `<div class="empty-state grid-filtered" role="status"><p>None of the chosen ${escapeHtml(nouns)}${names ? ` (${names})` : ''} has activity in this period.
        <a href="javascript:void(0)" onclick="ReportsPage.checkAll(false); ReportsPage.applyChooser('${key}')">Show every ${escapeHtml(noun)}</a></p></div>`;
};

// "n of m shown" counts the columns with activity in the period, as m
// does; a column drawn empty (asked for) or a chosen class left out for
// having none is said separately, in the words the CSV and PDF use
// (ledger_exports.filtered_phrase).
ReportsPage._filteredNote = function (data, columns, nouns) {
    if (!data.filtered) return '';
    const shown = columns.filter(c => !c.empty).length;
    const drawnEmpty = columns.length - shown;
    const chosenEmpty = data.chosen_empty || [];
    const names = ReportsPage._someNames(chosenEmpty);
    let text = `Filtered: ${shown} of ${data.columns_total} ${escapeHtml(nouns)} shown`;
    if (drawnEmpty) text += `, plus ${drawnEmpty} with no activity in this period${names ? ` (${names})` : ''}`;
    else if (chosenEmpty.length) text += `; ${chosenEmpty.length} chosen ${chosenEmpty.length === 1 ? 'has' : 'have'} no activity in this period and ${chosenEmpty.length === 1 ? 'is' : 'are'} left out (${names})`;
    return `<div class="grid-filtered" role="status">${text} — these totals are for the ${escapeHtml(nouns)} shown, not the company. Company ${T('Net Income')} for these dates: <strong>${formatCurrency(data.unfiltered.net_income)}</strong>.</div>`;
};

// Class tracking: Profit & Loss split by the class dimension.
ReportsPage.profitLossByClass = async function (prefill) {
    const params = ReportsPage._columnParams(prefill, 'class_ids');
    let classes = [];
    try { classes = await API.get('/classes?include_archived=true'); } catch (e) { classes = []; }
    const toolbar = ReportsPage._columnChooser({
        kind: 'class', key: 'class_ids', noun: T('class'), nouns: T('classes'), Nouns: T('Classes'), inactiveWord: 'archived',
        items: classes.map(c => ({ id: c.id, name: c.name, inactive: !!c.is_archived })), params,
    }) + ReportsPage._basisSelect('report-basis-select', params.basis || '', "ReportsPage.setParam('basis', this.value)", true);
    await ReportsPage.openPeriodModal(T("P&L by Class"), ReportsPage.defaultPeriod(), async (period, range, p) => {
        const qs = `start_date=${range.start}&end_date=${range.end}${ReportsPage._columnQs(p, 'class_ids')}`;
        const data = await API.get(`/reports/profit-loss-by-class?${qs}`);
        ReportsPage._viewReturn['profit-loss-by-class'] = ReportsPage._basisKeep(p);
        const columns = data.classes;
        if (!columns.length) {
            return ReportsPage._emptyGrid(data, 'class_ids', T('class'), T('classes'));
        }
        // Accounts down the side and a column per class, as QuickBooks
        // lays it out; an amount opens the transactions behind it, and a
        // class's heading opens its own P&L (#213), on the report's period.
        const args = (...xs) => xs.map(x => JSON.stringify(x)).join(',');
        const dates = { period, start_date: range.start, end_date: range.end };
        return `${ReportsPage._exportButtons('profit-loss-by-class', qs)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                ${escapeHtml(data.start_date)} — ${escapeHtml(data.end_date)}${ReportsPage._basisWords(data, ', ')}.
                ${hint("Click an amount for the transactions behind it, or a heading for that column's own report.", T('P&L by Class'))}
            </div>${ReportsPage._basisNote(data)}
            ${ReportsPage._pivotGrid({
                title: T('P&L by Class'),
                noun: T('class'),
                kind: 'class',
                columns: columns.map(c => ({ ...c, id: c.class_id, name: c.archived ? `${c.class_name} (archived)` : c.class_name })),
                accounts: data.accounts,
                totals: ReportsPage._gridTotals(data), hasOther: !!data.has_other,
                note: ReportsPage._filteredNote(data, columns, T('classes')),
                totalLabel: data.filtered ? 'Total (shown)' : 'Total',
                drill: (a, c) => `ReportsPage.openDrillDown(${args(a.account_id, a.account_path || a.account_name, range.start, range.end, c.class_id, c.class_name, 'profit-loss-by-class')})`,
                head: (c) => `ReportsPage.profitLossOfClass(${args(c.class_id, c.class_name, dates)}, null, this)`,
                sum: (c) => `ReportsPage.profitLossOfClass(${args(c.class_id, c.class_name, dates)}, null, this)`,
                // the Total column is the company's P&L unless the columns
                // are chosen: then it is theirs alone, and no one drill-down
                total: (key) => !data.filtered && ReportsPage._GRID_TOTAL_SETS[key]
                    ? `ReportsPage.openSetDrillDown(${args({ section: ReportsPage._GRID_TOTAL_SETS[key] }, null, range.start, range.end, null, null, 'profit-loss-by-class')})` : null,
            })}`;
    }, "Dates", false, { reportType: 'profit_loss_by_class', view: 'profit-loss-by-class', params, prefill, toolbar, wide: true, afterRender: (_c, first) => { ReportsPage._gridFit(); if (first && prefill && prefill.jump) ReportsPage.gridJumpTo(prefill.jump); } });
};

// ---------------------------------------------------------------------------
// Combined Profit & Loss and Combined Balance Sheet (#1983): a column for
// each company file this install keeps and a Total column. Each column is
// that company's own statement for the same dates and basis; the server
// lines the accounts up by number and name and hands the rows down ready
// to draw. Nothing between the companies is eliminated, and the report
// says so. Only the companies this sign-in opens are offered; the server
// checks every one named.
// ---------------------------------------------------------------------------
ReportsPage._combined = null;

ReportsPage._combinedChooser = function (offered, params) {
    const chosen = new Set(String(params.companies || '').split(',').filter(Boolean));
    const picks = offered.companies.map(c => `<label><input type="checkbox" name="company_pick" value="${escapeHtml(c.file)}" ${!chosen.size || chosen.has(c.file) ? 'checked' : ''}> ${escapeHtml(c.name)}${c.current ? ' <span style="color:var(--text-muted)">(this company)</span>' : ''}</label>`).join('');
    return `
        <div class="form-group full-width">
            <div class="grid-step__buttons">
                <button type="button" class="btn btn-sm btn-secondary" id="grid-choose-btn" aria-expanded="false" aria-controls="grid-chooser" onclick="ReportsPage.toggleChooser()">Choose companies…</button>
                <span id="grid-choice" class="grid-live">${chosen.size ? `${chosen.size} chosen` : ''}</span>
            </div>
            <fieldset id="grid-chooser" class="grid-chooser" hidden>
                <legend>Companies to show</legend>
                <div class="grid-chooser__list">${picks}</div>
                <div class="grid-chooser__actions">
                    <button type="button" class="btn btn-sm btn-primary" onclick="ReportsPage.applyChooser('companies')">Apply</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.checkAll(true)">All</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.checkAll(false)">None</button>
                </div>
            </fieldset>
        </div>`;
};

// The rows as the server lined them up: a blank cell where a company has
// no such account, never a zero.
ReportsPage._combinedTable = function (data) {
    const cols = data.companies;
    const empties = '<td></td>'.repeat(cols.length + 1);
    const money = (a) => (a === null || a === undefined ? '' : formatCurrency(a));
    const subtotal = 'font-weight:600; background:var(--gray-50);';
    let inGroup = false;
    const body = data.rows.map(r => {
        const words = escapeHtml(r.label);
        const cells = () => r.amounts.map(a => `<td class="amount">${money(a)}</td>`).join('') + `<td class="amount">${money(r.total)}</td>`;
        if (r.kind === 'section') { inGroup = false; return `<tr class="grid-section"><th scope="row">${words}</th>${empties}</tr>`; }
        if (r.kind === 'group') { inGroup = true; return `<tr class="bs-group"><th scope="row" style="padding-left:16px; font-weight:600;">${words}</th>${empties}</tr>`; }
        if (r.kind === 'account') return `<tr><th scope="row" style="padding-left:${inGroup ? 36 : 24}px;">${words}</th>${cells()}</tr>`;
        if (r.kind === 'group-total') return `<tr style="font-weight:600;"><th scope="row" style="padding-left:16px;">${words}</th>${cells()}</tr>`;
        const style = r.kind === 'grand-total' ? 'font-weight:700; background:var(--primary-light);' : subtotal;
        return `<tr style="${style}"><th scope="row">${words}</th>${cells()}</tr>`;
    }).join('');
    return `
        <div class="table-container table-container--scroll grid-scroll" id="grid-scroll" tabindex="0" role="region" aria-label="${escapeHtml(data.title)}">
            <table class="pivot-grid">
                <thead><tr><th scope="col">Account</th>${cols.map(c => `<th scope="col" class="amount">${escapeHtml(c.name)}</th>`).join('')}<th scope="col" class="amount">Total</th></tr></thead>
                <tbody>${body}</tbody>
            </table>
        </div>`;
};

ReportsPage._combinedReport = async function (name, title, asOf, prefill) {
    let offered = ReportsPage._combined;
    if (!offered) {
        try { offered = ReportsPage._combined = await API.get('/reports/combined-companies'); } catch (e) { offered = null; }
    }
    if (!offered || !offered.available) {
        toast((offered && offered.sentence) || `${title} is not available here.`, 'error');
        return;
    }
    const params = {};
    if (prefill && prefill.companies) params.companies = String(prefill.companies);
    if (prefill && ['cash', 'accrual'].includes(prefill.basis)) params.basis = prefill.basis;
    const toolbar = ReportsPage._combinedChooser(offered, params)
        + ReportsPage._basisSelect('report-basis-select', params.basis || '', "ReportsPage.setParam('basis', this.value)", true);
    await ReportsPage.openPeriodModal(title, ReportsPage.defaultPeriod(), async (_period, range, p) => {
        const dates = asOf ? `as_of_date=${range.as_of_date}` : `start_date=${range.start}&end_date=${range.end}`;
        const qs = `${dates}${p.companies ? `&companies=${encodeURIComponent(p.companies)}` : ''}${ReportsPage._basisQs(p)}`;
        const data = await API.get(`/reports/combined-${name}?${qs}`);
        const when = asOf ? `As of ${formatDate(data.as_of_date)}` : `${escapeHtml(data.start_date)} — ${escapeHtml(data.end_date)}`;
        const notes = [...data.left_out.map(c => `Left out: ${c.name}. ${c.reason}`), ...data.notes]
            .map(n => `<p class="basis-note" style="margin-bottom:8px; font-size:12px; color:var(--gray-600);">${escapeHtml(n)}</p>`).join('');
        return `${ReportsPage._exportButtons(`combined-${name}`, qs)}
            <p style="margin-bottom:8px; color:var(--gray-500);">${when}${ReportsPage._basisWords(data)} &middot; <strong id="combined-not-eliminated">${escapeHtml(data.not_eliminated)}</strong></p>
            ${notes}
            ${ReportsPage._combinedTable(data)}`;
    }, asOf ? "As Of" : "Dates", asOf, { view: 'combined-' + name, params, prefill, toolbar, wide: true, afterRender: () => ReportsPage._gridFit() });
};

ReportsPage.combinedProfitLoss = function (prefill) {
    return ReportsPage._combinedReport('profit-loss', `Combined ${T('Profit & Loss')}`, false, prefill);
};

ReportsPage.combinedBalanceSheet = function (prefill) {
    return ReportsPage._combinedReport('balance-sheet', `Combined ${T('Balance Sheet')}`, true, prefill);
};

// P&L by Job (R13, #242): the same grid with a column per job and "No job"
// first. An amount opens the lines behind it for that job; a job's heading
// opens the job page on the report's dates, with a way back to the report.
// "No job" holds untagged activity and the applied-cost credits behind Job
// Cost Entries, so the column totals equal the plain P&L.
ReportsPage.profitLossByJob = async function (prefill) {
    const params = ReportsPage._columnParams(prefill, 'job_ids');
    let jobs = [];
    try { jobs = await API.get('/jobs?include_inactive=true'); } catch (e) { jobs = []; }
    // One name for a job everywhere (chooser, picker, headings): the job's
    // own, with the customer in brackets only where two jobs share a name.
    const counts = {};
    jobs.forEach(j => { counts[j.name] = (counts[j.name] || 0) + 1; });
    const jobLabel = (name, customer) => (counts[name] > 1 && customer) ? `${name} (${customer})` : name;
    const items = [{ id: 0, name: Terms.text('No job'), inactive: false }].concat(
        jobs.map(j => ({ id: j.id, name: jobLabel(j.name, j.customer_name), inactive: j.is_active === false }))
    );
    const toolbar = ReportsPage._columnChooser({
        kind: 'job', key: 'job_ids', noun: T('job'), nouns: T('jobs'), Nouns: T('Jobs'), inactiveWord: 'inactive',
        items, params,
    }) + ReportsPage._basisSelect('report-basis-select', params.basis || '', "ReportsPage.setParam('basis', this.value)", true);
    await ReportsPage.openPeriodModal(`${T('P&L')} by ${T('Job')}`, ReportsPage.defaultPeriod(), async (period, range, p) => {
        const qs = `start_date=${range.start}&end_date=${range.end}${ReportsPage._columnQs(p, 'job_ids')}`;
        const data = await API.get(`/reports/profit-loss-by-job?${qs}`);
        ReportsPage._viewReturn['profit-loss-by-job'] = ReportsPage._basisKeep(p);
        const columns = data.jobs;
        if (!columns.length) {
            return ReportsPage._emptyGrid(data, 'job_ids', T('job'), T('jobs'));
        }
        const args = (...xs) => xs.map(x => JSON.stringify(x)).join(',');
        const jobKey = (c) => c.job_id === null || c.job_id === undefined ? 0 : c.job_id;
        const jobUrl = (c) => `#/jobs/${c.job_id}?start_date=${range.start}&end_date=${range.end}&from=profit-loss-by-job`;
        return `${ReportsPage._exportButtons('profit-loss-by-job', qs)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                ${escapeHtml(data.start_date)} — ${escapeHtml(data.end_date)}${ReportsPage._basisWords(data, ', ')}.
                ${hint(`Click an amount for the transactions behind it, or a heading for the ${escapeHtml(T('job'))}'s page on these dates.
                ${Terms.text('"No job" holds untagged activity')} <em>and</em> ${Terms.text('the applied-cost credits behind Job Cost Entries, so its costs can be negative and the totals still match the P&L')}.`, `${T('P&L')} by ${T('Job')}`)}
            </div>${ReportsPage._basisNote(data)}
            ${ReportsPage._pivotGrid({
                title: `${T('P&L')} by ${T('Job')}`,
                noun: T('job'),
                kind: 'job',
                columns: columns.map(c => ({ ...c, id: jobKey(c), name: `${jobKey(c) ? jobLabel(c.job_name, c.customer_name) : c.job_name}${c.inactive ? ' (inactive)' : ''}` })),
                accounts: data.accounts,
                totals: ReportsPage._gridTotals(data), hasOther: !!data.has_other,
                note: ReportsPage._filteredNote(data, columns, T('jobs')),
                totalLabel: data.filtered ? 'Total (shown)' : 'Total',
                drill: (a, c) => `ReportsPage.openDrillDown(${args(a.account_id, a.account_path || a.account_name, range.start, range.end, null, null, 'profit-loss-by-job', { job_id: jobKey(c), job_name: c.job_name })})`,
                head: (c) => c.job_id ? `ReportsPage._leaveFrom(this);App.navigate(${JSON.stringify(jobUrl(c))})` : null,
                // a job's subtotal opens that job's transactions behind it,
                // the Total column's the company's (#479)
                sum: (c, key) => ReportsPage._GRID_TOTAL_SETS[key]
                    ? `ReportsPage.openSetDrillDown(${args({ section: ReportsPage._GRID_TOTAL_SETS[key] }, null, range.start, range.end, null, null, 'profit-loss-by-job', { job_id: jobKey(c), job_name: c.job_name })})` : null,
                total: (key) => !data.filtered && ReportsPage._GRID_TOTAL_SETS[key]
                    ? `ReportsPage.openSetDrillDown(${args({ section: ReportsPage._GRID_TOTAL_SETS[key] }, null, range.start, range.end, null, null, 'profit-loss-by-job')})` : null,
            })}`;
    }, "Dates", false, { reportType: 'profit_loss_by_job', view: 'profit-loss-by-job', params, prefill, toolbar, wide: true, afterRender: () => ReportsPage._gridFit() });
};

// One class's own P&L (#213): the P&L by Class column, account by account,
// each opening its transactions for that class. A report in its own right
// since R5 (#235): the period shell, a class picker with ‹ Prev / Next ›
// through the classes, Save and export. Its address is
// #/reports/profit-loss-class?class_id=…&start_date=…&end_date=… (R7):
// opened from it, the class's name comes from the server. `prefill` is the
// query (period, start_date, end_date) the view starts on.
ReportsPage.profitLossOfClass = async function (classId, className, prefill, from = null, row = null) {
    classId = parseInt(classId, 10);
    if (!classId) { toast(`No ${T('class')} on this column`, 'error'); return; }
    // The grid's heading or a fund's row that opened it (`row`, its link's
    // `this`) is noted now, while it is the row clicked: the view's own
    // push comes after the class list is fetched, when the click is over
    // and, in WebKit, focus was never on the link (W-7 review).
    if (row) ReportsPage._leaveFrom(row);
    prefill = prefill || {};
    // `from` names the view that opened it when it is not the by-class grid
    // (Fund Balances, #239): the "Back to …" button returns there.
    const back = from && from !== 'profit-loss-by-class' && ReportsPage._view(from) ? from : null;
    // Prev / Next and "n of m" walk the P&L by Class grid's columns for the
    // dates (the classes with activity, in the grid's order), so the numbers
    // agree with the grid's "Column 2 of 12"; the picker still lists every
    // class, so one with nothing in the period can be chosen by name.
    let walk = [], walkKey = null;
    ReportsPage._classWalk = null;
    // The picker lists every active class, and this one if it is archived
    // (history keeps it); the type-ahead attaches to it by its name.
    let classes = [];
    try { classes = await API.get('/classes?include_archived=true'); } catch (e) { classes = []; }
    const listed = classes.filter(c => !c.is_archived || c.id === classId);
    if (!listed.some(c => c.id === classId)) listed.unshift({ id: classId, name: className || `${T('Class')} ${classId}` });
    const noun = T('class');
    const toolbar = `
        ${ClassPick.filter({ id: 'class-pl-pick', name: 'class_id', group: true, attrs: ` onchange="ReportsPage.setParam('class_id', parseInt(this.value, 10))"`,
            list: listed, selected: classId, mark: true })}
        <div class="form-group grid-step full-width">
            <span class="grid-step__buttons">
                <button type="button" class="btn btn-sm btn-secondary" aria-label="Previous ${escapeHtml(noun)}" onclick="ReportsPage.stepClass(-1)">&lsaquo; Prev ${escapeHtml(noun)}</button>
                <button type="button" class="btn btn-sm btn-secondary" aria-label="Next ${escapeHtml(noun)}" onclick="ReportsPage.stepClass(1)">Next ${escapeHtml(noun)} &rsaquo;</button>
                <span id="class-pl-where" class="grid-live" role="status" aria-live="polite"></span>
            </span>
        </div>`;
    const params = { class_id: classId, from: back || undefined };
    await ReportsPage.openPeriodModal(`${T('Profit & Loss')} — ${className || T('Class')}`, ReportsPage.defaultPeriod(), async (period, range, p) => {
        const id = parseInt(p.class_id, 10) || classId;
        const qs = `start_date=${range.start}&end_date=${range.end}&class_id=${id}`;
        const data = await API.get(`/reports/profit-loss?${qs}`);
        $('#modal-title').textContent = `${T('Profit & Loss')} — ${data.class_name}`;
        const pick = $('#class-pl-pick');
        if (pick && pick.value !== String(id)) { pick.value = String(id); if (pick._cbx) pick._cbx.sync(); }
        const gridKey = `${range.start}|${range.end}`;
        if (walkKey !== gridKey) {
            try {
                const g = await API.get(`/reports/profit-loss-by-class?start_date=${range.start}&end_date=${range.end}`);
                walk = (g.classes || []).map(c => ({ id: c.class_id !== undefined ? c.class_id : c.id, name: c.class_name || c.name }));
            } catch (e) { walk = []; }
            walkKey = gridKey;
        }
        ReportsPage._classWalk = walk.length ? walk.map(c => c.id) : null;
        const order = walk.length ? walk : listed;
        const at = order.findIndex(c => c.id === id);
        const where = $('#class-pl-where');
        if (where) where.textContent = at >= 0 ? `${data.class_name}: ${at + 1} of ${order.length}` : `${data.class_name}: nothing in this period`;
        const args = (...xs) => xs.map(x => JSON.stringify(x)).join(',');
        // sub-accounts beneath their parents, as on the P&L (#416)
        const section = (items, key) => {
            const rows = (data.tree || {})[key];
            if (!items.length && !(rows && rows.length)) return '<tr><td colspan="2" style="color:var(--gray-400);">None</td></tr>';
            return ReportsPage._treeRows(rows || items, {
                blank: '<td></td>',
                cells: (r) => `<td class="amount">${formatCurrency(r.amount)}</td>`,
                call: (r) => escapeHtml(`ReportsPage.openDrillDown(${args(r.account_id, r.account_name, range.start, range.end, id, data.class_name, 'profit-loss-class')})`),
                total: (r, text) => ReportsPage._setLink(text, { family: r.account_id }, r.label, range, scope, 'profit-loss-class'),
            });
        };
        // a subtotal opens this class's transactions behind it (#479)
        const scope = { class_id: id, class_name: data.class_name };
        const subtotal = (title, amount, key) => {
            const set = ReportsPage._PL_TOTAL_SETS[key];
            const text = set ? ReportsPage._setLink(title, { section: set }, title, range, scope, 'profit-loss-class') : title;
            return `<tr style="font-weight:600; background:var(--gray-50);"><td>${text}</td><td class="amount">${formatCurrency(amount)}</td></tr>`;
        };
        return `<div id="class-pl-body">
            <div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">
                ${ReportsPage._backButton(back || 'profit-loss-by-class', back ? { start_date: range.start, end_date: range.end } : { period, start_date: range.start, end_date: range.end })}
                ${ReportsPage._exportButtons('profit-loss', qs)}
            </div>
            <p style="margin-bottom:12px; color:var(--gray-500); font-size:12px;">${T('Class')}: <strong>${escapeHtml(data.class_name)}</strong> &middot; ${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)} &middot; this ${escapeHtml(noun)} only, not the company total</p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Account</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>
                    <tr><td><strong>${T('Income')}</strong></td><td></td></tr>
                    ${section(data.income, 'income')}
                    ${subtotal(T('Total Income'), data.total_operating_income, 'total_operating_income')}
                    <tr><td><strong>Cost of Goods Sold</strong></td><td></td></tr>
                    ${section(data.cogs, 'cogs')}
                    ${subtotal('Gross Profit', data.operating_gross_profit, 'operating_gross_profit')}
                    <tr><td><strong>Expenses</strong></td><td></td></tr>
                    ${section(data.expenses, 'expenses')}
                    ${subtotal('Total Expenses', data.total_operating_expenses, 'total_operating_expenses')}
                    ${ReportsPage._plOther(data, (label) => `<tr><td><strong>${label}</strong></td><td></td></tr>`, section, (label, key) => subtotal(label, data[key], key))}
                    <tr style="font-weight:700; font-size:15px; background:var(--primary-light);"><td>${ReportsPage._setLink(T('Net Income'), { section: 'net_income' }, T('Net Income'), range, scope, 'profit-loss-class')}</td><td class="amount">${formatCurrency(data.net_income)}</td></tr>
                </tbody>
            </table></div></div>`;
    }, "Dates", false, { reportType: 'profit_loss_class', view: 'profit-loss-class', params, prefill, toolbar });
};


// P&L Unclassified (#235): the class P&L pointed at the system-default
// class, the end-of-month cleanup list. Its card's address stands in for
// the class view's (replaced, not pushed, so Back is one step).
ReportsPage.profitLossUnclassified = async function (prefill) {
    let classes = [];
    try { classes = await API.get('/classes'); } catch (err) { toast(err.message || `Could not load the ${T('classes')}`, 'error'); return; }
    const uncat = classes.find(c => c.is_system_default);
    if (!uncat) { toast(`There is no default ${T('class')} to report on`, 'error'); return; }
    if (App.parseHash(location.hash || '#/').path === '/reports/profit-loss-unclassified') {
        history.replaceState(history.state, '', ReportsPage.viewUrl('profit-loss-class', { class_id: uncat.id, ...(prefill || {}) }));
    }
    await ReportsPage.profitLossOfClass(uncat.id, uncat.name, prefill);
};


// ‹ Prev / Next › through the class picker's list.
ReportsPage.stepClass = function (delta) {
    const pick = $('#class-pl-pick');
    if (!pick || !pick.options.length) return;
    // Along the grid's columns when the current class is one of them,
    // else along the picker's list.
    const walk = ReportsPage._classWalk;
    const cur = parseInt(pick.value, 10);
    if (walk && walk.length && walk.includes(cur)) {
        const k = Math.max(0, Math.min(walk.length - 1, walk.indexOf(cur) + delta));
        if (walk[k] === cur) return;
        const opt = Array.from(pick.options).find(o => parseInt(o.value, 10) === walk[k]);
        if (opt) { pick.value = opt.value; if (pick._cbx) pick._cbx.sync(); }
        ReportsPage.setParam('class_id', walk[k]);
        return;
    }
    const i = Math.max(0, Math.min(pick.options.length - 1, pick.selectedIndex + delta));
    if (i === pick.selectedIndex) return;
    pick.selectedIndex = i;
    if (pick._cbx) pick._cbx.sync();
    ReportsPage.setParam('class_id', parseInt(pick.value, 10));
};

// Back to P&L by Class / the General Ledger, on the dates each was opened
// with (#213, #224): now ReportsPage._backButton, through the view's
// address and the browser's history (R7). Kept by name for callers.
ReportsPage._backToByClass = function (startDate, endDate) {
    return ReportsPage._backButton('profit-loss-by-class', { start_date: startDate, end_date: endDate });
};
ReportsPage._backToGeneralLedger = function (startDate, endDate) {
    return ReportsPage._backButton('general-ledger', { start_date: startDate, end_date: endDate });
};

// Fixed assets: register totals per type for GL reconciliation.
ReportsPage.fixedAssetReconciliation = async function () {
    ReportsPage.setAddress('fixed-asset-reconciliation', {});
    const data = await API.get('/fixed-assets/reports/reconciliation');
    const rows = data.types.map(t => `<tr>
        <td>${escapeHtml(t.asset_type)}</td>
        <td class="amount">${t.asset_count}</td>
        <td class="amount">${formatCurrency(t.cost)}</td>
        <td class="amount">${formatCurrency(t.accumulated_depreciation)}</td>
        <td class="amount">${formatCurrency(t.book_value)}</td>
    </tr>`).join('');
    const gl = data.gl_reconciliation || {};
    const glRows = (gl.accounts || []).map(a => {
        const vColor = Math.abs(a.variance || 0) < 0.005 ? 'var(--text-success)' : 'var(--text-warning)';
        return `<tr>
            <td>${escapeHtml(a.kind)}</td>
            <td>${escapeHtml(a.account_label || a.account_name || '')}</td>
            <td class="amount">${formatCurrency(a.register_amount)}</td>
            <td class="amount">${formatCurrency(a.gl_balance)}</td>
            <td class="amount" style="color:${vColor};font-weight:600;">${formatCurrency(a.variance)}</td>
        </tr>`;
    }).join('');
    const glHtml = gl.accounts && gl.accounts.length ? `
        <h3 style="margin:16px 0 8px;font-size:14px;">The register against its ledger accounts</h3>
        <div class="table-container"><table>
            <thead><tr><th scope="col">Kind</th><th scope="col">Account</th><th scope="col" class="amount">Register</th><th scope="col" class="amount">Ledger</th><th scope="col" class="amount">Difference</th></tr></thead>
            <tbody>${glRows}</tbody>
            <tfoot><tr style="font-weight:700; background:var(--gray-50);">
                <td colspan="2">Net book value</td>
                <td class="amount">${formatCurrency(data.total_book_value)}</td>
                <td class="amount">${formatCurrency(gl.gl_total_book_value)}</td>
                <td class="amount">${formatCurrency(gl.nbv_variance)}</td>
            </tr></tfoot>
        </table></div>
        <div style="font-size:11px; color:var(--gray-500); margin-top:6px;">
            Depreciation in the register runs through <strong>${escapeHtml(gl.register_last_depreciation_date || '—')}</strong>. A difference is the ledger less the register: an asset whose purchase is not posted, a journal entry made by hand, or depreciation not yet run.
        </div>` : '';
    openModal('Fixed Asset Reconciliation', `
        <div class="report-hint-row" style="margin-bottom:6px;">${hint(`Compare against the mapped fixed-asset and accumulated-depreciation
            GL accounts — differences mean unposted acquisitions or manual GL edits.`, 'Fixed Asset Reconciliation')}</div>
        <div class="table-container"><table>
            <thead><tr><th scope="col">Asset Type</th><th scope="col" class="amount">Assets</th><th scope="col" class="amount">Cost</th>
            <th scope="col" class="amount">Accum. Depr.</th><th scope="col" class="amount">Book Value</th></tr></thead>
            <tbody>${rows.length ? rows : '<tr><td colspan="5">No registered assets</td></tr>'}</tbody>
            <tfoot><tr style="font-weight:700; background:var(--gray-50);">
                <td>Total</td><td></td>
                <td class="amount">${formatCurrency(data.total_cost)}</td>
                <td class="amount">${formatCurrency(data.total_accumulated)}</td>
                <td class="amount">${formatCurrency(data.total_book_value)}</td>
            </tr></tfoot>
        </table></div>
        ${glHtml}
        <div class="form-actions">${ReportsPage._fillButton(ReportsPage._fills())}
            <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`, { wide: true, fill: ReportsPage._fills() });
};

// Reconciliation Reports (#395): every completed bank reconciliation, by
// account and statement date, each to its on-screen report (Banking's) or
// its PDF. Nothing is made here: a list over GET /banking/reconciliations.
ReportsPage.reconciliationReports = async function () {
    ReportsPage.setAddress('reconciliation-reports', {});
    const rows = await API.get('/banking/reconciliations?status=completed');
    rows.sort((a, b) => (a.account_name || '').localeCompare(b.account_name || '')
        || String(b.statement_date).localeCompare(String(a.statement_date)));
    const body = rows.length ? `<div class="table-container"><table>
        <thead><tr><th scope="col">Account</th><th scope="col">Statement date</th>
            <th scope="col" class="amount">Statement balance</th><th scope="col" class="amount">Cleared</th>
            <th scope="col">Completed</th><th scope="col" class="actions">Actions</th></tr></thead>
        <tbody>${rows.map(r => `<tr>
            <td>${escapeHtml(r.account_name || '')}</td>
            <td>${formatDate(r.statement_date)}</td>
            <td class="amount">${formatCurrency(r.statement_balance)}</td>
            <td class="amount">${r.cleared_total === null ? '' : formatCurrency(r.cleared_total)}</td>
            <td>${r.completed_at ? formatDate(r.completed_at) : ''}</td>
            <td class="actions" style="white-space:nowrap;">
                <button type="button" class="btn btn-sm btn-secondary" data-row-key="reconciliation:${r.id}" onclick="ReportsPage.openReconciliation(${r.id}, this)">View</button>
                <button type="button" class="btn btn-sm btn-secondary" onclick="window.open('/api/banking/reconciliations/${r.id}/print', '_blank')">Print</button>
                <button type="button" class="btn btn-sm btn-secondary" onclick="window.open('/api/banking/reconciliations/${r.id}/pdf', '_blank')">Save PDF</button>
            </td>
        </tr>`).join('')}</tbody></table></div>`
        : '<p>No completed reconciliations yet. Finish one from Bank Accounts → the account → Reconcile and it is listed here.</p>';
    openModal('Reconciliation Reports', `${body}
        <div class="form-actions">${ReportsPage._fillButton(ReportsPage._fills())}
            <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`, { fill: ReportsPage._fills() });
};

// One reconciliation's report, from the list above: a view with an address
// of its own (#/reports/reconciliation-report?id=4), opened through the
// router as a row's hop to a customer's page is (ReportsPage.openCustomer).
// It was a plain dialog drawn over the list, with no address: the toolbar's
// Back did nothing over it, though it was a report being read and not a
// form being filled in (#1790). Now Back returns to the list and puts focus
// on the row's View, and the report can be reloaded or bookmarked.
ReportsPage.openReconciliation = function (id, from) {
    ReportsPage._leaveFrom(from);
    App.navigate(ReportsPage.viewUrl('reconciliation-report', { id }));
};
ReportsPage.reconciliationReport = async function (p) {
    const id = /^[1-9]\d*$/.test(String((p || {}).id ?? '')) ? parseInt(p.id, 10) : null;
    if (!id) {
        toast('Choose a reconciliation from Reconciliation Reports', 'error');
        return;
    }
    await BankingPage.showReconReport(id, { view: true });
};

// Financial statements pack — one PDF with P&L, Balance Sheet, Trial Balance,
// and the accountant's choices (#1446): cash flows, trial balance, a cover,
// an accountant's report, a page legend and basis wording, kept per company.
ReportsPage.financialStatementsPdf = async function (prefill) {
    const s = await API.get('/settings').catch(() => App.settings || {});
    ReportsPage._pack = ReportsPage._packFromSettings(s || {});
    await ReportsPage.openPeriodModal("Financial Statements Pack", ReportsPage.defaultPeriod(), async (_period, range) => {
        ReportsPage._pack.range = range;
        // Nothing opens here: the dates above and the choices below come
        // first, and Save PDF or Print, a click of its own, makes the file
        // as they stand. (It used to open the PDF as the dialog drew, and
        // again at every change of dates, before a choice could be made.)
        // A browser opens a tab; the desktop app saves the PDF, opens it in
        // a window of its own and says where it saved it (F24).
        // Print (#683) beside Save PDF: the pack as a page to print.
        return `<div style="text-align:right; margin-bottom:6px;">
                <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.packOpen('print')">Print</button>
                <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.packOpen('pdf')">Save PDF</button>
                ${ReportsPage._canSaveAs() ? `<button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.packOpen('save-as')">Save As&hellip;</button>` : ''}
            </div>
            <div style="font-size:12px;" id="pack-opened">Pick the dates above and the pages below,
            then press Save PDF or Print. The pack is for ${escapeHtml(range.start)} — ${escapeHtml(range.end)},
            the ${T('Balance Sheet')} as of ${escapeHtml(range.end)}. Paper size follows
            Settings → Company → Reports → PDF Paper Size.</div>
            ${ReportsPage.packOptionsHtml()}`;
    }, "Dates", false, { view: 'financial-statements', prefill, fileOnly: true });
};

// The standard page legends, by the accountant's report chosen.
ReportsPage.PACK_LEGENDS = {
    none: '',
    preparation: 'No assurance is provided on these financial statements.',
    compilation: "See accountant's compilation report.",
};

// The pack's choices as the company saved them (statements_pack_* settings).
ReportsPage._packFromSettings = function (s) {
    const yes = (k, dflt) => String(s[k] ?? dflt) === 'true';
    return {
        cashBasis: s.report_basis === 'cash',
        cash_flows: yes('statements_pack_cash_flows', 'false'),
        trial_balance: yes('statements_pack_trial_balance', 'true'),
        cover: yes('statements_pack_cover', 'false'),
        report: ['preparation', 'compilation'].includes(s.statements_pack_report) ? s.statements_pack_report : 'none',
        legend: s.statements_pack_legend || '',
        basis_wording: s.statements_pack_basis_wording || '',
        report_text: s.statements_pack_report_text || '',
        firm_name: s.statements_pack_firm_name || '',
        firm_location: s.statements_pack_firm_location || '',
        signature: s.statements_pack_signature || '',
        report_date: s.statements_pack_report_date || '',
        omit_disclosures: yes('statements_pack_omit_disclosures', 'false'),
        other_basis: yes('statements_pack_other_basis', 'false'),
        not_independent: yes('statements_pack_not_independent', 'false'),
        // #1459
        compare: ['prior_period', 'prior_year'].includes(s.statements_pack_compare) ? s.statements_pack_compare : 'none',
        changes_in_equity: yes('statements_pack_changes_in_equity', 'false'),
        balance_sheet_first: yes('statements_pack_balance_sheet_first', 'false'),
        notes: s.statements_pack_notes || '',
        range: null,
    };
};

// The pack's address for the choices shown: the dates and every choice,
// so Print and Save PDF print what the panel says (a sign-in that may not
// save them still prints them). The report's text is the saved one.
ReportsPage.packQuery = function () {
    const p = ReportsPage._pack;
    const q = new URLSearchParams({
        start_date: p.range.start,
        end_date: p.range.end,
        cash_flows: String(p.cash_flows && !p.cashBasis),
        trial_balance: String(p.trial_balance),
        cover: String(p.cover),
        accountant_report: p.report,
        legend: p.legend,
        basis_wording: p.basis_wording,
        compare: p.compare,
        changes_in_equity: String(p.changes_in_equity),
        balance_sheet_first: String(p.balance_sheet_first),
    });
    return q.toString();
};

ReportsPage.packOpen = function (how) {
    const qs = ReportsPage.packQuery();
    if (how === 'print') window.open(`/api/reports/financial-statements/print?${qs}`, '_blank');
    else if (how === 'save-as') window.SlowbooksDesktop.saveAs(`/api/reports/financial-statements/pdf?${qs}`);
    else window.open(`/api/reports/financial-statements/pdf?${qs}`, '_blank');
};

// A field of the panel changed: kept in ReportsPage._pack, which outlives
// the panel (a change of dates redraws it).
ReportsPage.packSet = function (el) {
    const p = ReportsPage._pack;
    const key = el.dataset.pack;
    p[key] = el.type === 'checkbox' ? el.checked : el.value;
    if (key === 'report') {
        // the legend follows the report chosen while it is blank or one of
        // the standard lines; a line of the accountant's own stays
        const legend = document.getElementById('pack-legend');
        if (!p.legend || Object.values(ReportsPage.PACK_LEGENDS).includes(p.legend)) {
            p.legend = ReportsPage.PACK_LEGENDS[p.report] || '';
            if (legend) legend.value = p.legend;
        }
        const letter = document.getElementById('pack-letter-fields');
        if (letter) letter.hidden = p.report !== 'compilation';
    }
};

// The panel: the choices, and for a compilation the accountant's report.
ReportsPage.packOptionsHtml = function () {
    const p = ReportsPage._pack;
    const on = (b) => (b ? 'checked' : '');
    const set = 'onchange="ReportsPage.packSet(this)"';
    const typed = 'oninput="ReportsPage.packSet(this)"';
    const box = (id, key, label, extra = '') => `<div class="form-group">
            <label for="${id}" style="display:flex; align-items:center; gap:6px; font-weight:400;">
                <input type="checkbox" id="${id}" data-pack="${key}" ${on(p[key])} ${set} ${extra}> ${label}</label></div>`;
    const field = (id, key, label, attrs = '') => `<div class="form-group">
            <label for="${id}">${label}</label>
            <input type="text" id="${id}" data-pack="${key}" value="${escapeHtml(p[key])}" ${typed} ${attrs}></div>`;
    const cashNote = p.cashBasis
        ? `<p id="pack-cash-flows-note" class="hint" style="margin:0 0 6px;">The Statement of Cash Flows is drawn on the accrual basis, and this company's reports run on the cash basis (Settings → Company → Reports), so the pack leaves it out.</p>`
        : '';
    const compares = [['none', 'Nothing (one column of figures)'], ['prior_period', 'Prior period (the same length just before)'], ['prior_year', 'Prior year (the same dates a year earlier)']];
    const kinds = [['none', 'None'], ['preparation', 'Preparation (no report; the legend says no assurance is provided)'], ['compilation', 'Compilation (a report ahead of the statements)']];
    return `<details id="pack-options" style="margin-top:12px;" ${ReportsPage._packOpen ? 'open' : ''} ontoggle="ReportsPage._packOpen = this.open">
        <summary>Pack choices</summary>
        <fieldset style="border:0; padding:0; margin:10px 0 0;">
            <legend style="font-weight:600;">Pages in the pack</legend>
            ${box('pack-cash-flows', 'cash_flows', 'Statement of Cash Flows', p.cashBasis ? 'disabled aria-describedby="pack-cash-flows-note"' : '')}
            ${cashNote}
            ${box('pack-trial-balance', 'trial_balance', 'Trial Balance')}
            ${box('pack-cover', 'cover', 'Cover page')}
            ${box('pack-changes-in-equity', 'changes_in_equity', escapeHtml(T('Statement of Changes in Equity')), 'aria-describedby="pack-changes-in-equity-hint"')}
            <p id="pack-changes-in-equity-hint" class="hint" style="margin:0 0 6px;">${escapeHtml(T('Equity') === 'Equity'
                ? `Equity at the start of the period, the period's net income, what the owners put in and took out, and equity at the end, which is the ${T('Balance Sheet')}'s total equity. Printed after the ${T('Profit & Loss')}.`
                : `Net assets at the start of the period, the change in net assets, any other change, and net assets at the end, which is the ${T('Balance Sheet')}'s total. Printed after the ${T('Profit & Loss')}.`)}</p>
            ${box('pack-balance-sheet-first', 'balance_sheet_first', `${escapeHtml(T('Balance Sheet'))} first`, 'aria-describedby="pack-balance-sheet-first-hint"')}
            <p id="pack-balance-sheet-first-hint" class="hint" style="margin:0 0 6px;">${escapeHtml(`Compiled statements usually open with the ${T('Balance Sheet')}. Off, the ${T('Profit & Loss')} comes first.`)}</p>
        </fieldset>
        <div class="form-group">
            <label for="pack-compare">Compare with</label>
            <select id="pack-compare" data-pack="compare" aria-describedby="pack-compare-hint" ${set}>
                ${compares.map(([v, words]) => `<option value="${v}" ${p.compare === v ? 'selected' : ''}>${words}</option>`).join('')}
            </select>
            <p id="pack-compare-hint" class="hint" style="margin:4px 0 0;">${escapeHtml(`A column of the earlier period's figures beside each statement, totals included; the ${T('Balance Sheet')} beside the earlier period's end date.`)}</p>
        </div>
        <div class="form-grid">
            ${field('pack-basis-wording', 'basis_wording', 'Basis wording (printed under each title)', 'maxlength="80" placeholder="Modified Cash Basis"')}
            <div class="form-group">
                <label for="pack-report">Accountant&#39;s report</label>
                <select id="pack-report" data-pack="report" ${set}>
                    ${kinds.map(([v, words]) => `<option value="${v}" ${p.report === v ? 'selected' : ''}>${words}</option>`).join('')}
                </select>
            </div>
            ${field('pack-legend', 'legend', 'Page legend (printed at the foot of every statement page)', 'maxlength="200"')}
        </div>
        <div id="pack-letter-fields" ${p.report === 'compilation' ? '' : 'hidden'}>
            <p class="hint" style="margin:8px 0;">The wording of the report is the accountant&#39;s responsibility; SlowBooks Pro prints what is entered.</p>
            <div class="form-grid">
                ${field('pack-firm-name', 'firm_name', 'Firm name', 'maxlength="120" data-admin')}
                ${field('pack-firm-location', 'firm_location', 'City and state', 'maxlength="120" data-admin')}
                ${field('pack-signature', 'signature', 'Signature line', 'maxlength="120" data-admin placeholder="Name, credentials"')}
                <div class="form-group">
                    <label for="pack-report-date">Report date (blank: the day it prints)</label>
                    <input type="date" id="pack-report-date" data-pack="report_date" value="${escapeHtml(p.report_date)}" ${set} data-admin>
                </div>
            </div>
            <div class="form-group">
                <label for="pack-report-text">Report text</label>
                <textarea id="pack-report-text" data-pack="report_text" rows="12" maxlength="8000" aria-describedby="pack-placeholders" ${typed} data-admin>${escapeHtml(p.report_text)}</textarea>
                <p id="pack-placeholders" class="hint" style="margin:4px 0 0;">Filled in when the pack prints: {company} the company's name, {statements} the statements in the pack with their dates, {as_of} the end date, {period} the period, {basis} the basis wording. A blank line starts a new paragraph. The report prints as saved: use Save choices before Print or Save PDF. With no text, the pack prints no report page.</p>
            </div>
            <fieldset style="border:0; padding:0; margin:6px 0;">
                <legend style="font-weight:600;">Paragraphs for the standard wording</legend>
                ${box('pack-omit-disclosures', 'omit_disclosures', 'Management elected to omit substantially all disclosures', 'data-admin')}
                ${box('pack-other-basis', 'other_basis', 'The statements are on a cash or income tax basis', 'data-admin')}
                ${box('pack-not-independent', 'not_independent', 'The accountant is not independent', 'data-admin')}
            </fieldset>
            <button type="button" class="btn btn-sm btn-secondary" onclick="ReportsPage.packStandardWording()" data-admin>Use standard wording</button>
        </div>
        <div class="form-group">
            <label for="pack-notes">Notes to the financial statements</label>
            <textarea id="pack-notes" data-pack="notes" rows="8" maxlength="20000" aria-describedby="pack-notes-hint" ${typed} data-admin>${escapeHtml(p.notes)}</textarea>
            <p id="pack-notes-hint" class="hint" style="margin:4px 0 0;">The accountant's own text, printed as plain text on the last statement page (ahead of the Trial Balance). A blank line starts a new paragraph. The notes print as saved: use Save choices before Print or Save PDF. With no text, the pack prints no notes page.</p>
        </div>
        <div class="form-actions" style="justify-content:flex-start;">
            <button type="button" class="btn btn-primary btn-sm" onclick="ReportsPage.packSave(this)" data-admin>Save choices</button>
            <span class="hint hidden" data-admin-note>Only an administrator saves these choices. Print and Save PDF use the choices shown here, with the report text as saved.</span>
        </div>
    </details>`;
};

// "Use standard wording": the report's text for a compilation, with the
// placeholders the pack fills in, and the optional paragraphs ticked. It
// replaces the text in the box (asked first when there is some); nothing
// is saved until Save choices.
ReportsPage.packStandardWording = async function () {
    const p = ReportsPage._pack;
    const box = document.getElementById('pack-report-text');
    if (box && box.value.trim() && !(await askConfirm("Replace the report's text with the standard wording?"))) return;
    const gaap = 'accounting principles generally accepted in the United States of America';
    const named = (p.basis_wording || 'income tax basis').trim().toLowerCase().replace(/\s+of accounting$/, '');
    const framework = p.other_basis ? `the ${named} of accounting` : gaap;
    const flows = p.cash_flows && !p.cashBasis;
    const parts = [
        'To Management\n{company}',
        'Management is responsible for the accompanying financial statements of {company}, which comprise {statements}, '
            + `in accordance with ${framework}. We have performed a compilation engagement in accordance with Statements on Standards `
            + 'for Accounting and Review Services promulgated by the Accounting and Review Services Committee of the AICPA. '
            + 'We did not audit or review the financial statements nor were we required to perform any procedures to verify '
            + 'the accuracy or completeness of the information provided by management. Accordingly, we do not express an '
            + 'opinion, a conclusion, nor provide any form of assurance on these financial statements.',
    ];
    if (p.other_basis) {
        parts.push(`The financial statements are prepared in accordance with ${framework}, which is a basis of accounting other than ${gaap}.`);
    }
    if (p.omit_disclosures) {
        const what = flows ? 'the disclosures' : 'the disclosures and the statement of cash flows';
        parts.push(`Management has elected to omit substantially all of ${what} ordinarily included in financial statements prepared in accordance with ${framework}. `
            + `If the omitted ${what.replace(/^the /, '')} were included in the financial statements, they might influence the user's conclusions about `
            + "the company's financial position, results of operations, and cash flows. Accordingly, the financial statements are not designed for "
            + 'those who are not informed about such matters.');
    }
    if (p.not_independent) parts.push('We are not independent with respect to {company}.');
    p.report_text = parts.join('\n\n');
    if (box) { box.value = p.report_text; box.focus(); }
};

// Save choices: the panel's choices and report as the company's settings
// (PUT /settings, an administrator's), so the pack opens with them next time.
ReportsPage.packSave = async function (button) {
    const p = ReportsPage._pack;
    const str = (b) => (b ? 'true' : 'false');
    if (button) button.disabled = true;
    try {
        await API.put('/settings', {
            statements_pack_cash_flows: str(p.cash_flows),
            statements_pack_trial_balance: str(p.trial_balance),
            statements_pack_cover: str(p.cover),
            statements_pack_report: p.report,
            statements_pack_legend: p.legend,
            statements_pack_basis_wording: p.basis_wording,
            statements_pack_report_text: p.report_text,
            statements_pack_firm_name: p.firm_name,
            statements_pack_firm_location: p.firm_location,
            statements_pack_signature: p.signature,
            statements_pack_report_date: p.report_date,
            statements_pack_omit_disclosures: str(p.omit_disclosures),
            statements_pack_other_basis: str(p.other_basis),
            statements_pack_not_independent: str(p.not_independent),
            statements_pack_compare: p.compare,
            statements_pack_changes_in_equity: str(p.changes_in_equity),
            statements_pack_balance_sheet_first: str(p.balance_sheet_first),
            statements_pack_notes: p.notes,
        });
        toast('Pack choices saved for this company');
    } catch (err) {
        toast(err.message, 'error');
    } finally {
        if (button) button.disabled = false;
    }
};

// With customer_id (from the customer's page, #238) the API keeps that
// customer's jobs only: the report says so, its total is labelled as that
// customer's, and "all jobs" drops the filter in place (address replaced).
ReportsPage.jobProfitability = async function (prefill) {
    const basisOpts = ReportsPage._basisOpts(prefill);
    const params = { customer_id: parseInt((prefill || {}).customer_id, 10) || null, ...basisOpts.params };
    await ReportsPage.openPeriodModal(T("Job Profitability"), ReportsPage.defaultPeriod(), async (_period, range) => {
        const filter = (params.customer_id ? `&customer_id=${params.customer_id}` : '') + ReportsPage._basisQs(params);
        const [data, customer] = await Promise.all([
            API.get(`/reports/job-profitability?start_date=${range.start}&end_date=${range.end}${filter}`),
            params.customer_id ? API.get(`/customers/${params.customer_id}`).catch(() => null) : null,
        ]);
        const who = customer ? customer.name : (params.customer_id ? `${T('customer')} #${params.customer_id}` : '');
        const filtered = params.customer_id
            ? `<div class="hint" style="margin-bottom:8px;" data-filtered="customer">
                ${escapeHtml(T('Jobs'))} of <strong>${escapeHtml(who)}</strong> only — the totals below are this ${escapeHtml(T('customer'))}'s, not the company's.
                <a href="javascript:void(0)" onclick="ReportsPage.setParam('customer_id', null)">Show all ${escapeHtml(T('jobs'))}</a>
              </div>`
            : '';
        const pct = v => v === null || v === undefined ? '—' : `${v.toFixed(1)}%`;
        // A job's row opens the job's page on the report's dates, with the way
        // back (its own address, so Back returns here); the customer's name
        // opens the customer's page without taking the row's click (R9).
        // "No job" is no document: its row opens P&L by Job on its column,
        // the accounts behind the untagged activity (#245).
        const dates = { period: _period, start_date: data.start_date, end_date: data.end_date };
        // The row left is the one clicked: the job's link passes itself, the
        // row its job's link (the customer's is the row's other link), so
        // Back puts focus there after a mouse click too (W-7 review).
        const jobCall = (j, from) => j.job_id
            ? `ReportsPage._leaveFrom(${from});App.navigate(${JSON.stringify(`#/jobs/${j.job_id}?start_date=${data.start_date}&end_date=${data.end_date}&from=job-profitability`)})`
            : `ReportsPage._leaveFrom(${from});App.navigate(${JSON.stringify(ReportsPage.viewUrl('profit-loss-by-job', { ...dates, job_ids: '0' }))})`;
        const customerCell = (j) => j.customer_id
            ? ReportsPage._rowLink(`event.stopPropagation(); ReportsPage.openCustomer(${j.customer_id}, this)`, j.customer_name || '', `customer:${j.customer_id}`)
            : escapeHtml(j.customer_name || '');
        const rows = data.jobs.map(j => `<tr style="cursor:pointer" onclick="${escapeHtml(jobCall(j, "this.querySelector('[data-row-key^=job]')"))}">
            <td>${customerCell(j)}</td>
            <td>${ReportsPage._rowLink(`event.stopPropagation(); ${jobCall(j, 'this')}`, j.job_name, `job:${j.job_id || 0}`)}</td>
            <td class="amount">${j.contract_amount !== null && j.contract_amount !== undefined ? formatCurrency(j.contract_amount) : ''}</td>
            <td class="amount">${formatCurrency(j.income)}</td>
            <td class="amount">${formatCurrency(j.total_costs)}</td>
            <td class="amount" style="font-weight:700;">${formatCurrency(j.net_income)}</td>
            <td class="amount">${pct(j.margin_pct)}</td>
            <td class="amount">${j.unbilled === null || j.unbilled === undefined ? '' : formatCurrency(j.unbilled)}</td>
        </tr>`).join('');
        const exportQs = `start_date=${data.start_date}&end_date=${data.end_date}${filter}`;
        return `${ReportsPage._exportButtons('job-profitability', exportQs)}${filtered}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                ${escapeHtml(data.start_date)} — ${escapeHtml(data.end_date)}${ReportsPage._basisWords(data)}${params.customer_id ? '' : ` · ${Terms.text('"No job" holds untagged activity')} <em>and</em> ${Terms.text('the applied-cost credits behind Job Cost Entries (labor, equipment, overhead applied to jobs), so its costs can be negative and the totals still match the P&L')}`}
            </div>${ReportsPage._basisNote(data)}
            <div class="hint" id="jp-unbilled-help" style="margin-bottom:8px;">${escapeHtml(Terms.text(`Unbilled: the costs marked billable to a job and not yet billed as of ${data.end_date}, the same figures as Unbilled Job Costs on that date. It counts a cost dated before ${data.start_date} that is still waiting, so a job can show here for that alone.`))}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">${T('Customer')}</th><th scope="col">${T('Job')}</th><th scope="col" class="amount">Contract</th><th scope="col" class="amount">${T('Income')}</th>
                <th scope="col" class="amount">Costs</th><th scope="col" class="amount">Net</th><th scope="col" class="amount">Margin</th><th scope="col" class="amount" aria-describedby="jp-unbilled-help">Unbilled</th></tr></thead>
                <tbody>${rows.length ? rows : '<tr><td colspan="8">No activity in this period</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);">
                    <td colspan="3">${params.customer_id ? `Total — ${escapeHtml(who)}` : 'Total'}</td>
                    <td class="amount">${formatCurrency(data.total_income)}</td>
                    <td class="amount">${formatCurrency(data.total_costs)}</td>
                    <td class="amount">${formatCurrency(data.total_net_income)}</td>
                    <td></td>
                    <td class="amount">${formatCurrency(data.total_unbilled || 0)}</td>
                </tr></tfoot>
            </table></div>`;
    // No row is spotlighted: with customer_id the server already filters
    // the rows to the customer's jobs, and the first of several would be
    // "current" for no reason (R8 review).
    }, "Dates", false, { view: 'job-profitability', params, prefill, spotlight: false, toolbar: basisOpts.toolbar });
};

ReportsPage.jobBudgetVsActual = async function (prefill) {
    await ReportsPage.openPeriodModal(T("Job Budget vs Actual"), ReportsPage.defaultPeriod(), async (_period, range) => {
        const data = await API.get(`/jobs/budget-vs-actual?start_date=${range.start}&end_date=${range.end}`);
        const pct = v => v === null || v === undefined ? '—' : `${v.toFixed(1)}%`;
        const t = { revised: 0, committed: 0, actual: 0, projected: 0, variance: 0, act_revenue: 0 };
        const rows = data.map(j => {
            for (const k of Object.keys(t)) t[k] += j[k] || 0;
            return `<tr style="cursor:pointer" onclick="App.navigate('#/jobs/${j.job_id}')">
            <td>${escapeHtml(j.customer_name || '')}</td>
            <td>${escapeHtml(j.job_name)}</td>
            <td class="amount">${formatCurrency(j.revised)}</td>
            <td class="amount">${formatCurrency(j.committed)}</td>
            <td class="amount">${formatCurrency(j.actual)}</td>
            <td class="amount">${formatCurrency(j.projected)}</td>
            <td class="amount" style="font-weight:700;color:${j.revised && j.variance < 0 ? 'var(--text-danger)' : 'inherit'}">${formatCurrency(j.variance)}</td>
            <td class="amount">${pct(j.pct_used)}</td>
            <td class="amount">${formatCurrency(j.act_revenue)}</td>
        </tr>`; }).join('');
        return `${ReportsPage._exportButtons('job-budget-vs-actual', `start_date=${range.start}&end_date=${range.end}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                Actuals for ${escapeHtml(range.start)} — ${escapeHtml(range.end)}; ${Terms.text('budgets and committed cost are job-to-date.')}
                ${hint(Terms.text('Click a job to drill down.'), T('Job Budget vs Actual'))}
            </div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">${T('Customer')}</th><th scope="col">${T('Job')}</th><th scope="col" class="amount">Budget</th><th scope="col" class="amount">Committed</th>
                <th scope="col" class="amount">Actual</th><th scope="col" class="amount">Projected</th><th scope="col" class="amount">Variance</th><th scope="col" class="amount">% Used</th><th scope="col" class="amount">Revenue</th></tr></thead>
                <tbody>${rows.length ? rows : `<tr><td colspan="9">${Terms.text('No jobs')}</td></tr>`}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);">
                    <td colspan="2">Total</td>
                    <td class="amount">${formatCurrency(t.revised)}</td><td class="amount">${formatCurrency(t.committed)}</td>
                    <td class="amount">${formatCurrency(t.actual)}</td><td class="amount">${formatCurrency(t.projected)}</td>
                    <td class="amount">${formatCurrency(t.variance)}</td><td></td><td class="amount">${formatCurrency(t.act_revenue)}</td>
                </tr></tfoot>
            </table></div>`;
    }, "Dates", false, { view: 'job-budget-vs-actual', prefill });
};

// ---------------------------------------------------------------------------
// Construction job reports (#556) — the WIP schedule with over/under billing,
// cost-to-complete, the change-order log, the buyout report and job cost by
// vendor. Each is a plain grid with a totals row, rows that open the job, and
// Save PDF / Save CSV on the shared renderer. Cards show in construction mode
// only.
// ---------------------------------------------------------------------------
ReportsPage._money = (v) => (v === null || v === undefined) ? '' : formatCurrency(v);
ReportsPage._pctCell = (v) => (v === null || v === undefined) ? '' : `${v.toFixed(1)}%`;
ReportsPage._jobRowOpen = (id) => id ? `style="cursor:pointer" onclick="App.navigate('#/jobs/${id}')"` : '';

ReportsPage.wipSchedule = async function (prefill) {
    await ReportsPage.openPeriodModal('WIP Schedule', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/wip-schedule?as_of=${params.as_of_date}`);
        const m = ReportsPage._money, pct = ReportsPage._pctCell;
        // billed_basis: "apps" when billing comes from approved pay
        // applications, "posted" when it falls back to posted revenue.
        const basis = (b) => b === 'pay_applications' ? 'apps' : (b === 'posted_revenue' ? 'posted' : '');
        const rows = data.rows.map(r => `<tr ${ReportsPage._jobRowOpen(r.job_id)}>
            <td>${escapeHtml(r.customer_name || '')}</td>
            <td>${escapeHtml(r.job_name)}</td>
            <td class="amount">${m(r.revised_contract)}</td>
            <td class="amount">${m(r.estimated_total_cost)}</td>
            <td class="amount">${m(r.estimated_gross_profit)}</td>
            <td class="amount">${pct(r.margin_pct)}</td>
            <td class="amount">${m(r.cost_to_date)}</td>
            <td class="amount">${pct(r.percent_complete)}</td>
            <td class="amount">${m(r.earned_revenue)}</td>
            <td class="amount">${m(r.gross_profit_to_date)}</td>
            <td class="amount">${m(r.billed_to_date)}</td>
            <td style="font-size:10px; color:var(--gray-500);">${escapeHtml(basis(r.billed_basis))}</td>
            <td class="amount">${m(r.over_billing)}</td>
            <td class="amount">${m(r.under_billing)}</td>
            <td class="amount">${m(r.retainage_outstanding)}</td>
            <td class="amount">${m(r.backlog)}</td>
            <td class="amount">${m(r.cost_to_complete)}</td>
            <td class="amount">${m(r.projected_loss)}</td>
            <td class="amount">${m(r.loss_provision)}</td>
        </tr>`).join('');
        const t = data.totals;
        // The adjusting entry with amounts: each job's lines, then the net
        // entry, accounts by number and name. Post books it (accountant or
        // administrator) with its reversal the next day.
        const entry = data.adjusting_entry;
        const acct = (ln) => ln.account_number ? `${ln.account_number} ${ln.account}` : ln.account;
        const lineRows = (lines, label, bold) => lines.map((ln, i) => `<tr style="${bold ? 'font-weight:600;' : ''}">
            <td>${i === 0 ? escapeHtml(label) : ''}</td><td>${escapeHtml(acct(ln))}</td>
            <td class="amount">${ln.debit ? m(ln.debit) : ''}</td><td class="amount">${ln.credit ? m(ln.credit) : ''}</td></tr>`).join('');
        const entryBody = entry.jobs.map(j => lineRows(j.lines, j.job_name, false)).join('')
            + lineRows(entry.lines, 'Net entry', true);
        const posted = entry.posted_entry;
        const mayPost = App.role === 'admin' || App.role === 'accountant';
        const asOf = escapeHtml(data.as_of);
        // Posted, the lines below are the posted entry's; when the schedule
        // no longer reads the same, say so beside Void with both figures.
        const c = entry.computed && entry.computed.totals;
        const differsHtml = posted && entry.posted_differs && c
            ? `<div class="report-warning" data-posted-differs style="font-size:12px; margin:4px 0; color:var(--text-danger);">The schedule no longer matches this posted entry: it now reads over-billings ${m(c.over_billing)}, under-billings ${m(c.under_billing)}, loss provision ${m(c.loss_provision)} (posted ${m(entry.totals.over_billing)}, ${m(entry.totals.under_billing)}, ${m(entry.totals.loss_provision)}). Void the posted entry and post again to book the schedule's figures.</div>`
            : '';
        const postHtml = posted
            ? `<div style="font-size:12px; margin:8px 0;">Posted as journal entry ${posted.transaction_id} on ${escapeHtml(posted.date)}${posted.posted_by ? ` by ${escapeHtml(posted.posted_by)}` : ''}, reversed ${escapeHtml(posted.reversal_date || '')}. The lines below are what was posted.
                ${mayPost ? `<button type="button" class="btn btn-sm btn-danger" data-write data-accountant-ok data-destructive onclick="ReportsPage._voidWip('${asOf}')">Void posted entry</button>` : ''}${differsHtml}</div>`
            : (mayPost && entry.lines.length ? `<div style="margin:8px 0;"><button type="button" class="btn btn-sm btn-primary" data-write data-accountant-ok onclick="ReportsPage._postWip('${asOf}')">Post adjusting entry</button>
                <span style="font-size:11px; color:var(--gray-500);">Posts an adjusting journal dated ${asOf}, reversed the next day.</span></div>` : '');
        const entryHtml = entry.lines.length || posted ? `
            <h4 style="margin:16px 0 4px;">Adjusting entry as of ${escapeHtml(entry.as_of)}</h4>
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                Under-billings ${m(entry.totals.under_billing)}, over-billings ${m(entry.totals.over_billing)}, net ${m(entry.totals.net_under_over)}, loss provision ${m(entry.totals.loss_provision)}.
                These are the balances to carry as of this date. Posted, the entry reverses the next day, so each month's entry stands alone.
            </div>${postHtml}
            <div class="table-container"><table>
                <thead><tr><th scope="col">${T('Job')}</th><th scope="col">Account</th><th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th></tr></thead>
                <tbody>${entryBody}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td></td><td>Total</td><td class="amount">${m(entry.total_debits)}</td><td class="amount">${m(entry.total_credits)}</td></tr></tfoot>
            </table></div>` : '<div style="font-size:11px; color:var(--gray-500); margin-top:12px;">No WIP adjustment to book as of this date.</div>';
        // Warnings (jobs left out, budgets that never burn down, finished
        // jobs still showing cost to come, forecast dating) sit under the table.
        const warningsHtml = (data.warnings || []).filter(w => w !== entry.posted_warning).map(w => `<p class="report-warning" style="margin:8px 0 0; font-size:12px; color:var(--gray-600);">${escapeHtml(w)}</p>`).join('');
        return `${ReportsPage._exportButtons('wip-schedule', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">
                As of ${escapeHtml(data.as_of)} · cost-to-cost
                ${hint('(percent complete = cost ÷ estimated cost). Estimated cost is actual plus the cost-to-complete forecast. A projected loss is booked in full. Billings over earned are a liability; under earned are an asset. GP to date is earned less cost; backlog is the revised contract less earned. Basis shows whether billing is from approved pay applications or posted revenue.', 'WIP Schedule')}
            </div>
            <div class="table-container table-container--sticky"><table>
                <thead><tr><th scope="col">${T('Customer')}</th><th scope="col">${T('Job')}</th>
                <th scope="col" class="amount">Revised</th><th scope="col" class="amount">Est. cost</th><th scope="col" class="amount">Est. GP</th><th scope="col" class="amount">Margin</th><th scope="col" class="amount">Cost to date</th>
                <th scope="col" class="amount">% complete</th><th scope="col" class="amount">Earned</th><th scope="col" class="amount">GP to date</th><th scope="col" class="amount">Billed</th><th scope="col">Basis</th>
                <th scope="col" class="amount">Over billed</th><th scope="col" class="amount">Under billed</th><th scope="col" class="amount">Retainage</th><th scope="col" class="amount">Backlog</th><th scope="col" class="amount">To complete</th>
                <th scope="col" class="amount">Proj. loss</th><th scope="col" class="amount">Loss provision</th></tr></thead>
                <tbody>${rows || '<tr><td colspan="19">No jobs</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);">
                    <td colspan="2">Total</td>
                    <td class="amount">${m(t.revised_contract)}</td><td class="amount">${m(t.estimated_total_cost)}</td><td class="amount">${m(t.estimated_gross_profit)}</td><td class="amount">${pct(t.margin_pct)}</td><td class="amount">${m(t.cost_to_date)}</td>
                    <td></td><td class="amount">${m(t.earned_revenue)}</td><td class="amount">${m(t.gross_profit_to_date)}</td><td class="amount">${m(t.billed_to_date)}</td><td></td>
                    <td class="amount">${m(t.over_billing)}</td><td class="amount">${m(t.under_billing)}</td><td class="amount">${m(t.retainage_outstanding)}</td><td class="amount">${m(t.backlog)}</td><td class="amount">${m(t.cost_to_complete)}</td>
                    <td class="amount">${m(t.projected_loss)}</td><td class="amount">${m(t.loss_provision)}</td>
                </tr></tfoot>
            </table></div>${warningsHtml}${entryHtml}`;
    }, "As Of", true, { view: 'wip-schedule', prefill, spotlight: false, wide: true });
};

// Post the WIP adjusting entry for the date (and its next-day reversal), or
// void what was posted so the date can be posted again; the report redraws.
ReportsPage._postWip = async function (asOf) {
    if (!(await askConfirm(`Post the WIP adjusting entry as of ${asOf}? It is reversed on the next day.`))) return;
    try {
        await API.post(`/reports/wip-schedule/post?as_of=${encodeURIComponent(asOf)}`);
        toast('WIP adjusting entry posted', 'success');
        ReportsPage.refresh();
    } catch (err) { toast(err.message, 'error'); }
};

ReportsPage._voidWip = async function (asOf) {
    if (!(await askConfirm(`Void the WIP adjusting entry posted as of ${asOf} and its reversal?`, { danger: true }))) return;
    try {
        await API.post(`/reports/wip-schedule/void?as_of=${encodeURIComponent(asOf)}`);
        toast('WIP adjusting entry voided', 'success');
        ReportsPage.refresh();
    } catch (err) { toast(err.message, 'error'); }
};

ReportsPage.costToComplete = async function (prefill) {
    await ReportsPage.openPeriodModal('Cost to Complete', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/cost-to-complete?as_of=${params.as_of_date}`);
        const m = ReportsPage._money, pct = ReportsPage._pctCell;
        const figRow = (label, f, depth, style) => `<tr style="${style || ''}">
            <td style="padding-left:${6 + 14 * depth}px">${escapeHtml(label)}</td>
            <td class="amount">${m(f.budget_revised)}</td><td class="amount">${m(f.committed)}</td><td class="amount">${m(f.actual)}</td>
            <td class="amount">${m(f.cost_to_complete)}</td><td class="amount">${m(f.projected_final)}</td><td class="amount">${m(f.variance)}</td>
            <td class="amount">${pct(f.pct_complete)}</td></tr>`;
        const walk = (node, depth) => figRow(node.label, node.figures, depth) + (node.children || []).map(c => walk(c, depth + 1)).join('');
        const body = data.jobs.map(job => {
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;"><td colspan="8">${escapeHtml(job.job_name)}</td></tr>`;
            const tree = job.tree.map(n => walk(n, 1)).join('');
            const uncoded = job.uncoded ? figRow('Uncoded', job.uncoded, 1) : '';
            const total = figRow(`Total ${job.job_name}`, job.totals, 0, 'font-weight:600;');
            return head + tree + uncoded + total;
        }).join('');
        return `${ReportsPage._exportButtons('cost-to-complete', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)}. ${hint('Cost to complete is the remaining budget plus open commitments; projected final is actual + cost to complete.', 'Cost to Complete')}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Cost code</th><th scope="col" class="amount">Budget</th><th scope="col" class="amount">Committed</th>
                <th scope="col" class="amount">Actual</th><th scope="col" class="amount">To complete</th><th scope="col" class="amount">Projected final</th>
                <th scope="col" class="amount">Variance</th><th scope="col" class="amount">% complete</th></tr></thead>
                <tbody>${body || '<tr><td colspan="8">No jobs</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);">
                    <td>Grand total</td><td class="amount">${m(data.totals.budget_revised)}</td><td class="amount">${m(data.totals.committed)}</td>
                    <td class="amount">${m(data.totals.actual)}</td><td class="amount">${m(data.totals.cost_to_complete)}</td><td class="amount">${m(data.totals.projected_final)}</td>
                    <td class="amount">${m(data.totals.variance)}</td><td></td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'cost-to-complete', prefill, spotlight: false });
};

ReportsPage.changeOrderLog = async function (prefill) {
    await ReportsPage.openPeriodModal('Change Order Log', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/change-order-log?as_of=${params.as_of_date}`);
        const m = ReportsPage._money;
        const body = data.jobs.map(job => {
            const c = job.contract;
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;">
                <td colspan="6">${escapeHtml(job.job_name)}</td>
                <td class="amount" colspan="2">contract ${m(c.original)} + ${m(c.approved_changes)} = ${m(c.revised)}</td></tr>`;
            const cos = job.rows.map(r => `<tr>
                <td>${escapeHtml(r.number)}</td><td>${escapeHtml(r.kind)}</td><td>${escapeHtml(r.status)}</td>
                <td>${escapeHtml(r.title || '')}</td><td>${escapeHtml(r.funding || '')}</td>
                <td class="amount">${m(r.cost)}</td><td class="amount">${m(r.sell)}</td><td class="amount">${m(r.running_approved)}</td></tr>`).join('');
            return head + (cos || '<tr><td colspan="8" style="color:var(--gray-400);">No change orders</td></tr>');
        }).join('');
        const counts = Object.entries(data.totals.counts).map(([k, v]) => `${k}: ${v}`).join(', ') || 'none';
        return `${ReportsPage._exportButtons('change-order-log', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)} · pending total ${m(data.totals.pending_total)} · ${escapeHtml(counts)}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Number</th><th scope="col">Kind</th><th scope="col">Status</th><th scope="col">Title</th>
                <th scope="col">Funding</th><th scope="col" class="amount">Cost</th><th scope="col" class="amount">Sell</th><th scope="col" class="amount">Approved to date</th></tr></thead>
                <tbody>${body || '<tr><td colspan="8">No jobs</td></tr>'}</tbody>
            </table></div>`;
    }, "As Of", true, { view: 'change-order-log', prefill, spotlight: false });
};

// Pending Change Order Log (#1570): the potential and owner change orders
// priced but not yet approved (or, by the Status picker, rejected, withdrawn,
// promoted, any), per job, with each job's pending total and the contract if
// all were approved. Pending items post nothing.
ReportsPage._PCO_LOG_STATUSES = [
    ['open', 'Open (draft or pending)'], ['pending', 'Pending'], ['draft', 'Draft'],
    ['promoted', 'Promoted'], ['approved', 'Approved'], ['rejected', 'Rejected'],
    ['withdrawn', 'Withdrawn'], ['void', 'Void'], ['all', 'All'],
];
ReportsPage.pendingChangeOrderLog = async function (prefill) {
    let jobs = [];
    try { jobs = await API.get('/jobs?include_inactive=true'); } catch (e) { jobs = []; }
    const params = {};
    if (prefill && prefill.job_id) params.job_id = prefill.job_id;
    if (prefill && prefill.log_status) params.log_status = prefill.log_status;
    const opt = (v, label, cur) => `<option value="${escapeHtml(String(v))}" ${String(cur || '') === String(v) ? 'selected' : ''}>${escapeHtml(label)}</option>`;
    const toolbar = `<div class="form-group">
            <label for="pco-log-job">${T('Job')}</label>
            <select id="pco-log-job" onchange="ReportsPage.setParam('job_id', this.value)">
                ${opt('', 'All', params.job_id)}${jobs.map(j => opt(j.id, j.full_name || j.name, params.job_id)).join('')}
            </select>
        </div>
        <div class="form-group">
            <label for="pco-log-status">Status</label>
            <select id="pco-log-status" data-no-search onchange="ReportsPage.setParam('log_status', this.value === 'open' ? '' : this.value)">
                ${ReportsPage._PCO_LOG_STATUSES.map(([k, label]) => opt(k, label, params.log_status || 'open')).join('')}
            </select>
        </div>`;
    await ReportsPage.openPeriodModal('Pending Change Order Log', ReportsPage.defaultPeriod(), async (_period, params2, p) => {
        const qs = new URLSearchParams({ as_of: params2.as_of_date });
        if (p.job_id) { qs.set('job_id', p.job_id); qs.set('include_closed', 'true'); }
        if (p.log_status) qs.set('log_status', p.log_status);
        const data = await API.get(`/reports/pending-change-order-log?${qs}`);
        const m = ReportsPage._money;
        const cols = data.columns;
        const cell = (r, c) => c.kind === 'money' ? `<td class="amount">${m(r[c.key])}</td>`
            : `<td>${escapeHtml(r[c.key] === null || r[c.key] === undefined ? '' : String(r[c.key]))}</td>`;
        const body = data.jobs.map(job => {
            const pd = job.pending;
            const ifAll = pd.contract_if_all_approved === null ? '' : ` · contract ${m(pd.contract)}, if all approved ${m(pd.contract_if_all_approved)}`;
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;">
                <td colspan="${cols.length}">${escapeHtml(job.job_name)} — pending ${pd.count}, ${m(pd.price)} (cost estimate ${m(pd.cost)})${ifAll}</td></tr>`;
            return head + job.rows.map(r => `<tr>${cols.map(c => cell(r, c)).join('')}</tr>`).join('');
        }).join('');
        const t = data.totals;
        return `${ReportsPage._exportButtons('pending-change-order-log', qs.toString())}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)} · pending ${t.pending_count}: cost estimate ${m(t.pending_cost)}, proposed ${m(t.pending_price)}
                ${hint('Potential and owner change orders priced but not yet approved are pending (draft or pending). They post nothing and change no contract or budget figure until an owner change order is approved. A promoted one shows the change order it became; rows dated after the date are left out, and each status is as it stands today.', 'Pending Change Order Log')}</div>
            <div class="table-container table-container--frozen"><table class="table--frozen">
                <thead><tr>${cols.map(c => `<th scope="col"${c.kind === 'money' ? ' class="amount"' : ''}>${escapeHtml(c.label)}</th>`).join('')}</tr></thead>
                <tbody>${body || `<tr><td colspan="${cols.length}">No change orders</td></tr>`}
                    <tr style="font-weight:700; background:var(--gray-50);"><td colspan="${cols.length - 2}">Pending total</td>
                    <td class="amount">${m(t.pending_cost)}</td><td class="amount">${m(t.pending_price)}</td></tr></tbody>
            </table></div>`;
    }, "As Of", true, { view: 'pending-change-order-log', prefill, params, toolbar, wide: true, spotlight: false });
};

ReportsPage.buyoutReport = async function (prefill) {
    await ReportsPage.openPeriodModal('Buyout Report', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/buyout?as_of=${params.as_of_date}`);
        const m = ReportsPage._money;
        const body = data.jobs.map(job => {
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;"><td colspan="8">${escapeHtml(job.job_name)}</td></tr>`;
            const pkgs = job.rows.map(r => `<tr>
                <td>${escapeHtml(r.package_name)}</td><td class="amount">${m(r.bid_cost)}</td><td class="amount">${m(r.changes)}</td><td class="amount">${m(r.bought)}</td>
                <td class="amount">${m(r.variance)}</td><td class="amount">${m(r.spent_no_commitment)}</td><td class="amount">${m(r.committed_remaining)}</td><td class="amount">${m(r.billed_to_date)}</td></tr>`).join('');
            const t = job.totals;
            const total = `<tr style="font-weight:600;"><td>Total ${escapeHtml(job.job_name)}</td><td class="amount">${m(t.bid_cost)}</td><td class="amount">${m(t.changes)}</td><td class="amount">${m(t.bought)}</td>
                <td class="amount">${m(t.variance)}</td><td class="amount">${m(t.spent_no_commitment)}</td><td class="amount">${m(t.committed_remaining)}</td><td class="amount">${m(t.billed_to_date)}</td></tr>`;
            return head + pkgs + total;
        }).join('');
        const t = data.totals;
        return `${ReportsPage._exportButtons('buyout', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Package</th><th scope="col" class="amount">Bid</th><th scope="col" class="amount">Changes</th><th scope="col" class="amount">Bought</th>
                <th scope="col" class="amount">Variance</th><th scope="col" class="amount">Spent, no commitment</th><th scope="col" class="amount">Remaining</th><th scope="col" class="amount">Billed</th></tr></thead>
                <tbody>${body || '<tr><td colspan="8">No jobs</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td>Grand total</td><td class="amount">${m(t.bid_cost)}</td><td class="amount">${m(t.changes)}</td><td class="amount">${m(t.bought)}</td>
                <td class="amount">${m(t.variance)}</td><td class="amount">${m(t.spent_no_commitment)}</td><td class="amount">${m(t.committed_remaining)}</td><td class="amount">${m(t.billed_to_date)}</td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'buyout', prefill, spotlight: false });
};

ReportsPage.jobCostByVendor = async function (prefill) {
    await ReportsPage.openPeriodModal(`${T('Job')} Cost by Vendor`, ReportsPage.defaultPeriod(), async (_period, range) => {
        const data = await API.get(`/reports/job-cost-by-vendor?start_date=${range.start}&end_date=${range.end}`);
        const m = ReportsPage._money;
        const body = data.jobs.map(job => {
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;"><td colspan="6">${escapeHtml(job.job_name)}</td></tr>`;
            const vendors = job.rows.map(r => `<tr>
                <td>${escapeHtml(r.vendor_name)}</td><td class="amount">${m(r.cost)}</td><td class="amount">${r.bills_count}</td>
                <td class="amount">${m(r.paid_to_date)}</td><td class="amount">${m(r.retainage_outstanding)}</td><td class="amount">${m(r.open_ap)}</td></tr>`).join('');
            const t = job.totals;
            const total = `<tr style="font-weight:600;"><td>Total ${escapeHtml(job.job_name)}</td><td class="amount">${m(t.cost)}</td><td></td>
                <td class="amount">${m(t.paid_to_date)}</td><td class="amount">${m(t.retainage_outstanding)}</td><td class="amount">${m(t.open_ap)}</td></tr>`;
            return head + vendors + total;
        }).join('');
        const t = data.totals;
        return `${ReportsPage._exportButtons('job-cost-by-vendor', `start_date=${range.start}&end_date=${range.end}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">Cost is for ${escapeHtml(range.start)} — ${escapeHtml(range.end)}; ${Terms.text('bills, paid, retainage and open A/P are job-to-date.')}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Vendor</th><th scope="col" class="amount">Cost</th><th scope="col" class="amount">Bills</th>
                <th scope="col" class="amount">Paid</th><th scope="col" class="amount">Retainage held</th><th scope="col" class="amount">Open A/P</th></tr></thead>
                <tbody>${body || `<tr><td colspan="6">${Terms.text('No jobs')}</td></tr>`}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td>Grand total</td><td class="amount">${m(t.cost)}</td><td></td>
                <td class="amount">${m(t.paid_to_date)}</td><td class="amount">${m(t.retainage_outstanding)}</td><td class="amount">${m(t.open_ap)}</td></tr></tfoot>
            </table></div>`;
    }, "Dates", false, { view: 'job-cost-by-vendor', prefill, spotlight: false });
};

// Equipment Earnings and Cost (#1568): per piece of equipment over the
// dates, the hours charged to jobs and what they earned, what the unit cost
// (bill lines coded to it, its fixed asset's depreciation), cost per hour
// and net. A unit's row opens the lines behind it, each to its document.
ReportsPage.equipmentEarnings = async function (prefill) {
    const params = {};
    if (prefill && prefill.equipment_id) params.equipment_id = prefill.equipment_id;
    if (prefill && prefill.include_inactive) params.include_inactive = prefill.include_inactive;
    const toolbar = `<div class="form-group">
            <label><input type="checkbox" id="eq-report-inactive"${params.include_inactive ? ' checked' : ''}
                onchange="ReportsPage.setParam('include_inactive', this.checked ? 'true' : null)"> Include inactive equipment</label>
        </div>`;
    await ReportsPage.openPeriodModal('Equipment Earnings and Cost', ReportsPage.defaultPeriod(), async (_period, range, p) => {
        const qs = new URLSearchParams({ start_date: range.start, end_date: range.end });
        if (p.equipment_id) qs.set('equipment_id', p.equipment_id);
        if (p.include_inactive) qs.set('include_inactive', 'true');
        const one = p.equipment_id ? parseInt(p.equipment_id, 10) : null;
        const [data, detail] = await Promise.all([
            API.get(`/reports/equipment-earnings?${qs}`),
            one ? API.get(`/reports/equipment-earnings/detail?equipment_id=${one}&start_date=${range.start}&end_date=${range.end}`) : null,
        ]);
        const m = ReportsPage._money;
        const num = v => v === null || v === undefined ? '' : String(Number(v));
        const cell = (r, c) => c.kind === 'money' ? `<td class="amount">${r[c.key] === null ? '—' : m(r[c.key])}</td>`
            : c.kind === 'num' ? `<td class="amount">${num(r[c.key])}</td>`
            : `<td>${escapeHtml(r[c.key] === null || r[c.key] === undefined ? '' : String(r[c.key]))}</td>`;
        const cols = data.columns;
        const rows = data.rows.map(r => `<tr class="clickable" tabindex="0" title="The lines behind ${escapeHtml(r.name)}"
                onclick="ReportsPage.setParam('equipment_id', ${Number(r.equipment_id)})" onkeydown="if (event.key === 'Enter') this.click()">
                ${cols.map(c => cell(r, c)).join('')}</tr>`).join('');
        const t = data.totals;
        const foot = `<tr style="font-weight:700; background:var(--gray-50);"><td colspan="3">Total</td>
            ${cols.slice(3).map(c => cell(t, c)).join('')}</tr>`;
        let lines = '';
        if (detail) {
            const dcols = detail.columns;
            const dcell = (ln, c) => {
                if (c.key === 'reference' && ln.link) return `<td><a href="${escapeHtml(ln.link)}">${escapeHtml(ln.reference || ln.kind)}</a></td>`;
                if (c.kind === 'money') return `<td class="amount">${ln[c.key] === null ? '' : m(ln[c.key])}</td>`;
                return cell(ln, c);
            };
            const u = detail.equipment;
            lines = `<h3 style="margin:16px 0 6px; font-size:13px;">${escapeHtml(u.name)}: the lines behind its row
                    <a href="javascript:void(0)" style="font-weight:400; margin-left:8px;" onclick="ReportsPage.setParam('equipment_id', null)">All equipment</a></h3>
                <div class="table-container table-container--frozen"><table class="table--frozen">
                    <thead><tr>${dcols.map(c => `<th scope="col"${c.kind === 'text' ? '' : ' class="amount"'}>${escapeHtml(c.label)}</th>`).join('')}</tr></thead>
                    <tbody>${detail.lines.map(ln => `<tr>${dcols.map(c => dcell(ln, c)).join('')}</tr>`).join('') || `<tr><td colspan="${dcols.length}">Nothing in these dates</td></tr>`}
                    <tr style="font-weight:700; background:var(--gray-50);"><td colspan="${dcols.length - 3}">Total ${escapeHtml(u.name)}</td>
                        <td class="amount">${num(u.hours)}</td><td class="amount">${m(u.earned)}</td><td class="amount">${m(u.total_cost)}</td></tr></tbody>
                </table></div>`;
        }
        return `${ReportsPage._exportButtons('equipment-earnings', qs.toString())}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">${escapeHtml(data.start_date)} to ${escapeHtml(data.end_date)} · earned ${m(t.earned)}, total cost ${m(t.total_cost)}, net ${m(t.net)}
                ${hint(Terms.text('Hours and Earned are the posted Job Cost Entry lines that charged the unit to a job, at its rate. Costs are the bill lines coded to the unit (the Equipment column on a bill), and Depreciation is the depreciation of the fixed asset linked to it in Settings, Equipment. Cost per hour is the total cost over the hours. Click a unit for the lines behind it.'), 'Equipment Earnings and Cost')}</div>
            <div class="table-container table-container--frozen"><table class="table--frozen">
                <thead><tr>${cols.map(c => `<th scope="col"${c.kind === 'text' ? '' : ' class="amount"'}>${escapeHtml(c.label)}</th>`).join('')}</tr></thead>
                <tbody>${rows || `<tr><td colspan="${cols.length}">No equipment yet: add a unit in Settings, Equipment.</td></tr>`}${foot}</tbody>
            </table></div>${lines}`;
    }, "Dates", false, { view: 'equipment-earnings', prefill, params, toolbar, wide: true, spotlight: false });
};

// ── Brokerage (#1696) ──
// Every one of these is drawn here from the server's own shape
// (app/services/brokerage_reports.py): notes, then sections of columns, rows
// and a total. A row's `link` is what it came from.
ReportsPage._brokerageHtml = function (name, data, qs) {
    const plain = (v) => escapeHtml(v === null || v === undefined ? '' : String(v));
    const cell = (r, c) => {
        const v = r[c.key];
        if (c.kind === 'money') return `<td class="amount">${ReportsPage._money(v)}</td>`;
        if (c.kind === 'int' || c.kind === 'num') return `<td class="amount">${v === null || v === undefined ? '' : Number(v)}</td>`;
        return `<td>${c.kind === 'date' && /^\d{4}-/.test(v || '') ? formatDate(v) : plain(v)}</td>`;
    };
    const table = (s) => {
        // the link goes on the row's property, else on what it is
        const on = (s.columns.find(c => c.key === 'property') || s.columns.find(c => c.key === 'what') || {}).key;
        const row = (r) => {
            const style = r.style === 'subtotal' ? ' style="font-weight:600"' : r.style === 'void' ? ' class="row--dim"' : '';
            return `<tr${style}>${s.columns.map(c => (r.link && c.key === on
                ? `<td><a href="${escapeHtml(r.link.replace(/^\/#/, '#'))}">${plain(r[c.key])}</a></td>` : cell(r, c))).join('')}</tr>`;
        };
        const total = s.total && s.rows.length ? `<tr style="font-weight:700; background:var(--gray-50);">${s.columns.map(c => cell(s.total, c)).join('')}</tr>` : '';
        // a heading over the sections of one kind, and a line about one
        const at = data.sections.indexOf(s);
        const group = s.group && (!at || data.sections[at - 1].group !== s.group)
            ? `<h3 style="margin:20px 0 0; font-size:15px;">${plain(s.group)}</h3>` : '';
        return `${group}${data.sections.length > 1 ? `<h3 style="margin:16px 0 6px; font-size:13px;">${plain(s.title)}</h3>` : ''}
            ${(s.notes || []).map(n => `<p style="margin:0 0 6px;">${plain(n)}</p>`).join('')}
            <div class="table-container"><table aria-label="${plain(s.title)}">
                <thead><tr>${s.columns.map(c => `<th scope="col"${['money', 'int', 'num'].includes(c.kind) ? ' class="amount"' : ''}>${plain(c.label)}</th>`).join('')}</tr></thead>
                <tbody>${s.rows.map(row).join('') || `<tr><td colspan="${s.columns.length}">${plain(s.empty)}</td></tr>`}${total}</tbody>
            </table></div>`;
    };
    return `${ReportsPage._exportButtons(name, qs)}
        <p style="margin:0 0 8px;"><strong>${plain(data.title)}</strong>, ${plain(data.period)}</p>
        ${(data.notes || []).map(n => `<p role="note" style="margin:0 0 8px;">${plain(n)}</p>`).join('')}
        ${data.sections.map(table).join('')}`;
};

// A choice in one of these reports' toolbars, kept in the address.
ReportsPage._brokeragePick = function (id, label, key, rows, value) {
    return `<div class="form-group"><label for="${id}">${label}</label>
        <select id="${id}" onchange="ReportsPage.setParam('${key}', this.value)">${rows.map(r =>
            `<option value="${escapeHtml(String(r.id))}"${String(r.id) === String(value) ? ' selected' : ''}>${escapeHtml(r.name)}</option>`).join('')}</select></div>`;
};

// The one asked for when it is on the list, else the first.
ReportsPage._brokerageChosen = function (rows, asked) {
    const row = rows.find(r => String(r.id) === String(asked)) || rows[0];
    return row ? String(row.id) : '';
};

ReportsPage._brokerageNone = (words, href, link) =>
    `<div class="empty-state"><p>${escapeHtml(words)} <a href="${href}">${escapeHtml(link)}</a></p></div>`;

ReportsPage.brokerageAgents = async function (prefill) {
    await ReportsPage.openPeriodModal('Agent Production', ReportsPage.defaultPeriod(), async (_period, range) => {
        const qs = `start_date=${range.start}&end_date=${range.end}`;
        return ReportsPage._brokerageHtml('brokerage-agents', await API.get(`/reports/brokerage-agents?${qs}`), qs);
    }, 'Dates', false, { view: 'brokerage-agents', prefill, wide: true, spotlight: false });
};

ReportsPage.brokeragePending = async function (prefill) {
    await ReportsPage.openPeriodModal('Pending Closings', ReportsPage.defaultPeriod(), async () =>
        ReportsPage._brokerageHtml('brokerage-pending', await API.get('/reports/brokerage-pending'), ''),
    'Dates', false, { view: 'brokerage-pending', prefill, hideDates: true, wide: true, spotlight: false });
};

ReportsPage.brokerageSources = async function (prefill) {
    const params = { by: prefill && prefill.by === 'office' ? 'office' : 'lead_source' };
    const toolbar = ReportsPage._brokeragePick('brk-report-by', 'By', 'by',
        [{ id: 'lead_source', name: 'Lead source' }, { id: 'office', name: 'Office' }], params.by);
    await ReportsPage.openPeriodModal('Commission by Lead Source or Office', ReportsPage.defaultPeriod(), async (_period, range, p) => {
        const qs = `start_date=${range.start}&end_date=${range.end}&by=${p.by}`;
        return ReportsPage._brokerageHtml('brokerage-sources', await API.get(`/reports/brokerage-sources?${qs}`), qs);
    }, 'Dates', false, { view: 'brokerage-sources', prefill, params, toolbar, wide: true, spotlight: false });
};

ReportsPage.brokerageAgentStatement = async function (prefill) {
    const agents = await API.get('/brokerage/agents?include_inactive=true');
    const params = { agent_id: ReportsPage._brokerageChosen(agents, prefill && prefill.agent_id) };
    const toolbar = agents.length ? ReportsPage._brokeragePick('brk-report-agent', 'Agent', 'agent_id', agents, params.agent_id) : '';
    await ReportsPage.openPeriodModal('Agent Statement', ReportsPage.defaultPeriod(), async (_period, range, p) => {
        if (!p.agent_id) return ReportsPage._brokerageNone('No agents yet.', '#/brokerage/agents', 'Add an agent');
        const qs = `agent_id=${Number(p.agent_id)}&start_date=${range.start}&end_date=${range.end}`;
        return ReportsPage._brokerageHtml('brokerage-agent-statement', await API.get(`/reports/brokerage-agent-statement?${qs}`), qs);
    }, 'Dates', false, { view: 'brokerage-agent-statement', prefill, params, toolbar, wide: true, spotlight: false });
};

ReportsPage.brokerageEarnestMoney = async function (prefill) {
    await ReportsPage.openPeriodModal('Earnest Money by Holder', ReportsPage.defaultPeriod(), async (_period, day) => {
        const qs = `as_of=${day.as_of_date}`;
        return ReportsPage._brokerageHtml('brokerage-earnest-money', await API.get(`/reports/brokerage-earnest-money?${qs}`), qs);
    }, 'As Of', true, { view: 'brokerage-earnest-money', prefill, wide: true, spotlight: false });
};

// The trust accounts, for the two reports that take one.
ReportsPage._brokerageAccounts = async function (prefill) {
    const rows = (await API.get('/brokerage/trust-accounts')).map(a => ({ id: a.account_id, name: a.name }));
    const params = { account_id: ReportsPage._brokerageChosen(rows, prefill && prefill.account_id) };
    return { params, toolbar: rows.length ? ReportsPage._brokeragePick('brk-report-account', 'Trust account', 'account_id', rows, params.account_id) : '' };
};
ReportsPage._noTrustAccount = () => ReportsPage._brokerageNone('No bank account is marked as a trust account.', '#/brokerage/trust', 'Trust Accounts');

ReportsPage.brokerageTrustBalances = async function (prefill) {
    const { params, toolbar } = await ReportsPage._brokerageAccounts(prefill);
    if (prefill && prefill.include_zero) params.include_zero = 'true';
    const zero = `<div class="form-group"><label><input type="checkbox" id="brk-report-zero" style="width:auto;"${params.include_zero ? ' checked' : ''}
        onchange="ReportsPage.setParam('include_zero', this.checked ? 'true' : null)"> Include deals back to zero</label></div>`;
    await ReportsPage.openPeriodModal('Trust Balances by Deal', ReportsPage.defaultPeriod(), async (_period, day, p) => {
        if (!p.account_id) return ReportsPage._noTrustAccount();
        const qs = `as_of=${day.as_of_date}&account_id=${Number(p.account_id)}${p.include_zero ? '&include_zero=true' : ''}`;
        return ReportsPage._brokerageHtml('brokerage-trust-balances', await API.get(`/reports/brokerage-trust-balances?${qs}`), qs);
    }, 'As Of', true, { view: 'brokerage-trust-balances', prefill, params, toolbar: toolbar + zero, wide: true, spotlight: false });
};

ReportsPage.brokerageTrustLedger = async function (prefill) {
    const deals = (await API.get('/brokerage/deals')).map(d => ({ id: d.id, name: `${d.property_address}, ${d.customer_name}` }));
    const params = { deal_id: ReportsPage._brokerageChosen(deals, prefill && prefill.deal_id) };
    const toolbar = deals.length ? ReportsPage._brokeragePick('brk-report-deal', 'Deal', 'deal_id', deals, params.deal_id) : '';
    await ReportsPage.openPeriodModal('Trust Ledger', ReportsPage.defaultPeriod(), async (_period, _range, p) => {
        if (!p.deal_id) return ReportsPage._brokerageNone('No deals yet.', '#/brokerage/deals', 'Deals');
        const qs = `deal_id=${Number(p.deal_id)}`;
        return ReportsPage._brokerageHtml('brokerage-trust-ledger', await API.get(`/reports/brokerage-trust-ledger?${qs}`), qs);
    }, 'Dates', false, { view: 'brokerage-trust-ledger', prefill, params, toolbar, hideDates: true, wide: true, spotlight: false });
};

ReportsPage.brokerageTrustReconciliation = async function (prefill) {
    const { params, toolbar } = await ReportsPage._brokerageAccounts(prefill);
    await ReportsPage.openPeriodModal('Three-Way Reconciliation', ReportsPage.defaultPeriod(), async (_period, day, p) => {
        if (!p.account_id) return ReportsPage._noTrustAccount();
        const qs = `account_id=${Number(p.account_id)}&as_of=${day.as_of_date}`;
        return ReportsPage._brokerageHtml('brokerage-trust-reconciliation', await API.get(`/reports/brokerage-trust-reconciliation?${qs}`), qs);
    }, 'As Of', true, { view: 'brokerage-trust-reconciliation', prefill, params, toolbar, wide: true, spotlight: false });
};

// The records a state's trust account rule requires. The rule says which there
// are; a state that is not here says so. The work sheet is of the last
// statement reconciled by the end of the dates chosen.
ReportsPage.brokerageStateRecord = async function (prefill) {
    const rules = await API.get('/brokerage/trust-rules');
    const records = rules.records.map(r => ({ id: r.key, name: r.title }));
    const { params: account, toolbar: accounts } = await ReportsPage._brokerageAccounts(prefill);
    const params = { record: ReportsPage._brokerageChosen(records, prefill && prefill.record), ...account };
    if (prefill && prefill.full_numbers) params.full_numbers = 'true';
    const toolbar = records.length ? ReportsPage._brokeragePick('brk-report-record', 'Record', 'record', records, params.record) + accounts : '';
    await ReportsPage.openPeriodModal('State Trust Records', ReportsPage.defaultPeriod(), async (_period, range, p) => {
        if (!p.record) return ReportsPage._brokerageNone(rules.sentence, '#/brokerage/trust', 'Trust Accounts');
        if (!p.account_id) return ReportsPage._noTrustAccount();
        const takes = rules.records.find(r => r.key === p.record).takes;
        const qs = [`record=${encodeURIComponent(p.record)}`,
            takes.includes('account') && `account_id=${Number(p.account_id)}`,
            takes.includes('period') && `start_date=${range.start}&end_date=${range.end}`,
            takes.includes('as_of') && `as_of=${range.end}`,
            takes.includes('numbers') && p.full_numbers && 'full_numbers=true'].filter(Boolean).join('&');
        const numbers = takes.includes('numbers') ? `<div class="form-group"><label><input type="checkbox" id="brk-report-numbers" style="width:auto;"${p.full_numbers ? ' checked' : ''}
            onchange="ReportsPage.setParam('full_numbers', this.checked ? 'true' : null)"> Print whole account numbers</label> ${hint('The printed page and the PDF then show each account number in full. The screen and the CSV file always show the last four digits.', 'Print whole account numbers')}</div>` : '';
        return numbers + ReportsPage._brokerageHtml('brokerage-state-record', await API.get(`/reports/brokerage-state-record?${qs}`), qs);
    }, 'Dates', false, { view: 'brokerage-state-record', prefill, params, toolbar, wide: true, spotlight: false });
};

ReportsPage.costToCompleteForecast = async function (prefill) {
    await ReportsPage.openPeriodModal('Cost-to-Complete Forecast', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/cost-to-complete-forecast?as_of=${params.as_of_date}`);
        const m = ReportsPage._money;
        const body = data.jobs.map(job => {
            const head = `<tr style="font-weight:600; background:var(--gray-50);"><td colspan="7">${escapeHtml(job.job_name)}
                <button class="btn btn-sm btn-primary" style="float:right;" onclick="ReportsPage._saveForecast(${job.job_id})">Save</button></td></tr>`;
            const rows = job.rows.map(r => `<tr>
                <td>${escapeHtml(r.section)}</td><td>${escapeHtml(r.cost_type_name)}</td>
                <td class="amount">${m(r.budget)}</td><td class="amount">${m(r.actual)}</td>
                <td class="amount">${m(r.default_cost_to_complete)}</td>
                <td class="amount"><input type="number" min="0" step="0.01" class="ctcf-input" style="width:110px; text-align:right;"
                    data-job="${job.job_id}" data-code="${r.cost_code_id === null ? '' : r.cost_code_id}" data-type="${escapeHtml(r.cost_type)}"
                    value="${r.entered === null ? '' : r.entered}" placeholder="${r.default_cost_to_complete}"></td>
                <td class="amount">${m(r.projected_final)}</td></tr>`).join('');
            const t = job.totals;
            const total = `<tr style="font-weight:600;"><td colspan="2">Total ${escapeHtml(job.job_name)}</td><td class="amount">${m(t.budget)}</td><td class="amount">${m(t.actual)}</td>
                <td></td><td class="amount">${m(t.cost_to_complete)}</td><td class="amount">${m(t.projected_final)}</td></tr>`;
            return head + (rows || '<tr><td colspan="7" style="color:var(--gray-400);">No budget or cost</td></tr>') + total;
        }).join('');
        return `${ReportsPage._exportButtons('cost-to-complete-forecast', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)}. ${hint("Leave an amount blank to use the default (budget less actual, never below zero). The WIP schedule uses actual plus this cost to complete as the job's estimated cost.", 'Cost-to-Complete Forecast')}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Section</th><th scope="col">Cost type</th><th scope="col" class="amount">Budget</th><th scope="col" class="amount">Actual</th>
                <th scope="col" class="amount">Default</th><th scope="col" class="amount">Cost to complete</th><th scope="col" class="amount">Projected final</th></tr></thead>
                <tbody>${body || '<tr><td colspan="7">No jobs</td></tr>'}</tbody>
            </table></div>`;
    }, "As Of", true, { view: 'cost-to-complete-forecast', prefill, spotlight: false });
};

// Save one job's typed cost-to-complete amounts; a blank puts the cell back to
// its default.
ReportsPage._saveForecast = async function (jobId) {
    const entries = [...document.querySelectorAll(`.ctcf-input[data-job="${jobId}"]`)].map(el => ({
        cost_code_id: el.dataset.code === '' ? null : parseInt(el.dataset.code, 10),
        cost_type: el.dataset.type,
        amount: el.value === '' ? null : el.value,
    }));
    try {
        await API.put(`/jobs/${jobId}/cost-to-complete-forecast`, { entries });
        toast('Cost-to-complete forecast saved', 'success');
    } catch (err) {
        toast(err.message, 'error');
    }
};

ReportsPage.commitmentStatus = async function (prefill) {
    await ReportsPage.openPeriodModal('Commitment Status', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/commitment-status?as_of=${params.as_of_date}`);
        const m = ReportsPage._money;
        const body = data.jobs.map(job => {
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;"><td colspan="9">${escapeHtml(job.job_name)}</td></tr>`;
            const rows = job.rows.map(r => `<tr>
                <td>${escapeHtml(r.number)}</td><td>${escapeHtml(r.vendor_name)}</td><td>${escapeHtml(r.type)}</td><td>${escapeHtml(r.status)}</td>
                <td class="amount">${m(r.committed)}</td><td class="amount">${m(r.received)}</td><td class="amount">${m(r.billed)}</td>
                <td class="amount">${m(r.retainage_held)}</td><td class="amount">${m(r.remaining)}</td></tr>`).join('');
            const t = job.totals;
            const total = `<tr style="font-weight:600;"><td colspan="4">Total ${escapeHtml(job.job_name)}</td><td class="amount">${m(t.committed)}</td><td class="amount">${m(t.received)}</td><td class="amount">${m(t.billed)}</td>
                <td class="amount">${m(t.retainage_held)}</td><td class="amount">${m(t.remaining)}</td></tr>`;
            return head + (rows || '<tr><td colspan="9" style="color:var(--gray-400);">No commitments</td></tr>') + total;
        }).join('');
        const t = data.totals;
        return `${ReportsPage._exportButtons('commitment-status', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)}. ${hint('Committed is the pre-tax value; received is what delivery tickets dated by then brought in, at the line rates; retainage held is held less released; remaining counts open commitments only; a closed commitment shows nothing remaining unless a bill is dated after this date.', 'Commitment Status')}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Commitment</th><th scope="col">Vendor</th><th scope="col">Type</th><th scope="col">Status</th>
                <th scope="col" class="amount">Committed</th><th scope="col" class="amount">Received</th><th scope="col" class="amount">Billed to date</th><th scope="col" class="amount">Retainage held</th><th scope="col" class="amount">Remaining</th></tr></thead>
                <tbody>${body || '<tr><td colspan="9">No jobs</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td colspan="4">Grand total</td><td class="amount">${m(t.committed)}</td><td class="amount">${m(t.received)}</td><td class="amount">${m(t.billed)}</td>
                <td class="amount">${m(t.retainage_held)}</td><td class="amount">${m(t.remaining)}</td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'commitment-status', prefill, spotlight: false });
};


// Unbilled Job Costs (#1206): per customer and job, the bill lines, expense
// lines and card charges marked billable that still have something to bill. A job's
// heading opens the job, where Bill job costs starts its invoice.
ReportsPage.unbilledJobCosts = async function (prefill) {
    await ReportsPage.openPeriodModal(`Unbilled ${T('Job')} Costs`, ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/unbilled-job-costs?as_of=${params.as_of_date}`);
        const m = ReportsPage._money;
        const body = data.jobs.map(job => {
            const name = `${job.customer_name}: ${job.job_name}`;
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;"><td colspan="8">${escapeHtml(name)}</td></tr>`;
            const rows = job.costs.map(c => `<tr>
                <td>${escapeHtml(c.date)}</td><td>${escapeHtml(c.vendor_name)}</td>
                <td>${escapeHtml(InvoicesPage.jobCostDoc(c))}</td>
                <td>${escapeHtml(c.account_name)}</td><td>${escapeHtml(c.description)}</td>
                <td class="amount">${m(c.amount)}</td><td class="amount">${m(c.billed)}</td><td class="amount">${m(c.unbilled)}</td></tr>`).join('');
            const total = `<tr style="font-weight:600;"><td colspan="5">Total ${escapeHtml(name)}</td><td class="amount">${m(job.amount)}</td><td class="amount">${m(job.billed)}</td><td class="amount">${m(job.unbilled)}</td></tr>`;
            return head + rows + total;
        }).join('');
        return `${ReportsPage._exportButtons('unbilled-job-costs', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">Costs dated by ${escapeHtml(data.as_of)} that are marked billable and not yet billed in full. ${hint(Terms.text("A bill line, an expense line or a card charge with Billable ticked, on a job. Billed is what invoices dated by then have put on the customer's invoices; an invoice that is voided lets its costs go. Add job costs on an invoice bills them."), `Unbilled ${T('Job')} Costs`)}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Date</th><th scope="col">Vendor</th><th scope="col">Document</th><th scope="col">Account</th><th scope="col">Memo</th>
                <th scope="col" class="amount">Cost</th><th scope="col" class="amount">Billed</th><th scope="col" class="amount">Unbilled</th></tr></thead>
                <tbody>${body || `<tr><td colspan="8">${escapeHtml(Terms.text('No job costs waiting to be billed'))}</td></tr>`}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td colspan="5">Grand total</td><td class="amount">${m(data.total_amount)}</td><td class="amount">${m(data.total_billed)}</td><td class="amount">${m(data.total_unbilled)}</td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'unbilled-job-costs', prefill, spotlight: false });
};


// Field ticket log: per job, the T&M tickets not yet billed — unsigned and
// signed — at their bill rates. A row opens the job's Field tickets tab.
ReportsPage.fieldTicketLog = async function (prefill) {
    await ReportsPage.openPeriodModal('Field Ticket Log', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/field-ticket-log?as_of=${params.as_of_date}`);
        const m = (v) => (v === null || v === undefined ? '' : ReportsPage._money(v));
        const body = data.jobs.map(job => {
            const head = `<tr ${ReportsPage._jobRowOpen(job.job_id)} style="font-weight:600; background:var(--gray-50); cursor:pointer;"><td colspan="8">${escapeHtml(job.job_name)}</td></tr>`;
            const rows = job.rows.map(r => `<tr>
                <td>${escapeHtml(r.number)}</td><td>${escapeHtml(r.date)}</td><td>${escapeHtml(r.status)}</td><td>${escapeHtml(r.description)}</td>
                <td>${escapeHtml(r.signed_by)}</td><td>${escapeHtml(r.priced_on)}</td>
                <td class="amount">${m(r.unsigned)}</td><td class="amount">${m(r.signed_unbilled)}</td></tr>`).join('');
            const t = job.totals;
            const total = `<tr style="font-weight:600;"><td colspan="6">Total ${escapeHtml(job.job_name)}</td><td class="amount">${m(t.unsigned)}</td><td class="amount">${m(t.signed_unbilled)}</td></tr>`;
            return head + rows + total;
        }).join('');
        const t = data.totals;
        return `${ReportsPage._exportButtons('field-ticket-log', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">T&amp;M tickets dated by ${escapeHtml(data.as_of)} that are not yet billed, at their bill rates. Status is today's. ${hint('A signed ticket on a change order that is not yet approved counts as not billed; the change order is named.', 'Field Ticket Log')}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Ticket</th><th scope="col">Date</th><th scope="col">Status</th><th scope="col">Description</th>
                <th scope="col">Signed by</th><th scope="col">Priced on</th><th scope="col" class="amount">Unsigned</th><th scope="col" class="amount">Signed, not billed</th></tr></thead>
                <tbody>${body || '<tr><td colspan="8">No open T&amp;M tickets</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td colspan="6">Grand total</td><td class="amount">${m(t.unsigned)}</td><td class="amount">${m(t.signed_unbilled)}</td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'field-ticket-log', prefill, spotlight: false });
};

// Retainage: owed to me (1150) and owed by me (2050) per job, tied to the
// Balance Sheet lines for the date.
ReportsPage.retainage = async function (prefill) {
    await ReportsPage.openPeriodModal('Retainage', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/retainage?as_of=${params.as_of_date}`);
        const m = ReportsPage._money;
        const strong = 'font-weight:700; background:var(--gray-50);';
        const recv = data.receivable, pay = data.payable;
        const recvRows = recv.rows.map(r => `<tr ${r.job_id ? ReportsPage._jobRowOpen(r.job_id) : ''}>
            <td>${escapeHtml(r.customer_name || '')}</td><td>${escapeHtml(r.job_name)}</td>
            <td class="amount">${m(r.held)}</td><td class="amount">${m(r.released)}</td><td class="amount">${m(r.outstanding)}</td></tr>`).join('');
        const payRows = pay.rows.map(r => `<tr ${r.job_id ? ReportsPage._jobRowOpen(r.job_id) : ''}>
            <td>${escapeHtml(r.job_name)}</td><td>${escapeHtml(r.vendor_name || '')}</td><td>${escapeHtml(r.document)}</td>
            <td class="amount">${m(r.held)}</td><td class="amount">${m(r.released)}</td><td class="amount">${m(r.outstanding)}</td></tr>`).join('');
        const tie = data.filtered ? '' : `Balance Sheet 1150 ${m(data.books.receivable)}, 2050 ${m(data.books.payable)}.`;
        return `${ReportsPage._exportButtons('retainage', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)}. ${tie}
                ${hint(`Held less released is what is outstanding; the totals are the Balance Sheet's Retainage Receivable and Retainage Payable.
                A row named “Journal entries and other” is ledger balance no pay application or bill explains. Closed jobs are included.`, 'Retainage')}</div>
            <h4 style="margin:0 0 4px 0;">Owed to me (1150)</h4>
            <div class="table-container"><table>
                <thead><tr><th scope="col">${T('Customer')}</th><th scope="col">${T('Job')}</th><th scope="col" class="amount">Held by owner</th><th scope="col" class="amount">Released</th><th scope="col" class="amount">Outstanding</th></tr></thead>
                <tbody>${recvRows || '<tr><td colspan="5" style="color:var(--gray-400);">No retainage held by owners</td></tr>'}</tbody>
                <tfoot><tr style="${strong}"><td colspan="2">Total owed to me</td><td class="amount">${m(recv.totals.held)}</td><td class="amount">${m(recv.totals.released)}</td><td class="amount">${m(recv.totals.outstanding)}</td></tr></tfoot>
            </table></div>
            <h4 style="margin:14px 0 4px 0;">I owe (2050)</h4>
            <div class="table-container"><table>
                <thead><tr><th scope="col">${T('Job')}</th><th scope="col">Vendor</th><th scope="col">Commitment / bill</th><th scope="col" class="amount">Held from sub</th><th scope="col" class="amount">Released</th><th scope="col" class="amount">Outstanding</th></tr></thead>
                <tbody>${payRows || '<tr><td colspan="6" style="color:var(--gray-400);">No retainage held from subs</td></tr>'}</tbody>
                <tfoot><tr style="${strong}"><td colspan="3">Total I owe</td><td class="amount">${m(pay.totals.held)}</td><td class="amount">${m(pay.totals.released)}</td><td class="amount">${m(pay.totals.outstanding)}</td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'retainage', prefill, spotlight: false });
};

// Sub compliance: the subs to chase, one row per problem.
ReportsPage.subCompliance = async function (prefill) {
    await ReportsPage.openPeriodModal('Sub Compliance', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/compliance?as_of=${params.as_of_date}`);
        const hot = { coi_expired: 'var(--text-danger)', coi_missing: 'var(--text-danger)', coi_expiring: '#b26a00' };
        const rows = data.rows.map(r => `<tr class="clickable" onclick="App.navigate('#/vendors')">
            <td>${escapeHtml(r.vendor_name)}</td><td style="color:${hot[r.issue_key] || 'inherit'}">${escapeHtml(r.issue)}</td>
            <td>${escapeHtml(r.detail)}</td><td>${escapeHtml(r.date)}</td><td class="amount">${r.amount === null ? '' : ReportsPage._money(r.amount)}</td></tr>`).join('');
        const t = data.totals;
        return `${ReportsPage._exportButtons('compliance', `as_of=${params.as_of_date}`)}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">As of ${escapeHtml(data.as_of)}. ${hint(`Certificates that expire within ${data.window_days} days, subs with no W-9 on file, and paid bills whose lien waiver is missing or still pending. Nothing here blocks a payment.`, 'Sub Compliance')}</div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Sub</th><th scope="col">Issue</th><th scope="col">Detail</th><th scope="col">Date</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${rows || '<tr><td colspan="5" style="color:var(--gray-400);">Every sub is in order.</td></tr>'}</tbody>
                <tfoot><tr style="font-weight:700; background:var(--gray-50);"><td colspan="5">${t.rows} to chase across ${t.subs} sub${t.subs === 1 ? '' : 's'}</td></tr></tfoot>
            </table></div>`;
    }, "As Of", true, { view: 'compliance', prefill, spotlight: false });
};

// ---------------------------------------------------------------------------
// Nonprofit statements — shown in place of the P&L and Balance Sheet cards
// when Settings -> Company Type is nonprofit. Each reconciles to the plain
// P&L / balance sheet (the server computes both from the same lines).
// ---------------------------------------------------------------------------
ReportsPage._nonprofitCards = function () {
    const card = ReportsPage._pick;
    return [
        card('statement-of-activities', 'Statement of Activities', 'Revenue, releases and expenses, with and without donor restrictions'),
        card('statement-of-financial-position', 'Statement of Financial Position', 'Assets, liabilities, and net assets by restriction'),
        card('fund-balances', 'Fund Balances', 'Each restricted fund: beginning, contributions, spent, released, ending'),
        card('functional-expenses', 'Statement of Functional Expenses', 'Program / management / fundraising by expense account (Form 990 Part IX)'),
        card('pledges', 'Pledge Report', 'Promised, received, written off and outstanding by donor and campaign'),
        card('giving-statements', 'Year-End Giving Statements', 'One statement per donor for the tax year — print the stack or email them all'),
    ];
};

ReportsPage.givingStatements = function (prefill) {
    const y = new Date().getFullYear();
    const picked = parseInt((prefill || {}).year, 10);
    const chosen = [y, y - 1, y - 2].includes(picked) ? picked : y - 1;
    ReportsPage.setAddress('giving-statements', { year: chosen });
    const opts = [y, y - 1, y - 2].map(v => `<option value="${v}" ${v === chosen ? 'selected' : ''}>${v}</option>`).join('');
    openModal('Year-End Giving Statements', `
        <div class="report-hint-row" style="margin-bottom:6px;">${hint(`Every ${T('customer')} with a gift in the year gets a statement: cash contributions with the deductible portion, non-cash gifts described without a value. ${T('Customers')} who opted out in their record are skipped when emailing.`, 'Year-End Giving Statements')}</div>
        <div class="form-grid">
            <div class="form-group"><label for="gs-year">Tax year</label><select id="gs-year" onchange="ReportsPage.setAddress('giving-statements', { year: this.value })">${opts}</select></div>
        </div>
        <div id="gs-result" style="font-size:12px;margin:8px 0;"></div>
        <div class="form-actions">
            ${ReportsPage._fillButton(ReportsPage._fills())}
            <button class="btn btn-secondary" onclick="window.open('/api/donors/giving-statements/pdf?year=' + $('#gs-year').value, '_blank')">Download all (PDF)</button>
            <button class="btn btn-primary" onclick="ReportsPage.emailGivingStatements()">Email all</button>
            <button class="btn btn-secondary" onclick="closeModal()">Close</button>
        </div>`, { fill: ReportsPage._fills() });
};

ReportsPage.emailGivingStatements = async function () {
    const year = parseInt($('#gs-year').value);
    const ask = `Email ${year} giving statements to every ${T('customer')} with a gift that year?`;
    if (!(await askConfirm(typeof EmailTestMode !== 'undefined' ? EmailTestMode.confirmText(ask) : ask))) return;
    const box = $('#gs-result');
    box.textContent = 'Sending…';
    try {
        const r = await API.post('/donors/giving-statements/batch-email', { year });
        box.innerHTML = escapeHtml(ReportsPage._withTestMode(`Sent ${r.sent}, failed ${r.failed}, skipped ${r.skipped}.`, r)) + (r.errors.length ? ` ${escapeHtml(ReportsPage._notSentHeading(r.errors.length))}<ul>${r.errors.map(e => `<li>${escapeHtml(e)}</li>`).join('')}</ul>` : '') +
            ((r.notes || []).length ? `<ul>${r.notes.map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul>` : '');
    } catch (err) { box.textContent = err.message; }
};

ReportsPage.pledges = async function (prefill) {
    await ReportsPage.openPeriodModal("Pledge Report", ReportsPage.defaultPeriod(), async (_period, range) => {
        const qs = `start_date=${range.start}&end_date=${range.end}`;
        const d = await API.get(`/reports/pledges?${qs}`);
        const cols = ['pledged', 'invoiced', 'not_yet_invoiced', 'received', 'written_off', 'outstanding'];
        const cells = (r) => cols.map(c => `<td class="amount">${formatCurrency(r[c])}</td>`).join('');
        const donors = d.by_donor.map(g => `<tr style="font-weight:600; background:var(--gray-50);"><td>${escapeHtml(g.customer_name)}</td>${cells(g)}</tr>`
            + g.pledges.map(p => `<tr><td style="padding-left:24px;">${escapeHtml(p.label)} <span style="color:var(--gray-500)">· ${escapeHtml(p.class_name)}</span></td>${cells(p)}</tr>`).join('')).join('');
        const classes = d.by_class.map(g => `<tr><td>${escapeHtml(g.class_name)}</td>${cells(g)}</tr>`).join('');
        const head = `<thead><tr><th scope="col"></th><th scope="col" class="amount">Pledged</th><th scope="col" class="amount">Invoiced</th><th scope="col" class="amount">Not yet invoiced</th><th scope="col" class="amount">Received</th><th scope="col" class="amount">Written off</th><th scope="col" class="amount">Outstanding</th></tr></thead>`;
        const foot = `<tfoot><tr style="font-weight:700; background:var(--gray-50);"><td>Total</td>${cells(d.totals)}</tr></tfoot>`;
        return `${ReportsPage._exportButtons('pledges', qs)}
            <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(d.start_date)} &mdash; ${formatDate(d.end_date)}</p>
            <h4 style="margin:8px 0 4px;font-size:12px;">By ${T('customer')}</h4>
            <div class="table-container"><table>${head}<tbody>${donors || `<tr><td colspan="7" style="color:var(--gray-400);">No pledges in this period</td></tr>`}</tbody>${foot}</table></div>
            <h4 style="margin:12px 0 4px;font-size:12px;">By campaign (${T('class')})</h4>
            <div class="table-container"><table>${head}<tbody>${classes || `<tr><td colspan="7" style="color:var(--gray-400);">—</td></tr>`}</tbody></table></div>`;
    }, "Dates", false, { reportType: 'pledges', view: 'pledges', prefill });
};

// Possible Duplicates (#414): one bank or card account's entries with the
// same amount on the same side and the same or a similar payee a few days
// apart, grouped. Each entry opens, or voids through its own void route
// (the report names it: void_path), so a reconciled entry and the closing
// date follow the usual rules; "Not a duplicate" keeps a group off the
// report for good. Nothing is voided or hidden by the report itself.
ReportsPage._DUP_SOURCE = { imported: 'Imported', keyed: 'Keyed', migrated: 'Migrated' };
ReportsPage.possibleDuplicates = async function (prefill) {
    const p = prefill || {};
    let accounts = [];
    try { accounts = await API.get('/accounts?bank=1'); } catch (e) { accounts = []; }
    const params = {
        account_id: p.account_id || (accounts.length ? String(accounts[0].id) : ''),
        include_dismissed: ['1', 'true'].includes(String(p.include_dismissed)) ? '1' : '',
    };
    const label = (a) => accountWords(a);
    const options = accounts.map(a => `<option value="${a.id}" ${String(a.id) === String(params.account_id) ? 'selected' : ''}>${escapeHtml(label(a))}</option>`).join('');
    const box = 'font-weight:normal; text-transform:none; font-size:12px; display:inline-flex; gap:6px; align-items:center;';
    const toolbar = `
        <div class="form-group"><label for="dup-account">Account</label>
            <select id="dup-account" data-no-search onchange="ReportsPage.setParam('account_id', this.value)">${options}</select></div>
        <div class="form-group" style="justify-content:flex-end;">
            <label style="${box}"><input type="checkbox" id="dup-show-dismissed" ${params.include_dismissed ? 'checked' : ''}
                onchange="ReportsPage.setParam('include_dismissed', this.checked ? '1' : '')"> Show groups marked not a duplicate</label></div>`;
    await ReportsPage.openPeriodModal("Possible Duplicates", ReportsPage.defaultPeriod(), async (_period, range, prm) => {
        if (!prm.account_id) return '<div class="empty-state"><p>There is no bank or credit-card account.</p></div>';
        const qs = `account_id=${encodeURIComponent(prm.account_id)}&start_date=${range.start}&end_date=${range.end}${prm.include_dismissed ? '&include_dismissed=true' : ''}`;
        const data = await API.get(`/reports/possible-duplicates?${qs}`);
        const groups = data.groups.map((g, n) => {
            const action = g.dismissed
                ? `<button class="btn btn-sm btn-secondary" onclick="ReportsPage.restoreDuplicate(${g.dismissal_id})">Put back</button>`
                : `<button class="btn btn-sm btn-secondary" data-dup-key="${escapeHtml(g.key)}" onclick="ReportsPage.dismissDuplicate(${data.account.id}, this.dataset.dupKey)">Not a duplicate</button>`;
            const head = `<tr class="dup-group" data-dup-group="${escapeHtml(g.key)}" style="font-weight:600; background:var(--gray-50);">
                <td colspan="7">Group ${n + 1} · ${escapeHtml(g.side_label)} ${formatCurrency(g.amount)} · ${g.entries.length} entries${g.any_reconciled ? ' · a reconciled entry' : ''}${g.dismissed ? ` · marked not a duplicate${g.dismissed_by ? ` by ${escapeHtml(g.dismissed_by)}` : ''}` : ''}</td>
                <td style="text-align:right; white-space:nowrap;">${action}</td></tr>`;
            const lines = g.entries.map(e => {
                const voidCall = escapeHtml(`ReportsPage.voidDuplicate(${JSON.stringify(e.void_path)})`);
                return `<tr data-dup-entry="${e.transaction_id}">
                    <td>${formatDate(e.date)}</td>
                    <td>${escapeHtml(e.reference || '')}</td>
                    <td>${escapeHtml(e.payee || '')}</td>
                    <td>${escapeHtml(e.memo || '')}</td>
                    <td>${escapeHtml(ReportsPage._DUP_SOURCE[e.source] || e.source)} <span style="color:var(--gray-500);">· ${escapeHtml(sourceWord(e.source_type || 'journal', e.source_kind, e.doc_label))}</span></td>
                    <td>${e.reconciled ? 'Reconciled' : (e.cleared ? 'Cleared' : '')}</td>
                    <td class="amount">${formatCurrency(g.amount)}</td>
                    <td style="text-align:right; white-space:nowrap;">
                        <a class="btn btn-sm btn-secondary" href="${escapeHtml(e.link)}" data-row-key="dup:${e.transaction_id}" onclick="ReportsPage._leaveFrom(this)">Open</a>
                        ${e.voidable ? `<button data-destructive class="btn btn-sm btn-secondary" onclick="${voidCall}">Void</button>` : ''}</td>
                </tr>`;
            }).join('');
            return head + lines;
        }).join('');
        // The count is the groups still open; the marked ones are counted
        // apart, shown or not, so the line never reads "0 groups" above a
        // marked group the box is showing (2.27.0 gate, W-32, #458).
        const hidden = !data.dismissed_count ? ''
            : data.include_dismissed
                ? ` · ${data.dismissed_count} marked not a duplicate (shown)`
                : ` · ${data.dismissed_count} marked not a duplicate, not shown`;
        return `${ReportsPage._exportButtons('possible-duplicates', qs)}
            <p style="margin-bottom:12px; color:var(--gray-500);">${accountLabel({ account_number: data.account.number, name: data.account.name }, null, ' ')} · ${formatDate(data.start_date)} &mdash; ${formatDate(data.end_date)} · ${data.count} ${data.count === 1 ? 'group' : 'groups'}${hidden} ${hint(`Entries with the same amount on the same side and the same or a similar payee, at most ${data.window_days} days apart. Nothing here is voided unless you void it.`, 'Possible Duplicates')}</p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Date</th><th scope="col">Num</th><th scope="col">Payee</th><th scope="col">Memo</th><th scope="col">Source</th><th scope="col">Reconciled</th><th scope="col" class="amount">Amount</th><th scope="col"></th></tr></thead>
                <tbody>${groups || '<tr><td colspan="8" style="text-align:center; color:var(--gray-400);">No possible duplicates on this account in this period</td></tr>'}</tbody>
            </table></div>`;
    }, "Dates", false, { reportType: 'possible_duplicates', view: 'possible-duplicates', params, toolbar, wide: true, spotlight: false, prefill: p });
};

ReportsPage.voidDuplicate = async function (path) {
    if (!(await askConfirm('Void this entry? A reversing entry is posted; the original stays in the ledger.', { danger: true }))) return;
    try {
        await API.post(path);
        toast('Voided');
        ReportsPage.refresh();
    } catch (err) { toast(err.message, 'error'); }
};

ReportsPage.dismissDuplicate = async function (accountId, key) {
    try {
        await API.post('/reports/possible-duplicates/dismiss', {
            account_id: accountId, transaction_ids: String(key).split(',').map(Number),
        });
        toast('Marked not a duplicate');
        ReportsPage.refresh();
    } catch (err) { toast(err.message, 'error'); }
};

ReportsPage.restoreDuplicate = async function (id) {
    try {
        await API.del(`/reports/possible-duplicates/dismissals/${id}`);
        toast('Put back on the report');
        ReportsPage.refresh();
    } catch (err) { toast(err.message, 'error'); }
};

// Save PDF and Save CSV for a report with both routes; a report with only
// a CSV passes kinds = ['csv'] (the agings did until they printed, #808). Print sits beside Save
// PDF (#683): the page the PDF is drawn from, opening the print dialog.
ReportsPage._exportButtons = function (path, qs, kinds = ['pdf', 'csv']) {
    const pdf = kinds.includes('pdf') ? `<button class="btn btn-sm btn-secondary" onclick="window.open('/api/reports/${path}/print?${qs}','_blank')">Print</button>
        <button class="btn btn-sm btn-secondary" onclick="window.open('/api/reports/${path}/pdf?${qs}','_blank')">Save PDF</button>` : '';
    const csv = kinds.includes('csv') ? `<button class="btn btn-sm btn-secondary" onclick="window.open('/api/reports/${path}/csv?${qs}','_blank')">Save CSV</button>` : '';
    return `<div style="text-align:right; margin-bottom:6px; margin-left:auto;">
        ${pdf}
        ${csv}
        ${ReportsPage._saveAsButtons(path, qs, kinds)}
    </div>`;
};

// Save As (#1693): this one file, where the person picks. Only the desktop
// app has a Save dialog to show; a browser asks on its own terms. With both
// kinds the button opens a menu of them, the one a list row's More opens.
ReportsPage._canSaveAs = function () {
    const desktop = typeof window === 'undefined' ? null : window.SlowbooksDesktop;
    return !!(desktop && desktop.saveAs && desktop.inShell());
};

ReportsPage._saveAsButtons = function (path, qs, kinds) {
    if (!ReportsPage._canSaveAs()) return '';
    const save = kind => `window.SlowbooksDesktop.saveAs('/api/reports/${path}/${kind}?${qs}')`;
    if (kinds.length === 1) return `<button type="button" class="btn btn-sm btn-secondary" onclick="${save(kinds[0])}">Save As&hellip;</button>`;
    return rowMore(kinds.map(kind => rowMenuItem(kind.toUpperCase(), save(kind))), 'Save As');
};

// Prior-year comparison on the Profit & Loss and the Balance Sheet: the
// params a view starts with (from its address or saved report), the two
// toolbar checkboxes, and the money cells — Amount alone, or Current |
// Prior Year, plus $ Change | % Change unless they are turned off.
ReportsPage._viewReturn = {};
ReportsPage._compareParams = function (prefill) {
    const p = prefill || {};
    const out = {};
    if (p.compare === 'prior_year') out.compare = 'prior_year';
    if (['1', 'true'].includes(String(p.hide_changes))) out.hide_changes = '1';
    return out;
};
// What Back from a drill-down returns to: the statement's own choices
// (sort, adjusting entries, comparison), not the drill-down's dates.
ReportsPage._cmpKeep = function (params) {
    const keep = {};
    for (const k of ['sort', 'exclude_adjusting', 'compare', 'hide_changes', 'columns', 'basis', 'hide_zero']) {
        if (params && params[k]) keep[k] = params[k];
    }
    return keep;
};
ReportsPage._compareToolbar = function (params, label) {
    const box = 'font-weight:normal; text-transform:none; font-size:12px; gap:6px; align-items:center;';
    return `<div class="form-group" style="justify-content:flex-end; gap:4px;">
        <label style="${box} display:inline-flex;"><input type="checkbox" id="cmp-prior" ${params.compare ? 'checked' : ''}
            onchange="ReportsPage.setParam('compare', this.checked ? 'prior_year' : '')"> ${escapeHtml(label)}</label>
        <label id="cmp-changes-wrap" style="${box} display:${params.compare ? 'inline-flex' : 'none'};"><input type="checkbox" id="cmp-changes" ${params.hide_changes ? '' : 'checked'}
            onchange="ReportsPage.setParam('hide_changes', this.checked ? '' : '1')"> Show $ and % change</label>
    </div>`;
};
// The change checkbox only means something while comparing, and so does
// the wide dialog: five columns need it, two do not, and a dialog that is
// wide for no reason reaches over the sidebar and takes the Open links from
// under the pointer (test_browser_open_tabs; the #367 review). The width
// follows the choice, and Back is re-measured against it.
ReportsPage._cmpSync = function (params) {
    const wrap = $('#cmp-changes-wrap');
    if (wrap) wrap.style.display = params.compare ? 'inline-flex' : 'none';
    const modal = $('#modal');
    if (modal) modal.classList.toggle('modal--wide', params.compare === 'prior_year');
    if (window.App && App.syncBack) App.syncBack();
};
ReportsPage._cmpQs = function (params) {
    if (!params || params.compare !== 'prior_year') return '';
    return `&compare=prior_year${params.hide_changes ? '&hide_changes=1' : ''}`;
};
ReportsPage._cmpCols = (prior, show) => (prior ? (show ? 5 : 3) : 2);
ReportsPage._cmpHead = function (prior, show) {
    if (!prior) return `<th scope="col" class="amount">Amount</th>`;
    return `<th scope="col" class="amount">Current</th><th scope="col" class="amount">Prior Year</th>`
        + (show ? `<th scope="col" class="amount">$ Change</th><th scope="col" class="amount">% Change</th>` : '');
};
ReportsPage._cmpPct = function (cur, before) {
    cur = Number(cur || 0); before = Number(before || 0);
    if (Math.abs(before) < 0.005) return '&mdash;';
    const v = (cur - before) / Math.abs(before) * 100;
    return `${v.toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`;
};
// priorDrill: an escaped onclick that opens last year's transactions for
// the line, or null for a total.
ReportsPage._cmpCells = function (cur, before, prior, show, priorDrill) {
    if (!prior) return `<td class="amount">${formatCurrency(cur)}</td>`;
    const priorCell = priorDrill
        ? `<a href="javascript:void(0)" style="color:inherit; text-decoration:none;" title="Prior-year transactions" onclick="${priorDrill}">${formatCurrency(before || 0)}</a>`
        : formatCurrency(before || 0);
    const cells = `<td class="amount">${formatCurrency(cur)}</td><td class="amount">${priorCell}</td>`;
    if (!show) return cells;
    const diff = Number(cur || 0) - Number(before || 0);
    return `${cells}<td class="amount">${formatCurrency(diff)}</td><td class="amount">${ReportsPage._cmpPct(cur, before)}</td>`;
};

// Prior-year comparison for the two statements a treasurer reads side by
// side. The choice is remembered for the session and rides on the export
// links, so the PDF and CSV carry the same columns as the screen.
ReportsPage._compare = { statement_of_activities: false, functional_expenses: false };
ReportsPage.compareToggleHtml = function (key) {
    return `<label style="font-weight:normal; font-size:12px; margin-right:auto;"><input type="checkbox" ${ReportsPage._compare[key] ? 'checked' : ''} onchange="ReportsPage._compare['${key}']=this.checked; $('#report-period-select').dispatchEvent(new Event('change'))"> Compare to prior year</label>`;
};

ReportsPage.statementOfActivities = async function (prefill) {
    const basisOpts = ReportsPage._basisOpts(prefill);
    await ReportsPage.openPeriodModal("Statement of Activities", ReportsPage.defaultPeriod(), async (_period, range, live) => {
        const cmp = ReportsPage._compare.statement_of_activities;
        const qs = `start_date=${range.start}&end_date=${range.end}${cmp ? '&compare=prior_year' : ''}${ReportsPage._basisQs(live)}`;
        const d = await API.get(`/reports/statement-of-activities?${qs}`);
        const t = d.totals;
        const pt = cmp && d.prior ? d.prior.totals : {};
        const cols = cmp ? 6 : 4;
        const line = (label, w, r, tot, prior, style = '') => `<tr style="${style}"><td>${label}</td><td class="amount">${formatCurrency(w)}</td><td class="amount">${formatCurrency(r)}</td><td class="amount">${formatCurrency(tot)}</td>${cmp ? `<td class="amount">${formatCurrency(prior || 0)}</td><td class="amount">${formatCurrency((tot || 0) - (prior || 0))}</td>` : ''}</tr>`;
        // sub-accounts beneath their parents, a total per family (#416)
        const rows = (items, key) => {
            const tree = (d.tree || {})[key];
            if (!items.length && !(tree && tree.length)) return `<tr><td colspan="${cols}" style="color:var(--gray-400);">None</td></tr>`;
            return (tree || items).map(r => {
                const pad = 24 + 18 * (r.depth || 0);
                const label = escapeHtml(r.label || r.account_name);
                if (r.kind === 'heading') return `<tr class="pl-family"><td style="padding-left:${pad}px; font-weight:600;">${label}</td>${'<td></td>'.repeat(cols - 1)}</tr>`;
                const text = r.kind === 'direct' ? `<em>${label}</em>` : label;
                return line(`<span style="padding-left:${pad}px; display:inline-block;">${text}</span>`, r.without, key === 'expenses' ? 0 : r.with, r.total, r.prior_total, r.kind === 'total' ? 'font-weight:600;' : '');
            }).join('');
        };
        const head = (label) => `<tr><td><strong>${label}</strong></td>${'<td></td>'.repeat(cols - 1)}</tr>`;
        return `<div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">${ReportsPage.compareToggleHtml('statement_of_activities')}${ReportsPage._exportButtons('statement-of-activities', qs)}</div>
            <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(d.start_date)} &mdash; ${formatDate(d.end_date)}${cmp && d.prior ? ` · prior year ${formatDate(d.prior.start_date)} &mdash; ${formatDate(d.prior.end_date)}` : ''}${ReportsPage._basisWords(d)}</p>${ReportsPage._basisNote(d)}
            <div class="table-container"><table>
                <thead><tr><th scope="col"></th><th scope="col" class="amount">Without Donor Restrictions</th><th scope="col" class="amount">With Donor Restrictions</th><th scope="col" class="amount">Total</th>${cmp ? '<th scope="col" class="amount">Prior year</th><th scope="col" class="amount">Change</th>' : ''}</tr></thead>
                <tbody>
                    ${head('Revenue &amp; Support')}
                    ${rows(d.revenue, 'revenue')}
                    ${line('Total Revenue &amp; Support', t.revenue_without, t.revenue_with, t.revenue, pt.revenue, 'font-weight:600; background:var(--gray-50);')}
                    ${line('Net assets released from restrictions', d.releases.without, d.releases.with, 0, 0)}
                    ${head('Expenses')}
                    ${rows(d.expenses, 'expenses')}
                    ${line('Total Expenses', t.expenses, 0, t.expenses, pt.expenses, 'font-weight:600; background:var(--gray-50);')}
                    ${line('Change in Net Assets', t.change_without, t.change_with, t.change_total, pt.change_total, 'font-weight:700; font-size:15px; background:var(--primary-light);')}
                </tbody>
            </table></div>`;
    }, "Dates", false, { reportType: 'statement_of_activities', view: 'statement-of-activities', prefill, params: basisOpts.params, toolbar: basisOpts.toolbar });
};

ReportsPage.statementOfFinancialPosition = async function (prefill) {
    const basisOpts = ReportsPage._basisOpts(prefill);
    await ReportsPage.openPeriodModal("Statement of Financial Position", ReportsPage.defaultPeriod(), async (_period, params, live) => {
        const qs = `as_of_date=${params.as_of_date}${ReportsPage._basisQs(live)}`;
        ReportsPage._viewReturn['statement-of-financial-position'] = { ...ReportsPage._basisKeep(live), as_of_date: params.as_of_date };
        const d = await API.get(`/reports/statement-of-financial-position?${qs}`);
        const drillCall = (i) => escapeHtml(`ReportsPage.openDrillDown(${i.account_id},${JSON.stringify(i.account_name)},null,${JSON.stringify(params.as_of_date)},null,null,'statement-of-financial-position')`);
        const section = (items, pad = 24) => items.map(i => `<tr><td style="padding-left:${pad}px;">
                ${i.account_id ? `<a href="javascript:void(0)" style="color:var(--text-link); text-decoration:none;" onclick="${drillCall(i)}">${escapeHtml(i.account_name)}</a>` : escapeHtml(i.account_name)}
                </td><td class="amount">${formatCurrency(i.amount)}</td></tr>`).join('') || `<tr><td colspan="2" style="color:var(--gray-400);">None</td></tr>`;
        const sub = (label, v) => `<tr style="font-weight:600; background:var(--gray-50);"><td>${label}</td><td class="amount">${formatCurrency(v)}</td></tr>`;
        // Current / Fixed / Other Assets, Current / Long Term Liabilities (#390)
        const grouped = (side) => {
            const groups = (d.groups || {})[side];
            if (!groups || !groups.length) return section(d[side]);
            return groups.map(g => `<tr class="bs-group"><td style="padding-left:16px; font-weight:600;">${escapeHtml(g.heading)}</td><td></td></tr>`
                + section(g.lines, 36)
                + `<tr style="font-weight:600;"><td style="padding-left:16px;">Total ${escapeHtml(g.heading)}</td><td class="amount">${formatCurrency(d[g.total_key])}</td></tr>`).join('');
        };
        // a nonprofit's funds, beneath the total they add up to
        const funds = (side) => ((d.net_assets_by_fund || {})[side] || []).map(f => `<tr class="net-asset-fund"><td style="padding-left:24px;">${escapeHtml(f.label)}</td><td class="amount">${formatCurrency(f.amount)}</td></tr>`).join('');
        return `${ReportsPage._exportButtons('statement-of-financial-position', qs)}
            <p style="margin-bottom:12px; color:var(--gray-500);">As of ${formatDate(d.as_of_date)}${ReportsPage._basisWords(d)}</p>${ReportsPage._basisNote(d)}
            <div class="table-container"><table>
                <thead><tr><th scope="col">Account</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>
                    <tr><td><strong>Assets</strong></td><td></td></tr>${grouped('assets')}${sub('Total Assets', d.total_assets)}
                    <tr><td><strong>Liabilities</strong></td><td></td></tr>${grouped('liabilities')}${sub('Total Liabilities', d.total_liabilities)}
                    <tr><td><strong>Net Assets</strong></td><td></td></tr>${section(d.net_assets)}
                    ${sub('Net Assets Without Donor Restrictions', d.net_assets_without)}${funds('without')}
                    ${sub('Net Assets With Donor Restrictions', d.net_assets_with)}${funds('with')}
                    ${sub('Total Net Assets', d.total_net_assets)}
                    <tr style="font-weight:700; font-size:15px; background:var(--primary-light);"><td>Liabilities + Net Assets</td><td class="amount">${formatCurrency(d.total_liabilities_and_net_assets)}</td></tr>
                </tbody>
            </table></div>`;
    }, "As of", true, { reportType: 'statement_of_financial_position', view: 'statement-of-financial-position', prefill, params: basisOpts.params, toolbar: basisOpts.toolbar });
};

ReportsPage.fundBalances = async function (prefill) {
    await ReportsPage.openPeriodModal("Fund Balances", ReportsPage.defaultPeriod(), async (_period, range) => {
        const qs = `start_date=${range.start}&end_date=${range.end}`;
        const d = await API.get(`/reports/fund-balances?${qs}`);
        const keys = ['beginning', 'contributions', 'expenses', 'releases', 'ending', 'unreleased'];
        // A fund's name opens the fund's own P&L for the report's dates (R9),
        // with "Back to Fund Balances"; the Unassigned row has no class
        const name = (f) => f.class_id
            ? ReportsPage._rowLink(`ReportsPage.profitLossOfClass(${f.class_id},${JSON.stringify(f.class_name)},${JSON.stringify({ start_date: range.start, end_date: range.end })},'fund-balances', this)`, f.class_name, `class:${f.class_id}`)
            : escapeHtml(f.class_name);
        const row = (f, style = '') => `<tr style="${style}"><td>${name(f)}${f.donor_name ? `<div style="font-size:10px;color:var(--gray-500)">${escapeHtml(f.donor_name)}</div>` : ''}</td>${keys.map(k => `<td class="amount">${formatCurrency(f[k])}</td>`).join('')}</tr>`;
        const rows = d.funds.map(f => row(f)).join('') + (d.unassigned ? row(d.unassigned, 'font-style:italic') : '');
        return `${ReportsPage._exportButtons('fund-balances', qs)}
            <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(d.start_date)} &mdash; ${formatDate(d.end_date)} · restricted ${T('classes')} only</p>
            <div class="table-container"><table>
                <thead><tr>${ClassPick.head()}<th scope="col" class="amount">Beginning</th><th scope="col" class="amount">Contributions</th><th scope="col" class="amount">Spent</th><th scope="col" class="amount">Released</th><th scope="col" class="amount">Ending</th><th scope="col" class="amount" title="Spent but not yet released">Unreleased</th></tr></thead>
                <tbody>${rows || `<tr><td colspan="7" style="color:var(--gray-400);">No restricted ${T('classes')} yet</td></tr>`}</tbody>
                <tfoot>${row({ class_name: 'Total', ...d.totals }, 'font-weight:700; background:var(--gray-50);')}</tfoot>
            </table></div>`;
    }, "Dates", false, { reportType: 'fund_balances', view: 'fund-balances', prefill });
};

ReportsPage.functionalExpenses = async function (prefill) {
    const basisOpts = ReportsPage._basisOpts(prefill);
    await ReportsPage.openPeriodModal("Statement of Functional Expenses", ReportsPage.defaultPeriod(), async (_period, range, live) => {
        const cmp = ReportsPage._compare.functional_expenses;
        const qs = `start_date=${range.start}&end_date=${range.end}${cmp ? '&compare=prior_year' : ''}${ReportsPage._basisQs(live)}`;
        const d = await API.get(`/reports/functional-expenses?${qs}`);
        const keys = ['total', 'program', 'management', 'fundraising', 'unassigned'];
        const pt = cmp && d.prior ? d.prior.totals : {};
        const row = (label, r, style = '', prior = null) => { const pv = prior != null ? prior : (r.prior_total || 0); return `<tr style="${style}"><td>${label}</td>${keys.map(k => `<td class="amount">${formatCurrency(r[k])}</td>`).join('')}${cmp ? `<td class="amount">${formatCurrency(pv)}</td><td class="amount">${formatCurrency(r.total - pv)}</td>` : ''}</tr>`; };
        const rows = d.rows.map(r => row(accountLabel(r, r.account_name, ' '), r)).join('');
        const programs = d.programs.length ? `<h4 style="margin:12px 0 4px;font-size:12px;">Program services by program</h4>
            <div class="table-container"><table><thead><tr><th scope="col">Program</th><th scope="col" class="amount">Amount</th></tr></thead>
            <tbody>${d.programs.map(p => `<tr><td>${escapeHtml(p.class_name)}</td><td class="amount">${formatCurrency(p.amount)}</td></tr>`).join('')}</tbody></table></div>` : '';
        return `<div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">${ReportsPage.compareToggleHtml('functional_expenses')}${ReportsPage._exportButtons('functional-expenses', qs)}</div>
            <p style="margin-bottom:12px; color:var(--gray-500);">${formatDate(d.start_date)} &mdash; ${formatDate(d.end_date)}${cmp && d.prior ? ` · prior year ${formatDate(d.prior.start_date)} &mdash; ${formatDate(d.prior.end_date)}` : ''}${d.totals.unassigned ? ` · <span style="color:var(--danger)">${formatCurrency(d.totals.unassigned)} still unassigned — run an allocation rule</span>` : ''}${ReportsPage._basisWords(d)}</p>${ReportsPage._basisNote(d)}
            <div class="table-container"><table>
                <thead><tr><th scope="col">Expense</th><th scope="col" class="amount">Total</th><th scope="col" class="amount">Program</th><th scope="col" class="amount">Management</th><th scope="col" class="amount">Fundraising</th><th scope="col" class="amount">Unassigned</th>${cmp ? '<th scope="col" class="amount">Prior year</th><th scope="col" class="amount">Change</th>' : ''}</tr></thead>
                <tbody>${rows || `<tr><td colspan="${cmp ? 8 : 6}" style="color:var(--gray-400);">No expenses in this period</td></tr>`}</tbody>
                <tfoot>${row('Total', d.totals, 'font-weight:700; background:var(--gray-50);', pt.total || 0)}</tfoot>
            </table></div>${programs}`;
    }, "Dates", false, { reportType: 'functional_expenses', view: 'functional-expenses', prefill, params: basisOpts.params, toolbar: basisOpts.toolbar });
};

// Refresh reports automatically (#482): the open report runs again after a
// change in the books made here, after one made in another window or tab of
// the same books (the API client's message, slowbooks-books), and when the
// window comes back to the front after a while away (another program, or
// another device, may have changed them). ReportsPage._changed asks the
// preference and whether a report is showing.
(function () {
    if (typeof window === 'undefined' || typeof window.addEventListener !== 'function') return;
    window.addEventListener('slowbooks:books-changed', () => ReportsPage._changed());
    try {
        if (typeof BroadcastChannel === 'function') {
            const channel = new BroadcastChannel('slowbooks-books');
            channel.onmessage = (e) => {
                // this window's own change, heard back: the event above
                // already ran it, and a write that redraws its own report
                // (Reclassify's Move) has dropped that rerun on purpose
                if (e.data && e.data.from && typeof API !== 'undefined' && e.data.from === API._windowId) return;
                const mine = (() => { try { return localStorage.getItem('slowbooks_company') || ''; } catch (err) { return ''; } })();
                if (!e.data || (e.data.company || '') === mine) ReportsPage._changed();
            };
        }
    } catch (e) { /* no channel */ }
    let away = 0;
    const left = () => { away = Date.now(); };
    const back = () => {
        if (away && Date.now() - away > 1000) ReportsPage._changed();
        away = 0;
    };
    window.addEventListener('blur', left);
    window.addEventListener('focus', back);
    document.addEventListener('visibilitychange', () => (document.hidden ? left() : back()));
})();

// Estimate Closing Rate (#795): estimates dated in the period, won (accepted
// or converted), lost and open, by count and dollars, per customer and per
// job type. The closing rate is won ÷ (won + lost); open bids count neither way.
ReportsPage.estimateClosingRate = async function (prefill) {
    let customers = [], jobs = [];
    // every customer, inactive ones too: a past bid's customer may be gone
    try { customers = (await API.get('/customers?tree=1')).map(c => ({ ...c, name: customerLabel(c) })); } catch (e) { customers = []; }
    try { jobs = await API.get('/jobs?include_inactive=true'); } catch (e) { jobs = []; }
    const params = {};
    if (prefill && prefill.customer_id) params.customer_id = prefill.customer_id;
    if (prefill && prefill.job_type) params.job_type = prefill.job_type;
    // Before sales tax: the dollars as the bid amounts (subtotal and markups,
    // no tax); rides on the address, the exports and a saved report
    const taxOff = !!(prefill && ['true', '1', true].includes(prefill.before_tax));
    if (taxOff) params.before_tax = 'true';
    const types = [...new Set(jobs.map(j => (j.job_type || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
    const opt = (v, label, cur) => `<option value="${escapeHtml(String(v))}" ${String(cur || '') === String(v) ? 'selected' : ''}>${escapeHtml(label)}</option>`;
    const toolbar = `<div class="form-group">
            <label for="ecr-customer">${T('Customer')}</label>
            <select id="ecr-customer" onchange="ReportsPage.setParam('customer_id', this.value)">
                ${opt('', 'All', params.customer_id)}${customers.map(c => opt(c.id, c.name, params.customer_id)).join('')}
            </select>
        </div>
        <div class="form-group">
            <label for="ecr-job-type">${T('Job')} type</label>
            <select id="ecr-job-type" data-no-search onchange="ReportsPage.setParam('job_type', this.value)">
                ${opt('', 'All', params.job_type)}${types.map(t => opt(t, t, params.job_type)).join('')}${opt('No job type', Terms.text('No job type'), params.job_type)}
            </select>
        </div>
        <div class="form-group">
            <label style="display:flex; align-items:center; gap:6px; font-weight:400;">
                <input type="checkbox" id="ecr-before-tax" ${taxOff ? 'checked' : ''} onchange="ReportsPage.setParam('before_tax', this.checked ? 'true' : '')">
                Before sales tax
            </label>
        </div>`;
    await ReportsPage.openPeriodModal('Estimate Closing Rate', ReportsPage.defaultPeriod(), async (_period, range, p) => {
        const qs = new URLSearchParams({ start_date: range.start, end_date: range.end });
        if (p.customer_id) qs.set('customer_id', p.customer_id);
        if (p.job_type) qs.set('job_type', p.job_type);
        if (p.before_tax) qs.set('before_tax', 'true');
        const data = await API.get(`/reports/estimate-closing-rate?${qs}`);
        const m = ReportsPage._money;
        const pct = (v) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(1)}%`);
        const days = (v) => (v === null || v === undefined ? '—' : Number(v).toFixed(1));
        const cells = (r) => `<td class="amount">${r.sent_count}</td><td class="amount">${m(r.sent_amount)}</td>
            <td class="amount">${r.won_count}</td><td class="amount">${m(r.won_amount)}</td>
            <td class="amount">${r.lost_count}</td><td class="amount">${m(r.lost_amount)}</td>
            <td class="amount">${r.open_count}${r.expired_count ? ` <span style="color:var(--gray-500);">(${r.expired_count} expired)</span>` : ''}</td><td class="amount">${m(r.open_amount)}</td>
            <td class="amount">${pct(r.closing_rate)}</td><td class="amount">${pct(r.closing_rate_amount)}</td><td class="amount">${days(r.avg_days)}</td>`;
        const head = (first) => `<thead><tr><th scope="col">${first}</th><th scope="col" class="amount">Sent</th><th scope="col" class="amount">Sent $</th>
            <th scope="col" class="amount">Won</th><th scope="col" class="amount">Won $</th><th scope="col" class="amount">Lost</th><th scope="col" class="amount">Lost $</th>
            <th scope="col" class="amount">Open</th><th scope="col" class="amount">Open $</th><th scope="col" class="amount">Closing rate</th>
            <th scope="col" class="amount">Closing rate $</th><th scope="col" class="amount">Avg days to decision</th></tr></thead>`;
        const t = data.totals;
        const foot = `<tfoot><tr style="font-weight:700; background:var(--gray-50);"><td>Total</td>${cells(t)}</tr></tfoot>`;
        const grid = (title, first, rows) => `<h4 style="margin:14px 0 4px 0;">${title}</h4>
            <div class="table-container"><table>${head(first)}
                <tbody>${rows.map(r => `<tr><td>${escapeHtml(r.job_type === '' ? Terms.text(r.name) : r.name)}</td>${cells(r)}</tr>`).join('') || '<tr><td colspan="12" style="color:var(--gray-400);">No estimates dated in this period</td></tr>'}</tbody>
                ${foot}</table></div>`;
        const undated = t.undated ? ` ${t.undated} decided estimate${t.undated === 1 ? ' has' : 's have'} no decision date (decided before this report existed) and ${t.undated === 1 ? 'is' : 'are'} left out of the average.` : '';
        return `${ReportsPage._exportButtons('estimate-closing-rate', qs.toString())}
            <div style="font-size:11px; color:var(--gray-500); margin-bottom:8px;">Estimates dated ${escapeHtml(data.start_date)} — ${escapeHtml(data.end_date)}, by status today. ${data.before_tax ? 'Dollars are the estimates before sales tax (subtotal and markups).' : 'Dollars are the estimate totals, sales tax included.'}${undated} ${hint('Won is accepted or converted; the closing rate is won ÷ (won + lost), so open bids count neither way. Days run from the first time the estimate was emailed (else its date) to the decision.', 'Estimate Closing Rate')}</div>
            <div style="display:flex; gap:24px; margin-bottom:6px; font-size:13px;">
                <div><strong>${pct(t.closing_rate)}</strong> closing rate (${t.won_count} of ${t.won_count + t.lost_count} decided)</div>
                <div><strong>${pct(t.closing_rate_amount)}</strong> by dollars</div>
                <div><strong>${days(t.avg_days)}</strong> avg days to decision</div>
            </div>
            ${grid(`By ${T('Customer').toLowerCase()}`, T('Customer'), data.by_customer)}
            ${grid(`By ${T('Job').toLowerCase()} type`, `${T('Job')} type`, data.by_job_type)}`;
    }, "Dates", false, { reportType: 'estimate_closing_rate', view: 'estimate-closing-rate', prefill, params, toolbar, wide: true, spotlight: false });
};


// Books Check (#893): a row per subledger and its control account as of a
// date, PASS in green or the difference in the warning colour, the sentence
// under it, and each document behind a difference a link to its page (Back
// returns here, as from the agings' names).
ReportsPage._BOOKS_CHECK_PAGES = {
    invoice: '/invoices', bill: '/bills', payment: '/payments', bill_payment: '/bill-payments',
    credit_memo: '/credit-memos', vendor_credit: '/vendor-credits', deposit: '/deposits',
    journal: '/journal', pay_run: '/payroll', expense: '/expenses', cc_charge: '/cc-charges',
    job_cost: '/job-costs', customer: '/customers', vendor: '/vendors', job: '/jobs',
};
// The company's own words for an invoice, a customer and a job; for the
// rest the server's label (books_check.DOCUMENT_WORDS, the same table the
// PDF and the CSV print, #928), so the window and the files never differ.
ReportsPage._booksCheckKind = function (kind, label) {
    const own = { invoice: T('Invoice'), customer: T('Customer'), job: T('Job'), job_cost: `${T('Job')} cost` };
    const words = {
        credit_memo: 'Credit memo', bill: 'Bill', bill_payment: 'Bill payment', payment: 'Payment',
        vendor_credit: 'Vendor credit', deposit: 'Deposit', journal: 'Journal entry', pay_run: 'Pay run',
        expense: 'Expense', cc_charge: 'Card charge', vendor: 'Vendor', item: 'Item', account: 'Account',
    };
    // the server's label first (#950): it already carries the company's
    // words, and an invoice-kind document's own face (Invoice, Pledge, Sales
    // Receipt, Donation Receipt), which the company's word for "Invoice"
    // would overwrite
    return label || own[kind] || words[kind] || String(kind || '').replace(/_/g, ' ');
};
// The address a named document opens at; an item opens the Item List, an
// account the Chart of Accounts, a job-less row ("No job") opens nothing.
ReportsPage.booksCheckHref = function (doc) {
    if (doc.type === 'item') return '#/items';
    if (doc.type === 'account') return '#/accounts';
    const page = ReportsPage._BOOKS_CHECK_PAGES[doc.type];
    return page && doc.id !== null && doc.id !== undefined ? `#${page}/${doc.id}` : null;
};
ReportsPage.openBooksCheckDocument = function (href, from) {
    ReportsPage._leaveFrom(from);
    App.navigate(href);
};
ReportsPage.booksCheckBody = function (data) {
    const money = (v) => (v === null || v === undefined ? '—' : formatCurrency(v));
    const result = (r) => r.status === 'pass'
        ? '<strong style="color:var(--text-success);">PASS</strong>'
        : r.status === 'difference'
            // a problem with no money in it (an account of the wrong type,
            // #1456) has no difference figure: not "Difference $0.00"
            ? (r.difference === null || r.difference === undefined
                ? '<strong style="color:var(--text-warning);">Needs a look</strong>'
                : `<strong style="color:var(--text-warning);">Difference ${escapeHtml(formatCurrency(r.difference))}</strong>`)
            : '<span style="color:var(--gray-500);">Not checked</span>';
    const docRow = (r, d, i) => {
        const href = ReportsPage.booksCheckHref(d);
        const name = `${ReportsPage._booksCheckKind(d.type, d.type_label)}${d.number ? ` ${d.number}` : ''}`;
        const link = href
            ? ReportsPage._rowLink(`ReportsPage.openBooksCheckDocument(${JSON.stringify(href)}, this)`, name, `books:${r.key}:${d.type}:${d.id}:${i}`)
            : escapeHtml(name);
        return `<li>${link}${d.amount !== null && d.amount !== undefined ? ` <span class="amount">${escapeHtml(formatCurrency(d.amount))}</span>` : ''} — <span style="color:var(--gray-500);">${escapeHtml(d.why)}</span></li>`;
    };
    const rows = data.rows.map(r => `<tr class="books-check-row books-check-${escapeHtml(r.status)}" data-check="${escapeHtml(r.key)}">
            <td><strong>${escapeHtml(r.name)}</strong>
                <div style="font-size:12px; color:var(--gray-500); margin-top:2px;">${escapeHtml(r.sentence)}</div>
                ${r.documents.length ? `<ul class="books-check-documents" style="font-size:12px; margin:4px 0 0 0; padding-left:18px;">${r.documents.map((d, i) => docRow(r, d, i)).join('')}${r.more_documents ? `<li>… and ${r.more_documents} more</li>` : ''}</ul>` : ''}
                ${r.key.startsWith('update_') ? `<div style="font-size:12px; margin-top:4px;">${ReportsPage._rowLink("ReportsPage.openBooksCheckDocument('#/reports/books-check-update', this)", 'Open the whole list', `books:${r.key}:all`)}</div>` : ''}</td>
            <td class="amount">${r.subledger_label ? money(r.subledger) : ''}</td>
            <td class="amount">${r.control_label ? money(r.control) : ''}</td>
            <td class="amount">${result(r)}</td>
        </tr>`).join('');
    const ok = !data.differences;
    return `${ReportsPage._exportButtons('books-check', `as_of=${data.as_of}`)}
        <p style="margin-bottom:6px; color:var(--gray-500);">As of ${formatDate(data.as_of)}: each row compares two figures as they stood at the end of that day. Accrual basis, except the row about the cash basis.</p>
        <p class="books-check-summary" style="margin-bottom:12px; font-weight:600; color:${ok ? 'var(--text-success)' : 'var(--text-warning)'};">${escapeHtml(data.summary)}</p>
        <div class="table-container"><table>
            <thead><tr><th scope="col">Check</th><th scope="col" class="amount">Subledger</th><th scope="col" class="amount">Control account</th><th scope="col" class="amount">Result</th></tr></thead>
            <tbody>${rows}</tbody>
        </table></div>`;
};
ReportsPage.booksCheck = async function (prefill) {
    await ReportsPage.openPeriodModal('Books Check', ReportsPage.defaultPeriod(), async (_period, params) => {
        const data = await API.get(`/reports/books-check?as_of=${params.as_of_date}`);
        return ReportsPage.booksCheckBody(data);
    }, 'As Of', true, { view: 'books-check', prefill });
};

// What the update from an older version corrected (#1843): every document,
// account and item, with what it said and what it says now. Those stored as
// paid with no payment on record have a list of their own, first.
ReportsPage.booksCheckUpdateRow = function (c) {
    const href = ReportsPage.booksCheckHref({ type: c.type, id: c.document_id });
    const name = `${c.type_label}${c.number ? ` ${c.number}` : ''}`;
    const link = href && c.document_id !== null
        ? ReportsPage._rowLink(`ReportsPage.openBooksCheckDocument(${JSON.stringify(href)}, this)`, name, `update:${c.id}`)
        : escapeHtml(name);
    // a count a later update put back says so beside what it says now
    const cell = (which) => c.figures.map(f => `${escapeHtml(f.label)}: ${escapeHtml(f[which])}${which === 'now' && f.note ? ` (${escapeHtml(f.note)})` : ''}`).join('<br>');
    return `<tr>
        <td>${link}</td>
        <td style="white-space:nowrap">${c.date ? formatDate(c.date) : ''}</td>
        <td>${cell('was')}</td>
        <td>${cell('now')}</td>
    </tr>`;
};
ReportsPage.booksCheckUpdate = async function () {
    ReportsPage.setAddress('books-check-update', {});
    const path = '/reports/books-check/update';
    const done = await API.get(path);
    const unpaid = done.paid_with_nothing_behind;
    const read = (behind, count) => (count ? listSource(`/reports/books-check/update/changes?paid_with_nothing_behind=${behind}`) : null);
    // both read before either is drawn: a list reads its later pages once
    // its box is in the document
    const [first, others] = await Promise.all([read(true, unpaid), read(false, done.changed - unpaid)]);
    const list = (id, heading, source, count) => (source ? `<h3 id="${id}-h" style="margin:16px 0 8px;font-size:14px;">${escapeHtml(heading)} (${count.toLocaleString('en-US')})</h3>
            ${listViewHtml({
                id,
                name: heading.toLowerCase(),
                labelledBy: `${id}-h`,
                columns: [{ label: 'Record', key: 'number' }, { label: 'Date', key: 'date' }, 'It said', 'It says now'],
                sort: { id, column: null },
                items: source.rows,
                source,
                row: ReportsPage.booksCheckUpdateRow,
            })}` : '');
    // what it did to the counts of items, as Books Check says it
    const about = (done.about_items || []).map(said => `<p style="margin-bottom:6px;">${escapeHtml(said)}</p>`).join('');
    const body = done.changed
        ? `<p style="margin-bottom:6px;">${escapeHtml(`The update to ${done.version} set these stored figures to what the payments, credits, entries and stock movements behind them make them. An older version had left them out of step. Nothing in the ledger changed.`)}</p>
            ${about}
            ${list('books-update-unpaid', 'Stored as paid, with no payment on record', first, unpaid)}
            ${list('books-update-others', 'Other figures corrected', others, done.changed - unpaid)}`
        : `<div class="empty-state"><p>The update found every stored figure right.${about ? '' : ' There is nothing to list.'}</p></div>${about}`;
    openModal('Corrected by the Update', `${body}
        <div class="form-actions">${ReportsPage._backButton('books-check', {})}
            <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`, { wide: true });
};
