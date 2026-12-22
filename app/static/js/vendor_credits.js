/**
 * Vendor Credits — the AP-side counterpart of a credit memo (issue #129).
 *
 * A supplier credits you for returned or short-shipped materials. The
 * document debits Accounts Payable and credits the expense (or Inventory,
 * for stock going back). Applying it to a bill posts nothing — it decides
 * which bill the credit settles.
 */
const VendorCreditsPage = {
    async render() {
        // every vendor credit, the first page at once (#1647)
        const source = await listSource('/vendor-credits');
        const credits = source.rows;
        return renderListPage({
            title: 'Vendor Credits',
            headerHtml: `<button class="btn btn-primary" onclick="VendorCreditsPage.showForm()">+ New Vendor Credit</button>`,
            empty: '<p>No vendor credits yet. Enter one when a supplier credits you for a return, a short shipment or an overcharge.</p>',
            columns: [
                { label: '#', key: 'credit_number' },
                { label: 'Vendor', key: 'vendor_name' },
                { label: 'Date', key: 'date' },
                { label: 'Ref', key: 'ref_number' },
                { label: 'Status', key: 'status' },
                { label: 'Total', cls: 'amount', key: 'total' },
                { label: 'Remaining', cls: 'amount', key: 'balance_remaining' },
                'Actions'],
            sort: { id: 'vc-list' },
            items: credits,
            source,
            row: c => `<tr data-id="${Number(c.id)}">
                    <td><strong>${escapeHtml(c.credit_number)}</strong></td>
                    <td>${escapeHtml(c.vendor_name || '')}</td>
                    <td>${formatDate(c.date)}</td>
                    <td>${escapeHtml(c.ref_number || '')}</td>
                    <td>${statusBadge(c.status)}</td>
                    <td class="amount">${formatCurrency(c.total)}</td>
                    <td class="amount">${formatCurrency(c.balance_remaining)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="VendorCreditsPage.view(${c.id})">View</button>
                        ${rowAction('Apply', `VendorCreditsPage.showApply(${c.id})`, { cls: 'btn-primary', off: VendorCreditsPage.applyOff(c) })}
                        ${rowAction('Void', `VendorCreditsPage.void(${c.id})`, { attrs: 'data-destructive', off: c.status === 'void' ? 'This vendor credit is already void' : '' })}
                    </td>
                </tr>`,
        });
    },

    // Why a row's Apply is unavailable ('' when it is not), said on the
    // grayed button (#1647)
    applyOff(c) {
        if (c.status === 'issued') return '';
        if (c.status === 'void') return 'A void vendor credit cannot be applied';
        if (c.status === 'applied') return 'Nothing is left on this vendor credit to apply';
        return 'Only an issued vendor credit can be applied';
    },

    async view(id) {
        const c = await API.get(`/vendor-credits/${id}`);
        const lines = (c.lines || []).map(l => `<tr>
                <td>${escapeHtml(l.description || '')}</td>
                <td class="amount">${l.quantity}</td>
                <td class="amount">${formatCurrency(l.rate)}</td>
                <td class="amount">${formatCurrency(l.amount)}</td>
            </tr>`).join('');
        openModal(`Vendor Credit ${escapeHtml(c.credit_number)}`, `
            <p>${escapeHtml(c.vendor_name || '')} &middot; ${formatDate(c.date)} &middot; ${statusBadge(c.status)}${c.discount_bill_payment_id ? ` (early-payment discount${c.discount_override ? ', taken against the terms' : ''}; void its bill payment to undo it)` : ''}</p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${lines}</tbody>
            </table></div>
            <p style="margin-top:8px;">Total ${formatCurrency(c.total)} &middot; applied ${formatCurrency(c.amount_applied)} &middot; remaining <strong>${formatCurrency(c.balance_remaining)}</strong></p>
            ${typeof Replace === 'undefined' ? '' : Replace.links(c, 'vendor_credit', n => `#/vendor-credits/${n}`)}
            ${InvoicesPage.attachmentsPanelHtml('vendor_credit', c.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('vendor_credit', c.id)}
            <div class="form-actions"><button class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
        InvoicesPage.loadAttachments('vendor_credit', c.id);
        // the document's own address, so Back returns to the list and the Open group lists it (NEW-164)
        if (App.documentAddress) App.documentAddress(`#/vendor-credits/${Number(id)}`);
        return '';
    },

    async void(id) {
        if (!(await askConfirm('Void this vendor credit? Any applied credit goes back onto the bill, a reversing entry is posted, and returned stock goes back on the shelf.', { danger: true }))) return;
        try {
            await API.post(`/vendor-credits/${id}/void`, {});
            toast('Vendor credit voided');
            App.navigate('#/vendor-credits');
        } catch (err) { toast(err.message, 'error'); }
    },

    _items: [],
    _accounts: [],
    _vendors: [],
    lineCount: 0,

    // `keepIds`: the accounts a replaced credit's lines already post to, kept
    // in the picker whatever their type or state (#745); the filter leaves
    // every other inactive account out
    async showForm(...keepIds) {
        const [vendors, items, accounts] = await Promise.all([
            API.get('/vendors?active_only=true'),
            API.get('/items?active_only=true'),
            API.get('/accounts'),
        ]);
        VendorCreditsPage._items = items;
        VendorCreditsPage._vendors = vendors;
        VendorCreditsPage._accounts = PurchaseAccounts.filter(accounts, ...keepIds);
        VendorCreditsPage.lineCount = 1;
        const classGroup = await classFormGroupHtml();

        const vendOpts = vendors.map(v => `<option value="${v.id}">${escapeHtml(v.name)}</option>`).join('');

        PendingFiles.reset();  // files attached before the first save (#881)
        openModal('New Vendor Credit', `
            <form id="vc-form" onsubmit="VendorCreditsPage.save(event)">
                <div class="form-grid">
                    <div class="form-group"><label>Vendor *</label>
                        <select name="vendor_id" required><option value="">Select...</option>${vendOpts}</select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Their credit note #</label>
                        <input name="ref_number" placeholder="optional"></div>
                    <div class="form-group"><label>Sales Tax Rate (%)</label>
                        <input name="tax_rate" type="number" step="0.0001" min="0" value="0" oninput="VendorCreditsPage.recalc()"></div>
                    ${classGroup}
                </div>
                <h3 style="margin:12px 0 8px;font-size:14px;">Credit Lines</h3>
                <table class="line-items-table">
                    <thead><tr><th scope="col">Item</th><th scope="col">Account</th><th scope="col">Description</th><th scope="col" class="col-qty">Qty</th><th scope="col" class="col-rate">Rate</th><th scope="col" class="col-amount">Amount ${hint('Enter the credit as a positive amount. It reduces what you owe this vendor, and you choose which bill it settles afterwards.', 'Amount')}</th></tr></thead>
                    <tbody id="vc-lines">${VendorCreditsPage.lineHtml(0)}</tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="VendorCreditsPage.addLine()">+ Add Line</button>
                <div class="invoice-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value" id="vc-subtotal">$0.00</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value" id="vc-tax">$0.00</span></div>
                    <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="vc-total">$0.00</span></div>
                </div>
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes"></textarea></div>
                ${PendingFiles.stripHtml()}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Vendor Credit</button>
                </div>
            </form>`, { onClose: () => PendingFiles.discard() });
        typeof LineOrder !== 'undefined' && LineOrder.attach('#vc-lines', { add: () => VendorCreditsPage.addLine(), changed: () => VendorCreditsPage.recalc(), remove: true });
    },

    lineHtml(idx) {
        const acctOpts = PurchaseAccounts.options(VendorCreditsPage._accounts);
        return `<tr data-vcline="${idx}">
                <td><select class="line-item" onchange="VendorCreditsPage.itemSelected(this)">${ItemQuickAdd.options(VendorCreditsPage._items)}</select></td>
                <td>${AccountQuickAdd.picker(`<select class="line-account" title="Blank: the item's expense account, else the vendor's default"><option value="">Item / vendor default</option>${acctOpts}</select>`, 'vendor-credit')}</td>
                <td><input class="line-desc"></td>
                <td><input class="line-qty" type="number" step="0.0001" value="1" oninput="VendorCreditsPage.recalc()"></td>
                <td><input class="line-rate money" type="number" step="0.0001" value="0" oninput="VendorCreditsPage.recalc()"></td>
                <td class="col-amount line-amount">$0.00</td>
            </tr>`;
    },

    addLine() {
        $('#vc-lines').insertAdjacentHTML('beforeend', VendorCreditsPage.lineHtml(VendorCreditsPage.lineCount++));
    },

    // Picking an item fills what it cost (the rate stayed 0 — W-M1).
    itemSelected(select) {
        if (ItemQuickAdd.selected(select, VendorCreditsPage._items, () => VendorCreditsPage.itemSelected(select), 'purchase')) return;
        const row = select.closest('tr');
        const item = VendorCreditsPage._items.find(i => i.id == select.value);
        if (item) {
            row.querySelector('.line-desc').value = item.description || item.name;
            row.querySelector('.line-rate').value = PurchaseLines.price(item);
        }
        VendorCreditsPage.recalc();
    },

    recalc() {
        let subtotal = 0;
        $$('#vc-lines tr').forEach(row => {
            const amount = PurchaseLines.lineAmount(row);
            subtotal += amount;
            const cell = row.querySelector('.line-amount');
            if (cell) cell.textContent = formatCurrency(amount);
        });
        // to the cent, half up, as the server works it out
        const tax = SalesLines.tax(subtotal, $('#vc-form [name="tax_rate"]')?.value);
        if ($('#vc-subtotal')) $('#vc-subtotal').textContent = formatCurrency(subtotal);
        if ($('#vc-tax')) $('#vc-tax').textContent = formatCurrency(tax);
        if ($('#vc-total')) $('#vc-total').textContent = formatCurrency(subtotal + tax);
        return PurchaseLines.cents(subtotal + tax);
    },

    // Edit from a report line (#689): the form filled in with the credit;
    // Save voids it (its applications given back to their bills) and posts
    // the new one in its place. What the form has no box for (the bill it
    // was for, the job) rides along on the form and goes back with it.
    async replace(id) {
        const c = await API.get(`/vendor-credits/${id}`);
        if (c.status === 'void') { toast('This vendor credit is void; there is nothing to change.', 'error'); return; }
        await VendorCreditsPage.showForm(...(c.lines || []).map(l => l.account_id));
        const form = $('#vc-form');
        if (!form) return;
        Replace.set(form, 'vendor_id', c.vendor_id);
        Replace.set(form, 'date', c.date);
        Replace.set(form, 'ref_number', c.ref_number || '');
        Replace.set(form, 'tax_rate', +((parseFloat(c.tax_rate) || 0) * 100).toFixed(4));
        Replace.set(form, 'class_id', c.class_id || '');
        Replace.set(form, 'notes', c.notes || '');
        if (c.original_bill_id) form.dataset.originalBillId = String(c.original_bill_id);
        if (c.job_id) form.dataset.jobId = String(c.job_id);
        $('#vc-lines').innerHTML = '';
        VendorCreditsPage.lineCount = 0;
        (c.lines || []).forEach(l => {
            VendorCreditsPage.addLine();
            const rows = $$('#vc-lines tr');
            const row = rows[rows.length - 1];
            if (l.item_id) row.querySelector('.line-item').value = String(l.item_id);
            if (l.account_id) row.querySelector('.line-account').value = String(l.account_id);
            row.querySelector('.line-desc').value = l.description || '';
            row.querySelector('.line-qty').value = Number(l.quantity);
            row.querySelector('.line-rate').value = Number(l.rate);
        });
        if (!(c.lines || []).length) VendorCreditsPage.addLine();
        VendorCreditsPage.recalc();
        Replace.mark(form, 'vendor_credit', id);
    },

    async save(e) {
        e.preventDefault();
        const form = e.target;
        if (!(await ZeroTotal.ask('Vendor Credit', VendorCreditsPage.recalc()))) return;
        if (VendorCreditsPage.recalc() <= 0) {
            toast('Enter the amount of the credit: a quantity and rate on at least one line.', 'error');
            return;
        }
        const vendor = VendorCreditsPage._vendors.find(v => v.id == form.vendor_id.value);
        const lines = [];
        let missing = 0;
        $$('#vc-lines tr').forEach((row, i) => {
            const acct = row.querySelector('.line-account')?.value;
            const itemId = ItemQuickAdd.itemId(row.querySelector('.line-item'));
            const item = itemId ? VendorCreditsPage._items.find(it => it.id == itemId) : null;
            const named = acct || (item && (item.track_inventory || item.expense_account_id)) || (vendor && vendor.default_expense_account_id);
            if (!missing && !named && PurchaseLines.lineAmount(row) > 0) missing = i + 1;
            lines.push({
                item_id: itemId,
                account_id: acct ? parseInt(acct) : null,
                description: row.querySelector('.line-desc')?.value || '',
                quantity: parseFloat(row.querySelector('.line-qty')?.value) || 1,
                rate: parseFloat(row.querySelector('.line-rate')?.value) || 0,
                line_order: i,
            });
        });
        if (missing) {
            toast(`Choose an account for line ${missing}: its item has none and the vendor has no default expense account.`, 'error');
            return;
        }
        if (!(await TxnWarn.ok(form))) return;
        if (!(await ClassWarn.ok(form))) return;
        try {
            const carried = {};
            if (form.dataset.originalBillId) carried.original_bill_id = parseInt(form.dataset.originalBillId);
            if (form.dataset.jobId) carried.job_id = parseInt(form.dataset.jobId);
            const saved = await API.post('/vendor-credits' + (typeof Replace === 'undefined' ? '' : Replace.suffix(form)), {
                ...carried,
                vendor_id: parseInt(form.vendor_id.value),
                date: form.date.value,
                ref_number: form.ref_number.value || null,
                tax_rate: (parseFloat(form.tax_rate.value) || 0) / 100,
                notes: form.notes.value || null,
                class_id: classIdFromForm(form),
                lines,
                pending_attachments: PendingFiles.ids(),
            });
            PendingFiles.saved();
            if ((typeof Replace !== 'undefined' && Replace.replacing(form))) toastPosted(`Vendor credit voided and replaced by vendor credit ${saved.credit_number || `#${saved.id}`}`);
            else toastPosted('Vendor credit created');
            // stock the return took below what was on hand (W-74): posted, and said
            for (const w of (saved && saved.warnings) || []) toast(w, 'warning');
            closeModal();
            App.navigate('#/vendor-credits');
        } catch (err) { toast(err.message, 'error'); }
    },

    async showApply(vcId) {
        const vc = await API.get(`/vendor-credits/${vcId}`);
        const bills = await fetchAllPages(`/bills?vendor_id=${vc.vendor_id}&open_only=true`);
        const open = bills.filter(b => b.status !== 'void' && b.status !== 'paid' && parseFloat(b.balance_due) > 0);

        let rows = open.map(b => `
            <tr>
                <td>${escapeHtml(b.bill_number)}</td>
                <td>${formatDate(b.date)}</td>
                <td class="amount">${formatCurrency(b.balance_due)}</td>
                <td><input type="number" step="any" class="vc-apply-amt money" data-bill="${b.id}" data-label="${escapeHtml(b.bill_number)}" data-balance="${b.balance_due}" value="0" style="width:90px;"></td>
            </tr>`).join('');
        if (!rows) rows = '<tr><td colspan="4">No open bills for this vendor. The credit stays on their account until there is one.</td></tr>';

        openModal(`Apply Credit ${escapeHtml(vc.credit_number)}`, `<div data-amount-form>
            <p style="margin-bottom:8px;">Credit remaining: <strong id="vc-apply-remaining" data-remaining="${vc.balance_remaining}">${formatCurrency(vc.balance_remaining)}</strong></p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Bill</th><th scope="col">Date</th><th scope="col" class="amount">Balance</th><th scope="col" class="amount">Apply</th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <div class="form-actions">
                <button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                <button class="btn btn-primary" onclick="VendorCreditsPage.doApply(${vcId})">Apply Credit</button>
            </div></div>`);
    },

    // Every row is checked before anything is sent (NEW-217, with the
    // credit memo's dialog: CreditApply in credit_memos.js); a refusal
    // mid-way says what was applied before it and reopens the dialog.
    async doApply(vcId) {
        const rows = CreditApply.rows($$('.vc-apply-amt'), $('#vc-apply-remaining'), 'Bill');
        if (!rows) return;
        const applied = [];
        for (const row of rows) {
            try {
                await API.post(`/vendor-credits/${vcId}/apply`, { bill_id: row.id, amount: row.amount });
                applied.push(row);
            } catch (err) {
                toast(CreditApply.failed(row, err, applied, 'bill'), 'error');
                await VendorCreditsPage.showApply(vcId);
                return;
            }
        }
        toast('Credit applied');
        closeModal();
        App.navigate('#/vendor-credits');
    },
};

// A credit line's Account cell adds an expense or cost of goods account
// (#485), on every line's picker and picked on its own line.
if (typeof AccountQuickAdd !== 'undefined') {
    AccountQuickAdd.register('vendor-credit', {
        types: AccountQuickAdd.PURCHASE_TYPES,
        compact: true,
        lines: '#vc-lines',
        chart: () => VendorCreditsPage._accounts,
        added: () => AccountQuickAdd.refillPurchase($$('#vc-lines select.line-account'), VendorCreditsPage._accounts),
    });
}
