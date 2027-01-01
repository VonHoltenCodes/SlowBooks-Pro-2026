/**
 * Employees — CRUD for employee records
 * Feature 17: Payroll basics
 */
const EmployeesPage = {
    _states: [],
    // The work state's one line. A state with local taxes asks for a local
    // rate until the employee's local tax jurisdictions are chosen; then the
    // tax comes from those, and the line says so (2.33.2 gate, P1-7).
    _usesJurisdictions() {
        const el = id => document.getElementById(id);
        return !!((el('emp-resident-tax') && el('emp-resident-tax').value) || (el('emp-work-tax') && el('emp-work-tax').value));
    },
    _stateHint(code, uses = EmployeesPage._usesJurisdictions()) {
        const st = EmployeesPage._states.find(x => x.code === (code || '').toUpperCase());
        if (!st) return 'Type a 2-letter code; every state + DC is supported';
        const local = !st.uses_local_rate ? '' : uses ? ' · local tax from the jurisdictions chosen' : ' · needs a local rate';
        return `${st.name}: ${st.summary}${local}${st.uses_rate_election ? ' · elected rate' : ''}`;
    },
    async render() {
        const emps = await API.get(`/employees${ActiveLists.query('employees')}`);
        ActiveLists.remember('employees', emps);
        // the search box (name, email or employee number) shows once there
        // is a list to look through
        const search = emps.length ? `
                    <input type="search" id="employees-filter" aria-label="Search employees" placeholder="Search by name, email or number"
                        style="min-width:260px;" oninput="EmployeesPage.filterRows(this.value)">
                    <span id="employees-filter-note" role="status" style="font-size:11px; color:var(--gray-500);"></span>` : '';
        let html = `
            <div class="page-header page-header--filters">
                <h2>Employees</h2>
                <div class="page-header__filters">${ActiveLists.pickerHtml('employees')}${search}</div>
                <button class="btn btn-primary" onclick="EmployeesPage.showForm()">+ Add Employee</button>
            </div>`;

        if (emps.length === 0 && ActiveLists.emptyText('employees')) {
            html += `<div class="empty-state"><p>${ActiveLists.emptyText('employees')}</p></div>`;
        } else if (emps.length === 0) {
            html += '<div class="empty-state"><p>No employees added yet</p></div>';
        } else {
            EmployeesPage._q = '';
            html += listViewHtml(EmployeesPage.listOptions(emps));
        }
        return html;
    },

    // The Employees list. The Employee no. column (2.33.1) is there only
    // when at least one employee in the list has a number, so a company
    // that does not number its people sees the list it always had.
    listOptions(emps) {
        const numbered = EmployeesPage.usesNumbers(emps);
        return {
            id: 'emp-list',
            columns: [
                { label: 'Name', key: 'last_name' },
                ...(numbered ? [{ label: 'Employee no.', key: 'employee_number' }] : []),
                { label: 'Pay Type', key: 'pay_type' },
                { label: 'Rate', cls: 'amount', key: 'pay_rate' },
                'Status',
                { label: 'Filing', key: 'filing_status' },
                'Actions'],
            sort: { id: 'emp-list' },
            items: emps,
            // the search box keeps the rows it matches, across every page
            match: e => !EmployeesPage._q || EmployeesPage._haystack(e).includes(EmployeesPage._q),
            row: e => `<tr data-id="${Number(e.id)}">
                    <td><strong>${escapeHtml(e.first_name)} ${escapeHtml(e.last_name)}</strong></td>
                    ${numbered ? `<td>${escapeHtml(e.employee_number || '')}</td>` : ''}
                    <td>${e.pay_type}</td>
                    <td class="amount">${formatCurrency(e.pay_rate)}${e.pay_type==='hourly'?'/hr':'/yr'}</td>
                    <td>${e.is_active ? '<span class="badge badge-paid">Active</span>' : '<span class="badge badge-draft">Inactive</span>'}</td>
                    <td>${e.filing_status}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="EmployeesPage.showForm(${e.id})">Edit</button>
                        <button class="btn btn-sm btn-secondary" onclick="EmployeesPage.viewDetails(${e.id})">Details</button>
                        ${ActiveLists.buttonHtml('employees', e)}
                    </td>
                </tr>`,
        };
    },

    usesNumbers(emps) { return (emps || []).some(e => String(e.employee_number || '').trim() !== ''); },

    // What the search box looks through for an employee: the name, the
    // email and the employee number (never any part of a Social Security
    // number).
    _haystack(e) {
        return `${e.first_name || ''} ${e.last_name || ''} ${e.email || ''} ${e.employee_number || ''}`.toLowerCase();
    },

    // The search box narrows the list as you type, every page of it; the
    // note says how many of how many show.
    filterRows(text) {
        EmployeesPage._q = (text || '').trim().toLowerCase();
        ListView.refresh('emp-list');
        const note = document.getElementById('employees-filter-note');
        const all = (_listSortState['emp-list'] || { items: [] }).items.length;
        if (note) note.textContent = EmployeesPage._q ? `${ListView.rows('emp-list').length} of ${all} employees` : '';
    },

    async showForm(id = null) {
        let emp = {
            first_name: '', last_name: '', pay_type: 'hourly', pay_rate: 0,
            filing_status: 'single', hire_date: todayISO(),
            email: '', pay_frequency: 'biweekly', work_state: '', residence_state: '',
            state_allowances: 0, state_extra_withholding: 0, state_rate_override: '', local_tax_rate: '',
            role: 'employee', manager_id: '',
            scorp_shareholder: false,
            multiple_jobs: false, dependents_amount: 0, other_income_annual: 0,
            deductions_annual: 0, extra_withholding: 0,
            address1: '', address2: '', city: '', state: '', zip: '',
            wc_class_code: '', notes: ''
        };
        if (id) emp = await API.get(`/employees/${id}`);
        // what the SSN box started as, to tell a new number from the shown one
        EmployeesPage._ssnEmp = emp;
        EmployeesPage._ssnRevealed = '';

        const groups = await API.get('/benefits/groups').catch(() => []);
        const states = await API.get('/payroll/states').catch(() => []);
        EmployeesPage._states = states;
        const stateHint = (code) => EmployeesPage._stateHint(code, !!(emp.resident_tax_jurisdiction_id || emp.work_tax_jurisdiction_id));
        const stateList = '<datalist id="state-codes">' + states.map(x => `<option value="${x.code}">${escapeHtml(x.name)} — ${escapeHtml(x.summary)}</option>`).join('') + '</datalist>';
        // Union Payroll (#1654): the home local and classification, with the area on
        const unionFields = typeof UnionPage !== 'undefined' ? await UnionPage.employeeFieldsHtml(emp) : '';
        // Local taxes (#1691): where the employee lives and works, or the one rate
        const localFields = typeof LocalTaxPage !== 'undefined' ? await LocalTaxPage.employeeFieldsHtml(emp) : '';
        const groupOpts = '<option value="">— none —</option>' + groups.map(g => `<option value="${g.id}" ${String(g.id) === String(emp.employee_group_id || '') ? 'selected' : ''}>${escapeHtml(g.name)}</option>`).join('');
        openModal(id ? 'Edit Employee' : 'Add Employee', `
            <form onsubmit="EmployeesPage.save(event, ${id})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>First Name *</label>
                        <input name="first_name" required value="${escapeHtml(emp.first_name)}"></div>
                    <div class="form-group"><label>Last Name *</label>
                        <input name="last_name" required value="${escapeHtml(emp.last_name)}"></div>
                    <div class="form-group"><label for="emp-number">Employee number ${hint("Your company's own number for this employee, if you use one: letters, digits and dashes, up to 20. Each employee's is different. Optional; SlowBooks Pro never makes one up. Not the Social Security number.", 'Employee number', 'emp-number-hint')}</label>
                        <input id="emp-number" name="employee_number" maxlength="20" autocomplete="off" spellcheck="false" aria-describedby="emp-number-hint" value="${escapeHtml(emp.employee_number || '')}"></div>
                    ${EmployeesPage._ssnFieldHtml(id, emp)}
                    <div class="form-group"><label>Email</label>
                        <input name="email" type="email" value="${escapeHtml(emp.email || '')}"></div>
                    ${EmployeesPage._stubPasswordFieldHtml(emp)}
                    <div class="form-group"><label>Pay Type</label>
                        <select name="pay_type">
                            <option value="hourly" ${emp.pay_type==='hourly'?'selected':''}>Hourly</option>
                            <option value="salary" ${emp.pay_type==='salary'?'selected':''}>Salary</option>
                        </select></div>
                    <div class="form-group"><label>Pay Rate</label>
                        <input name="pay_rate" class="money" type="number" step="any" value="${emp.pay_rate}"></div>
                    <div class="form-group"><label>${Terms.text('Job cost rate ($/hr)')}</label>
                        <input name="cost_rate" class="money" type="number" step="any" value="${emp.cost_rate ?? ''}" placeholder="blank = pay rate (salary ÷ 2080)" title="${Terms.text('Loaded hourly cost used when time posts to a job')}"></div>
                    <div class="form-group"><label>Burden %</label>
                        <input name="burden_pct" type="number" step="0.01" value="${emp.burden_pct ?? ''}" placeholder="blank = Labor cost type's" title="Overrides the labor cost type's burden % for this employee"></div>
                    <div class="form-group"><label>Benefit group</label>
                        <select name="employee_group_id" title="The group's benefit codes apply unless an enrollment overrides them">${groupOpts}</select></div>
                    ${unionFields}
                    <div class="form-group"><label>Pay Frequency</label>
                        <select name="pay_frequency">
                            <option value="biweekly" ${(emp.pay_frequency||'biweekly')==='biweekly'?'selected':''}>Bi-Weekly</option>
                            <option value="weekly" ${emp.pay_frequency==='weekly'?'selected':''}>Weekly</option>
                            <option value="semi_monthly" ${emp.pay_frequency==='semi_monthly'?'selected':''}>Semi-Monthly</option>
                            <option value="monthly" ${emp.pay_frequency==='monthly'?'selected':''}>Monthly</option>
                        </select></div>
                    <div class="form-group"><label>Filing Status</label>
                        <select name="filing_status">
                            <option value="single" ${emp.filing_status==='single'?'selected':''}>Single</option>
                            <option value="married" ${emp.filing_status==='married'?'selected':''}>Married</option>
                            <option value="head_of_household" ${emp.filing_status==='head_of_household'?'selected':''}>Head of Household</option>
                        </select></div>
                    <div class="form-group"><label>Hire Date</label>
                        <input name="hire_date" type="date" value="${emp.hire_date || ''}"></div>
                    <div class="form-group"><label>Work State</label>
                        <input name="work_state" maxlength="2" pattern="[A-Za-z]{2}" title="Two-letter state code, like IL" list="state-codes" placeholder="e.g. IL" value="${escapeHtml(emp.work_state || '')}" oninput="const h=document.getElementById('state-hint'); if(h) h.textContent=EmployeesPage._stateHint(this.value);">
                        <small id="state-hint" style="color:var(--gray-400);">${escapeHtml(stateHint(emp.work_state))}</small></div>
                    <div class="form-group"><label>Residence State</label>
                        <input name="residence_state" maxlength="2" pattern="[A-Za-z]{2}" title="Two-letter state code, like IL" list="state-codes" placeholder="e.g. IL" value="${escapeHtml(emp.residence_state || '')}"></div>
                    <div class="form-group"><label>State W-4 allowances</label>
                        <input name="state_allowances" type="number" min="0" step="1" value="${emp.state_allowances ?? 0}" title="Exemptions claimed on the state certificate (IL-W-4 line 1, MI-W4, VA-4 …)"></div>
                    <div class="form-group"><label>Extra state withholding ($/period)</label>
                        <input name="state_extra_withholding" class="money" type="number" step="any" value="${emp.state_extra_withholding ?? 0}"></div>
                    <div class="form-group"><label>Elected state rate (%)</label>
                        <input name="state_rate_override" type="number" step="0.1" value="${emp.state_rate_override ?? ''}" placeholder="Arizona A-4 only" title="Percentage-election states (Arizona): the rate the employee chose"></div>
                    ${localFields}
                    ${stateList}
                    <div class="form-group"><label>Role</label>
                        <select name="role">
                            <option value="employee" ${(emp.role||'employee')==='employee'?'selected':''}>Employee</option>
                            <option value="manager" ${emp.role==='manager'?'selected':''}>Manager</option>
                            <option value="admin" ${emp.role==='admin'?'selected':''}>Admin</option>
                        </select></div>
                    <div class="form-group"><label>Manager ID (optional)</label>
                        <input name="manager_id" type="number" value="${emp.manager_id || ''}"></div>
                    <div class="form-group"><label>WC Class Code</label>
                        <input name="wc_class_code" value="${escapeHtml(emp.wc_class_code || '')}"></div>
                    <div class="form-group" style="grid-column:1/-1">
                        <label style="display:inline"><input name="scorp_shareholder" type="checkbox" ${emp.scorp_shareholder ? 'checked' : ''}> More than 2% S corporation shareholder</label>
                        ${hint("Tick this for an employee who owns more than 2% of the S corporation. Family members who count as shareholders by attribution are included. It changes no pay by itself: it lets a pay run add the earnings types kept for shareholders, such as 2% Shareholder Health.", 'More than 2% S corporation shareholder')}</div>
                </div>

                <h4>Form W-4 (2020+)</h4>
                <div class="form-grid">
                    <div class="form-group" style="grid-column:1/-1">
                        <label><input name="multiple_jobs" type="checkbox" ${emp.multiple_jobs ? 'checked' : ''}> Multiple Jobs / Spouse Works</label>
                    </div>
                    <div class="form-group"><label>Dependents Amount ($)</label>
                        <input name="dependents_amount" class="money" type="number" step="any" value="${emp.dependents_amount || 0}"></div>
                    <div class="form-group"><label>Other Income Annual ($)</label>
                        <input name="other_income_annual" class="money" type="number" step="any" value="${emp.other_income_annual || 0}"></div>
                    <div class="form-group"><label>Deductions Annual ($)</label>
                        <input name="deductions_annual" class="money" type="number" step="any" value="${emp.deductions_annual || 0}"></div>
                    <div class="form-group"><label>Extra Withholding ($)</label>
                        <input name="extra_withholding" class="money" type="number" step="any" value="${emp.extra_withholding || 0}"></div>
                </div>

                <h4>Address</h4>
                <div class="form-grid">
                    <div class="form-group" style="grid-column:1/-1"><label>Address Line 1</label>
                        <input name="address1" value="${escapeHtml(emp.address1 || '')}"></div>
                    <div class="form-group" style="grid-column:1/-1"><label>Address Line 2</label>
                        <input name="address2" value="${escapeHtml(emp.address2 || '')}"></div>
                    <div class="form-group"><label>City</label>
                        <input name="city" value="${escapeHtml(emp.city || '')}"></div>
                    <div class="form-group"><label>State</label>
                        <input name="state" maxlength="2" value="${escapeHtml(emp.state || '')}"></div>
                    <div class="form-group"><label>ZIP</label>
                        <input name="zip" value="${escapeHtml(emp.zip || '')}"></div>
                </div>

                <div class="form-group">
                    <label>Notes</label>
                    <textarea name="notes" rows="3">${escapeHtml(emp.notes || '')}</textarea>
                </div>

                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Employee</button>
                </div>
            </form>`);
    },

    // ---- Social Security number (#1654) ---------------------------------
    // The box shows •••-••-1234. It takes the full number (nine digits, with
    // or without dashes) or only the last four. An administrator with a full
    // number on file gets Show, which reads it from the server (recorded in
    // the audit log) and Hide, which puts the mask back. The page holds the
    // shown number only until Hide, Save, or the next employee form.
    _ssnMask(lastFour) { return lastFour ? `•••-••-${lastFour}` : ''; },

    _ssnFieldHtml(id, emp) {
        const mask = EmployeesPage._ssnMask(emp.ssn_last_four);
        const canShow = Boolean(id && emp.has_full_ssn && typeof App !== 'undefined' && App.isAdmin());
        const show = canShow
            ? `<button type="button" id="emp-ssn-show" class="btn btn-sm btn-secondary" data-admin aria-pressed="false" aria-controls="emp-ssn"
                    title="Show the full number (recorded in the audit log)" onclick="EmployeesPage.toggleSsn(${Number(id)})">Show</button>`
            : '';
        const note = emp.has_full_ssn ? 'Full number on file.' : (emp.ssn_last_four ? 'Last four on file.' : '');
        // entering or clearing the full number is an administrator's; a
        // Bookkeeper who can run payroll (#2010) enters the last four
        const adminOnly = typeof App !== 'undefined' && typeof App.isAdmin === 'function' && !App.isAdmin()
            ? ' An administrator enters the full number; you can enter the last four.' : '';
        return `<div class="form-group"><label for="emp-ssn">Social Security number</label>
                        <div style="display:flex;gap:6px;align-items:center;">
                        <input id="emp-ssn" name="ssn_entry" autocomplete="off" spellcheck="false" inputmode="numeric" maxlength="11"
                            title="The full Social Security number, like 123-45-6789, or only its last four" aria-describedby="emp-ssn-hint"
                            data-ssn-mask="${escapeHtml(mask)}" value="${escapeHtml(mask)}" onbeforeinput="EmployeesPage._ssnBeforeInput(this, event)">
                        ${show}</div>
                        <small id="emp-ssn-hint" style="color:var(--gray-400);">${escapeHtml(note ? note + ' ' : '')}Fund reports and year-end forms need all nine digits; everywhere else shows the last four.${adminOnly}</small></div>`;
    },

    // The password that opens this employee's emailed pay stub (#1950):
    // the company's rule, or a password of the employee's own. The
    // password box never shows what is on file (the server never sends
    // it); a blank box keeps it. An administrator's field.
    _stubPasswordFieldHtml(emp) {
        if (typeof App === 'undefined' || !App.isAdmin() || !App.featureOn('payroll')) return '';
        const own = emp.stub_password_mode === 'own';
        const onFile = Boolean(emp.has_stub_password);
        return `<div class="form-group"><label for="emp-stub-mode">Emailed pay stub password</label>
                        <select id="emp-stub-mode" name="stub_password_mode" aria-describedby="emp-stub-hint" onchange="EmployeesPage._stubModeChanged(this)">
                            <option value="default" ${own ? '' : 'selected'}>The company's rule: last name and last four</option>
                            <option value="own" ${own ? 'selected' : ''}>A password set here</option>
                        </select>
                        <input id="emp-stub-password" name="stub_password" type="password" autocomplete="new-password" spellcheck="false" maxlength="64"
                            aria-label="Pay stub password" aria-describedby="emp-stub-hint" style="margin-top:6px;" ${own ? '' : 'hidden'}
                            placeholder="${onFile ? 'On file. Type a new one to replace it' : '8 to 64 letters, digits and symbols'}">
                        <small id="emp-stub-hint" style="color:var(--gray-400);">Opens the pay stub PDF when pay stubs are emailed from a pay run. The rule is the first four letters of the last name, lower case, then the last four digits of the Social Security number. A password set here is stored encrypted, is never shown again, and is yours to give to the employee.</small></div>`;
    },

    _stubModeChanged(select) {
        const box = document.getElementById('emp-stub-password');
        if (!box) return;
        box.hidden = select.value !== 'own';
        if (box.hidden) box.value = '';
    },

    // What the form sends for the pay stub password: nothing unless the
    // rule changed or a password was typed.
    _stubPasswordFields(data, emp) {
        const mode = data.stub_password_mode;
        const typed = data.stub_password || '';
        delete data.stub_password_mode;
        delete data.stub_password;
        if (mode === undefined) return;
        if (mode !== (emp.stub_password_mode || 'default')) data.stub_password_mode = mode;
        if (mode === 'own' && typed) data.stub_password = typed;
    },

    // Typing in the box while it shows the mask starts the number afresh:
    // the dots are never part of what is typed, and a delete key empties
    // it. A click only places the caret (no box selects all its text on a
    // click). Anything else (undo, a box already changed) is left alone.
    _ssnBeforeInput(box, e) {
        const mask = box.dataset.ssnMask;
        if (!mask || box.value !== mask) return;
        const type = (e && e.inputType) || '';
        let text;
        if (type.startsWith('insert')) {
            text = e.data != null ? e.data : (e.dataTransfer ? e.dataTransfer.getData('text/plain') : '');
        } else if (type.startsWith('delete')) {
            text = '';
        } else {
            return;
        }
        e.preventDefault();
        const max = box.maxLength > 0 ? box.maxLength : 11;
        box.value = String(text || '').replace(/[\r\n]/g, '').slice(0, max);
        if (box.setSelectionRange) box.setSelectionRange(box.value.length, box.value.length);
    },

    // What the box adds to the saved body: nothing when it still shows what
    // it was given; a full number as `ssn`; four digits as `ssn_last_four`
    // (and the full number cleared, so the two never disagree); an emptied
    // box clears both. Anything else goes as `ssn` and the server says why
    // it is not a number.
    _ssnFields(typed, emp, revealed) {
        const t = String(typed ?? '').trim();
        const mask = EmployeesPage._ssnMask(emp.ssn_last_four);
        if (t === mask || (revealed && t === revealed)) return {};
        if (t === '') {
            if (emp.has_full_ssn) return { ssn: '', ssn_last_four: '' };
            return emp.ssn_last_four ? { ssn_last_four: '' } : {};
        }
        if (/^\d{4}$/.test(t)) return emp.has_full_ssn ? { ssn: '', ssn_last_four: t } : { ssn_last_four: t };
        return { ssn: t };
    },

    async toggleSsn(id) {
        const box = document.getElementById('emp-ssn');
        const btn = document.getElementById('emp-ssn-show');
        if (!box || !btn) return;
        if (btn.getAttribute('aria-pressed') === 'true') {
            if (box.value === EmployeesPage._ssnRevealed) box.value = box.dataset.ssnMask || '';
            EmployeesPage._ssnRevealed = '';
            btn.setAttribute('aria-pressed', 'false');
            btn.textContent = 'Show';
            return;
        }
        try {
            const r = await API.post(`/employees/${id}/ssn`, { purpose: 'view' });
            if (!r.ssn) { toast(r.note || 'Only the last four are on file.'); return; }
            EmployeesPage._ssnRevealed = r.ssn;
            box.value = r.ssn;
            btn.setAttribute('aria-pressed', 'true');
            btn.textContent = 'Hide';
        } catch (err) { toast(err.message, 'error'); }
    },

    async save(e, id) {
        e.preventDefault();
        const data = Object.fromEntries(new FormData(e.target).entries());
        const ssnTyped = data.ssn_entry;
        delete data.ssn_entry;
        Object.assign(data, EmployeesPage._ssnFields(ssnTyped, EmployeesPage._ssnEmp || {}, EmployeesPage._ssnRevealed));
        EmployeesPage._stubPasswordFields(data, EmployeesPage._ssnEmp || {});
        data.pay_rate = parseFloat(data.pay_rate) || 0;
        data.cost_rate = data.cost_rate === '' || data.cost_rate === undefined ? null : parseFloat(data.cost_rate);
        data.burden_pct = data.burden_pct === '' || data.burden_pct === undefined ? null : parseFloat(data.burden_pct);
        data.employee_group_id = data.employee_group_id ? parseInt(data.employee_group_id) : null;
        for (const k of ['union_local_id', 'union_classification_id']) {
            if (k in data) data[k] = data[k] ? parseInt(data[k], 10) : null;
        }
        if ('employee_number' in data) data.employee_number = data.employee_number.trim() || null;
        if ('union_member_number' in data) data.union_member_number = data.union_member_number.trim() || null;
        // the union options (#1654) are saved on their own, after the employee
        const unionExtras = typeof UnionPage !== 'undefined' ? UnionPage.takeEmployeeExtras(data) : null;
        data.state_allowances = parseInt(data.state_allowances) || 0;
        data.state_extra_withholding = parseFloat(data.state_extra_withholding) || 0;
        data.state_rate_override = data.state_rate_override === '' || data.state_rate_override === undefined ? null : parseFloat(data.state_rate_override);
        data.local_tax_rate = data.local_tax_rate === '' || data.local_tax_rate === undefined ? null : parseFloat(data.local_tax_rate);
        if (typeof LocalTaxPage !== 'undefined') LocalTaxPage.takeEmployeeFields(data);
        data.dependents_amount = parseFloat(data.dependents_amount) || 0;
        data.other_income_annual = parseFloat(data.other_income_annual) || 0;
        data.deductions_annual = parseFloat(data.deductions_annual) || 0;
        data.extra_withholding = parseFloat(data.extra_withholding) || 0;
        data.multiple_jobs = data.multiple_jobs === 'on';
        data.scorp_shareholder = data.scorp_shareholder === 'on';
        if (data.manager_id) { data.manager_id = parseInt(data.manager_id) || null; }
        else { delete data.manager_id; }
        if (!data.hire_date) delete data.hire_date;
        try {
            let saved;
            if (id) { saved = await API.put(`/employees/${id}`, data); toast('Employee updated'); }
            else { saved = await API.post('/employees', data); toast('Employee added'); }
            if (unionExtras && data.union_local_id) await UnionPage.saveEmployeeExtras((saved && saved.id) || id, unionExtras);
            EmployeesPage._ssnRevealed = '';
            closeModal();
            App.navigate('#/employees');
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    // The dialog's teaching lines, behind one tortoise beside its first
    // heading (#977): three sections each carried one, so the dialog would
    // show three. Portal URL's line joins the note when a link is shown.
    _detailHints(id) {
        return hintList('Employee', [
            {
                name: 'Portal URL', id: `emp-portal-url-hint-${id}`, hidden: true,
                text: "opens in the employee's browser — the address must be reachable from where they are (this machine only for a desktop install; the LAN or your public name for Server Edition)",
            },
            { name: 'E-Verify', id: `emp-everify-hint-${id}`, text: 'Record-keeping only — submit cases via the federal E-Verify portal.' },
            {
                name: 'Opening YTD', id: `emp-opening-hint-${id}`,
                text: `What the old payroll paid this year before the first SlowBooks Pro pay run, quarter by quarter,
                    through the day before it (a May switch fills Q1 and Q2 to date). Enter the old system's
                    taxable wages too: the Social Security, Medicare, FUTA and SUTA wage bases start from them.
                    No journal entry is made: the old system booked that payroll.`,
            },
        ]);
    },

    async viewDetails(id) {
        const emp = await API.get(`/employees/${id}`);
        const localTax = typeof LocalTaxPage !== 'undefined' ? await LocalTaxPage.employeeDetailsHtml(emp) : '';
        const fullName = `${escapeHtml(emp.first_name)} ${escapeHtml(emp.last_name)}`;

        const html = `
            <div style="max-width:700px;margin:0 auto">
                <div style="display:flex;gap:4px;align-items:center;"><h4 style="margin:0;">Overview</h4>${EmployeesPage._detailHints(id)}</div>
                <dl class="detail-list" style="display:grid;grid-template-columns:1fr 1fr;gap:4px 16px">
                    <dt>Name</dt><dd>${fullName}</dd>
                    ${emp.employee_number ? `<dt>Employee no.</dt><dd>${escapeHtml(emp.employee_number)}</dd>` : ''}
                    <dt>Email</dt><dd>${escapeHtml(emp.email || '—')}</dd>
                    <dt>SSN</dt><dd>${escapeHtml(EmployeesPage._ssnMask(emp.ssn_last_four) || '—')}${emp.has_full_ssn ? ' · full number on file' : ''}</dd>
                    <dt>Pay Type</dt><dd>${emp.pay_type}</dd>
                    <dt>Pay Rate</dt><dd>${formatCurrency(emp.pay_rate)}${emp.pay_type==='hourly'?'/hr':'/yr'}</dd>
                    <dt>${Terms.text('Job cost rate')}</dt><dd>${emp.cost_rate ? formatCurrency(emp.cost_rate) + '/hr' : 'pay rate'}${emp.burden_pct ? ` + ${emp.burden_pct}% burden` : ''}</dd>
                    <dt>Pay Frequency</dt><dd>${emp.pay_frequency || '—'}</dd>
                    <dt>Filing Status</dt><dd>${emp.filing_status}</dd>
                    <dt>Hire Date</dt><dd>${formatDate(emp.hire_date)}</dd>
                    <dt>Work State</dt><dd>${escapeHtml(emp.work_state || '—')}</dd>
                    <dt>Residence State</dt><dd>${escapeHtml(emp.residence_state || '—')}</dd>
                    <dt>State W-4</dt><dd>${emp.state_allowances || 0} allowance(s)${emp.state_extra_withholding ? ` + ${formatCurrency(emp.state_extra_withholding)}/period extra` : ''}${emp.state_rate_override ? ` · elected ${emp.state_rate_override}%` : ''}${emp.local_tax_rate && !localTax ? ` · local ${emp.local_tax_rate}%` : ''}</dd>
                    ${localTax}
                    <dt>Role</dt><dd>${emp.role || '—'}</dd>
                    <dt>Manager ID</dt><dd>${emp.manager_id ?? '—'}</dd>
                    <dt>WC Class Code</dt><dd>${escapeHtml(emp.wc_class_code || '—')}</dd>
                    ${emp.scorp_shareholder ? '<dt>S corporation</dt><dd>More than 2% shareholder</dd>' : ''}
                    <dt>Status</dt><dd>${emp.is_active ? 'Active' : 'Inactive'}</dd>
                    <dt style="grid-column:1/-1">Address</dt>
                    <dd style="grid-column:1/-1">${[emp.address1, emp.address2, emp.city, emp.state, emp.zip].filter(Boolean).map(escapeHtml).join(', ') || '—'}</dd>
                    <dt>Multiple Jobs (W-4)</dt><dd>${emp.multiple_jobs ? 'Yes' : 'No'}</dd>
                    <dt>Dependents Amount</dt><dd>${formatCurrency(emp.dependents_amount)}</dd>
                    <dt>Other Income Annual</dt><dd>${formatCurrency(emp.other_income_annual)}</dd>
                    <dt>Deductions Annual</dt><dd>${formatCurrency(emp.deductions_annual)}</dd>
                    <dt>Extra Withholding</dt><dd>${formatCurrency(emp.extra_withholding)}</dd>
                    <dt style="grid-column:1/-1">Notes</dt>
                    <dd style="grid-column:1/-1">${escapeHtml(emp.notes || '—')}</dd>
                </dl>

                <hr>
                <h4>Portal Access</h4>
                <div id="emp-portal-section-${id}" class="emp-section">
                    <p>Loading portal token…</p>
                </div>

                <hr>
                <h4>E-Verify</h4>
                <div id="emp-everify-section-${id}" class="emp-section">
                    <p>Loading E-Verify…</p>
                </div>

                <hr>
                <h4>YTD Totals</h4>
                <div id="emp-ytd-section-${id}" class="emp-section">
                    <p>Loading YTD totals…</p>
                </div>

                <hr>
                <h4>Opening YTD</h4>
                <div id="emp-opening-section-${id}" class="emp-section">
                    <p>Loading opening balance…</p>
                </div>

                <hr>
                <h4>Bank Accounts</h4>
                <div id="emp-bank-section-${id}" class="emp-section">
                    <p>Loading bank accounts…</p>
                </div>

                <hr>
                <h4>Documents</h4>
                <div id="emp-docs-section-${id}" class="emp-section">
                    <p>Loading documents…</p>
                </div>
            </div>`;

        openModal(`Employee: ${fullName}`, html);

        // Load all sections asynchronously after modal opens
        EmployeesPage._loadYTD(id);
        EmployeesPage._loadOpening(id);
        if (typeof App !== 'undefined' && typeof App.isAdmin === 'function' && !App.isAdmin()) {
            // A Bookkeeper who can run payroll (#2010) reads the record and
            // its pay. The parts that are a sign-in, an identity paper or a
            // bank account are an administrator's, and the server refuses
            // them: said once in each place, not asked for.
            for (const part of ['portal', 'everify', 'bank', 'docs']) {
                const el = document.getElementById(`emp-${part}-section-${id}`);
                if (el) el.innerHTML = `<p class="text-muted">${EmployeesPage.ADMIN_PART}</p>`;
            }
            return;
        }
        EmployeesPage._loadPortal(id);
        EmployeesPage._loadEverify(id);
        EmployeesPage._loadBankAccounts(id);
        EmployeesPage._loadDocuments(id);
    },

    ADMIN_PART: "This part of the record opens to an administrator's sign-in only.",

    async _loadEverify(id) {
        const el = document.getElementById(`emp-everify-section-${id}`);
        if (!el) return;
        try {
            const data = await API.get(`/employees/${id}/everify`);
            el.innerHTML = EmployeesPage._renderEverify(id, data);
        } catch (err) {
            el.innerHTML = `<p class="text-muted">E-Verify unavailable: ${escapeHtml(err.message)}</p>`;
        }
    },

    _renderEverify(id, data) {
        const STATUS_LABELS = {
            not_submitted: 'Not submitted',
            pending: 'Pending',
            photo_match_required: 'Photo match required',
            tnc: 'Tentative non-confirmation (TNC)',
            employment_authorized: 'Employment authorized',
            final_non_confirmation: 'Final non-confirmation',
            case_closed: 'Case closed',
        };
        const STATUS_COLORS = {
            employment_authorized: 'var(--text-success)',
            final_non_confirmation: 'var(--text-danger)',
            tnc: 'var(--text-danger)',
            photo_match_required: 'var(--text-warning)',
            pending: 'var(--qb-navy)',
        };
        const status = data.status || 'not_submitted';
        const color = STATUS_COLORS[status] || 'var(--text-muted)';
        return `
            <p style="margin:0 0 6px 0">
                <strong>Status:</strong> <span style="color:${color};font-weight:600">${escapeHtml(STATUS_LABELS[status] || status)}</span>
            </p>
            <p style="font-size:12px;color:var(--text-muted);margin:0 0 4px 0">
                Case #: ${escapeHtml(data.case_number || '—')}
                ${data.submitted_at ? `&nbsp;·&nbsp;Submitted ${escapeHtml(data.submitted_at.slice(0, 10))}` : ''}
                ${data.closed_at ? `&nbsp;·&nbsp;Closed ${escapeHtml(data.closed_at.slice(0, 10))}` : ''}
            </p>
            ${data.notes ? `<p style="font-size:12px;color:var(--text-muted);margin:0 0 6px 0;white-space:pre-wrap">${escapeHtml(data.notes)}</p>` : ''}
            <button class="btn btn-sm btn-secondary" onclick="EmployeesPage._showEverifyForm(${id})">Update E-Verify case</button>`;
    },

    async _showEverifyForm(id) {
        let data = {};
        try { data = await API.get(`/employees/${id}/everify`); }
        catch (_) { /* fall through with empty defaults */ }
        const status = data.status || 'not_submitted';
        const opts = [
            ['not_submitted', 'Not submitted'],
            ['pending', 'Pending'],
            ['photo_match_required', 'Photo match required'],
            ['tnc', 'Tentative non-confirmation (TNC)'],
            ['employment_authorized', 'Employment authorized'],
            ['final_non_confirmation', 'Final non-confirmation'],
            ['case_closed', 'Case closed'],
        ].map(([v, l]) => `<option value="${v}"${status === v ? ' selected' : ''}>${escapeHtml(l)}</option>`).join('');
        openModal('Update E-Verify Case', `
            <form onsubmit="EmployeesPage._saveEverify(event, ${id})">
                <div class="form-grid">
                    <div class="form-group"><label>Case number</label>
                        <input name="case_number" value="${escapeHtml(data.case_number || '')}" placeholder="e.g. 2026123456789"></div>
                    <div class="form-group"><label>Status</label>
                        <select name="status">${opts}</select></div>
                </div>
                <div class="form-group"><label>Notes</label>
                    <textarea name="notes" rows="3" placeholder="Internal note (e.g. photo match received, TNC contested)">${escapeHtml(data.notes || '')}</textarea></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save E-Verify Case</button>
                </div>
            </form>`);
    },

    async _saveEverify(e, id) {
        e.preventDefault();
        const f = e.target;
        const body = {
            case_number: f.case_number.value,
            status: f.status.value,
            notes: f.notes.value,
        };
        try {
            await API.put(`/employees/${id}/everify`, body);
            toast('E-Verify case updated');
            closeModal();
            EmployeesPage._loadEverify(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    async _loadPortal(id) {
        const el = document.getElementById(`emp-portal-section-${id}`);
        if (!el) return;
        try {
            const [token, access] = await Promise.all([
                API.get(`/employees/${id}/portal-token`),
                API.get(`/employees/${id}/portal-access?limit=10`).catch(() => []),
            ]);
            el.innerHTML = EmployeesPage._renderPortalSection(id, token, access);
            // the Portal URL line of the dialog's note, while a link is shown
            Hints.showEntry(`emp-portal-url-hint-${id}`, !!token.portal_url);
        } catch (err) {
            // A role the portal is not open to (403: an employee's login is
            // an administrator's) gets the sentence and no button it can't
            // use (2.31.2 gate, W-89); any other failure keeps the way to
            // make one, for the roles that may write.
            el.innerHTML = err.status === 403
                ? '<p class="text-muted">Only an administrator can see or make an employee\'s portal link.</p>'
                : `<p class="text-muted">Portal token unavailable: ${escapeHtml(err.message)}</p>
                <button class="btn btn-sm btn-secondary" data-write onclick="EmployeesPage._regeneratePortalToken(${id})">Generate Token</button>`;
        }
    },

    _renderPortalSection(id, token, access) {
        const url = token.portal_url || '';
        const expires = token.expires_at ? new Date(token.expires_at) : null;
        const lastUsed = token.last_used_at ? new Date(token.last_used_at) : null;
        const now = new Date();
        const daysUntilExpiry = expires ? Math.round((expires - now) / 86400000) : null;
        const daysSinceUsed = lastUsed ? Math.round((now - lastUsed) / 86400000) : null;
        const expiryClass = daysUntilExpiry !== null && daysUntilExpiry < 30
            ? 'style="color:var(--text-danger);font-weight:600"' : '';

        // A link whose saved copy this install can't open still works; it
        // just can't be shown or copied until the employee uses it again.
        if (!url) {
            // No link yet (a read never makes one, #659): Make Link does. The
            // server says so; a link that exists but can't be shown (an old
            // one with no expiry) must keep Rotate Token, which warns.
            const none = token.has_link === false;
            return `<p style="margin:0 0 6px 0">${escapeHtml(token.note || 'This link can’t be shown here.')}</p>
                <button class="btn btn-sm ${none ? 'btn-primary' : 'btn-secondary'}" data-write onclick="EmployeesPage._regeneratePortalToken(${id})">${none ? 'Make Link' : 'Rotate Token'}</button>`;
        }

        let html = `
            <p style="margin:0 0 4px 0">Portal URL: <a href="${escapeHtml(url)}" target="_blank" rel="noopener" aria-describedby="emp-portal-url-hint-${id}">${escapeHtml(url)}</a></p>
            <p style="font-size:12px;color:var(--text-muted);margin:0 0 4px 0">
                <span ${expiryClass}>Expires ${expires ? expires.toISOString().slice(0,10) : 'never'}${daysUntilExpiry !== null ? ` (${daysUntilExpiry} days)` : ''}</span>
                &nbsp;·&nbsp;
                Last used ${lastUsed ? `${daysSinceUsed} day${daysSinceUsed === 1 ? '' : 's'} ago (${lastUsed.toISOString().slice(0,10)})` : '<em>never</em>'}
            </p>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
                <button class="btn btn-sm btn-primary" data-portal-url="${escapeHtml(url)}" onclick="EmployeesPage._copyPortalLink(this.dataset.portalUrl)">Copy Link</button>
                <button class="btn btn-sm btn-secondary" data-portal-url="${escapeHtml(url)}" onclick="EmployeesPage._emailPortalLink(this.dataset.portalUrl)">Email to Employee…</button>
                <button class="btn btn-sm btn-secondary" onclick="EmployeesPage._regeneratePortalToken(${id})">Rotate Token</button>
            </div>`;

        if (Array.isArray(access) && access.length > 0) {
            html += `
                <details style="margin-top:10px">
                    <summary style="cursor:pointer;font-size:12px;color:var(--text-link)">Recent access (${access.length} most recent)</summary>
                    <table class="data-table" style="margin-top:6px;font-size:11px">
                        <thead><tr><th scope="col">When</th><th scope="col">IP</th><th scope="col">Path</th><th scope="col">OK?</th></tr></thead>
                        <tbody>
                        ${access.map(a => `
                            <tr style="${a.success ? '' : 'color:var(--text-danger)'}">
                                <td>${escapeHtml((a.created_at || '').replace('T',' ').slice(0,19))}</td>
                                <td>${escapeHtml(a.ip || '')}</td>
                                <td>${escapeHtml(a.path || '')}</td>
                                <td>${a.success ? '✓' : '✗'}</td>
                            </tr>`).join('')}
                        </tbody>
                    </table>
                </details>`;
        }
        return html;
    },

    _copyPortalLink(url) {
        if (!url) { toast('No portal URL yet — generate a token first.', 'error'); return; }
        return copyToClipboard(url, 'Portal link');
    },

    _emailPortalLink(url) {
        if (!url) { toast('No portal URL yet — generate a token first.', 'error'); return; }
        // Single-token URL — leaks via Referer if the employee clicks it on
        // a page with outbound links. The actual portal claim flow swaps the
        // token for an HttpOnly cookie on first hit, so the exposure window
        // is one request. Still worth the heads-up in the mailto body.
        const subject = encodeURIComponent('Your SlowBooks Pro employee portal link');
        const body = encodeURIComponent(
            'Hi,\n\nUse the link below to access your pay stubs, W-4, and ' +
            'time-off requests:\n\n' + url + '\n\nThe link is personal — please ' +
            'don\'t forward it. After your first visit it becomes cookieless ' +
            'and can\'t be reused from another device.\n\nThanks.'
        );
        window.location.href = `mailto:?subject=${subject}&body=${body}`;
    },

    async _regeneratePortalToken(id) {
        try {
            await API.post(`/employees/${id}/portal-token`, {});
            toast('Portal link ready');
            // Re-fetch + re-render to pick up the new expires_at and reset last_used
            EmployeesPage._loadPortal(id);
        } catch (err) {
            toast(err.message, 'error');
            const el = document.getElementById(`emp-portal-section-${id}`);
            if (el) {
                el.innerHTML = `
                    <p class="text-muted">Rotate failed: ${escapeHtml(err.message)}</p>
                    <button class="btn btn-sm btn-secondary" onclick="EmployeesPage._regeneratePortalToken(${id})">Try again</button>`;
            }
        }
    },

    async _loadYTD(id) {
        const el = document.getElementById(`emp-ytd-section-${id}`);
        if (!el) return;
        try {
            const [ytd, opening] = await Promise.all([
                API.get(`/employees/${id}/ytd`),
                API.get(`/employees/${id}/opening-ytd`).catch(() => null),
            ]);
            // The YTD counts the opening balance (#433); say how much of it
            // is the old system's
            const o = opening && opening.opening;
            const stateWh = o ? o.states.reduce((t, st) => t + (st.withholding || 0), 0) : 0;
            const openingRow = o ? `<tr style="color:var(--text-muted);font-size:12px">
                        <td class="amount" title="of which opening balance, as of ${escapeHtml(o.as_of)}">of which opening balance: ${formatCurrency(o.gross)}</td>
                        <td class="amount">${formatCurrency(o.federal_tax)}</td>
                        <td class="amount">${formatCurrency(stateWh)}</td>
                        <td class="amount">${formatCurrency(o.ss_tax)}</td>
                        <td class="amount">${formatCurrency(o.medicare_tax)}</td>
                        <td class="amount">${formatCurrency(o.net)}</td>
                    </tr>` : '';
            el.innerHTML = `
                <table>
                    <thead><tr><th scope="col">Gross</th><th scope="col" class="amount">Federal</th><th scope="col" class="amount">State</th><th scope="col" class="amount">SS</th><th scope="col" class="amount">Medicare</th><th scope="col" class="amount">Net</th></tr></thead>
                    <tbody><tr>
                        <td class="amount">${formatCurrency(ytd.gross)}</td>
                        <td class="amount">${formatCurrency(ytd.federal)}</td>
                        <td class="amount">${formatCurrency(ytd.state)}</td>
                        <td class="amount">${formatCurrency(ytd.ss)}</td>
                        <td class="amount">${formatCurrency(ytd.medicare)}</td>
                        <td class="amount">${formatCurrency(ytd.net)}</td>
                    </tr>${openingRow}</tbody>
                </table>`;
        } catch (err) {
            el.innerHTML = `<p class="text-muted">YTD data unavailable: ${escapeHtml(err.message)}</p>`;
        }
    },

    // ---- Opening YTD (#433) -------------------------------------------------
    // What the old payroll paid this year before the first SlowBooks run.
    // Counted by the YTD, the wage bases, the 941, 940 and W-2; never by
    // deposits, remittances or the journal. Locked once a run in the year is
    // processed: a change then is a correction, and asks for a reason.
    OPENING_FIELDS: [
        ['gross', 'Gross'], ['federal_tax', 'Federal withholding'],
        ['ss_wages', 'SS wages'], ['ss_tax', 'SS tax'], ['employer_ss_tax', 'Employer SS tax'],
        ['medicare_wages', 'Medicare wages'], ['medicare_tax', 'Medicare tax'],
        ['employer_medicare_tax', 'Employer Medicare tax'],
        ['futa_wages', 'FUTA wages'], ['futa_tax', 'FUTA tax'],
        ['pretax_deductions', 'Pre-tax deductions'], ['posttax_deductions', 'Post-tax deductions'],
        ['garnishments', 'Garnishments'], ['net', 'Net'],
    ],
    // Per state, per quarter: SUTA is a state's own wage base.
    OPENING_STATE_FIELDS: [
        ['wages', 'Wages'], ['withholding', 'Withholding'],
        ['suta_wages', 'SUTA wages'], ['suta_tax', 'SUTA tax'],
        ['other_employee', 'Other (employee)'], ['other_employer', 'Other (employer)'],
    ],

    async _loadOpening(id, year) {
        const el = document.getElementById(`emp-opening-section-${id}`);
        if (!el) return;
        year = parseInt(year) || new Date().getFullYear();
        try {
            const [data, codes] = await Promise.all([
                API.get(`/employees/${id}/opening-ytd?year=${year}`),
                API.get('/benefits/codes').catch(() => []),
            ]);
            EmployeesPage._openingCodes = codes || [];
            EmployeesPage._openingLocked = !!data.locked;
            el.innerHTML = EmployeesPage._renderOpening(id, year, data);
        } catch (err) {
            el.innerHTML = `<p class="text-muted">Opening balance unavailable: ${escapeHtml(err.message)}</p>`;
        }
    },

    _openingStateRow(st, n) {
        st = st || {};
        const q = n ? `Q${n} ` : '';
        // the inputs size to their cells (.opening-states): seven fixed
        // 90px ones made the quarter wider than the dialog (W-36)
        const num = (k, label) => `<input type="number" class="money" step="any" data-k="${k}" value="${st[k] ?? ''}" aria-label="${escapeHtml(q + (st.state ? st.state + ' ' : '') + label)}">`;
        return `<tr data-opening-state>
            <td><input data-k="state" maxlength="2" value="${escapeHtml(st.state || '')}" style="text-transform:uppercase" aria-label="${q}State"></td>
            ${EmployeesPage.OPENING_STATE_FIELDS.map(([k, label]) => `<td>${num(k, label)}</td>`).join('')}
            <td><button type="button" class="btn btn-sm btn-secondary" onclick="this.closest('tr').remove()">Remove</button></td>
        </tr>`;
    },

    _openingBenefitRow(b) {
        b = b || {};
        const opts = (EmployeesPage._openingCodes || []).map(c =>
            `<option value="${c.id}"${c.id === b.benefit_code_id ? ' selected' : ''}>${escapeHtml(c.code)} — ${escapeHtml(c.name)}</option>`).join('');
        const num = (k) => `<input type="number" class="money" step="any" data-k="${k}" value="${b[k] ?? ''}" style="width:90px">`;
        return `<tr data-opening-benefit>
            <td><select data-k="benefit_code_id" aria-label="Benefit code">${opts}</select></td>
            <td>${num('employee_amount')}</td><td>${num('employer_amount')}</td>
            <td><button type="button" class="btn btn-sm btn-secondary" onclick="this.closest('tr').remove()">Remove</button></td>
        </tr>`;
    },

    _addOpeningRow(id, kind, quarter) {
        const body = document.getElementById(kind === 'states'
            ? `emp-opening-states-${id}-q${quarter}` : `emp-opening-${kind}-${id}`);
        if (!body) return;
        if (kind === 'benefits' && !(EmployeesPage._openingCodes || []).length) {
            toast('No benefit codes yet: add them under Benefits first.', 'error');
            return;
        }
        body.insertAdjacentHTML('beforeend', kind === 'states'
            ? EmployeesPage._openingStateRow(null, quarter) : EmployeesPage._openingBenefitRow());
    },

    // One quarter of the old system's figures, the way QuickBooks takes
    // YTD adjustments: the 941 for the quarter carries only these.
    _openingQuarter(id, n, q) {
        q = q || {};
        const months = ['Jan–Mar', 'Apr–Jun', 'Jul–Sep', 'Oct–Dec'][n - 1];
        const hidden = `<span class="visually-hidden">Q${n} </span>`;
        const fields = EmployeesPage.OPENING_FIELDS.map(([k, label]) => `
            <div class="form-group"><label for="emp-opening-${id}-q${n}-${k}">${hidden}${escapeHtml(label)}</label>
                <input id="emp-opening-${id}-q${n}-${k}" type="number" class="money" step="any" data-k="${k}" value="${q[k] ?? ''}"></div>`).join('');
        const heads = EmployeesPage.OPENING_STATE_FIELDS.map(([, label]) => `<th scope="col">${escapeHtml(label)}</th>`).join('');
        return `<fieldset data-opening-quarter="${n}" style="margin:6px 0;border:1px solid var(--panel-border);border-radius:4px;padding:6px 10px">
            <legend style="font-size:12px;font-weight:600">Q${n} (${months})</legend>
            <div class="form-grid">${fields}</div>
            <div class="opening-states-wrap">
            <table class="data-table opening-states">
                <colgroup><col class="opening-states__state">${EmployeesPage.OPENING_STATE_FIELDS.map(() => '<col>').join('')}<col class="opening-states__remove"></colgroup>
                <thead><tr><th scope="col">State</th>${heads}<th scope="col"></th></tr></thead>
                <tbody id="emp-opening-states-${id}-q${n}">${(q.states || []).map(st => EmployeesPage._openingStateRow(st, n)).join('')}</tbody>
            </table>
            </div>
            <button type="button" class="btn btn-sm btn-secondary" onclick="EmployeesPage._addOpeningRow(${id}, 'states', ${n})">Add state<span class="visually-hidden"> to Q${n}</span></button>
        </fieldset>`;
    },

    _renderOpening(id, year, data) {
        const o = data.opening || {};
        const byQ = {};
        (o.quarters || []).forEach(q => { byQ[q.quarter] = q; });
        const quarters = [1, 2, 3, 4].map(n => EmployeesPage._openingQuarter(id, n, byQ[n])).join('');
        const lock = data.locked
            ? `<p id="emp-opening-lock-${id}" style="color:var(--text-warning);font-size:12px;margin:0 0 6px 0">Locked: a pay run dated ${escapeHtml(data.first_pay_date)} is processed; changes are corrections with a reason, and As of stays before that run.</p>`
            : '';
        return `
            <form onsubmit="EmployeesPage.saveOpening(event, ${id})" data-opening-form="${id}" data-amount-form>
                ${lock}
                <div class="form-grid">
                    <div class="form-group"><label>Year</label>
                        <input type="number" name="year" value="${year}" min="2000" max="2100"
                            onchange="EmployeesPage._loadOpening(${id}, this.value)"></div>
                    <div class="form-group"><label>As of *</label>
                        <input type="date" name="as_of" value="${escapeHtml(o.as_of || '')}" required></div>
                </div>
                <h5 style="margin:8px 0 4px">Quarters</h5>
                <div id="emp-opening-quarters-${id}">${quarters}</div>
                <h5 style="margin:8px 0 4px">Benefits (for the year)</h5>
                <table class="data-table" style="font-size:12px">
                    <thead><tr><th scope="col">Code</th><th scope="col">Employee</th><th scope="col">Employer</th><th scope="col"></th></tr></thead>
                    <tbody id="emp-opening-benefits-${id}">${(o.benefits || []).map(b => EmployeesPage._openingBenefitRow(b)).join('')}</tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" onclick="EmployeesPage._addOpeningRow(${id}, 'benefits')">Add benefit</button>
                <div class="form-group" id="emp-opening-reason-wrap-${id}" hidden style="margin-top:8px">
                    <label for="emp-opening-reason-${id}">Reason for the correction *</label>
                    <input id="emp-opening-reason-${id}" name="reason" maxlength="300"
                        placeholder="e.g. QuickBooks' June figures were re-run after the switch">
                </div>
                <div id="emp-opening-error-${id}" role="alert" style="color:var(--danger);font-size:12px;margin-top:6px"></div>
                <div class="form-actions">
                    ${data.opening && (typeof App === 'undefined' || typeof App.isAdmin !== 'function' || App.isAdmin()) ? `<button type="button" data-destructive class="btn btn-danger" onclick="EmployeesPage.deleteOpening(${id}, ${year})">Delete</button>` : ''}
                    <button type="submit" class="btn btn-primary">Save Opening Balance</button>
                </div>
            </form>`;
    },

    // A locked balance needs a reason: the first Save shows the reason
    // field instead of asking with window.prompt, the next one sends it.
    _openingReason(id) {
        if (!EmployeesPage._openingLocked) return { ok: true, reason: null };
        const wrap = document.getElementById(`emp-opening-reason-wrap-${id}`);
        const input = document.getElementById(`emp-opening-reason-${id}`);
        const reason = input ? input.value.trim() : '';
        if (!reason) {
            if (wrap) wrap.hidden = false;
            if (input) input.focus();
            const err = document.getElementById(`emp-opening-error-${id}`);
            if (err) err.textContent = 'This balance is locked by a processed pay run: give a reason for the correction, then try again.';
            return { ok: false };
        }
        return { ok: true, reason };
    },

    async saveOpening(e, id) {
        e.preventDefault();
        const f = e.target;
        // a figure finer than a cent, or a minus, at its box (#1442)
        if (AmountProblem.rows(f, f.querySelectorAll('input.money[data-k]'))) return;
        const r = EmployeesPage._openingReason(id);
        if (!r.ok) return;
        const body = { year: parseInt(f.year.value), as_of: f.as_of.value, quarters: [], benefits: [] };
        // a quarter with nothing typed in it is not sent (a May switch
        // leaves Q3 and Q4 blank)
        f.querySelectorAll('[data-opening-quarter]').forEach(box => {
            const q = { quarter: parseInt(box.dataset.openingQuarter), states: [] };
            let typed = false;
            box.querySelectorAll('.form-grid [data-k]').forEach(inp => {
                if (inp.value !== '') typed = true;
                q[inp.dataset.k] = parseFloat(inp.value) || 0;
            });
            box.querySelectorAll('[data-opening-state]').forEach(tr => {
                const row = {};
                tr.querySelectorAll('[data-k]').forEach(inp => {
                    row[inp.dataset.k] = inp.dataset.k === 'state' ? inp.value.trim().toUpperCase() : (parseFloat(inp.value) || 0);
                });
                if (row.state) q.states.push(row);
            });
            if (typed || q.states.length) body.quarters.push(q);
        });
        f.querySelectorAll('[data-opening-benefit]').forEach(tr => {
            const row = {};
            tr.querySelectorAll('[data-k]').forEach(inp => {
                row[inp.dataset.k] = inp.dataset.k === 'benefit_code_id' ? parseInt(inp.value) : (parseFloat(inp.value) || 0);
            });
            if (row.benefit_code_id) body.benefits.push(row);
        });
        if (r.reason) body.reason = r.reason;
        try {
            const saved = await API.put(`/employees/${id}/opening-ytd`, body);
            // a year SlowBooks has no Social Security wage base for is
            // saved, and said (checked against the nearest year's)
            const warn = (saved && saved.warnings) || [];
            toast(warn.length ? `Opening balance saved. ${warn.join(' ')}` : 'Opening balance saved', warn.length ? 'warning' : undefined);
            EmployeesPage._loadOpening(id, body.year);
            EmployeesPage._loadYTD(id);
        } catch (err) {
            // a refused figure is said by the shared AmountProblem (#1442),
            // at its box or on the form's own line; anything else here
            const shown = AmountProblem.show(f, err);
            const el = document.getElementById(`emp-opening-error-${id}`);
            if (el) el.textContent = shown ? '' : err.message;
            toast(err.message, 'error');
        }
    },

    async deleteOpening(id, year) {
        const r = EmployeesPage._openingReason(id);
        if (!r.ok) return;
        if (!(await askConfirm(`Delete the ${year} opening balance?`, { danger: true }))) return;
        const q = new URLSearchParams({ year: String(year) });
        if (r.reason) q.append('reason', r.reason);
        try {
            await API.del(`/employees/${id}/opening-ytd?${q.toString()}`);
            toast('Opening balance deleted');
            EmployeesPage._loadOpening(id, year);
            EmployeesPage._loadYTD(id);
        } catch (err) {
            const el = document.getElementById(`emp-opening-error-${id}`);
            if (el) el.textContent = err.message;
            toast(err.message, 'error');
        }
    },

    _formatDepositSplit(acct) {
        const dt = acct.deposit_type || 'full';
        const dv = Number(acct.deposit_value || 0);
        const ord = acct.priority ? ` <span class="text-muted">(#${acct.priority})</span>` : '';
        if (dt === 'full') return 'Entire check (100%)';
        if (dt === 'remainder') return 'Balance remaining';
        if (dt === 'fixed') {
            return dv > 0
                ? `Fixed: ${formatCurrency(dv)} / check${ord}`
                : '<span class="badge badge-denied">Fixed &mdash; needs amount</span>';
        }
        if (dt === 'percent') {
            return dv > 0
                ? `${dv.toFixed(2)}% of check${ord}`
                : '<span class="badge badge-denied">Percent &mdash; needs %</span>';
        }
        return escapeHtml(dt);
    },

    _syncBankSplitFields(prefix, id) {
        const sel = document.getElementById(`${prefix}-deposit-${id}`);
        const valWrap = document.getElementById(`${prefix}-value-wrap-${id}`);
        const prioWrap = document.getElementById(`${prefix}-prio-wrap-${id}`);
        const lbl = document.getElementById(`${prefix}-value-label-${id}`);
        const inp = document.getElementById(`${prefix}-value-${id}`);
        if (!sel || !valWrap || !lbl || !inp) return;
        const dt = sel.value;
        const show = dt === 'fixed' || dt === 'percent';
        valWrap.style.display = show ? '' : 'none';
        if (prioWrap) prioWrap.style.display = show ? '' : 'none';
        // the edit form's fields are named apart from the add form's below
        // it, which is in the same window (the field-name sweep)
        const whose = prefix === 'ebank' ? "This Account's " : '';
        if (dt === 'percent') {
            lbl.textContent = whose + 'Percentage of Net Pay (%)';
            inp.placeholder = 'e.g. 10';
        } else {
            lbl.textContent = whose + 'Fixed Amount per Check ($)';
            inp.placeholder = 'e.g. 150.00';
        }
    },

    async _loadBankAccounts(id) {
        const el = document.getElementById(`emp-bank-section-${id}`);
        if (!el) return;
        try {
            const accounts = await API.get(`/employees/${id}/bank-accounts`);
            EmployeesPage._bankAccountsCache = EmployeesPage._bankAccountsCache || {};
            EmployeesPage._bankAccountsCache[id] = accounts;
            let html = '';
            if (accounts.length === 0) {
                html = '<p class="text-muted">No bank accounts on file.</p>';
            } else {
                html = `<table>
                    <thead><tr><th scope="col">Nickname</th><th scope="col">Kind</th><th scope="col">Account</th><th scope="col">Deposit Split</th><th scope="col">Status</th><th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody>`;
                for (const acct of accounts) {
                    const last4 = acct.account_last_four || acct.last_four || '????';
                    html += `<tr>
                        <td>${escapeHtml(acct.nickname || '—')}</td>
                        <td style="text-transform:capitalize">${escapeHtml(acct.kind || acct.account_kind || '')}</td>
                        <td>••••${escapeHtml(last4)}</td>
                        <td>${EmployeesPage._formatDepositSplit(acct)}</td>
                        <td>${acct.is_active === false ? '<span class="badge badge-draft">Inactive</span>' : '<span class="badge badge-paid">Active</span>'}</td>
                        <td class="actions">
                            <button data-write class="btn btn-sm btn-secondary" onclick="EmployeesPage._showEditBankForm(${id}, ${acct.id})">Edit</button>
                            <button data-destructive data-write class="btn btn-sm btn-danger" onclick="EmployeesPage._deleteBankAccount(${id}, ${acct.id})">Delete</button>
                        </td>
                    </tr>`;
                }
                html += '</tbody></table>';
            }
            html += `
                <div id="emp-bank-edit-${id}" style="display:none;margin-top:12px;padding:12px;border:1px solid var(--border);border-radius:6px;">
                    <input type="hidden" id="ebank-id-${id}">
                    <div class="form-grid">
                        <div class="form-group"><label>This Account's Nickname</label>
                            <input id="ebank-nickname-${id}"></div>
                        <div class="form-group"><label>This Account's Deposit Type</label>
                            <select id="ebank-deposit-${id}" onchange="EmployeesPage._syncBankSplitFields('ebank', ${id})">
                                <option value="full">Entire Check (100%)</option>
                                <option value="fixed">Fixed Dollar Amount ($)</option>
                                <option value="percent">Percentage of Check (%)</option>
                                <option value="remainder">Balance Remaining</option>
                            </select></div>
                        <div class="form-group" id="ebank-value-wrap-${id}" style="display:none"><label id="ebank-value-label-${id}">This Account's Fixed Amount per Check ($)</label>
                            <input id="ebank-value-${id}" type="number" step="any" placeholder="e.g. 150.00"></div>
                        <div class="form-group" id="ebank-prio-wrap-${id}" style="display:none"><label>Split Order</label>
                            <input id="ebank-prio-${id}" type="number" step="1" min="1" placeholder="1, 2, 3…"></div>
                        <div class="form-group"><label><input id="ebank-active-${id}" type="checkbox" checked> Active</label></div>
                    </div>
                    <div class="form-actions">
                        <button class="btn btn-secondary btn-sm" onclick="document.getElementById('emp-bank-edit-${id}').style.display='none'">Cancel</button>
                        <button class="btn btn-primary btn-sm" onclick="EmployeesPage._updateBankAccount(${id})">Save Split</button>
                    </div>
                </div>
                <button class="btn btn-sm btn-secondary" style="margin-top:8px" onclick="EmployeesPage._showAddBankForm(${id})">+ Add Bank Account</button>
                <div id="emp-bank-form-${id}" style="display:none;margin-top:12px">
                    <div class="form-grid">
                        <div class="form-group"><label>Nickname</label>
                            <input id="bank-nickname-${id}" placeholder="e.g. Main Checking"></div>
                        <div class="form-group"><label>Account Kind</label>
                            <select id="bank-kind-${id}">
                                <option value="checking">Checking</option>
                                <option value="savings">Savings</option>
                            </select></div>
                        <div class="form-group"><label>Routing Number (9 digits)</label>
                            <input id="bank-routing-${id}" maxlength="9" pattern="[0-9]{9}"></div>
                        <div class="form-group"><label>Account Number</label>
                            <input id="bank-account-${id}"></div>
                        <div class="form-group"><label>Deposit Type</label>
                            <select id="bank-deposit-${id}" onchange="EmployeesPage._syncBankSplitFields('bank', ${id})">
                                <option value="full">Entire Check (100%)</option>
                                <option value="fixed">Fixed Dollar Amount ($)</option>
                                <option value="percent">Percentage of Check (%)</option>
                                <option value="remainder">Balance Remaining</option>
                            </select></div>
                        <div class="form-group" id="bank-value-wrap-${id}" style="display:none"><label id="bank-value-label-${id}">Fixed Amount per Check ($)</label>
                            <input id="bank-value-${id}" type="number" step="any" placeholder="e.g. 150.00"></div>
                        <div class="form-group" id="bank-prio-wrap-${id}" style="display:none"><label>Split Order (optional)</label>
                            <input id="bank-prio-${id}" type="number" step="1" min="1" placeholder="Auto (1, 2, 3…)"></div>
                    </div>
                    <div class="form-actions">
                        <button class="btn btn-secondary btn-sm" onclick="document.getElementById('emp-bank-form-${id}').style.display='none'">Cancel</button>
                        <button class="btn btn-primary btn-sm" onclick="EmployeesPage._saveBankAccount(${id})">Save Account</button>
                    </div>
                </div>`;
            el.innerHTML = html;
        } catch (err) {
            el.innerHTML = `<p class="text-muted">Bank account data unavailable: ${escapeHtml(err.message)}</p>`;
        }
    },

    _showAddBankForm(id) {
        const formEl = document.getElementById(`emp-bank-form-${id}`);
        if (formEl) {
            formEl.style.display = 'block';
            EmployeesPage._syncBankSplitFields('bank', id);
        }
    },

    _showEditBankForm(empId, acctId) {
        const list = (EmployeesPage._bankAccountsCache && EmployeesPage._bankAccountsCache[empId]) || [];
        const acct = list.find(a => a.id === acctId);
        if (!acct) return;
        document.getElementById(`ebank-id-${empId}`).value = acct.id;
        document.getElementById(`ebank-nickname-${empId}`).value = acct.nickname || '';
        document.getElementById(`ebank-deposit-${empId}`).value = acct.deposit_type || 'full';
        document.getElementById(`ebank-value-${empId}`).value = Number(acct.deposit_value || 0) > 0 ? Number(acct.deposit_value).toFixed(2) : '';
        document.getElementById(`ebank-prio-${empId}`).value = acct.priority || '';
        document.getElementById(`ebank-active-${empId}`).checked = acct.is_active !== false;
        document.getElementById(`emp-bank-edit-${empId}`).style.display = 'block';
        EmployeesPage._syncBankSplitFields('ebank', empId);
    },

    async _updateBankAccount(empId) {
        const acctId = parseInt(document.getElementById(`ebank-id-${empId}`).value, 10);
        const nickname = document.getElementById(`ebank-nickname-${empId}`).value;
        const deposit_type = document.getElementById(`ebank-deposit-${empId}`).value;
        const rawVal = parseFloat(document.getElementById(`ebank-value-${empId}`).value);
        const rawPrio = parseInt(document.getElementById(`ebank-prio-${empId}`).value, 10);
        const is_active = document.getElementById(`ebank-active-${empId}`).checked;
        if (deposit_type === 'fixed' && !(rawVal > 0)) { toast('Enter a fixed dollar amount greater than $0.00', 'error'); return; }
        if (deposit_type === 'percent' && (!(rawVal > 0) || rawVal > 100)) { toast('Enter a percentage between 0.01% and 100%', 'error'); return; }
        const payload = {
            nickname,
            deposit_type,
            deposit_value: (deposit_type === 'fixed' || deposit_type === 'percent') ? rawVal : 0,
            is_active,
        };
        if (Number.isFinite(rawPrio) && rawPrio > 0) payload.priority = rawPrio;
        try {
            await API.put(`/employees/${empId}/bank-accounts/${acctId}`, payload);
            toast('Direct-deposit split updated');
            EmployeesPage._loadBankAccounts(empId);
        } catch (err) {
            toast(err.message, 'error');
        }
    },

    async _saveBankAccount(id) {
        const nickname = document.getElementById(`bank-nickname-${id}`).value;
        const account_kind = document.getElementById(`bank-kind-${id}`).value;
        const routing_number = document.getElementById(`bank-routing-${id}`).value;
        const account_number = document.getElementById(`bank-account-${id}`).value;
        const deposit_type = document.getElementById(`bank-deposit-${id}`).value;
        const rawVal = parseFloat(document.getElementById(`bank-value-${id}`).value);
        const rawPrio = parseInt(document.getElementById(`bank-prio-${id}`).value, 10);
        if (!routing_number || routing_number.length !== 9) { toast('Routing number must be 9 digits', 'error'); return; }
        if (!account_number) { toast('Account number is required', 'error'); return; }
        if (deposit_type === 'fixed' && !(rawVal > 0)) { toast('Enter a fixed dollar amount greater than $0.00', 'error'); return; }
        if (deposit_type === 'percent' && (!(rawVal > 0) || rawVal > 100)) { toast('Enter a percentage between 0.01% and 100%', 'error'); return; }
        const payload = {
            nickname,
            account_kind,
            routing_number,
            account_number,
            deposit_type,
            deposit_value: (deposit_type === 'fixed' || deposit_type === 'percent') ? rawVal : 0,
        };
        if (Number.isFinite(rawPrio) && rawPrio > 0) payload.priority = rawPrio;
        try {
            await API.post(`/employees/${id}/bank-accounts`, payload);
            toast('Bank account added');
            EmployeesPage._loadBankAccounts(id);
        } catch (err) {
            toast(err.message, 'error');
        }
    },

    async _deleteBankAccount(empId, acctId) {
        if (!(await askConfirm('Delete this bank account?', { danger: true }))) return;
        try {
            await API.del(`/employees/${empId}/bank-accounts/${acctId}`);
            toast('Bank account deleted');
            EmployeesPage._loadBankAccounts(empId);
        } catch (err) {
            toast(err.message, 'error');
        }
    },

    async _loadDocuments(id) {
        const el = document.getElementById(`emp-docs-section-${id}`);
        if (!el) return;
        try {
            const docs = await API.get(`/employees/${id}/documents`);
            let html = '';
            if (docs.length === 0) {
                html = '<p class="text-muted">No documents on file.</p>';
            } else {
                html = `<table>
                    <thead><tr><th scope="col">Filename</th><th scope="col">Category</th><th scope="col">Size</th><th scope="col">Uploaded</th><th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody>`;
                for (const doc of docs) {
                    // file_size is what the API sends; `size` never came, so
                    // every document read "—"
                    const bytes = doc.file_size ?? doc.size;
                    html += `<tr>
                        <td>${escapeHtml(doc.filename || doc.file_name || '')}${storedFileNote(doc, 'upload')}</td>
                        <td>${escapeHtml(doc.category || doc.doc_category || '')}</td>
                        <td>${bytes ? formatFileSize(bytes) : '—'}</td>
                        <td>${formatDate(doc.uploaded_at || doc.uploaded || doc.created_at)}</td>
                        <td class="actions">
                            ${doc.missing ? rowAction('Download', '', { off: 'This file is missing: delete this entry and upload the file again', read: true }) : `<a class="btn btn-sm btn-secondary" href="/api/employees/${id}/documents/${doc.id}" target="_blank">Download</a>`}
                            <button data-destructive class="btn btn-sm btn-danger" onclick="EmployeesPage._deleteDocument(${id}, ${doc.id})">Delete</button>
                        </td>
                    </tr>`;
                }
                html += '</tbody></table>';
            }
            html += `
                <div id="emp-doc-dropzone-${id}"
                     style="margin-top:12px;border:2px dashed #c0c8d0;border-radius:6px;padding:18px;text-align:center;color:#666;font-size:13px;background:#fafbfc;cursor:pointer"
                     onclick="document.getElementById('doc-file-${id}').click()">
                    Drag a file here, or click to browse
                </div>
                <button class="btn btn-sm btn-secondary" style="margin-top:8px" onclick="EmployeesPage._showUploadForm(${id})">+ Upload Document (with category)</button>
                <div id="emp-doc-form-${id}" style="display:none;margin-top:12px">
                    <div class="form-grid">
                        <div class="form-group"><label>Category</label>
                            <input id="doc-category-${id}" placeholder="e.g. I-9, W-4, Offer Letter"></div>
                        <div class="form-group"><label>File</label>
                            <input id="doc-file-${id}" type="file"></div>
                    </div>
                    <div class="form-actions">
                        <button class="btn btn-secondary btn-sm" onclick="document.getElementById('emp-doc-form-${id}').style.display='none'">Cancel</button>
                        <button class="btn btn-primary btn-sm" onclick="EmployeesPage._uploadDocument(${id})">Upload</button>
                    </div>
                </div>`;
            el.innerHTML = html;
            EmployeesPage._wireDropzone(id);
        } catch (err) {
            el.innerHTML = `<p class="text-muted">Documents unavailable: ${escapeHtml(err.message)}</p>`;
        }
    },

    _showUploadForm(id) {
        const formEl = document.getElementById(`emp-doc-form-${id}`);
        if (formEl) formEl.style.display = 'block';
    },

    _wireDropzone(id) {
        const dz = document.getElementById(`emp-doc-dropzone-${id}`);
        const hidden = document.getElementById(`doc-file-${id}`);
        if (!dz || !hidden) return;

        const highlight = (on) => {
            dz.style.background = on ? '#eef4fb' : '#fafbfc';
            dz.style.borderColor = on ? '#336699' : '#c0c8d0';
        };

        // The hidden file input still drives the manual upload path, so a
        // click-to-browse falls back to the same uploader as the form.
        hidden.addEventListener('change', () => {
            if (hidden.files && hidden.files.length) {
                EmployeesPage._uploadDroppedFile(id, hidden.files[0]);
                hidden.value = '';
            }
        });

        ['dragenter', 'dragover'].forEach(evt =>
            dz.addEventListener(evt, e => { e.preventDefault(); highlight(true); })
        );
        ['dragleave', 'drop'].forEach(evt =>
            dz.addEventListener(evt, e => { e.preventDefault(); highlight(false); })
        );
        dz.addEventListener('drop', e => {
            const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
            if (file) EmployeesPage._uploadDroppedFile(id, file);
        });
    },

    async _uploadDroppedFile(empId, file) {
        const formData = new FormData();
        formData.append('file', file);
        formData.append('doc_category', 'general');
        try {
            const res = await API.fetch(`/api/employees/${empId}/documents`, {
                method: 'POST',
                body: formData,
                credentials: 'same-origin',
            });
            if (!res.ok) throw new Error(await API.responseError(res, 'Upload failed'));
            toast(`Uploaded ${file.name}`);
            EmployeesPage._loadDocuments(empId);
        } catch (err) {
            toast(err.message || 'Upload failed', 'error');
        }
    },

    async _uploadDocument(id) {
        const fileInput = document.getElementById(`doc-file-${id}`);
        const categoryInput = document.getElementById(`doc-category-${id}`);
        if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
            toast('Please select a file', 'error');
            return;
        }
        const formData = new FormData();
        formData.append('file', fileInput.files[0]);
        formData.append('doc_category', categoryInput ? categoryInput.value : '');
        try {
            const res = await API.fetch(`/api/employees/${id}/documents`, {
                method: 'POST',
                credentials: 'same-origin',
                body: formData
            });
            if (!res.ok) throw new Error(await API.responseError(res, 'Upload failed'));
            toast('Document uploaded');
            EmployeesPage._loadDocuments(id);
        } catch (err) {
            toast(err.message, 'error');
        }
    },

    async _deleteDocument(empId, docId) {
        if (!(await askConfirm('Delete this document?', { danger: true }))) return;
        try {
            await API.del(`/employees/${empId}/documents/${docId}`);
            toast('Document deleted');
            EmployeesPage._loadDocuments(empId);
        } catch (err) {
            toast(err.message, 'error');
        }
    },
};
