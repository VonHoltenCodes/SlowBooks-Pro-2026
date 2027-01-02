/**
 * The firm's own page, and setting a firm profile up on an install that
 * already has companies (#1961, stage 2).
 *
 * FirmPage.open()  a panel over the app for a firm administrator: Firm
 *   Staff (firm_staff.js), then Companies and the firm: where each company
 *   stands, each one's own sign-in address to hand out, bringing companies
 *   in on their own administrator's word, and removing the firm profile.
 *   It is reached from the list of companies (no company open) and from
 *   Settings, Users and security.
 * FirmPage.renderSettings(el, status)  Settings' Firm profile section.
 * FirmPage.startConvert()  "Set up a firm profile…", for an administrator
 *   signed in to a company with that company's own sign-in.
 *
 * The server decides everything (app/routes/firm_conversion.py); this page
 * shows its sentences and each company's answer.
 */
const FirmPage = {
    _onClose: null,
    _survey: null,
    _proof: null,
    _people: [],
    AFTER_KEY: 'slowbooks-firm-page',

    // ---- Settings: Firm profile ----------------------------------------

    async renderSettings(el, status) {
        if (!el) return false;
        const firm = status && status.firm && typeof status.firm === 'object' ? status.firm : null;
        if (firm) {
            if (firm.admin !== true) return false;
            el.innerHTML = `<p style="margin:0;">This install has a firm profile: <strong>${escapeHtml(firm.name || '')}</strong>.
                Its staff are under Firm Staff, and its companies under The firm's companies, here in the Firm group.</p>`;
            return 'firm';
        }
        let st;
        try { st = await API.get('/auth/firm/convert'); } catch (e) { return false; }
        if (!st.offered) return false;
        FirmPage._convert = st;
        el.innerHTML = `<p style="margin:0 0 8px;">A bookkeeping or accounting firm keeps its staff and their sign-ins once, for every
            client's books on this install: one username and password each, and the companies they were put in.
            This install has ${st.companies} ${st.companies === 1 ? 'company' : 'companies'}; none is changed by setting a firm profile up.</p>
            <button type="button" class="btn btn-secondary" id="firm-convert-start" onclick="FirmPage.startConvert()">Set up a firm profile…</button>`;
        return st.companies > 1 ? 'offer' : 'offer-one';
    },

    // Settings, Firm, The firm's companies: the way to the firm's page (the
    // same page a firm administrator opens with no company open) and to
    // Companies, where one is added.
    renderCompaniesSettings(el) {
        if (!el) return false;
        el.innerHTML = `<p style="margin:0 0 8px;">Where each company stands, each one's own sign-in address, bringing a company into the firm,
                and removing the firm profile are on the firm's page.</p>
            <button type="button" class="btn btn-secondary" id="firm-page-open" onclick="FirmPage.open()">Companies and the firm…</button>
            <button type="button" class="btn btn-secondary" id="firm-add-company" onclick="FirmPage.addCompany()">Add a company…</button>`;
        return true;
    },

    // Add a company: under Companies (+ New Company, or many from a
    // spreadsheet). On a server whose first company file was never set up,
    // that file is set up first, by name.
    addCompany() {
        const firm = typeof App !== 'undefined' ? App.firm : null;
        if (!firm || firm.first_company !== true) {
            location.hash = '#/companies';
            return;
        }
        openModal('Add a company', `
            <form id="firm-first-company" onsubmit="FirmPage.saveFirstCompany(event)">
                <p style="margin:0 0 8px;">A client's books, or the firm's own. Your staff are put in it with their roles; the rest of its details are under Settings once it is open.</p>
                <div class="form-group"><label for="firm-first-company-name">Company name</label>
                    <input id="firm-first-company-name" required maxlength="200"></div>
                <div id="firm-first-company-error" role="alert" style="color:var(--text-danger); font-size:12px; min-height:16px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Company</button>
                </div>
            </form>`);
        const box = $('#firm-first-company-name');
        if (box) box.focus();
    },

    async saveFirstCompany(e) {
        e.preventDefault();
        const name = $('#firm-first-company-name').value.trim();
        if (!name) return;
        try {
            await API.post('/auth/firm/company-setup', { company_name: name });
            window.location.reload();
        } catch (err) {
            $('#firm-first-company-error').textContent = err.message;
        }
    },

    _list(lines) {
        return `<ul style="margin:0 0 12px 18px; padding:0;">${(lines || []).map(l => `<li style="margin-bottom:4px;">${escapeHtml(l)}</li>`).join('')}</ul>`;
    },

    async startConvert() {
        let st = FirmPage._convert;
        try { st = await API.get('/auth/firm/convert'); } catch (err) { toast(err.message, 'error'); return; }
        if (!st.offered) { toast(st.refusal || 'A firm profile cannot be set up here.', 'error'); return; }
        openModal('Set up a firm profile', `
            <form id="firm-convert-form" onsubmit="FirmPage.convert(event)">
                <p style="margin:0 0 8px;"><strong>Read this first. It changes how everyone signs in, as soon as you confirm.</strong></p>
                ${FirmPage._list(st.what_changes)}
                <p style="margin:0 0 8px;" id="firm-convert-others">${escapeHtml(st.what_others_see)}</p>
                <p style="margin:0 0 12px;">${escapeHtml(st.what_undoes_it)}</p>
                <div class="form-grid">
                    <div class="form-group"><label for="firm-convert-name">Firm name</label>
                        <input id="firm-convert-name" required maxlength="200" autocomplete="organization"></div>
                    <div class="form-group"><label for="firm-convert-display">Your name</label>
                        <input id="firm-convert-display" maxlength="200" autocomplete="name"></div>
                    <div class="form-group"><label for="firm-convert-username">Your firm username</label>
                        <input id="firm-convert-username" required maxlength="50" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false"></div>
                    <div class="form-group"><label for="firm-convert-password">Your firm password</label>
                        <input id="firm-convert-password" type="password" required minlength="8" autocomplete="new-password"></div>
                    <div class="form-group"><label for="firm-convert-password2">Confirm the firm password</label>
                        <input id="firm-convert-password2" type="password" required minlength="8" autocomplete="new-password"></div>
                    <div class="form-group"><label for="firm-convert-current">Your password in this company, to confirm it is you</label>
                        <input id="firm-convert-current" type="password" required autocomplete="current-password"></div>
                </div>
                ${st.every_company ? `<div id="firm-convert-also" role="group" aria-labelledby="firm-convert-also-h">
                    <p style="margin:0 0 8px;" id="firm-convert-also-h">${escapeHtml(st.every_company)}</p>
                    <div id="firm-convert-also-rows"></div>
                    <button type="button" class="btn btn-secondary" id="firm-convert-also-add" onclick="FirmPage.addSignIn()" style="margin-bottom:12px;">Add another administrator's sign-in</button>
                </div>` : ''}
                <div id="firm-convert-error" role="alert" style="color:var(--danger, #b00020); font-size:12px; min-height:16px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="firm-convert-go">Set up the firm profile</button>
                </div>
            </form>`);
    },

    // One more administrator's username and password, for the companies
    // the person setting the firm profile up does not administer themselves
    // (a server serving several companies; at most ten).
    addSignIn() {
        const rows = $('#firm-convert-also-rows');
        if (!rows || rows.children.length >= 10) return;
        const n = rows.children.length + 1;
        const row = document.createElement('div');
        row.className = 'form-grid firm-convert-also-row';
        row.innerHTML = `
            <div class="form-group"><label for="firm-convert-also-u${n}">Administrator's username (${n})</label>
                <input id="firm-convert-also-u${n}" maxlength="100" autocomplete="off" autocapitalize="none" spellcheck="false"></div>
            <div class="form-group"><label for="firm-convert-also-p${n}">Their password (${n})</label>
                <input id="firm-convert-also-p${n}" type="password" autocomplete="off"></div>`;
        rows.appendChild(row);
        if (rows.children.length >= 10) $('#firm-convert-also-add').hidden = true;
        row.querySelector('input').focus();
    },

    _otherSignIns() {
        const out = [];
        document.querySelectorAll('#firm-convert-also-rows .firm-convert-also-row').forEach(row => {
            const [name, word] = row.querySelectorAll('input');
            if (name.value.trim() && word.value) out.push({ username: name.value.trim(), password: word.value });
        });
        return out;
    },

    async convert(e) {
        e.preventDefault();
        const err = $('#firm-convert-error');
        err.textContent = '';
        if ($('#firm-convert-password').value !== $('#firm-convert-password2').value) {
            err.textContent = 'The two firm passwords do not match.';
            return;
        }
        const btn = $('#firm-convert-go');
        btn.disabled = true;
        try {
            await API.post('/auth/firm/convert', {
                firm_name: $('#firm-convert-name').value.trim(),
                display_name: $('#firm-convert-display').value.trim() || null,
                username: $('#firm-convert-username').value.trim(),
                password: $('#firm-convert-password').value,
                current_password: $('#firm-convert-current').value,
                also: FirmPage._otherSignIns(),
            });
        } catch (ex) {
            btn.disabled = false;
            err.textContent = ex.message;
            return;
        }
        // the sign-in is the firm's from here: start again at it, and go
        // straight on to the companies and their addresses
        try { sessionStorage.setItem(FirmPage.AFTER_KEY, '1'); } catch (ex) { /* the link is on the list too */ }
        FirmPage.startAgain();
    },

    // The sign-in changed for the whole install (a firm profile was set up,
    // or removed). In a browser the page starts again. In the app's own
    // window the launcher starts again too: its window serves a firm's
    // install one way and an install without a firm profile another, and
    // it goes to the right one (show_picker decides).
    startAgain() {
        const api = FirmPage._bridge('show_picker');
        if (api) { api.show_picker(); return; }
        window.location.reload();
    },

    // After the reload that follows setting it up (auth.js asks).
    wantedAfterReload() {
        try {
            if (sessionStorage.getItem(FirmPage.AFTER_KEY) !== '1') return false;
            sessionStorage.removeItem(FirmPage.AFTER_KEY);
            return true;
        } catch (e) { return false; }
    },

    // ---- the page -------------------------------------------------------

    async open(opts) {
        FirmPage._onClose = opts && typeof opts.onClose === 'function' ? opts.onClose : null;
        let panel = $('#firm-page');
        if (panel) panel.remove();
        // where the keyboard was, to go back to on Close; kept from the
        // first open when the page is only being drawn again
        else FirmPage._opener = document.activeElement;
        // in Settings the Firm Staff section is already on the page
        const staffHere = !!$('#settings-firm-staff');
        panel = document.createElement('div');
        panel.id = 'firm-page';
        panel.setAttribute('role', 'dialog');
        panel.setAttribute('aria-modal', 'true');
        panel.setAttribute('aria-labelledby', 'firm-page-title');
        // under the app's dialogs (200), over everything else of the app
        panel.style.cssText = 'position:fixed; inset:0; z-index:190; overflow:auto; background:var(--bg, #f4f4f4); color:var(--text, #111);';
        panel.innerHTML = `
            <div style="max-width:980px; margin:0 auto; padding:20px 20px 60px;">
                <div style="display:flex; align-items:center; gap:12px; margin-bottom:14px;">
                    <h2 id="firm-page-title" style="margin:0; flex:1;">The firm</h2>
                    <button type="button" class="btn btn-secondary" id="firm-page-close" onclick="FirmPage.close()">${FirmPage._onClose ? 'Back to the company list' : 'Close'}</button>
                </div>
                ${staffHere ? '' : `<div class="settings-section" id="settings-firm-staff" hidden role="group" aria-labelledby="firm-page-h-staff">
                    <h3 id="firm-page-h-staff">Firm Staff</h3>
                    ${FirmStaff.formHtml()}
                </div>`}
                <div class="settings-section" role="group" aria-labelledby="firm-page-h-companies">
                    <h3 id="firm-page-h-companies">Companies and the firm</h3>
                    <p style="font-size:12px; margin:0 0 8px;">A company in the firm is opened by the firm's people from their list. Every company also has a
                        sign-in address of its own, for its own users: a client's sign-in, or everyone in a company that is not in the firm.
                        Those people see the firm's sign-in at the ordinary address, which their username and password do not open.</p>
                    <div id="firm-page-companies"><p style="font-size:12px;">Looking at the companies…</p></div>
                    <div id="firm-page-bring" style="margin-top:14px;"></div>
                </div>
                <div class="settings-section" id="firm-page-window" hidden role="group" aria-labelledby="firm-page-h-window">
                    <h3 id="firm-page-h-window">On this computer</h3>
                    <p style="font-size:12px; margin:0 0 8px;">What the list of company files did before this install had a firm profile. A backup opened here is added as a
                        company of its own. A backup of a company that was in this firm comes back in the firm, with the people who were in it
                        when the backup was made: look at who is in it. Any other backup is outside the firm until it is brought in above.</p>
                    <button type="button" class="btn btn-secondary" id="firm-window-backup" onclick="FirmPage.openBackup()">Open a backup as a company…</button>
                    <div id="firm-window-said" role="status" style="font-size:12px; margin-top:8px;"></div>
                    <div id="firm-window-key" hidden style="margin-top:8px;">
                        <label for="firm-window-key-box" style="font-size:12px; font-weight:600;">This backup is encrypted. Its recovery key</label>
                        <input id="firm-window-key-box" autocomplete="off" spellcheck="false" style="max-width:340px;">
                        <button type="button" class="btn btn-secondary" onclick="FirmPage.openBackup(true)">Open it</button>
                    </div>
                    <div id="firm-window-locked" style="margin-top:12px;"></div>
                    <div id="firm-window-missing" style="margin-top:12px;"></div>
                </div>
                <div class="settings-section" role="group" aria-labelledby="firm-page-h-remove">
                    <h3 id="firm-page-h-remove">Remove the firm profile</h3>
                    <p style="font-size:12px; margin:0 0 8px;">Puts every company back on its own sign-in. Nothing is deleted. It is allowed only when every
                        company has an active administrator of its own, or is given one in the same step.</p>
                    <button type="button" class="btn btn-danger" id="firm-remove-start" onclick="FirmPage.startRemove()">Remove the firm profile…</button>
                </div>
            </div>`;
        document.body.appendChild(panel);
        // Opened from the list of companies there is no company open yet,
        // and the start-up screen is still up under the sign-in: it would
        // cover this page and take its clicks. It comes back with the list.
        const splash = $('#splash');
        FirmPage._splashWasUp = !!(splash && !splash.classList.contains('hidden'));
        if (FirmPage._splashWasUp) splash.classList.add('hidden');
        // Esc closes the page, as it closes a dialog. A dialog opened over
        // the page is not inside it, so its own Esc never reaches here.
        panel.addEventListener('keydown', (e) => {
            if (e.key !== 'Escape' || e.defaultPrevented) return;
            e.preventDefault();
            FirmPage.close();
        });
        $('#firm-page-close').focus();
        if (!staffHere) FirmStaff.load();
        FirmPage.look();
        FirmPage.windowTools();
    },

    // ---- on this computer: the app's own window on a firm's install ------
    //
    // The launcher does these for a firm administrator who is signed in at
    // its window (it asks the server who is, itself); a browser has no
    // launcher, and the section stays hidden.

    _bridge(method) {
        const api = window.pywebview && window.pywebview.api;
        return api && typeof api[method] === 'function' ? api : null;
    },

    _windowSay(text, bad) {
        const box = $('#firm-window-said');
        if (!box) return;
        box.textContent = text || '';
        box.style.color = bad ? 'var(--text-danger)' : '';
    },

    async windowTools() {
        const section = $('#firm-page-window');
        const api = FirmPage._bridge('firm_open_backup');
        if (!section || !api) return;
        section.hidden = false;
        let locked = null, missing = null;
        try { locked = await api.firm_locked_companies(); } catch (e) { locked = null; }
        try { missing = await api.firm_missing_companies(); } catch (e) { missing = null; }
        const lockedBox = $('#firm-window-locked'), missingBox = $('#firm-window-missing');
        if (!lockedBox || !missingBox) return;
        FirmPage._locked = locked && locked.success ? locked.companies : [];
        FirmPage._missing = missing && missing.success ? missing.companies : [];
        lockedBox.innerHTML = FirmPage._locked.length ? `<h4 style="margin:0 0 6px;">Encrypted under a key of their own</h4>
            <p style="font-size:12px; margin:0 0 8px;">Each of these is opened with one of its own administrators' sign-ins, or its recovery key, each time SlowBooks Pro is started. Until then nobody can open it.</p>
            ${FirmPage._locked.map((c, i) => `<form style="margin:0 0 10px;" onsubmit="FirmPage.unlock(event, ${i})">
                <strong>${escapeHtml(c.name)}</strong>
                <div class="form-grid" style="margin-top:4px;">
                    <div class="form-group"><label for="firm-unlock-user-${i}">Its administrator</label>
                        <select id="firm-unlock-user-${i}">${(c.admins || []).map(a => `<option>${escapeHtml(a)}</option>`).join('')}</select></div>
                    <div class="form-group"><label for="firm-unlock-password-${i}">Password</label>
                        <input type="password" id="firm-unlock-password-${i}" autocomplete="off"></div>
                    <div class="form-group"><label for="firm-unlock-key-${i}">Or its recovery key</label>
                        <input id="firm-unlock-key-${i}" autocomplete="off" spellcheck="false"></div>
                </div>
                <button type="submit" class="btn btn-secondary">Unlock ${escapeHtml(c.name)}</button>
            </form>`).join('')}` : '';
        missingBox.innerHTML = FirmPage._missing.length ? `<h4 style="margin:0 0 6px;">Company files that are missing</h4>
            <p style="font-size:12px; margin:0 0 8px;">The list names these, and their files are not in the company folder. Put the file back, or take the name off the list; nothing in the company folder is changed.</p>
            ${FirmPage._missing.map((c, i) => `<div style="margin:0 0 6px;">${escapeHtml(c.name)}
                <button type="button" class="btn btn-sm btn-secondary" onclick="FirmPage.removeMissing(${i})" aria-label="Remove ${escapeHtml(c.name)} from the list">Remove from the list</button></div>`).join('')}` : '';
    },

    async openBackup(withKey) {
        const api = FirmPage._bridge('firm_open_backup');
        if (!api) return;
        const key = withKey ? ($('#firm-window-key-box').value || '').trim() : '';
        FirmPage._windowSay('Opening the backup… SlowBooks Pro starts again when it is added.');
        let out;
        try { out = await api.firm_open_backup(key); } catch (e) { out = null; }
        if (out && out.success) {
            // the server was started again with the new company on its list
            try { sessionStorage.setItem(FirmPage.AFTER_KEY, '1'); } catch (e) { /* the list of companies, then */ }
            window.location.reload();
            return;
        }
        if (out && out.cancelled) { FirmPage._windowSay(''); return; }
        $('#firm-window-key').hidden = !(out && out.needs_key);
        FirmPage._windowSay((out && out.error) || 'The backup could not be opened. Nothing was changed.', true);
    },

    async unlock(e, index) {
        e.preventDefault();
        const api = FirmPage._bridge('firm_unlock_company');
        const c = (FirmPage._locked || [])[index];
        if (!api || !c) return;
        const key = ($(`#firm-unlock-key-${index}`).value || '').trim();
        FirmPage._windowSay(`Unlocking ${c.name}… SlowBooks Pro starts again with it open.`);
        let out;
        try {
            out = await api.firm_unlock_company(c.file, key ? '' : $(`#firm-unlock-user-${index}`).value,
                key ? '' : $(`#firm-unlock-password-${index}`).value, key);
        } catch (err) { out = null; }
        if (out && out.success) {
            try { sessionStorage.setItem(FirmPage.AFTER_KEY, '1'); } catch (err) { /* the list of companies, then */ }
            window.location.reload();
            return;
        }
        FirmPage._windowSay((out && out.error) || `${c.name} could not be unlocked.`, true);
    },

    async removeMissing(index) {
        const api = FirmPage._bridge('firm_remove_from_list');
        const c = (FirmPage._missing || [])[index];
        if (!api || !c) return;
        let out;
        try { out = await api.firm_remove_from_list(c.file); } catch (e) { out = null; }
        FirmPage._windowSay(out && out.success
            ? `Removed ${c.name} from the list. Nothing in the company folder was changed.`
            : ((out && out.error) || 'Could not remove the company from the list.'), !(out && out.success));
        FirmPage.windowTools();
    },

    close() {
        const panel = $('#firm-page');
        if (panel) panel.remove();
        if (FirmPage._splashWasUp) {
            const splash = $('#splash');
            if (splash) splash.classList.remove('hidden');
            FirmPage._splashWasUp = false;
        }
        const then = FirmPage._onClose;
        FirmPage._onClose = null;
        const opener = FirmPage._opener;
        FirmPage._opener = null;
        if (then) then();
        // back to the button that opened it, when it is still on the page
        else if (opener && document.contains(opener) && typeof opener.focus === 'function') opener.focus();
    },

    async _run(path, body, box) {
        let run;
        try {
            run = (await API.post(path, body || {})).run;
        } catch (err) {
            if (box) box.innerHTML = `<p role="alert" style="font-size:12px;">${escapeHtml(err.message)}</p>`;
            else toast(err.message, 'error');
            return null;
        }
        for (;;) {
            let out;
            try {
                out = await API.get(`/auth/firm/runs/${encodeURIComponent(run)}`);
            } catch (err) {
                if (box) box.innerHTML = `<p role="alert" style="font-size:12px;">${escapeHtml(err.message)}</p>`;
                return null;
            }
            if (out.state === 'finished') return out;
            if (box && document.body.contains(box)) box.innerHTML = `<p style="font-size:12px;">Working: ${out.done} of ${out.total} companies…</p>`;
            await new Promise(resolve => setTimeout(resolve, 700));
        }
    },

    address(path) {
        return path ? window.location.origin + path : '';
    },

    STANDING: {
        firm: 'In the firm',
        own: 'Not in the firm: its own sign-in',
        'new': 'Not set up yet',
    },

    async look() {
        const box = $('#firm-page-companies');
        if (!box) return;
        const out = await FirmPage._run('/auth/firm/companies/survey', {}, box);
        if (!out || !document.body.contains(box)) return;
        FirmPage._survey = out.results.slice().sort((a, b) => a.name.localeCompare(b.name));
        try {
            FirmPage._people = (await API.get('/auth/firm/staff')).people.filter(p => p.is_active);
        } catch (e) { FirmPage._people = []; }
        FirmPage.drawCompanies();
    },

    drawCompanies() {
        const box = $('#firm-page-companies');
        const list = FirmPage._survey || [];
        const rows = list.map((r, i) => {
            const where = r.outcome === 'skipped' ? r.note : (FirmPage.STANDING[r.here] || '');
            const url = FirmPage.address(r.path);
            return `<tr>
                <td>${escapeHtml(r.name)}</td>
                <td>${escapeHtml(where)}</td>
                <td>${url ? `<code style="user-select:all; font-size:11px;">${escapeHtml(url)}</code>` : '—'}</td>
                <td class="actions">${url ? `<button type="button" class="btn btn-sm btn-secondary" onclick="FirmPage.copy(${i})">Copy</button>` : ''}</td>
            </tr>`;
        }).join('');
        const out = list.filter(r => r.here === 'own' || r.here === 'new').length;
        box.innerHTML = `
            <div class="table-container" style="max-height:calc(45vh / var(--ui-scale, 1)); overflow:auto;"><table>
            <thead><tr><th scope="col">Company</th><th scope="col">Where it stands</th><th scope="col">Its own sign-in address</th><th scope="col" class="actions">Actions</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="4">This install has no companies yet.</td></tr>'}</tbody></table></div>
            <div style="margin-top:8px;">
                <button type="button" class="btn btn-secondary" id="firm-copy-all" onclick="FirmPage.copy(-1)">Copy every address</button>
                <button type="button" class="btn btn-secondary" onclick="FirmPage.look()">Look again</button>
            </div>`;
        const bring = $('#firm-page-bring');
        if (!bring) return;
        bring.innerHTML = out ? `
            <h4 style="margin:0 0 6px;">Bring companies into the firm</h4>
            <p style="font-size:12px; margin:0 0 8px;">${out} ${out === 1 ? 'company is' : 'companies are'} not in the firm. A company is brought in only on the word of
                one of its own administrators: type that company's administrator username and password. It is checked against every company
                that is not in the firm, so one sign-in used in several companies proves them all at once. Nothing is changed by checking.</p>
            <form class="form-grid" style="align-items:end;" onsubmit="FirmPage.prove(event)">
                <div class="form-group"><label for="firm-prove-username">A company administrator's username</label>
                    <input id="firm-prove-username" required autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false"></div>
                <div class="form-group"><label for="firm-prove-password">That administrator's password</label>
                    <input id="firm-prove-password" type="password" required autocomplete="off"></div>
                <div class="form-group"><button type="submit" class="btn btn-primary" id="firm-prove-go">Check</button></div>
            </form>
            <div id="firm-prove-box" aria-live="polite"></div>` : '';
    },

    async copy(index) {
        const list = FirmPage._survey || [];
        const text = index >= 0
            ? FirmPage.address(list[index].path)
            : list.filter(r => r.path).map(r => `${r.name}: ${FirmPage.address(r.path)}`).join('\n');
        try {
            await navigator.clipboard.writeText(text);
            toast(index >= 0 ? 'Address copied' : 'Every address copied');
        } catch (e) {
            toast('Select the address and copy it by hand.', 'error');
        }
    },

    async prove(e) {
        e.preventDefault();
        const box = $('#firm-prove-box');
        const btn = $('#firm-prove-go');
        btn.disabled = true;
        const out = await FirmPage._run('/auth/firm/companies/prove', {
            username: $('#firm-prove-username').value.trim(),
            password: $('#firm-prove-password').value,
        }, box);
        btn.disabled = false;
        $('#firm-prove-password').value = '';
        if (!out || !document.body.contains(box)) return;
        FirmPage._proof = out;
        const proved = out.results.filter(r => r.outcome === 'done');
        if (!proved.length) {
            box.innerHTML = `<p id="firm-prove-none" style="font-size:12px;"><strong>That username and password are not an administrator's in any company that is not in the firm.</strong>
                Nothing was changed. Ten checks in a row that a company refuses lock checking for 15 minutes.</p>`;
            return;
        }
        // a person added since the page last looked is offered too
        try {
            FirmPage._people = (await API.get('/auth/firm/staff')).people.filter(p => p.is_active);
        } catch (e) { /* the list from the last look stands */ }
        if (!document.body.contains(box)) return;
        const people = FirmPage._people.map(p => `<option value="${escapeHtml(p.username)}">is ${escapeHtml(p.display_name || p.username)} (${escapeHtml(p.username)}) of the firm</option>`).join('');
        const blocks = proved.map((r, i) => `
            <fieldset style="margin:0 0 10px; padding:8px 10px;" data-file="${escapeHtml(r.file)}">
                <legend><label><input type="checkbox" class="firm-bring-pick" checked> ${escapeHtml(r.name)}</label></legend>
                ${r.here === 'new' ? '<p style="font-size:12px; margin:0;">Nobody has set this company up yet. It starts with the firm\'s staff.</p>' : `
                <p style="font-size:12px; margin:0 0 6px;">Its own users. Each stays one of the company's own, with the password they have, unless you say they are one of the firm's people.</p>
                ${(r.users || []).map((u, j) => `<div style="display:flex; gap:8px; align-items:center; margin-bottom:4px; font-size:12px;">
                    <label for="firm-match-${i}-${j}" style="min-width:180px;">${escapeHtml(u.username)} (${escapeHtml(u.role)}${u.is_active ? '' : ', off'})</label>
                    <select id="firm-match-${i}-${j}" data-no-search data-user="${escapeHtml(u.username)}">
                        <option value="">stays one of the company's own users</option>${people}
                    </select></div>`).join('')}`}
            </fieldset>`).join('');
        box.innerHTML = `
            <p style="font-size:12px; margin:8px 0;"><strong>Proved for ${proved.length} ${proved.length === 1 ? 'company' : 'companies'}.</strong>
                A user matched to one of the firm's people signs in with the firm's username and password from then on, and keeps the role
                they have in the company. A backup of each company is made first. This proof is good for 30 minutes.</p>
            ${blocks}
            <button type="button" class="btn btn-primary" id="firm-bring-go" onclick="FirmPage.bringIn()">Bring these companies into the firm</button>
            <div id="firm-bring-box" aria-live="polite" style="margin-top:8px;"></div>`;
    },

    async bringIn() {
        const companies = {};
        document.querySelectorAll('#firm-prove-box fieldset[data-file]').forEach(set => {
            if (!set.querySelector('.firm-bring-pick').checked) return;
            const matches = {};
            set.querySelectorAll('select[data-user]').forEach(sel => { if (sel.value) matches[sel.dataset.user] = sel.value; });
            companies[set.dataset.file] = matches;
        });
        if (!Object.keys(companies).length) { toast('Tick at least one company.', 'error'); return; }
        const btn = $('#firm-bring-go');
        btn.disabled = true;
        const box = $('#firm-bring-box');
        const out = await FirmPage._run('/auth/firm/companies/bring-in', { proof: FirmPage._proof.id, companies }, box);
        if (!out) { btn.disabled = false; return; }
        const rows = out.results.map(r => {
            let said = r.note || '';
            if (r.outcome === 'done') {
                said = `Brought in. ${r.added} of the firm's people added.`
                    + (r.matched && r.matched.length ? ' Matched: ' + r.matched.map(m => `${m.was} is ${m.is}`).join(', ') + '.' : '')
                    + (r.not_added && r.not_added.length ? ` Not added, because one of the company's own users has the username: ${r.not_added.join(', ')}.` : '')
                    + (r.note ? ' ' + r.note : '');
            } else if (r.outcome === 'skipped') said = 'Left as it is. ' + said;
            return `<tr><td>${escapeHtml(r.name)}</td><td>${escapeHtml(said)}</td></tr>`;
        }).join('');
        const summary = `<div class="table-container" id="firm-bring-result"><table>
            <thead><tr><th scope="col">Company</th><th scope="col">Result</th></tr></thead><tbody>${rows}</tbody></table></div>`;
        await FirmPage.look();
        const again = $('#firm-page-bring');
        if (again) again.insertAdjacentHTML('beforeend', summary);
    },

    // ---- removing the firm profile --------------------------------------

    async startRemove() {
        let words;
        try { words = await API.get('/auth/firm/remove'); } catch (err) { toast(err.message, 'error'); return; }
        openModal('Remove the firm profile', `
            <form id="firm-remove-form" onsubmit="FirmPage.remove(event)">
                <p style="margin:0 0 8px;"><strong>Here is exactly what this does:</strong></p>
                ${FirmPage._list(words.what_it_does)}
                <div id="firm-remove-check" aria-live="polite"><p style="font-size:12px;">Looking at the companies…</p></div>
                <div class="form-grid" id="firm-remove-admin" hidden>
                    <div class="form-group"><label for="firm-remove-admin-name">Username of the administrator to give those companies</label>
                        <input id="firm-remove-admin-name" maxlength="50" autocomplete="off" autocapitalize="none" spellcheck="false"></div>
                    <div class="form-group"><label for="firm-remove-admin-password">That administrator's password (8 or more characters)</label>
                        <input id="firm-remove-admin-password" type="password" minlength="8" autocomplete="new-password"></div>
                </div>
                <div class="form-group"><label for="firm-remove-password">Your firm password, to confirm it is you</label>
                    <input id="firm-remove-password" type="password" required autocomplete="current-password"></div>
                <div id="firm-remove-error" role="alert" style="color:var(--danger, #b00020); font-size:12px; min-height:16px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-danger" id="firm-remove-go">Remove the firm profile</button>
                </div>
            </form>`);
        const box = $('#firm-remove-check');
        const out = await FirmPage._run('/auth/firm/remove', { check: true }, box);
        if (!out || !document.body.contains(box)) return;
        box.innerHTML = FirmPage.checkHtml(out);
        const needs = out.results.some(r => r.outcome === 'skipped' && r.here === 'firm');
        $('#firm-remove-admin').hidden = !needs;
    },

    checkHtml(out) {
        const stops = out.results.filter(r => r.outcome === 'skipped');
        if (!stops.length) {
            return `<p style="font-size:12px;" id="firm-remove-ready">Every company of the firm has an active administrator of its own. Nothing stops this.</p>`;
        }
        return `<p style="font-size:12px; margin-bottom:4px;" id="firm-remove-stops"><strong>${stops.length} ${stops.length === 1 ? 'company needs' : 'companies need'} something first:</strong></p>
            <div class="table-container" style="max-height:calc(30vh / var(--ui-scale, 1)); overflow:auto; margin-bottom:8px;"><table>
            <thead><tr><th scope="col">Company</th><th scope="col">What it needs</th></tr></thead>
            <tbody>${stops.map(r => `<tr><td>${escapeHtml(r.name)}</td><td>${escapeHtml(r.note || '')}</td></tr>`).join('')}</tbody></table></div>`;
    },

    async remove(e) {
        e.preventDefault();
        const err = $('#firm-remove-error');
        err.textContent = '';
        const btn = $('#firm-remove-go');
        btn.disabled = true;
        const body = { password: $('#firm-remove-password').value };
        const name = $('#firm-remove-admin-name').value.trim();
        if (name) {
            body.admin_username = name;
            body.admin_password = $('#firm-remove-admin-password').value;
        }
        const box = $('#firm-remove-check');
        const out = await FirmPage._run('/auth/firm/remove', body, box);
        if (!out) { btn.disabled = false; return; }
        if (!out.removed) {
            btn.disabled = false;
            box.innerHTML = `<p role="alert" style="font-size:12px;"><strong>${escapeHtml(out.refused || 'The firm profile was not removed.')}</strong></p>` + FirmPage.checkHtml(out);
            $('#firm-remove-admin').hidden = !out.results.some(r => r.outcome === 'skipped' && r.here === 'firm');
            return;
        }
        const made = out.results.filter(r => r.made_admin).length;
        const html = `
            <p style="margin:0 0 8px;" id="firm-removed"><strong>The firm profile is removed.</strong> Every company is back on its own sign-in.</p>
            <p style="margin:0 0 8px;">${made ? `${made} ${made === 1 ? 'company was' : 'companies were'} given the administrator you named. ` : ''}The firm's directory was kept
                in the data folder as <code>${escapeHtml(String(out.removed))}</code>, and a backup of each company was made first.</p>
            <div class="form-actions"><button type="button" class="btn btn-primary" onclick="FirmPage.startAgain()">Go to the sign-in</button></div>`;
        // nothing behind this dialog works any more: one way on
        const seal = () => {
            openModal('The firm profile is removed', html, { onClose: () => setTimeout(seal, 0) });
            const x = document.getElementById('modal-close-btn');
            if (x) x.hidden = true;
        };
        seal();
    },
};
window.FirmPage = FirmPage;
