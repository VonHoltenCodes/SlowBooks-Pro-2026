/**
 * Union Payroll (#1654, piece 1): the locals, their classifications and
 * funds, and the dated rate sheets entered the way a local prints them.
 * SlowBooks Pro ships no local's numbers: each company types its own.
 *
 *   #/hr/union             the locals, and the monthly fund reports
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
    // A local is a union local or a wage determination (#1654, piece 5)
    LOCAL_KINDS: {
        union: 'Union local',
        prevailing_wage: 'Prevailing wage determination',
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
            } else if (o.kind === 'number' || o.kind === 'weekday') {
                const n = UnionPage._num(values[`opt-${o.key}`]);
                if (n !== null) out[o.key] = Number(n);
            } else if (o.kind === 'dates') {
                const days = String(values[`opt-${o.key}`] || '').split(/[\s,]+/).map(x => x.trim()).filter(Boolean);
                if (days.length) out[o.key] = days;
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
    // Every section's data is fetched before any section's HTML is built: the
    // Fund Reports and Labor Rate Sheet forms fill their selects from a
    // setTimeout, which must run after the page is on the screen, never in
    // the middle of an await while this function is still building it.
    async render() {
        let locals, certified, stubOn;
        try {
            [locals, certified, stubOn] = await Promise.all([
                API.get('/union/locals'),
                typeof CertifiedPayrollPage !== 'undefined' ? CertifiedPayrollPage.sectionHtml() : Promise.resolve(''),
                UnionPage._stubSetting(),
            ]);
        } catch (err) { return UnionPage._failed(err, ''); }
        return UnionPage.pageHtml(locals, certified, stubOn);
    },

    // The page in its order: the locals, Fund Reports (union locals only),
    // Certified Payroll, the Labor Rate Sheet (any local or determination
    // with a sheet), then the pay stub setting (union locals only). Pure but
    // for the forms' setTimeout fills.
    pageHtml(locals, certified, stubOn) {
        const unions = locals.filter(l => l.kind !== 'prevailing_wage');
        // the locals are a record list like every other (#1647): the shared
        // pager, held headings and sortable columns, in a box of its own so
        // the sections under it keep their room
        const row = l => `<tr data-id="${Number(l.id)}"${l.is_active ? '' : ' class="row--dim"'}>
                <td><a href="#/hr/union/${Number(l.id)}">${escapeHtml(l.name)}</a>${l.kind === 'prevailing_wage' ? ' <span class="badge">wage determination</span>' : ''}${l.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
                <td>${escapeHtml(l.union_name || '')}</td>
                <td>${escapeHtml(l.local_number || '')}</td>
                <td>${escapeHtml(l.trade || '')}</td>
                <td class="amount">${Number(l.member_count)}</td>
                <td class="amount">${Number(l.sheet_count)}</td>
            </tr>`;
        const rows = locals.length ? `<div class="union-list">${listViewHtml({
            id: 'union-locals',
            name: 'locals',
            columns: [{ label: 'Local', key: 'name' }, { label: 'Union', key: 'union_name' },
                { label: 'Number', key: 'local_number' }, { label: 'Trade', key: 'trade' },
                { label: 'Members', cls: 'amount', key: 'member_count' }, { label: 'Rate sheets', cls: 'amount', key: 'sheet_count' }],
            sort: { id: 'union-locals' },
            items: locals,
            row,
        })}</div>` : '';
        return `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>Union Payroll</h2>${hint('Enter each local you work under, its classifications and funds, and its wage sheet the way the local prints it. When a new sheet arrives, copy the last one forward to its start date and change what changed; the old one stays for history. SlowBooks Pro ships no local\'s rates.', 'Union Payroll')}</div>
                <div><button class="btn btn-primary" data-write onclick="UnionPage.localForm()">+ Add Local</button></div>
            </div>
            ${rows || '<div class="empty-state"><p>No locals yet. Add the local your employees belong to, then its classifications, funds and wage sheet. A shop that is not union adds the prevailing wage determination for a covered project here the same way, as the kind Prevailing wage determination.</p></div>'}
            ${unions.length ? UnionPage.fundReportFormHtml(unions) : ''}
            ${certified || ''}
            ${locals.length ? UnionPage.laborRateFormHtml(locals) : ''}
            ${unions.length ? UnionPage.stubSettingHtml(stubOn) : ''}`;
    },

    async _stubSetting() {
        try { return (await API.get('/settings')).union_stub_employer_funds !== 'false'; } catch (e) { return true; }
    },

    // The company's choice to list employer fund contributions on union pay
    // stubs (#1654), on unless turned off. A company setting, so the
    // administrator's (data-admin: the server keeps /settings for it), and a
    // write (data-write: locked in an accountant's copy). Pure.
    stubSettingHtml(on) {
        return `<section aria-labelledby="union-stub-h" style="margin-top:24px">
            <h3 id="union-stub-h" style="margin:0 0 4px;font-size:14px">Pay Stubs</h3>
            <label for="union-stub-employer" style="font-weight:normal"><input type="checkbox" id="union-stub-employer" data-write data-admin style="width:auto" ${on ? 'checked' : ''} onchange="UnionPage.saveStubSetting(this.checked)">
                Show employer fund contributions on union pay stubs</label>
            ${hint('A union pay stub lists what the company paid to each fund in its own section, marked as paid by the employer and not part of net pay. Other pay stubs never show it.', 'Show employer fund contributions on union pay stubs')}
        </section>`;
    },

    async saveStubSetting(on) {
        try {
            await API.put('/settings', { union_stub_employer_funds: on ? 'true' : 'false' });
            toast(on ? 'Union pay stubs list employer contributions' : 'Union pay stubs leave employer contributions off');
        } catch (err) { toast(err.message, 'error'); }
    },

    async localForm(id = null) {
        let l = { name: '', union_name: '', local_number: '', trade: '', notes: '', association_member: false, is_active: true, kind: 'union' };
        if (id) {
            try { l = await API.get(`/union/locals/${Number(id)}`); } catch (err) { toast(err.message, 'error'); return; }
        }
        openModal(id ? 'Edit Local' : 'Add Local', `
            <form id="union-local-form" onsubmit="UnionPage.saveLocal(event, ${id ? Number(id) : 'null'})">
                <div class="form-grid">
                    <div class="form-group"><label for="ul-name">Name *</label>
                        <input id="ul-name" name="name" required maxlength="120" autocomplete="off" value="${escapeHtml(l.name)}" placeholder="Carpenters Local 100"></div>
                    <div class="form-group"><label for="ul-kind">Kind</label>
                        <select id="ul-kind" name="kind">${Object.entries(UnionPage.LOCAL_KINDS).map(([k, v]) => `<option value="${k}" ${(l.kind || 'union') === k ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('')}</select>
                        ${hint("A prevailing wage determination is entered like a local's sheet: its classifications and wages, and its fringes as funds paid by the employer per hour. A job marked for certified payroll names the determination that governs it.", 'Kind')}</div>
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
            kind: v.kind || 'union',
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
        if (!(await askConfirm('Delete this local? A local with employees or rate sheets is kept; mark it inactive instead.', { danger: true }))) return;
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
        const classRow = c => `<tr data-id="${Number(c.id)}"${c.is_active ? '' : ' class="row--dim"'}>
                <td>${escapeHtml(c.name)}${c.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
                <td>${escapeHtml(UnionPage.KINDS[c.kind] || c.kind)}</td>
                <td class="amount">${Number(c.sort_order)}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" aria-label="Edit classification ${escapeHtml(c.name)}" onclick="UnionPage.classForm(${Number(c.id)})">Edit</button>
                    <button data-destructive data-write class="btn btn-sm btn-danger" aria-label="Delete classification ${escapeHtml(c.name)}" onclick="UnionPage.deleteClass(${Number(c.id)})">Delete</button>
                </td>
            </tr>`;
        const fundRow = f => `<tr data-id="${Number(f.id)}"${f.is_active ? '' : ' class="row--dim"'}>
                <td>${escapeHtml(f.name)}${f.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}${f.association_only ? ' <span class="badge badge-draft">association only</span>' : ''}</td>
                <td>${escapeHtml(UnionPage.PAID_BY[f.paid_by] || f.paid_by)}${f.member_chooses ? ', the member chooses' : ''}</td>
                <td>${escapeHtml(UnionPage.BASES[f.basis] || f.basis)}</td>
                <td>${escapeHtml(f.vendor_name || '')}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" aria-label="Edit fund ${escapeHtml(f.name)}" onclick="UnionPage.fundForm(${Number(f.id)})">Edit</button>
                    <button data-destructive data-write class="btn btn-sm btn-danger" aria-label="Delete fund ${escapeHtml(f.name)}" onclick="UnionPage.deleteFund(${Number(f.id)})">Delete</button>
                </td>
            </tr>`;
        const sheetRow = s => `<tr data-id="${Number(s.id)}">
                <td><a href="#/hr/union/sheets/${Number(s.id)}">${escapeHtml(s.label)}</a>${current && current.id === s.id ? ' <span class="badge badge-paid">in force today</span>' : ''}</td>
                <td>${escapeHtml(UnionPage.sheetDates(s))}</td>
                <td>${escapeHtml(s.counties || '')}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" data-write aria-label="Copy ${escapeHtml(s.label)} forward" onclick="UnionPage.copyForwardForm(${Number(s.id)})">Copy forward</button>
                    <button data-destructive data-write class="btn btn-sm btn-danger" aria-label="Delete sheet ${escapeHtml(s.label)}" onclick="UnionPage.deleteSheet(${Number(s.id)}, ${lid})">Delete</button>
                </td>
            </tr>`;
        const facts = [l.union_name, l.local_number ? `Local ${l.local_number}` : '', l.trade].filter(Boolean).map(escapeHtml).join(' · ');
        return `
            <div class="page-header">
                <div><h2>${escapeHtml(l.name)}${l.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</h2>
                    <div style="font-size:12px; color:var(--text-muted);">${facts}${l.association_member ? `${facts ? ' · ' : ''}Contractor association member` : ''}</div>
                    ${l.kind === 'prevailing_wage' ? '<p style="font-size:12px;margin:4px 0 0;">A prevailing wage determination: its classifications and wages are the determination\'s, and its fringes are the funds below (paid by the employer, per hour or a percent of the straight-time rate). Name it on a job under Certified Payroll.</p>' : ''}</div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    <a class="btn btn-secondary" href="#/hr/union">Back to Union Payroll</a>
                    <button class="btn btn-secondary" data-write onclick="UnionPage.localForm(${lid})">Edit Local</button>
                    <button class="btn btn-secondary" data-destructive data-write onclick="UnionPage.deleteLocal(${lid})">Delete Local</button>
                </div>
            </div>
            <section aria-labelledby="union-sheets-h" style="margin-bottom:20px;">
                <div class="settings-h-row"><h3 id="union-sheets-h" style="margin:0;font-size:14px;">Rate sheets</h3>${hint('Each sheet is in force from its date to the next sheet\'s. Copy forward makes the next one from this one, every rate included, and ends this one the day before.', 'Rate sheets')}</div>
                ${l.sheets.length ? UnionPage._localList('union-sheets', 'rate sheets',
                    [{ label: 'Sheet', key: 'label' }, { label: 'In force', key: 'effective_from' }, { label: 'Counties', key: 'counties' }, 'Actions'],
                    [...l.sheets].reverse(), sheetRow) : UnionPage._empty('No rate sheets yet.')}
                <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="UnionPage.sheetForm(${lid})">+ New Rate Sheet</button></div>
            </section>
            <section aria-labelledby="union-classes-h" style="margin-bottom:20px;">
                <div class="settings-h-row"><h3 id="union-classes-h" style="margin:0;font-size:14px;">Classifications</h3>${hint('The rows of the sheet: journeyman, foreman levels, apprentice steps, equipment groups. They stay from sheet to sheet, so an employee\'s classification survives a new sheet.', 'Classifications')}</div>
                ${l.classifications.length ? UnionPage._localList('union-classes', 'classifications',
                    [{ label: 'Classification', key: 'name' }, { label: 'Kind', key: 'kind' }, { label: 'Order', cls: 'amount', key: 'sort_order' }, 'Actions'],
                    l.classifications, classRow) : UnionPage._empty('No classifications yet.')}
                <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="UnionPage.classForm(null, ${lid})">+ Add Classification</button></div>
            </section>
            <section aria-labelledby="union-funds-h">
                <div class="settings-h-row"><h3 id="union-funds-h" style="margin:0;font-size:14px;">Funds</h3>${hint('The columns of the sheet: health and welfare, pension, annuity, training, dues, vacation. Each says who pays it, what it is charged on and which fund office is paid; several funds can share one fund office.', 'Funds')}</div>
                ${l.funds.length ? UnionPage._localList('union-funds', 'funds',
                    [{ label: 'Fund', key: 'name' }, { label: 'Who pays', key: 'paid_by' }, { label: 'Charged on', key: 'basis' }, { label: 'Fund office', key: 'vendor_name' }, 'Actions'],
                    l.funds, fundRow) : UnionPage._empty('No funds yet.')}
                <div style="margin-top:8px;"><button class="btn btn-sm btn-primary" data-write onclick="UnionPage.fundForm(null, ${lid})">+ Add Fund</button></div>
            </section>`;
    },

    // A local's rate sheets, classifications and funds: each a record list
    // like every other (#1647), named for its pager, in a box of its own.
    _localList(id, name, columns, items, row) {
        return `<div class="union-list">${listViewHtml({ id, name, columns, sort: { id }, items, row, labelledBy: `${id}-h` })}</div>`;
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
                        <input id="uc-order" name="sort_order" type="number" step="any" inputmode="numeric" value="${Number(c.sort_order)}"></div>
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
        const body = { name: v.name, kind: v.kind, sort_order: UnionPage._order(v.sort_order) };
        if (id) body.is_active = v.is_active === 'on';
        try {
            if (id) await API.put(`/union/classifications/${Number(id)}`, body);
            else await API.post(`/union/locals/${Number(localId)}/classifications`, body);
            toast('Classification saved'); closeModal(); UnionPage._reloadLocal();
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteClass(id) {
        if (!(await askConfirm('Delete this classification? One in use is kept; mark it inactive instead.', { danger: true }))) return;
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
            burden_routing: 'fringe_pool', association_only: false, member_chooses: false, sort_order: (l.funds.length + 1) * 10, is_active: true,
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
                        <input id="uf-order" name="sort_order" type="number" step="any" inputmode="numeric" value="${Number(f.sort_order)}"></div>
                    <div class="form-group full-width">
                        ${check('percent_includes_foreman_premium', 'A percent counts the foreman premium', f.percent_includes_foreman_premium)}
                        ${check('percent_includes_vacation', 'A percent counts vacation pay', f.percent_includes_vacation)}
                        ${check('association_only', 'Charged only when the company belongs to the contractor association', f.association_only)}
                        ${check('member_chooses', 'The member chooses (member-paid funds only): taken only for an employee who turns it on', f.member_chooses)}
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
            member_chooses: v.member_chooses === 'on',
            sort_order: UnionPage._order(v.sort_order),
        };
        if (id) body.is_active = v.is_active === 'on';
        try {
            if (id) await API.put(`/union/funds/${Number(id)}`, body);
            else await API.post(`/union/locals/${Number(localId)}/funds`, body);
            toast('Fund saved'); closeModal(); UnionPage._reloadLocal();
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteFund(id) {
        if (!(await askConfirm('Delete this fund? One a sheet gives a rate is kept; mark it inactive instead.', { danger: true }))) return;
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
        if (!(await askConfirm('Delete this rate sheet and every rate on it? The sheet before it runs on through its dates.', { danger: true }))) return;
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
                <input name="${key}-rate" type="number" step="any" inputmode="decimal" value="${val(c.rate)}" data-write
                    aria-label="${escapeHtml(UnionPage.cellName(f, rowName))}" class="union-rate">
                <div class="union-more" ${showMore ? '' : 'hidden'}>
                    <input name="${key}-flat" type="number" step="any" inputmode="decimal" value="${val(c.flat_amount)}" data-write placeholder="+ flat"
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
                    <div class="union-wage-from" ${w.method === 'amount' ? 'hidden' : ''}><select name="w-${cid}-base" data-write aria-label="${escapeHtml(name)} wage: figured from" ${w.method === 'amount' ? 'hidden' : ''}>${classOpts(w.base_classification_id, c.id)}</select>
                    ${figured}</div>
                </td>
                <td><input name="w-${cid}-second" type="number" step="any" inputmode="decimal" value="${val(w.second_wage)}" data-write
                    aria-label="${escapeHtml(name)} shift or off-hours wage" class="union-rate"></td>
                <td class="union-adv" ${advHidden}>
                    <input name="w-${cid}-adv-hours" type="number" step="any" inputmode="decimal" value="${val(w.advance_after_hours)}" data-write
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
                <div class="form-actions" style="justify-content:flex-start;">
                    <button type="submit" class="btn btn-primary">Save Rates</button>
                </div>
            </form>
            <!-- outside the form: what the grid shows is a read, never locked
                 with the form in an accountant's copy -->
            <label for="union-show-more" style="font-weight:normal; display:block; margin:6px 0;">
                <input type="checkbox" id="union-show-more" data-readonly-ok style="width:auto;" ${showMore ? 'checked' : ''} onchange="UnionPage.showMore(this.checked)">
                Show each fund rate's flat part and overtime-multiplier box</label>
            <label for="union-show-adv" style="font-weight:normal; display:block; margin:6px 0;">
                <input type="checkbox" id="union-show-adv" data-readonly-ok style="width:auto;" ${showAdv ? 'checked' : ''} onchange="UnionPage.showAdv(this.checked)">
                Show the apprentice columns: hours to the next step, and the step</label>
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
        // the "figured from" line: an amount has neither a base nor a figured wage
        const from = base && base.closest && base.closest('.union-wage-from');
        if (from) from.hidden = sel.value === 'amount';
        const value = form && form.elements[`w-${cid}-value`];
        const row = sel.closest && sel.closest('tr');
        const name = row ? row.querySelector('th').textContent.trim() : '';
        if (value) value.setAttribute('aria-label', `${name} wage (${sel.value === 'percent_of' ? 'percent' : 'dollars'})`);
    },

    // A sort order as typed: blank is the default, anything else is sent
    // as it is, so the server's sentence answers a figure that is not a
    // whole number (the box carries no browser limits, #1442). Pure.
    _order(raw) {
        const t = String(raw ?? '').trim();
        return t === '' ? 100 : Number(t);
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
            <td>${x.id ? `<input type="hidden" name="x-${i}-id" value="${Number(x.id)}">` : ''}<input name="x-${i}-name" maxlength="120" value="${escapeHtml(x.name || '')}" data-write aria-label="Extra ${n}: name" autocomplete="off"></td>
            <td><select name="x-${i}-kind" data-write aria-label="Extra ${n}: kind">${UnionPage._options(UnionPage.EXTRA_KINDS, x.kind || 'premium_per_hour')}</select></td>
            <td><input name="x-${i}-amount" type="number" step="any" inputmode="decimal" value="${x.amount == null ? '' : escapeHtml(String(x.amount))}" data-write aria-label="Extra ${n}: amount" style="width:90px; text-align:right;"></td>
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
            const id = UnionPage._num(values[`x-${i}-id`]);
            out.push({
                ...(id !== null ? { id: Number(id) } : {}),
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
            if (o.kind === 'weekday') {
                const days = (o.weekdays || []).map((d, i) => `<option value="${i + 1}" ${Number(opts[o.key]) === i + 1 ? 'selected' : ''}>${escapeHtml(d)}</option>`).join('');
                return `<div class="form-group"><label for="${id}">${escapeHtml(o.label)} ${help}</label>
                    <select id="${id}" name="opt-${o.key}"><option value="">Not set (Monday)</option>${days}</select></div>`;
            }
            if (o.kind === 'dates') {
                return `<div class="form-group full-width"><label for="${id}">${escapeHtml(o.label)} ${help}</label>
                    <textarea id="${id}" name="opt-${o.key}" rows="3" placeholder="YYYY-MM-DD, one per line">${escapeHtml((opts[o.key] || []).join('\n'))}</textarea></div>`;
            }
            if (o.kind === 'number') {
                return `<div class="form-group"><label for="${id}">${escapeHtml(o.label)} ${help}</label>
                    <input id="${id}" name="opt-${o.key}" type="number" step="any" inputmode="decimal" value="${opts[o.key] == null ? '' : Number(opts[o.key])}" placeholder="Off"></div>`;
            }
            const g = opts[o.key] || {};
            return `<fieldset class="form-group full-width" style="border:1px solid var(--border-color, #ccc); padding:6px 10px;">
                <legend>${escapeHtml(o.label)} ${help}</legend>
                <div class="form-grid">${(o.fields || []).map(f => UnionPage.optionFieldHtml(id, o, f, g)).join('')}</div>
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

    // One named number of a group option: a multiplier is a choice of the
    // pay run's buckets (1, 1.5, 2); any other is a number box. Pure.
    optionFieldHtml(id, o, f, g) {
        const fid = `${id}-${f.key}`;
        const name = `opt-${o.key}-${f.key}`;
        const val = g[f.key] == null ? '' : Number(g[f.key]);
        if (f.choices) {
            const opts = f.choices.map(c => `<option value="${Number(c)}" ${val !== '' && Number(c) === val ? 'selected' : ''}>${Number(c)}x</option>`).join('');
            return `<div class="form-group"><label for="${fid}">${escapeHtml(f.label)}</label>
                <select id="${fid}" name="${name}"><option value="">Not set</option>${opts}</select></div>`;
        }
        return `<div class="form-group"><label for="${fid}">${escapeHtml(f.label)}</label>
            <input id="${fid}" name="${name}" type="number" step="any" inputmode="decimal" value="${val}" placeholder="Off"></div>`;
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
        const localOpts = '<option value="">None</option>' + locals.filter(l => l.kind !== 'prevailing_wage' && (l.is_active || l.id === emp.union_local_id))
            .map(l => `<option value="${l.id}" ${String(l.id) === String(localId) ? 'selected' : ''}>${escapeHtml(l.name)}</option>`).join('');
        const classOpts = localId ? await UnionPage._classOptions(localId, emp.union_classification_id) : '<option value="">None</option>';
        return `<div class="form-group"><label for="emp-union-local">Home local</label>
                <select id="emp-union-local" name="union_local_id" onchange="UnionPage.homeLocalChanged(this.value)">${localOpts}</select></div>
            <div class="form-group"><label for="emp-union-class">Union classification</label>
                <select id="emp-union-class" name="union_classification_id">${classOpts}</select></div>
            <div class="form-group"><label for="emp-union-member">Union member number</label>
                <input id="emp-union-member" name="union_member_number" maxlength="40" autocomplete="off" value="${escapeHtml(emp.union_member_number || '')}">
                ${hint('The number the union or its fund office knows this member by, printed on the fund reports. Optional.', 'Union member number')}</div>
            ${await UnionPage.employeeOptionsHtml(emp)}`;
    },

    // The employee's union options (#1654): the hours toward the next
    // apprentice step, and the home local's funds the member chooses.
    async employeeOptionsHtml(emp) {
        let u = { step_hours: null, step: null, choosable_funds: [] };
        if (emp.id) {
            try { u = await API.get(`/union/employees/${Number(emp.id)}`); } catch (e) { /* the section stays empty */ }
        }
        return UnionPage.employeeOptionsFieldsHtml(u);
    },

    // Pure, so tests read it.
    employeeOptionsFieldsHtml(u) {
        const step = u.step ? `After ${Number(u.step.advance_after_hours)} hours: ${escapeHtml(u.step.advance_to || '')}.` : 'Used when the home sheet has "apprentice steps advance by hours" on.';
        const funds = (u.choosable_funds || []).map(f => `<label for="emp-union-optin-${Number(f.id)}" style="display:block;font-weight:normal;text-transform:none;letter-spacing:0;font-size:13px;">
                <input type="checkbox" id="emp-union-optin-${Number(f.id)}" name="union_optin_${Number(f.id)}" style="width:auto;" ${f.on ? 'checked' : ''}> ${escapeHtml(f.name)}</label>`).join('');
        return `<div class="form-group"><label for="emp-union-step-hours">Hours toward the next step</label>
                <input id="emp-union-step-hours" name="union_step_hours" type="number" step="any" inputmode="decimal" value="${u.step_hours == null ? '' : Number(u.step_hours)}">
                <div id="emp-union-step-words" style="font-size:11px;">${u.step ? `Next step: ${escapeHtml(u.step.advance_to || '')} after ${Number(u.step.advance_after_hours)} hours.` : 'The home classification has no next step on the sheet in force.'}</div>
                ${hint(`Each processed pay run adds the hours worked in the home classification. ${step}`, 'Hours toward the next step')}</div>
            ${funds ? `<fieldset class="form-group" style="border:0;padding:0;margin:0"><legend style="font-weight:600;font-size:12px">Funds the member chooses</legend>${funds}</fieldset>` : ''}`;
    },

    // Takes the union options out of the employee form's values (the
    // employee API does not take them) as /union/employees/<id> does; null
    // when the form has no union section. Pure, so tests read it.
    takeEmployeeExtras(data) {
        if (!('union_step_hours' in data)) return null;
        const raw = String(data.union_step_hours ?? '').trim();
        delete data.union_step_hours;
        const ids = [];
        for (const k of Object.keys(data)) {
            const m = /^union_optin_(\d+)$/.exec(k);
            if (!m) continue;
            if (data[k] === 'on' || data[k] === true) ids.push(Number(m[1]));
            delete data[k];
        }
        return { step_hours: raw === '' ? null : Number(raw), opt_in_fund_ids: ids };
    },

    async saveEmployeeExtras(empId, extras) {
        if (!extras || !empId) return;
        await API.put(`/union/employees/${Number(empId)}`, extras);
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
    //
    // An employee with no home local picks a wage determination's
    // classification, and only for a job a determination governs: `detId`
    // narrows the choices to that determination's.
    timeEntryClassOptions(locals, emp, selected, detId = null) {
        const home = emp && emp.union_local_id;
        const own = home && (locals.find(l => l.id === home) || { classifications: [] })
            .classifications.find(c => c.id === emp.union_classification_id);
        const detsOnly = !!emp && !home;
        const blank = !detsOnly ? `<option value="">${own ? `${escapeHtml(own.name)} (the employee's own)` : "The employee's own"}</option>`
            : '<option value="">None (the one chosen for the employee on the job)</option>';
        const ordered = [...locals].sort((a, b) => (b.id === home) - (a.id === home) || String(a.name).localeCompare(String(b.name)));
        return blank + ordered.map(l => {
            const opts = (l.classifications || []).filter(c => c.is_active || c.id === selected)
                .map(c => `<option value="${c.id}" ${String(c.id) === String(selected ?? '') ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('');
            if (!opts) return '';
            // piece 5: an employee with no home local picks a determination's
            // classification; a union employee never does
            if ((l.kind === 'prevailing_wage') !== detsOnly) return '';
            if (detsOnly && detId != null && l.id !== detId) return '';
            const label = l.kind === 'prevailing_wage' ? `${l.name} (wage determination: for the job it governs)`
                : l.id === home ? `${l.name} (home local)` : `${l.name} (work in its area: wage from its sheet, funds to the home local)`;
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
        // the jobs a wage determination governs (marked required, with a
        // determination named), for an employee with no home local
        UnionPage._teDetByJob = {};
        if (locals.some(l => l.kind === 'prevailing_wage')) {
            try {
                const r = await API.get('/union/certified/jobs');
                for (const j of (r && r.jobs) || []) {
                    if (j.required && j.determination_local_id) UnionPage._teDetByJob[String(j.job_id)] = j.determination_local_id;
                }
            } catch (e) { /* no job is taken as governed */ }
        }
        // the job chosen changes what an employee with no home local sees
        if (typeof setTimeout === 'function') setTimeout(() => {
            const box = document.getElementById('te-union');
            const form = box && box.closest ? box.closest('form') : null;
            if (form && form.job_id && form.job_id.addEventListener) {
                form.job_id.addEventListener('change', () => UnionPage.timeEntryEmployeeChanged(form.employee_id.value));
            }
        }, 0);
        return `<fieldset id="te-union" class="form-group" hidden style="grid-column:1/-1;border:0;padding:0;margin:0">
                <legend style="font-weight:600;font-size:12px">Union</legend>
                <div class="form-grid">
                    <div class="form-group"><label for="te-union-class">Union classification ${hint("The wage comes from this classification's local's sheet in force on the entry's date; the funds always go to the employee's home local.", 'Union classification')}</label>
                        <select id="te-union-class" name="union_classification_id" onchange="UnionPage.timeEntryContextChanged()">${UnionPage.timeEntryClassOptions(locals, null, null)}</select></div>
                    <div class="form-group"><label><input type="checkbox" id="te-union-second" name="union_second_wage" value="true"> Shift or off-hours work (the second wage)</label></div>
                </div>
                <div id="te-union-options"></div>
            </fieldset>`;
    },

    // The employee chosen (or the job): show the union fields for one with a
    // home local and default the classification to theirs. An employee with
    // no home local sees them only on a job a wage determination governs,
    // with that determination's classifications and no option fields (a
    // determination has no premiums or allowances for a worker who is not
    // union: those are the agreement's); on any other job, none at all.
    timeEntryEmployeeChanged(empId) {
        const box = document.getElementById('te-union');
        if (!box) return;
        const emp = (UnionPage._teEmps || {})[String(empId)];
        const union = !!(emp && emp.union_local_id);
        const form = box.closest ? box.closest('form') : null;
        const jobId = form && form.job_id ? String(form.job_id.value || '') : '';
        const detId = (!union && jobId && (UnionPage._teDetByJob || {})[jobId]) || null;
        box.hidden = !(union || (emp && detId));
        const sel = document.getElementById('te-union-class');
        const keep = sel && sel.value ? Number(sel.value) : null;
        // hidden: nothing to send (an employee with no home local off a
        // determination's job names no classification)
        if (sel) {
            sel.innerHTML = !union && emp && !detId ? '<option value="">None</option>'
                : UnionPage.timeEntryClassOptions(UnionPage._teLocals || [], emp || null, keep, detId);
        }
        const second = document.getElementById('te-union-second');
        if (second && !union) second.checked = false;
        UnionPage.timeEntryContextChanged();
    },

    // ── The sheet's options on the time entry form (#1654) ──────────────
    // The form asks the server what the sheets in force that day turn on
    // (/union/entry-context) and shows only those fields: the overtime
    // rule's split of the day's hours, the daily minimum, the "no employer
    // contributions" box and the premiums and allowances.

    // The options' fields for a context. `state` keeps what was ticked:
    // { byHand, noContribution, extras: Set of ids, total }. Pure.
    entryOptionsHtml(ctx, state = {}) {
        if (!ctx) return '';
        const parts = [];
        const chosen = state.extras || new Set();
        // the coding of time the employee entered: its hours are not typed here
        if (ctx.overtime_rule && !state.codingOnly) {
            const total = state.total == null ? '' : Number(state.total);
            parts.push(`<div class="form-group full-width union-rule" role="note" style="font-size:12px;margin:4px 0">
                    Overtime rule of the sheet "${escapeHtml(ctx.work_sheet ? ctx.work_sheet.label : '')}": ${escapeHtml(ctx.overtime_rule)}. Type the day's hours and the split above is filled in; change it by hand to keep your own.</div>
                <div class="form-group"><label for="te-union-total">Hours worked that day</label>
                    <input id="te-union-total" type="number" step="any" inputmode="decimal" value="${total}" aria-describedby="te-union-total-msg" oninput="UnionPage.timeEntryTotalTyped(this.value)">
                    <small id="te-union-total-msg" role="status" style="display:block;"></small></div>
                <div class="form-group"><label for="te-union-hand"><input type="checkbox" id="te-union-hand" name="union_split_by_hand" value="true" style="width:auto;" ${state.byHand ? 'checked' : ''} onchange="UnionPage.timeEntryHandChanged(this.checked)"> Split changed by hand (the rule leaves it as typed)</label></div>`);
        }
        if (ctx.daily_minimum_hours) {
            parts.push(`<p class="form-group full-width" style="font-size:12px;margin:2px 0">A day worked under ${Number(ctx.daily_minimum_hours)} hours is paid ${Number(ctx.daily_minimum_hours)} hours at straight time.</p>`);
        }
        if (ctx.no_contribution_hours) {
            parts.push(`<div class="form-group"><label for="te-union-nocontrib"><input type="checkbox" id="te-union-nocontrib" name="union_no_contribution" value="true" style="width:auto;" ${state.noContribution ? 'checked' : ''}> Deductions only, no employer contributions (such as a school day)</label></div>`);
        }
        const extras = ctx.extras || [];
        if (extras.length) {
            const kind = x => (x.kind === 'premium_per_hour' ? `${formatCurrency(x.amount)} an hour` : `${formatCurrency(x.amount)} for the day${x.taxable ? '' : ', not taxed'}`);
            parts.push(`<fieldset class="form-group full-width" style="border:0;padding:0;margin:0 0 12px"><legend style="font-weight:600;font-size:12px">Premiums and allowances</legend>
                ${extras.map(x => `<label for="te-union-extra-${Number(x.id)}" style="display:block;font-weight:normal;text-transform:none;letter-spacing:0;font-size:13px;margin:4px 0;"><input type="checkbox" id="te-union-extra-${Number(x.id)}" name="union_extra_${Number(x.id)}" value="true" style="width:auto;" ${chosen.has(Number(x.id)) ? 'checked' : ''}> ${escapeHtml(x.name)} (${kind(x)})</label>`).join('')}
                </fieldset>`);
        }
        return parts.length ? `<div class="form-grid">${parts.join('')}</div>` : '';
    },

    // The split the rule gave, for the Regular / Overtime / Double-Time
    // boxes, or null to leave them as typed (changed by hand). Pure.
    splitToFill(split, byHand) {
        if (!split || byHand) return null;
        const f = v => Number(v || 0).toFixed(2);
        return { regular_hours: f(split.regular), overtime_hours: f(split.overtime), doubletime_hours: f(split.doubletime) };
    },

    // Whether a typed hours box marks the split changed by hand: a split
    // box typed while a rule is showing does; the day's total does not.
    // Pure.
    marksByHand(fieldName, ruleShown) {
        return !!ruleShown && ['regular_hours', 'overtime_hours', 'doubletime_hours'].includes(fieldName);
    },

    _teState(form) {
        const extras = new Set();
        for (const el of form.querySelectorAll('input[name^="union_extra_"]')) {
            if (el.checked) extras.add(Number(el.name.slice('union_extra_'.length)));
        }
        const hand = form.querySelector('#te-union-hand');
        const nc = form.querySelector('#te-union-nocontrib');
        const totalBox = form.querySelector('#te-union-total');
        const typed = ['regular_hours', 'overtime_hours', 'doubletime_hours']
            .reduce((t, k) => t + (parseFloat(form[k] && form[k].value) || 0), 0);
        return {
            extras,
            codingOnly: !!(form.dataset && 'codingOnly' in form.dataset),
            byHand: !!(hand && hand.checked),
            noContribution: !!(nc && nc.checked),
            total: totalBox && totalBox.value !== '' ? Number(totalBox.value) : (typed || null),
        };
    },

    // Each change of the form asks again, and the answers can come back out
    // of order: only the newest question's answer is drawn, so a slow answer
    // for the employee or job picked before never lands on the one picked now.
    async timeEntryContextChanged() {
        const box = document.getElementById('te-union-options');
        if (!box || !box.closest) return;
        const turn = UnionPage._teTurn = (UnionPage._teTurn || 0) + 1;
        const form = box.closest('form');
        const empId = form && form.employee_id ? form.employee_id.value : '';
        const emp = (UnionPage._teEmps || {})[String(empId)];
        if (!emp || !emp.union_local_id || !form.date.value) { box.innerHTML = ''; UnionPage._teCtx = null; return; }
        const state = UnionPage._teState(form);
        const q = new URLSearchParams({ employee_id: String(emp.id), date: form.date.value });
        if (form.union_classification_id && form.union_classification_id.value) q.set('classification_id', form.union_classification_id.value);
        if (state.total != null) q.set('hours', String(state.total));
        let ctx;
        try { ctx = await API.get(`/union/entry-context?${q}`); } catch (e) { if (turn === UnionPage._teTurn) box.innerHTML = ''; return; }
        if (turn !== UnionPage._teTurn) return;
        UnionPage._teCtx = ctx;
        box.innerHTML = UnionPage.entryOptionsHtml(ctx, state);
        UnionPage._fillSplit(form, ctx.split, state.byHand);
    },

    _fillSplit(form, split, byHand) {
        const fill = UnionPage.splitToFill(split, byHand);
        if (!fill) return;
        for (const [k, v] of Object.entries(fill)) if (form[k]) form[k].value = v;
    },

    async timeEntryTotalTyped(value) {
        const box = document.getElementById('te-union-options');
        const form = box && box.closest ? box.closest('form') : null;
        if (!form) return;
        const state = UnionPage._teState(form);
        const msg = document.getElementById('te-union-total-msg');
        if (msg) msg.textContent = '';
        if (state.byHand || value === '') return;
        // the box carries no browser limits (#1442): the app says what is
        // wrong with a day's hours, and the split boxes stay as typed
        const n = Number(value);
        if (!Number.isFinite(n) || n < 0 || n > 24) {
            if (msg) msg.textContent = "A day's hours are from 0 to 24.";
            return;
        }
        const q = new URLSearchParams({ employee_id: form.employee_id.value, date: form.date.value, hours: String(n) });
        if (form.union_classification_id && form.union_classification_id.value) q.set('classification_id', form.union_classification_id.value);
        const typed = UnionPage._teTyped = (UnionPage._teTyped || 0) + 1;
        try {
            const ctx = await API.get(`/union/entry-context?${q}`);
            // the split of the hours typed last, not of a figure typed before
            if (typed === UnionPage._teTyped) UnionPage._fillSplit(form, ctx.split, false);
        } catch (e) { if (msg && typed === UnionPage._teTyped) msg.textContent = e.message; }
    },

    // A Regular / Overtime / Double-Time box typed by hand while a rule is
    // showing: the split is the user's from now on.
    timeEntrySplitTyped(input) {
        const ruleShown = !!(UnionPage._teCtx && UnionPage._teCtx.overtime_rule);
        if (!UnionPage.marksByHand(input.name, ruleShown)) return;
        const hand = document.getElementById('te-union-hand');
        if (hand) hand.checked = true;
    },

    // The mark cleared: the rule splits the day's hours again.
    timeEntryHandChanged(checked) {
        if (checked) return;
        const total = document.getElementById('te-union-total');
        if (total && total.value !== '') UnionPage.timeEntryTotalTyped(total.value);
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
        // the sheet's options (#1654): sent only when the form showed them
        for (const k of ['union_split_by_hand', 'union_no_contribution']) {
            if (k in data) data[k] = data[k] === 'true' || data[k] === true;
        }
        const extras = [];
        for (const k of Object.keys(data)) {
            const m = /^union_extra_(\d+)$/.exec(k);
            if (!m) continue;
            if (data[k] === 'true' || data[k] === true) extras.push(Number(m[1]));
            delete data[k];
        }
        if (extras.length) data.union_extra_ids = extras;
        return data;
    },

    // The union fields filled from an entry already made (#1805: the coding
    // of time an employee entered): its classification, marks and extras.
    async timeEntryShow(en) {
        UnionPage._teCtx = null;
        UnionPage.timeEntryEmployeeChanged(en.employee_id);
        const sel = document.getElementById('te-union-class');
        if (sel) {
            const now = en.union_classification_id ? String(en.union_classification_id) : '';
            sel.value = now;
            // one no longer offered (made inactive since) is kept, not cleared by a save
            if (sel.value !== now) sel.add(new Option(en.union_classification_name || now, now, true, true));
        }
        const second = document.getElementById('te-union-second');
        if (second) second.checked = !!en.union_second_wage;
        await UnionPage.timeEntryContextChanged();
        const nc = document.getElementById('te-union-nocontrib');
        if (nc) nc.checked = !!en.union_no_contribution;
        for (const x of en.union_extra_ids || []) {
            const box = document.getElementById(`te-union-extra-${Number(x)}`);
            if (box) box.checked = true;
        }
    },

    // That form's values as the API takes them. An unticked box is sent, so
    // it can be cleared; the options only when the form drew them.
    timeEntryCodingPayload(form) {
        if (!('union_classification_id' in form)) return {};
        const all = UnionPage.timeEntryPayload({ ...form });
        const data = { union_classification_id: all.union_classification_id, union_second_wage: all.union_second_wage };
        if (UnionPage._teCtx) {
            data.union_no_contribution = !!all.union_no_contribution;
            data.union_extra_ids = all.union_extra_ids || [];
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
        const wageRows = wages.map(w => w.line_kind === 'allowance' ? `<tr class="union-line--allowance">
                <td>${UnionPage.wageLineName(w)}</td>
                <td>${escapeHtml(w.local_name)}, ${escapeHtml(w.sheet_label)}</td>
                <td class="amount" colspan="3">${Number(w.days || 0)} ${Number(w.days) === 1 ? 'day' : 'days'}</td>
                <td class="amount">${formatCurrency(w.wage)}</td><td class="amount">${formatCurrency(w.amount)}</td></tr>` : `<tr${w.line_kind ? ` class="union-line--${escapeHtml(w.line_kind)}"` : ''}>
                <td>${UnionPage.wageLineName(w)}</td>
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
                <td class="amount">${UnionPage.memberAmountHtml(f)}</td>
                <td class="amount">${f.employer_amount ? formatCurrency(f.employer_amount) : '—'}</td></tr>`).join('');
        const short = funds.filter(f => f.employee_amount_figured != null);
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
            ${short.length ? `<p class="union-short" style="margin:6px 0 0;font-size:12px"><strong>Withheld short:</strong> the check did not have the net pay for every member deduction, so ${short.length === 1 ? 'one fund line was' : `${short.length} fund lines were`} brought down to what was withheld (${formatCurrency(short.reduce((t, f) => t + Number(f.employee_amount_figured) - Number(f.employee_amount), 0))} short). The fund report shows the shortfall.</p>` : ''}
        </section>`;
    },

    // A wage line's name on the breakdown (#1654): the classification for
    // hours worked; "Minimum daily hours", a premium or an allowance by
    // name for the lines the sheet's options add. Pure.
    wageLineName(w) {
        const cls = escapeHtml(w.classification_name);
        if (w.line_kind === 'minimum') return `Minimum daily hours (${cls})`;
        if (w.line_kind === 'premium') return `${escapeHtml(w.extra_name)} premium (${cls})`;
        if (w.line_kind === 'allowance') return `${escapeHtml(w.extra_name)}${w.taxable ? '' : ' (not taxed, added to net pay)'}`;
        return `${cls}${w.second_wage ? ' (shift wage)' : ''}`;
    },

    // A fund line's member amount: what was withheld, and what it figured
    // when the check was short ("$20.00 of $39.91"). Pure, so tests read it.
    memberAmountHtml(f) {
        if (f.employee_amount_figured != null) {
            return `${formatCurrency(f.employee_amount)} <span class="union-short-of">of ${formatCurrency(f.employee_amount_figured)} figured</span>`;
        }
        return f.employee_amount ? formatCurrency(f.employee_amount) : '—';
    },

    // ── Piece 3: the monthly fund report to each fund office ──────────────
    // One local, one fund office, one month, read from the processed pay
    // runs' frozen lines. The screen shows the last four of each Social
    // Security number; Print and Save CSV can carry the full numbers for an
    // administrator signed in, each read audited on the server.
    _fr: null,
    BASIS_CHOICES: {
        period_end: 'Pay periods ending in the month',
        pay_date: 'Pay dates in the month',
    },

    // The month before today's, YYYY-MM: the report a company sends next.
    lastMonth(today) {
        const [y, m] = String(today).split('-').map(Number);
        return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`;
    },

    // The report's address on the server, with what to add (full_ssn).
    // vendor_id '' is the funds with no fund office. Pure, so tests read it.
    fundReportQuery(p, extra = {}) {
        const q = new URLSearchParams({ local_id: String(p.local_id), month: p.month, basis: p.basis || 'period_end' });
        if (p.vendor_id !== '' && p.vendor_id != null) q.set('vendor_id', String(p.vendor_id));
        for (const [k, v] of Object.entries(extra)) q.set(k, String(v));
        return q.toString();
    },

    // The fund offices of a local as choices: each office with its funds
    // named, the funds with no office last. Pure, so tests read it.
    fundOfficeOptions(offices, selected) {
        return offices.map(o => {
            const value = o.vendor_id == null ? '' : String(o.vendor_id);
            const funds = o.funds.map(f => f.name).join(', ');
            return `<option value="${value}" ${value === String(selected ?? '') ? 'selected' : ''}>${escapeHtml(o.vendor_name)}${funds ? ` (${escapeHtml(funds)})` : ''}</option>`;
        }).join('');
    },

    fundReportFormHtml(locals) {
        const fr = UnionPage._fr || {};
        const active = locals.filter(l => l.is_active);
        const localId = fr.local_id || (active[0] || locals[0]).id;
        const month = fr.month || UnionPage.lastMonth(todayISO());
        const basis = fr.basis || 'period_end';
        const localOpts = locals.map(l => `<option value="${Number(l.id)}" ${l.id === localId ? 'selected' : ''}>${escapeHtml(l.name)}</option>`).join('');
        const basisOpts = Object.entries(UnionPage.BASIS_CHOICES).map(([k, v]) => `<option value="${k}" ${k === basis ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('');
        setTimeout(() => UnionPage.fundReportLocalChanged(localId, fr.vendor_id), 0);
        return `<section aria-labelledby="union-reports-h" style="margin-top:24px;">
            <div class="settings-h-row"><h3 id="union-reports-h" style="margin:0;font-size:14px;">Fund Reports</h3>${hintList('Fund Reports', [
                { text: 'The monthly report to a fund office: each member, the hours, the gross wages and every fund it collects, from the processed pay runs. Void runs are left out.' },
                { name: 'Which pay', text: 'By default a run is in the month its pay period ends in; choose pay dates if the fund office counts by the check date.' },
                { name: 'Social Security numbers', text: 'The screen shows the last four. Print and Save CSV can carry the full numbers for an administrator; each number read is recorded in the audit log.' },
                { name: 'Make Bill', text: 'A vendor bill to the fund office for what of the report no bill holds yet. The same amounts show as billed on Benefits → Remittance, so nothing is billed twice.' },
            ])}</div>
            <form id="ufr-form" onsubmit="UnionPage.showFundReport(event)" data-readonly-ok style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:6px 0 8px;">
                <div class="form-group" style="margin:0;"><label for="ufr-local">Local</label>
                    <select id="ufr-local" name="local_id" onchange="UnionPage.fundReportLocalChanged(this.value)">${localOpts}</select></div>
                <div class="form-group" style="margin:0;"><label for="ufr-office">Fund office</label>
                    <select id="ufr-office" name="vendor_id"><option value="">Loading…</option></select></div>
                <div class="form-group" style="margin:0;"><label for="ufr-month">Month</label>
                    <input id="ufr-month" name="month" type="month" required value="${escapeHtml(month)}"></div>
                <div class="form-group" style="margin:0;"><label for="ufr-basis">Pay included</label>
                    <select id="ufr-basis" name="basis">${basisOpts}</select></div>
                <button type="submit" class="btn btn-primary">Show Report</button>
            </form>
            <div id="ufr-out" aria-live="polite"></div>
        </section>`;
    },

    async fundReportLocalChanged(localId, selected) {
        const sel = document.getElementById('ufr-office');
        if (!sel) return;
        try {
            const r = await API.get(`/union/locals/${Number(localId)}/fund-offices`);
            sel.innerHTML = r.offices.length ? UnionPage.fundOfficeOptions(r.offices, selected) : '<option value="">No funds yet</option>';
        } catch (err) { toast(err.message, 'error'); }
    },

    async showFundReport(e) {
        if (e) e.preventDefault();
        const v = UnionPage._values(document.getElementById('ufr-form'));
        UnionPage._fr = { local_id: Number(v.local_id), vendor_id: v.vendor_id, month: v.month, basis: v.basis };
        const out = document.getElementById('ufr-out');
        if (!out) return;
        try {
            const rep = await API.get(`/union/fund-reports?${UnionPage.fundReportQuery(UnionPage._fr)}`);
            out.innerHTML = UnionPage.fundReportHtml(rep);
        } catch (err) {
            out.innerHTML = `<p role="alert">${escapeHtml(err.message)}</p>`;
        }
        if (typeof App !== 'undefined' && App.pageWidth) App.pageWidth();
    },

    // The report on the screen: who and when above, the frozen table of
    // members (the member's name stays in view across the fund columns),
    // the shortfalls, what is billed, and the buttons. Pure, so tests read it.
    fundReportHtml(rep) {
        const h = v => (v == null ? '' : Number(v).toFixed(2));
        const money = v => (v ? formatCurrency(v) : '');
        const nHours = Math.max(1, rep.hours_columns.length);
        const hoursHeads = rep.hours_columns.length
            ? rep.hours_columns.map(g => `<th scope="col" class="amount">${escapeHtml(g.title)}</th>`).join('')
            : '<th scope="col" class="amount">Hours reported</th>';
        const fundHeads = rep.columns.map(c => `<th scope="col" class="amount">${escapeHtml(c.name)}</th>`).join('');
        const pad = n => '<td></td>'.repeat(n);
        const body = rep.rows.map(r => {
            const sub = r.kind === 'subtotal';
            const reported = (r.hours_reported.length ? r.hours_reported : [null]).map(x => `<td class="amount">${h(x)}</td>`).join('');
            return `<tr class="${sub ? 'ufr-subtotal' : ''}${r.short && !sub ? ' ufr-short' : ''}" ${sub ? 'style="font-weight:600"' : ''}>
                <th scope="row" style="text-align:left;">${escapeHtml(r.name)}${r.short && !sub ? ' <span class="badge badge-overdue" title="Withheld short">short</span>' : ''}</th>
                <td>${sub ? '' : (r.ssn_masked ? escapeHtml(r.ssn_masked) : 'not on file')}</td>
                <td>${sub ? '' : escapeHtml(r.member_number || '')}</td>
                <td>${escapeHtml(r.classification)}</td>
                <td class="amount">${h(r.hours_worked)}</td>${reported}
                <td class="amount">${formatCurrency(r.wages)}</td>
                ${r.amounts.map(a => `<td class="amount">${money(a)}</td>`).join('')}
                <td class="amount">${formatCurrency(r.total)}</td>
            </tr>`;
        }).join('');
        const totalsReported = (rep.hours_reported_totals.length ? rep.hours_reported_totals : [null]).map(x => `<td class="amount">${h(x)}</td>`).join('');
        const foot = `
            <tr><th scope="row" style="text-align:left;">Rate</th>${pad(4 + nHours + 1)}${rep.columns.map(c => `<td class="amount">${escapeHtml(c.rate_words)}</td>`).join('')}<td></td></tr>
            <tr><th scope="row" style="text-align:left;">Who pays</th>${pad(4 + nHours + 1)}${rep.columns.map(c => `<td class="amount">${escapeHtml(c.paid_by_words)}</td>`).join('')}<td></td></tr>
            <tr style="font-weight:600"><th scope="row" style="text-align:left;">Totals (${Number(rep.members)} member${rep.members === 1 ? '' : 's'})</th>${pad(3)}
                <td class="amount">${h(rep.total_hours_worked)}</td>${totalsReported}
                <td class="amount">${formatCurrency(rep.total_wages)}</td>
                ${rep.columns.map(c => `<td class="amount">${formatCurrency(c.total)}</td>`).join('')}
                <td class="amount">${formatCurrency(rep.total_due)}</td></tr>`;
        const runs = rep.runs.length
            ? rep.runs.map(r => `<a href="#/payroll/${Number(r.id)}">${escapeHtml(formatDate(r.period_start))} to ${escapeHtml(formatDate(r.period_end))}, paid ${escapeHtml(formatDate(r.pay_date))}</a>`).join('; ')
            : 'none';
        const shorts = rep.shortfalls.length ? `<div class="ufr-shortfalls" style="margin:8px 0;font-size:12px;"><strong>Withheld short.</strong> The check did not have the net pay for every member deduction:
                <ul style="margin:4px 0 0 18px;padding:0;">${rep.shortfalls.map(x => `<li>${escapeHtml(x.employee_name)}, ${escapeHtml(x.fund_name)} (${escapeHtml(x.classification_name)}), paid ${escapeHtml(formatDate(x.pay_date))}: ${formatCurrency(x.withheld)} withheld of ${formatCurrency(x.figured)}, ${formatCurrency(x.short)} short</li>`).join('')}</ul></div>` : '';
        const grid = rep.rows.length ? `<div class="table-container table-container--frozen" data-page-wide>
                <table class="table--frozen" aria-label="Fund report: ${escapeHtml(rep.vendor_name)}, ${escapeHtml(rep.month_words)}">
                    <thead><tr><th scope="col">Member</th><th scope="col">Social Security no.</th><th scope="col">Member no.</th><th scope="col">Classification</th><th scope="col" class="amount">Hours worked</th>${hoursHeads}<th scope="col" class="amount">Gross wages</th>${fundHeads}<th scope="col" class="amount">Total</th></tr></thead>
                    <tbody>${body}</tbody>
                    <tfoot>${foot}</tfoot>
                </table></div>` : `<p>No processed pay for these funds in ${escapeHtml(rep.month_words)}.</p>`;
        const q = UnionPage.fundReportQuery({ local_id: rep.local_id, vendor_id: rep.vendor_id ?? '', month: rep.month, basis: rep.basis });
        const qFull = UnionPage.fundReportQuery({ local_id: rep.local_id, vendor_id: rep.vendor_id ?? '', month: rep.month, basis: rep.basis }, { full_ssn: true });
        const account = rep.vendor_id != null ? `<button type="button" class="btn btn-sm btn-secondary" data-write onclick="UnionPage.accountNumberForm(${Number(rep.local_id)}, ${Number(rep.vendor_id)})">Edit account number</button>` : '';
        return `<div class="ufr-report">
            <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:6px;font-size:13px;">
                <div><strong>${escapeHtml(rep.local_name)}</strong> → <strong>${escapeHtml(rep.vendor_name)}</strong>, ${escapeHtml(rep.month_words)}
                    <div style="font-size:12px;color:var(--text-muted);">Pay included: ${escapeHtml(rep.basis_words)} · Employer account number: ${escapeHtml(rep.account_number || 'not set')} ${account}</div>
                    ${rep.no_office_note ? `<div style="font-size:12px;">${escapeHtml(rep.no_office_note)}</div>` : ''}</div>
                <div style="font-size:15px;"><strong>Total due ${formatCurrency(rep.total_due)}</strong></div>
            </div>
            <div style="font-size:12px;margin-bottom:6px;">Pay runs included: ${runs}</div>
            ${grid}
            ${rep.hours_columns.length > 1 ? `<div class="ufr-hours-key" style="font-size:12px;margin:6px 0;"><p style="margin:0;">These funds count hours differently (a fund on hours paid counts overtime at its multiplier), so each way has an Hours reported column of its own:</p><ul style="margin:2px 0 0 18px;padding:0;">${rep.hours_columns.map(g => `<li>${escapeHtml(g.key || g.title)}</li>`).join('')}</ul></div>` : ''}
            ${shorts}
            ${UnionPage.fundBillingHtml(rep)}
            <div class="form-actions" style="justify-content:flex-start;flex-wrap:wrap;">
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/fund-reports/print?${q}','_blank')">Print</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/fund-reports/print?${qFull}','_blank')">Print with full SSNs</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/fund-reports/pdf?${q}','_blank')">Save PDF</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/fund-reports/pdf?${qFull}','_blank')">Save PDF with full SSNs</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/fund-reports/csv?${q}','_blank')">Save CSV</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/fund-reports/csv?${qFull}','_blank')">Save CSV with full SSNs</button>
            </div>
        </div>`;
    },

    // What of the report a bill holds, with links, and Make Bill while some
    // is left. A report whose amounts cannot be billed exactly says why.
    // Pure, so tests read it.
    fundBillingHtml(rep) {
        const b = rep.billing;
        if (!rep.rows.length) return '';
        const links = b.bills.map(x => `<a href="#/bills/${Number(x.bill_id)}">${escapeHtml(x.bill_number)}</a> (${formatCurrency(x.amount)})`).join(', ');
        const parts = [];
        if (b.problem) parts.push(`<p role="note" style="margin:4px 0;">${escapeHtml(b.problem)}</p>`);
        if (b.bills.length) parts.push(`<p style="margin:4px 0;">${b.unbilled > 0.004 ? 'Part billed' : 'Already billed'}: ${links}.</p>`);
        if (rep.vendor_id == null) {
            parts.push('<p style="margin:4px 0;">Set a fund office on these funds to bill them.</p>');
        } else if (!b.problem && b.unbilled > 0.004) {
            parts.push(`<button type="button" class="btn btn-primary" data-write onclick="UnionPage.makeFundBill()">Make Bill for ${formatCurrency(b.unbilled)}</button>`);
        }
        return `<div class="ufr-billing" style="margin:8px 0;font-size:13px;">${parts.join('')}</div>`;
    },

    async makeFundBill() {
        const fr = UnionPage._fr;
        if (!fr || fr.vendor_id === '') return;
        if (!(await askConfirm('Make a vendor bill to the fund office for what of this report is not billed yet?'))) return;
        try {
            const r = await API.post('/union/fund-reports/bill', { local_id: fr.local_id, vendor_id: Number(fr.vendor_id), month: fr.month, basis: fr.basis });
            toast(`Bill ${r.bill_number} made for ${formatCurrency(r.total)}`);
        } catch (err) { toast(err.message, 'error'); }
        UnionPage.showFundReport();
    },

    async accountNumberForm(localId, vendorId) {
        let offices;
        try { offices = (await API.get(`/union/locals/${Number(localId)}/fund-offices`)).offices; } catch (err) { toast(err.message, 'error'); return; }
        const o = offices.find(x => x.vendor_id === vendorId) || { vendor_name: '', account_number: '' };
        openModal('Employer Account Number', `
            <form id="ufr-account-form" onsubmit="UnionPage.saveAccountNumber(event, ${Number(localId)}, ${Number(vendorId)})">
                <div class="form-group"><label for="ufr-account">The company's account number with ${escapeHtml(o.vendor_name)} for this local</label>
                    <input id="ufr-account" name="account_number" maxlength="60" autocomplete="off" value="${escapeHtml(o.account_number || '')}">
                    ${hint("Printed on this fund office's reports. Left blank, the fund office vendor's own Account number is used.", 'Employer account number')}</div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Account Number</button>
                </div>
            </form>`);
    },

    async saveAccountNumber(e, localId, vendorId) {
        e.preventDefault();
        const v = UnionPage._values(e.target);
        try {
            await API.put(`/union/locals/${Number(localId)}/fund-offices/${Number(vendorId)}`, { account_number: v.account_number || null });
            toast('Account number saved');
            closeModal();
            UnionPage.showFundReport();
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- the labor rate sheet for change orders (piece 4) ------------------
    // The loaded hourly rate a general contractor asks for, by
    // classification, at straight time, time and a half and double time,
    // from a rate sheet and one of the company's burden setups. Figured on
    // the server (app/services/union_labor_rate.py); this draws it.
    _lr: null,
    LR_GL_BASES: { wages: 'Wages', wages_fringes: 'Wages and union fringes' },
    LR_PROFIT_BASES: { subtotal: 'The subtotal', subtotal_overhead: 'The subtotal and overhead' },
    LR_ADDED_KINDS: { per_hour: 'Dollars per hour', percent: 'Percent' },
    LR_ADDED_BASES: { base_wage: 'Base wage', wages_fringes: 'Wages and fringes', subtotal: 'Subtotal so far' },
    LR_TAXES: [
        ['ss_percent', 'Social Security'],
        ['medicare_percent', 'Medicare'],
        ['futa_percent', 'Federal unemployment (FUTA)'],
        ['suta_percent', 'State unemployment (SUTA)'],
    ],

    // The sheet's address on the server: the rate sheet, the setup, each
    // classification chosen (repeated) and the heading's words. Pure, so
    // tests read it.
    laborRateQuery(p) {
        const q = new URLSearchParams();
        if (p.sheet_id) q.set('sheet_id', String(p.sheet_id));
        else if (p.local_id) q.set('local_id', String(p.local_id));
        if (p.setup_id) q.set('setup_id', String(p.setup_id));
        for (const c of p.class_ids || []) q.append('class_ids', String(c));
        for (const k of ['prepared_for', 'project', 'local_words', 'trade_words']) {
            const v = UnionPage._num(p[k]);
            if (v !== null) q.set(k, v);
        }
        return q.toString();
    },

    // A local's sheets as choices, newest first, the one in force today
    // marked (and chosen unless another is). Pure, so tests read it.
    laborSheetOptions(sheets, inForceId, selected) {
        const pick = selected != null && selected !== '' ? Number(selected) : inForceId;
        return [...sheets].reverse().map(s => `<option value="${Number(s.id)}" ${Number(s.id) === Number(pick) ? 'selected' : ''}>${escapeHtml(s.label)}${Number(s.id) === Number(inForceId) ? ' (in force today)' : ''}</option>`).join('');
    },

    // The classifications a sheet gives a wage, as boxes: active ones
    // ticked. Pure, so tests read it.
    laborClassBoxes(classes, resolvedIds) {
        const has = new Set((resolvedIds || []).map(Number));
        const rows = classes.filter(c => has.has(Number(c.id)));
        if (!rows.length) return UnionPage._empty('This sheet gives no classification a wage.');
        return rows.map(c => `<label style="font-weight:normal;margin-right:12px;white-space:nowrap;"><input type="checkbox" name="lr-class" value="${Number(c.id)}" style="width:auto;" ${c.is_active ? 'checked' : ''}> ${escapeHtml(c.name)}${c.is_active ? '' : ' (inactive)'}</label>`).join('');
    },

    laborSetupOptions(setups, selected) {
        if (!setups.length) return '<option value="">Starting figures (no setup saved)</option>';
        const pick = selected != null && selected !== '' ? Number(selected) : (setups.find(s => s.is_default) || setups[0]).id;
        return setups.map(s => `<option value="${Number(s.id)}" ${Number(s.id) === Number(pick) ? 'selected' : ''}>${escapeHtml(s.name)}${s.is_default ? ' (default)' : ''}</option>`).join('');
    },

    laborRateFormHtml(locals) {
        const lr = UnionPage._lr || {};
        const active = locals.filter(l => l.is_active);
        // a union local first: a wage determination can sort ahead of it
        const union = active.filter(l => l.kind !== 'prevailing_wage');
        const localId = lr.local_id || (union[0] || active[0] || locals[0]).id;
        const localOpts = locals.map(l => `<option value="${Number(l.id)}" ${l.id === localId ? 'selected' : ''}>${escapeHtml(l.name)}</option>`).join('');
        setTimeout(() => UnionPage.laborLocalChanged(localId, lr.sheet_id), 0);
        setTimeout(() => UnionPage.laborLoadSetups(lr.setup_id), 0);
        const v = k => escapeHtml(lr[k] || '');
        return `<section aria-labelledby="union-labor-h" style="margin-top:24px;">
            <div class="settings-h-row"><h3 id="union-labor-h" style="margin:0;font-size:14px;">Labor Rate Sheet</h3>${hintList('Labor Rate Sheet', [
                { text: 'The loaded hourly rate a general contractor asks for, to price change orders and extra work: by classification, at straight time, time and a half and double time.' },
                { name: 'From', text: 'The wages and union fringes come from the rate sheet you choose (the one in force today by default). Only funds the employer pays are a cost; vacation and other funds taxed as wages are shown under the base wage. A flat monthly fund is listed under the table, not in the hourly rate.' },
                { name: 'Setups', text: 'Payroll taxes, workers\' compensation, liability insurance, your own added lines, overhead and profit are your figures, saved as a setup: one per general contractor or per year. Every percent is yours to type; the taxes start from what pay runs use.' },
                { name: 'Without a union', text: 'A shop that is not union quotes from a prevailing wage determination the same way: its wages, and its fringes as the employer\'s cost. A local or determination with wages and no funds still gives a sheet: wage, taxes, insurance, overhead and profit.' },
            ])}</div>
            <form id="lr-form" onsubmit="UnionPage.showLaborRate(event)" data-readonly-ok style="margin:6px 0 8px;">
                <div style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;">
                    <div class="form-group" style="margin:0;"><label for="lr-local">${locals.some(l => l.kind === 'prevailing_wage') ? 'Local or wage determination' : 'Local'}</label>
                        <select id="lr-local" name="local_id" onchange="UnionPage.laborLocalChanged(this.value)">${localOpts}</select></div>
                    <div class="form-group" style="margin:0;"><label for="lr-sheet">Rate sheet</label>
                        <select id="lr-sheet" name="sheet_id" onchange="UnionPage.laborSheetChanged(this.value)"><option value="">Loading…</option></select></div>
                    <div class="form-group" style="margin:0;"><label for="lr-setup">Setup</label>
                        <select id="lr-setup" name="setup_id"><option value="">Loading…</option></select></div>
                    <button type="button" class="btn btn-sm btn-secondary" data-write onclick="UnionPage.laborSetupForm(document.getElementById('lr-setup').value)">Edit Setup</button>
                    <button type="button" class="btn btn-sm btn-secondary" data-write onclick="UnionPage.laborSetupForm(null)">+ New Setup</button>
                </div>
                <fieldset style="border:0;padding:0;margin:8px 0 0;"><legend style="font-size:13px;font-weight:600;">Classifications</legend>
                    <div id="lr-classes">Loading…</div></fieldset>
                <div id="lr-last" style="font-size:12px;color:var(--text-muted);margin-top:4px;"></div>
                <div style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin-top:8px;">
                    <div class="form-group" style="margin:0;"><label for="lr-local-words">Local as printed</label>
                        <input id="lr-local-words" name="local_words" maxlength="200" autocomplete="off" value="${v('local_words')}" placeholder="The local's union and number"></div>
                    <div class="form-group" style="margin:0;"><label for="lr-trade-words">Trade as printed</label>
                        <input id="lr-trade-words" name="trade_words" maxlength="200" autocomplete="off" value="${v('trade_words')}" placeholder="The local's trade"></div>
                    <div class="form-group" style="margin:0;"><label for="lr-for">Prepared for</label>
                        <input id="lr-for" name="prepared_for" maxlength="200" autocomplete="off" value="${v('prepared_for')}" placeholder="The setup's, when blank"></div>
                    <div class="form-group" style="margin:0;"><label for="lr-project">Project</label>
                        <input id="lr-project" name="project" maxlength="200" autocomplete="off" value="${v('project')}"></div>
                    <button type="submit" class="btn btn-primary">Show Sheet</button>
                </div>
            </form>
            <div id="lr-out" aria-live="polite"></div>
        </section>`;
    },

    _lrLocal: null,
    _lrSetups: [],

    async laborLocalChanged(localId, selected) {
        const sel = document.getElementById('lr-sheet');
        if (!sel) return;
        try {
            const [l, current] = await Promise.all([
                API.get(`/union/locals/${Number(localId)}`),
                API.get(`/union/locals/${Number(localId)}/in-force?on=${todayISO()}`),
            ]);
            UnionPage._lrLocal = l;
            sel.innerHTML = l.sheets.length ? UnionPage.laborSheetOptions(l.sheets, current ? current.id : null, selected) : '<option value="">No rate sheets yet</option>';
            await UnionPage.laborSheetChanged(sel.value);
        } catch (err) { toast(err.message, 'error'); }
    },

    async laborSheetChanged(sheetId) {
        const box = document.getElementById('lr-classes');
        if (!box) return;
        if (!sheetId) { box.innerHTML = UnionPage._empty('Add a rate sheet to this local first.'); return; }
        try {
            const s = await API.get(`/union/sheets/${Number(sheetId)}`);
            const l = UnionPage._lrLocal;
            box.innerHTML = UnionPage.laborClassBoxes(l ? l.classifications : [], s.resolved.map(r => r.classification_id));
        } catch (err) { box.innerHTML = `<p role="alert">${escapeHtml(err.message)}</p>`; }
    },

    async laborLoadSetups(selected) {
        const sel = document.getElementById('lr-setup');
        if (!sel) return;
        try {
            UnionPage._lrSetups = await API.get('/union/labor-rate/setups');
            sel.innerHTML = UnionPage.laborSetupOptions(UnionPage._lrSetups, selected);
            UnionPage.laborShowLast();
            sel.onchange = () => UnionPage.laborShowLast();
        } catch (err) { toast(err.message, 'error'); }
    },

    // Which rate sheet the chosen setup was last printed from.
    laborLastWords(setup) {
        if (!setup || !setup.last_sheet_label) return '';
        const when = setup.last_printed_at ? `, ${formatDate(String(setup.last_printed_at).slice(0, 10))}` : '';
        return `This setup was last printed from "${setup.last_sheet_label}" of ${setup.last_local_name || 'a local'}${when}.`;
    },

    laborShowLast() {
        const out = document.getElementById('lr-last');
        const sel = document.getElementById('lr-setup');
        if (!out || !sel) return;
        const s = UnionPage._lrSetups.find(x => String(x.id) === String(sel.value));
        out.textContent = UnionPage.laborLastWords(s);
    },

    _lrParams() {
        const form = document.getElementById('lr-form');
        const v = UnionPage._values(form);
        const classIds = [...form.querySelectorAll('input[name="lr-class"]')].filter(el => el.checked).map(el => Number(el.value));
        return {
            local_id: Number(v.local_id), sheet_id: v.sheet_id ? Number(v.sheet_id) : null,
            setup_id: v.setup_id ? Number(v.setup_id) : null, class_ids: classIds,
            prepared_for: v.prepared_for, project: v.project, local_words: v.local_words, trade_words: v.trade_words,
        };
    },

    // Whether a labor rate sheet is drawn on the page now.
    laborSheetShown() {
        const out = document.getElementById('lr-out');
        return !!(out && out.querySelector && out.querySelector('.lr-sheet'));
    },

    async showLaborRate(e) {
        if (e) e.preventDefault();
        const p = UnionPage._lrParams();
        UnionPage._lr = p;
        const out = document.getElementById('lr-out');
        if (!out) return;
        if (!p.class_ids.length) { out.innerHTML = '<p role="alert">Tick at least one classification.</p>'; return; }
        try {
            const rep = await API.get(`/union/labor-rate?${UnionPage.laborRateQuery(p)}`);
            out.innerHTML = UnionPage.laborRateHtml(rep, UnionPage.laborRateQuery(p));
        } catch (err) {
            out.innerHTML = `<p role="alert">${escapeHtml(err.message)}</p>`;
        }
    },

    // The sheet on the screen: the totals by classification, then a table
    // per classification with its lines down and the three columns across
    // (four columns however many classifications, so it never needs the
    // wide page), the monthly funds' notes and the buttons. Pure, so tests
    // read it.
    laborRateHtml(rep, query) {
        const heads = rep.columns.map(c => `<th scope="col" class="amount">${escapeHtml(c.title)}</th>`).join('');
        const summary = rep.blocks.map(b => `<tr><th scope="row" style="text-align:left;">${escapeHtml(b.classification)}</th>${b.total.map(a => `<td class="amount">${formatCurrency(a)}</td>`).join('')}</tr>`).join('');
        const strong = new Set(['subtotal', 'total']);
        const blocks = rep.blocks.map(b => `<div class="table-container" style="margin-top:10px;"><table aria-label="Labor rate, ${escapeHtml(b.classification)}">
                <thead><tr><th scope="col">${escapeHtml(b.classification)}</th>${heads}</tr></thead>
                <tbody>${b.lines.map(ln => `<tr class="lr-${escapeHtml(ln.kind)}" ${strong.has(ln.kind) ? 'style="font-weight:600"' : ''}>
                    <th scope="row" style="text-align:left;font-weight:inherit;">${escapeHtml(ln.label)}${ln.words ? `<div style="font-size:11px;color:var(--text-muted);font-weight:normal;">${escapeHtml(ln.words)}</div>` : ''}</th>
                    ${ln.amounts.map(a => `<td class="amount">${formatCurrency(a)}</td>`).join('')}</tr>`).join('')}</tbody>
            </table></div>`).join('');
        const notes = rep.monthly_notes.map(n => `<p style="font-size:12px;margin:4px 0;">${escapeHtml(n.text)}</p>`).join('');
        const facts = [rep.determination ? `Wage determination: ${rep.local_words}` : rep.local_words, rep.trade_words].filter(Boolean).map(escapeHtml).join(' · ');
        const forWho = [rep.prepared_for ? `Prepared for ${escapeHtml(rep.prepared_for)}` : '', rep.project ? `Project: ${escapeHtml(rep.project)}` : ''].filter(Boolean).join(' · ');
        const q = query || UnionPage.laborRateQuery({ sheet_id: rep.sheet_id, setup_id: rep.setup_id, class_ids: rep.blocks.map(b => b.classification_id), prepared_for: rep.prepared_for, project: rep.project, local_words: rep.local_words, trade_words: rep.trade_words });
        return `<div class="lr-sheet">
            <div style="font-size:13px;margin-bottom:6px;"><strong>${facts}</strong>
                <div style="font-size:12px;color:var(--text-muted);">Rate sheet "${escapeHtml(rep.sheet_label)}", in force ${escapeHtml(rep.dates_words)} · Setup: ${escapeHtml(rep.setup_name)}${forWho ? ` · ${forWho}` : ''}</div></div>
            <div class="table-container"><table aria-label="Hourly rates by classification">
                <thead><tr><th scope="col">Classification</th>${heads}</tr></thead>
                <tbody>${summary}</tbody></table></div>
            ${blocks}
            ${notes}
            <div class="form-actions" style="justify-content:flex-start;flex-wrap:wrap;">
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/labor-rate/print?${q}','_blank')">Print</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/labor-rate/pdf?${q}','_blank')">Save PDF</button>
                <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/labor-rate/csv?${q}','_blank')">Save CSV</button>
            </div>
        </div>`;
    },

    // ---- a setup -----------------------------------------------------------
    _lrExtraRow(x, i) {
        const kinds = Object.entries(UnionPage.LR_ADDED_KINDS).map(([k, v]) => `<option value="${k}" ${x.kind === k ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('');
        const bases = Object.entries(UnionPage.LR_ADDED_BASES).map(([k, v]) => `<option value="${k}" ${x.base === k ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('');
        return `<tr data-lr-extra="${i}">
            <td><input name="x-${i}-name" maxlength="120" autocomplete="off" aria-label="Added line ${i + 1}, name" value="${escapeHtml(x.name || '')}"></td>
            <td><select name="x-${i}-kind" aria-label="Added line ${i + 1}, dollars or percent">${kinds}</select></td>
            <td><input name="x-${i}-amount" inputmode="decimal" aria-label="Added line ${i + 1}, amount" value="${x.amount != null ? escapeHtml(String(x.amount)) : ''}" style="width:90px;"></td>
            <td><select name="x-${i}-base" aria-label="Added line ${i + 1}, percent of">${bases}</select></td>
            <td><input type="checkbox" name="x-${i}-scales" style="width:auto;" aria-label="Added line ${i + 1}, scales with the overtime multiplier" ${x.scales ? 'checked' : ''}></td>
            <td><button type="button" class="btn btn-sm btn-secondary" aria-label="Remove added line ${i + 1}" onclick="this.closest('tr').remove()">Remove</button></td>
        </tr>`;
    },

    addLaborExtraRow() {
        const body = document.getElementById('lr-extra-body');
        if (!body) return;
        const i = UnionPage._lrExtraSeq++;
        body.insertAdjacentHTML('beforeend', UnionPage._lrExtraRow({ kind: 'per_hour', base: 'base_wage', scales: false }, i));
    },

    // The setup form (name → value) as the API takes it. The workers'
    // compensation override of a classification is sent when its percent
    // is typed; an added line when its name is. Pure, so tests read it.
    laborSetupPayload(values, classIds) {
        const get = k => (Object.prototype.hasOwnProperty.call(values, k) ? values[k] : '');
        const on = k => get(k) === 'on' || get(k) === true;
        const num = k => UnionPage._num(get(k));
        const body = {
            name: String(get('name')).trim(),
            prepared_for: num('prepared_for'),
            is_default: on('is_default'),
            wc_include_overtime_premium: on('wc_include_overtime_premium'),
            gl_base: get('gl_base') || 'wages',
            profit_base: get('profit_base') || 'subtotal',
            notes: num('notes'),
        };
        for (const k of ['ss_percent', 'medicare_percent', 'futa_percent', 'suta_percent', 'wc_percent', 'gl_percent', 'overhead_percent', 'profit_percent']) {
            body[k] = num(k) === null ? '0' : num(k);
        }
        body.wc_overrides = [];
        for (const cid of classIds || []) {
            const p = num(`wc-${cid}-percent`);
            if (p === null) continue;
            body.wc_overrides.push({ classification_id: Number(cid), percent: p, code: num(`wc-${cid}-code`) });
        }
        const rows = [...new Set(Object.keys(values).filter(k => /^x-\d+-name$/.test(k)).map(k => Number(k.split('-')[1])))].sort((a, b) => a - b);
        body.extra_lines = [];
        for (const i of rows) {
            const name = String(get(`x-${i}-name`)).trim();
            if (!name) continue;
            body.extra_lines.push({
                name, kind: get(`x-${i}-kind`) || 'per_hour', amount: num(`x-${i}-amount`) || '0',
                base: get(`x-${i}-base`) || 'base_wage', scales: on(`x-${i}-scales`),
            });
        }
        return body;
    },

    async laborSetupForm(id) {
        let s;
        let start = null;
        try {
            start = await API.get('/union/labor-rate/starting-figures');
            s = id ? await API.get(`/union/labor-rate/setups/${Number(id)}`) : {
                name: '', prepared_for: '', is_default: !UnionPage._lrSetups.length,
                ss_percent: start.ss_percent, medicare_percent: start.medicare_percent,
                futa_percent: start.futa_percent, suta_percent: start.suta_percent,
                wc_percent: 0, wc_include_overtime_premium: false, wc_overrides: [], gl_percent: 0, gl_base: 'wages',
                extra_lines: [], overhead_percent: 0, profit_percent: 0, profit_base: 'subtotal', notes: '',
            };
        } catch (err) { toast(err.message, 'error'); return; }
        const l = UnionPage._lrLocal;
        const classes = l ? l.classifications.filter(c => c.is_active) : [];
        const ov = Object.fromEntries((s.wc_overrides || []).map(o => [o.classification_id, o]));
        const pct = (k, label, help) => `<div class="form-group"><label for="lrs-${k}">${escapeHtml(label)} (%)</label>
            <input id="lrs-${k}" name="${k}" inputmode="decimal" autocomplete="off" value="${escapeHtml(String(s[k] ?? 0))}">${help ? hint(help, label) : ''}</div>`;
        const opts = (map, value) => Object.entries(map).map(([k, v]) => `<option value="${k}" ${value === k ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('');
        const startWords = start.notes.map(n => escapeHtml(n)).join(' ');
        const wcRows = classes.map(c => `<tr><th scope="row" style="text-align:left;font-weight:normal;">${escapeHtml(c.name)}</th>
            <td><input name="wc-${Number(c.id)}-percent" inputmode="decimal" autocomplete="off" aria-label="Workers' compensation percent, ${escapeHtml(c.name)}" value="${ov[c.id] ? escapeHtml(String(ov[c.id].percent)) : ''}" style="width:90px;"></td>
            <td><input name="wc-${Number(c.id)}-code" maxlength="20" autocomplete="off" aria-label="Workers' compensation code, ${escapeHtml(c.name)}" value="${ov[c.id] ? escapeHtml(ov[c.id].code || '') : ''}" style="width:90px;"></td></tr>`).join('');
        UnionPage._lrFormClassIds = classes.map(c => c.id);
        openModal(id ? 'Edit Labor Rate Setup' : 'New Labor Rate Setup', `
            <form id="lr-setup-form" onsubmit="UnionPage.saveLaborSetup(event, ${id ? Number(id) : 'null'})">
                <div class="form-grid">
                    <div class="form-group"><label for="lrs-name">Name *</label>
                        <input id="lrs-name" name="name" required maxlength="120" autocomplete="off" value="${escapeHtml(s.name || '')}" placeholder="A general contractor, or a year"></div>
                    <div class="form-group"><label for="lrs-for">Prepared for</label>
                        <input id="lrs-for" name="prepared_for" maxlength="200" autocomplete="off" value="${escapeHtml(s.prepared_for || '')}"></div>
                    <div class="form-group full-width"><label for="lrs-default" style="font-weight:normal;">
                        <input type="checkbox" id="lrs-default" name="is_default" style="width:auto;" ${s.is_default ? 'checked' : ''}> The default setup</label></div>
                </div>
                <h4 style="margin:10px 0 4px;font-size:13px;">Payroll taxes, each a percent of the wages in each column</h4>
                <p style="font-size:12px;color:var(--text-muted);margin:0 0 6px;">${startWords}</p>
                <div class="form-grid">
                    ${UnionPage.LR_TAXES.map(([k, label]) => pct(k, label)).join('')}
                </div>
                <button type="button" class="btn btn-sm btn-secondary" onclick="UnionPage.laborUseStart()">Use the starting figures</button>
                <h4 style="margin:12px 0 4px;font-size:13px;">Insurance</h4>
                <div class="form-grid">
                    ${pct('wc_percent', "Workers' compensation", "Per $100 of payroll. By default it is figured on straight-time wages only, the same dollars in all three columns, as most states leave the overtime premium out.")}
                    <div class="form-group"><label for="lrs-wc-ot" style="font-weight:normal;">
                        <input type="checkbox" id="lrs-wc-ot" name="wc_include_overtime_premium" style="width:auto;" ${s.wc_include_overtime_premium ? 'checked' : ''}> Count the overtime premium in workers' compensation</label></div>
                    ${pct('gl_percent', 'General liability insurance')}
                    <div class="form-group"><label for="lrs-gl-base">Liability insurance on</label>
                        <select id="lrs-gl-base" name="gl_base">${opts(UnionPage.LR_GL_BASES, s.gl_base)}</select></div>
                </div>
                ${classes.length ? `<details style="margin:6px 0;"><summary style="cursor:pointer;font-size:13px;">Workers' compensation by classification (${escapeHtml(l.name)})</summary>
                    <div class="table-container"><table><thead><tr><th scope="col">Classification</th><th scope="col">Percent</th><th scope="col">Workers' comp code</th></tr></thead>
                    <tbody>${wcRows}</tbody></table></div>
                    <p style="font-size:12px;color:var(--text-muted);">Blank: the percent above.</p></details>` : ''}
                <h4 style="margin:12px 0 4px;font-size:13px;">Added lines</h4>
                <div class="table-container"><table><thead><tr><th scope="col">Name</th><th scope="col">Kind</th><th scope="col">Amount</th><th scope="col">Percent of</th><th scope="col">Scales with overtime</th><th scope="col"></th></tr></thead>
                    <tbody id="lr-extra-body">${(s.extra_lines || []).map((x, i) => UnionPage._lrExtraRow(x, i)).join('')}</tbody></table></div>
                <button type="button" class="btn btn-sm btn-secondary" onclick="UnionPage.addLaborExtraRow()">+ Add Line</button>
                <h4 style="margin:12px 0 4px;font-size:13px;">Overhead and profit</h4>
                <div class="form-grid">
                    ${pct('overhead_percent', 'Overhead', 'A percent of the subtotal.')}
                    ${pct('profit_percent', 'Profit')}
                    <div class="form-group"><label for="lrs-profit-base">Profit on</label>
                        <select id="lrs-profit-base" name="profit_base">${opts(UnionPage.LR_PROFIT_BASES, s.profit_base)}</select></div>
                    <div class="form-group full-width"><label for="lrs-notes">Notes</label>
                        <textarea id="lrs-notes" name="notes" rows="2" maxlength="2000">${escapeHtml(s.notes || '')}</textarea></div>
                </div>
                <div class="form-actions">
                    ${id ? `<button type="button" class="btn btn-danger" data-destructive data-write onclick="UnionPage.deleteLaborSetup(${Number(id)})" style="margin-right:auto;">Delete Setup</button>` : ''}
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Setup</button>
                </div>
            </form>`);
        UnionPage._lrStart = start;
        UnionPage._lrExtraSeq = (s.extra_lines || []).length;
    },

    _lrStart: null,
    _lrExtraSeq: 0,
    _lrFormClassIds: [],

    laborUseStart() {
        const st = UnionPage._lrStart;
        if (!st) return;
        for (const [k] of UnionPage.LR_TAXES) {
            const el = document.getElementById(`lrs-${k}`);
            if (el) el.value = String(st[k]);
        }
    },

    async saveLaborSetup(e, id) {
        e.preventDefault();
        const body = UnionPage.laborSetupPayload(UnionPage._values(e.target), UnionPage._lrFormClassIds);
        if (id) {
            // a setup's overrides for another local's classifications stay
            try {
                const was = await API.get(`/union/labor-rate/setups/${Number(id)}`);
                const here = new Set(UnionPage._lrFormClassIds.map(Number));
                body.wc_overrides = [...(was.wc_overrides || []).filter(o => !here.has(Number(o.classification_id))), ...body.wc_overrides];
            } catch (err) { toast(err.message, 'error'); return; }
            if (!body.is_default) delete body.is_default;
        }
        try {
            const saved = id ? await API.put(`/union/labor-rate/setups/${Number(id)}`, body) : await API.post('/union/labor-rate/setups', body);
            toast(id ? 'Setup saved' : 'Setup added');
            closeModal();
            await UnionPage.laborLoadSetups(saved.id);
            // a sheet already on the screen was figured from the setup as it
            // was: draw it again, so the screen and the PDF agree
            if (UnionPage.laborSheetShown()) await UnionPage.showLaborRate();
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteLaborSetup(id) {
        if (!(await askConfirm('Delete this labor rate setup?', { danger: true }))) return;
        try {
            await API.del(`/union/labor-rate/setups/${Number(id)}`);
            toast('Setup deleted');
            closeModal();
            await UnionPage.laborLoadSetups();
        } catch (err) { toast(err.message, 'error'); }
    },
};

window.UnionPage = UnionPage;
