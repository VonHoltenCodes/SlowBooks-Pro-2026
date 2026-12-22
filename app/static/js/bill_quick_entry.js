/**
 * Bill Quick Entry (#487): a stack of vendor bills keyed one after another,
 * as invoice Quick Entry (#/quick-entry) does for paper invoices. Vendor
 * (with the vendor quick add), date, the vendor's bill number, terms, and
 * lines of an Account, a description and an amount — no quantity or rate, as
 * a bill line may be an amount alone since 2.26 (#391). An item can be
 * picked on a line too, and fills its account, words and cost.
 *
 * The Due Date box follows the date and terms until a date is typed in it,
 * as Enter Bill's does (#1496).
 *
 * Save & Next (or Ctrl+Enter) posts /api/bills, adds the bill to the batch
 * log under the form and starts the next one with the vendor kept, the
 * focus back on the vendor picker. The Account cell has the shared account
 * quick add (#485) and the Item cell the item quick add (#445), both on the
 * purchase side.
 */
const BillQuickEntry = {
    _vendors: [],
    _items: [],
    _accounts: [],
    _jobs: [],
    _defaultAccountId: null,
    _lineCount: 0,
    _batch: [],

    async render() {
        const [vendors, items, accounts, jobs] = await Promise.all([
            API.get('/vendors?active_only=true'),
            API.get('/items?active_only=true'),
            API.get('/accounts?active_only=true'),
            API.get('/jobs').catch(() => []),
            // the terms list (#664), as Enter Bill offers it
            PaymentTerms.load(),
            // the company's classes, for the line Class cell (#1051)
            BillQuickEntry.lineClasses() ? Nonprofit.loadFunds() : null,
            // optional cost codes, when the company defines any
            typeof CostCodes !== 'undefined' && CostCodes.load ? CostCodes.load() : null,
        ]);
        BillQuickEntry._vendors = vendors;
        BillQuickEntry._items = items;
        BillQuickEntry._accounts = PurchaseAccounts.withBalanceSheet(accounts);  // the balance-sheet accounts too (#766)
        BillQuickEntry._jobs = Array.isArray(jobs) ? jobs.filter(j => j.is_active !== false) : [];
        BillQuickEntry._defaultAccountId = null;
        BillQuickEntry._classId = null;
        BillQuickEntry._lineCount = 0;
        BillQuickEntry._batch = [];
        const hasJobs = BillQuickEntry._jobs.length > 0;
        const codeHead = typeof CostCodes !== 'undefined' && CostCodes.headHtml ? CostCodes.headHtml() : '';
        // the line table asks for the wide page (data-page-wide, App.pageWidth):
        // at 1100px its boxes stayed at their least widths however wide the
        // window, the Job box 110px with a Class column (round 15, NEW-312)
        // files attached before the save (#881): this page's form holds
        // them, and leaving the page discards what is left (the route's mount)
        PendingFiles.reset();
        // the save key as this system spells it (⌘Return on a Mac, #1316)
        const saveKey = (typeof SaveKeys === 'undefined' ? 'Ctrl+Enter' : SaveKeys.shown().text);
        return `
            <div class="page-header">
                <h2>Bill Quick Entry</h2>
                <div style="font-size:10px; color:var(--text-muted);">
                    Batch bill entry — for entering a stack of vendor bills quickly
                    ${hint(`Enter the bill and press <strong>Save &amp; Next</strong> (or ${saveKey}) to save it and start the next one. Each line is an account and an amount.`, 'Bill Quick Entry')}
                </div>
            </div>
            <form id="bqe-form" aria-label="Bill Quick Entry" onsubmit="BillQuickEntry.save(event)" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Vendor *</label>
                        ${VendorQuickAdd.html(vendors, { id: 'bqe-vendor', onchange: 'BillQuickEntry.vendorSelected(this.value)' })}</div>
                    <div class="form-group"><label for="bqe-date">Date *</label>
                        <input name="date" id="bqe-date" type="date" required value="${todayISO()}" onchange="BillQuickEntry.dueFollow()"></div>
                    <div class="form-group"><label for="bqe-number">Bill Number</label>
                        <input name="bill_number" id="bqe-number" placeholder="from the bill, or left blank"></div>
                    <div class="form-group"><label for="bqe-terms">Terms</label>
                        <select name="terms" id="bqe-terms" title="The vendor's terms; the due date follows from them" onchange="BillQuickEntry.dueFollow()">
                            ${PaymentTerms.optionsHtml('Net 30')}
                        </select></div>
                    ${PaymentTerms.dueHtml('bqe-due-date', '', 'BillQuickEntry.dueFollow()')}
                </div>
                <h3 style="margin:12px 0 8px; font-size:14px;">Lines</h3>
                <div class="table-container" data-page-wide><table class="line-items-table bill-lines-table">
                    <thead><tr><th scope="col">Item</th><th scope="col" title="Where the line is recorded">Account</th>${hasJobs ? `<th scope="col">${T('Job')}</th>` : ''}${codeHead}<th scope="col">Description</th>${BillQuickEntry.lineClasses() ? Nonprofit.classHeadHtml() : ''}<th scope="col" class="col-amount">Amount</th></tr></thead>
                    <tbody id="bqe-lines">${BillQuickEntry.lineHtml(BillQuickEntry._lineCount++)}</tbody>
                </table></div>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="BillQuickEntry.addLine()">+ Add Line</button>
                ${PendingFiles.stripHtml()}
                <div style="margin-top:12px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                    <div id="bqe-total" aria-live="polite" style="font-size:16px; font-weight:700; color:var(--qb-navy);">Total: $0.00</div>
                    <div class="form-actions" style="margin:0;">
                        <button type="submit" class="btn btn-primary" data-write>Save &amp; Next (${saveKey})</button>
                    </div>
                </div>
            </form>
            <div id="bqe-log" style="margin-top:16px;"></div>`;
    },

    // Once the page is on the screen: the line grid opts into the shared
    // move/insert/remove controls (#1189), remove: true since the quick
    // entry grid has no Remove line button of its own. Returns the route's
    // cleanup, which discards any files left attached to the form (#881).
    mount() {
        BillQuickEntry.dueFollow();
        if (typeof LineOrder !== 'undefined') {
            LineOrder.attach('#bqe-lines', { add: (under) => BillQuickEntry.addLine(under), changed: () => BillQuickEntry.recalc(), remove: true });
        }
        return () => PendingFiles.discard();
    },

    // A Class on each line (#1051), drawn where the company has a class of
    // its own (Nonprofit.lineClassShown, Enter Bill's rule); the empty
    // choice is "No class", there being no header class here. A new line,
    // and the next bill's first line, start with the class of the line
    // above: the last one chosen, or, for a line put in with "Insert line
    // below", the class of the line it goes under.
    _classId: null,
    lineClasses() { return typeof Nonprofit !== 'undefined' && !!Nonprofit.classCellHtml; },
    classOf(row) {
        return row && BillQuickEntry.lineClasses() ? Nonprofit.fundFromRow(row, 'line-class') : null;
    },
    lastClass() {
        const rows = $$('#bqe-lines tr');
        return BillQuickEntry.classOf(rows[rows.length - 1]);
    },

    lineHtml(idx) {
        const acctOpts = PurchaseAccounts.options(BillQuickEntry._accounts, BillQuickEntry._defaultAccountId);
        const jobOpts = BillQuickEntry._jobs.map(j =>
            `<option value="${j.id}">${escapeHtml(j.full_name || ((j.job_number ? j.job_number + ' — ' : '') + j.name))}</option>`
        ).join('');
        // named from its column and its line ("Job, line 2") by nameFields,
        // as its neighbours are (round 13, P12-2): a name of its own kept
        // the bare "Job" on every line. At its 110px a "Customer: Job" name
        // read only its customer, so a customer's jobs all looked alike
        // (round 14, NEW-309): the closed box cuts the customer part and
        // keeps the job (data-cbx-fit, combobox.js), and its tooltip is the
        // whole name; where even that does not fit, the job alone, cut at
        // its end if it must be (round 15, NEW-312)
        const jobCell = BillQuickEntry._jobs.length
            ? `<td><select class="line-job" data-cbx-fit><option value="">None</option>${jobOpts}</select></td>`
            : '';
        const codeCell = typeof CostCodes !== 'undefined' && CostCodes.cellHtml ? CostCodes.cellHtml('line-cost-code', null) : '';
        return `<tr data-bqeline="${idx}">
                <td><select class="line-item" onchange="BillQuickEntry.itemSelected(this)">${ItemQuickAdd.options(BillQuickEntry._items)}</select></td>
                <td>${AccountQuickAdd.picker(`<select class="line-account"><option value="">Choose...</option>${acctOpts}</select>`, 'bill-entry')}</td>
                ${jobCell}${codeCell}
                <td><input class="line-desc"></td>
                ${BillQuickEntry.lineClasses() ? Nonprofit.classCellNoHeaderHtml('line-class', BillQuickEntry._classId) : ''}
                <td class="col-amount"><input class="line-amt money" type="number" step="any" oninput="BillQuickEntry.recalc()"></td>
            </tr>`;
    },

    // `under`: the line an "Insert line below" puts this one under (LineOrder
    // hands it over); + Add Line gives none and the line goes at the end.
    addLine(under) {
        BillQuickEntry._classId = under ? BillQuickEntry.classOf(under) : BillQuickEntry.lastClass();
        $('#bqe-lines').insertAdjacentHTML('beforeend', BillQuickEntry.lineHtml(BillQuickEntry._lineCount++));
    },

    // The terms' due date into the Due Date box while it follows them
    // (#1496): on the page's first draw and whenever the date, terms or
    // vendor changes. A date typed there stays until cleared or reset.
    dueFollow() {
        const form = $('#bqe-form');
        if (!form) return null;
        return PaymentTerms.followDue(form.querySelector('[name="due_date"]'),
            form.date.value, form.terms.value, 'bill');
    },

    // A vendor brings its terms and its default account, which fills every
    // line not already pointed somewhere (as Enter Bill does, F11).
    vendorSelected(vendorId) {
        if (!vendorId || vendorId === VendorQuickAdd.NEW) return;
        const vendor = BillQuickEntry._vendors.find(v => v.id == vendorId);
        BillQuickEntry._defaultAccountId = (vendor && vendor.default_expense_account_id) || null;
        const terms = $('#bqe-terms');
        if (vendor && vendor.terms && terms) {
            PaymentTerms.choose(terms, vendor.terms);
            BillQuickEntry.dueFollow();
        }
        if (BillQuickEntry._defaultAccountId) {
            $$('#bqe-lines .line-account').forEach(sel => {
                if (!sel.disabled && !sel.value) sel.value = BillQuickEntry._defaultAccountId;
            });
        }
    },

    // An item fills its words, its cost and the account it is recorded in;
    // a stock item is recorded in Inventory, so its account is not a choice.
    itemSelected(select) {
        if (ItemQuickAdd.selected(select, BillQuickEntry._items, () => BillQuickEntry.itemSelected(select), 'purchase')) return;
        const row = select.closest('tr');
        const item = BillQuickEntry._items.find(i => i.id == select.value);
        const acct = row.querySelector('.line-account');
        const stock = !!(item && item.track_inventory);
        acct.disabled = stock;
        acct.title = stock ? 'Stock items are recorded in Inventory' : '';
        const add = row.querySelector('.aqa-add');
        if (add) add.disabled = stock;
        if (stock && acct._aqaPanel) AccountQuickAdd.cancel(acct._aqaPanel);
        if (stock) acct.value = '';
        else if (item && item.expense_account_id) acct.value = item.expense_account_id;
        else if (!acct.value && BillQuickEntry._defaultAccountId) acct.value = BillQuickEntry._defaultAccountId;
        if (item) {
            row.querySelector('.line-desc').value = item.description || item.name;
            const price = PurchaseLines.price(item);
            if (Number(price)) row.querySelector('.line-amt').value = Number(price).toFixed(2);
        }
        BillQuickEntry.recalc();
    },

    _amount(row) {
        return PurchaseLines.cents(parseFloat(row.querySelector('.line-amt')?.value) || 0);
    },

    recalc() {
        let total = 0;
        $$('#bqe-lines tr').forEach(row => { total += BillQuickEntry._amount(row); });
        const el = $('#bqe-total');
        if (el) el.textContent = `Total: ${formatCurrency(total)}`;
        return PurchaseLines.cents(total);
    },

    // The lines worth sending: an amount, or words with an amount. A line
    // left blank is skipped, as invoice Quick Entry skips one.
    _lines() {
        const lines = [];
        let missing = null;
        $$('#bqe-lines tr').forEach((row, i) => {
            const amount = BillQuickEntry._amount(row);
            const desc = row.querySelector('.line-desc')?.value || '';
            const itemId = ItemQuickAdd.itemId(row.querySelector('.line-item'));
            if (!amount && !desc && !itemId) return;
            const acct = row.querySelector('.line-account');
            const accountId = acct && !acct.disabled && /^\d+$/.test(acct.value) ? Number(acct.value) : null;
            if (!missing && acct && !acct.disabled && !accountId && amount > 0) missing = { n: i + 1, sel: acct };
            const classId = BillQuickEntry.lineClasses() ? Nonprofit.fundFromRow(row, 'line-class') : null;
            const jobVal = row.querySelector('.line-job')?.value;
            const jobId = jobVal && /^\d+$/.test(jobVal) ? Number(jobVal) : null;
            const costCodeId = typeof CostCodes !== 'undefined' && CostCodes.fromRow ? CostCodes.fromRow(row, 'line-cost-code') : null;
            lines.push({ item_id: itemId, account_id: accountId, job_id: jobId, cost_code_id: costCodeId, description: desc, class_id: classId, amount, line_order: lines.length });
        });
        return { lines, missing };
    },

    async save(e) {
        e.preventDefault();
        const form = e.target;
        if (form.dataset.saving) return;
        // a line's amount finer than a cent, or a minus, at its box (#1442):
        // the lines are added up in cents
        if (AmountProblem.rows(form, $$('#bqe-lines .line-amt'))) return;
        const { lines, missing } = BillQuickEntry._lines();
        // $0.00 is asked about first, as the bill form asks (ZeroTotal); a
        // bill is never saved for nothing, so Yes is answered in a sentence
        if (!(await ZeroTotal.ask('Bill', BillQuickEntry.recalc()))) return;
        if (BillQuickEntry.recalc() <= 0) {
            toast('Enter what the vendor charged: an amount on at least one line.', 'error');
            return;
        }
        if (missing) {
            toast(`Choose an account for line ${missing.n}: where should it be recorded?`, 'error');
            AccountQuickAdd._focusPicker(missing.sel);
            return;
        }
        // a date far from today asks first, as every bill form does (#481)
        if (!(await TxnWarn.ok(form))) return;
        form.dataset.saving = '1';
        try {
            const vendorId = await VendorQuickAdd.ensure('bqe-vendor');
            const lineJobIds = [...new Set(lines.map(ln => ln.job_id).filter(Boolean))];
            const headerJobId = lineJobIds.length === 1 ? lineJobIds[0] : null;
            const bill = await API.post('/bills', {
                vendor_id: vendorId,
                bill_number: form.bill_number.value.trim() || null,
                date: form.date.value,
                // the Due Date box as it stands (#1496); blank leaves it to
                // the terms
                due_date: form.due_date ? (form.due_date.value || null) : null,
                terms: form.terms.value,
                ...(headerJobId ? { job_id: headerJobId } : {}),
                lines,
                pending_attachments: PendingFiles.ids(),
            });
            // the files are the bill's now; the next one starts with none
            PendingFiles.saved();
            PendingFiles.render();
            BillQuickEntry._logged(bill);
            toastPosted(`Bill ${bill.bill_number} saved`);
            BillQuickEntry._next(form);
        } catch (err) {
            AmountProblem.show(form, err);
            toast(err.message, 'error');
        } finally {
            delete form.dataset.saving;
        }
    },

    // The batch so far, newest first, each bill opening from its number;
    // a running count and total over it.
    _logged(bill) {
        BillQuickEntry._batch.unshift(bill);
        const total = BillQuickEntry._batch.reduce((s, b) => s + (Number(b.total) || 0), 0);
        const rows = BillQuickEntry._batch.map(b => `<tr>
                <td><a href="#/bills/${b.id}">${escapeHtml(b.bill_number || '')}</a></td>
                <td>${escapeHtml(b.vendor_name || '')}</td>
                <td>${formatDate(b.date)}</td>
                <td>${formatDate(b.due_date)}</td>
                <td class="amount">${formatCurrency(b.total)}</td>
            </tr>`).join('');
        const n = BillQuickEntry._batch.length;
        $('#bqe-log').innerHTML = `<div class="card">
            <div class="card-header" id="bqe-log-title">This batch — ${n} bill${n === 1 ? '' : 's'}, ${formatCurrency(total)}</div>
            <div class="table-container"><table aria-labelledby="bqe-log-title">
                <thead><tr><th scope="col">Bill #</th><th scope="col">Vendor</th><th scope="col">Date</th><th scope="col">Due</th><th scope="col" class="amount">Total</th></tr></thead>
                <tbody>${rows}</tbody></table></div></div>`;
    },

    // The next bill: the vendor, date, terms and due date stay (a stack is
    // often one vendor's, or one day's, or paid on one day); the number and
    // the lines start again.
    _next(form) {
        form.bill_number.value = '';
        BillQuickEntry._classId = BillQuickEntry.lastClass();
        BillQuickEntry._lineCount = 0;
        $('#bqe-lines').innerHTML = BillQuickEntry.lineHtml(BillQuickEntry._lineCount++);
        BillQuickEntry.recalc();
        const vendor = $('#bqe-vendor');
        focusFor(vendor && vendor._cbx ? vendor._cbx.box : vendor, true);
    },
};

// The Account cell's new account (#485): expense or cost of goods, on every
// line and picked on its own.
if (typeof AccountQuickAdd !== 'undefined') {
    AccountQuickAdd.register('bill-entry', {
        types: AccountQuickAdd.PURCHASE_TYPES,
        compact: true,
        lines: '#bqe-lines',
        chart: () => BillQuickEntry._accounts,
        added: () => AccountQuickAdd.refillPurchase($$('#bqe-lines select.line-account'), BillQuickEntry._accounts),
    });
}
