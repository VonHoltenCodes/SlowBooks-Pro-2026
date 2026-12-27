/**
 * Local Taxes (#1691): the local tax jurisdictions a company withholds for,
 * their dated rates, and the quarterly report to each tax collector with
 * Make Bill. The employer enters each jurisdiction's rates; a Pennsylvania
 * one can be found in the state's own register, which fills them in, and
 * every figure stays the employer's to change.
 *
 *   #/hr/local-taxes   the jurisdictions, and the quarterly report
 *
 * An administrator's page, like the rest of payroll. The server side is
 * app/services/local_tax.py (the rules) and local_tax_report.py.
 */
const LocalTaxPage = {
    EXEMPT_REASONS: {
        low_income: 'Low-income exemption certificate',
        withheld_elsewhere: 'Withheld by another employer',
    },

    _list: [],
    _report: null,

    // A rate as it reads: 1 is "1.00%", 3.7625 is "3.7625%".
    rateWords(v) {
        const n = Number(v || 0);
        const two = n.toFixed(2);
        return `${Number(two) === n ? two : String(n)}%`;
    },

    // a box's value, trimmed; blank is null
    _blank(v) {
        const t = v === undefined || v === null ? '' : String(v).trim();
        return t === '' ? null : t;
    },

    _id(v) { return v ? parseInt(v, 10) : null; },

    _values(form) {
        const out = {};
        for (const el of form.querySelectorAll('input, select, textarea')) {
            if (el.name) out[el.name] = el.type === 'checkbox' ? el.checked : el.value;
        }
        return out;
    },

    // The quarter before the one `today` is in: the one whose return is due.
    lastQuarter(today) {
        const [y, m] = String(today).split('-').map(Number);
        const q = Math.floor((m - 1) / 3);
        return q === 0 ? { year: y - 1, quarter: 4 } : { year: y, quarter: q };
    },

    async render() {
        let list;
        try { list = await API.get('/payroll/local-tax/jurisdictions'); }
        catch (err) { return `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`; }
        LocalTaxPage._list = list;
        return `
            <div class="page-header"><h2>Local Taxes</h2>${hintList('Local Taxes', [
                { text: "Earned income tax and the Local Services Tax for the places your employees live and work. A Pennsylvania jurisdiction can be found in the state's own register, which fills in its code, rates and Local Services Tax: check them, and change anything that differs. In any other state, enter each jurisdiction's from the state's published figures." },
                { name: 'Which rate', text: "An employee's own jurisdictions are chosen on Employees. The tax is the higher of the resident rate where they live and the nonresident rate where they work, and it is owed to the work location's tax collector." },
                { name: 'New rates', text: 'Add them with the date they start. A pay run uses the latest rates dated on or before its pay date; pay stubs already made keep theirs.' },
                { name: 'Employees with no jurisdiction', text: 'Keep the one Local tax rate (%) on the employee, as before.' },
            ])}
                <div class="btn-group"><button class="btn btn-primary" data-write onclick="LocalTaxPage.showForm()">+ Add Jurisdiction</button></div>
            </div>
            ${LocalTaxPage.listHtml(list)}
            ${LocalTaxPage.reportFormHtml(list)}`;
    },

    // Pure, so tests read it.
    listHtml(list) {
        if (!list.length) return '<div class="empty-state"><p>No local tax jurisdictions yet. Add the places your employees live and work, then choose them on each employee.</p></div>';
        return listViewHtml({
            id: 'local-tax-list',
            name: 'local tax jurisdictions',
            columns: [
                { label: 'Name', key: 'name' }, { label: 'State', key: 'state' }, { label: 'Code', key: 'code' },
                { label: 'Resident', cls: 'amount' }, { label: 'Nonresident', cls: 'amount' },
                { label: 'Services tax a year', cls: 'amount' },
                { label: 'Tax collector', key: 'collector_name' }, { label: 'Employees', cls: 'amount', key: 'employee_count' }, 'Actions',
            ],
            sort: { id: 'local-tax-list' },
            items: list,
            row: LocalTaxPage.rowHtml,
        });
    },

    // A jurisdiction's earliest rates, or null. Pure, so tests read it.
    firstRates(j) {
        return (j.rates || []).reduce((a, r) => (a && a.effective_date <= r.effective_date ? a : r), null);
    },

    rowHtml(j) {
        const id = Number(j.id);
        // the rates in force today; before a jurisdiction's first ones start,
        // those, each with the date it starts
        const now = j.current || LocalTaxPage.firstRates(j);
        const from = now && !j.current ? ` <small style="white-space:nowrap;">from ${escapeHtml(formatDate(now.effective_date))}</small>` : '';
        const rate = v => (now ? LocalTaxPage.rateWords(v) + from : '—');
        const collectors = [j.collector_name, j.lst_collector_name && `${j.lst_collector_name} (services tax)`].filter(Boolean).join('; ');
        const says = verb => `data-write aria-label="${escapeHtml(`${verb} ${j.name}`)}"`;
        return `<tr data-id="${id}"${j.is_active ? '' : ' class="row--dim"'}>
            <td>${escapeHtml(j.name)}${j.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
            <td>${escapeHtml(j.state)}</td>
            <td>${escapeHtml(j.code || '')}</td>
            <td class="amount">${rate(now && now.resident_rate)}</td>
            <td class="amount">${rate(now && now.nonresident_rate)}</td>
            <td class="amount">${now && now.lst_annual ? formatCurrency(now.lst_annual) + from : '—'}</td>
            <td>${collectors ? escapeHtml(collectors) : 'not set'}</td>
            <td class="amount">${Number(j.employee_count)}</td>
            <td class="actions">
                ${rowAction('Edit', `LocalTaxPage.showForm(${id})`, { attrs: says('Edit') })}
                ${rowAction('Rates', `LocalTaxPage.showRates(${id})`, { attrs: `data-rates ${says('Rates of')}` })}
                ${rowAction('Delete', `LocalTaxPage.remove(${id})`, { cls: 'btn-danger', attrs: `data-destructive ${says('Delete')}`, off: j.can_delete ? '' : j.cannot_delete_reason })}
            </td>
        </tr>`;
    },

    // The three figures and their date, for a new jurisdiction and for new
    // rates; `r` fills them in.
    rateFieldsHtml(r = {}) {
        const v = k => (r[k] === undefined || r[k] === null ? '' : escapeHtml(String(r[k])));
        return `<div class="form-group"><label for="lt-from">Rates start on *</label>
                <input id="lt-from" name="effective_date" type="date" required value="${v('effective_date')}"></div>
            <div class="form-group"><label for="lt-resident">Resident rate (%)</label>
                <input id="lt-resident" name="resident_rate" type="number" min="0" max="20" step="0.0001" value="${v('resident_rate')}"></div>
            <div class="form-group"><label for="lt-nonresident">Nonresident rate (%)</label>
                <input id="lt-nonresident" name="nonresident_rate" type="number" min="0" max="20" step="0.0001" value="${v('nonresident_rate')}"></div>
            <div class="form-group"><label for="lt-lst">Local Services Tax ($ a year) ${hint('Blank or 0 if there is none. Over $10 a year it is withheld in equal shares over the pay periods, each rounded down to the cent; $10 or less is withheld once, on the first pay. Never more than the year\'s amount.', 'Local Services Tax')}</label>
                <input id="lt-lst" name="lst_annual" class="money" type="number" step="any" value="${v('lst_annual')}"></div>
            <div class="form-group"><label for="lt-lst-exempt">Low-income exemption ($ a year) ${hint("An employee with a low-income certificate pays no Local Services Tax until the year's pay in the jurisdiction reaches this amount. Blank uses Pennsylvania's $12,000. 0 means the jurisdiction has no exemption.")}</label>
                <input id="lt-lst-exempt" name="lst_exempt_under" class="money" type="number" step="any" value="${v('lst_exempt_under')}"></div>`;
    },

    // The figures as the API takes them. Pure, so tests read it.
    ratePayload(v) {
        return {
            effective_date: v.effective_date,
            resident_rate: LocalTaxPage._blank(v.resident_rate) || '0',
            nonresident_rate: LocalTaxPage._blank(v.nonresident_rate) || '0',
            lst_annual: LocalTaxPage._blank(v.lst_annual) || '0',
            lst_exempt_under: LocalTaxPage._blank(v.lst_exempt_under),
        };
    },

    // ---- the state's register ----------------------------------------------
    // The states SlowBooks Pro carries a register for.
    REGISTER_STATES: { PA: 'Pennsylvania' },
    _found: [],

    // The registers the server carries (GET /registers), read when the Add
    // form opens: the search box names the edition it searches.
    _registers: [],

    // Which edition a state's register is, in words; '' when none is known.
    registerEditionWords(state) {
        const r = LocalTaxPage._registers.find(x => x.state === state);
        return r ? `The ${Number(r.year)} register: rates in effect ${formatDate(r.effective)}, read ${formatDate(r.retrieved)}.` : '';
    },

    // The box that searches the register. Pure, so tests read it.
    registerFindHtml() {
        const edition = LocalTaxPage.registerEditionWords('PA');
        return `<div class="form-group full-width">
                <label for="lt-find">Find it in Pennsylvania's register ${hint("Type a municipality, a county, a school district or a six-digit PSD code, then choose a line: its name, code, rates and Local Services Tax are filled in from the state's own register. Check them, and change anything that differs. A municipality in two school districts has a line for each.")}</label>
                <div style="display:flex;gap:8px;">
                    <input id="lt-find" type="search" maxlength="80" autocomplete="off" style="flex:1 1 auto;min-width:0;" placeholder="Municipality, county or PSD code" onkeydown="if (event.key === 'Enter') { event.preventDefault(); LocalTaxPage.findInRegister(); }">
                    <button type="button" class="btn btn-secondary" onclick="LocalTaxPage.findInRegister()">Find</button>
                </div>
                ${edition ? `<p style="font-size:12px;color:var(--text-muted);margin:4px 0 0;">${escapeHtml(edition)}</p>` : ''}
                <div id="lt-find-results" role="status" aria-live="polite"></div>
            </div>`;
    },

    // One line a search found, as its button reads.
    registerLineWords(e) {
        return [e.name, `${e.county} County`, e.school_district, e.code].filter(Boolean).join(' · ');
    },

    // What a search found. Pure, so tests read it.
    registerResultsHtml(found, typed) {
        if (!found.length) return `<p style="font-size:12px;margin:6px 0 0;">Nothing in the register matches “${escapeHtml(typed)}”. Type the jurisdiction in below.</p>`;
        // the list scrolls: 8px inside it for a line's focus ring and halo,
        // which its edge cut off, and 8px out so the lines stay where they were
        return `<ul style="list-style:none;margin:0 -8px;padding:8px;max-height:180px;overflow:auto;">${found.map((e, i) =>
            `<li style="margin:2px 0;"><button type="button" class="btn btn-secondary btn-sm" onclick="LocalTaxPage.useRegister(${i})">${escapeHtml(LocalTaxPage.registerLineWords(e))}</button></li>`).join('')}</ul>`;
    },

    // The name a line is saved under: the municipality, with its school
    // district when another line found has the same name.
    registerName(e, found = []) {
        const twin = found.some(x => x !== e && x.name === e.name && x.code !== e.code);
        return twin ? `${e.name} (${e.school_district})` : e.name;
    },

    // What a line puts in the form's boxes. Pure, so tests read it.
    registerValues(e, found = []) {
        return {
            name: LocalTaxPage.registerName(e, found), state: e.state, code: e.code,
            effective_date: e.register.effective,
            resident_rate: e.resident_rate, nonresident_rate: e.nonresident_rate,
            lst_annual: e.lst_annual,
            lst_exempt_under: e.lst_exempt_under === null || e.lst_exempt_under === undefined ? '' : e.lst_exempt_under,
        };
    },

    _collectorWords(c) {
        if (!c) return '';
        const place = [c.city, c.state].filter(Boolean).join(', ');
        return [c.name, c.address1, c.address2, c.address3, [place, c.zip].filter(Boolean).join(' ')].filter(Boolean).join(', ');
    },

    // Where the figures came from, and what the form cannot fill. Pure, so
    // tests read it. `inRates`: for the Rates dialog, which has no collector
    // box.
    registerNoteHtml(e, inRates = false) {
        const r = e.register;
        const parts = [`Filled from ${escapeHtml(r.title)} for ${Number(r.year)}, published by ${escapeHtml(r.publisher)}: rates in effect ${escapeHtml(formatDate(r.effective))}, read ${escapeHtml(formatDate(r.retrieved))}. Check them against the collector's notice, and change anything that differs.`];
        if (Number(e.school_district_rate)) parts.push(`The resident rate, ${LocalTaxPage.rateWords(e.resident_rate)}, is the municipality's ${LocalTaxPage.rateWords(e.municipal_resident_rate)} and the school district's ${LocalTaxPage.rateWords(e.school_district_rate)}.`);
        if (Number(e.municipal_lst) && Number(e.school_district_lst)) parts.push(`The Local Services Tax, ${formatCurrency(e.lst_annual)} a year, is the municipality's ${formatCurrency(e.municipal_lst)} and the school district's ${formatCurrency(e.school_district_lst)}.`);
        if (e.lst_exempt_amounts_differ) parts.push(`The register lists a low-income exemption of ${formatCurrency(e.municipal_lst_exempt_under)} for the municipality's part and ${formatCurrency(e.school_district_lst_exempt_under)} for the school district's. SlowBooks Pro uses one amount for the whole tax: the municipality's.`);
        const eit = LocalTaxPage._collectorWords(e.eit_collector);
        if (eit) parts.push(`Earned income tax collector in the register: ${escapeHtml(eit)}. ${inRates
            ? "The jurisdiction's tax collector is set on its Edit form: choose that vendor there"
            : 'Choose that vendor below'}, adding it under Vendors first if it is new.`);
        const lst = LocalTaxPage._collectorWords(e.municipal_lst_collector);
        if (lst && lst !== eit) parts.push(`Local Services Tax collector in the register: ${escapeHtml(lst)}.`);
        return `<div style="margin:8px 0 0;font-size:12px;color:var(--text-muted);">${parts.map(p => `<p style="margin:0 0 4px;">${p}</p>`).join('')}</div>`;
    },

    _fill(values) {
        for (const [name, value] of Object.entries(values)) {
            const el = document.querySelector(`#local-tax-form [name="${name}"], #local-tax-rate-form [name="${name}"]`);
            if (el) el.value = value;
        }
    },

    async findInRegister() {
        const box = document.getElementById('lt-find');
        const out = document.getElementById('lt-find-results');
        const typed = (box && box.value || '').trim();
        if (!out || !typed) return;
        try {
            LocalTaxPage._found = await API.get(`/payroll/local-tax/register/search?state=PA&q=${encodeURIComponent(typed)}`);
            out.innerHTML = LocalTaxPage.registerResultsHtml(LocalTaxPage._found, typed);
        } catch (err) { toast(err.message, 'error'); }
    },

    useRegister(i) {
        const e = LocalTaxPage._found[i];
        const out = document.getElementById('lt-find-results');
        if (!e || !out) return;
        LocalTaxPage._fill(LocalTaxPage.registerValues(e, LocalTaxPage._found));
        // the line chosen goes with the list, and the keyboard with it: on
        // to the first box it filled
        out.innerHTML = LocalTaxPage.registerNoteHtml(e);
        focusFor(document.getElementById('lt-name'));
    },

    // New rates for a saved Pennsylvania jurisdiction, from the register's
    // line for its code.
    async fillRatesFromRegister(state, code) {
        const out = document.getElementById('lt-find-results');
        try {
            const e = await API.get(`/payroll/local-tax/register/${encodeURIComponent(state)}/${encodeURIComponent(code)}`);
            const v = LocalTaxPage.registerValues(e);
            LocalTaxPage._fill({ effective_date: v.effective_date, resident_rate: v.resident_rate, nonresident_rate: v.nonresident_rate, lst_annual: v.lst_annual, lst_exempt_under: v.lst_exempt_under });
            if (out) out.innerHTML = LocalTaxPage.registerNoteHtml(e, true);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The jurisdiction form as the API takes it; a new one with its first
    // rates, a saved one with its Active box.
    payload(v, id) {
        const out = {
            name: v.name, state: v.state, code: LocalTaxPage._blank(v.code),
            collector_vendor_id: LocalTaxPage._id(v.collector_vendor_id),
            lst_collector_vendor_id: LocalTaxPage._id(v.lst_collector_vendor_id),
            liability_account_id: LocalTaxPage._id(v.liability_account_id),
            w2_locality: LocalTaxPage._blank(v.w2_locality), notes: LocalTaxPage._blank(v.notes),
        };
        if (id) out.is_active = !!v.is_active;
        else out.rate = LocalTaxPage.ratePayload(v);
        return out;
    },

    async showForm(id = null) {
        let j = { name: '', state: 'PA', is_active: true }, accounts, vendors;
        try {
            [accounts, vendors] = await Promise.all([API.get('/payroll/local-tax/accounts'), API.get('/vendors?active_only=true')]);
            if (id) j = await API.get(`/payroll/local-tax/jurisdictions/${Number(id)}`);
            else LocalTaxPage._registers = await API.get('/payroll/local-tax/registers');
        } catch (err) { toast(err.message, 'error'); return; }
        const text = v => escapeHtml(v || '');
        const vendorOpts = (blank, value, name) => {
            const list = [...vendors];
            // a collector made inactive since stays chosen
            if (value && !list.some(x => x.id === value)) list.push({ id: value, name });
            return `<option value="">${blank}</option>` + list.map(x => `<option value="${Number(x.id)}" ${x.id === value ? 'selected' : ''}>${escapeHtml(x.name)}</option>`).join('');
        };
        const acctOpts = `<option value="">${escapeHtml(accounts.default_name)} (default)</option>` + accounts.accounts.map(a =>
            `<option value="${Number(a.id)}" ${a.id === j.liability_account_id ? 'selected' : ''}>${escapeHtml(`${a.account_number || ''} ${a.name}`.trim())}</option>`).join('');
        openModal(id ? 'Edit Jurisdiction' : 'Add Jurisdiction', `
            <form id="local-tax-form" onsubmit="LocalTaxPage.save(event, ${id ? Number(id) : 'null'})" data-amount-form>
                <div class="form-grid">
                    ${id ? '' : LocalTaxPage.registerFindHtml()}
                    <div class="form-group"><label for="lt-name">Name, as it prints *</label>
                        <input id="lt-name" name="name" required maxlength="120" autocomplete="off" value="${text(j.name)}"></div>
                    <div class="form-group"><label for="lt-state">State *</label>
                        <input id="lt-state" name="state" required maxlength="2" pattern="[A-Za-z]{2}" title="Two-letter state code, like PA" value="${text(j.state)}"></div>
                    <div class="form-group"><label for="lt-code">Code ${hint("In Pennsylvania, the six-digit PSD code from the state's register: the tax collection district, the school district and the municipality. In another state, the code its collector uses, or blank.", 'Code')}</label>
                        <input id="lt-code" name="code" maxlength="20" autocomplete="off" value="${text(j.code)}"></div>
                    ${id ? '' : LocalTaxPage.rateFieldsHtml({ effective_date: `${todayISO().slice(0, 4)}-01-01` })}
                    <div class="form-group"><label for="lt-collector">Tax collector ${hint('The vendor you pay the tax to. One collector can serve many jurisdictions; the quarterly report and its bill are made for each collector.', 'Tax collector')}</label>
                        <select id="lt-collector" name="collector_vendor_id">${vendorOpts('Not set', j.collector_vendor_id, j.collector_name)}</select></div>
                    <div class="form-group"><label for="lt-lst-collector">Local Services Tax collector</label>
                        <select id="lt-lst-collector" name="lst_collector_vendor_id">${vendorOpts('The same collector', j.lst_collector_vendor_id, j.lst_collector_name)}</select></div>
                    <div class="form-group"><label for="lt-account">Liability account</label>
                        <select id="lt-account" name="liability_account_id">${acctOpts}</select></div>
                    <div class="form-group"><label for="lt-w2">W-2 Box 20 ${hint("Blank prints the code in Pennsylvania and the name in any other state. Fill it in when the collector asks for something else, such as the code with a tax collection district after it for an employer who files one combined return.", 'W-2 Box 20')}</label>
                        <input id="lt-w2" name="w2_locality" maxlength="20" autocomplete="off" value="${text(j.w2_locality)}"></div>
                    <div class="form-group full-width"><label for="lt-notes">Notes</label>
                        <textarea id="lt-notes" name="notes" rows="2" maxlength="2000">${text(j.notes)}</textarea></div>
                    ${id ? `<div class="form-group full-width"><label for="lt-active" style="font-weight:normal;">
                        <input type="checkbox" id="lt-active" name="is_active" style="width:auto;" ${j.is_active ? 'checked' : ''}> Active</label></div>` : ''}
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary" data-write>Save Jurisdiction</button>
                </div>
            </form>`);
    },

    // A refused save, said on its form and in a toast. A name, a code or a
    // date already taken is a 409, which AmountProblem leaves to its caller:
    // it goes above the buttons, as the PSD code's refusal does.
    _refused(form, err) {
        if (!AmountProblem.show(form, err) && err.status === 409) AmountProblem.say(form, null, err.message);
        toast(err.message, 'error');
    },

    async save(e, id) {
        e.preventDefault();
        const body = LocalTaxPage.payload(LocalTaxPage._values(e.target), id);
        try {
            if (id) await API.put(`/payroll/local-tax/jurisdictions/${Number(id)}`, body);
            else await API.post('/payroll/local-tax/jurisdictions', body);
            toast(id ? 'Jurisdiction saved' : 'Jurisdiction added');
            closeModal();
            App.navigate('#/hr/local-taxes');
        } catch (err) { LocalTaxPage._refused(e.target, err); }
    },

    async remove(id) {
        if (!(await askConfirm('Delete this jurisdiction?', { danger: true }))) return;
        try { await API.del(`/payroll/local-tax/jurisdictions/${Number(id)}`); toast('Jurisdiction deleted'); App.navigate('#/hr/local-taxes'); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- dated rates -------------------------------------------------------
    async showRates(id, editing = null) {
        let j;
        try { j = await API.get(`/payroll/local-tax/jurisdictions/${Number(id)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Rates: ${escapeHtml(j.name)}`, LocalTaxPage.ratesHtml(j, editing));
    },

    // Pure, so tests read it.
    ratesHtml(j, editing = null) {
        const jid = Number(j.id);
        const old = j.rates.find(r => r.id === editing);
        const rows = j.rates.map(r => `<tr>
                <td>${formatDate(r.effective_date)}${j.current && j.current.id === r.id ? ' <span class="badge badge-paid">in force today</span>' : ''}</td>
                <td class="amount">${LocalTaxPage.rateWords(r.resident_rate)}</td>
                <td class="amount">${LocalTaxPage.rateWords(r.nonresident_rate)}</td>
                <td class="amount">${r.lst_annual ? formatCurrency(r.lst_annual) : '—'}</td>
                <td class="actions">
                    ${rowAction('Edit', `LocalTaxPage.showRates(${jid}, ${Number(r.id)})`, { attrs: `data-write aria-label="Edit rates from ${escapeHtml(formatDate(r.effective_date))}"` })}
                    ${rowAction('Delete', `LocalTaxPage.removeRate(${jid}, ${Number(r.id)})`, { cls: 'btn-danger', attrs: `data-write data-destructive aria-label="Delete rates from ${escapeHtml(formatDate(r.effective_date))}"`, off: j.rates.length > 1 ? '' : 'A jurisdiction keeps at least one set of rates. Change these instead.' })}
                </td>
            </tr>`).join('');
        // new rates start from the newest ones, to change what changed
        const start = old || { ...j.rates[0], effective_date: '' };
        return `
            <div class="table-container"><table aria-label="Rates by date">
                <thead><tr><th scope="col">From</th><th scope="col" class="amount">Resident</th><th scope="col" class="amount">Nonresident</th><th scope="col" class="amount">Services tax a year</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <h3 style="margin:16px 0 8px;font-size:14px;">${old ? `Change the rates from ${formatDate(old.effective_date)}` : 'Add new rates'}</h3>
            <p style="font-size:12px;color:var(--text-muted);margin:0 0 8px;">A pay run uses the latest rates dated on or before its pay date. Pay stubs already made do not change.</p>
            <form id="local-tax-rate-form" onsubmit="LocalTaxPage.saveRate(event, ${jid}, ${old ? Number(old.id) : 'null'})" data-amount-form>
                ${!old && LocalTaxPage.REGISTER_STATES[j.state] && j.code ? `<div style="margin:0 0 8px;">
                    <button type="button" class="btn btn-secondary btn-sm" data-state="${escapeHtml(j.state)}" data-code="${escapeHtml(j.code)}" onclick="LocalTaxPage.fillRatesFromRegister(this.dataset.state, this.dataset.code)">Fill from ${escapeHtml(LocalTaxPage.REGISTER_STATES[j.state])}'s register</button>
                    <div id="lt-find-results" role="status" aria-live="polite"></div>
                </div>` : ''}
                <div class="form-grid">${LocalTaxPage.rateFieldsHtml(start)}</div>
                <div class="form-actions">
                    ${old ? `<button type="button" class="btn btn-secondary" onclick="LocalTaxPage.showRates(${jid})">Cancel</button>` : `<button type="button" class="btn btn-secondary" onclick="LocalTaxPage.closeRates(${jid})">Close</button>`}
                    <button type="submit" class="btn btn-primary" data-write>Save Rates</button>
                </div>
            </form>`;
    },

    // The list is drawn again, with the rates as they are now, and the
    // keyboard goes back on the jurisdiction's own Rates button, unless it
    // went somewhere else meanwhile.
    async closeRates(id) {
        closeModal();
        await App.navigate('#/hr/local-taxes');
        const at = document.activeElement;
        if (at && at !== document.body) return;
        focusFor(document.querySelector(`#page-content tr[data-id="${Number(id)}"] [data-rates]`), _byKeyboard());
    },

    async saveRate(e, id, rateId) {
        e.preventDefault();
        const body = LocalTaxPage.ratePayload(LocalTaxPage._values(e.target));
        try {
            if (rateId) await API.put(`/payroll/local-tax/rates/${Number(rateId)}`, body);
            else await API.post(`/payroll/local-tax/jurisdictions/${Number(id)}/rates`, body);
            toast('Rates saved');
            LocalTaxPage.showRates(id);
        } catch (err) { LocalTaxPage._refused(e.target, err); }
    },

    async removeRate(id, rateId) {
        if (!(await askConfirm('Delete these rates?', { danger: true }))) return;
        try { await API.del(`/payroll/local-tax/rates/${Number(rateId)}`); toast('Rates deleted'); LocalTaxPage.showRates(id); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- the quarterly report ----------------------------------------------
    // The report's address on the server. Pure, so tests read it.
    reportQuery(p, extra = {}) {
        const q = new URLSearchParams();
        if (p.start && p.end) { q.set('start', p.start); q.set('end', p.end); }
        else { q.set('year', String(p.year)); q.set('quarter', String(p.quarter)); }
        if (p.collector_id !== '' && p.collector_id != null) q.set('collector_id', String(p.collector_id));
        for (const [k, v] of Object.entries(extra)) q.set(k, String(v));
        return q.toString();
    },

    reportFormHtml(list) {
        const was = LocalTaxPage._report || { ...LocalTaxPage.lastQuarter(todayISO()), collector_id: '', start: '', end: '' };
        const collectors = new Map();
        for (const j of list) {
            if (j.collector_vendor_id) collectors.set(j.collector_vendor_id, j.collector_name);
            if (j.lst_collector_vendor_id) collectors.set(j.lst_collector_vendor_id, j.lst_collector_name);
        }
        const opts = [...collectors].sort((a, b) => String(a[1]).localeCompare(String(b[1])))
            .map(([id, name]) => `<option value="${Number(id)}" ${String(id) === String(was.collector_id) ? 'selected' : ''}>${escapeHtml(name)}</option>`).join('');
        return `<section aria-labelledby="local-tax-report-h" style="margin-top:24px;">
            <div class="settings-h-row"><h3 id="local-tax-report-h" style="margin:0;font-size:14px;">Quarterly Report</h3>${hintList('Quarterly Report', [
                { text: "What was withheld for each tax collector: the earned income tax by employee and by resident code, and the Local Services Tax by jurisdiction, from processed pay runs by their pay date. In Pennsylvania both are due within 30 days or so of the quarter's end; the collector's own form says the date." },
                { name: 'Other dates', text: 'Fill in both dates for a month, or any other period, instead of the quarter.' },
                { name: 'Social Security numbers', text: 'The screen shows the last four. Print, Save PDF and Save CSV can carry the full numbers for an administrator; each number read is recorded in the audit log.' },
                { name: 'Make Bill', text: 'A vendor bill to the collector for what of the period no bill holds yet, so nothing is billed twice.' },
            ])}</div>
            <form id="ltr-form" onsubmit="LocalTaxPage.showReport(event)" data-readonly-ok style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:6px 0 8px;">
                <div class="form-group" style="margin:0;"><label for="ltr-year">Year</label>
                    <input id="ltr-year" name="year" type="number" min="1900" max="9999" step="1" required style="width:90px;" value="${Number(was.year)}"></div>
                <div class="form-group" style="margin:0;"><label for="ltr-quarter">Quarter</label>
                    <select id="ltr-quarter" name="quarter">${[1, 2, 3, 4].map(q => `<option value="${q}" ${q === Number(was.quarter) ? 'selected' : ''}>Quarter ${q}</option>`).join('')}</select></div>
                <div class="form-group" style="margin:0;"><label for="ltr-start">Or from</label>
                    <input id="ltr-start" name="start" type="date" value="${escapeHtml(was.start || '')}"></div>
                <div class="form-group" style="margin:0;"><label for="ltr-end">to</label>
                    <input id="ltr-end" name="end" type="date" value="${escapeHtml(was.end || '')}"></div>
                <div class="form-group" style="margin:0;"><label for="ltr-collector">Tax collector</label>
                    <select id="ltr-collector" name="collector_id"><option value="">All collectors</option>${opts}</select></div>
                <button type="submit" class="btn btn-primary">Show Report</button>
            </form>
            <div id="ltr-out" aria-live="polite"></div>
        </section>`;
    },

    async showReport(e) {
        if (e) {
            e.preventDefault();
            const v = LocalTaxPage._values(document.getElementById('ltr-form'));
            if (!!v.start !== !!v.end) { toast('Fill in both dates, or neither for the quarter.', 'error'); return; }
            LocalTaxPage._report = v;
        }
        const out = document.getElementById('ltr-out');
        if (!out || !LocalTaxPage._report) return;
        try {
            const rep = await API.get(`/payroll/local-tax/report?${LocalTaxPage.reportQuery(LocalTaxPage._report)}`);
            out.innerHTML = LocalTaxPage.reportHtml(rep);
        } catch (err) {
            out.innerHTML = `<p role="alert">${escapeHtml(err.message)}</p>`;
        }
        if (typeof App !== 'undefined' && App.pageWidth) App.pageWidth();
    },

    // Pure, so tests read it.
    reportHtml(rep) {
        const words = escapeHtml(rep.period_words);
        if (!rep.collectors.length) return `<p>No local tax was withheld in processed pay runs for ${words}.</p>`;
        const btn = (label, kind, extra) => `<button type="button" class="btn btn-secondary" onclick="LocalTaxPage.open('${kind}', ${extra})">${label}</button>`;
        return `<div class="ltr-report">
            <p style="font-size:15px;margin:8px 0;"><strong>${words}: ${formatCurrency(rep.total)} withheld</strong></p>
            ${rep.collectors.map(LocalTaxPage.collectorHtml).join('')}
            <div class="form-actions" style="justify-content:flex-start;flex-wrap:wrap;">
                ${btn('Print', 'print', false)}${btn('Print with full SSNs', 'print', true)}
                ${btn('Save PDF', 'pdf', false)}${btn('Save PDF with full SSNs', 'pdf', true)}
                ${btn('Save CSV', 'csv', false)}${btn('Save CSV with full SSNs', 'csv', true)}
            </div>
        </div>`;
    },

    open(kind, fullSsn) {
        const q = LocalTaxPage.reportQuery(LocalTaxPage._report, fullSsn ? { full_ssn: true } : {});
        window.open(`/api/payroll/local-tax/report/${kind}?${q}`, '_blank');
    },

    collectorHtml(c) {
        const table = (label, heads, rows, foot) => `<div class="table-container"><table aria-label="${escapeHtml(`${label}, ${c.name}`)}">
                <thead><tr>${heads.map(([h, amount]) => `<th scope="col"${amount ? ' class="amount"' : ''}>${h}</th>`).join('')}</tr></thead>
                <tbody>${rows}<tr style="font-weight:600">${foot}</tr></tbody></table></div>`;
        const place = (code, name) => escapeHtml([code, name].filter(Boolean).join(' '));
        const amount = v => `<td class="amount">${formatCurrency(v)}</td>`;
        const head = r => `<th scope="row" class="ltr-row">${escapeHtml(r.name)}</th><td>${r.ssn_masked ? escapeHtml(r.ssn_masked) : 'not on file'}</td>`;
        const h4 = t => `<h5 style="margin:12px 0 4px;font-size:13px;">${t}</h5>`;
        const eit = c.eit.rows.length ? `${h4('Earned income tax by employee')}
            ${table('Earned income tax by employee', [['Employee'], ['Social Security no.'], ['Lives in'], ['Works in'], ['Rate'], ['Wages', 1], ['Tax', 1]],
                c.eit.rows.map(r => `<tr>${head(r)}<td>${place(r.resident_code, r.resident_name)}</td><td>${place(r.work_code, r.work_name)}</td><td>${LocalTaxPage.rateWords(r.rate)} ${escapeHtml(r.rate_basis)}</td>${amount(r.wages)}${amount(r.tax)}</tr>`).join(''),
                `<th scope="row" class="ltr-row">Total (${Number(c.eit.people)})</th><td></td><td></td><td></td><td></td>${amount(c.eit.wages)}${amount(c.eit.tax)}`)}
            ${h4('Earned income tax by resident code')}
            ${table('Earned income tax by resident code', [['Resident code'], ['Jurisdiction'], ['Employees', 1], ['Wages', 1], ['Tax', 1]],
                c.eit.residents.map(r => `<tr><th scope="row" class="ltr-row">${escapeHtml(r.resident_code || 'none')}</th><td>${escapeHtml(r.resident_name)}</td><td class="amount">${Number(r.people)}</td>${amount(r.wages)}${amount(r.tax)}</tr>`).join(''),
                `<th scope="row" class="ltr-row">Total</th><td></td><td class="amount">${Number(c.eit.people)}</td>${amount(c.eit.wages)}${amount(c.eit.tax)}`)}` : '';
        const lst = c.lst.map(p => `${h4(`Local Services Tax: ${place(p.code, p.name)}`)}
            ${table(`Local Services Tax, ${p.name}`, [['Employee'], ['Social Security no.'], ['Pays taxed', 1], ['Pays exempt', 1], ['Wages', 1], ['Tax', 1]],
                p.rows.map(r => `<tr>${head(r)}<td class="amount">${Number(r.pays)}</td><td class="amount">${Number(r.exempt_pays)}</td>${amount(r.wages)}${amount(r.tax)}</tr>`).join(''),
                `<th scope="row" class="ltr-row">Total (${Number(p.people)} taxed)</th><td></td><td></td><td></td><td></td>${amount(p.tax)}`)}`).join('');
        return `<div class="card" style="padding:12px;margin-bottom:12px;">
            <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;"><h4 style="margin:0;">${escapeHtml(c.name)}</h4><strong>Total ${formatCurrency(c.total)}</strong></div>
            ${c.how ? `<p role="note" style="margin:4px 0;font-size:12px;">${escapeHtml(c.how)}</p>` : ''}
            ${eit}${lst}${LocalTaxPage.billingHtml(c)}</div>`;
    },

    // What of a collector's period a bill holds, and Make Bill while some
    // is left; with nothing left (or no collector) it is grayed with why.
    billingHtml(c) {
        const b = c.billing;
        const left = b.unbilled > 0.004;
        const links = b.bills.map(x => `<a href="#/bills/${Number(x.bill_id)}">${escapeHtml(x.bill_number)}</a> (${formatCurrency(x.amount)})`).join(', ');
        const off = c.vendor_id == null ? 'Choose the tax collector on these jurisdictions first' : left ? '' : 'Everything here is on a bill already';
        return `<div style="margin-top:8px;font-size:13px;">
            ${b.bills.length ? `<p style="margin:4px 0;">${left ? 'Part billed' : 'Already billed'}: ${links}.</p>` : ''}
            ${rowAction(left ? `Make Bill for ${formatCurrency(b.unbilled)}` : 'Make Bill', `LocalTaxPage.makeBill(${Number(c.vendor_id) || 0})`, { cls: 'btn-primary', attrs: `data-write aria-label="${escapeHtml(`Make Bill to ${c.name}${left ? ` for ${formatCurrency(b.unbilled)}` : ''}`)}"`, off })}</div>`;
    },

    async makeBill(vendorId) {
        const p = LocalTaxPage._report;
        if (!p || !vendorId) return;
        if (!(await askConfirm('Make a vendor bill to this tax collector for what of this report is not billed yet?'))) return;
        const when = p.start && p.end ? { start: p.start, end: p.end } : { year: Number(p.year), quarter: Number(p.quarter) };
        try {
            const r = await API.post('/payroll/local-tax/report/bill', { vendor_id: Number(vendorId), ...when });
            toast(`Bill ${r.bill_number} made for ${formatCurrency(r.total)}`);
        } catch (err) { toast(err.message, 'error'); }
        LocalTaxPage.showReport();
    },

    // ---- on the employee -----------------------------------------------------
    // The Local taxes part of the employee form. With no jurisdiction set up
    // the form keeps its one rate, with where to set them up.
    async employeeFieldsHtml(emp) {
        const list = await API.get('/payroll/local-tax/jurisdictions').catch(() => []);
        return LocalTaxPage.employeeFields(emp, list);
    },

    // Pure, so tests read it.
    employeeFields(emp, list) {
        const flat = `<div class="form-group" id="emp-flat-local"><label for="emp-local-rate">Local tax rate (%)</label>
                        <input id="emp-local-rate" name="local_tax_rate" type="number" step="0.01" value="${emp.local_tax_rate ?? ''}" placeholder="county / city / school" title="Flat local income tax where the state requires one: Indiana and Maryland counties, Ohio cities, PA municipalities, Michigan cities"${list.length ? ' aria-describedby="emp-local-note"' : ''}>`;
        if (!list.length) {
            return `${flat}
                        <small style="color:var(--text-muted);">For resident and work-location rates and the Local Services Tax, set up <a href="#/hr/local-taxes" onclick="closeModal()">Local Taxes</a>.</small></div>`;
        }
        const opts = value => '<option value="">None</option>' + list.filter(j => j.is_active || j.id === value).map(j =>
            `<option value="${Number(j.id)}" ${j.id === value ? 'selected' : ''}>${escapeHtml([j.name, j.state, j.code].filter(Boolean).join(', '))}${j.is_active ? '' : ' (inactive)'}</option>`).join('');
        const uses = !!(emp.resident_tax_jurisdiction_id || emp.work_tax_jurisdiction_id);
        const reasons = Object.entries(LocalTaxPage.EXEMPT_REASONS).map(([k, v]) => `<option value="${k}" ${emp.lst_exempt_reason === k ? 'selected' : ''}>${v}</option>`).join('');
        return `<div class="form-group"><label for="emp-resident-tax">Lives in (local tax)</label>
                        <select id="emp-resident-tax" name="resident_tax_jurisdiction_id" onchange="LocalTaxPage.employeeChanged()">${opts(emp.resident_tax_jurisdiction_id)}</select></div>
                    <div class="form-group"><label for="emp-work-tax">Works in (local tax)</label>
                        <select id="emp-work-tax" name="work_tax_jurisdiction_id" aria-describedby="emp-local-who" onchange="LocalTaxPage.employeeChanged()">${opts(emp.work_tax_jurisdiction_id)}</select>
                        <small id="emp-local-who" role="status" style="color:var(--text-muted);">${LocalTaxPage.whoNote(emp.resident_tax_jurisdiction_id, emp.work_tax_jurisdiction_id)}</small></div>
                    ${flat}
                        <small id="emp-local-note" role="status" style="color:var(--text-muted);">${LocalTaxPage.flatNote(uses)}</small></div>
                    <div class="form-group"><div><label for="emp-lst-exempt" style="font-weight:normal;display:inline;">
                        <input type="checkbox" id="emp-lst-exempt" name="lst_exempt" style="width:auto;" ${emp.lst_exempt ? 'checked' : ''} onchange="LocalTaxPage.employeeChanged()"> Exempt from Local Services Tax</label>
                        ${hint("In Pennsylvania the low-income certificate is for one calendar year: ask for a new one each January, and untick this without it. If the year's pay reaches $12,000 the tax starts again on its own, with the shares not withheld. Choose the other reason when another employer withholds the tax, or when payroll you ran elsewhere this year already took it.", 'Local Services Tax exemption')}</div>
                        <label for="emp-lst-reason">Exemption reason</label>
                        <select id="emp-lst-reason" name="lst_exempt_reason"${emp.lst_exempt ? '' : ' disabled'}>${reasons}</select></div>`;
    },

    flatNote(uses) {
        return uses
            ? "Not used: this employee's local tax comes from the jurisdictions chosen above."
            : 'Used only while no jurisdiction is chosen above.';
    },

    // Which rate a half-chosen pair gets (2.33.2 gate, P1-7): with a work
    // location and no home, the work location's nonresident rate is
    // withheld, and nothing on the form said so.
    whoNote(resident, work) {
        return work && !resident
            ? "No home is chosen, so the work location's nonresident rate is withheld. Choose Lives in when the employee's home has a local tax."
            : '';
    },

    employeeChanged() {
        const el = id => document.getElementById(id);
        const uses = !!(el('emp-resident-tax').value || el('emp-work-tax').value);
        el('emp-local-note').textContent = LocalTaxPage.flatNote(uses);
        if (el('emp-local-who')) el('emp-local-who').textContent = LocalTaxPage.whoNote(el('emp-resident-tax').value, el('emp-work-tax').value);
        // the work state's line stops asking for a local rate once a
        // jurisdiction is chosen
        const state = document.querySelector('#modal-body input[name="work_state"]');
        if (el('state-hint') && state && typeof EmployeesPage !== 'undefined') el('state-hint').textContent = EmployeesPage._stateHint(state.value, uses);
        el('emp-lst-reason').disabled = !el('emp-lst-exempt').checked;
    },

    // The form's entries (from FormData, where an unticked box is missing)
    // as the API takes them; nothing when the form had no jurisdictions.
    takeEmployeeFields(data) {
        if (!('resident_tax_jurisdiction_id' in data)) return;
        for (const k of ['resident_tax_jurisdiction_id', 'work_tax_jurisdiction_id']) data[k] = LocalTaxPage._id(data[k]);
        data.lst_exempt = data.lst_exempt === 'on';
        data.lst_exempt_reason = data.lst_exempt ? data.lst_exempt_reason || 'low_income' : null;
    },

    // The employee's Details: where they live and work, and an exemption.
    async employeeDetailsHtml(emp) {
        if (!emp.resident_tax_jurisdiction_id && !emp.work_tax_jurisdiction_id) return '';
        const list = await API.get('/payroll/local-tax/jurisdictions').catch(() => []);
        const name = id => { const j = list.find(x => x.id === id); return j ? escapeHtml([j.name, j.code].filter(Boolean).join(', ')) : '—'; };
        return `<dt>Lives in (local tax)</dt><dd>${name(emp.resident_tax_jurisdiction_id)}</dd>
                    <dt>Works in (local tax)</dt><dd>${name(emp.work_tax_jurisdiction_id)}</dd>
                    ${emp.lst_exempt ? `<dt>Local Services Tax</dt><dd>Exempt: ${LocalTaxPage.EXEMPT_REASONS[emp.lst_exempt_reason] || ''}</dd>` : ''}`;
    },

    // What a pay run withheld for local taxes, a line for each stub.
    runLinesHtml(run) {
        const lines = run.stubs.filter(s => (s.local_taxes || []).length).map(s => {
            const parts = s.local_taxes.map(t => {
                if (t.kind === 'eit') return `earned income tax ${formatCurrency(t.amount)}, ${LocalTaxPage.rateWords(t.rate)} ${t.rate_basis} rate on ${formatCurrency(t.wages)}, owed to ${t.jurisdiction_name}`;
                if (t.amount) return `Local Services Tax ${formatCurrency(t.amount)}, ${t.jurisdiction_name}`;
                return `no Local Services Tax for ${t.jurisdiction_name} (exempt)`;
            });
            return `<p style="margin:0">${escapeHtml(`${s.employee_name || `Employee ${s.employee_id}`}: ${parts.join('; ')}.`)}</p>`;
        });
        return lines.length ? `<div class="card" role="note" style="padding:10px 12px;margin:8px 0"><strong>Local taxes withheld</strong>${lines.join('')}</div>` : '';
    },
};
