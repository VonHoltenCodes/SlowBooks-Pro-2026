/**
 * Vendor Center — a near-mirror of the Customer Center; the two views
 * share their layout on purpose.
 */
const VendorsPage = {
    async render() {
        const vendors = await API.get(`/vendors${ActiveLists.query('vendors')}`);
        ActiveLists.remember('vendors', vendors);
        let html = `
            <div class="page-header">
                <h2>Vendors</h2>
                <button class="btn btn-primary" onclick="VendorsPage.showForm()">+ New Vendor</button>
            </div>
            <div class="toolbar" style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                ${ActiveLists.pickerHtml('vendors')}
                <input type="search" id="vendors-filter" aria-label="Search vendors" placeholder="Search by name, company, phone or email"
                    style="min-width:260px;" oninput="VendorsPage.filterRows(this.value)">
                <span id="vendors-filter-note" role="status" style="font-size:11px; color:var(--gray-500);"></span>
            </div>`;

        if (vendors.length === 0 && ActiveLists.emptyText('vendors')) {
            html += `<div class="empty-state"><p>${ActiveLists.emptyText('vendors')}</p></div>`;
        } else if (vendors.length === 0) {
            html += `<div class="empty-state">
                <p>No vendors yet.</p>
                <button class="btn btn-primary" onclick="VendorsPage.showForm()" style="margin-top:10px;">+ Create your first vendor</button>
            </div>`;
        } else {
            // a contractor's list shows which vendors are subs and when each
            // certificate of insurance runs out
            const subs = Terms.isConstruction();
            VendorsPage._q = '';
            html += listViewHtml({
                id: 'vend-list',
                columns: ['Name', 'Company', 'Phone', 'Email',
                    ...(subs ? ['Sub', 'COI expires'] : []),
                    { label: 'Balance', cls: 'amount' }, 'Actions'],
                items: vendors,
                // the search box keeps the rows it matches, across every page
                match: v => !VendorsPage._q || VendorsPage._haystack(v).includes(VendorsPage._q),
                row: v => {
                    const inactive = v.is_active === false;
                    // a row opens the vendor's page, as a customer's does (#223);
                    // the buttons on it keep to themselves
                    return `<tr class="clickable vendor-row${inactive ? ' row--dim' : ''}" data-id="${Number(v.id)}" data-vendor-row="${escapeHtml(VendorsPage._haystack(v))}" onclick="VendorsPage.showDetails(${v.id})">
                    <td><strong>${escapeHtml(v.name)}</strong>${inactive ? ' <span class="badge badge-draft">inactive</span>' : ''}</td>
                    <td>${escapeHtml(v.company) || ''}</td>
                    <td>${escapeHtml(v.phone) || ''}</td>
                    <td>${escapeHtml(v.email) || ''}</td>
                    ${subs ? `<td>${v.vendor_type === 'sub' ? '<span class="badge badge-sent">Sub</span>' : ''}</td><td>${VendorsPage.coiCell(v)}</td>` : ''}
                    <td class="amount">${formatCurrency(v.balance)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="event.stopPropagation(); VendorsPage.showForm(${v.id})">Edit</button>
                        ${ActiveLists.buttonHtml('vendors', v)}
                    </td>
                </tr>`;
                },
            });
        }
        return html;
    },

    // What the search box looks through for a vendor (#335, #1231).
    _haystack(v) {
        return (`${v.name} ${v.company || ''} ${v.phone || ''} ${v.email || ''}` + ' ' + ContactsPanel.searchText(v.contacts)).toLowerCase();
    },

    // A sub's COI expiry for the list: red once past (or with no date),
    // amber within 30 days, else plain. Blank for a vendor that is not a sub.
    coiCell(v) {
        if (v.vendor_type !== 'sub') return '';
        if (!v.coi_expires) return '<span style="color:var(--text-danger)" title="No certificate of insurance date on file">None on file</span>';
        const days = Math.floor((new Date(v.coi_expires + 'T00:00:00') - new Date(new Date().toDateString())) / 86400000);
        const color = days < 0 ? 'var(--text-danger)' : (days <= 30 ? '#b26a00' : 'inherit');
        const note = days < 0 ? ` (expired ${-days} day${days === -1 ? '' : 's'} ago)` : (days <= 30 ? ` (${days} day${days === 1 ? '' : 's'})` : '');
        return `<span style="color:${color}" title="Certificate of insurance expires ${escapeHtml(v.coi_expires)}">${formatDate(v.coi_expires)}${note}</span>`;
    },

    // The search box narrows the list as you type (#335): name, company,
    // phone or email, or the name, title or email of one of the vendor's
    // contacts (#1231); the note says how many of how many show.
    filterRows(text) {
        VendorsPage._q = (text || '').trim().toLowerCase();
        // every page of the list, not only the one in view (#1647)
        ListView.refresh('vend-list');
        const note = document.getElementById('vendors-filter-note');
        const all = (_listSortState['vend-list'] || { items: [] }).items.length;
        if (note) note.textContent = VendorsPage._q ? `${ListView.rows('vend-list').length} of ${all} vendors` : '';
    },

    // -- Vendor details modal (#223) ----------------------------------------
    // Row-click destination, the mirror of CustomersPage.showDetails: what
    // we know about the vendor on one screen — contact, address, terms, the
    // default account, 1099, NOTES (editable inline), what's owed, the last
    // 10 bills, the payment history (#569), and credits not applied yet.
    async showDetails(id) {
        let vendor, bills, credits, accounts, history;
        try {
            [vendor, bills, credits, accounts, history] = await Promise.all([
                API.get(`/vendors/${id}`),
                fetchAllPages(`/bills?vendor_id=${id}`).catch(() => []),
                API.get(`/vendor-credits?vendor_id=${id}`).catch(() => []),
                API.get('/accounts').catch(() => []),
                // every payment to the vendor, year to date (#569): bill
                // payments, direct expenses and bank-feed entries (#491)
                API.get(`/vendors/${id}/payment-history`).catch(() => null),
            ]);
        } catch (err) {
            toast(err.message, 'error');
            return;
        }

        const address = [
            [vendor.address1, vendor.address2].filter(Boolean).join(', '),
            [vendor.city, vendor.state, vendor.zip].filter(Boolean).join(' '),
            vendor.country && vendor.country !== 'US' ? vendor.country : '',
        ].filter(Boolean).join('\n');
        const acct = accounts.find(a => a.id === vendor.default_expense_account_id);
        const acctLabel = acct ? accountWords(acct) : '';

        // -- Bills — last 10, newest first, click-through --
        // a row opens the document at its own address, the page's address
        // kept behind it so Back returns here with focus on the link
        // (NEW-38's rule, the vendor's side; NEW-23 review); the row is
        // passed, so the link noted is the row clicked, not the focused one
        const hop = (href) => `ReportsPage._leaveFrom(this);closeModal({ keepAddress: true });App.navigate('${href}')`;
        const rowLink = (href, key, text) => `<a href="${href}" data-row-key="${key}" style="color:var(--text-link); text-decoration:none;" onclick="event.preventDefault()">${escapeHtml(text)}</a>`;
        const billRows = bills.slice(0, 10).map(b =>
            `<tr style="cursor:pointer" onclick="${hop(`#/bills/${b.id}`)}">
                <td>${rowLink(`#/bills/${b.id}`, `bill:${b.id}`, b.bill_number || `#${b.id}`)}</td>
                <td>${formatDate(b.date)}</td>
                <td>${b.due_date ? formatDate(b.due_date) : ''}</td>
                <td>${statusBadge(b.status)}</td>
                <td class="amount">${formatCurrency(b.total)}</td>
                <td class="amount">${formatCurrency(b.balance_due)}</td>
            </tr>`).join('');
        const open = credits.filter(c => c.status !== 'void' && parseFloat(c.balance_remaining) > 0);
        const creditsHtml = open.length === 0 ? '' : `
            <div style="margin-bottom:14px">
                <h4 style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0">Credits not applied yet (${formatCurrency(open.reduce((t, c) => t + parseFloat(c.balance_remaining), 0))})</h4>
                <ul style="margin:0;padding-left:18px;font-size:13px">${open.map(c => `<li style="margin:2px 0">
                    <a href="javascript:void(0)" onclick="VendorCreditsPage.view(${c.id})">${escapeHtml(c.credit_number)}</a> of ${formatDate(c.date)}: <strong>${formatCurrency(c.balance_remaining)}</strong> left of ${formatCurrency(c.total)}
                </li>`).join('')}</ul>
            </div>`;
        const balance = parseFloat(vendor.balance) || 0;

        const html = `
            <!-- header: name + what's owed + quick actions -->
            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;flex-wrap:wrap;gap:12px">
                <div>
                    <h3 style="margin:0;font-size:18px">${escapeHtml(vendor.name)}</h3>
                    ${vendor.company && vendor.company !== vendor.name ? `<div style="color:var(--text-muted);font-size:13px">${escapeHtml(vendor.company)}</div>` : ''}
                    <div style="margin-top:6px;font-size:12px;color:var(--text-muted)">
                        ${vendor.is_active === false ? '<span style="color:var(--text-danger)">Inactive</span>' : '<span style="color:var(--text-success)">Active</span>'}
                        &nbsp;·&nbsp; Terms: ${escapeHtml(vendor.terms || 'Net 30')}
                        ${vendor.is_1099_vendor ? ` · <strong>1099${vendor.vendor_1099_type ? ' ' + escapeHtml(vendor.vendor_1099_type) : ''}</strong> · W-9 ${vendor.w9_on_file ? 'on file' : '<span style="color:var(--text-danger)">not on file</span>'}` : ''}
                        ${vendor.tax_id ? ` · Tax ID: <code>${escapeHtml(vendor.tax_id)}</code>` : ''}
                        ${vendor.account_number ? ` · Account #: <code>${escapeHtml(vendor.account_number)}</code>` : ''}
                    </div>
                </div>
                <div style="text-align:right">
                    <div style="font-size:11px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.05em">${balance < 0 ? 'Credit' : 'Balance owed'}</div>
                    <div style="font-size:22px;font-weight:700;color:${balance > 0 ? 'var(--text-danger)' : (balance < 0 ? 'var(--text-success)' : 'var(--text-primary)')}">
                        ${formatCurrency(Math.abs(balance))}
                    </div>
                    <div style="margin-top:8px">
                        <button class="btn btn-sm btn-primary" data-write onclick="closeModal({ keepAddress: true });BillsPage._startVendor=${id};BillsPage.showForm()">Enter Bill</button>
                        <button class="btn btn-sm btn-secondary" data-write onclick="closeModal({ keepAddress: true });BillsPage.showPayForm(${id})">Pay Bills</button>
                        <button class="btn btn-sm btn-secondary" onclick="VendorsPage.showForm(${id})">Edit</button>
                        ${Terms.isConstruction() ? `<button class="btn btn-sm btn-secondary" title="The lien waivers this vendor gave you, with the signed paper" onclick="LienPapers.openWaivers({ vendor_id: ${Number(id)} }, 'Lien waivers received', () => VendorsPage.showDetails(${Number(id)}))">Lien waivers</button>` : ''}
                    </div>
                    ${VendorsPage._reportsRow(vendor, acct)}
                </div>
            </div>

            <!-- contact + address + account in 3 columns -->
            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px;margin-bottom:14px">
                <div>
                    <h4 style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0">Contact</h4>
                    <div style="font-size:13px">
                        ${vendor.email ? `<div>📧 ${escapeHtml(vendor.email)}</div>` : ''}
                        ${vendor.phone ? `<div>☎ ${escapeHtml(vendor.phone)}</div>` : ''}
                        ${vendor.fax ? `<div>📠 ${escapeHtml(vendor.fax)}</div>` : ''}
                        ${vendor.website ? `<div>🌐 ${escapeHtml(vendor.website)}</div>` : ''}
                        ${!vendor.email && !vendor.phone && !vendor.fax && !vendor.website ? '<span style="color:var(--text-muted)">No contact info</span>' : ''}
                    </div>
                </div>
                <div>
                    <h4 style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0">Address</h4>
                    <pre style="font-size:13px;font-family:inherit;white-space:pre-wrap;margin:0">${escapeHtml(address || '—')}</pre>
                </div>
                <div>
                    <h4 style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0">Default expense or COGS account</h4>
                    <div style="font-size:13px">${acctLabel ? escapeHtml(acctLabel) : '<span style="color:var(--text-muted)">None — each bill line picks its own</span>'}</div>
                </div>
            </div>

            <!-- notes (inline editable) -->
            <div style="margin-bottom:14px">
                <h4 style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0;display:flex;justify-content:space-between">
                    <span>Notes</span>
                    <span id="vend-note-status-${id}" style="font-size:10px;color:var(--text-muted);text-transform:none;letter-spacing:0;font-weight:normal"></span>
                </h4>
                <textarea id="vend-notes-${id}" rows="3" data-write aria-label="Notes" style="width:100%;font-size:13px;font-family:inherit"
                    placeholder="Internal notes about this vendor — visible to everyone with admin access."
                    onblur="VendorsPage._saveNotes(${id}, this.value)">${escapeHtml(vendor.notes || '')}</textarea>
            </div>

            <!-- the people at the vendor (#1231) -->
            ${ContactsPanel.sectionHtml('vendors', id, vendor.contacts)}

            ${creditsHtml}

            <!-- recent bills -->
            <div style="margin-bottom:14px">
                <h4 style="font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0">Recent bills (${bills.length})</h4>
                ${bills.length === 0 ? '<p style="color:var(--text-muted);font-size:13px;margin:0">No bills yet</p>' :
                    `<table class="data-table" style="font-size:12px">
                        <thead><tr><th scope="col">#</th><th scope="col">Date</th><th scope="col">Due</th><th scope="col">Status</th><th scope="col" class="amount">Total</th><th scope="col" class="amount">Balance</th></tr></thead>
                        <tbody>${billRows}</tbody>
                    </table>`}
            </div>

            <!-- payment history (#569): the three kinds in one list -->
            <div id="vend-history-${id}">${VendorsPage._historyHtml(id, history)}</div>`;

        // The page's own address (#/vendors/3, App.routes): Back from a
        // report opened below returns here, a reload keeps the page.
        openModal(`Vendor — ${vendor.name}`, html + (typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('vendor', vendor.id)));
        App.documentAddress(`#/vendors/${vendor.id}`);  // after the dialog: it marks it as its own
    },

    // Payment history (#569): every bill payment, direct expense and bank
    // or card entry to the vendor in the range, oldest first with a running
    // total, voided rows marked and left out of the totals. The range is
    // year to date until changed; Export CSV carries the same range through
    // the CSV export service. "Paid this year" reads so only while the range
    // is the default, else it names the dates.
    _KINDS: { bill_payment: 'Bill payment', expense: 'Expense', bank_entry: 'Bank entry' },

    _historyHtml(id, h) {
        const head = 'font-size:11px;text-transform:uppercase;color:var(--text-muted);margin:0 0 4px 0';
        if (!h) {
            return `<h4 style="${head}">Payment history</h4>
                <p style="color:var(--text-muted);font-size:13px;margin:0">Could not load the payments.</p>`;
        }
        const rows = h.rows || [];
        const start = h.start_date || '', end = h.end_date || '';
        const today = new Date();
        const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
        const ytd = start === `${today.getFullYear()}-01-01` && end === iso(today);
        const label = ytd ? 'this year'
            : start && end ? `${formatDate(start)} to ${formatDate(end)}`
            : start ? `from ${formatDate(start)}` : end ? `through ${formatDate(end)}` : 'all time';
        const csv = `/api/vendors/${id}/payments/csv?start_date=${encodeURIComponent(start)}&end_date=${encodeURIComponent(end)}`;
        const hop = (href) => `ReportsPage._leaveFrom(this);closeModal({ keepAddress: true });App.navigate('${href}')`;
        const body = rows.map(r => {
            const href = (r.link || '').replace(/^\/(?=#)/, '');
            const words = escapeHtml([r.reference, r.memo].filter(Boolean).join(' · '));
            return `<tr style="cursor:pointer${r.is_voided ? ';opacity:.6' : ''}" onclick="${hop(href)}">
                <td><a href="${href}" data-row-key="${r.kind}:${r.id}" style="color:var(--text-link); text-decoration:none;" onclick="event.preventDefault()">${formatDate(r.date)}</a></td>
                <td>${VendorsPage._KINDS[r.kind] || escapeHtml(r.kind)}${r.kind === 'bill_payment' && r.method ? ` <span style="color:var(--text-muted)">${escapeHtml(r.method)}</span>` : ''}${r.is_voided ? ' <span style="color:var(--text-danger)">(void)</span>' : ''}</td>
                <td>${escapeHtml(r.paid_from || '')}</td>
                <td>${words}</td>
                <td class="amount">${formatCurrency(r.amount)}</td>
                <td class="amount">${r.is_voided ? '' : formatCurrency(r.running_total)}</td>
            </tr>`;
        }).join('');
        return `
            <h4 style="${head}">Payment history (${rows.length})</h4>
            <div role="group" aria-label="Payment history range" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-size:12px;margin:0 0 6px 0">
                <label>From <input type="date" id="vend-hist-from-${id}" value="${escapeHtml(start)}" style="font-size:12px"></label>
                <label>To <input type="date" id="vend-hist-to-${id}" value="${escapeHtml(end)}" style="font-size:12px"></label>
                <button type="button" class="btn btn-sm btn-secondary" onclick="VendorsPage._reloadHistory(${id})">Show</button>
                <a class="btn btn-sm btn-secondary" href="${csv}" download>Export CSV</a>
            </div>
            <p style="font-size:12px; margin:0 0 6px 0;">Paid ${escapeHtml(label)}: <strong>${formatCurrency(h.total)}</strong> &middot; all time: <strong>${formatCurrency(h.all_time)}</strong></p>
            ${rows.length === 0 ? '<p style="color:var(--text-muted);font-size:13px;margin:0">No payments yet</p>' : `
            <table class="data-table" style="font-size:12px">
                <thead><tr><th scope="col">Date</th><th scope="col">Type</th><th scope="col">Paid from</th><th scope="col">Ref / memo</th><th scope="col" class="amount">Amount</th><th scope="col" class="amount">Running total</th></tr></thead>
                <tbody>${body}</tbody>
            </table>`}`;
    },

    async _reloadHistory(id) {
        const box = document.getElementById(`vend-history-${id}`);
        if (!box) return;
        const from = document.getElementById(`vend-hist-from-${id}`);
        const to = document.getElementById(`vend-hist-to-${id}`);
        const q = [];
        if (from && from.value) q.push(`start_date=${from.value}`);
        if (to && to.value) q.push(`end_date=${to.value}`);
        let h = null;
        try {
            h = await API.get(`/vendors/${id}/payment-history${q.length ? '?' + q.join('&') : ''}`);
        } catch (err) {
            toast(err.message, 'error');
            return;
        }
        box.innerHTML = VendorsPage._historyHtml(id, h);
        const btn = box.querySelector('button');
        if (btn) btn.focus();
    },

    // Reports for this vendor (#238), each through the report's own address
    // (docs/dev/report-views.md): A/P Aging as of today with the vendor's
    // row highlighted; the 1099 Summary for this year, likewise, when the
    // vendor is a 1099 vendor; the default expense or COGS account's
    // register (the drill-down, this year to date). Reads: a read-only
    // sign-in keeps them. Each is a real link whose click notes it on this
    // page's entry, the link itself, so Back from the report returns here
    // with focus on it, after a mouse click too (CustomersPage._reportsRow).
    _reportsRow(vendor, acct) {
        const link = (view, params, text) =>
            `<a class="btn btn-sm btn-secondary" href="${ReportsPage.viewUrl(view, params)}" data-row-key="report:${view}" onclick="ReportsPage._leaveFrom(this)">${escapeHtml(text)}</a>`;
        return `<div role="group" aria-label="Reports for this vendor" style="margin-top:8px;display:flex;flex-wrap:wrap;gap:4px;justify-content:flex-end">
            <span style="font-size:11px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.05em;align-self:center">Reports</span>
            ${link('ap-aging', { vendor_id: vendor.id, period: 'this_year_to_date' }, 'A/P Aging')}
            ${vendor.is_1099_vendor ? link('1099-summary', { year: new Date().getFullYear(), vendor_id: vendor.id }, '1099 Summary') : ''}
            ${acct ? link('account-transactions', { account_id: acct.id, period: 'this_year_to_date' }, `${acct.name} register`) : ''}
        </div>`;
    },

    // Only a change is saved, once, as the customer page's notes are
    // (CustomersPage._saveNotes): leaving the box as it was loaded, or as a
    // save still on its way is writing it, writes nothing (macOS gate
    // NEW-44); words are compared trimmed and saved as typed, a note of
    // spaces as empty; one save at a time.
    _notesSaving: {},

    // The word beside the box, one at a time: showing one stops the
    // clearing an earlier "✓ saved" set going, which wiped a "⚠ save
    // failed" shown within its 1.5s (review).
    _noteTimers: {},
    _noteStatus(id, text, clearAfter = 0) {
        clearTimeout(VendorsPage._noteTimers[id]);
        delete VendorsPage._noteTimers[id];
        const status = document.getElementById(`vend-note-status-${id}`);
        if (!status) return;
        status.textContent = text;
        if (clearAfter) VendorsPage._noteTimers[id] = setTimeout(() => {
            delete VendorsPage._noteTimers[id];
            status.textContent = '';
        }, clearAfter);
    },

    async _saveNotes(id, value) {
        const box = document.getElementById(`vend-notes-${id}`);
        const pending = VendorsPage._notesSaving[id];
        const onFile = pending ? pending.value : box ? box.defaultValue : null;
        if (onFile !== null && value.trim() === onFile.trim()) return;
        if (!value.trim()) value = '';
        VendorsPage._noteStatus(id, 'saving…');
        const save = { value };
        save.done = (async () => {
            if (pending) await pending.done.catch(() => {});
            await API.put(`/vendors/${id}`, { notes: value });
        })();
        VendorsPage._notesSaving[id] = save;
        try {
            await save.done;
            if (box) box.defaultValue = value;
            VendorsPage._noteStatus(id, '✓ saved', 1500);
        } catch (err) {
            VendorsPage._noteStatus(id, '⚠ save failed');
            toast(err.message, 'error');
        } finally {
            if (VendorsPage._notesSaving[id] === save) delete VendorsPage._notesSaving[id];
        }
    },

    async showForm(id = null) {
        // 1099 is off by default for every new vendor (a lumber yard or the
        // power company is not reportable); marking a vendor a Sub turns it
        // on — see toggleSubFields (#431).
        let v = { name:'', company:'', email:'', phone:'', fax:'', website:'',
            address1:'', address2:'', city:'', state:'', zip:'', country:'US',
            terms:'Net 30', tax_id:'', account_number:'', default_expense_account_id:'',
            is_1099_vendor:false, vendor_1099_type:'', vendor_1099_misc_box:'', w9_on_file:false,
            vendor_type:'', license_number:'', coi_carrier:'', coi_policy_number:'', coi_expires:'',
            notes:'' };
        if (id) v = await API.get(`/vendors/${id}`);
        // the terms list (#664); the vendor's own terms stay offered
        await PaymentTerms.load();

        // Cost of goods too: a flour mill or a panel supplier is bought
        // against 5100 Materials Cost, not an expense (W-L18, F8).
        const accounts = await API.get('/accounts');
        const acctOpts = PurchaseAccounts.options(
            PurchaseAccounts.filter(accounts, v.default_expense_account_id), v.default_expense_account_id);

        openModal(id ? 'Edit Vendor' : 'New Vendor', `
            <form id="vendor-form" onsubmit="VendorsPage.save(event, ${id})">
                <div class="form-grid">
                    <div class="form-group"><label>Name *</label>
                        <input name="name" required maxlength="200" value="${escapeHtml(v.name)}"></div>
                    <div class="form-group"><label>Company</label>
                        <input name="company" value="${escapeHtml(v.company || '')}"></div>
                    <div class="form-group"><label>Email</label>
                        <input name="email" type="email" value="${escapeHtml(v.email || '')}"></div>
                    <div class="form-group"><label>Phone</label>
                        <input name="phone" value="${escapeHtml(v.phone || '')}"></div>
                    <div class="form-group"><label>Fax</label>
                        <input name="fax" value="${escapeHtml(v.fax || '')}"></div>
                    <div class="form-group"><label>Website</label>
                        <input name="website" value="${escapeHtml(v.website || '')}"></div>
                </div>
                <h3 style="margin:16px 0 8px; font-size:14px; color:var(--gray-600);">Address</h3>
                <div class="form-grid">
                    <div class="form-group full-width"><label>Address 1</label>
                        <input name="address1" value="${escapeHtml(v.address1 || '')}"></div>
                    <div class="form-group full-width"><label>Address 2</label>
                        <input name="address2" value="${escapeHtml(v.address2 || '')}"></div>
                    <div class="form-group"><label>City</label>
                        <input name="city" value="${escapeHtml(v.city || '')}"></div>
                    <div class="form-group"><label>State / County</label>
                        <input name="state" value="${escapeHtml(v.state || '')}"></div>
                    <div class="form-group"><label>ZIP / Postcode</label>
                        <input name="zip" value="${escapeHtml(v.zip || '')}"></div>
                    <div class="form-group"><label>Country</label>
                        <select name="country">${countryOptions(v.country || 'US')}</select></div>
                </div>
                <div class="form-grid" style="margin-top:16px;">
                    <div class="form-group"><label>Terms</label>
                        <select name="terms">
                            ${PaymentTerms.optionsHtml(v.terms)}
                        </select></div>
                    <div class="form-group"><label>Tax ID</label>
                        <input name="tax_id" value="${escapeHtml(v.tax_id || '')}"></div>
                    <div class="form-group"><label>Account #</label>
                        <input name="account_number" value="${escapeHtml(v.account_number || '')}"></div>
                    <div class="form-group"><label>Default Expense or COGS Account</label>
                        <select name="default_expense_account_id" onchange="VendorsPage.bankRuleAccountChanged(this)"><option value="">-- None --</option>${acctOpts}</select></div>
                    <div class="form-group"><label for="vendor-bank-rule">Bank feed ${hint(v.default_expense_account_id ? 'A bank rule: a statement line whose payee has this vendor\'s name is categorised to that account and added for this vendor.' : 'Choose the default account first.', 'Bank feed', 'vendor-bank-rule-hint')}</label>
                        <label style="font-weight:normal; display:flex; gap:6px; align-items:flex-start;">
                            <input type="checkbox" id="vendor-bank-rule" name="bank_feed_rule" value="true" ${v.bank_feed_rule ? 'checked' : ''} ${v.default_expense_account_id ? '' : 'disabled'} aria-describedby="vendor-bank-rule-hint">
                            <span>Lines from this payee post to the default account</span></label></div>
                    ${id ? `<div class="form-group"><label>Status</label>
                        <select name="is_active" title="An inactive vendor keeps its history but leaves the pickers on bills, expenses and orders">
                            <option value="true" ${v.is_active !== false ? 'selected' : ''}>Active</option>
                            <option value="false" ${v.is_active === false ? 'selected' : ''}>Inactive</option>
                        </select></div>` : ''}
                    <div class="form-group"><label>1099 Vendor</label>
                        <select name="is_1099_vendor" onchange="VendorsPage.toggle1099Type(this)">
                            <option value="false" ${!v.is_1099_vendor ? 'selected' : ''}>No</option>
                            <option value="true" ${v.is_1099_vendor ? 'selected' : ''}>Yes</option>
                        </select></div>
                    <div class="form-group"><label>1099 Type</label>
                        <select name="vendor_1099_type" ${v.is_1099_vendor ? '' : 'disabled'} onchange="VendorsPage.toggle1099MiscBox(this)" title="Set 1099 Vendor to Yes to choose a type">
                            <option value="" ${!v.vendor_1099_type ? 'selected' : ''}>-- None --</option>
                            <option value="NEC" ${v.vendor_1099_type==='NEC' ? 'selected' : ''}>NEC (Non-Employee Comp)</option>
                            <option value="MISC" ${v.vendor_1099_type==='MISC' ? 'selected' : ''}>MISC</option>
                            <option value="INT" ${v.vendor_1099_type==='INT' ? 'selected' : ''}>INT (Interest)</option>
                            <option value="DIV" ${v.vendor_1099_type==='DIV' ? 'selected' : ''}>DIV (Dividends)</option>
                        </select></div>
                    <div class="form-group" id="vendor-1099-misc-box-group" style="${v.is_1099_vendor && String(v.vendor_1099_type || '').toUpperCase() === 'MISC' ? '' : 'display:none'}"><label>1099-MISC Box</label>
                        <select name="vendor_1099_misc_box" ${v.is_1099_vendor && String(v.vendor_1099_type || '').toUpperCase() === 'MISC' ? '' : 'disabled'} title="Set 1099 Type to MISC to choose a box; blank defaults to Box 1 (Rents)">
                            <option value="" ${!v.vendor_1099_misc_box ? 'selected' : ''}>1 — Rents (default)</option>
                            <option value="1" ${v.vendor_1099_misc_box === '1' ? 'selected' : ''}>1 — Rents</option>
                            <option value="2" ${v.vendor_1099_misc_box === '2' ? 'selected' : ''}>2 — Royalties</option>
                            <option value="3" ${v.vendor_1099_misc_box === '3' ? 'selected' : ''}>3 — ${T('Other Income')}</option>
                            <option value="5" ${v.vendor_1099_misc_box === '5' ? 'selected' : ''}>5 — Fishing Boat Proceeds</option>
                            <option value="6" ${v.vendor_1099_misc_box === '6' ? 'selected' : ''}>6 — Medical and Health Care Payments</option>
                            <option value="8" ${v.vendor_1099_misc_box === '8' ? 'selected' : ''}>8 — Substitute Payments in Lieu of Dividends or Interest</option>
                            <option value="9" ${v.vendor_1099_misc_box === '9' ? 'selected' : ''}>9 — Crop Insurance Proceeds</option>
                            <option value="10" ${v.vendor_1099_misc_box === '10' ? 'selected' : ''}>10 — Gross Proceeds Paid to an Attorney</option>
                            <option value="11" ${v.vendor_1099_misc_box === '11' ? 'selected' : ''}>11 — Fish Purchased for Resale</option>
                            <option value="12" ${v.vendor_1099_misc_box === '12' ? 'selected' : ''}>12 — Section 409A Deferrals</option>
                            <option value="15" ${v.vendor_1099_misc_box === '15' ? 'selected' : ''}>15 — Nonqualified Deferred Compensation</option>
                        </select></div>
                    <div class="form-group"><label>W-9 on file</label>
                        <select name="w9_on_file" title="The 1099-NEC prints this; the 1099 Summary names a reportable vendor without one">
                            <option value="false" ${!v.w9_on_file ? 'selected' : ''}>No</option>
                            <option value="true" ${v.w9_on_file ? 'selected' : ''}>Yes</option>
                        </select></div>
                    <div class="form-group full-width"><label>Notes</label>
                        <textarea name="notes">${escapeHtml(v.notes || '')}</textarea></div>
                </div>
                ${(Terms.isConstruction() || v.vendor_type) ? `
                <h3 style="margin:16px 0 8px; font-size:14px; color:var(--gray-600);">Trade license and insurance</h3>
                <div class="form-grid">
                    <div class="form-group"><label>${T('Subcontractor')}</label>
                        <select name="vendor_type" onchange="VendorsPage.toggleSubFields(this)" title="A subcontractor carries a trade license and a certificate of insurance">
                            <option value="" ${v.vendor_type !== 'sub' ? 'selected' : ''}>No</option>
                            <option value="sub" ${v.vendor_type === 'sub' ? 'selected' : ''}>Yes</option>
                        </select></div>
                    <div class="form-group sub-field" ${v.vendor_type === 'sub' ? '' : 'hidden'}><label>License #</label>
                        <input name="license_number" maxlength="100" value="${escapeHtml(v.license_number || '')}"></div>
                    <div class="form-group sub-field" ${v.vendor_type === 'sub' ? '' : 'hidden'}><label>Insurance Carrier</label>
                        <input name="coi_carrier" maxlength="200" value="${escapeHtml(v.coi_carrier || '')}"></div>
                    <div class="form-group sub-field" ${v.vendor_type === 'sub' ? '' : 'hidden'}><label>Policy #</label>
                        <input name="coi_policy_number" maxlength="100" value="${escapeHtml(v.coi_policy_number || '')}"></div>
                    <div class="form-group sub-field" ${v.vendor_type === 'sub' ? '' : 'hidden'}><label>Insurance Expires</label>
                        <input name="coi_expires" type="date" value="${escapeHtml(v.coi_expires || '')}"></div>
                </div>` : ''}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Vendor</button>
                    ${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html('vendor')}
                </div>
            </form>`);
    },

    // A 1099 type describes a 1099 vendor only: the server clears it on any
    // other vendor, and the select stayed live under "1099 Vendor: No" as
    // if the type were kept. It is off, and empty, until the answer is Yes.
    toggle1099Type(select) {
        const type = select.form && select.form.elements.namedItem('vendor_1099_type');
        if (!type) return;
        const on = select.value === 'true';
        type.disabled = !on;
        if (!on) type.value = '';
        VendorsPage.toggle1099MiscBox(select);
    },

    // The MISC box describes a 1099-MISC vendor only: it shows and enables
    // when 1099 Vendor is Yes and the type is MISC, and hides and disables
    // otherwise, so a hidden select does not submit a stale box.
    toggle1099MiscBox(select) {
        const form = select && select.form;
        if (!form) return;
        const is1099 = form.elements.namedItem('is_1099_vendor');
        const type = form.elements.namedItem('vendor_1099_type');
        const box = form.elements.namedItem('vendor_1099_misc_box');
        if (!box) return;
        const show = !!is1099 && is1099.value === 'true' && !!type &&
            String(type.value || '').toUpperCase() === 'MISC';
        box.disabled = !show;
        const wrapper = box.closest ? box.closest('.form-group') : null;
        if (wrapper) wrapper.style.display = show ? '' : 'none';
    },

    // The license and COI fields describe a subcontractor only: they show
    // under "Yes" and hide otherwise. Marking a vendor a Sub makes it a
    // 1099-NEC vendor (a sub's labor is reportable) — but only when the
    // 1099 type is still blank, so a Sub already on MISC is not switched
    // silently; turning it off clears the four fields so a hidden input
    // does not submit stale data (#431).
    toggleSubFields(select) {
        const on = select.value === 'sub';
        const form = select.form;
        if (!form) return;
        form.querySelectorAll('.sub-field').forEach(el => { el.hidden = !on; });
        if (on) {
            const type = form.elements.namedItem('vendor_1099_type');
            if (type && !type.value) {
                const is1099 = form.elements.namedItem('is_1099_vendor');
                if (is1099) { is1099.value = 'true'; VendorsPage.toggle1099Type(is1099); }
                type.value = 'NEC';
            }
        } else {
            ['license_number', 'coi_carrier', 'coi_policy_number', 'coi_expires'].forEach(n => {
                const el = form.elements.namedItem(n);
                if (el) el.value = '';
            });
        }
        VendorsPage.toggle1099MiscBox(select);
    },

    async save(e, id, force) {
        e.preventDefault();
        // Save & New (#1316): a new vendor only; kept across the duplicate
        // question (_forceCreate sends the form again)
        const andNew = !id && typeof SaveAndNew !== 'undefined' && (SaveAndNew.asked(e) || e.andNew === true);
        const data = Object.fromEntries(new FormData(e.target).entries());
        data.default_expense_account_id = data.default_expense_account_id ? parseInt(data.default_expense_account_id) : null;
        // the bank-feed rule (#493): a box left unticked turns it off
        data.bank_feed_rule = data.bank_feed_rule === 'true' && !!data.default_expense_account_id;
        data.is_1099_vendor = data.is_1099_vendor === 'true';
        data.vendor_1099_type = data.vendor_1099_type || null;
        if (data.vendor_1099_misc_box !== undefined) data.vendor_1099_misc_box = data.vendor_1099_misc_box || null;
        if ('w9_on_file' in data) data.w9_on_file = data.w9_on_file === 'true';
        if ('is_active' in data) data.is_active = data.is_active === 'true';
        // Sub fields: a blank select or date is cleared, not "" (#431).
        if ('vendor_type' in data) data.vendor_type = data.vendor_type || null;
        if ('coi_expires' in data) data.coi_expires = data.coi_expires || null;
        try {
            if (id) {
                await API.put(`/vendors/${id}`, data);
                toast('Vendor updated');
            } else {
                await API.post('/vendors', data, force ? { query: { force: true } } : undefined);
                toast('Vendor created');
            }
            if (andNew) await SaveAndNew.next(() => VendorsPage.showForm());
            else App.refresh();
        } catch (err) {
            // Phase 11: backend returns 409 with {duplicates:[...]} when a
            // similarly-named active vendor already exists. Show the matches
            // and let the user confirm-and-create-anyway.
            if (err.status === 409 && err.detail && err.detail.duplicates) {
                VendorsPage._confirmDuplicate(e.target, id, data, err.detail.duplicates);
                VendorsPage._pendingNew = andNew;
                return;
            }
            toast(err.message, 'error');
        }
    },

    // The bank-feed box needs the default account it posts to (#493).
    bankRuleAccountChanged(sel) {
        const box = document.getElementById('vendor-bank-rule');
        if (!box) return;
        box.disabled = !sel.value;
        if (!sel.value) box.checked = false;
        Hints.setText('vendor-bank-rule-hint', sel.value
            ? "A bank rule: a statement line whose payee has this vendor's name is categorised to that account and added for this vendor."
            : 'Choose the default account first.');
    },

    _confirmDuplicate(formEl, id, data, duplicates) {
        const list = duplicates.map(d =>
            `<li><strong>${escapeHtml(d.name)}</strong>
              <span style="color:var(--text-muted);font-size:11px">
              (${Math.round(d.similarity * 100)}% match)</span></li>`
        ).join('');
        openModal('Possible Duplicate Vendor', `
            <div style="font-size:13px; line-height:1.5;">
              <p>A similar vendor name already exists:</p>
              <ul style="margin:8px 0 12px 20px;">${list}</ul>
              <p>Create <strong>${escapeHtml(data.name)}</strong> anyway, or cancel and reuse the existing one?</p>
            </div>
            <div class="form-actions">
              <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
              <button type="button" class="btn btn-primary"
                onclick="VendorsPage._forceCreate(${id ? id : 'null'})">
                Create Anyway
              </button>
            </div>
        `);
        // Stash the form so _forceCreate can resubmit it without re-rendering
        VendorsPage._pendingForm = formEl;
    },

    async _forceCreate(id) {
        const formEl = VendorsPage._pendingForm;
        if (!formEl) { closeModal(); return; }
        // Synthesize a submit-like event and replay save() with force=true
        const fakeEvt = { preventDefault: () => {}, target: formEl, andNew: VendorsPage._pendingNew === true };
        closeModal();
        await VendorsPage.save(fakeEvt, id, true);
        VendorsPage._pendingForm = null;
        VendorsPage._pendingNew = false;
    },
};

/**
 * The accounts a purchase posts to — expenses and cost of goods sold, by
 * number — for the Account pickers on bills, purchase orders, vendor
 * credits, expenses, card charges and the vendor's default. They listed
 * expense accounts only, so materials could not be pointed at 5100
 * Materials Cost (W-L18, F8). `keepId` keeps an account already chosen on
 * the record even when it is of another type or inactive. Bills, expenses
 * and card charges also offer the balance-sheet accounts (#766).
 */
const PurchaseAccounts = {
    filter(accounts, ...keepIds) {
        const keep = new Set(keepIds.filter(Boolean).map(Number));
        return accounts.filter(a =>
            ((a.account_type === 'expense' || a.account_type === 'cogs') && a.is_active !== false)
            || keep.has(Number(a.id)));
    },
    // A balance-sheet account a purchase can post to (#766): a loan's
    // principal, an escrow or prepaid asset, equity. Not a bank or card
    // account (those pay for things), nor a control asset whose figure a
    // sub-ledger keeps: Accounts Receivable (the invoices), Undeposited
    // Funds (Make Deposits: a bill line there showed as a payment waiting
    // to be deposited) and Inventory (the items: a line there raised the
    // asset with no item behind it), W-143; nor Accounts Payable, which
    // the bill itself posts to. The control liabilities and equity stay:
    // a bill can pay the sales tax owed. `is_control` is the server's
    // registry (#122), so the picker keeps no list of numbers.
    isBalanceSheet(a) {
        return (a.account_type === 'asset' || a.account_type === 'liability' || a.account_type === 'equity')
            && !a.bank_kind
            && !(a.account_type === 'asset' && a.is_control)
            && a.detail_type !== 'accounts_receivable' && a.detail_type !== 'accounts_payable';
    },
    // The cost accounts and the balance-sheet accounts (#766): what a bill,
    // an expense or a card charge can post a line to, as QuickBooks' Enter
    // Bills allows, so a loan payment splits between interest and
    // principal. The server took any account already; the picker did not
    // offer them. A purchase order keeps `filter`: it commits cost.
    withBalanceSheet(accounts, ...keepIds) {
        const keep = new Set(keepIds.filter(Boolean).map(Number));
        return accounts.filter(a =>
            ((a.account_type === 'expense' || a.account_type === 'cogs' || PurchaseAccounts.isBalanceSheet(a))
                && a.is_active !== false)
            || keep.has(Number(a.id)));
    },
    // Grouped, cost of goods first, so the COGS accounts read as a set and
    // not as a few odd expenses (#214); the balance-sheet accounts, and
    // anything else the record already uses, come last as Other accounts.
    options(accounts, selectedId) {
        const opt = a => `<option value="${a.id}" ${selectedId && a.id == selectedId ? 'selected' : ''}>`
            + `${accountLabel(a)}</option>`;
        const groups = [['cogs', 'Cost of Goods Sold'], ['expense', 'Expenses']];
        let html = '';
        for (const [type, label] of groups) {
            const these = accounts.filter(a => a.account_type === type);
            if (these.length) html += `<optgroup label="${label}">${these.map(opt).join('')}</optgroup>`;
        }
        const rest = accounts.filter(a => !groups.some(([type]) => type === a.account_type));
        if (rest.length) html += `<optgroup label="Other accounts">${rest.map(opt).join('')}</optgroup>`;
        return html;
    },
};

/** Line arithmetic for the purchase forms, the way the server stores it. */
const PurchaseLines = {
    // To the cent, half away from zero, as the server's _q rounds and as
    // SalesLines.cents does (a copy, so this helper runs on its own). The
    // point is moved in decimal text, not by multiplying: 2.5 x 13.37 is
    // 33.42499999... in floating point and x 100 rounded to $33.42 while the
    // server stored $33.43 (2.22.1 gate, NEW-48: bills, purchase orders and
    // vendor credits). The text is the value to 15 significant digits, all
    // a double holds, so 0.3 x 2.15 (0.6449999999999999) is 0.645, $0.65 (#783).
    cents(x) {
        const n = Number(x) || 0;
        if (!Number.isFinite(n)) return n;
        const [digits, exp] = Math.abs(n).toPrecision(15).split('e');
        const r = Math.round(Number(`${digits}e${Number(exp || 0) + 2}`));
        const back = Number(`${r}e-2`); // NaN past 1e21, where r's text has an exponent
        return (n < 0 && r ? -1 : 1) * (Number.isFinite(back) ? back : r / 100);
    },
    // Each line is rounded to the cent before it is added up.
    lineAmount(row) {
        const qty = parseFloat(row.querySelector('.line-qty')?.value) || 0;
        const rate = parseFloat(row.querySelector('.line-rate')?.value) || 0;
        return PurchaseLines.cents(qty * rate);
    },
    // What a picked item fills in: what it costs, else its price.
    price(item) { return Number(item.cost) ? item.cost : item.rate; },
};

/**
 * Vendor picker with inline quick-add, shared by the Bill and Expense forms.
 * A scanned receipt names a merchant the books may not know yet; the
 * operator shouldn't have to leave the form to add them (SkyTech build-42
 * lap: "you need to select a vendor or you can't complete").
 *
 * Markup: <select id=ID name="vendor_id"> with a "+ New Vendor" option that
 * reveals #ID-new (name input + Save/Cancel). save() creates the vendor and
 * selects it; ensure() is the form-submit path — it creates the vendor from
 * the name box if the operator picked "+ New Vendor" but never hit Save.
 */
const VendorQuickAdd = {
    NEW: '__new__',

    html(vendors, { id = 'vendor-select', onchange = '', required = true } = {}) {
        const opts = vendors.map(v => `<option value="${v.id}">${escapeHtml(v.name)}</option>`).join('');
        const change = `VendorQuickAdd.selected('${id}');${onchange}`;
        return `
            <select name="vendor_id" id="${id}" ${required ? 'required' : ''} onchange="${change}">
                <option value="">Select...</option><option value="${this.NEW}">+ New Vendor</option>${opts}</select>${this.panel(id)}`;
    },

    // A sign-in that can't add a vendor (read-only, an accountant's) is not
    // offered "+ New Vendor": the server would refuse the save.
    canAdd() {
        return !(typeof App !== 'undefined' && App && typeof App.isLocked === 'function' && App.isLocked());
    },

    // The "+ New Vendor" choice for a page that draws its own select (the
    // bank rule form, #1221), or nothing for a sign-in that can't add.
    // explicit: a type-ahead box takes it only when it is chosen, never as
    // what an unmatched name falls to (combobox.js, data-explicit).
    option({ explicit = false } = {}) {
        if (!this.canAdd()) return '';
        return `<option value="${this.NEW}"${explicit ? ' data-explicit' : ''}>+ New Vendor</option>`;
    },

    // The quick-add box under the select: the name and Save/Cancel.
    panel(id) {
        return `
            <div id="${id}-new" style="display:none; margin-top:8px; padding:8px; border:1px solid var(--gray-300); border-radius:4px; background:var(--primary-light);">
                <div style="font-weight:700; font-size:11px; margin-bottom:6px;">Quick Add Vendor</div>
                <input id="${id}-new-name" placeholder="Name *" aria-label="Vendor name" aria-required="true" style="width:100%; margin-bottom:4px;">
                <div style="display:flex; gap:6px;">
                    <button type="button" class="btn btn-sm btn-primary" onclick="VendorQuickAdd.save('${id}')">Save</button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="VendorQuickAdd.cancel('${id}')">Cancel</button>
                </div>
            </div>`;
    },

    selected(id) {
        const sel = $(`#${id}`), box = $(`#${id}-new`);
        if (!sel || !box) return;
        box.style.display = sel.value === this.NEW ? 'block' : 'none';
        if (sel.value === this.NEW) { const n = $(`#${id}-new-name`); if (n && !n.value) n.focus(); }
    },

    // The quick-add name input when it's showing — the scan canvas targets
    // it for the Merchant field.
    nameInput(id) {
        const sel = $(`#${id}`), n = $(`#${id}-new-name`);
        return sel && sel.value === this.NEW ? n : null;
    },

    cancel(id) {
        const sel = $(`#${id}`), box = $(`#${id}-new`);
        if (sel) sel.value = '';
        if (box) box.style.display = 'none';
    },

    // Pick the vendor by name (case-insensitive); otherwise open quick-add
    // with the name filled in. Returns the matched vendor or null.
    prefill(id, name, vendors) {
        const sel = $(`#${id}`);
        if (!sel || !name) return null;
        const match = (vendors || []).find(v => v.name && v.name.toLowerCase() === name.toLowerCase());
        if (match) { sel.value = match.id; this.selected(id); return match; }
        sel.value = this.NEW;
        this.selected(id);
        const n = $(`#${id}-new-name`);
        if (n) n.value = name;
        return null;
    },

    // The last vendor each picker made or took ({id, name, added}), by the
    // select's id: a form can tell a vendor its own Save made (#1221).
    made: {},

    async _create(id, name) {
        let vendor;
        let added = true;
        try {
            vendor = await API.post('/vendors', { name });
        } catch (err) {
            // Near-duplicate (OCR spelling of a vendor the books already
            // have): use the existing record rather than minting a twin.
            const dupes = err.status === 409 && err.detail && err.detail.duplicates;
            if (!dupes || !dupes.length) throw err;
            vendor = dupes[0];
            added = false;
            toast(`Using existing vendor "${vendor.name}"`);
        }
        this.made[id] = { id: vendor.id, name: vendor.name, added };
        const sel = $(`#${id}`);
        if (sel) {
            if (!sel.querySelector(`option[value="${vendor.id}"]`)) {
                sel.insertAdjacentHTML('beforeend', `<option value="${vendor.id}">${escapeHtml(vendor.name)}</option>`);
            }
            sel.value = vendor.id;
        }
        const box = $(`#${id}-new`);
        if (box) box.style.display = 'none';
        return vendor;
    },

    async save(id) {
        const n = $(`#${id}-new-name`);
        const name = n ? n.value.trim() : '';
        if (!name) { toast('Vendor name is required', 'error'); return null; }
        try {
            const vendor = await this._create(id, name);
            toast(`Vendor "${vendor.name}" added`);
            const sel = $(`#${id}`);
            if (sel) sel.dispatchEvent(new Event('change'));
            return vendor;
        } catch (err) { toast(err.message, 'error'); return null; }
    },

    // Resolve the picker to a vendor id at submit time, creating the
    // quick-add vendor if it's still pending. Throws when nothing usable
    // was chosen so the caller's catch shows the reason.
    async ensure(id, { required = true } = {}) {
        const sel = $(`#${id}`);
        const value = sel ? sel.value : '';
        if (value === this.NEW) {
            const n = $(`#${id}-new-name`);
            const name = n ? n.value.trim() : '';
            if (!name) throw new Error('Enter a name for the new vendor');
            const vendor = await this._create(id, name);
            return vendor.id;
        }
        if (!value) {
            if (required) throw new Error('Select a vendor');
            return null;
        }
        return parseInt(value);
    },
};
