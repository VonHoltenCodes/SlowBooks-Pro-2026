/**
 * Contacts (#1231): the people at a customer or a vendor. The buyer, the
 * accounts payable desk, the owner; any number each, beside the customer's
 * or vendor's own email and phone, which stay as they are.
 *
 * One panel for both pages. `kind` is 'customers' or 'vendors', the API's
 * own word for each. A contact says which documents it Receives: on a
 * customer's contact these decide who an emailed document is copied to,
 * and a vendor's contact keeps the same flags.
 */
const ContactsPanel = {
    RECEIVES: ['receives_invoices', 'receives_statements', 'receives_reminders'],

    // What each box is called, in the company's own words (a nonprofit's
    // invoices are not called invoices).
    receivesLabel(flag) {
        return {
            receives_invoices: Terms.text('Invoices and estimates'),
            receives_statements: Terms.text('Statements'),
            receives_reminders: Terms.text('Reminders and collection letters'),
        }[flag];
    },

    // The pages by their own names, never through window: a page declared
    // with a top-level const is no property of window (vendors.js sets none).
    _page(kind) {
        return kind === 'vendors' ? VendorsPage : CustomersPage;
    },

    // What a list's search box matches of a row's contacts: each one's
    // name, title and email.
    searchText(contacts) {
        return (contacts || []).map(p => `${p.display_name || ''} ${p.title || ''} ${p.email || ''}`).join(' ');
    },

    _receives(p) {
        return ContactsPanel.RECEIVES.filter(flag => p[flag]).map(flag => ContactsPanel.receivesLabel(flag));
    },

    // The section on the customer's or vendor's page.
    sectionHtml(kind, ownerId, contacts) {
        const list = contacts || [];
        const heading = `<h4 id="contacts-heading-${ownerId}" style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0;display:flex;justify-content:space-between;align-items:center">
                <span>Contacts (${list.length})</span>
                <button type="button" class="btn btn-sm btn-secondary" data-write style="text-transform:none" onclick="ContactsPanel.showForm('${kind}', ${ownerId})">+ Add contact</button>
            </h4>`;
        if (list.length === 0) {
            return `<div style="margin-bottom:14px" id="contacts-${ownerId}">${heading}
                <p style="color:var(--text-muted);font-size:13px;margin:0">No contacts yet. Add the people you deal with here, and choose who receives invoices, statements and reminders.</p>
            </div>`;
        }
        const rows = list.map(p => {
            const inactive = p.is_active === false;
            const receives = ContactsPanel._receives(p);
            const name = escapeHtml(p.display_name || '');
            return `<tr${inactive ? ' class="row--dim"' : ''}>
                <td><strong>${name}</strong>${p.is_primary ? ' <span class="badge badge-draft">primary</span>' : ''}${inactive ? ' <span class="badge badge-draft">inactive</span>' : ''}</td>
                <td>${p.display_name === p.title ? '' : escapeHtml(p.title || '')}</td>
                <td>${escapeHtml(p.email || '')}</td>
                <td>${escapeHtml([p.phone, p.mobile].filter(Boolean).join(' · '))}</td>
                <td>${inactive ? '' : escapeHtml(receives.join(', '))}</td>
                <td class="actions">
                    <button type="button" class="btn btn-sm btn-secondary" aria-label="Edit contact ${name}" onclick="ContactsPanel.showForm('${kind}', ${ownerId}, ${p.id})">Edit</button>
                    <button type="button" class="btn btn-sm btn-secondary" data-write aria-label="${inactive ? 'Make active' : 'Make inactive'}: contact ${name}" onclick="ContactsPanel.setActive('${kind}', ${ownerId}, ${p.id}, ${inactive})">${inactive ? 'Make active' : 'Make inactive'}</button>
                </td>
            </tr>`;
        }).join('');
        return `<div style="margin-bottom:14px" id="contacts-${ownerId}">${heading}
            <table class="data-table" style="font-size:12px" aria-labelledby="contacts-heading-${ownerId}">
                <thead><tr><th scope="col">Name</th><th scope="col">Title</th><th scope="col">Email</th><th scope="col">Phone</th><th scope="col">Receives</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody>
            </table>
        </div>`;
    },

    // Back to the customer's or vendor's page, where the list is.
    _back(kind, ownerId) {
        const page = ContactsPanel._page(kind);
        if (page) page.showDetails(ownerId);
    },

    async showForm(kind, ownerId, contactId = null) {
        let p = { first_name: '', last_name: '', title: '', email: '', phone: '', mobile: '', notes: '',
            is_primary: false, is_active: true,
            receives_invoices: false, receives_statements: false, receives_reminders: false };
        if (contactId) {
            try {
                const all = await API.get(`/${kind}/${ownerId}/contacts`);
                p = all.find(c => c.id === contactId) || p;
            } catch (err) { toast(err.message, 'error'); return; }
        }
        const text = (name, label, value, extra = '') => `<div class="form-group"><label for="contact-${name}">${label}</label>
                        <input id="contact-${name}" name="${name}" ${extra} value="${escapeHtml(value || '')}"></div>`;
        const box = (name, label, on) => `<label style="font-weight:normal;display:block"><input type="checkbox" name="${name}" ${on ? 'checked' : ''}> ${label}</label>`;
        const receivesNote = kind === 'customers'
            ? 'A copy (CC) goes to this contact each time one is emailed. The customer\'s own email stays the address it is sent to; when the customer has none, the first contact that receives the document is.'
            : 'Which documents this contact receives. One that receives invoices and estimates is copied when a purchase order is emailed to the vendor.';
        const receivesHtml = `
                <fieldset style="margin-top:12px;border:1px solid var(--border);border-radius:4px;padding:8px 12px">
                    <legend style="font-size:13px;font-weight:600">Receives</legend>
                    ${ContactsPanel.RECEIVES.map(flag => box(flag, escapeHtml(ContactsPanel.receivesLabel(flag)), p[flag])).join('')}
                    <div class="form-hint" id="contact-receives-note">${escapeHtml(receivesNote)}</div>
                </fieldset>`;
        openModal(contactId ? 'Edit Contact' : 'New Contact', `
            <form id="contact-form" onsubmit="ContactsPanel.save(event, '${kind}', ${ownerId}, ${contactId})">
                <div class="form-grid">
                    ${text('first_name', 'First name', p.first_name, 'maxlength="100"')}
                    ${text('last_name', 'Last name', p.last_name, 'maxlength="100"')}
                    ${text('title', 'Title or role', p.title, 'maxlength="100" placeholder="Accounts Payable"')}
                    ${text('email', 'Email', p.email, 'type="email" maxlength="200"')}
                    ${text('phone', 'Phone', p.phone, 'maxlength="50"')}
                    ${text('mobile', 'Mobile', p.mobile, 'maxlength="50"')}
                    <div class="form-group full-width"><label for="contact-notes">Notes</label>
                        <textarea id="contact-notes" name="notes">${escapeHtml(p.notes || '')}</textarea></div>
                    <div class="form-group full-width">
                        ${box('is_primary', 'Primary contact: listed first, and the only one marked so', p.is_primary)}
                        ${contactId ? box('is_active', 'Active (an inactive contact is kept, and nothing is emailed to it)', p.is_active !== false) : ''}
                    </div>
                </div>
                ${receivesHtml}
                <div class="form-actions">
                    <!-- back to the page: a read-only sign-in, shown the form locked, keeps it -->
                    <button type="button" class="btn btn-secondary" data-readonly-ok onclick="ContactsPanel._back('${kind}', ${ownerId})">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Contact</button>
                </div>
            </form>`);
    },

    async save(e, kind, ownerId, contactId) {
        e.preventDefault();
        const form = e.target;
        const data = {};
        for (const name of ['first_name', 'last_name', 'title', 'email', 'phone', 'mobile', 'notes']) {
            data[name] = form[name].value.trim() || null;
        }
        // always every box: an unchecked one is left out of a form's data
        data.is_primary = form.is_primary.checked;
        if (form.is_active) data.is_active = form.is_active.checked;
        for (const flag of ContactsPanel.RECEIVES) data[flag] = form[flag].checked;
        try {
            if (contactId) {
                await API.put(`/${kind}/${ownerId}/contacts/${contactId}`, data);
                toast('Contact updated');
            } else {
                await API.post(`/${kind}/${ownerId}/contacts`, data);
                toast('Contact added');
            }
            ContactsPanel._back(kind, ownerId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async setActive(kind, ownerId, contactId, active) {
        try {
            // Making a contact inactive is the API's DELETE: the contact is
            // kept, and nothing is emailed to it.
            if (active) await API.put(`/${kind}/${ownerId}/contacts/${contactId}`, { is_active: true });
            else await API.del(`/${kind}/${ownerId}/contacts/${contactId}`);
            toast(active ? 'Contact made active' : 'Contact made inactive');
            ContactsPanel._back(kind, ownerId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The To and CC a send window starts with (the customer's or vendor's
    // own email, the contacts that receive this kind of document copied);
    // the person sending can change either. Nothing on file, or the read
    // failing, leaves both for the person to type.
    async sendTo(ownerId, documentKind, kind = 'customers') {
        try {
            const out = await API.get(`/${kind}/${ownerId}/send-to?document=${documentKind}`);
            return { to: out.to || '', cc: (out.cc || []).join(', ') };
        } catch (e) { return { to: '', cc: '' }; }
    },

    // ---- Attn (#1231) ----------------------------------------------------
    // The one contact an invoice, sales receipt, estimate, credit memo or
    // purchase order is addressed to, picked on its form from the
    // customer's (or vendor's) contacts in `owners`, the list the form
    // already read. The pick is saved with the contact's name as it was, so
    // the document's own pick is listed under that name, inactive or not;
    // other inactive contacts are left out, as the server refuses them. A
    // name saved on the document whose contact row is gone stays listed as
    // "kept", and a save leaves it as it is.
    contactOptions(owners, ownerId, selectedId = '', savedName = '') {
        const owner = (owners || []).find(x => String(x.id) === String(ownerId));
        const contacts = (owner && owner.contacts) || [];
        let found = false;
        const opts = contacts.map(p => {
            const picked = !!selectedId && String(selectedId) === String(p.id);
            if (p.is_active === false && !picked) return '';
            found = found || picked;
            const name = picked && savedName ? savedName : (p.display_name || p.title || '');
            return `<option value="${Number(p.id)}" ${picked ? 'selected' : ''}>${escapeHtml(name)}${p.is_active === false ? ' (inactive)' : ''}</option>`;
        }).join('');
        const kept = !found && savedName ? `<option value="kept" selected>${escapeHtml(savedName)}</option>` : '';
        return `<option value="">None</option>${opts}${kept}`;
    },

    // What a save sends: the contact picked, null for None, and nothing for
    // a kept name (the document keeps it).
    contactPayload(form) {
        const select = form && form.contact_id;
        if (!select || select.value === 'kept') return {};
        return { contact_id: select.value ? parseInt(select.value) : null };
    },
};

window.ContactsPanel = ContactsPanel;
