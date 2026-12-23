/**
 * Lien waivers received and lien notices received (#1569).
 *
 * A waiver a sub or supplier gave us: the vendor, the job, the bill (the
 * purchase order comes with the bill), the kind, the through date, the
 * amount, the day it came in, and the signed paper attached. One list,
 * opened from a vendor's page, a bill and a job's Lien papers tab, each
 * showing the waivers that are theirs.
 *
 * A lien notice received on a job keeps the dates typed from the paper.
 * SlowBooks Pro works out no deadline from them: lien periods are each
 * state's law. A notice from a second-tier party names the Sub it stands
 * behind and may ask for a joint check, which joins the paperwork facts
 * Pay Bills suggests a hold for.
 */
const LienPapers = {
    WAIVER_KINDS: {
        conditional_progress: 'Conditional progress',
        unconditional_progress: 'Unconditional progress',
        conditional_final: 'Conditional final',
        unconditional_final: 'Unconditional final',
    },
    NOTICE_KINDS: {
        preliminary: 'Preliminary notice',
        intent_to_lien: 'Notice of intent to lien',
        lien_claim: 'Lien claim',
        other: 'Other notice',
    },
    // the list a form goes back to: { filter, title, back } for the dialog,
    // or { job } for the job's tab
    _from: null,

    _qs(filter) {
        return Object.entries(filter || {})
            .filter(([, v]) => v !== null && v !== undefined && v !== '')
            .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
    },

    _kind(code) { return LienPapers.WAIVER_KINDS[code] || code; },

    _paperCell(count) {
        return count ? `${Number(count)} file${Number(count) === 1 ? '' : 's'}` : '<span style="color:var(--text-muted);">None</span>';
    },

    // Which paper a row's buttons act on, for their accessible names: the
    // visible "Open" and "Delete" alone don't say (R13), so each is named
    // "Open <this>" / "Delete <this>", as Tax Lines names its buttons.
    waiverName(w) {
        const parts = [`${LienPapers._kind(w.waiver_type)} lien waiver from ${w.vendor_name || 'no vendor'}`];
        if (w.bill_number) parts.push(`bill ${w.bill_number}`);
        if (w.received_date) parts.push(`received ${formatDate(w.received_date)}`);
        if (w.amount != null && w.amount !== '') parts.push(formatCurrency(w.amount));
        return parts.join(', ');
    },

    noticeName(n) {
        const kind = LienPapers.NOTICE_KINDS[n.notice_kind] || n.notice_kind || 'Lien notice';
        const from = n.vendor_name || n.sender_name || '';
        const parts = [from ? `${kind} from ${from}` : kind];
        if (n.received_date) parts.push(`received ${formatDate(n.received_date)}`);
        if (n.amount != null && n.amount !== '') parts.push(formatCurrency(n.amount));
        return parts.join(', ');
    },

    // The waivers' table: `hide` drops a column the list is already about.
    waiversTableHtml(rows, hide = {}) {
        if (!rows.length) {
            return '<p style="color:var(--text-muted);margin:4px 0 0;">No lien waivers received yet.</p>';
        }
        const body = rows.map(w => `<tr>
                <td>${formatDate(w.received_date)}</td>
                ${hide.vendor ? '' : `<td>${escapeHtml(w.vendor_name || '')}</td>`}
                ${hide.job ? '' : `<td>${escapeHtml(w.job_name || '')}</td>`}
                ${hide.bill ? '' : `<td>${escapeHtml(w.bill_number || '')}${w.po_number ? `<div style="color:var(--text-muted);font-size:11px;">PO ${escapeHtml(w.po_number)}</div>` : ''}</td>`}
                <td>${escapeHtml(LienPapers._kind(w.waiver_type))}</td>
                <td>${w.through_date ? formatDate(w.through_date) : ''}</td>
                <td class="amount">${formatCurrency(w.amount)}</td>
                <td>${LienPapers._paperCell(w.attachment_count)}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" aria-label="Open ${escapeHtml(LienPapers.waiverName(w))}" onclick="LienPapers.waiverForm(${w.id})">Open</button>
                    <button data-destructive class="btn btn-sm btn-danger" data-write aria-label="Delete ${escapeHtml(LienPapers.waiverName(w))}" onclick="LienPapers.deleteWaiver(${w.id})">Delete</button>
                </td>
            </tr>`).join('');
        return `<div class="table-container"><table>
                <thead><tr><th scope="col">Received</th>${hide.vendor ? '' : '<th scope="col">Vendor</th>'}${hide.job ? '' : `<th scope="col">${T('Job')}</th>`}${hide.bill ? '' : '<th scope="col">Bill</th>'}<th scope="col">Kind</th><th scope="col">Through</th><th scope="col" class="amount">Amount</th><th scope="col">Signed paper</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${body}</tbody>
            </table></div>`;
    },

    // The list in a dialog, from a vendor's page or a bill: `filter` is
    // { vendor_id } or { bill_id, vendor_id, job_id }, `back` reopens the
    // page it came from, `changed` is told of each waiver saved or deleted
    // (a waiver holds or frees the Sub's other bills: the page behind shows
    // them, round 15).
    async openWaivers(filter, title, back, changed) {
        LienPapers._from = { filter, title, back, changed };
        let rows;
        try { rows = await API.get(`/incoming-lien-waivers?${LienPapers._qs({ vendor_id: filter.vendor_id, bill_id: filter.bill_id })}`); }
        catch (err) { toast(err.message, 'error'); return; }
        const hide = { vendor: !!filter.vendor_id, bill: !!filter.bill_id, job: !!filter.bill_id };
        openModal(title || 'Lien waivers received', `
            <div class="settings-h-row" style="margin-bottom:8px;"><span>${rows.length} on file</span>${hint('The waivers subs and suppliers give you for what you paid them: conditional or unconditional, for a progress payment or the final one. Attach the signed paper to each. An unconditional waiver for a paid bill is what Pay Bills looks for before it suggests holding the Sub\'s next bill.', 'Lien waivers received')}</div>
            ${LienPapers.waiversTableHtml(rows, hide)}
            <div class="form-actions">
                <button class="btn btn-primary" data-write onclick="LienPapers.waiverForm(null, LienPapers._from.filter)">+ Record waiver</button>
                ${back ? '<button class="btn btn-secondary" onclick="LienPapers._goBack()">Back</button>' : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
    },

    _goBack() {
        const from = LienPapers._from;
        if (from && typeof from.back === 'function') from.back(); else closeModal();
    },

    // A waiver was saved or deleted: the page the list was opened from
    // hears of it before the list is drawn again.
    async _changed() {
        const from = LienPapers._from;
        if (from && typeof from.changed === 'function') await from.changed();
    },

    // After a save or a delete: the list the form came from, drawn again.
    // `turn` (modalCloseCount() before the save): a dialog closed while
    // the save, or the page behind it, was still finishing stays closed;
    // 2.33.0 opened the list of waivers again over the page.
    async _return(turn) {
        const from = LienPapers._from;
        if (from && from.job) {
            closeModal();
            if (typeof JobsPage !== 'undefined' && JobsPage._job) await JobsPage.setTab('lienpapers');
            return;
        }
        if (turn !== undefined && modalCloseCount() !== turn) return;
        if (from && from.filter) { await LienPapers.openWaivers(from.filter, from.title, from.back, from.changed); return; }
        closeModal();
    },

    // The job's Lien papers tab (construction): its waivers and notices.
    async jobTabHtml(job) {
        LienPapers._from = { job };
        const [waivers, notices] = await Promise.all([
            API.get(`/incoming-lien-waivers?job_id=${Number(job.id)}`),
            API.get(`/lien-notices?job_id=${Number(job.id)}`),
        ]);
        return `
            <div class="settings-h-row"><h3 style="margin:0;font-size:14px;">Lien waivers received</h3>${hint('The waivers subs and suppliers on this job gave you, with the signed paper attached. An unconditional one for a paid bill is what Pay Bills looks for before it suggests holding the Sub\'s next bill on the job.', 'Lien waivers received')}</div>
            ${LienPapers.waiversTableHtml(waivers, { job: true })}
            <div style="margin:8px 0 18px;"><button class="btn btn-sm btn-primary" data-write onclick="LienPapers.waiverForm(null, { job_id: ${Number(job.id)} })">+ Record waiver</button></div>
            <div class="settings-h-row"><h3 style="margin:0;font-size:14px;">Lien notices received</h3>${hint('Preliminary notices, notices of intent to lien and lien claims you received on this job, with the dates on the paper as you type them. SlowBooks Pro works out no deadline from them: lien periods are set by each state\'s law and change, so check them with your attorney.', 'Lien notices received')}</div>
            ${LienPapers.noticesTableHtml(notices)}
            <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="LienPapers.noticeForm(null, ${Number(job.id)})">+ Record notice</button></div>`;
    },

    // ---- a waiver's form -------------------------------------------------
    async waiverForm(id, preset = {}) {
        let w = null, vendors, jobs, files = [];
        try {
            [vendors, jobs] = await Promise.all([
                API.get('/vendors?active_only=true'),
                API.get('/jobs'),
            ]);
            if (id) {
                [w, files] = await Promise.all([
                    API.get(`/incoming-lien-waivers/${Number(id)}`),
                    API.get(`/attachments/incoming_lien_waiver/${Number(id)}`),
                ]);
            }
        } catch (err) { toast(err.message, 'error'); return; }
        const cur = w || {};
        const vendorId = String(cur.vendor_id || preset.vendor_id || '');
        // an inactive vendor already on the waiver stays on the list
        if (w && !vendors.some(v => String(v.id) === vendorId)) vendors.push({ id: w.vendor_id, name: w.vendor_name });
        const jobId = String(cur.job_id || preset.job_id || '');
        const vendorOpts = vendors.map(v => `<option value="${v.id}" ${String(v.id) === vendorId ? 'selected' : ''}>${escapeHtml(v.name)}</option>`).join('');
        const jobOpts = jobs.map(j => `<option value="${j.id}" ${String(j.id) === jobId ? 'selected' : ''}>${escapeHtml(j.name)}</option>`).join('');
        // The bill the waiver is on, or the bill the dialog was opened from,
        // is in the Bill box from the start: the vendor's bills are read
        // after the form is shown, and a Save pressed before they came in
        // recorded the waiver with no bill (round 16).
        const billPick = String(cur.bill_id || preset.bill_id || '');
        const billOpt = billPick ? `<option value="${escapeHtml(billPick)}" selected>${cur.bill_number ? escapeHtml(cur.bill_number) : 'This bill'}</option>` : '';
        const kind = cur.waiver_type || preset.waiver_type || 'unconditional_progress';
        const kindOpts = Object.entries(LienPapers.WAIVER_KINDS).map(([k, v]) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${v}</option>`).join('');
        const fileRows = files.map(a => `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                ${a.missing ? `<span>${escapeHtml(a.filename)}</span>` : `<a href="/api/attachments/download/${a.id}" target="_blank">${escapeHtml(a.filename)}</a>`}
                ${a.file_size == null ? '' : `<span style="color:var(--text-muted);">(${formatFileSize(a.file_size)})</span>`}
                <button type="button" data-destructive data-write aria-label="Delete attachment" class="btn btn-sm btn-danger" onclick="LienPapers.deletePaper(${a.id}, ${Number(id)}, 'incoming_lien_waiver')" style="padding:0 4px; font-size:10px;">X</button>
                ${storedFileNote(a)}
            </div>`).join('');
        openModal(id ? 'Lien waiver received' : 'Record a lien waiver received', `
            <form id="lien-waiver-form" onsubmit="LienPapers.saveWaiver(event, ${id ? Number(id) : 'null'})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label for="lw-vendor">Vendor *</label>
                        <select id="lw-vendor" name="vendor_id" required ${id ? 'disabled' : ''} onchange="LienPapers.loadBills(this.value)">
                            <option value="">Select...</option>${vendorOpts}</select></div>
                    <div class="form-group"><label for="lw-job">${T('Job')}</label>
                        <select id="lw-job" name="job_id"><option value="">None, or the bill's</option>${jobOpts}</select></div>
                    <div class="form-group"><label for="lw-bill">Bill</label>
                        <select id="lw-bill" name="bill_id" data-no-search><option value="">None</option>${billOpt}</select></div>
                    <div class="form-group"><label for="lw-kind">Kind *</label>
                        <select id="lw-kind" name="waiver_type" required>${kindOpts}</select></div>
                    <div class="form-group"><label for="lw-through">Through date</label>
                        <input id="lw-through" name="through_date" type="date" value="${escapeHtml(cur.through_date || '')}"></div>
                    <div class="form-group"><label for="lw-amount">Amount *</label>
                        <input id="lw-amount" name="amount" class="money" type="number" step="any" required value="${cur.amount != null ? escapeHtml(String(cur.amount)) : ''}"></div>
                    <div class="form-group"><label for="lw-received">Received *</label>
                        <input id="lw-received" name="received_date" type="date" required value="${escapeHtml(cur.received_date || todayISO())}"></div>
                    <div class="form-group"><label for="lw-signed">Signed by</label>
                        <input id="lw-signed" name="signed_by" maxlength="100" autocomplete="off" value="${escapeHtml(cur.signed_by || '')}"></div>
                    <div class="form-group full-width"><label for="lw-notes">Notes</label>
                        <textarea id="lw-notes" name="notes" rows="2">${escapeHtml(cur.notes || '')}</textarea></div>
                    <div class="form-group full-width"><label for="lw-file">Signed paper</label>
                        ${fileRows ? `<div id="lw-files" style="font-size:11px; margin-bottom:4px;">${fileRows}</div>` : ''}
                        <input id="lw-file" type="file" data-write style="font-size:11px;"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="LienPapers._return()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Waiver</button>
                </div>
            </form>`);
        LienPapers._billPick = billPick;
        if (vendorId) await LienPapers.loadBills(vendorId);
    },
    _billPick: '',

    // The vendor's bills, newest first, in the Bill box.
    async loadBills(vendorId) {
        const sel = document.getElementById('lw-bill');
        if (!sel) return;
        let bills = [];
        if (vendorId) {
            // bills that can't be read leave the box as it is, with the bill it holds
            try { bills = await fetchAllPages(`/bills?vendor_id=${Number(vendorId)}`); } catch (e) { return; }
        }
        // the form was closed or drawn again while the bills were read
        if (document.getElementById('lw-bill') !== sel) return;
        const pick = LienPapers._billPick;
        sel.innerHTML = '<option value="">None</option>' + bills.filter(b => b.status !== 'void' || String(b.id) === pick)
            .map(b => `<option value="${b.id}" ${String(b.id) === pick ? 'selected' : ''}>${escapeHtml(b.bill_number)} (${formatDate(b.date)}, ${formatCurrency(b.total)})</option>`).join('');
    },

    async saveWaiver(e, id) {
        e.preventDefault();
        const form = e.target;
        const v = name => (form.elements[name] && form.elements[name].value) || '';
        const num = name => (v(name) ? Number(v(name)) : null);
        const body = {
            job_id: num('job_id'),
            bill_id: num('bill_id'),
            waiver_type: v('waiver_type'),
            through_date: v('through_date') || null,
            amount: v('amount'),
            received_date: v('received_date') || null,
            signed_by: v('signed_by') || null,
            notes: v('notes') || null,
        };
        const turn = modalCloseCount();
        try {
            let saved;
            if (id) saved = await API.put(`/incoming-lien-waivers/${Number(id)}`, body);
            else saved = await API.post('/incoming-lien-waivers', { vendor_id: num('vendor_id'), ...body });
            await LienPapers._paperAfterSave('incoming_lien_waiver', saved.id, document.getElementById('lw-file'), 'waiver');
            toast(id ? 'Lien waiver saved' : 'Lien waiver recorded');
            await LienPapers._changed();
            await LienPapers._return(turn);
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    async deleteWaiver(id) {
        if (!(await askConfirm('Delete this lien waiver and its signed paper?', { danger: true }))) return;
        const turn = modalCloseCount();
        try {
            await API.del(`/incoming-lien-waivers/${Number(id)}`);
            toast('Lien waiver deleted');
            await LienPapers._changed();
            await LienPapers._return(turn);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The file picked on the form, through the app's own upload path.
    async _uploadPaper(kind, recordId, input) {
        if (!input || !input.files || !input.files[0]) return;
        const formData = new FormData();
        formData.append('file', input.files[0]);
        const resp = await API.fetch(`/api/attachments/${kind}/${Number(recordId)}`, { method: 'POST', body: formData });
        if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
    },

    // After the record saved: its file, and a refused file said without
    // keeping the form open (a second Save would record it twice).
    async _paperAfterSave(kind, recordId, input, noun) {
        try { await LienPapers._uploadPaper(kind, recordId, input); }
        catch (err) { toast(`The ${noun} was saved; its file was not: ${err.message}`, 'error'); }
    },

    async deletePaper(attachmentId, recordId, kind) {
        if (!(await askConfirm('Delete this file?', { danger: true }))) return;
        try {
            await API.del(`/attachments/${Number(attachmentId)}`);
            toast('File deleted');
            if (kind === 'lien_notice') await LienPapers.noticeForm(recordId);
            else await LienPapers.waiverForm(recordId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- notices received on a job ----------------------------------------
    noticesTableHtml(rows) {
        if (!rows.length) return '<p style="color:var(--text-muted);margin:4px 0 0;">No lien notices received yet.</p>';
        const body = rows.map(n => `<tr>
                <td>${formatDate(n.received_date)}</td>
                <td>${escapeHtml(n.vendor_name || n.sender_name || '')}${n.subcontractor_name ? `<div class="hint">for ${escapeHtml(n.subcontractor_name)}</div>` : ''}</td>
                <td>${escapeHtml(LienPapers.NOTICE_KINDS[n.notice_kind] || n.notice_kind)}</td>
                <td>${n.joint_check ? '<span class="badge badge-draft">Joint check</span>' : ''}</td>
                <td>${n.notice_date ? formatDate(n.notice_date) : ''}</td>
                <td class="amount">${n.amount != null ? formatCurrency(n.amount) : ''}</td>
                <td>${LienPapers._paperCell(n.attachment_count)}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" aria-label="Open ${escapeHtml(LienPapers.noticeName(n))}" onclick="LienPapers.noticeForm(${n.id})">Open</button>
                    <button data-destructive class="btn btn-sm btn-danger" data-write aria-label="Delete ${escapeHtml(LienPapers.noticeName(n))}" onclick="LienPapers.deleteNotice(${n.id})">Delete</button>
                </td>
            </tr>`).join('');
        return `<div class="table-container"><table>
                <thead><tr><th scope="col">Received</th><th scope="col">From</th><th scope="col">Kind</th><th scope="col">Joint check</th><th scope="col">Date on the notice</th><th scope="col" class="amount">Amount</th><th scope="col">Paper</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${body}</tbody>
            </table></div>`;
    },

    async noticeForm(id, jobId) {
        let n = null, vendors, files = [];
        try {
            vendors = await API.get('/vendors?active_only=true');
            if (id) {
                [n, files] = await Promise.all([
                    API.get(`/lien-notices/${Number(id)}`),
                    API.get(`/attachments/lien_notice/${Number(id)}`),
                ]);
            }
        } catch (err) { toast(err.message, 'error'); return; }
        const cur = n || {};
        const vendorId = String(cur.vendor_id || '');
        if (n && n.vendor_id && !vendors.some(v => String(v.id) === vendorId)) vendors.push({ id: n.vendor_id, name: n.vendor_name });
        const vendorOpts = vendors.map(v => `<option value="${v.id}" ${String(v.id) === vendorId ? 'selected' : ''}>${escapeHtml(v.name)}</option>`).join('');
        // A second-tier party's notice (a supplier or sub-subcontractor of
        // one of your Subs): the Sub it stands behind, and whether it asked
        // to be paid by joint check
        const subId = String(cur.subcontractor_id || '');
        const subs = vendors.filter(v => v.vendor_type === 'sub');
        if (n && n.subcontractor_id && !subs.some(v => String(v.id) === subId)) subs.push({ id: n.subcontractor_id, name: n.subcontractor_name });
        const subOpts = subs.map(v => `<option value="${v.id}" ${String(v.id) === subId ? 'selected' : ''}>${escapeHtml(v.name)}</option>`).join('');
        const kind = cur.notice_kind || 'preliminary';
        const kindOpts = Object.entries(LienPapers.NOTICE_KINDS).map(([k, v]) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${v}</option>`).join('');
        const job = cur.job_id || jobId;
        const fileRows = files.map(a => `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                ${a.missing ? `<span>${escapeHtml(a.filename)}</span>` : `<a href="/api/attachments/download/${a.id}" target="_blank">${escapeHtml(a.filename)}</a>`}
                <button type="button" data-destructive data-write aria-label="Delete attachment" class="btn btn-sm btn-danger" onclick="LienPapers.deletePaper(${a.id}, ${Number(id)}, 'lien_notice')" style="padding:0 4px; font-size:10px;">X</button>
            </div>`).join('');
        openModal(id ? 'Lien notice received' : 'Record a lien notice received', `
            <form id="lien-notice-form" onsubmit="LienPapers.saveNotice(event, ${id ? Number(id) : 'null'}, ${Number(job)})" data-amount-form>
                <p style="color:var(--text-muted);margin-top:0; font-size:12px;">Type the dates as the notice shows them. SlowBooks Pro works out no deadline from them.</p>
                <div class="form-grid">
                    <div class="form-group"><label for="ln-vendor">From vendor</label>
                        <select id="ln-vendor" name="vendor_id"><option value="">Not a vendor (type the name)</option>${vendorOpts}</select></div>
                    <div class="form-group"><label for="ln-sender">Sender's name</label>
                        <input id="ln-sender" name="sender_name" maxlength="200" autocomplete="off" value="${escapeHtml(cur.sender_name || '')}"></div>
                    <div class="form-group"><label for="ln-kind">Kind *</label>
                        <select id="ln-kind" name="notice_kind" required>${kindOpts}</select></div>
                    <div class="form-group"><label for="ln-date">Date on the notice</label>
                        <input id="ln-date" name="notice_date" type="date" value="${escapeHtml(cur.notice_date || '')}"></div>
                    <div class="form-group"><label for="ln-received">Received *</label>
                        <input id="ln-received" name="received_date" type="date" required value="${escapeHtml(cur.received_date || todayISO())}"></div>
                    <div class="form-group"><label for="ln-amount">Amount claimed</label>
                        <input id="ln-amount" name="amount" class="money" type="number" step="any" value="${cur.amount != null ? escapeHtml(String(cur.amount)) : ''}"></div>
                    <div class="form-group"><label for="ln-sub">Works for (your Sub) ${hint('For a notice from a supplier or sub-subcontractor of one of your Subs: the Sub it stands behind. Leave it at None for a notice from your own Sub or anyone else.', 'Works for')}</label>
                        <select id="ln-sub" name="subcontractor_id"><option value="">None</option>${subOpts}</select></div>
                    <div class="form-group"><label for="ln-joint" style="font-weight:normal;">
                        <input id="ln-joint" type="checkbox" name="joint_check" ${cur.joint_check ? 'checked' : ''} aria-describedby="ln-joint-help" style="width:auto; vertical-align:middle; margin-right:6px;">
                        Joint check asked for</label>
                        <div class="hint" id="ln-joint-help">The sender asked to be paid by a check made out to it and the Sub together. While this is checked, the Sub's open bills on this job show it as a suggested hold, or are held when Hold bills for missing paperwork is on. Clear it once the joint check is arranged.</div></div>
                    <div class="form-group full-width"><label for="ln-notes">Notes</label>
                        <textarea id="ln-notes" name="notes" rows="2">${escapeHtml(cur.notes || '')}</textarea></div>
                    <div class="form-group full-width"><label for="ln-file">The notice</label>
                        ${fileRows ? `<div style="font-size:11px; margin-bottom:4px;">${fileRows}</div>` : ''}
                        <input id="ln-file" type="file" data-write style="font-size:11px;"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="LienPapers._return()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Notice</button>
                </div>
            </form>`);
    },

    async saveNotice(e, id, jobId) {
        e.preventDefault();
        const form = e.target;
        const v = name => (form.elements[name] && form.elements[name].value) || '';
        const body = {
            vendor_id: v('vendor_id') ? Number(v('vendor_id')) : null,
            sender_name: v('sender_name') || null,
            notice_kind: v('notice_kind'),
            notice_date: v('notice_date') || null,
            received_date: v('received_date') || null,
            amount: v('amount') === '' ? null : v('amount'),
            notes: v('notes') || null,
            subcontractor_id: v('subcontractor_id') ? Number(v('subcontractor_id')) : null,
            joint_check: !!(form.elements.joint_check && form.elements.joint_check.checked),
        };
        try {
            const saved = id
                ? await API.put(`/lien-notices/${Number(id)}`, body)
                : await API.post('/lien-notices', { job_id: Number(jobId), ...body });
            await LienPapers._paperAfterSave('lien_notice', saved.id, document.getElementById('ln-file'), 'notice');
            toast(id ? 'Lien notice saved' : 'Lien notice recorded');
            await LienPapers._return();
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    async deleteNotice(id) {
        if (!(await askConfirm('Delete this lien notice and its file?', { danger: true }))) return;
        try {
            await API.del(`/lien-notices/${Number(id)}`);
            toast('Lien notice deleted');
            await LienPapers._return();
        } catch (err) { toast(err.message, 'error'); }
    },
};

window.LienPapers = LienPapers;
