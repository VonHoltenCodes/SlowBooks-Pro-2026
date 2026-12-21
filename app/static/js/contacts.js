/**
 * Contacts (#1231): the people at a customer or a vendor. The buyer, the
 * accounts payable desk, the owner; any number each, beside the customer's
 * or vendor's own email and phone, which stay as they are.
 *
 * One panel for both pages. `kind` is 'customers' or 'vendors', the API's
 * own word for each. A contact also says which emailed documents it is
 * copied on: a customer's, invoices, statements and reminders; a vendor's,
 * purchase orders.
 */
const ContactsPanel = {
    RECEIVES: ['receives_invoices', 'receives_statements', 'receives_reminders'],
    VENDOR_RECEIVES: ['receives_purchase_orders'],

    // the Receives boxes of a customer's contact, or of a vendor's
    _flags(kind) {
        return kind === 'vendors' ? ContactsPanel.VENDOR_RECEIVES : ContactsPanel.RECEIVES;
    },

    // What each box is called, in the company's own words (a nonprofit's
    // invoices are not called invoices).
    receivesLabel(flag) {
        return {
            receives_invoices: Terms.text('Invoices and estimates'),
            receives_statements: Terms.text('Statements'),
            receives_reminders: Terms.text('Reminders and collection letters'),
            receives_purchase_orders: Terms.text('Purchase orders'),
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
        return ContactsPanel.RECEIVES.concat(ContactsPanel.VENDOR_RECEIVES)
            .filter(flag => p[flag]).map(flag => ContactsPanel.receivesLabel(flag));
    },

    // The section on the customer's or vendor's page.
    sectionHtml(kind, ownerId, contacts) {
        const list = contacts || [];
        const customer = kind === 'customers';
        const heading = `<h4 id="contacts-heading-${ownerId}" style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0;display:flex;justify-content:space-between;align-items:center">
                <span>Contacts (${list.length})</span>
                <button type="button" class="btn btn-sm btn-secondary" data-write style="text-transform:none" onclick="ContactsPanel.showForm('${kind}', ${ownerId})">+ Add contact</button>
            </h4>`;
        if (list.length === 0) {
            return `<div style="margin-bottom:14px" id="contacts-${ownerId}">${heading}
                <p style="color:var(--text-muted);font-size:13px;margin:0">No contacts yet. Add the people you deal with here${customer ? ', and choose who is copied on invoices, statements and reminders' : ', and choose who is copied on purchase orders'}.</p>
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
                <thead><tr><th scope="col">Name</th><th scope="col">Title</th><th scope="col">Email</th><th scope="col">Phone</th><th scope="col">Receives</th><th scope="col">Actions</th></tr></thead>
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
            is_primary: false, is_active: true };
        if (contactId) {
            try {
                const all = await API.get(`/${kind}/${ownerId}/contacts`);
                p = all.find(c => c.id === contactId) || p;
            } catch (err) { toast(err.message, 'error'); return; }
        }
        const customer = kind === 'customers';
        const text = (name, label, value, extra = '') => `<div class="form-group"><label for="contact-${name}">${label}</label>
                        <input id="contact-${name}" name="${name}" ${extra} value="${escapeHtml(value || '')}"></div>`;
        const box = (name, label, on) => `<label style="font-weight:normal;display:block"><input type="checkbox" name="${name}" ${on ? 'checked' : ''}> ${label}</label>`;
        // the same boxes and the same rule for a vendor's contact, whose
        // vendor is sent purchase orders
        const owner = customer ? 'customer' : 'vendor';
        const receivesHtml = `
                <fieldset style="margin-top:12px;border:1px solid var(--border);border-radius:4px;padding:8px 12px">
                    <legend style="font-size:13px;font-weight:600">Receives</legend>
                    ${ContactsPanel._flags(kind).map(flag => box(flag, escapeHtml(ContactsPanel.receivesLabel(flag)), p[flag])).join('')}
                    <div class="form-hint" id="contact-receives-note">A copy (CC) goes to this contact each time one is emailed. The ${owner}'s own email stays the address it is sent to; when the ${owner} has none, the first contact that receives the document is.</div>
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
        for (const flag of ContactsPanel._flags(kind)) data[flag] = form[flag].checked;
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
    // ---- Attention (#1231) ------------------------------------------------
    // The one contact a document is addressed to: an invoice's, sales
    // receipt's, estimate's or credit memo's customer contact, a purchase
    // order's vendor contact. Saved with its name as it was, printed as
    // "Attn: <name>" at the top of the address block. It chooses no
    // recipient: the Receives boxes do.

    // The form's Attention box, filled by watchAttn once the form is up.
    // `ownerId` is the customer (or vendor) the saved pick belongs to.
    attnGroupHtml(idPrefix, doc, ownerId = '') {
        return `<div class="form-group"><label for="${idPrefix}-attn">Attention ${hint('Optional. The contact this is addressed to. It prints as an Attn: line at the top of the address.', 'Attention')}</label>
                        <select id="${idPrefix}-attn" name="attn_contact_id" data-attn-owner="${Number(ownerId) || ''}" data-attn-id="${Number(doc.attn_contact_id) || ''}" data-attn-name="${escapeHtml(doc.attn_name || '')}"><option value="">None</option></select></div>`;
    },

    // Whose contacts the box lists: the owner picked in the form, or the
    // one a blank pick stands for (a sales receipt's walk-in customer).
    _attnOwner(ownerSelect) {
        const v = ownerSelect.value || ownerSelect.dataset.blankCustomer || '';
        return v && v !== '__new__' ? v : '';
    },

    // Fill the box with the owner's active contacts, and again whenever the
    // owner changes (also when it was changed by the form itself, as a
    // quick-added customer is: checked again as the box is opened). The
    // contact saved on the document stays listed under the name saved,
    // inactive or gone, while the document keeps its owner.
    async watchAttn(form, ownerName, kind) {
        const select = form && form.querySelector('[name="attn_contact_id"]');
        const owner = form && form.querySelector(`[name="${ownerName}"]`);
        if (!select || !owner) return;
        const fill = async () => {
            const ownerId = ContactsPanel._attnOwner(owner);
            if (select.dataset.filledFor === ownerId) return;
            select.dataset.filledFor = ownerId;
            const keep = ownerId !== '' && ownerId === select.dataset.attnOwner;
            const savedId = keep ? select.dataset.attnId : '';
            const savedName = keep ? select.dataset.attnName : '';
            let list = [];
            if (ownerId) {
                try { list = await API.get(`/${kind}/${ownerId}/contacts`); } catch (e) { list = []; }
            }
            if (ContactsPanel._attnOwner(owner) !== ownerId) return;  // changed while reading
            const opts = ['<option value="">None</option>'];
            let found = false;
            for (const p of list) {
                const saved = savedId !== '' && String(p.id) === String(savedId);
                if (p.is_active === false && !saved) continue;
                found = found || saved;
                const name = saved && savedName ? savedName : (p.display_name || p.email || '');
                opts.push(`<option value="${Number(p.id)}"${saved ? ' selected' : ''}>${escapeHtml(name)}</option>`);
            }
            // a name saved on the document whose contact row is gone
            if (savedName && !found) opts.push(`<option value="kept" selected>${escapeHtml(savedName)}</option>`);
            select.innerHTML = opts.join('');
        };
        select._attnFill = fill;
        owner.addEventListener('change', fill);
        select.addEventListener('focus', fill);
        await fill();
    },

    // A form filled in from a saved document after it was drawn (a credit
    // memo's Edit): its pick, for that owner.
    async setAttn(form, ownerId, doc) {
        const select = form && form.querySelector('[name="attn_contact_id"]');
        if (!select) return;
        select.dataset.attnOwner = String(Number(ownerId) || '');
        select.dataset.attnId = String(Number(doc.attn_contact_id) || '');
        select.dataset.attnName = doc.attn_name || '';
        delete select.dataset.filledFor;
        if (select._attnFill) await select._attnFill();
    },

    // What a save sends: the contact picked, null for None, and nothing for
    // a saved name whose contact is gone (the document keeps it).
    attnPayload(form) {
        const select = form && form.querySelector('[name="attn_contact_id"]');
        if (!select || select.value === 'kept') return {};
        return { attn_contact_id: select.value ? Number(select.value) : null };
    },

    // The line a document's View shows when a contact was picked.
    attnViewHtml(doc) {
        return doc && doc.attn_name ? `<strong>Attention:</strong> ${escapeHtml(doc.attn_name)}<br>` : '';
    },
};

window.ContactsPanel = ContactsPanel;
