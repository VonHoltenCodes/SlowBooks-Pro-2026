/**
 * Recurring Invoices — schedule automatic invoice generation
 * Feature 2: Weekly/monthly/quarterly/yearly templates
 *
 * Folded into Memorized Transactions in the sidebar (#1319): this page
 * keeps its address, #/recurring, is reached from that page (and the Fast
 * Rack), and says where the rest of the schedules are.
 */
const RecurringPage = {
    // Every frequency the API takes (recurring_service.FREQUENCIES): the
    // form offered four of the six, so a daily or twice-a-month schedule
    // was the API's alone (2.31.14 gate, #813).
    FREQUENCIES: [
        ['daily', 'daily'],
        ['weekly', 'weekly'],
        ['semimonthly', 'semimonthly (twice a month)'],
        ['monthly', 'monthly'],
        ['quarterly', 'quarterly'],
        ['yearly', 'yearly'],
    ],

    async render() {
        const recs = await API.get('/recurring');
        let html = `
            <div class="page-header">
                <h2>${T('Recurring Invoices')}</h2>
                <div class="btn-group">
                    <button class="btn btn-primary" onclick="RecurringPage.showForm()">+ New Recurring</button>
                    <button class="btn btn-secondary" onclick="RecurringPage.generateNow()">Generate Due Now</button>
                </div>
            </div>
            <p id="rec-memorized-note" style="margin-bottom:12px;">These schedules are listed with every other one, with Enter now, Pause and Resume, on <a href="#/memorized">Memorized Transactions</a>.</p>`;

        if (recs.length === 0) {
            html += '<div class="empty-state"><p>No recurring invoices set up</p></div>';
        } else {
            html += listViewHtml({
                id: 'rec-list',
                columns: [
                    { label: T('Customer'), key: 'customer_name' },
                    { label: 'Frequency', key: 'frequency' },
                    { label: 'Next Due', key: 'next_due' },
                    'Active',
                    { label: 'Created', key: 'invoices_created' },
                    'Actions'],
                sort: { id: 'rec-list' },
                items: recs,
                row: r => `<tr data-id="${Number(r.id)}">
                    <td><strong>${escapeHtml(r.customer_name || '')}</strong></td>
                    <td>${r.frequency}</td>
                    <td>${formatDate(r.next_due)}</td>
                    <td>${r.is_active ? '<span class="badge badge-paid">Active</span>' : '<span class="badge badge-draft">Inactive</span>'}</td>
                    <td style="font-family:var(--font-mono);">${r.invoices_created}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="RecurringPage.showForm(${r.id})">Edit</button>
                        <button data-destructive class="btn btn-sm btn-danger" onclick="RecurringPage.del(${r.id})">Delete</button>
                    </td>
                </tr>`,
            });
        }
        return html;
    },

    _items: [],
    _customers: [],
    lineCount: 0,

    // Opens the form for a new schedule filled in from a saved invoice
    // (#1391): InvoicesPage.makeRecurring. Nothing is saved until Save.
    async fromInvoice(inv) {
        // a schedule's lines cannot be below zero, so a discount line stays off, and the form says so
        const below = l => Number(l.quantity) < 0 || Number(l.rate) < 0;
        const lines = inv.lines || [];
        await RecurringPage.showForm(null, {
            customer_id: inv.customer_id,
            start_date: RecurringPage.monthAfter(inv.date),
            terms: inv.terms || '',
            payment_term_id: inv.payment_term_id,
            tax_rate: Number(inv.tax_rate) || 0,
            notes: inv.notes || '',
            class_id: inv.class_id,
            job_id: inv.job_id,
            no_online_payment: !!inv.no_online_payment,
            lines: lines.filter(l => !below(l)).map(l => ({
                item_id: l.item_id,
                description: l.description,
                // the form reads a quantity of 0 as 1, so a line that billed nothing keeps to that by its rate
                quantity: Number(l.quantity) || 1,
                rate: Number(l.quantity) ? l.rate : 0,
                is_taxable: inv.tax_exempt ? false : l.is_taxable,
            })),
            left_off: lines.filter(below).map(l => l.description || l.item_name || 'a line with no description'),
        });
    },

    // One month after `iso`, or today when that is past: the invoice the form
    // is filled from has billed its own month. The 31st of a short month is its last day.
    monthAfter(iso) {
        const [y, m, d] = String(iso || '').split('-').map(Number);
        const today = todayISO();
        if (!y || !m || !d) return today;
        const year = m === 12 ? y + 1 : y;
        const month = m === 12 ? 1 : m + 1;
        const day = Math.min(d, new Date(year, month, 0).getDate());
        const next = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
        return next > today ? next : today;
    },

    // `prefill`: values a new schedule starts from, in place of the defaults.
    async showForm(id = null, prefill = null) {
        const [customers, items, settings] = await Promise.all([
            API.get('/customers?active_only=true&tree=1'),
            API.get('/items?active_only=true'),
            API.get('/settings'),
        ]);
        RecurringPage._items = items;
        RecurringPage._customers = customers;


        let rec = {
            customer_id: '',
            frequency: 'monthly',
            start_date: todayISO(),
            end_date: '',
            terms: settings.default_terms || 'Net 30',
            tax_rate: (parseFloat(settings.default_tax_rate || '0') || 0) / 100,
            notes: '',
            lines: [],
        };
        if (id) rec = await API.get(`/recurring/${id}`);
        if (!id && prefill) rec = { ...rec, ...prefill };
        if (id || prefill) await ItemQuickAdd.hold(items, rec.lines);  // an item made inactive since stays on its line
        // the terms list (#664); each invoice's due date follows its rule
        await PaymentTerms.load();
        const classGroup = await classFormGroupHtml(rec.class_id);
        // the invoice's job comes along, in sight, so it can be changed or cleared
        const jobGroup = !id && rec.job_id ? await jobFormGroupHtml(rec.job_id, 'rec-customer-select') : '';
        const leftOff = (!id && rec.left_off) || [];
        if (rec.lines.length === 0) rec.lines = [{ item_id: '', description: '', quantity: 1, rate: 0 }];
        RecurringPage.lineCount = rec.lines.length;

        const custOpts = customers.map(c => `<option value="${c.id}" ${rec.customer_id==c.id?'selected':''}>${escapeHtml(customerLabel(c))}</option>`).join('');
        // A saved schedule keeps its customer and start date (the API edits
        // neither); sending them made every Update a 422.
        const locked = id ? 'disabled title="A saved schedule keeps its customer and start date"' : '';

        // One that bills a lease (#1631): how often, until when, and the
        // lease's own lines are the lease's; the server refuses them here.
        const ofLease = rec.lease_id ? 'disabled title="Set on the lease"' : '';

        openModal(id ? `Edit ${T('Recurring Invoices').replace(/s$/, '')}` : `New ${T('Recurring Invoices').replace(/s$/, '')}`, `
            <form id="rec-form" ${id ? `data-exempt-as-of="${escapeHtml(rec.next_due || '')}" data-exempt-job="${escapeHtml(rec.job_id == null ? '' : rec.job_id)}"` : ''} onsubmit="RecurringPage.save(event, ${id})">
                ${ofLease ? '<p id="rec-lease-note" style="margin-bottom:8px;">This bills a lease. Its rent, its recoveries and when it stops are set on the lease, under <a href="#/leases" onclick="closeModal()">Leases</a>.</p>' : ''}
                <div class="form-grid">
                    <div class="form-group"><label>${T('Customer')} *</label>
                        <select name="customer_id" id="rec-customer-select" required ${locked} onchange="RecurringPage.customerSelected(this.value)"><option value="">Select...</option>${custOpts}</select></div>
                    <div class="form-group"><label>Frequency *</label>
                        <select name="frequency">
                            ${RecurringPage.FREQUENCIES.map(([f, words]) =>
                                `<option value="${f}" ${rec.frequency===f?'selected':''}>${words}</option>`).join('')}
                        </select></div>
                    <div class="form-group"><label>Start Date *</label>
                        <input name="start_date" type="date" required ${locked} value="${rec.start_date}"></div>
                    <div class="form-group"><label>End Date</label>
                        <input name="end_date" type="date" ${ofLease} value="${rec.end_date || ''}"></div>
                    <div class="form-group"><label>Terms</label>
                        <select name="terms" id="recurring-terms">
                            ${PaymentTerms.optionsHtml(rec.terms, null, (!id && !prefill) || rec.payment_term_id != null)}
                        </select></div>
                    <div class="form-group"><label>Sales Tax Rate (%)</label>
                        <input name="tax_rate" type="number" step="0.0001" value="${+((rec.tax_rate || 0) * 100).toFixed(4)}" oninput="RecurringPage.recalc()"></div>
                    ${classGroup}
                    ${jobGroup}
                    ${noOnlinePaymentGroupHtml(rec.no_online_payment, `Each ${T('invoice')} it makes is paid some other way: no pay link, and no Pay Online in its emails.`)}
                    ${id ? `<div class="form-group"><label style="font-weight:normal"><input type="checkbox" name="is_active" ${rec.is_active !== false ? 'checked' : ''}> Active</label></div>` : ''}
                </div>
                <h3 style="margin:12px 0 8px;font-size:14px;">Line Items</h3>
                ${leftOff.length ? `<p class="hint" id="rec-left-off">Left off, because a recurring ${T('invoice')} takes no line below zero: ${escapeHtml(leftOff.join('; '))}.</p>` : ''}
                <table class="line-items-table">
                    <thead><tr><th scope="col">Item</th><th scope="col">Description</th><th scope="col" class="col-qty">Qty</th><th scope="col" class="col-rate">Rate</th><th scope="col" title="Sales tax applies to this line">Tax</th><th scope="col" class="col-amount">Amount</th><th scope="col" class="col-actions"></th></tr></thead>
                    <tbody id="rec-lines">
                        ${rec.lines.map((l, i) => RecurringPage.lineRowHtml(i, l)).join('')}
                    </tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="RecurringPage.addLine()">+ Add Line</button>
                <div class="invoice-totals" id="rec-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value" id="rec-subtotal">$0.00</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value" id="rec-tax">$0.00</span></div>
                    <div class="total-row grand-total"><span class="label">Each ${T('Invoice')}</span><span class="value" id="rec-total">$0.00</span></div>
                </div>
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes">${escapeHtml(rec.notes || '')}</textarea></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save ${T('Recurring Invoices').replace(/s$/, '')}</button>
                </div>
            </form>`);
        typeof LineOrder !== 'undefined' && LineOrder.attach('#rec-lines', { add: () => RecurringPage.addLine(), changed: () => RecurringPage.recalc() });
        if (ofLease) $('#rec-form [name="frequency"]').disabled = true;
        if (!id && !prefill && rec.customer_id) RecurringPage.customerSelected(rec.customer_id);
        RecurringPage.recalc();
    },

    // One schedule line, priced from the item the way an invoice line is.
    lineRowHtml(idx, line) {
        const own = line.lease_role ? ' disabled title="Set on the lease"' : '';
        return `<tr data-recline="${idx}">
                <td><select class="line-item"${own} onchange="RecurringPage.itemSelected(${idx})">${ItemQuickAdd.options(RecurringPage._items, line.item_id)}</select></td>
                <td><input class="line-desc" value="${escapeHtml(line.description || '')}"></td>
                <td><input class="line-qty" type="number" step="0.0001" value="${line.quantity || 1}" oninput="RecurringPage.recalc()"${own}></td>
                <td><input class="line-rate money" type="number" step="0.0001" min="0" value="${Number(line.rate) || 0}" oninput="RecurringPage.recalc()"${own}></td>
                <td style="text-align:center"><input type="checkbox" class="line-taxable" title="Sales tax applies to this line" ${TaxDefault.checked(line)} onchange="RecurringPage.recalc()"></td>
                <td class="col-amount line-amount">$0.00</td>
                <td>${own ? '' : `<button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="RecurringPage.removeLine(${idx})">X</button>`}</td>
            </tr>`;
    },

    customerSelected(customerId) {
        const customer = RecurringPage._customers.find(c => c.id == customerId);
        const termsField = $('#recurring-terms');
        if (customer && termsField && customer.terms) {
            PaymentTerms.choose(termsField, customer.terms);
        }
        RecurringPage.recalc();
    },

    addLine() {
        const idx = RecurringPage.lineCount++;
        $('#rec-lines').insertAdjacentHTML('beforeend', RecurringPage.lineRowHtml(idx, {}));
        RecurringPage.recalc();
    },

    removeLine(idx) {
        const row = $(`[data-recline="${idx}"]`);
        // the shared Remove line: names follow, and the keyboard stays on the form
        if (!row || !LineOrder.removeLine(row, () => RecurringPage.recalc())) RecurringPage.recalc();
    },

    itemSelected(idx) {
        const row = $(`[data-recline="${idx}"]`);
        if (row && ItemQuickAdd.selected(row.querySelector('.line-item'), RecurringPage._items, () => RecurringPage.itemSelected(idx))) return;
        if (row && SalesLines.fillFromItem(row, RecurringPage._items, { allowNegative: false })) RecurringPage.recalc();
    },

    recalc() {
        TaxExempt.enforce(RecurringPage._customers, $('#rec-customer-select')?.value, $('#rec-lines'));
        const t = SalesLines.totals($('#rec-lines'), $('#rec-form [name="tax_rate"]')?.value);
        SalesLines.show(t, ['rec-subtotal', 'rec-tax', 'rec-total']);
        return t;
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        const lines = [];
        $$('#rec-lines tr').forEach((row, i) => {
            lines.push({
                item_id: ItemQuickAdd.itemId(row.querySelector('.line-item')),
                description: row.querySelector('.line-desc')?.value || '',
                quantity: parseFloat(row.querySelector('.line-qty')?.value) || 1,
                is_taxable: row.querySelector('.line-taxable') ? row.querySelector('.line-taxable').checked : null,
                rate: parseFloat(row.querySelector('.line-rate')?.value) || 0,
                line_order: i,
            });
        });
        // the terms text, and the id of the list entry when one is picked, so
        // a list pick whose name matches legacy text ties the schedule (#665)
        const termSel = PaymentTerms.selection(form.terms);
        const data = {
            frequency: form.frequency.value,
            end_date: form.end_date.value || null,
            terms: termSel.terms,
            payment_term_id: termSel.payment_term_id,
            tax_rate: (parseFloat(form.tax_rate.value) || 0) / 100,
            notes: form.notes.value || null,
            class_id: classIdFromForm(form),
            no_online_payment: form.no_online_payment ? form.no_online_payment.checked : false,
            lines,
        };
        // Active pauses a schedule that has made invoices (it cannot be deleted);
        // an End Date stops it for good. Re-ticking Active skips the missed
        // periods rather than back-dating them.
        if (id) data.is_active = form.is_active.checked;
        if (!id) {
            data.customer_id = parseInt(form.customer_id.value);
            data.start_date = form.start_date.value;
            if (form.job_id) data.job_id = jobIdFromForm(form);
        }
        if (!(await ZeroTotal.ask('Recurring ' + T('Invoice'), RecurringPage.recalc().total))) return;
        if (!(await ClassWarn.ok(form))) return;
        try {
            if (id) { await API.put(`/recurring/${id}`, data); toast('Recurring updated'); }
            else { await API.post('/recurring', data); toast('Recurring created'); }
            closeModal();
            App.navigate(RecurringPage.backTo());
        } catch (err) { toast(err.message, 'error'); }
    },

    // The list to return to: the Memorized transactions page when the form
    // was opened from there (#605), else this page.
    backTo() {
        return location.hash.startsWith('#/memorized') ? '#/memorized' : '#/recurring';
    },

    async del(id) {
        if (!(await askConfirm('Delete this recurring invoice?', { danger: true }))) return;
        try {
            await API.del(`/recurring/${id}`);
            toast('Deleted');
            App.navigate(RecurringPage.backTo());
        } catch (err) { toast(err.message, 'error'); }
    },

    async generateNow() {
        try {
            const result = await API.post('/recurring/generate');
            toast(`Generated ${result.invoices_created} ${T('invoice')}(s)`);
            // A schedule that adds up to $0.00 creates nothing; say which.
            (result.skipped || []).forEach(s => toast(s.message, 'error'));
            App.navigate('#/recurring');
        } catch (err) { toast(err.message, 'error'); }
    },
};
