/**
 * Job Cost Entries — costs that are not a vendor bill: internal labor at
 * a loaded rate, owned-equipment hours, mileage, small tools, burden,
 * overhead allocations, corrections. Each line debits a job cost account
 * (tagged to the job, code and type) and credits an offset account
 * (payroll clearing, applied equipment, applied overhead…) that Settings
 * → Cost Types provides by default. Allocations spread one amount across
 * many jobs in a single entry.
 */
const JobCostsPage = {
    _jobs: [],
    _codes: [],
    _types: [],
    _accounts: [],
    _employees: [],
    _equipment: [],
    _lineCount: 0,

    // An allocation's Job cell in the list: how many jobs it went to ("1
    // jobs" until round 15).
    allocationJobs(count) {
        return Terms.text(`${count} ${count === 1 ? 'job' : 'jobs'} (allocation)`);
    },

    async render() {
        const entries = await API.get('/job-costs');
        return `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>${T('Job Cost Entries')}</h2>${hint(Terms.text("Labor, equipment hours, mileage, burden, overhead — any job cost that isn't a bill. Offsets come from Settings → Cost Types."), T('Job Cost Entries'))}</div>
                <div>
                    <button class="btn btn-secondary" onclick="JobCostsPage.showAllocate()">Allocate a Cost</button>
                    <button class="btn btn-primary" onclick="JobCostsPage.showForm()">+ ${T('Job')} Cost Entry</button>
                </div>
            </div>
            ${entries.length === 0 ? `<div class="empty-state"><p>${Terms.text('No job cost entries yet.')}</p></div>` : `
            ${listViewHtml({
                id: 'jc-list',
                columns: [
                    { label: '#', key: 'number' },
                    { label: 'Date', key: 'date' },
                    { label: T('Job'), key: 'job_name' },
                    { label: 'Source', key: 'source' },
                    { label: 'Memo', key: 'memo' },
                    { label: 'Total', cls: 'amount', key: 'total' },
                    { label: 'Status', key: 'status' }],
                sort: { id: 'jc-list' },
                items: entries,
                row: jc => `<tr class="clickable${jc.status === 'void' ? ' row--dim' : ''}" data-id="${Number(jc.id)}" onclick="JobCostsPage.view(${jc.id})">
            <td>${escapeHtml(jc.number)}</td>
            <td>${escapeHtml(jc.date)}</td>
            <td>${escapeHtml(jc.job_name || (jc.source === 'allocation' ? JobCostsPage.allocationJobs(jc.lines.length) : ''))}</td>
            <td>${escapeHtml({ manual: 'Entry', time_entry: 'Time', allocation: 'Allocation' }[jc.source] || jc.source)}</td>
            <td>${escapeHtml(jc.memo || '')}</td>
            <td class="amount">${formatCurrency(jc.total)}</td>
            <td>${jc.status === 'void' ? '<span style="color:var(--text-danger)">void</span>' : 'posted'}</td>
        </tr>`,
            })}`}`;
    },

    async _loadRefs() {
        const [jobs, codes, types, accounts, employees, equipment] = await Promise.all([
            API.get('/jobs'), API.get('/cost-codes'), API.get('/cost-types'), API.get('/accounts'),
            API.get('/employees?active_only=true').catch(() => []), API.get('/equipment').catch(() => []),
        ]);
        Object.assign(JobCostsPage, { _jobs: jobs, _codes: codes, _types: types, _accounts: accounts, _employees: employees, _equipment: equipment });
    },

    _opt(list, valueKey, labelFn, selected, blank = '--') {
        return `<option value="">${blank}</option>` + list.map(x => `<option value="${escapeHtml(x[valueKey])}" ${String(selected ?? '') === String(x[valueKey]) ? 'selected' : ''}>${escapeHtml(labelFn(x))}</option>`).join('');
    },

    // ---- Accruals (#897) ------------------------------------------------------
    // A cost booked before the vendor's bill arrives credits 2010 Accrued Job
    // Costs (never Accounts Payable, which the server refuses) and reverses
    // itself on its Reverses on date: the first day of the next month unless
    // the person picks another or clears it.
    // 2010 is the accrual account only when the server takes it as one: the
    // accounts API flags it is_control under the name the software makes it
    // under (Accrued Job Costs on any company, Accrued Grant Costs on a
    // nonprofit). A 2010 of the chart's own under any other name posts as a
    // plain credit with no reversal, so the form promises none for it.
    _accruedAccount() {
        const acct = JobCostsPage._account2010();
        return acct && acct.is_control ? acct : null;
    },

    // Any 2010 liability in the chart, whatever its name: while there is
    // one, the form does not offer to make 2010.
    _account2010() {
        return (JobCostsPage._accounts || []).find(a => String(a.account_number) === '2010'
            && String(a.account_type || '').toLowerCase() === 'liability') || null;
    },

    // How the page names 2010 in its sentences: the accrual account as the
    // chart names it now, on any company type (#1454: a renamed one read its
    // default name; the server keeps it the accrual account, is_control,
    // under any name, #1369), and with none yet the name its first accrual
    // makes, "2010 Accrued Grant Costs" on a nonprofit and "2010 Accrued Job
    // Costs" on every other company. An older chart's own 2010 liability
    // that the server does not take as the accrual account is never named
    // here, so the page never tells the person to pick it.
    _accruedWords() {
        const acct = JobCostsPage._accruedAccount();
        const name = String((acct && acct.name) || '').trim();
        return name ? accountWords(acct, null, ' ') : Terms.text('2010 Accrued Job Costs');
    },

    // The offset choices: the chart, and 2010 when the chart has none yet
    // (the server makes it on the first accrual).
    offsetOptions() {
        const opts = JobCostsPage._opt(JobCostsPage._accounts, 'id', a => accountWords(a, null, ' '), null, 'default');
        return JobCostsPage._account2010() ? opts
            : opts + `<option value="accrue">${escapeHtml(Terms.text('2010 Accrued Job Costs'))} (bill not in yet)</option>`;
    },

    isAccrualOffset(value) {
        if (!value) return false;
        if (value === 'accrue') return true;
        const acct = JobCostsPage._accruedAccount();
        return !!acct && String(acct.id) === String(value);
    },

    firstOfNextMonth(iso) {
        const m = /^(\d{4})-(\d{2})-\d{2}$/.exec(iso || '');
        if (!m) return '';
        let y = parseInt(m[1], 10), mo = parseInt(m[2], 10) + 1;
        if (mo > 12) { mo = 1; y += 1; }
        return `${y}-${String(mo).padStart(2, '0')}-01`;
    },

    // Show the Reverses on date while a line's offset is 2010, hidden
    // otherwise; its default follows the entry's date until it is edited.
    accrualChanged() {
        const wrap = $('#jc-reverses-wrap');
        if (!wrap) return;
        const accrues = $$('#jc-lines .jc-credit').some(sel => JobCostsPage.isAccrualOffset(sel.value));
        wrap.hidden = !accrues;
        const input = wrap.querySelector('input[name="reverses_on"]');
        if (accrues && input && !input.dataset.touched) {
            const date = wrap.closest('form')?.querySelector('input[name="date"]')?.value;
            input.value = JobCostsPage.firstOfNextMonth(date);
        }
    },

    reversesTouched(input) { input.dataset.touched = '1'; },

    // The request body the form posts: an accrual line says accrue (or names
    // 2010's id); reverses_on is sent only for an accrual, null when cleared.
    payload(form, lines) {
        const body = { date: form.date.value, job_id: parseInt(form.job_id.value), memo: form.memo.value || null, lines };
        if (lines.some(l => l.accrue || JobCostsPage.isAccrualOffset(l.credit_account_id))) {
            body.reverses_on = form.reverses_on?.value || null;
        }
        return body;
    },

    // ---- New entry --------------------------------------------------------------
    async showForm(id = null, jobId = null) {
        await JobCostsPage._loadRefs();
        if (!JobCostsPage._jobs.length) { toast(Terms.text('Create a job first'), 'error'); return; }
        const jobOpts = JobCostsPage._opt(JobCostsPage._jobs, 'id', j => j.full_name, jobId, Terms.text('Select a job…'));
        JobCostsPage._lineCount = 0;
        openModal(Terms.text('Job Cost Entry'), `
            <form onsubmit="JobCostsPage.save(event)">
                <div class="form-grid">
                    <div class="form-group"><label>${T('Job')} *</label>
                        <select name="job_id" required>${jobOpts}</select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}" onchange="JobCostsPage.accrualChanged()"></div>
                    <div class="form-group full-width"><label>Memo</label>
                        <input name="memo" placeholder="What this cost is"></div>
                    <div class="form-group" id="jc-reverses-wrap" hidden><label for="jc-reverses-on">Reverses on ${hint('The accrual books itself out on this date; enter the bill the normal way when it comes. Clear it to keep the accrual open.', 'Reverses on')}</label>
                        <input id="jc-reverses-on" name="reverses_on" type="date" oninput="JobCostsPage.reversesTouched(this)"></div>
                </div>
                <h3 style="margin:12px 0 8px;font-size:14px;">Cost lines ${hint(`Pick equipment to charge its hourly rate; pick an employee for internal labor (enter the hours and loaded rate). Leave the accounts blank to use the cost code's / cost type's defaults. The bill not in yet? Pick ${escapeHtml(JobCostsPage._accruedWords())} as the offset, never Accounts Payable.`, 'Cost lines')}</h3>
                <div class="table-container table-container--scroll"><table class="line-items-table line-items-table--wide">
                    <thead><tr><th scope="col">Cost code</th><th scope="col">Type</th><th scope="col">Description</th><th scope="col">Employee / Equipment</th><th scope="col" class="col-qty">Qty</th><th scope="col" class="col-rate">Rate</th><th scope="col" class="col-amount">Amount</th><th scope="col">Cost acct</th><th scope="col">Offset acct</th><th scope="col" title="Billable">Bill?</th><th scope="col"></th></tr></thead>
                    <tbody id="jc-lines">${JobCostsPage.lineHtml(0)}</tbody>
                </table></div>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="JobCostsPage.addLine()">+ Add Line</button>
                <div style="margin-top:8px;text-align:right;font-weight:700" id="jc-total">Total: $0.00</div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save ${T('Job')} Cost</button>
                </div>
            </form>`, { wide: true });
        JobCostsPage._lineCount = 1;
    },

    lineHtml(idx) {
        const codeOpts = JobCostsPage._opt(JobCostsPage._codes, 'id', c => `${'  '.repeat(c.depth || 0)}${c.label}`, null);
        const typeOpts = JobCostsPage._opt(JobCostsPage._types, 'code', t => t.name, null, 'auto');
        const who = `<option value="">--</option>`
            + (JobCostsPage._employees.length ? `<optgroup label="Employees">${JobCostsPage._employees.map(e => `<option value="emp:${e.id}">${escapeHtml(e.first_name + ' ' + e.last_name)}</option>`).join('')}</optgroup>` : '')
            + (JobCostsPage._equipment.length ? `<optgroup label="Equipment">${JobCostsPage._equipment.map(q => `<option value="eq:${q.id}" data-rate="${q.hourly_rate}">${escapeHtml(q.name)} (${formatCurrency(q.hourly_rate)}/hr)</option>`).join('')}</optgroup>` : '');
        const acctOpts = JobCostsPage._opt(JobCostsPage._accounts, 'id', a => accountWords(a, null, ' '), null, 'default');
        const offsetOpts = JobCostsPage.offsetOptions();
        return `<tr data-jcline="${idx}">
            <td><select class="jc-code" style="min-width:150px;max-width:190px">${codeOpts}</select></td>
            <td><select class="jc-type">${typeOpts}</select></td>
            <td><input class="jc-desc" style="min-width:160px"></td>
            <td><select class="jc-who" style="min-width:160px" onchange="JobCostsPage.whoChanged(this)">${who}</select></td>
            <td><input class="jc-qty" type="number" step="0.01" value="1" oninput="JobCostsPage.recalc()"></td>
            <td><input class="jc-rate" type="number" step="0.0001" value="0" oninput="JobCostsPage.recalc()"></td>
            <td class="col-amount jc-amount">$0.00</td>
            <td><select class="jc-debit" style="min-width:140px;max-width:170px">${acctOpts}</select></td>
            <td><select class="jc-credit" style="min-width:140px;max-width:170px" onchange="JobCostsPage.accrualChanged()">${offsetOpts}</select></td>
            <td style="text-align:center"><input type="checkbox" class="jc-billable"></td>
            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="this.closest('tr').remove();JobCostsPage.recalc();JobCostsPage.accrualChanged()">X</button></td>
        </tr>`;
    },

    addLine() {
        $('#jc-lines').insertAdjacentHTML('beforeend', JobCostsPage.lineHtml(JobCostsPage._lineCount++));
    },

    whoChanged(sel) {
        const row = sel.closest('tr');
        const opt = sel.selectedOptions[0];
        if (opt && opt.dataset.rate) {
            row.querySelector('.jc-rate').value = opt.dataset.rate;
            const typeSel = row.querySelector('.jc-type');
            if (typeSel && !typeSel.value) typeSel.value = 'equipment';
        } else if (sel.value.startsWith('emp:')) {
            const typeSel = row.querySelector('.jc-type');
            if (typeSel && !typeSel.value) typeSel.value = 'labor';
        }
        JobCostsPage.recalc();
    },

    recalc() {
        let total = 0;
        $$('#jc-lines tr').forEach(row => {
            const qty = parseFloat(row.querySelector('.jc-qty')?.value) || 0;
            const rate = parseFloat(row.querySelector('.jc-rate')?.value) || 0;
            const amt = Math.round(qty * rate * 100) / 100;
            total += amt;
            const cell = row.querySelector('.jc-amount');
            if (cell) cell.textContent = formatCurrency(amt);
        });
        const el = $('#jc-total');
        if (el) el.textContent = `Total: ${formatCurrency(total)}`;
        return total;
    },

    async save(e) {
        e.preventDefault();
        const form = e.target;
        const lines = [];
        $$('#jc-lines tr').forEach(row => {
            const who = row.querySelector('.jc-who')?.value || '';
            const qty = parseFloat(row.querySelector('.jc-qty')?.value) || 0;
            const rate = parseFloat(row.querySelector('.jc-rate')?.value) || 0;
            if (!qty || !rate) return;
            const v = sel => { const x = row.querySelector(sel)?.value; return x ? (isNaN(parseInt(x)) ? x : parseInt(x)) : null; };
            const accrue = row.querySelector('.jc-credit')?.value === 'accrue';
            lines.push({
                cost_code_id: v('.jc-code'),
                cost_type: row.querySelector('.jc-type')?.value || null,
                description: row.querySelector('.jc-desc')?.value || null,
                quantity: qty, rate,
                debit_account_id: v('.jc-debit'),
                credit_account_id: accrue ? null : v('.jc-credit'),
                accrue,
                employee_id: who.startsWith('emp:') ? parseInt(who.slice(4)) : null,
                equipment_id: who.startsWith('eq:') ? parseInt(who.slice(3)) : null,
                is_billable: !!row.querySelector('.jc-billable')?.checked,
            });
        });
        // $0.00 is asked about first, as every line form asks (ZeroTotal); a
        // job cost is never posted for nothing, so Yes is answered in a sentence
        // (the total the form shows decides it: each line to the cent, as drawn)
        if (!(await ZeroTotal.ask(T('Job Cost Entry'), JobCostsPage.recalc()))) return;
        if (!lines.length) { toast('Add at least one line with a quantity and rate', 'error'); return; }
        if (!(await TxnWarn.ok(form))) return;
        try {
            const jc = await API.post('/job-costs', JobCostsPage.payload(form, lines));
            toastPosted(`${jc.number} posted: ${formatCurrency(jc.total)}${jc.reverses_on ? `, reverses on ${jc.reverses_on}` : ''}`);
            closeModal();
            JobCostsPage._afterChange();
        } catch (err) { toast(err.message, 'error'); }
    },

    _afterChange() {
        const path = location.hash.replace('#', '');
        if (path === '/job-costs') App.navigate('#/job-costs');
        else if (path.startsWith('/jobs/') && window.JobsPage) { JobsPage._tree = null; JobsPage.setTab(JobsPage._tab); }
    },

    // ---- Allocate -------------------------------------------------------------
    // Allocate shows what each job would get by every way of spreading the
    // amount, side by side, before anything posts (#1567): the first press
    // (or Preview) draws the table, and Allocate posts only once the table
    // on screen is for what the form says now. A change to what the shares
    // are figured from clears it (allocChanged).
    _allocPreviewKey: null,
    // the chosen way's refusal in the preview on screen, if it has one
    _allocRefusal: null,

    async showAllocate() {
        await JobCostsPage._loadRefs();
        JobCostsPage._allocPreviewKey = null;
        JobCostsPage._allocRefusal = null;
        // A sign-in that cannot post (read-only, or an accountant's) still
        // previews: the preview is a read (NEW-306). Its form is one that
        // only previews, with no posting choices and no Allocate, and says so.
        const postOnly = (html) => (JobCostsPage.allocCanPost() ? html : '');
        const handlers = 'oninput="JobCostsPage.allocChanged(this)" onchange="JobCostsPage.allocChanged(this)"';
        const formTag = JobCostsPage.allocCanPost()
            ? `<form onsubmit="JobCostsPage.saveAllocate(event)" ${handlers} data-amount-form>`
            : `<form onsubmit="JobCostsPage.previewSubmit(event)" ${handlers} data-readonly-ok data-amount-form>`;
        const jobOpts = JobCostsPage.allocJobsHtml(JobCostsPage._jobs);
        const codeOpts = JobCostsPage._opt(JobCostsPage._codes, 'id', c => c.label, null);
        const typeOpts = JobCostsPage._opt(JobCostsPage._types, 'code', t => t.name, 'other', 'auto');
        const acctOpts = JobCostsPage._opt(JobCostsPage._accounts, 'id', a => accountWords(a, null, ' '), null, 'default');
        const note = JobCostsPage.allocPreviewOnlyNote();
        openModal(`Allocate a Cost Across ${T('Jobs')}`, `
            ${formTag}
                ${note ? `<div class="hint hint--locked" id="alloc-preview-only" style="margin-bottom:10px;">${escapeHtml(note)}</div>` : ''}
                <div class="form-grid">
                    ${postOnly(`<div class="form-group"><label>Date *</label><input name="date" type="date" required value="${todayISO()}"></div>`)}
                    <div class="form-group"><label>Amount *</label><input name="amount" class="money" type="number" step="any" required></div>
                    <div class="form-group"><label>Spread by</label>
                        <select name="method" onchange="JobCostsPage.methodChanged(this.form)">
                            ${Object.entries(JobCostsPage.ALLOC_METHODS).map(([v, label]) => `<option value="${v}">${escapeHtml(Terms.text(label))}</option>`).join('')}
                        </select></div>
                    <div class="form-group"><label>Period start (for hours / revenue / costs)</label><input name="start_date" type="date"></div>
                    <div class="form-group"><label>Period end</label><input name="end_date" type="date"></div>
                    ${postOnly(`<div class="form-group"><label>Cost code</label><select name="cost_code_id">${codeOpts}</select></div>
                    <div class="form-group"><label>Cost type</label><select name="cost_type">${typeOpts}</select></div>
                    <div class="form-group"><label>Cost account</label><select name="debit_account_id">${acctOpts}</select></div>
                    <div class="form-group"><label>Offset account</label><select name="credit_account_id">${acctOpts}</select></div>`)}
                    <div class="form-group full-width" id="alloc-self-performed" hidden><label style="font-weight:normal;display:inline"><input type="checkbox" name="leave_out_material"> Leave out material too</label> ${hint('Self-performed costs are the costs other than subcontract. Tick this to leave material out as well, so only labor, equipment and other costs count.', 'Leave out material too')}</div>
                    <div class="form-group full-width" id="alloc-type-weights" hidden><fieldset style="border:1px solid var(--gray-200);padding:6px 8px;margin:0"><legend style="font-size:13px">Count each cost type at ${hint('The percent of each cost type a job\'s cost counts at, from 0 to 100: 100 counts it in full, 0 leaves it out. Saved on the entry so anyone reading it later sees how it was figured.', 'Count each cost type at')}</legend>${JobCostsPage.typeWeightsHtml()}</fieldset></div>
                    ${postOnly(`<div class="form-group full-width"><label>Memo</label><input name="memo" placeholder="e.g. July small tools & consumables"></div>`)}
                    <div class="form-group full-width"><label>${T('Jobs')}</label><div style="max-height:220px;overflow:auto;border:1px solid var(--gray-200);padding:6px">${jobOpts || `<em>${Terms.text('No active jobs')}</em>`}</div></div>
                </div>
                <div id="alloc-preview"></div>
                <p id="alloc-preview-status" role="status" style="margin:8px 0 0"></p>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    ${JobCostsPage.allocCanPost()
                        ? `<button type="button" class="btn btn-secondary" onclick="JobCostsPage.previewAllocate(this.form)">Preview</button>
                    <button type="submit" class="btn btn-primary">Allocate</button>`
                        : '<button type="submit" class="btn btn-primary">Preview</button>'}
                </div>
            </form>`, { wide: true });
    },

    // Whether this sign-in can post an allocation: the server refuses the
    // post to a read-only or an accountant's sign-in (and in an accountant's
    // copy), and takes the preview from all of them.
    allocCanPost() {
        return !(typeof App !== 'undefined' && typeof App.isLocked === 'function' && App.isLocked());
    },

    // The one sentence a sign-in that cannot post reads at the top of the
    // dialog; none for one that can.
    allocPreviewOnlyNote() {
        if (JobCostsPage.allocCanPost()) return '';
        const who = App.isReadOnly() ? 'A read-only sign-in'
            : App.inCopy ? "An accountant's copy" : "An accountant's sign-in";
        return `${who} can preview an allocation but not post it.`;
    },

    // A row per job: its tick, named by the job, and its weight box, named
    // "Weight for <job>". The tick's label holds only the name (it held the
    // weight box too, so it was read "… Job A 1", with the weight in it).
    allocJobsHtml(jobs) {
        return (jobs || []).map(j => `<div class="alloc-job-row"><input type="checkbox" class="alloc-job" id="alloc-job-${j.id}" value="${j.id}" checked> <label for="alloc-job-${j.id}" style="font-weight:normal;display:inline">${escapeHtml(j.full_name)}</label> <input type="number" class="alloc-weight" step="0.01" value="1" style="width:70px;margin-left:6px" aria-label="${escapeHtml(JobCostsPage.allocWeightName(j))}" title="Used when Spread by is Weights below"></div>`).join('');
    },

    allocWeightName(job) {
        return `Weight for ${job.full_name}`;
    },

    // The preview-only form's Enter or Preview.
    async previewSubmit(e) {
        e.preventDefault();
        await JobCostsPage.previewAllocate(e.target);
    },

    // The ways to spread, as Spread by lists them and the preview's columns
    // are headed (the server's own labels come back with the preview).
    ALLOC_METHODS: {
        hours: 'Labor hours in the period',
        revenue: 'Revenue in the period',
        costs: 'Costs to date in the period',
        self_performed: 'Self-performed costs in the period',
        cost_type: 'Costs weighted by cost type in the period',
        equal: 'Equally',
        percent: 'Weights below',
    },

    // What the form says now: the allocation's body, without the posting
    // choices the preview does not need.
    allocRequest(form) {
        const targets = [];
        Array.from(form.querySelectorAll('.alloc-job')).forEach(cb => {
            if (cb.checked) targets.push({ job_id: parseInt(cb.value), weight: JobCostsPage.allocWeight(cb.parentElement.querySelector('.alloc-weight')) });
        });
        const typeWeights = {};
        Array.from(form.querySelectorAll('.alloc-type-weight')).forEach(inp => {
            typeWeights[inp.dataset.type] = inp.value;
        });
        return {
            amount: form.amount.value, method: form.method.value,
            start_date: form.start_date.value || null, end_date: form.end_date.value || null,
            targets, type_weights: typeWeights,
            leave_out_material: !!(form.leave_out_material && form.leave_out_material.checked),
        };
    },

    // A ticked job's weight as it was typed. A 0 is sent as 0: the job gets
    // none of the amount, and with every weight at 0 the server says there
    // is nothing to spread by (0 went as 1, so weights of 3 and 0 spread
    // 750 and 250; round 13). An empty box still weighs 1, as the server
    // reads a job given no weight; a weight below 0 goes as typed, and the
    // server counts it as none, which the preview shows.
    allocWeight(box) {
        const typed = box ? String(box.value ?? '').trim() : '';
        const weight = parseFloat(typed);
        return typed === '' || Number.isNaN(weight) ? 1 : weight;
    },

    // A percent box per cost type for Costs weighted by cost type, each
    // starting at 100 (counted in full).
    typeWeightsHtml() {
        const types = JobCostsPage._types || [];
        if (!types.length) return '<p style="margin:0;font-size:12px">Every cost type counts in full.</p>';
        return `<div style="display:flex;flex-wrap:wrap;gap:6px 14px">${types.map(t => `<span style="white-space:nowrap"><label for="alloc-tw-${escapeHtml(t.code)}" style="font-weight:normal">${escapeHtml(t.name)}</label> <input type="number" step="any" id="alloc-tw-${escapeHtml(t.code)}" class="alloc-type-weight" data-type="${escapeHtml(t.code)}" value="100" style="width:70px"> %</span>`).join('')}</div>`;
    },

    // The self-performed and cost-type choices show only for their way.
    methodChanged(form) {
        const method = form.method.value;
        const self = $('#alloc-self-performed');
        if (self) self.hidden = method !== 'self_performed';
        const weights = $('#alloc-type-weights');
        if (weights) weights.hidden = method !== 'cost_type';
    },

    // The preview's query: the amount, the period, each ticked job and its
    // weight.
    previewQuery(req) {
        const q = new URLSearchParams();
        q.append('amount', req.amount);
        if (req.start_date) q.append('start_date', req.start_date);
        if (req.end_date) q.append('end_date', req.end_date);
        req.targets.forEach(t => { q.append('job_ids', t.job_id); q.append('weights', `${t.job_id}:${t.weight}`); });
        // a blank box is left to the server's 100 here; Allocate by cost type
        // asks for it first (typeWeightsFilled)
        Object.entries(req.type_weights || {}).forEach(([code, pct]) => { if (pct !== '') q.append('type_weights', `${code}:${pct}`); });
        if (req.leave_out_material) q.append('leave_out_material', 'true');
        return q.toString();
    },

    // A change to what the preview is figured from (not the date, memo or
    // accounts) takes the table away, so an old one is never posted from.
    allocChanged(form) {
        const key = JobCostsPage._allocPreviewKey;
        if (key === null || key === JSON.stringify(JobCostsPage.allocRequest(form))) return;
        JobCostsPage._allocPreviewKey = null;
        JobCostsPage._allocRefusal = null;
        const box = $('#alloc-preview');
        if (box) box.innerHTML = '';
        const status = $('#alloc-preview-status');
        if (status) {
            status.textContent = JobCostsPage.allocCanPost()
                ? 'The form changed: Preview or Allocate shows the shares again.'
                : 'The form changed: Preview shows the shares again.';
        }
    },

    // The side-by-side table: a row per job, a column per way of spreading.
    // The one chosen in Spread by is marked and comes first, beside the Job
    // column, which stays in view as the others scroll sideways (it was
    // behind a sideways scroll at a 1280-wide window, the Job column
    // scrolled away). A way with nothing to spread by says why under the
    // table; the chosen way's reason is said once, on the status line below
    // (allocStatus), not in this list as well.
    previewHtml(preview, chosen) {
        const name = Object.fromEntries((preview.jobs || []).map(j => [j.job_id, j.job_name]));
        const all = preview.methods || [];
        const methods = all.filter(m => m.method === chosen).concat(all.filter(m => m.method !== chosen));
        const shareOf = methods.map(m => Object.fromEntries((m.shares || []).map(s => [s.job_id, s.share])));
        const mark = (m) => (m.method === chosen ? ' alloc-chosen' : '');
        const head = methods.map(m => `<th scope="col" class="amount${mark(m)}">${escapeHtml(m.label)}${m.method === chosen ? ' (chosen)' : ''}</th>`).join('');
        const rows = (preview.jobs || []).map(j => `<tr><th scope="row" style="font-weight:normal">${escapeHtml(name[j.job_id])}</th>${methods.map((m, i) => {
            const share = shareOf[i][j.job_id];
            const cell = m.refusal ? '—' : formatCurrency(share || 0);
            return `<td class="amount${mark(m)}">${cell}</td>`;
        }).join('')}</tr>`).join('');
        const totals = methods.map(m => `<td class="amount${mark(m)}">${m.refusal ? '—' : formatCurrency(m.total)}</td>`).join('');
        const why = methods.filter(m => m.refusal && m.method !== chosen).map(m => `<li><strong>${escapeHtml(m.label)}:</strong> ${escapeHtml(m.refusal)}</li>`).join('');
        const posts = JobCostsPage.allocCanPost() ? '; nothing posts until you press Allocate' : '';
        return `<h3 style="margin:12px 0 4px;font-size:14px">${escapeHtml(Terms.text('What each job would get'))}</h3>
            <p style="margin:0 0 6px;font-size:12px">${escapeHtml(`Every way of spreading ${formatCurrency(preview.amount)}, side by side. The column marked (chosen) is the one Spread by picks${posts}.`)}</p>
            <div class="table-container table-container--scroll"><table class="data-table alloc-preview-table" style="font-size:12px">
                <thead><tr><th scope="col">${T('Job')}</th>${head}</tr></thead>
                <tbody>${rows}</tbody>
                <tfoot><tr><th scope="row">Total</th>${totals}</tr></tfoot>
            </table></div>
            ${why ? `<ul style="margin:6px 0 0;padding-left:18px;font-size:12px">${why}</ul>` : ''}`;
    },

    // The status line under the preview: the chosen way's refusal, if it has
    // one (the only place it is said), or what to do next.
    allocStatus(refusal) {
        if (refusal) return refusal;
        return JobCostsPage.allocCanPost()
            ? Terms.text('Check what each job gets, then press Allocate to post it.')
            : Terms.text('Check what each job gets.');
    },

    // Draw the preview for what the form says now; true when it is drawn.
    async previewAllocate(form) {
        const req = JobCostsPage.allocRequest(form);
        if (!JobCostsPage.typeWeightsFilled(form, req)) return false;
        const status = $('#alloc-preview-status');
        let preview;
        try {
            preview = await API.get(`/job-costs/allocation-preview?${JobCostsPage.previewQuery(req)}`);
        } catch (err) {
            AmountProblem.show(form, err, { amount: ['Allocation amount', 'An amount to allocate'] });
            toast(err.message, 'error');
            return false;
        }
        const box = $('#alloc-preview');
        if (box) box.innerHTML = JobCostsPage.previewHtml(preview, req.method);
        JobCostsPage._allocPreviewKey = JSON.stringify(req);
        const chosen = (preview.methods || []).find(m => m.method === req.method);
        JobCostsPage._allocRefusal = (chosen && chosen.refusal) || null;
        if (status) status.textContent = JobCostsPage.allocStatus(JobCostsPage._allocRefusal);
        return true;
    },

    // Costs weighted by cost type needs a percent in every box: a blank one
    // is named in a sentence, and the box gets the keyboard. True when all
    // are filled (or the way is another).
    typeWeightsFilled(form, req) {
        if (req.method !== 'cost_type') return true;
        const blank = Array.from(form.querySelectorAll('.alloc-type-weight')).find(inp => inp.value === '');
        if (!blank) return true;
        const type = (JobCostsPage._types || []).find(t => t.code === blank.dataset.type);
        const msg = `${type ? type.name : blank.dataset.type}'s percent is empty. Give each cost type a percent from 0 to 100.`;
        const status = $('#alloc-preview-status');
        if (status) status.textContent = msg;
        toast(msg, 'error');
        if (blank.focus) blank.focus();
        return false;
    },

    async saveAllocate(e) {
        e.preventDefault();
        const form = e.target;
        const req = JobCostsPage.allocRequest(form);
        // the shares are seen before they post: a first Allocate, or one after
        // a change, draws the preview and posts nothing
        if (JobCostsPage._allocPreviewKey !== JSON.stringify(req)) {
            await JobCostsPage.previewAllocate(form);
            return;
        }
        // the preview on screen says why the chosen way can't spread this
        // amount: the server would refuse it in the same words, so nothing
        // is sent and the sentence is not said again (on the box, in red
        // and in a toast, as it was)
        if (JobCostsPage._allocRefusal) {
            const status = $('#alloc-preview-status');
            if (status) status.textContent = JobCostsPage._allocRefusal;
            return;
        }
        const num = n => form[n].value ? parseInt(form[n].value) : null;
        if (!(await TxnWarn.ok(form))) return;
        try {
            const jc = await API.post('/job-costs/allocate', {
                date: form.date.value, amount: parseFloat(form.amount.value), method: form.method.value,
                start_date: form.start_date.value || null, end_date: form.end_date.value || null,
                cost_code_id: num('cost_code_id'), cost_type: form.cost_type.value || null,
                debit_account_id: num('debit_account_id'), credit_account_id: num('credit_account_id'),
                memo: form.memo.value || null, targets: req.targets,
                ...(req.method === 'cost_type' ? { type_weights: req.type_weights } : {}),
                ...(req.method === 'self_performed' ? { leave_out_material: req.leave_out_material } : {}),
            });
            toast(`${jc.number}: ${formatCurrency(jc.total)} spread over ${jc.lines.length} ${T(jc.lines.length === 1 ? 'job' : 'jobs')}`);
            closeModal();
            JobCostsPage._afterChange();
        } catch (err) { AmountProblem.show(form, err, { amount: ['Allocation amount'] }); toast(err.message, 'error'); }
    },

    // ---- View / void --------------------------------------------------------------
    async view(id) {
        let jc;
        try { jc = await API.get(`/job-costs/${id}`); } catch (err) { toast(err.message, 'error'); return; }
        // the accrual's line names 2010 as the chart does (opened straight
        // from a link, the chart is not loaded yet)
        if (Terms.isNonprofit() && parseFloat(jc.accrued) > 0 && !(JobCostsPage._accounts || []).length) {
            JobCostsPage._accounts = await API.get('/accounts').catch(() => []);
        }
        const rows = jc.lines.map(l => `<tr>
            <td>${escapeHtml(l.job_name || '')}</td>
            <td>${escapeHtml(l.cost_code_label || '')}</td>
            <td>${escapeHtml(l.cost_type || '')}${l.is_burden ? ' <span class="badge" style="font-size:9px">burden</span>' : ''}${l.is_billable ? ' <span class="badge" style="font-size:9px">billable</span>' : ''}</td>
            <td>${escapeHtml(l.description || '')}</td>
            <td class="amount">${l.quantity}</td><td class="amount">${l.rate ?? ''}</td>
            <td class="amount">${formatCurrency(l.amount)}</td>
            <td style="font-size:11px">${escapeHtml(l.debit_account_name || '')} / ${escapeHtml(l.credit_account_name || '')}</td>
        </tr>`).join('');
        openModal(`${T('Job')} Cost ${jc.number}`, `
            <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:10px">
                <div style="font-size:13px">
                    <div><strong>${escapeHtml(jc.date)}</strong> · ${escapeHtml(jc.job_name || Terms.text('allocation across jobs'))} · ${escapeHtml({ manual: 'Entry', time_entry: 'From time entry', allocation: 'Allocation' }[jc.source] || jc.source)}</div>
                    ${jc.memo ? `<div style="color:var(--text-muted)">${escapeHtml(jc.memo)}</div>` : ''}
                </div>
                <div style="text-align:right">
                    <div style="font-size:20px;font-weight:700">${formatCurrency(jc.total)}</div>
                    <div>${jc.status === 'void' ? '<span style="color:var(--text-danger);font-weight:600">VOID</span>' : `<button data-destructive class="btn btn-sm btn-secondary" onclick="JobCostsPage.voidEntry(${jc.id})">Void</button>`}</div>
                </div>
            </div>
            ${JobCostsPage.accrualHtml(jc)}
            <div class="table-container"><table class="data-table" style="font-size:12px">
                <thead><tr><th scope="col">${T('Job')}</th><th scope="col">Cost code</th><th scope="col">Type</th><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th><th scope="col">Cost / offset</th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('job_cost', jc.id)}`);
    },

    // An accrual's line on the entry's view: when it reversed, or its date,
    // editable (and clearable) until it does.
    accrualHtml(jc) {
        if (!(parseFloat(jc.accrued) > 0)) return '';
        if (jc.reversed_on) {
            return `<div class="jc-accrual" style="font-size:12px;margin-bottom:8px">Accrued ${formatCurrency(jc.accrued)} to ${escapeHtml(JobCostsPage._accruedWords())}; reversed on ${escapeHtml(jc.reversed_on)}.</div>`;
        }
        if (jc.status === 'void') return '';
        return `<form class="jc-accrual" style="font-size:12px;margin-bottom:8px;display:flex;gap:6px;align-items:center;flex-wrap:wrap" onsubmit="JobCostsPage.saveReversesOn(event, ${jc.id})">
            <span>Accrued ${formatCurrency(jc.accrued)} to ${escapeHtml(JobCostsPage._accruedWords())}.</span>
            <label for="jc-view-reverses-on">Reverses on</label>
            <input id="jc-view-reverses-on" name="reverses_on" type="date" value="${escapeHtml(jc.reverses_on || '')}">
            <button type="submit" class="btn btn-sm btn-secondary">Save Date</button>
            ${jc.reverses_on ? '' : '<span style="color:var(--text-muted)">No date: the accrual stays open.</span>'}
        </form>`;
    },

    async saveReversesOn(e, id) {
        e.preventDefault();
        try {
            const jc = await API.put(`/job-costs/${id}/reverses-on`, { reverses_on: e.target.reverses_on.value || null });
            toast(jc.reverses_on ? `${jc.number} reverses on ${jc.reverses_on}` : `${jc.number} stays open until a date is set`);
            closeModal();
            JobCostsPage.view(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    async voidEntry(id) {
        if (!(await askConfirm(Terms.text('Void this job cost entry? A reversing entry is posted; the original stays in the ledger.'), { danger: true }))) return;
        try {
            await API.post(`/job-costs/${id}/void`, {});
            toast(`${T('Job')} cost voided`);
            closeModal();
            JobCostsPage._afterChange();
        } catch (err) { toast(err.message, 'error'); }
    },
};
window.JobCostsPage = JobCostsPage;
