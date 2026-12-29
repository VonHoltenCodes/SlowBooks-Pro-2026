/**
 * Leases and the rent roll — a landlord's tenants, what each one pays and for
 * how long (app/services/leases.py).
 *
 * A property is a customer and each tenant a sub-customer under it (#638); a
 * lease is the agreement with one tenant. The Leases page lists them and opens
 * the form; Set up billing makes the lease's monthly recurring invoice, which
 * bills the rent in effect on each bill's date. The Rent Roll page reads the
 * leases as of a date, grouped by property, with the in-place totals.
 */
const LEASE_TYPES = [
    ['gross', 'Gross'],
    ['modified_gross', 'Modified gross'],
    ['nnn', 'Triple net (NNN)'],
];
const LEASE_STATUSES = [
    ['active', 'Active'],
    ['month_to_month', 'Month to month'],
    ['holdover', 'Holding over'],
    ['upcoming', 'Upcoming'],
    ['ended', 'Moved out'],
];

// A step on each anniversary of `start` through `end`, each `pct` percent on
// the one before, to the cent. A lease begun on February 29 steps on the
// 28th in the years without one: a date input reads "2027-02-29" as empty,
// and that year's increase was lost.
function leaseAnnualSteps(start, end, rent, pct) {
    const [y, m, d] = start.split('-').map(Number);
    const steps = [];
    let cents = Math.round(rent * 100);
    const grow = 1000000 + Math.round(pct * 10000);
    for (let year = y + 1; ; year++) {
        const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
        const day = m === 2 && d === 29 && !leap ? 28 : d;
        const date = `${year}-${String(m).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
        if (date > end) return steps;
        cents = Math.round(cents * grow / 1000000);
        steps.push({ date, rent: (cents / 100).toFixed(2) });
    }
}

const LeasesPage = {
    async render() {
        const leases = await API.get('/leases');
        return renderListPage({
            title: 'Leases',
            headerHtml: `<div class="btn-group">
                    <button class="btn btn-primary" onclick="LeasesPage.showForm()">+ New Lease</button>
                    <button class="btn btn-secondary" onclick="App.navigate('#/rent-roll')">Rent Roll</button>
                </div>`,
            filter: { id: 'lease-status-filter', rowSelector: '#leases-table tbody tr', options: LEASE_STATUSES },
            empty: `<p>No leases yet. Keep each property as a customer and each tenant as a
                sub-customer under it, then enter the tenant's lease here.</p>
                <button class="btn btn-primary" onclick="LeasesPage.showForm()" style="margin-top:10px;">+ Enter your first lease</button>`,
            columns: [
                { label: 'Property', key: 'property_name' },
                { label: 'Unit', key: 'unit' },
                { label: 'Tenant', key: 'tenant_name' },
                { label: 'Type', key: 'lease_type_label' },
                { label: 'Start', key: 'start_date' },
                { label: 'End', key: 'end_date' },
                { label: 'Status', key: 'status_label' },
                { label: 'Rent / mo', cls: 'amount', key: 'current_rent' },
                { label: 'Balance', cls: 'amount', key: 'balance' },
                'Billing',
                'Actions',
            ],
            sort: { id: 'leases', column: 'property_name', direction: 'asc' },
            items: leases,
            row: l => `<tr data-status="${escapeHtml(l.status)}">
                    <td>${escapeHtml(l.property_name || '')}</td>
                    <td>${escapeHtml(l.unit || '')}</td>
                    <td><strong>${escapeHtml(l.tenant_name || '')}</strong></td>
                    <td>${escapeHtml(l.lease_type_label)}</td>
                    <td>${formatDate(l.start_date)}</td>
                    <td>${l.end_date ? formatDate(l.end_date) : (l.status === 'ended' ? '' : '<span class="lease-hint">Month to month</span>')}</td>
                    <td>${LeasesPage._status(l)}</td>
                    <td class="amount">${formatCurrency(l.current_rent)}</td>
                    <td class="amount">${LeasesPage._balance(l)}</td>
                    <td>${LeasesPage._billingCell(l)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="LeasesPage.showForm(${l.id})">Edit</button>
                    </td>
                </tr>`,
        });
    },

    // A tenant past the end of the term is marked, not left to be noticed.
    _status(l) {
        if (l.status !== 'holdover') return escapeHtml(l.status_label);
        return `<span class="badge badge-partial">${escapeHtml(l.status_label)}</span>
            <div class="lease-hint">Term ended ${formatDate(l.end_date)}; ${l.billing_active
                ? 'billed month to month until a move-out date is entered.' : 'not being billed.'}</div>`;
    },

    // This lease's own invoices, for a tenant with more than one lease.
    _balance(l) {
        const all = Number(l.balance) === Number(l.tenant_balance) ? ''
            : `<div class="lease-hint">Tenant owes ${formatCurrency(l.tenant_balance)} in all</div>`;
        return formatCurrency(l.balance) + all;
    },

    _billingCell(l) {
        const said = escapeHtml(l.billing_state_label);
        const why = [l.billing_problem, l.unbilled].filter(Boolean)
            .map(w => `<div class="lease-hint">${escapeHtml(w)}</div>`).join('');
        if (l.billing_state === 'none') {
            if (l.status === 'ended') return '';
            return `${said} <button class="btn btn-sm btn-secondary" onclick="LeasesPage.setUpBilling(${l.id})">Set up billing</button>`;
        }
        if (l.billing_state === 'ended') return said;
        const next = l.billing_state === 'active' ? ` · next ${formatDate(l.billing_next_due)}` : '';
        return `<a href="#/recurring" title="Its recurring invoice">${said}${next}</a>${why}`;
    },

    async showForm(id) {
        const [lease, customers, items] = await Promise.all([
            id ? API.get(`/leases/${id}`) : Promise.resolve(null),
            API.get('/customers?active_only=true&tree=1'),
            API.get('/items?active_only=true'),
        ]);
        const l = lease || { lease_type: 'gross', steps: [] };
        const custOpts = customers.map(c => `<option value="${c.id}" ${l.customer_id === c.id ? 'selected' : ''}>${escapeHtml(c.full_name || c.name)}</option>`).join('');
        const itemOpts = sel => items.map(i => `<option value="${i.id}" ${sel === i.id ? 'selected' : ''}>${escapeHtml(i.name)}</option>`).join('');
        const typeOpts = LEASE_TYPES.map(([v, label]) => `<option value="${v}" ${l.lease_type === v ? 'selected' : ''}>${label}</option>`).join('');
        const v = x => (x === null || x === undefined) ? '' : escapeHtml(String(x));
        openModal(id ? 'Edit Lease' : 'New Lease', `
            <form id="lease-form" oninput="LeasesPage.preview()" onsubmit="LeasesPage.save(event, ${id || 'null'})">
                <div class="form-grid">
                    <div class="form-group full-width"><label>Tenant *</label>
                        <select name="customer_id" required><option value="">Choose the tenant…</option>${custOpts}</select>
                        <div class="lease-hint">A tenant under its property (a sub-customer) groups on the rent roll by property.</div></div>
                    <div class="form-group"><label>Unit / suite</label>
                        <input name="unit" maxlength="100" value="${v(l.unit)}" placeholder="e.g. Bay 2"></div>
                    <div class="form-group"><label>Square feet</label>
                        <input name="square_feet" type="number" step="any" min="0" value="${v(l.square_feet)}"></div>
                    <div class="form-group"><label>Lease type</label>
                        <select name="lease_type">${typeOpts}</select></div>
                    <div class="form-group"><label>Start *</label>
                        <input name="start_date" type="date" required value="${v(l.start_date)}"></div>
                    <div class="form-group"><label>End</label>
                        <input name="end_date" type="date" value="${v(l.end_date)}">
                        <div class="lease-hint">Blank: month to month.</div></div>
                    <div class="form-group"><label>Monthly rent *</label>
                        <input name="monthly_rent" class="money" type="number" step="any" required value="${v(l.monthly_rent)}"></div>
                    <div class="form-group"><label>Monthly recoveries (CAM, taxes, insurance)</label>
                        <input name="monthly_recoveries" class="money" type="number" step="any" value="${v(l.monthly_recoveries)}"></div>
                    <div class="form-group"><label>Security deposit held</label>
                        <input name="security_deposit" class="money" type="number" step="any" value="${v(l.security_deposit)}"></div>
                    <div class="form-group"><label>Rent item</label>
                        <select name="rent_item_id"><option value="">--</option>${itemOpts(l.rent_item_id)}</select></div>
                    <div class="form-group"><label>Recoveries item</label>
                        <select name="recoveries_item_id"><option value="">--</option>${itemOpts(l.recoveries_item_id)}</select></div>
                    <div class="form-group"><label>Moved out</label>
                        <input name="move_out_date" type="date" value="${v(l.move_out_date)}">
                        <div class="lease-hint">Off the rent roll from this day; its last bill is through this day.</div></div>
                    <div class="form-group full-width"><label>Rent steps</label>
                        <table id="lease-steps"><thead><tr><th scope="col">From</th><th scope="col" class="amount">Rent / mo</th><th scope="col" class="actions">Actions</th></tr></thead>
                            <tbody>${(l.steps || []).map(s => LeasesPage._stepRow(s.effective_date, s.monthly_rent)).join('')}</tbody></table>
                        <div class="btn-group" style="margin-top:6px;">
                            <button type="button" class="btn btn-sm btn-secondary" onclick="LeasesPage.addStep()">Add step</button>
                            <button type="button" class="btn btn-sm btn-secondary" onclick="LeasesPage.fillAnnualSteps()">Annual increase…</button>
                        </div></div>
                    <div class="form-group full-width">
                        <div><label style="display:inline"><input type="checkbox" name="prorate" ${l.prorate === false ? '' : 'checked'}> Bill part-months by the day</label>
                        ${hint('A first or last month the tenant is in for only part of is billed for those days over the days in that month, and so is a rent step inside a month. Unticked, every month the lease touches is billed whole.', 'Part-months')}</div>
                        <div id="lease-preview" class="lease-hint" aria-live="polite"></div></div>
                    <div class="form-group full-width"><label>Notes</label>
                        <textarea name="notes" rows="2">${v(l.notes)}</textarea></div>
                </div>
                <div class="form-actions">
                    ${id ? `<button type="button" class="btn btn-danger" data-destructive onclick="LeasesPage.remove(${id})">Delete</button>` : ''}
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Lease</button>
                </div>
            </form>`);
        LeasesPage.preview();
    },

    // The first and the last bill as the form stands, worked out by the
    // server with the rules it bills by. Not yet enough to go on: blank.
    _previewTurn: 0,
    async preview() {
        const turn = ++LeasesPage._previewTurn;
        await new Promise(done => setTimeout(done, 300));
        const f = $('#lease-form'), box = $('#lease-preview');
        if (!f || !box || turn !== LeasesPage._previewTurn) return;
        if (!f.start_date.value || f.monthly_rent.value === '') { box.textContent = ''; return; }
        let said;
        try {
            const p = await API.post('/leases/billing-preview', {
                start_date: f.start_date.value,
                end_date: f.end_date.value || null,
                move_out_date: f.move_out_date.value || null,
                monthly_rent: f.monthly_rent.value,
                monthly_recoveries: f.monthly_recoveries.value || null,
                prorate: f.prorate.checked,
                steps: LeasesPage._steps(f),
            });
            said = [LeasesPage._billWords('First bill', p.first), p.last ? LeasesPage._billWords('Last bill', p.last) : '']
                .filter(Boolean).join(' ');
        } catch (err) { said = err.message; }
        if (turn === LeasesPage._previewTurn) box.textContent = said;
    },

    _billWords(which, b) {
        const parts = Number(b.recoveries) ? ` (rent ${formatCurrency(b.rent)}, recoveries ${formatCurrency(b.recoveries)})` : '';
        const days = b.part_month ? `, ${b.days} of ${b.month_days} days` : '';
        return `${which}: ${formatCurrency(b.total)}${parts} for ${formatDate(b.first_day)} to ${formatDate(b.last_day)}${days}.`;
    },

    _steps(f) {
        return [...f.querySelectorAll('#lease-steps tbody tr')]
            .map(tr => ({ effective_date: tr.querySelector('[name=step_date]').value, monthly_rent: tr.querySelector('[name=step_rent]').value }))
            .filter(s => s.effective_date && s.monthly_rent !== '');
    },

    _stepRow(date, rent) {
        return `<tr><td><input type="date" name="step_date" value="${escapeHtml(date || '')}"></td>
            <td class="amount"><input type="number" class="money" step="any" name="step_rent" value="${escapeHtml(rent === undefined || rent === null ? '' : String(rent))}"></td>
            <td class="actions"><button type="button" class="btn btn-sm btn-secondary" onclick="this.closest('tr').remove(); LeasesPage.preview()" aria-label="Remove step">&times;</button></td></tr>`;
    },

    addStep() {
        $('#lease-steps tbody').insertAdjacentHTML('beforeend', LeasesPage._stepRow('', ''));
    },

    // A fixed increase every year on the start date's anniversary, through
    // the end of the term: replaces the steps on the form (nothing is saved
    // until Save Lease).
    async fillAnnualSteps() {
        const form = $('#lease-steps').closest('form');
        const start = form.start_date.value, end = form.end_date.value;
        const rent = parseFloat(form.monthly_rent.value);
        if (!start || !end || !(rent > 0)) {
            toast('Enter the start, the end and the monthly rent first.', 'error');
            return;
        }
        const pct = parseFloat(await askText('Increase each year, in percent', '3'));
        if (!(pct > 0)) return;
        $('#lease-steps tbody').innerHTML = leaseAnnualSteps(start, end, rent, pct)
            .map(s => LeasesPage._stepRow(s.date, s.rent)).join('');
        LeasesPage.preview();
    },

    async save(e, id) {
        e.preventDefault();
        const f = e.target;
        const num = x => x === '' ? null : x;
        const intOrNull = x => x ? parseInt(x, 10) : null;
        const body = {
            customer_id: intOrNull(f.customer_id.value),
            unit: f.unit.value,
            square_feet: num(f.square_feet.value),
            lease_type: f.lease_type.value,
            start_date: f.start_date.value,
            end_date: f.end_date.value || null,
            monthly_rent: f.monthly_rent.value,
            monthly_recoveries: num(f.monthly_recoveries.value),
            security_deposit: num(f.security_deposit.value),
            rent_item_id: intOrNull(f.rent_item_id.value),
            recoveries_item_id: intOrNull(f.recoveries_item_id.value),
            move_out_date: f.move_out_date.value || null,
            prorate: f.prorate.checked,
            notes: f.notes.value,
            steps: LeasesPage._steps(f),
        };
        try {
            const saved = id ? await API.put(`/leases/${id}`, body) : await API.post('/leases', body);
            toast(id ? 'Lease saved' : 'Lease created');
            closeModal();
            App.navigate('#/leases');
            await LeasesPage._say(saved);
        } catch (err) { toast(err.message, 'error'); }
    },

    // What a save means for the billing, in a box that waits to be read.
    async _say(lease) {
        const notes = lease.billing_notes || [];
        if (notes.length) await sayNotice(notes.join(' '));
    },

    // Asks for the first bill's date: a tenant already in was billed some
    // other way until now, and only the person knows through when.
    async setUpBilling(id) {
        const l = await API.get(`/leases/${id}`);
        const today = todayISO(), thisMonth = `${today.slice(0, 8)}01`;
        const [y, m] = today.split('-').map(Number);
        const nextMonth = m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, '0')}-01`;
        const usual = l.start_date >= thisMonth ? l.start_date : (today === thisMonth ? today : nextMonth);
        openModal('Set Up Monthly Billing', `
            <form onsubmit="LeasesPage.saveBilling(event, ${id})">
                <p style="margin-bottom:8px;">${escapeHtml(l.tenant_name || '')} is billed every month until a move-out date is entered on the lease.</p>
                <div class="form-group"><label>First bill dated *</label>
                    <input name="first_due" type="date" required min="${escapeHtml(l.start_date)}" value="${escapeHtml(usual)}">
                    <div class="lease-hint">It bills the month it is in; every bill after it is dated the 1st. Months before it are not billed here.</div></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Set Up Billing</button>
                </div>
            </form>`);
    },

    async saveBilling(e, id) {
        e.preventDefault();
        try {
            const l = await API.post(`/leases/${id}/billing`, { first_due: e.target.first_due.value });
            toast(`Monthly billing set up: the first bill is dated ${formatDate(l.billing_next_due)}.`);
            closeModal();
            App.navigate('#/leases');
        } catch (err) { toast(err.message, 'error'); }
    },

    async remove(id) {
        if (!(await askConfirm('Delete this lease? A tenant who left gets a move-out date instead, which keeps the lease on past rent rolls.', { danger: true }))) return;
        try {
            await API.del(`/leases/${id}`);
            toast('Lease deleted');
            closeModal();
            App.navigate('#/leases');
        } catch (err) { toast(err.message, 'error'); }
    },
};

const RentRollPage = {
    _params: null,

    async render() {
        const p = RentRollPage._params || { as_of: todayISO(), expiring: '', include_ended: false, property_id: '' };
        RentRollPage._params = p;
        const q = new URLSearchParams({ as_of: p.as_of });
        if (p.expiring !== '') q.set('expiring_within_days', p.expiring);
        if (p.include_ended) q.set('include_ended', 'true');
        if (p.property_id) q.set('property_id', p.property_id);
        const rr = await API.get(`/leases/rent-roll?${q}`);
        const csv = `/api/leases/rent-roll?${q}&format=csv`;
        const t = rr.totals;
        const rows = rr.properties.map(prop => `
            <tr class="rr-property"><td colspan="13"><strong>${escapeHtml(prop.property_name)}</strong></td></tr>
            ${prop.leases.map(RentRollPage._row).join('')}
            ${RentRollPage._totalRow(`Total ${escapeHtml(prop.property_name)}`, prop.totals)}`).join('');
        return `
            <div class="page-header">
                <h2>Rent Roll</h2>
                <div class="btn-group">
                    <a class="btn btn-secondary" href="${csv}" download>Export CSV</a>
                    <button class="btn btn-secondary" onclick="App.navigate('#/leases')">Leases</button>
                </div>
            </div>
            <div class="toolbar">
                <label>As of <input type="date" id="rr-as-of" value="${escapeHtml(p.as_of)}" onchange="RentRollPage.change()"></label>
                <label>Expiring within
                    <select id="rr-expiring" onchange="RentRollPage.change()">
                        ${[['', 'Any time'], ['90', '90 days'], ['180', '180 days'], ['365', '12 months'], ['730', '24 months']]
                            .map(([val, label]) => `<option value="${val}" ${p.expiring === val ? 'selected' : ''}>${label}</option>`).join('')}
                    </select></label>
                <label><input type="checkbox" id="rr-ended" ${p.include_ended ? 'checked' : ''} onchange="RentRollPage.change()"> Show moved out</label>
            </div>
            <div class="analytics-kpi-grid">
                ${RentRollPage._card('Monthly rent in place', formatCurrency(t.current_rent))}
                ${RentRollPage._card('Annual rent', formatCurrency(t.annual_rent))}
                ${RentRollPage._card('Leased SF', Number(t.square_feet).toLocaleString())}
                ${RentRollPage._card('WALT', t.walt_years === null ? '—' : `${t.walt_years} yrs`)}
                ${RentRollPage._card('Month to month', `${t.month_to_month} of ${t.leases_in_place}`)}
                ${RentRollPage._card('Holding over', String(t.holding_over))}
                ${RentRollPage._card('Tenants owe', formatCurrency(t.balance))}
            </div>
            ${rr.properties.length === 0 ? '<div class="empty-state"><p>No leases on this rent roll.</p></div>' : `
            <div class="table-container"><table class="rent-roll">
                <thead><tr><th scope="col">Unit</th><th scope="col">Tenant</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col" class="amount">SF</th>
                    <th scope="col">Start</th><th scope="col">End</th><th scope="col" class="amount">Mo. left</th><th scope="col" class="amount">Rent / mo</th>
                    <th scope="col" class="amount">$/SF/yr</th><th scope="col" class="amount">Recoveries</th><th scope="col" class="amount">Deposit</th><th scope="col" class="amount">Balance</th></tr></thead>
                <tbody>${rows}</tbody>
                <tfoot>${RentRollPage._totalRow('Total in place', t)}</tfoot>
            </table></div>`}`;
    },

    _card(label, value) {
        return `<div class="analytics-kpi"><div class="analytics-kpi-label">${label}</div><div class="analytics-kpi-value">${value}</div></div>`;
    },

    _row(r) {
        const step = r.next_step_date ? `<div class="rr-step">→ ${formatCurrency(r.next_step_rent)} from ${formatDate(r.next_step_date)}</div>` : '';
        return `<tr>
            <td>${escapeHtml(r.unit || '')}</td>
            <td><a href="#/leases" onclick="event.preventDefault(); LeasesPage.showForm(${r.id})">${escapeHtml(r.tenant_name || '')}</a></td>
            <td>${escapeHtml(r.lease_type_label)}</td>
            <td>${LeasesPage._status(r)}</td>
            <td class="amount">${r.square_feet === null ? '—' : Number(r.square_feet).toLocaleString()}</td>
            <td>${formatDate(r.start_date)}</td>
            <td>${r.end_date ? formatDate(r.end_date) : 'MTM'}</td>
            <td class="amount">${r.months_remaining === null ? '' : escapeHtml(String(r.months_remaining))}</td>
            <td class="amount">${formatCurrency(r.current_rent)}${step}</td>
            <td class="amount">${r.annual_rent_per_sf === null ? '—' : formatCurrency(r.annual_rent_per_sf)}</td>
            <td class="amount">${formatCurrency(r.monthly_recoveries)}</td>
            <td class="amount">${formatCurrency(r.security_deposit)}</td>
            <td class="amount">${LeasesPage._balance(r)}</td>
        </tr>`;
    },

    _totalRow(label, t) {
        return `<tr class="rr-total">
            <td colspan="4"><strong>${label}</strong> <span class="lease-hint">(${t.leases_in_place} in place${t.leases_upcoming ? `, ${t.leases_upcoming} upcoming` : ''})</span></td>
            <td class="amount">${Number(t.square_feet).toLocaleString()}</td>
            <td colspan="2"></td>
            <td class="amount">${t.walt_years === null ? '' : `WALT ${t.walt_years}y`}</td>
            <td class="amount"><strong>${formatCurrency(t.current_rent)}</strong></td>
            <td class="amount">${t.annual_rent_per_sf === null ? '—' : formatCurrency(t.annual_rent_per_sf)}</td>
            <td class="amount">${formatCurrency(t.monthly_recoveries)}</td>
            <td class="amount">${formatCurrency(t.security_deposit)}</td>
            <td class="amount">${formatCurrency(t.balance)}${Number(t.other_balance) ? `<div class="lease-hint">${formatCurrency(t.other_balance)} of it not on a listed lease</div>` : ''}</td>
        </tr>`;
    },

    change() {
        RentRollPage._params = {
            ...RentRollPage._params,
            as_of: $('#rr-as-of').value || todayISO(),
            expiring: $('#rr-expiring').value,
            include_ended: $('#rr-ended').checked,
        };
        App.navigate('#/rent-roll');
    },
};
