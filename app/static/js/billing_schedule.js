/**
 * Billing schedule — the job's Billing schedule tab (#1090), on every
 * company type.
 *
 * A customer's purchase order billed in milestones: the PO number and value,
 * and the milestones it is invoiced in ("25% upon order", "50% upon
 * delivery"). A milestone waits on an event marked complete here, or on a
 * date; one that is ready is invoiced on its own, once. The tiles keep the
 * running view: PO value, invoiced, paid, unpaid and left to bill.
 *
 * A milestone's Taxable box (off unless ticked) decides whether its invoice
 * line is taxed. Its amount is before tax, as the PO value is: invoiced and
 * left to bill count milestone amounts, and a taxable milestone's invoice
 * adds sales tax on top.
 *
 * A job uses one billing tool: a job on a billing schedule has no schedule
 * of values or pay applications, and the other way round (the server says
 * so in a sentence).
 *
 * The schedule reads Complete once every milestone is on an invoice (the
 * server's `status`). The job's approved change orders are listed below the
 * milestones for reference: they are billed on their own invoices and are in
 * none of the tiles. The customer's PO is attached to the schedule with the
 * Attachments panel every saved document has.
 */
const BillingSchedulePage = {
    STATUS: { pending: 'Pending', ready: 'Ready to invoice', invoiced: 'Invoiced', paid: 'Paid' },
    // A milestone is billed on an invoice, never a pledge, on a nonprofit
    // too: it prints as one (NEW-289).
    DOC: 'Invoice', // literal face
    CHANGE_ORDERS_NOTE: 'Approved change orders are billed on their own invoices. They are not part of this schedule: not in the PO value, invoiced, left to bill, paid or unpaid.',
    _job: null,
    _schedule: null,

    money(v) { return (v === null || v === undefined) ? '' : formatCurrency(v); },

    // What the schedule's number is called: a nonprofit's schedule holds a
    // grant agreement, so its number is the award's ("Award number",
    // "Award 123"). Not a dictionary key: a vendor's PO keeps its name.
    poWord() { return Terms.isNonprofit() ? 'Award' : 'PO'; },

    // Prose in the company's own words, with one exception: a milestone is
    // billed on an invoice, never a pledge, on a nonprofit too (it prints as
    // an Invoice), so the invoice words are kept and only the rest is
    // reworded ("job" -> "grant", "customer" -> "donor"). Each piece between
    // the invoice words is reworded on its own.
    say(text) {
        if (typeof Terms === 'undefined' || !Terms.text) return text;
        return String(text).split(/(\binvoic\w*)/i)
            .map((piece, i) => (i % 2 ? piece : Terms.text(piece))).join('');
    },

    async html(job) {
        BillingSchedulePage._job = job;
        const list = await API.get(`/billing-schedules?job_id=${job.id}`);
        const s = (list || [])[0] || null;
        BillingSchedulePage._schedule = s;
        // the panel's list fills once the tab is on the page
        if (s && typeof InvoicesPage !== 'undefined') setTimeout(() => InvoicesPage.loadAttachments('billing_schedule', s.id), 0);
        return (s ? BillingSchedulePage.scheduleHtml(s) : BillingSchedulePage.emptyHtml())
            + '<div id="bs-form-area" style="margin-top:16px"></div>'
            + (s && typeof InvoicesPage !== 'undefined' ? `<div id="bs-files"><p style="font-size:11px;color:var(--text-muted);margin:16px 0 -8px 0">${escapeHtml(BillingSchedulePage.say('Attach the customer’s purchase order here.'))}</p>${InvoicesPage.attachmentsPanelHtml('billing_schedule', s.id)}</div>` : '')
            + (s && typeof activityPanelHtml !== 'undefined' ? activityPanelHtml('billing_schedule', s.id) : '');
    },

    // The job's approved change orders, for reference: outside the
    // schedule's figures, each opening on the Change orders tab.
    changeOrdersHtml(s) {
        const cos = s.change_orders || [];
        if (!cos.length) return '';
        const m = BillingSchedulePage.money;
        const body = cos.map(co => `<tr>
            <td>${escapeHtml(co.number)}</td>
            <td>${escapeHtml(co.title || '')}${co.description ? `<div style="color:var(--text-muted);white-space:pre-wrap">${escapeHtml(co.description)}</div>` : ''}</td>
            <td>${co.approved_on ? escapeHtml(formatDate(co.approved_on)) : ''}</td>
            <td class="amount">${m(co.amount)}</td>
            <td class="actions"><button class="btn btn-sm btn-secondary" onclick="BillingSchedulePage.openChangeOrder(${co.id})" aria-label="Open change order ${escapeHtml(co.number)}">Open</button></td>
        </tr>`).join('');
        return `<h4 style="font-size:12px;text-transform:uppercase;color:var(--text-muted);margin:16px 0 4px 0">Approved change orders</h4>
            <p id="bs-co-note" style="font-size:12px;margin:0 0 6px 0">${escapeHtml(BillingSchedulePage.say(BillingSchedulePage.CHANGE_ORDERS_NOTE))}</p>
            <div class="table-container"><table class="data-table" id="bs-change-orders" style="font-size:12px">
                <caption class="visually-hidden">Approved change orders, billed on their own invoices</caption>
                <thead><tr><th scope="col">Number</th><th scope="col">Description</th><th scope="col">Approved</th><th scope="col" class="amount">Amount</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${body}</tbody>
            </table></div>`;
    },

    // A change order opens on the job's Change orders tab. A read-only or
    // accountant sign-in is never shown that tab's form, and a company out
    // of construction mode has no such tab: there it opens as its PDF.
    async openChangeOrder(id) {
        const locked = typeof App !== 'undefined' && App.isLocked && App.isLocked();
        if (locked || !JobsPage.tabLabels().changeorders) {
            window.open(`/api/change-orders/${Number(id)}/pdf`, '_blank');
            return;
        }
        await JobsPage.setTab('changeorders');
        await JobsPage.coEdit(id);
        const form = $('#co-form');
        if (form) form.scrollIntoView({ block: 'nearest' });
    },

    emptyHtml() {
        return `<p style="font-size:12px;color:var(--text-muted);max-width:640px">${escapeHtml(BillingSchedulePage.say('This job has no billing schedule. A billing schedule holds a customer\'s purchase order and the milestones it is invoiced in, and keeps track of what has been invoiced and what is left to bill.'))}</p>
            <div class="form-actions" data-write style="justify-content:flex-start">
                <button class="btn btn-primary" onclick="BillingSchedulePage.edit()">+ Billing schedule</button>
            </div>`;
    },

    // What a milestone waits on, in words.
    waitsOn(m) {
        const parts = [];
        if (m.event) parts.push(escapeHtml(m.event));
        if (m.due_date) parts.push(`${m.event ? 'expected ' : ''}${escapeHtml(formatDate(m.due_date))}`);
        return parts.join(', ');
    },

    tilesHtml(s) {
        const m = BillingSchedulePage.money;
        const tile = (label, value, title) => `<div style="min-width:120px;" title="${title || ''}">
            <div style="font-size:11px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.05em">${label}</div>
            <div style="font-size:16px;font-weight:700">${value}</div></div>`;
        return `<div id="bs-tiles" style="display:flex;gap:16px;flex-wrap:wrap;margin:12px 0 18px 0">
            ${tile(T('PO value'), m(s.total_amount))}
            ${tile('Invoiced', m(s.invoiced), 'Milestone amounts on an invoice, before tax')}
            ${tile('Paid', m(s.paid), 'Received on the milestones’ invoices, sales tax included')}
            ${tile('Unpaid', m(s.unpaid), 'Still owed on the milestones’ invoices, sales tax included')}
            ${tile(escapeHtml(BillingSchedulePage.say('Ready to invoice')), m(s.ready))}
            ${tile('Left to bill', m(s.unbilled), escapeHtml(BillingSchedulePage.say('PO value less the milestone amounts invoiced, before tax')))}
            ${s.unscheduled ? tile('Not on a milestone', m(s.unscheduled), escapeHtml(Terms.text('PO value no milestone covers yet'))) : ''}
        </div>`;
    },

    // Why a milestone's button is unavailable (#1647), or ''.
    rowOff(m, action) {
        const billed = m.status === 'invoiced' || m.status === 'paid';
        const onInvoice = BillingSchedulePage.say('This milestone is already on an invoice');
        switch (action) {
        case 'complete':
            if (m.status === 'pending' || (m.status === 'ready' && !m.completed_on)) return '';
            return billed ? onInvoice : 'This milestone is already complete';
        case 'invoice':
            if (m.status === 'ready') return '';
            return billed ? onInvoice : BillingSchedulePage.say('This milestone is not ready to invoice: mark it complete, or wait for its date');
        case 'reopen':
            if (m.status === 'ready' && m.completed_on) return '';
            return billed ? onInvoice : 'This milestone has not been marked complete';
        case 'view':
            return m.invoice_id ? '' : BillingSchedulePage.say('This milestone is not on an invoice yet');
        default:
            return '';
        }
    },

    // Every button on every milestone, in its place (#1647)
    rowActions(m) {
        const off = a => BillingSchedulePage.rowOff(m, a);
        return [
            rowAction('Mark complete', `BillingSchedulePage.complete(${m.id})`, { attrs: 'data-write title="Record the day this milestone was reached"', off: off('complete') }),
            rowAction(BillingSchedulePage.DOC, `BillingSchedulePage.invoice(${m.id})`, { cls: 'btn-primary', attrs: 'data-write', off: off('invoice') }),
            rowAction('Reopen', `BillingSchedulePage.reopen(${m.id})`, { attrs: 'data-write title="Take back the completion"', off: off('reopen') }),
            rowAction('View invoice', `InvoicesPage.view(${m.invoice_id})`, { off: off('view'), read: true }),
        ].filter(Boolean).join(' ');
    },

    scheduleHtml(s) {
        const m = BillingSchedulePage.money;
        const body = (s.milestones || []).map(r => `<tr>
            <td>${r.line_no}</td>
            <td>${escapeHtml(r.description)}</td>
            <td class="amount">${r.percent === null || r.percent === undefined ? '' : `${r.percent}%`}</td>
            <td class="amount">${m(r.amount)}</td>
            <td>${r.is_taxable ? 'Yes' : ''}</td>
            <td>${BillingSchedulePage.waitsOn(r)}</td>
            <td>${r.completed_on ? escapeHtml(formatDate(r.completed_on)) : ''}</td>
            <td><span class="badge">${escapeHtml(BillingSchedulePage.say(BillingSchedulePage.STATUS[r.status] || r.status))}</span></td>
            <td>${r.invoice_number ? `${escapeHtml(r.invoice_number)}${r.invoice_date ? ` <span style="color:var(--text-muted)">${escapeHtml(formatDate(r.invoice_date))}</span>` : ''}` : ''}</td>
            <td class="actions">${BillingSchedulePage.rowActions(r)}</td>
        </tr>`).join('');
        return `<h4 style="font-size:12px;text-transform:uppercase;color:var(--text-muted);margin:4px 0 0 0">Billing schedule${s.po_number ? ` · ${BillingSchedulePage.poWord()} ${escapeHtml(s.po_number)}` : ''}${s.po_date ? ` · ${escapeHtml(formatDate(s.po_date))}` : ''}${s.status === 'complete' ? ` <span class="badge" id="bs-status" title="${escapeHtml(BillingSchedulePage.say(`Every milestone is on an invoice${s.unscheduled ? `; ${BillingSchedulePage.money(s.unscheduled)} of the PO value is on no milestone` : ''}`))}">Complete</span>` : ''}</h4>
            ${BillingSchedulePage.tilesHtml(s)}
            <div class="table-container"><table class="data-table" id="bs-milestones" style="font-size:12px">
                <caption class="visually-hidden">Milestones</caption>
                <thead><tr>
                    <th scope="col">#</th><th scope="col">Milestone</th><th scope="col" class="amount">Percent</th><th scope="col" class="amount">Amount</th><th scope="col">Taxable</th>
                    <th scope="col">Waits on</th><th scope="col">Completed</th><th scope="col">Status</th><th scope="col">${BillingSchedulePage.DOC}</th><th scope="col" class="actions">Actions</th>
                </tr></thead>
                <tbody>${body || '<tr><td colspan="10" style="color:var(--text-muted)">No milestones yet. Edit the schedule to add them.</td></tr>'}</tbody>
            </table></div>
            ${s.notes ? `<p style="font-size:12px;margin:8px 0 0 0;white-space:pre-wrap">${escapeHtml(s.notes)}</p>` : ''}
            ${BillingSchedulePage.changeOrdersHtml(s)}
            <div class="form-actions" data-write style="justify-content:flex-start;margin-top:8px;gap:6px">
                <button class="btn btn-secondary" onclick="BillingSchedulePage.edit()">Edit schedule</button>
                <button data-destructive class="btn btn-danger" onclick="BillingSchedulePage.remove()">Delete schedule</button>
            </div>`;
    },

    async refresh() { await JobsPage.setTab('billing'); },

    edit() {
        const area = $('#bs-form-area');
        if (!area) return;
        const s = BillingSchedulePage._schedule || { milestones: [] };
        area.innerHTML = BillingSchedulePage.formHtml(s);
        BillingSchedulePage.recalc();
        const first = $('#bs-po');
        if (first) first.focus();
    },

    rowHtml(r) {
        r = r || {};
        // a milestone on an invoice is what was billed: shown, not edited
        const d = r.invoice_id ? 'disabled' : '';
        const n = (v) => (v === null || v === undefined) ? '' : v;
        return `<tr class="bs-line" data-id="${r.id || ''}" data-locked="${r.invoice_id ? '1' : ''}" data-cents="${r.invoice_id ? Math.round(Number(r.amount) * 100) : ''}">
            <td><input class="bs-desc" ${d} required maxlength="200" aria-label="Milestone description" value="${escapeHtml(r.description || '')}" placeholder="${Terms.isNonprofit() ? 'Year 1 payment' : '25% upon order'}"></td>
            <td class="amount"><input class="bs-pct" ${d} type="number" step="0.0001" min="0" max="100" aria-label="${Terms.text('Percent of the PO value')}" value="${n(r.percent)}" oninput="BillingSchedulePage.recalc(this)" style="width:80px"></td>
            <td class="amount"><input class="bs-amt money" ${d} type="number" step="any" aria-label="Amount" value="${r.percent === null || r.percent === undefined ? n(r.amount) : ''}" oninput="BillingSchedulePage.recalc(this)" style="width:110px"></td>
            <td class="amount bs-line-amt"></td>
            <td style="text-align:center"><input class="bs-tax" ${d} type="checkbox" aria-label="Taxable: its invoice adds sales tax on top of the amount" ${r.is_taxable ? 'checked' : ''}></td>
            <td><input class="bs-event" ${d} maxlength="200" aria-label="Event the milestone waits on" value="${escapeHtml(r.event || '')}" placeholder="${Terms.isNonprofit() ? 'Interim report accepted' : 'Drawing approval'}"></td>
            <td><input class="bs-due" ${d} type="date" aria-label="Date due or expected" value="${r.due_date || ''}"></td>
            <td>${d ? `<span style="color:var(--text-muted)">On invoice ${escapeHtml(r.invoice_number || '')}</span>` : '<button type="button" class="btn btn-sm btn-secondary" aria-label="Remove milestone" onclick="this.closest(\'tr\').remove(); BillingSchedulePage.recalc()">✕</button>'}</td>
        </tr>`;
    },

    formHtml(s) {
        const rows = (s.milestones || []).map(r => BillingSchedulePage.rowHtml(r)).join('');
        return `<form id="bs-form" data-write onsubmit="BillingSchedulePage.save(event)" data-amount-form>
            <h4 style="font-size:12px;text-transform:uppercase;color:var(--text-muted);margin:4px 0 6px 0">${s.id ? 'Edit billing schedule' : 'New billing schedule'}</h4>
            <div class="form-grid">
                <div class="form-group"><label for="bs-po">${BillingSchedulePage.poWord()} number</label><input id="bs-po" maxlength="100" value="${escapeHtml(s.po_number || '')}"></div>
                <div class="form-group"><label for="bs-po-date">${T('PO date')}</label><input id="bs-po-date" type="date" value="${s.po_date || ''}"></div>
                <div class="form-group"><label for="bs-total">${T('PO value')}</label><input id="bs-total" class="money" data-field="total_amount" type="number" step="any" required value="${s.total_amount ?? ''}" oninput="BillingSchedulePage.recalc()"></div>
                <div class="form-group full-width"><label for="bs-notes">Notes</label><textarea id="bs-notes" rows="2">${escapeHtml(s.notes || '')}</textarea></div>
            </div>
            <div class="table-container"><table class="data-table" id="bs-lines" style="font-size:12px">
                <caption class="visually-hidden">${Terms.text('Milestones: give each a percent of the PO value or a fixed amount')}</caption>
                <thead><tr>
                    <th scope="col">Milestone</th><th scope="col" class="amount">Percent</th><th scope="col" class="amount">or amount</th><th scope="col" class="amount">Comes to</th><th scope="col">Taxable</th>
                    <th scope="col">Waits on (event)</th><th scope="col">Date due or expected</th><th scope="col"></th>
                </tr></thead>
                <tbody id="bs-line-body">${rows}</tbody>
                <tfoot id="bs-line-foot"></tfoot>
            </table></div>
            <p style="color:var(--text-muted); font-size:11px; margin:4px 0 0 0;">${escapeHtml(BillingSchedulePage.say('A milestone with an event is ready to invoice when you mark it complete. One with only a date is ready when the date arrives. Amounts are before tax: tick Taxable and the milestone\'s invoice adds sales tax on top.'))}</p>
            <div class="form-actions" style="justify-content:flex-start;gap:8px">
                <button type="button" class="btn btn-sm btn-secondary" onclick="BillingSchedulePage.addRow()">+ Add milestone</button>
                <button type="submit" class="btn btn-primary">Save Billing Schedule</button>
                <button type="button" class="btn btn-secondary" onclick="BillingSchedulePage.refresh()">Cancel</button>
            </div>
        </form>`;
    },

    addRow() {
        const body = $('#bs-line-body');
        if (!body) return;
        body.insertAdjacentHTML('beforeend', BillingSchedulePage.rowHtml({}));
        const input = body.lastElementChild.querySelector('.bs-desc');
        if (input) input.focus();
        BillingSchedulePage.recalc();
    },

    // What a milestone row comes to, in cents: its percent of the PO value
    // (rounded half up, as the server rounds it) or its fixed amount. Pure.
    lineCents(totalCents, percent, amount) {
        if (percent !== '' && percent !== null && percent !== undefined && !isNaN(Number(percent))) {
            return Math.round((totalCents * Math.round(Number(percent) * 10000)) / 1000000 + 1e-9);
        }
        if (amount === '' || amount === null || amount === undefined || isNaN(Number(amount))) return 0;
        return Math.round(Number(amount) * 100);
    },

    // What every row comes to, in cents, as the server settles it. rows are
    // { percent, amount, locked, cents }: a locked row is on an invoice and
    // stays at the cents it was billed for. Percents that add up to exactly
    // 100 add up to exactly the PO value: the last percent row not on an
    // invoice takes the odd cents (50% and 50% of 1,000.01 are 500.01 and
    // 500.00). Pure.
    splitCents(totalCents, rows) {
        const isPct = (r) => r.percent !== '' && r.percent !== null && r.percent !== undefined && !isNaN(Number(r.percent));
        const natural = rows.map(r => BillingSchedulePage.lineCents(totalCents, r.percent, r.amount));
        const out = rows.map((r, i) => (r.locked && r.cents !== '' && r.cents !== null && r.cents !== undefined) ? Number(r.cents) : natural[i]);
        let units = 0, sum = 0, last = -1;
        rows.forEach((r, i) => {
            if (!isPct(r)) return;
            units += Math.round(Number(r.percent) * 10000);
            sum += natural[i];
            if (!r.locked) last = i;
        });
        if (units === 1000000 && last >= 0) out[last] = natural[last] + (totalCents - sum);
        return out;
    },

    // Each row's amount and the footer: scheduled, and what the PO value
    // has left (or how far the milestones run past it). Typing a percent
    // clears the row's amount and the other way round: a milestone is one
    // or the other.
    recalc(source) {
        if (source && source.value !== '') {
            const row = source.closest('tr');
            const other = row.querySelector(source.classList.contains('bs-pct') ? '.bs-amt' : '.bs-pct');
            if (other) other.value = '';
        }
        const totalCents = Math.round(Number($('#bs-total')?.value || 0) * 100);
        let scheduled = 0;
        const trs = Array.from($$('#bs-line-body tr.bs-line'));
        const each = BillingSchedulePage.splitCents(totalCents, trs.map(tr => ({
            percent: tr.querySelector('.bs-pct').value,
            amount: tr.querySelector('.bs-amt').value,
            locked: !!tr.dataset.locked,
            cents: tr.dataset.cents,
        })));
        trs.forEach((tr, i) => {
            scheduled += each[i];
            tr.querySelector('.bs-line-amt').textContent = formatCurrency(each[i] / 100);
        });
        const foot = $('#bs-line-foot');
        const left = totalCents - scheduled;
        if (foot) {
            foot.innerHTML = `<tr><td colspan="3" class="amount"><strong>Milestones</strong></td><td class="amount"><strong>${formatCurrency(scheduled / 100)}</strong></td>
                <td colspan="4" role="status" style="${left < 0 ? 'color:var(--text-danger)' : 'color:var(--text-muted)'}">${left < 0
                    ? Terms.text(`${formatCurrency(-left / 100)} more than the PO value`)
                    : left > 0 ? Terms.text(`${formatCurrency(left / 100)} of the PO value is not on a milestone`) : Terms.text('The milestones add up to the PO value')}</td></tr>`;
        }
        return { scheduled, left };
    },

    collect() {
        const val = (id) => ($(id)?.value || '').trim();
        const milestones = $$('#bs-line-body tr.bs-line').map(tr => {
            const pct = tr.querySelector('.bs-pct').value;
            const amt = tr.querySelector('.bs-amt').value;
            const line = {
                description: tr.querySelector('.bs-desc').value.trim(),
                event: tr.querySelector('.bs-event').value.trim() || null,
                due_date: tr.querySelector('.bs-due').value || null,
                is_taxable: tr.querySelector('.bs-tax').checked,
            };
            if (tr.dataset.id) line.id = parseInt(tr.dataset.id, 10);
            // the numbers travel as typed, so the server judges the cents
            if (pct !== '') line.percent = pct;
            else if (amt !== '') line.amount = amt;
            return line;
        });
        return {
            po_number: val('#bs-po') || null,
            po_date: val('#bs-po-date') || null,
            total_amount: val('#bs-total'),
            notes: val('#bs-notes') || null,
            milestones,
        };
    },

    async save(e) {
        e.preventDefault();
        const s = BillingSchedulePage._schedule;
        const body = BillingSchedulePage.collect();
        try {
            if (s) await API.put(`/billing-schedules/${s.id}`, body);
            else await API.post('/billing-schedules', { job_id: BillingSchedulePage._job.id, ...body });
            toast('Billing schedule saved', 'success');
            await BillingSchedulePage.refresh();
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async remove() {
        const s = BillingSchedulePage._schedule;
        if (!s) return;
        if (!(await askConfirm('Delete this billing schedule, its milestones and its attachments?', { danger: true }))) return;
        try {
            await API.del(`/billing-schedules/${s.id}`);
            toast('Billing schedule deleted', 'success');
            await BillingSchedulePage.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    async _askDate(question) {
        const typed = await askText(question, todayISO());
        if (typed === null) return null;
        const value = typed.trim() || todayISO();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) {
            toast('Type the date as YYYY-MM-DD, like 2026-03-31.', 'error');
            return null;
        }
        return value;
    },

    async complete(id) {
        const s = BillingSchedulePage._schedule;
        const on = await BillingSchedulePage._askDate('The day this milestone was reached (YYYY-MM-DD):');
        if (on === null) return;
        try {
            await API.post(`/billing-schedules/${s.id}/milestones/${id}/complete`, { completed_on: on });
            toast('Milestone marked complete. It is ready to invoice.', 'success');
            await BillingSchedulePage.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    async reopen(id) {
        const s = BillingSchedulePage._schedule;
        if (!(await askConfirm('Take back this milestone’s completion? It will wait on its event again.'))) return;
        try {
            await API.post(`/billing-schedules/${s.id}/milestones/${id}/reopen`, {});
            toast('Milestone reopened', 'success');
            await BillingSchedulePage.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    // Invoice one milestone. A customer past their credit limit is asked
    // about, as on any invoice (SalesLines.sendAllowingZero).
    async invoice(id) {
        const s = BillingSchedulePage._schedule;
        const m = (s.milestones || []).find(r => r.id === id);
        if (!m) return;
        // "any": a tax-exempt customer or job is charged none
        const tax = m.is_taxable ? ' plus any sales tax' : '';
        const date = await BillingSchedulePage._askDate(`Invoice this milestone for ${formatCurrency(m.amount)}${tax}? Invoice date (YYYY-MM-DD):`);
        if (date === null) return;
        try {
            const made = await SalesLines.sendAllowingZero(
                (flags) => API.post(`/billing-schedules/${s.id}/milestones/${id}/invoice`, { date, ...flags }));
            if (!made) return;
            toast(`${BillingSchedulePage.DOC} ${made.invoice_number} made for ${formatCurrency(made.total)}`, 'success');
            await BillingSchedulePage.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },
};
window.BillingSchedulePage = BillingSchedulePage;
