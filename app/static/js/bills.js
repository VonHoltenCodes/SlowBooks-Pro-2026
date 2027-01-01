/**
 * Bills & Bill Payments — Accounts Payable workflow
 * Feature 1: Enter bills, pay bills
 */
const BillsPage = {
    async render() {
        // Every bill: the first page at once, the rest in the background
        // (#1647; issue #191 is why every row).
        const source = await listSource('/bills');
        const bills = source.rows;
        return renderListPage({
            title: 'Bills (Accounts Payable)',
            headerHtml: `<div class="btn-group">
                    <button class="btn btn-primary" ${App.shortcutAttrs('B', 'Enter Bill')} onclick="BillsPage.showForm()">+ Enter Bill</button>
                    <button class="btn btn-secondary" data-write onclick="ScanHelper.openReview()">Scan Receipts</button>
                    <button class="btn btn-secondary" onclick="BillsPage.showPayForm()">Pay Bills</button>
                    <button class="btn btn-secondary" onclick="BillsPage.showPrintChecks()" title="Print the checks Pay Bills wrote, in one go">Print Checks</button>
                    <button class="btn btn-secondary" data-write onclick="App.navigate('#/bill-entry')" title="A stack of bills, one after another">Quick Entry</button>
                </div>`,
            filter: {
                id: 'bill-status-filter',
                options: [['unpaid', 'Unpaid'], ['partial', 'Partial'], ['paid', 'Paid'], ['void', 'Void']],
            },
            empty: `<p>No bills entered yet.</p>
                <button class="btn btn-primary" onclick="BillsPage.showForm()" style="margin-top:10px;">+ Enter your first bill</button>`,
            columns: [
                { label: 'Bill #', key: 'bill_number' },
                { label: 'Vendor', key: 'vendor_name' },
                { label: 'Date', key: 'date' },
                { label: 'Due', key: 'due_date' },
                { label: 'Status', key: 'status' },
                { label: 'Total', cls: 'amount', key: 'total' },
                { label: 'Balance', cls: 'amount', key: 'balance_due' },
                'Actions',
            ],
            sort: { id: 'bills', column: 'date', direction: 'desc' },
            items: bills,
            source,
            row: b => `<tr class="bill-row" data-id="${Number(b.id)}" data-status="${b.status}">
                    <td><strong>${escapeHtml(b.bill_number)}</strong></td>
                    <td>${escapeHtml(b.vendor_name || '')}</td>
                    <td>${formatDate(b.date)}</td>
                    <td>${formatDate(b.due_date)}</td>
                    <td>${statusBadge(b.status)}${BillsPage.holdBadgeHtml(b)}</td>
                    <td class="amount">${formatCurrency(b.total)}</td>
                    <td class="amount">${formatCurrency(b.balance_due)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="BillsPage.view(${b.id})">View</button>
                        ${rowAction('Edit', `BillsPage.showForm(${b.id})`, { attrs: 'data-write', off: b.status === 'void' ? 'A void bill cannot be edited' : '' })}
                        ${rowAction('Void', `BillsPage.void(${b.id})`, { cls: 'btn-danger', attrs: 'data-destructive', off: BillsPage.voidOff(b) })}
                    </td>
                </tr>`,
        });
    },

    // Why a row's Void is unavailable ('' when it is not), said on the
    // grayed button (#1647)
    voidOff(b) {
        if (b.status === 'void') return 'This bill is already void';
        return b.status === 'paid' ? 'This bill is paid: void its payment first, then the bill' : '';
    },

    async view(id) {
        const [bill, accounts, payments] = await Promise.all([
            API.get(`/bills/${id}`),
            API.get('/accounts'),
            API.get(`/bill-payments?bill_id=${id}`),
        ]);
        const acctName = Object.fromEntries(accounts.map(a => [a.id, accountWords(a, null, ' ')]));
        let linesHtml = bill.lines.map(l =>
            `<tr><td>${escapeHtml(l.description || '')}</td><td>${escapeHtml(acctName[l.account_id] || '')}</td><td class="amount">${l.quantity}</td>
             <td class="amount">${formatCurrency(l.rate)}</td><td class="amount">${formatCurrency(l.amount)}</td></tr>`
        ).join('');

        openModal(`Bill ${bill.bill_number}`, `
            <div style="margin-bottom:12px;">
                <strong>Vendor:</strong> ${escapeHtml(bill.vendor_name || '')}<br>
                <strong>Date:</strong> ${formatDate(bill.date)}<br>
                <strong>Terms:</strong> ${escapeHtml(bill.terms || '')}<br>
                <strong>Due:</strong> ${formatDate(bill.due_date)}<br>
                ${PaymentTerms.viewHtml(bill)}
                <strong>Status:</strong> ${statusBadge(bill.status)}${BillsPage.holdBadgeHtml(bill)}
                ${BillsPage.isHeld(bill) ? `<div class="card note--caution" role="note" style="padding:8px 10px;margin:8px 0 0;">${BillsPage.holdSentence(bill)}</div>` : ''}
                ${BillsPage.suggestionHtml(bill)}
            </div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Description</th><th scope="col">Account</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${linesHtml}</tbody>
            </table></div>
            <div class="invoice-totals">
                <div class="total-row"><span class="label">Subtotal</span><span class="value">${formatCurrency(bill.subtotal)}</span></div>
                ${Number(bill.tax_amount) ? `<div class="total-row" title="Part of what the goods cost: it posts with the lines, not to Sales Tax Payable"><span class="label">Tax</span><span class="value">${formatCurrency(bill.tax_amount)}</span></div>` : ''}
                <div class="total-row grand-total"><span class="label">Total</span><span class="value">${formatCurrency(bill.total)}</span></div>
                <div class="total-row"><span class="label">Paid</span><span class="value">${formatCurrency(bill.amount_paid)}</span></div>
                <div class="total-row grand-total"><span class="label">Balance</span><span class="value">${formatCurrency(bill.balance_due)}</span></div>
            </div>
            ${BillsPage._paymentsHtml(bill, payments)}
            <div style="margin-top:16px; border-top:1px solid var(--gray-200); padding-top:12px;">
                <h3 style="font-size:13px; margin-bottom:8px;">Attachments</h3>
                <div id="bill-attachments-list" style="margin-bottom:8px; font-size:11px;">Loading...</div>
                <input type="file" id="bill-attach-file" aria-label="File to attach" style="font-size:11px;">
                <button class="btn btn-sm btn-secondary" onclick="BillsPage.uploadAttachment(${bill.id})" style="margin-left:4px;">Upload</button>
            </div>
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('bill', bill.id)}
            <div class="form-actions">
                ${bill.status !== 'void' ? `<button class="btn btn-primary" data-write onclick="BillsPage.showForm(${bill.id})">Edit</button>` : ''}
                ${(bill.status === 'unpaid' || bill.status === 'partial') ? `<button class="btn btn-secondary" data-write onclick="BillsPage.toggleHold(${bill.id}, ${bill.on_hold ? 'true' : 'false'})">${bill.on_hold ? 'Release hold' : 'Put on hold'}</button>` : ''}
                ${Terms.isConstruction() ? `<button class="btn btn-secondary" title="The lien waivers the vendor gave you for this bill, with the signed paper" onclick="BillsPage.lienWaivers(${Number(bill.id)})">Lien waivers</button>` : ''}
                ${bill.status !== 'void' ? `<button class="btn btn-secondary" data-write title="Keep this bill as a memorized transaction, to enter again on a schedule" onclick="MemorizedPage.memorizeBill(${bill.id})">Memorize</button>` : ''}
                <button class="btn btn-secondary" onclick="window.open('/api/bills/${bill.id}/pdf','_blank')">Save PDF</button>
                <button class="btn btn-secondary" onclick="window.open('/api/bills/${bill.id}/print-preview','_blank')">Print</button>
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        // the document's own address, so Back returns to the list and the Open group lists it (NEW-164)
        if (App.documentAddress) App.documentAddress(`#/bills/${Number(id)}`);
        BillsPage.loadAttachments(bill.id);
    },

    // The payments that paid this bill, each with its own Void — a paid
    // bill's payment could not be voided anywhere on screen (W-L19) — and,
    // for a check, Print Check: the only Print Check button sat on payments
    // RECEIVED, and went when that was put right (W-M9).
    _paymentsHtml(bill, payments) {
        if (!payments.length) return '';
        const rows = payments.map(p => {
            const applied = (p.allocations || []).filter(a => a.bill_id === bill.id)
                .reduce((sum, a) => sum + Number(a.amount), 0);
            const how = [p.method ? p.method.replace('_', ' ') : '', p.check_number ? `#${p.check_number}` : ''].filter(Boolean).join(' ');
            return `<tr${p.is_voided ? ' class="row--dim"' : ''}>
                <td>${formatDate(p.date)}</td>
                <td>${escapeHtml(how)}${p.is_voided ? ` ${statusBadge('void')}` : ''}${p.coi_override ? ` <span class="compliance-flag" style="color:var(--text-danger);font-size:11px" title="${escapeHtml(p.coi_override_note || '')}">(COI override)</span>` : ''}</td>
                <td class="amount">${formatCurrency(applied)}</td>
                <td class="actions">${BillsPage._printCheckButton(p) || `${rowAction('Print Check', '', { off: p.is_voided ? 'A void payment has no check to print' : 'This payment was not made by check', read: true })} `}${rowAction('Void', `BillsPage.voidBillPayment(${p.id}, ${bill.id})`, { cls: 'btn-danger', attrs: 'data-destructive', off: p.is_voided ? 'This payment is already void' : '' })}</td>
            </tr>`;
        }).join('');
        return `<div style="margin-top:16px;">
                <h3 style="font-size:13px; margin-bottom:8px;">Payments</h3>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Date</th><th scope="col">Paid by</th><th scope="col" class="amount">Applied</th><th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody>${rows}</tbody>
                </table></div>
            </div>`;
    },

    // One bill payment and the bills it paid, with Print Check and Void as
    // on a bill's own view. The bank register links a bill payment to
    // #/bill-payments/{id}, which said "Page not found" (explore 2.17.3).
    async viewPayment(id) {
        const p = await API.get(`/bill-payments/${id}`);
        const allocations = p.allocations || [];
        const bills = await Promise.all(allocations.map(a =>
            API.get(`/bills/${a.bill_id}`).catch(() => ({ id: a.bill_id }))));
        const billById = Object.fromEntries(bills.map(b => [b.id, b]));
        const rows = allocations.map(a => {
            const b = billById[a.bill_id] || {};
            return `<tr>
                <td>${escapeHtml(b.bill_number || '')}</td>
                <td>${formatDate(b.date)}</td>
                <td class="amount">${formatCurrency(a.amount)}</td>
                <td class="actions"><button class="btn btn-sm btn-secondary" onclick="BillsPage.view(${a.bill_id})">View Bill</button> ${rowAction('Take discount', `BillsPage.showTakeDiscount(${p.id}, ${a.bill_id})`, { attrs: 'type="button" data-write', off: BillsPage.takeDiscountOff(p, a) })}</td>
            </tr>`;
        }).join('');
        // the journal lines it settles (#1288), each opening its entry
        const entries = p.ledger_applications || [];
        const entryRows = entries.map(a => `<tr>
                <td>${formatDate(a.date)}</td>
                <td><a href="#/journal/${Number(a.transaction_id)}" style="color:var(--text-link); text-decoration:none;">${escapeHtml(a.reference || `#${Number(a.transaction_id)}`)}</a></td>
                <td>${escapeHtml(a.description || '')}</td>
                <td class="amount">${formatCurrency(a.amount)}</td>
            </tr>`).join('');
        const applied = [...allocations, ...entries].reduce((sum, a) => sum + Number(a.amount), 0);
        const ahead = Math.round((Number(p.amount) - applied) * 100) / 100;
        const how = [p.method ? p.method.replace('_', ' ') : '', p.check_number ? `#${p.check_number}` : ''].filter(Boolean).join(' ');
        const firstBill = allocations.length ? allocations[0].bill_id : null;
        openModal(`Bill Payment — ${p.vendor_name || ''}`, `
            <div style="margin-bottom:12px;">
                <strong>Vendor:</strong> ${escapeHtml(p.vendor_name || '')}<br>
                <strong>Date:</strong> ${formatDate(p.date)}<br>
                <strong>Paid by:</strong> ${escapeHtml(how)}<br>
                <strong>Amount:</strong> ${formatCurrency(p.amount)}<br>
                ${ClassPick.said(p.class_name)}
                <strong>Status:</strong> ${p.is_voided ? statusBadge('void') : 'Paid'}
                ${p.coi_override ? `<br><strong>COI override:</strong> ${escapeHtml(p.coi_override_note || 'Paid with an expired certificate of insurance')}` : ''}
                ${typeof Replace === 'undefined' ? '' : Replace.links(p, 'bill_payment', n => `#/bill-payments/${n}`)}
            </div>
            ${rows ? `<div class="table-container"><table>
                <thead><tr><th scope="col">Bill #</th><th scope="col">Date</th><th scope="col" class="amount">Applied</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody></table></div>` : ''}
            ${entryRows ? `<h4 style="margin:12px 0 8px;">Applied to Journal Entries</h4><div class="table-container"><table>
                <thead><tr><th scope="col">Date</th><th scope="col">Journal Entry</th><th scope="col">Description</th><th scope="col" class="amount">Applied</th></tr></thead>
                <tbody>${entryRows}</tbody></table></div>` : ''}
            ${(p.discounts || []).length ? `<p style="font-size:12px; margin:8px 0;"><strong>Discounts taken:</strong> ${p.discounts.map(d =>
                `${formatCurrency(d.amount)} on bill ${escapeHtml(d.bill_number || String(d.bill_id))} (vendor credit ${escapeHtml(d.credit_number)}${d.override ? ', against the terms' : ''})`).join('; ')}</p>` : ''}
            ${p.discount_override_note ? `<div class="terms-note" style="margin:8px 0; padding:6px 10px; border-radius:4px; background:#fff4d6; color:#7a5500;">${escapeHtml(p.discount_override_note)}</div>` : ''}
            ${BillsPage._numberHtml(p)}
            ${BillsPage._checkMemoHtml(p)}
            ${!p.is_voided && ahead > 0 ? `<p style="font-size:11px; color:var(--text-muted);">${formatCurrency(ahead)} paid ahead, not applied to a bill.</p>` : ''}
            ${typeof RecordAttachments === 'undefined' ? '' : RecordAttachments.html('bill_payment', p.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('bill_payment', p.id)}
            <div class="form-actions">
                ${p.is_voided ? '' : `${BillsPage._printCheckButton(p, true)}<button data-destructive type="button" class="btn btn-danger" onclick="BillsPage.voidBillPayment(${p.id}, ${firstBill})">Void</button>`}
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        if (typeof RecordAttachments !== 'undefined') RecordAttachments.load($('#modal-body'));
    },

    // The payment's check number or reference, changed in place: "EFT" on a
    // payment made online, or the number of the check written. Nothing
    // posted changes, so Save keeps the payment (no void and replace).
    _numberHtml(p) {
        if (p.is_voided) return '';
        const locked = typeof App !== 'undefined' && App.isLocked && App.isLocked();
        return `<div class="form-group" style="margin-bottom:12px;">
                <label for="bill-payment-number">Check no. / reference</label>
                <div style="display:flex; gap:6px; align-items:center;">
                    <input id="bill-payment-number" maxlength="50" value="${escapeHtml(p.check_number || '')}" style="width:12em;" ${locked ? 'disabled' : ''}>
                    ${locked ? '' : `<button type="button" class="btn btn-sm btn-secondary" data-write onclick="BillsPage.saveNumber(${p.id})">Save</button>`}
                </div>
            </div>`;
    },

    async saveNumber(id) {
        const field = document.getElementById('bill-payment-number');
        if (!field) return;
        try {
            const saved = await CheckNumberWarn.send(
                q => API.put(`/bill-payments/${id}/number`, { check_number: field.value }, q ? { query: q } : undefined), field);
            if (!saved) return;
            toast(saved.check_number ? `Saved: ${saved.check_number}` : 'Number cleared');
            BillsPage.viewPayment(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The check's memo line, editable before the check prints (#602): it
    // starts as Settings, Check Printing, Check memo chooses (#800), the
    // bills' invoice numbers, one bill's memo or nothing. Only a payment
    // that prints a check shows it.
    _checkMemoHtml(p) {
        const byCheck = !p.method || p.method === 'check' || !!p.check_number;
        if (p.is_voided || !byCheck) return '';
        return `<div class="form-group" style="margin-bottom:12px;">
                <label for="bill-payment-memo">Check memo</label>
                <input id="bill-payment-memo" value="${escapeHtml(p.notes || '')}" ${typeof App !== 'undefined' && App.isLocked && App.isLocked() ? 'disabled' : ''}>
            </div>`;
    },

    // Save the memo as typed, then open the check with it on the memo line.
    async printPaymentCheck(id, url) {
        const memo = document.getElementById('bill-payment-memo');
        const tab = window.open('', '_blank');
        try {
            if (memo) await API.put(`/bill-payments/${id}/memo`, { notes: memo.value });
            if (tab) tab.location = url; else window.open(url, '_blank');
        } catch (err) {
            if (tab) tab.close();
            toast(err.message, 'error');
        }
    },

    // Take discount on a payment's bill (#1647: in its place on every row,
    // unavailable where the row rules it out, saying why)
    takeDiscountOff(p, a) {
        if (p.is_voided) return 'This payment is void';
        if ((p.discounts || []).some(d => d.bill_id === a.bill_id)) return 'A discount is already taken on this bill';
        if (a.can_take_discount === false) return 'No discount can be taken on this bill from this payment';
        return '';
    },

    // A payment by check (or one that carries a check number) prints its
    // check; ACH, cash and card payments have none to print.
    // `withMemo`: the payment's own view, which saves its memo field first.
    _printCheckButton(p, withMemo = false) {
        const byCheck = !p.method || p.method === 'check' || !!p.check_number;
        if (p.is_voided || !byCheck) return '';
        const url = `/api/checks/print?bill_payment_id=${p.id}`;
        // a sign-in that cannot save the memo prints the check as it stands
        // (the read-only role: the memo field is locked for it below)
        const saves = withMemo && !(typeof App !== 'undefined' && App.isLocked && App.isLocked());
        const open = saves ? `BillsPage.printPaymentCheck(${p.id}, '${url}')` : `window.open('${url}','_blank')`;
        return `<button class="btn btn-sm btn-secondary" onclick="${open}">Print Check</button> `;
    },

    // ==== Print Checks: the checks Pay Bills wrote, in one go (#603) ====

    // The numbers the checked rows take: the starting number for the first,
    // each next one a step up; an unchecked row has none. Digits only, as a
    // check number is; anything else leaves every row blank to be typed.
    _batchNumbers(start, checked) {
        const first = /^\d+$/.test(String(start || '').trim()) ? parseInt(start, 10) : null;
        let n = first;
        return checked.map(on => {
            if (!on || n === null) return '';
            return String(n++);
        });
    },

    // `ticked` is the set of payment ids ticked to start with: the checks
    // Pay Bills just wrote when the list opens after it, none when it is
    // opened on its own. Every waiting check is listed either way; a
    // company that paid by check for years without typing numbers is not
    // handed all of them ticked, to renumber in one click.
    _printChecksHtml(accounts, accountId, list, ticked = null) {
        const opts = accounts.map(a =>
            `<option value="${a.id}"${a.id == accountId ? ' selected' : ''}>${escapeHtml(a.name)}</option>`).join('');
        const on = c => !!ticked && ticked.has(c.bill_payment_id);
        const rows = list.checks.map(c => `
            <tr class="batch-check-row" data-id="${c.bill_payment_id}">
                <td><input type="checkbox" class="batch-check"${on(c) ? ' checked' : ''} aria-label="Print the check to ${escapeHtml(c.payee)}" onchange="BillsPage.renumberChecks()"></td>
                <td><input class="batch-number" inputmode="numeric" style="width:90px;" aria-label="Check number for ${escapeHtml(c.payee)}"></td>
                <td>${escapeHtml(c.payee)}</td>
                <td>${formatDate(c.date)}</td>
                <td class="amount">${formatCurrency(c.amount)}</td>
                <td>${escapeHtml(c.memo || '')}</td>
            </tr>`).join('');
        const body = list.checks.length
            ? `<div class="table-container"><table>
                    <thead><tr><th scope="col" style="width:30px;"><input type="checkbox" id="batch-select-all"${list.checks.every(on) ? ' checked' : ''} aria-label="Select all" title="Select all" onchange="BillsPage.toggleAllChecks()"></th><th scope="col">Check #</th><th scope="col">Pay to</th>
                    <th scope="col">Date</th><th scope="col" class="amount">Amount</th><th scope="col">Memo</th></tr></thead>
                    <tbody>${rows}</tbody></table></div>`
            : '<p style="color:var(--text-muted);">No checks are waiting to be printed on this account. Pay Bills by check with Check # left blank to queue them here.</p>';
        return `
            <div class="form-grid">
                <div class="form-group"><label for="batch-account">Bank account</label>
                    <select id="batch-account" onchange="BillsPage.showPrintChecks(this.value)">${opts}</select></div>
                <div class="form-group"><label for="batch-start">Starting check #</label>
                    <input id="batch-start" inputmode="numeric" value="${escapeHtml(list.next_check_number)}" oninput="BillsPage.renumberChecks()"></div>
            </div>
            ${body}
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
                ${list.checks.length ? '<button type="button" id="batch-print" class="btn btn-primary" onclick="BillsPage.printSelectedChecks()">Print Checks</button>' : ''}
            </div>`;
    },

    // Opens the list for a bank account (the first when none is named),
    // with the payments in `tickIds` ticked (Pay Bills passes the ones it
    // just wrote) and the rest left for the person to tick.
    async showPrintChecks(accountId = null, tickIds = null) {
        try {
            const accounts = await API.get('/accounts?bank=1&active_only=true');
            const banks = accounts.filter(a => a.bank_kind === 'bank');
            const id = accountId || (banks[0] && banks[0].id);
            if (!id) { toast('There is no bank account to print checks on', 'error'); return; }
            const list = await API.get(`/checks/unprinted?bank_account_id=${id}`);
            const ticked = new Set((tickIds || []).map(x => parseInt(x)));
            openModal('Print Checks', BillsPage._printChecksHtml(banks, id, list, ticked));
            BillsPage.renumberChecks();
        } catch (err) { toast(err.message, 'error'); }
    },

    // The Select all box ticks or clears every row; the numbers follow.
    toggleAllChecks() {
        const all = document.getElementById('batch-select-all');
        document.querySelectorAll('.batch-check').forEach(cb => { cb.checked = !!all && all.checked; });
        BillsPage.renumberChecks();
    },

    // Fills the numbers of the checked rows from the starting number.
    renumberChecks() {
        const rows = [...document.querySelectorAll('.batch-check-row')];
        const checked = rows.map(r => r.querySelector('.batch-check').checked);
        const numbers = BillsPage._batchNumbers(document.getElementById('batch-start').value, checked);
        rows.forEach((r, i) => { r.querySelector('.batch-number').value = numbers[i]; });
        const all = document.getElementById('batch-select-all');
        if (all) all.checked = rows.length > 0 && checked.every(Boolean);
    },

    // Prints the checked rows as one PDF, in the order listed, each with the
    // number in its box (adjust any before printing); the server numbers
    // them, so they leave the list. A number the account already has (#481)
    // asks the same keep-or-edit question a single check does.
    async printSelectedChecks() {
        const checks = [...document.querySelectorAll('.batch-check-row')]
            .filter(r => r.querySelector('.batch-check').checked)
            .map(r => ({ bill_payment_id: parseInt(r.dataset.id), check_number: r.querySelector('.batch-number').value.trim() }));
        if (!checks.length) { toast('Check the checks to print', 'error'); return; }
        if (checks.some(c => !/^\d+$/.test(c.check_number))) { toast('Every check to print needs a number (digits only)', 'error'); return; }
        const button = document.getElementById('batch-print');
        if (button) button.disabled = true;
        const accountId = parseInt(document.getElementById('batch-account').value);
        const send = async (q) => {
            // two plain literals so the wiring audit reads the method
            const res = await API.fetch(q ? '/api/checks/print-batch?allow_duplicate_check_number=true' : '/api/checks/print-batch', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-Slowbooks-Desktop': '1' },
                body: JSON.stringify({ bank_account_id: accountId, checks }),
            });
            if (!res.ok) {
                let body = null;
                try { body = await res.json(); } catch (e) { body = null; }
                const detail = body && typeof body === 'object' ? body.detail : undefined;
                const blank = detail === undefined || detail === null || detail === '';
                const err = new Error(blank ? `Could not print the checks (HTTP ${res.status})` : API.errorMessage(detail, 'Could not print the checks'));
                err.status = res.status;
                err.detail = detail;
                throw err;
            }
            return res.blob();
        };
        try {
            const blob = await CheckNumberWarn.send(send);
            if (!blob) { if (button) button.disabled = false; return; }
            const desktop = window.SlowbooksDesktop;
            if (!(desktop && await desktop.saveFile(blob, 'Checks.pdf'))) {
                const url = URL.createObjectURL(blob);
                window.open(url, '_blank');
                setTimeout(() => URL.revokeObjectURL(url), 60000);
            }
            toast(checks.length === 1 ? 'Check printed' : `${checks.length} checks printed`);
            // the printed checks have their numbers and are off the list
            await BillsPage.showPrintChecks(accountId);
        } catch (err) {
            toast(err.message, 'error');
            if (button) button.disabled = false;
        }
    },

    _items: [],
    _vendors: [],
    _accounts: [],
    _defaultExpenseAccountId: null,
    lineCount: 0,

    // Under Terms: the due date the terms give the bill, the discount they
    // offer, or the sentence saying they aren't understood (#664), from the
    // server's one parser. The Due Date box takes that date too while the
    // person has not set their own (#1496); `opening` when the form has just
    // been drawn, so an Edit's stored date that its terms don't give stays.
    async termsHint(opening = false) {
        const form = $('#bill-form');
        const hint = $('#bill-terms-hint');
        if (!form || !hint) return;
        BillsPage._termsDates = await PaymentTerms.followDue(form.querySelector('[name="due_date"]'),
            form.date.value, form.terms.value, 'bill', BillsPage._formBillId, opening);
        BillsPage.drawTermsHint();
    },
    _termsDates: null,
    // The line under Terms from what the terms gave: "Due <date>" while the
    // Due Date box follows them; once the box is set by hand (its own line
    // says so, beside "Use terms date") the bill is due on the box's date,
    // so the line says what the terms give instead of a second due date.
    drawTermsHint() {
        const form = $('#bill-form');
        const hint = $('#bill-terms-hint');
        if (!form || !hint) return;
        const d = BillsPage._termsDates;
        if (!d) { hint.innerHTML = ''; return; }
        const box = form.querySelector('[name="due_date"]');
        const lead = box && box.dataset.byHand ? 'Terms give' : 'Due';
        const extra = PaymentTerms.hintHtml(d);
        hint.innerHTML = `${lead} ${escapeHtml(formatDate(d.due_date))}${extra ? ` &middot; ${extra}` : ''}`;
    },

    // A vendor brings its terms (Enter Bill always said Net 30, so a Net 15
    // supplier's bill fell due two weeks late — F11) and its default
    // expense account, which fills every line not already pointed somewhere.
    vendorSelected(vendorId) {
        BillsPage.showVendorSummary(vendorId);
        if (!vendorId || vendorId === VendorQuickAdd.NEW) return;
        const vendor = BillsPage._vendors.find(v => v.id == vendorId);
        BillsPage._defaultExpenseAccountId = (vendor && vendor.default_expense_account_id) || null;
        // the open form's Terms box: Enter Bill's, or a memorized bill's (#605)
        const terms = document.querySelector('#modal-body form [name="terms"]');
        if (vendor && vendor.terms && terms) {
            PaymentTerms.choose(terms, vendor.terms);
            BillsPage.termsHint();
        }
        if (BillsPage._defaultExpenseAccountId) {
            $$('#bill-lines .line-account').forEach(sel => {
                if (!sel.disabled && !sel.value) sel.value = BillsPage._defaultExpenseAccountId;
            });
        }
    },

    // The panel beside the form (#601): what the vendor is owed, its last
    // bills and payments, and its notes. Loaded in the background, so the
    // form is never held up; a late answer for a vendor no longer picked is
    // dropped, and a failure just leaves the panel empty.
    async showVendorSummary(vendorId) {
        const box = document.getElementById('bill-vendor-summary');
        if (!box) return;
        const id = vendorId && vendorId !== VendorQuickAdd.NEW ? vendorId : null;
        BillsPage._summaryFor = id;
        box.hidden = true;
        box.innerHTML = '';
        BillsPage.fitSummary();
        if (!id) return;
        let s;
        try { s = await API.get(`/vendors/${id}/summary`); } catch (e) { return; }
        if (BillsPage._summaryFor !== id || !box.isConnected) return;
        const rows = (list, cells) => list.length
            ? `<table class="bill-vendor-summary__table">${list.map(r => `<tr>${cells(r)}</tr>`).join('')}</table>`
            : '<p class="bill-vendor-summary__none">None yet.</p>';
        box.innerHTML = `
            <h3>${escapeHtml(s.name)}</h3>
            <p class="bill-vendor-summary__owed">Owed: <strong>${formatCurrency(s.balance)}</strong>${s.is_1099_vendor ? ' <span class="badge">1099</span>' : ''}</p>
            <h4>Recent bills</h4>
            ${rows(s.bills, b => `<td>${escapeHtml(b.date)}</td><td>${escapeHtml(b.bill_number || '')}</td><td class="amount">${formatCurrency(b.total)}</td><td>${escapeHtml(b.status || '')}${Number(b.balance_due) > 0 && b.status !== 'draft' ? ` (${formatCurrency(b.balance_due)} open)` : ''}</td>`)}
            <h4>Recent payments</h4>
            ${rows(s.payments, p => `<td>${escapeHtml(p.date)}</td><td class="amount">${formatCurrency(p.amount)}</td><td>${escapeHtml([p.method, p.check_number ? '#' + p.check_number : ''].filter(Boolean).join(' '))}</td>`)}
            ${s.notes ? `<h4>Notes</h4><p class="bill-vendor-summary__notes">${escapeHtml(s.notes)}</p>` : ''}
            <p><a href="#/vendors/${s.vendor_id}">Open ${escapeHtml(s.name)}'s page</a></p>`;
        box.hidden = false;
        BillsPage.fitSummary();
    },
    _summaryFor: null,

    // The summary beside the form, or below it where the line table would
    // not fit beside it (#1452). Measured with the summary beside the form:
    // a line table that scrolls sideways there puts the summary below, and
    // the lines take the dialog's width. Run when the summary is shown or
    // hidden and when the window is resized (app.js).
    fitSummary() {
        const wrap = document.querySelector('#modal-body .bill-with-summary');
        if (!wrap) return;
        const box = wrap.querySelector('.bill-vendor-summary');
        wrap.classList.remove('bill-with-summary--stacked');
        if (!box || box.hidden) return;
        const lines = wrap.querySelector('.bill-lines-table');
        const scroller = lines && lines.closest('.table-container');
        if (scroller && scroller.scrollWidth > scroller.clientWidth + 1) {
            wrap.classList.add('bill-with-summary--stacked');
        }
    },

    // Enter Bill, or with an id the same form filled from the bill, to
    // edit it (#225): a posted bill can be changed the way an invoice can,
    // and the save re-posts its journal. For a new bill, the vendor's own
    // page sets `_startVendor` just before opening the form (#223, NEW-21);
    // read once and cleared.
    _startVendor: null,
    // The date a new bill starts on: Save & New sets it to the date just
    // used (#1316), and the form takes it once; otherwise today.
    _startDate: null,
    async showForm(id = null) {
        const startVendor = id ? null : BillsPage._startVendor;
        BillsPage._startVendor = null;
        const startDate = id ? null : BillsPage._startDate;
        BillsPage._startDate = null;
        const [vendors, items, accounts, bill] = await Promise.all([
            API.get('/vendors?active_only=true'),
            API.get('/items?active_only=true'),
            API.get('/accounts'),
            id ? API.get(`/bills/${id}`) : Promise.resolve(null),
        ]);
        if (bill && bill.status === 'void') { toast('A voided bill cannot be edited', 'error'); return; }
        // the version the form was opened with: a save after someone else changed it is refused (#1949)
        BillsPage._openedVersion = (bill && bill.version) || null;
        // A bill the QuickBooks Online A/P carry-over made has no posting of
        // its own, so its lines and amount stay as they came (#713); its edit
        // form shows them locked and says why (#1458).
        const carried = !!(bill && bill.carried_over);
        // the bill's own vendor stays listed even if it has since gone inactive
        if (bill && !vendors.some(v => v.id === bill.vendor_id)) {
            vendors.push({ id: bill.vendor_id, name: bill.vendor_name || `Vendor #${bill.vendor_id}` });
        }
        if (bill) await ItemQuickAdd.hold(items, bill.lines);  // an item made inactive since stays on its line
        BillsPage._items = items;
        BillsPage._accounts = PurchaseAccounts.withBalanceSheet(accounts, ...(bill ? bill.lines.map(l => l.account_id) : []));  // the balance-sheet accounts too (#766)
        BillsPage._defaultExpenseAccountId = null;
        // A bill's tax rate (set through the API, #250) is kept by the save,
        // so the form shows its tax and a total that is the bill's (2.22.1
        // gate, NEW-47: a $35.42 bill opened as $33.72).
        BillsPage._taxRate = bill ? Number(bill.tax_rate) || 0 : 0;
        BillsPage.lineCount = 1;
        const classGroup = await classFormGroupHtml(bill ? bill.class_id : undefined);
        const jobGroup = await jobFormGroupHtml(bill ? bill.job_id : null);
        await CostCodes.load();
        await CostTypes.load();
        await Nonprofit.loadFunds();
        await BillsPage.loadEquipment(bill);

        BillsPage._vendors = vendors;
        // the bill being edited, whose own terms answer by its own rule
        BillsPage._formBillId = bill ? bill.id : null;
        BillsPage._termsDates = null;
        const terms = bill && bill.terms ? bill.terms : 'Net 30';
        await PaymentTerms.load();
        PendingFiles.reset();  // files attached before the first save (#796)

        openModal(bill ? `Edit Bill ${bill.bill_number}` : 'Enter Bill', `
            <div class="bill-with-summary"><div class="bill-with-summary__form">
            <form id="bill-form" aria-labelledby="modal-title" data-skip-to="#bill-lines" data-skip-text="Skip to the line items" onsubmit="BillsPage.save(event, ${bill ? bill.id : 'null'})" data-amount-form>
                ${bill ? '' : ScanHelper.scanRowHtml()}
                <div class="form-grid">
                    <div class="form-group"><label>Vendor *</label>
                        ${VendorQuickAdd.html(vendors, { id: 'bill-vendor', onchange: 'BillsPage.vendorSelected(this.value)' })}</div>
                    <div class="form-group"><label>Bill Number</label>
                        <input name="bill_number" placeholder="from the receipt, or left blank" value="${bill ? escapeHtml(bill.bill_number || '') : ''}"></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${bill ? bill.date : (startDate || todayISO())}" onchange="BillsPage.termsHint()"></div>
                    <div class="form-group"><label>Terms</label>
                        <select name="terms" title="The vendor's terms; the due date follows from them" onchange="BillsPage.termsHint()">
                            ${PaymentTerms.optionsHtml(terms, null, !bill || bill.payment_term_id != null)}
                        </select>
                        <div class="hint" id="bill-terms-hint"></div></div>
                    ${PaymentTerms.dueHtml('bill-due-date', bill ? bill.due_date : '', 'BillsPage.termsHint()')}
                    ${classGroup}${jobGroup}
                    ${currencyFormGroupsHtml(bill ? bill.currency : undefined, bill ? bill.exchange_rate : undefined)}
                </div>
                <h3 style="margin:12px 0 8px;font-size:14px;">Line Items</h3>
                ${carried ? `<div class="hint" role="status" style="margin:0 0 8px;">This bill was carried over from QuickBooks Online as an open balance, so its lines and amount stay as they came. Void it and enter the bill again, or enter a vendor credit for the difference.</div>` : ''}
                <div class="table-container table-container--scroll"><table class="line-items-table bill-lines-table">
                    <thead><tr><th scope="col">Item</th><th scope="col" title="Where the line is recorded">Account</th><th scope="col">Description</th>${CostCodes.headHtml()}${CostTypes.headHtml()}${BillsPage.equipmentHeadHtml()}${BillsPage.useTaxHeadHtml()}${Nonprofit.headHtml()}<th scope="col" class="col-billable" title="${Terms.text("Billable to the job's customer")}">Bill?</th><th scope="col" class="col-qty">Qty</th><th scope="col" class="col-rate">Rate</th><th scope="col" class="col-amount">Amount</th></tr></thead>
                    <tbody id="bill-lines"${carried ? ' data-carried="1"' : ''}>${bill ? '' : BillsPage.lineHtml(0)}</tbody>
                </table></div>
                ${carried ? '' : '<button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="BillsPage.addLine()">+ Add Line</button>'}
                <div class="invoice-totals">
                    ${BillsPage._taxRate ? `<div class="total-row"><span class="label">Subtotal</span><span class="value" id="bill-subtotal">$0.00</span></div>
                    <div class="total-row" title="Part of what the goods cost: it posts with the lines, not to Sales Tax Payable"><span class="label">Tax (${Number((BillsPage._taxRate * 100).toFixed(4))}%)</span><span class="value" id="bill-tax">$0.00</span></div>` : ''}
                    <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="bill-total">$0.00</span></div>
                </div>
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes">${bill ? escapeHtml(bill.notes || '') : ''}</textarea></div>
                ${bill ? '' : PendingFiles.stripHtml()}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="ScanHelper.discard(); closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Bill</button>
                    ${bill || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html('bill')}
                </div>
            </form></div>
            <aside id="bill-vendor-summary" class="bill-vendor-summary" aria-label="Vendor summary" aria-live="polite" hidden></aside></div>`, { wide: true, onClose: () => PendingFiles.discard() });
        BillsPage._summaryFor = null;
        !carried && typeof LineOrder !== 'undefined' && LineOrder.attach('#bill-lines', { add: () => BillsPage.addLine(), changed: () => BillsPage.recalc(), remove: true });
        // a date typed in the Due Date box changes what the line under Terms says
        const dueBox = document.getElementById('bill-due-date');
        if (dueBox && typeof dueBox.addEventListener === 'function') dueBox.addEventListener('input', () => BillsPage.drawTermsHint());
        BillsPage.termsHint(true);
        if (bill) {
            const vendorSel = document.getElementById('bill-vendor');
            if (vendorSel) vendorSel.value = bill.vendor_id;
            BillsPage.showVendorSummary(bill.vendor_id);
            BillsPage.lineCount = 0;
            bill.lines.forEach(l => BillsPage.addLine(l));
            BillsPage.recalc();
            if (carried) BillsPage.lockLines();
        } else {
            ScanHelper.wire(BillsPage._applyScan, BillsPage._applyScanField, BillsPage._scanFieldTarget);
            if (startVendor) {
                const sel = document.getElementById('bill-vendor');
                if (sel) { sel.value = String(startVendor); BillsPage.vendorSelected(startVendor); }
            }
        }
    },

    // One line of Enter Bill. The Account cell says where the line is
    // recorded — the item's expense account or the vendor's default fill it
    // in; with neither, it waits to be chosen (a line with no account used
    // to land on 6000, Advertising & Marketing — W-H5, F8).
    // With `line`, a stored line drawn as the bill has it (an edit, #225):
    // its item, account, words, cost code, fund, quantity and rate; a stock
    // item's account is Inventory and not a choice, as when it's picked.
    // Qty and Rate start blank: a line is an amount alone until one of them
    // is typed (#391). A stored line of quantity 1 whose rate is its amount
    // is drawn that way too; saving it again stores the same numbers.
    lineHtml(idx, line = null) {
        const l = line || {};
        const item = l.item_id ? BillsPage._items.find(i => i.id == l.item_id) : null;
        const stock = !!(item && item.track_inventory);
        // A stored 1 x amount line is drawn as an amount alone, Qty and Rate
        // blank — but not a stock item: it is received as that quantity 1, so
        // the 1 is shown rather than hidden by a blank Qty box (reviewer, #401).
        const amountOnly = !!line && !stock && Number(l.quantity) === 1 && Number(l.rate) === Number(l.amount);
        const qty = line && !amountOnly ? Number(l.quantity) : '';
        const rate = line && !amountOnly ? Number(l.rate) : '';
        const amount = line ? Number(l.amount).toFixed(2) : '';
        const acctOpts = PurchaseAccounts.options(BillsPage._accounts, stock ? null : (l.account_id || BillsPage._defaultExpenseAccountId));
        // The Account picker takes its cell's width (the type-ahead box keeps
        // a select's own width: style.css's 200px least width and the room
        // the table gives it), not the width of its longest account name as
        // the browser measures it, which made the column 313px wide, wider on
        // a Mac's fonts, and the lines too wide for the dialog beside the
        // vendor summary (#1452).
        return `<tr data-billline="${idx}" data-line-id="${l.id || ''}" data-po-line="${l.purchase_order_line_id || ''}">
                <td><select class="line-item" onchange="BillsPage.itemSelected(this)">${ItemQuickAdd.options(BillsPage._items, l.item_id)}</select></td>
                <td>${AccountQuickAdd.picker(`<select class="line-account" style="width:100%;"${stock ? ' disabled title="Stock items are recorded in Inventory"' : ''}><option value="">Choose...</option>${acctOpts}</select>`, 'bill', { disabled: stock })}</td>
                <td><input class="line-desc" value="${escapeHtml(l.description || '')}"></td>
                ${CostCodes.cellHtml('line-cost-code', l.cost_code_id)}${CostTypes.cellHtml('line-cost-type', l.cost_type)}${BillsPage.equipmentCellHtml(l)}${BillsPage.useTaxCellHtml(l)}${Nonprofit.cellHtml('line-function', l.function, l.class_id)}
                <td style="text-align:center;"><input type="checkbox" class="line-billable" title="Billable"${l.is_billable ? ' checked' : ''}></td>
                <td><input class="line-qty" type="number" step="0.0001" value="${qty}" oninput="BillsPage.qtyChanged(this)"></td>
                <td><input class="line-rate money" type="number" step="0.0001" value="${rate}" oninput="BillsPage.recalc()"></td>
                <td class="col-amount line-amount"><input class="line-amt money" type="number" step="any" value="${amount}" title="The line's amount; type a quantity and rate instead to price it" oninput="BillsPage.recalc()" onchange="BillsPage.amtChanged(this)"></td>
            </tr>`;
    },

    // The Equipment column (construction, #1568): the piece of equipment a
    // line's cost is for (a repair, fuel, a rental), which the Equipment
    // Earnings and Cost report adds up as the unit's cost. Drawn while the
    // company is in construction mode and has a unit, or a line of the bill
    // already names one; an inactive unit is offered only to the line that
    // has it. With no column the lines send no equipment_id, and the server
    // keeps each stored line's unit.
    _equipment: [],
    _equipmentShown: false,
    async loadEquipment(bill) {
        BillsPage._equipment = [];
        const coded = !!(bill && (bill.lines || []).some(l => l.equipment_id));
        if (Terms.isConstruction() || coded) {
            try { BillsPage._equipment = await API.get('/equipment?include_inactive=true'); } catch (e) { BillsPage._equipment = []; }
        }
        BillsPage._equipmentShown = coded || (Terms.isConstruction() && BillsPage._equipment.some(q => q.is_active));
    },
    equipmentHeadHtml() {
        return BillsPage._equipmentShown ? `<th scope="col" class="col-equipment" title="The piece of equipment this cost is for: it counts as the unit's cost on the Equipment Earnings and Cost report">Equipment</th>` : '';
    },
    equipmentCellHtml(l) {
        if (!BillsPage._equipmentShown) return '';
        const cur = l.equipment_id ? String(l.equipment_id) : '';
        const opts = BillsPage._equipment
            .filter(q => q.is_active || String(q.id) === cur)
            .map(q => `<option value="${q.id}"${String(q.id) === cur ? ' selected' : ''}>${escapeHtml([q.code, q.name].filter(Boolean).join(' '))}</option>`).join('');
        return `<td><select class="line-equipment" aria-label="Equipment" style="min-width:120px;"><option value="">—</option>${opts}</select></td>`;
    },
    // undefined with no column: the key is left out and the line keeps its unit
    equipmentFromRow(row) {
        const sel = row.querySelector('.line-equipment');
        if (!sel) return undefined;
        return sel.value ? parseInt(sel.value, 10) : null;
    },

    // The Use tax box (construction, beside Cost Type). Unticked, the line
    // follows its job's rule: a material line on a "contractor pays" job, on
    // a bill with no sales tax, accrues use tax by itself. Ticked, it accrues
    // on this line anyway. A line the API set to never accrue keeps that.
    useTaxHeadHtml() {
        return CostTypes.any() ? `<th scope="col" class="col-usetax" title="Accrue use tax on this line even when its job's rule would not">Use tax</th>` : '';
    },
    useTaxCellHtml(l) {
        if (!CostTypes.any()) return '';
        return `<td style="text-align:center;"><input type="checkbox" class="line-usetax" data-stored="${l.use_tax === false ? 'false' : ''}" title="Accrue use tax on this line"${l.use_tax === true ? ' checked' : ''}></td>`;
    },
    useTaxFromRow(row) {
        const box = row.querySelector('.line-usetax');
        if (!box) return null;
        if (box.checked) return true;
        return box.dataset.stored === 'false' ? false : null;
    },

    // Picking an item fills what it costs and where it is recorded; a stock
    // item is recorded in Inventory, so its account is not a choice.
    itemSelected(select) {
        if (ItemQuickAdd.selected(select, BillsPage._items, () => BillsPage.itemSelected(select), 'purchase')) return;
        const row = select.closest('tr');
        const item = BillsPage._items.find(i => i.id == select.value);
        const acct = row.querySelector('.line-account');
        if (acct) {
            acct.disabled = !!(item && item.track_inventory);
            acct.title = acct.disabled ? 'Stock items are recorded in Inventory' : '';
            // a stock line's account is not a choice, so nothing to add either
            const add = row.querySelector('.aqa-add');
            if (add) add.disabled = acct.disabled;
            if (acct.disabled && acct._aqaPanel) AccountQuickAdd.cancel(acct._aqaPanel);
            if (acct.disabled) acct.value = '';
            else if (item && item.expense_account_id) acct.value = item.expense_account_id;
            else if (!acct.value && BillsPage._defaultExpenseAccountId) acct.value = BillsPage._defaultExpenseAccountId;
        }
        if (item) {
            row.querySelector('.line-desc').value = item.description || item.name;
            // an item with no cost or price leaves the line an amount alone
            const price = PurchaseLines.price(item);
            row.querySelector('.line-rate').value = Number(price) ? price : '';
            // A stock item is received as a quantity, so show the 1 it starts
            // at rather than a blank box that is still received as 1 (#401
            // review). An amount typed next prices it at 1 x amount.
            if (item.track_inventory) {
                const qtyBox = row.querySelector('.line-qty');
                if (qtyBox && qtyBox.value === '') qtyBox.value = 1;
            }
        }
        BillsPage.recalc();
    },

    // Where each canvas field lands — the canvas outlines these inputs in
    // the field's color so the form doubles as the legend. Mirrors
    // _applyScanField below.
    _scanFieldTarget(fieldKey) {
        const form = document.querySelector('#modal-body form');
        if (!form) return null;
        const row = document.querySelector('#bill-lines tr');
        if (fieldKey === 'date') return form.querySelector('[name="date"]');
        if (fieldKey === 'merchant') {
            return VendorQuickAdd.nameInput('bill-vendor') || (row && row.querySelector('.line-desc'));
        }
        if (fieldKey === 'total' || fieldKey === 'subtotal') return row && row.querySelector('.line-rate');
        if (fieldKey === 'tax') return form.querySelector('[name="notes"]');
        if (fieldKey === 'reference') return form.querySelector('[name="bill_number"]');
        return null;
    },

    // Box-to-fix canvas: apply one re-read field into the bill form.
    _applyScanField(fieldKey, value) {
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        const row = document.querySelector('#bill-lines tr');
        if (fieldKey === 'date') {
            form.querySelector('[name="date"]').value = value;
            // set here, not typed: the due date follows it (#1496)
            BillsPage.termsHint();
        } else if (fieldKey === 'merchant') {
            const match = VendorQuickAdd.prefill('bill-vendor', value, BillsPage._vendors);
            if (match) BillsPage.vendorSelected(match.id);
            const desc = row && row.querySelector('.line-desc');
            if (desc) desc.value = value;
        } else if (fieldKey === 'total' || fieldKey === 'subtotal') {
            const rate = row && row.querySelector('.line-rate');
            if (rate) rate.value = parseFloat(value).toFixed(2);
        } else if (fieldKey === 'reference') {
            const num = form.querySelector('[name="bill_number"]');
            if (num) num.value = value;
        } else if (fieldKey === 'tax') {
            const notes = form.querySelector('[name="notes"]');
            if (notes) {
                // Replace an earlier "Tax detected" line rather than stacking
                // one per re-read.
                const kept = notes.value.split('\n').filter(l => !/^Tax detected:/.test(l)).join('\n').replace(/\s*$/, '');
                notes.value = (kept ? kept + '\n' : '') + `Tax detected: $${value}`;
            }
        }
        BillsPage.recalc();
    },

    _applyScan(result) {
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        if (result.date) {
            form.querySelector('[name="date"]').value = result.date;
            BillsPage.termsHint();  // the due date follows it (#1496)
        }
        // The vendor's invoice number; left blank, the server generates one.
        const num = form.querySelector('[name="bill_number"]');
        if (result.reference && num && !num.value) num.value = result.reference;

        const merchant = result.merchant && result.merchant.value;
        if (merchant) {
            const match = VendorQuickAdd.prefill('bill-vendor', merchant, BillsPage._vendors);
            if (match) {
                BillsPage.vendorSelected(match.id);
            } else {
                const statusEl = $('#scan-status');
                if (statusEl) {
                    statusEl.textContent = `Detected: ${merchant} — new vendor; it's added when you save (or pick one from the list).`;
                }
            }
        }

        const total = parseFloat(result.total || '0');
        if (total > 0) {
            const row = document.querySelector('#bill-lines tr');
            if (row) {
                const rateInput = row.querySelector('.line-rate');
                const descInput = row.querySelector('.line-desc');
                if (rateInput) {
                    // Bill rule (spec §6.4): grand total as the line — the
                    // amount owed includes tax; tax noted in Notes.
                    rateInput.value = total.toFixed(2);
                }
                if (descInput && merchant) descInput.value = merchant;
                BillsPage.recalc();
                if (result.tax_detected && result.tax) {
                    const notes = form.querySelector('[name="notes"]');
                    if (notes) {
                        const existing = notes.value ? notes.value.replace(/\s*$/, '') + '\n' : '';
                        notes.value = existing + `Tax detected: $${result.tax}`;
                    }
                }
            }
        }
    },

    recalc() {
        let subtotal = 0;
        $$('#bill-lines tr').forEach(row => {
            const amount = BillsPage.lineAmount(row);
            subtotal += amount;
            // a priced line's Amount box shows quantity x rate and takes no
            // typing; one with neither is the box itself
            const amountInput = row.querySelector('.line-amt');
            if (amountInput) {
                const priced = BillsPage.priced(row);
                amountInput.readOnly = priced;
                if (priced) amountInput.value = amount.toFixed(2);
            }
        });
        subtotal = PurchaseLines.cents(subtotal);
        // the tax as the server works it: the rate on the subtotal, to the cent
        const tax = PurchaseLines.cents(subtotal * (BillsPage._taxRate || 0));
        const total = PurchaseLines.cents(subtotal + tax);
        const subEl = $('#bill-subtotal');
        if (subEl) subEl.textContent = formatCurrency(subtotal);
        const taxEl = $('#bill-tax');
        if (taxEl) taxEl.textContent = formatCurrency(tax);
        const totalEl = $('#bill-total');
        if (totalEl) totalEl.textContent = formatCurrency(total);
        return total;
    },

    // A line is priced once it has a rate; otherwise its Amount box is the
    // line (#391). A quantity alone does not price it — typing a quantity on
    // an amount-alone line seeds the rate from the amount (see qtyChanged),
    // so the quantity takes effect through the rate rather than multiplying a
    // blank rate to zero (reviewer, #401).
    priced(row) {
        return !!(row.querySelector('.line-rate')?.value);
    },
    // Typing a quantity on an amount-alone line (no rate yet) seeds the rate
    // from the amount, so the line prices at quantity x amount instead of
    // zeroing: the amount typed first is read as the per-unit cost. Clearing
    // the quantity undoes the seed and the amount alone comes back. A rate the
    // user typed is left as it is.
    qtyChanged(input) {
        const row = input.closest('tr');
        const rateBox = row.querySelector('.line-rate');
        const amtBox = row.querySelector('.line-amt');
        if (input.value !== '') {
            if (rateBox && !rateBox.value && amtBox && amtBox.value) {
                rateBox.value = amtBox.value;
                rateBox.dataset.seeded = 'qty';
            }
        } else if (rateBox && rateBox.dataset.seeded) {
            // Restore the amount alone: the typed line total when the amount
            // seeded the rate, else the per-unit rate the quantity seeded.
            amtBox.value =
                rateBox.dataset.seeded === 'amt'
                    ? rateBox.dataset.lineTotal || rateBox.value
                    : rateBox.value;
            rateBox.value = '';
            delete rateBox.dataset.seeded;
            delete rateBox.dataset.lineTotal;
        }
        BillsPage.recalc();
    },
    // Typing an amount on a line that already has a quantity (and no rate yet)
    // reads the amount as the line total for those units, so the rate is
    // amount / quantity — Qty 3 then Amount 30 gives Rate 10 and posts 3 x 10.
    // Without this the line stayed unpriced and posted 1 x 30, dropping the
    // quantity the box still showed (reviewer, #401). The typed total is kept
    // so clearing the quantity brings it back whole. A line with no quantity
    // is still the amount alone.
    // It runs on change (blur, Tab, Enter), not on each keystroke: seeding on
    // input read the first digit typed as the whole amount, priced the line
    // and made the box read-only, so "30" with Qty 3 came out 3 x 1 and
    // "125.50" on a fresh stock line (Qty 1) came out 1.00 (reviewer, #401).
    amtChanged(input) {
        const row = input.closest('tr');
        const rateBox = row.querySelector('.line-rate');
        const qtyBox = row.querySelector('.line-qty');
        const qty = qtyBox && qtyBox.value !== '' ? parseFloat(qtyBox.value) : 0;
        if (input.value !== '' && qty > 0 && rateBox && !rateBox.value) {
            rateBox.dataset.lineTotal = input.value;
            rateBox.value = Number((parseFloat(input.value) / qty).toFixed(4));
            rateBox.dataset.seeded = 'amt';
        }
        BillsPage.recalc();
    },
    // What the line comes to, rounded to the cent as the server rounds: a
    // priced line's quantity (blank is 1) x rate, else the amount typed.
    // Also the split support (nonprofit): one line becomes the rule's
    // shares, each with quantity 1 and the share as its rate.
    lineAmount(row) {
        if (!BillsPage.priced(row)) return PurchaseLines.cents(parseFloat(row.querySelector('.line-amt')?.value) || 0);
        const qtyBox = row.querySelector('.line-qty');
        const qty = qtyBox && qtyBox.value !== '' ? parseFloat(qtyBox.value) || 0 : 1;
        return PurchaseLines.cents(qty * (parseFloat(row.querySelector('.line-rate')?.value) || 0));
    },
    splitApply(row, res) {
        const baseDesc = row.querySelector('.line-desc')?.value || '';
        const shares = res.lines.map((ln, n) => {
            // a line of its own: its pickers plain again, its choices kept
            const clone = LineOrder.cloneRow(row);
            clone.dataset.billline = BillsPage.lineCount++;
            // the stored line is the first share; the others are new lines,
            // so only it keeps the line's id (an id sent twice is refused)
            if (n > 0) clone.dataset.lineId = '';
            clone.querySelector('.line-desc').value = `${baseDesc} (${res.rule_name}: ${Nonprofit.label(ln.function) || ln.class_name || 'share'})`;
            clone.querySelector('.line-qty').value = 1;
            clone.querySelector('.line-rate').value = Number(ln.amount).toFixed(2);
            const fund = clone.querySelector('.line-function-fund'); if (fund) fund.value = ln.class_id || '';
            const fn = clone.querySelector('.line-function'); if (fn) fn.value = ln.function || '';
            return clone;
        });
        // the shares take the line's place: every line named by its place
        // again, the keyboard on the first share's Split
        LineOrder.replaceRow(row, shares, () => BillsPage.recalc(), row.querySelector('.np-split'));
    },

    addLine(line = null) {
        const idx = BillsPage.lineCount++;
        $('#bill-lines').insertAdjacentHTML('beforeend', BillsPage.lineHtml(idx, line));
    },

    // A carried-over bill's lines stay as they came (#713): its edit form
    // draws them locked, with no line controls, quick-add or Add Line, and
    // says why (#1458).
    lockLines() {
        const body = $('#bill-lines');
        if (!body) return;
        body.querySelectorAll('input, select, textarea, button').forEach(el => { el.disabled = true; });
        body.querySelectorAll('.aqa-add').forEach(el => el.remove());
    },

    // The grid's lines as the API takes them, and the first line with an
    // amount but no account (`missing`), for Save Bill and for a memorized
    // bill's form (#605), which draws the same grid.
    collectLines() {
        // an amount still being typed has had no change event yet: settle it
        // as leaving the box would, so its quantity is not dropped
        const active = document.activeElement;
        if (active && active.classList && active.classList.contains('line-amt') && !active.readOnly) {
            BillsPage.amtChanged(active);
        }
        const lines = [];
        let missing = null;
        // a carried-over bill's locked line is sent back as it came, its
        // account included, so a header edit still saves (#1458)
        const lockedCarried = !!($('#bill-lines') && $('#bill-lines').dataset.carried === '1');
        $$('#bill-lines tr').forEach((row, i) => {
            const acct = row.querySelector('.line-account');
            const accountId = acct && (!acct.disabled || lockedCarried) && acct.value ? parseInt(acct.value) : null;
            // a construction line with a cost code or type posts to that
            // code's or type's account when it names none (the server resolves it)
            const costed = CostTypes.accountFor(CostCodes.fromRow(row, 'line-cost-code'), CostTypes.fromRow(row, 'line-cost-type'));
            if (!missing && acct && !acct.disabled && !accountId && !costed && BillsPage.lineAmount(row) > 0) {
                missing = { n: i + 1, sel: acct };
            }
            // a priced line sends its quantity and rate; one with neither
            // sends its amount alone and the server stores it as 1 x amount
            const priced = BillsPage.priced(row)
                ? { quantity: parseFloat(row.querySelector('.line-qty')?.value) || 1, rate: parseFloat(row.querySelector('.line-rate')?.value) || 0 }
                : { amount: parseFloat(row.querySelector('.line-amt')?.value) || 0 };
            lines.push({
                // an existing line sends its id, so it keeps the use-tax rate it
                // was booked at wherever it sits after the edit
                ...(row.dataset.lineId ? { id: parseInt(row.dataset.lineId) } : {}),
                // a converted bill's line keeps its commitment link (#553)
                purchase_order_line_id: row.dataset.poLine ? parseInt(row.dataset.poLine) : null,
                item_id: ItemQuickAdd.itemId(row.querySelector('.line-item')),
                account_id: accountId,
                description: row.querySelector('.line-desc')?.value || '',
                ...priced,
                cost_code_id: CostCodes.fromRow(row, 'line-cost-code'),
                cost_type: CostTypes.fromRow(row, 'line-cost-type'),
                class_id: Nonprofit.fundFromRow(row, 'line-function'),
                ...Nonprofit.linePayload(row, 'line-function'),
                is_billable: !!row.querySelector('.line-billable')?.checked,
                use_tax: BillsPage.useTaxFromRow(row),
                equipment_id: BillsPage.equipmentFromRow(row),
                line_order: i,
            });
        });
        return { lines, missing };
    },

    async save(e, id = null) {
        e.preventDefault();
        const form = e.target;
        // Save & New (#1316): a new bill only
        const andNew = !id && typeof SaveAndNew !== 'undefined' && SaveAndNew.asked(e);
        // a line's amount finer than a cent, at its box (#1442): the total
        // is added up in cents. A minus is the server's to refuse, in its
        // own words (a vendor credit is the way to take money off)
        if (AmountProblem.rows(form, $$('#bill-lines .line-amt'), { negative: true })) return;
        const { lines, missing } = BillsPage.collectLines();
        // A bill for $0.00 is asked about like every document's, and then
        // refused (item picks used to leave the rate at 0 and save one
        // silently — W-M1).
        if (!(await ZeroTotal.ask('Bill', BillsPage.recalc()))) return;
        if (BillsPage.recalc() <= 0) {
            toast('Enter what the vendor charged: an amount, or a quantity and rate, on at least one line.', 'error');
            return;
        }
        if (missing) {
            toast(`Choose an account for line ${missing.n}: where should it be recorded?`, 'error');
            missing.sel.focus();
            return;
        }
        if (!(await TxnWarn.ok(form, { editing: !!id }))) return;
        if (!(await ClassWarn.ok(form, { rows: '#bill-lines tr', cls: 'line-function' }))) return;
        try {
            const vendorId = await VendorQuickAdd.ensure('bill-vendor');
            // the terms text, and the id of the list entry when one is picked,
            // so a list pick whose name matches legacy text ties the bill (#665)
            const termSel = PaymentTerms.selection(form.terms);
            const body = {
                vendor_id: vendorId,
                bill_number: form.bill_number.value.trim() || null,
                date: form.date.value,
                // the Due Date box as it stands: the terms' date, or the
                // person's own (#1496); blank leaves it to the terms
                due_date: form.due_date ? (form.due_date.value || null) : null,
                terms: termSel.terms,
                payment_term_id: termSel.payment_term_id,
                notes: form.notes.value || null,
                class_id: classIdFromForm(form),
                job_id: jobIdFromForm(form),
                ...currencyPayloadFromForm(form),
                lines,
            };
            if (id) {
                const saved = await API.put(`/bills/${id}`, body, { version: BillsPage._openedVersion });
                toastPosted('Bill updated');
                // stock already sold that the edit took below zero (W-67): posted, and said
                for (const w of (saved && saved.warnings) || []) toast(w, 'warning');
            } else {
                const result = await API.post('/bills', { ...body, pending_attachments: PendingFiles.ids() });
                PendingFiles.saved();
                await ScanHelper.attachAfterSave('bill', result.id);
                toastPosted('Bill saved');
                // use tax owed at a rate of 0: posted, and said
                for (const w of (result && result.warnings) || []) toast(w, 'warning');
            }
            closeModal();
            if (andNew) {
                // the list redrawn with the bill in it, then the next bill,
                // on this one's date (#1316)
                await App.navigate('#/bills');
                BillsPage._startDate = body.date || null;
                await BillsPage.showForm();
            } else App.navigate('#/bills');
        } catch (err) { if (err.alreadySaid) return; AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    async void(id) {
        if (!(await askConfirm('Void this bill?', { danger: true }))) return;
        try {
            const voided = await API.post(`/bills/${id}/void`);
            toast('Bill voided');
            // stock already sold that the void took below zero (W-67): posted, and said
            for (const w of (voided && voided.warnings) || []) toast(w, 'warning');
            App.navigate('#/bills');
        } catch (err) { toast(err.message, 'error'); }
    },

    // A Sub's missing W-9 or expired/missing COI, as a compact flag (#553).
    // A missing W-9 or COI only warns; an expired COI asks to be overridden at
    // Pay (savePay).
    LIEN_WAIVERS: { not_required: 'Not required', pending: 'Pending', conditional: 'Conditional', unconditional: 'Unconditional' },

    complianceFlagHtml(c) {
        if (!c || !c.is_sub) return '';
        const bits = [];
        if (!c.w9_on_file) bits.push('W-9 missing');
        if (c.coi_expired) bits.push(c.coi_expires ? 'COI expired' : 'COI missing');
        if (!bits.length) return '';
        return ` <span class="compliance-flag" style="color:var(--text-danger);font-size:11px">(${bits.join(', ')})</span>`;
    },

    lienWaiverSelectHtml(b) {
        const cur = b.lien_waiver_status || '';
        const opts = ['<option value="">—</option>'].concat(
            Object.entries(BillsPage.LIEN_WAIVERS).map(([k, v]) =>
                `<option value="${k}" ${cur === k ? 'selected' : ''}>${v}</option>`)).join('');
        return `<select class="lien-waiver" data-write data-bill="${b.id}" onchange="BillsPage.saveLienWaiver(${b.id}, this.value)" aria-label="Lien waiver for bill ${escapeHtml(b.bill_number)}">${opts}</select>`;
    },

    async saveLienWaiver(billId, value) {
        try {
            await API.put(`/bills/${billId}`, { lien_waiver_status: value || null });
            toast('Lien waiver status saved');
        } catch (err) { toast(err.message, 'error'); }
    },

    // `vendorId`: only that vendor's open bills, from the vendor's own page
    // (#223, NEW-21); the list says so and offers every vendor's.
    // Edit from a report line (#689): Pay Bills for the payment's vendor,
    // filled in; the bills it paid are offered at the balance its void gives
    // back, with the amounts and discounts it took. Save voids it and posts
    // the new one in its place.
    async replacePayment(id) {
        const p = await API.get(`/bill-payments/${id}`);
        if (p.is_voided) { toast('This bill payment is void; there is nothing to change.', 'error'); return; }
        const back = {};
        for (const a of p.allocations || []) back[a.bill_id] = (back[a.bill_id] || 0) + (parseFloat(a.amount) || 0);
        for (const d of p.discounts || []) back[d.bill_id] = (back[d.bill_id] || 0) + (parseFloat(d.amount) || 0);
        BillsPage._giveBack = back;
        try { await BillsPage.showPayForm(p.vendor_id); } finally { BillsPage._giveBack = null; }
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        Replace.set(form, 'pay_from_account_id', p.pay_from_account_id || '');
        Replace.set(form, 'date', p.date);
        Replace.set(form, 'method', p.method || 'check');
        Replace.set(form, 'check_number', p.check_number || '');
        // its own class, before the bills are checked and the box follows them
        PaymentClass.keep(document.getElementById('pay-class'), p.class_id);
        // a bill on payment hold (#1555) is never filled in: its row is disabled
        for (const a of p.allocations || []) {
            const cb = document.querySelector(`.pay-check[data-bill="${Number(a.bill_id)}"]`);
            if (cb && !cb.disabled) cb.checked = true;
            const amt = document.querySelector(`.pay-amount[data-bill="${Number(a.bill_id)}"]`);
            if (amt && !amt.disabled) amt.value = Number(a.amount).toFixed(2);
        }
        for (const d of p.discounts || []) {
            const disc = document.querySelector(`.pay-discount[data-bill="${Number(d.bill_id)}"]`);
            if (disc && !disc.disabled) disc.value = Number(d.amount).toFixed(2);
        }
        BillsPage.payDiscountChanged();
        // what it has on journal entries (#1288) stays there on Save, on top
        // of the bills ticked
        const onLedger = (p.ledger_applications || []).reduce((sum, a) => sum + Math.round(Number(a.amount) * 100), 0);
        if (onLedger) {
            BillsPage._onLedger = { vendor: Number(p.vendor_id), cents: onLedger };
            form.insertAdjacentHTML('afterbegin', `<p id="bill-payment-ledger-note" style="font-size:12px; margin:0 0 8px;">${formatCurrency(onLedger / 100)} of this payment is applied to journal entries, and stays applied when you save: the payment is the bills you tick plus that amount. To take it off, void the payment and pay the bills again.</p>`);
        }
        Replace.mark(form, 'bill_payment', id);
    },
    _giveBack: null,
    _onLedger: null,

    async showPayForm(vendorId = null) {
        BillsPage._payKey = null; // a new form, a new key (#292)
        BillsPage._onLedger = null;
        // a company that lets SlowBooks Pro hold bills from the paperwork
        // (#1569): the holds due now are placed before the list is read.
        // Pay Bills opens even when this fails: the payment itself places
        // and refuses on the server.
        if (!(typeof App !== 'undefined' && App.isLocked && App.isLocked())) {
            try {
                const applied = await API.post('/bills/apply-program-holds', {});
                if (applied && applied.placed) toast(`SlowBooks Pro put ${applied.placed} ${applied.placed === 1 ? 'bill' : 'bills'} on payment hold for missing paperwork.`);
            } catch (e) { /* the list still opens */ }
        }
        const [vendors, bills, accounts, allAccounts] = await Promise.all([
            API.get('/vendors?active_only=true'),
            fetchAllPages('/bills?open_only=true'),
            API.get('/accounts?bank=1&active_only=true'),
            // where an early-payment discount we take posts (#664)
            API.get('/accounts?active_only=true'),
            // the payment's class (#686)
            PaymentClass.load(),
        ]);
        // replacing a bill payment (#689): the bills it paid, at the balance
        // its void gives back
        for (const [billId, amt] of Object.entries(BillsPage._giveBack || {})) {
            let bill = bills.find(b => String(b.id) === String(billId));
            if (!bill) {
                try { bill = await API.get(`/bills/${Number(billId)}`); } catch (e) { bill = null; }
                if (bill) bills.push(bill);
            }
            if (bill) bill.balance_due = Math.round(((parseFloat(bill.balance_due) || 0) + amt) * 100) / 100;
        }
        BillsPage._payBills = bills;
        // every unpaid or part-paid bill, not just the newest page (#191)
        const openBills = vendorId ? bills.filter(b => b.vendor_id == vendorId) : bills;
        const onlyVendor = vendorId ? (vendors.find(v => v.id == vendorId) || {}).name : null;

        const vendorOpts = vendors.map(v => `<option value="${v.id}">${escapeHtml(v.name)}</option>`).join('');
        // Pay From Account opens on Settings' default pay-from account
        // (#1423) when it is on the list; none chosen, on Select... as before
        const startFrom = typeof PayFromAccounts !== 'undefined' ? PayFromAccounts.startId(accounts) : '';
        const acctOpts = accounts.map(a => `<option value="${a.id}"${String(a.id) === startFrom ? ' selected' : ''}>${escapeHtml(a.name)}</option>`).join('');

        // Construction shows a Sub's compliance flags and a lien-waiver select
        // (#553); an expired COI asks for an override on Pay. Other companies keep
        // today's six columns.
        const con = Terms.isConstruction();
        // A bill on payment hold (#1555) is listed but can't be ticked or
        // filled in: its row's controls are disabled, and the note above the
        // list says how many and how much.
        const heldBills = openBills.filter(b => BillsPage.isHeld(b));
        const heldTotal = heldBills.reduce((s, b) => s + (parseFloat(b.balance_due) || 0), 0);
        const allHeld = heldBills.length && heldBills.length === openBills.length;
        const holdBanner = heldBills.length
            ? `<div class="card note--caution" role="note" style="padding:8px 10px;margin:8px 0 0;">${allHeld
                ? (heldBills.length === 1 ? 'The open bill is' : `All ${heldBills.length} open bills are`) + ` on payment hold (${formatCurrency(heldTotal)}), so there is nothing to pay here.`
                : `${heldBills.length} open ${heldBills.length === 1 ? 'bill is' : 'bills are'} on payment hold (${formatCurrency(heldTotal)}) and can't be selected.`}
                To pay one, open the bill and choose Release hold.</div>`
            : '';
        let billRows = openBills.map(b => {
            const held = BillsPage.isHeld(b);
            const hTip = held ? BillsPage.holdSentence(b, false) : '';
            return `
            <tr${held ? ' class="row--held"' : ''}>
                <td><input type="checkbox" class="pay-check" data-bill="${b.id}" data-balance="${b.balance_due}" ${held ? `disabled title="${escapeHtml(hTip)}"` : ''} aria-label="Pay bill ${escapeHtml(b.bill_number)}"></td>
                <td>${escapeHtml(b.bill_number)}${BillsPage.holdBadgeHtml(b)}${con ? BillsPage.complianceFlagHtml(b.vendor_compliance) : ''}</td>
                <td>${escapeHtml(b.vendor_name || '')}${held && BillsPage.holdNote(b) ? `<div class="hold-note">${escapeHtml(BillsPage.holdNote(b))}</div>` : ''}${held ? '' : (BillsPage.suggestionText(b) ? `<div class="hold-note">${escapeHtml(BillsPage.suggestionText(b))}</div>` : '')}</td>
                <td>${formatDate(b.due_date)}</td>
                <td class="amount">${formatCurrency(b.balance_due)}</td>
                <td>${b.discount_date ? formatDate(b.discount_date) : ''}</td>
                <td><input type="number" step="any" class="pay-discount money" data-bill="${b.id}" value="" ${held ? 'disabled' : ''} aria-label="Discount on bill ${escapeHtml(b.bill_number)}" oninput="BillsPage.payDiscountChanged()" style="width:70px;"></td>
                <td><input type="number" step="any" class="pay-amount money" data-bill="${b.id}" data-vendor="${b.vendor_id}" data-vendor-name="${escapeHtml(b.vendor_name || '')}" data-coi-expires="${con && b.vendor_compliance && b.vendor_compliance.is_sub && b.vendor_compliance.coi_expires ? b.vendor_compliance.coi_expires : ''}" value="0" ${held ? 'disabled' : ''} style="width:80px;"></td>
                ${con ? `<td>${BillsPage.lienWaiverSelectHtml(b)}</td>` : ''}
            </tr>`;
        }).join('');

        if (!billRows) billRows = `<tr><td colspan="${con ? 9 : 8}" style="color:var(--text-muted);">No open bills</td></tr>`;
        const onlyNote = onlyVendor
            ? `<p id="pay-only-vendor" style="margin:0 0 8px; font-size:12px; color:var(--text-muted);">${escapeHtml(onlyVendor)}'s open bills. <a href="javascript:void(0)" onclick="BillsPage.showPayForm()">Show every vendor's</a></p>`
            : '';

        openModal('Pay Bills', `
            <form onsubmit="BillsPage.savePay(event)" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Pay From Account</label>
                        <select name="pay_from_account_id"><option value="">Select...</option>${acctOpts}</select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}" onchange="BillsPage.suggestPayDiscounts()"></div>
                    <div class="form-group"><label>Method</label>
                        <select name="method">
                            <option value="check">Check</option><option value="ach">ACH</option>
                            <option value="cash">Cash</option><option value="credit_card">Credit Card</option>
                        </select></div>
                    <div class="form-group"><label>Check #</label>
                        <input name="check_number"></div>
                    ${PaymentClass.groupHtml('pay-class')}
                </div>
                ${onlyNote}${holdBanner}
                <div class="table-container" style="margin-top:12px;"><table>
                    <thead><tr><th scope="col" style="width:30px;"></th><th scope="col">Bill #</th><th scope="col">Vendor</th><th scope="col">Due</th>
                    <th scope="col" class="amount">Balance</th><th scope="col" title="The last day the vendor's early-payment discount can be taken">Disc. Date</th><th scope="col" class="amount">Discount</th><th scope="col" class="amount">Payment</th>${con ? '<th scope="col">Lien waiver</th>' : ''}</tr></thead>
                    <tbody>${billRows}</tbody>
                </table></div>
                <div class="form-group" id="pay-discount-account-row" hidden style="margin-top:8px; max-width:360px;">
                    <label for="pay-discount-account">Discount account ${hint('Where the discounts we take post, as a vendor credit applied to each bill.', 'Discount account')}</label>
                    <select id="pay-discount-account" data-no-search>${PaymentTerms.discountAccountOptions(allAccounts, 'purchases')}</select></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Pay Selected Bills</button>
                </div>
            </form>`);

        // Auto-fill payment amount on check: the balance less the
        // discount the vendor's terms offer while its date has not passed
        $$('.pay-check').forEach(cb => {
            cb.addEventListener('change', () => BillsPage.fillPayRow(cb));
        });
        $$('.pay-amount').forEach(i => i.addEventListener('input', () => BillsPage.followPayClass()));
    },

    // The Class box follows the bills paid (#686): their class when every
    // one has the same, else the default.
    followPayClass() {
        const select = document.getElementById('pay-class');
        if (!select) return;
        const paid = [...$$('.pay-amount')]
            .filter(i => (parseFloat(i.value) || 0) > 0)
            .map(i => (BillsPage._payBills || []).find(b => String(b.id) === i.dataset.bill))
            .filter(Boolean);
        PaymentClass.follow(select, paid.map(b => b.class_id));
    },

    // One ticked row: its discount suggested from the bill's terms and the
    // payment date (#664), and the payment the balance less it.
    fillPayRow(cb) {
        const billId = cb.dataset.bill;
        const amtInput = $(`.pay-amount[data-bill="${billId}"]`);
        const discInput = $(`.pay-discount[data-bill="${billId}"]`);
        const bill = (BillsPage._payBills || []).find(b => String(b.id) === String(billId));
        const payDate = $('#modal-body form [name="date"]')?.value;
        const disc = cb.checked && bill ? PaymentTerms.suggestedCents(bill, payDate) : 0;
        if (discInput) discInput.value = disc > 0 ? (disc / 100).toFixed(2) : '';
        const balance = Math.round((parseFloat(cb.dataset.balance) || 0) * 100);
        amtInput.value = cb.checked ? ((balance - disc) / 100).toFixed(2) : '0';
        BillsPage.payDiscountChanged();
        BillsPage.followPayClass();
    },

    // A new payment date: the ticked rows' discounts are suggested again.
    suggestPayDiscounts() {
        $$('.pay-check').forEach(cb => { if (cb.checked) BillsPage.fillPayRow(cb); });
    },

    // The discount account shows while a discount is taken.
    payDiscountChanged() {
        const row = $('#pay-discount-account-row');
        if (row) row.hidden = ![...$$('.pay-discount')].some(i => (parseFloat(i.value) || 0) > 0);
    },

    async savePay(e) {
        e.preventDefault();
        const form = e.target;
        // a Discount or Payment figure finer than a cent, or a minus, at its
        // box (#1442): each vendor's total is added up from them
        if (AmountProblem.rows(form, $$('.pay-discount, .pay-amount'))) return;
        // One payment per vendor, as one check per vendor: a payment to one
        // vendor cannot pay another vendor's bill (the server refuses it).
        const byVendor = new Map();
        $$('.pay-amount').forEach(input => {
            // a disabled row (a bill on payment hold, #1555) is never paid
            if (input.disabled) return;
            const amt = parseFloat(input.value) || 0;
            const discInput = $(`.pay-discount[data-bill="${input.dataset.bill}"]`);
            const discount = Math.round((parseFloat(discInput && discInput.value) || 0) * 100) / 100;
            if (amt > 0 || discount > 0) {
                const vid = parseInt(input.dataset.vendor);
                if (!byVendor.has(vid)) byVendor.set(vid, { name: input.dataset.vendorName, total: 0, allocations: [] });
                const v = byVendor.get(vid);
                v.coiExpires = input.dataset.coiExpires || null;
                const row = { bill_id: parseInt(input.dataset.bill), amount: amt };
                if (discount > 0) { row.discount = discount; v.discounted = true; }
                v.allocations.push(row);
                v.total += amt;
            }
        });
        if (byVendor.size === 0) { toast('Select bills to pay', 'error'); return; }
        // a discount comes with a payment on its bill (#664)
        const unpaid = [...byVendor.values()].flatMap(v => v.allocations).find(a => a.discount && !(a.amount > 0));
        if (unpaid) {
            const bill = (BillsPage._payBills || []).find(b => b.id === unpaid.bill_id);
            toast(`Bill ${bill ? bill.bill_number : unpaid.bill_id} has a discount but no payment. Pay some of it, or clear its discount.`, 'error');
            return;
        }
        // the discounts post to the account picked under the list (#664)
        let discountAccountId = null;
        if ([...byVendor.values()].some(v => v.discounted)) {
            discountAccountId = parseInt($('#pay-discount-account')?.value) || null;
            if (!discountAccountId) { toast('Pick the account the discount posts to.', 'error'); return; }
            PaymentTerms.rememberDiscountAccount('purchases', discountAccountId);
        }
        // an edited payment's part on journal entries is paid with the bills
        const kept = BillsPage._onLedger;
        if (kept && byVendor.has(kept.vendor)) byVendor.get(kept.vendor).total += kept.cents / 100;
        const checkNumber = form.check_number.value || null;
        if (checkNumber && byVendor.size > 1) {
            toast('One check number cannot pay several vendors. Pay one vendor at a time, or leave Check # blank.', 'error');
            return;
        }
        // Blank Pay From pays from 1000 Checking (the server's default).
        const fromId = form.pay_from_account_id.value ? parseInt(form.pay_from_account_id.value) : null;
        const outgoing = [...byVendor.values()].reduce((sum, v) => sum + v.total, 0);
        if (!(await Overdraft.confirm(fromId, outgoing, '1000'))) return;
        // A Sub whose certificate of insurance has expired is paid only on an
        // explicit override, which the payment records (#553).
        const expired = [...byVendor.values()].filter(v => v.coiExpires && v.coiExpires < form.date.value);
        if (expired.length) {
            const who = expired.map(v => `${v.name} (expired ${v.coiExpires})`).join(', ');
            if (!(await askConfirm(`Certificate of insurance expired: ${who}.\n\nA sub without a current certificate leaves you exposed if someone is hurt on the job. Pay anyway? The payment will be recorded as paid with an expired COI.`))) return;
        }
        if (!(await TxnWarn.ok(form))) return;
        if (!(await ClassWarn.ok(form))) return;

        const paid = [];
        const written = [];  // the ids of the payments made, for Print Checks
        // One key per form and vendor: a second Pay while one is in flight is
        // ignored, and a Pay sent again after a lost response answers with
        // the payment already recorded instead of a second one (#292)
        if (BillsPage._paying) return;
        BillsPage._paying = true;
        const payButton = form.querySelector ? form.querySelector('button[type="submit"]') : null;
        if (payButton) payButton.disabled = true;
        if (!BillsPage._payKey) BillsPage._payKey = App.requestKey ? App.requestKey() : 'k-' + Date.now();
        try {
            for (const [vendorId, v] of byVendor) {
                const body = {
                    vendor_id: vendorId,
                    date: form.date.value,
                    amount: Math.round(v.total * 100) / 100,
                    method: form.method.value,
                    check_number: checkNumber,
                    pay_from_account_id: fromId,
                    allocations: v.allocations,
                    discount_account_id: v.discounted ? discountAccountId : null,
                    class_id: classIdFromForm(form),
                };
                if (v.coiExpires && v.coiExpires < form.date.value) body.coi_override = true;
                // a check number the paying account already has (#481):
                // keep it, or go back to the form with nothing paid
                // Edit from a report line (#689): one vendor, the payment replaced
                if ((typeof Replace !== 'undefined' && Replace.replacing(form)) && byVendor.size > 1) throw new Error('A replacement pays one vendor: the vendor of the payment it replaces.');
                const post = q => API.post('/bill-payments' + (typeof Replace === 'undefined' ? '' : Replace.suffix(form)), body, q ? { query: q } : null,
                    { 'Idempotency-Key': `${BillsPage._payKey}:${vendorId}${body.allow_discount_override ? ':override' : ''}` });
                // a discount the vendor's terms don't offer is the person's
                // call: asked, and sent again with the override (#664)
                const send = async q => {
                    try { return await post(q); } catch (err) {
                        if (!(await PaymentTerms.asksOverride(err, body))) throw err;
                        body.allow_discount_override = true;
                        return post(q);
                    }
                };
                const done = await CheckNumberWarn.send(send, form.check_number);
                if (!done) return;
                paid.push(v.name);
                written.push(done.id);
            }
            BillsPage._payKey = null;
            if ((typeof Replace !== 'undefined' && Replace.replacing(form))) toastPosted(`Bill payment voided and replaced by bill payment #${written[0]}`);
            else toastPosted(byVendor.size > 1 ? `Bills paid: ${byVendor.size} payments, one per vendor` : 'Bills paid');
            closeModal();
            await App.navigate('#/bills');
            // checks written with no number wait to be printed together: the
            // list opens with the ones just written ticked, any older ones not
            if (form.method.value === 'check' && !checkNumber) BillsPage.showPrintChecks(fromId, written);
        } catch (err) {
            // Each vendor's payment is its own record: say which went through.
            if (paid.length) {
                toast(`Paid ${paid.join(', ')}; the next payment was refused: ${err.message}`, 'error');
                closeModal();
                App.navigate('#/bills');
            } else {
                AmountProblem.show(form, err);
                toast(err.message, 'error');
            }
        } finally {
            BillsPage._paying = false;
            if (payButton) payButton.disabled = false;
        }
    },

    // A vendor's discount we took that wasn't recorded with the payment
    // (#665), suggested from the bill's terms on the payment's date.
    async showTakeDiscount(paymentId, billId) {
        const [p, bill, accounts] = await Promise.all([
            API.get(`/bill-payments/${paymentId}`),
            API.get(`/bills/${billId}`),
            API.get('/accounts'),
        ]);
        const cents = PaymentTerms.suggestedCents(bill, p.date);
        openModal(`Take a discount on bill ${escapeHtml(bill.bill_number)}`, `
            <form id="take-bill-discount-form" onsubmit="BillsPage.saveTakeDiscount(event, ${paymentId}, ${billId})" data-amount-form>
                <p style="font-size:13px; margin:0 0 8px;">${escapeHtml(PaymentTerms.dueSentence(bill.discount_line))}
                    ${formatCurrency(bill.balance_due)} is still due on it; the discount is dated ${formatDate(p.date)}, as the payment is.</p>
                <div class="form-grid">
                    <div class="form-group"><label for="take-bill-discount-amount">Discount</label>
                        <input id="take-bill-discount-amount" name="discount" class="money" type="number" step="any" required value="${cents > 0 ? (cents / 100).toFixed(2) : ''}"></div>
                    <div class="form-group"><label for="take-bill-discount-account">Discount account</label>
                        <select id="take-bill-discount-account" name="account" data-no-search required>${PaymentTerms.discountAccountOptions(accounts, 'purchases')}</select></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="BillsPage.viewPayment(${paymentId})">Back</button>
                    <button type="submit" class="btn btn-primary">Take Discount</button>
                </div>
            </form>`);
    },

    async saveTakeDiscount(e, paymentId, billId) {
        e.preventDefault();
        const form = e.target;
        const body = {
            bill_id: billId,
            discount: parseFloat(form.discount.value) || 0,
            discount_account_id: parseInt(form.account.value) || null,
        };
        const send = () => API.post(`/bill-payments/${paymentId}/discount`, body);
        try {
            try { await send(); } catch (err) {
                if (!(await PaymentTerms.asksOverride(err, body))) throw err;
                body.allow_discount_override = true;
                await send();
            }
            PaymentTerms.rememberDiscountAccount('purchases', body.discount_account_id);
            toastPosted('Discount taken');
            BillsPage.viewPayment(paymentId);
        } catch (err) { AmountProblem.show(form, err, { discount: ['A discount'] }); toast(err.message, 'error'); }
    },

    // From the bill's view: the payment is reversed and every bill it paid
    // is open again; the view comes back showing the new balance.
    async voidBillPayment(id, billId) {
        if (!(await askConfirm('Void this bill payment? A reversing entry is posted, and every bill it paid is open again.', { danger: true }))) return;
        try {
            await API.post(`/bill-payments/${id}/void`);
            toast('Bill payment voided');
            closeModal();
            await App.navigate('#/bills');
            if (billId) BillsPage.view(billId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async loadAttachments(billId) {
        const el = $('#bill-attachments-list');
        if (!el) return;
        try {
            const attachments = await API.get(`/attachments/bill/${billId}`);
            if (attachments.length === 0) {
                el.innerHTML = '<span style="color:var(--text-muted);">No attachments</span>';
            } else {
                el.innerHTML = attachments.map(a =>
                    `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                        ${AttachmentPreview.link(a)}
                        ${a.file_size == null ? '' : `<span style="color:var(--gray-400);">(${formatFileSize(a.file_size)})</span>`}
                        <button data-destructive aria-label="Delete attachment" class="btn btn-sm btn-danger" onclick="BillsPage.deleteAttachment(${a.id},${billId})" style="padding:0 4px; font-size:10px;">X</button>
                        ${storedFileNote(a)}
                    </div>`
                ).join('');
            }
        } catch (e) { el.innerHTML = ''; }
    },

    async uploadAttachment(billId) {
        const fileInput = $('#bill-attach-file');
        if (!fileInput?.files[0]) { toast('Select a file first', 'error'); return; }
        const formData = new FormData();
        formData.append('file', fileInput.files[0]);
        try {
            const resp = await API.fetch(`/api/attachments/bill/${billId}`, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
            toast('Attachment uploaded');
            fileInput.value = '';
            BillsPage.loadAttachments(billId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteAttachment(attachId, billId) {
        if (!(await askConfirm('Delete this attachment?', { danger: true }))) return;
        try {
            await API.del(`/attachments/${attachId}`);
            toast('Attachment deleted');
            BillsPage.loadAttachments(billId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // A payment hold (#1555): a bill on hold is listed but can't be paid,
    // or settled by a discount or a vendor credit, until it is released. A
    // paid or void bill shows no hold.
    isHeld(b) {
        return !!(b && b.on_hold && b.status !== 'paid' && b.status !== 'void');
    },

    holdBadgeHtml(b) {
        if (!BillsPage.isHeld(b)) return '';
        return ` <span class="badge badge-hold" title="${escapeHtml(BillsPage.holdSentence(b, false))}">On hold</span>`;
    },

    // A hold's reason as a person reads it (NEW-307): a hold SlowBooks Pro
    // placed from the paperwork (#1569) is stored with "Placed by SlowBooks
    // Pro:" in front, which every sentence that tells it says in its own
    // words; the server phrases it the same way (bill_holds.shown_reason).
    holdReason(b) {
        let reason = (b && b.hold_reason) ? String(b.hold_reason).trim() : '';
        if (b && b.hold_placed_by === 'program') reason = reason.replace(/^Placed by SlowBooks Pro:\s*/, '');
        return reason;
    },

    // `text` with one closing full stop, never two
    _ended(text) {
        const t = String(text || '').trimEnd();
        return t + (/[.!?\u2026]$/.test(t) ? '' : '.');
    },

    // "This bill is on payment hold: <reason>." (`html`: escaped for a page;
    // false: plain text, for a title the caller escapes)
    holdSentence(b, html = true) {
        const reason = BillsPage.holdReason(b);
        // a hold SlowBooks Pro placed from the paperwork (#1569) says so
        const byProgram = !!(b && b.hold_placed_by === 'program');
        let text;
        if (byProgram) text = reason ? `SlowBooks Pro put this bill on payment hold: ${reason}` : 'SlowBooks Pro put this bill on payment hold';
        else text = reason ? `This bill is on payment hold: ${reason}` : 'This bill is on payment hold';
        const out = BillsPage._ended(text);
        return html ? escapeHtml(out) : out;
    },

    // The short note under a held bill's vendor in Pay Bills, plain text
    // ('' with no reason): "On hold: <reason>.", or for a hold SlowBooks Pro
    // placed "On hold by SlowBooks Pro: <reason>."
    holdNote(b) {
        const reason = BillsPage.holdReason(b);
        if (!reason) return '';
        const byProgram = !!(b && b.hold_placed_by === 'program');
        return BillsPage._ended(`On hold${byProgram ? ' by SlowBooks Pro' : ''}: ${reason}`);
    },

    // The lien waivers received for a bill (#1569): the list, and Back to
    // the bill. A waiver saved or deleted there can hold or free another
    // bill of the Sub: the Bills list behind the dialog is drawn again, so
    // its ON HOLD marks are true when the dialog closes (round 15).
    async lienWaivers(id) {
        let bill;
        try { bill = await API.get(`/bills/${Number(id)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        await LienPapers.openWaivers(
            { bill_id: bill.id, vendor_id: bill.vendor_id, job_id: bill.job_id || null },
            `Lien waivers for bill ${bill.bill_number}`,
            () => BillsPage.view(bill.id),
            () => BillsPage.listBehind(),
        );
    },

    // The Bills list, when it is the page under the open dialog, drawn
    // again in place: the address and the dialog stay as they are. View
    // opens a bill at its own address (#/bills/12) over the list, so the
    // list is "the page under" by what the dialog was opened over
    // (App._dialogUnder), or by the address's own list; round 15 looked
    // for the list's address on the bar, which a bill opened with View
    // never has (NEW-313). A bill opened over another page (a register
    // line) has that page under it, and nothing is drawn. The list keeps
    // its status filter, its sort and its page (renderListPage).
    // The dialog closed while the list was read (Close puts the list's own
    // address on the bar, App.dialogClosed) is not a move: the list is
    // drawn all the same. Only a move to another page (App.navigate)
    // leaves it alone; 2.33.0 took the address changed by Close for one,
    // and the list stayed as it was.
    // The row's View button is drawn again too: the dialog's Close, or
    // focus already back on the list, goes to the new one (_standIn).
    async listBehind() {
        const here = location.hash || '#/';
        if ((App._dialogUnder || App.pageUnder(here)) !== '#/bills') return;
        const box = $('#page-content');
        if (!box) return;
        const move = App._navSeq;
        let html;
        // the list as it was, if it can't be read: the change itself is saved
        try { html = await BillsPage.render(); } catch (err) { return; }
        // a move made while the list was read drew another page
        if (App._overtaken(move)) return;
        const opener = typeof modalOpener === 'function' ? modalOpener() : null;
        const focused = document.activeElement;
        const openerOnList = !!opener && opener !== box && box.contains(opener);
        const focusOnList = !!focused && focused !== box && box.contains(focused);
        const openerBill = openerOnList ? BillsPage._billOf(opener) : null;
        const focusBill = focusOnList ? BillsPage._billOf(focused) : null;
        box.innerHTML = html;
        if (openerOnList) setModalOpener(BillsPage._standIn(box, openerBill));
        if (focusOnList) focusFor(BillsPage._standIn(box, focusBill), _byKeyboard());
    },

    // The bill of the list row a control sits in, or null.
    _billOf(el) {
        const row = el && el.closest ? el.closest('tr.bill-row') : null;
        return row ? row.dataset.id : null;
    },

    // Where focus goes on the list drawn again, for a control of the list
    // it replaced: the View button of the same bill's row, found by the
    // bill's id. A row no longer shown (the status filter hides it now)
    // leaves the status filter, the reason it is gone; a list with no
    // filter, the page's + Enter Bill.
    _standIn(box, billId) {
        const row = billId ? box.querySelector(`tr.bill-row[data-id="${Number(billId)}"]`) : null;
        const view = row ? row.querySelector('td.actions button') : null;
        if (view && view.getClientRects().length) return view;
        return box.querySelector('#bill-status-filter') || box.querySelector('.page-header button');
    },

    // The paperwork facts that say a Sub's bill should wait (#1569), while
    // the company leaves the holds to a person: a note on the bill with
    // Put on hold, the reason filled in.
    suggestionText(b) {
        const list = (b && !BillsPage.isHeld(b) && b.hold_suggestions) || [];
        if (!list.length) return '';
        const body = list.map(x => x.text).join('; ');
        return `Suggested payment hold: ${body.charAt(0).toUpperCase()}${body.slice(1)}.`;
    },

    suggestionHtml(b) {
        const text = BillsPage.suggestionText(b);
        if (!text) return '';
        const open = b.status === 'unpaid' || b.status === 'partial';
        return `<div class="card note--caution" role="note" style="padding:8px 10px;margin:8px 0 0;">${escapeHtml(text)}
            ${open ? `<div style="margin-top:6px;"><button class="btn btn-sm btn-secondary" data-write onclick="BillsPage.toggleHold(${Number(b.id)}, false, true)">Put on hold</button></div>` : ''}</div>`;
    },

    // Release hold releases at once; Put on hold asks for the reason first,
    // in a dialog of its own that opens on the reason (Cancel goes back to
    // the bill with nothing written).
    async toggleHold(id, currentlyHeld, suggested = false) {
        if (currentlyHeld) {
            const turn = modalCloseCount();
            try {
                await API.post(`/bills/${id}/release-hold`, {});
                toast('Hold released');
                await BillsPage.afterHold(id, turn);
            } catch (err) { toast(err.message, 'error'); }
            return;
        }
        let bill;
        try { bill = await API.get(`/bills/${id}`); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Put bill ${bill.bill_number} on hold`, `
            <form id="bill-hold-form" onsubmit="BillsPage.confirmHold(event, ${bill.id})">
                <p style="margin-top:0;">Bill ${escapeHtml(bill.bill_number)} from ${escapeHtml(bill.vendor_name || '')} (${formatCurrency(bill.balance_due)} due) can't be paid, or settled with a discount or a vendor credit, until the hold is released.</p>
                <div class="form-group">
                    <label for="bill-hold-reason">Reason (optional)</label>
                    <input id="bill-hold-reason" name="reason" maxlength="500" autocomplete="off" value="${suggested ? escapeHtml(BillsPage.suggestionText(bill).replace(/^Suggested payment hold: /, '').slice(0, 500)) : ''}">
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="BillsPage.view(${bill.id})">Cancel</button>
                    <button type="submit" class="btn btn-primary">Put on hold</button>
                </div>
            </form>`);
    },

    async confirmHold(e, id) {
        e.preventDefault();
        const reason = (e.target.reason.value || '').trim();
        const turn = modalCloseCount();
        try {
            await API.post(`/bills/${id}/hold`, { reason: reason || null });
            toast('Bill put on hold');
            await BillsPage.afterHold(id, turn);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The list behind the dialog shows the new hold, and the bill opens
    // again, unless the dialog was closed while the hold was saved or the
    // list read (`turn`: modalCloseCount() before the save): then it
    // stays closed over the list drawn again.
    async afterHold(id, turn) {
        await BillsPage.listBehind();
        if (turn !== undefined && modalCloseCount() !== turn) return;
        await BillsPage.view(id);
    },
};

// A line's Account cell adds an expense or cost of goods account (#485);
// the new account is on every line's picker, picked on the line it was
// added from.
if (typeof AccountQuickAdd !== 'undefined') {
    AccountQuickAdd.register('bill', {
        types: AccountQuickAdd.PURCHASE_TYPES,
        compact: true,
        lines: '#bill-lines',
        chart: () => BillsPage._accounts,
        added: () => AccountQuickAdd.refillPurchase($$('#bill-lines select.line-account'), BillsPage._accounts),
    });
}
