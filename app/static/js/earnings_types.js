/**
 * Earnings types (#1690) — the pay items a company sets up itself.
 *   #/hr/earnings-types    the list, and a type's form
 *   #/payroll/register     the payroll register: pay by employee, by pay run
 *                          and by paycheck, a column per type that was paid
 * and the two places a pay run shows them: the lines on the New Pay Run
 * form and the card in the run's own window.
 */
const EarningsTypesPage = {
    // [the API's calc_method, its words]
    CALCS: [
        ['hours_rate', "Hours × the employee's rate"],
        ['hours_multiplier', "Hours × the employee's rate × a multiplier"],
        ['flat', 'A flat amount'],
        ['typed', 'An amount typed on the pay run'],
    ],

    // [the API's field, the tax]
    TAXES: [
        ['subject_federal', 'Federal income tax'],
        ['subject_state', 'State income tax'],
        ['subject_local', 'Local income tax'],
        ['subject_ss', 'Social Security'],
        ['subject_medicare', 'Medicare'],
        ['subject_futa', 'Federal unemployment (FUTA)'],
        ['subject_suta', 'State unemployment (SUTA)'],
    ],

    // The ready-made type for the health premiums an S corporation pays for a
    // more than 2% shareholder (#1729): offered filled in, to look over and save.
    SHAREHOLDER_HEALTH: {
        name: '2% Shareholder Health', calc_method: 'typed', multiplier: null, flat_amount: null, counts_overtime: false,
        expense_account_id: null, w2_box14_label: 'SCorp MP', non_cash: true, shareholders_only: true,
        subject_federal: true, subject_state: false, subject_local: false, subject_ss: false,
        subject_medicare: false, subject_futa: false, subject_suta: false,
    },

    _types: [],
    _accounts: [],

    byHours(t) { return t.calc_method === 'hours_rate' || t.calc_method === 'hours_multiplier'; },

    async render() {
        const [types, accounts] = await Promise.all([
            API.get('/payroll/earnings-types?include_inactive=true'), API.get('/accounts')]);
        EarningsTypesPage._types = types;
        EarningsTypesPage._accounts = accounts;
        const typeRow = t => `<tr data-id="${Number(t.id)}"${t.is_active ? '' : ' class="row--dim"'}>
            <td><strong>${escapeHtml(t.name)}</strong>${t.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}${EarningsTypesPage.markWords(t)}</td>
            <td>${EarningsTypesPage.calcWords(t)}</td>
            <td>${escapeHtml(EarningsTypesPage.taxWords(t))}</td>
            <td>${EarningsTypesPage.accountWords(t)}</td>
            <td>${EarningsTypesPage.byHours(t) ? (t.counts_overtime ? 'Yes' : 'No') : '—'}</td>
            <td>${escapeHtml(t.w2_box14_label || '—')}</td>
            <td class="actions">
                <button class="btn btn-sm btn-secondary" data-write onclick="EarningsTypesPage.showForm(${Number(t.id)})">Edit</button>
                <button class="btn btn-sm btn-secondary" data-write onclick="EarningsTypesPage.setActive(${Number(t.id)}, ${!t.is_active})">${t.is_active ? 'Make inactive' : 'Make active'}</button>
                ${rowAction('Delete', `EarningsTypesPage.del(${Number(t.id)})`, { cls: 'btn-danger', attrs: 'data-write', off: t.used ? 'This type is on a pay run: make it inactive instead' : '' })}
            </td>
        </tr>`;
        return `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>Earnings Types</h2>${hint(`Pay besides the regular wages, such as holiday pay, a shift differential or a commission. Each type says how it is figured, which taxes apply to it and which account it posts to.
                    Add lines of a type to an employee on a new pay run. The line is added to the regular pay, so leave an hourly employee's holiday hours out of the hours entered; a salary already pays a holiday.
                    A pay run already made keeps the type as it was.`, 'Earnings Types')}</div>
                <div style="display:flex;gap:8px;flex-wrap:wrap;">
                    ${types.some(t => t.name.toLowerCase() === EarningsTypesPage.SHAREHOLDER_HEALTH.name.toLowerCase()) ? '' : '<button class="btn btn-secondary" data-write onclick="EarningsTypesPage.showForm(null, EarningsTypesPage.SHAREHOLDER_HEALTH)">Add 2% Shareholder Health</button>'}
                    <button class="btn btn-primary" data-write onclick="EarningsTypesPage.showForm()">+ Add Earnings Type</button>
                </div>
            </div>
            ${types.length ? listViewHtml({
                id: 'earnings-types',
                columns: [{ label: 'Name', key: 'name' }, 'Figured As', 'Taxes', 'Expense Account',
                    'Counts Toward Overtime', 'W-2 Box 14', 'Actions'],
                sort: { id: 'earnings-types' },
                items: types,
                row: typeRow,
            }) : '<div class="empty-state"><p>No earnings types yet. Add one for holiday, sick or bereavement pay, a shift differential, a commission, or any other pay to list on its own.</p></div>'}`;
    },

    calcWords(t) {
        if (t.calc_method === 'hours_multiplier') return `Hours × rate × ${escapeHtml(String(t.multiplier))}`;
        if (t.calc_method === 'flat') return `${formatCurrency(t.flat_amount)} flat`;
        return t.calc_method === 'typed' ? 'Typed on the pay run' : 'Hours × rate';
    },

    taxWords(t) {
        const off = EarningsTypesPage.TAXES.filter(([key]) => !t[key]).map(([, label]) => label);
        if (!off.length) return 'Every tax';
        return off.length === EarningsTypesPage.TAXES.length ? 'No tax' : `Not subject to: ${off.join(', ')}`;
    },

    // what sets a type apart from ordinary pay, under its name (#1729)
    markWords(t) {
        const marks = [t.non_cash ? 'Not paid in cash' : '', t.shareholders_only ? '2% shareholders only' : ''].filter(Boolean);
        return marks.length ? `<br><span style="font-size:12px;">${marks.join(' · ')}</span>` : '';
    },

    accountWords(t) {
        if (t.non_cash) return 'None: posts nothing';
        if (!t.expense_account_id) return 'Gross wages account';
        const a = EarningsTypesPage._accounts.find(x => x.id === t.expense_account_id);
        return a ? accountLabel(a) : `Account ${Number(t.expense_account_id)}`;
    },

    // `preset` fills a new type's form in (SHAREHOLDER_HEALTH)
    showForm(id = null, preset = null) {
        const t = id ? EarningsTypesPage._types.find(x => x.id === id) : preset || {
            name: '', calc_method: 'hours_rate', multiplier: null, flat_amount: null, counts_overtime: false,
            expense_account_id: null, w2_box14_label: '',
            ...Object.fromEntries(EarningsTypesPage.TAXES.map(([key]) => [key, true])),
        };
        if (!t) return;
        const accounts = EarningsTypesPage._accounts.filter(a =>
            (a.is_active && ['expense', 'cogs'].includes(a.account_type)) || a.id === t.expense_account_id);
        openModal(id ? `Edit ${escapeHtml(t.name)}` : 'Add Earnings Type', `
            <form onsubmit="EarningsTypesPage.save(event, ${id ? Number(id) : null})" data-amount-form>
                ${preset ? `<p style="margin:0 0 8px;">For the health premiums an S corporation pays for a more than 2% shareholder. States differ: tick State income tax and Local income tax below if yours tax these premiums, and check with a tax professional.
                    Then tick the shareholder mark on each such employee's record, and add a line of this type with the premium to a pay run.</p>` : ''}
                <div class="form-grid">
                    <div class="form-group"><label for="et-name">Name on the pay stub *</label>
                        <input id="et-name" name="name" required maxlength="60" value="${escapeHtml(t.name)}"></div>
                    <div class="form-group"><label for="et-calc">Figured as</label>
                        <select id="et-calc" name="calc_method" onchange="EarningsTypesPage.calcChanged(this.form)">${EarningsTypesPage.CALCS.map(([v, l]) =>
                            `<option value="${v}"${v === t.calc_method ? ' selected' : ''}>${l}</option>`).join('')}</select></div>
                    <div class="form-group" data-calc="hours_multiplier"><label for="et-multiplier">Multiplier *</label>
                        <input id="et-multiplier" name="multiplier" type="number" step="0.0001" min="0.0001" max="100" value="${t.multiplier ?? 1.5}"></div>
                    <div class="form-group" data-calc="flat"><label for="et-flat">Flat amount *</label>
                        <input id="et-flat" name="flat_amount" class="money" type="number" step="any" value="${t.flat_amount ?? ''}"></div>
                    <div class="form-group" data-cash><label for="et-account">Expense account</label>
                        <select id="et-account" name="expense_account_id"><option value="">Same as gross wages</option>${accounts.map(a =>
                            `<option value="${Number(a.id)}"${a.id === t.expense_account_id ? ' selected' : ''}>${accountLabel(a, null, ' ')}</option>`).join('')}</select></div>
                    <div class="form-group"><label for="et-box14">W-2 box 14 label ${hint("Prints the year's total of this type in box 14 of the employee's W-2 under this label. Types with the same label are added together. Leave it blank to print nothing.", 'W-2 box 14 label')}</label>
                        <input id="et-box14" name="w2_box14_label" maxlength="20" value="${escapeHtml(t.w2_box14_label || '')}"></div>
                </div>
                <div style="margin:8px 0;">
                    <label><input type="checkbox" id="et-non-cash" name="non_cash"${t.non_cash ? ' checked' : ''} onchange="EarningsTypesPage.calcChanged(this.form)"> Not paid in cash (added to taxable wages only)</label>
                    ${hint(`Tick this for something the company provides that is taxed as wages, such as the health premiums an S corporation pays for a more than 2% shareholder, or the cost of group-term life insurance over $50,000.
                        The amount is added to the wages of the taxes ticked below. It is not part of gross or net pay, and the tax on it comes out of the rest of the paycheck. It posts nothing: the cost was booked where the company paid it.`, 'Not paid in cash')}
                </div>
                <div style="margin:8px 0;">
                    <label><input type="checkbox" name="shareholders_only"${t.shareholders_only ? ' checked' : ''}> Only for more than 2% S corporation shareholders</label>
                    ${hint("A pay run refuses a line of this type for anyone else. Tick the shareholder mark on the employee's own record first.", 'Only for more than 2% S corporation shareholders')}
                </div>
                <fieldset style="margin:8px 0;"><legend>Subject to ${hint(`Untick a tax that does not apply to this pay. It is then left out of the wages that tax is figured on, on the paycheck, the W-2 and the tax returns. Check with a tax professional before unticking one.
                    A state's own premiums, such as disability, paid leave and workers' compensation, have no switch: they are figured as they are on any other pay.`, 'Subject to')}</legend>
                    <div style="display:flex;gap:6px 16px;flex-wrap:wrap;">${EarningsTypesPage.TAXES.map(([key, label]) =>
                        `<label><input type="checkbox" name="${key}"${t[key] ? ' checked' : ''}> ${label}</label>`).join('')}</div>
                </fieldset>
                <div data-calc="hours_rate hours_multiplier" style="margin:8px 0;">
                    <label><input type="checkbox" name="counts_overtime"${t.counts_overtime ? ' checked' : ''}> Hours count toward overtime</label>
                    ${hint(`Tick this for hours worked besides the ones entered as the employee's hours. Leave it off for time not worked, such as a holiday, and for extra pay on hours already entered, such as a shift differential.
                        The pay run adds these hours to the employee's own and says when they pass 40 a week. It does not figure the overtime: enter overtime as Overtime Hours on the employee's time entries, and a run that uses approved time entries pays it.`, 'Hours count toward overtime')}
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary" data-write>Save Earnings Type</button>
                </div>
            </form>`);
        EarningsTypesPage.calcChanged($('#et-calc').form);
    },

    // Only the fields the chosen calculation uses are on the form. Pay that
    // is not cash has no hours and no account of its own.
    calcChanged(form) {
        const nonCash = form.non_cash.checked;
        [...form.calc_method.options].forEach(o => { o.disabled = nonCash && o.value.startsWith('hours'); });
        if (nonCash && form.calc_method.value.startsWith('hours')) form.calc_method.value = 'typed';
        form.querySelector('[data-cash]').hidden = nonCash;
        const calc = form.calc_method.value;
        form.querySelectorAll('[data-calc]').forEach(box => {
            const on = box.dataset.calc.split(' ').includes(calc);
            box.hidden = !on;
            box.querySelectorAll('input').forEach(i => { i.disabled = !on; if (i.type === 'number') i.required = on; });
        });
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        const calc = form.calc_method.value;
        const data = {
            name: form.elements.name.value.trim(),
            calc_method: calc,
            multiplier: calc === 'hours_multiplier' ? Number(form.multiplier.value) : null,
            flat_amount: calc === 'flat' ? Number(form.flat_amount.value) : null,
            expense_account_id: form.non_cash.checked ? null : Number(form.expense_account_id.value) || null,
            non_cash: form.non_cash.checked,
            shareholders_only: form.shareholders_only.checked,
            w2_box14_label: form.w2_box14_label.value.trim() || null,
            counts_overtime: calc.startsWith('hours') && form.counts_overtime.checked,
        };
        for (const [key] of EarningsTypesPage.TAXES) data[key] = form[key].checked;
        try {
            if (id) await API.put(`/payroll/earnings-types/${id}`, data);
            else await API.post('/payroll/earnings-types', data);
            toast(id ? 'Earnings type saved' : 'Earnings type added');
            closeModal();
            App.navigate('#/hr/earnings-types');
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    async setActive(id, active) {
        if (!active && !(await askConfirm('Make this earnings type inactive? It is no longer offered on a new pay run. Pay already made keeps it.'))) return;
        try {
            await API.put(`/payroll/earnings-types/${id}`, { is_active: active });
            toast(active ? 'Earnings type made active' : 'Earnings type made inactive');
            App.navigate('#/hr/earnings-types');
        } catch (err) { toast(err.message, 'error'); }
    },

    async del(id) {
        if (!(await askConfirm('Delete this earnings type? No pay run has used it.', { danger: true }))) return;
        try {
            await API.del(`/payroll/earnings-types/${id}`);
            toast('Earnings type deleted');
            App.navigate('#/hr/earnings-types');
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- The New Pay Run form ----------------------------------------------
    // The types that can be paid; none (and a form as it always was) when
    // the company has set none up.
    async loadForRun(emps) {
        EarningsTypesPage._runTypes = await API.get('/payroll/earnings-types');
        EarningsTypesPage._runEmps = emps;
        EarningsTypesPage._runSeq = 0;
    },

    runFormHtml() {
        if (!(EarningsTypesPage._runTypes || []).length) return '';
        return `
            <div style="display:flex; gap:4px; align-items:center; margin:16px 0 8px;"><h3 id="pr-earnings-title" style="margin:0;font-size:14px;">Other Earnings</h3>${hint("Each line is added to the employee's regular pay. Leave an hourly employee's holiday hours out of the hours entered above; a salary already pays a holiday.", 'Other Earnings')}</div>${EarningsTypesPage._runTypes.some(t => t.non_cash) ? `
            <p style="margin:0 0 8px;font-size:12px">A type marked "not paid in cash" adds to taxable wages only. It is not in gross or net pay.</p>` : ''}
            <div class="table-container" id="pr-earnings-box" hidden><table aria-labelledby="pr-earnings-title">
                <thead><tr><th scope="col">Employee</th><th scope="col">Earnings Type</th><th scope="col">Hours or Amount</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody id="pr-earnings"></tbody>
            </table></div>
            <button type="button" class="btn btn-secondary" data-write onclick="EarningsTypesPage.addRunLine()">+ Add Earnings</button>`;
    },

    addRunLine() {
        const n = ++EarningsTypesPage._runSeq;
        const row = document.createElement('tr');
        row.dataset.earningsLine = n;
        row.innerHTML = `
            <td><select class="pr-earn-emp" aria-label="Employee, earnings line ${n}">${EarningsTypesPage._runEmps.map(e =>
                `<option value="${Number(e.id)}">${escapeHtml(e.first_name)} ${escapeHtml(e.last_name)}</option>`).join('')}</select></td>
            <td><select class="pr-earn-type" aria-label="Earnings type, line ${n}" onchange="EarningsTypesPage.runTypeChanged(this.closest('tr'))">${EarningsTypesPage._runTypes.map(t =>
                `<option value="${Number(t.id)}">${escapeHtml(t.name)}${t.non_cash ? ' (not paid in cash)' : ''}</option>`).join('')}</select></td>
            <td><label class="pr-earn-hours-box"><input type="number" class="pr-earn-hours" step="0.01" min="0" aria-label="Hours, earnings line ${n}" style="width:80px;"> hours</label>
                <label class="pr-earn-amount-box">$ <input type="number" class="money pr-earn-amount" data-field="earnings_amount" step="any" aria-label="Amount, earnings line ${n}" style="width:100px;"></label>
                <span class="pr-earn-flat"></span></td>
            <td class="actions"><button type="button" class="btn btn-sm btn-secondary" data-write aria-label="Remove earnings line ${n}" onclick="EarningsTypesPage.removeRunLine(this.closest('tr'))">Remove</button></td>`;
        $('#pr-earnings').appendChild(row);
        $('#pr-earnings-box').hidden = false;
        EarningsTypesPage.runTypeChanged(row);
        row.querySelector('.pr-earn-emp').focus();
    },

    removeRunLine(row) {
        row.remove();
        $('#pr-earnings-box').hidden = !$('#pr-earnings').children.length;
    },

    // A type figured by the hour asks for hours, a typed one for the
    // amount; a flat one says its amount.
    runTypeChanged(row) {
        const t = EarningsTypesPage._runTypes.find(x => x.id === Number(row.querySelector('.pr-earn-type').value));
        const hours = EarningsTypesPage.byHours(t);
        row.querySelector('.pr-earn-hours-box').hidden = !hours;
        row.querySelector('.pr-earn-amount-box').hidden = t.calc_method !== 'typed';
        row.querySelector('.pr-earn-flat').textContent = t.calc_method === 'flat' ? `${formatCurrency(t.flat_amount)} flat` : '';
    },

    // {employee id: [the API's earnings lines]} as entered. Throws, in a
    // sentence, for a line whose employee is not being paid on the run: it
    // would otherwise be dropped unsaid.
    runLines(paidIds) {
        const byEmp = {};
        $$('#pr-earnings tr').forEach(row => {
            const emp = Number(row.querySelector('.pr-earn-emp').value);
            const t = EarningsTypesPage._runTypes.find(x => x.id === Number(row.querySelector('.pr-earn-type').value));
            if (!paidIds.includes(emp)) {
                const e = EarningsTypesPage._runEmps.find(x => x.id === emp);
                throw new Error(`${e.first_name} ${e.last_name} has a ${t.name} line but is not ticked to be paid. Tick the employee, or remove the line.`);
            }
            const line = { earnings_type_id: t.id };
            if (EarningsTypesPage.byHours(t)) line.hours = Number(row.querySelector('.pr-earn-hours').value) || 0;
            else if (t.calc_method === 'typed') line.amount = Number(row.querySelector('.pr-earn-amount').value) || 0;
            (byEmp[emp] = byEmp[emp] || []).push(line);
        });
        return byEmp;
    },

    // ---- A pay run's own window --------------------------------------------
    runCardHtml(run, who) {
        return EarningsTypesPage._cashCardHtml(run, who) + EarningsTypesPage._nonCashCardHtml(run, who);
    },

    // What was taxed and not paid in cash (#1729): the lines of a type marked
    // so, and the employer side of a benefit taxable to the employee.
    _nonCashCardHtml(run, who) {
        const lines = (run.stubs || []).flatMap(s => [
            ...(s.earnings || []).filter(e => e.non_cash).map(e => [s, e.name, e.amount, e]),
            ...(s.benefits || []).filter(b => b.employer_taxable && b.employer_amount).map(b => [s, b.name, b.employer_amount,
                Object.fromEntries(EarningsTypesPage.TAXES.map(([key]) => [key, b[`employer_${key}`]]))]),
        ]);
        if (!lines.length) return '';
        return `<section class="card" aria-label="Taxable, not paid in cash" style="padding:10px 12px;margin:8px 0">
            <h4 style="margin:0 0 6px">Taxable, not paid in cash</h4>
            <p style="margin:0 0 6px;font-size:12px">Added to taxable wages only. Not part of the gross or net above; the tax on it is in the taxes above.</p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Employee</th><th scope="col">For</th><th scope="col" class="amount">Amount</th><th scope="col">Taxes</th></tr></thead>
                <tbody>${lines.map(([s, name, amount, taxes]) => `<tr>
                    <td>${escapeHtml(who(s))}</td><td>${escapeHtml(name)}</td>
                    <td class="amount">${formatCurrency(amount)}</td>
                    <td>${escapeHtml(EarningsTypesPage.taxWords(taxes))}</td></tr>`).join('')}</tbody></table></div>
        </section>`;
    },

    _cashCardHtml(run, who) {
        const lines = (run.stubs || []).flatMap(s => (s.earnings || []).filter(e => !e.non_cash).map(e => [s, e]));
        if (!lines.length) return '';
        const rows = lines.map(([s, e]) => `<tr>
                <td>${escapeHtml(who(s))}</td><td>${escapeHtml(e.name)}</td>
                <td class="amount">${e.hours == null ? '—' : Number(e.hours).toFixed(2)}</td>
                <td class="amount">${e.rate == null ? '—' : `${EarningsTypesPage.rateWords(e.rate)}${e.multiplier == null ? '' : ` × ${escapeHtml(String(e.multiplier))}`}`}</td>
                <td class="amount">${formatCurrency(e.amount)}</td>
                <td>${escapeHtml(EarningsTypesPage.taxWords(e))}</td></tr>`).join('');
        return `<section class="card" aria-label="Other earnings" style="padding:10px 12px;margin:8px 0">
            <h4 style="margin:0 0 6px">Other earnings</h4>
            <p style="margin:0 0 6px;font-size:12px">Part of each employee's gross above. These hours are not in the Hours column.</p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Employee</th><th scope="col">Earnings Type</th><th scope="col" class="amount">Hours</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th><th scope="col">Taxes</th></tr></thead>
                <tbody>${rows}</tbody></table></div>
        </section>`;
    },

    // a salary's hourly rate is kept to four places; to the cent otherwise
    rateWords(rate) {
        const v = Number(rate);
        return Math.abs(v * 100 - Math.round(v * 100)) < 1e-6 ? formatCurrency(v) : `$${v.toFixed(4)}`;
    },
};

const PayrollRegisterPage = {
    _start: null,
    _end: null,
    _view: 'employees',

    VIEWS: [['employees', 'By Employee'], ['runs', 'By Pay Run'], ['paychecks', 'By Paycheck']],

    MONEY: [['gross', 'Gross Pay'], ['federal_tax', 'Federal'], ['ss_tax', 'Social Security'], ['medicare_tax', 'Medicare'],
        ['state_tax', 'State'], ['state_other', 'Other State and Local'], ['pretax_deductions', 'Pre-Tax Deductions'],
        ['posttax_deductions', 'Post-Tax Deductions'], ['garnishments', 'Garnishments'], ['reimbursements', 'Reimbursements'], ['net', 'Net Pay']],

    async render() {
        const p = PayrollRegisterPage;
        // the whole of this year: a pay run is often processed before its pay
        // date, and one dated after today was left out until Through was moved
        // (2.33.3 round 2, PN2-1)
        if (!p._end) { const year = todayISO().slice(0, 4); p._start = `${year}-01-01`; p._end = `${year}-12-31`; }
        const q = `start_date=${encodeURIComponent(p._start)}&end_date=${encodeURIComponent(p._end)}`;
        let data = null;
        let problem = '';
        try { data = await API.get(`/payroll/register?${q}`); } catch (err) { problem = err.message; }
        const tabs = p.VIEWS.map(([id, label]) =>
            `<button type="button" class="btn ${p._view === id ? 'btn-primary' : 'btn-secondary'}" aria-pressed="${p._view === id}" onclick="PayrollRegisterPage.show('${id}')">${label}</button>`).join(' ');
        return `
            <div class="page-header">
                <h2>Payroll Register</h2>
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                    <a class="btn btn-secondary" href="#/payroll">Back to Payroll</a>
                    <button type="button" class="btn btn-secondary" onclick="window.open('/api/payroll/register/csv?${q}&view=${p._view}','_blank')"${data && data.paychecks.length ? '' : ' disabled'}>Save CSV</button>
                </div>
            </div>
            <form onsubmit="PayrollRegisterPage.setDates(event)" style="display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;margin-bottom:12px;">
                <div class="form-group"><label for="reg-start">Pay dates from</label><input id="reg-start" name="start" type="date" required value="${escapeHtml(p._start)}"></div>
                <div class="form-group"><label for="reg-end">Through</label><input id="reg-end" name="end" type="date" required value="${escapeHtml(p._end)}"></div>
                <button type="submit" class="btn btn-secondary">Show</button>
                <div style="display:flex;gap:4px;">${tabs}</div>
            </form>
            ${problem ? `<div class="empty-state"><p>${escapeHtml(problem)}</p></div>` : p._table(data)}`;
    },

    _table(data) {
        const p = PayrollRegisterPage;
        if (!data.paychecks.length) return '<div class="empty-state"><p>No processed pay run has a pay date in this range.</p></div>';
        const view = p._view;
        // a type has its columns only when it was paid in the range
        const types = data.earnings_types;
        // taxed and not paid in cash (#1729): in no gross, so after Net Pay
        const nonCash = data.non_cash || [];
        // the money columns with nothing in them but Gross and Net are left out
        const money = p.MONEY.filter(([key]) => key === 'gross' || key === 'net' || Number(data.total[key]) !== 0);
        const amount = v => `<td class="amount">${formatCurrency(v)}</td>`;
        const hours = v => `<td class="amount">${v == null ? '—' : Number(v).toFixed(2)}</td>`;
        const cells = r => {
            const paid = Object.fromEntries(r.earnings.map(e => [e.earnings_type_id, e]));
            return `${view === 'paychecks' ? '' : `<td class="amount">${Number(r.paychecks)}</td>`}${hours(r.hours)}${amount(r.wages)}`
                + types.map(t => `${t.has_hours ? hours(paid[t.id] ? paid[t.id].hours : null) : ''}${paid[t.id] ? amount(paid[t.id].amount) : '<td class="amount">—</td>'}`).join('')
                + money.map(([key]) => amount(r[key])).join('')
                + nonCash.map(t => {
                    const e = (r.non_cash || []).find(x => x.key === t.key);
                    return e ? amount(e.amount) : '<td class="amount">—</td>';
                }).join('');
        };
        // a date and a period keep to one line too: at 1280 px the period
        // folded onto four (2.33.2 gate, PM1-5)
        const dates = r => `<td style="white-space:nowrap">${formatDate(r.pay_date)}</td><td style="white-space:nowrap">${formatDate(r.period_start)} - ${formatDate(r.period_end)}</td>`;
        // the table is as wide as its earnings types and scrolls sideways, so
        // a name keeps to one line and does not fold to three (2.33.2 gate, P1-6)
        const name = r => `<td style="white-space:nowrap">${escapeHtml(r.employee_name)}</td>`;
        const lead = {
            employees: name,
            runs: dates,
            paychecks: r => `${dates(r)}${name(r)}`,
        }[view];
        const heads = { employees: ['Employee'], runs: ['Pay Date', 'Period'], paychecks: ['Pay Date', 'Period', 'Employee'] }[view];
        const right = label => ({ label, cls: 'amount' });
        return listViewHtml({
            id: `payroll-register-${view}`,
            columns: [...heads, ...(view === 'paychecks' ? [] : [right('Paychecks')]), right('Hours'), right('Wages'),
                ...types.flatMap(t => [...(t.has_hours ? [right(`${escapeHtml(t.name)} Hours`)] : []), right(escapeHtml(t.name))]),
                ...money.map(([, label]) => right(label)),
                ...nonCash.map(t => right(`${escapeHtml(t.name)} (not paid in cash)`))],
            items: data[view],
            row: r => `<tr>${lead(r)}${cells(r)}</tr>`,
            drawn: () => p._fit(),
            // a foot's cells have no padding of their own: a row's, so the
            // totals stand under their columns
            foot: () => `<tfoot><tr style="font-weight:700"><th scope="row" colspan="${heads.length}" style="padding:3px 10px;text-align:left">Total</th>${
                cells(data.total).replaceAll('<td class="amount">', '<td class="amount" style="padding:3px 10px">')}</tr></tfoot>`,
        });
    },

    // A table wider than its box is marked, so the box counts its sideways
    // bar in its height (style.css, .list-scroll--wide). Again when the box
    // changes width, and when the pager draws other rows.
    _fit() {
        const box = document.getElementById(`payroll-register-${PayrollRegisterPage._view}-table`);
        if (box) box.classList.toggle('list-scroll--wide', box.scrollWidth > box.clientWidth + 1);
    },

    // The route's: what it returns runs when the page is left.
    mount() {
        const p = PayrollRegisterPage;
        const box = document.getElementById(`payroll-register-${p._view}-table`);
        if (!box) return null;
        p._fit();
        if (typeof ResizeObserver !== 'function') return null;
        const watch = new ResizeObserver(() => requestAnimationFrame(p._fit));
        watch.observe(box);
        return () => watch.disconnect();
    },

    show(view) { PayrollRegisterPage._view = view; App.navigate('#/payroll/register'); },

    setDates(e) {
        e.preventDefault();
        PayrollRegisterPage._start = e.target.start.value;
        PayrollRegisterPage._end = e.target.end.value;
        App.navigate('#/payroll/register');
    },
};
