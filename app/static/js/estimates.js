/**
 * Estimates — same form as invoices (see invoices.js), green tint
 * instead of yellow. "Create Invoice" deep-copies every field and line
 * item, then marks the estimate CONVERTED.
 */
const EstimatesPage = {
    async render() {
        // every estimate, the first page at once (#1647)
        const source = await listSource('/estimates');
        const estimates = source.rows;
        const con = Terms.isConstruction();
        return renderListPage({
            title: 'Estimates',
            // a bid log needs a status filter; a business estimate list is as it was
            filter: con ? {
                id: 'est-status-filter',
                options: [['pending', 'Pending'], ['accepted', 'Accepted'], ['rejected', 'Lost'], ['converted', 'Converted'], ['void', 'Void']],
            } : null,
            headerHtml: `<button class="btn btn-primary" onclick="EstimatesPage.showForm()">+ New Estimate</button>`,
            empty: `<p>No estimates yet.</p>
                <button class="btn btn-primary" onclick="EstimatesPage.showForm()" style="margin-top:10px;">+ Create your first estimate</button>`,
            columns: [
                { label: '#', key: 'estimate_number' },
                { label: T('Customer'), key: 'customer_name' },
                { label: 'Date', key: 'date' },
                { label: 'Expires', key: 'expiration_date' },
                { label: 'Status', key: 'status' },
                { label: 'Total', cls: 'amount', key: 'total' },
                'Actions'],
            sort: { id: 'est-list' },
            items: estimates,
            source,
            row: est => `<tr class="est-row" data-status="${est.status}" data-id="${Number(est.id)}">
                    <td><strong>${escapeHtml(est.estimate_number)}</strong></td>
                    <td>${escapeHtml(est.customer_name || '')}</td>
                    <td>${formatDate(est.date)}</td>
                    <td>${formatDate(est.expiration_date)}</td>
                    <td>${con && est.status === 'rejected' ? '<span class="badge badge-rejected">lost</span>' : statusBadge(est.status)}${con ? EstimatesPage.acceptNoteHtml(est) : ''}</td>
                    <td class="amount">${formatCurrency(est.total)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="EstimatesPage.view(${est.id})">View</button>
                        ${rowAction('Edit', `EstimatesPage.showForm(${est.id})`, { off: est.status === 'void' ? 'A void estimate cannot be edited' : '' })}
                        ${con ? EstimatesPage.constructionActionsHtml(est) : rowAction('Convert', `EstimatesPage.convert(${est.id})`, { cls: 'btn-primary', off: EstimatesPage.convertOff(est) })}
                    </td>
                </tr>`,
        });
    },

    // A construction estimate's main action is Accept (the job is won), then
    // Convert only on a job that does not bill by pay application; a bid that
    // is still open can be marked lost.
    // A button one row cannot use is drawn grayed with its reason (#1647).
    constructionActionsHtml(est) {
        const canAccept = est.status === 'pending' && !!est.job_id;
        return rowAction('Accept', `EstimatesPage.accept(${est.id})`, { cls: 'btn-primary', off: EstimatesPage.acceptOff(est) })
            + rowAction('Convert', `EstimatesPage.convert(${est.id})`, { cls: canAccept ? 'btn-secondary' : 'btn-primary', off: EstimatesPage.convertOff(est, true) })
            + rowAction('Mark lost', `EstimatesPage.markLost(${est.id})`, { off: est.status === 'pending' ? '' : EstimatesPage.decidedWhy(est, 'marked lost') });
    },

    // Why a row's Accept, Convert or Mark lost is unavailable ('' when it
    // is not), said on the grayed button (#1647).
    decidedWhy(est, done) {
        if (est.status === 'void') return `A void estimate cannot be ${done}`;
        return {
            accepted: 'This estimate is already accepted',
            converted: 'This estimate is already converted',
            rejected: 'This estimate is marked lost',
        }[est.status] || `Only a pending estimate can be ${done}`;
    },
    acceptOff(est) {
        if (est.status !== 'pending') return EstimatesPage.decidedWhy(est, 'accepted');
        return est.job_id ? '' : Terms.text('This estimate needs a job to accept: Edit and pick one');
    },
    convertOff(est, construction = false) {
        if (est.status === 'void' || est.status === 'converted') return EstimatesPage.decidedWhy(est, 'converted');
        if (!construction) return '';
        if (est.status === 'rejected') return EstimatesPage.decidedWhy(est, 'converted');
        return est.bills_by_pay_app ? Terms.text('Its job bills by pay application, not from this estimate') : '';
    },

    // Why a pending estimate has no Accept: it has no job to budget.
    acceptNoteHtml(est) {
        if (est.status !== 'pending' || est.job_id) return '';
        return `<div style="font-size:11px;color:var(--text-muted)">Needs a job to accept: Edit and pick one.</div>`;
    },

    async view(id) {
        const est = await API.get(`/estimates/${id}`);
        const construction = Terms.isConstruction();

        let bodyHtml;
        if (construction && est.totals) {
            bodyHtml = EstimatesPage.constructionViewHtml(est);
        } else {
            const linesHtml = est.lines.map(l =>
                `<tr><td>${escapeHtml(l.description || '')}</td><td class="amount">${l.quantity}</td>
                 <td class="amount">${SalesLines.rate(l.rate)}</td><td class="amount">${formatCurrency(l.amount)}</td></tr>`
            ).join('');
            bodyHtml = `<div class="table-container"><table>
                    <thead><tr><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                    <tbody>${linesHtml}</tbody>
                </table></div>
                <div class="invoice-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value">${formatCurrency(est.subtotal)}</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value">${formatCurrency(est.tax_amount)}</span></div>
                    <div class="total-row grand-total"><span class="label">Total</span><span class="value">${formatCurrency(est.total)}</span></div>
                </div>`;
        }

        openModal(`Estimate #${est.estimate_number}`, `
            <div style="margin-bottom:12px;">
                <strong>${T('Customer')}:</strong> ${escapeHtml(est.customer_name || '')}<br>
                ${est.contact_name ? `<strong>Attn:</strong> ${escapeHtml(est.contact_name)}<br>` : ''}
                ${construction && est.job_name ? `<strong>Project:</strong> ${escapeHtml(est.job_name)}${est.job_site_address ? ', ' + escapeHtml(est.job_site_address) : ''}<br>` : ''}
                <strong>Date:</strong> ${formatDate(est.date)}<br>
                ${est.expiration_date ? `<strong>Expires:</strong> ${formatDate(est.expiration_date)}<br>` : ''}
                <strong>Status:</strong> ${statusBadge(est.status)}
                ${EstimatesPage.voidedNoteHtml(est)}
            </div>
            ${bodyHtml}
            ${construction && est.terms ? `<p style="margin-top:12px;white-space:pre-wrap;"><strong>Terms, inclusions and exclusions</strong>\n${escapeHtml(est.terms)}</p>` : ''}
            ${est.notes ? `<p style="margin-top:12px;color:var(--gray-500);">${escapeHtml(est.notes)}</p>` : ''}
            ${InvoicesPage.attachmentsPanelHtml('estimate', est.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('estimate', est.id)}
            <div class="form-actions">
                ${EstimatesPage.acceptButtonHtml(est)}
                <button class="btn btn-secondary" onclick="window.open('/api/estimates/${est.id}/pdf','_blank')">Save PDF</button>
                ${est.status === 'void' ? '' : `<button class="btn btn-secondary" onclick="EstimatesPage.emailEstimate(${est.id})">Email</button>`}
                <button class="btn btn-secondary" onclick="window.open('/api/estimates/${est.id}/print-preview','_blank')">Print</button>
                ${construction && est.status === 'pending' ? `<button class="btn btn-secondary" onclick="EstimatesPage.markLost(${est.id})">Mark lost</button>` : ''}
                ${est.status !== 'converted' && est.status !== 'void' && !(construction && (est.bills_by_pay_app || est.status === 'rejected')) ? `<button class="btn btn-primary" onclick="EstimatesPage.convert(${est.id})">Convert to ${T('Invoice')}</button>` : ''}
                ${EstimatesPage.canVoid(est) ? `<button data-destructive class="btn btn-danger" onclick="EstimatesPage.void(${est.id})">Void Estimate</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        InvoicesPage.loadAttachments('estimate', est.id);
    },

    // The bid, grouped by package with its allowances, alternates and unit
    // prices broken out and the marked-up bid total (#551).
    constructionViewHtml(est) {
        const t = est.totals;
        // group the bought-scope lines (minus allowances) by package ID, in
        // the totals' package order; a null ID is the Unassigned bucket, so a
        // package literally named "Unassigned" never collides with it
        const scopeLine = l => {
            const k = l.line_kind || 'base';
            if (k === 'allowance' || k === 'unit_price') return false;
            if (k === 'alternate' && !l.alternate_accepted) return false;
            return true;
        };
        const groups = t.by_package.map(p => ({
            name: p.package_name,
            lines: est.lines.filter(l => scopeLine(l) && (l.trade_package_id ?? null) === (p.package_id ?? null)),
        })).filter(g => g.lines.length);
        // an accepted alternate sits in its package at cost, tagged so it reads
        // as the add or deduct it was (the owner's PDF tags it the same way)
        const altTag = l => ((l.line_kind || 'base') === 'alternate'
            ? ` <em style="color:var(--gray-500);">(${Number(l.amount) < 0 ? 'deduct' : 'add'} alternate, accepted)</em>` : '');
        const lineRow = l => `<tr><td>${escapeHtml(l.description || '')}${altTag(l)}</td>
            <td class="amount">${l.quantity}${l.unit ? ' ' + escapeHtml(l.unit) : ''}</td>
            <td class="amount">${SalesLines.rate(l.rate)}</td><td class="amount">${formatCurrency(l.amount)}</td></tr>`;
        const groupsHtml = groups.map(g =>
            `<tr><td colspan="4" style="background:var(--gray-100); font-weight:700;">${escapeHtml(g.name)}</td></tr>${g.lines.map(lineRow).join('')}`).join('');
        const allowances = est.lines.filter(l => (l.line_kind || 'base') === 'allowance');
        const allowBlock = allowances.length
            ? `<div class="table-container" style="margin-top:12px;"><table>
                <thead><tr><th scope="col">Allowances</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${allowances.map(l => `<tr><td>${escapeHtml(l.description || '')}</td><td class="amount">${formatCurrency(l.amount)}</td></tr>`).join('')}</tbody>
            </table></div>` : '';
        // an accepted alternate is in the scope above; the block offers the rest
        const pendingAlts = t.alternates.filter(a => !a.accepted);
        const altBlock = pendingAlts.length
            ? `<div style="margin-top:12px;"><strong>Alternates</strong> <span style="color:var(--gray-500);">(add / deduct)</span>${pendingAlts.map(a =>
                `<div>${escapeHtml(a.description || '(alternate)')} — ${formatCurrency(a.amount)}</div>`).join('')}</div>` : '';
        const upBlock = t.unit_prices.length
            ? `<div style="margin-top:12px;"><strong>Unit prices</strong>${t.unit_prices.map(u =>
                `<div>${escapeHtml(u.description || '(unit price)')} — ${SalesLines.rate(u.rate)}${u.unit ? ' / ' + escapeHtml(u.unit) : ''}</div>`).join('')}</div>` : '';
        // Lines at cost, then the four markups as their own rows under the
        // subtotal, the pre-tax Bid total, Tax (when charged) and Total (#551).
        const pctLabel = v => String(+Number(v || 0));
        const mRow = (label, pct, amt) => (Number(amt) ? `<div class="total-row"><span class="label">${label} (${pctLabel(pct)}%)</span><span class="value">${formatCurrency(amt)}</span></div>` : '');
        const taxRow = Number(est.tax_amount) ? `<div class="total-row"><span class="label">Tax</span><span class="value">${formatCurrency(est.tax_amount)}</span></div>` : '';
        // the markup rows below are the GC's view; the owner's PDF can spread
        // them into the package prices instead (the form's "Show markup rows")
        const hiddenNote = est.show_markup_rows === false
            ? ' ' + hint('On the owner\'s PDF the markup rows are hidden: each package\'s price carries its share and one subtotal is printed.', 'Markup rows') : '';
        return `<div class="table-container"><table>
                <thead><tr><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${groupsHtml}</tbody>
            </table></div>
            ${allowBlock}${altBlock}${upBlock}
            <div class="invoice-totals">
                <div class="total-row"><span class="label">Subtotal${hiddenNote}</span><span class="value">${formatCurrency(t.subtotal)}</span></div>
                ${mRow('General conditions', t.gc_pct, t.gc)}
                ${mRow('Insurance', t.insurance_pct, t.insurance)}
                ${mRow('Fee', t.fee_pct, t.fee)}
                ${mRow('Bond', t.bond_pct, t.bond)}
                ${allowances.length || t.markup_allowances ? `<div class="total-row"><span class="label">Markup on allowances</span><span class="value">${t.markup_allowances ? 'On' : 'Off'}</span></div>` : ''}
                <div class="total-row"><span class="label">Bid total</span><span class="value">${formatCurrency(t.bid_total)}</span></div>
                ${taxRow}
                <div class="total-row grand-total"><span class="label">Total</span><span class="value">${formatCurrency(est.total)}</span></div>
            </div>`;
    },

    async convert(id) {
        if (!(await askConfirm('Convert this estimate to an invoice?'))) return;
        try {
            // the new invoice may take the customer past their credit limit
            const est = await API.get(`/estimates/${id}`);
            const customer = await API.get(`/customers/${est.customer_id}`);
            // named as the document it makes: a nonprofit's conversion is a
            // program-fee Invoice, not a Pledge
            if (!(await InvoicesPage.creditLimitOk(customer, parseFloat(est.total) || 0, null, invoiceDocName({}).toLowerCase()))) return;
        } catch (err) { /* the server still decides the conversion */ }
        try {
            // an estimate for $0.00 asks before it becomes a $0.00 invoice
            const inv = await SalesLines.sendAllowingZero(flags =>
                API.post(`/estimates/${id}/convert`, Object.keys(flags).length ? flags : undefined),
                InvoicesPage._overLimitOk ? { allow_over_credit_limit: true } : {});
            if (!inv) return;
            toastPosted(`Created ${invoiceDocName(inv)} #${inv.invoice_number}`);
            // another customer's job stored on the estimate was left off
            if (inv.jobs_left_off && inv.jobs_left_off.length) toast(JobPicker.leftOffNote(inv.jobs_left_off), 'info');
            closeModal();
            App.navigate('#/invoices');
        } catch (err) { toast(err.message, 'error'); }
    },

    // Email the estimate PDF by the invoice's path (same address checks and
    // Recent sends log); the recipient starts as the customer's email.
    async emailEstimate(id) {
        const est = await API.get(`/estimates/${id}`);
        // the customer's contacts that receive invoices and estimates
        // start in the CC box (#1231); either box can be changed
        const sendTo = await ContactsPanel.sendTo(est.customer_id, 'estimate');
        const email = sendTo.to;
        openModal('Email Estimate', `
            <form onsubmit="EstimatesPage.sendEmail(event, ${id})" data-sends-email>
                <div class="form-grid">
                    <div class="form-group full-width"><label>Recipient Email *</label>
                        <input name="recipient" type="email" required value="${escapeHtml(email)}"></div>
                    <div class="form-group"><label>CC ${hint('Optional. Separate addresses with commas.', 'CC')}</label>
                        <input name="cc" placeholder="office@example.com" value="${escapeHtml(sendTo.cc)}"></div>
                    <div class="form-group"><label>BCC ${hint('Optional. Hidden from the recipient.', 'BCC')}</label>
                        <input name="bcc" placeholder="books@example.com"></div>
                    <div class="form-group full-width"><label>Subject</label>
                        <input name="subject" placeholder="Estimate #${escapeHtml(est.estimate_number)}"></div>
                    <div class="form-group full-width"><label>Message ${hint('Appears at the top of the email, above the attached PDF.', 'Message')}</label>
                        <textarea name="message"></textarea></div>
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
            const res = await API.post(`/estimates/${id}/email`, {
                recipient: form.recipient.value,
                cc: form.cc.value.trim() || null,
                bcc: form.bcc.value.trim() || null,
                subject: form.subject.value.trim() || null,
                message: form.message.value,
            });
            // a copy the mail server refused is said with it
            toast(res && res.note ? `Estimate emailed. ${res.note}` : 'Estimate emailed',
                res && res.note ? 'warning' : 'success');
            closeModal();
        } catch (err) { toast(err.message, 'error'); }
    },

    lineCount: 0,
    _items: [],
    _customers: [],

    customerSelected(customerId) {
        setTimeout(() => EstimatesPage.recalc(), 0);
        if (customerId === '__new__') {
            const form = $('#est-new-customer-form');
            if (form) form.style.display = 'block';
            return;
        }
        const ncf = $('#est-new-customer-form');
        if (ncf) ncf.style.display = 'none';
        const contactSel = $('#est-contact-select');
        if (contactSel) contactSel.innerHTML = EstimatesPage.contactOptions(customerId, '');
    },

    // The contacts the estimate's customer has, for its Attn picker (#1231).
    contactOptions(customerId, selectedId = '', savedName = '') {
        if (typeof ContactsPanel === 'undefined') return '<option value="">None</option>';
        return ContactsPanel.contactOptions(EstimatesPage._customers, customerId, selectedId, savedName);
    },

    async saveNewCustomer() {
        const name = $('#est-new-cust-name').value.trim();
        if (!name) { toast(`${T('Customer')} name is required`, 'error'); return; }
        try {
            const cust = await API.post('/customers', {
                name, email: $('#est-new-cust-email').value.trim() || null,
                phone: $('#est-new-cust-phone').value.trim() || null,
            });
            EstimatesPage._customers.push(cust);
            const sel = $('#est-customer-select');
            const opt = document.createElement('option');
            opt.value = cust.id; opt.textContent = cust.name; opt.selected = true;
            sel.appendChild(opt);
            const contactSel = $('#est-contact-select');
            if (contactSel) contactSel.innerHTML = EstimatesPage.contactOptions(cust.id, '');
            $('#est-new-customer-form').style.display = 'none';
            toast(`${T('Customer')} "${cust.name}" created`);
        } catch (err) { toast(err.message, 'error'); }
    },

    cancelNewCustomer() {
        $('#est-new-customer-form').style.display = 'none';
        $('#est-customer-select').value = '';
    },

    async showForm(id = null) {
        const [customers, items, settings] = await Promise.all([
            API.get('/customers?active_only=true&tree=1'),
            API.get('/items?active_only=true'),
            API.get('/settings'),
        ]);

        let est = {
            customer_id: '',
            date: todayISO(),
            expiration_date: '',
            tax_rate: (parseFloat(settings.default_tax_rate || '0') || 0) / 100,
            notes: '',
            lines: [],
        };
        if (id) est = await API.get(`/estimates/${id}`);
        // the version the form was opened with: a save after someone else changed it is refused (#1949)
        EstimatesPage._openedVersion = (est && est.version) || null;
        if (id) await ItemQuickAdd.hold(items, est.lines);  // an item made inactive since stays on its line
        // a new construction estimate starts with the company's default terms
        else est.terms = settings.estimate_terms || '';
        // A construction estimate's layout (#774): an estimate's own (the
        // server's presentation_style), the company's setting for a new one.
        EstimatesPage._style = !Terms.isConstruction() ? null
            : (id ? (est.style || 'commercial_bid') : (settings.estimate_style === 'line_markup' ? 'line_markup' : 'commercial_bid'));
        EstimatesPage._defaultMarkup = settings.estimate_default_markup_pct || '';
        const lineMarkup = EstimatesPage.isLineMarkup();
        const classGroup = await classFormGroupHtml(est.class_id);
        const jobGroup = await jobFormGroupHtml(est.job_id, 'est-customer-select');
        await CostCodes.load();
        await CostTypes.load();
        await TradePackages.load();
        if (est.lines.length === 0) est.lines = [{ item_id: '', description: '', quantity: 1, rate: 0, ...EstimatesPage.newLine() }];

        EstimatesPage.lineCount = est.lines.length;
        EstimatesPage._items = items;
        // a reader without the cost side (#824) is shown the server's bid
        // figures: the form has no unit costs to compute them from
        EstimatesPage._readTotals = EstimatesPage.showsCost() ? null : (est.totals || null);
        EstimatesPage._readLines = est.lines;

        EstimatesPage._customers = customers;
        const custOpts = customers.map(c => `<option value="${c.id}" ${est.customer_id==c.id?'selected':''}>${escapeHtml(customerLabel(c))}</option>`).join('');

        PendingFiles.reset();  // files attached before the first save (#881)
        openModal(id ? 'Edit Estimate' : 'New Estimate', `
            <form id="est-form" onsubmit="EstimatesPage.save(event, ${id})">
                <div class="form-grid">
                    <div class="form-group"><label>${T('Customer')} *</label>
                        <select name="customer_id" id="est-customer-select" required onchange="EstimatesPage.customerSelected(this.value)"><option value="">Select...</option><option value="__new__">+ ${T('New Customer')}</option>${custOpts}</select>
                        <div id="est-new-customer-form" style="display:none; margin-top:8px; padding:8px; border:1px solid var(--gray-300); border-radius:4px; background:var(--primary-light);">
                            <div style="font-weight:700; font-size:11px; margin-bottom:6px;">Quick Add ${T('Customer')}</div>
                            <input id="est-new-cust-name" placeholder="Name *" aria-label="${T('Customer')} name" aria-required="true" style="width:100%; margin-bottom:4px;">
                            <input id="est-new-cust-email" placeholder="Email" style="width:100%; margin-bottom:4px;">
                            <input id="est-new-cust-phone" placeholder="Phone" style="width:100%; margin-bottom:4px;">
                            <div style="display:flex; gap:6px;">
                                <button type="button" class="btn btn-sm btn-primary" onclick="EstimatesPage.saveNewCustomer()">Save</button>
                                <button type="button" class="btn btn-sm btn-secondary" onclick="EstimatesPage.cancelNewCustomer()">Cancel</button>
                            </div>
                        </div></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${est.date}"></div>
                    <div class="form-group"><label>Expiration Date</label>
                        <input name="expiration_date" type="date" value="${est.expiration_date || ''}"></div>
                    <div class="form-group"><label for="est-contact-select">Attn:</label>
                        <select name="contact_id" id="est-contact-select">${EstimatesPage.contactOptions(est.customer_id, est.contact_id, est.contact_name)}</select></div>
                    <div class="form-group"><label>Sales Tax Rate (%)</label>
                        <input name="tax_rate" type="number" step="0.0001" value="${+((est.tax_rate || 0) * 100).toFixed(4)}"
                            oninput="EstimatesPage.recalc()"></div>
                    ${classGroup}${jobGroup}${TaxExempt.switchHtml(!!est.tax_exempt, 'EstimatesPage.recalc()')}
                </div>
                <h3 style="margin:16px 0 8px; font-size:14px; color:var(--gray-600);">Line Items</h3>
                <div class="table-container table-container--scroll"><table class="line-items-table">
                    <thead><tr>
                        ${lineMarkup ? EstimatesPage.markupHeadHtml() : `<th scope="col">Item</th><th scope="col">Description</th>${EstimatesPage.pkgHead()}${EstimatesPage.kindHead()}${CostCodes.headHtml()}${CostTypes.headHtml()}${EstimatesPage.costHead()}${EstimatesPage.unitHead()}<th scope="col" class="col-qty">Qty</th>
                        <th scope="col" class="col-rate">Rate</th><th scope="col" title="Sales tax applies to this line">Tax</th><th scope="col" class="col-amount">Amount</th><th scope="col" class="col-actions"></th>`}
                    </tr></thead>
                    <tbody id="est-lines">
                        ${est.lines.map((l, i) => EstimatesPage.lineRowHtml(i, l, items)).join('')}
                    </tbody>
                </table></div>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="EstimatesPage.addLine()">+ Add Line</button>
                ${EstimatesPage.markupsBlockHtml(est)}
                ${Terms.isConstruction() ? '' : `<div class="invoice-totals" id="est-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value" id="est-subtotal">$0.00</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value" id="est-tax">$0.00</span></div>
                    <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="est-total">$0.00</span></div>
                </div>`}
                ${EstimatesPage.bidTotalsPanelHtml()}
                ${EstimatesPage.termsBlockHtml(est)}
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes">${escapeHtml(est.notes || '')}</textarea></div>
                ${id ? '' : PendingFiles.stripHtml()}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Estimate</button>
                </div>
            </form>`, { wide: true, onClose: () => PendingFiles.discard() });
        typeof LineOrder !== 'undefined' && LineOrder.attach('#est-lines', { add: () => EstimatesPage.addLine(), changed: () => EstimatesPage.recalc() });
        // the Tax exempt switch follows a change of job (#864)
        TaxExempt.watchJob($('#est-form'), () => EstimatesPage.recalc());
        EstimatesPage.recalc();
    },

    // --- Construction bid shape (#551) --------------------------------------
    // Package / kind / unit columns, the markups block, the bid totals panel
    // and the Accept button all show in construction mode only; a Business or
    // Nonprofit company sees exactly the estimate form it always had.
    pkgHead() { return TradePackages.headHtml(); },

    // An estimate's cost side is the contractor's own (#824): a read-only or
    // accountant sign-in reads the estimate without it (the server leaves it
    // out), so its form has no Cost column and no Cost of work row.
    showsCost() {
        const role = typeof App !== 'undefined' ? App.role : null;
        return role !== 'readonly' && role !== 'accountant';
    },
    costHead() { return EstimatesPage.showsCost() ? `<th scope="col" title='Unit cost (budget side)'>Cost</th>` : ''; },
    costCell(line) {
        if (!EstimatesPage.showsCost()) return '';
        return `<td><input class="line-unit-cost money" type="number" step="0.0001" value="${line.unit_cost ?? ''}" placeholder="cost" title="Unit cost; in construction mode a base or alternate line is priced at cost (the markups are rows under the subtotal)" oninput="EstimatesPage.recalc()">${EstimatesPage.keptMarkupHtml(line)}</td>`;
    },
    kindHead() { return Terms.isConstruction() ? '<th scope="col" title="Base, allowance, alternate or unit price">Kind</th>' : ''; },
    unitHead() { return Terms.isConstruction() ? '<th scope="col" class="col-qty" title="Unit of measure">Unit</th>' : ''; },

    pkgCell(line) { return TradePackages.cellHtml('line-package', line.trade_package_id || null); },
    kindCell(line) {
        if (!Terms.isConstruction()) return '';
        const k = line.line_kind || 'base';
        const o = (v, label) => `<option value="${v}" ${k === v ? 'selected' : ''}>${label}</option>`;
        // the hidden accept flag rides with the line so a save carries it; the
        // Accept checkbox lives in the bid totals panel and toggles it
        return `<td><select class="line-kind" onchange="EstimatesPage.kindChanged(this)">${o('base', 'Base')}${o('allowance', 'Allowance')}${o('alternate', 'Alternate')}${o('unit_price', 'Unit price')}</select>` +
            `<input type="checkbox" class="line-alt-accepted" style="display:none" ${line.alternate_accepted ? 'checked' : ''}></td>`;
    },
    // Switching a line to Alternate lifts the rate's min=0 so a deduct can be
    // keyed (a deduct is a negative amount); switching back restores it.
    kindChanged(sel) {
        EstimatesPage.liftAlternateMins();
        EstimatesPage.recalc();
    },
    // Every rate box renders with min=0 (the sales forms share that markup);
    // an Alternate row loses it here, after render and on each kind change,
    // and gets it back when the kind changes to anything else.
    liftAlternateMins() {
        $$('#est-lines tr').forEach(row => {
            const kind = row.querySelector('.line-kind');
            const rate = row.querySelector('.line-rate');
            if (!kind || !rate) return;
            if (kind.value === 'alternate') rate.removeAttribute('min');
            else rate.setAttribute('min', '0');
        });
    },
    unitCell(line) {
        if (!Terms.isConstruction()) return '';
        return `<td><input class="line-unit" style="width:48px" value="${escapeHtml(line.unit || '')}" placeholder="EA"></td>`;
    },

    markupsBlockHtml(est) {
        if (!Terms.isConstruction() || EstimatesPage.isLineMarkup()) return '';
        const f = (name, val, label) =>
            `<div class="form-group"><label>${label} (%)</label><input name="${name}" type="number" step="0.0001" min="0" max="999.9999" value="${+(Number(val) || 0).toFixed(4)}" oninput="EstimatesPage.recalc()"></div>`;
        return `<h3 style="margin:16px 0 8px; font-size:14px; color:var(--gray-600);">Markups</h3>
            <div class="form-grid">
                ${f('gc_pct', est.gc_pct, 'General conditions')}
                ${f('insurance_pct', est.insurance_pct, 'Insurance')}
                ${f('fee_pct', est.fee_pct, 'Fee')}
                ${f('bond_pct', est.bond_pct, 'Bond')}
            </div>
            <label style="display:block; margin-top:6px;"><input type="checkbox" name="markup_allowances" ${est.markup_allowances ? 'checked' : ''} onchange="EstimatesPage.recalc()"> Apply the markups to allowances too (off by default)</label>
            <label style="display:block; margin-top:6px;"><input type="checkbox" name="show_markup_rows" ${est.show_markup_rows === false ? '' : 'checked'}> Show the markup rows on the owner's bid ${hint("Off, the owner's PDF spreads the markups into each package's price and prints one subtotal. The totals here do not change.", 'Show the markup rows')}</label>`;
    },

    // The terms / inclusions / exclusions the owner's PDF prints above the
    // acceptance block; construction only. New estimates start from Settings.
    termsBlockHtml(est) {
        if (!Terms.isConstruction()) return '';
        return `<div class="form-group" style="margin-top:12px;"><label>Terms, inclusions and exclusions</label>
            <textarea name="terms" rows="5">${escapeHtml(est.terms || '')}</textarea></div>`;
    },

    bidTotalsPanelHtml() {
        if (!Terms.isConstruction()) return '';
        const row = (label, id) => `<div class="total-row"><span class="label">${label}</span><span class="value" id="${id}">$0.00</span></div>`;
        // Markup per line (#774): the owner's three figures, then the
        // contractor's own cost, profit and margin, muted (the form is never
        // printed; the owner's PDF carries none of it).
        if (EstimatesPage.isLineMarkup()) return `<div class="invoice-totals" id="est-bid-totals" style="margin-top:8px;">
            ${row('Subtotal', 'est-bid-subtotal')}
            ${row('Tax', 'est-bid-tax')}
            <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="est-bid-grand">$0.00</span></div>
            <div id="est-bid-profit" style="margin-top:6px; font-size:11px; color:var(--text-muted);"></div>
            ${EstimatesPage.atCostWarningHtml()}
        </div>`;
        return `<div class="invoice-totals" id="est-bid-totals" style="margin-top:8px;">
            ${EstimatesPage.showsCost() ? row('Cost of work', 'est-bid-cost') : ''}
            ${row('Priced direct', 'est-bid-direct')}
            ${row('Allowances', 'est-bid-allow')}
            ${row('Subtotal', 'est-bid-subtotal')}
            ${row('General conditions', 'est-bid-gc')}
            ${row('Insurance', 'est-bid-ins')}
            ${row('Fee', 'est-bid-fee')}
            ${row('Bond', 'est-bid-bond')}
            ${row('Markup on allowances', 'est-bid-markup-allow')}
            ${row('Bid total', 'est-bid-total')}
            ${row('Tax', 'est-bid-tax')}
            <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="est-bid-grand">$0.00</span></div>
            ${EstimatesPage.atCostWarningHtml()}
            <div id="est-bid-alternates" style="margin-top:8px; font-size:11px;"></div>
            <div id="est-bid-unitprices" style="margin-top:4px; font-size:11px;"></div>
        </div>`;
    },

    // A costed estimate whose bid equals its cost says so, in both layouts,
    // so a bid is not saved at cost by accident (#774). No dialog.
    atCostWarningHtml() {
        return `<div id="est-at-cost" role="status" style="display:none; margin-top:6px; padding:4px 8px; border-left:3px solid var(--warning, #b7791f); font-size:12px;">Priced at cost: there is no markup on this estimate.</div>`;
    },

    // Every figure of the bid panel goes to the cent the way the server's
    // _q does (half away from zero), on the rounded lines (#783).
    _r(x) { return SalesLines.cents(x); },

    // The bid math the server computes (app/services/estimating.py), mirrored
    // for the live form panel. Lines stay at cost; the four markups are their
    // own figures under the subtotal, and tax covers the taxable lines and
    // their share of the markups. Reads the current rows and markup inputs (#551).
    bidTotals() {
        const pct = v => (Number(v) || 0) / 100;
        const form = $('#est-form');
        const m = n => pct(form && form[n] ? form[n].value : 0);
        // the marked-up factor an alternate's shown price uses
        const factor = (1 + m('gc_pct')) * (1 + m('insurance_pct')) * (1 + m('fee_pct')) * (1 + m('bond_pct'));
        const markupAllowances = !!(form && form.markup_allowances && form.markup_allowances.checked);
        let markupBase = 0, taxedMarkupBase = 0, allowanceTotal = 0, pricedDirect = 0, subtotal = 0, taxableSubtotal = 0, anyTaxable = false;
        // the contractor's cost (an allowance at its amount, as the server's
        // cost_total), whether any line carries a cost, and the priced lines
        // that carry none (#774)
        let costTotal = 0, anyCost = false, noCost = 0;
        const alternates = [], unitPrices = [];
        $$('#est-lines tr').forEach(row => {
            // the stable line index is the data attribute, not the row's
            // position — a removed row must not shift an alternate's handle
            const eline = Number(row.dataset ? row.dataset.eline : row.getAttribute('data-eline'));
            const kind = row.querySelector('.line-kind')?.value || 'base';
            const qty = Number(row.querySelector('.line-qty')?.value) || 0;
            const ucRaw = row.querySelector('.line-unit-cost')?.value;
            const hasCost = ucRaw !== '' && ucRaw != null;
            const cost = hasCost ? EstimatesPage._r(qty * Number(ucRaw)) : 0;
            const rate = Number(row.querySelector('.line-rate')?.value) || 0;
            const amount = EstimatesPage._r(qty * rate);
            const taxable = row.querySelector('.line-taxable')?.checked || false;
            const accepted = row.querySelector('.line-alt-accepted')?.checked || false;
            const desc = row.querySelector('.line-desc')?.value || '';
            const unit = row.querySelector('.line-unit')?.value || '';
            if (kind === 'unit_price') { unitPrices.push({ idx: eline, desc, unit, rate }); return; }
            if (kind === 'alternate') {
                // an alternate not yet taken shows its marked-up price (what
                // taking it adds); one with no cost shows its rate price. A
                // TAKEN one shows its cost, the figure that sits in the scope
                // and on the owner's PDF, its markups in the rows below.
                const shown = hasCost && !accepted ? EstimatesPage._r(amount * factor) : amount;
                alternates.push({ idx: eline, desc, amount: shown, accepted });
                if (!accepted) return;
            }
            subtotal += amount;
            if (taxable) { taxableSubtotal += amount; anyTaxable = true; }
            let base = 0;
            // the markup base is the line's price, as the server's (a line at
            // cost prices at its cost; one with its own markup, above it)
            if (kind === 'allowance') {
                allowanceTotal += amount;
                costTotal += amount;
                if (markupAllowances) base = amount;
            } else if (hasCost) { base = amount; costTotal += cost; anyCost = true; }
            else { pricedDirect += amount; if (amount) noCost += 1; }
            markupBase += base;
            if (taxable) taxedMarkupBase += base;
        });
        const gc = EstimatesPage._r(markupBase * m('gc_pct'));
        const insurance = EstimatesPage._r((markupBase + gc) * m('insurance_pct'));
        const fee = EstimatesPage._r((markupBase + gc + insurance) * m('fee_pct'));
        const bond = EstimatesPage._r((markupBase + gc + insurance + fee) * m('bond_pct'));
        const markupTotal = gc + insurance + fee + bond;
        const bid = EstimatesPage._r(subtotal + markupTotal);
        // tax covers the taxable lines and their pro-rata share of the
        // markups (the server's rule); an exempt estimate taxes nothing
        const markupShare = markupBase ? EstimatesPage._r(markupTotal * taxedMarkupBase / markupBase) : 0;
        const tax = anyTaxable ? EstimatesPage._r((taxableSubtotal + markupShare) * m('tax_rate')) : 0;
        const total = EstimatesPage._r(bid + tax);
        costTotal = EstimatesPage._r(costTotal);
        // what accepting budgets as cost: the lines' cost and the general
        // conditions, insurance and bond (the fee is the margin)
        const profit = EstimatesPage._r(bid - costTotal - gc - insurance - bond);
        const margin = bid ? Math.round(profit / bid * 10000) / 100 : 0;
        return { markupAllowances, markupBase, gc, insurance, fee, bond, markupTotal, pricedDirect, allowanceTotal, subtotal, bid, tax, total, alternates, unitPrices, costTotal, anyCost, noCost, profit, margin };
    },

    // The server's bid figures in bidTotals()'s shape, for a reader whose
    // estimate came without the cost side (#824); an alternate's handle is
    // its line's row index, as the live panel's is.
    readerBidTotals(t, lines) {
        const idx = id => (lines || []).findIndex(l => l.id === id);
        return {
            markupAllowances: !!t.markup_allowances,
            gc: Number(t.gc) || 0, insurance: Number(t.insurance) || 0,
            fee: Number(t.fee) || 0, bond: Number(t.bond) || 0,
            markupTotal: Number(t.markup_total) || 0,
            pricedDirect: Number(t.priced_direct) || 0,
            allowanceTotal: Number(t.allowance_total) || 0,
            subtotal: Number(t.subtotal) || 0,
            bid: Number(t.bid_total) || 0,
            tax: Number(t.bid_tax) || 0,
            total: Number(t.bid_total_with_tax) || 0,
            alternates: (t.alternates || []).map(a => ({ idx: idx(a.id), desc: a.description || '', amount: Number(a.amount) || 0, accepted: !!a.accepted })),
            unitPrices: (t.unit_prices || []).map(u => ({ idx: idx(u.id), desc: u.description || '', unit: u.unit || '', rate: u.rate })),
        };
    },

    renderBidTotals() {
        if (!Terms.isConstruction() || !$('#est-bid-totals')) return;
        const t = EstimatesPage._readTotals
            ? EstimatesPage.readerBidTotals(EstimatesPage._readTotals, EstimatesPage._readLines)
            : EstimatesPage.bidTotals();
        const set = (id, v) => { const el = $(`#${id}`); if (el) el.textContent = formatCurrency(v); };
        // a row shows only when it says something (#774)
        const show = (id, on) => { const el = $(`#${id}`)?.closest('.total-row'); if (el) el.style.display = on ? '' : 'none'; };
        const warn = $('#est-at-cost');
        if (warn) warn.style.display = t.anyCost && EstimatesPage._r(t.bid) === t.costTotal ? '' : 'none';
        if (EstimatesPage.isLineMarkup()) {
            set('est-bid-subtotal', t.subtotal); set('est-bid-tax', t.tax); set('est-bid-grand', t.total);
            show('est-bid-tax', t.tax !== 0);
            const note = $('#est-bid-profit');
            if (note && !EstimatesPage.showsCost()) note.textContent = '';
            else if (note) note.textContent = `Cost ${formatCurrency(t.costTotal)} · Profit ${formatCurrency(t.profit)} · Margin ${t.margin.toFixed(2)}%`
                + (t.noCost ? ` · ${t.noCost === 1 ? '1 line has' : `${t.noCost} lines have`} no cost` : '');
            return;
        }
        set('est-bid-cost', t.markupBase); set('est-bid-direct', t.pricedDirect); set('est-bid-allow', t.allowanceTotal);
        set('est-bid-subtotal', t.subtotal); set('est-bid-gc', t.gc); set('est-bid-ins', t.insurance);
        set('est-bid-fee', t.fee); set('est-bid-bond', t.bond); set('est-bid-total', t.bid);
        set('est-bid-tax', t.tax); set('est-bid-grand', t.total);
        show('est-bid-direct', t.pricedDirect !== 0); show('est-bid-allow', t.allowanceTotal !== 0);
        show('est-bid-gc', t.gc !== 0); show('est-bid-ins', t.insurance !== 0);
        show('est-bid-fee', t.fee !== 0); show('est-bid-bond', t.bond !== 0);
        show('est-bid-tax', t.tax !== 0);
        show('est-bid-markup-allow', t.allowanceTotal !== 0);
        show('est-bid-cost', EstimatesPage._r(t.markupBase) !== EstimatesPage._r(t.subtotal));
        show('est-bid-total', EstimatesPage._r(t.bid) !== EstimatesPage._r(t.total) || t.markupTotal !== 0);
        const ma = $('#est-bid-markup-allow');
        if (ma) ma.textContent = t.markupAllowances ? 'On' : 'Off';
        const alt = $('#est-bid-alternates');
        if (alt) alt.innerHTML = t.alternates.length
            ? '<strong>Alternates</strong> <span style="color:var(--gray-500)">(add / deduct)</span>' + t.alternates.map(a =>
                `<div><label><input type="checkbox" ${a.accepted ? 'checked' : ''} onchange="EstimatesPage.toggleAlternate(${a.idx}, this.checked)"> ${escapeHtml(a.desc || '(alternate)')} — ${formatCurrency(a.amount)}${a.accepted ? ' ' + hint('(taken, at cost; markups in the rows above)', a.desc || '(alternate)') : ''}</label></div>`).join('')
            : '';
        const up = $('#est-bid-unitprices');
        if (up) up.innerHTML = t.unitPrices.length
            ? '<strong>Unit prices</strong>' + t.unitPrices.map(u =>
                `<div>${escapeHtml(u.desc || '(unit price)')} — ${SalesLines.rate(u.rate)}${u.unit ? ' / ' + escapeHtml(u.unit) : ''}</div>`).join('')
            : '';
    },

    toggleAlternate(idx, checked) {
        const row = $(`[data-eline="${idx}"]`);
        const box = row && row.querySelector('.line-alt-accepted');
        if (box) box.checked = checked;
        EstimatesPage.recalc();
    },

    acceptButtonHtml(est) {
        if (!(est.job_id && est.status === 'pending')) return '';
        return `<button class="btn btn-primary" onclick="EstimatesPage.accept(${est.id})">Accept</button>`;
    },

    // What the Accept confirm says: the budget it locks (cost against the
    // bid), the lines with no cost code, and a warning when the estimate has
    // expired. Pure, for a probe.
    acceptConfirmText(est) {
        const t = est.totals || {};
        let text = Terms.text('Accepting locks the job budget to this estimate.');
        if (t.budget_cost !== undefined) {
            text = `${Terms.text('Accepting locks the job budget to this estimate')}: ${formatCurrency(t.budget_cost)} of cost against a ${formatCurrency(t.bid_total)} bid.`;
        }
        const uncoded = est.uncoded_lines || 0;
        if (uncoded) {
            text += uncoded === 1
                ? '\n\n1 line has no cost code, so its budget lands on no code.'
                : `\n\n${uncoded} lines have no cost code, so their budget lands on no code.`;
        }
        if (est.expiration_date && est.expiration_date < todayISO()) {
            text += `\n\nThis estimate expired on ${formatDate(est.expiration_date)}. Accept it anyway?`;
        }
        return text;
    },

    async accept(id) {
        let est;
        try { est = await API.get(`/estimates/${id}`); }
        catch (err) { toast(err.message, 'error'); return; }
        if (!(await askConfirm(EstimatesPage.acceptConfirmText(est)))) return;
        try {
            await API.post(`/estimates/${id}/accept`, {});
            toast(Terms.text('Estimate accepted; job budget locked'));
            closeModal();
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    // Void is offered on an estimate that is not void and did not become an
    // invoice (#1128); the server refuses one a job is built on, in a sentence.
    canVoid(est) {
        return est.status !== 'void' && est.status !== 'converted' && !est.converted_invoice_id;
    },

    // A void estimate's who, when and why, in the open: it is the estimate's state.
    voidedNoteHtml(est) {
        if (est.status !== 'void') return '';
        // stored in UTC; a stamp read back without its zone is UTC too
        const at = est.voided_at ? String(est.voided_at) : '';
        const when = at ? formatDate(/(Z|[+-]\d\d:?\d\d)$/i.test(at) ? at : at + 'Z') : '';
        const by = est.voided_by ? ` by ${escapeHtml(est.voided_by)}` : '';
        const why = est.void_reason ? `: ${escapeHtml(est.void_reason)}` : '';
        return `<div class="estimate-voided" role="status" style="margin-top:6px;color:var(--danger, #991b1b);">Voided${when ? ' ' + when : ''}${by}${why}. It is kept with its number and left out of the closing rate.</div>`;
    },

    // Void asks first, in a dialog of its own: what voiding does, an optional
    // reason, and Cancel before Void. The dialog opens on the reason, never
    // on Void (NEW-32).
    async void(id) {
        let est;
        try { est = await API.get(`/estimates/${id}`); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Void Estimate #${est.estimate_number}`, `
            <form id="estimate-void-form" onsubmit="EstimatesPage.confirmVoid(event, ${est.id})">
                <p style="margin-top:0;">Void estimate #${escapeHtml(est.estimate_number)} for ${escapeHtml(est.customer_name || '')} (${formatCurrency(est.total)})? It stays in the list with its number, marked void, and is left out of the Estimate Closing Rate. It can't be edited, converted or emailed afterwards, and a void can't be undone.</p>
                <div class="form-group">
                    <label for="estimate-void-reason">Reason (optional)</label>
                    <input id="estimate-void-reason" name="reason" maxlength="500" autocomplete="off">
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="EstimatesPage.view(${est.id})">Cancel</button>
                    <button type="submit" data-destructive class="btn btn-danger">Void Estimate</button>
                </div>
            </form>`);
    },

    async confirmVoid(e, id) {
        e.preventDefault();
        const reason = (e.target.reason.value || '').trim();
        try {
            await API.post(`/estimates/${id}/void`, { reason: reason || null });
            toast('Estimate voided');
            closeModal();
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    // Mark a bid lost: status rejected, the reason (optional) kept in the notes.
    async markLost(id) {
        const reason = await askText('Mark this estimate lost. Why? (optional)', '');
        if (reason === null) return;
        try {
            await API.post(`/estimates/${id}/lost`, { reason: reason.trim() || null });
            toast('Estimate marked lost');
            closeModal();
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    lineRowHtml(idx, line, items) {
        if (EstimatesPage.isLineMarkup()) return EstimatesPage.markupRowHtml(idx, line, items);
        return `<tr data-eline="${idx}">
            <td><select class="line-item" style="min-width:150px" onchange="EstimatesPage.itemSelected(${idx})">
                ${ItemQuickAdd.options(items, line.item_id)}</select></td>
            <td><input class="line-desc" value="${escapeHtml(line.description || '')}"></td>
            ${EstimatesPage.pkgCell(line)}${EstimatesPage.kindCell(line)}${CostCodes.cellHtml('line-cost-code', line.cost_code_id || null)}${CostTypes.cellHtml('line-cost-type', line.cost_type || null)}
            ${EstimatesPage.costCell(line)}
            ${EstimatesPage.unitCell(line)}<td><input class="line-qty" type="number" step="0.0001" value="${line.quantity || 1}" oninput="EstimatesPage.recalc()"></td>
            <td><input class="line-rate money" type="number" step="0.0001" min="0" value="${Number(line.rate) || 0}" oninput="EstimatesPage.recalc()"></td>
            <td style="text-align:center"><input type="checkbox" class="line-taxable" title="Sales tax applies to this line" ${TaxDefault.checked(line)} onchange="EstimatesPage.recalc()"></td>
            <td class="col-amount line-amount">${formatCurrency((line.quantity||1) * (line.rate||0))}</td>
            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="EstimatesPage.removeLine(${idx})">X</button></td>
        </tr>`;
    },

    // --- Markup per line (#774) ----------------------------------------------
    // A construction estimate priced line by line: Item, Description, Cost
    // Code, Cost Type, Qty, Unit, Cost, Markup %, Price, Tax, Amount. No
    // package, kind or Markups block; the server prices each line from its
    // cost and markup.
    isLineMarkup() { return Terms.isConstruction() && EstimatesPage._style === 'line_markup'; },

    // What a new row starts with: the company's default markup (blank is 0).
    newLine() {
        return EstimatesPage.isLineMarkup() ? { markup_pct: EstimatesPage._defaultMarkup !== '' ? EstimatesPage._defaultMarkup : '0' } : {};
    },

    // a reader without the cost side (#824) gets no Cost or Markup % column
    markupHeadHtml() {
        const cost = EstimatesPage.showsCost()
            ? `<th scope="col" class="col-rate" title="Unit cost">Cost</th><th scope="col" class="col-rate" title="Markup on the cost, a percent">Markup %</th>` : '';
        return `<th scope="col">Item</th><th scope="col">Description</th>${CostCodes.headHtml()}${CostTypes.headHtml()}<th scope="col" class="col-qty">Qty</th>`
            + `<th scope="col" class="col-qty" title="Unit of measure">Unit</th>${cost}`
            + `<th scope="col" class="col-rate" title="Cost plus the markup; typed when the line has no cost">Price</th><th scope="col" title="Sales tax applies to this line">Tax</th><th scope="col" class="col-amount">Amount</th><th scope="col" class="col-actions"></th>`;
    },

    markupRowHtml(idx, line, items) {
        return `<tr data-eline="${idx}">
            <td><select class="line-item" style="min-width:150px" onchange="EstimatesPage.itemSelected(${idx})">
                ${ItemQuickAdd.options(items, line.item_id)}</select></td>
            <td><input class="line-desc" value="${escapeHtml(line.description || '')}"></td>
            ${CostCodes.cellHtml('line-cost-code', line.cost_code_id || null)}${CostTypes.cellHtml('line-cost-type', line.cost_type || null)}
            <td><input class="line-qty" type="number" step="0.0001" value="${line.quantity || 1}" oninput="EstimatesPage.recalc()"></td>
            ${EstimatesPage.unitCell(line)}
            ${EstimatesPage.showsCost() ? `<td><input class="line-unit-cost money" type="number" step="0.0001" value="${line.unit_cost ?? ''}" placeholder="cost" oninput="EstimatesPage.recalc()"></td>
            <td><input class="line-markup" type="number" step="0.0001" min="-100" max="10000" value="${escapeHtml(line.markup_pct ?? '')}" oninput="EstimatesPage.recalc()"></td>` : ''}
            <td><input class="line-rate money" type="number" step="0.0001" min="0" value="${Number(line.rate) || 0}" oninput="EstimatesPage.recalc()"></td>
            <td style="text-align:center"><input type="checkbox" class="line-taxable" title="Sales tax applies to this line" ${TaxDefault.checked(line)} onchange="EstimatesPage.recalc()"></td>
            <td class="col-amount line-amount">${formatCurrency((line.quantity||1) * (line.rate||0))}</td>
            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="EstimatesPage.removeLine(${idx})">X</button></td>
        </tr>`;
    },

    // A commercial-bid line that carries its own markup (made through the
    // API) keeps it: the markup shows under the cost, and its rate shows the
    // marked-up price read-only (#774).
    // It is named by its line: nameFields puts the number right as the row
    // lands and whenever the lines change (data-line-name).
    keptMarkupHtml(line) {
        // kept on every company's rows, so a Business or Nonprofit save does
        // not drop the rule that priced the line in construction (#774);
        // only construction prices by it, so only there is it shown
        if (line.markup_pct == null) return '';
        if (!Terms.isConstruction()) return `<input type="hidden" class="line-markup" value="${escapeHtml(line.markup_pct)}">`;
        return `<label style="display:block; font-size:11px; color:var(--text-muted);">+<input class="line-markup" type="number" step="0.0001" min="-100" max="10000" style="width:64px;" value="${escapeHtml(line.markup_pct)}" aria-label="Markup percent, line 1" data-line-name title="This line's own markup on its cost" oninput="EstimatesPage.recalc()">%</label>`;
    },

    addLine() {
        const tbody = $('#est-lines');
        const idx = EstimatesPage.lineCount++;
        tbody.insertAdjacentHTML('beforeend', EstimatesPage.lineRowHtml(idx, EstimatesPage.newLine(), EstimatesPage._items));
        EstimatesPage.recalc();
    },

    removeLine(idx) {
        const row = $(`[data-eline="${idx}"]`);
        // the shared Remove line: names follow, and the keyboard stays on the form
        if (!row || !LineOrder.removeLine(row, () => EstimatesPage.recalc())) EstimatesPage.recalc();
    },

    itemSelected(idx) {
        const row = $(`[data-eline="${idx}"]`);
        if (row && ItemQuickAdd.selected(row.querySelector('.line-item'), EstimatesPage._items, () => EstimatesPage.itemSelected(idx))) return;
        const item = row && SalesLines.fillFromItem(row, EstimatesPage._items, { allowNegative: false });
        if (item) {
            // the item's standard cost is the budget side of the line; blank
            // when the item carries none, and the user can overwrite it
            const cost = row.querySelector('.line-unit-cost');
            if (cost) cost.value = item.cost && Number(item.cost) !== 0 ? item.cost : '';
            EstimatesPage.recalc();
        }
    },

    recalc() {
        if (Terms.isConstruction()) { EstimatesPage.liftAlternateMins(); EstimatesPage.syncRatesToCost(); }
        TaxExempt.enforce(EstimatesPage._customers, $('#est-customer-select')?.value, $('#est-lines'), $('#est-form'));
        const t = SalesLines.totals($('#est-lines'), $('#est-form [name="tax_rate"]')?.value);
        // Construction replaces the plain Subtotal/Tax/Total panel with the
        // bid panel (lines at cost, markups under the subtotal, #551); the
        // business form keeps the standard panel.
        if (Terms.isConstruction()) EstimatesPage.renderBidTotals();
        else SalesLines.show(t, ['est-subtotal', 'est-tax', 'est-total']);
        return t;
    },

    // In construction mode a base/alternate row that carries a unit cost is
    // priced from it: AT COST (#551), or at cost × (1 + markup / 100) when the
    // row carries a markup (#774). The rate box shows that price, is
    // read-only, and the amount follows. Clearing the cost makes the rate
    // editable again and disables the row's Markup box. Allowance and
    // unit-price rows keep an editable rate. Runs after render, inside
    // recalc, like liftAlternateMins — the pinned rate markup is untouched;
    // everything here is a runtime change.
    syncRatesToCost() {
        $$('#est-lines tr').forEach(row => {
            const kind = row.querySelector('.line-kind')?.value || 'base';
            const rate = row.querySelector('.line-rate');
            const ucEl = row.querySelector('.line-unit-cost');
            if (!rate || !ucEl) return;
            const mk = row.querySelector('.line-markup');
            const atCost = (kind === 'base' || kind === 'alternate') && ucEl.value !== '' && ucEl.value != null;
            if (mk && mk.type !== 'hidden') mk.disabled = !atCost;
            if (atCost) {
                const pct = mk && mk.value !== '' ? Number(mk.value) || 0 : null;
                rate.value = pct === null ? ucEl.value : EstimatesPage.pricedRate(ucEl.value, mk.value);
                rate.readOnly = true;
                rate.title = pct === null ? 'At cost; the markups are lines under the subtotal' : 'Cost plus the line\'s markup';
            } else {
                // clearing the cost drops the mirrored rate to 0 before it
                // unlocks, so the old cost is not left behind as a price
                if (rate.readOnly) rate.value = '0';
                rate.readOnly = false;
                rate.title = '';
            }
        });
    },

    // The server's priced_rate (#774) in exact arithmetic: cost and markup to
    // four places, then cost × (1 + markup / 100) to four, half away from
    // zero as Decimal's ROUND_HALF_UP. Floats put 3.51 at 12.5% at 3.9487.
    _units4(text) {
        const [whole, frac = ''] = Number(text).toFixed(8).split('.');
        const neg = whole.startsWith('-');
        let n = BigInt(whole.replace('-', '') + frac.slice(0, 4));
        if (Number(frac[4]) >= 5) n += 1n;
        return neg ? -n : n;
    },
    pricedRate(cost, markup) {
        const c = EstimatesPage._units4(cost), m = EstimatesPage._units4(markup);
        const num = c * (1000000n + m), den = 1000000n;
        const abs = num < 0n ? -num : num;
        let q = (abs * 2n + den) / (2n * den);
        if (num < 0n) q = -q;
        const neg = q < 0n, a = (neg ? -q : q).toString().padStart(5, '0');
        return String(Number((neg ? '-' : '') + a.slice(0, -4) + '.' + a.slice(-4)));
    },

    // A line's quantity as the save sends it: 0 is a quantity (an unpriced
    // placeholder line), only a blank box is 1.
    qtyFromRow(row) {
        const q = parseFloat(row.querySelector('.line-qty')?.value);
        return Number.isFinite(q) ? q : 1;
    },

    // A line's markup as the save sends it: none when the row has no Markup
    // box or it is blank.
    markupFromRow(row) {
        const mk = row.querySelector('.line-markup');
        // a disabled box (the line has no cost) still sends what it holds:
        // the server keeps a markup it does not price by (#774)
        if (!mk || mk.value === '') return null;
        return parseFloat(mk.value);
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        const lines = [];
        $$('#est-lines tr').forEach((row, i) => {
            lines.push({
                item_id: ItemQuickAdd.itemId(row.querySelector('.line-item')),
                description: row.querySelector('.line-desc')?.value || '',
                quantity: EstimatesPage.qtyFromRow(row),
                rate: parseFloat(row.querySelector('.line-rate')?.value) || 0,
                is_taxable: row.querySelector('.line-taxable') ? row.querySelector('.line-taxable').checked : null,
                cost_code_id: CostCodes.fromRow(row, 'line-cost-code'),
                cost_type: CostTypes.fromRow(row, 'line-cost-type'),
                unit_cost: row.querySelector('.line-unit-cost')?.value ? parseFloat(row.querySelector('.line-unit-cost').value) : null,
                markup_pct: EstimatesPage.markupFromRow(row),
                trade_package_id: TradePackages.fromRow(row, 'line-package'),
                line_kind: row.querySelector('.line-kind')?.value || 'base',
                unit: row.querySelector('.line-unit')?.value || null,
                alternate_accepted: row.querySelector('.line-alt-accepted')?.checked || false,
                line_order: i,
            });
        });

        const data = {
            customer_id: parseInt(form.customer_id.value),
            date: form.date.value,
            expiration_date: form.expiration_date.value || null,
            tax_rate: (parseFloat(form.tax_rate.value) || 0) / 100,
            notes: form.notes.value || null,
            ...(typeof ContactsPanel === 'undefined' ? {} : ContactsPanel.contactPayload(form)),
            class_id: classIdFromForm(form),
            job_id: jobIdFromForm(form),
            tax_exempt: TaxExempt.value(form),
            lines,
        };
        // Compounding markups only exist on the commercial construction form;
        // markup per line sends none of the bid tools (#774).
        if (EstimatesPage.isLineMarkup()) {
            Object.assign(data, { gc_pct: 0, insurance_pct: 0, fee_pct: 0, bond_pct: 0, markup_allowances: false, show_markup_rows: true });
            data.terms = form.terms ? form.terms.value : null;
        } else if (Terms.isConstruction()) {
            data.gc_pct = parseFloat(form.gc_pct?.value) || 0;
            data.insurance_pct = parseFloat(form.insurance_pct?.value) || 0;
            data.fee_pct = parseFloat(form.fee_pct?.value) || 0;
            data.bond_pct = parseFloat(form.bond_pct?.value) || 0;
            data.markup_allowances = !!form.markup_allowances?.checked;
            data.show_markup_rows = !!form.show_markup_rows?.checked;
            data.terms = form.terms ? form.terms.value : null;
        }

        if (!(await ZeroTotal.ask('Estimate', EstimatesPage.recalc().total))) return;
        if (!(await TxnWarn.ok(form, { editing: !!id }))) return;
        if (!(await ClassWarn.ok(form))) return;
        try {
            if (id) { await API.put(`/estimates/${id}`, data, { version: EstimatesPage._openedVersion }); toast('Estimate updated'); }
            else {
                await API.post('/estimates', { ...data, pending_attachments: PendingFiles.ids() });
                PendingFiles.saved();
                toast('Estimate created');
            }
            App.refresh();
        } catch (err) { if (err.alreadySaid) return; toast(err.message, 'error'); }
    },
};
