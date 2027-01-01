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

    async load() {
        const section = $('#settings-firm-staff');
        if (!section) return;
        try {
            const data = await API.get('/auth/firm/staff');
            const rows = data.people.map(p => {
                const name = escapeHtml(p.username);
                const notes = [];
                if (p.must_change_password) notes.push('one-time password, not yet replaced');
                if (p.locked) notes.push('locked after ten wrong passwords until ' + escapeHtml(formatDateTime(p.locked_until)));
                if (!p.is_active) notes.push('sign-in off');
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
                    </td>
                </tr>`;
            }).join('');
            $('#firm-staff-list').innerHTML = `
                <p style="font-size:12px; color:var(--text-muted); margin:0 0 8px;">${escapeHtml(data.firm)}</p>
                <div class="table-container"><table>
                <thead><tr><th scope="col">Username</th><th scope="col">Name</th><th scope="col">Role in the firm</th><th scope="col">Last sign-in</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody></table></div>`;
            SettingsPage._showSection(section, true);
        } catch (e) { /* not a firm administrator: the section stays hidden */ }
    },

    async add() {
        const username = $('#firm-new-username').value.trim();
        const role = $('#firm-new-role').value;
        const here = $('#firm-new-here').checked;
        let made;
        try {
            made = await API.post('/auth/firm/staff', {
                username,
                display_name: $('#firm-new-display').value.trim(),
                role,
            });
        } catch (err) { toast(err.message, 'error'); return; }
        $('#firm-new-username').value = '';
        $('#firm-new-display').value = '';
        let note = '';
        if (here) {
            try {
                await API.post('/users/firm', { username: made.username, role });
            } catch (err) {
                note = 'They were added to the firm, but not to this company: ' + err.message;
            }
        }
        FirmStaff.showOneTime('Send this to ' + (made.display_name || made.username), made, note ||
            (here ? 'They are in this company now, and in every company made from now on. ' : 'They are in every company made from now on. ') +
            'An administrator of any other company adds them there, under Users.');
        SettingsPage.loadUsers();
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
            FirmStaff.showOneTime('New password for ' + username, made, '');
            FirmStaff.load();
        } catch (err) { toast(err.message, 'error'); }
    },

    // A one-time password, shown once: each line copies on its own.
    showOneTime(title, made, note) {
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
            <div class="form-actions">
                <button type="button" class="btn btn-primary" onclick="closeModal()">Done</button>
            </div>`);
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
