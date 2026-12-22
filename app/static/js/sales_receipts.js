/**
 * Enter Sales Receipts — invoice + payment in one screen, for
 * point-of-sale style transactions where payment happens at the sale.
 * The list shows only receipts (invoices flagged is_sales_receipt);
 * regular invoices keep their own page.
 */
const SalesReceiptsPage = {
    // One receipt named on the screen (its window, its Void button, its
    // saved toast): a nonprofit's by its printed face, a Donation Receipt,
    // as the same receipt reads at its own address; any other company's
    // as before.
    docName() { return Terms.isNonprofit() ? 'Donation Receipt' : T('Sales Receipt'); }, // literal face
    voidLabel() { return Terms.isNonprofit() ? 'Void Donation Receipt' : 'Void Receipt'; }, // literal face

    async render() {
        // every receipt, the first page at once (#1647)
        const source = await listSource('/sales-receipts');
        const receipts = source.rows;
        return renderListPage({
            title: T('Sales Receipts'),
            headerHtml: `<button class="btn btn-primary" onclick="SalesReceiptsPage.showForm()">+ New ${T('Sales Receipt')}</button>`,
            filter: {
                id: 'sr-status-filter',
                options: [['paid', 'Paid'], ['void', 'Void']],
            },
            empty: Terms.text(`<p>No sales receipts yet. Use them for point-of-sale style sales where the customer pays on the spot.</p>
                <button class="btn btn-primary" onclick="SalesReceiptsPage.showForm()" style="margin-top:10px;">+ Enter your first sales receipt</button>`),
            columns: [
                { label: 'Sale #', key: 'invoice_number' },
                { label: T('Customer'), key: 'customer_name' },
                { label: 'Date', key: 'date' },
                { label: 'Status', key: 'status' },
                { label: 'Total', cls: 'amount', key: 'total' },
                'Actions'],
            sort: { id: 'sr-list' },
            items: receipts,
            source,
            row: sr => `<tr class="sr-row" data-status="${sr.status}" data-id="${Number(sr.id)}">
                    <td><strong>${escapeHtml(sr.invoice_number)}</strong></td>
                    <td>${escapeHtml(sr.customer_name || '')}</td>
                    <td>${formatDate(sr.date)}</td>
                    <td>${statusBadge(sr.status)}</td>
                    <td class="amount">${SalesLines.money(sr.total, sr.currency)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="SalesReceiptsPage.view(${sr.id})">View</button>
                    </td>
                </tr>`,
        });
    },

    async view(id) {
        const sr = await API.get(`/invoices/${id}`);
        const money = (v) => SalesLines.money(v, sr.currency);
        const linesHtml = sr.lines.map(l =>
            `<tr><td>${escapeHtml(l.description || '')}</td><td class="amount">${l.quantity}</td>
             <td class="amount">${SalesLines.rate(l.rate, sr.currency)}</td><td class="amount">${money(l.amount)}</td></tr>`
        ).join('');

        const payment = await SalesReceiptsPage._findPayment(sr);
        // Nonprofit: the acknowledgment route says whether this receipt is a
        // gift (money received on it by payments that are not void) and for
        // how much. The receipt's amount paid is not that: a credit applied
        // to the receipt raises it with no money received.
        let ack = null;
        if (Terms.isNonprofit() && sr.status !== 'void') {
            try { ack = await API.get(`/donors/gifts/invoice/${sr.id}/acknowledgment/preview`); } catch (e) { ack = null; }
        }
        const received = Terms.isNonprofit()
            ? (ack && ack.eligible ? Number(ack.document_paid || 0) : 0)
            : Number(sr.amount_paid || 0);

        openModal(`${SalesReceiptsPage.docName()} #${sr.invoice_number}`, `
            <div style="margin-bottom:12px;">
                <strong>${T('Customer')}:</strong> ${escapeHtml(sr.customer_name || '')}<br>
                ${sr.contact_name ? `<strong>Attn:</strong> ${escapeHtml(sr.contact_name)}<br>` : ''}
                <strong>Date:</strong> ${formatDate(sr.date)}<br>
                <strong>Status:</strong> ${statusBadge(sr.status)}<br>
                ${payment && payment.method ? `<strong>Payment Method:</strong> ${escapeHtml(payment.method)}<br>` : ''}
                ${payment && payment.check_number ? `<strong>Check #:</strong> ${escapeHtml(payment.check_number)}<br>` : ''}
                ${payment && payment.reference ? `<strong>Reference:</strong> ${escapeHtml(payment.reference)}<br>` : ''}
            </div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${linesHtml}</tbody>
            </table></div>
            <div class="invoice-totals">
                <div class="total-row"><span class="label">Subtotal</span><span class="value">${money(sr.subtotal)}</span></div>
                <div class="total-row"><span class="label">Tax</span><span class="value">${money(sr.tax_amount)}</span></div>
                <div class="total-row grand-total"><span class="label">Total</span><span class="value">${money(sr.total)}</span></div>
                ${sr.fair_value_amount ? `<div class="total-row"><span class="label">Fair value of goods/services${sr.fair_value_description ? ` (${escapeHtml(sr.fair_value_description)})` : ''}</span><span class="value">${money(sr.fair_value_amount)}</span></div>
                <div class="total-row"><span class="label">Deductible portion</span><span class="value">${money(Math.max(received - Number(sr.fair_value_amount), 0))}</span></div>` : ''}
            </div>
            ${sr.notes ? `<p style="margin-top:12px;color:var(--gray-500);">${escapeHtml(sr.notes)}</p>` : ''}
            ${InvoicesPage.attachmentsPanelHtml('invoice', sr.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('sales_receipt', sr.id)}
            <div class="form-actions">
                <button class="btn btn-secondary" onclick="window.open('/api/invoices/${sr.id}/pdf','_blank')">Save PDF</button>
                <button class="btn btn-secondary" onclick="window.open('/api/invoices/${sr.id}/print-preview','_blank')">Print</button>
                ${ack && ack.eligible ? `<button class="btn btn-secondary" onclick="window.open('/api/donors/gifts/invoice/${sr.id}/acknowledgment/pdf','_blank')">Acknowledgment (PDF)</button>
                <button class="btn btn-secondary" onclick="Donors.emailAcknowledgment('invoice', ${sr.id})">Email Acknowledgment</button>` : ''}
                ${sr.status !== 'void' ? `<button data-destructive class="btn btn-danger" onclick="SalesReceiptsPage.void(${sr.id})">${SalesReceiptsPage.voidLabel()}</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        // the receipt's files are its invoice's (a scan, or attached before saving, #881)
        InvoicesPage.loadAttachments('invoice', sr.id);
    },

    // A sales receipt is an invoice + its payment; the payment is found by
    // its allocation to this invoice.
    async _findPayment(sr) {
        try {
            const payments = await fetchAllPages(`/payments?customer_id=${sr.customer_id}`);
            return payments.find(p =>
                !p.is_voided && p.allocations.some(a => a.invoice_id === sr.id)
            ) || null;
        } catch (e) { return null; }
    },

    // Void = void the payment first (restores the invoice balance), then
    // void the invoice — same order the API requires for the two documents.
    async void(id) {
        // a nonprofit's receipt is a Donation Receipt, as it prints
        const doc = Terms.isNonprofit() ? 'Donation receipt' : 'Sales receipt';
        if (!(await askConfirm(`Void this ${doc.toLowerCase()}? Its payment and invoice will both be voided. This cannot be undone.`, { danger: true }))) return;
        try {
            const sr = await API.get(`/invoices/${id}`);
            const payment = await SalesReceiptsPage._findPayment(sr);
            if (payment) await API.post(`/payments/${payment.id}/void`);
            // A receipt brought in from QuickBooks Online is voided with its
            // payment; any other is voided here.
            const after = payment ? await API.get(`/invoices/${id}`) : sr;
            if (after.status !== 'void') await API.post(`/invoices/${id}/void`);
            toast(`${doc} voided`);
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    lineCount: 0,
    _customers: [],
    _walkInId: '',
    _items: [],

    async showForm() {
        const [customers, items, accounts, settings] = await Promise.all([
            API.get('/customers?active_only=true&tree=1'),
            API.get('/items?active_only=true'),
            API.get('/accounts'),
            API.get('/settings'),
        ]);
        const bankAccts = accounts.filter(a => a.bank_kind === 'bank');

        const sr = {
            date: todayISO(),
            tax_rate: (parseFloat(settings.default_tax_rate || '0') || 0) / 100,
            lines: [{ item_id: '', description: '', quantity: 1, rate: 0 }],
        };
        const classGroup = await classFormGroupHtml(null);
        // narrowed to the customer's jobs; a blank customer is the walk-in
        const jobGroup = await jobFormGroupHtml(null, 'sr-customer-select');
        // construction: a line's cost code and type (#1055)
        if (SalesReceiptsPage.costCells()) await SalesCost.load();

        SalesReceiptsPage.lineCount = sr.lines.length;
        SalesReceiptsPage._items = items;
        SalesReceiptsPage._customers = customers;

        // A counter sale needs no customer: left on the first choice it is
        // recorded against the built-in walk-in customer (S-c), which is
        // listed once, as that choice.
        const walkInId = String(settings.walk_in_customer_id || '');
        SalesReceiptsPage._walkInId = walkInId;
        const walkInLabel = Terms.isNonprofit() ? 'Anonymous Donor' : 'Walk-in Customer';
        const custOpts = customers.filter(c => String(c.id) !== walkInId)
            .map(c => `<option value="${c.id}">${escapeHtml(customerLabel(c))}</option>`).join('');
        // A blank Deposit To posts to Undeposited Funds (1200), named as
        // Receive Payment names it (#709).
        const undeposited = accounts.some(a => a.is_control && a.account_number === '1200');
        const blankDeposit = undeposited ? 'Undeposited Funds (deposit later)' : '--';
        // Settings' default deposit account (#734) is the first bank under
        // Undeposited Funds, which stays the opening choice; a company with
        // no Undeposited Funds account posts straight to a bank, so the box
        // starts on the default there.
        // "Deposit into these accounts" (#735) narrows the bank accounts.
        const depositBanks = typeof DepositAccounts !== 'undefined'
            ? DepositAccounts.defaultFirst(DepositAccounts.banks(bankAccts, null, null)) : bankAccts;
        const startBank = !undeposited && typeof DepositAccounts !== 'undefined' ? DepositAccounts.startId(depositBanks) : '';
        const bankOpts = depositBanks.map(a => `<option value="${a.id}"${String(a.id) === startBank ? ' selected' : ''}>${escapeHtml(a.name)}</option>`).join('');

        PendingFiles.reset();  // files attached before the first save (#881)
        openModal(Terms.text('Enter Sales Receipt'), `
            <form id="sales-receipt-form" onsubmit="SalesReceiptsPage.save(event)" data-amount-form>
                ${ScanHelper.scanRowHtml()}
                <div class="form-grid">
                    <div class="form-group"><label>${T('Customer')}</label>
                        <select name="customer_id" id="sr-customer-select" data-blank-customer="${walkInId || '__new__'}" onchange="SalesReceiptsPage.customerSelected(this.value)"><option value="">${walkInLabel}</option><option value="__new__">+ ${T('New Customer')}</option>${custOpts}</select>
                        <div id="sr-new-customer-form" style="display:none; margin-top:8px; padding:8px; border:1px solid var(--gray-300); border-radius:4px; background:var(--primary-light);">
                            <div style="font-weight:700; font-size:11px; margin-bottom:6px;">Quick Add ${T('Customer')}</div>
                            <input id="sr-new-cust-name" placeholder="Name *" aria-label="${T('Customer')} name" aria-required="true" style="width:100%; margin-bottom:4px;">
                            <input id="sr-new-cust-email" placeholder="Email" style="width:100%; margin-bottom:4px;">
                            <input id="sr-new-cust-phone" placeholder="Phone" style="width:100%; margin-bottom:4px;">
                            <div style="display:flex; gap:6px;">
                                <button type="button" class="btn btn-sm btn-primary" onclick="SalesReceiptsPage.saveNewCustomer()">Save</button>
                                <button type="button" class="btn btn-sm btn-secondary" onclick="SalesReceiptsPage.cancelNewCustomer()">Cancel</button>
                            </div>
                        </div></div>
                    <div class="form-group"><label for="sr-contact-select">Attn:</label>
                        <select name="contact_id" id="sr-contact-select">${SalesReceiptsPage.contactOptions('')}</select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${sr.date}"></div>
                    <div class="form-group"><label>Payment Method</label>
                        <select name="method">
                            <option value="">--</option>
                            <option>Cash</option><option>Check</option>
                            <option>Credit Card</option><option>ACH/EFT</option><option>Other</option>
                        </select></div>
                    <div class="form-group"><label>Check #</label>
                        <input name="check_number"></div>
                    <div class="form-group"><label>Reference</label>
                        <input name="reference"></div>
                    <div class="form-group"><label>Deposit To</label>
                        <select name="deposit_to_account_id">
                            <option value=""${undeposited ? ' data-choice' : ''}>${blankDeposit}</option>${bankOpts}</select></div>
                    ${classGroup}${jobGroup}${TaxExempt.switchHtml(false, 'SalesReceiptsPage.recalc()')}
                    ${currencyFormGroupsHtml(null, null)}
                    <div class="form-group"><label>Sales Tax Rate (%)</label>
                        <input name="tax_rate" type="number" step="0.0001" value="${+((sr.tax_rate || 0) * 100).toFixed(4)}"
                            oninput="SalesReceiptsPage.recalc()"></div>
                    ${Terms.isNonprofit() ? `
                    <div class="form-group full-width" style="border-top:1px solid var(--gray-200); padding-top:8px; margin-top:4px;">
                        <label>Goods or services provided in exchange? ${hint('Leave blank for a pure gift. The receipt states the deductible portion (IRS Pub. 1771).', 'Goods or services provided in exchange')}</label>
                        <div style="display:flex; gap:8px; flex-wrap:wrap;">
                            <input name="fair_value_amount" class="money" type="number" step="any" placeholder="Fair value ($)" style="width:140px;">
                            <input name="fair_value_description" maxlength="200" placeholder="e.g. gala dinner" style="flex:1; min-width:180px;">
                        </div>
                    </div>` : ''}
                </div>
                <h3 style="margin:16px 0 8px; font-size:14px; color:var(--gray-600);">Line Items</h3>
                <table class="line-items-table">
                    <thead><tr>
                        <th scope="col">Item</th><th scope="col">Description</th>${SalesReceiptsPage.costCells() ? SalesCost.headHtml() : ''}<th scope="col" class="col-qty">Qty</th>
                        <th scope="col" class="col-rate">Rate</th><th scope="col" title="Sales tax applies to this line">Tax</th><th scope="col" class="col-amount">Amount</th><th scope="col" class="col-actions"></th>
                    </tr></thead>
                    <tbody id="sr-lines">
                        ${sr.lines.map((l, i) => SalesReceiptsPage.lineRowHtml(i, l, items)).join('')}
                    </tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="SalesReceiptsPage.addLine()">+ Add Line</button>
                <div class="invoice-totals" id="sr-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value" id="sr-subtotal">$0.00</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value" id="sr-tax">$0.00</span></div>
                    <div class="total-row grand-total"><span class="label">Total Received</span><span class="value" id="sr-total">$0.00</span></div>
                </div>
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes"></textarea></div>
                ${PendingFiles.stripHtml()}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="ScanHelper.discard(); closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save ${T('Sales Receipt')}</button>
                </div>
            </form>`, { onClose: () => PendingFiles.discard() });
        typeof LineOrder !== 'undefined' && LineOrder.attach('#sr-lines', { add: () => SalesReceiptsPage.addLine(), changed: () => SalesReceiptsPage.recalc() });
        // the totals carry the receipt's currency; follow a change of it
        $('#sales-receipt-form [name="currency"]')?.addEventListener('change', () => SalesReceiptsPage.recalc());
        // the Tax exempt switch follows a change of job (#864)
        TaxExempt.watchJob($('#sales-receipt-form'), () => SalesReceiptsPage.recalc());
        SalesReceiptsPage.recalc();
        ScanHelper.wire(SalesReceiptsPage._applyScan, SalesReceiptsPage._applyScanField,
            SalesReceiptsPage._scanFieldTarget);
    },

    // Where each canvas field lands — the canvas outlines these inputs in
    // the field's color so the form doubles as the legend. Mirrors
    // _applyScanField below.
    _scanFieldTarget(fieldKey) {
        const form = $('#sales-receipt-form');
        if (!form) return null;
        const row = document.querySelector('#sr-lines tr');
        if (fieldKey === 'date') return form.querySelector('[name="date"]');
        if (fieldKey === 'merchant') {
            const nameInput = $('#sr-new-cust-name');
            if (nameInput && nameInput.offsetParent) return nameInput;  // new-customer form open
            return row && row.querySelector('.line-desc');
        }
        if (fieldKey === 'total' || fieldKey === 'subtotal') return row && row.querySelector('.line-rate');
        if (fieldKey === 'tax') return form.querySelector('[name="tax_rate"]');
        return null;
    },

    // Box-to-fix canvas: apply one re-read field into the form.
    // Returns nothing when the value landed, {error} when it was refused, or
    // {note} when it landed with a remark (the canvas shows either).
    _applyScanField(fieldKey, value, meta) {
        const form = $('#sales-receipt-form');
        if (!form) return;
        const row = document.querySelector('#sr-lines tr');
        if (fieldKey === 'date') {
            form.querySelector('[name="date"]').value = value;
        } else if (fieldKey === 'merchant') {
            const nameInput = $('#sr-new-cust-name');
            if (nameInput) nameInput.value = value;
            const desc = row && row.querySelector('.line-desc');
            if (desc) desc.value = value;
        } else if (fieldKey === 'total' || fieldKey === 'subtotal') {
            if (row) {
                const rate = row.querySelector('.line-rate');
                if (rate) rate.value = parseFloat(value).toFixed(2);
            }
        } else if (fieldKey === 'tax') {
            const rate = row && row.querySelector('.line-rate');
            const sub = rate ? parseFloat(rate.value) : 0;
            const taxInput = form.querySelector('[name="tax_rate"]');
            const r = ScanHelper.taxPercent(value, sub, meta && meta.text);
            if (r.error) { SalesReceiptsPage.recalc(); return { error: r.error }; }
            if (taxInput) taxInput.value = r.pct;
            SalesReceiptsPage.recalc();
            return { note: `— tax rate set to ${r.pct}%.` };
        }
        SalesReceiptsPage.recalc();
    },

    _applyScan(result) {
        const form = $('#sales-receipt-form');
        if (!form) return;
        if (result.date) form.querySelector('[name="date"]').value = result.date;

        const merchant = result.merchant && result.merchant.value;
        const sel = $('#sr-customer-select');
        if (merchant && sel) {
            const match = SalesReceiptsPage._customers.find(c =>
                c.name && c.name.toLowerCase() === merchant.toLowerCase());
            if (match) {
                sel.value = match.id;
            } else {
                const nameInput = $('#sr-new-cust-name');
                if (nameInput) nameInput.value = merchant;
                const statusEl = $('#scan-status');
                if (statusEl) {
                    statusEl.textContent = `Detected: ${merchant} — select from the list or add new.`;
                }
            }
        }

        const total = parseFloat(result.total || '0');
        if (total > 0) {
            const row = document.querySelector('#sr-lines tr');
            if (row) {
                const rateInput = row.querySelector('.line-rate');
                const descInput = row.querySelector('.line-desc');
                if (rateInput) {
                    // Tax-split rule (spec §6.4): line = subtotal, tax rate
                    // populated, so the saved total matches the receipt.
                    if (result.tax_detected && result.subtotal && parseFloat(result.subtotal) > 0) {
                        rateInput.value = parseFloat(result.subtotal).toFixed(2);
                        const taxRate = (parseFloat(result.tax) / parseFloat(result.subtotal)) * 100;
                        const taxInput = form.querySelector('[name="tax_rate"]');
                        if (taxInput) taxInput.value = +taxRate.toFixed(4);
                    } else {
                        rateInput.value = total.toFixed(2);
                    }
                }
                if (descInput && merchant) descInput.value = merchant;
                SalesReceiptsPage.recalc();
            }
        }
    },

    customerSelected(customerId) {
        setTimeout(() => SalesReceiptsPage.recalc(), 0);
        const contactSel = $('#sr-contact-select');
        if (contactSel) contactSel.innerHTML = SalesReceiptsPage.contactOptions(customerId);
        const form = $('#sr-new-customer-form');
        if (!form) return;
        form.style.display = customerId === '__new__' ? 'block' : 'none';
    },

    // The contacts the receipt's customer has, for its Attn picker (#1231);
    // left blank, the walk-in customer's.
    contactOptions(customerId) {
        if (typeof ContactsPanel === 'undefined') return '<option value="">None</option>';
        const owner = customerId === '' ? (SalesReceiptsPage._walkInId || '') : customerId;
        return ContactsPanel.contactOptions(SalesReceiptsPage._customers, owner, '');
    },

    async saveNewCustomer() {
        const name = $('#sr-new-cust-name').value.trim();
        if (!name) { toast(`${T('Customer')} name is required`, 'error'); return; }
        try {
            const cust = await API.post('/customers', {
                name, email: $('#sr-new-cust-email').value.trim() || null,
                phone: $('#sr-new-cust-phone').value.trim() || null,
            });
            SalesReceiptsPage._customers.push(cust);
            const sel = $('#sr-customer-select');
            const opt = document.createElement('option');
            opt.value = cust.id; opt.textContent = cust.name; opt.selected = true;
            sel.appendChild(opt);
            const contactSel = $('#sr-contact-select');
            if (contactSel) contactSel.innerHTML = SalesReceiptsPage.contactOptions(cust.id);
            $('#sr-new-customer-form').style.display = 'none';
            toast(`${T('Customer')} "${cust.name}" created`);
        } catch (err) { toast(err.message, 'error'); }
    },

    cancelNewCustomer() {
        $('#sr-new-customer-form').style.display = 'none';
        $('#sr-customer-select').value = '';
        const contactSel = $('#sr-contact-select');
        if (contactSel) contactSel.innerHTML = SalesReceiptsPage.contactOptions('');
    },

    // The line's cost code and type cells (#1055), the shared helper in
    // utils.js; a bare page without it draws none.
    costCells() { return typeof SalesCost !== 'undefined'; },

    lineRowHtml(idx, line, items) {
        return `<tr data-line="${idx}"${SalesReceiptsPage.costCells() ? ' ' + SalesCost.dataAttrs(line) : ''}>
            <td><select class="line-item" onchange="SalesReceiptsPage.itemSelected(${idx})">
                ${ItemQuickAdd.options(items, line.item_id)}</select></td>
            <td><input class="line-desc" value="${escapeHtml(line.description || '')}"></td>
            ${SalesReceiptsPage.costCells() ? SalesCost.cellHtml(line) : ''}
            <td><input class="line-qty" type="number" step="0.0001" value="${line.quantity || 1}" oninput="SalesReceiptsPage.recalc()">${SalesLines.onHandHtml(line.item_id, items)}</td>
            <td><input class="line-rate money" type="number" step="0.0001" min="0" value="${Number(line.rate) || 0}" oninput="SalesReceiptsPage.recalc()"></td>
            <td style="text-align:center"><input type="checkbox" class="line-taxable" title="Sales tax applies to this line" ${TaxDefault.checked(line)} onchange="SalesReceiptsPage.recalc()"></td>
            <td class="col-amount line-amount">${formatCurrency((line.quantity||1) * (line.rate||0))}</td>
            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="SalesReceiptsPage.removeLine(${idx})">X</button></td>
        </tr>`;
    },

    addLine() {
        const tbody = $('#sr-lines');
        const idx = SalesReceiptsPage.lineCount++;
        tbody.insertAdjacentHTML('beforeend', SalesReceiptsPage.lineRowHtml(idx, {}, SalesReceiptsPage._items));
        SalesReceiptsPage.recalc();
    },

    removeLine(idx) {
        const row = $(`[data-line="${idx}"]`);
        // the shared Remove line: names follow, and the keyboard stays on the form
        if (!row || !LineOrder.removeLine(row, () => SalesReceiptsPage.recalc())) SalesReceiptsPage.recalc();
    },

    itemSelected(idx) {
        const row = $(`[data-line="${idx}"]`);
        if (row && ItemQuickAdd.selected(row.querySelector('.line-item'), SalesReceiptsPage._items, () => SalesReceiptsPage.itemSelected(idx))) return;
        if (row) SalesLines.showOnHand(row, SalesReceiptsPage._items);
        if (row && SalesLines.fillFromItem(row, SalesReceiptsPage._items)) SalesReceiptsPage.recalc();
    },

    recalc() {
        TaxExempt.enforce(SalesReceiptsPage._customers, $('#sr-customer-select')?.value, $('#sr-lines'), $('#sales-receipt-form'));
        // the cost code and type show while a job is chosen (#1055)
        if (SalesReceiptsPage.costCells()) SalesCost.sync($('#sales-receipt-form'), $('#sr-lines'));
        const cur = $('#sales-receipt-form [name="currency"]')?.value;
        const t = SalesLines.totals($('#sr-lines'), $('#sales-receipt-form [name="tax_rate"]')?.value, cur);
        SalesLines.show(t, ['sr-subtotal', 'sr-tax', 'sr-total'], cur);
        return t;
    },

    async save(e) {
        e.preventDefault();
        const form = e.target;
        if (form.customer_id.value === '__new__') {
            toast(`Save the new ${T('customer')} first, or pick one from the list`, 'error');
            return;
        }
        const lines = [];
        $$('#sr-lines tr').forEach((row, i) => {
            lines.push({
                item_id: ItemQuickAdd.itemId(row.querySelector('.line-item')),
                description: row.querySelector('.line-desc')?.value || '',
                quantity: parseFloat(row.querySelector('.line-qty')?.value) || 1,
                is_taxable: row.querySelector('.line-taxable') ? row.querySelector('.line-taxable').checked : null,
                rate: parseFloat(row.querySelector('.line-rate')?.value) || 0,
                ...(SalesReceiptsPage.costCells() ? SalesCost.fromRow(row, form) : {}),
                line_order: i,
            });
        });

        const data = {
            // blank = the walk-in customer, chosen by the server
            customer_id: form.customer_id.value ? parseInt(form.customer_id.value) : null,
            date: form.date.value,
            method: form.method.value || null,
            check_number: form.check_number.value || null,
            reference: form.reference.value || null,
            deposit_to_account_id: form.deposit_to_account_id.value ? parseInt(form.deposit_to_account_id.value) : null,
            class_id: classIdFromForm(form),
            job_id: jobIdFromForm(form),
            tax_exempt: TaxExempt.value(form),
            ...currencyPayloadFromForm(form),
            tax_rate: (parseFloat(form.tax_rate.value) || 0) / 100,
            notes: form.notes.value || null,
            ...(typeof ContactsPanel === 'undefined' ? {} : ContactsPanel.contactPayload(form)),
            fair_value_amount: form.fair_value_amount && form.fair_value_amount.value ? parseFloat(form.fair_value_amount.value) : null,
            fair_value_description: form.fair_value_description ? (form.fair_value_description.value || null) : null,
            lines,
        };

        // the receipt by its own name: a nonprofit's donation receipt (as
        // said, not reworded), a business's sales receipt as before
        if (!(await ZeroTotal.ask(SalesReceiptsPage.docName(), SalesReceiptsPage.recalc().total, Terms.isNonprofit()))) return;
        if (!(await TxnWarn.ok(form))) return;
        if (!(await ClassWarn.ok(form))) return;
        try {
            const result = await API.post('/sales-receipts', { ...data, pending_attachments: PendingFiles.ids() });
            PendingFiles.saved();
            await ScanHelper.attachAfterSave('invoice', result.invoice.id);
            toastPosted(`${SalesReceiptsPage.docName()} #${result.invoice.invoice_number} recorded`);
            // a stock item sold past what is on hand (#642): posted, and said
            for (const w of (result && result.warnings) || []) toast(w, 'warning');
            App.refresh();
        } catch (err) { AmountProblem.show(form, err, { fair_value_amount: ['Fair value'] }); toast(err.message, 'error'); }
    },
};

// Top-level const creates no window property — the topbar's
// data-action dispatch (bootstrap.js callByPath) needs this export.
window.SalesReceiptsPage = SalesReceiptsPage;
