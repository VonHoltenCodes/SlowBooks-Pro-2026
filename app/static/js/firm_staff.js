/**
 * SlowBooks Pro — a firm profile's people (#1961)
 *
 * On an install with a firm profile, Settings → Users and security gains:
 *
 *   - Firm Staff, for a firm administrator: the firm's people and their
 *     sign-ins (add, change the role, turn a sign-in off or on, reset a
 *     password), and the firm's own log of those changes;
 *   - in Users, for a company that belongs to the firm: the firm's people
 *     who are not in this company yet, the company's own sign-in address
 *     (where its OWN users sign in, since the firm's sign-in screen lists
 *     no companies), and what to do before the books leave the firm.
 *
 * Nothing here is drawn on an install with no firm profile: SettingsPage
 * calls FirmStaff.show(status) with the answer of /api/auth/status, which
 * carries `firm` only there.
 */
const FirmStaff = {
    ROLES: [
        ['bookkeeper', 'bookkeeper'],
        ['accountant', 'accountant'],
        ['readonly', 'readonly'],
        ['admin', 'admin'],
    ],

    _firm: null,
    _adding: false,

    show(status) {
        const firm = status && status.firm && typeof status.firm === 'object' ? status.firm : null;
        FirmStaff._firm = firm;
        const box = $('#firm-company-box');
        if (box) { box.hidden = true; box.innerHTML = ''; }
        if (!firm) return;
        if (firm.staff === true) FirmStaff.loadCompanyBox();
        if (firm.admin === true) FirmStaff.load();
    },

    // ---- Firm Staff: the firm's people --------------------------------

    // The list and the form under it: in Settings, and on the firm's own
    // page, which a firm administrator reaches with no company open.
    formHtml() {
        return `
                    <div id="firm-staff-list" style="margin-bottom:12px;"></div>
                    <div class="form-grid" style="align-items:end;">
                        <div class="form-group"><label for="firm-new-username">Username</label>
                            <input id="firm-new-username" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false"></div>
                        <div class="form-group"><label for="firm-new-display">Display name</label>
                            <input id="firm-new-display" autocomplete="off"></div>
                        <div class="form-group"><label for="firm-new-role">Role</label>
                            <select id="firm-new-role" data-no-search>
                                <option value="bookkeeper">Bookkeeper — daily books, no admin</option>
                                <option value="accountant">Accountant — reads everything, posts journal entries</option>
                                <option value="readonly">Read-only — reports and lookups</option>
                                <option value="admin">Admin — everything, and the firm's staff</option>
                            </select></div>
                    </div>
                    <label style="display:flex; gap:8px; align-items:center; margin:0 0 10px; font-size:12px;">
                        <input type="checkbox" id="firm-new-every" checked> Add to every existing company, with that role</label>
                    <button type="button" class="btn btn-primary" id="firm-add-person" onclick="FirmStaff.add()">Add Person</button>
                    <button type="button" class="btn btn-secondary" onclick="FirmStaff.showLog()">Firm activity…</button>
                    <button type="button" class="btn btn-secondary" id="firm-new-codes" onclick="FirmStaff.newCodes()">New recovery codes…</button>`;
    },

    async load() {
        const section = $('#settings-firm-staff');
        if (!section) return;
        try {
            const data = await API.get('/auth/firm/staff');
            const rows = data.people.map(p => {
                const name = escapeHtml(p.username);
                const notes = [];
                if (p.must_change_password) notes.push('one-time password, not yet replaced');
                if (p.locked) notes.push('locked at one computer after ten wrong passwords there, until ' + escapeHtml(formatDateTime(p.locked_until)));
                if (!p.is_active) notes.push('sign-in off');
                const codes = FirmStaff.codesNote(p, p.username === data.you);
                if (codes) notes.push(escapeHtml(codes));
                return `<tr>
                    <td>${name}${p.username === data.you ? ' <span style="color:var(--text-muted);">(you)</span>' : ''}</td>
                    <td>${escapeHtml(p.display_name)}</td>
                    <td><select data-no-search aria-label="Role of ${name} in the firm" onchange="FirmStaff.update('${name}', {role: this.value})">
                        ${FirmStaff.ROLES.map(r => `<option value="${r[0]}" ${p.role === r[0] ? 'selected' : ''}>${r[1]}</option>`).join('')}
                    </select></td>
                    <td>${p.last_login_at ? escapeHtml(formatDateTime(p.last_login_at)) : '—'}${notes.map(n => `<div style="font-size:10px; color:var(--gray-500);">${n}</div>`).join('')}</td>
                    <td class="actions">${p.is_active
                        ? `<button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.turnOff('${name}')">Deactivate</button>`
                        : `<button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.update('${name}', {is_active: true})">Reactivate</button>`}
                        <button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.reset('${name}')">Reset password</button>
                        <button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.showCompanies('${name}')">Companies…</button>
                    </td>
                </tr>`;
            }).join('');
            const mine = data.people.find(p => p.username === data.you);
            const low = FirmStaff.codesLow(mine);
            $('#firm-staff-list').innerHTML = `
                <p style="font-size:12px; color:var(--text-muted); margin:0 0 8px;">${escapeHtml(data.firm)}</p>
                ${low ? `<p id="firm-codes-low" role="status" style="font-size:12px; margin:0 0 8px; padding:8px 10px; border:1px solid var(--warning, #b58900); border-radius:4px;">${escapeHtml(low)}</p>` : ''}
                <div class="table-container"><table>
                <thead><tr><th scope="col">Username</th><th scope="col">Name</th><th scope="col">Role in the firm</th><th scope="col">Last sign-in</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody></table></div>`;
            if (section.dataset.group) SettingsPage._showSection(section, true);
            else section.hidden = false;
        } catch (e) { /* not a firm administrator: the section stays hidden */ }
    },

    async add() {
        const username = $('#firm-new-username').value.trim();
        const role = $('#firm-new-role').value;
        const every = $('#firm-new-every').checked;
        // one request however often the button is pressed: it is off while
        // the request is out
        const btn = $('#firm-add-person');
        if (FirmStaff._adding) return;
        FirmStaff._adding = true;
        if (btn) btn.disabled = true;
        let made;
        try {
            made = await API.post('/auth/firm/staff', {
                username,
                display_name: $('#firm-new-display').value.trim(),
                role,
                every_company: every,
            });
        } catch (err) { toast(err.message, 'error'); return; } finally {
            FirmStaff._adding = false;
            if (btn) btn.disabled = false;
        }
        $('#firm-new-username').value = '';
        $('#firm-new-display').value = '';
        const note = made.run_refused
            ? 'They were added to the firm, but not to the companies: ' + made.run_refused + ' Use Companies… beside their name.'
            : every
            ? 'They are being added to every company the firm has; each company answers below. They are in every company made from now on too.'
            : 'They are in every company made from now on. Companies… beside their name puts them in the ones the firm already has.';
        FirmStaff.showOneTime('Send this to ' + (made.display_name || made.username), made, note, made.run || null);
        FirmStaff.refreshUsers();
    },

    // The Users list of the company behind, when there is one.
    refreshUsers() {
        if (document.getElementById('settings-users-list') && window.SettingsPage) SettingsPage.loadUsers();
        else FirmStaff.load();
    },

    async update(username, patch) {
        try {
            await API.put(`/auth/firm/staff/${encodeURIComponent(username)}`, patch);
            toast('Firm staff updated');
        } catch (err) { toast(err.message, 'error'); }
        FirmStaff.load();
    },

    async turnOff(username) {
        const sure = await askConfirm(
            `Turn off ${username}'s sign-in? It ends in every company at once, and anything they have open stops at their next click.`,
            { danger: true });
        if (sure) FirmStaff.update(username, { is_active: false });
    },

    async reset(username) {
        const sure = await askConfirm(
            `Give ${username} a new one-time password? The password they use now stops working and they are signed out everywhere.`);
        if (!sure) return;
        try {
            const made = await API.post(`/auth/firm/staff/${encodeURIComponent(username)}/reset-password`, {});
            FirmStaff.showOneTime('New password for ' + username, made, '', null);
            FirmStaff.load();
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- a firm administrator's recovery codes -------------------------

    // What Firm Staff says of a person's codes: that one was used, to every
    // firm administrator; how many are left, to the person themselves.
    codesNote(p, own) {
        const left = p.recovery_codes_left;
        if (typeof left !== 'number') return '';
        if (p.recovered_at) return `recovered with a recovery code on ${formatDate(p.recovered_at)}; ${left} left`;
        return own ? `${left} recovery codes left` : '';
    },

    codesLow(mine) {
        const auth = window.SlowbooksAuth && window.SlowbooksAuth.recoveryCodes;
        if (!mine || !auth) return '';
        return auth.lowText(mine.recovery_codes_left).replace('under Settings, Firm, Firm Staff', 'with New recovery codes… below');
    },

    // A new set for the person signed in, after their current password:
    // the old codes stop working and the new ten are shown once.
    newCodes() {
        openModal('New recovery codes', `
            <form id="firm-codes-form" onsubmit="FirmStaff.makeCodes(event)">
                <p style="font-size:12px; margin-bottom:10px;">Your recovery codes set a new password if you forget yours. Making a new set stops the old codes working; use this if the sheet is lost or most of the codes are used. The new ten are shown once.</p>
                <div class="form-group"><label for="firm-codes-password">Your current password, to confirm it is you</label>
                    <input id="firm-codes-password" type="password" required autocomplete="current-password"></div>
                <div id="firm-codes-error" role="alert" style="color:var(--danger, #b00020); font-size:12px; min-height:16px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary" id="firm-codes-go">Make new codes</button>
                </div>
            </form>`);
    },

    async makeCodes(e) {
        if (e) e.preventDefault();
        const btn = $('#firm-codes-go');
        const err = $('#firm-codes-error');
        if (btn.disabled) return;
        btn.disabled = true;
        err.textContent = '';
        let made;
        try {
            made = await API.post('/auth/firm/recovery-codes', { current_password: $('#firm-codes-password').value });
        } catch (error) {
            err.textContent = error.message;
            btn.disabled = false;
            return;
        }
        FirmStaff.showCodes(made.codes);
    },

    showCodes(codes) {
        const sheet = window.SlowbooksAuth.recoveryCodes;
        openModal('Your new recovery codes', `<div id="firm-codes-shown">${sheet.html(codes)}</div>`);
        // the sheet is headed for the person, as on the two other pages
        // that show codes; the firm's name only when the person's is not known
        const me = FirmStaff._firm || {};
        sheet.wire($('#firm-codes-shown'), codes, me.display_name || me.username || me.name || '', async () => {
            // nothing of the codes stays in the closed dialog
            $('#firm-codes-shown').innerHTML = '';
            closeModal();
            FirmStaff.load();
        });
    },

    // A one-time password, shown once: each line copies on its own.
    showOneTime(title, made, note, run) {
        const address = location.origin + '/';
        FirmStaff._shown = { address, username: made.username, password: made.password };
        openModal(title, `
            <p style="font-size:12px; color:var(--text-muted); margin-bottom:8px;">The one-time password is shown here once; it is not stored anywhere readable. They sign in with it once and are asked to choose their own.</p>
            <div style="display:grid; grid-template-columns:max-content minmax(0,1fr) max-content; gap:6px 10px; align-items:center; margin-bottom:10px;">
                ${copyLineHtml('firm-shown-address', 'Address', address, "FirmStaff.copy('address')")}
                ${copyLineHtml('firm-shown-username', 'Username', made.username, "FirmStaff.copy('username')")}
                ${copyLineHtml('firm-shown-password', 'One-time password', made.password, "FirmStaff.copy('password')")}
            </div>
            ${note ? `<p id="firm-shown-note" style="font-size:12px; margin-bottom:10px;">${escapeHtml(note)}</p>` : ''}
            ${run ? '<div id="firm-run-box" role="status" aria-live="polite" style="margin-bottom:10px;"></div>' : ''}
            <div class="form-actions">
                <button type="button" class="btn btn-primary" onclick="closeModal()">Done</button>
            </div>`, run ? { wide: true } : undefined);
        if (run) FirmStaff.watchRun(run, null);
    },

    // ---- one person across the firm's companies ------------------------

    ROLE_NAMES: { admin: 'admin', bookkeeper: 'bookkeeper', accountant: 'accountant', readonly: 'readonly' },

    // What a company answered, in words, by the kind of run.
    answerText(kind, r) {
        const role = r.role ? FirmStaff.ROLE_NAMES[r.role] || r.role : '';
        if (r.outcome === 'skipped') return 'Skipped. ' + (r.note || '');
        if (kind === 'add') {
            return r.outcome === 'already'
                ? 'Already in this company' + (role ? ', as ' + role : '') + '. Nothing changed.'
                : (r.note || 'Added.') + (role ? ' Role: ' + role + '.' : '');
        }
        if (kind === 'remove') {
            return r.outcome === 'already' ? 'Was not in this company. Nothing changed.' : 'Taken out.';
        }
        return r.note || '';
    },

    countsText(kind, out) {
        const c = out.counts || {};
        const done = kind === 'remove' ? 'Taken out of ' : 'Added to ';
        const already = kind === 'remove' ? 'was not in ' : 'already in ';
        return `${done}${c.done || 0}, ${already}${c.already || 0}, skipped ${c.skipped || 0}, of ${out.total} ` +
            (out.total === 1 ? 'company' : 'companies') + '.';
    },

    runHtml(out) {
        if (out.state !== 'finished') {
            return `<p style="font-size:12px;">Working: ${out.done} of ${out.total} companies…</p>`;
        }
        // what was skipped first: it is what still needs someone
        const order = { skipped: 0, done: 1, already: 2 };
        const rows = out.results.slice().sort((a, b) => order[a.outcome] - order[b.outcome]).map(r => `<tr>
            <td>${escapeHtml(r.name)}</td>
            <td>${escapeHtml(FirmStaff.answerText(out.kind, r))}</td>
        </tr>`).join('');
        return `
            <p id="firm-run-counts" style="font-size:12px; margin-bottom:6px;"><strong>${escapeHtml(FirmStaff.countsText(out.kind, out))}</strong>
            ${out.counts.skipped ? ' Running it again is safe: a company already done says so.' : ''}</p>
            <div class="table-container" style="max-height:calc(40vh / var(--ui-scale, 1)); overflow:auto;"><table>
            <thead><tr><th scope="col">Company</th><th scope="col">Result</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="2">The firm has no companies yet.</td></tr>'}</tbody></table></div>`;
    },

    // Ask how far a run is until it has finished, drawing it in the run's
    // box while the box is on the page. ``then(out)`` once at the end.
    async watchRun(run, then) {
        for (;;) {
            let out;
            try {
                out = await API.get(`/auth/firm/runs/${encodeURIComponent(run)}`);
            } catch (err) {
                const gone = $('#firm-run-box');
                if (gone) gone.textContent = err.message;
                return;
            }
            const box = $('#firm-run-box');
            if (!box && !then) return;  // the dialog was closed: the run goes on by itself
            if (box) box.innerHTML = FirmStaff.runHtml(out);
            if (out.state === 'finished') {
                if (then) then(out);
                return;
            }
            await new Promise(resolve => setTimeout(resolve, 700));
        }
    },

    async startRun(username, body) {
        try {
            return (await API.post(`/auth/firm/staff/${encodeURIComponent(username)}/companies`, body)).run;
        } catch (err) { toast(err.message, 'error'); return null; }
    },

    // The companies one person is in, and their role in each.
    async showCompanies(username) {
        FirmStaff._person = { username, results: [] };
        openModal('Companies of ' + username, `
            <p style="font-size:12px; color:var(--text-muted); margin-bottom:8px;">The companies of the firm, and whether ${escapeHtml(username)} is in each. A role here is their role in that company alone.</p>
            <div id="firm-person-companies" role="status" aria-live="polite"><p style="font-size:12px;">Looking…</p></div>
            <div class="form-grid" style="align-items:end; margin-top:10px;">
                <div class="form-group"><label for="firm-every-role">Role for every company</label>
                    <select id="firm-every-role" data-no-search>
                        <option value="">The role they have in the firm</option>
                        ${FirmStaff.ROLES.map(r => `<option value="${r[0]}">${r[1]}</option>`).join('')}
                    </select></div>
                <div class="form-group"><button type="button" class="btn btn-secondary" onclick="FirmStaff.everyCompany('add')">Add to Every Company</button></div>
                <div class="form-group"><button type="button" class="btn btn-secondary" onclick="FirmStaff.everyCompany('remove')">Take Out of Every Company</button></div>
            </div>
            <div id="firm-run-box" role="status" aria-live="polite" style="margin-top:8px;"></div>
            <div class="form-actions">
                <button type="button" class="btn btn-primary" onclick="closeModal()">Close</button>
            </div>`, { wide: true });
        FirmStaff.lookAgain();
    },

    async lookAgain() {
        const person = FirmStaff._person;
        if (!person) return;
        const run = await FirmStaff.startRun(person.username, { action: 'look' });
        if (!run) return;
        for (;;) {
            let out;
            try {
                out = await API.get(`/auth/firm/runs/${encodeURIComponent(run)}`);
            } catch (err) { return; }
            const box = $('#firm-person-companies');
            if (!box || FirmStaff._person !== person) return;
            if (out.state === 'finished') {
                person.results = out.results;
                FirmStaff.drawCompanies();
                return;
            }
            box.innerHTML = `<p style="font-size:12px;">Looking: ${out.done} of ${out.total} companies…</p>`;
            await new Promise(resolve => setTimeout(resolve, 700));
        }
    },

    drawCompanies() {
        const person = FirmStaff._person;
        const box = $('#firm-person-companies');
        if (!person || !box) return;
        const name = escapeHtml(person.username);
        const rows = person.results.map((r, i) => {
            let state;
            let action = '';
            if (r.outcome === 'skipped') {
                state = escapeHtml(r.note || 'Skipped.');
            } else if (r.here === 'in') {
                state = `In, as <select data-no-search aria-label="Role of ${name} in ${escapeHtml(r.name)}" onchange="FirmStaff.changeOne(${i}, {role: this.value})">
                    ${FirmStaff.ROLES.map(x => `<option value="${x[0]}" ${r.role === x[0] ? 'selected' : ''}>${x[1]}</option>`).join('')}</select>`;
                action = `<button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.changeOne(${i}, {is_active: false})">Take Out</button>`;
            } else if (r.here === 'off') {
                state = 'Taken out of this company';
                action = `<button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.changeOne(${i}, {is_active: true})">Put Back In</button>`;
            } else if (r.here === 'local') {
                state = "One of the company's own users has this username";
            } else {
                state = 'Not in this company';
                action = `<button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.changeOne(${i}, {is_active: true})">Put In</button>`;
            }
            return `<tr><td>${escapeHtml(r.name)}</td><td>${state}</td><td class="actions">${action}</td></tr>`;
        }).join('');
        box.innerHTML = `
            <div class="table-container" style="max-height:calc(40vh / var(--ui-scale, 1)); overflow:auto;"><table>
            <thead><tr><th scope="col">Company</th><th scope="col">${name} there</th><th scope="col" class="actions">Actions</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="3">The firm has no companies yet.</td></tr>'}</tbody></table></div>`;
    },

    async changeOne(index, patch) {
        const person = FirmStaff._person;
        const was = person && person.results[index];
        if (!was) return;
        try {
            const r = await API.put(`/auth/firm/staff/${encodeURIComponent(person.username)}/companies/${encodeURIComponent(was.file)}`, patch);
            if (r.outcome === 'skipped') toast(r.note || 'Nothing was changed there.', 'error');
            else person.results[index] = Object.assign({}, was, r);
        } catch (err) { toast(err.message, 'error'); }
        FirmStaff.drawCompanies();
    },

    async everyCompany(action) {
        const person = FirmStaff._person;
        if (!person) return;
        const name = person.username;
        const sure = await askConfirm(action === 'add'
            ? `Add ${name} to every company the firm has? A company they are already in keeps the role it gave them.`
            : `Take ${name} out of every company the firm has? Anything they have open there stops at their next click. Their firm sign-in stays on; they are still in the firm.`,
            { danger: action === 'remove' });
        if (!sure) return;
        const body = { action };
        const role = $('#firm-every-role');
        if (action === 'add' && role && role.value) body.role = role.value;
        const run = await FirmStaff.startRun(name, body);
        if (!run) return;
        FirmStaff.watchRun(run, () => { FirmStaff.lookAgain(); FirmStaff.refreshUsers(); });
    },

    async copy(which) {
        const shown = FirmStaff._shown || {};
        const labels = { address: 'Address', username: 'Username', password: 'One-time password', link: 'Address' };
        await copyToClipboard(shown[which] || '', labels[which] || 'Text', $(`#firm-shown-${which}`));
    },

    async showLog() {
        let lines;
        try {
            lines = (await API.get('/auth/firm/activity')).lines;
        } catch (err) { toast(err.message, 'error'); return; }
        const rows = lines.map(l => `<tr>
            <td>${escapeHtml(formatDateTime(l.at))}</td>
            <td>${escapeHtml(l.actor || '')}</td>
            <td>${escapeHtml(l.action || '')}</td>
            <td>${escapeHtml(l.subject || '')}</td>
            <td>${escapeHtml(Object.entries(l.details || {}).map(([k, v]) => k + ': ' + v).join(', '))}</td>
        </tr>`).join('');
        openModal('Firm activity', `
            <p style="font-size:12px; color:var(--text-muted); margin-bottom:8px;">Changes to the firm's people, newest first. They belong to no one company, so they are kept in the firm's own log (firm-audit.log, beside the firm profile in the data folder). A change to a person's role inside a company is in that company's audit log.</p>
            <div class="table-container" style="max-height:calc(50vh / var(--ui-scale, 1)); overflow:auto;"><table>
            <thead><tr><th scope="col">When</th><th scope="col">By</th><th scope="col">What</th><th scope="col">Who</th><th scope="col">Details</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="5">Nothing yet.</td></tr>'}</tbody></table></div>
            <div class="form-actions">
                <button type="button" class="btn btn-primary" onclick="closeModal()">Close</button>
            </div>`, { wide: true });
    },

    // ---- in Users: this company and the firm ---------------------------

    async loadCompanyBox() {
        const box = $('#firm-company-box');
        if (!box) return;
        const firm = FirmStaff._firm || {};
        let others = [];
        try { others = await API.get('/users/firm-staff'); } catch (e) { others = []; }
        let link = null;
        if (firm.admin === true) {
            try { link = await API.get('/auth/firm/company-link'); } catch (e) { link = null; }
        }
        const addRow = others.length ? `
            <div class="form-grid" style="align-items:end; margin-top:8px;">
                <div class="form-group"><label for="firm-here-person">Firm staff not in this company</label>
                    <select id="firm-here-person" data-no-search>
                        ${others.map(p => `<option value="${escapeHtml(p.username)}" data-role="${escapeHtml(p.role)}">${escapeHtml(p.display_name || p.username)} (${escapeHtml(p.username)})</option>`).join('')}
                    </select></div>
                <div class="form-group"><label for="firm-here-role">Role in this company</label>
                    <select id="firm-here-role" data-no-search>
                        ${FirmStaff.ROLES.map(r => `<option value="${r[0]}" ${others[0].role === r[0] ? 'selected' : ''}>${r[1]}</option>`).join('')}
                    </select></div>
                <div class="form-group"><button type="button" class="btn btn-secondary" onclick="FirmStaff.addHere()">Add to This Company</button></div>
            </div>` : '';
        const address = link && link.path ? location.origin + link.path : '';
        FirmStaff._shown = Object.assign(FirmStaff._shown || {}, { link: address });
        const linkRow = firm.admin === true && link ? `
            <div style="margin-top:10px;">
                <strong style="font-size:12px;">This company's own sign-in address</strong>
                <p style="font-size:12px; color:var(--text-muted); margin:2px 0 6px;">A user added below with a password of their own (a client's read-only sign-in, say) signs in at this address. The firm's sign-in screen lists no companies, so there is no other way in for them.</p>
                ${address ? `<div style="display:grid; grid-template-columns:max-content minmax(0,1fr) max-content; gap:6px 10px; align-items:center; margin-bottom:6px;">
                    ${copyLineHtml('firm-shown-link', 'Address', address, "FirmStaff.copy('link')")}</div>` : ''}
                <button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.makeLink(${address ? 'true' : 'false'})">${address ? 'Make a New Address' : 'Make the Address'}</button>
                ${address ? '<button type="button" class="btn btn-sm btn-secondary" onclick="FirmStaff.removeLink()">Remove the Address</button>' : ''}
            </div>` : '';
        box.innerHTML = `
            <div role="note" style="font-size:12px; padding:8px 10px; border:1px solid var(--gray-300); border-radius:4px;">
                <div id="firm-company-note">This company belongs to <strong>${escapeHtml(firm.name || 'the firm')}</strong>. Firm staff sign in with the firm's sign-in and have no password here; the role above is their role in this company, and Deactivate takes them out of this company only.</div>
                ${addRow}
                ${linkRow}
                <div id="firm-leaving-note" style="margin-top:10px;"><strong>Before these books leave the firm</strong> (handed to the client, or moved to another computer): add a user below with the Admin role and a password of their own. Firm staff cannot sign in to the company file anywhere but on this install, so without a local administrator nobody could open it there.</div>
            </div>`;
        box.hidden = false;
        const person = $('#firm-here-person');
        if (person) {
            person.addEventListener('change', () => {
                const role = person.selectedOptions[0] && person.selectedOptions[0].dataset.role;
                if (role) $('#firm-here-role').value = role;
            });
        }
    },

    async addHere() {
        try {
            await API.post('/users/firm', {
                username: $('#firm-here-person').value,
                role: $('#firm-here-role').value,
            });
            toast('Added to this company');
        } catch (err) { toast(err.message, 'error'); }
        SettingsPage.loadUsers();
    },

    async makeLink(replacing) {
        if (replacing && !(await askConfirm("Make a new sign-in address for this company? The address it has now stops working, so this company's own users need the new one."))) return;
        try {
            await API.post('/auth/firm/company-link', {});
        } catch (err) { toast(err.message, 'error'); }
        FirmStaff.loadCompanyBox();
    },

    async removeLink() {
        if (!(await askConfirm("Remove this company's sign-in address? Its own users cannot sign in on this install until a new one is made.", { danger: true }))) return;
        try {
            await API.del('/auth/firm/company-link');
        } catch (err) { toast(err.message, 'error'); }
        FirmStaff.loadCompanyBox();
    },
};
