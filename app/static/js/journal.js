/**
 * Manual Journal Entries — Create, view, and void journal entries
 */
const JournalPage = {
    // 'adjusting' shows the accountant's adjusting entries alone (#341)
    _show: 'all',

    // The list's Sort (#687): 'date' (entry date, as before) or 'entered'
    // (newest entered first), kept per computer; the From / To range
    // holds for this visit only.
    _SORT_KEY: 'slowbooks-journal-sort',
    _from: '',
    _to: '',

    // The list pages (#817): a hundred entries at a time, newest first,
    // the Show, Sort and range kept from page to page. With no From or To
    // the server reads the current fiscal year; either box widens it.
    _skip: 0,
    _page: null,

    sortChoice() {
        let v = '';
        try { v = localStorage.getItem(JournalPage._SORT_KEY) || ''; } catch (e) { /* the default */ }
        return v === 'entered' ? 'entered' : 'date';
    },

    listPath() {
        // built by hand: the node probes have no URLSearchParams
        const parts = [];
        if (JournalPage._from) parts.push('start_date=' + encodeURIComponent(JournalPage._from));
        if (JournalPage._to) parts.push('end_date=' + encodeURIComponent(JournalPage._to));
        const sort = JournalPage.sortChoice();
        if (sort !== 'date') parts.push('sort=' + encodeURIComponent(sort));
        if (JournalPage._skip > 0) parts.push('skip=' + JournalPage._skip);
        const base = JournalPage._show === 'adjusting' ? '/journal?adjusting=true' : '/journal';
        if (!parts.length) return base;
        return base + (base.includes('?') ? '&' : '?') + parts.join('&');
    },

    // the page of entries the server answered, kept for Previous / Next
    async _load() {
        let page = await API.get(JournalPage.listPath());
        // a page past the end (entries voided or the filter narrowed in
        // another window): back to the first
        if (JournalPage._skip > 0 && !(page.entries || []).length) {
            JournalPage._skip = 0;
            page = await API.get(JournalPage.listPath());
        }
        JournalPage._page = page;
        return page;
    },

    // "Entries 101–200 of 3,001", or "3 entries" when one page holds them
    // all; "in this date range" once From or To is set, "this fiscal year"
    // for the list the page opens on
    countText(page) {
        const total = Number(page.total) || 0;
        const shown = (page.entries || []).length;
        const where = page.default_range ? ' this fiscal year' : ' in this date range';
        const n = value => Number(value).toLocaleString('en-US');
        if (total > shown || (page.skip || 0) > 0) {
            const first = shown ? page.skip + 1 : 0;
            return `Entries ${n(first)}\u2013${n(page.skip + shown)} of ${n(total)}${where}`;
        }
        return `${n(total)} ${total === 1 ? 'entry' : 'entries'}${where}`;
    },

    // what the list the page opens on holds, and how to see the rest
    rangeNote(page) {
        if (!page.default_range || !page.start_date) return '';
        return `This fiscal year, ${formatDate(page.start_date)} to ${formatDate(page.end_date)}. Set From or To to see entries from other dates.`;
    },

    async render() {
        const page = await JournalPage._load();
        const entries = page.entries;
        const sort = JournalPage.sortChoice();
        const ranged = !!(JournalPage._from || JournalPage._to);
        // The accountant's sign-in keeps this page's own controls (#340):
        // the server lets it post journal entries and void its own.
        let html = `
            <div class="page-header">
                <h2>Journal Entries</h2>
                <button class="btn btn-primary" data-accountant-ok onclick="JournalPage.showForm()">+ New Journal Entry</button>
            </div>
            <div style="display:flex; flex-wrap:wrap; gap:12px; align-items:flex-end; margin-bottom:12px;">
                <div class="form-group" style="max-width:260px; margin-bottom:0;">
                    <label for="journal-show">Show</label>
                    <select id="journal-show" data-no-search data-readonly-ok onchange="JournalPage.setShow(this.value)">
                        <option value="all" ${JournalPage._show === 'all' ? 'selected' : ''}>All entries</option>
                        <option value="adjusting" ${JournalPage._show === 'adjusting' ? 'selected' : ''}>Adjusting entries only</option>
                    </select>
                </div>
                <div class="form-group" style="max-width:260px; margin-bottom:0;">
                    <label for="journal-sort">Sort</label>
                    <select id="journal-sort" data-no-search data-readonly-ok onchange="JournalPage.setSort(this.value)">
                        <option value="date" ${sort === 'date' ? 'selected' : ''}>By entry date</option>
                        <option value="entered" ${sort === 'entered' ? 'selected' : ''}>By date entered</option>
                    </select>
                </div>
                <div class="form-group" style="margin-bottom:0;">
                    <label for="journal-from">From</label>
                    <input type="date" id="journal-from" data-readonly-ok value="${escapeHtml(JournalPage._from)}" onblur="JournalPage.setRange()" onkeydown="JournalPage.rangeKey(event)">
                </div>
                <div class="form-group" style="margin-bottom:0;">
                    <label for="journal-to">To</label>
                    <input type="date" id="journal-to" data-readonly-ok value="${escapeHtml(JournalPage._to)}" onblur="JournalPage.setRange()" onkeydown="JournalPage.rangeKey(event)">
                </div>
            </div>
            <p id="journal-count" role="status" style="color:var(--gray-500); margin:0 0 4px;">${escapeHtml(JournalPage.countText(page))}</p>
            <p id="journal-range-note" style="color:var(--gray-500); margin:0 0 8px; font-size:11px;">${escapeHtml(JournalPage.rangeNote(page))}</p>`;

        html += `<div id="journal-list">${JournalPage.listHtml(entries, ranged)}${JournalPage.pagerHtml(page)}</div>`;
        return html;
    },

    // Previous / Next under the rows, when the filter holds more than a page
    pagerHtml(page) {
        const total = Number(page.total) || 0;
        const skip = page.skip || 0;
        const shown = (page.entries || []).length;
        if (skip === 0 && shown >= total) return '';
        const prev = skip > 0;
        const next = skip + shown < total;
        return `<div id="journal-pager" style="display:flex; gap:8px; margin-top:8px;">
            <button type="button" id="journal-prev" class="btn btn-sm btn-secondary" data-readonly-ok ${prev ? '' : 'disabled'} onclick="JournalPage.turn(-1)">Previous ${page.limit}</button>
            <button type="button" id="journal-next" class="btn btn-sm btn-secondary" data-readonly-ok ${next ? '' : 'disabled'} onclick="JournalPage.turn(1)">Next ${page.limit}</button>
        </div>`;
    },

    // a page back or on; the filters and sort stay as they are
    async turn(step) {
        const page = JournalPage._page || { skip: 0, limit: 100, total: 0 };
        const limit = page.limit || 100;
        const skip = Math.max(0, (page.skip || 0) + step * limit);
        if (skip >= (page.total || 0) && step > 0) return;
        JournalPage._skip = skip;
        await JournalPage._redrawList();
        const id = step > 0 ? 'journal-next' : 'journal-prev';
        const button = document.getElementById(id);
        if (button && !button.disabled) button.focus();
        else {
            const count = document.getElementById('journal-count');
            if (count) { count.setAttribute('tabindex', '-1'); count.focus(); }
        }
    },

    // the rows under the controls; drawn alone when the range changes (W-99)
    listHtml(entries, ranged) {
        let out = '';
        if (entries.length === 0) {
            out += `<div class="empty-state"><p>${ranged ? 'No journal entries in this date range' : JournalPage._show === 'adjusting' ? 'No adjusting entries this fiscal year' : 'No journal entries this fiscal year'}</p></div>`;
        } else {
            out += `<div class="table-container"><table>
                <thead><tr><th scope="col">ID</th><th scope="col">Date</th><th scope="col">Description</th><th scope="col">Reference</th><th scope="col">Posted by</th>
                <th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th><th scope="col" class="actions">Actions</th></tr></thead><tbody>`;
            for (const e of entries) {
                out += `<tr>
                    <td>${e.id}</td>
                    <td>${formatDate(e.date)}</td>
                    <td>${escapeHtml(e.description)}${JournalPage.adjustingMark(e)}${e.voided ? ' <span class="journal-voided" style="color:var(--danger);font-weight:700;">Voided</span>' : ''}</td>
                    <td>${escapeHtml(e.reference || '')}</td>
                    <td>${escapeHtml(e.posted_by || '')}</td>
                    <td class="amount">${formatCurrency(e.total_debit)}</td>
                    <td class="amount">${formatCurrency(e.total_credit)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="JournalPage.view(${e.id})">View</button>
                        ${JournalPage.rowEditHtml(e)}
                        ${JournalPage.rowVoidHtml(e)}
                    </td>
                </tr>`;
            }
            out += '</tbody></table></div>';
        }
        return out;
    },

    setShow(value) {
        JournalPage._show = value === 'adjusting' ? 'adjusting' : 'all';
        JournalPage._skip = 0;
        App.navigate('#/journal');
    },

    async setSort(value) {
        try { localStorage.setItem(JournalPage._SORT_KEY, value === 'entered' ? 'entered' : 'date'); } catch (e) { /* this view only */ }
        JournalPage._skip = 0;
        await JournalPage._redraw('journal-sort');
    },

    // A date box fires `change` as soon as any segment makes a valid date
    // (the first year digit gives year 0002), so the boxes are never
    // rebuilt while one is being typed into (2.31.5 gate, W-99): the range
    // takes effect when the box is left (blur) or Enter is pressed, and
    // only the list under the controls is drawn again.
    rangeKey(event) {
        if (event.key === 'Enter') { event.preventDefault(); JournalPage.setRange(); }
    },

    async setRange() {
        const from = document.getElementById('journal-from');
        const to = document.getElementById('journal-to');
        const next = { from: (from && from.value) || '', to: (to && to.value) || '' };
        if (next.from === JournalPage._from && next.to === JournalPage._to) return;
        JournalPage._from = next.from;
        JournalPage._to = next.to;
        JournalPage._skip = 0;
        await JournalPage._redrawList();
    },

    // the list and its count again, the controls left as they are
    async _redrawList() {
        const page = await JournalPage._load();
        const entries = page.entries;
        const count = document.getElementById('journal-count');
        const ranged = !!(JournalPage._from || JournalPage._to);
        if (count) count.textContent = JournalPage.countText(page);
        const note = document.getElementById('journal-range-note');
        if (note) note.textContent = JournalPage.rangeNote(page);
        const host = document.getElementById('journal-list');
        // Tab out of a date box can land on a row's button just before the
        // blur redraws the rows under it (2.31.5 round 2, W-104): then the
        // keyboard goes to the count line, which says what the range did.
        const inRows = !!(host && document.activeElement && host.contains(document.activeElement));
        if (host) host.innerHTML = JournalPage.listHtml(entries, ranged) + JournalPage.pagerHtml(page);
        if (inRows && count) { count.setAttribute('tabindex', '-1'); count.focus(); }
    },

    // the list again, the keyboard back on the control that changed it
    async _redraw(focusId) {
        await App.navigate('#/journal');
        const el = document.getElementById(focusId);
        if (el) el.focus();
    },

    // "Adjusting" beside an adjusting entry's description (#341)
    adjustingMark(e) {
        return e.is_adjusting ? ' <span class="badge" title="An adjusting entry" style="font-size:9px;">Adjusting</span>' : '';
    },

    // A journal entry voids here with a reversing entry: hand-typed, or an
    // import's (the lists IIF's opening balances, a Transaction Detail by
    // Account journal, a migration's), or a posting the QuickBooks Online
    // import made. A document's own posting (a bill payment, a deposit...)
    // voids from its document, so its view offers no Void. The server says
    // which is which (voidable); the page used to allow hand-typed and
    // QuickBooks Online entries only, so a wrong opening-balance import had
    // no way out. An accountant's sign-in voids only what it posted (#340):
    // the server refuses the rest, so the button is not offered.
    canVoid(e) {
        if (typeof App !== 'undefined' && App.isAccountant && App.isAccountant() && !(e.posted_by && e.posted_by === App.username)) return false;
        if (e.voidable === undefined) {
            // an entry from a server that does not say (before 2.23.5): a
            // journal of its own, by its source, and not a reversal
            const source = e.source_type || '';
            return !source.endsWith('_void') && !e.voided
                && ['manual', 'qbo_journal', 'qbo_ledger', 'iif_import', 'qb_ledger_import', 'opening_balance'].includes(source);
        }
        return !!e.voidable && !e.voided;
    },

    // Edit on the page and in the view (#673), by the register's rule
    // (#388): a hand-entered entry, not voided, not a reversal and not a
    // document's posting; never for the accountant's sign-in, whose PUT the
    // server refuses. The server says which (editable); a reconciled line
    // or a closed period is refused on save, with its sentence.
    canEdit(e) {
        if (typeof App !== 'undefined' && App.isAccountant && App.isAccountant()) return false;
        return !!e.editable && !e.voided;
    },

    // The list's Edit and Void (#1647): on every row, in their places; one
    // the entry rules out is unavailable and says why. The accountant's
    // sign-in still sees neither where its rules leave them out.
    rowEditHtml(e) {
        if (typeof App !== 'undefined' && App.isAccountant && App.isAccountant()) return '';
        const off = e.voided ? 'A void entry cannot be edited'
            : e.editable ? '' : 'Only a hand-entered entry is edited here: an imported entry or a document\'s posting is corrected where it came from';
        return rowAction('Edit', `JournalPage.editEntry(${e.id})`, { attrs: 'data-write', off });
    },

    rowVoidHtml(e) {
        const live = JournalPage.canVoid(e);
        // the accountant's sign-in voids only its own entries: no grayed Void
        if (!live && typeof App !== 'undefined' && App.isAccountant && App.isAccountant()) return '';
        const source = e.source_type || '';
        const off = live ? '' : e.voided ? 'This entry is already void'
            : source.endsWith('_void') ? 'This entry is a reversal: it voids another entry'
                : source === 'item_opening' ? 'An item\'s opening stock is corrected with an inventory adjustment'
                    : 'A document\'s posting is voided from its document';
        return rowAction('Void', `JournalPage.void(${e.id})`, { cls: 'btn-danger', attrs: 'data-destructive data-accountant-ok', off });
    },

    // The register an entry was posted from, opened with the entry in its
    // list (#663): a register opens on the From date it was last read from,
    // and that can be after this entry's date.
    async _registerHref(entry) {
        const id = Number(entry.register_account_id);
        if (typeof BankingPage === 'undefined' || typeof BankingPage.hrefShowing !== 'function') return `#/banking/${id}`;
        try { return await BankingPage.hrefShowing(id, entry.date); } catch (e) { return `#/banking/${id}`; }
    },

    // A card charge or a transfer changed from a report line (#689) is
    // viewed as its journal entry: "Replaced by …" / "Replaces …", each to
    // the other's own address.
    _replaceLinks(entry) {
        const kinds = { cc_charge: n => `#/cc-charges/${n}`, transfer: n => `#/banking/transfers/${n}` };
        const href = kinds[entry.source_type];
        return href && typeof Replace !== 'undefined' ? Replace.links(entry, entry.source_type, href) : '';
    },

    async view(id) {
        const entry = await API.get(`/journal/${id}`);
        // the Cost Code column is decided by CostCodes.any(): load the list
        // here too, not only when a form opens (2.31.4 gate, NEW-196)
        if (CostCodes._list === null && CostCodes.load) await CostCodes.load();
        const registerHref = entry.register_account_id ? await JournalPage._registerHref(entry) : '';
        // a Job column when a line has one (#672)
        const jobCol = entry.lines.some(l => l.job_id);
        let linesHtml = entry.lines.map(l =>
            `<tr><td>${accountLabel(l, l.account_path || l.account_name)}</td>
             <td>${escapeHtml(l.description || '')}</td>
             ${jobCol ? `<td class="je-line-job">${escapeHtml(l.job_name || '')}</td>` : ''}
             ${CostCodes.viewCellHtml(l.cost_code_id)}
             <td class="amount">${l.debit > 0 ? formatCurrency(l.debit) : ''}</td>
             <td class="amount">${l.credit > 0 ? formatCurrency(l.credit) : ''}</td></tr>`
        ).join('');

        openModal(`Journal Entry #${entry.id}`, `
            <div style="margin-bottom:12px;">
                <strong>Date:</strong> ${formatDate(entry.date)}<br>
                <strong>Description:</strong> ${escapeHtml(entry.description)}<br>
                ${entry.reference ? `<strong>Reference:</strong> ${escapeHtml(entry.reference)}<br>` : ''}
                <strong>Type:</strong> ${escapeHtml(sourceWord(entry.source_type, entry.source_kind, entry.doc_label))}${entry.is_adjusting ? ' · <strong>Adjusting entry</strong>' : ''}${entry.basis === 'accrual' ? ' · <strong>Accrual only</strong>' : entry.basis === 'cash' ? ' · <strong>Cash only</strong>' : ''}<br>
                ${entry.posted_by ? `<strong>Posted by:</strong> ${escapeHtml(entry.posted_by)}` : ''}
                ${entry.register_account_id ? `<div id="journal-register-note" style="margin-top:6px; color:var(--gray-500);">Posted from the bank register of <a href="${escapeHtml(registerHref)}">${escapeHtml(entry.register_account_name)}</a>; edit it there.</div>` : ''}
                ${entry.voided ? '<div class="journal-voided" style="color:var(--danger);font-weight:700;margin-top:6px;">Voided</div>' : ''}
                ${JournalPage._replaceLinks(entry)}
            </div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Account</th><th scope="col">Description</th>${jobCol ? `<th scope="col">${T('Job')}</th>` : ''}${CostCodes.headHtml()}<th scope="col" class="amount">Debit</th><th scope="col" class="amount">Credit</th></tr></thead>
                <tbody>${linesHtml}</tbody>
            </table></div>
            <div class="invoice-totals">
                <div class="total-row"><span class="label">Total Debit</span><span class="value">${formatCurrency(entry.total_debit)}</span></div>
                <div class="total-row"><span class="label">Total Credit</span><span class="value">${formatCurrency(entry.total_credit)}</span></div>
            </div>
            <div data-accountant-ok style="margin-top:12px; border-top:1px solid var(--gray-300); padding-top:8px;">
                <div style="font-weight:700; font-size:12px; margin-bottom:4px;">Attachments</div>
                <div id="journal-attachments-list" style="margin-bottom:8px; font-size:11px;">Loading...</div>
                <div style="display:flex; gap:6px; align-items:center;">
                    <input type="file" id="journal-attach-file" aria-label="File to attach" style="font-size:11px;">
                    <button class="btn btn-sm btn-secondary" onclick="JournalPage.uploadAttachment(${entry.id})">Attach</button>
                </div>
            </div>
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('journal_entry', entry.id)}
            <div class="form-actions">
                ${JournalPage.canEdit(entry) ? `<button class="btn btn-secondary" data-write onclick="JournalPage.editEntry(${entry.id})">Edit</button>` : ''}
                ${JournalPage.canVoid(entry) ? `<button data-destructive data-accountant-ok class="btn btn-danger" onclick="JournalPage.void(${entry.id})">Void</button>` : ''}
                ${!entry.voided ? `<button class="btn btn-secondary" data-write title="Keep this entry as a memorized transaction, to enter again on a schedule" onclick="MemorizedPage.memorizeJournal(${entry.id})">Memorize</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        JournalPage.loadAttachments(entry.id);
    },

    // The receipt behind a manual entry (#281): the same files, the same
    // routes, as an expense's or a bill's.
    async loadAttachments(id) {
        const el = $('#journal-attachments-list');
        if (!el) return;
        try {
            const attachments = await API.get(`/attachments/journal_entry/${id}`);
            if (attachments.length === 0) {
                el.innerHTML = '<span style="color:var(--text-muted);">No attachments</span>';
            } else {
                el.innerHTML = attachments.map(a =>
                    `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                        ${a.missing ? `<span>${escapeHtml(a.filename)}</span>` : `<a href="/api/attachments/download/${a.id}" target="_blank">${escapeHtml(a.filename)}</a>`}
                        ${a.file_size == null ? '' : `<span style="color:var(--gray-400);">(${formatFileSize(a.file_size)})</span>`}
                        <button data-destructive aria-label="Delete attachment" class="btn btn-sm btn-danger" onclick="JournalPage.deleteAttachment(${a.id},${id})" style="padding:0 4px; font-size:10px;">X</button>
                        ${storedFileNote(a)}
                    </div>`
                ).join('');
            }
        } catch (e) { el.innerHTML = ''; }
    },

    async uploadAttachment(id) {
        const fileInput = $('#journal-attach-file');
        if (!fileInput?.files[0]) { toast('Select a file first', 'error'); return; }
        const formData = new FormData();
        formData.append('file', fileInput.files[0]);
        try {
            const resp = await API.fetch(`/api/attachments/journal_entry/${id}`, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
            toast('Attachment uploaded');
            fileInput.value = '';
            JournalPage.loadAttachments(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteAttachment(attachmentId, id) {
        if (!(await askConfirm('Delete this attachment?', { danger: true }))) return;
        try {
            await API.del(`/attachments/${attachmentId}`);
            toast('Attachment deleted');
            JournalPage.loadAttachments(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    _lineCount: 0,
    _accounts: [],
    _jobs: [],

    // A Job per line (#672), beside the line's Class, once the company has
    // a job (jobFormGroupHtml's rule): blank is "Same as header", the
    // header's job, as the server posts a line that names none.
    async loadJobs() {
        try { JournalPage._jobs = await API.get('/jobs'); } catch (e) { JournalPage._jobs = []; }
        return JournalPage._jobs;
    },
    jobHeadHtml() { return (JournalPage._jobs || []).length ? `<th scope="col">${T('Job')}</th>` : ''; },
    jobCellHtml() {
        const jobs = JournalPage._jobs || [];
        if (!jobs.length) return '';
        return `<td><select class="je-job"><option value="">Same as header</option>${jobs.map(j =>
            `<option value="${j.id}">${escapeHtml(j.full_name || j.name)}</option>`).join('')}</select></td>`;
    },

    // Edit (#388): a hand-entered journal entry opens in the journal form,
    // filled in, from its register row; Save sends it back as a PUT.
    async editEntry(entryId) {
        try {
            const entry = await API.get(`/journal/${entryId}`);
            if (!entry.editable) { toast('Only a hand-entered journal entry can be edited here.', 'error'); return; }
            await JournalPage.showForm(entry);
        } catch (err) { toast(err.message, 'error'); }
    },

    async showForm(entry = null) {
        const accounts = await API.get('/accounts');
        const classGroup = await classFormGroupHtml(entry ? entry.class_id : undefined);
        const jobGroup = await jobFormGroupHtml(entry ? entry.job_id : null);
        await CostCodes.load();
        await CostTypes.load();
        await Nonprofit.loadFunds();
        await JournalPage.loadJobs();
        JournalPage._accounts = accounts;
        JournalPage._lineCount = 2;

        const acctOpts = JournalPage._accountOptions();

        PendingFiles.reset();  // files attached before the first save (#881)
        openModal(entry ? `Edit Journal Entry #${entry.id}` : 'New Journal Entry', `
            <form aria-labelledby="modal-title" data-accountant-ok data-skip-to="#je-lines" data-skip-text="Skip to the lines" onsubmit="JournalPage.save(event)" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Reference</label>
                        <input name="reference"></div>
                    ${classGroup}${jobGroup}
                    <div class="form-group full-width"><label>Description *</label>
                        <input name="description" required></div>
                    <div class="form-group full-width">
                        <label style="display:flex; align-items:center; gap:6px; font-weight:400;">
                            <input type="checkbox" name="is_adjusting" ${App.isAccountant && App.isAccountant() ? 'checked' : ''}>
                            Adjusting entry ${hint("An accountant's correction to the books: marked on the entry, listed by the Adjusting Journal Entries report, and left out of a statement on request.", 'Adjusting entry')}
                        </label>
                    </div>
                    <div class="form-group">
                        <label for="je-basis">Basis ${hint(Terms.text('Accrual only: counts on accrual reports, e.g. an opening A/R balance. Cash only: counts on cash reports.'), 'Basis')}</label>
                        <select id="je-basis" name="basis" data-no-search>
                            <option value="both" selected>Both</option>
                            <option value="accrual">Accrual only</option>
                            <option value="cash">Cash only</option>
                        </select>
                    </div>
                </div>
                <h3 style="margin:12px 0 8px; font-size:14px;">Lines</h3>
                <table class="line-items-table je-lines-table">
                    <thead><tr><th scope="col">Account</th><th scope="col">Description</th>${CostCodes.headHtml()}${CostTypes.headHtml()}${JournalPage.jobHeadHtml()}${Nonprofit.headHtml()}<th scope="col" class="col-rate">Debit</th><th scope="col" class="col-rate">Credit</th><th scope="col" class="col-actions"></th></tr></thead>
                    <tbody id="je-lines" oninput="JournalPage.keepBlankLine(event.target)" onchange="JournalPage.keepBlankLine(event.target)">
                        <tr data-jeline="0">
                            <td>${AccountQuickAdd.picker(`<select class="je-account" onchange="JournalPage.titleAccount(this)"><option value="">--</option>${acctOpts}</select>`, 'journal')}</td>
                            <td><input class="je-desc"></td>
                            ${CostCodes.cellHtml('je-cost-code')}${CostTypes.cellHtml('je-cost-type')}${JournalPage.jobCellHtml()}${Nonprofit.cellHtml('je-function')}
                            <td><input class="je-debit money" type="number" step="any" value="0" oninput="JournalPage.recalc()"></td>
                            <td><input class="je-credit money" type="number" step="any" value="0" oninput="JournalPage.recalc()"></td>
                            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="JournalPage.removeLine(this)">X</button></td>
                        </tr>
                        <tr data-jeline="1">
                            <td>${AccountQuickAdd.picker(`<select class="je-account" onchange="JournalPage.titleAccount(this)"><option value="">--</option>${acctOpts}</select>`, 'journal')}</td>
                            <td><input class="je-desc"></td>
                            ${CostCodes.cellHtml('je-cost-code')}${CostTypes.cellHtml('je-cost-type')}${JournalPage.jobCellHtml()}${Nonprofit.cellHtml('je-function')}
                            <td><input class="je-debit money" type="number" step="any" value="0" oninput="JournalPage.recalc()"></td>
                            <td><input class="je-credit money" type="number" step="any" value="0" oninput="JournalPage.recalc()"></td>
                            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="JournalPage.removeLine(this)">X</button></td>
                        </tr>
                    </tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="JournalPage.addLine()">+ Add Line</button>
                ${entry || (App.isAccountant && App.isAccountant()) ? '' : PendingFiles.stripHtml()}
                <div style="margin-top:12px; display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <span id="je-totals" style="font-size:11px;">Debits: $0.00 | Credits: $0.00</span>
                        <span id="je-balance" style="font-size:11px; margin-left:12px; font-weight:700;"></span>
                    </div>
                    <div class="form-actions" style="margin:0;">
                        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                        <button type="submit" class="btn btn-primary" id="je-submit">Save Journal Entry</button>
                    </div>
                </div>
            </form>`, { wide: JournalPage.wideLines(), onClose: () => PendingFiles.discard() });
        if (entry) JournalPage._fillForm(entry);
    },

    // The form as "Edit entry": the entry's header in the boxes, a row per
    // line, and the entry id on the form so save() sends a PUT. A reconciled
    // entry shows the note that its amount and date are locked (#388).
    _fillForm(entry) {
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        form.dataset.entryId = entry.id;
        form.date.defaultValue = form.date.value = entry.date;  // the saved date (TxnWarn.ok, #813)
        if (form.reference) form.reference.value = entry.reference || '';
        form.description.value = entry.description || '';
        if (form.is_adjusting) form.is_adjusting.checked = !!entry.is_adjusting;
        if (form.basis) form.basis.value = entry.basis || 'both';
        const body = $('#je-lines');
        if (body) body.innerHTML = '';
        JournalPage._lineCount = 0;
        (entry.lines || []).forEach(l => {
            JournalPage.addLine();
            const row = body ? body.lastElementChild : null;
            if (row) JournalPage.fillLine(row, l);
        });
        JournalPage.keepBlankLine();
        JournalPage.recalc();
        if (entry.reconciled_note) {
            const grid = form.querySelector('.form-grid');
            if (grid) grid.insertAdjacentHTML('beforeend',
                `<div class="form-group full-width" role="status" style="font-size:11px; color:var(--text-muted);">${escapeHtml(entry.reconciled_note)}</div>`);
        }
    },

    // One row of the grid filled from a stored line: an entry's (the edit
    // above) or a memorized journal entry's (#605).
    fillLine(row, l) {
        const acct = row.querySelector('.je-account');
        // an inactive account the picker doesn't list stays the line's
        if (l.account_id != null && !Array.from(acct.options).some(o => o.value === String(l.account_id))) {
            const all = JournalPage._accounts || [];
            const a = all.find(x => x.id === l.account_id);
            const name = a ? `${accountLabel(a, App._accountTree(all).path(a))} (inactive)` : escapeHtml(`Account ${l.account_id}`);
            acct.insertAdjacentHTML('beforeend', `<option value="${Number(l.account_id)}">${name}</option>`);
        }
        acct.value = l.account_id;
        JournalPage.titleAccount(acct);
        row.querySelector('.je-desc').value = l.description || '';
        row.querySelector('.je-debit').value = Number(l.debit || 0).toFixed(2);
        row.querySelector('.je-credit').value = Number(l.credit || 0).toFixed(2);
        const cc = row.querySelector('.je-cost-code');
        if (cc && l.cost_code_id != null) cc.value = l.cost_code_id;
        const ct = row.querySelector('.je-cost-type');
        if (ct && l.cost_type != null) ct.value = l.cost_type;
        const job = row.querySelector('.je-job');
        if (job && l.job_id != null) {
            // an inactive job the picker doesn't list stays the line's
            if (!Array.from(job.options).some(o => o.value === String(l.job_id))) {
                job.insertAdjacentHTML('beforeend', `<option value="${Number(l.job_id)}">${escapeHtml(l.job_name || `${T('Job')} ${l.job_id}`)}</option>`);
            }
            job.value = String(l.job_id);
        }
        const fund = row.querySelector('.je-function-fund');
        if (fund && l.class_id != null) fund.value = l.class_id;
        const fn = row.querySelector('.je-function');
        if (fn && l.function) fn.value = l.function;
    },

    // The grid's lines as the API takes them: an account and an amount on
    // one side, the memo, and the cost code, cost type and class only when
    // the form shows a picker for them (see save). Shared with the
    // memorized journal form (#605).
    collectLines() {
        const lines = [];
        $$('#je-lines tr').forEach(row => {
            const account_id = row.querySelector('.je-account')?.value;
            const debit = parseFloat(row.querySelector('.je-debit')?.value) || 0;
            const credit = parseFloat(row.querySelector('.je-credit')?.value) || 0;
            if (account_id && (debit > 0 || credit > 0)) {
                const line = {
                    account_id: parseInt(account_id),
                    debit, credit,
                    description: row.querySelector('.je-desc')?.value || '',
                    ...Nonprofit.linePayload(row, 'je-function'),
                };
                // A line's cost code and class go only when the form shows
                // a picker for them: a business company with no classes has
                // no class cell, and a null sent for it cleared an imported
                // line's class on every edit (#388 review). Left out, the
                // server keeps what the line has.
                if (row.querySelector('.je-cost-code')) line.cost_code_id = CostCodes.fromRow(row, 'je-cost-code');
                if (row.querySelector('.je-cost-type')) line.cost_type = CostTypes.fromRow(row, 'je-cost-type');
                if (row.querySelector('.je-function-fund')) line.class_id = Nonprofit.fundFromRow(row, 'je-function');
                // the line's job (#672); blank posts with the header's
                const job = row.querySelector('.je-job');
                if (job) line.job_id = job.value ? parseInt(job.value, 10) : null;
                lines.push(line);
            }
        });
        return lines;
    },

    // The shared Remove line: names follow, and the keyboard stays on the form.
    removeLine(btn) {
        if (!LineOrder.removeLine(btn, () => JournalPage.recalc())) JournalPage.recalc();
    },

    // A line's closed Account box can be narrower than its name: a path
    // ("Rental One: Insurance") and an inactive account's mark were cut
    // to "Rental One: Ins…" with no way to read the rest (#1502). The
    // chosen account's whole name is the box's tooltip, kept in step on
    // every change (the select's onchange, and fillLine); the type-ahead
    // box the person hovers takes the select's title (combobox.js).
    titleAccount(sel) {
        if (!sel) return;
        const o = sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex] : null;
        const text = o && o.value ? String(o.text ?? o.textContent ?? '').replace(/\s+/g, ' ').trim() : '';
        sel.title = text;  // an empty title is no tooltip
    },

    // The line grid opens in the wide dialog, as the bill's and Edit
    // deposit's do, when it shows a column beyond Account, Description,
    // Debit and Credit (a Job, a Class, a cost code or type, a Function):
    // in the 700px dialog a line with Job and Class left the Account box
    // about 112px (#1502). The Account column takes its share in the
    // stylesheet (.je-lines-table). Decided by the same heads the grid
    // draws. Shared with the memorized journal form. A heading kept in the
    // row but not drawn (the Class column with Classes turned off, #1648)
    // is not a column shown: it widens nothing.
    wideLines() {
        const heads = CostCodes.headHtml() + CostTypes.headHtml() + JournalPage.jobHeadHtml() + Nonprofit.headHtml();
        return /<th\b(?![^>]*\shidden\b)[^>]*>/.test(heads);
    },

    // The accounts a line's picker offers: the active ones, in the chart's
    // tree order, each named by its path ("Accounts Payable: Insurance"), as
    // Budgets and the bank review name them. A QuickBooks import names a
    // sub-account by its leaf, so a chart's same-named sub-accounts looked
    // alike, and retired accounts were offered too. _accounts keeps every
    // account, so a line that uses an inactive one still names it (fillLine).
    _accountOptions() {
        const all = JournalPage._accounts || [];
        const path = App._accountTree(all).path;
        return App._accountTreeOrder(all, false)
            .filter(({ a }) => a.is_active !== false)
            .map(({ a }) => `<option value="${a.id}">${accountLabel(a, path(a))}</option>`)
            .join('');
    },

    // An account just added to the chart, put on every line's picker at its
    // place in the tree. Each line keeps its choice, an inactive account's
    // own option included: nothing is redrawn.
    _offerAccount(made) {
        const all = JournalPage._accounts || [];
        const order = App._accountTreeOrder(all, false).map(({ a }) => a).filter(a => a.is_active !== false);
        const after = order.slice(order.findIndex(a => a.id === made.id) + 1).map(a => String(a.id));
        const html = `<option value="${made.id}">${accountLabel(made, App._accountTree(all).path(made))}</option>`;
        $$('#je-lines select.je-account').forEach(sel => {
            const options = Array.from(sel.options);
            if (options.some(o => o.value === String(made.id))) return;
            const next = after.map(id => options.find(o => o.value === id)).find(Boolean);
            if (next) next.insertAdjacentHTML('beforebegin', html);
            else sel.insertAdjacentHTML('beforeend', html);
        });
    },

    addLine() {
        const idx = JournalPage._lineCount++;
        const acctOpts = JournalPage._accountOptions();
        $('#je-lines').insertAdjacentHTML('beforeend', `
            <tr data-jeline="${idx}">
                <td>${AccountQuickAdd.picker(`<select class="je-account" onchange="JournalPage.titleAccount(this)"><option value="">--</option>${acctOpts}</select>`, 'journal')}</td>
                <td><input class="je-desc"></td>
                            ${CostCodes.cellHtml('je-cost-code')}${CostTypes.cellHtml('je-cost-type')}${JournalPage.jobCellHtml()}${Nonprofit.cellHtml('je-function')}
                <td><input class="je-debit money" type="number" step="any" value="0" oninput="JournalPage.recalc()"></td>
                <td><input class="je-credit money" type="number" step="any" value="0" oninput="JournalPage.recalc()"></td>
                <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="JournalPage.removeLine(this)">X</button></td>
            </tr>`);
    },

    // Has anything been put on a line: an account, a description, an amount?
    lineStarted(row) {
        const value = cls => String(row.querySelector(cls)?.value || '').trim();
        return !!(value('.je-account') || value('.je-desc')
            || parseFloat(value('.je-debit')) || parseFloat(value('.je-credit')));
    },

    // A blank line waits under the last one, so Tab goes on to it and Add
    // Line is not pressed for each: starting the last line (`el`, the box
    // just changed, is on it) opens the next. The keyboard stays where it
    // is, and a line left blank is not saved (collectLines). With no `el`,
    // a form just filled from an entry gets its blank line.
    keepBlankLine(el = null) {
        const body = $('#je-lines');
        const last = body && body.lastElementChild;
        if (!last || (el && !last.contains(el)) || !JournalPage.lineStarted(last)) return;
        JournalPage.addLine();
    },

    // Split support (nonprofit): the line's amount, and the expansion of
    // one row into the rule's shares — same account, the debit/credit
    // side preserved, fund and function set per share.
    lineAmount(row) {
        return (parseFloat(row.querySelector('.je-debit')?.value) || 0) || (parseFloat(row.querySelector('.je-credit')?.value) || 0);
    },
    splitApply(row, res) {
        const isDebit = (parseFloat(row.querySelector('.je-debit')?.value) || 0) > 0;
        const baseDesc = row.querySelector('.je-desc')?.value || '';
        const shares = res.lines.map(ln => {
            // a line of its own: its pickers plain again, its choices kept
            const clone = LineOrder.cloneRow(row);
            clone.dataset.jeline = JournalPage._lineCount++;
            clone.querySelector('.je-desc').value = `${baseDesc} (${res.rule_name}: ${Nonprofit.label(ln.function) || ln.class_name || 'share'})`;
            clone.querySelector(isDebit ? '.je-debit' : '.je-credit').value = Number(ln.amount).toFixed(2);
            clone.querySelector(isDebit ? '.je-credit' : '.je-debit').value = 0;
            const fund = clone.querySelector('.je-function-fund'); if (fund) fund.value = ln.class_id || '';
            const fn = clone.querySelector('.je-function'); if (fn) fn.value = ln.function || '';
            return clone;
        });
        // the shares take the line's place: every line named by its place
        // again, the keyboard on the first share's Split
        LineOrder.replaceRow(row, shares, () => JournalPage.recalc(), row.querySelector('.np-split'));
    },

    recalc() {
        let totalDebit = 0, totalCredit = 0;
        $$('#je-lines tr').forEach(row => {
            totalDebit += parseFloat(row.querySelector('.je-debit')?.value) || 0;
            totalCredit += parseFloat(row.querySelector('.je-credit')?.value) || 0;
        });
        const totalsEl = $('#je-totals');
        if (totalsEl) totalsEl.textContent = `Debits: ${formatCurrency(totalDebit)} | Credits: ${formatCurrency(totalCredit)}`;
        const balEl = $('#je-balance');
        const diff = Math.abs(totalDebit - totalCredit);
        if (balEl) {
            if (diff < 0.005) {
                balEl.textContent = 'BALANCED';
                balEl.style.color = 'var(--success)';
            } else {
                balEl.textContent = `Out of balance by ${formatCurrency(diff)}`;
                balEl.style.color = 'var(--danger)';
            }
        }
    },

    async save(e) {
        e.preventDefault();
        const form = e.target;
        const lines = JournalPage.collectLines();
        if (!(await ZeroTotal.ask('Journal Entry', lines.reduce((sum, l) => sum + l.debit + l.credit, 0)))) return;
        if (lines.length < 2) { toast('At least 2 lines required', 'error'); return; }
        // an entry already saved (opened from the journal or the register,
        // #388) asks before its changes save, as every edit does (#481)
        if (!(await TxnWarn.ok(form, { editing: !!form.dataset.entryId }))) return;
        if (!(await ClassWarn.ok(form, { rows: '#je-lines tr', cls: 'je-function', used: JournalPage.lineStarted }))) return;

        const data = {
            date: form.date.value,
            description: form.description.value,
            reference: form.reference.value || null,
            class_id: classIdFromForm(form),
            job_id: jobIdFromForm(form),
            is_adjusting: !!(form.is_adjusting && form.is_adjusting.checked),
            basis: form.basis ? form.basis.value : 'both',
            lines,
        };
        const entryId = form.dataset.entryId ? parseInt(form.dataset.entryId, 10) : null;
        if (entryId) { await JournalPage._putEntry(entryId, data); return; }
        try {
            await API.post('/journal', { ...data, pending_attachments: PendingFiles.ids() });
            PendingFiles.saved();
            toastPosted(form.is_adjusting && form.is_adjusting.checked ? 'Adjusting entry created' : 'Journal entry created');
            closeModal();
            App.navigate('#/journal');
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    // The edit's save (#388). An amount or date change on a reconciled
    // entry comes back 400 (its amount and date are locked); a change that
    // moves an amount between accounts in a reconciled period comes back
    // 409, shown in the form with "Change it anyway".
    async _putEntry(entryId, data) {
        try {
            const saved = await API.put(`/journal/${entryId}`, data);
            toastPosted(saved.note ? `Entry saved. ${saved.note}` : 'Entry saved');
            closeModal();
            App.navigate(location.hash.startsWith('#/banking') ? location.hash : '#/journal');
        } catch (err) {
            if (err.status === 409 && err.detail && err.detail.code === 'reconciled' && !data.confirm_reconciled) {
                JournalPage._askReconciled(entryId, data, err.detail.message);
                return;
            }
            toast(err.message, 'error');
        }
    },

    _askReconciled(entryId, data, message) {
        const form = document.querySelector('#modal-body form');
        if (!form) { toast(message, 'error'); return; }
        JournalPage._pendingEdit = { entryId, data };
        let box = document.getElementById('je-reconciled-warning');
        if (!box) {
            box = document.createElement('div');
            box.id = 'je-reconciled-warning';
            box.setAttribute('role', 'alert');
            box.className = 'form-group full-width';
            box.style.cssText = 'display:block; padding:8px 10px; border:1px solid var(--warning, #b7791f); border-radius:4px; font-size:12px;';
            const actions = form.querySelector('.form-actions');
            if (actions) actions.before(box); else form.appendChild(box);
        }
        box.innerHTML = `<p style="margin:0 0 8px;">${escapeHtml(message)}</p>
            <button type="button" class="btn btn-sm btn-primary" onclick="JournalPage.saveAnyway()">Change it anyway</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="document.getElementById('je-reconciled-warning').remove()">Keep it as it is</button>`;
        const first = box.querySelector('button');
        if (first) first.focus();
    },

    async saveAnyway() {
        const pending = JournalPage._pendingEdit;
        if (!pending) return;
        JournalPage._pendingEdit = null;
        await JournalPage._putEntry(pending.entryId, { ...pending.data, confirm_reconciled: true });
    },

    async void(id) {
        if (!(await askConfirm('Void this journal entry? A reversing entry will be created.', { danger: true }))) return;
        try {
            await API.post(`/journal/${id}/void`);
            toast('Journal entry voided');
            closeModal();
            // opened from a register (App.openOver), Close put its address
            // back: the register is redrawn, not Journal Entries
            App.navigate(location.hash.startsWith('#/banking') ? location.hash : '#/journal');
        } catch (err) { toast(err.message, 'error'); }
    },
};

// A line's Account cell adds an account of any type, here and on the
// memorized journal entry, which draws its lines from this page.
if (typeof AccountQuickAdd !== 'undefined') {
    AccountQuickAdd.register('journal', {
        compact: true,
        change: true,  // the box's tooltip follows the pick (titleAccount)
        chart: () => JournalPage._accounts,
        added: (made) => JournalPage._offerAccount(made),
    });
}
