/**
 * Tax Reports — Schedule C generation (and the entity returns: Form 1065,
 * 1120, 1120-S, #488), totalled by the company's own tax lines (#1574)
 * + Sales Tax Payment
 * Feature 19: Generate and export Schedule C from P&L data
 * Feature 5: Pay Sales Tax
 * TaxLinesPage (#1574): the lines of each worksheet and which account is on
 * which, edited by whoever can edit accounts.
 */
const TaxPage = {
    // Legal entity type (#488) — the server computes the one entity table
    // (app/services/settings_service.py entity_info) and returns it as
    // App.settings.entity on the settings GET/PUT, so this page reads it
    // rather than keeping its own copy. `return_form` is the federal return
    // ("Schedule C", "Form 1065", "Form 990", …); `schedule_c` is whether
    // Schedule C is that return; `label` carries its own article. An empty
    // `return_form` means unset (or an LLC with no election), which leaves
    // Schedule C exactly as it was.
    _entityInfo() {
        const s = (typeof App !== 'undefined' && App.settings) || {};
        // If the settings fetch failed there is no entity record: fall back to
        // the unset record so the full Schedule C page shows; the server's 409
        // still guards the report for an entity that does not file it.
        return s.entity || { entity_type: '', label: '', return_form: '', schedule_c: false, nonprofit: false };
    },

    // The entity returns this page draws besides Schedule C (#488 step 2):
    // page 1 of each, from the same P&L lines, at /api/tax/return.
    _ENTITY_RETURNS: ['Form 1065', 'Form 1120', 'Form 1120-S'],

    // One sentence for an S corporation (#557): owner pay is W-2 wages first,
    // and a distribution is equity, never an expense.
    S_CORP_NOTE: 'S corporation: an active shareholder-employee takes reasonable compensation as W-2 wages through Payroll before any distribution. Distributions post to Shareholder Distributions (equity), never to the profit and loss.',

    // The report the page draws: '/tax/schedule-c' (Schedule C, and an unset
    // entity type exactly as before), '/tax/return' for an entity return or
    // a worksheet the company chose on the Tax Lines page (#1574), or ''
    // when the company's return is not one this report draws (Form 990)
    // and no worksheet is chosen.
    _reportPath(info, chosen) {
        if (chosen) return '/tax/return';
        if (!info.return_form || info.schedule_c) return '/tax/schedule-c';
        if (TaxPage._ENTITY_RETURNS.includes(info.return_form)) return '/tax/return';
        return '';
    },

    // The worksheets and the one chosen; a failed read leaves the page as
    // it was before #1574 (the entity type decides).
    async _overview() {
        try { return await API.get('/tax/worksheets'); } catch (e) { return { chosen: null, worksheets: [] }; }
    },

    async render() {
        const year = new Date().getFullYear();
        const info = TaxPage._entityInfo();
        const overview = await TaxPage._overview();
        TaxPage._chosen = overview.chosen || null;
        const path = TaxPage._reportPath(info, TaxPage._chosen);
        const linesButton = '<a class="btn btn-secondary" href="#/tax/lines">Tax Lines</a>';
        // A company that files something this page does not draw (a nonprofit
        // on Form 990) sees one sentence in place of the report controls — but
        // the header and the Pay Sales Tax button stay, since that button is
        // the only way to record a sales-tax payment and every entity can owe
        // sales tax. Tax Lines is how it totals the books by lines of its own.
        if (!path) {
            return `
            <div class="page-header">
                <h2>Tax Reports</h2>
            </div>
            <div class="toolbar">
                ${linesButton}
                <button class="btn btn-secondary" onclick="TaxPage.showPaySalesTax()">Pay Sales Tax</button>
            </div>
            <p style="margin-top:12px;">This company is ${escapeHtml(info.label)}; it files ${escapeHtml(info.return_form)}, not Schedule C. Change the ${info.nonprofit ? 'company' : 'entity'} type under Settings → Company if that is wrong.</p>
            <p>To total the books by lines of your own, set them up under Tax Lines and choose them for this page there.</p>`;
        }
        const chosen = (overview.worksheets || []).find(w => w.worksheet === TaxPage._chosen);
        const form = TaxPage._chosen && chosen ? chosen.form
            : (path === '/tax/return' ? info.return_form : 'Schedule C');
        const sub = TaxPage._chosen
            ? 'The worksheet chosen under Tax Lines'
            : (info.return_form
                ? `${escapeHtml(info.label)} &middot; files ${escapeHtml(info.return_form)}`
                : 'Profit or Loss from Business (Sole Proprietorship)');
        const sCorpNote = info.return_form === 'Form 1120-S'
            ? `<div style="font-size:10px;color:var(--text-muted);margin-bottom:12px;">${escapeHtml(TaxPage.S_CORP_NOTE)}</div>`
            : '';
        return `
            <div class="page-header">
                <h2>Tax Reports — ${escapeHtml(form)}</h2>
                <div style="font-size:10px; color:var(--text-muted);">
                    ${sub}
                </div>
            </div>
            <div class="toolbar">
                <label for="tax-start" style="font-size:10px;font-weight:700;">From:</label>
                <input type="date" id="tax-start" value="${year}-01-01">
                <label for="tax-end" style="font-size:10px;font-weight:700;">To:</label>
                <input type="date" id="tax-end" value="${year}-12-31">
                <button class="btn btn-primary" onclick="TaxPage.generate()">Generate</button>
                <button class="btn btn-secondary" onclick="TaxPage.exportCSV()">Export CSV</button>
                ${linesButton}
                <button class="btn btn-secondary" onclick="TaxPage.showPaySalesTax()">Pay Sales Tax</button>
            </div>
            <div style="background:#fef3c7;border:1px solid #fbbf24;padding:6px 10px;margin-bottom:12px;font-size:10px;color:#92400e;">
                <strong>Disclaimer:</strong> This is a worksheet for preparing a tax return. It is not a filed form and not tax advice. Please verify all figures with a qualified tax professional.
            </div>
            ${sCorpNote}
            <div id="tax-results"></div>`;
    },

    // The rows under the table, from the report's own `summary` (the form's
    // words and line numbers). Returns and cost of goods sold print as
    // subtractions, the optional rows only when there is an amount.
    _summaryRows(data) {
        const row = (label, value, cls) => `<div class="total-row${cls || ''}"><span class="label">${escapeHtml(label)}</span><span class="value">${formatCurrency(value)}</span></div>`;
        const optional = new Set(['returns_and_allowances', 'cost_of_goods_sold', 'other_income']);
        const negative = new Set(['returns_and_allowances', 'cost_of_goods_sold']);
        const summary = data.summary || [];
        return summary.map((s, i) => {
            const value = data[s.key] || 0;
            if (optional.has(s.key) && !value) return '';
            const last = i === summary.length - 1;
            const words = s.line ? `${s.label} (line ${s.line})` : s.label;
            return row(words, negative.has(s.key) ? -value : value, last ? ' grand-total' : '');
        }).join('');
    },

    async generate() {
        const start = $('#tax-start').value;
        const end = $('#tax-end').value;
        const path = TaxPage._reportPath(TaxPage._entityInfo(), TaxPage._chosen) || '/tax/schedule-c';
        const data = await API.get(`${path}?start_date=${start}&end_date=${end}`);
        $('#tax-results').innerHTML = TaxPage._reportHtml(data);
    },

    // The report's lines, totals and accounts on no line. With no line to
    // draw, a sentence says why and how to add one, not an empty table.
    _reportHtml(data) {
        let html;
        if (!data.lines.length) {
            const why = data.worksheet_lines === 0
                ? `The ${escapeHtml(data.form)} worksheet has no lines yet, so nothing is totalled on one. Add a line under <a href="#/tax/lines">Tax Lines</a> with + Add Line, then put accounts on it.`
                : 'No account on a tax line has activity in this period.';
            html = `<p id="tax-report-no-lines" style="font-size:12px;">${why}</p>`;
        } else {
            html = `<div class="table-container"><table>
            <thead><tr><th scope="col">Tax Line</th><th scope="col">Account</th><th scope="col" class="amount">Amount</th></tr></thead><tbody>`;
            for (const line of data.lines) {
                html += `<tr style="background:var(--toolbar-bg);"><td colspan="2" style="font-weight:700;font-size:11px;">${escapeHtml(line.line)}</td><td class="amount" style="font-weight:700;">${formatCurrency(line.total)}</td></tr>`;
                for (const acct of line.accounts) {
                    html += `<tr><td style="padding-left:24px;">${accountLabel(acct, '', '')}</td><td>${escapeHtml(acct.account_name)}</td><td class="amount">${formatCurrency(acct.amount)}</td></tr>`;
                }
            }
            html += '</tbody></table></div>';
        }
        return html + `
            <div class="invoice-totals" style="margin-top:12px;">
                ${TaxPage._summaryRows(data)}
            </div>
            ${TaxPage._unassigned(data)}`;
    },

    // Accounts with activity on no tax line (#1574): listed, never dropped.
    // The totals above leave them out, and the sentence says by how much.
    _unassigned(data) {
        const rows = data.unassigned || [];
        if (!rows.length) return '';
        const body = rows.map(a => `<tr><td>${accountLabel(a, '', '')}</td><td>${escapeHtml(a.account_name)}</td><td class="amount">${formatCurrency(a.amount)}</td></tr>`).join('');
        const n = rows.length;
        return `<h3 id="tax-unassigned-heading" style="margin-top:16px;">On no tax line</h3>
            <p style="font-size:11px;">${n} account${n === 1 ? '' : 's'} with activity in the period ${n === 1 ? 'is' : 'are'} on no tax line, so the totals above leave ${n === 1 ? 'it' : 'them'} out: ${formatCurrency(data.unassigned_net)} of net income. Put ${n === 1 ? 'it' : 'them'} on a line under <a href="#/tax/lines">Tax Lines</a> if ${n === 1 ? 'it belongs' : 'they belong'} on the return.</p>
            <div class="table-container"><table aria-labelledby="tax-unassigned-heading">
                <thead><tr><th scope="col">Number</th><th scope="col">Account</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${body}</tbody></table></div>`;
    },

    exportCSV() {
        const start = $('#tax-start').value;
        const end = $('#tax-end').value;
        // literal paths, so the wiring audit (tests/test_wiring.py) sees both
        const url = TaxPage._reportPath(TaxPage._entityInfo(), TaxPage._chosen) === '/tax/return'
            ? `/api/tax/return/csv?start_date=${start}&end_date=${end}`
            : `/api/tax/schedule-c/csv?start_date=${start}&end_date=${end}`;
        window.open(url, '_blank');
    },

    async showPaySalesTax() {
        // Tax is paid out of a bank or card account — never Accounts
        // Receivable, Inventory or Undeposited Funds, which the old
        // every-asset list offered (the server refuses those too).
        const [accounts, balSheet, income] = await Promise.all([
            API.get('/accounts?bank=1&active_only=true'),
            API.get('/reports/balance-sheet'),
            API.get('/accounts?account_type=income&active_only=true'),
        ]);

        // Find Sales Tax Payable balance
        const taxLiability = balSheet.liabilities.find(l => l.account_number === '2200');
        const taxBalance = taxLiability ? Math.abs(taxLiability.amount) : 0;

        const bankOpts = accounts.map(a => `<option value="${a.id}">${escapeHtml(a.name)} (${formatCurrency(a.balance)})</option>`).join('');
        const noBank = accounts.length ? '' : '<small style="color:var(--danger);">No bank or credit card account yet. Add one on Bank Accounts first.</small>';
        // the collection allowance (#1830) goes to an income account
        const incomeOpts = income.map(a => `<option value="${a.id}">${escapeHtml(accountLabel(a, a.name, ' '))}</option>`).join('');
        TaxPage._taxBalance = taxBalance;

        openModal('Pay Sales Tax', `
            <form onsubmit="TaxPage.submitPaySalesTax(event)" data-amount-form>
                <div style="margin-bottom:12px; padding:8px; background:var(--primary-light); border-radius:4px;">
                    <strong>Sales Tax Payable Balance:</strong> ${formatCurrency(taxBalance)}
                </div>
                <div class="form-grid">
                    <div class="form-group"><label>Amount *</label>
                        <input name="amount" class="money" type="number" step="any" required value="${taxBalance.toFixed(2)}" oninput="this.dataset.touched = '1'"></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Pay From Account *</label>
                        <select name="pay_from_account_id" required><option value="">Select...</option>${bankOpts}</select>${noBank}</div>
                    <div class="form-group"><label>Check #</label>
                        <input name="check_number"></div>
                    <div class="form-group"><label>Collection allowance ${hint('The part of the tax your state lets you keep for collecting it, when it has one. It leaves Sales Tax Payable with this payment and goes to the income account you pick, so Amount is what you send. Leave it empty when there is none.', 'Collection allowance')}</label>
                        <input name="collection_allowance" class="money" type="number" step="any" oninput="TaxPage.allowanceChanged(this.form)"></div>
                    <div class="form-group"><label>Allowance income account</label>
                        <select name="allowance_account_id"><option value="">Select...</option>${incomeOpts}</select></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Pay Sales Tax</button>
                </div>
            </form>`);
    },

    // The amount sent is the balance less the allowance kept, until the
    // amount has been typed over (#1830).
    allowanceChanged(form) {
        if (form.amount.dataset.touched) return;
        const kept = parseFloat(form.collection_allowance.value) || 0;
        const balance = TaxPage._taxBalance || 0;
        form.amount.value = Math.max(0, Math.round((balance - kept) * 100) / 100).toFixed(2);
    },

    async submitPaySalesTax(e) {
        e.preventDefault();
        const form = e.target;
        const kept = parseFloat(form.collection_allowance.value) || 0;
        try {
            await API.post('/reports/sales-tax/pay', {
                amount: parseFloat(form.amount.value),
                date: form.date.value,
                pay_from_account_id: parseInt(form.pay_from_account_id.value),
                check_number: form.check_number.value || null,
                ...(kept > 0 ? {
                    collection_allowance: kept,
                    allowance_account_id: parseInt(form.allowance_account_id.value) || null,
                } : {}),
            });
            toastPosted('Sales tax payment recorded');
            App.refresh();
        } catch (err) { AmountProblem.show(form, err, { amount: ['Amount must'] }); toast(err.message, 'error'); }
    },
};

/**
 * Sales Tax (#1830): what is owed, the payments made and the way to pay,
 * on a page of its own. Paying sales tax was a button on Tax Reports, the
 * income tax worksheet, where nobody looked for it. The payment form is the
 * same one (TaxPage.showPaySalesTax); the report is the Report Center's.
 */
const SalesTaxPage = {
    async render() {
        const [balSheet, journal] = await Promise.all([
            API.get('/reports/balance-sheet'),
            API.get('/journal?source_type=sales_tax_payment&start_date=1900-01-01&limit=500'),
        ]);
        const payable = (balSheet.liabilities || []).find(l => l.account_number === '2200');
        const owed = payable ? Number(payable.amount) || 0 : 0;
        const rows = (journal.entries || []).map(e => {
            const credits = (e.lines || []).filter(l => Number(l.credit) > 0);
            // the bank or card line is posted first; a collection allowance after it
            const sent = credits.length ? Number(credits[0].credit) : 0;
            const kept = credits.slice(1).reduce((sum, l) => sum + Number(l.credit), 0);
            return {
                id: e.id, date: e.date, reference: e.reference || '',
                paid_from: credits.length ? credits[0].account_name : '',
                sent, kept, voided: !!e.voided,
            };
        });
        const header = `
            <div class="page-header">
                <h2>Sales Tax</h2>
            </div>
            <div class="toolbar">
                <button class="btn btn-primary" onclick="TaxPage.showPaySalesTax()">Pay Sales Tax</button>
                <a class="btn btn-secondary" href="#/reports/sales-tax">Sales Tax Report</a>
            </div>
            <div style="margin:12px 0; padding:8px; background:var(--primary-light); border-radius:4px;">
                <strong>Sales Tax Payable:</strong> ${formatCurrency(Math.abs(owed))} ${owed < -0.004 ? 'paid ahead' : 'owed'}
            </div>
            <h3 id="sales-tax-payments-heading">Payments made</h3>`;
        if (!rows.length) {
            return header + '<div class="empty-state"><p>No sales tax payments recorded yet.</p></div>';
        }
        return header + listViewHtml({
            id: 'sales-tax-payments',
            labelledBy: 'sales-tax-payments-heading',
            columns: [{ label: 'Date', key: 'date' }, { label: 'Reference', key: 'reference' }, { label: 'Paid From', key: 'paid_from' },
                { label: 'Sent', cls: 'amount', key: 'sent' }, { label: 'Allowance Kept', cls: 'amount', key: 'kept' }, 'Actions'],
            sort: { id: 'sales-tax-payments', column: 'date', direction: 'desc' },
            items: rows,
            row: r => `<tr data-id="${Number(r.id)}">
                <td>${formatDate(r.date)}</td>
                <td>${escapeHtml(r.reference)}</td>
                <td>${escapeHtml(r.paid_from)}</td>
                <td class="amount">${formatCurrency(r.sent)}</td>
                <td class="amount">${r.kept ? formatCurrency(r.kept) : ''}</td>
                <td class="actions">${r.voided ? statusBadge('void') + ' ' : ''}<a class="btn btn-sm btn-secondary" href="#/journal/${Number(r.id)}">View Entry</a></td>
            </tr>`,
        });
    },
};

/**
 * Tax Lines (#1574): each worksheet's lines, which account is on which, and
 * the worksheet the Tax Reports page draws. A worksheet nobody has changed
 * is its starting set as shipped; the first change saves it. Changing lines
 * is for whoever can edit accounts; a read-only sign-in sees it all locked.
 */
const TaxLinesPage = {
    _sheet: null,      // the worksheet shown (GET /tax/worksheets/{slug})
    _overview: null,   // every worksheet and the one the report draws
    _slug: null,

    async render() {
        const overview = await API.get('/tax/worksheets');
        TaxLinesPage._overview = overview;
        const slug = TaxLinesPage._slug || overview.draws || 'schedule_c';
        TaxLinesPage._slug = slug;
        const sheet = await API.get(`/tax/worksheets/${encodeURIComponent(slug)}`);
        TaxLinesPage._sheet = sheet;
        return TaxLinesPage._html(overview, sheet);
    },

    // Another worksheet in view, without moving the page.
    async open(slug) {
        TaxLinesPage._slug = slug;
        App.navigate('#/tax/lines');
    },

    _kindLabel(kind) {
        const k = (TaxLinesPage._sheet.kinds || []).find(x => x.value === kind);
        return k ? k.label : kind;
    },

    _lineText(sheet, key) {
        const ln = sheet.lines.find(l => l.key === key);
        return ln ? ln.text : '';
    },

    _html(overview, sheet) {
        const entityForm = overview.entity_worksheet
            ? (overview.worksheets.find(w => w.worksheet === overview.entity_worksheet) || {}).form
            : '';
        const followText = entityForm
            ? `Follow the entity type (${entityForm})`
            : 'Follow the entity type (no worksheet: the report is not drawn)';
        const sheetOpts = overview.worksheets.map(w =>
            `<option value="${escapeHtml(w.worksheet)}"${w.worksheet === sheet.worksheet ? ' selected' : ''}>${escapeHtml(w.form)}</option>`).join('');
        const reportOpts = `<option value=""${overview.chosen ? '' : ' selected'}>${escapeHtml(followText)}</option>`
            + overview.worksheets.map(w =>
                `<option value="${escapeHtml(w.worksheet)}"${w.worksheet === overview.chosen ? ' selected' : ''}>${escapeHtml(w.form)}</option>`).join('');
        const n = sheet.lines.length;
        const lineRows = sheet.lines.map((ln, i) => `
            <tr data-tax-line="${escapeHtml(ln.key)}">
                <td style="font-family:var(--font-mono);">${escapeHtml(ln.code)}</td>
                <td>${escapeHtml(ln.label)}</td>
                <td>${escapeHtml(TaxLinesPage._kindLabel(ln.kind))}</td>
                <td class="amount">${Number(ln.accounts)}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" data-write onclick="TaxLinesPage.showLineForm(this.closest('tr').dataset.taxLine)" aria-label="Edit ${escapeHtml(ln.text)}">Edit</button>
                    <button class="btn btn-sm btn-secondary" data-write onclick="TaxLinesPage.move(this.closest('tr').dataset.taxLine, -1)" aria-label="Move ${escapeHtml(ln.text)} up"${i === 0 ? ' disabled' : ''}>Up</button>
                    <button class="btn btn-sm btn-secondary" data-write onclick="TaxLinesPage.move(this.closest('tr').dataset.taxLine, 1)" aria-label="Move ${escapeHtml(ln.text)} down"${i === n - 1 ? ' disabled' : ''}>Down</button>
                    ${rowAction('Remove', "TaxLinesPage.removeLine(this.closest('tr').dataset.taxLine)", { attrs: `data-destructive data-write aria-label="Remove ${escapeHtml(ln.text)}"`, off: ln.accounts ? 'Accounts are on this line: move them to another line first' : '' })}
                </td>
            </tr>`).join('');
        const lineOptions = sheet.lines.map(ln => `<option value="${escapeHtml(ln.key)}">${escapeHtml(ln.text)}</option>`).join('');
        const typeNames = { income: T('Income'), cogs: 'Cost of Goods Sold', expense: 'Expense' };
        const acctRows = sheet.accounts.map(a => {
            const was = a.placed ? (a.line === null ? '__none' : a.line) : '__default';
            const def = a.default_line ? TaxLinesPage._lineText(sheet, a.default_line) : 'no tax line';
            const name = accountWords(a, a.name, ' ');
            const opts = `<option value="__default">Default: ${escapeHtml(def)}</option>${lineOptions}<option value="__none">No tax line</option>`
                .replace(`value="${escapeHtml(was)}"`, `value="${escapeHtml(was)}" selected`);
            return `<tr data-tax-account="${Number(a.id)}" data-tax-account-row="${escapeHtml(`${a.account_number || ''} ${a.name}`.toLowerCase())}"${a.is_active ? '' : ' class="row--dim"'}>
                <td>${accountLabel(a, a.name, ' ')}${a.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
                <td>${escapeHtml(typeNames[a.account_type] || a.account_type)}</td>
                <td><select data-write data-was="${escapeHtml(was)}" data-account-id="${Number(a.id)}" aria-label="Tax line for ${escapeHtml(name)}" onchange="TaxLinesPage.accountChanged()">${opts}</select></td>
            </tr>`;
        }).join('');
        const notChanged = sheet.saved ? '' : ' Nobody has changed it yet, so it is exactly as SlowBooks Pro ships it.';
        return `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2 id="tax-lines-heading">Tax Lines — ${escapeHtml(sheet.form)}</h2>${hint(escapeHtml('Each worksheet has its own lines and its own choices. An account you have not placed takes its default line: the starting set\'s line for its number, else the line for its type. Renaming or renumbering a line keeps its accounts on it. This is a worksheet for preparing a return, not tax advice.'), 'Tax Lines')}</div>
                <div class="toolbar" style="margin:0;">
                    <a class="btn btn-secondary" href="#/tax">Tax Reports</a>
                </div>
            </div>
            <div class="toolbar">
                <label for="tax-lines-worksheet" style="font-size:10px;font-weight:700;">Worksheet</label>
                <select id="tax-lines-worksheet" onchange="TaxLinesPage.open(this.value)">${sheetOpts}</select>
                <label for="tax-lines-report" style="font-size:10px;font-weight:700;">Tax Reports draws</label>
                <select id="tax-lines-report" data-write onchange="TaxLinesPage.chooseReport(this.value)">${reportOpts}</select>
                <button class="btn btn-secondary" data-write onclick="TaxLinesPage.showStartOver()">Start Over from a Set…</button>
            </div>
            <p style="font-size:11px; color:var(--text-muted); margin:4px 0 12px;">Starting set: ${escapeHtml(sheet.starting_set_name)}. ${escapeHtml(sheet.source)}${notChanged}</p>
            <h3 id="tax-lines-lines-heading">Lines</h3>
            ${n ? `<div class="table-container"><table aria-labelledby="tax-lines-lines-heading">
                <thead><tr><th scope="col" style="width:70px;">Line</th><th scope="col">Name</th><th scope="col" style="width:170px;">Adds to</th><th scope="col" class="amount" style="width:80px;">Accounts</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${lineRows}</tbody>
            </table></div>` : '<p id="tax-lines-none" style="font-size:12px;">This worksheet has no lines yet. Add one with + Add Line below, or start over from a set.</p>'}
            <div class="toolbar" style="margin-top:8px;">
                <button class="btn btn-primary" data-write onclick="TaxLinesPage.showLineForm()">+ Add Line</button>
            </div>
            <h3 id="tax-lines-accounts-heading" style="margin-top:16px;">Accounts</h3>
            <div class="toolbar">
                <input type="search" id="tax-lines-filter" aria-label="Filter accounts" placeholder="Filter by number or name" oninput="TaxLinesPage.filter(this.value)" style="width:200px;">
                <button class="btn btn-primary" id="tax-lines-save" data-write onclick="TaxLinesPage.saveAccounts()" disabled>Save Account Lines</button>
                <span id="tax-lines-status" role="status" style="font-size:11px;"></span>
            </div>
            <div class="table-container"><table aria-labelledby="tax-lines-accounts-heading">
                <thead><tr><th scope="col">Account</th><th scope="col" style="width:160px;">Type</th><th scope="col" style="width:380px;">Tax line</th></tr></thead>
                <tbody>${acctRows || '<tr><td colspan="3">No income, cost of goods sold or expense accounts yet.</td></tr>'}</tbody>
            </table></div>`;
    },

    // The accounts whose picker moved since the page was drawn.
    _changed() {
        return [...document.querySelectorAll('select[data-account-id]')]
            .filter(sel => sel.value !== sel.dataset.was);
    },

    accountChanged() {
        const n = TaxLinesPage._changed().length;
        const save = $('#tax-lines-save');
        if (save) save.disabled = n === 0;
        const status = $('#tax-lines-status');
        if (status) status.textContent = n ? `${n} account${n === 1 ? '' : 's'} changed, not saved yet` : '';
    },

    filter(text) {
        const q = (text || '').trim().toLowerCase();
        document.querySelectorAll('tr[data-tax-account-row]').forEach(tr => {
            tr.hidden = !!q && !tr.dataset.taxAccountRow.includes(q);
        });
    },

    async saveAccounts() {
        const accounts = TaxLinesPage._changed().map(sel => {
            const id = Number(sel.dataset.accountId);
            if (sel.value === '__default') return { account_id: id, line: null, use_default: true };
            return { account_id: id, line: sel.value === '__none' ? null : sel.value, use_default: false };
        });
        if (!accounts.length) return;
        try {
            await API.put(`/tax/worksheets/${encodeURIComponent(TaxLinesPage._slug)}/accounts`, { accounts });
            toast(`${accounts.length} account line${accounts.length === 1 ? '' : 's'} saved`);
            App.navigate('#/tax/lines');
        } catch (err) { toast(err.message, 'error'); }
    },

    async chooseReport(value) {
        try {
            await API.put('/tax/report-worksheet', { worksheet: value || null });
            toast(value ? 'Tax Reports now draws this worksheet' : 'Tax Reports follows the entity type again');
            App.navigate('#/tax/lines');
        } catch (err) { toast(err.message, 'error'); }
    },

    showLineForm(key) {
        const sheet = TaxLinesPage._sheet;
        const ln = key ? sheet.lines.find(l => l.key === key) : { code: '', label: '', kind: 'expense' };
        if (!ln) return;
        const kinds = sheet.kinds.map(k => `<option value="${escapeHtml(k.value)}"${k.value === ln.kind ? ' selected' : ''}>${escapeHtml(k.label)}</option>`).join('');
        openModal(key ? 'Edit Tax Line' : 'Add Tax Line', `
            <form data-tax-line="${escapeHtml(key || '')}" onsubmit="TaxLinesPage.saveLine(event, this.dataset.taxLine || null)">
                <div class="form-grid">
                    <div class="form-group"><label for="tax-line-code">Line number</label>
                        <input id="tax-line-code" name="code" maxlength="10" value="${escapeHtml(ln.code)}" placeholder="e.g. 18, or leave blank"></div>
                    <div class="form-group"><label for="tax-line-label">Name *</label>
                        <input id="tax-line-label" name="label" maxlength="120" required value="${escapeHtml(ln.label)}"></div>
                    <div class="form-group"><label for="tax-line-kind">Adds to</label>
                        <select id="tax-line-kind" name="kind">${kinds}</select></div>
                </div>
                <div id="tax-line-error" role="alert" style="color:var(--danger); font-size:12px; margin-top:8px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">${key ? 'Save Line' : 'Add Line'}</button>
                </div>
            </form>`);
    },

    async saveLine(e, key) {
        e.preventDefault();
        const form = e.target;
        const data = { code: form.code.value, label: form.label.value, kind: form.kind.value };
        const ws = encodeURIComponent(TaxLinesPage._slug);
        try {
            if (key) await API.put(`/tax/worksheets/${ws}/lines/${encodeURIComponent(key)}`, data);
            else await API.post(`/tax/worksheets/${ws}/lines`, data);
            closeModal();
            toast(key ? 'Tax line saved' : 'Tax line added');
            App.navigate('#/tax/lines');
        } catch (err) {
            const box = $('#tax-line-error');
            if (box) box.textContent = err.message; else toast(err.message, 'error');
        }
    },

    async move(key, step) {
        const keys = TaxLinesPage._sheet.lines.map(l => l.key);
        const i = keys.indexOf(key);
        const j = i + step;
        if (i < 0 || j < 0 || j >= keys.length) return;
        [keys[i], keys[j]] = [keys[j], keys[i]];
        try {
            await API.put(`/tax/worksheets/${encodeURIComponent(TaxLinesPage._slug)}/order`, { keys });
            App.navigate('#/tax/lines');
        } catch (err) { toast(err.message, 'error'); }
    },

    async removeLine(key) {
        const text = TaxLinesPage._lineText(TaxLinesPage._sheet, key);
        if (!(await askConfirm(`Remove "${text}" from this worksheet? No account is on it.`, { danger: true }))) return;
        try {
            await API.del(`/tax/worksheets/${encodeURIComponent(TaxLinesPage._slug)}/lines/${encodeURIComponent(key)}`);
            toast('Tax line removed');
            App.navigate('#/tax/lines');
        } catch (err) { toast(err.message, 'error'); }
    },

    showStartOver() {
        const sheet = TaxLinesPage._sheet;
        const opts = sheet.starting_sets.map(s => `<option value="${escapeHtml(s.key)}"${s.key === sheet.starting_set ? ' selected' : ''}>${escapeHtml(s.name)}</option>`).join('');
        openModal(`Start ${sheet.form} Over`, `
            <form onsubmit="TaxLinesPage.previewStartOver(event)">
                <div class="form-group"><label for="tax-lines-start-over-set">Starting set</label>
                    <select id="tax-lines-start-over-set" name="starting_set" onchange="TaxLinesPage.startOverChanged()">${opts}</select></div>
                <p id="tax-lines-start-over-source" style="font-size:11px; color:var(--text-muted);"></p>
                <p id="tax-lines-start-over-plan" role="status" style="font-size:12px;"></p>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Preview</button>
                    <button type="button" data-destructive class="btn btn-primary" id="tax-lines-start-over-apply" hidden onclick="TaxLinesPage.applyStartOver()">Start Over</button>
                </div>
            </form>`);
        TaxLinesPage.startOverChanged();
    },

    startOverChanged() {
        const sel = $('#tax-lines-start-over-set');
        const set = TaxLinesPage._sheet.starting_sets.find(s => s.key === sel.value);
        $('#tax-lines-start-over-source').textContent = set ? set.source : '';
        $('#tax-lines-start-over-plan').textContent = '';
        $('#tax-lines-start-over-apply').hidden = true;
    },

    async _startOver(confirm) {
        return API.post(`/tax/worksheets/${encodeURIComponent(TaxLinesPage._slug)}/start-over`, {
            starting_set: $('#tax-lines-start-over-set').value, confirm,
        });
    },

    async previewStartOver(e) {
        e.preventDefault();
        try {
            const plan = await TaxLinesPage._startOver(false);
            $('#tax-lines-start-over-plan').textContent = plan.message;
            $('#tax-lines-start-over-apply').hidden = false;
        } catch (err) { $('#tax-lines-start-over-plan').textContent = err.message; }
    },

    async applyStartOver() {
        try {
            await TaxLinesPage._startOver(true);
            closeModal();
            toast('Worksheet started over');
            App.navigate('#/tax/lines');
        } catch (err) { toast(err.message, 'error'); }
    },
};
