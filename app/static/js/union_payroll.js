/**
 * Union Payroll (#1654, piece 1): the locals, their classifications and
 * funds, and the dated rate sheets entered the way a local prints them.
 * SlowBooks Pro ships no local's numbers: each company types its own.
 *
 *   #/hr/union             the locals
 *   #/hr/union/<id>        a local: classifications, funds, sheets
 *   #/hr/union/sheets/<id> a sheet: classifications down, funds across,
 *                          wages first; its options and extras; copy forward
 *
 * Shown only with Union Payroll turned on (Settings → Company → Features),
 * and to an administrator: payroll's, like Benefits. Pay runs do not read
 * the sheets yet.
 */
const UnionPage = {
    KINDS: {
        journeyman: 'Journeyman',
        foreman: 'Foreman',
        general_foreman: 'General foreman',
        apprentice: 'Apprentice',
        other: 'Other',
    },
    PAID_BY: {
        employer: 'Employer, on top of wages',
        member: 'Member, by deduction',
        taxed_then_deducted: 'Taxed as wages, then deducted',
    },
    BASES: {
        hours_worked: 'Hours worked',
        hours_paid: 'Hours paid (overtime hours weighted)',
        percent_gross: 'Percent of gross',
        percent_straight_rate: 'Percent of the straight-time rate',
        flat_monthly: 'Flat amount per month',
    },
    METHODS: {
        amount: 'Amount',
        percent_of: 'Percent of',
        dollars_over: 'Dollars over',
    },
    EXTRA_KINDS: {
        premium_per_hour: 'Premium per hour',
        daily_allowance: 'Daily allowance',
    },

    // The unit a fund's rate is typed in, by its basis.
    rateUnit(basis) {
        if (basis === 'percent_gross' || basis === 'percent_straight_rate') return '%';
        if (basis === 'flat_monthly') return '$/month';
        return '$/hour';
    },

    // Who pays, short, for the grid's column heads.
    paidByShort(paidBy) {
        return { employer: 'employer', member: 'deduction', taxed_then_deducted: 'taxed, then deducted' }[paidBy] || paidBy;
    },

    // A cell's accessible name: the fund, the row and the unit (R13: the
    // inputs of a grid say where they sit).
    cellName(fund, rowName, part) {
        const unit = UnionPage.rateUnit(fund.basis);
        if (part === 'flat') return `${fund.name}, ${rowName}, flat part ($/hour)`;
        if (part === 'ot') return `${fund.name}, ${rowName}, charged at the overtime multiplier`;
        return `${fund.name} rate, ${rowName} (${unit})`;
    },

    // "From 06/01/2027 at 07:00 to 05/31/2028", or "… with no end".
    sheetDates(s) {
        const at = s.effective_from_time ? ` at ${String(s.effective_from_time).slice(0, 5)}` : '';
        const to = s.effective_to ? ` to ${formatDate(s.effective_to)}` : ', with no end';
        return `From ${formatDate(s.effective_from)}${at}${to}`;
    },

    // a box's value, trimmed; blank is null
    _num(v) {
        const t = v === undefined || v === null ? '' : String(v).trim();
        return t === '' ? null : t;
    },

    // The grid's inputs (name → value) as the API takes them: a wage row
    // for each classification whose wage is filled in, a cell for each
    // fund rate or flat part filled in. Pure, so tests read it.
    gridPayload(values, classIds, fundIds) {
        const get = k => (Object.prototype.hasOwnProperty.call(values, k) ? values[k] : '');
        const wages = [];
        for (const cid of classIds) {
            const value = UnionPage._num(get(`w-${cid}-value`));
            if (value === null) continue;
            const method = get(`w-${cid}-method`) || 'amount';
            const base = get(`w-${cid}-base`);
            const advTo = get(`w-${cid}-adv-to`);
            const advHours = UnionPage._num(get(`w-${cid}-adv-hours`));
            wages.push({
                classification_id: Number(cid),
                method,
                value,
                base_classification_id: method !== 'amount' && base ? Number(base) : null,
                second_wage: UnionPage._num(get(`w-${cid}-second`)),
                advance_after_hours: advTo ? advHours : null,
                advance_to_classification_id: advTo && advHours !== null ? Number(advTo) : null,
            });
        }
        const cells = [];
        for (const fid of fundIds) {
            for (const row of ['all', ...classIds]) {
                const key = `c-${fid}-${row}`;
                const rate = UnionPage._num(get(`${key}-rate`));
                const flat = UnionPage._num(get(`${key}-flat`));
                if (rate === null && flat === null) continue;
                cells.push({
                    fund_id: Number(fid),
                    classification_id: row === 'all' ? null : Number(row),
                    rate: rate === null ? '0' : rate,
                    flat_amount: flat,
                    at_overtime_multiplier: get(`${key}-ot`) === 'on' || get(`${key}-ot`) === true,
                });
            }
        }
        return { wages, cells };
    },

    // The options form (name → value) against the registry: a switch is
    // on when ticked, a number when typed, a group when any part is typed.
    optionsPayload(values, registry) {
        const out = {};
        for (const o of registry || []) {
            if (o.kind === 'switch') {
                if (values[`opt-${o.key}`] === 'on' || values[`opt-${o.key}`] === true) out[o.key] = true;
            } else if (o.kind === 'number') {
                const n = UnionPage._num(values[`opt-${o.key}`]);
                if (n !== null) out[o.key] = Number(n);
            } else {
                const group = {};
                for (const f of o.fields || []) {
                    const n = UnionPage._num(values[`opt-${o.key}-${f.key}`]);
                    if (n !== null) group[f.key] = Number(n);
                }
                if (Object.keys(group).length) out[o.key] = group;
            }
        }
        return out;
    },

    _values(form) {
        const out = {};
        for (const el of form.querySelectorAll('input, select, textarea')) {
            if (!el.name) continue;
            if (el.type === 'checkbox') out[el.name] = el.checked ? 'on' : '';
            else out[el.name] = el.value;
        }
        return out;
    },

    _empty(text) {
        return `<p style="color:var(--text-muted);margin:4px 0 0;">${escapeHtml(text)}</p>`;
    },

    _failed(err, back) {
        return `<div class="empty-state"><p>${escapeHtml(err.message)}</p>${back || '<a href="#/hr/union">Back to Union Payroll</a>'}</div>`;
    },

    // ---- the locals ------------------------------------------------------
    async render() {
        let locals;
        try { locals = await API.get('/union/locals'); } catch (err) { return UnionPage._failed(err, ''); }
        const rows = locals.map(l => `<tr ${l.is_active ? '' : 'class="row--dim"'}>
                <td><a href="#/hr/union/${Number(l.id)}">${escapeHtml(l.name)}</a>${l.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
                <td>${escapeHtml(l.union_name || '')}</td>
                <td>${escapeHtml(l.local_number || '')}</td>
                <td>${escapeHtml(l.trade || '')}</td>
                <td class="amount">${Number(l.member_count)}</td>
                <td class="amount">${Number(l.sheet_count)}</td>
            </tr>`).join('');
        return `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>Union Payroll</h2>${hint('Enter each local you work under, its classifications and funds, and its wage sheet the way the local prints it. When a new sheet arrives, copy the last one forward to its start date and change what changed; the old one stays for history. SlowBooks Pro ships no local\'s rates.', 'Union Payroll')}</div>
                <div><button class="btn btn-primary" data-write onclick="UnionPage.localForm()">+ Add Local</button></div>
            </div>
            ${rows ? `<div class="table-container"><table>
                <thead><tr><th scope="col">Local</th><th scope="col">Union</th><th scope="col">Number</th><th scope="col">Trade</th><th scope="col" class="amount">Members</th><th scope="col" class="amount">Rate sheets</th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>` : '<div class="empty-state"><p>No locals yet. Add the local your employees belong to, then its classifications, funds and wage sheet.</p></div>'}`;
    },

    async localForm(id = null) {
        let l = { name: '', union_name: '', local_number: '', trade: '', notes: '', association_member: false, is_active: true };
        if (id) {
            try { l = await API.get(`/union/locals/${Number(id)}`); } catch (err) { toast(err.message, 'error'); return; }
        }
        openModal(id ? 'Edit Local' : 'Add Local', `
            <form id="union-local-form" onsubmit="UnionPage.saveLocal(event, ${id ? Number(id) : 'null'})">
                <div class="form-grid">
                    <div class="form-group"><label for="ul-name">Name *</label>
                        <input id="ul-name" name="name" required maxlength="120" autocomplete="off" value="${escapeHtml(l.name)}" placeholder="Carpenters Local 100"></div>
                    <div class="form-group"><label for="ul-union">Union</label>
                        <input id="ul-union" name="union_name" maxlength="200" autocomplete="off" value="${escapeHtml(l.union_name || '')}"></div>
                    <div class="form-group"><label for="ul-number">Local number</label>
                        <input id="ul-number" name="local_number" maxlength="40" autocomplete="off" value="${escapeHtml(l.local_number || '')}"></div>
                    <div class="form-group"><label for="ul-trade">Trade</label>
                        <input id="ul-trade" name="trade" maxlength="120" autocomplete="off" value="${escapeHtml(l.trade || '')}"></div>
                    <div class="form-group full-width"><label for="ul-notes">Notes</label>
                        <textarea id="ul-notes" name="notes" rows="2">${escapeHtml(l.notes || '')}</textarea></div>
                    <div class="form-group full-width"><label for="ul-assoc" style="font-weight:normal;">
                        <input type="checkbox" id="ul-assoc" name="association_member" style="width:auto;" ${l.association_member ? 'checked' : ''}>
                        The company belongs to this local's contractor association</label>
                        ${hint('Funds and charges marked "association members only" apply when this is ticked.', 'Contractor association')}</div>
                    ${id ? `<div class="form-group full-width"><label for="ul-active" style="font-weight:normal;">
                        <input type="checkbox" id="ul-active" name="is_active" style="width:auto;" ${l.is_active ? 'checked' : ''}> Active</label></div>` : ''}
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Local</button>
                </div>
            </form>`);
    },

    async saveLocal(e, id) {
        e.preventDefault();
        const f = e.target;
        const v = UnionPage._values(f);
        const body = {
            name: v.name, union_name: v.union_name || null, local_number: v.local_number || null,
            trade: v.trade || null, notes: v.notes || null, association_member: v.association_member === 'on',
        };
        if (id) body.is_active = v.is_active === 'on';
        try {
            const saved = id ? await API.put(`/union/locals/${Number(id)}`, body) : await API.post('/union/locals', body);
            toast(id ? 'Local saved' : 'Local added');
            closeModal();
            App.navigate(`#/hr/union/${Number(saved.id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteLocal(id) {
        if (!confirm('Delete this local? A local with employees or rate sheets is kept; mark it inactive instead.')) return;
        try { await API.del(`/union/locals/${Number(id)}`); toast('Local deleted'); App.navigate('#/hr/union'); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- a local -----------------------------------------------------------
    _local: null,

    async renderLocal(id) {
        let l, current = null;
        try {
            [l, current] = await Promise.all([
                API.get(`/union/locals/${Number(id)}`),
                API.get(`/union/locals/${Number(id)}/in-force?on=${todayISO()}`),
            ]);
        } catch (err) { return UnionPage._failed(err); }
        UnionPage._local = l;
        const lid = Number(l.id);
        const classRows = l.classifications.map(c => `<tr ${c.is_active ? '' : 'class="row--dim"'}>
                <td>${escapeHtml(c.name)}${c.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
                <td>${escapeHtml(UnionPage.KINDS[c.kind] || c.kind)}</td>
                <td class="amount">${Number(c.sort_order)}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" aria-label="Edit classification ${escapeHtml(c.name)}" onclick="UnionPage.classForm(${Number(c.id)})">Edit</button>
                    <button data-destructive data-write class="btn btn-sm btn-danger" aria-label="Delete classification ${escapeHtml(c.name)}" onclick="UnionPage.deleteClass(${Number(c.id)})">Delete</button>
                </td>
            </tr>`).join('');
        const fundRows = l.funds.map(f => `<tr ${f.is_active ? '' : 'class="row--dim"'}>
                <td>${escapeHtml(f.name)}${f.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}${f.association_only ? ' <span class="badge badge-draft">association only</span>' : ''}</td>
                <td>${escapeHtml(UnionPage.PAID_BY[f.paid_by] || f.paid_by)}</td>
                <td>${escapeHtml(UnionPage.BASES[f.basis] || f.basis)}</td>
                <td>${escapeHtml(f.vendor_name || '')}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" aria-label="Edit fund ${escapeHtml(f.name)}" onclick="UnionPage.fundForm(${Number(f.id)})">Edit</button>
                    <button data-destructive data-write class="btn btn-sm btn-danger" aria-label="Delete fund ${escapeHtml(f.name)}" onclick="UnionPage.deleteFund(${Number(f.id)})">Delete</button>
                </td>
            </tr>`).join('');
        const sheetRows = [...l.sheets].reverse().map(s => `<tr>
                <td><a href="#/hr/union/sheets/${Number(s.id)}">${escapeHtml(s.label)}</a>${current && current.id === s.id ? ' <span class="badge badge-paid">in force today</span>' : ''}</td>
                <td>${escapeHtml(UnionPage.sheetDates(s))}</td>
                <td>${escapeHtml(s.counties || '')}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" data-write aria-label="Copy ${escapeHtml(s.label)} forward" onclick="UnionPage.copyForwardForm(${Number(s.id)})">Copy forward</button>
                    <button data-destructive data-write class="btn btn-sm btn-danger" aria-label="Delete sheet ${escapeHtml(s.label)}" onclick="UnionPage.deleteSheet(${Number(s.id)}, ${lid})">Delete</button>
                </td>
            </tr>`).join('');
        const facts = [l.union_name, l.local_number ? `Local ${l.local_number}` : '', l.trade].filter(Boolean).map(escapeHtml).join(' · ');
        return `
            <div class="page-header">
                <div><h2>${escapeHtml(l.name)}${l.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</h2>
                    <div style="font-size:12px; color:var(--text-muted);">${facts}${l.association_member ? `${facts ? ' · ' : ''}Contractor association member` : ''}</div></div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <a class="btn btn-secondary" href="#/hr/union">Back to Union Payroll</a>
                    <button class="btn btn-secondary" data-write onclick="UnionPage.localForm(${lid})">Edit Local</button>
                    <button class="btn btn-secondary" data-destructive data-write onclick="UnionPage.deleteLocal(${lid})">Delete Local</button>
                </div>
            </div>
            <section aria-labelledby="union-sheets-h" style="margin-bottom:20px;">
                <div class="settings-h-row"><h3 id="union-sheets-h" style="margin:0;font-size:14px;">Rate sheets</h3>${hint('Each sheet is in force from its date to the next sheet\'s. Copy forward makes the next one from this one, every rate included, and ends this one the day before.', 'Rate sheets')}</div>
                ${sheetRows ? `<div class="table-container"><table>
                    <thead><tr><th scope="col">Sheet</th><th scope="col">In force</th><th scope="col">Counties</th><th scope="col"></th></tr></thead>
                    <tbody>${sheetRows}</tbody></table></div>` : UnionPage._empty('No rate sheets yet.')}
                <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="UnionPage.sheetForm(${lid})">+ New Rate Sheet</button></div>
            </section>
            <section aria-labelledby="union-classes-h" style="margin-bottom:20px;">
                <div class="settings-h-row"><h3 id="union-classes-h" style="margin:0;font-size:14px;">Classifications</h3>${hint('The rows of the sheet: journeyman, foreman levels, apprentice steps, equipment groups. They stay from sheet to sheet, so an employee\'s classification survives a new sheet.', 'Classifications')}</div>
                ${classRows ? `<div class="table-container"><table>
                    <thead><tr><th scope="col">Classification</th><th scope="col">Kind</th><th scope="col" class="amount">Order</th><th scope="col"></th></tr></thead>
                    <tbody>${classRows}</tbody></table></div>` : UnionPage._empty('No classifications yet.')}
                <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="UnionPage.classForm(null, ${lid})">+ Add Classification</button></div>
            </section>
            <section aria-labelledby="union-funds-h">
                <div class="settings-h-row"><h3 id="union-funds-h" style="margin:0;font-size:14px;">Funds</h3>${hint('The columns of the sheet: health and welfare, pension, annuity, training, dues, vacation. Each says who pays it, what it is charged on and which fund office is paid; several funds can share one fund office.', 'Funds')}</div>
                ${fundRows ? `<div class="table-container"><table>
                    <thead><tr><th scope="col">Fund</th><th scope="col">Who pays</th><th scope="col">Charged on</th><th scope="col">Fund office</th><th scope="col"></th></tr></thead>
                    <tbody>${fundRows}</tbody></table></div>` : UnionPage._empty('No funds yet.')}
                <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="UnionPage.fundForm(null, ${lid})">+ Add Fund</button></div>
            </section>`;
    },

    _reloadLocal() {
        const l = UnionPage._local;
        App.navigate(l ? `#/hr/union/${Number(l.id)}` : '#/hr/union');
    },

    // ---- classifications ------------------------------------------------------
    classForm(id, localId) {
        const l = UnionPage._local || { classifications: [] };
        const c = (id && l.classifications.find(x => x.id === id)) || { name: '', kind: 'journeyman', sort_order: (l.classifications.length + 1) * 10, is_active: true };
        const kinds = Object.entries(UnionPage.KINDS).map(([k, v]) => `<option value="${k}" ${k === c.kind ? 'selected' : ''}>${v}</option>`).join('');
        openModal(id ? 'Edit Classification' : 'Add Classification', `
            <form id="union-class-form" onsubmit="UnionPage.saveClass(event, ${id ? Number(id) : 'null'}, ${Number(localId || l.id)})">
                <div class="form-grid">
                    <div class="form-group"><label for="uc-name">Name *</label>
                        <input id="uc-name" name="name" required maxlength="120" autocomplete="off" value="${escapeHtml(c.name)}"></div>
                    <div class="form-group"><label for="uc-kind">Kind</label>
                        <select id="uc-kind" name="kind">${kinds}</select></div>
                    <div class="form-group"><label for="uc-order">Order on the sheet</label>
                        <input id="uc-order" name="sort_order" type="number" step="1" value="${Number(c.sort_order)}"></div>
                    ${id ? `<div class="form-group"><label for="uc-active" style="font-weight:normal;">
                        <input type="checkbox" id="uc-active" name="is_active" style="width:auto;" ${c.is_active ? 'checked' : ''}> Active</label></div>` : ''}
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Classification</button>
                </div>
            </form>`);
    },

    async saveClass(e, id, localId) {
        e.preventDefault();
        const v = UnionPage._values(e.target);
        const body = { name: v.name, kind: v.kind, sort_order: parseInt(v.sort_order, 10) || 100 };
        if (id) body.is_active = v.is_active === 'on';
        try {
            if (id) await API.put(`/union/classifications/${Number(id)}`, body);
            else await API.post(`/union/locals/${Number(localId)}/classifications`, body);
            toast('Classification saved'); closeModal(); UnionPage._reloadLocal();
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteClass(id) {
        if (!confirm('Delete this classification? One in use is kept; mark it inactive instead.')) return;
        try { await API.del(`/union/classifications/${Number(id)}`); toast('Classification deleted'); UnionPage._reloadLocal(); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- funds -------------------------------------------------------------------
    _lookups: null,
    async _accountsAndVendors() {
        if (!UnionPage._lookups) {
            const [accounts, vendors] = await Promise.all([API.get('/accounts'), API.get('/vendors?active_only=true')]);
            UnionPage._lookups = { accounts, vendors };
        }
        return UnionPage._lookups;
    },

    _options(map, value) {
        return Object.entries(map).map(([k, v]) => `<option value="${k}" ${k === value ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('');
    },

    async fundForm(id, localId) {
        const l = UnionPage._local || { funds: [] };
        const f = (id && l.funds.find(x => x.id === id)) || {
            name: '', paid_by: 'employer', basis: 'hours_worked', percent_includes_foreman_premium: true,
            percent_includes_vacation: true, vendor_id: null, expense_account_id: null, liability_account_id: null,
            burden_routing: 'fringe_pool', association_only: false, sort_order: (l.funds.length + 1) * 10, is_active: true,
        };
        let look;
        try { look = await UnionPage._accountsAndVendors(); } catch (err) { toast(err.message, 'error'); return; }
        const acct = (sel, types) => '<option value="">None</option>' + look.accounts.filter(a => types.includes(a.account_type))
            .map(a => `<option value="${a.id}" ${String(a.id) === String(sel || '') ? 'selected' : ''}>${accountLabel(a, null, ' ')}</option>`).join('');
        const vendors = [...look.vendors];
        if (f.vendor_id && !vendors.some(v => v.id === f.vendor_id)) vendors.push({ id: f.vendor_id, name: f.vendor_name || `Vendor ${f.vendor_id}` });
        const vendorOpts = '<option value="">None</option>' + vendors.map(v => `<option value="${v.id}" ${String(v.id) === String(f.vendor_id || '') ? 'selected' : ''}>${escapeHtml(v.name)}</option>`).join('');
        const check = (name, label, on) => `<label for="uf-${name}" style="display:block; font-weight:normal;"><input type="checkbox" id="uf-${name}" name="${name}" style="width:auto;" ${on ? 'checked' : ''}> ${label}</label>`;
        openModal(id ? 'Edit Fund' : 'Add Fund', `
            <form id="union-fund-form" onsubmit="UnionPage.saveFund(event, ${id ? Number(id) : 'null'}, ${Number(localId || l.id)})">
                <div class="form-grid">
                    <div class="form-group"><label for="uf-name">Name *</label>
                        <input id="uf-name" name="name" required maxlength="120" autocomplete="off" value="${escapeHtml(f.name)}" placeholder="Health and welfare"></div>
                    <div class="form-group"><label for="uf-paid-by">Who pays</label>
                        <select id="uf-paid-by" name="paid_by">${UnionPage._options(UnionPage.PAID_BY, f.paid_by)}</select></div>
                    <div class="form-group"><label for="uf-basis">Charged on</label>
                        <select id="uf-basis" name="basis">${UnionPage._options(UnionPage.BASES, f.basis)}</select></div>
                    <div class="form-group"><label for="uf-vendor">Fund office</label>
                        <select id="uf-vendor" name="vendor_id">${vendorOpts}</select></div>
                    <div class="form-group"><label for="uf-expense">Expense account</label>
                        <select id="uf-expense" name="expense_account_id">${acct(f.expense_account_id, ['expense', 'cogs'])}</select></div>
                    <div class="form-group"><label for="uf-liability">Liability account</label>
                        <select id="uf-liability" name="liability_account_id">${acct(f.liability_account_id, ['liability'])}</select></div>
                    <div class="form-group"><label for="uf-routing">${Terms.text('Burden routing (job costing)')}</label>
                        <select id="uf-routing" name="burden_routing">${UnionPage._options({ fringe_pool: 'Fringe pool (stay in expense)', job_burden: Terms.text('Distribute to jobs as labor burden') }, f.burden_routing)}</select></div>
                    <div class="form-group"><label for="uf-order">Order on the sheet</label>
                        <input id="uf-order" name="sort_order" type="number" step="1" value="${Number(f.sort_order)}"></div>
                    <div class="form-group full-width">
                        ${check('percent_includes_foreman_premium', 'A percent counts the foreman premium', f.percent_includes_foreman_premium)}
                        ${check('percent_includes_vacation', 'A percent counts vacation pay', f.percent_includes_vacation)}
                        ${check('association_only', 'Charged only when the company belongs to the contractor association', f.association_only)}
                        ${id ? check('is_active', 'Active', f.is_active) : ''}
                    </div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Fund</button>
                </div>
            </form>`);
    },

    async saveFund(e, id, localId) {
        e.preventDefault();
        const v = UnionPage._values(e.target);
        const idOf = k => (v[k] ? Number(v[k]) : null);
        const body = {
            name: v.name, paid_by: v.paid_by, basis: v.basis,
            percent_includes_foreman_premium: v.percent_includes_foreman_premium === 'on',
            percent_includes_vacation: v.percent_includes_vacation === 'on',
            vendor_id: idOf('vendor_id'), expense_account_id: idOf('expense_account_id'), liability_account_id: idOf('liability_account_id'),
            burden_routing: v.burden_routing, association_only: v.association_only === 'on',
            sort_order: parseInt(v.sort_order, 10) || 100,
        };
        if (id) body.is_active = v.is_active === 'on';
        try {
            if (id) await API.put(`/union/funds/${Number(id)}`, body);
            else await API.post(`/union/locals/${Number(localId)}/funds`, body);
            toast('Fund saved'); closeModal(); UnionPage._reloadLocal();
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteFund(id) {
        if (!confirm('Delete this fund? One a sheet gives a rate is kept; mark it inactive instead.')) return;
        try { await API.del(`/union/funds/${Number(id)}`); toast('Fund deleted'); UnionPage._reloadLocal(); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- sheets: new, copy forward, delete -------------------------------------
    sheetForm(localId) {
        openModal('New Rate Sheet', `
            <form id="union-sheet-new" onsubmit="UnionPage.createSheet(event, ${Number(localId)})">
                <div class="form-grid">
                    <div class="form-group"><label for="usn-label">Label *</label>
                        <input id="usn-label" name="label" required maxlength="120" autocomplete="off" placeholder="June 2027 sheet"></div>
                    <div class="form-group"><label for="usn-from">In force from *</label>
                        <input id="usn-from" name="effective_from" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label for="usn-time">Starting at (time of day)</label>
                        <input id="usn-time" name="effective_from_time" type="time"></div>
                    <div class="form-group"><label for="usn-to">In force to</label>
                        <input id="usn-to" name="effective_to" type="date"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Rate Sheet</button>
                </div>
            </form>`);
    },

    async createSheet(e, localId) {
        e.preventDefault();
        const v = UnionPage._values(e.target);
        try {
            const s = await API.post(`/union/locals/${Number(localId)}/sheets`, {
                label: v.label, effective_from: v.effective_from,
                effective_from_time: v.effective_from_time || null, effective_to: v.effective_to || null,
            });
            toast('Rate sheet created'); closeModal(); App.navigate(`#/hr/union/sheets/${Number(s.id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    copyForwardForm(sheetId) {
        openModal('Copy Forward', `
            <form id="union-copy-forward" onsubmit="UnionPage.copyForward(event, ${Number(sheetId)})">
                <p style="margin-top:0; font-size:12px;">A new sheet with every wage, fund rate, extra and option of this one. This one ends the day before the new one starts, unless it already ends earlier.</p>
                <div class="form-grid">
                    <div class="form-group"><label for="ucf-from">New sheet in force from *</label>
                        <input id="ucf-from" name="effective_from" type="date" required></div>
                    <div class="form-group"><label for="ucf-time">Starting at (time of day)</label>
                        <input id="ucf-time" name="effective_from_time" type="time"></div>
                    <div class="form-group full-width"><label for="ucf-label">Label</label>
                        <input id="ucf-label" name="label" maxlength="120" autocomplete="off" placeholder="The same label as this sheet"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Copy Forward</button>
                </div>
            </form>`);
    },

    async copyForward(e, sheetId) {
        e.preventDefault();
        const v = UnionPage._values(e.target);
        try {
            const s = await API.post(`/union/sheets/${Number(sheetId)}/copy-forward`, {
                effective_from: v.effective_from, effective_from_time: v.effective_from_time || null, label: v.label || null,
            });
            toast('New sheet made from the old one'); closeModal(); App.navigate(`#/hr/union/sheets/${Number(s.id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteSheet(id, localId) {
        if (!confirm('Delete this rate sheet and every rate on it? The sheet before it runs on through its dates.')) return;
        try { await API.del(`/union/sheets/${Number(id)}`); toast('Rate sheet deleted'); App.navigate(`#/hr/union/${Number(localId)}`); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- the sheet editor ---------------------------------------------------------
    _sheet: null,
    _registry: null,

    async renderSheet(id) {
        let s, l, reg;
        try {
            s = await API.get(`/union/sheets/${Number(id)}`);
            [l, reg] = await Promise.all([API.get(`/union/locals/${Number(s.local_id)}`), API.get('/union/options')]);
        } catch (err) { return UnionPage._failed(err); }
        UnionPage._sheet = s;
        UnionPage._local = l;
        UnionPage._registry = reg.options;
        const sid = Number(s.id);
        return `
            <div class="page-header">
                <div><h2>${escapeHtml(s.label)}</h2>
                    <div style="font-size:12px; color:var(--text-muted);">${escapeHtml(l.name)} · ${escapeHtml(UnionPage.sheetDates(s))}</div></div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <a class="btn btn-secondary" href="#/hr/union/${Number(l.id)}">Back to ${escapeHtml(l.name)}</a>
                    <button class="btn btn-secondary" data-write onclick="UnionPage.copyForwardForm(${sid})">Copy Forward</button>
                </div>
            </div>
            ${UnionPage.gridHtml(s, l)}
            ${UnionPage.extrasHtml(s)}
            ${UnionPage.headerHtml(s, reg.options)}`;
    },

    // The rows the grid shows: active classifications, and inactive ones the
    // sheet still gives a wage or a rate.
    _rows(s, l) {
        const used = new Set([...s.wages.map(w => w.classification_id), ...s.cells.map(c => c.classification_id)]);
        return l.classifications.filter(c => c.is_active || used.has(c.id));
    },
    _funds(s, l) {
        const used = new Set(s.cells.map(c => c.fund_id));
        return l.funds.filter(f => f.is_active || used.has(f.id));
    },

    gridHtml(s, l) {
        const rows = UnionPage._rows(s, l);
        const funds = UnionPage._funds(s, l);
        if (!rows.length) {
            return `<section aria-labelledby="usg-h"><h3 id="usg-h" style="font-size:14px;">Wages and fund rates</h3>${UnionPage._empty('Add the local\'s classifications first; they are the rows of the sheet.')}</section>`;
        }
        const wageBy = Object.fromEntries(s.wages.map(w => [w.classification_id, w]));
        const resolved = Object.fromEntries((s.resolved || []).map(r => [r.classification_id, r]));
        const cellBy = {};
        for (const c of s.cells) cellBy[`${c.fund_id}-${c.classification_id == null ? 'all' : c.classification_id}`] = c;
        const showMore = s.cells.some(c => c.flat_amount != null || c.at_overtime_multiplier);
        // the next-step columns are an apprentice's: off the sheet until a
        // row is an apprentice step or has a next step typed
        const showAdv = rows.some(c => c.kind === 'apprentice')
            || s.wages.some(w => w.advance_after_hours != null || w.advance_to_classification_id != null);
        const advHidden = showAdv ? '' : 'hidden';
        const val = x => (x === null || x === undefined ? '' : escapeHtml(String(x)));
        const fundCell = (f, rowKey, rowName) => {
            const c = cellBy[`${f.id}-${rowKey}`] || {};
            const key = `c-${f.id}-${rowKey}`;
            return `<td class="union-cell">
                <input name="${key}-rate" type="number" step="any" min="0" inputmode="decimal" value="${val(c.rate)}" data-write
                    aria-label="${escapeHtml(UnionPage.cellName(f, rowName))}" class="union-rate">
                <div class="union-more" ${showMore ? '' : 'hidden'}>
                    <input name="${key}-flat" type="number" step="any" min="0" inputmode="decimal" value="${val(c.flat_amount)}" data-write placeholder="+ flat"
                        aria-label="${escapeHtml(UnionPage.cellName(f, rowName, 'flat'))}" class="union-rate" style="margin-top:2px;">
                    <label style="font-weight:normal; font-size:11px; display:block;"><input type="checkbox" name="${key}-ot" data-write style="width:auto;" ${c.at_overtime_multiplier ? 'checked' : ''}
                        aria-label="${escapeHtml(UnionPage.cellName(f, rowName, 'ot'))}"> OT</label>
                </div>
            </td>`;
        };
        const classOpts = (selected, except) => '<option value="">Choose</option>' + rows.filter(c => c.id !== except)
            .map(c => `<option value="${c.id}" ${String(c.id) === String(selected || '') ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('');
        const body = rows.map(c => {
            const w = wageBy[c.id] || { method: 'amount', value: '' };
            const r = resolved[c.id];
            const name = c.name;
            const cid = Number(c.id);
            const figured = w.method !== 'amount' && r ? `<span class="union-resolved">= ${formatCurrency(r.wage)}</span>` : '';
            return `<tr data-class="${cid}">
                <th scope="row" style="text-align:left; white-space:nowrap;">${escapeHtml(name)}${c.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</th>
                <td class="union-wage">
                    <div class="union-wage-how"><select name="w-${cid}-method" data-write aria-label="${escapeHtml(name)} wage: how it is figured" onchange="UnionPage.methodChanged(this, ${cid})">${UnionPage._options(UnionPage.METHODS, w.method)}</select>
                    <input name="w-${cid}-value" type="number" step="any" inputmode="decimal" value="${val(w.value)}" data-write
                        aria-label="${escapeHtml(name)} wage (${w.method === 'percent_of' ? 'percent' : 'dollars'})" class="union-rate"></div>
                    <div class="union-wage-from"><select name="w-${cid}-base" data-write aria-label="${escapeHtml(name)} wage: figured from" ${w.method === 'amount' ? 'hidden' : ''}>${classOpts(w.base_classification_id, c.id)}</select>
                    ${figured}</div>
                </td>
                <td><input name="w-${cid}-second" type="number" step="any" min="0" inputmode="decimal" value="${val(w.second_wage)}" data-write
                    aria-label="${escapeHtml(name)} shift or off-hours wage" class="union-rate"></td>
                <td class="union-adv" ${advHidden}>
                    <input name="w-${cid}-adv-hours" type="number" step="any" min="0" inputmode="decimal" value="${val(w.advance_after_hours)}" data-write
                        aria-label="${escapeHtml(name)}: hours to the next step" class="union-rate">
                    <select name="w-${cid}-adv-to" data-write aria-label="${escapeHtml(name)}: next step">${classOpts(w.advance_to_classification_id, c.id).replace('>Choose<', '>None<')}</select>
                </td>
                ${funds.map(f => fundCell(f, cid, name)).join('')}
            </tr>`;
        }).join('');
        const defaults = funds.length ? `<tr class="union-defaults">
                <th scope="row" style="text-align:left;">Every classification</th>
                <td colspan="2" class="union-defaults-note">A fund's rate here applies to each classification with none of its own.</td>
                <td class="union-adv" ${advHidden}></td>
                ${funds.map(f => fundCell(f, 'all', 'every classification')).join('')}
            </tr>` : '';
        const heads = funds.map(f => `<th scope="col" class="amount union-fund" title="${escapeHtml(UnionPage.BASES[f.basis] || f.basis)}"><div class="union-fund-head">${escapeHtml(f.name)}<br><span class="union-fund-unit">${escapeHtml(UnionPage.rateUnit(f.basis))}, ${escapeHtml(UnionPage.paidByShort(f.paid_by))}</span></div></th>`).join('');
        return `<section aria-labelledby="usg-h" style="margin-bottom:20px;">
            <div class="settings-h-row"><h3 id="usg-h" style="margin:0;font-size:14px;">Wages and fund rates</h3>${hintList('Wages and fund rates', [
                { text: 'Type the sheet as the local prints it: classifications down, funds across, wages first. A blank fund rate is none for that classification.' },
                { name: 'Wage', text: 'An amount, a percent of another classification (apprentice steps), or dollars over another (foremen). The shift wage of a row figured from another follows the same way unless you type one.' },
                { name: 'Next step', text: 'For an apprentice step: after this many hours the employee moves to the step named. The columns show when the local has an apprentice classification, or with the box under the grid.' },
                { name: 'Every classification', text: 'A fund\'s rate on this row applies to every classification without a rate of its own.' },
                { name: 'Flat part and OT', text: 'A fund made of a percent plus a flat amount per hour, and a fund charged at the overtime multiplier for one classification. Shown with the box under the grid.' },
            ])}</div>
            <form id="union-grid-form" onsubmit="UnionPage.saveGrid(event, ${Number(s.id)})">
                <div class="table-container table-container--frozen" data-page-wide>
                    <table class="table--frozen union-grid" aria-labelledby="usg-h">
                        <thead><tr>
                            <th scope="col">Classification</th>
                            <th scope="col">Wage</th>
                            <th scope="col" class="amount">Shift wage</th>
                            <th scope="col" class="union-adv" ${advHidden}>Next step after hours</th>
                            ${heads}
                        </tr></thead>
                        <tbody>${defaults}${body}</tbody>
                    </table>
                </div>
                <label for="union-show-more" style="font-weight:normal; display:block; margin:6px 0;">
                    <input type="checkbox" id="union-show-more" data-readonly-ok style="width:auto;" ${showMore ? 'checked' : ''} onchange="UnionPage.showMore(this.checked)">
                    Show each fund rate's flat part and overtime-multiplier box</label>
                <label for="union-show-adv" style="font-weight:normal; display:block; margin:6px 0;">
                    <input type="checkbox" id="union-show-adv" data-readonly-ok style="width:auto;" ${showAdv ? 'checked' : ''} onchange="UnionPage.showAdv(this.checked)">
                    Show the apprentice columns: hours to the next step, and the step</label>
                <div class="form-actions" style="justify-content:flex-start;">
                    <button type="submit" class="btn btn-primary">Save Rates</button>
                </div>
            </form>
        </section>`;
    },

    showMore(on) {
        document.querySelectorAll('#union-grid-form .union-more').forEach(el => { el.hidden = !on; });
    },

    // hidden, a row's next step stays in the form and is saved as it was
    showAdv(on) {
        document.querySelectorAll('#union-grid-form .union-adv').forEach(el => { el.hidden = !on; });
    },

    methodChanged(sel, cid) {
        const form = sel.form;
        const base = form && form.elements[`w-${cid}-base`];
        if (base) base.hidden = sel.value === 'amount';
        const value = form && form.elements[`w-${cid}-value`];
        const row = sel.closest && sel.closest('tr');
        const name = row ? row.querySelector('th').textContent.trim() : '';
        if (value) value.setAttribute('aria-label', `${name} wage (${sel.value === 'percent_of' ? 'percent' : 'dollars'})`);
    },

    async saveGrid(e, sheetId) {
        e.preventDefault();
        const s = UnionPage._sheet;
        const l = UnionPage._local;
        const classIds = UnionPage._rows(s, l).map(c => c.id);
        const fundIds = UnionPage._funds(s, l).map(f => f.id);
        const payload = UnionPage.gridPayload(UnionPage._values(e.target), classIds, fundIds);
        try {
            await API.put(`/union/sheets/${Number(sheetId)}/grid`, payload);
            const resolved = await API.get(`/union/sheets/${Number(sheetId)}/resolve`);
            toast(`Rates saved: ${resolved.length} wage${resolved.length === 1 ? '' : 's'} on the sheet`);
            App.navigate(`#/hr/union/sheets/${Number(sheetId)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- extras --------------------------------------------------------------------
    _extraRow(x, i) {
        const n = i + 1;
        return `<tr data-extra>
            <td><input name="x-${i}-name" maxlength="120" value="${escapeHtml(x.name || '')}" data-write aria-label="Extra ${n}: name" autocomplete="off"></td>
            <td><select name="x-${i}-kind" data-write aria-label="Extra ${n}: kind">${UnionPage._options(UnionPage.EXTRA_KINDS, x.kind || 'premium_per_hour')}</select></td>
            <td><input name="x-${i}-amount" type="number" step="any" min="0" inputmode="decimal" value="${x.amount == null ? '' : escapeHtml(String(x.amount))}" data-write aria-label="Extra ${n}: amount" style="width:90px; text-align:right;"></td>
            <td><input type="checkbox" name="x-${i}-taxable" data-write style="width:auto;" ${x.taxable === false ? '' : 'checked'} aria-label="Extra ${n}: taxable"></td>
        </tr>`;
    },

    extrasHtml(s) {
        const list = [...s.extras, {}];
        return `<section aria-labelledby="usx-h" style="margin-bottom:20px;">
            <div class="settings-h-row"><h3 id="usx-h" style="margin:0;font-size:14px;">Premiums and allowances</h3>${hint('Per-hour premiums for certain work (height, hazard, shift) and daily allowances such as parking or out-of-town board. Leave a name blank to remove its row.', 'Premiums and allowances')}</div>
            <form id="union-extras-form" onsubmit="UnionPage.saveExtras(event, ${Number(s.id)})">
                <div class="table-container"><table aria-labelledby="usx-h">
                    <thead><tr><th scope="col">Name</th><th scope="col">Kind</th><th scope="col" class="amount">Amount</th><th scope="col">Taxable</th></tr></thead>
                    <tbody id="union-extras-body">${list.map((x, i) => UnionPage._extraRow(x, i)).join('')}</tbody>
                </table></div>
                <div class="form-actions" style="justify-content:flex-start;">
                    <button type="button" class="btn btn-secondary" data-write onclick="UnionPage.addExtraRow()">+ Add Row</button>
                    <button type="submit" class="btn btn-primary">Save Premiums and Allowances</button>
                </div>
            </form>
        </section>`;
    },

    addExtraRow() {
        const body = document.getElementById('union-extras-body');
        if (!body) return;
        const i = body.querySelectorAll('tr[data-extra]').length;
        body.insertAdjacentHTML('beforeend', UnionPage._extraRow({}, i));
        const first = body.querySelector(`input[name="x-${i}-name"]`);
        if (first) first.focus();
    },

    // The extras form (name → value) as the API takes them; a row with no
    // name is left out.
    extrasPayload(values) {
        const out = [];
        for (let i = 0; Object.prototype.hasOwnProperty.call(values, `x-${i}-name`); i++) {
            const name = String(values[`x-${i}-name`] || '').trim();
            if (!name) continue;
            out.push({
                name,
                kind: values[`x-${i}-kind`] || 'premium_per_hour',
                amount: UnionPage._num(values[`x-${i}-amount`]) ?? '0',
                taxable: values[`x-${i}-taxable`] === 'on' || values[`x-${i}-taxable`] === true,
            });
        }
        return out;
    },

    async saveExtras(e, sheetId) {
        e.preventDefault();
        try {
            await API.put(`/union/sheets/${Number(sheetId)}/extras`, UnionPage.extrasPayload(UnionPage._values(e.target)));
            toast('Premiums and allowances saved');
            App.navigate(`#/hr/union/sheets/${Number(sheetId)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- the sheet's details and options --------------------------------------
    headerHtml(s, registry) {
        const opts = s.options || {};
        const optionHtml = (registry || []).map(o => {
            const id = `uso-${o.key}`;
            const help = hint(escapeHtml(o.help), o.label);
            if (o.kind === 'switch') {
                return `<div class="form-group full-width"><label for="${id}" style="font-weight:normal;">
                    <input type="checkbox" id="${id}" name="opt-${o.key}" style="width:auto;" ${opts[o.key] ? 'checked' : ''}> ${escapeHtml(o.label)}</label>${help}</div>`;
            }
            if (o.kind === 'number') {
                return `<div class="form-group"><label for="${id}">${escapeHtml(o.label)} ${help}</label>
                    <input id="${id}" name="opt-${o.key}" type="number" step="any" min="${Number(o.low)}" max="${Number(o.high)}" value="${opts[o.key] == null ? '' : Number(opts[o.key])}" placeholder="Off"></div>`;
            }
            const g = opts[o.key] || {};
            return `<fieldset class="form-group full-width" style="border:1px solid var(--border-color, #ccc); padding:6px 10px;">
                <legend>${escapeHtml(o.label)} ${help}</legend>
                <div class="form-grid">${(o.fields || []).map(f => `<div class="form-group"><label for="${id}-${f.key}">${escapeHtml(f.label)}</label>
                    <input id="${id}-${f.key}" name="opt-${o.key}-${f.key}" type="number" step="any" min="${Number(f.low)}" max="${Number(f.high)}" value="${g[f.key] == null ? '' : Number(g[f.key])}" placeholder="Off"></div>`).join('')}</div>
            </fieldset>`;
        }).join('');
        const time = s.effective_from_time ? String(s.effective_from_time).slice(0, 5) : '';
        return `<section aria-labelledby="ush-h">
            <h3 id="ush-h" style="font-size:14px;">Sheet details and options</h3>
            <form id="union-sheet-header" onsubmit="UnionPage.saveHeader(event, ${Number(s.id)})">
                <div class="form-grid">
                    <div class="form-group"><label for="ush-label">Label *</label>
                        <input id="ush-label" name="label" required maxlength="120" autocomplete="off" value="${escapeHtml(s.label)}"></div>
                    <div class="form-group"><label for="ush-from">In force from *</label>
                        <input id="ush-from" name="effective_from" type="date" required value="${escapeHtml(s.effective_from)}"></div>
                    <div class="form-group"><label for="ush-time">Starting at (time of day)</label>
                        <input id="ush-time" name="effective_from_time" type="time" value="${escapeHtml(time)}"></div>
                    <div class="form-group"><label for="ush-to">In force to</label>
                        <input id="ush-to" name="effective_to" type="date" value="${escapeHtml(s.effective_to || '')}"></div>
                    <div class="form-group full-width"><label for="ush-counties">Counties covered</label>
                        <input id="ush-counties" name="counties" autocomplete="off" value="${escapeHtml(s.counties || '')}"></div>
                    <div class="form-group full-width"><label for="ush-notes">Notes</label>
                        <textarea id="ush-notes" name="notes" rows="2">${escapeHtml(s.notes || '')}</textarea></div>
                </div>
                <h4 style="margin:12px 0 4px;">Options for this union ${hint('Rules of the agreement that do not fit the grid. Each is off until set here.', 'Options for this union')}</h4>
                <div class="form-grid">${optionHtml}</div>
                <div class="form-actions" style="justify-content:flex-start;">
                    <button type="button" class="btn btn-secondary" data-destructive data-write onclick="UnionPage.deleteSheet(${Number(s.id)}, ${Number(s.local_id)})">Delete Sheet</button>
                    <button type="submit" class="btn btn-primary">Save Sheet Details</button>
                </div>
            </form>
        </section>`;
    },

    async saveHeader(e, sheetId) {
        e.preventDefault();
        const v = UnionPage._values(e.target);
        const body = {
            label: v.label, effective_from: v.effective_from, effective_from_time: v.effective_from_time || null,
            effective_to: v.effective_to || null, counties: v.counties || null, notes: v.notes || null,
            options: UnionPage.optionsPayload(v, UnionPage._registry),
        };
        try {
            await API.put(`/union/sheets/${Number(sheetId)}`, body);
            toast('Sheet saved');
            App.navigate(`#/hr/union/sheets/${Number(sheetId)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- the employee form's home local and classification ----------------------
    // Shown only with Union Payroll on. `emp` is the employee being edited.
    async employeeFieldsHtml(emp) {
        if (typeof App === 'undefined' || !App.featureOn('union_payroll')) return '';
        let locals = [];
        try { locals = await API.get('/union/locals'); } catch (e) { return ''; }
        const localId = emp.union_local_id || '';
        const localOpts = '<option value="">None</option>' + locals.filter(l => l.is_active || l.id === emp.union_local_id)
            .map(l => `<option value="${l.id}" ${String(l.id) === String(localId) ? 'selected' : ''}>${escapeHtml(l.name)}</option>`).join('');
        const classOpts = localId ? await UnionPage._classOptions(localId, emp.union_classification_id) : '<option value="">None</option>';
        return `<div class="form-group"><label for="emp-union-local">Home local</label>
                <select id="emp-union-local" name="union_local_id" onchange="UnionPage.homeLocalChanged(this.value)">${localOpts}</select></div>
            <div class="form-group"><label for="emp-union-class">Union classification</label>
                <select id="emp-union-class" name="union_classification_id">${classOpts}</select></div>`;
    },

    async _classOptions(localId, selected) {
        let l;
        try { l = await API.get(`/union/locals/${Number(localId)}`); } catch (e) { return '<option value="">None</option>'; }
        return '<option value="">None</option>' + l.classifications.filter(c => c.is_active || c.id === selected)
            .map(c => `<option value="${c.id}" ${String(c.id) === String(selected || '') ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('');
    },

    async homeLocalChanged(localId) {
        const sel = document.getElementById('emp-union-class');
        if (!sel) return;
        sel.innerHTML = localId ? await UnionPage._classOptions(localId, null) : '<option value="">None</option>';
    },

    // ── Piece 2: a time entry's classification, the pay run's breakdown ──

    // The classifications a time entry may name, a group per local with
    // the employee's home local first: another of the home local's (a
    // journeyman working as foreman for a day) or one of another local's
    // (work in that local's area). The blank choice is the employee's own.
    // Pure, so tests read it.
    timeEntryClassOptions(locals, emp, selected) {
        const home = emp && emp.union_local_id;
        const own = home && (locals.find(l => l.id === home) || { classifications: [] })
            .classifications.find(c => c.id === emp.union_classification_id);
        const blank = `<option value="">${own ? `${escapeHtml(own.name)} (the employee's own)` : "The employee's own"}</option>`;
        const ordered = [...locals].sort((a, b) => (b.id === home) - (a.id === home) || String(a.name).localeCompare(String(b.name)));
        return blank + ordered.map(l => {
            const opts = (l.classifications || []).filter(c => c.is_active || c.id === selected)
                .map(c => `<option value="${c.id}" ${String(c.id) === String(selected ?? '') ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('');
            if (!opts) return '';
            const label = l.id === home ? `${l.name} (home local)` : `${l.name} (work in its area: wage from its sheet, funds to the home local)`;
            return `<optgroup label="${escapeHtml(label)}">${opts}</optgroup>`;
        }).join('');
    },

    // The time entry form's union fields, with the area on: the
    // classification and the shift or off-hours mark. Hidden until an
    // employee with a home local is chosen.
    async timeEntryFieldsHtml(emps) {
        if (typeof App === 'undefined' || !App.featureOn('union_payroll')) return '';
        let locals = [];
        try {
            const list = await API.get('/union/locals?include_inactive=false');
            locals = await Promise.all(list.map(l => API.get(`/union/locals/${l.id}`)));
        } catch (e) { return ''; }
        UnionPage._teLocals = locals;
        UnionPage._teEmps = Object.fromEntries((emps || []).map(e => [String(e.id), e]));
        return `<fieldset id="te-union" class="form-group" hidden style="grid-column:1/-1;border:0;padding:0;margin:0">
                <legend style="font-weight:600;font-size:12px">Union</legend>
                <div class="form-grid">
                    <div class="form-group"><label for="te-union-class">Union classification ${hint("The wage comes from this classification's local's sheet in force on the entry's date; the funds always go to the employee's home local.", 'Union classification')}</label>
                        <select id="te-union-class" name="union_classification_id">${UnionPage.timeEntryClassOptions(locals, null, null)}</select></div>
                    <div class="form-group"><label><input type="checkbox" id="te-union-second" name="union_second_wage" value="true"> Shift or off-hours work (the second wage)</label></div>
                </div>
            </fieldset>`;
    },

    // The employee chosen: show the union fields for one with a home local
    // and default the classification to theirs.
    timeEntryEmployeeChanged(empId) {
        const box = document.getElementById('te-union');
        if (!box) return;
        const emp = (UnionPage._teEmps || {})[String(empId)];
        const union = !!(emp && emp.union_local_id);
        box.hidden = !union;
        const sel = document.getElementById('te-union-class');
        if (sel) sel.innerHTML = UnionPage.timeEntryClassOptions(UnionPage._teLocals || [], union ? emp : null, null);
        const second = document.getElementById('te-union-second');
        if (second && !union) second.checked = false;
    },

    // The form's values as the API takes them: the classification an id or
    // null (the employee's own), the mark true or false. A form without the
    // fields (the area off) sends neither. Pure, so tests read it.
    timeEntryPayload(data) {
        if ('union_classification_id' in data) {
            data.union_classification_id = data.union_classification_id ? parseInt(data.union_classification_id, 10) : null;
        }
        if ('union_classification_id' in data || 'union_second_wage' in data) {
            data.union_second_wage = data.union_second_wage === 'true' || data.union_second_wage === true;
        }
        return data;
    },

    // The time entry list's Classification cell.
    timeEntryClassCell(en) {
        const name = en.union_classification_name ? escapeHtml(en.union_classification_name) : '';
        return name + (en.union_second_wage ? ' <span class="badge" style="font-size:9px">shift wage</span>' : '');
    },

    BASIS_WORDS: {
        hours_worked: 'hours worked',
        hours_paid: 'hours paid',
        percent_gross: 'percent of gross',
        percent_straight_rate: 'percent of straight time',
        flat_monthly: 'a month',
    },

    // A fund line's rate in words: "$10.00/hr", "5%", "$25.00 a month",
    // with a flat part "+ $0.25/hr".
    fundRateWords(f) {
        const pct = f.basis === 'percent_gross' || f.basis === 'percent_straight_rate';
        let out;
        if (pct) out = `${Number(f.rate)}%`;
        else if (f.basis === 'flat_monthly') out = `${formatCurrency(f.rate)} a month`;
        else out = `${formatCurrency(f.rate)}/hr`;
        if (f.flat_amount) out += ` + ${formatCurrency(f.flat_amount)}/hr`;
        return out;
    },

    // A fund line's base: hours, dollars for a percent, the month charged.
    fundBaseWords(f) {
        if (f.basis === 'percent_gross' || f.basis === 'percent_straight_rate') return formatCurrency(f.base);
        if (f.basis === 'flat_monthly') return f.charge_month ? `${escapeHtml(f.charge_month)}` : 'already charged this month';
        return `${Number(f.base).toFixed(2)} hrs`;
    },

    // A union stub's breakdown on the pay run (the preview before Process
    // and the run after): the hours by classification with the wage used,
    // then every fund line. '' for any other stub. Pure, so tests read it.
    payBreakdownHtml(stub, who) {
        const wages = stub.union_wages || [];
        if (!wages.length) return '';
        const name = escapeHtml(who || stub.employee_name || `Employee ${stub.employee_id}`);
        const h = v => Number(v || 0).toFixed(2);
        const wageRows = wages.map(w => `<tr>
                <td>${escapeHtml(w.classification_name)}${w.second_wage ? ' (shift wage)' : ''}</td>
                <td>${escapeHtml(w.local_name)}, ${escapeHtml(w.sheet_label)}</td>
                <td class="amount">${h(w.hours_regular)}</td><td class="amount">${h(w.hours_overtime)}</td><td class="amount">${h(w.hours_doubletime)}</td>
                <td class="amount">${formatCurrency(w.wage)}</td><td class="amount">${formatCurrency(w.amount)}</td></tr>`).join('');
        const who_ = { employer: 'Employer', member: 'Deducted after tax', taxed_then_deducted: 'Taxed as wages, then deducted' };
        const funds = stub.union_funds || [];
        const fundRows = funds.map(f => `<tr>
                <td>${escapeHtml(f.fund_name)}</td><td>${who_[f.paid_by] || escapeHtml(f.paid_by)}</td>
                <td>${escapeHtml(f.classification_name)}, ${escapeHtml(f.sheet_label)}</td>
                <td class="amount">${h(f.hours_worked)}</td><td class="amount">${h(f.hours_reported)}</td>
                <td class="amount">${UnionPage.fundBaseWords(f)}</td><td class="amount">${UnionPage.fundRateWords(f)}</td>
                <td class="amount">${f.employee_amount ? formatCurrency(f.employee_amount) : '—'}</td>
                <td class="amount">${f.employer_amount ? formatCurrency(f.employer_amount) : '—'}</td></tr>`).join('');
        return `<section class="card union-breakdown" aria-label="Union pay: ${name}" style="padding:10px 12px;margin:8px 0">
            <h4 style="margin:0 0 6px">Union pay: ${name}</h4>
            <p style="margin:0 0 6px;font-size:12px">Each entry is paid at its classification's wage on the sheet in force on its date (overtime 1.5x, double time 2x); the employee's own pay rate is not used. The funds go to the home local.</p>
            <div class="table-container"><table>
                <caption style="text-align:left;font-size:12px">Hours by classification and the wage used</caption>
                <thead><tr><th scope="col">Classification</th><th scope="col">Local, sheet</th><th scope="col" class="amount">Reg</th><th scope="col" class="amount">OT</th><th scope="col" class="amount">DT</th><th scope="col" class="amount">Wage used</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${wageRows}</tbody></table></div>
            ${funds.length ? `<div class="table-container"><table>
                <caption style="text-align:left;font-size:12px">Funds</caption>
                <thead><tr><th scope="col">Fund</th><th scope="col">Who pays</th><th scope="col">Classification, sheet</th><th scope="col" class="amount">Hours worked</th><th scope="col" class="amount">Hours reported</th><th scope="col" class="amount">Base</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Employee</th><th scope="col" class="amount">Employer</th></tr></thead>
                <tbody>${fundRows}</tbody></table></div>` : ''}
        </section>`;
    },
};

window.UnionPage = UnionPage;
