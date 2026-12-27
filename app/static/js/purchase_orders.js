/**
 * Purchase Orders — vendor-facing non-posting documents
 * Feature 6: CRUD + convert to bill
 */
const PurchaseOrdersPage = {
    // The status badge. A commitment that is sent reads "Issued" in
    // construction mode, as the form and the Issue button say.
    statusBadge(status) {
        const label = Terms.isConstruction() && status === 'sent' ? 'Issued' : status;
        return `<span class="badge badge-${status}">${label}</span>`;
    },

    async render() {
        if (Terms.isConstruction()) await TradePackages.load();
        // every purchase order, the first page at once (#1647)
        const source = await listSource('/purchase-orders');
        const pos = source.rows;
        // Construction shows a commitment's type and its package; a business
        // company keeps today's columns.
        const con = Terms.isConstruction();
        const columns = [
            { label: '#', key: 'po_number' },
            { label: 'Vendor', key: 'vendor_name' },
            ...(con ? [{ label: 'Type', key: 'commitment_type' }, { label: 'Package', key: 'trade_package_name' }] : []),
            { label: 'Date', key: 'date' },
            { label: 'Status', key: 'status' },
            { label: 'Total', cls: 'amount', key: 'total' },
            'Actions'];
        return renderListPage({
            title: 'Purchase Orders',
            headerHtml: `<button class="btn btn-primary" onclick="PurchaseOrdersPage.showForm()">+ New PO</button>`,
            empty: '<p>No purchase orders yet</p>',
            columns,
            sort: { id: 'po-list' },
            items: pos,
            source,
            row: po => `<tr data-id="${Number(po.id)}">
                    <td><strong>${escapeHtml(po.po_number)}</strong></td>
                    <td>${escapeHtml(po.vendor_name || '')}</td>
                    ${con ? `<td>${po.commitment_type === 'subcontract' ? 'Subcontract' : 'Purchase order'}</td>` : ''}
                    ${con ? `<td>${escapeHtml(po.trade_package_name || '—')}</td>` : ''}
                    <td>${formatDate(po.date)}</td>
                    <td>${PurchaseOrdersPage.statusBadge(po.status)}</td>
                    <td class="amount">${formatCurrency(po.total)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="PurchaseOrdersPage.view(${po.id})">View</button>
                        <button class="btn btn-sm btn-secondary" onclick="PurchaseOrdersPage.showForm(${po.id})">Edit</button>
                        ${con ? rowAction('Issue', `PurchaseOrdersPage.issue(${po.id})`, { cls: 'btn-primary', attrs: 'title="Issue it to the vendor; it then counts as bought and committed"', off: PurchaseOrdersPage.issueOff(po) }) : ''}
                        ${con ? rowAction('Sub pay app', `PurchaseOrdersPage.subPayApp(${po.id})`, { cls: 'btn-primary', off: PurchaseOrdersPage.closedOff(po) })
                            : rowAction('To Bill', `PurchaseOrdersPage.convertToBill(${po.id})`, { cls: 'btn-primary', off: PurchaseOrdersPage.closedOff(po) })}
                        ${con ? rowAction('Release retainage', `PurchaseOrdersPage.releaseRetainage(${po.id})`, { off: po.retainage_pct || Number(po.retainage_released) ? '' : 'This purchase order holds no retainage' }) : ''}
                    </td>
                </tr>`,
        });
    },

    // Why a row's Issue, Sub pay app or To Bill is unavailable ('' when it
    // is not), said on the grayed button (#1647). The construction-only
    // buttons are left out of a company that is not construction.
    issueOff(po) {
        if (po.status === 'draft') return '';
        return po.status === 'closed' ? 'This purchase order is closed' : 'This purchase order is already issued';
    },
    closedOff(po) {
        return po.status === 'closed' ? 'This purchase order is closed' : '';
    },

    // A purchase order is for sending: View shows it, Save PDF and Print
    // make the copy the vendor gets (it could be made and billed, but never
    // seen or sent — W-L19).
    async view(id) {
        const po = await API.get(`/purchase-orders/${id}`);
        // In construction a commitment's lines are its schedule of values —
        // scheduled value, billed to date and what remains.
        const con = Terms.isConstruction();
        const head = con
            ? `<tr><th scope="col">Description</th><th scope="col" class="amount">Scheduled value</th><th scope="col" class="amount">Billed to date</th><th scope="col" class="amount">Remaining</th></tr>`
            : `<tr><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr>`;
        const linesHtml = po.lines.map(l => {
            if (con) {
                const rem = (Number(l.amount) || 0) - (Number(l.billed_amount) || 0);
                return `<tr><td>${escapeHtml(l.description || '')}</td>
                    <td class="amount">${formatCurrency(l.amount)}</td>
                    <td class="amount">${formatCurrency(l.billed_amount)}</td>
                    <td class="amount">${formatCurrency(rem)}</td></tr>`;
            }
            return `<tr><td>${escapeHtml(l.description || '')}</td><td class="amount">${l.quantity}</td>
             <td class="amount">${formatCurrency(l.rate)}</td><td class="amount">${formatCurrency(l.amount)}</td></tr>`;
        }).join('');
        const conMeta = con ? `<br><strong>Type:</strong> ${po.commitment_type === 'subcontract' ? 'Subcontract' : 'Purchase order'}${po.trade_package_name ? ` · <strong>Package:</strong> ${escapeHtml(po.trade_package_name)}` : ''}${(po.retainage_pct !== null && po.retainage_pct !== undefined) ? ` · <strong>Retainage:</strong> ${po.retainage_pct}%` : ''}` : '';
        openModal(`Purchase Order ${po.po_number}`, `
            <div style="margin-bottom:12px;">
                <strong>Vendor:</strong> ${escapeHtml(po.vendor_name || '')}<br>
                ${po.contact_name ? `<strong>Attn:</strong> ${escapeHtml(po.contact_name)}<br>` : ''}
                <strong>Date:</strong> ${formatDate(po.date)}<br>
                ${po.expected_date ? `<strong>Expected:</strong> ${formatDate(po.expected_date)}<br>` : ''}
                <strong>Status:</strong> ${PurchaseOrdersPage.statusBadge(po.status)}${conMeta}
                ${PurchaseOrdersPage.fillsInvoiceHtml(po)}
            </div>
            <div class="table-container"><table>
                <thead>${head}</thead>
                <tbody>${linesHtml}</tbody>
            </table></div>
            <div class="invoice-totals">
                <div class="total-row"><span class="label">Subtotal</span><span class="value">${formatCurrency(po.subtotal)}</span></div>
                ${Number(po.tax_amount) ? `<div class="total-row"><span class="label">Tax</span><span class="value">${formatCurrency(po.tax_amount)}</span></div>` : ''}
                <div class="total-row grand-total"><span class="label">Total</span><span class="value">${formatCurrency(po.total)}</span></div>
            </div>
            ${po.notes ? `<p style="margin-top:12px;color:var(--gray-500);">${escapeHtml(po.notes)}</p>` : ''}
            ${InvoicesPage.attachmentsPanelHtml('purchase_order', po.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('purchase_order', po.id)}
            <div class="form-actions">
                <button class="btn btn-secondary" onclick="window.open('/api/purchase-orders/${po.id}/pdf','_blank')">Save PDF</button>
                <button class="btn btn-secondary" onclick="window.open('/api/purchase-orders/${po.id}/print-preview','_blank')">Print</button>
                <button class="btn btn-secondary" onclick="PurchaseOrdersPage.emailPO(${po.id})">Email</button>
                ${con && po.status === 'draft' ? `<button class="btn btn-primary" onclick="PurchaseOrdersPage.issue(${po.id})">Issue</button>` : ''}
                ${con && po.status !== 'closed' ? `<button class="btn btn-primary" onclick="PurchaseOrdersPage.subPayApp(${po.id})">Sub pay app</button>` : (po.status !== 'closed' ? `<button class="btn btn-primary" onclick="PurchaseOrdersPage.convertToBill(${po.id})">To Bill</button>` : '')}
                ${con && (po.retainage_pct || Number(po.retainage_released)) ? `<button class="btn btn-secondary" onclick="PurchaseOrdersPage.releaseRetainage(${po.id}, true)">Release retainage</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        InvoicesPage.loadAttachments('purchase_order', po.id);
    },

    // Email the purchase order PDF to the vendor by the estimate's path
    // (same address checks and Recent sends log). The vendor's contacts
    // that receive invoices and estimates start in the CC box (#1231);
    // either box can be changed.
    async emailPO(id) {
        const po = await API.get(`/purchase-orders/${id}`);
        const sendTo = await ContactsPanel.sendTo(po.vendor_id, 'purchase_order', 'vendors');
        openModal('Email Purchase Order', `
            <form onsubmit="PurchaseOrdersPage.sendEmail(event, ${id})" data-sends-email>
                <div class="form-grid">
                    <div class="form-group full-width"><label for="po-email-recipient">Recipient Email *</label>
                        <input id="po-email-recipient" name="recipient" type="email" required value="${escapeHtml(sendTo.to)}"></div>
                    <div class="form-group"><label for="po-email-cc">CC ${hint('Optional. Separate addresses with commas.', 'CC')}</label>
                        <input id="po-email-cc" name="cc" placeholder="office@example.com" value="${escapeHtml(sendTo.cc)}"></div>
                    <div class="form-group"><label for="po-email-bcc">BCC ${hint('Optional. Hidden from the recipient.', 'BCC')}</label>
                        <input id="po-email-bcc" name="bcc" placeholder="books@example.com"></div>
                    <div class="form-group full-width"><label for="po-email-subject">Subject</label>
                        <input id="po-email-subject" name="subject" placeholder="Purchase Order #${escapeHtml(po.po_number)}"></div>
                    <div class="form-group full-width"><label for="po-email-message">Message ${hint('Appears at the top of the email, above the attached PDF.', 'Message')}</label>
                        <textarea id="po-email-message" name="message"></textarea></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Send Email</button>
                </div>
            </form>`);
    },

    async sendEmail(e, id) {
        e.preventDefault();
        const form = e.target;
        try {
            const res = await API.post(`/purchase-orders/${id}/email`, {
                recipient: form.recipient.value,
                cc: form.cc.value.trim() || null,
                bcc: form.bcc.value.trim() || null,
                subject: form.subject.value.trim() || null,
                message: form.message.value,
            });
            // a copy the mail server refused is said with it
            toast(res && res.note ? `Purchase order emailed. ${res.note}` : 'Purchase order emailed',
                res && res.note ? 'warning' : 'success');
            closeModal();
        } catch (err) { toast(err.message, 'error'); }
    },

    // "Fills Invoice #1042" (#986): the customer invoice this order was
    // bought for, opening it; × clears the link (hidden for a read-only or
    // accountant sign-in). Nothing when it fills none.
    fillsInvoiceHtml(po) {
        if (!po.invoice_id) return '';
        const inv = Number(po.invoice_id);
        const num = escapeHtml(po.invoice_number || String(inv));
        return `<br><span id="po-fills-invoice"><strong>Fills ${T('Invoice')}</strong> <a href="#" onclick="InvoicesPage.view(${inv}); return false;">#${num}</a>
            <button type="button" data-write class="btn btn-sm btn-danger" aria-label="Unlink ${T('invoice')} ${num}" title="Unlink" onclick="PurchaseOrdersPage.unlinkInvoice(${Number(po.id)}, ${inv})" style="padding:0 4px; font-size:10px;">×</button></span>`;
    },

    async unlinkInvoice(poId, invId) {
        try {
            await API.del(`/invoices/${invId}/purchase-orders/${poId}`);
            toast(`${T('Invoice')} unlinked`);
            PurchaseOrdersPage.view(poId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The invoices the form's Fills invoice picker offers (#986): every one
    // not void and not a sales receipt, newest first as the list comes, and
    // always the one the order already fills.
    fillableInvoices(invoices, currentId = null) {
        return (invoices || []).filter(i =>
            (i.status !== 'void' && !i.is_sales_receipt) || (currentId && String(i.id) === String(currentId)));
    },

    fillsInvoiceOptions(invoices, po) {
        const list = PurchaseOrdersPage.fillableInvoices(invoices, po.invoice_id);
        const opts = list.map(i => `<option value="${Number(i.id)}" ${String(po.invoice_id) === String(i.id) ? 'selected' : ''}>#${escapeHtml(i.invoice_number)}${i.customer_name ? ` · ${escapeHtml(i.customer_name)}` : ''}</option>`);
        // filled from an invoice older than the list's page: still offered
        if (po.invoice_id && !list.some(i => String(i.id) === String(po.invoice_id))) {
            opts.unshift(`<option value="${Number(po.invoice_id)}" selected>#${escapeHtml(po.invoice_number || String(po.invoice_id))}</option>`);
        }
        return ['<option value="">None</option>'].concat(opts).join('');
    },

    // The box that finds an invoice older than the list's page (#1848): by
    // its number or its customer's name.
    async findInvoices(q) {
        const rows = await API.get(`/invoices?is_sales_receipt=false&search=${encodeURIComponent(q)}&limit=${FindOlder.FOUND}`);
        return PurchaseOrdersPage.fillableInvoices(rows).map(i => ({
            value: i.id, label: `#${i.invoice_number}${i.customer_name ? ` · ${i.customer_name}` : ''}`,
        }));
    },

    // Issue a draft commitment (draft -> sent): until it is issued it is in no
    // Buyout, committed or commitment-status figure.
    async issue(id) {
        try {
            await API.put(`/purchase-orders/${id}`, { status: 'sent' });
            toast('Commitment issued');
            closeModal();
            App.navigate('#/purchase-orders');
        } catch (err) { toast(err.message, 'error'); }
    },

    _items: [],
    lineCount: 0,

    // preset: fields a new order starts with; Create PO on an invoice passes
    // { invoice_id } (#986) so the order is linked when it is saved, and the
    // save goes back to that invoice.
    async showForm(id = null, preset = null) {
        const [vendors, items, invoices] = await Promise.all([
            API.get('/vendors'),
            API.get('/items?active_only=true'),
            API.get('/invoices?is_sales_receipt=false').catch(() => []),
        ]);
        PurchaseOrdersPage._backToInvoice = (!id && preset && preset.invoice_id) || null;
        PurchaseOrdersPage._items = items;

        // A supplier's tax is not the company's selling rate: a new PO
        // starts at 0% (it pre-filled 8.25%, and the tax then landed on
        // Sales Tax Payable — W-H5, F9).
        let po = {
            vendor_id: '',
            date: todayISO(),
            expected_date: '',
            ship_to: '',
            contact_id: null,
            tax_rate: 0,
            notes: '',
            commitment_type: 'po',
            trade_package_id: null,
            retainage_pct: null,
            scope_notes: '',
            invoice_id: null,
            lines: [],
            ...(preset || {}),
        };
        if (id) po = await API.get(`/purchase-orders/${id}`);
        if (id) await ItemQuickAdd.hold(items, po.lines);  // an item made inactive since stays on its line
        if (po.lines.length === 0) po.lines = [{ item_id: '', description: '', quantity: 1, rate: 0 }];
        PurchaseOrdersPage.lineCount = po.lines.length;
        PurchaseOrdersPage._vendors = vendors;

        if (Terms.isConstruction()) await TradePackages.load();
        const jobGroup = await jobFormGroupHtml(po.job_id || null);
        await CostCodes.load();
        await CostTypes.load();
        // Inactive vendors stay off the picker, except the one this PO names.
        const vendorOpts = vendors
            .filter(v => v.is_active !== false || v.id == po.vendor_id)
            .map(v => `<option value="${v.id}" ${po.vendor_id==v.id?'selected':''}>${escapeHtml(v.name)}</option>`).join('');

        PendingFiles.reset();  // files attached before the first save (#881)
        openModal(id ? 'Edit Purchase Order' : 'New Purchase Order', `
            <form id="po-form" onsubmit="PurchaseOrdersPage.save(event, ${id})">
                <div class="form-grid">
                    <div class="form-group"><label>Vendor *</label>
                        <select name="vendor_id" required onchange="PurchaseOrdersPage.vendorSelected()"><option value="">Select...</option>${vendorOpts}</select></div>
                    <div class="form-group"><label for="po-contact-select">Attn:</label>
                        <select name="contact_id" id="po-contact-select">${PurchaseOrdersPage.contactOptions(po.vendor_id, po.contact_id, po.contact_name)}</select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${po.date}"></div>
                    <div class="form-group"><label>Expected Date</label>
                        <input name="expected_date" type="date" value="${po.expected_date || ''}"></div>
                    <div class="form-group"><label>Sales Tax Rate (%)</label>
                        <input name="tax_rate" type="number" step="0.0001" min="0" value="${+((po.tax_rate || 0) * 100).toFixed(4)}"
                            oninput="PurchaseOrdersPage.recalc()"
                            title="Sales tax the vendor charges, if any. It becomes part of what the goods cost."></div>
                    ${jobGroup}
                    <div class="form-group"><label for="po-invoice-id">Fills ${T('invoice')}</label>
                        ${FindOlder.boxHtml('po-invoice-id', 'fillsInvoice', invoices.length >= FindOlder.PAGE, Terms.text('Find an invoice by number or customer'))}
                        <select name="invoice_id" id="po-invoice-id" title="The customer ${T('invoice')} this order was bought for. A reference only: nothing posts.">${PurchaseOrdersPage.fillsInvoiceOptions(invoices, po)}</select></div>
                    ${PurchaseOrdersPage.commitmentFieldsHtml(po)}
                </div>
                ${PurchaseOrdersPage.vendorNoteHtml(po)}
                <h3 style="margin:12px 0 8px;font-size:14px;">Line Items</h3>
                <table class="line-items-table">
                    <thead><tr><th scope="col">Item</th><th scope="col">Description</th>${CostCodes.headHtml()}${CostTypes.headHtml()}<th scope="col" class="col-qty">Qty</th><th scope="col" class="col-rate">Rate</th><th scope="col" class="col-amount">Amount</th></tr></thead>
                    <tbody id="po-lines">
                        ${po.lines.map((l, i) => PurchaseOrdersPage.lineHtml(i, l, items)).join('')}
                    </tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="PurchaseOrdersPage.addLine()">+ Add Line</button>
                <div class="invoice-totals" id="po-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value" id="po-subtotal">$0.00</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value" id="po-tax">$0.00</span></div>
                    <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="po-total">$0.00</span></div>
                </div>
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes">${escapeHtml(po.notes || '')}</textarea></div>
                ${id ? '' : PendingFiles.stripHtml()}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Purchase Order</button>
                </div>
            </form>`, { onClose: () => PendingFiles.discard() });
        typeof LineOrder !== 'undefined' && LineOrder.attach('#po-lines', { add: () => PurchaseOrdersPage.addLine(), changed: () => PurchaseOrdersPage.recalc(), remove: true });
        PurchaseOrdersPage.recalc();
    },

    lineHtml(idx, line, items) {
        return `<tr data-poline="${idx}" data-line-id="${line.id || ''}">
            <td><select class="line-item" onchange="PurchaseOrdersPage.itemSel(${idx})">${ItemQuickAdd.options(items, line.item_id)}</select></td>
            <td><input class="line-desc" value="${escapeHtml(line.description || '')}"></td>
            ${CostCodes.cellHtml('line-cost-code', line.cost_code_id || null)}${CostTypes.cellHtml('line-cost-type', line.cost_type || null)}
            <td><input class="line-qty" type="number" step="0.0001" value="${line.quantity || 1}" oninput="PurchaseOrdersPage.recalc()"></td>
            <td><input class="line-rate money" type="number" step="0.0001" value="${line.rate || 0}" oninput="PurchaseOrdersPage.recalc()"></td>
            <td class="col-amount line-amount">${formatCurrency((line.quantity||1)*(line.rate||0))}</td>
        </tr>`;
    },

    // Construction commitment fields (#553): type, package, retainage and
    // scope. A business company sees none of this — a PO is just a PO.
    commitmentFieldsHtml(po) {
        if (!Terms.isConstruction()) return '';
        const sel = (v, val) => v === val ? 'selected' : '';
        const t = po.commitment_type || 'po';
        const pkgOpts = ['<option value="">Unassigned</option>'].concat(
            (TradePackages._list || []).map(p =>
                `<option value="${p.id}" ${String(po.trade_package_id) === String(p.id) ? 'selected' : ''}>${escapeHtml(p.name)}</option>`)).join('');
        const ret = (po.retainage_pct === null || po.retainage_pct === undefined) ? '' : po.retainage_pct;
        // A saved commitment's status: Issued (sent) is what puts it in the Buyout.
        const st = po.status || 'draft';
        const statusGroup = po.id ? `<div class="form-group"><label>Status</label>
                <select name="status" title="A draft counts nowhere; issue it to count it as bought and committed.">
                    ${[['draft', 'Draft'], ['sent', 'Issued'], ['partial', 'Partially billed'], ['received', 'Received'], ['closed', 'Closed']]
                        .map(([v, label]) => `<option value="${v}" ${sel(st, v)}>${label}</option>`).join('')}
                </select></div>` : '';
        return statusGroup + `
            <div class="form-group"><label>Type</label>
                <select name="commitment_type" onchange="PurchaseOrdersPage.refreshVendorNote()">
                    <option value="po" ${sel(t, 'po')}>Purchase order</option>
                    <option value="subcontract" ${sel(t, 'subcontract')}>Subcontract</option>
                </select></div>
            <div class="form-group"><label>Package</label>
                <select name="trade_package_id">${pkgOpts}</select></div>
            <div class="form-group"><label>Retainage %</label>
                <input name="retainage_pct" type="number" step="0.01" min="0" max="100" value="${ret}"
                    title="Held back on every bill from this commitment, posted to Retainage Payable."></div>
            <div class="form-group" style="grid-column:1/-1"><label>Scope notes</label>
                <textarea name="scope_notes">${escapeHtml(po.scope_notes || '')}</textarea></div>`;
    },

    // A subcontract to a vendor not marked a Sub is allowed, but its license
    // and insurance aren't tracked — say so, don't block.
    vendorNoteHtml(po) {
        return `<div id="po-vendor-note" style="margin:4px 0 8px;font-size:12px;color:var(--text-muted)">${PurchaseOrdersPage._vendorNote(po.vendor_id, po.commitment_type)}</div>`;
    },

    _vendorNote(vendorId, type) {
        if (!Terms.isConstruction() || type !== 'subcontract' || !vendorId) return '';
        const v = (PurchaseOrdersPage._vendors || []).find(x => String(x.id) === String(vendorId));
        if (v && v.vendor_type !== 'sub') {
            return "Vendor is not marked a Sub; its license and insurance aren't tracked.";
        }
        return '';
    },

    // The contacts the order's vendor has, for its Attn picker (#1231).
    contactOptions(vendorId, selectedId = '', savedName = '') {
        if (typeof ContactsPanel === 'undefined') return '<option value="">None</option>';
        return ContactsPanel.contactOptions(PurchaseOrdersPage._vendors, vendorId, selectedId, savedName);
    },

    vendorSelected() {
        const form = $('#po-form');
        const contactSel = $('#po-contact-select');
        if (form && contactSel) contactSel.innerHTML = PurchaseOrdersPage.contactOptions(form.vendor_id.value, '');
        PurchaseOrdersPage.refreshVendorNote();
    },

    refreshVendorNote() {
        const el = $('#po-vendor-note');
        const form = $('#po-form');
        if (!el || !form) return;
        el.textContent = PurchaseOrdersPage._vendorNote(form.vendor_id.value, form.commitment_type ? form.commitment_type.value : 'po');
    },

    addLine() {
        const idx = PurchaseOrdersPage.lineCount++;
        $('#po-lines').insertAdjacentHTML('beforeend',
            PurchaseOrdersPage.lineHtml(idx, {}, PurchaseOrdersPage._items));
        PurchaseOrdersPage.recalc();
    },

    itemSel(idx) {
        const row = $(`[data-poline="${idx}"]`);
        if (row && ItemQuickAdd.selected(row.querySelector('.line-item'), PurchaseOrdersPage._items, () => PurchaseOrdersPage.itemSel(idx), 'purchase')) return;
        const item = PurchaseOrdersPage._items.find(i => i.id == row.querySelector('.line-item').value);
        if (item) {
            row.querySelector('.line-desc').value = item.description || item.name;
            row.querySelector('.line-rate').value = PurchaseLines.price(item);
        }
        PurchaseOrdersPage.recalc();
    },

    // Line amounts and totals as the server will store them: each line
    // rounded to the cent, tax on the subtotal (it showed $0.00 on every
    // line and no total at all — F7).
    recalc() {
        let subtotal = 0;
        $$('#po-lines tr').forEach(row => {
            const amount = PurchaseLines.lineAmount(row);
            subtotal += amount;
            const cell = row.querySelector('.line-amount');
            if (cell) cell.textContent = formatCurrency(amount);
        });
        // to the cent, half up, as the server works it out
        const tax = SalesLines.tax(subtotal, $('#po-form [name="tax_rate"]')?.value);
        if ($('#po-subtotal')) $('#po-subtotal').textContent = formatCurrency(subtotal);
        if ($('#po-tax')) $('#po-tax').textContent = formatCurrency(tax);
        if ($('#po-total')) $('#po-total').textContent = formatCurrency(subtotal + tax);
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        const lines = [];
        $$('#po-lines tr').forEach((row, i) => {
            // Send an existing line's id so its billed-to-date survives the
            // edit (#553); a new line has none.
            const lineId = row.dataset.lineId ? parseInt(row.dataset.lineId) : null;
            const line = {
                item_id: ItemQuickAdd.itemId(row.querySelector('.line-item')),
                description: row.querySelector('.line-desc')?.value || '',
                quantity: parseFloat(row.querySelector('.line-qty')?.value) || 1,
                rate: parseFloat(row.querySelector('.line-rate')?.value) || 0,
                cost_code_id: CostCodes.fromRow(row, 'line-cost-code'),
                cost_type: CostTypes.fromRow(row, 'line-cost-type'),
                line_order: i,
            };
            if (lineId) line.id = lineId;
            lines.push(line);
        });
        const data = {
            vendor_id: parseInt(form.vendor_id.value),
            ...(typeof ContactsPanel === 'undefined' ? {} : ContactsPanel.contactPayload(form)),
            job_id: jobIdFromForm(form),
            date: form.date.value,
            expected_date: form.expected_date.value || null,
            tax_rate: (parseFloat(form.tax_rate.value) || 0) / 100,
            notes: form.notes.value || null,
            invoice_id: form.invoice_id && form.invoice_id.value ? parseInt(form.invoice_id.value) : null,
            lines,
        };
        if (Terms.isConstruction()) {
            data.commitment_type = form.commitment_type ? form.commitment_type.value : 'po';
            data.trade_package_id = form.trade_package_id && form.trade_package_id.value ? parseInt(form.trade_package_id.value) : null;
            data.retainage_pct = form.retainage_pct && form.retainage_pct.value !== '' ? parseFloat(form.retainage_pct.value) : null;
            data.scope_notes = form.scope_notes ? (form.scope_notes.value || null) : null;
            if (id && form.status) data.status = form.status.value;
        }
        if (!(await ZeroTotal.ask('Purchase Order', lines.reduce((sum, l) => sum + l.quantity * l.rate, 0)))) return;
        if (!(await TxnWarn.ok(form, { editing: !!id }))) return;
        try {
            if (id) { await API.put(`/purchase-orders/${id}`, data); toast('PO updated'); }
            else {
                await API.post('/purchase-orders', { ...data, pending_attachments: PendingFiles.ids() });
                PendingFiles.saved();
                toast('PO created');
            }
            closeModal();
            // made from an invoice's Create PO: back to that invoice
            const back = !id && PurchaseOrdersPage._backToInvoice;
            PurchaseOrdersPage._backToInvoice = null;
            if (back && data.invoice_id) { InvoicesPage.view(back); return; }
            App.navigate('#/purchase-orders');
        } catch (err) { toast(err.message, 'error'); }
    },

    // Sub pay app (#555): the commitment's schedule — previous / this period /
    // remaining / retainage — billed a period at a time through the existing
    // convert. Reads the pay-app schedule, then opens the To Bill dialog
    // (which carries the amount-this-period column and the retainage note).
    async subPayApp(id) {
        try {
            await API.get(`/purchase-orders/${id}/pay-app`);  // the schedule read
        } catch (err) { toast(err.message, 'error'); return; }
        return PurchaseOrdersPage.convertToBill(id);
    },

    // Release retainage (#555): a small dialog for the amount (default the
    // whole outstanding) and the release date (a date input, default today —
    // the release is dated the day it is made, #1227) → a bill DR Retainage
    // Payable / CR A/P, payable in Pay Bills. Opened from the order's View
    // (fromView), the dialog takes the view's place, so Cancel opens the
    // order again rather than leaving the person on the list; a refused
    // release keeps the dialog open with the reason, and a release goes on
    // to Bills, as To Bill does.
    async releaseRetainage(id, fromView = false) {
        let sched;
        try { sched = await API.get(`/purchase-orders/${id}/pay-app`); }
        catch (err) { toast(err.message, 'error'); return; }
        const outstanding = sched.retainage_outstanding || 0;
        if (outstanding <= 0) { toast('No retainage outstanding to release.'); return; }
        openModal(`Release retainage on ${sched.po_number}`, `<div data-amount-form>
            <p style="margin:0 0 12px;">Retainage outstanding is ${formatCurrency(outstanding)}.</p>
            <div class="form-group" style="max-width:200px;"><label for="po-ret-amount">Amount to release</label>
                <input type="number" step="any" class="money" id="po-ret-amount" data-field="amount" value="${outstanding.toFixed(2)}"></div>
            <div class="form-group" style="max-width:200px;"><label for="po-ret-date">Release date</label>
                <input type="date" id="po-ret-date" value="${todayISO()}"></div>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="${fromView ? `PurchaseOrdersPage.view(${Number(id)})` : 'closeModal()'}">Cancel</button>
                <button type="button" class="btn btn-primary" onclick="PurchaseOrdersPage.doReleaseRetainage(${id})">Release</button>
            </div></div>`);
    },

    async doReleaseRetainage(id) {
        const amountEl = $('#po-ret-amount');
        const dateEl = $('#po-ret-date');
        // the dialog's own line, the shared refusal (#1442): a figure finer
        // than a cent or a minus is said at the box in the server's words
        const host = amountEl && amountEl.closest ? amountEl.closest('[data-amount-form]') : null;
        if (amountEl && AmountProblem.rows(host, [amountEl])) return;
        const amount = parseFloat(amountEl?.value);
        if (isNaN(amount) || amount <= 0) {
            if (host) AmountProblem.say(host, amountEl, 'Enter an amount to release.');
            toast('Enter an amount to release.', 'error');
            amountEl?.focus();
            return;
        }
        // A date input hands back YYYY-MM-DD or nothing; anything else (a
        // half-typed date) gets a plain sentence, never the server's raw
        // validation message.
        const when = (dateEl?.value || '').trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(when)) {
            toast('Enter the release date.', 'error');
            dateEl?.focus();
            return;
        }
        try {
            const r = await API.post(`/purchase-orders/${id}/release-retainage`, { amount, date: when });
            toast(r.message);
            closeModal();
            if (location.hash === '#/bills') App.navigate('#/bills'); else location.hash = '#/bills';
        } catch (err) { AmountProblem.show(host, err, { amount: ['Release', 'A release'] }); toast(err.message, 'error'); }
    },

    // To Bill asks where each line goes before anything posts: an item's
    // expense account, a construction line's cost code or cost type account
    // (material 5100, subcontract 5300 …), or the vendor's default fills the
    // choice in, and a
    // line neither names waits for one — it used to land on account 6000,
    // Advertising & Marketing (W-H5, F8). Stock items post to Inventory.
    async convertToBill(id) {
        let po, vendor, items, accounts;
        try {
            po = await API.get(`/purchase-orders/${id}`);
            [vendor, items, accounts] = await Promise.all([
                API.get(`/vendors/${po.vendor_id}`),
                // every item, inactive ones too: a line on the order may use one
                API.get('/items?active_only=false'),
                API.get('/accounts?active_only=true'),
            ]);
            // a construction line's cost code or type names its account
            if (Terms.isConstruction()) await Promise.all([CostCodes.load(), CostTypes.load()]);
        } catch (err) { toast(err.message, 'error'); return; }
        const itemById = Object.fromEntries(items.map(i => [i.id, i]));
        const posting = PurchaseAccounts.filter(accounts);
        PurchaseOrdersPage._convAccounts = posting;
        // Construction bills in parts: an amount-this-period column, prefilled
        // with the line's remaining. A business company keeps today's dialog.
        const partial = Terms.isConstruction();
        // Delivery tickets (field tickets): an order being received shows what
        // has arrived per line and warns when a line bills past it.
        const receiving = partial && po.lines.some(l => Number(l.received_qty) > 0);
        PurchaseOrdersPage._convReceived = Object.fromEntries(po.lines.map(l => [l.id, {
            value: (Number(l.received_qty) || 0) * (Number(l.rate) || 0), billed: Number(l.billed_amount) || 0,
        }]));
        PurchaseOrdersPage._convReceiving = receiving;
        const rows = po.lines.map((l, n) => {
            const item = l.item_id ? itemById[l.item_id] : null;
            const remaining = (Number(l.amount) || 0) - (Number(l.billed_amount) || 0);
            let cell;
            if (item && item.track_inventory) {
                cell = '<span style="color:var(--text-muted);">Inventory (stock item)</span>';
            } else if (!Number(l.amount)) {
                cell = '<span style="color:var(--text-muted);">Nothing to record</span>';
            } else {
                const pick = (item && item.expense_account_id)
                    || CostTypes.accountFor(l.cost_code_id, l.cost_type)
                    || vendor.default_expense_account_id || '';
                cell = AccountQuickAdd.picker(`<select class="po-conv-account" data-line="${l.id}" aria-label="Account for line ${n + 1}">
                        <option value="">Choose an account...</option>${PurchaseAccounts.options(posting, pick)}</select>`, 'po-convert');
            }
            // The sub pay-app schedule (#555): previous (billed) / this period /
            // remaining / the retainage this period holds back.
            const retThis = remaining * (Number(po.retainage_pct) || 0) / 100;
            const amtCols = partial
                ? `<td class="amount">${formatCurrency(remaining)}</td>`
                + `<td class="amount"><input type="number" step="any" class="po-conv-amount money" data-line="${l.id}" value="${remaining.toFixed(2)}" style="width:90px" aria-label="Amount this period for line ${n + 1}" oninput="PurchaseOrdersPage.convReceivedWarn()">`
                + `<div class="po-conv-warn form-hint" data-line="${l.id}" style="color:var(--text-danger)"></div></td>`
                + `<td class="amount">${formatCurrency(retThis)}</td>`
                : '';
            const qtyCols = receiving ? `<td class="amount">${Number(l.quantity) || 0}</td><td class="amount">${Number(l.received_qty) || 0}</td>` : '';
            return `<tr><td>${escapeHtml(l.description || (item ? item.name : ''))}</td>${qtyCols}
                <td class="amount">${formatCurrency(l.amount)}</td>${partial ? `<td class="amount">${formatCurrency(l.billed_amount)}</td>` : ''}${amtCols}<td>${cell}</td></tr>`;
        }).join('');
        const taxNote = Number(po.tax_amount)
            ? ' ' + hint(`The ${formatCurrency(po.tax_amount)} of tax on this order is part of what these goods cost: it is added to each line's account, not to Sales Tax Payable.`, 'Tax on this order')
            : '';
        const retNote = partial && Number(po.retainage_pct)
            ? ' ' + hint(`${po.retainage_pct}% retainage is held back on this bill and posted to Retainage Payable.`, 'Retainage')
            : '';
        openModal(`Turn ${po.po_number} into a bill`, `<div id="po-conv" data-amount-form>
            <div class="form-group" style="max-width:200px;"><label for="po-conv-date">Bill date</label>
                <input type="date" id="po-conv-date" value="${todayISO()}"></div>
            <h3 style="margin:12px 0 8px; font-size:14px;">Lines ${hint(`Choose where each line is recorded. The bill takes ${escapeHtml(vendor.name)}'s terms (${escapeHtml(vendor.terms || 'Net 30')}) from the date above.`, 'Lines')}</h3>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Line</th>${receiving ? '<th scope="col" class="amount">Ordered</th><th scope="col" class="amount">Received</th>' : ''}<th scope="col" class="amount">Scheduled</th>${partial ? '<th scope="col" class="amount">Previous</th><th scope="col" class="amount">Remaining</th><th scope="col" class="amount">This period</th><th scope="col" class="amount">Retainage' + retNote + '</th>' : ''}<th scope="col">Account${taxNote}</th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                <button type="button" class="btn btn-primary" onclick="PurchaseOrdersPage.doConvert(${po.id})">Create Bill</button>
            </div></div>`);
        PurchaseOrdersPage.convReceivedWarn();
    },

    // Per line: previous billing plus this period past the value received on
    // the order's delivery tickets is a warning, never a refusal. Returns how
    // many lines it warned on.
    convReceivedWarn() {
        if (!PurchaseOrdersPage._convReceiving) return 0;
        let n = 0;
        for (const inp of $$('.po-conv-amount')) {
            const r = PurchaseOrdersPage._convReceived[inp.dataset.line] || { value: 0, billed: 0 };
            const total = r.billed + (parseFloat(inp.value) || 0);
            const over = (parseFloat(inp.value) || 0) > 0 && total > r.value + 0.005;
            const el = $(`.po-conv-warn[data-line="${inp.dataset.line}"]`);
            if (el) el.textContent = over ? `Bills ${formatCurrency(total)} against ${formatCurrency(r.value)} received` : '';
            if (over) n += 1;
        }
        return n;
    },

    async doConvert(id) {
        let lines;
        const amtInputs = $$('.po-conv-amount');
        // a This period figure finer than a cent, or a minus, at its box (#1442)
        const host = $('#po-conv');
        if (amtInputs.length && AmountProblem.rows(host, amtInputs)) return;
        if (amtInputs.length) {
            // Construction partial billing: send {line_id, amount} for every
            // line, zeros included, so the server knows this is a partial
            // request and bills only the lines with an amount. Require an
            // account only on a line actually being billed.
            const byLine = {};
            for (const inp of amtInputs) {
                const lid = parseInt(inp.dataset.line);
                byLine[lid] = { line_id: lid, amount: parseFloat(inp.value) || 0 };
            }
            for (const sel of $$('.po-conv-account')) {
                const lid = parseInt(sel.dataset.line);
                const row = byLine[lid];
                if (row && row.amount > 0 && !sel.value) {
                    toast('Choose an account for every line you are billing, then create the bill.', 'error');
                    sel.focus();
                    return;
                }
                if (row && sel.value) row.account_id = parseInt(sel.value);
            }
            lines = Object.values(byLine);
            const over = PurchaseOrdersPage.convReceivedWarn();
            if (over && !(await askConfirm(`${over} line${over > 1 ? 's bill' : ' bills'} more than the delivery tickets received. Create the bill anyway?`))) return;
        } else {
            // Business dialog: an account per line, billed in full as today.
            lines = [];
            for (const sel of $$('.po-conv-account')) {
                if (!sel.value) {
                    toast('Choose an account for every line, then create the bill.', 'error');
                    sel.focus();
                    return;
                }
                lines.push({ line_id: parseInt(sel.dataset.line), account_id: parseInt(sel.value) });
            }
        }
        try {
            const date = $('#po-conv-date')?.value || null;
            const result = await API.post(`/purchase-orders/${id}/convert-to-bill`, { lines, date });
            toast(result.message);
            for (const w of result.warnings || []) toast(w, 'warning');
            closeModal();
            // Through the hash, so the address (and a refresh) shows Bills.
            if (location.hash === '#/bills') App.navigate('#/bills');
            else location.hash = '#/bills';
        } catch (err) { AmountProblem.show(host, err); toast(err.message, 'error'); }
    },
};

// Turning an order into a bill: each line's Account adds an expense or cost
// of goods account (#485), offered on every line and picked on its own.
if (typeof AccountQuickAdd !== 'undefined') {
    AccountQuickAdd.register('po-convert', {
        types: AccountQuickAdd.PURCHASE_TYPES,
        compact: true,
        chart: () => (PurchaseOrdersPage._convAccounts = PurchaseOrdersPage._convAccounts || []),
        added: () => AccountQuickAdd.refillPurchase($$('.po-conv-account'), PurchaseOrdersPage._convAccounts),
    });
}
