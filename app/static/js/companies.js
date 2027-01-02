/**
 * Multi-Company — list and create company files/databases
 * Feature 16: Company management UI
 *
 * On desktop installs each company is its own database file (like a
 * QuickBooks company file). "Switch company…" signs this company out and
 * asks the launcher for its picker (pywebview.api.show_picker); the page
 * cannot switch a browser session, so the button only appears under the
 * desktop shell. On server (PostgreSQL, Docker) installs each company is a
 * separate database, and a server serves the one its DATABASE_URL names:
 * a second company is opened by a second server pointed at its database
 * (docs/operations.md, "Several companies on a server").
 */
const CompaniesPage = {
    // The app's own window with one company open, and the launcher's list
    // of company files behind it. Not the window on a firm's install, which
    // serves every company the way a server does (#1961).
    _isDesktop() {
        if (typeof App !== 'undefined' && App.firmWindow === true) return false;
        return typeof window.pywebview !== 'undefined' && window.pywebview.api
            && typeof window.pywebview.api.show_picker === 'function';
    },

    async switchCompany() {
        if (!(await askConfirm('Sign out of this company and choose another?'))) return;
        try {
            await API.post('/auth/logout', {});
        } catch (e) {
            // Signed out already (a 401) is fine; anything else may have left
            // this sign-in open, so the picker waits (skytech R6-1, 2.18.0).
            if (!(e && e.status === 401)) {
                toast(`Couldn't sign out of this company (${e.message}). Try again.`, 'error');
                return;
            }
        }
        window.pywebview.api.show_picker();
    },

    // A company's own logo on its card (2.32.0): only when the list gave
    // its address, which it does for a company that turned "Show the
    // company logo in SlowBooks Pro" on (routes/companies.py). An <img> of
    // the server's own logo route, named by the company, gone if it fails
    // to load; every other card is drawn as before.
    _logoHTML(c) {
        const url = String((c && c.logo_url) || '');
        if (!/^\/api\/auth\/company-logo\?[A-Za-z0-9=&._%-]+$/.test(url)) return '';
        return `<img class="company-card-logo" src="${escapeHtml(url)}" alt="${escapeHtml(c.name || 'Company logo')}" onerror="this.remove()">`;
    },

    async render() {
        const companies = await API.get('/companies');
        // the top bar's Switch company list, so a company just made here is
        // on it without a reload (where the server answers with one)
        CompaniesPage._refreshSwitch();
        // a Server Edition host serving several company files (#358)
        let served = [];
        // an install with a firm profile (#1961): the list is this person's
        let firm = null;
        try {
            const st = await API.get('/auth/status');
            served = st.companies || [];
            firm = st.firm || null;
        } catch (e) { /* an older server */ }
        const serves = served.length > 1;
        let ac = { is_copy: false, copy: null, sent: [], can_make: false };
        try { ac = { ...ac, ...((await API.get('/accountants-copy/status')) || {}) }; } catch (e) { /* an older server */ }
        if (!Array.isArray(ac.sent)) ac.sent = [];
        CompaniesPage._ac = ac;
        CompaniesPage._onDatabases = companies.some(c => c.database_name && !c.file);
        let html = `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>Company Files</h2>${hint(`Each company is stored in its own separate database.
                ${CompaniesPage._isDesktop()
                    ? 'Switch company takes you back to the company picker; this company is signed out.'
                    : firm && firm.staff
                    ? 'These are the companies your firm sign-in opens. A firm administrator adds a company here; it starts with the firm\'s staff and their roles, and each company can change a person\'s role or take them out under Settings, Users and security.'
                    : firm
                    ? 'This sign-in belongs to this company alone.'
                    : serves
                    ? 'This server serves every company in this list. Open one here or choose it on the sign-in screen: each has its own users and roles, and a company this sign-in is not a user of asks for its own password. A new company is set up by the administrator who opens it first.'
                    : 'A server serves one database, the one its DATABASE_URL names. A new company is created as its own database, ready to serve: run a second server pointed at it (on Docker, a second service in docker-compose.yml on another port), or point this one at it and restart. The sign-in page names the company a server serves; it never lists them. See docs/operations.md, "Several companies on a server".'}`, 'Company Files')}</div>
                <div>
                    ${CompaniesPage._isDesktop() ? '<button class="btn btn-secondary" onclick="CompaniesPage.switchCompany()">Switch company…</button> ' : ''}
                    ${ac.is_copy ? '<button class="btn btn-primary" data-accountant-ok onclick="CompaniesPage.sendChanges()">Send changes back…</button> ' : ''}
                    ${!ac.is_copy && ac.can_make ? '<button class="btn btn-secondary" data-admin data-write onclick="CompaniesPage.showSendToAccountant()">Send to accountant…</button> ' : ''}
                    ${!ac.is_copy ? '<button class="btn btn-secondary" data-admin data-write onclick="CompaniesPage.showApplyChanges()">Apply accountant\'s changes…</button> ' : ''}
                    ${CompaniesPage._isDesktop() && !ac.is_copy ? '<button class="btn btn-secondary" data-admin data-write onclick="CompaniesPage.showOpenCopy()">Open accountant\'s copy…</button> ' : ''}
                    ${!ac.is_copy ? '<button class="btn btn-secondary" data-admin data-write onclick="CompaniesPage.trySample(this)">Try a sample company</button> ' : ''}
                    ${!ac.is_copy ? '<button class="btn btn-secondary" data-admin data-write onclick="CompaniesPage.makeSandbox(this)">Make a developer sandbox</button> ' : ''}
                    ${!ac.is_copy ? '<button class="btn btn-secondary" data-admin data-write data-kind="construction" onclick="CompaniesPage.makeSandbox(this)">Make a construction sandbox</button> ' : ''}
                    ${!ac.is_copy && !CompaniesPage._onDatabases ? '<a class="btn btn-secondary" data-admin href="#/companies/bulk">New companies from a spreadsheet…</a> ' : ''}
                    <button class="btn btn-primary" data-admin onclick="CompaniesPage.showCreate()">+ New Company</button>
                </div>
            </div>
            ${ac.is_copy ? `<div class="hint" style="margin-bottom:12px;">This is an accountant's copy of <strong>${escapeHtml(ac.copy.company_name)}</strong>, made ${ac.copy.made_at ? escapeHtml(new Date(ac.copy.made_at).toLocaleDateString()) : ''}. It takes journal entries dated on or before <strong>${escapeHtml(ac.copy.dividing_date)}</strong> and nothing else. When the adjustments are in, Send changes back writes the file to return.</div>` : ''}
            ${!ac.is_copy && ac.sent.length ? `<div style="font-size:11px; color:var(--text-muted); margin-bottom:12px;">Copies sent to an accountant: ${ac.sent.map(s => `${escapeHtml(s.dividing_date)} (${s.applied} entr${s.applied === 1 ? 'y' : 'ies'} applied back)`).join(' · ')}</div>` : ''}
            <!-- Creating one is the administrator's (POST /api/companies) -->
            <p class="hidden" data-admin-note style="font-size:11px;color:var(--text-muted);margin-bottom:12px;">New company files are created by an administrator.</p>`;

        if (companies.length === 0) {
            html += '<div class="empty-state"><p>No additional companies created</p></div>';
        } else {
            html += '<div class="card-grid">';
            for (const c of companies) {
                const fileLabel = c.file || c.database_name || '';
                html += `<div class="card">
                    ${CompaniesPage._logoHTML(c)}<div class="card-header">${escapeHtml(c.name)}${c.sample ? ' <span class="badge badge-draft" data-sample style="font-size:9px;">Sample</span>' : ''}${c.sandbox ? ' <span class="badge badge-draft" data-sandbox style="font-size:9px;">Sandbox</span>' : ''}${c.is_current ? ' <span style="font-size:9px;color:var(--text-success);">(currently open)</span>' : ''}</div>
                    <div style="font-size:10px;color:var(--text-muted);">${escapeHtml(fileLabel)}</div>
                    ${c.description ? `<div style="font-size:11px;margin-top:4px;">${escapeHtml(c.description)}</div>` : ''}
                    ${c.last_accessed ? `<div style="font-size:9px;color:var(--text-light);margin-top:4px;">Last accessed: ${new Date(c.last_accessed).toLocaleDateString()}</div>` : ''}
                    ${serves && c.file && !c.is_current ? `<div style="margin-top:8px;"><button class="btn btn-sm btn-secondary" data-file="${escapeHtml(c.file)}" aria-label="Open ${escapeHtml(c.name || c.file)}" onclick="App.switchServedCompany(this.dataset.file)">Open</button></div>` : ''}
                    ${c.sandbox && !c.is_current && !c.missing && !ac.is_copy ? `<div style="margin-top:8px;"><button class="btn btn-sm btn-secondary" data-admin data-write data-company="${escapeHtml(fileLabel)}" data-name="${escapeHtml(c.name || fileLabel)}" aria-label="Reset ${escapeHtml(c.name || fileLabel)}" onclick="CompaniesPage.resetSandbox(this)">Reset sandbox</button></div>` : ''}
                </div>`;
            }
            html += '</div>';
        }
        return html;
    },

    // ---- SlowBooks' own Accountant's Copy (#346) --------------------------
    showSendToAccountant() {
        openModal('Send to accountant', `
            <form onsubmit="CompaniesPage.sendToAccountant(event)">
                <div class="form-grid">
                    <div class="form-group"><label>Dividing date * ${hint('A copy of these books, encrypted under a passphrase shown once, for your accountant to open in their own SlowBooks Pro. They work on or before the dividing date; you keep working after it. Their changes come back as one small file you apply here.', 'Send to accountant')}</label><input name="dividing_date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Type the company's name to confirm *</label><input name="company_name" required autocomplete="off"></div>
                </div>
                <div id="ac-make-status" role="status" aria-live="polite" style="font-size:11px; color:var(--text-muted); min-height:14px; margin-top:6px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Make the copy</button>
                </div>
            </form>`);
    },

    async sendToAccountant(e) {
        e.preventDefault();
        const form = e.target;
        const btn = form.querySelector('button[type="submit"]');
        const status = form.querySelector('#ac-make-status');
        if (btn) { btn.disabled = true; btn.textContent = 'Making the copy…'; }
        if (status) status.textContent = 'Copying the books and encrypting the copy; this takes a few seconds.';
        try {
            const r = await API.post('/accountants-copy/make', { dividing_date: form.dividing_date.value, company_name: form.company_name.value });
            const note = `File: ${r.file_name}\nPassphrase: ${r.passphrase}\nDividing date: ${r.dividing_date}\n\nOpen it in SlowBooks Pro: Companies → Open accountant's copy…, with this passphrase. Post the adjustments dated on or before the dividing date, then Companies → Send changes back and return that file.`;
            // The file name and the passphrase each copy on their own
            // (NEW-167); the whole note sits under them, selectable like
            // any text.
            CompaniesPage._sent = { file: r.file_name, passphrase: r.passphrase, note };
            openModal('Send these two things to your accountant', `
                <p style="font-size:12px; color:var(--text-muted); margin-bottom:8px;">The passphrase is shown here once and kept nowhere. Send the file one way and the passphrase another; each line copies on its own.</p>
                <div style="display:grid; grid-template-columns:max-content minmax(0,1fr) max-content; gap:6px 10px; align-items:center; margin-bottom:10px;">
                    ${copyLineHtml('sent-file', 'File', r.file_name, "CompaniesPage.copySent('file')")}
                    ${copyLineHtml('sent-passphrase', 'Passphrase', r.passphrase, "CompaniesPage.copySent('passphrase')")}
                    <span style="font-size:12px; color:var(--text-muted);">Dividing date</span><span style="font-size:12px;">${escapeHtml(r.dividing_date)}</span><span></span>
                </div>
                <textarea id="sent-note" readonly rows="8" aria-label="The whole note" style="width:100%; font-family:var(--font-mono); font-size:12px;">${escapeHtml(note)}</textarea>
                <div class="form-actions" style="justify-content:space-between;">
                    <button type="button" class="btn btn-secondary" onclick="CompaniesPage.copySent('note')">Copy the whole note</button>
                    <div>
                        <button type="button" class="btn btn-primary" onclick="window.open('/api/accountants-copy/download/${encodeURIComponent(r.copy_id)}','_blank')">Download the copy</button>
                        <button type="button" class="btn btn-secondary" onclick="closeModal(); App.navigate('#/companies');">Done</button>
                    </div>
                </div>`);
        } catch (err) {
            toast(err.message, 'error');
            if (btn) { btn.disabled = false; btn.textContent = 'Make the copy'; }
            if (status) status.textContent = '';
        }
    },

    // One line of the note, or all of it, to the clipboard; where the page
    // may not write it the text is selected for the copy shortcut instead.
    async copySent(which) {
        const sent = CompaniesPage._sent || {};
        const labels = { file: 'File name', passphrase: 'Passphrase', note: 'Note' };
        await copyToClipboard(sent[which] || '', labels[which] || 'Text', $(`#sent-${which}`));
    },

    showOpenCopy() {
        openModal("Open accountant's copy", `
            <form onsubmit="CompaniesPage.openCopy(event)">
                <div class="form-grid">
                    <div class="form-group full-width"><label>Copy file * ${hint('The .sbacopy file your client sent, and the passphrase they sent separately. It becomes a company file of its own here, opened with a password you choose.', 'Copy file')}</label><input name="file" type="file" accept=".sbacopy,.zip" required data-accountant-ok></div>
                    <div class="form-group full-width"><label>Passphrase *</label><input name="passphrase" type="password" required autocomplete="off"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Open the copy</button>
                </div>
            </form>`);
    },

    async openCopy(e) {
        e.preventDefault();
        const form = e.target;
        const fd = new FormData();
        fd.append('file', form.file.files[0]);
        fd.append('passphrase', form.passphrase.value);
        try {
            const res = await API.fetch('/api/accountants-copy/open', { method: 'POST', body: fd });
            if (!res.ok) throw new Error(await API.responseError(res, 'Opening the copy failed'));
            const r = await res.json();
            toast(`${r.name} is on the picker. Switch company… opens it.`);
            closeModal();
            App.navigate('#/companies');
        } catch (err) { toast(err.message, 'error'); }
    },

    sendChanges() {
        IIFPage && typeof IIFPage._download === 'function'
            ? IIFPage._download('/api/accountants-copy/changes', 'accountants-changes.sbchanges')
            : window.open('/api/accountants-copy/changes', '_blank');
    },

    showApplyChanges() {
        openModal("Apply accountant's changes", `
            <form onsubmit="CompaniesPage.previewChanges(event)">
                <div class="form-group"><label>Changes file * ${hint('The .sbchanges file your accountant sent back. You see every entry before anything posts; the new ones post as adjusting entries in their name, and a file applied twice posts nothing twice.', 'Changes file')}</label><input name="file" type="file" accept=".sbchanges,.json" required></div>
                <div id="ac-preview"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-secondary">Preview</button>
                    <button type="button" class="btn btn-primary hidden" id="ac-apply-btn" onclick="CompaniesPage.applyChanges()">Apply</button>
                </div>
            </form>`);
    },

    async _postChanges(path) {
        const form = document.querySelector('#modal-body form');
        const fd = new FormData();
        fd.append('file', form.file.files[0]);
        const res = await API.fetch(path, { method: 'POST', body: fd });
        if (!res.ok) throw new Error(await API.responseError(res, 'Reading the changes file failed'));
        return res.json();
    },

    _previewHtml(seen) {
        const word = { new: 'new', applied: 'already posted', skipped: 'skipped', refused: 'refused', posted: 'posted' };
        const rows = seen.entries.map(e => `<tr>
                <td>${formatDate(e.date)}</td><td>${escapeHtml(e.description)}${e.reference ? ` (${escapeHtml(e.reference)})` : ''}</td>
                <td class="amount">${formatCurrency(e.total)}</td>
                <td>${word[e.status] || e.status}${e.why ? `<div style="font-size:10px; color:var(--gray-500);">${escapeHtml(e.why)}</div>` : ''}</td>
            </tr>`).join('');
        return `<p style="font-size:11px; color:var(--text-muted); margin:8px 0;">From ${escapeHtml(seen.accountant || 'the accountant')}, copy of ${escapeHtml(seen.company_name)}, dividing date ${formatDate(seen.dividing_date)}: ${seen.counts.new} new, ${seen.counts.applied} already posted, ${seen.counts.skipped} skipped, ${seen.counts.refused} refused.</p>
            <div class="table-container"><table><thead><tr><th scope="col">Date</th><th scope="col">Entry</th><th scope="col" class="amount">Amount</th><th scope="col">Status</th></tr></thead><tbody>${rows || '<tr><td colspan="4">No entries in the file</td></tr>'}</tbody></table></div>`;
    },

    async previewChanges(e) {
        e.preventDefault();
        try {
            const seen = await CompaniesPage._postChanges('/api/accountants-copy/changes/preview');
            document.getElementById('ac-preview').innerHTML = CompaniesPage._previewHtml(seen);
            const apply = document.getElementById('ac-apply-btn');
            if (apply) apply.classList.toggle('hidden', !seen.counts.new);
        } catch (err) { toast(err.message, 'error'); }
    },

    async applyChanges() {
        try {
            const done = await CompaniesPage._postChanges('/api/accountants-copy/changes/apply');
            document.getElementById('ac-preview').innerHTML = CompaniesPage._previewHtml(done);
            const apply = document.getElementById('ac-apply-btn');
            if (apply) apply.classList.add('hidden');
            toastPosted(`${done.counts.posted} entr${done.counts.posted === 1 ? 'y' : 'ies'} posted as adjusting entries`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // Try a sample company (#684): Henry Brown's Auto Body Shop, IRS
    // Publication 583, made as a company file of its own beside this one.
    async trySample(btn) {
        if (btn) { btn.disabled = true; btn.textContent = 'Making the sample…'; }
        toast("Setting up Henry Brown's Auto Body Shop — this takes a few seconds.");
        try {
            const made = await API.post('/companies/sample', {});
            await CompaniesPage._sayMade(made);
            App.navigate('#/companies');
        } catch (err) {
            toast(err.message, 'error');
            if (btn) { btn.disabled = false; btn.textContent = 'Try a sample company'; }
        }
    },

    async _refreshSwitch() {
        if (typeof App === 'undefined' || typeof App.showCompanySwitch !== 'function') return;
        try {
            const a = await API.get('/auth/status');
            if (Array.isArray(a.companies)) App.showCompanySwitch(a.companies);
        } catch (err) { /* the list is as it was until the next page load */ }
    },

    // Where a company just made is opened from: the sample's and the
    // sandbox's.
    async _sayMade(made) {
        let serves = false;
        if (made && made.file && !CompaniesPage._isDesktop()) {
            try { serves = ((await API.get('/auth/status')).companies || []).length > 1; } catch (err) { /* said below */ }
        }
        toast(CompaniesPage._isDesktop()
            ? `${made.name} is on the picker. Switch company… opens it.`
            : serves
            ? `${made.name} is ready. Open it here; this company is left as it was.`
            : `${made.name} was created as its own database${made.database_name ? ` (${made.database_name})` : ''}. To open it, run a second server pointed at that database, or point this one at it and restart (docs/operations.md, "Several companies on a server").`);
    },

    // The developer sandbox (#1792): a made-up company with a closed 2026,
    // for building a program against (docs/sandbox.md). The button's
    // data-kind chooses the construction one (#1897): a contractor's books,
    // in a company of its own beside the first.
    async makeSandbox(btn) {
        const kind = btn && btn.dataset.kind;
        const label = btn ? btn.textContent : '';
        if (btn) { btn.disabled = true; btn.textContent = 'Making the sandbox…'; }
        toast(kind === 'construction'
            ? "Entering a made-up contractor's books. This can take a minute."
            : "Entering a year of made-up books. This can take a minute.");
        try {
            await CompaniesPage._sayMade(await API.post('/companies/sandbox', kind ? { kind } : {}));
            App.navigate('#/companies');
        } catch (err) {
            toast(err.message, 'error');
            if (btn) { btn.disabled = false; btn.textContent = label; }
        }
    },

    async resetSandbox(btn) {
        const { company, name } = btn.dataset;
        if (!(await askConfirm(`Put ${name} back to its starting state? Everything entered in it is erased, its users and API tokens included. No other company is touched.`, { danger: true }))) return;
        btn.disabled = true;
        btn.textContent = 'Resetting…';
        try {
            await API.post('/companies/sandbox/reset', { company });
            toast(`${name} is back to its starting state.`);
            App.navigate('#/companies');
        } catch (err) {
            toast(err.message, 'error');
            btn.disabled = false;
            btn.textContent = 'Reset sandbox';
        }
    },

    // What File name is for. A PostgreSQL server keeps a company as a
    // database of that name and cannot make one up; everywhere else it is
    // the company file's own name, made from the company's when left blank.
    _onDatabases: false,
    _fileNameHint() {
        if (CompaniesPage._onDatabases) {
            return "The name this company's books are kept under on the server: letters, numbers, hyphens and underscores, saved in lowercase. It is needed here.";
        }
        return `The name of this company's file on ${CompaniesPage._isDesktop() ? 'this computer' : 'the server'}: letters, numbers, hyphens and underscores, saved in lowercase. Leave it blank to use the company name.`;
    },

    // What a company started from another may also bring, each by its own
    // choice and off until chosen (#1961): that company's bank rules and
    // its memorized journal entries. The same two boxes, with the same
    // words, on the New Company form and on the spreadsheet page.
    _extrasHTML(prefix) {
        const note = 'font-size:11px; color:var(--text-muted); margin:2px 0 6px;';
        return `<label style="font-weight:normal;display:block"><input type="checkbox" name="copy_bank_rules" id="${prefix}-bank-rules" aria-describedby="${prefix}-bank-rules-note"> Bring its bank rules</label>
                        <div id="${prefix}-bank-rules-note" style="${note}">Each rule comes with its patterns, amounts, account, ${T('class')} and memo. Vendors, ${T('customers')} and ${T('jobs')} are not copied, so a rule comes without them, and a rule that would then do nothing is left out.</div>
                        <label style="font-weight:normal;display:block"><input type="checkbox" name="copy_memorized_transactions" id="${prefix}-memorized" aria-describedby="${prefix}-memorized-note"> Bring its memorized journal entries</label>
                        <div id="${prefix}-memorized-note" style="${note}">They arrive paused and set to remind, so nothing is entered until you resume one. Memorized bills name a vendor and are left out. Recurring ${T('invoices')} are not copied.</div>`;
    },

    // The companies this person may start a new one from (#1961): the one
    // in hand and, on a server serving several, each other company they are
    // an administrator of. None on a server that keeps databases.
    _templates: [],

    async showCreate() {
        let templates = [];
        try { templates = (await API.get('/companies/templates')) || []; } catch (e) { /* an older server, or not an administrator */ }
        CompaniesPage._templates = Array.isArray(templates) ? templates : [];
        const startFrom = CompaniesPage._templates.length ? `
                    <div class="form-group full-width"><label for="new-company-template">Start from ${hint(`A new company normally starts with the standard chart of accounts for its type. Start it from one of your companies instead and it gets that company's chart of accounts (every balance zero), items, ${T('classes')}, payment terms, sales tax setup, document choices and feature switches. Its document wording comes too (invoice notes and footers, statement and giving-statement wording, email templates): check it for the new company. Nothing entered in that company is copied: no transactions, ${T('customers')}, vendors, employees or users, and no password, key or connection of any kind. You can start from a company you are an administrator of.`, 'Start from')}</label>
                        <select id="new-company-template" name="template" onchange="CompaniesPage.templateChosen(this)">
                            <option value="">The standard starter for the company type</option>
                            ${CompaniesPage._templates.map(t => `<option value="${escapeHtml(t.file)}" data-type="${escapeHtml(t.company_type || 'business')}">${escapeHtml(t.name || t.file)}${t.current ? ' (this company)' : ''}</option>`).join('')}
                        </select></div>
                    <div class="form-group full-width" id="new-company-extras" hidden>
                        ${CompaniesPage._extrasHTML('new-company')}</div>` : '';
        openModal('New Company', `
            <form onsubmit="CompaniesPage.create(event)">
                <div class="form-grid">
                    <div class="form-group"><label>Company Name *</label>
                        <input name="name" required></div>
                    <div class="form-group"><label for="new-company-type">Company Type</label>
                        <select id="new-company-type" name="company_type" aria-describedby="new-company-type-note">
                            ${SettingsPage.companyTypeOptions('business')}
                        </select>
                        <div id="new-company-type-note" style="font-size:11px; color:var(--text-muted); margin-top:4px;"></div></div>${startFrom}
                    <div class="form-group full-width"><label for="new-company-file">File name</label>
                        <input id="new-company-file" name="database_name" pattern="[A-Za-z0-9_\\-]+" title="Letters, numbers, hyphens and underscores only"
                            autocapitalize="off" autocorrect="off" autocomplete="off" spellcheck="false"
                            aria-describedby="new-company-file-hint">
                        <div id="new-company-file-hint" style="font-size:11px; color:var(--text-muted); margin-top:4px;">${escapeHtml(CompaniesPage._fileNameHint())}</div></div>
                    <div class="form-group full-width"><label>Description</label>
                        <textarea name="description"></textarea></div>
                </div>
                <div id="company-create-status" role="status" aria-live="polite"
                    style="font-size:11px; color:var(--text-muted); min-height:14px; margin-top:6px;"></div>
                <div id="company-create-error" role="alert" style="color:var(--danger); font-size:12px; margin-top:8px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Create Company</button>
                </div>
            </form>`);
    },

    // A company started from a template is of the template's type: the
    // Company Type box shows it and stops taking a choice.
    templateChosen(select) {
        const form = select.form;
        const type = form && form.querySelector('#new-company-type');
        const note = form && form.querySelector('#new-company-type-note');
        // the two choices of what else comes are shown only with a company
        // to bring them from, and a box ticked before is cleared with them
        const extras = form && form.querySelector('#new-company-extras');
        if (extras) {
            extras.hidden = !select.value;
            if (!select.value) extras.querySelectorAll('input[type="checkbox"]').forEach(box => { box.checked = false; });
        }
        if (!type) return;
        const chosen = select.selectedOptions[0];
        if (select.value && chosen) {
            type.value = chosen.dataset.type || 'business';
            type.disabled = true;
            if (note) note.textContent = 'The type of the company it starts from.';
        } else {
            type.disabled = false;
            if (note) note.textContent = '';
        }
    },

    async create(e) {
        e.preventDefault();
        const form = e.target;
        const data = Object.fromEntries(new FormData(form).entries());
        // A capital is not a reason to refuse a file name: macOS capitalises
        // the first letter typed into a box as focus leaves it, and the form
        // then would not send (NEW-328, 2.33.3 gate). The file is lowercase.
        data.database_name = (data.database_name || '').trim().toLowerCase();
        if (!data.database_name) delete data.database_name;
        // Start from (#1961): the type is the template's, so it is not sent
        // (a disabled box sends nothing either way)
        if (!data.template) delete data.template;
        else delete data.company_type;
        // the two choices are sent only when ticked, and only with a
        // company to bring them from (a ticked box is "on" in FormData)
        for (const choice of ['copy_bank_rules', 'copy_memorized_transactions']) {
            if (data.template && form[choice] && form[choice].checked) data[choice] = true;
            else delete data[choice];
        }
        // Building a company file (its tables and chart of accounts) takes a
        // few seconds, and the dialog used to sit unchanged until it was done
        // (explore 2.17.3, skytech M18). Say so, and take away a second click.
        const btn = form.querySelector('button[type="submit"]');
        const status = form.querySelector('#company-create-status');
        const refused = form.querySelector('#company-create-error');
        if (refused) refused.textContent = '';
        if (btn) { btn.disabled = true; btn.textContent = 'Creating…'; }
        if (status) status.textContent = `Setting up ${data.name || 'the company'} — this takes a few seconds.`;
        try {
            const made = await API.post('/companies', data);
            let serves = false;
            if (made && made.file && !CompaniesPage._isDesktop()) {
                try { serves = ((await API.get('/auth/status')).companies || []).length > 1; } catch (err) { /* said below */ }
            }
            // what came with it by choice, in the server's own words
            const came = made && made.summary ? ` It came with: ${Terms.text(made.summary)}` : '';
            // a company started from another has that company's wording
            const wording = data.template ? ' It has the other company\'s document wording (invoice notes and footers, statement and giving-statement wording, email templates). Check it for this company.' : '';
            toast((CompaniesPage._isDesktop()
                ? 'Company created. Switch company… opens it.'
                : serves
                ? 'Company created. Open it here to set it up; this server serves it with the others.'
                : `Company created as its own database${data.database_name ? ` (${data.database_name})` : ''}. To open it, run a second server pointed at that database, or point this one at it and restart (docs/operations.md, "Several companies on a server").`) + wording + came);
            closeModal();
            App.navigate('#/companies');
        } catch (err) {
            toast(err.message, 'error');
            // on the form too, where it stays after the toast has gone
            if (refused) refused.textContent = err.message;
            if (btn) { btn.disabled = false; btn.textContent = 'Create Company'; }
            if (status) status.textContent = '';
        }
    },
};

/**
 * New companies from a spreadsheet (#1961): one row per company in SlowBooks
 * Pro's own sheet (the blank one this page hands out). The sheet is read
 * and shown first, with every problem said; nothing is made until the
 * person confirms. Then each row that is in order is made with the same
 * request + New Company sends, one at a time, so a row that fails leaves
 * the others as they are, and the run ends in a report that can be saved.
 */
const CompanyBulkPage = {
    _preview: null,   // what the server understood of the sheet
    _results: null,   // row number -> { result, file, details }
    _run: null,       // the run under way: { stop }

    render() {
        CompanyBulkPage._preview = null;
        CompanyBulkPage._results = null;
        if (CompanyBulkPage._run) CompanyBulkPage._run.stop = true;
        CompanyBulkPage._run = null;
        return `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>New Companies from a Spreadsheet</h2>${hint(`Make a company for each client in one run. The sheet has one row per company: its name, its legal entity, its company type, the first month of its fiscal year, and the company to start it from. Leave Start From blank for the standard starter of the company type, or name one of your companies to copy its chart of accounts, items, ${T('classes')}, terms, document choices and feature switches (nothing entered in it, no users, and no password, key or connection). Its document wording comes too (invoice notes and footers, statement and giving-statement wording, email templates): check it for each new company. This is SlowBooks Pro's own sheet: start from the blank one.`, 'New Companies from a Spreadsheet')}</div>
                <div><a class="btn btn-secondary" href="#/companies">Company Files</a></div>
            </div>
            <p class="hidden" data-admin-note style="font-size:11px;color:var(--text-muted);margin-bottom:12px;">New company files are created by an administrator.</p>
            <div class="settings-section" data-admin>
                <div class="settings-h-row"><h3>1. Fill in the sheet</h3></div>
                <div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:8px;">
                    <a href="/api/companies/bulk/blank.xlsx" class="btn btn-secondary" download>Blank sheet (Excel)</a>
                    <a href="/api/companies/bulk/blank.csv" class="btn btn-secondary" download>Blank sheet (CSV)</a>
                </div>
                <p style="font-size:11px; color:var(--text-muted);">One sheet makes at most 500 companies.</p>
            </div>
            <div class="settings-section" data-admin>
                <div class="settings-h-row"><h3>2. Check it, then make the companies</h3></div>
                <form id="bulk-companies-form" onsubmit="CompanyBulkPage.preview(event)">
                    <div class="form-group"><label for="bulk-companies-file">Sheet (.xlsx or .csv) ${hint(`Keep the blank sheet's headings as they are and put one company on each row. Its example row is made up: delete it or leave it, it is never made.<br><br><strong>Company Name</strong>: the company's name; its file is named from it.<br><strong>Legal Entity</strong>: Sole proprietor, General partnership, Limited partnership, LLP, LLC, C corporation, S corporation, Nonprofit corporation, or blank.<br><strong>Company Type</strong>: Business, Nonprofit, Construction, Real Estate, or blank for Business. A company started from another is of that company's type.<br><strong>First Month of Fiscal Year</strong>: a month's name or 1 to 12; blank for January.<br><strong>Start From</strong>: the name of one of your companies, or blank for the standard starter.<br><br>Preview shows every row as it was read and every problem. Nothing is made until you confirm.`, 'Sheet')}</label>
                        <input type="file" id="bulk-companies-file" name="file" accept=".csv,.tsv,.txt,.xlsx" required></div>
                    <div class="form-group" id="bulk-companies-extras">
                        <div style="font-size:11px; color:var(--text-muted); margin-bottom:4px;">For every row that starts from a company (rows with Start From blank get neither):</div>
                        ${CompaniesPage._extrasHTML('bulk-companies')}</div>
                    <button type="submit" class="btn btn-primary">Preview</button>
                </form>
                <div id="bulk-companies-results" style="margin-top:12px;"></div>
            </div>`;
    },

    async preview(e) {
        e.preventDefault();
        const out = $('#bulk-companies-results');
        const file = e.target.file.files[0];
        if (!file) return;
        const formData = new FormData();
        formData.append('file', file);
        out.innerHTML = '<div style="font-size:11px; color:var(--text-muted);">Reading the sheet…</div>';
        try {
            const resp = await API.fetch('/api/companies/bulk/preview', { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'The sheet could not be read'));
            CompanyBulkPage._preview = await resp.json();
            CompanyBulkPage._results = null;
            CompanyBulkPage._draw();
        } catch (err) {
            CompanyBulkPage._preview = null;
            out.innerHTML = `<div role="alert" style="color:var(--danger); font-size:12px;">${escapeHtml(err.message)}</div>`;
        }
    },

    _statusHtml(row) {
        const done = (CompanyBulkPage._results || {})[row.row];
        if (done) {
            if (done.result === 'made') return `<span style="color:var(--text-success);">Made</span>${done.file ? ` <span style="color:var(--text-muted);">(${escapeHtml(done.file)})</span>` : ''}${done.details ? `<div style="font-size:10px;">${escapeHtml(done.details)}</div>` : ''}`;
            if (done.result === 'making') return 'Making…';
            const word = done.result === 'refused' ? 'Refused' : 'Not made';
            return `<span style="color:var(--danger);">${word}</span>${done.details ? `<div style="font-size:10px;">${escapeHtml(done.details)}</div>` : ''}`;
        }
        if (row.ok) return 'Ready';
        return `<span style="color:var(--danger);">Will not be made</span><div style="font-size:10px;">${row.problems.map(p => escapeHtml(p)).join('<br>')}</div>`;
    },

    _draw() {
        const out = $('#bulk-companies-results');
        const p = CompanyBulkPage._preview;
        if (!out || !p) return;
        const results = CompanyBulkPage._results;
        const running = !!CompanyBulkPage._run;
        const rows = p.rows.map(r => `<tr data-row="${r.row}">
                <td>${r.row}</td>
                <td>${escapeHtml(r.name)}</td>
                <td>${escapeHtml(r.entity_label)}</td>
                <td>${escapeHtml(r.company_type_label)}</td>
                <td>${escapeHtml(r.month_label || 'January')}</td>
                <td>${escapeHtml(r.template_name || 'Standard starter')}</td>
                <td data-status>${CompanyBulkPage._statusHtml(r)}</td>
            </tr>`).join('');
        let head;
        if (!results) {
            head = `<div><strong>Nothing has been made yet.</strong> ${p.ready} ${p.ready === 1 ? 'company is' : 'companies are'} ready to make${p.refused ? `; ${p.refused} ${p.refused === 1 ? 'row has' : 'rows have'} a problem and will not be made. Fix the sheet and preview it again, or go on without ${p.refused === 1 ? 'it' : 'them'}` : ''}.</div>`;
        } else {
            const all = Object.values(results);
            const made = CompanyBulkPage._madeSoFar();
            const refused = all.filter(x => x.result === 'refused').length;
            const left = all.filter(x => x.result === 'skipped').length;
            head = running
                ? `<div role="status" aria-live="polite">Making the companies, one at a time: <span id="bulk-companies-made">${made}</span> made so far. Keep this page open.</div>`
                : `<div role="status" aria-live="polite"><strong>Done.</strong> ${made} made, ${refused} refused${left ? `, ${left} not made` : ''}.</div>`;
        }
        const unknown = (p.unknown_columns || []).length
            ? `<div style="color:var(--text-muted); margin-top:4px;">Not read (no such column in the blank sheet): ${p.unknown_columns.map(c => escapeHtml(c)).join(', ')}.</div>`
            : '';
        let actions = '';
        if (!results && p.ready) {
            actions = `<button type="button" class="btn btn-primary" style="margin-top:8px;" onclick="CompanyBulkPage.make()">Make ${p.ready} ${p.ready === 1 ? 'company' : 'companies'}</button>`;
        } else if (running) {
            actions = `<button type="button" class="btn btn-secondary" style="margin-top:8px;" onclick="CompanyBulkPage.stop(this)">Stop after this one</button>`;
        } else if (results) {
            actions = `<button type="button" class="btn btn-primary" style="margin-top:8px;" onclick="CompanyBulkPage.saveReport()">Save report (CSV)</button>
                <a class="btn btn-secondary" style="margin-top:8px;" href="#/companies">Company Files</a>`;
        }
        out.innerHTML = `<div style="font-size:11px;">${head}${unknown}
            <div class="table-container" style="max-height:420px; overflow:auto; margin-top:6px;"><table>
                <thead><tr><th scope="col">Row</th><th scope="col">Company Name</th><th scope="col">Legal Entity</th><th scope="col">Company Type</th><th scope="col">First Month</th><th scope="col">Start From</th><th scope="col">Status</th></tr></thead>
                <tbody>${rows}</tbody></table></div>
            ${actions}</div>`;
    },

    _setStatus(row) {
        const cell = document.querySelector(`#bulk-companies-results tr[data-row="${row.row}"] [data-status]`);
        if (cell) cell.innerHTML = CompanyBulkPage._statusHtml(row);
        // the count above the table moves with the rows (it read "0 made so
        // far" until the run ended: 2.35.0-rc.1 gate)
        const count = document.getElementById('bulk-companies-made');
        if (count) count.textContent = String(CompanyBulkPage._madeSoFar());
    },

    _madeSoFar() {
        return Object.values(CompanyBulkPage._results || {}).filter(x => x.result === 'made').length;
    },

    stop(btn) {
        if (CompanyBulkPage._run) CompanyBulkPage._run.stop = true;
        if (btn) { btn.disabled = true; btn.textContent = 'Stopping after this one…'; }
    },

    // The confirm, then the companies one by one. A row the preview found a
    // problem with is not sent; a row the server refuses is reported and
    // the run goes on to the next.
    async make() {
        const p = CompanyBulkPage._preview;
        if (!p || CompanyBulkPage._run || CompanyBulkPage._results) return;
        const ready = p.rows.filter(r => r.ok);
        if (!ready.length) return;
        // the two choices, as they stand when the run is confirmed: one
        // answer for the whole run, for every row that starts from a company
        const ticked = id => { const box = document.getElementById(id); return !!(box && box.checked); };
        const bring = { copy_bank_rules: ticked('bulk-companies-bank-rules'), copy_memorized_transactions: ticked('bulk-companies-memorized') };
        const from = ready.filter(r => r.template).length;
        const brought = [bring.copy_bank_rules ? 'bank rules' : '', bring.copy_memorized_transactions ? 'memorized journal entries' : ''].filter(Boolean).join(' and ');
        const bringing = brought && from ? ` ${from === 1 ? 'The 1 company that starts' : `Each of the ${from} companies that start`} from another also gets that company's ${brought}.` : '';
        if (!(await askConfirm(`Make ${ready.length} ${ready.length === 1 ? 'company' : 'companies'}?${bringing} The first one can take a minute or so; the rest are quick. Keep this page open until it is done.`))) return;
        const run = { stop: false };
        CompanyBulkPage._run = run;
        const results = {};
        for (const r of p.rows) {
            if (!r.ok) results[r.row] = { result: 'refused', file: '', details: r.problems.join(' ') };
        }
        CompanyBulkPage._results = results;
        CompanyBulkPage._draw();
        for (const r of ready) {
            // leaving the page stops the run after the company in hand
            if (!document.getElementById('bulk-companies-results')) run.stop = true;
            if (run.stop || CompanyBulkPage._run !== run) {
                results[r.row] = { result: 'skipped', file: '', details: 'The run was stopped before this row.' };
                continue;
            }
            results[r.row] = { result: 'making', file: '', details: '' };
            CompanyBulkPage._setStatus(r);
            const body = { name: r.name };
            if (r.template) {
                body.template = r.template;
                if (bring.copy_bank_rules) body.copy_bank_rules = true;
                if (bring.copy_memorized_transactions) body.copy_memorized_transactions = true;
            } else if (r.company_type) body.company_type = r.company_type;
            if (r.month) body.fiscal_year_start_month = parseInt(r.month, 10);
            if (r.entity_type) body.entity_type = r.entity_type;
            try {
                const made = await API.post('/companies', body);
                results[r.row] = { result: 'made', file: (made && made.file) || '', details: r.template_name ? `Started from ${r.template_name}.${made && made.summary ? ` ${Terms.text(made.summary)}` : ''}` : '' };
            } catch (err) {
                results[r.row] = { result: 'refused', file: '', details: (err && err.message) || 'The company could not be made.' };
            }
            CompanyBulkPage._setStatus(r);
        }
        if (CompanyBulkPage._run === run) {
            CompanyBulkPage._run = null;
            CompanyBulkPage._draw();
        }
    },

    // The report: what was made, what was refused and why. The desktop app
    // saves it to Documents/SlowBooks Pro/Reports and says where; a browser
    // downloads it.
    async saveReport() {
        const p = CompanyBulkPage._preview;
        const results = CompanyBulkPage._results;
        if (!p || !results) return;
        const rows = p.rows.map(r => {
            const done = results[r.row] || { result: 'skipped', file: '', details: '' };
            return { row: r.row, name: r.name, result: done.result, file: done.file || '', details: (done.details || '').slice(0, 2000) };
        });
        try {
            const res = await API.fetch('/api/companies/bulk/report', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-Slowbooks-Desktop': '1' },
                body: JSON.stringify({ rows }),
            });
            if (!res.ok) throw new Error(await API.responseError(res, 'The report could not be saved'));
            const blob = await res.blob();
            const filename = `New-companies-report_${todayISO()}.csv`;
            const desktop = window.SlowbooksDesktop;
            if (!(desktop && await desktop.saveFile(blob, filename))) {
                const a = document.createElement('a');
                a.href = URL.createObjectURL(blob);
                a.download = filename;
                a.click();
                setTimeout(() => URL.revokeObjectURL(a.href), 30000);
                toast(`Saved ${filename}`);
            }
        } catch (err) { toast(err.message, 'error'); }
    },
};
