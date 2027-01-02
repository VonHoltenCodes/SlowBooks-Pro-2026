/**
 * App shell — the left-panel Navigator (the icon sidebar everyone
 * remembers from QuickBooks) plus hash-based routing to each page.
 */

const App = {
    routes: {
        '/':              { page: 'dashboard',       label: 'Dashboard',          render: () => DashboardPage.render() },
        '/customers':     { page: 'customers',       label: 'Customer Center',    render: () => CustomersPage.render() },
        // A customer's or a vendor's page (a dialog over its list) has an
        // address of its own (#238, R8 review): a report opened from the
        // page comes Back to the page, not the list, and a reload keeps it.
        // The list row and the report rows go there (App.documentAddress).
        '/customers/:id': { page: 'customers',       label: 'Customer',           document: true, render: (id) => App.withDocument(() => CustomersPage.render(), () => CustomersPage.showDetails(id)) },
        '/jobs':          { page: 'jobs',            label: 'Jobs',               render: () => JobsPage.render() },
        '/jobs/:id':      { page: 'jobs',            label: 'Job',                render: (id, query) => JobsPage.renderDetail(id, query) },
        '/job-costs':     { page: 'job-costs',       label: 'Job Cost Entries',   render: () => JobCostsPage.render() },
        // A posting's own page where it has one (#241): the drill-down and
        // the register link a job cost, a pay run, a credit memo, an in-kind
        // gift, a release or an allocation to the document over its list.
        '/job-costs/:id': { page: 'job-costs',       label: 'Job Cost Entry',     document: true, render: (id) => App.withDocument(() => JobCostsPage.render(), () => JobCostsPage.view(id)) },
        '/releases':      { page: 'releases',        label: 'Releases from Restriction', nonprofit: true, render: () => ReleasesPage.render() },
        '/releases/:id':  { page: 'releases',        label: 'Release from Restriction', nonprofit: true, document: true, render: (id) => App.withDocument(() => ReleasesPage.render(), () => ReleasesPage.view(id)) },
        '/functional-allocations': { page: 'functional-allocations', label: 'Functional Allocations', nonprofit: true, render: () => AllocationsPage.render() },
        '/functional-allocations/:id': { page: 'functional-allocations', label: 'Functional Allocation', nonprofit: true, document: true, render: (id) => App.withDocument(() => AllocationsPage.render(), () => AllocationsPage.view(id)) },
        '/vendors':       { page: 'vendors',         label: 'Vendor Center',      render: () => VendorsPage.render() },
        '/vendors/:id':   { page: 'vendors',         label: 'Vendor',             document: true, render: (id) => App.withDocument(() => VendorsPage.render(), () => VendorsPage.showDetails(id)) },
        '/items':         { page: 'items',           label: 'Item List',          render: () => ItemsPage.render() },
        '/invoices':      { page: 'invoices',        label: 'Create Invoices',    render: () => InvoicesPage.render() },
        // A posting's own address (#/invoices/12, #/deposits/31): the bank
        // register and the report drill-downs link each line to the document
        // behind it (app/services/bank_register.py source_link), and every
        // link but a vendor credit's said "Page not found" (explore 2.17.3).
        // The document opens over its list (App.withDocument); a card charge
        // or a transfer opens as its journal entry.
        '/invoices/:id':      { page: 'invoices',   label: 'Invoice',       document: true, render: (id) => App.withDocument(() => InvoicesPage.render(), () => InvoicesPage.view(id)) },
        '/sales-receipts': { page: 'sales-receipts', label: 'Enter Sales Receipts', render: () => SalesReceiptsPage.render() },
        '/in-kind-gifts': { page: 'in-kind-gifts',   label: 'In-Kind Gifts',      nonprofit: true, render: () => InKindPage.render() },
        '/in-kind-gifts/:id': { page: 'in-kind-gifts', label: 'In-Kind Gift',     nonprofit: true, document: true, render: (id) => App.withDocument(() => InKindPage.render(), () => InKindPage.view(id)) },
        '/estimates':     { page: 'estimates',       label: 'Create Estimates',   render: () => EstimatesPage.render() },
        '/collections':   { page: 'collections',    label: 'Collections',        render: () => CollectionsPage.render() },
        '/payments':      { page: 'payments',        label: 'Receive Payments',   render: () => PaymentsPage.render() },
        '/payments/:id':      { page: 'payments',   label: 'Payment',       document: true, render: (id) => App.withDocument(() => PaymentsPage.render(), () => PaymentsPage.view(id)) },
        '/banking':       { page: 'banking',         label: 'Bank Accounts',      render: () => BankingPage.render() },
        '/banking/:id':   { page: 'banking',         label: 'Register',           render: (id, query) => BankingPage.renderRegister(id, query), mount: () => BankingPage.mountRegister() },
        '/banking/transfers/:id': { page: 'banking', label: 'Transfer',     document: true, render: (id) => App.withDocument(() => BankingPage.render(), () => JournalPage.view(id)) },
        '/accounts':      { page: 'accounts',        label: 'Chart of Accounts',  render: () => App.renderAccounts() },
        // A class's own page and the Classes list (#234): the period, the
        // tab and the Show choice ride in the query, so a reload, a bookmark
        // or Back reproduces the page (docs/dev/report-views.md).
        '/classes':       { page: 'classes',         label: 'Classes',            render: (_id, query) => ClassesPage.render(query) },
        '/classes/:id':   { page: 'classes',         label: 'Class',              render: (id, query) => ClassesPage.renderDetail(id, query) },
        '/reports':       { page: 'reports',         label: 'Report Center',      render: () => ReportsPage.render() },
        // A report view's own address (#/reports/profit-loss?start_date=…,
        // #/reports/account-transactions?account_id=…): the Report Center is
        // the page, and the view opens over it from the query, as a document
        // opens over its list. Which views exist, and what each takes, is
        // ReportsPage._VIEWS (docs/dev/report-views.md).
        '/reports/:view': { page: 'reports',         label: 'Report',             render: (view, query) => App.withDocument(() => ReportsPage.render(), () => ReportsPage.openView(view, query)) },
        '/settings':      { page: 'settings',        label: 'Company Settings',   render: () => SettingsPage.render() },
        // Automatic Emails (#1680): reached from Settings, so it lights that
        // entry; the second address is who gets one kind. Listed after
        // '/settings', which stays the page's own address (App.pageUnder).
        '/automatic-emails': { page: 'settings',     label: 'Automatic Emails',   render: () => AutomaticEmails.render() },
        '/automatic-emails/:id': { page: 'settings', label: 'Automatic Emails',   render: (kind) => AutomaticEmails.renderKind(kind) },
        '/iif':           { page: 'iif',             label: 'Interoperability',   render: () => IIFPage.render() },
        '/quick-entry':   { page: 'quick-entry',     label: 'Quick Entry',        render: () => App.renderQuickEntry(), mount: () => () => PendingFiles.discard() },
        // Phase 1: Foundation
        '/audit':         { page: 'audit',           label: 'Audit Log',          render: () => AuditPage.render() },
        // Phase 2: Accounts Payable
        '/purchase-orders': { page: 'purchase-orders', label: 'Purchase Orders',  render: () => PurchaseOrdersPage.render() },
        '/bills':         { page: 'bills',           label: 'Bills',              render: () => BillsPage.render() },
        '/bill-entry':    { page: 'bill-entry',      label: 'Bill Quick Entry',   render: () => BillQuickEntry.render(), mount: () => BillQuickEntry.mount() },
        '/bills/:id':         { page: 'bills',      label: 'Bill',          document: true, render: (id) => App.withDocument(() => BillsPage.render(), () => BillsPage.view(id)) },
        '/bill-payments/:id': { page: 'bills',      label: 'Bill Payment',  document: true, render: (id) => App.withDocument(() => BillsPage.render(), () => BillsPage.viewPayment(id)) },
        '/credit-memos':  { page: 'credit-memos',    label: 'Credit Memos',       render: () => CreditMemosPage.render() },
        '/credit-memos/:id': { page: 'credit-memos', label: 'Credit Memo',        document: true, render: (id) => App.withDocument(() => CreditMemosPage.render(), () => CreditMemosPage.view(id)) },
        '/vendor-credits':{ page: 'vendor-credits',  label: 'Vendor Credits',     render: () => VendorCreditsPage.render() },
        '/vendor-credits/:id': { page: 'vendor-credits', label: 'Vendor Credit',  document: true, render: (id) => App.withDocument(() => VendorCreditsPage.render(), () => VendorCreditsPage.view(id)) },
        // Phase 3: Productivity
        '/memorized':     { page: 'memorized',       label: 'Memorized Transactions', render: () => MemorizedPage.render() },
        // Recurring Invoices is folded into Memorized Transactions (#1319):
        // the sidebar has the one entry, and this page, at the address it
        // always had, lights it and is reached from that page. Listed after
        // '/memorized', which stays the page's own address (App.pageUnder).
        '/recurring':     { page: 'memorized',       label: 'Recurring Invoices', render: () => RecurringPage.render() },
        '/batch-payments': { page: 'batch-payments', label: 'Batch Payments',     render: () => BatchPaymentsPage.render() },
        // Phase 4: CSV Import/Export
        '/csv':           { page: 'csv',             label: 'CSV Import/Export',  render: () => App.renderCSV() },
        // Phase 5: Advanced Integration
        '/tax':           { page: 'tax',             label: 'Tax Reports',        render: () => TaxPage.render() },
        '/tax/lines':     { page: 'tax',             label: 'Tax Lines',          render: () => TaxLinesPage.render() },
        // Sales tax on a page of its own (#1830): what is owed, the payments, Pay Sales Tax
        '/sales-tax':     { page: 'sales-tax',       label: 'Sales Tax',          render: () => SalesTaxPage.render() },
        // Phase 6: Ambitious
        '/companies':     { page: 'companies',       label: 'Companies',          render: () => CompaniesPage.render() },
        // Many companies from one sheet (#1961)
        '/companies/bulk': { page: 'companies',      label: 'New Companies from a Spreadsheet', render: () => CompanyBulkPage.render() },
        '/employees':     { page: 'employees',       label: 'Employees',          render: () => EmployeesPage.render() },
        '/payroll':       { page: 'payroll',         label: 'Payroll',            render: () => PayrollPage.render() },
        '/payroll/:id':   { page: 'payroll',         label: 'Pay Run',            document: true, render: (id) => App.withDocument(() => PayrollPage.render(), () => PayrollPage.view(id)) },
        // Tier 1/2/3: Payroll & HR
        '/hr/onboarding':   { page: 'hr-onboarding',   label: 'Onboarding',       render: () => OnboardingPage.render() },
        '/hr/time-entries': { page: 'hr-time-entries', label: 'Time Entries',      render: () => TimeEntriesPage.render() },
        '/hr/pto':          { page: 'hr-pto',           label: 'Time Off',         render: () => PTOPage.render() },
        '/hr/benefits':     { page: 'hr-benefits',     label: 'Benefits',          render: () => BenefitsPage.render() },
        // Earnings types and the payroll register (#1690)
        '/hr/earnings-types': { page: 'hr-earnings',   label: 'Earnings Types',    render: () => EarningsTypesPage.render() },
        '/payroll/register': { page: 'payroll',        label: 'Payroll Register',  render: () => PayrollRegisterPage.render(), mount: () => PayrollRegisterPage.mount() },
        // Union Payroll (#1654): the locals, a local, a rate sheet
        '/hr/union':        { page: 'hr-union',        label: 'Union Payroll',     render: () => UnionPage.render() },
        '/hr/union/:id':    { page: 'hr-union',        label: 'Union Local',       render: (id) => UnionPage.renderLocal(id) },
        '/hr/union/sheets/:id': { page: 'hr-union',    label: 'Rate Sheet',        render: (id) => UnionPage.renderSheet(id) },
        '/hr/union/certified/:id': { page: 'hr-union', label: 'Certified Payroll', render: (id) => CertifiedPayrollPage.render(id) },
        // Local Taxes (#1691): the jurisdictions and the quarterly report
        '/hr/local-taxes':  { page: 'hr-local-tax',    label: 'Local Taxes',       render: () => LocalTaxPage.render() },
        '/hr/deductions':   { page: 'hr-deductions',   label: 'Garnishments',      render: () => DeductionsPage.render() },
        '/hr/tax-forms':    { page: 'hr-tax-forms',    label: 'Tax Forms',         render: () => TaxFormsPage.render() },
        // Brokerage (#1696): a Real Estate company's deals, agents and plans
        '/brokerage/deals':     { page: 'brokerage-deals',  label: 'Deals',            realEstate: true, render: () => BrokeragePage.renderDeals() },
        '/brokerage/deals/:id': { page: 'brokerage-deals',  label: 'Deal',             realEstate: true, posting: true, render: (id) => BrokeragePage.renderDeal(id) },
        '/brokerage/agents':    { page: 'brokerage-agents', label: 'Agents',           realEstate: true, render: () => BrokeragePage.renderAgents() },
        '/brokerage/plans':     { page: 'brokerage-plans',  label: 'Commission Plans', realEstate: true, render: () => BrokeragePage.renderPlans() },
        '/brokerage/trust':     { page: 'brokerage-trust',  label: 'Trust Accounts',   realEstate: true, render: () => BrokeragePage.renderTrust() },
        '/brokerage/trust/:id': { page: 'brokerage-trust',  label: 'Trust Account',    realEstate: true, posting: true, render: (id) => BrokeragePage.renderTrustAccount(id) },
        '/reseller-permits':{ page: 'reseller-permits',label: 'Reseller Permits', render: () => ResellerPermitsPage.render() },
        // Phase 9: Analytics (real-time business intelligence)
        '/analytics':     { page: 'analytics',       label: 'Analytics & AI',     render: () => AnalyticsPage.render() },
        // Phase 9: Forum Bug Fixes & Missing Features
        '/journal':       { page: 'journal',         label: 'Journal Entries',    render: () => JournalPage.render() },
        '/journal/:id':       { page: 'journal',    label: 'Journal Entry', document: true, render: (id) => App.withDocument(() => JournalPage.render(), () => JournalPage.view(id)) },
        '/deposits':      { page: 'deposits',        label: 'Make Deposits',      render: () => DepositsPage.render() },
        '/deposits/:id':      { page: 'deposits',   label: 'Deposit',       document: true, render: (id) => App.withDocument(() => DepositsPage.render(), () => DepositsPage.view(id)) },
        // The Check Register page is the Banking register now (2.10); old bookmarks land there.
        // (replaceState: Back from Banking must not land on the alias, which would send it forward again;
        // the entry keeps its state, so Back still knows what is behind it)
        '/check-register': { page: 'banking',         label: 'Bank Accounts',      render: () => { history.replaceState(history.state, '', '#/banking'); App.navigate('#/banking'); return ''; } },
        '/cc-charges':    { page: 'cc-charges',      label: 'CC Charges',         render: () => CCChargesPage.render() },
        '/cc-charges/:id':    { page: 'cc-charges', label: 'CC Charge',     document: true, render: (id) => App.withDocument(() => CCChargesPage.render(), () => JournalPage.view(id)) },
        '/expenses':      { page: 'expenses',        label: 'Enter Expenses',     render: () => ExpensesPage.render() },
        '/expenses/:id':      { page: 'expenses',   label: 'Expense',       document: true, render: (id) => App.withDocument(() => ExpensesPage.render(), () => ExpensesPage.showDetail(id)) },
        // Phase 10: Quick Wins + Medium Effort Features
        '/budgets':       { page: 'budgets',         label: 'Budget vs Actual',   render: () => BudgetsPage.render() },
        '/bank-rules':    { page: 'bank-rules',      label: 'Bank Rules',         render: () => BankRulesPage.render() },
        '/fixed-assets':  { page: 'fixed-assets',    label: 'Fixed Assets',       render: () => FixedAssetsPage.render() },
        // Property Management (#1631, leases.js): a Real Estate company's
        '/leases':        { page: 'leases',          label: 'Leases',             realEstate: true, render: () => LeasesPage.render() },
        '/rent-roll':     { page: 'rent-roll',       label: 'Rent Roll',          realEstate: true, render: () => RentRollPage.render() },
        '/migrate':       { page: 'migrate',         label: 'Migrate Data',       render: () => MigrationPage.render() },
        '/xero-import':   { page: 'migrate',         label: 'Migrate Data',       render: () => MigrationPage.render('xero') },
        '/myob-import':   { page: 'migrate',         label: 'Migrate Data',       render: () => MigrationPage.render('myob') },
        '/opening-balances': { page: 'opening-balances', label: 'Opening Balances', render: () => OpeningBalancesPage.render() },
    },

    // A document over its list: the list is the page, and the document opens
    // in the dialog once the page is in place. One that cannot be opened
    // (gone since the link was made) says so over the list.
    async withDocument(list, open) {
        // opened over the page in view (App.openOver): its list isn't drawn
        const over = App._openOver;
        App._openOver = null;
        // the move this document belongs to (App.navigate): one overtaken
        // while its list loaded opens nothing over the page moved to since
        const seq = App._navSeq;
        const html = over ? '' : await list();
        setTimeout(() => {
            if (App._overtaken(seq)) return;
            // the dialog about to open is the address's own, over the list
            // (App.dialogClosed) — or over the page it was opened from
            App._dialogUnder = over ? (location.hash || '#/') : App.pageUnder(location.hash);
            Promise.resolve().then(open)
                .then(() => {
                    if (over) App.documentAddress(over);
                    // the dialog's address is the bar's: Back stays live over
                    // it (App.editingDialog); and Back to a page left by one
                    // of its row links (a customer's page, an invoice) puts
                    // focus back on the link, as a report's row has it, once
                    // the dialog's own first focus has gone by
                    App.dialogAddressed();
                    if (history.state && history.state.focus) setTimeout(() => ReportsPage._refocusRow($('#modal-body')), 0);
                })
                .catch(err => toast(err.message || 'Could not open this document', 'error'));
        }, 0);
        return html;
    },

    // A document a row of the page in view links to (a register line's
    // posting), opened over that page as a list row opens its own, instead
    // of going to the document's address: that draws the document's whole
    // list first (for a journal entry, every entry in the company, minutes
    // on years of imported history) and leaves the list behind when the
    // dialog closes. Returns false when it opened the document, so an
    // onclick can cancel the link; a modified click (new tab) or an address
    // that isn't a document's follows the link as before.
    openOver(event, href) {
        if (event && (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) return true;
        const hash = String(href || '').replace(/^\//, '');
        const { path, query } = App.parseHash(hash);
        const { route, param } = App.matchRoute(path);
        if (!route || !route.document || param === null) return true;
        App._openOver = hash;
        Promise.resolve(route.render(param, query)).catch(err => {
            App._openOver = null;
            toast(err.message || 'Could not open this document', 'error');
        });
        return false;
    },

    // A dialog that is a document (a customer's page opened from its list
    // row): its address goes on the bar as a history entry of its own,
    // recording where it was pushed from as App.navigate does, so Back
    // from a report opened on the page returns to the page, and Back from
    // the page to the list. Nothing happens when the address is already
    // there (the page opened through its route).
    documentAddress(hash) {
        const here = location.hash || '#/';
        if (here !== hash) {
            history.pushState(App.entryState(here), '', hash);
            App._dialogUnder = App._dialogUnder || here;
        }
        App.dialogAddressed();  // the open dialog's own: Back stays live over it
    },

    // The app moving on after one of its own actions (a save, a void, a
    // mark-as-sent): the dialog closes with the address kept and the page
    // is redrawn from it, so a document opened by its address comes back
    // updated and a customer's page comes back after an edit from it. Not
    // a dismissal: see closeModal (NEW-23 review).
    // Resolves once the page is drawn again (App.navigate), so a caller
    // that awaits it reads the new page. It used to return nothing: an
    // `await App.refresh()` waited for nothing and read the page the move
    // was about to replace (#1437).
    refresh() {
        // opened over another page (App.openOver, a register line): that
        // page is redrawn and the document comes back over it, not over
        // its own list
        const doc = location.hash || '#/';
        const under = App._dialogUnder;
        if (under && under !== doc && under !== App.pageUnder(doc)) {
            closeModal();
            return Promise.resolve(App.navigate(location.hash)).then(() => { App.openOver(null, doc); });
        }
        closeModal({ keepAddress: true });
        return App.navigate(location.hash);
    },

    // ---- A dialog with an address of its own (NEW-30 review) --------------
    // The router puts a dialog's address on the bar three ways: a document
    // route (App.withDocument: #/invoices/12 over the list), a customer's or
    // vendor's page (App.documentAddress) and a report view
    // (ReportsPage.setAddress). Each marks the open dialog with that address;
    // openModal clears the mark, so a plain form (New Invoice, Edit Customer,
    // a Settings form) opened over the page, or over an addressed dialog,
    // carries none. Back is inert over such a form: the button sits under
    // the overlay and the chord does nothing, since a Back that discarded a
    // half-typed form would be worse than none; the user closes the form
    // first. Over an addressed dialog Back stays live: it is how a report, a
    // document or a page is left.
    dialogAddressed() {
        const m = $('#modal');
        if (m) m.dataset.address = location.hash || '#/';
        // the sidebar stays usable over a report or a document (a view,
        // not a form): the Open group's links and × reach it (W-22 /
        // NEW-159); syncBack sets and clears the class
        // An opener that puts its address on the bar first and opens next
        // (the statement picker, the 1099 summary: ReportsPage.setAddress,
        // then openModal): its mark survives the open for this task
        // (utils.js openModal reads _marking).
        App._marking = true;
        setTimeout(() => { App._marking = false; }, 0);
        App.addressShown();
        App.screenShown(null);  // the dialog's own screen, with its title (#336)
    },
    // A dialog is open over the page, whatever it holds; or `el` is in a
    // prompt drawn over everything (the closing-date password)
    dialogOpen(el) {
        const overlay = $('#modal-overlay');
        if (overlay && !overlay.classList.contains('hidden')) return true;
        return !!(el && el.closest && el.closest('[aria-modal="true"]'));
    },
    editingDialog() {
        const overlay = $('#modal-overlay'), m = $('#modal');
        if (!overlay || !m || overlay.classList.contains('hidden')) return false;
        return (m.dataset.address || '') !== (location.hash || '#/');
    },
    backAllowed() { return App.canGoBack() && !App.editingDialog(); },

    // ---- Back, within the app (macOS gate NEW-30) --------------------------
    // The Mac app's window has no Back of its own (no button, gesture or
    // menu item), so a hop with no "Back to …" of its own was one way. The
    // toolbar's Back and its shortcut (⌘[ on a Mac, Alt+← elsewhere) go
    // back through history, and only while an app page is behind:
    // history.length is no guide, it counts the entries ahead and the
    // desktop shell's own. Each entry the app pushes records the address it
    // was pushed from (history.state.from: App.navigate, App.documentAddress,
    // ReportsPage.setAddress); an entry a link made (a sidebar link's hash
    // change) is stamped the same way when the router first sees it, and
    // the session's first entry is stamped with nothing behind it. So `from`
    // says whether there is somewhere to go. (A replaceState elsewhere
    // should carry history.state along, or Back goes dark on that entry.)
    _here: null,   // the address shown, for the next stamp
    _nShown: 0,    // the entry shown: its place in the chain
    // What an entry of the app's records: the address it was pushed from
    // (from: Back and "Back to …" read it) and its place in the chain (n,
    // one more than the entry it follows), so a move away declined can
    // tell which way the entry it left lies (App.stayPut).
    entryState(from) { return { from, n: App._nShown + 1 }; },
    // A move away declined (the Settings leave guard, with edits unsaved):
    // the page still shows the entry it was on, so the history goes back to
    // that entry — behind, for a link's new entry (the browser had already
    // made it) or a Forward; ahead, for a Back — with nothing re-rendered or
    // closed on the way (_stay: the popstate and navigate handlers let it
    // pass). The entry's own state says what is behind it, so the toolbar's
    // Back stays as it was. (NEW-30 review, round 3.)
    _stay: false,
    stayPut() {
        const n = history.state && history.state.n;
        App._stay = true;
        setTimeout(() => { App._stay = false; }, 2000);  // never stuck
        if (typeof n === 'number' && n < App._nShown) history.forward(); else history.back();
    },
    isMac() { return typeof navigator !== 'undefined' && /Mac|iP(hone|ad|od)/.test(navigator.platform || ''); },
    // The desktop window (desktop_shim.js), where Ctrl+F (⌘F) opens Find
    // on this screen (find.js); in a browser it stays the browser's find
    // in page (#695).
    inDesktopShell() { return !!(window.SlowbooksDesktop && window.SlowbooksDesktop.inShell && window.SlowbooksDesktop.inShell()); },
    // The search box names its keys to a screen reader: Ctrl+K (⌘K) and /.
    // Ctrl+F (⌘F) was one in the desktop window until the window had a
    // find bar of its own; the bar's box names it now.
    labelSearchKeys() {
        const search = $('#global-search');
        if (!search) return;
        const mod = App.isMac() ? 'Meta' : 'Control';
        search.setAttribute('aria-keyshortcuts', `${mod}+K /`);
    },
    // What a toolbar button says about its shortcut: the hover reads
    // "Enter Bill (Alt+B)" — "(⌥B)" on a Mac, where Alt is Option — and a
    // screen reader hears the ARIA token, which stays Alt+B everywhere
    // (the way Back announces ⌘[ / Alt+←).
    shortcutAttrs(letter, name) {
        const shown = (App.isMac() ? '⌥' : 'Alt+') + letter;
        return `title="${escapeHtml(name)} (${shown})" aria-keyshortcuts="Alt+${letter}"`;
    },
    // What moved focus last: the keyboard (any key but a modifier held on
    // its own: a click then the Mac's ⌘[ Back is the keyboard's) or a
    // pointer (App.init keeps it). A text box matches :focus-visible on a
    // click as well as on Tab, so what keeps the keyboard's place in sight
    // — scrolls a control out from under Settings' save bar, a grid's
    // frozen parts, a table's edge — asks this and leaves a pointer's focus
    // where the pointer put it.
    _input: null,
    _MODIFIER_KEYS: ['Shift', 'Control', 'Alt', 'AltGraph', 'Meta', 'OS', 'Super', 'Hyper', 'Fn', 'FnLock', 'CapsLock'],
    keyboardFocus() { return App._input !== 'pointer'; },
    // A table wider than its container scrolls sideways in it, and
    // Chromium's focus leaves a stop partly in view where it is (32px of
    // it counts as in view): the Dispose button half cut at the edge. The
    // keyboard's stop is brought in whole, its ring and halo with it (its
    // scroll-margin); a pointer's focus stays where the pointer put it.
    // The P&L grid has its own (ReportsPage._gridReveal).
    // Printing a month grid (Budgets, Budget vs Actual: W-115): the print
    // rules in style.css need to know a frozen grid is on the page, and
    // whether it is in the open dialog. <body> carries that as classes for
    // as long as the page is being printed.
    pageWidth() {
        const page = $('#page-content');
        if (!page || !page.classList || !page.querySelector) return;
        page.classList.toggle('page-content--wide', !!page.querySelector('[data-page-wide]'));
        // a record list takes the window's height, its box scrolling under
        // held headings with the pager below (#1647, style.css)
        page.classList.toggle('page-content--list', !!page.querySelector('[data-list-view]'));
    },
    printClasses(printing) {
        if (typeof document === 'undefined' || !document.body) return;
        const grid = printing && document.querySelector('.table-container--frozen');
        const inDialog = printing && document.querySelector('#modal-overlay:not(.hidden) .table-container--frozen');
        document.body.classList.toggle('prints-month-grid', !!grid);
        document.body.classList.toggle('prints-month-grid-dialog', !!inDialog);
        // a record list prints every row, not the page in view (#1647)
        document.body.classList.toggle('prints-list', !!(printing && document.querySelector('[data-list-view]')));
        if (typeof ListView !== 'undefined') ListView.printing(printing);
    },
    revealInTable(e) {
        const a = e.target, c = a && a.closest && a.closest('.table-container');
        if (!c || a === c || c.id === 'grid-scroll' || !App.keyboardFocus()) return;
        // a months grid with a frozen first column and header row (Budgets,
        // #702) scrolls the stop out from under them: its scroll padding
        // (style.css .table-container--frozen) is their width and height
        const frozen = c.classList.contains('table-container--frozen');
        if (frozen) {
            const t = a.closest('table'), corner = t && t.querySelector('thead th:first-child');
            if (corner) {
                c.style.setProperty('--frozen-col', `${corner.offsetWidth}px`);
                c.style.setProperty('--frozen-head', `${t.tHead.offsetHeight}px`);
            }
        }
        if (c.scrollWidth > c.clientWidth) {
            a.scrollIntoView({ block: 'nearest', inline: 'nearest' });
            if (typeof TableFit !== 'undefined') TableFit.clearPinned(c, a);  // (#1682)
        }
        else if (frozen && c.scrollHeight > c.clientHeight) a.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    },

    // A table wider than its container with no control in it (Benefits'
    // rates) scrolled for a mouse but not for the keyboard: Tab walks
    // controls only (WCAG 2.1.1). Such a container takes Tab itself, a
    // region named by the table's caption or heading (else its dialog's or
    // page's), which the arrow keys scroll and the keyboard's ring marks;
    // one that fits, or holds a control, is left as it is. Run whenever
    // the page or a dialog changes and when the window does (App.init).
    markScrollRegions() {
        for (const c of document.querySelectorAll('#page-content .table-container, #modal .table-container')) {
            if (c.id === 'grid-scroll') continue;  // the P&L grid is a region of its own
            const wide = c.scrollWidth > c.clientWidth;
            const empty = !c.querySelector('a[href], button, input, select, textarea, summary, [tabindex]');
            if (wide && empty) {
                if (!c.hasAttribute('data-scroll-region')) {
                    c.setAttribute('data-scroll-region', '');
                    c.setAttribute('tabindex', '0');
                    c.setAttribute('role', 'region');
                }
                c.setAttribute('aria-label', App._regionName(c));
            } else if (c.hasAttribute('data-scroll-region')) {
                ['data-scroll-region', 'tabindex', 'role', 'aria-label'].forEach(a => c.removeAttribute(a));
            }
        }
    },
    _regionName(c) {
        const said = (el) => (el && el.textContent || '').replace(/\s+/g, ' ').trim();
        const caption = said(c.querySelector('caption'));
        if (caption) return caption;
        for (let el = c; el && !['page-content', 'modal-body'].includes(el.id); el = el.parentElement) {
            for (let p = el.previousElementSibling; p; p = p.previousElementSibling) {
                const h = p.matches('h1, h2, h3, h4') ? p : [...p.querySelectorAll('h1, h2, h3, h4')].pop();
                if (said(h)) return said(h);
            }
        }
        const title = c.closest('#modal') && said(document.getElementById('modal-title'));
        return title || said(document.querySelector('#page-content .page-header h2')) || 'Table';
    },
    canGoBack() { return !!(history.state && history.state.from); },
    goBack() { if (App.backAllowed()) history.back(); },
    // ⌘[ on a Mac (the key, or where the layout puts "["; ⌘⌥[ is not it),
    // Alt+← elsewhere
    isBackKey(e) {
        if (App.isMac()) return e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey && (e.code === 'BracketLeft' || e.key === '[');
        return e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code === 'ArrowLeft';
    },
    // The toolbar's Back follows the entry shown: after every push, stamp
    // and history move.
    syncBack() {
        const overlay = $('#modal-overlay'), m = $('#modal');
        const addressed = !!(overlay && m && !overlay.classList.contains('hidden')
            && m.dataset.address === (location.hash || '#/'));
        // the sidebar is raised over a view's overlay (W-22) only while the
        // dialog sits clear of it: a wide grid reaching over the sidebar
        // keeps the overlay whole, or the sidebar would cover its edge
        const sidebar = $('#sidebar');
        const clear = addressed && sidebar && m
            && m.getBoundingClientRect().left >= sidebar.getBoundingClientRect().right - 1;
        if (document.body && document.body.classList) document.body.classList.toggle('dialog-addressed', !!clear);
        if (addressed && !App._resizeSync) {
            App._resizeSync = true;
            window.addEventListener('resize', () => App.syncBack());
        }
        const btn = $('#back-btn');
        if (!btn) return;
        btn.disabled = !App.canGoBack();
        // under a form's overlay, not above it (App.editingDialog)
        btn.classList.toggle('tb-back--under', App.editingDialog());
        // and under a report's dialog moved up over the bar (#1835)
        if (typeof DialogFrame !== 'undefined' && DialogFrame.covers(btn)) btn.classList.add('tb-back--under');
    },
    // An address is on the bar (pushed, stamped or replaced): noted for the
    // next stamp, and Back follows it.
    addressShown() {
        App._here = location.hash || '#/';
        if (history.state && typeof history.state.n === 'number') App._nShown = history.state.n;
        App.syncBack();
    },
    // The button says its shortcut, for the platform in use
    labelBack() {
        const btn = $('#back-btn');
        if (!btn) return;
        const mac = App.isMac();
        btn.title = mac ? 'Back (⌘[)' : 'Back (Alt+←)';
        btn.setAttribute('aria-keyshortcuts', mac ? 'Meta+[' : 'Alt+ArrowLeft');
    },

    // The page under the open dialog, when the dialog has an address of
    // its own: a report view (#/reports/profit-loss?…) or a document over
    // its list (#/customers/12). Set by what opens one — withDocument (the
    // list route under the document), documentAddress and
    // ReportsPage.setAddress (the page the dialog was pushed from, kept
    // through a report's own hops: a drill-down over the P&L is still
    // over the Report Center) — and cleared by navigate; null while the
    // open dialog is a plain form, or none is open.
    _dialogUnder: null,

    // The dialog dismissed (Close, ×, Escape: not the app moving on) had an
    // address of its own, so the page under it goes on the bar —
    // #/reports, #/customers, #/budgets — replaced, not pushed: the entry
    // the view was pushed onto becomes the page it opened over, and a
    // refresh (App.navigate(location.hash) after a save), a reload or
    // Back cannot bring the closed view back (NEW-23).
    // ---- Recent screens (#336, #462) -----------------------------------------
    // Working a close means moving between a Profit & Loss, a bank register
    // and a payroll register over and over, each move a scroll through the
    // whole sidebar. The screens opened in this browser session (pages,
    // registers, documents, and the dialog reports with their dates) are
    // kept by address in sessionStorage, so a reload keeps them and a new
    // window starts clean. Since #462 they are one line at the top of the
    // sidebar, "Recent: <the screen showing> ▾", a disclosure button that
    // opens the last seven, most recent first; it used to be a growing list
    // of lines, each with an ×, that pushed the menu down.
    OPEN_TABS_KEY: 'slowbooks-open-screens',
    OPEN_TABS_MAX: 7,
    _openTabs: null,
    _recentOpen: false,
    // this page load: a history entry's number (entryState) means
    // something only within one load, so a tab remembers which load
    // numbered it (NEW-164: a stored number matched a fresh entry's)
    _loadId: String(Date.now()) + Math.random().toString(36).slice(2, 8),
    // whose list it is: the sign-in and the company (NEW-164: it carried
    // over to another user, and to another company on the same window)
    _tabsOwner: '',

    _ownerOf(status) {
        const user = status && status.user ? status.user.username : '';
        const company = status ? (status.company_name || '') : '';
        return `${user}|${company}`;
    },
    // called once the sign-in and the company are known: another owner's
    // list is dropped
    _tabsOwnerChanged(status) {
        const owner = App._ownerOf(status);
        if (owner === App._tabsOwner) return;
        App._tabsOwner = owner;
        let stored = null;
        try { stored = JSON.parse(sessionStorage.getItem(App.OPEN_TABS_KEY) || 'null'); } catch (e) { stored = null; }
        if (stored && !Array.isArray(stored) && stored.owner !== owner) {
            App._openTabs = [];
            App._saveOpenTabs();
            App.renderOpenTabs();
        }
    },

    openTabs() {
        if (App._openTabs) return App._openTabs;
        let stored = null;
        try { stored = JSON.parse(sessionStorage.getItem(App.OPEN_TABS_KEY) || 'null'); } catch (e) { stored = null; }
        const list = Array.isArray(stored) ? [] : ((stored && Array.isArray(stored.tabs)) ? stored.tabs : []);
        if (stored && !Array.isArray(stored) && typeof stored.owner === 'string' && !App._tabsOwner) App._tabsOwner = stored.owner;
        // kept oldest first; a list stored before #462 held up to twelve,
        // so only the newest seven are kept
        App._openTabs = list.filter(t => t && typeof t.key === 'string' && typeof t.label === 'string')
            .slice(-App.OPEN_TABS_MAX);
        return App._openTabs;
    },

    _saveOpenTabs() {
        try {
            sessionStorage.setItem(App.OPEN_TABS_KEY, JSON.stringify({ owner: App._tabsOwner, tabs: App.openTabs() }));
        } catch (e) { /* no storage: the list lives for the page */ }
    },

    // The address a screen is listed by: the hash without its '#', the
    // query included (a report with its dates is its own screen).
    _screenKey() { return (location.hash || '#/').replace(/^#/, '') || '/'; },

    // Words for a report's period, from its address: the period's name, or
    // the dates of a custom range, or an as-of date.
    _periodWords(query) {
        const names = {
            all_dates: 'all dates', this_month: 'this month', this_quarter: 'this quarter', this_year: 'this year',
            this_year_to_date: 'this year to date', last_month: 'last month',
            last_quarter: 'last quarter', last_year: 'last year', last_year_to_date: 'last year to date',
            // a period calendar's presets (#1504)
            this_period: 'this period', last_period: 'last period', period_to_date: 'period to date',
            this_fiscal_quarter: 'this fiscal quarter', last_fiscal_quarter: 'last fiscal quarter',
        };
        if (query.period && names[query.period]) return names[query.period];
        if (query.as_of_date) return `as of ${formatDate(query.as_of_date)}`;
        if (query.start_date && query.end_date) return `${formatDate(query.start_date)} – ${formatDate(query.end_date)}`;
        if (query.year) return String(query.year);
        return '';
    },

    // The screen's own name: an open dialog's title (a report, a document)
    // with its period, else the page's heading, else the route's label.
    _screenLabel(route) {
        const { path, query } = App.parseHash(location.hash || '#/');
        const overlay = $('#modal-overlay'), modal = $('#modal');
        const dialog = overlay && modal && !overlay.classList.contains('hidden')
            && modal.dataset.address === (location.hash || '#/');
        let label = '';
        // a report view's address names the view: its own name, with its
        // period, whether or not its dialog is up yet (a "Reports" entry
        // for the Report Center under it: W-22's note)
        const view = /^\/reports\/([a-z0-9-]+)$/.exec(path);
        const known = view && typeof ReportsPage !== 'undefined' && ReportsPage._VIEWS && ReportsPage._VIEWS[view[1]];
        if (known) {
            label = typeof known.label === 'function' ? known.label() : known.label;
            if (dialog) label = ($('#modal-title') || {}).textContent || label;
            const when = App._periodWords(query);
            if (when) label = `${label} · ${when}`;
        } else if (dialog) {
            label = ($('#modal-title') || {}).textContent || '';
            const when = App._periodWords(query);
            if (when) label = `${label} · ${when}`;
        } else {
            const h2 = $('#page-content h2');
            const own = h2 && [...h2.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
            if (own) label = own.textContent;
        }
        label = (label || (route && route.label) || '').replace(/\s+/g, ' ').trim();
        return label.length > 48 ? `${label.slice(0, 47)}…` : label;
    },

    // A screen shown: listed (or its label refreshed) and the list redrawn.
    // The Dashboard and the Report Center are one click away already.
    screenShown(route) {
        const key = App._screenKey();
        if (key === '/' || key === '/reports') { App.renderOpenTabs(); return; }
        const label = App._screenLabel(route);
        if (!label) { App.renderOpenTabs(); return; }
        const tabs = App.openTabs();
        // the history entry's own number (App.entryState): a screen whose
        // address was replaced on the same entry (a report view over the
        // Report Center it opened on, a period change in the open report)
        // is the same screen under its new address, not a second one
        const n = history.state && typeof history.state.n === 'number' ? history.state.n : null;
        const found = tabs.find(t => t.key === key)
            || (n !== null ? tabs.find(t => t.n === n && t.load === App._loadId) : null);
        // kept oldest first; the screen shown moves to the end, so the
        // dropdown (newest first) leads with it and the oldest drops off
        if (found) tabs.splice(tabs.indexOf(found), 1);
        tabs.push({ key, label, n, load: App._loadId });
        while (tabs.length > App.OPEN_TABS_MAX) tabs.shift();
        App._saveOpenTabs();
        App.renderOpenTabs();
    },

    // Clear, at the foot of the dropdown: the list empties and the control
    // goes; the keyboard lands on the menu's first link.
    closeAllTabs() {
        const had = document.activeElement && document.activeElement.closest
            && document.activeElement.closest('#recent-screens');
        App._openTabs = [];
        App._recentOpen = false;
        App._saveOpenTabs();
        App.renderOpenTabs();
        if (had) {
            const first = document.querySelector('#sidebar .nav-links .nav-link');
            if (first) first.focus();
        }
    },

    renderOpenTabs() {
        const list = $('#sidebar .nav-links');
        if (!list) return;
        let group = $('#recent-screens');
        const tabs = App.openTabs();
        if (!tabs.length) { if (group) group.remove(); App._recentOpen = false; return; }
        if (!group) {
            group = document.createElement('li');
            group.id = 'recent-screens';
            group.className = 'recent-screens';
            list.insertBefore(group, list.firstElementChild);
            App._wireRecent(group);
        }
        const here = App._screenKey();
        const current = tabs.find(t => t.key === here);
        const focused = document.activeElement && group.contains(document.activeElement) ? document.activeElement : null;
        const keep = focused ? (focused.dataset.key || focused.dataset.recent || '') : null;
        const open = App._recentOpen;
        const newest = tabs.slice().reverse();
        group.innerHTML = `
            <button type="button" id="recent-toggle" class="recent-screens__toggle" data-recent="toggle"
                aria-expanded="${open ? 'true' : 'false'}" aria-controls="recent-menu"${current ? ` title="${escapeHtml(current.label)}"` : ''}>
                <span class="recent-screens__word">Recent${current ? ':' : ''}</span>
                ${current ? `<span class="recent-screens__here">${escapeHtml(current.label)}</span>` : ''}
                <span class="recent-screens__caret" aria-hidden="true">&#9662;</span>
            </button>
            <ul id="recent-menu" class="recent-screens__list" aria-label="Recent screens"${open ? '' : ' hidden'}>${newest.map(t => `
                <li class="recent-screens__item${t.key === here ? ' recent-screens__item--here' : ''}">
                    <a href="#${escapeHtml(t.key)}" class="recent-screens__link" data-key="${escapeHtml(t.key)}"${t.key === here ? ' aria-current="page"' : ''}
                        title="${escapeHtml(t.label)}">${escapeHtml(t.label)}</a></li>`).join('')}
                <li class="recent-screens__foot"><button type="button" class="recent-screens__clear" data-recent="clear">Clear</button></li>
            </ul>`;
        if (keep !== null) {
            // a screen picked from the list closes it: the link that had the
            // keyboard is now inside the hidden list, so the button takes it
            // (focus on a hidden link drops to <body>)
            let again = keep ? group.querySelector(`[data-key="${CSS.escape(keep)}"], [data-recent="${CSS.escape(keep)}"]`) : null;
            if (again && !open && again.closest('#recent-menu')) again = null;
            again = again || group.querySelector('#recent-toggle');
            if (again) again.focus();
        }
    },

    // Open or close the dropdown; `focus` is 'first', 'last' or 'toggle'
    // (where the keyboard goes once it has opened or closed).
    setRecentOpen(open, focus) {
        App._recentOpen = !!open;
        const group = $('#recent-screens');
        if (!group) return;
        const btn = group.querySelector('#recent-toggle');
        const menu = group.querySelector('#recent-menu');
        if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (menu) menu.hidden = !open;
        const items = App._recentItems();
        if (focus === 'first' && items[0]) items[0].focus();
        else if (focus === 'last' && items.length) items[items.length - 1].focus();
        else if (focus === 'toggle' && btn) btn.focus();
    },

    _recentItems() {
        return [...$$('#recent-menu .recent-screens__link, #recent-menu .recent-screens__clear')];
    },

    // The control's handlers, once, on its <li>: the button opens and
    // closes; arrows, Home and End move through the screens and Clear; Esc
    // closes and gives the button the focus; Tab moves on and the dropdown
    // closes behind it; a click outside closes it too.
    _wireRecent(group) {
        group.addEventListener('click', (e) => {
            const btn = e.target.closest('[data-recent]');
            const link = e.target.closest('.recent-screens__link');
            if (btn && btn.dataset.recent === 'toggle') App.setRecentOpen(!App._recentOpen);
            else if (btn && btn.dataset.recent === 'clear') App.closeAllTabs();
            // a screen picked: the list closes now, not once the screen it
            // opens is drawn (#1445: it stayed open over the sidebar for as
            // long as the page took to load). The link that had the
            // keyboard is about to be hidden, so the button takes it, as the
            // redraw keeps it there; the link still opens its screen.
            else if (link) App.setRecentOpen(false, group.contains(document.activeElement) ? 'toggle' : null);
        });
        group.addEventListener('keydown', (e) => {
            if (!App._recentOpen && e.target.id === 'recent-toggle' && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
                e.preventDefault();
                App.setRecentOpen(true, e.key === 'ArrowDown' ? 'first' : 'last');
                return;
            }
            if (!App._recentOpen) return;
            if (e.key === 'Escape') {
                e.preventDefault();
                e.stopPropagation();
                App.setRecentOpen(false, 'toggle');
                return;
            }
            const items = App._recentItems();
            const i = items.indexOf(document.activeElement);
            let to = null;
            if (e.key === 'ArrowDown') to = i < 0 ? 0 : (i + 1) % items.length;
            else if (e.key === 'ArrowUp') to = i < 0 ? items.length - 1 : (i - 1 + items.length) % items.length;
            else if (e.key === 'Home') to = 0;
            else if (e.key === 'End') to = items.length - 1;
            if (to !== null && items[to]) { e.preventDefault(); items[to].focus(); }
        });
        group.addEventListener('focusout', (e) => {
            if (App._recentOpen && e.relatedTarget && !group.contains(e.relatedTarget)) App.setRecentOpen(false);
        });
        document.addEventListener('click', (e) => {
            const g = $('#recent-screens');
            if (App._recentOpen && g && !g.contains(e.target)) App.setRecentOpen(false);
        });
    },

    dialogClosed() {
        const under = App._dialogUnder;
        App._dialogUnder = null;
        const doc = location.hash || '#/';
        if (!under || doc === under) return;
        const back = App.closesBack(doc);
        // replaced, and the entry keeps its state: what it was pushed from
        // is still behind it, so the toolbar's Back follows (NEW-30)
        history.replaceState(history.state, '', under);
        App.addressShown();
        App.renderOpenTabs();
        if (back) App._closeBack(doc, under);
    },

    // ---- Close on a document opened from a report (#1990) -------------------
    // A report's line (a drill-down's entry, an aging row's customer) opens
    // its document at the document's own address, over that kind's list,
    // and Close left the person on the list (Journal Entries, say) with the
    // report gone: only Back returned to it. Close on such a document is
    // now the same step as Back: through history to the entry it was
    // opened from, which opens the report again and puts the keyboard on
    // the line left (history.state.focus, ReportsPage._leaveFrom). Every
    // document route shares it; a document opened any other way (its own
    // list, a page's link, Find, an address typed or pasted) closes as it
    // always has.
    //
    // Whether the document at `doc` was opened from a report: its entry
    // was pushed from one (history.state.from, as Back reads it).
    closesBack(doc) {
        const from = history.state && history.state.from;
        if (!from || typeof history.back !== 'function') return false;
        const { route, param } = App.matchRoute(App.parseHash(doc).path);
        if (!route || !route.document || param === null) return false;
        // a report itself ('#/reports/aging?…'), not the Report Center: its
        // cards open reports, so a document over it came by Find or an address
        const behind = App.matchRoute(App.parseHash(from).path);
        return !!behind.route && behind.route.page === 'reports' && behind.param !== null;
    },
    // The step back, once the close is seen to be a dismissal (Close, ×,
    // Escape) and not the app moving on: a void or a delete closes the
    // dialog and moves to the list in the same breath, and reads the
    // address on its way, so the list's address goes on the bar first, as
    // before, and the step waits a moment. It is dropped when a move has
    // started since, another dialog has opened or the address has changed.
    // The entry gets the document's address back before the step, so
    // Forward from the report opens the document again, as after Back.
    _closeBack(doc, under) {
        const seq = App._navSeq, n = App._nShown;
        setTimeout(() => {
            if (App._overtaken(seq) || App._nShown !== n || (location.hash || '#/') !== under) return;
            const overlay = $('#modal-overlay');
            if (overlay && !overlay.classList.contains('hidden')) return;
            history.replaceState(history.state, '', doc);
            history.back();
        }, 0);
    },

    // The page a document's or a view's address opens over: the list route
    // of the same page ('#/customers' for '#/customers/12', '#/reports'
    // for '#/reports/profit-loss?…'); a page's own address as it is.
    pageUnder(hash) {
        const here = hash || '#/';
        const { route, param } = App.matchRoute(App.parseHash(here).path);
        if (!route || param === null) return here;
        const base = Object.keys(App.routes).find(k => !k.includes('/:') && App.routes[k].page === route.page);
        return base ? `#${base}` : here;
    },

    // The route for a path and its one-segment parameter: '/jobs/:id'
    // matches '/jobs/12' (param '12'); a path with a second segment after
    // the parameter matches nothing.
    matchRoute(path) {
        let route = App.routes[path] || null;
        let param = null;
        if (!route) {
            for (const [key, r] of Object.entries(App.routes)) {
                const i = key.indexOf('/:');
                if (i > 0 && path.startsWith(key.slice(0, i + 1)) && !path.slice(i + 1).includes('/')) {
                    route = r; param = decodeURIComponent(path.slice(i + 1)); break;
                }
            }
        }
        return { route, param };
    },

    // An address, taken apart: '#/reports/profit-loss?start_date=2026-07-01'
    // is the path '/reports/profit-loss' and the query
    // {start_date: '2026-07-01'}. The path picks the route; the query is
    // handed to the route's render as its second argument, so a report's
    // dates and filters, or a page's tab, ride in the address (R7). Before
    // this the whole string was the path, and a query was swallowed into
    // the :id parameter of whichever route it reached.
    parseHash(hash) {
        const full = String(hash || '').replace(/^#/, '') || '/';
        const i = full.indexOf('?');
        const path = (i < 0 ? full : full.slice(0, i)) || '/';
        const query = {};
        if (i >= 0) {
            for (const [k, v] of new URLSearchParams(full.slice(i + 1))) query[k] = v;
        }
        return { path, query };
    },

    // The last move wins. Two can be under way at once: the app's first
    // page (App.init) still loading when a sidebar link, a shortcut or a
    // save moves on, and whichever finished last was drawn, so a slow
    // Dashboard landed over the Expenses list just chosen, with the address
    // and the sidebar saying Expenses. Each move has a number; one
    // overtaken by a later one draws nothing, and waiting on any of them
    // waits until the page the address names is drawn.
    _navSeq: 0,
    _navRun: null,

    async navigate(hash) {
        // the way back to the entry a declined move left (App.stayPut):
        // the page is still that entry's, nothing to render
        if (App._stay) { App._stay = false; App.addressShown(); return; }
        const seq = ++App._navSeq;
        let run = App._navigateTo(hash, seq);
        // a move started while this one's first steps ran (before its
        // first wait) is the later one: its run stays the one awaited
        if (!App._overtaken(seq)) App._navRun = run;
        await run;
        while (App._navRun !== run) {
            run = App._navRun;
            try { await run; } catch (e) { /* that move's own caller hears of it */ }
        }
    },

    // a move overtaken by a later one (App.navigate)
    _overtaken(seq) { return seq !== App._navSeq; },

    async _navigateTo(hash, seq) {
        // an invited sign-in with its one-time password sets its own
        // before any page (#345); the server refuses everything else
        if (App.mustChangePassword) {
            $('#page-content').innerHTML = App._passwordChangeHtml();
            App.setStatus('Set your password');
            return;
        }
        if (App._pageCleanup) { App._pageCleanup(); App._pageCleanup = null; }
        // A dialog open over the page left (a report, a document) does not
        // stay over the page gone to: browser Back from an open report
        // re-rendered the Report Center under the report still showing
        // (R7 review). Every route that opens one ('/reports/:view', the
        // document routes) opens it afresh after rendering.
        // The app's first move (App.init, seq 1) leaves no page: a dialog
        // up by then was opened over the starting screen, from the toolbar
        // or a shortcut while the settings, the sign-in and the update
        // check were still being read, and is being filled in. It stays:
        // closed under the typist, it took the half-typed field with it
        // (and the decimal point placed itself in the one key typed so
        // far: "1" of 12345 left $0.01, #1425).
        const overlay = $('#modal-overlay');
        if (seq !== 1 && overlay && !overlay.classList.contains('hidden')) closeModal({ keepAddress: true });
        App._dialogUnder = null;
        const { path, query } = App.parseHash(hash);
        const full = String(hash || '').replace(/^#/, '') || '/';
        // Keep the address in step with the page shown. The toolbar's Home,
        // Quick Entry and Reports (and the shortcuts, search results and the
        // pages that move on by themselves) came here without changing it,
        // so the sidebar link of the page left behind then did nothing:
        // clicking it changed no hash (2.18.0 gate, macbase1 NEW-9).
        // pushState gives Back an entry, as a link does, and fires no
        // hashchange to navigate a second time. The query rides along: the
        // address is the whole of it. The entry remembers the address it
        // was pushed from (history.state.from, as ReportsPage.setAddress
        // records it): a view's "Back to …" reads it to go back through
        // history, and Back/Forward restore it with the entry.
        const here = location.hash || '#/';
        if (here !== `#${full}`) history.pushState(App.entryState(here), '', `#${full}`);
        // An entry a link made (a hash change: the sidebar, a row's link)
        // has no state yet: stamped with the address left, as a push is,
        // so Back knows there is an app page behind it (App.canGoBack).
        else if (!history.state) history.replaceState(App.entryState(App._here), '', here);
        App.addressShown();
        const { route, param } = App.matchRoute(path);
        if (!route) { $('#page-content').innerHTML = '<p>Page not found</p>'; return; }

        // Update active nav
        $$('.nav-link').forEach(link => {
            link.classList.toggle('active', link.dataset.page === route.page);
        });
        // its sidebar section open, when the page changed (#688)
        App.openSectionOf(route.page);

        // Status bar
        App.setStatus(`Loading ${route.label}...`);

        // The nonprofit pages are in the sidebar only in nonprofit mode, but
        // a bookmark or a typed URL reached them in a business company too
        // (W-L13) — and posted to net-asset accounts a business never has.
        if (route.nonprofit && !Terms.isNonprofit()) {
            $('#page-content').innerHTML = App._nonprofitOnlyHtml(route.label);
            App.setStatus(`${route.label} — nonprofit companies only`);
            return;
        }
        // The same guard for any construction-only page (none this phase):
        // a bookmark or a typed URL must not reach it in another company.
        if (route.construction && !Terms.isConstruction()) {
            $('#page-content').innerHTML = App._constructionOnlyHtml(route.label);
            App.setStatus(`${route.label} — construction companies only`);
            return;
        }
        // And for a real estate company's own pages (#1696).
        if (route.realEstate && !Terms.isRealEstate()) {
            $('#page-content').innerHTML = App._realEstateOnlyHtml(route.label);
            App.setStatus(`${route.label} — real estate companies only`);
            return;
        }
        // An area the company turned off (#1320): its pages say so, by any
        // address. A posting's own address (a pay run opened from a
        // register line) still opens, so what is on the books stays
        // reachable; the API is not touched.
        // (`posting`: a full page that is also where a posting opens, a deal)
        const offArea = route.document || route.posting ? null : App.featureOfPage(route.page, true);
        if (offArea) {
            $('#page-content').innerHTML = App._featureOffHtml(route.label, App.FEATURES[offArea].label);
            App.setStatus(`${route.label} — turned off for this company`);
            return;
        }
        // Payroll and HR are the administrator's: the server refuses them to
        // every other role, reads included, and the sidebar leaves them out.
        // A bookmark or a typed address still opened them half loaded, on
        // buttons that answered 403; a read-only user's View Checklist even
        // tried to set up a checklist (2.18.0 gate, W-L17 leftovers). So is
        // Migrate Data, whose dry run and import are refused to every other
        // role. The role can arrive while the first page loads: asked again
        // after.
        // The audit log is closed to a read-only sign-in (it keeps every
        // earlier value of every record); typed in, it said only "Couldn't
        // load this page" (skytech, 2.18.0 round 6).
        const notForReadOnly = () => App.NOT_FOR_READONLY_PAGES.includes(route.page) && App.isReadOnly();
        const adminOnly = () => App.pageClosed(route.page) || notForReadOnly();
        const showAdminOnly = () => {
            if (notForReadOnly()) {
                $('#page-content').innerHTML = App._notForReadOnlyHtml(route.label);
                App.setStatus(`${route.label} — not open to a read-only sign-in`);
                return;
            }
            $('#page-content').innerHTML = App._adminOnlyHtml(route.label, route.page);
            App.setStatus(`${route.label} — administrators only`);
        };
        if (adminOnly()) return showAdminOnly();

        // a setting changed elsewhere reaches the page about to draw (#828);
        // a 304 while nothing changed, and never a refusal. A shell with no
        // API layer (a page probe) has nothing to ask and does not wait.
        if (typeof API !== 'undefined' && API && typeof API.revalidate === 'function') {
            await App.refreshSettings('page');
        }
        if (App._overtaken(seq)) return;

        try {
            const html = await route.render(param, query);
            if (App._overtaken(seq)) return;
            if (adminOnly()) return showAdminOnly();
            $('#page-content').innerHTML = html;
            // A page whose table needs more than the page's usual width
            // asks for the window's (data-page-wide: a register's row
            // buttons were past the edge however wide the window, #1550)
            App.pageWidth();
            // Another page opens at its top. A register opens at its foot
            // (#728), and a page drawn again in place (a filter, a save)
            // keeps its place; a different page must not inherit either. A
            // document over its list (route.document) leaves the list where
            // it is, under it and when it closes.
            if (!route.document) {
                if (App._lastRoute && App._lastRoute !== route) {
                    const box = document.getElementById('content');
                    if (box) box.scrollTop = 0;
                }
                App._lastRoute = route;
            }
            App.setStatus(`${route.label} — Ready`);
            App.screenShown(route);  // listed under Open (#336)
            if (route.mount) App._pageCleanup = route.mount();
            // Back to a page left by one of its own rows (the chart's
            // account links to a register or a drill-down): the keyboard
            // goes back on the row, as a report's rows have it (W-7)
            if (history.state && history.state.focus) ReportsPage._refocusRow($('#page-content'));
        } catch (err) {
            if (App._overtaken(seq)) return;
            if (adminOnly()) return showAdminOnly();
            // a sign-in that must set its password first: the form, not
            // the refusal its page met (NEW-149)
            if (App.mustChangePassword) {
                $('#page-content').innerHTML = App._passwordChangeHtml();
                App.setStatus('Set your password');
                return;
            }
            // Server-side detail (err.message and stack) goes to console
            // for devs; the DOM gets a clean user-facing error with a
            // recovery action. Avoid leaking framework internals into
            // the rendered page (S1 audit finding).
            console.error(err);
            $('#page-content').innerHTML = `<div class="empty-state">
                <h3>Couldn't load this page</h3>
                <p>${escapeHtml(err.message || 'An unexpected error occurred.')}</p>
                <p style="margin-top:12px;">
                    <a href="#/" class="btn btn-secondary" onclick="App.navigate('#/')">Return to Dashboard</a>
                </p>
            </div>`;
            App.setStatus('Error loading page');
        }
    },

    _nonprofitOnlyHtml(label) {
        return `<div class="empty-state">
            <h3>${escapeHtml(label)} is for nonprofit companies</h3>
            <p>This company is set up as a business, so there is nothing to record here.
               If it is a nonprofit, change its Company Type in Settings first.</p>
            <p style="margin-top:12px;">
                <a href="#/" class="btn btn-secondary">Return to Dashboard</a>
                <a href="#/settings" class="btn btn-secondary">Open Settings</a>
            </p>
        </div>`;
    },

    _constructionOnlyHtml(label) {
        return `<div class="empty-state">
            <h3>${escapeHtml(label)} is for construction companies</h3>
            <p>This company is not set up for construction, so there is nothing to record here.
               If it is a contractor, change its Company Type in Settings first.</p>
            <p style="margin-top:12px;">
                <a href="#/" class="btn btn-secondary">Return to Dashboard</a>
                <a href="#/settings" class="btn btn-secondary">Open Settings</a>
            </p>
        </div>`;
    },

    _realEstateOnlyHtml(label) {
        return `<div class="empty-state">
            <h3>${escapeHtml(label)} is for real estate companies</h3>
            <p>This company is not set up for real estate, so there is nothing to record here.
               If it is a brokerage or it rents out property, change its Company Type in Settings first.</p>
            <p style="margin-top:12px;">
                <a href="#/" class="btn btn-secondary">Return to Dashboard</a>
                <a href="#/settings" class="btn btn-secondary">Open Settings</a>
            </p>
        </div>`;
    },

    // A page of an area the company turned off (#1320): reached by a
    // bookmark, a typed address or Back. Nothing is wrong with the records;
    // an administrator turns the area back on under Settings.
    _featureOffHtml(label, area) {
        const admin = App.isAdmin();
        return `<div class="empty-state">
            <h3>${escapeHtml(label)} is turned off for this company</h3>
            <p>${escapeHtml(area)} is turned off under Settings → Company → Features. Nothing in it was
               deleted, and turning it back on shows it again.${admin ? '' : ' An administrator can turn it on.'}</p>
            <p style="margin-top:12px;">
                <a href="#/" class="btn btn-secondary">Return to Dashboard</a>
                ${admin ? '<a href="#/settings" class="btn btn-secondary">Open Settings</a>' : ''}
            </p>
        </div>`;
    },

    // Why a page is the administrator's; payroll and HR unless named here.
    _ADMIN_ONLY_WHY: {
        migrate: "Bringing books in from another program is open to an administrator's sign-in only.",
    },

    _notForReadOnlyHtml(label) {
        return `<div class="empty-state">
            <h3>${escapeHtml(label)} isn't open to a read-only sign-in</h3>
            <p>It keeps every earlier value of every record, so it is for administrators and bookkeepers.
               An administrator can change your role under Settings → Users.</p>
            <p style="margin-top:12px;">
                <a href="#/" class="btn btn-secondary">Return to Dashboard</a>
            </p>
        </div>`;
    },

    _adminOnlyHtml(label, page) {
        const why = App._ADMIN_ONLY_WHY[page]
            || "Payroll and staff records open to an administrator's sign-in only.";
        // a Bookkeeper can be given the payroll pages without the role (#2010)
        const box = App.role === 'bookkeeper' && App.PAYROLL_PAGES.includes(page)
            ? ', or tick Can run payroll on your sign-in there' : '';
        return `<div class="empty-state">
            <h3>${escapeHtml(label)} is for administrators</h3>
            <p>${escapeHtml(why)}
               An administrator can change your role under Settings → Users${box}.</p>
            <p style="margin-top:12px;">
                <a href="#/" class="btn btn-secondary">Return to Dashboard</a>
            </p>
        </div>`;
    },

    // ---- An invited sign-in sets its own password (#345) ------------------
    mustChangePassword: false,

    _passwordChangeHtml() {
        return `<div class="page-header"><h2>Set your password</h2></div>
            <p style="max-width:520px; margin-bottom:12px;">The password you signed in with was for one use. Choose your own to continue; nothing else opens until you do.</p>
            <form onsubmit="App.savePassword(event)" style="max-width:420px;" data-readonly-ok data-enter-submits>
                <div class="form-group"><label>New password <span style="font-weight:normal; color:var(--gray-500);">(at least 8 characters)</span></label>
                    <input name="new_password" type="password" required minlength="8" autocomplete="new-password" autofocus></div>
                <div class="form-group"><label>Again</label>
                    <input name="again" type="password" required minlength="8" autocomplete="new-password"></div>
                <div class="form-actions"><button type="submit" class="btn btn-primary">Save Password</button></div>
            </form>`;
    },

    async savePassword(e) {
        e.preventDefault();
        const form = e.target;
        if (form.new_password.value !== form.again.value) { toast('The two passwords differ', 'error'); return; }
        try {
            await API.post('/auth/password', { new_password: form.new_password.value });
            App.mustChangePassword = false;
            toast('Password saved');
            App.navigate('#/');
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- Read-only sign-ins (Server Edition) -------------------------------
    // The server refuses every write from the readonly role with a 403 —
    // that stays the enforcement. But every page offered "+ New", and a
    // whole form could be filled in before the refusal arrived (2.17.3
    // exploratory test, W-L17). Once /api/auth/status names the role, the
    // create buttons are hidden and every form, a dialog's or a page's, is
    // shown locked, with a sentence saying why.
    role: 'admin',
    username: '',
    READ_ONLY_MESSAGE: 'Your sign-in is read-only: you can look, but not save changes. '
        + 'An administrator can change your role under Settings → Users.',
    // An outside accountant's sign-in (#340): the server lets it read
    // everything (the audit log included) and post journal entries, and
    // refuses every other write with its own sentence. Here it is treated
    // as read-only everywhere but the Journal Entries page: the create
    // buttons go, every form opens locked with this sentence, and the
    // entry form, Void (on its own entries) and Attach stay.
    ACCOUNTANT_MESSAGE: 'Your sign-in is an accountant\'s: you can read everything and post '
        + 'journal entries, but not change documents, bank entries or settings. '
        + 'An administrator can change your role under Settings → Users.',
    ACCOUNTANT_ACTIONS: new Set(['JournalPage.showForm', 'JournalPage.save', 'JournalPage.void',
        'JournalPage.uploadAttachment', 'JournalPage.addLine', 'JournalPage.removeLine']),

    isReadOnly() { return App.role === 'readonly'; },

    // the role, or the books: an accountant's copy (#346) takes journal
    // entries and nothing else, whoever is signed in to it (W-20)
    inCopy: false,
    copyDividingDate: '',
    COPY_MESSAGE() {
        return `This is an accountant's copy: it takes journal entries dated on or before ${App.copyDividingDate || 'the dividing date'} and nothing else. Send changes back from Companies when they are in.`;
    },

    isAccountant() { return App.role === 'accountant' || App.inCopy; },

    // read-only, or an accountant away from the journal: what is locked
    isLocked() { return App.isReadOnly() || App.isAccountant(); },

    lockedMessage() {
        if (App.inCopy) return App.COPY_MESSAGE();
        return App.isAccountant() ? App.ACCOUNTANT_MESSAGE : App.READ_ONLY_MESSAGE;
    },

    isAdmin() { return App.role === 'admin'; },

    // Can run payroll (#2010): an administrator, or a Bookkeeper whose
    // sign-in an administrator ticked the box on. The server decides
    // (/api/auth/status, can_run_payroll) and the page follows: every
    // place that opens or hides a payroll page asks pageClosed below, and
    // none keeps a rule of its own.
    canRunPayroll: false,
    mayRunPayroll() { return App.isAdmin() || App.canRunPayroll === true; },

    // Is this page one the server refuses this sign-in? The
    // administrator's pages, less the payroll ones for a sign-in that may
    // run payroll.
    pageClosed(page) {
        if (!App.ADMIN_ONLY_PAGES.includes(page) || App.isAdmin()) return false;
        return !(App.mayRunPayroll() && App.PAYROLL_PAGES.includes(page));
    },

    // The sidebar follows pageClosed: called when the role or the box is
    // learned or changes.
    syncRolePages() {
        App.ADMIN_ONLY_PAGES.forEach(page => {
            const link = document.querySelector(`#sidebar .nav-link[data-page="${page}"]`);
            if (!link || !link.parentElement) return;
            if (App.multiUser && App.pageClosed(page)) link.parentElement.dataset.hiddenRole = '1';
            else delete link.parentElement.dataset.hiddenRole;
        });
        if (typeof App.syncSidebarHidden === 'function') App.syncSidebarHidden();
    },
    multiUser: false,

    setRole(role, username) {
        App.role = role || 'admin';
        if (username !== undefined) App.username = username || '';
        document.body.classList.toggle('role-readonly', App.isReadOnly());
        document.body.classList.toggle('role-accountant', App.isAccountant());
        // the first page can open before the role is known
        const open = document.querySelector('#sidebar .nav-link.active');
        if (open && App.pageClosed(open.dataset.page)) {
            App.navigate(location.hash);
        }
        const page = document.getElementById('page-content');
        if ((App.isAdmin() && !App.inCopy) || !page) return;
        if (App.isLocked()) {
            // the toolbar's shortcuts to new documents, and batch entry
            // (the shipped ones index.html has; the Fast Rack, once drawn,
            // leaves out what the role may not use: fast_rack.js allowed)
            document.querySelectorAll('#topbar .tb-btn[data-action], #topbar .tb-btn[data-nav="#/quick-entry"], #topbar .tb-btn[data-nav="#/bill-entry"]')
                .forEach(b => b.classList.add('hidden'));
            const rack = document.getElementById('fast-rack');
            if (rack && rack.dataset.rendered && typeof FastRack !== 'undefined') FastRack.render();
            // the sidebar's pages that only enter things (Batch Payments...)
            App.hideWriteControls(document.getElementById('sidebar'));
        }
        if (App.isReadOnly()) {
            // the Audit Log, which the server refuses this role (an
            // accountant's sign-in reads it: seeing what moved is the job)
            document.querySelectorAll('#sidebar a[href="#/audit"]').forEach(l => {
                (l.closest('li') || l).classList.add('hidden');
            });
        }
        const roots = [page, document.getElementById('modal-body')].filter(Boolean);
        roots.forEach(App.rolePass);
        if (!App._roleObserver) {
            // Pages re-render in place (tabs, filters), and pages and dialogs
            // fill in after they open (Settings' lists, a report's figures):
            // keep them clean. The skytech sweep at 2.18.0 still found AR
            // Aging's Apply Late Fees on offer, drawn after the dialog opened.
            App._roleObserver = new MutationObserver(() => roots.forEach(App.rolePass));
            roots.forEach(r => App._roleObserver.observe(r, { childList: true, subtree: true }));
        }
    },

    // What a sign-in other than the administrator's gets of a page or a
    // dialog: the administrator's controls taken away, and for a read-only
    // sign-in every write as well.
    rolePass(root) {
        App.adminPass(root);
        App.readOnlyPass(root);
        // a row's More with every item hidden goes too (#1647, utils.js)
        if (typeof RowMore !== 'undefined') RowMore.prune(root);
    },

    // ---- The administrator's controls (Server Edition) ---------------------
    // Some writes are the administrator's: company settings, backups, new
    // company files, the logo, connecting and importing from QuickBooks
    // Online (app.main's _ADMIN_WRITE_PREFIXES, and the routes that call
    // require_admin). The server refuses them to every other role, but a
    // bookkeeper was offered them: the whole Settings page could be filled
    // in before Save Settings answered "Admin role required". They are
    // marked where they are built, and for any role but admin:
    //   data-admin         a control only an administrator can use is hidden;
    //                      a field so marked shows its value, locked
    //   data-admin-fields  a form whose fields only an administrator saves
    //                      (Settings) shows its named fields locked: they are
    //                      what it sends
    //   data-admin-note    the sentence that says why, drawn hidden where the
    //                      controls are, is shown
    // A read-only sign-in's forms carry its own sentence, so the notes stay
    // hidden for it: one sentence, not two.
    adminPass(root) {
        if (!root || App.isAdmin()) return;
        root.querySelectorAll('[data-admin]').forEach(el => {
            const field = /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName);
            if (field) el.disabled = true;
            // a tick that is a yes only an administrator gives (adding
            // employees on an import, W-138) reads no, not a locked yes
            if (field && el.hasAttribute('data-admin-untick')) el.checked = false;
            // a field shows its value; a file chooser has none to show
            if (!field || el.type === 'file') el.classList.add('hidden');
        });
        root.querySelectorAll('form[data-admin-fields]').forEach(form => {
            form.querySelectorAll('input[name], select[name], textarea[name]')
                .forEach(el => { el.disabled = true; });
        });
        if (App.isReadOnly()) return;
        root.querySelectorAll('[data-admin-note]').forEach(el => el.classList.remove('hidden'));
    },

    // What a read-only sign-in can't do, named by the page method a button
    // calls: the server refuses every one ("Your role doesn't allow this
    // action"), so the button isn't shown (skytech W-L17, 2.18.0 gate: a
    // read-only sign-in still saw Edit, Mark Sent, Void, Duplicate and
    // Upload on an invoice). Opening a record's form stays: it opens locked,
    // with the read-only note, and for some records it is the only view.
    // Reads stay too: View, Print, Save PDF, reports and IIF/CSV exports.
    // A request key for a write a client may retry (#292): random, so two
    // forms never share one; the browser's own generator where it has it
    requestKey() {
        try { return crypto.randomUUID(); } catch (e) { /* no crypto: fall through */ }
        return 'k-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
    },

    WRITE_ACTIONS: new Set([
        'InvoicesPage.void', 'InvoicesPage.markSent', 'InvoicesPage.duplicate', 'InvoicesPage.makeRecurring', 'InvoicesPage.uploadAttachment',
        'InvoicesPage.deleteAttachment', 'InvoicesPage.showApplyCredit', 'InvoicesPage.showWriteOff',
        'InvoicesPage.emailInvoice', 'InvoicesPage.copyPaymentLink', 'InvoicesPage.checkPaymentStatus',
        'EstimatesPage.convert', 'EstimatesPage.accept', 'EstimatesPage.markLost', 'EstimatesPage.void', 'EstimatesPage.confirmVoid', 'EstimatesPage.emailEstimate',
        'FieldTickets.del', 'FieldTickets.voidTicket', 'FieldTickets.deleteAttachment', 'FieldTickets.upload',
        'LeasesPage.setUpBilling', 'LeasesPage.remove',
        'BillingSchedulePage.edit', 'BillingSchedulePage.remove', 'BillingSchedulePage.complete', 'BillingSchedulePage.reopen', 'BillingSchedulePage.invoice',
        'SalesReceiptsPage.void', 'CreditMemosPage.void', 'CreditMemosPage.showApply',
        'CreditMemosPage.doApply', 'PaymentsPage.void', 'PaymentsPage.doVoid', 'PaymentsPage.showApplyCredit', 'DepositsPage.voidDeposit',
        'DepositsPage.makeDeposit', 'DepositsPage.editDeposit', 'DepositsPage.saveEdit', 'DepositsPage.addOtherLine', 'DepositsPage.removeOtherLine', 'JournalPage.editEntry',
        'BillsPage.void', 'BillsPage.voidBillPayment', 'BillsPage.saveNumber', 'BillsPage.uploadAttachment',
        'BillsPage.deleteAttachment', 'BillsPage.showPayForm', 'BillsPage.saveLienWaiver', 'BillsPage.toggleHold', 'BillsPage.confirmHold', 'VendorCreditsPage.void', 'VendorCreditsPage.showApply',
        'VendorCreditsPage.doApply', 'PurchaseOrdersPage.convertToBill', 'PurchaseOrdersPage.doConvert',
        'ExpensesPage.void', 'ExpensesPage.uploadAttachment', 'ExpensesPage.deleteAttachment', 'CCChargesPage.voidCharge',
        'RecordAttachments.upload', 'RecordAttachments.remove',
        'CCChargesPage.uploadAttachment', 'CCChargesPage.deleteAttachment',
        'JournalPage.void', 'JournalPage.uploadAttachment', 'JournalPage.deleteAttachment',
        'JobCostsPage.voidEntry', 'JobsPage.postTime', 'JobsPage.remove',
        'JobsPage.saveBudget', 'JobsPage.seedBudget', 'JobsPage.saveContract', 'JobsPage.saveSov', 'JobsPage.buildSov',
        'JobsPage.coNew', 'JobsPage.coEdit', 'JobsPage.coSave', 'JobsPage.coAddLine', 'JobsPage.coRemoveLine',
        'JobsPage.coSubmit', 'JobsPage.coApprove', 'JobsPage.coReject', 'JobsPage.coVoid', 'JobsPage.coPromote',
        'JobsPage.coMakeSub', 'JobsPage.coSubmitSubOrder', 'JobsPage.coWithdraw', 'JobsPage.coSubmitSend', 'SettingsPage.saveEquipmentAsset',
        'JobsPage.paNew', 'JobsPage.paEdit', 'JobsPage.paSave', 'JobsPage.paSubmit', 'JobsPage.paApprove',
        'JobsPage.paVoid', 'JobsPage.paDelete', 'JobsPage.paMakeWaiver', 'JobsPage.paAddDeposit', 'JobsPage.paSaveDeposit', 'JobsPage.paVoidDeposit',
        'PurchaseOrdersPage.issue', 'PurchaseOrdersPage.subPayApp', 'PurchaseOrdersPage.releaseRetainage', 'PurchaseOrdersPage.doReleaseRetainage',
        'InKindPage.voidEntry', 'ReleasesPage.voidEntry',
        'AllocationsPage.voidEntry', 'AllocationsPage.deleteRule', 'AllocationsPage.showRun', 'RecurringPage.generateNow',
        'RecurringPage.del', 'MemorizedPage.enter', 'MemorizedPage.doEnter', 'MemorizedPage.pause', 'MemorizedPage.resume',
        'MemorizedPage.del', 'MemorizedPage.enterAllDue', 'MemorizedPage.memorizeBill', 'MemorizedPage.memorizeJournal',
        'ResellerPermitsPage.del', 'ResellerPermitsPage.verifyWorkflow', 'TimeEntriesPage.approve',
        'TimeEntriesPage.reject', 'PayrollPage.process', 'PayrollPage.discard', 'PayrollPage.void', 'PTOPage.approveRequest', 'PTOPage.rejectRequest', 'PTOPage.cancelRequest',
        'PTOPage.runAccrual', 'PTOPage.revalue', 'DeductionsPage.endGarnishment', 'BenefitsPage.endEnrollment',
        'BenefitsPage.retireCode', 'BenefitsPage.seedStandard', 'BenefitsPage.setupAccounts', 'BenefitsPage.rebuildYTD',
        'EarningsTypesPage.setActive', 'EarningsTypesPage.del', 'EarningsTypesPage.addRunLine', 'BenefitsPage.createRemittanceBill', 'BenefitsPage.deleteRate', 'BenefitsPage.deleteGroup',
        'OnboardingPage.completeTask', 'FixedAssetsPage.showPostPurchaseForm', 'FixedAssetsPage.showDisposeForm',
        'FixedAssetsPage.showDepreciationForm', 'FixedAssetsPage.showImportForm', 'ItemsPage.showAdjust', 'ItemsPage.showAdjustMany',
        'BankingPage.voidEntry', 'BankingPage.toggleRegCleared', 'BankingPage.editEntry', 'BankingPage.uploadAttachment', 'BankingPage.deleteAttachment', 'BankingPage.saveEntryAnyway', 'BankingPage.voidTransfer', 'BankingPage.showEntryForm', 'BankingPage.showTransferForm',
        'BankingPage.showAccountForm', 'BankingPage.showOFXImport', 'BankingPage.confirmOFXImport', 'BankingPage.startReconcile',
        'BankingPage.finishReconcile', 'BankingPage.abandonReconcile', 'BankingPage.matchLine', 'BankingPage.showMatch',
        'BankingPage.excludeLine', 'BankingPage.findMatches', 'BankingPage.applyRules', 'BankingPage.addAll', 'BankingPage.postLegacy',
        'BankingPage.dismissLegacy', 'BankingPage.syncSimpleFIN', 'BankingPage.disconnectSimpleFIN',
        'BankingPage.showSimpleFINHistory', 'BankingPage.refreshSimpleFIN', 'BankingPage.showSimpleFINMove',
        'BankingPage.showSimpleFINUpdateToken', 'BankRulesPage.deleteRule', 'BankRulesPage.applyAll', 'TaxPage.showPaySalesTax',
        'ReportsPage.sendCollectionLetters', 'ReportsPage.batchEmailStatements', 'ReportsPage.emailGivingStatements',
        'ReportsPage.applyLateFees', 'ReportsPage.deleteSaved', 'ReportsPage.voidDuplicate',
        'ReportsPage.dismissDuplicate', 'ReportsPage.restoreDuplicate', 'IIFPage.importFile',
        'IIFPage.importQbReportCsv', 'MigrationPage.doImport', 'OpeningBalancesPage.save', 'BudgetsPage.saveAll',
        'PayrollPage.showOpeningImport', 'PayrollPage.applyOpeningImport', 'EmployeesPage.deleteOpening',
        'EmployeesPage._showEditBankForm', 'EmployeesPage._updateBankAccount', 'EmployeesPage._saveBankAccount',
        'EmployeesPage._deleteBankAccount',
    ]),

    // "+ New Invoice", "+ Record Payment", "New Account": a create button is
    // labelled "+ …", or is the page header's primary action; and every
    // button that calls one of WRITE_ACTIONS.
    //
    // The rest is marked where it is built, with data-write: a control only
    // an edit can use (Deactivate on an account, Create Backup, a bank
    // line's Add, the panel that imports a file). It is hidden; a field
    // marked so shows a value (a budget, a stored category), so it stays in
    // sight, locked. A file chooser is only ever an upload: hidden (macbase1,
    // 2.18.0 round 4: the Attachments "Choose File" in an invoice's view).
    hideWriteControls(root) {
        if (!root || !App.isLocked()) return;
        root.querySelectorAll('button, a.btn, [data-write], input[type="file"]').forEach(el => {
            // the accountant keeps the journal page's own controls (#340)
            if (App.isAccountant() && (el.hasAttribute('data-accountant-ok') || el.closest('[data-accountant-ok]'))) return;
            if (el.getAttribute('data-write') !== null) {
                if (/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) el.disabled = true;
                else el.classList.add('hidden');
                return;
            }
            if (el.tagName === 'INPUT') {  // the file choosers
                el.disabled = true;
                el.classList.add('hidden');
                return;
            }
            const label = (el.textContent || '').trim();
            const headerAction = el.classList.contains('btn-primary') && el.closest('.page-header');
            const call = /^\s*(\w+Page\.\w+|FieldTickets\.\w+)\(/.exec(el.getAttribute('onclick') || '');
            // Edit beside View (an invoice's row): View shows the record, and
            // Edit would only open it locked
            const editBesideView = label === 'Edit' && !!el.parentElement
                && [...el.parentElement.querySelectorAll('button, a.btn')]
                    .some(b => (b.textContent || '').trim() === 'View');
            if (App.isAccountant() && call && App.ACCOUNTANT_ACTIONS.has(call[1])) return;
            if (label.startsWith('+') || headerAction || editBesideView
                || (call && App.WRITE_ACTIONS.has(call[1]))) {
                el.classList.add('hidden');
            }
        });
    },

    // Called by openModal(), and for the page by readOnlyPass: Settings,
    // Quick Entry and Batch Payments are forms on the page itself, and were
    // left open to a read-only sign-in until Save (skytech, 2.18.0 round 4).
    // A form that only opens a document (the customer statement) carries
    // data-readonly-ok and stays usable; so does a button that only opens a
    // record inside a locked form (an email template, shown locked in turn).
    lockForms(root) {
        if (!root || !App.isLocked()) return;
        // the accountant's own form: the journal entry's (data-accountant-ok)
        const skip = App.isAccountant() ? ':not([data-accountant-ok])' : '';
        root.querySelectorAll(`form:not([data-readonly-ok])${skip}`).forEach(form => {
            form.querySelectorAll('input, select, textarea').forEach(el => { el.disabled = true; });
            form.querySelectorAll('button').forEach(b => {
                if (/closeModal\(/.test(b.getAttribute('onclick') || '')) return;
                if (b.hasAttribute('data-readonly-ok')) return;
                // a tortoise only opens its note (#977): reading is never locked
                if (b.hasAttribute('data-hint')) return;
                b.disabled = true;
                b.style.opacity = '0.5';
                b.style.cursor = 'not-allowed';
            });
            form.onsubmit = (e) => { e.preventDefault(); toast(App.lockedMessage(), 'error'); return false; };
            if (!form.querySelector('.readonly-note')) {
                form.insertAdjacentHTML('afterbegin',
                    `<div class="hint hint--locked readonly-note" style="margin-bottom:10px;">${escapeHtml(App.lockedMessage())}</div>`);
            }
        });
    },

    // What a read-only sign-in gets of a page or a dialog: its forms locked,
    // and nothing offered that only an edit could use.
    readOnlyPass(root) {
        App.lockForms(root);
        App.hideWriteControls(root);
    },

    setStatus(text) {
        const el = $('#status-text');
        if (el) el.textContent = text;
    },

    updateClock() {
        const now = new Date();
        const clock = $('#topbar-clock');
        if (clock) clock.textContent = now.toLocaleTimeString('en-US', {hour:'2-digit', minute:'2-digit'});
        const statusDate = $('#status-date');
        if (statusDate) statusDate.textContent = now.toLocaleDateString('en-US', {weekday:'long', year:'numeric', month:'long', day:'numeric'});
    },

    showAbout() {
        App.loadArtists();  // the credits, in case the read at start did not land
        const splash = $('#splash');
        if (splash) splash.classList.remove('hidden');
    },

    // The artists credited on About (#635). The community art repo promises
    // a credit in the app to everyone whose work ships, and the credits are
    // data, /static/artists.json, so a new one is a line in that file and
    // not a code change. Read once per page: at start, since the splash
    // opens by itself on a first run or a new version, and from About in
    // case that read did not land. Best-effort, like the notes beside it:
    // a missing or unreadable file leaves the section hidden.
    _artists: null,

    loadArtists() {
        if (!App._artists) {
            App._artists = App._fetchArtists().catch(() => { App._artists = null; });
        }
        return App._artists;
    },

    async _fetchArtists() {
        if (!$('#splash-artists')) return;
        // a raw fetch, not the API wrapper: /static/ needs no sign-in, and a
        // refusal here must never pop the auth prompt
        const res = await fetch('/static/artists.json', { credentials: 'same-origin' });
        if (!res.ok) return;
        App.renderArtists(await res.json());
    },

    // Each artist by their credit line, the pieces and where each is used,
    // the name linked when a link was given; then the file's note, a request
    // to donate, with the project's donation link (the Artists heading only
    // when an artist is credited). Everything through escapeHtml: the file
    // ships with the app, but a credit is text, not markup.
    renderArtists(data) {
        const box = $('#splash-artists');
        const list = $('#splash-artists-list');
        const note = $('#splash-artists-note');
        if (!box || !list || !note) return;
        data = data && typeof data === 'object' ? data : {};
        const artists = (Array.isArray(data.artists) ? data.artists : []).filter(a => a && a.name);
        const linked = (href, text) => (/^https?:\/\//.test(String(href || ''))
            ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(text)}</a>`
            : escapeHtml(text));
        if (artists.length) {
            list.innerHTML = artists.map(a => {
                const name = linked(a.link, a.name);
                const pieces = (Array.isArray(a.pieces) ? a.pieces : [])
                    .filter(p => p && p.what)
                    .map(p => escapeHtml(p.what) + (p.where ? ` (${escapeHtml(p.where)})` : ''))
                    .join(', ');
                return `<li><strong>${name}</strong>${pieces ? `: ${pieces}` : ''}</li>`;
            }).join('');
        } else {
            list.innerHTML = '';
        }
        // the request to donate, under the credits or on its own (NEW-268:
        // it linked the art repository by its lower-case-b name)
        const donate = String(data.donate || '');
        note.innerHTML = escapeHtml(data.note || '')
            + (/^https:\/\//.test(donate) ? ` ${linked(donate, data.donate_text || 'Donate')}` : '');
        const title = box.querySelector('.splash-artists-title');
        if (title) title.hidden = !artists.length;
        list.hidden = !artists.length;
        note.hidden = !note.innerHTML;
        box.hidden = !artists.length && note.hidden;
    },

    // Theme toggle — Feature 12: Dark Mode
    toggleTheme() {
        const current = document.documentElement.getAttribute('data-theme');
        const next = current === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        App._pref('slowbooks-theme', next);
        const btn = $('#theme-toggle');
        if (btn) btn.innerHTML = next === 'dark' ? '&#9788;' : '&#9790;';
        // Canvas ink is painted, not styled: a chart on screen keeps the old
        // theme's axis and grid colours until it is redrawn (1.06:1 on the
        // dashboard trend — skytech, 2.16.0 gate). Pages that draw charts
        // listen for this and redraw.
        document.dispatchEvent(new CustomEvent('slowbooks:themechange', { detail: { theme: next } }));
    },

    // A per-computer preference, through utils.js's null-safe Store when
    // it is loaded (the page) and a null-safe read or write of its own when
    // it is not (the node probes load this file alone): `value` undefined
    // reads, null removes, anything else writes.
    _pref(key, value) {
        const store = typeof Store !== 'undefined' ? Store : {
            get: k => { try { return window.localStorage ? window.localStorage.getItem(k) : null; } catch (e) { return null; } },
            set: (k, v) => { try { if (window.localStorage) window.localStorage.setItem(k, v); } catch (e) { /* this load only */ } },
            remove: k => { try { if (window.localStorage) window.localStorage.removeItem(k); } catch (e) { /* nothing kept */ } },
        };
        if (value === undefined) return store.get(key);
        if (value === null) store.remove(key); else store.set(key, value);
        return value;
    },

    loadTheme() {
        const saved = App._pref('slowbooks-theme');
        if (saved === 'dark') {
            document.documentElement.setAttribute('data-theme', 'dark');
            const btn = $('#theme-toggle');
            if (btn) btn.innerHTML = '&#9788;';
        }
    },

    // Inactive accounts are hidden by default — that is the point of
    // deactivating one. But they must be reachable, or deactivating is a
    // one-way trip with no way back to the row (issue #139).
    _showInactiveAccounts: false,

    toggleInactiveAccounts() {
        App._showInactiveAccounts = !App._showInactiveAccounts;
        App.navigate('#/accounts');
    },

    // Where an account's register is (#240): the bank register for a bank or
    // card account (its page knows feeds, reconciliations, Entry and
    // Transfer), the drill-down for this year for every other account — the
    // period shell on it widens the dates. An inactive account opens too:
    // its history is still there.
    accountRegisterHref(account) {
        if (account.bank_kind) return `#/banking/${Number(account.id)}`;
        const year = new Date().getFullYear();
        return ReportsPage.viewUrl('account-transactions', {
            account_id: Number(account.id), period: 'this_year', start_date: `${year}-01-01`, end_date: `${year}-12-31`,
        });
    },

    openAccountRegister(id, isBank) {
        App.navigate(App.accountRegisterHref({ id, bank_kind: isBank ? 'bank' : null }));
    },

    // The chart's filter box: typed text keeps the rows whose number or
    // name contains it, and the type headings of the rows left; the rest
    // are hidden, not removed, so clearing the box brings everything back.
    _accountsFilter: '',

    filterAccounts(text) {
        App._accountsFilter = text || '';
        const needle = App._accountsFilter.trim().toLowerCase();
        const groups = {};
        const details = {};
        $$('tr[data-account-row]').forEach(tr => {
            const shown = !needle || (tr.dataset.accountRow || '').includes(needle);
            tr.hidden = !shown;
            const type = tr.dataset.accountType;
            groups[type] = (groups[type] || 0) + (shown ? 1 : 0);
            const detail = tr.dataset.accountDetail;
            details[detail] = (details[detail] || 0) + (shown ? 1 : 0);
        });
        // a sub-account left showing while its parent is filtered out says
        // its full path, since the indent no longer can (#416)
        $$('tr[data-parent-id]').forEach(tr => {
            const span = tr.querySelector('.account-path');
            const up = document.querySelector(`tr[data-account-id="${tr.dataset.parentId}"]`);
            if (span) span.hidden = !(span.dataset.always || (!tr.hidden && up && up.hidden));
        });
        $$('tr[data-account-group]').forEach(tr => { tr.hidden = !(groups[tr.dataset.accountGroup] || 0); });
        $$('tr[data-account-detail-group]').forEach(tr => { tr.hidden = !(details[tr.dataset.accountDetailGroup] || 0); });
        const note = $('#accounts-filter-note');
        if (note) {
            const n = Object.values(groups).reduce((a, b) => a + b, 0);
            note.textContent = needle ? (n === 1 ? '1 account matches' : `${n} accounts match`) : '';
        }
    },

    // The seeded chart stays beside an imported one; the seeded accounts
    // nobody uses (no lines, no sub-accounts, not a control account, not
    // named by a setting or a register) can go in one step (#332). A dry
    // run lists them first; the result names what went and what stayed.
    async showSeededCleanup() {
        let preview;
        try { preview = await API.get('/accounts/unused-seeded'); } catch (err) { toast(err.message, 'error'); return; }
        const rows = preview.removable.map(a => `<li>${accountLabel(a, null, ' ')}</li>`).join('');
        const kept = preview.kept.map(a => `<li>${accountLabel(a, null, ' ')} <span style="color:var(--gray-500);">— ${escapeHtml(a.reason)}</span></li>`).join('');
        const about = hint(Terms.text('Every new company starts with a seeded chart of accounts. When a real chart is imported the seeded accounts stay beside it. These seeded accounts have never been used and can go now; any with postings, sub-accounts, a register or a job in the settings stay.'), 'Seeded accounts');
        openModal('Remove unused seeded accounts', `
            ${preview.removable.length ? `<p style="font-size:12px; margin-bottom:4px;"><strong>${preview.removable.length} to remove:</strong> ${about}</p><ul style="font-size:12px; columns:2; margin:0 0 8px 16px;">${rows}</ul>` : `<p style="font-size:12px;">Nothing to remove: every seeded account is in use or already gone. ${about}</p>`}
            ${preview.kept.length ? `<details style="font-size:11px; margin-bottom:8px;"><summary>${preview.kept.length} seeded account(s) stay</summary><ul style="margin:4px 0 0 16px;">${kept}</ul></details>` : ''}
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                ${preview.removable.length ? `<button type="button" data-destructive class="btn btn-primary" onclick="App.runSeededCleanup()">Remove ${preview.removable.length} account${preview.removable.length === 1 ? '' : 's'}</button>` : ''}
            </div>`);
    },
    async runSeededCleanup() {
        try {
            const res = await API.post('/accounts/unused-seeded/remove', {});
            toast(`${res.removed.length} seeded account${res.removed.length === 1 ? '' : 's'} removed${res.kept.length ? `; ${res.kept.length} stayed` : ''}`);
            closeModal();
            App.navigate('#/accounts');
        } catch (err) { toast(err.message, 'error'); }
    },

    // QuickBooks' fifteen account types (#390), in picker order, from the
    // server so the page never keeps its own copy of the list.
    async _detailTypes() {
        if (!App._detailTypeList) App._detailTypeList = await API.get('/accounts/detail-types');
        return App._detailTypeList;
    },

    // The chart's parent links (#416), for the nested view and the parent
    // picker. Every walk stops at a repeat: a loop saved before 2.27.0's
    // guard must not hang the page.
    _accountTree(accounts) {
        const byId = new Map(accounts.map(a => [a.id, a]));
        const children = new Map();
        for (const a of accounts) {
            if (a.parent_id == null || a.parent_id === a.id) continue;
            if (!children.has(a.parent_id)) children.set(a.parent_id, []);
            children.get(a.parent_id).push(a);
        }
        const names = {};
        for (const a of accounts) {
            const k = a.name.trim().toLowerCase();
            names[k] = (names[k] || 0) + 1;
        }
        const path = a => {
            const parts = [], seen = new Set();
            for (let c = a; c && !seen.has(c.id); c = byId.get(c.parent_id)) {
                seen.add(c.id);
                parts.unshift(c.name);
            }
            return parts.join(': ');
        };
        // the account and every account under it, at any depth
        const family = a => {
            const out = new Set(), todo = [a.id];
            while (todo.length) {
                const id = todo.pop();
                if (out.has(id)) continue;
                out.add(id);
                for (const c of children.get(id) || []) todo.push(c.id);
            }
            return out;
        };
        // every account under this one, at any depth, in tree order (self
        // excluded) — what a move retypes, and what the status line counts
        const descendants = a => {
            const out = [], seen = new Set([a.id]);
            const walk = id => {
                for (const c of children.get(id) || []) {
                    if (seen.has(c.id)) continue;
                    seen.add(c.id);
                    out.push(c);
                    walk(c.id);
                }
            };
            walk(a.id);
            return out;
        };
        // the sub-accounts a detail-type change cascades to: descendants
        // reached through sub-accounts that all share `detail`, in tree order
        // (self excluded). A sub-account of another type stops the walk, as
        // _cascade_detail_type stops — so a pinned child, or one of another
        // type, and anything under it are left out (#416).
        const sharing = (a, detail) => {
            const out = [], seen = new Set([a.id]);
            const walk = id => {
                for (const c of children.get(id) || []) {
                    if (seen.has(c.id) || c.detail_type !== detail) continue;
                    seen.add(c.id);
                    out.push(c);
                    walk(c.id);
                }
            };
            walk(a.id);
            return out;
        };
        const collides = a => names[a.name.trim().toLowerCase()] > 1;
        return { byId, children, path, family, descendants, sharing, collides };
    },

    // Each detail type's accounts in tree order (the list sorted by detail
    // type; all as one when byDetail is false): each parent, then its
    // sub-accounts indented under it, each level in the list's own order
    // (number, then name). A sub-account whose parent is listed elsewhere
    // (another detail type, or hidden) starts its own branch.
    _accountTreeOrder(accts, byDetail = true) {
        const out = [];
        const groups = [];
        for (const a of accts) {
            const last = groups[groups.length - 1];
            if (last && (!byDetail || last[0].detail_type === a.detail_type)) last.push(a);
            else groups.push([a]);
        }
        for (const list of groups) {
            const here = new Set(list.map(a => a.id));
            const kids = new Map();
            const roots = [];
            for (const a of list) {
                if (a.parent_id != null && a.parent_id !== a.id && here.has(a.parent_id)) {
                    if (!kids.has(a.parent_id)) kids.set(a.parent_id, []);
                    kids.get(a.parent_id).push(a);
                } else roots.push(a);
            }
            const done = new Set();
            const walk = (a, depth) => {
                if (done.has(a.id)) return;
                done.add(a.id);
                out.push({ a, depth });
                for (const c of kids.get(a.id) || []) walk(c, depth + 1);
            };
            roots.forEach(a => walk(a, 0));
            list.forEach(a => walk(a, 0));  // a loop saved before the guard
        }
        return out;
    },

    async renderAccounts() {
        const [accounts, detailTypes] = await Promise.all([API.get('/accounts'), App._detailTypes()]);
        const detailOrder = detailTypes.map(d => d.value);
        const tree = App._accountTree(accounts);
        const grouped = {};
        let inactiveCount = 0;
        for (const a of accounts) {
            if (!grouped[a.account_type]) grouped[a.account_type] = [];
            const inactive = a.is_active === false;
            if (inactive) inactiveCount++;
            if (!inactive || App._showInactiveAccounts) grouped[a.account_type].push(a);
        }

        const typeOrder = ['asset', 'liability', 'equity', 'income', 'cogs', 'expense'];
        const typeNames = { asset: 'Assets', liability: 'Liabilities', equity: T('Equity'),
            income: T('Income'), cogs: 'Cost of Goods Sold', expense: 'Expenses' };

        // the Number column goes when the company does not use account numbers (#567)
        const numbers = accountNumbersOn();
        const columns = numbers ? 5 : 4;
        // An account's row starts one step in from its detail heading, which
        // is one step in from the type heading, as the Balance Sheet lays
        // them out (#1892). The row's first cell carries it: the number, or
        // the name where the company uses no numbers.
        const rowIndent = 34;
        let html = `
            ${skipLinkHtml('#accounts-filter', 'Skip to the account filter')}
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2 id="accounts-heading">Chart of Accounts</h2>${hint("An account's name opens its register: the bank register for a bank or card account, this year's transactions for the rest.", 'Chart of Accounts')}</div>
                <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                    <input type="search" id="accounts-filter" aria-label="Filter accounts" placeholder="Filter by number or name" value="${escapeHtml(App._accountsFilter)}" style="width:200px;" oninput="App.filterAccounts(this.value)">
                    <span id="accounts-filter-note" role="status" style="font-size:11px; color:var(--gray-500);"></span>
                    ${inactiveCount ? `<button class="btn btn-sm btn-secondary" onclick="App.toggleInactiveAccounts()">${App._showInactiveAccounts ? 'Hide' : 'Show'} ${inactiveCount} inactive</button> ` : ''}
                    <button class="btn btn-secondary" data-write onclick="App.showChartImport()">Import…</button>
                    <button class="btn btn-secondary" data-write onclick="App.showSeededCleanup()">Remove unused seeded accounts…</button>
                    <button class="btn btn-primary" onclick="App.showAccountForm()">New Account</button>
                </div>
            </div>
            <nav aria-labelledby="accounts-heading"><div class="table-container"><table>
                <thead><tr>${numbers ? '<th scope="col" style="width:104px;">Number</th>' : ''}<th scope="col">Name</th><th scope="col" style="width:160px;">Type</th><th scope="col" class="amount" style="width:100px;">Balance</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>`;

        for (const type of typeOrder) {
            const accts = grouped[type] || [];
            if (accts.length === 0) continue;
            html += `<tr data-account-group="${type}" style="background:linear-gradient(180deg, #e8ecf2 0%, #dde2ea 100%);"><td colspan="${columns}" style="font-weight:700; color:var(--qb-navy); font-size:11px; padding:4px 10px;">${typeNames[type]}</td></tr>`;
            // A second heading per detail type under the type (#390), so an
            // account under the wrong one (a loan among the current
            // liabilities) shows in the first scroll. Number order within.
            const rank = d => { const i = detailOrder.indexOf(d); return i < 0 ? detailOrder.length : i; };
            accts.sort((x, y) => rank(x.detail_type) - rank(y.detail_type));
            let detailShown = null;
            for (const { a, depth } of App._accountTreeOrder(accts)) {
                if (a.detail_type !== detailShown) {
                    detailShown = a.detail_type;
                    html += `<tr data-account-detail-group="${escapeHtml(a.detail_type || '')}"><td colspan="${columns}" style="font-weight:600; color:var(--gray-600); font-size:11px; padding:3px 10px 3px 22px; background:var(--gray-50);">${escapeHtml(T(a.detail_type_label || ''))}</td></tr>`;
                }
                const inactive = a.is_active === false;
                const path = tree.path(a);
                const parent = tree.byId.get(a.parent_id);
                // the full path is written out where the indent cannot say
                // it: a sub-account listed away from its parent (under 1100,
                // a bank, or a parent left hidden as inactive), or a name
                // another account has too
                const showPath = parent && (depth === 0 || tree.collides(a));
                const haystack = escapeHtml(`${a.account_number || ''} ${a.name} ${path}`.toLowerCase());
                html += `<tr${inactive ? ' class="row--dim"' : ''} data-account-id="${Number(a.id)}"${parent ? ` data-parent-id="${Number(parent.id)}"` : ''} data-account-row="${haystack}" data-account-type="${type}" data-account-detail="${escapeHtml(a.detail_type || '')}">
                    ${numbers ? `<td style="font-family:var(--font-mono); padding-left:${rowIndent}px;">${escapeHtml(a.account_number || '')}</td>` : ''}
                    <td style="padding-left:${(numbers ? 10 : rowIndent) + depth * 20}px;">${depth ? '<span aria-hidden="true" style="color:var(--gray-500);">└ </span>' : ''}<a href="${escapeHtml(App.accountRegisterHref(a))}" data-row-key="account:${Number(a.id)}" onclick="ReportsPage._leaveFrom(this)" style="font-weight:700; color:var(--text-link); text-decoration:none;" title="${escapeHtml(parent ? `Open the register: ${path}` : 'Open the register')}">${escapeHtml(a.name)}</a>${parent ? `<span class="visually-hidden">, sub-account of ${escapeHtml(tree.path(parent))}</span>` : ''}${parent ? ` <span class="account-path" aria-hidden="true"${showPath ? ' data-always="1"' : ' hidden'} style="font-size:11px; color:var(--gray-500);">${escapeHtml(path)}</span>` : ''}${a.is_control ? ` <span class="badge-control" title="${escapeHtml(a.control_purpose || 'the software finds this account by its number')}">control</span>` : ''}${inactive ? ' <span class="badge badge-draft">inactive</span>' : ''}</td>
                    <td>${escapeHtml(T(a.detail_type_label || a.account_type))}</td>
                    <td class="amount">${formatCurrency(a.balance)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="App.showAccountForm(${a.id})">Edit</button>
                        ${inactive
                            ? `<button class="btn btn-sm btn-secondary" data-write onclick="App.setAccountActive(${a.id}, true)">Reactivate</button>`
                            : `<button class="btn btn-sm btn-secondary" data-write onclick="App.setAccountActive(${a.id}, false)">Deactivate</button>`}
                        ${rowAction('Delete', `App.deleteAccount(${a.id})`, { attrs: 'data-destructive data-write', off: a.is_control ? 'SlowBooks Pro finds this account by its number, so it cannot be deleted' : '' })}
                    </td>
                </tr>`;
            }
        }
        html += `</tbody></table></div></nav>`;
        // a filter typed before a re-render (Show inactive, a save) still applies
        if (App._accountsFilter) setTimeout(() => App.filterAccounts(App._accountsFilter), 0);
        return html;
    },

    async showAccountForm(id = null) {
        let acct = { name: '', account_number: '', account_type: 'expense', detail_type: 'expense', description: '', parent_id: null };
        const [loaded, accounts] = await Promise.all([id ? API.get(`/accounts/${id}`) : null, API.get('/accounts')]);
        if (loaded) acct = loaded;
        App._accountFormState = { acct, accounts, tree: App._accountTree(accounts) };
        // the tax line it lands on, on the worksheet Tax Reports draws (#1574)
        App._accountFormState.tax = await App._accountTaxState(acct);
        if (typeof CostCategories !== 'undefined') await CostCategories.load();

        // One picker (#390): a group per base type, QuickBooks' types inside;
        // the base type follows from the choice. Accounts Receivable and
        // Payable belong to 1100 and 2000 alone, so they are offered only
        // where the account already is one.
        const detailTypes = await App._detailTypes();
        const typeHeadings = { asset: 'Assets', liability: 'Liabilities', equity: T('Equity'),
            income: T('Income'), cogs: 'Cost of Goods Sold', expense: 'Expenses' };
        const picker = Object.keys(typeHeadings).map(t => {
            const opts = detailTypes
                .filter(d => d.account_type === t && (!d.control_only || d.value === acct.detail_type))
                .map(d => `<option value="${d.value}" data-account-type="${d.account_type}" ${acct.detail_type === d.value ? 'selected' : ''}>${escapeHtml(T(d.label))}</option>`)
                .join('');
            return opts ? `<optgroup label="${escapeHtml(typeHeadings[t])}">${opts}</optgroup>` : '';
        }).join('');
        // A control account is found by its number when a document posts, so the
        // number and the type are fixed and the API refuses to change them (400).
        // Renaming is allowed and is the point — say so instead of hiding the form.
        const locked = !!acct.is_control;
        // A number is optional (digits; 6150.1 or 6150-01 for a sub-account):
        // many companies don't number their accounts, and the form read as
        // if one were required (#332)
        const numberRequired = false;
        const lockNote = locked
            ? `<div class="form-group full-width"><div class="hint hint--locked">
                   <strong>${accountLabel(acct, null, ' ')} is a control account.</strong>
                   The software relies on it to post ${escapeHtml(acct.control_purpose || 'part of the books')},
                   so its number, type and detail type cannot change — a document that could not find it would have nowhere to post.
                   <em>You can rename it.</em>
               </div></div>`
            : '';
        openModal(id ? 'Edit Account' : 'New Account', `
            <form onsubmit="App.saveAccount(event, ${id})">
                <div class="form-grid">
                    ${lockNote}
                    <div class="form-group"><label>Account Number <span style="font-weight:normal; color:var(--gray-500);">${accountNumbersOn() ? '(optional)' : '(optional — account numbers are off under Settings → Company)'}</span></label>
                        <input name="account_number" value="${escapeHtml(acct.account_number || '')}"${locked ? ' readonly disabled' : ''}
                            ${numberRequired ? 'required' : ''} pattern="\\d+([.\\-]\\d+)*" maxlength="20" placeholder="e.g. 6150, or leave blank"
                            title="Optional. Digits, like 6150; a sub-account can use 6150.1 or 6150-01."></div>
                    <div class="form-group"><label>Name *</label>
                        <input name="name" required value="${escapeHtml(acct.name)}"></div>
                    <div class="form-group"><label>Type * ${hint("A bank or card account gets a register. A sub-account shares its parent's detail type, except under a bank, card, or a 1100 or 2000 parent, where it is set on its own.", 'Type', 'account-type-hint')}</label>
                        <select name="detail_type" data-was="${escapeHtml(acct.detail_type || '')}" aria-describedby="account-type-hint" onchange="App.accountTypeChanged()"${locked ? ' disabled' : ''}>
                            ${picker}
                        </select></div>
                    <div class="form-group"><label for="account-parent">Sub-account of ${hint(App._accountStandsAlone(acct) ? 'The books post to it, so it stays a top-level account.' : 'Accounts of the same type. A sub-account is listed under its parent.', 'Sub-account', 'account-parent-hint')}</label>
                        <select name="parent_id" id="account-parent" data-was="${acct.parent_id == null ? '' : Number(acct.parent_id)}" aria-describedby="account-parent-hint" onchange="App.accountParentChanged()">
                            ${App._accountParentOptions(acct.parent_id)}
                        </select>
                        <span id="account-parent-status" class="hint" role="status"></span></div>
                    ${App._accountTaxField(acct)}
                    ${typeof CostCategories === 'undefined' ? '' : CostCategories.fieldHtml('account-cost-category', acct.cost_category_id, Terms.text("A billable job cost entered to this account starts in this category when it is picked onto an invoice. It can be changed there."), App._COST_TYPES.includes(acct.account_type))}
                    ${App._accountNextCheckField(acct)}
                    <div class="form-group full-width"><label>Description</label>
                        <textarea name="description">${escapeHtml(acct.description || '')}</textarea></div>
                </div>
                <div id="account-form-error" role="alert" style="color:var(--danger); font-size:12px; margin-top:8px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Account</button>
                </div>
            </form>`);
    },

    // The worksheet the Tax Reports page draws and this account's place on
    // it (#1574), or null when the page draws none (a nonprofit that has
    // not chosen one) or it cannot be read: the form then has no tax field.
    async _accountTaxState(acct) {
        try {
            const overview = await API.get('/tax/worksheets');
            if (!overview.draws) return null;
            const sheet = await API.get(`/tax/worksheets/${encodeURIComponent(overview.draws)}`);
            const mine = acct.id ? sheet.accounts.find(a => a.id === acct.id) : null;
            return { slug: overview.draws, sheet, mine };
        } catch (e) { return null; }
    },

    // A bank account's next check number (#1911): shown for the Bank type
    // only, as the Type picker says. GET /accounts/<id> gives a bank
    // account its number, started from the checks already entered.
    _accountNextCheckField(acct) {
        const was = acct.next_check_number == null ? '' : String(acct.next_check_number);
        return `<div class="form-group" id="account-next-check-group"${acct.detail_type === 'bank' ? '' : ' hidden'}><label for="account-next-check">Next check number ${hint('The number the next check written on this account takes. Set it when you start a new box of checks. Saving a check with this number or a higher one moves it to one past that check. A transfer, an electronic payment, a card charge, a deposit or a line from the bank never moves it.', 'Next check number', 'account-next-check-hint')}</label>
                        <input name="next_check_number" id="account-next-check" inputmode="numeric" pattern="\\d{1,9}" maxlength="9" data-was="${escapeHtml(was)}" value="${escapeHtml(was)}" placeholder="e.g. 1001" aria-describedby="account-next-check-hint"
                            title="Digits only, up to 9."></div>`;
    },

    // What the form sends for the next check number: the number typed when
    // the account is a bank account and the number moved; nothing (undefined)
    // when it is as it was, left empty, or the account is not a bank account.
    _nextCheckToSend(typed, was, isBank) {
        const value = String(typed || '').trim();
        if (!isBank || !value || value === String(was || '')) return undefined;
        return value;
    },

    _TAX_TYPES: ['income', 'cogs', 'expense'],
    // the accounts a job cost is entered to, which can name a cost category
    _COST_TYPES: ['cogs', 'expense'],

    // The Tax line picker: shown for an income, cost of goods sold or
    // expense account; the account's default line first, every line of the
    // worksheet, then No tax line. No name: it is not part of the account.
    _accountTaxField(acct) {
        const tax = App._accountFormState.tax;
        if (!tax) return '';
        const { sheet, mine } = tax;
        const was = mine && mine.placed ? (mine.line === null ? '__none' : mine.line) : '__default';
        const defLine = mine && mine.default_line ? sheet.lines.find(l => l.key === mine.default_line) : null;
        const defText = mine ? (defLine ? defLine.text : 'no tax line') : 'by its number and type';
        const opts = [`<option value="__default"${was === '__default' ? ' selected' : ''}>Default: ${escapeHtml(defText)}</option>`]
            .concat(sheet.lines.map(l => `<option value="${escapeHtml(l.key)}"${was === l.key ? ' selected' : ''}>${escapeHtml(l.text)}</option>`))
            .concat([`<option value="__none"${was === '__none' ? ' selected' : ''}>No tax line</option>`]).join('');
        const shown = App._TAX_TYPES.includes(acct.account_type);
        return `<div class="form-group" id="account-tax-group"${shown ? '' : ' hidden'}><label for="account-tax-line">Tax line <span style="font-weight:normal; color:var(--gray-500);">(${escapeHtml(sheet.form)}; all lines under Tax Reports → Tax Lines)</span></label>
                        <select id="account-tax-line" data-was="${escapeHtml(was)}">${opts}</select></div>`;
    },

    // Shown for the three P&L types only, as the Type picker says.
    _accountTaxShown() {
        const group = $('#account-tax-group');
        const picker = document.querySelector('select[name=detail_type]');
        const costGroup = $('#account-cost-category-group');
        if (costGroup && picker && picker.selectedOptions[0]) {
            costGroup.hidden = !App._COST_TYPES.includes(picker.selectedOptions[0].dataset.accountType);
        }
        const checkGroup = $('#account-next-check-group');
        if (checkGroup && picker) checkGroup.hidden = picker.value !== 'bank';
        if (!group || !picker || !picker.selectedOptions[0]) return;
        group.hidden = !App._TAX_TYPES.includes(picker.selectedOptions[0].dataset.accountType);
    },

    // After the account is saved: its tax line, when the picker moved.
    async _saveAccountTax(accountId) {
        const tax = App._accountFormState && App._accountFormState.tax;
        const sel = $('#account-tax-line');
        const group = $('#account-tax-group');
        if (!tax || !sel || !group || group.hidden || sel.value === sel.dataset.was) return;
        const change = sel.value === '__default'
            ? { account_id: accountId, line: null, use_default: true }
            : { account_id: accountId, line: sel.value === '__none' ? null : sel.value, use_default: false };
        await API.put(`/tax/worksheets/${encodeURIComponent(tax.slug)}/accounts`, { accounts: [change] });
    },

    // The parents the server would take for the account on the form (#416):
    // the same base type; never the account itself or one under it (the
    // loop guard); under 1100, 2000, a bank or a card any detail type, under
    // any other parent the sub-account takes the parent's detail type, so a
    // bank or card account goes only under those, and a control account,
    // whose detail type is fixed, only under a parent of its own. Inactive
    // accounts are left out, except the parent it has.
    _accountParentChoices(detail) {
        const { acct, accounts, tree } = App._accountFormState;
        if (App._accountStandsAlone(acct)) return [];
        const d = (App._detailTypeList || []).find(x => x.value === detail);
        const base = d ? d.account_type : acct.account_type;
        const mine = acct.id ? tree.family(acct) : new Set();
        return accounts.filter(p => {
            if (mine.has(p.id) || p.account_type !== base) return false;
            if (p.is_active === false && p.id !== acct.parent_id) return false;
            if (App._PINNED_DETAILS.includes(p.detail_type)) return true;
            if (['bank', 'credit_card'].includes(detail)) return false;
            return !acct.is_control || p.detail_type === acct.detail_type;
        });
    },

    _PINNED_DETAILS: ['bank', 'credit_card', 'accounts_receivable', 'accounts_payable'],

    // A control account (1100, 2000, Checking…) is found by its number and
    // takes no new parent; the server refuses one (#416).
    _accountStandsAlone(acct) {
        return !!acct.is_control || ['accounts_receivable', 'accounts_payable'].includes(acct.detail_type);
    },

    _accountParentOptions(selected, detail = App._accountFormState.acct.detail_type, keep = true) {
        const { tree } = App._accountFormState;
        const choices = App._accountParentChoices(detail);
        // the parent it has is always offered on opening, whatever the rule
        // (a chart imported before it): saving a rename must not move it
        const current = tree.byId.get(selected);
        if (keep && current && !choices.includes(current)) choices.push(current);
        // tree order, each named by its full path so two Hotels differ
        const order = App._accountTreeOrder(choices, false);
        return `<option value="">None (a top-level account)</option>` + order.map(({ a: p }) =>
            `<option value="${Number(p.id)}"${p.id === selected ? ' selected' : ''}>${accountLabel(p, tree.path(p), ' ')}</option>`
        ).join('');
    },

    // "Lodging and Hotel (2 sub-accounts)": up to two named, then "and N
    // more", with the count. For the status line's cascade warning (#416).
    _subAccountList(subs) {
        const names = subs.map(s => s.name);
        const list = subs.length <= 2
            ? names.join(' and ')
            : `${names.slice(0, 2).join(', ')} and ${subs.length - 2} more`;
        return `${list} (${App._subAccountCount(subs)})`;
    },

    _subAccountCount(subs) {
        return `${subs.length} sub-account${subs.length === 1 ? '' : 's'}`;
    },

    // A parent other than 1100, 2000, a bank or a card hands its detail type
    // down: choosing one sets the Type picker to it, and the status says how
    // many sub-accounts follow and that a later move out keeps the type —
    // #428's cascade is silent and does not reverse (#416). Set back to None
    // or a pinned parent, the type a parent gave stays: say so, so the P&L
    // family (#429) is not left below Net Operating Income by surprise. The
    // choice is kept as the one a type change comes back to.
    accountParentChanged() {
        const state = App._accountFormState;
        const sel = $('#account-parent');
        const picker = document.querySelector('select[name=detail_type]');
        const parent = state.tree.byId.get(Number(sel.value));
        state.wanted = parent ? parent.id : null;
        const status = $('#account-parent-status');
        const name = (state.acct.name || '').trim() || 'This account';
        // the sub-accounts that follow are the ones _cascade_detail_type
        // retypes: those sharing the account's own detail type, the "old" the
        // cascade starts from (not the picker's, which may already hold the
        // parent's). A child of another type, and anything under it, is left
        // out (#416).
        const subs = state.acct.id
            ? state.tree.sharing(state.acct, state.acct.detail_type)
            : [];

        if (parent && picker && !picker.disabled
            && !App._PINNED_DETAILS.includes(parent.detail_type)
            && picker.value !== parent.detail_type) {
            picker.value = parent.detail_type;
            let msg = `Type set to ${T(parent.detail_type_label)}, the type of ${parent.name}`;
            if (subs.length) msg += `; ${App._subAccountList(subs)} follow`;
            msg += subs.length
                ? '. Moving it back out later keeps the type; change the Type picker then.'
                : '. Moving it back out later keeps the type.';
            status.textContent = msg;
            return;
        }

        // set to None or a pinned parent: a type handed down earlier stays
        const toNoneOrPinned = !parent || App._PINNED_DETAILS.includes(parent.detail_type);
        const cameFromParent = picker && !picker.disabled
            && !App._PINNED_DETAILS.includes(picker.value)
            && (picker.value !== picker.dataset.was || subs.length > 0);
        if (toNoneOrPinned && cameFromParent) {
            const label = (picker.selectedOptions[0]
                ? picker.selectedOptions[0].textContent : picker.value).trim();
            let msg = `${name} keeps ${label}`;
            if (subs.length) msg += ` (and so do its ${App._subAccountCount(subs)})`;
            // the P&L family sits below Net Operating Income only for the two
            // Other types; any other type just needs the picker
            msg += ['other_income', 'other_expense'].includes(picker.value)
                ? `; change the Type picker to move the family back above the Other lines on the ${T('Profit & Loss')}.`
                : '; change the Type picker to give the family another type.';
            status.textContent = msg;
            return;
        }
        status.textContent = '';
    },

    // A new type re-lists the parents. The parent chosen (or the one the
    // account had) stays while the type allows it and comes back when the
    // type does; one that cannot take the type is let go, the status saying
    // so: a type change and a move out from under the parent in one save.
    accountTypeChanged() {
        App._accountTaxShown();
        const state = App._accountFormState;
        const sel = $('#account-parent');
        const picker = document.querySelector('select[name=detail_type]');
        if (!sel || !picker) return;
        if (!('wanted' in state)) state.wanted = state.acct.parent_id ?? null;
        const wanted = state.wanted;
        const original = picker.value === state.acct.detail_type && wanted === state.acct.parent_id;
        sel.innerHTML = App._accountParentOptions(wanted, picker.value, original);
        const parent = state.tree.byId.get(wanted);
        const fits = parent && sel.value === String(wanted) && (original
            || App._PINNED_DETAILS.includes(parent.detail_type) || parent.detail_type === picker.value);
        const status = $('#account-parent-status');
        if (parent && !fits) {
            sel.value = '';
            status.textContent = `No longer under ${parent.name}, which cannot take this type: saved, it is a top-level account.`;
        } else {
            status.textContent = '';
        }
    },

    // Import a chart of accounts from a file (#139 / #161). Dry run first:
    // the server answers with the plan and writes nothing; the second post,
    // with the same file and the same options, applies exactly that plan.
    showChartImport() {
        openModal('Import Chart of Accounts', `
            <form onsubmit="App.previewChartImport(event)">
                <div class="form-group"><label for="chart-import-file">File ${hint(`
                    A CSV in the columns the export writes (Number, Name, Type, optional Parent and
                    Description), any spreadsheet with those headers, or hledger's account list
                    (<code>hledger accounts</code>, <code>accounts --types</code>, or
                    <code>balance -O csv</code>). Accounts you already have are matched by number or
                    name and renamed to the file's names; the control accounts the software posts to by
                    number are kept and renamed, never duplicated.
                    <a href="/static/downloads/chart-of-accounts-template.csv" download>Download a template</a>
                    with the columns and a few example rows.`, 'File')}</label>
                    <input type="file" id="chart-import-file" name="file" accept=".csv,.tsv,.txt,.journal,.xlsx" required></div>
                <div class="form-group">
                    <label style="display:flex; gap:8px; align-items:flex-start; font-weight:normal;">
                        <input type="checkbox" name="replace" style="margin-top:2px;">
                        <span>Replace the seeded chart: deactivate every account the file does not name
                        that has never been used. Control accounts and accounts with history stay.</span>
                    </label>
                </div>
                <div id="chart-import-preview"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Preview</button>
                    <button type="button" class="btn btn-primary" id="chart-import-apply" hidden
                        onclick="App.applyChartImport()">Import</button>
                </div>
            </form>`);
    },

    async _postChartImport(form, dryRun) {
        const fd = new FormData();
        fd.append('file', form.file.files[0]);
        const replace = form.replace.checked ? 1 : 0;
        const resp = await API.fetch(`/api/csv/import/accounts?dry_run=${dryRun ? 1 : 0}&replace=${replace}`,
            { method: 'POST', body: fd, headers: { 'X-Slowbooks-Desktop': '1' } });
        if (!resp.ok) throw new Error(await API.responseError(resp, 'Import failed'));
        return resp.json();
    },

    async previewChartImport(e) {
        e.preventDefault();
        const form = e.target;
        App._chartImportForm = form;
        const box = $('#chart-import-preview');
        box.innerHTML = '<p class="hint">Reading the file…</p>';
        try {
            const plan = await App._postChartImport(form, true);
            // each row as the import will write it (#461): the detail type
            // it gets and the parent it sits under, then the change notes
            const label = { create: 'Create', update: 'Update', skip: 'Skip', deactivate: 'Deactivate', keep: 'Keep', error: 'Error' };
            const rows = plan.rows.map(r => `<tr>
                <td>${label[r.action] || r.action}</td>
                <td style="font-family:var(--font-mono);">${escapeHtml(r.number || '')}</td>
                <td>${escapeHtml(r.name)}</td>
                <td>${escapeHtml(r.type || '')}</td>
                <td>${escapeHtml(r.detail_type_label || '')}</td>
                <td>${escapeHtml([r.parent_number, r.parent_name].filter(Boolean).join(' '))}</td>
                <td style="font-size:11px; color:var(--text-muted);">${escapeHtml([...(r.changes || []), r.note].filter(Boolean).join('; '))}</td>
            </tr>`).join('');
            const errs = plan.errors.map(x => `<li>${escapeHtml(x)}</li>`).join('');
            const writes = plan.created + plan.updated + plan.deactivated;
            box.innerHTML = `
                <p style="margin:8px 0;"><strong>${plan.created} to create, ${plan.updated} to update,
                ${plan.skipped} already there${plan.replace ? `, ${plan.deactivated} to deactivate, ${plan.kept} kept` : ''}.</strong>
                Nothing has been written yet.</p>
                ${errs ? `<ul style="color:var(--danger); font-size:11px; margin:0 0 8px 16px;">${errs}</ul>` : ''}
                <div class="table-container" style="max-height:320px; overflow:auto;"><table>
                    <thead><tr><th scope="col">Action</th><th scope="col">Number</th><th scope="col">Name</th><th scope="col">Type</th><th scope="col">Detail type</th><th scope="col">Parent</th><th scope="col">Notes</th></tr></thead>
                    <tbody>${rows}</tbody></table></div>`;
            const apply = $('#chart-import-apply');
            apply.hidden = writes === 0;
            apply.textContent = `Import ${writes} change${writes === 1 ? '' : 's'}`;
        } catch (err) {
            box.innerHTML = `<p style="color:var(--danger);">${escapeHtml(err.message)}</p>`;
            $('#chart-import-apply').hidden = true;
        }
    },

    async applyChartImport() {
        const form = App._chartImportForm;
        if (!form) return;
        try {
            const done = await App._postChartImport(form, false);
            closeModal();
            toast(`Chart imported: ${done.created} created, ${done.updated} updated${done.replace ? `, ${done.deactivated} deactivated` : ''}`);
            App.navigate('#/accounts');
        } catch (err) { toast(err.message, 'error'); }
    },

    async setAccountActive(id, active) {
        try {
            await API.put(`/accounts/${id}`, { is_active: active });
            toast(active ? 'Account reactivated' : 'Account deactivated — it is hidden from new entries');
            App.navigate('#/accounts');
        } catch (err) { toast(err.message, 'error'); }
    },

    // Only the id crosses into the attribute. It used to carry the name as
    // well, via JSON.stringify inside a double-quoted onclick — so the JSON's
    // own first quote closed the attribute, the handler was the fragment
    // `App.deleteAccount(5, `, and clicking raised a SyntaxError. Silently:
    // no request, no toast, no dialog, on EVERY row, because the break is in
    // the quoting rather than in any particular name.
    //
    // Found at the GUI by both QA agents on the 2.12.0 gate. @skytech checked
    // launcher.log and established that this application had never issued a
    // single DELETE /api/accounts/* — the button was not being refused, it
    // never asked. Nothing automated caught it: the endpoint is correct and
    // well covered, and no test rendered the row and clicked it.
    //
    // The name is looked up here instead. An attribute that carries only
    // numbers cannot be broken by punctuation in somebody's data.
    async deleteAccount(id) {
        let name = `account ${id}`;
        try {
            name = (await API.get(`/accounts/${id}`)).name || name;
        } catch (err) { /* fall back to the id in the prompt */ }
        // Deleting is for an account that was never used. Anything with
        // history, or anything the books resolve by number, is refused by
        // the server with a reason — deactivating is the answer there.
        if (!(await askConfirm(`Delete "${name}"? This only works if nothing has ever posted to it. If it has history, deactivate it instead.`, { danger: true }))) return;
        try {
            await API.del(`/accounts/${id}`);
            toast('Account deleted');
            App.navigate('#/accounts');
        } catch (err) { toast(err.message, 'error'); }
    },

    async saveAccount(e, id) {
        e.preventDefault();
        const data = Object.fromEntries(new FormData(e.target).entries());
        // The picker's choice sets the base type and the bank kind with it
        // (#390); a locked control account sends neither.
        if (data.detail_type) {
            const sel = e.target.detail_type;
            data.account_type = sel.selectedOptions[0].dataset.accountType;
            // bank_kind only when the choice moves into or out of Bank /
            // Credit Card: an untouched field must never clear a register's
            // kind (the server refuses that for a register in use anyway)
            const kinds = ['bank', 'credit_card'];
            const was = sel.dataset.was || '';
            if (kinds.includes(data.detail_type)) {
                if (data.detail_type !== was) data.bank_kind = data.detail_type;
            } else if (kinds.includes(was)) {
                data.bank_kind = null;
            }
        }
        // the parent goes only when it moves: an untouched one must not set
        // off the sub-account checks on a rename (#416)
        const parentSel = e.target.parent_id;
        if (parentSel) {
            if (parentSel.value === (parentSel.dataset.was || '')) delete data.parent_id;
            else data.parent_id = parentSel.value ? Number(parentSel.value) : null;
        }
        // the cost category goes only when it moves; an account that is not
        // for costs names none (#1206)
        const categorySel = e.target.cost_category_id;
        if (categorySel) {
            const hidden = $('#account-cost-category-group')?.hidden;
            const chosen = hidden ? '' : categorySel.value;
            if (chosen === (categorySel.dataset.was || '')) delete data.cost_category_id;
            else data.cost_category_id = chosen ? Number(chosen) : null;
        }
        // the next check number goes only when it moves, and only for a
        // bank account (#1911)
        const nextCheck = e.target.next_check_number;
        delete data.next_check_number;
        if (nextCheck) {
            const send = App._nextCheckToSend(nextCheck.value, nextCheck.dataset.was,
                (data.detail_type || (e.target.detail_type && e.target.detail_type.value)) === 'bank');
            if (send !== undefined) data.next_check_number = send;
        }
        const box = $('#account-form-error');
        if (box) box.textContent = '';
        try {
            const saved = id ? await API.put(`/accounts/${id}`, data) : await API.post('/accounts', data);
            try {
                await App._saveAccountTax(id || (saved && saved.id));
            } catch (err) {
                toast(`${id ? 'Account updated' : 'Account created'}, but its tax line was not saved: ${err.message}`, 'error');
                closeModal();
                App.navigate('#/accounts');
                return;
            }
            toast(id ? 'Account updated' : 'Account created');
            closeModal();
            App.navigate('#/accounts');
        } catch (err) {
            // the server's sentence, in the form beside what it is about
            const msg = String(err.message || err);
            if (box) box.textContent = msg.charAt(0).toUpperCase() + msg.slice(1);
            else toast(msg, 'error');
        }
    },

    // Feature 4: Unified Global Search
    _searchTimeout: null,
    // The hits take the keyboard: ArrowDown from the search box lands on
    // the first, the arrows walk them, Enter or Space opens one, Escape
    // goes back to the box. A search is the only way from anywhere to a
    // class page or an account register, so it cannot be mouse-only.
    searchFocusFirst() {
        const first = document.querySelector('#search-results:not(.hidden) .search-item[tabindex]');
        return focusFor(first, true);  // ArrowDown from the box: the keyboard's
    },
    searchItemKey(e) {
        const items = $$('#search-results .search-item[tabindex]');
        const i = items.indexOf(e.currentTarget);
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.click(); }
        else if (e.key === 'ArrowDown' && items[i + 1]) { e.preventDefault(); focusFor(items[i + 1], true); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); focusFor(i > 0 ? items[i - 1] : $('#global-search'), true); }
        else if (e.key === 'Escape') { e.preventDefault(); closeSearchDropdown(); $('#global-search')?.focus(); }
    },
    // A customer or vendor found by one of its contacts (#1231):
    // "Harbor Supply · Contact: Avery Quill".
    searchContactText(owner) {
        return owner.contact ? `${owner.name} · Contact: ${owner.contact}` : owner.name;
    },
    // A Transactions hit (#695): "Check #1042 · 09/02/2026 · City Water ·
    // August water · $125.00", and "(void)" on one that was voided.
    _searchTransactions: [],
    searchTransactionText(t) {
        const word = sourceWord(t.source_type, t.source_kind) + (t.reference ? ` #${t.reference}` : '');
        const memo = t.memo || t.description;
        const said = [word, formatDate(t.date), t.payee, memo !== t.payee ? memo : '', formatCurrency(t.total)]
            .filter(Boolean).join(' · ');
        return t.voided ? `${said} (void)` : said;
    },
    async openSearchTransaction(id) {
        const t = (App._searchTransactions || []).find(x => x.id === id);
        if (!t) return;
        if (t.source_type === 'bank_entry' && t.register_account_id && typeof BankingPage !== 'undefined') {
            // a "(void)" hit opens with its voided rows drawn though Hide
            // voided is ticked (W-113), for that visit only
            App.navigate(await BankingPage.hrefShowing(t.register_account_id, t.date, { showVoided: !!t.voided }));
            return;
        }
        App.navigate(String(t.link || `#/journal/${t.id}`).replace(/^\//, ''));
    },
    _searchVersion: 0,
    // Search the live menu, including folded sections. The menu's own
    // visibility and the Fast Rack rules both apply at lookup and activation.
    searchCommands() {
        const commands = [];
        const pages = new Set();
        for (const link of $$('#sidebar .nav-links a.nav-link[data-page]')) {
            if (link.closest('[hidden], .hidden, [aria-disabled="true"]')) continue;
            const page = link.dataset.page;
            const item = FastRack.CATALOG.find(c => c.kind === 'nav' && c.target === link.hash);
            if (!FastRack.allowed(item || { page, write: !!link.closest('[data-write]') })) continue;
            const label = [...link.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
            if (!label) continue;
            pages.add(page);
            commands.push({ id: link.hash, label, section: 'Screens', run: () => App.navigate(link.hash) });
        }
        for (const [id, page] of [['create_invoice', 'invoices'], ['enter_bill', 'bills'], ['receive_payment', 'payments']]) {
            const item = FastRack.byId(id);
            if (pages.has(page) && FastRack.allowed(item)) {
                commands.push({ id, label: FastRack.label(item), section: 'Actions', run: () => FastRack.go(item) });
            }
        }
        commands.push(
            { id: 'theme', label: 'Toggle Dark Mode', section: 'Actions', run: () => App.toggleTheme() },
            { id: 'sidebar', label: 'Toggle Sidebar', section: 'Actions', run: () => App.toggleSidebar() },
        );
        return commands;
    },
    // Each word typed starts a word of the name: "cha" is the Chart of
    // Accounts and CC Charges, "har" is neither.
    searchCommandMatches(label, query) {
        const words = text => text.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
        const typed = words(query), name = words(label);
        return typed.length > 0 && typed.every(t => name.some(w => w.startsWith(t)));
    },
    showSearchCommands(query) {
        const list = $('#search-commands');
        list.replaceChildren();
        let section;
        for (const command of App.searchCommands()) {
            if (!App.searchCommandMatches(command.label, query)) continue;
            if (section !== command.section) {
                section = command.section;
                const heading = document.createElement('div');
                heading.className = 'search-section';
                heading.textContent = section;
                list.append(heading);
            }
            const hit = document.createElement('div');
            hit.className = 'search-item';
            hit.tabIndex = 0;
            hit.setAttribute('role', 'button');
            hit.textContent = command.label;
            hit.onkeydown = App.searchItemKey;
            hit.onclick = () => {
                const current = App.searchCommands().find(c => c.id === command.id);
                closeSearchDropdown();
                // Focus is let go, as a record's hit lets it go: in the box
                // the Alt letters are typing, not shortcuts.
                document.activeElement?.blur();
                current?.run();
            };
            list.append(hit);
        }
    },
    // The records found, above the screens and actions. The hit the keyboard
    // is on keeps it when it is found again; otherwise the box has it back.
    showSearchRecords(html) {
        const records = $('#search-records');
        const active = document.activeElement;
        const held = records.contains(active) ? active.getAttribute('onclick') : null;
        records.innerHTML = html;
        if (held) {
            const again = $$('#search-records .search-item[tabindex]').find(hit => hit.getAttribute('onclick') === held);
            focusFor(again || $('#global-search'), true);
        } else if ($('#search-commands').contains(active)) {
            active.scrollIntoView({ block: 'nearest' });  // the records pushed it down
        }
    },

    async globalSearch(query) {
        const dropdown = $('#search-results');
        if (!dropdown) return;
        clearTimeout(App._searchTimeout);
        const version = ++App._searchVersion;
        query = (query || '').trim();
        if (query.length < 2) { dropdown.classList.add('hidden'); return; }
        const records = $('#search-records');
        const commands = $('#search-commands');
        App.showSearchCommands(query);
        // The last search's records stay up until this one's arrive; not
        // those of a list that was closed, nor its "No results" over a
        // screen that was found.
        if (dropdown.classList.contains('hidden')
            || (commands.childElementCount && !records.querySelector('[tabindex]'))) records.replaceChildren();
        dropdown.classList.toggle('hidden', !records.childElementCount && !commands.childElementCount);
        App._searchTimeout = setTimeout(async () => {
            try {
                const results = await API.get(`/search?q=${encodeURIComponent(query)}`);
                if (version !== App._searchVersion) return;
                let html = '';
                // A document reads "number · who · amount", so a search for an
                // amount (612.30) shows which document matched.
                const doc = (num, who, amt) => [num, who, formatCurrency(amt)].filter(Boolean).join(' · ');
                const sections = [
                    // a customer or vendor opens its own page (its documents and
                    // payments), not the whole list; one found by a contact
                    // (#1231) names the contact that matched
                    { key: 'customers', label: T('Customers'), onClick: (item) => `App.navigate('#/customers/${Number(item.id)}');closeSearchDropdown();`,
                      text: (c) => App.searchContactText(c) },
                    { key: 'vendors', label: 'Vendors', onClick: (item) => `App.navigate('#/vendors/${Number(item.id)}');closeSearchDropdown();`,
                      text: (v) => App.searchContactText(v) },
                    // an employee by name or employee number opens its details;
                    // only the id crosses into the attribute
                    { key: 'employees', label: 'Employees', onClick: (item) => `EmployeesPage.viewDetails(${Number(item.id)});closeSearchDropdown();`,
                      text: (e) => e.employee_number ? `${e.name} · No. ${e.employee_number}` : e.name },
                    { key: 'items', label: 'Items', onClick: (item) => `App.navigate('#/items');closeSearchDropdown();` },
                    // an account opens its register (#240): the bank register for a
                    // bank or card account, the drill-down for the rest
                    { key: 'accounts', label: 'Accounts', onClick: (item) => `App.openAccountRegister(${Number(item.id)}, ${item.bank_kind ? 1 : 0});closeSearchDropdown();`,
                      text: (a) => `${accountWords(a, null, ' ')}${a.is_active === false ? ' (inactive)' : ''}` },
                    // a class opens its own page (#234); only the id crosses into the attribute
                    { key: 'classes', label: T('Classes'), onClick: (item) => `App.navigate('#/classes/${Number(item.id)}');closeSearchDropdown();`,
                      text: (c) => c.is_archived ? `${c.name} (archived)` : c.name },
                    { key: 'invoices', label: T('Invoices'), onClick: (item) => `InvoicesPage.view(${item.id});closeSearchDropdown();`,
                      text: (i) => doc(i.invoice_number, i.customer_name, i.total) },
                    { key: 'sales_receipts', label: T('Sales Receipts'), onClick: (item) => `SalesReceiptsPage.view(${item.id});closeSearchDropdown();`,
                      text: (i) => doc(i.invoice_number, i.customer_name, i.total) },
                    { key: 'estimates', label: 'Estimates', onClick: (item) => `App.navigate('#/estimates');closeSearchDropdown();`,
                      text: (i) => doc(i.estimate_number, i.customer_name, i.total) },
                    { key: 'credit_memos', label: 'Credit Memos', onClick: (item) => `App.navigate('#/credit-memos');closeSearchDropdown();`,
                      text: (i) => doc(i.memo_number, i.customer_name, i.total) },
                    { key: 'bills', label: 'Bills', onClick: (item) => `BillsPage.view(${item.id});closeSearchDropdown();`,
                      text: (i) => doc(i.bill_number, i.vendor_name, i.total) },
                    { key: 'payments', label: 'Payments', onClick: (item) => `PaymentsPage.view(${item.id});closeSearchDropdown();`,
                      text: (i) => doc(formatDate(i.date), i.customer_name, i.amount) },
                    // any posting by its memo, reference, check number or
                    // amount (#695): it opens as a drill-down's line does,
                    // a bank entry on its register; only the id crosses
                    // into the attribute
                    { key: 'transactions', label: 'Transactions', onClick: (item) => `App.openSearchTransaction(${Number(item.id)});closeSearchDropdown();`,
                      text: (t) => App.searchTransactionText(t) },
                ];
                App._searchTransactions = results.transactions || [];
                for (const sec of sections) {
                    if (App.featureOff('search', sec.key)) continue;  // an area turned off (#1320)
                    const items = results[sec.key];
                    if (items && items.length > 0) {
                        html += `<div class="search-section">${sec.label}</div>`;
                        items.forEach(item => {
                            const label = sec.text ? sec.text(item) : (item.display || item.name || item.invoice_number || `#${item.id}`);
                            html += `<div class="search-item" tabindex="0" onclick="${sec.onClick(item)}" onkeydown="App.searchItemKey(event)">${escapeHtml(label)}</div>`;
                        });
                    }
                }
                if (!html && !commands.childElementCount) html = `<div class="search-item" style="color:var(--text-muted);">No results</div>`;
                App.showSearchRecords(html);
                dropdown.classList.remove('hidden');
            } catch (e) {
                if (version !== App._searchVersion) return;
                App.showSearchRecords('<div class="search-section">Record search unavailable</div>');
                dropdown.classList.remove('hidden');
            }
        }, 300);
    },

    // CSV Import/Export page — Feature 14
    async renderCSV() {
        return `
            <div class="page-header">
                <h2>CSV Import / Export</h2>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:24px;">
                <div class="settings-section">
                    <div class="settings-h-row"><h3>Export</h3>${hint('Download data as CSV files.', 'Export')}</div>
                    <div style="display:flex; flex-direction:column; gap:8px;">
                        <a href="/api/csv/export/customers" class="btn btn-secondary" download>Export ${T('Customers')}</a>
                        <a href="/api/csv/export/vendors" class="btn btn-secondary" download>Export Vendors</a>
                        <a href="/api/csv/export/employees" class="btn btn-secondary" download data-admin>Export Employees</a>
                        <a href="/api/csv/export/items" class="btn btn-secondary" download>Export Items</a>
                        <a href="/api/csv/export/invoices" class="btn btn-secondary" download>Export ${T('Invoices')}</a>
                        <a href="/api/csv/export/bills" class="btn btn-secondary" download>Export Bills</a>
                        <a href="/api/csv/export/sales-receipts" class="btn btn-secondary" download>Export ${T('Sales Receipts')}</a>
                        <a href="/api/csv/export/deposits" class="btn btn-secondary" download>Export Deposits</a>
                        <a href="/api/csv/export/classes" class="btn btn-secondary" download>Export ${T('Classes')}</a>
                        <a href="/api/csv/export/jobs" class="btn btn-secondary" download>Export ${T('Jobs')}</a>
                        <a href="/api/csv/export/accounts" class="btn btn-secondary" download>Export Chart of Accounts</a>
                    </div>
                </div>
                <div class="settings-section" data-write>
                    <div class="settings-h-row"><h3>Import</h3>${hint('Upload CSV files to import data.', 'Import')}</div>
                    <form id="csv-import-form" onsubmit="App.importCSV(event)">
                        <div class="form-group"><label for="csv-entity">Entity Type ${hint(App._csvImportHelpHtml('customers'), 'Entity Type', 'csv-import-help')}</label>
                            <select name="entity_type" id="csv-entity" aria-describedby="csv-import-help" onchange="App.csvImportHelp(this.value)">
                                <option value="customers">${T('Customers')}</option>
                                <option value="vendors">Vendors</option>
                                <option value="items">Items</option>
                                <option value="accounts">Chart of Accounts</option>
                                <option value="invoices">${T('Invoices')}</option>
                            </select></div>
                        <div class="form-group"><label>CSV File</label>
                            <input type="file" name="file" accept=".csv,.tsv,.txt,.xlsx" required></div>
                        <button type="submit" class="btn btn-primary">Import</button>
                    </form>
                    <div id="csv-import-results" style="margin-top:12px;"></div>
                </div>
            </div>`;
    },

    // The columns each list import reads, as the server matches them
    // (app/services/csv_import.py: case, spaces and underscores aside, with
    // the aliases in brackets), and the template to start from (#710). The
    // headings are a file's, not the screen's words: a nonprofit's donor
    // list may say Donor (the importer reads it), and Income Account stays.
    _CSV_IMPORT_COLUMNS: {
        customers: {
            template: 'customers-template.csv',
            columns: () => `Name (or ${T('Customer')}, ${T('Customer')} Name), Company, Email, Phone, Address (or Street), City, State, ZIP, Terms`,
        },
        vendors: {
            template: 'vendors-template.csv',
            columns: 'Name (or Vendor, Vendor Name, Payee), Company, Email, Phone, Address (or Street), City, State, ZIP, Terms',
        },
        items: {
            template: 'items-template.csv',
            // the custom fields the company uses (#2015) follow, each by its
            // stable heading and the company's own name for it; a company
            // that names none reads the line it always read
            columns: () => 'Name (or Item, Item Name), Code, Type (service, product, material or labor), Description, '
                + 'Rate (or Price, Sales Price), Cost (or Unit Cost), Income Account (number or name; blank is 4000), ' // literal face: the file's column heading
                + 'Negative Price (yes for a discount item)'
                + (typeof ItemsPage === 'undefined' ? [] : ItemsPage.customFields())
                    .map(f => `, Custom ${f.key.slice(-1)} (or ${f.name})`).join(''),
        },
        accounts: {
            template: 'chart-of-accounts-template.csv',
            // a Name written Parent:Child with Parent blank is a sub-account (W-119)
            columns: 'Number, Name (a sub-account may be written Parent:Child, its type left blank to take the parent\'s), Type, Parent, Description, Active',
        },
        // SlowBooks' own invoice layout (#882; app/services/csv_invoice_import.py):
        // the headings exactly, one row per line, a note per column.
        invoices: {
            templateUrl: '/api/csv/import/invoices/template',
            notes: () => [
                ['invoice_number', `required. Rows that share a number are one ${T('invoice')}, their lines in row order. A number already in the books is refused, never given another.`],
                ['date', 'required. 2026-11-02 or 11/02/2026.'],
                ['due_date', `optional. Blank, it comes from the ${T('customer')}'s terms.`],
                ['customer', `required: the name as it is on the ${T('Customers')} list ("Parent: Sub" for a sub-${T('customer')}). It must already exist; nothing posts until every one is found.`],
                ['item', 'optional: the item\'s code or name. Blank, the line posts to the default income account, as a description-only line on the form does.'],
                ['description', 'the line\'s text. Blank, the item\'s description.'],
                ['quantity', 'required, 0 or more. Blank is 1.'],
                ['rate', 'required: the price of one. Blank, the item\'s rate.'],
                ['taxable', `optional: yes or no. Blank, the item's or the ${T('customer')}'s rule.`],
                ['memo', `optional: the ${T('invoice')}'s memo.`],
                ['class', `optional: a name on the ${T('Classes')} list.`],
                ['job', `optional: one of the ${T('customer')}'s ${T('jobs')}, by name.`],
            ],
        },
    },

    _csvImportHelpHtml(entity) {
        const spec = App._CSV_IMPORT_COLUMNS[entity];
        if (!spec) return '';
        if (spec.notes) {
            const items = spec.notes().map(([column, note]) => `<li><code>${escapeHtml(column)}</code>: ${escapeHtml(note)}</li>`).join('');
            return `Columns, with these headings, in any order: <ul style="margin:4px 0 4px 18px;">${items}</ul>`
                + `A dry run comes first and shows what would post; nothing posts while any row is refused. `
                + `<a href="${spec.templateUrl}" download>Download the template</a>`
                + ` (<a href="/api/csv/templates/${entity}.xlsx" download>Excel .xlsx</a>).`;
        }
        const required = entity === 'accounts' ? '' : ' Only Name is required; headings match in any case, and other columns are ignored.';
        const columns = typeof spec.columns === 'function' ? spec.columns() : spec.columns;
        return `Columns read: ${escapeHtml(columns)}.${required} `
            + `<a href="/static/downloads/${spec.template}" download>Download a template</a>`
            + ` (<a href="/api/csv/templates/${entity}.xlsx" download>Excel .xlsx</a>).`;
    },

    // The columns follow the type, inside the Entity Type note (#977): its
    // body's markup swapped (a list and a template link, so not
    // Hints.setText's plain words), the field's name kept at its head
    csvImportHelp(entity) {
        const body = $('#csv-import-help');  // the note's text: hint()'s id names it
        if (!body) return;
        const head = body.querySelector('.hint-pop-title');
        body.innerHTML = App._csvImportHelpHtml(entity);
        if (head) body.insertBefore(head, body.firstChild);
    },

    async importCSV(e) {
        e.preventDefault();
        const form = e.target;
        const entity = form.entity_type.value;
        if (entity === 'invoices') return App._importInvoices(form.file.files[0], true);
        const formData = new FormData();
        formData.append('file', form.file.files[0]);
        try {
            // The chart import is a dry run by default; this page applies directly.
            const query = entity === 'accounts' ? '?dry_run=0' : '';
            const resp = await API.fetch(`/api/csv/import/${entity}${query}`, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Import failed'));
            const data = await resp.json();
            const n = data.created ?? data.imported ?? 0;
            let html = `<div style="color:var(--text-success); font-size:11px;">Imported ${n} ${entity === 'accounts' ? 'accounts' : entity}${data.updated ? `, updated ${data.updated}` : ''}${data.skipped ? `, ${data.skipped} already there` : ''}.</div>`;
            if (data.errors && data.errors.length > 0) {
                html += `<div style="color:var(--danger); font-size:11px; margin-top:6px;">Errors:<br>${data.errors.map(e => escapeHtml(e)).join('<br>')}</div>`;
            }
            $('#csv-import-results').innerHTML = html;
        } catch (err) {
            $('#csv-import-results').innerHTML = `<div style="color:var(--danger); font-size:11px;">${escapeHtml(err.message)}</div>`;
        }
    },

    // The invoice import (#882): a dry run first, its report, and a button
    // that posts the same file once nothing in it is refused.
    async _importInvoices(file, dryRun) {
        const out = $('#csv-import-results');
        const formData = new FormData();
        formData.append('file', file);
        try {
            const resp = await API.fetch(`/api/csv/import/invoices?dry_run=${dryRun ? 1 : 0}`, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Import failed'));
            const data = await resp.json();
            App._csvInvoiceFile = dryRun ? file : null;
            out.innerHTML = App._invoiceImportReportHtml(data);
        } catch (err) {
            out.innerHTML = `<div style="color:var(--danger); font-size:11px;">${escapeHtml(err.message)}</div>`;
        }
    },

    postInvoiceImport() {
        if (App._csvInvoiceFile) return App._importInvoices(App._csvInvoiceFile, false);
    },

    _invoiceImportReportHtml(d) {
        const errors = d.errors || [];
        const docs = d.documents || [];
        const word = n => (n === 1 ? T('invoice') : T('invoices'));
        let head;
        if (d.posted) {
            head = `<div style="color:var(--text-success);">Posted ${docs.length} ${word(docs.length)}, ${formatCurrency(d.total)}.</div>`;
        } else if (d.dry_run) {
            head = `<div><strong>Dry run</strong>: nothing was posted.</div>`;
        } else {
            head = `<div style="color:var(--danger);">Nothing was posted: fix the rows below and import the file again.</div>`;
        }
        const unknown = d.customers_unknown || [];
        const summary = `<div style="margin-top:4px;">${d.invoices} ${word(d.invoices)}, ${d.lines} ${d.lines === 1 ? 'line' : 'lines'}; `
            + `${d.customers_matched} ${d.customers_matched === 1 ? T('customer') : T('customers')} matched`
            + `${unknown.length ? `, ${unknown.length} not found (${unknown.map(n => escapeHtml(n)).join(', ')})` : ''}; `
            + `${d.items_matched} ${d.items_matched === 1 ? 'item' : 'items'} matched. `
            + `Subtotal ${formatCurrency(d.subtotal)}, tax ${formatCurrency(d.tax)}, total ${formatCurrency(d.total)}.</div>`;
        const rows = docs.map(x => `<tr><td>${escapeHtml(String(x.row))}</td><td>${escapeHtml(x.invoice_number)}</td><td>${escapeHtml(x.customer)}</td>`
            + `<td>${escapeHtml(formatDate(x.date))}</td><td>${escapeHtml(x.due_date ? formatDate(x.due_date) : '')}</td><td class="amount">${escapeHtml(String(x.lines))}</td>`
            + `<td class="amount">${formatCurrency(x.total)}</td></tr>`).join('');
        const table = rows ? `<div class="table-container" style="max-height:320px; overflow:auto; margin-top:6px;"><table>
            <thead><tr><th scope="col">Row</th><th scope="col">Number</th><th scope="col">${T('Customer')}</th><th scope="col">Date</th><th scope="col">Due</th><th scope="col" class="amount">Lines</th><th scope="col" class="amount">Total</th></tr></thead>
            <tbody>${rows}</tbody></table></div>` : '';
        const refused = errors.length
            ? `<div style="color:var(--danger); margin-top:6px;">Refused (${errors.length}):<br>${errors.map(e => escapeHtml(e)).join('<br>')}</div>`
            : '';
        const post = d.dry_run && !errors.length && docs.length
            ? `<button type="button" class="btn btn-primary" style="margin-top:8px;" onclick="App.postInvoiceImport()">Post ${docs.length} ${word(docs.length)}</button>`
            : '';
        return `<div style="font-size:11px;">${head}${summary}${table}${refused}${post}</div>`;
    },

    // Quick Entry mode — batch invoice entry for paper invoice backlog
    async renderQuickEntry() {
        const [customers, items, settings] = await Promise.all([
            API.get('/customers?active_only=true&tree=1'),
            API.get('/items?active_only=true'),
            API.get('/settings'),
            PaymentTerms.load(),
            // the company's classes, for the line Class cell (#1051)
            App.qeLineClasses() ? Nonprofit.loadFunds() : null,
        ]);
        App._qeCustomers = customers;
        App._qeClassId = null;
        App._qeItems = items;
        App._qeLineCount = 1;
        // Sales tax as on the New Invoice form (#802): the company's rate to
        // start with, which the operator can change for the batch; each line
        // taxed by its Tax box (the item's flag, else the company's "new
        // lines are taxable"); nothing for a non-taxable customer.
        const taxPct = +(parseFloat(settings.default_tax_rate || '0') || 0).toFixed(4);
        App._qeTaxPct = taxPct;
        // files attached before the save (#881): this page's form holds
        // them, and leaving the page discards what is left (the route's mount)
        PendingFiles.reset();
        // the save key as this system spells it (⌘Return on a Mac, #1316)
        const saveKey = (typeof SaveKeys === 'undefined' ? 'Ctrl+Enter' : SaveKeys.shown().text);
        const custOpts = customers.map(c => `<option value="${c.id}">${escapeHtml(customerLabel(c))}</option>`).join('');
        // "+ New Customer", as on the New Invoice form (#484): the customer
        // is added in place and picked, and nothing else typed is lost. A
        // read-only or accountant sign-in is not offered it (the server
        // would refuse the save).
        const addCust = App.isLocked() ? '' : `<option value="__new__">+ ${T('New Customer')}</option>`;
        return `
            <div class="page-header">
                <h2>Quick Entry Mode</h2>
                <div style="font-size:10px; color:var(--text-muted);">
                    Batch invoice entry — for entering paper invoices quickly
                    ${hint(`Enter invoice details and press <strong>Save &amp; Next</strong> (or ${saveKey}) to save and immediately start a new invoice.`, 'Quick Entry Mode')}
                </div>
            </div>
            <form id="qe-form" onsubmit="App.saveQuickEntry(event)">
                <div class="form-grid">
                    <div class="form-group"><label>${T('Customer')} *</label>
                        <select name="customer_id" id="qe-customer" required onchange="App.qeCustomerSelected(this.value)"><option value="">Select...</option>${addCust}${custOpts}</select>
                        ${App.isLocked() ? '' : `<div id="qe-new-customer-form" style="display:none; margin-top:8px; padding:8px; border:1px solid var(--gray-300); border-radius:4px; background:var(--primary-light);"
                            onkeydown="App.qeNewCustomerKey(event)">
                            <div style="font-weight:700; font-size:11px; margin-bottom:6px;">Quick Add ${T('Customer')}</div>
                            <input id="qe-new-cust-name" placeholder="Name *" aria-label="${T('Customer')} name" aria-required="true" maxlength="200" style="width:100%; margin-bottom:4px;">
                            <input id="qe-new-cust-email" type="email" placeholder="Email" aria-label="${T('Customer')} email" style="width:100%; margin-bottom:4px;">
                            <input id="qe-new-cust-phone" type="tel" placeholder="Phone" aria-label="${T('Customer')} phone" style="width:100%; margin-bottom:4px;">
                            <div style="display:flex; gap:6px;">
                                <button type="button" class="btn btn-sm btn-primary" onclick="App.qeSaveNewCustomer()">Save</button>
                                <button type="button" class="btn btn-sm btn-secondary" onclick="App.qeCancelNewCustomer()">Cancel</button>
                            </div>
                        </div>`}</div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" id="qe-date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Terms</label>
                        <select name="terms" id="qe-terms">
                            ${PaymentTerms.optionsHtml('Net 30')}
                        </select></div>
                    <div class="form-group"><label>PO #</label>
                        <input name="po_number" id="qe-po"></div>
                    <div class="form-group"><label for="qe-tax-rate">Sales Tax Rate (%)</label>
                        <input name="tax_rate" id="qe-tax-rate" type="number" step="0.0001" value="${taxPct}" oninput="App.qeRecalc()"></div>
                </div>
                <h3 style="margin:12px 0 8px; font-size:14px;">Line Items</h3>
                <table class="line-items-table">
                    <thead><tr><th scope="col">Item</th><th scope="col">Description</th>${App.qeLineClasses() ? Nonprofit.classHeadHtml() : ''}<th scope="col" class="col-qty">Qty</th><th scope="col" class="col-rate">Rate</th><th scope="col" class="col-amount">Amount</th><th scope="col" title="Sales tax applies to this line">Tax</th><th scope="col" class="col-amount">Sales Tax</th></tr></thead>
                    <tbody id="qe-lines">${App._qeLineHtml(0)}</tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="App.qeAddLine()">+ Add Line</button>
                ${PendingFiles.stripHtml()}
                <div style="margin-top:12px; display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <div id="qe-tax-summary" style="font-size:11px; color:var(--text-muted);">Subtotal: <span id="qe-subtotal">$0.00</span> · Tax: <span id="qe-tax">$0.00</span></div>
                        <div id="qe-total" style="font-size:16px; font-weight:700; color:var(--qb-navy);">Total: $0.00</div>
                    </div>
                    <div class="form-actions" style="margin:0;">
                        <button type="submit" class="btn btn-primary" data-write>Save & Next (${saveKey})</button>
                    </div>
                </div>
            </form>
            <div id="qe-log" style="margin-top:16px;"></div>`;
    },

    // The customer picker's "+ New Customer" opens the quick add under it;
    // any other choice closes it.
    qeCustomerSelected(value) {
        const box = $('#qe-new-customer-form');
        if (!box) return;
        const open = value === '__new__';
        box.style.display = open ? 'block' : 'none';
        if (open) { const n = $('#qe-new-cust-name'); if (n && !n.value) n.focus(); }
        // a non-taxable customer's lines carry no tax (TaxExempt)
        App.qeRecalc();
    },

    // What the keyboard is on for the customer: the type-ahead box when the
    // select has one.
    _qeFocusCustomer() {
        const sel = $('#qe-customer');
        const target = sel && sel._cbx ? sel._cbx.box : sel;
        if (target) target.focus();
    },

    // Enter saves the customer, not the invoice; Escape closes the quick add.
    qeNewCustomerKey(e) {
        if (e.key === 'Enter' && e.target.tagName !== 'BUTTON' && !e.ctrlKey && !e.metaKey) {
            e.preventDefault(); e.stopPropagation(); App.qeSaveNewCustomer();
        } else if (e.key === 'Escape') {
            e.preventDefault(); e.stopPropagation(); App.qeCancelNewCustomer();
        }
    },

    // POST /customers, then the customer is on the list and picked, the
    // quick add closes, and the focus goes back to the customer picker. The
    // date, terms, PO and lines stay as typed.
    async qeSaveNewCustomer() {
        const box = $('#qe-new-customer-form');
        if (!box || box.dataset.saving) return null;
        const nameEl = $('#qe-new-cust-name');
        const name = nameEl.value.trim();
        if (!name) { toast(`${T('Customer')} name is required`, 'error'); nameEl.focus(); return null; }
        box.dataset.saving = '1';
        let cust;
        try {
            cust = await API.post('/customers', {
                name,
                email: $('#qe-new-cust-email').value.trim() || null,
                phone: $('#qe-new-cust-phone').value.trim() || null,
            });
        } catch (err) {
            delete box.dataset.saving;
            const dupes = err.status === 409 && err.detail && err.detail.duplicates;
            toast(dupes ? `Not added: ${dupes.map(d => d.name).join(', ')} is already a ${T('customer')}` : err.message, 'error');
            nameEl.focus();
            return null;
        }
        delete box.dataset.saving;
        (App._qeCustomers = App._qeCustomers || []).push(cust);
        const sel = $('#qe-customer');
        if (sel && !sel.querySelector(`option[value="${cust.id}"]`)) {
            sel.insertAdjacentHTML('beforeend', `<option value="${cust.id}">${escapeHtml(customerLabel(cust))}</option>`);
        }
        if (sel) {
            sel.value = String(cust.id);
            if (sel._cbx) sel._cbx.sync();
        }
        ['name', 'email', 'phone'].forEach(k => { $(`#qe-new-cust-${k}`).value = ''; });
        box.style.display = 'none';
        App.qeRecalc();
        toast(`${T('Customer')} "${cust.name}" added`);
        App._qeFocusCustomer();
        return cust;
    },

    qeCancelNewCustomer() {
        const box = $('#qe-new-customer-form');
        if (box) box.style.display = 'none';
        const sel = $('#qe-customer');
        if (sel) { sel.value = ''; if (sel._cbx) sel._cbx.sync(); }
        App.qeRecalc();
        App._qeFocusCustomer();
    },

    _qeLineCount: 1,
    // A Class on each line (#1051), drawn where the company has a class of
    // its own (Nonprofit.lineClassShown, the invoice form's rule). Quick
    // Entry has no header class, so the empty choice is "No class". A new
    // line, and the next invoice's first line, start with the class of the
    // line above: the last one chosen.
    _qeClassId: null,
    qeLineClasses() { return typeof Nonprofit !== 'undefined' && !!Nonprofit.classCellHtml; },
    qeLastClass() {
        const rows = $$('#qe-lines tr');
        const last = rows[rows.length - 1];
        return last && App.qeLineClasses() ? Nonprofit.fundFromRow(last, 'line-class') : null;
    },

    // One Quick Entry line. Its Tax box starts as a new invoice line's does
    // (TaxDefault) and follows the item picked; the last cell shows the tax
    // the line will be charged (#802).
    _qeLineHtml(idx) {
        const taxed = TaxDefault.checked(null);
        const pct = $('#qe-tax-rate')?.value ?? App._qeTaxPct;
        const taxText = taxed ? `${formatCurrency(0)} at ${SalesLines.taxPercent((parseFloat(pct) || 0) / 100)}%` : 'None';
        return `
            <tr data-qeline="${idx}">
                <td><select class="line-item" onchange="App.qeItemSelected(${idx})">${ItemQuickAdd.options(App._qeItems)}</select></td>
                <td><input class="line-desc" value=""></td>
                ${App.qeLineClasses() ? Nonprofit.classCellNoHeaderHtml('line-class', App._qeClassId) : ''}
                <td><input class="line-qty" type="number" step="0.0001" value="1" oninput="App.qeRecalc()"></td>
                <td><input class="line-rate money" type="number" step="0.0001" min="0" value="0" oninput="App.qeRecalc()"></td>
                <td class="col-amount line-amount">$0.00</td>
                <td style="text-align:center"><input type="checkbox" class="line-taxable" title="Sales tax applies to this line" aria-label="Sales tax applies to this line" ${taxed} onchange="App.qeRecalc()"></td>
                <td class="col-amount line-tax">${taxText}</td>
            </tr>`;
    },

    qeAddLine() {
        App._qeClassId = App.qeLastClass();
        const idx = App._qeLineCount++;
        $('#qe-lines').insertAdjacentHTML('beforeend', App._qeLineHtml(idx));
        App.qeRecalc();
    },

    qeItemSelected(idx) {
        const row = $(`[data-qeline="${idx}"]`);
        if (ItemQuickAdd.selected(row.querySelector('.line-item'), App._qeItems, () => App.qeItemSelected(idx))) return;
        // description, price and the item's tax flag, as on the invoice form
        if (SalesLines.fillFromItem(row, App._qeItems)) App.qeRecalc();
    },

    // The tax a line will be charged, as its Sales Tax cell reads it:
    // "$0.83 at 8.25%", or "None" for a line its Tax box leaves out (and
    // every line of a non-taxable customer, whose boxes TaxExempt holds off).
    qeLineTax(row, taxPct) {
        const box = row.querySelector('.line-taxable');
        if (box && !box.checked) return { tax: 0, text: 'None' };
        const qty = parseFloat(row.querySelector('.line-qty')?.value) || 0;
        const rate = parseFloat(row.querySelector('.line-rate')?.value) || 0;
        const tax = SalesLines.tax(SalesLines.cents(qty * rate), taxPct);
        const pct = SalesLines.taxPercent((parseFloat(taxPct) || 0) / 100);
        return { tax, text: `${formatCurrency(tax)} at ${pct}%` };
    },

    // Every line's amount and tax, and the Subtotal / Tax / Total under the
    // lines: the figures the server will post (SalesLines.totals, tax on the
    // rounded taxable lines). Returns {subtotal, tax, total}.
    qeRecalc() {
        const tbody = $('#qe-lines');
        TaxExempt.enforce(App._qeCustomers, $('#qe-customer')?.value, tbody);
        const taxPct = $('#qe-tax-rate')?.value;
        const t = SalesLines.totals(tbody, taxPct);
        $$('#qe-lines tr').forEach(row => {
            const cell = row.querySelector('.line-tax');
            if (cell) cell.textContent = App.qeLineTax(row, taxPct).text;
        });
        const put = (id, text) => { const el = $(id); if (el) el.textContent = text; };
        put('#qe-subtotal', formatCurrency(t.subtotal));
        put('#qe-tax', formatCurrency(t.tax));
        put('#qe-total', `Total: ${formatCurrency(t.total)}`);
        return t;
    },

    // The invoice Quick Entry posts, as the New Invoice form sends one: the
    // rate typed (a percent) as a fraction, and each line's Tax box. Null
    // when no line has a price or a description.
    qeInvoiceData(form) {
        const lines = [];
        $$('#qe-lines tr').forEach((row, i) => {
            const item_id = ItemQuickAdd.itemId(row.querySelector('.line-item'));
            const qty = parseFloat(row.querySelector('.line-qty')?.value) || 1;
            const rate = parseFloat(row.querySelector('.line-rate')?.value) || 0;
            if (rate > 0 || row.querySelector('.line-desc')?.value) {
                const box = row.querySelector('.line-taxable');
                lines.push({
                    item_id,
                    description: row.querySelector('.line-desc')?.value || '',
                    quantity: qty, rate: rate, line_order: i,
                    is_taxable: box ? box.checked : null,
                    class_id: App.qeLineClasses() ? Nonprofit.fundFromRow(row, 'line-class') : null,
                });
            }
        });
        if (lines.length === 0) return null;
        return {
            customer_id: parseInt(form.customer_id.value),
            date: form.date.value,
            terms: form.terms.value,
            po_number: form.po_number.value || null,
            tax_rate: (parseFloat(form.tax_rate?.value) || 0) / 100,
            notes: null,
            lines,
        };
    },

    async saveQuickEntry(e) {
        e.preventDefault();
        const form = e.target;
        if (!App.qeInvoiceData(form)) { toast('Add at least one line item', 'error'); return; }
        // "+ New Customer" still open with a name typed: Save & Next adds the
        // customer first, then the invoice
        // lines that add up to $0.00: asked first, as the invoice form asks
        // (ZeroTotal), and before anything is sent, a new customer included;
        // Yes saves it, No leaves the entry as typed and adds nothing
        // named as the document it makes: Quick Entry sends no is_pledge,
        // so a nonprofit's entry is a program-fee Invoice, not a Pledge
        // (asSaid: the name is the document's own, not reworded to Pledge)
        let zero = await ZeroTotal.ask(invoiceDocName(App.qeInvoiceData(form)), App.qeRecalc().total, true);
        if (!zero) return;
        if (form.customer_id.value === '__new__') {
            if (!(await App.qeSaveNewCustomer())) return;
        }
        // read after the customer is settled: a non-taxable one's lines go
        // with their Tax boxes off
        const total = App.qeRecalc().total;
        const entry = App.qeInvoiceData(form);
        if (ZeroTotal.isZero(total) && !zero.allow_zero_total) {
            zero = await ZeroTotal.ask(invoiceDocName(entry), total, true);
            if (!zero) return;
        }
        try {
            const inv = await SalesLines.sendAllowingZero(flags => {
                const data = { ...entry, ...flags };
                return API.post('/invoices', { ...data, pending_attachments: PendingFiles.ids() });
            }, zero);
            if (!inv) return;
            // the files are the invoice's now; the next one starts with none
            PendingFiles.saved();
            PendingFiles.render();
            const log = $('#qe-log');
            log.insertAdjacentHTML('afterbegin',
                `<div style="padding:4px 0; font-size:11px; border-bottom:1px solid var(--gray-200);">
                    <strong>#${escapeHtml(inv.invoice_number)}</strong> created — ${escapeHtml(inv.customer_name || '')} — ${formatCurrency(inv.total)}${Number(inv.tax_amount) ? ` (${formatCurrency(inv.tax_amount)} tax)` : ''}
                </div>`);
            toast(`${invoiceDocName(inv)} #${inv.invoice_number} created`);
            // Reset form for next entry; the tax rate stays as typed
            form.po_number.value = '';
            App._qeClassId = App.qeLastClass();
            $('#qe-lines').innerHTML = App._qeLineHtml(0);
            App._qeLineCount = 1;
            App.qeRecalc();
            form.customer_id.focus();
        } catch (err) { toast(err.message, 'error'); }
    },

    settings: {},   // one cached copy of /api/settings for the shell (company name, company type)
    settingsTag: null,   // its ETag: what refreshSettings sends back as If-None-Match (#828)
    _settingsCheck: null,   // the one refreshSettings request in flight

    // Load company settings: the status-bar name, and the vocabulary
    // (Terms) that every page renders with. Never rejects — pre-login this
    // 401s and auth.js reloads the page after login, same as before. The
    // first read keeps the answer's ETag; a refused one (before sign-in)
    // falls back to API.get, which asks for the sign-in as it always did.
    async loadCompanySettings() {
        try {
            let s = null;
            const r = typeof API.revalidate === 'function'
                ? await API.revalidate('/settings', null).catch(() => null) : null;
            if (r && r.status === 200 && r.body) {
                s = r.body;
                App.settingsTag = r.etag || null;
            } else {
                s = await API.get('/settings');
            }
            Terms.init(s);
            App.showCompany(s);
        } catch (e) { Terms.init(null); /* business words until signed in */ }
    },

    // The shell's copy of the settings follows a change made elsewhere — an
    // agent, a script, an API token, another window (#828). It used to be
    // read once per session, so Deposit To's order followed an API write
    // only after a Save in this window (2.31.10 gate, mac settings cache).
    // Asked when the window regains focus and when a page opens; the
    // server answers 304 with no body while the ETag still matches, and
    // nothing happens then. A different answer replaces the copy (the
    // status bar, the hidden menu with it) and, when a value really
    // differs, tells the open page with `slowbooks:settings-changed`
    // ({settings, previous, reason}); the Settings page asks before it
    // draws over unsaved edits. No timer: nothing is asked while the
    // window sits unused. One request at a time; a second ask shares it.
    // The vocabulary (Terms) stays as the window started: a change of the
    // company type reloads the window that made it, as it always has.
    // Resolves true when the copy changed; never rejects.
    refreshSettings(reason) {
        if (App._settingsCheck) return App._settingsCheck;
        const check = (async () => {
            try {
                if (typeof API === 'undefined' || typeof API.revalidate !== 'function') return false;
                const r = await API.revalidate('/settings', App.settingsTag);
                if (!r || r.status !== 200 || !r.body) return false;
                App.settingsTag = r.etag || null;
                const previous = App.settings || {};
                if (App._sameSettings(previous, r.body)) return false;
                App.showCompany(r.body);
                try {
                    window.dispatchEvent(new CustomEvent('slowbooks:settings-changed', {
                        detail: { settings: r.body, previous, reason: reason || '' },
                    }));
                } catch (e) { /* old browser: the copy is fresh all the same */ }
                return true;
            } catch (e) {
                return false;
            } finally {
                App._settingsCheck = null;
            }
        })();
        App._settingsCheck = check;
        return check;
    },

    // Every value the server sent equals the copy's. Keys only the copy
    // has are left out: a save's answer carries a few extra (the equity
    // accounts it moved, clearing warnings) that a plain read does not.
    _sameSettings(held, fresh) {
        if (!held || !fresh) return false;
        return Object.keys(fresh).every(k => JSON.stringify(held[k]) === JSON.stringify(fresh[k]));
    },

    // The shell's copy of the settings, and the company's name where the
    // shell shows it. Settings calls this after a save, so a rename shows at
    // once; it used to wait for the next start, and the Restore dialog
    // named the company by its old name meanwhile (2.18.0 gate, skytech N4).
    // The company's optional areas (#1320), switched under Settings →
    // Company → Features; the server's table, with what each switch is and
    // when it cannot be turned off, is app/services/features.py. On unless
    // the setting is "false", so an upgraded company sees no change. Off
    // hides, from the window only: the sidebar entries and pages (`pages`,
    // by data-page; a posting's own address still opens), the Fast Rack's
    // buttons for them and its new-document buttons (`rack`), the Report
    // Center's cards (`reports`), the global search's results (`search`),
    // the Home page's cards (`widgets`) and the form fields that ask
    // featureOn(key). Nothing is deleted and the API answers as before. An
    // area marked `offByDefault` is off until the setting is "true". A
    // construction company keeps the areas marked `construction`: its
    // contractor features are built on them; a nonprofit keeps the ones
    // marked `nonprofit` (Classes: its funds are its classes). An area with
    // `only` is for that one company type: no other is offered its switch,
    // and it is off there whatever is stored.
    FEATURES: {
        estimates: { setting: 'feature_estimates', label: 'Estimates', construction: true,
            hides: "The Estimates page and its Fast Rack buttons, estimates in Search, the Estimate Closing Rate report and a job budget's Seed from an estimate.",
            pages: ['estimates'], rack: ['new_estimate'], reports: ['estimate-closing-rate'], search: ['estimates'] },
        purchase_orders: { setting: 'feature_purchase_orders', label: 'Purchase Orders', construction: true,
            hides: "The Purchase Orders page, its Fast Rack buttons, the Open Purchase Orders card on the Home page and an invoice's Linked purchase orders section.",
            pages: ['purchase-orders'], rack: ['new_purchase_order'], widgets: ['open_pos'] },
        payroll: { setting: 'feature_payroll', label: 'Payroll & HR', construction: true,
            hides: "Employees, Payroll, Onboarding, Time Entries, Time Off, Benefits, Earnings Types, Local Taxes and Garnishments, their Fast Rack buttons, and the payroll sections of Settings. Tax Forms stays, for vendors' 1099s and the year-end forms of payroll already run.",
            pages: ['employees', 'payroll', 'hr-onboarding', 'hr-time-entries', 'hr-pto', 'hr-benefits', 'hr-earnings', 'hr-local-tax', 'hr-deductions'],
            rack: ['new_employee', 'new_time_entry'], search: ['employees'] },
        budgets: { setting: 'feature_budgets', label: 'Budgets',
            hides: "The Budgets page and the Budget vs Actual report. A job's own budget stays with the job.",
            pages: ['budgets'], reports: ['budget-vs-actual'] },
        fixed_assets: { setting: 'feature_fixed_assets', label: 'Fixed Assets',
            hides: 'The Fixed Assets page and the Fixed Asset Reconciliation report.',
            pages: ['fixed-assets'], reports: ['fixed-asset-reconciliation'] },
        reseller_permits: { setting: 'feature_reseller_permits', label: 'Reseller Permits',
            hides: "The Reseller Permits page and its Fast Rack button. A customer's page still lists the permits on file.",
            pages: ['reseller-permits'], rack: ['new_reseller_permit'] },
        foreign_currency: { setting: 'feature_foreign_currency', label: 'Foreign currencies',
            hides: 'The Currency and Exchange Rate fields on invoices, sales receipts and bills: every new document is in the home currency.' },
        // Off until turned on (`offByDefault`): few companies pay union wages.
        union_payroll: { setting: 'feature_union_payroll', label: 'Union Payroll', offByDefault: true,
            hides: "Union and prevailing-wage payroll: the Union Payroll page with its locals, wage determinations, rate sheets and certified payroll reports, and an employee's Home local and Union classification. A shop that is not union turns it on for prevailing-wage jobs. It is off until turned on; what was entered stays.",
            pages: ['hr-union'] },
        // Off until turned on (#1805): it adds a tab to every employee's
        // portal link, and the server answers 404 there while it is off.
        portal_timesheets: { setting: 'feature_portal_timesheets', label: 'Employee Timesheets', offByDefault: true,
            hides: "The Timesheets tab of the employee portal, where employees enter their own hours for a week and submit them, and the Weekly Review button on Time Entries, where an administrator approves or returns them. Employees will see the names of your active customers and jobs to pick from. It is off until turned on; time already entered stays." },
        // Off until turned on, and offered to a Real Estate company only (#1696).
        brokerage: { setting: 'feature_brokerage', label: 'Brokerage', offByDefault: true, only: 'real_estate',
            hides: "A real estate brokerage's deals, agents, commission plans and earnest money: the Deals, Agents, Commission Plans and Trust Accounts pages, their Fast Rack buttons and the Brokerage reports. It is off until turned on; what was entered stays.",
            pages: ['brokerage-deals', 'brokerage-agents', 'brokerage-plans', 'brokerage-trust'], rack: ['new_deal'],
            reports: ['brokerage-agents', 'brokerage-pending', 'brokerage-sources', 'brokerage-agent-statement', 'brokerage-earnest-money',
                'brokerage-trust-balances', 'brokerage-trust-ledger', 'brokerage-trust-reconciliation', 'brokerage-state-record'] },
        // The same way: a Real Estate company's leases (#1631).
        property_management: { setting: 'feature_property_management', label: 'Property Management', offByDefault: true, only: 'real_estate',
            hides: "A landlord's or a property manager's leases: the Leases and Rent Roll pages and their Fast Rack buttons. It is off until turned on; what was entered stays, and a lease's monthly bill keeps running under Recurring Invoices until it is paused.",
            pages: ['leases', 'rent-roll'], rack: ['new_lease'] },
        // #1648: a pay link the company cannot see it is sending would be
        // sent unseen, so documents and emails stop offering one while off
        // (invoice_pay_url in app/services/payments). The pay page and the
        // providers' webhooks are outside the window and keep working.
        online_payments: { setting: 'feature_online_payments', label: 'Online Payments',
            hides: "The Online Payments section of Settings, an invoice's Copy Payment Link button and No online payment box (each invoice keeps its choice), and the Pay Online link in invoice emails. A link already sent still works, and a payment made through it is recorded as before." },
        email_reminders: { setting: 'feature_email_reminders', label: 'Email Reminders',
            hides: "The Collections page and its Fast Rack button, the Collections section of Settings with the reminder rules, and a customer's Send invoice reminders box (each customer keeps its choice). No reminder is sent from the window while it is off. Statements and collection letters still go out from Reports.",
            // page markup after the sentence, for the Features help
            more: '<a href="#/automatic-emails">Automatic Emails</a> shows what goes out and can pause one kind without turning the area off.',
            pages: ['collections'], rack: ['collections'] },
        // #1648: every class field, column and filter is drawn by ClassPick
        // (utils.js), which asks this switch; a hidden field keeps a
        // record's own class through an edit.
        // (its label in the company's words: a nonprofit's are Funds)
        classes: { setting: 'feature_classes', get label() { return T('Classes'); }, nonprofit: true,
            hides: "The Classes page and its Fast Rack button, classes in Search, the Classes section of Settings, the P&L by Class, P&L Unclassified and Reclassify Transactions reports, and the Class fields, line and list columns and filters on every form, register and report. Each record keeps its class, and a new one gets none. Exports keep their Class column, and imports go on reading a file's classes, archived ones included.",
            pages: ['classes'], rack: ['classes'], reports: ['profit-loss-by-class', 'profit-loss-unclassified', 'reclassify'], search: ['classes'] },
    },

    // Is the area shown? An unknown key is: nothing hides by mistake.
    featureOn(key) {
        const f = App.FEATURES[key];
        if (!f) return true;
        if (f.only && !(typeof Terms !== 'undefined' && Terms.mode === f.only)) return false;
        if (f.construction && typeof Terms !== 'undefined' && Terms.isConstruction && Terms.isConstruction()) return true;
        if (f.nonprofit && typeof Terms !== 'undefined' && Terms.isNonprofit && Terms.isNonprofit()) return true;
        return String((App.settings || {})[f.setting] ?? (f.offByDefault ? 'false' : 'true')) !== 'false';
    },

    // The area a page (data-page), a Fast Rack id, a report view, a search
    // section or a Home card belongs to, by the list it is named in; with
    // `offOnly`, only when that area is off. null when none.
    _featureOf(list, name, offOnly) {
        for (const [key, f] of Object.entries(App.FEATURES)) {
            if ((f[list] || []).includes(name) && (!offOnly || !App.featureOn(key))) return key;
        }
        return null;
    },
    featureOfPage(page, offOnly) { return App._featureOf('pages', page, offOnly); },
    featureOff(list, name) { return App._featureOf(list, name, true) !== null; },

    // The sidebar's mark for the areas turned off, and the Fast Rack drawn
    // again when one changed after the start (a save, another window).
    _featureSig: null,
    applyFeatures() {
        $$('#sidebar li').forEach(li => {
            const link = li.querySelector && li.querySelector('.nav-link[data-page]');
            if (!link) return;
            li.dataset.hiddenFeature = App.featureOfPage(link.dataset.page, true) ? '1' : '';
        });
        const sig = Object.keys(App.FEATURES).filter(k => !App.featureOn(k)).join(',');
        const changed = App._featureSig !== null && App._featureSig !== sig;
        App._featureSig = sig;
        if (changed && typeof FastRack !== 'undefined' && typeof FastRack.render === 'function') FastRack.render();
    },

    // The sections the sidebar no longer has (#1319), and the pages each
    // held. A company that hid one whole keeps those pages hidden where they
    // sit now: the stored key reads as its pages, here and in Settings →
    // Sidebar, which writes the pages in its place at the next save.
    RETIRED_SECTIONS: {
        'section:Manage': ['items', 'employees', 'payroll'],
        'section:Interop': ['iif', 'csv'],
    },

    // The sections that are still there but hold other pages than they did
    // (#1319), and what hiding one whole meant before the move. One that
    // took pages in reads as the pages it held then, so the newcomers stay
    // shown (Employees and Payroll for a company that hid the HR pages);
    // Banking only gave pages up, so it stays hidden whole and the three
    // that left it stay hidden where they went. Settings itself is left out
    // of System's: Settings → Sidebar has no box that would bring it back.
    MOVED_SECTIONS: {
        'section:Payroll & HR': ['hr-onboarding', 'hr-time-entries', 'hr-pto', 'hr-benefits', 'hr-earnings', 'hr-deductions', 'hr-tax-forms', 'reseller-permits'],
        'section:Banking': ['section:Banking', 'fixed-assets', 'opening-balances', 'migrate'],
        // 'sales-tax' (#1830) was a button on Tax Reports then, so it goes where 'tax' goes
        'section:Accounting': ['accounts', 'journal', 'classes', 'releases', 'functional-allocations', 'budgets', 'reports', 'analytics', 'tax', 'sales-tax'],
        'section:System': ['audit', 'companies'],
    },

    // A stored list carries this once it was written against the sections
    // as they are now. It names no page, so it hides nothing, here or in a
    // version that does not know it. A list without it that holds one of
    // the keys above was written before the move and is read as it was meant.
    HIDDEN_MENU_LAYOUT: 'sidebar-layout:1319',

    // The stored list as the sidebar is to read it: the pages and sections
    // to hide today, without the mark.
    hiddenMenuKeys(hidden) {
        const stored = (Array.isArray(hidden) ? hidden : []).map(String);
        const current = stored.includes(App.HIDDEN_MENU_LAYOUT);
        // Recurring Invoices is reached from Memorized Transactions now. A
        // company that hid Memorized Transactions and kept Recurring
        // Invoices shown keeps a way to it: the entry shows again. One that
        // hid both keeps the entry hidden.
        const keepsRecurring = !current && !stored.includes('recurring');
        const has = Object.prototype.hasOwnProperty;
        const out = [];
        stored.forEach(k => {
            // Recurring Invoices has no entry of its own left to hide
            if (k === App.HIDDEN_MENU_LAYOUT || k === 'recurring') return;
            if (k === 'memorized' && keepsRecurring) return;
            let keys = [k];
            if (has.call(App.RETIRED_SECTIONS, k)) keys = App.RETIRED_SECTIONS[k];
            else if (!current && has.call(App.MOVED_SECTIONS, k)) keys = App.MOVED_SECTIONS[k];
            keys.forEach(p => { if (!out.includes(p)) out.push(p); });
        });
        return out;
    },

    // The list Settings → Sidebar stores: the keys, and the mark wherever
    // one of them would read differently without it.
    hiddenMenuToStore(keys) {
        const out = [...new Set((Array.isArray(keys) ? keys : []).map(String))].filter(k => k !== App.HIDDEN_MENU_LAYOUT);
        const has = Object.prototype.hasOwnProperty;
        if (out.some(k => k === 'memorized' || has.call(App.MOVED_SECTIONS, k))) out.push(App.HIDDEN_MENU_LAYOUT);
        return out;
    },

    // The sidebar without the items the company hid (#334): a nav-link's
    // page, or a whole section ("section:Payroll & HR"), as the setting
    // lists them. Hidden pages still open by address; a section whose
    // links are all hidden goes with them. Run at start and after a save.
    applyHiddenMenu(s) {
        let hidden = [];
        try { hidden = JSON.parse((s && s.hidden_menu) || '[]'); } catch (e) { hidden = []; }
        if (!Array.isArray(hidden)) hidden = [];
        const set = new Set(App.hiddenMenuKeys(hidden));
        let sectionHidden = false;
        $$('#sidebar li').forEach(li => {
            if (li.classList.contains('nav-section')) {
                sectionHidden = set.has(`section:${li.textContent.trim()}`);
                li.dataset.hiddenByMenu = sectionHidden ? '1' : '';
                return;
            }
            const link = li.querySelector('.nav-link[data-page]');
            if (!link) return;
            li.dataset.hiddenByMenu = (sectionHidden || set.has(link.dataset.page)) ? '1' : '';
        });
        App.syncSidebarHidden();
    },

    // Four things hide a sidebar item, each with its own mark on the <li>,
    // so the order they run in does not matter (#457): an area the company
    // turned off (data-hidden-feature, App.applyFeatures, #1320), the menu setting
    // (data-hidden-by-menu), the company's kind (data-hidden-kind: the
    // nonprofit pages on a business company, set in index.html and by
    // applyTerminology) and the sign-in's role (data-hidden-role: the admin
    // pages for a clerk, set by initSystemInfo). An item shows when none is
    // set; a section shows unless the menu hid it or every link under it is
    // hidden. Settings → Sidebar offers what the kind and the role leave.
    syncSidebarHidden() {
        const items = [...$$('#sidebar li')];
        items.forEach(li => {
            if (li.classList.contains('nav-section') || !li.querySelector('.nav-link[data-page]')) return;
            const d = li.dataset;
            li.hidden = !!(d.hiddenByMenu || d.hiddenKind || d.hiddenRole || d.hiddenFeature);
        });
        items.forEach((li, i) => {
            if (!li.classList.contains('nav-section')) return;
            let j = i + 1, any = false;
            while (j < items.length && !items[j].classList.contains('nav-section')) {
                if (!items[j].hidden) any = true;
                j++;
            }
            li.hidden = !!li.dataset.hiddenByMenu || !any;
        });
    },

    // ---- Several companies on one server (#358) ----------------------------
    // A Server Edition host serving more than one company file: the topbar
    // offers the others. One whose sign-in this one's password opened is a
    // click away, with the role that company gives; the rest ask for their
    // own password, this username chosen.
    showCompanySwitch(companies) {
        const old = document.getElementById('topbar-company-switch');
        if (old) old.remove();
        const brand = $('#topbar-company');
        if (!brand) return;
        const serves = Array.isArray(companies) && companies.length > 1;
        // the switch names the company itself
        brand.classList.toggle('hidden', serves);
        if (!serves) return;
        const select = document.createElement('select');
        select.id = 'topbar-company-switch';
        select.className = 'tb-company-switch';
        select.setAttribute('aria-label', 'Switch company');
        select.title = 'Switch company';
        companies.forEach(c => {
            const o = document.createElement('option');
            o.value = c.file;
            o.textContent = c.current || c.opens ? c.name : `${c.name} (sign in)`;
            o.selected = !!c.current;
            select.appendChild(o);
        });
        select.addEventListener('change', () => App.switchServedCompany(select.value));
        brand.insertAdjacentElement('afterend', select);
    },

    async switchServedCompany(file) {
        try {
            const r = await API.post('/auth/company', { file });
            if (!r.authenticated && window.SlowbooksAuth) {
                window.SlowbooksAuth.rememberUsername(r.username || App.username || '');
            }
        } catch (err) {
            toast(err.message, 'error');
            return;
        }
        // another company's books: start from its Home page
        location.hash = '#/';
        location.reload();
    },

    // The desktop window's own title bar (W-206): WebView2 and macOS's
    // WebKit never take document.title, so the launcher is handed the
    // company's name (it builds "<company> — SlowBooks Pro 2026" the same
    // way). In a browser there is no bridge, and the tab shows
    // document.title already.
    setWindowTitle(name) {
        const send = () => {
            const api = window.pywebview && window.pywebview.api;
            if (api && typeof api.set_window_title === 'function') {
                try { Promise.resolve(api.set_window_title(name)).catch(() => {}); } catch (e) { /* best effort */ }
                return true;
            }
            return false;
        };
        try {
            if (!send() && typeof window.addEventListener === 'function') {
                window.addEventListener('pywebviewready', send, { once: true });
            }
        } catch (e) { /* the title is a convenience */ }
    },

    showCompany(s) {
        App.settings = s || {};
        App.applyFeatures();
        App.applyHiddenMenu(App.settings);
        App.showCompanyLogo(App.settings);
        const name = App.settings.company_name;
        if (!name || name === 'My Company') return;
        const companyEl = $('#status-company');
        if (companyEl) companyEl.textContent = `Company: ${name}`;
        // the window / tab title and the topbar brand say whose books these are
        document.title = `${name} — SlowBooks Pro 2026`;
        App.setWindowTitle(name);
        const brand = $('#topbar-company');
        if (brand) brand.textContent = name;
    },

    // The company's own logo in the top bar (2.32.0), where the product's
    // mark sat before #978 moved it to the sidebar: only when the company
    // turned "Show the company logo in SlowBooks Pro" on and has a logo.
    // An <img> of the logo's own address (an SVG shown this way runs
    // nothing), never its markup; named by the company; put away if it
    // fails to load. Off, the bar is exactly as index.html draws it: the
    // image is added here and taken out again, never left hidden in it.
    // topbar_fit.js folds it away, as it did the mark, when the bar is
    // short of room. Settings re-read on focus (refreshSettings) and a
    // save both come here, so turning it on or off shows at once.
    companyLogoSrc(s) {
        s = s || {};
        if (s.company_logo_in_app !== 'true') return '';
        const path = String(s.company_logo_path || '');
        return /^\/api\/uploads\/logo\/\d{1,12}$/.test(path) ? path : '';
    },

    showCompanyLogo(s) {
        const src = App.companyLogoSrc(s);
        let img = document.getElementById('topbar-logo');
        if (!src) {
            if (img) img.remove();
            return;
        }
        const back = document.getElementById('back-btn');
        if (!img) {
            if (!back || !back.parentNode) return;
            img = document.createElement('img');
            img.id = 'topbar-logo';
            img.className = 'topbar-logo';
            img.decoding = 'async';
            img.addEventListener('error', () => { img.hidden = true; });
            back.parentNode.insertBefore(img, back);
        }
        const name = String((s && s.company_name) || '').trim();
        img.alt = name || 'Company logo';
        if (img.getAttribute('src') !== src) {
            img.hidden = false;
            img.setAttribute('src', src);
        }
    },

    // Rewrites the static shell into the company's words. index.html is
    // served raw, so the sidebar and toolbar arrive as business-worded
    // HTML; this runs once at boot, before the first page renders.
    // Sidebar entries the server serves to admins only (app.main RBAC).
    // Migrate Data too: its dry run and its import are refused to every
    // other role, so a bookkeeper had a page on which nothing worked.
    ADMIN_ONLY_PAGES: ['employees', 'payroll', 'hr-onboarding', 'hr-benefits', 'hr-earnings', 'hr-union', 'hr-local-tax', 'hr-deductions', 'hr-tax-forms', 'brokerage-deals', 'brokerage-agents', 'brokerage-plans', 'brokerage-trust', 'users', 'migrate'],
    // ... and those of them a Bookkeeper who can run payroll opens (#2010):
    // the pages whose requests the server's payroll rule lets through
    // (app.main, _is_token_payroll_route). Onboarding is not one, nor the
    // brokerage pages: they stay an administrator's.
    PAYROLL_PAGES: ['employees', 'payroll', 'hr-benefits', 'hr-earnings', 'hr-union', 'hr-local-tax', 'hr-deductions', 'hr-tax-forms'],
    // Pages the server refuses a read-only sign-in, reads included.
    NOT_FOR_READONLY_PAGES: ['audit'],

    applyTerminology() {
        for (const r of Object.values(App.routes)) r.label = T(r.label);
        // a heading that folds (#688) keeps its button: the words are its
        $$('#sidebar .nav-section').forEach(el => {
            const target = el.querySelector('.nav-section__toggle') || el;
            target.textContent = T(target.textContent.trim());
        });
        $$('#sidebar .nav-link').forEach(a => {
            const t = [...a.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
            if (t) t.textContent = ' ' + T(t.textContent.trim());
        });
        // The Fast Rack (#912), drawn from the sign-in's own list in the
        // company's words; its buttons that have a shortcut name it, as the
        // pages' own buttons do: the hover reads "Quick Entry (Alt+Q)", a
        // screen reader hears the ARIA token (2.31.1 gate W-87: Alt+Q was
        // labelled nowhere). Without fast_rack.js (the probes), the shipped
        // buttons index.html has are labelled in place.
        if (typeof FastRack !== 'undefined') {
            FastRack.render();
        } else {
            $$('#topbar .tb-btn[data-action]').forEach(b => { b.textContent = T(b.textContent.trim()); });
            for (const [sel, letter] of [
                ['[data-nav="#/"]', 'H'],
                ['[data-action="InvoicesPage.showForm"]', 'N'],
                ['[data-action="PaymentsPage.showForm"]', 'P'],
                ['[data-nav="#/quick-entry"]', 'Q'],
            ]) {
                const b = document.querySelector('#topbar .tb-btn' + sel);
                if (!b) continue;
                b.title = `${b.textContent.trim()} (${App.isMac() ? '⌥' : 'Alt+'}${letter})`;
                b.setAttribute('aria-keyshortcuts', 'Alt+' + letter);
            }
        }
        const search = $('#global-search');
        if (search) search.placeholder = Terms.text(search.placeholder);
        App.labelSearchKeys();
        const np = Terms.isNonprofit();
        const con = Terms.isConstruction();
        const re = Terms.isRealEstate();
        // a sidebar item keeps its own mark for this (see syncSidebarHidden)
        const kind = (el, hide) => {
            if (el.matches('#sidebar li')) el.dataset.hiddenKind = hide ? '1' : '';
            else el.hidden = hide;
        };
        $$('[data-nonprofit]').forEach(el => kind(el, !np));
        $$('[data-construction]').forEach(el => kind(el, !con));
        $$('[data-real-estate]').forEach(el => kind(el, !re));
        // [data-business-only] means "not nonprofit": a contractor is a
        // business, so construction keeps these too — hide only for nonprofit.
        $$('[data-business-only]').forEach(el => kind(el, np));
        App.syncSidebarHidden();
    },

    // ---- Sidebar sections that fold, and Hide sidebar (#688) --------------
    // Each section heading is a button that folds or opens the items under
    // it; the folded ones are kept per computer, by the heading's words as
    // index.html has them (before the company's vocabulary renames them).
    // The section holding the page shown is open whenever the page changes,
    // the first page included; that opens it for the moment and keeps the
    // stored choice. Hide sidebar, in the top bar and on `[`, puts the
    // whole menu away and the page takes the width; kept per computer, at
    // any window width. On a phone-width window (700px and under) it starts
    // hidden, since there it is half the screen: until someone chooses,
    // the stored value is absent and the width decides; opening it there
    // stores '0' (shown), hiding it anywhere '1', and showing it on a wider
    // window clears the value, as before.
    SECTIONS_KEY: 'slowbooks-sidebar-folded',
    SIDEBAR_HIDDEN_KEY: 'slowbooks-sidebar-hidden',
    _sectionPage: null,

    _sectionHeads() { return [...$$('#sidebar .nav-links > li.nav-section')]; },

    // the items under a heading, to the next heading
    _sectionItems(head) {
        const items = [];
        let li = head.nextElementSibling;
        while (li && !li.classList.contains('nav-section')) { items.push(li); li = li.nextElementSibling; }
        return items;
    },

    _foldedSections() {
        let v = [];
        try { v = JSON.parse(localStorage.getItem(App.SECTIONS_KEY) || '[]'); } catch (e) { v = []; }
        return new Set(Array.isArray(v) ? v.map(String) : []);
    },

    setupSidebarSections() {
        const folded = App._foldedSections();
        App._sectionHeads().forEach(head => {
            if (head.querySelector('.nav-section__toggle')) return;
            const name = head.textContent.trim();
            head.dataset.section = name;
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'nav-section__toggle';
            btn.textContent = name;
            btn.addEventListener('click', () => App.toggleSection(head));
            head.textContent = '';
            head.appendChild(btn);
            head.classList.add('nav-section--folds');
            App._foldSection(head, folded.has(name));
        });
    },

    _foldSection(head, fold) {
        const btn = head.querySelector('.nav-section__toggle');
        if (btn) btn.setAttribute('aria-expanded', fold ? 'false' : 'true');
        head.classList.toggle('nav-section--folded', fold);
        const items = App._sectionItems(head);
        // the keyboard is never left inside a folded section
        const active = document.activeElement;
        if (fold && active && items.some(li => li.contains(active)) && btn) btn.focus();
        items.forEach(li => li.classList.toggle('nav-folded', fold));
    },

    toggleSection(head) {
        const fold = !head.classList.contains('nav-section--folded');
        App._foldSection(head, fold);
        const folded = App._foldedSections();
        if (fold) folded.add(head.dataset.section); else folded.delete(head.dataset.section);
        try { localStorage.setItem(App.SECTIONS_KEY, JSON.stringify([...folded])); } catch (e) { /* this page load only */ }
    },

    // the section holding a page, opened (not stored)
    openSectionOf(page) {
        if (page === App._sectionPage) return;
        App._sectionPage = page;
        const link = page && [...$$('#sidebar .nav-link')].find(a => a.dataset && a.dataset.page === page);
        const li = link && link.parentElement;
        if (!li || !li.classList || !li.classList.contains('nav-folded')) return;
        let head = li.previousElementSibling;
        while (head && !head.classList.contains('nav-section')) head = head.previousElementSibling;
        if (head) App._foldSection(head, false);
    },

    _phoneWidth() {
        return typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 700px)').matches;
    },

    sidebarHidden() { return !!document.body && document.body.classList.contains('sidebar-hidden'); },

    setSidebarHidden(hide, keep = true) {
        const sidebar = $('#sidebar');
        const btn = $('#sidebar-toggle');
        // the keyboard is not left in a menu that went away
        if (hide && sidebar && sidebar.contains(document.activeElement) && btn) btn.focus();
        if (document.body) {
            document.body.classList.toggle('sidebar-hidden', !!hide);
            document.body.classList.toggle('sidebar-shown', !hide);
        }
        if (btn) {
            btn.setAttribute('aria-pressed', hide ? 'true' : 'false');
            btn.title = `${hide ? 'Show the sidebar' : 'Hide the sidebar'} ([)`;
        }
        if (keep) {
            try {
                App._pref(App.SIDEBAR_HIDDEN_KEY, hide ? '1' : (App._phoneWidth() ? '0' : null));
            } catch (e) { /* this page load only */ }
        }
    },

    toggleSidebar() {
        App.setSidebarHidden(!App.sidebarHidden());
    },

    setupSidebarToggle() {
        const btn = $('#sidebar-toggle');
        if (btn && !btn.dataset.wired) {
            btn.dataset.wired = '1';
            btn.addEventListener('click', () => App.toggleSidebar());
        }
        const stored = () => {
            try { return localStorage.getItem(App.SIDEBAR_HIDDEN_KEY); } catch (e) { return null; }
        };
        const chosen = stored();
        App.setSidebarHidden(chosen === '1' || (chosen !== '0' && App._phoneWidth()), false);
        // with nothing chosen, a window that crosses 700px takes that
        // width's way: hidden on a phone's, shown on a wider one
        if (!App._sidebarWidthWatched && typeof window.matchMedia === 'function') {
            App._sidebarWidthWatched = true;
            const mq = window.matchMedia('(max-width: 700px)');
            const follow = () => { if (stored() === null) App.setSidebarHidden(mq.matches, false); };
            if (mq.addEventListener) mq.addEventListener('change', follow);
            else if (mq.addListener) mq.addListener(follow);
        }
    },

    init() {
        App.setupSidebarSections();
        App.setupSidebarToggle();
        window.addEventListener('hashchange', () => App.navigate(location.hash));
        // back to this window: a setting changed meanwhile shows (#828)
        window.addEventListener('focus', () => { App.refreshSettings('focus'); });
        // Back or Forward: the dialog over the page left closes as the
        // history moves, before the page gone to renders (App.navigate
        // closes it too; this is sooner, so nothing of the view left is
        // still showing while the next one loads).
        window.addEventListener('popstate', () => {
            // the way back to the entry a declined move left (App.stayPut):
            // what is open stays open
            if (App._stay) { App.syncBack(); return; }
            const overlay = $('#modal-overlay');
            if (overlay && !overlay.classList.contains('hidden')) closeModal({ keepAddress: true });
            App.syncBack();
        });
        // The session's first entry: nothing of the app's behind it (a
        // reload of a later entry keeps that entry's state, and its Back)
        if (!history.state) history.replaceState({ from: null, n: 0 }, '', location.hash || '#/');
        App.labelBack();
        App.addressShown();

        // A control the keyboard moves to is kept in sight: in the P&L
        // grids, brought in whole and clear of the frozen header row and
        // Account column (ReportsPage._gridReveal; the column's width and
        // the row's height measured again when the window changes); on
        // Settings, scrolled clear of the save bar (SettingsPage._clearSaveBar)
        document.addEventListener('keydown', (e) => {
            if (!App._MODIFIER_KEYS.includes(e.key)) App._input = 'keyboard';
        }, true);
        document.addEventListener('pointerdown', () => { App._input = 'pointer'; }, true);
        document.addEventListener('focusin', (e) => {
            ReportsPage._gridReveal(e);
            App.revealInTable(e);
            SettingsPage._clearSaveBar(e);
        });
        // a scroll box with no control in it, marked a region whenever the
        // page or a dialog changes, or the window (App.markScrollRegions)
        let marking = false;
        const mark = () => {
            if (marking) return;
            marking = true;
            requestAnimationFrame(() => { marking = false; App.markScrollRegions(); });
        };
        if (typeof MutationObserver === 'function') new MutationObserver(mark).observe(document.body, { childList: true, subtree: true });
        window.addEventListener('resize', mark);
        window.addEventListener('resize', () => ReportsPage._gridFit());
        window.addEventListener('resize', () => ReportsPage._resizeSticky());
        // a bill's vendor summary beside the form, or below it (#1452)
        window.addEventListener('resize', () => typeof BillsPage !== 'undefined' && BillsPage.fitSummary());

        // Load saved theme
        App.loadTheme();

        // The post-transaction chime preference (#476): read once here and
        // cached in utils.js (setPostSoundEnabled) so toast() can ring it
        // without an async read. Raw fetch like initSystemInfo below — the
        // API wrapper's 401 handler would pop the auth prompt, and auth.js
        // owns that. Best-effort: off before sign-in, and auth.js reloads the
        // page after sign-in, so this runs again with a session. Guarded so
        // the probes that load app.js without utils.js or fetch keep working.
        if (typeof fetch === 'function' && typeof setPostSoundEnabled === 'function') {
            fetch('/api/preferences/post_sound', { credentials: 'same-origin' })
                .then(res => (res.ok ? res.json() : null))
                .then(data => setPostSoundEnabled(!!(data && data.value && data.value.enabled)))
                .catch(() => { /* no session, or no network: stays off */ });
        }

        // The data-entry preferences (#480): Enter moves between fields, the
        // decimal point places itself. Read once; both off until they arrive.
        if (typeof DataEntryPrefs !== 'undefined') DataEntryPrefs.load();

        // Refresh reports automatically (#482), per user: on until turned
        // off. A raw fetch, as the theme's: the API wrapper's 401 handler
        // would put up the sign-in; before sign-in it stays on.
        if (typeof fetch === 'function' && typeof ReportsPage !== 'undefined' && ReportsPage.setAutoRefresh) {
            let company = null;
            try { company = localStorage.getItem('slowbooks_company'); } catch (e) { /* no storage */ }
            fetch('/api/preferences/reports', { credentials: 'same-origin', headers: company ? { 'X-Company-Id': company } : {} })
                .then(res => (res.ok ? res.json() : null))
                .then(data => ReportsPage.setAutoRefresh(data && data.value))
                .catch(() => { /* stays on */ });
        }

        // Keyboard shortcuts. The Alt letters go by the key's place
        // (e.code: KeyD is the D key on any layout) with Alt alone held
        // (Ctrl+Alt is AltGr on some layouts, Shift another shortcut), not
        // by the character typed: on a Mac, Option-D types "∂", Option-H
        // "˙" and Option-Q "œ", and e.key carried those, so none of the
        // documented shortcuts fired (macOS gate NEW-41). Inside a field —
        // an input, a textarea, a select, an editable region — no Alt
        // letter is a shortcut, on any platform: a Mac's Option is typing
        // there ("∂", or the dead key of Option-N's tilde), and letting
        // the plain letter through for Windows and Linux meant Alt+N over
        // a half-typed bill opened New Invoice in its place and the bill
        // was gone (Windows gate W-6). Ctrl+K (⌘K) finds from anywhere,
        // the search box included. Alt+N, P, Q, B, E and H leave what is
        // open: over a form being filled in (App.editingDialog, as Back
        // is) they do nothing from any of its controls either — one Tab
        // away from the field, on Save or the ×, they opened another form
        // in its place and the typed one was gone (W-6 review); over an
        // addressed dialog (a report, a document, a page) and from the
        // page they fire. Alt+D, the theme, fires anywhere but a field.
        document.addEventListener('keydown', (e) => {
            const alt = e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey;
            const editing = !!(e.target && e.target.closest && e.target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"])'));
            const letter = (code) => alt && !editing && e.code === code;
            const leaves = (code) => letter(code) && !App.editingDialog();
            // Back: ⌘[ on a Mac, Alt+← elsewhere, while an app page is
            // behind and no form is open over the page (the Mac app's
            // window has no Back of its own, NEW-30)
            if (App.isBackKey(e) && App.backAllowed()) { e.preventDefault(); App.goBack(); return; }
            // Ctrl+Enter (⌘Return on a Mac, #1316): submit a quick entry
            // form (invoices, or bills #487). Every other form's Ctrl+Enter
            // is utils.js SaveKeys (#1316): with a dialog open over the page
            // (a form, the closing-date prompt) the key is that dialog's, and
            // the rows under it are not sent along with it.
            if (SaveKeys.isSaveKey(e) && !App.dialogOpen(e.target)) {
                const qeForm = $('#qe-form') || $('#bqe-form');
                if (qeForm) { qeForm.requestSubmit(); e.preventDefault(); }
            }
            // Ctrl+S (⌘S on a Mac, #1316): save current modal form (Feature 13)
            if (SaveKeys.isSaveS(e)) {
                const modalForm = document.querySelector('#modal-body form');
                if (modalForm) { modalForm.requestSubmit(); e.preventDefault(); }
            }
            // Alt+N / Alt+P / Alt+Q / Alt+B / Alt+E start new entries: a
            // read-only sign-in is told why nothing opens, rather than
            // handed a blank locked form
            const entry = leaves('KeyN') || leaves('KeyP') || leaves('KeyQ') || leaves('KeyB') || leaves('KeyE');
            if (entry && App.isReadOnly()) {
                toast(App.READ_ONLY_MESSAGE, 'info'); e.preventDefault(); return;
            }
            // Alt+N: new invoice
            if (leaves('KeyN')) { InvoicesPage.showForm(); e.preventDefault(); }
            // Alt+P: receive payment
            if (leaves('KeyP')) { PaymentsPage.showForm(); e.preventDefault(); }
            // Alt+Q: quick entry
            if (leaves('KeyQ')) { App.navigate('#/quick-entry'); e.preventDefault(); }
            // Alt+B: enter a bill; Alt+E: enter an expense (#264). By the
            // key's place, as the others: Option-B types "∫" and Option-E
            // is a dead key on a Mac, and e.code is KeyB / KeyE either way
            if (leaves('KeyB')) { BillsPage.showForm(); e.preventDefault(); }
            if (leaves('KeyE')) { ExpensesPage.showForm(); e.preventDefault(); }
            // Alt+H: home/dashboard
            if (leaves('KeyH')) { App.navigate('#/'); e.preventDefault(); }
            // Alt+D: toggle dark mode (Feature 12)
            if (letter('KeyD')) { App.toggleTheme(); e.preventDefault(); }
            // [: hide or show the sidebar (#688), outside a field and not
            // over a form being filled in; ⌘[ is the Mac's Back, so only
            // the bare key
            if (e.key === '[' && !e.altKey && !e.ctrlKey && !e.metaKey && !editing && !App.editingDialog()) {
                App.toggleSidebar();
                e.preventDefault();
            }
            // Escape: close modal (not the Escape that closes a date
            // field's calendar: utils.js escapeLeavesPicker, NEW-33)
            if (e.key === 'Escape' && !escapeLeavesPicker(e)) { closeModal(); }
            // Ctrl+F (⌘F) in the desktop window, which has no find bar of
            // its own: Find on this screen (find.js), over a dialog too,
            // where it finds in the dialog. In a browser it is the
            // browser's find in page, left alone (#695). Ctrl+G (⌘G) and
            // F3, with Shift for back, step through the matches while the
            // bar is open; its own keys (Escape, Enter) stay in the bar.
            if (window.FindBar && App.inDesktopShell()) {
                if (FindBar.isFindKey(e)) { e.preventDefault(); FindBar.open(); return; }
                const step = FindBar.isOpen() ? FindBar.stepKey(e) : 0;
                if (step) { e.preventDefault(); FindBar.enter(step); return; }
            }
            // Ctrl+K (⌘K on a Mac, which did nothing: NEW-41) or /: focus
            // search (when not in an input). Not while a dialog is open: it
            // is modal, the search lies under its overlay, and its hits
            // opened behind the dialog where they could be neither read nor
            // clicked (macOS gate NEW-45). Close the dialog, then search.
            if (((e.ctrlKey || e.metaKey) && !e.altKey && e.key === 'k') || (e.key === '/' && !e.target.closest('input,textarea,select'))) {
                const overlay = $('#modal-overlay');
                if (overlay && !overlay.classList.contains('hidden')) { if (e.key === 'k') e.preventDefault(); return; }
                const search = $('#global-search');
                if (search) { search.focus(); e.preventDefault(); }
            }
        });

        // the search box's keys, once the desktop window is ready
        window.addEventListener('pywebviewready', () => App.labelSearchKeys());

        // Close search dropdown on click outside
        document.addEventListener('click', (e) => {
            if (!e.target.closest('#global-search') && !e.target.closest('#search-results')) {
                App._searchVersion++;
                clearTimeout(App._searchTimeout);
                const dd = $('#search-results');
                if (dd) dd.classList.add('hidden');
            }
        });

        // Start clock — ticks once a second
        App.updateClock();
        setInterval(App.updateClock, 60000);

        // The About dialog's artist credits (#635): the splash can open by
        // itself at start, so they are read here too, not only from About.
        App.loadArtists();

        // Settings first: the vocabulary and the nonprofit nav items must
        // be in place before the first page paints (no flash of "Customers"
        // on a donor's screen). loadCompanySettings never rejects. The
        // sign-in's state too (the version, the role, a one-time password
        // to replace): the first page waited for neither, so a sign-in that
        // must set its password got the dashboard's 403 painted over the
        // form (2.24.0 round 2, NEW-149 on the Mac).
        // The Fast Rack's list (#912) is read alongside: the bar is drawn
        // from it once the role and the company's kind are known
        // (applyTerminology), before the first page; until then the shipped
        // buttons show. It never rejects.
        const rack = typeof FastRack !== 'undefined' ? FastRack.load() : null;
        Promise.all([App.loadCompanySettings(), App.initSystemInfo(), rack]).then(() => {
            App.applyTerminology();
            App.renderOpenTabs();  // the session's open screens (#336)
            App.navigate(location.hash || '#/');
            // The first page has started (its status bar says Loading):
            // boot_check.js stops waiting for a first screen. Its data can
            // take a while on a big company, and that is not a failed start.
            if (window.SlowBooksBoot) window.SlowBooksBoot.drawn();
            App.checkReminders();
            // pay stubs whose scheduled day has come (#1950), administrators only
            if (typeof StubEmails !== 'undefined') StubEmails.checkDue();
        });
    },

    // Once per browser tab session: send the day's invoice reminders when
    // Settings -> Collections has them on. Quiet on any error (a read-only
    // role gets a 403). Not marked done on a 401: the sign-in reloads the
    // page, and the check should run then.
    checkReminders() {
        // Email Reminders turned off (#1648): the window sends none
        if (!App.featureOn('email_reminders')) return;
        const KEY = 'sb_reminders_checked';
        try { if (sessionStorage.getItem(KEY)) return; } catch (e) { return; }
        const done = () => { try { sessionStorage.setItem(KEY, '1'); } catch (e) { /* no storage */ } };
        API.post('/collections/reminders/run-if-due').then(res => {
            done();
            if (res && res.ran === true && res.sent > 0) {
                // where they went while test mode is on (#1556)
                const sent = `Sent ${res.sent} ${T('invoice')} reminder${res.sent === 1 ? '' : 's'}`;
                toast(res.test_mode_note ? `${sent}. ${res.test_mode_note}` : sent, res.test_mode_note ? 'warning' : 'success');
            }
        }).catch(err => { if (err && err.status !== 401) done(); });
    },

    /**
     * Footer version + update check. Raw fetch (not the API wrapper) on
     * purpose: before first login these return 401, and the wrapper's 401
     * handler would pop the auth prompt — auth.js already owns that, and
     * it reloads the page after login so this runs again authenticated.
     * The whole thing is best-effort; failures leave the footer as-is.
     */
    // "Version 2.32.0+0123456789ab" from /api/system, or the bare version
    // when the build does not know its commit; null with no version.
    buildLabel(info) {
        if (!info || !info.version) return null;
        return `Version ${info.build_version || info.version}`;
    },

    async initSystemInfo() {
        try {
            let res = await fetch('/api/system', { credentials: 'same-origin' });
            // A refused /api/system (a sign-in that must set its password
            // first, before 2.24.0 round 2) used to end here, before the
            // sign-in's own state was read, so the password page never
            // drew (W-18 / NEW-149): the version is skipped, the rest goes on.
            const info = res.ok ? await res.json() : {};
            const label = info.version
                ? (info.server_mode ? `v${info.version} · Server` : `v${info.version}`)
                : null;
            if (label) {
                // The version now shows at the top of the sidebar as well as
                // in the footer — knowing which version you are running is
                // half of "is there a newer one".
                [$('#app-version'), $('#app-version-footer')].forEach(el => {
                    if (el) el.textContent = label;
                });
            }
            // About names the build (#816): <version>+<sha>, the same string
            // the smoke test and Contact support's diagnostics carry, so two
            // builds of one release can be told apart.
            const build = App.buildLabel(info);
            const aboutVersion = $('#splash-version');
            if (aboutVersion && build) {
                aboutVersion.textContent = build;
                aboutVersion.hidden = false;
            }
            const footer = $('#app-version-footer');
            if (footer && build) footer.title = build;
            if (info.server_mode) {
                // Serving the LAN: the deployment announces itself.
                document.querySelectorAll('.sidebar-edition, .splash-subtitle')
                    .forEach(el => { el.textContent = 'Server Edition'; });
            }

            // Multi-user: always-visible identity chip in the topbar.
            const auth = await fetch('/api/auth/status', { credentials: 'same-origin' });
            if (auth.ok) {
                const a = await auth.json();
                // before the role: setRole asks which pages are closed
                App.canRunPayroll = !!(a.user && a.user.can_run_payroll);
                App.multiUser = !!a.multi_user;
                if (a.user) App.setRole(a.user.role, a.user.username);
                // someone is signed in (or this company asks for no sign-in),
                // and not held at the one-time password: their typing counts
                if ((a.user || !a.multi_user) && !(a.user && a.user.must_change_password)) AtTheScreen.start();
                else AtTheScreen.stop();
                // the installed app's icon: the company logo's, or the turtle's (pwa.js)
                if (window.SlowBooksAppIcon) window.SlowBooksAppIcon(a.app_manifest_url, a.app_touch_icon_url);
                if (a.user && a.user.must_change_password) {
                    // the first page (init awaits this) draws the form
                    App.mustChangePassword = true;
                }
                // the copy itself takes journal entries and nothing else:
                // the pages are locked the way the Accountant role's are
                // (W-20), and the list of open screens is this company's
                App.inCopy = !!a.accountants_copy;
                App.copyDividingDate = a.accountants_copy ? a.accountants_copy.dividing_date : '';
                if (App.inCopy) { App.setRole(App.role, App.username); }
                App._tabsOwnerChanged(a);
                // what the sign-in says of a firm profile (#1961), and
                // whether this is the app's own window on a firm's install,
                // which serves every company and has no list of company
                // files to go back to
                App.firm = a.firm && typeof a.firm === 'object' ? a.firm : null;
                App.firmWindow = a.firm_window === true;
                App.showCompanySwitch(a.companies);
                if (a.accountants_copy && !document.getElementById('ac-banner')) {
                    // an accountant's copy says so on every page (#346)
                    const banner = document.createElement('div');
                    banner.id = 'ac-banner';
                    banner.setAttribute('role', 'status');
                    banner.style.cssText = 'background:var(--primary-light); border-bottom:1px solid var(--gray-300); padding:6px 16px; font-size:12px;';
                    banner.innerHTML = `Accountant's copy of <strong>${escapeHtml(a.accountants_copy.company_name)}</strong>: journal entries dated on or before <strong>${escapeHtml(a.accountants_copy.dividing_date)}</strong> only. <a href="#/companies">Send changes back</a> when they are in.`;
                    const main = document.getElementById('page-content');
                    if (main && main.parentElement) main.parentElement.insertBefore(banner, main);
                }
                if (a.sandbox && !document.getElementById('sandbox-banner')) {
                    // a developer sandbox says so on every page (#1792)
                    const banner = document.createElement('div');
                    banner.id = 'sandbox-banner';
                    banner.setAttribute('role', 'status');
                    banner.style.cssText = 'background:var(--primary-light); border-bottom:1px solid var(--gray-300); padding:6px 16px; font-size:12px;';
                    banner.textContent = 'Developer sandbox: this company and everything in it is made up.';
                    const main = document.getElementById('page-content');
                    if (main && main.parentElement) main.parentElement.insertBefore(banner, main);
                }
                if (!a.user || a.user.role === 'admin') { App.showAtCloseNotice(); App.showUpdateNotice(); App.showAutoUpdateNotice(); }
                if (a.multi_user && a.user) {
                    // HR and payroll are an administrator's, or a
                    // Bookkeeper's who can run payroll; the server refuses
                    // them to everyone else, so the pages are not offered.
                    App.syncRolePages();
                }
                if (a.multi_user && a.user) {
                    const right = document.querySelector('.topbar-right');
                    if (right && !document.getElementById('user-chip')) {
                        const chip = document.createElement('span');
                        chip.id = 'user-chip';
                        // a long name ends in "…" with the whole of it as
                        // its title, and folds into More when the bar is
                        // short of room (topbar_fit.js, W-126)
                        chip.className = 'topbar-clock topbar-user';
                        chip.textContent =
                            `${a.user.display_name || a.user.username} · ${a.user.role}`;
                        chip.title = `Signed in as ${chip.textContent}`;
                        right.prepend(chip);
                    }
                }
            }
            if (!info.update_check_enabled) return;

            res = await fetch('/api/system/update-check', { credentials: 'same-origin' });
            if (!res.ok) return;
            const check = await res.json();
            if (!check.update_available || !check.download_url) return;
            // Top of the sidebar, not the footer: in the footer this was
            // only seen by someone who scrolled the whole menu, so people
            // stayed on old versions without knowing. Deliberately a quiet
            // banner rather than a dialog — visible on open, never blocking.
            const mount = $('#sidebar-update') || $('#sidebar-footer');
            if (!mount || mount.querySelector('.update-badge')) return;
            const link = document.createElement('a');
            // External URL: pywebview hands target="_blank" links that leave
            // 127.0.0.1 to the system browser (see desktop_shim.js).
            link.href = check.download_url;
            link.target = '_blank';
            link.rel = 'noopener';
            link.className = 'update-badge';
            link.title = `You are on v${info.version || '?'} — opens the download page`;
            link.innerHTML =
                `<span class="update-badge__arrow" aria-hidden="true">&#8593;</span>`
                + `<span class="update-badge__text">Version ${escapeHtml(check.latest_version)} is available`
                + `<span class="update-badge__cta">See what changed &rarr;</span></span>`;
            mount.appendChild(link);
            if (check.in_app_update) App.offerUpdateNow(mount, check);
        } catch (e) { /* offline or pre-auth — footer stays as shipped */ }
    },

    // Update now (#765), under the banner when an administrator turned on
    // Settings > Users and security > Updates > "Install updates from inside
    // the app". The server reads the release list itself, downloads this
    // computer's installer, checks it and opens it; nothing here names a
    // file or an address.
    offerUpdateNow(mount, check) {
        if (mount.querySelector('.update-install')) return;
        const box = document.createElement('div');
        box.className = 'update-install';
        box.innerHTML = `<button type="button" class="btn btn-sm btn-secondary update-install__go">Update now</button>
            <button type="button" class="btn btn-sm btn-secondary update-install__cancel" hidden>Cancel</button>
            <div class="update-install__status" role="status" aria-live="polite"></div>`;
        const go = box.querySelector('.update-install__go');
        go.setAttribute('aria-label', `Update now to version ${check.latest_version}`);
        go.addEventListener('click', () => App.startUpdate(box));
        box.querySelector('.update-install__cancel').addEventListener('click', async (ev) => {
            ev.currentTarget.disabled = true;
            try { App.showUpdateJob(box, await API.post('/system/app-update/cancel', {})); } catch (e) { /* the next poll says */ }
        });
        mount.appendChild(box);
    },

    async startUpdate(box) {
        const go = box.querySelector('.update-install__go');
        go.disabled = true;
        let job;
        try {
            job = await API.post('/system/app-update/start', {});
        } catch (e) {
            go.disabled = false;
            box.querySelector('.update-install__status').textContent = e.message || 'The update could not be started.';
            return;
        }
        App.showUpdateJob(box, job);
        const poll = async () => {
            let now;
            try { now = await API.get('/system/app-update/status'); } catch (e) { setTimeout(poll, 2000); return; }
            if (App.showUpdateJob(box, now)) setTimeout(poll, 700);
        };
        setTimeout(poll, 700);
    },

    // Draws one status answer; true while the update is still going.
    showUpdateJob(box, job) {
        const status = box.querySelector('.update-install__status');
        const go = box.querySelector('.update-install__go');
        const cancel = box.querySelector('.update-install__cancel');
        const state = (job && job.state) || 'idle';
        const going = ['checking', 'downloading', 'verifying', 'launching'].includes(state);
        cancel.hidden = !going || state === 'launching';
        cancel.disabled = false;
        go.hidden = going || state === 'launched';
        go.disabled = false;
        if (state === 'checking') status.textContent = 'Reading the release list…';
        else if (state === 'downloading') {
            const mb = n => (n / 1048576).toFixed(1);
            status.textContent = job.total
                ? `Downloading the installer: ${mb(job.received)} of ${mb(job.total)} MB`
                : `Downloading the installer: ${mb(job.received)} MB`;
        } else if (state === 'verifying') status.textContent = 'Checking the installer…';
        else if (state === 'launching') status.textContent = 'Opening the installer…';
        else if (state === 'failed') {
            status.innerHTML = `${escapeHtml(job.message)} <a href="${escapeHtml(job.download_url)}" target="_blank" rel="noopener">Download it from the website instead</a>.`;
        } else status.textContent = (job && job.message) || '';
        return going;
    },

    // The backup at close that was not made (#1538): an administrator is told
    // when the company opens, with the reason, until they dismiss it. The
    // server answers the notice to an administrator only.
    async showAtCloseNotice() {
        if (document.getElementById('at-close-banner')) return;
        let st;
        try {
            st = await API.get('/backups/at-close');
        } catch (e) { return; }
        const n = st && st.notice;
        if (!n || !n.reason) return;
        const when = n.at ? new Date(n.at) : null;
        const said = when && !Number.isNaN(when.getTime())
            ? ` (${when.toLocaleString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })})`
            : '';
        const banner = document.createElement('div');
        banner.id = 'at-close-banner';
        banner.setAttribute('role', 'status');
        banner.style.cssText = 'background:var(--primary-light); border-bottom:1px solid var(--gray-300); padding:6px 16px; font-size:12px; display:flex; gap:12px; align-items:center;';
        banner.innerHTML = `<span>The automatic backup was not made when this company last closed${escapeHtml(said)}. ${escapeHtml(n.reason)}
            Your books are as you left them, and no earlier backup was removed. You can make one now under Settings, Backups.</span>
            <button type="button" class="btn btn-sm btn-secondary" id="at-close-dismiss">Dismiss</button>`;
        const main = document.getElementById('page-content');
        if (!main || !main.parentElement) return;
        main.parentElement.insertBefore(banner, main);
        const btn = document.getElementById('at-close-dismiss');
        if (btn) btn.addEventListener('click', async () => {
            btn.disabled = true;
            try {
                await API.post('/backups/at-close/dismiss');
                banner.remove();
            } catch (err) {
                btn.disabled = false;
                toast(err.message, 'error');
            }
        });
    },

    // What the last automatic update did (#1991): the next administrator to
    // sign in is told, with the way forward, until one of them dismisses it.
    // The server answers the notice to an administrator only, and writes its
    // own words and its own link (the release's notes, or the download page).
    async showAutoUpdateNotice() {
        if (document.getElementById('auto-update-banner')) return;
        let st;
        try {
            st = await API.get('/system/auto-update');
        } catch (e) { return; }
        const n = st && st.notice;
        if (!n || !n.text) return;
        const banner = document.createElement('div');
        banner.id = 'auto-update-banner';
        banner.setAttribute('role', 'status');
        banner.style.cssText = 'background:var(--primary-light); border-bottom:1px solid var(--gray-300); padding:6px 16px; font-size:12px; display:flex; gap:12px; align-items:center;';
        const link = n.link && n.link_text
            ? ` <a href="${escapeHtml(n.link)}" target="_blank" rel="noopener">${escapeHtml(n.link_text)}</a>.`
            : '';
        banner.innerHTML = `<span>${escapeHtml(n.text)}${link}</span>
            <button type="button" class="btn btn-sm btn-secondary" id="auto-update-dismiss">Dismiss</button>`;
        const main = document.getElementById('page-content');
        if (!main || !main.parentElement) return;
        main.parentElement.insertBefore(banner, main);
        const btn = document.getElementById('auto-update-dismiss');
        if (btn) btn.addEventListener('click', async () => {
            btn.disabled = true;
            try {
                await API.post('/system/auto-update/dismiss');
                banner.remove();
            } catch (err) {
                btn.disabled = false;
                toast(err.message, 'error');
            }
        });
    },

    // Stored figures the update from an older version corrected (#1843): an
    // administrator is told once, with the way to the list. Opening the list
    // or Dismiss puts it away; the list stays on Books Check.
    async showUpdateNotice() {
        if (document.getElementById('books-update-banner')) return;
        let u;
        try {
            u = await API.get('/reports/books-check/update');
        } catch (e) { return; }
        const main = document.getElementById('page-content');
        if (!u || !u.notice || !main || !main.parentElement) return;
        const one = u.changed === 1;
        const unpaid = u.paid_with_nothing_behind;
        const banner = document.createElement('div');
        banner.id = 'books-update-banner';
        banner.setAttribute('role', 'status');
        banner.style.cssText = 'background:var(--primary-light); border-bottom:1px solid var(--gray-300); padding:6px 16px; font-size:12px; display:flex; gap:12px; align-items:center;';
        banner.innerHTML = `<span>The update to ${escapeHtml(u.version)} corrected the stored figures of ${u.changed.toLocaleString('en-US')} ${one ? 'record' : 'records'} an older version had left out of step${unpaid ? `, ${unpaid.toLocaleString('en-US')} of them stored as paid with no payment on record` : ''}. Nothing in the ledger changed.
            <a href="#/reports/books-check-update" id="books-update-open">See what changed</a>. Books Check keeps the list.</span>
            <button type="button" class="btn btn-sm btn-secondary" id="books-update-dismiss">Dismiss</button>`;
        main.parentElement.insertBefore(banner, main);
        const btn = document.getElementById('books-update-dismiss');
        const read = async () => {
            btn.disabled = true;
            try {
                await API.post('/reports/books-check/update/seen');
                banner.remove();
            } catch (err) {
                btn.disabled = false;
                toast(err.message, 'error');
            }
        };
        btn.addEventListener('click', read);
        document.getElementById('books-update-open').addEventListener('click', read);
    },
};

// Someone is at the screen (#1991). A server that updates itself overnight
// waits until nobody has worked for a while, and it knows of work only by
// the requests it gets: typing in a long form sends none. So while a key
// is pressed or the pointer is used, with this tab showing and someone
// signed in, the page says so with one small read, at most every five
// minutes. The read changes nothing; a failure is nobody's concern.
const AtTheScreen = {
    EVERY_MS: 5 * 60 * 1000,
    on: false,
    listening: false,
    last: 0,
    note() {
        if (!AtTheScreen.on || document.visibilityState !== 'visible') return;
        const now = Date.now();
        if (now - AtTheScreen.last < AtTheScreen.EVERY_MS) return;
        AtTheScreen.last = now;
        try {
            const asked = fetch('/api/system/activity', { credentials: 'same-origin' });
            if (asked && asked.catch) asked.catch(() => {});
        } catch (e) { /* nothing to do about it */ }
    },
    start() {
        AtTheScreen.on = true;
        if (AtTheScreen.listening) return;
        AtTheScreen.listening = true;
        document.addEventListener('keydown', AtTheScreen.note, { capture: true, passive: true });
        document.addEventListener('pointerdown', AtTheScreen.note, { capture: true, passive: true });
    },
    stop() { AtTheScreen.on = false; },
};

// Top-level `const` creates a global *lexical* binding, not a window
// property — but bootstrap.js guards its listeners with `window.App && ...`
// (theme toggle, About, search, data-nav). Without this export every one of
// those guards short-circuits and the static-shell buttons silently no-op.
window.App = App;

document.addEventListener('DOMContentLoaded', () => App.init());

// see App.printClasses: both signals, since a print preview and a PDF
// export do not always fire the same one
if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('beforeprint', () => App.printClasses(true));
    window.addEventListener('afterprint', () => App.printClasses(false));
    if (typeof window.matchMedia === 'function') {
        const printing = window.matchMedia('print');
        if (printing && typeof printing.addEventListener === 'function') {
            printing.addEventListener('change', (e) => App.printClasses(e.matches));
        }
    }
}
