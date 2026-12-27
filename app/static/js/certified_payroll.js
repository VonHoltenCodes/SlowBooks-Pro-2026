/**
 * Certified Payroll (#1654, piece 5): the weekly certified payroll report
 * for a job marked "certified payroll required", and the plan credits that
 * reduce the cash owed in lieu of a wage determination's fringes.
 *
 *   #/hr/union                    the Certified Payroll section (the jobs
 *                                 marked, Mark a Job, the plan credits)
 *   #/hr/union/certified/<jobId>  one job: its settings, a week's report,
 *                                 the Statement of Compliance, Print, CSV
 *
 * Shown with the Union Payroll switch on (it covers prevailing-wage payroll
 * too), to an administrator, like the rest of Union Payroll. The figures
 * are read from the processed pay runs every time; the screen shows the
 * last four of each Social Security number.
 */
const CertifiedPayrollPage = {
    // a getter, so the words are the company's at the time they are drawn
    get ROLES() { return { prime: 'Prime contractor', sub: T('Subcontractor') }; },
    FRINGE: {
        plans: 'Paid to approved plans, funds or programs',
        cash: 'Paid in cash',
        exceptions: 'Exceptions (list them below)',
    },
    _job: null,
    _week: {},
    _rep: null,

    _values(form) {
        const out = {};
        for (const el of form.querySelectorAll('input, select, textarea')) {
            if (!el.name) continue;
            if (el.type === 'checkbox') out[el.name] = el.checked ? 'on' : '';
            else if (el.type === 'radio') { if (el.checked) out[el.name] = el.value; }
            else out[el.name] = el.value;
        }
        return out;
    },

    // ---- the section on the Union Payroll page ----------------------------
    async sectionHtml() {
        let jobs = [], credits = [];
        try {
            [jobs, credits] = await Promise.all([
                API.get('/union/certified/jobs').then(r => r.jobs),
                API.get('/union/certified/plan-credits').then(r => r.credits),
            ]);
        } catch (e) { return ''; }
        return CertifiedPayrollPage.sectionBodyHtml(jobs, credits);
    },

    // Pure, so tests read it.
    sectionBodyHtml(jobs, credits) {
        // the jobs and the plan credits are record lists like every other
        // (#1647): the shared pager, held headings and sortable columns
        const jobRow = j => `<tr data-id="${Number(j.job_id)}"${j.required ? '' : ' class="row--dim"'}>
                <td><a href="#/hr/union/certified/${Number(j.job_id)}">${escapeHtml(j.job_full_name)}</a>${j.required ? '' : ' <span class="badge badge-draft">not required</span>'}</td>
                <td>${escapeHtml(j.project_number || '')}</td>
                <td>${escapeHtml(j.determination_name || '')}</td>
                <td>${escapeHtml(CertifiedPayrollPage.ROLES[j.role] || j.role)}</td>
            </tr>`;
        const creditRow = c => `<tr data-id="${Number(c.employee_id)}">
                <td>${escapeHtml(c.employee_name)}</td>
                <td class="amount">${formatCurrency(c.hourly_credit)}</td>
                <td>${escapeHtml(c.note || '')}</td>
                <td class="actions"><button type="button" class="btn btn-sm btn-secondary" data-write aria-label="Edit plan credit ${escapeHtml(c.employee_name)}" onclick="CertifiedPayrollPage.creditForm(${Number(c.employee_id)})">Edit</button></td>
            </tr>`;
        const list = (id, name, columns, items, row, labelledBy) => `<div class="union-list">${listViewHtml({ id, name, columns, sort: { id }, items, row, labelledBy })}</div>`;
        return `<section aria-labelledby="cp-h" style="margin-top:24px;">
            <div class="settings-h-row"><h3 id="cp-h" style="margin:0;font-size:14px;">Certified Payroll</h3>${hint(Terms.text('The weekly certified payroll report for a covered project, union or not: mark the job, name the wage determination that governs it, and each week print the report with its Statement of Compliance. A shop that is not union enters the determination as a local of the kind Prevailing wage determination.'), 'Certified Payroll')}</div>
            ${jobs.length ? list('cp-jobs', Terms.text('certified payroll jobs'),
                [{ label: T('Job'), key: 'job_full_name' }, { label: 'Project or contract no.', key: 'project_number' },
                    { label: 'Wage determination', key: 'determination_name' }, { label: 'The company is', key: 'role' }],
                jobs, jobRow) : `<p style="color:var(--text-muted);margin:4px 0 0;">${Terms.text('No job is marked for certified payroll yet.')}</p>`}
            <div style="margin-top:8px;"><button type="button" class="btn btn-sm btn-primary" data-write onclick="CertifiedPayrollPage.markJobForm()">${Terms.text('Mark a Job')}</button></div>
            <div class="settings-h-row" style="margin-top:14px;"><h4 id="cp-credits-h" style="margin:0;font-size:13px;">Plan credits (prevailing wage)</h4>${hint("What the company already pays per hour toward bona fide plans (health, pension) for an employee who is not in a union. On a prevailing-wage job it reduces the cash owed in lieu of the determination's fringes. Typed here, with a note; benefit codes are not read.", 'Plan credits')}</div>
            ${credits.length ? list('cp-credits', 'plan credits',
                [{ label: 'Employee', key: 'employee_name' }, { label: 'Credit per hour', cls: 'amount', key: 'hourly_credit' }, 'Note', 'Actions'],
                credits, creditRow, 'cp-credits-h') : '<p style="color:var(--text-muted);margin:4px 0 0;">No plan credits.</p>'}
            <div style="margin-top:8px;"><button type="button" class="btn btn-sm btn-secondary" data-write onclick="CertifiedPayrollPage.creditForm()">Add Plan Credit</button></div>
        </section>`;
    },

    async markJobForm() {
        let jobs;
        try { jobs = await API.get('/jobs'); } catch (err) { toast(err.message, 'error'); return; }
        const opts = jobs.filter(j => j.is_active !== false)
            .map(j => `<option value="${Number(j.id)}">${escapeHtml(j.customer_name ? `${j.customer_name}: ${j.name}` : j.name)}</option>`).join('');
        openModal(Terms.text('Mark a Job for Certified Payroll'), `
            <form onsubmit="event.preventDefault(); closeModal(); App.navigate('#/hr/union/certified/' + Number(this.job.value));">
                <div class="form-group"><label for="cp-mark-job">${T('Job')}</label>
                    <select id="cp-mark-job" name="job" required>${opts}</select></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Next</button>
                </div>
            </form>`);
    },

    async creditForm(employeeId = null) {
        let emps, credits;
        try {
            [emps, credits] = await Promise.all([
                API.get('/employees?active_only=true'),
                API.get('/union/certified/plan-credits').then(r => r.credits),
            ]);
        } catch (err) { toast(err.message, 'error'); return; }
        const c = credits.find(x => x.employee_id === employeeId) || { hourly_credit: '', note: '' };
        const opts = emps.filter(e => !e.union_local_id)
            .map(e => `<option value="${Number(e.id)}" ${e.id === employeeId ? 'selected' : ''}>${escapeHtml(`${e.first_name} ${e.last_name}`)}</option>`).join('');
        openModal('Plan Credit', `
            <form onsubmit="CertifiedPayrollPage.saveCredit(event)">
                <div class="form-group"><label for="cp-credit-emp">Employee</label>
                    <select id="cp-credit-emp" name="employee_id" required ${employeeId ? 'disabled' : ''}>${opts}</select>
                    ${employeeId ? `<input type="hidden" name="employee_id" value="${Number(employeeId)}">` : ''}</div>
                <div class="form-group"><label for="cp-credit-amt">Credit per hour ($)</label>
                    <input id="cp-credit-amt" name="hourly_credit" type="number" step="any" inputmode="decimal" value="${escapeHtml(String(c.hourly_credit))}">
                    ${hint('0 removes the credit.', 'Credit per hour')}</div>
                <div class="form-group"><label for="cp-credit-note">Note</label>
                    <textarea id="cp-credit-note" name="note" rows="2" maxlength="1000">${escapeHtml(c.note || '')}</textarea></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Plan Credit</button>
                </div>
            </form>`);
    },

    async saveCredit(e) {
        e.preventDefault();
        const v = CertifiedPayrollPage._values(e.target);
        // the box carries no browser limits (#1442): a blank is said in the
        // app's words, and the server answers a figure it refuses
        if (String(v.hourly_credit ?? '').trim() === '') {
            toast('Type the credit per hour; 0 removes the credit.', 'error');
            if (e.target.hourly_credit) e.target.hourly_credit.focus();
            return;
        }
        try {
            await API.put(`/union/certified/plan-credits/${Number(v.employee_id)}`, { hourly_credit: v.hourly_credit, note: v.note || null });
            toast('Plan credit saved');
            closeModal();
            App.navigate('#/hr/union');
        } catch (err) { toast(err.message, 'error'); }
    },

    // The Certified Payroll button on a job's page, with the area on. Every
    // sign-in is offered it, as each is offered Payroll in the sidebar: the
    // page it opens says "Union Payroll is for administrators" to the rest.
    jobButtonHtml(job) {
        if (typeof App === 'undefined' || !App.featureOn('union_payroll')) return '';
        return `<a class="btn btn-secondary" href="#/hr/union/certified/${Number(job.id)}">Certified Payroll</a>`;
    },

    // ---- one job --------------------------------------------------------------
    async render(id) {
        let s, dets;
        try {
            [s, dets] = await Promise.all([
                API.get(`/union/certified/jobs/${Number(id)}`),
                API.get('/union/certified/determinations').then(r => r.determinations),
            ]);
        } catch (err) {
            return `<div class="empty-state"><p>${escapeHtml(err.message)}</p><a href="#/hr/union">Back to Union Payroll</a></div>`;
        }
        CertifiedPayrollPage._job = s;
        const week = CertifiedPayrollPage._week[s.job_id] || (s.weeks[0] && s.weeks[0].week_ending) || s.first_week_ending;
        if (s.marked) setTimeout(() => CertifiedPayrollPage.showReport(null, week), 0);
        return `
            <div class="page-header">
                <div><h2>Certified Payroll: ${escapeHtml(s.job_name)}</h2>
                    <div style="font-size:12px;color:var(--text-muted);">${escapeHtml(s.job_full_name)}${s.marked ? (s.required ? ' · certified payroll required' : ' · not required') : ' · not marked yet'}</div></div>
                <div style="display:flex;gap:8px;flex-wrap:wrap;">
                    <a class="btn btn-secondary" href="#/hr/union">Back to Union Payroll</a>
                    <a class="btn btn-secondary" href="#/jobs/${Number(s.job_id)}">${Terms.text('Open the job')}</a>
                </div>
            </div>
            ${CertifiedPayrollPage.settingsFormHtml(s, dets)}
            ${s.marked ? CertifiedPayrollPage.weekFormHtml(s, week) : ''}
            <div id="cp-out" aria-live="polite"></div>`;
    },

    // The job's settings. Pure, so tests read it.
    settingsFormHtml(s, dets) {
        const detOpts = '<option value="">None (no prevailing wage)</option>' + dets.filter(d => d.is_active || d.id === s.determination_local_id)
            .map(d => `<option value="${Number(d.id)}" ${d.id === s.determination_local_id ? 'selected' : ''}>${escapeHtml(d.name)}</option>`).join('');
        const roleOpts = Object.entries(CertifiedPayrollPage.ROLES).map(([k, v]) => `<option value="${k}" ${s.role === k ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('');
        return `<details class="card" ${s.marked ? '' : 'open'} style="padding:10px 12px;margin-bottom:12px;">
            <summary style="font-weight:600;cursor:pointer;">Project and settings</summary>
            <form id="cp-settings" onsubmit="CertifiedPayrollPage.saveSettings(event, ${Number(s.job_id)})">
                <div class="form-grid">
                    <div class="form-group full-width"><label for="cp-required" style="font-weight:normal;"><input type="checkbox" id="cp-required" name="required" style="width:auto;" ${s.marked && !s.required ? '' : 'checked'}> Certified payroll required on this job</label></div>
                    <div class="form-group"><label for="cp-pname">Project name</label>
                        <input id="cp-pname" name="project_name" maxlength="200" value="${escapeHtml(s.project_name || '')}"></div>
                    <div class="form-group"><label for="cp-pnum">Project or contract number</label>
                        <input id="cp-pnum" name="project_number" maxlength="100" value="${escapeHtml(s.project_number || '')}"></div>
                    <div class="form-group full-width"><label for="cp-ploc">Project location</label>
                        <textarea id="cp-ploc" name="project_location" rows="2">${escapeHtml(s.project_location || '')}</textarea></div>
                    <div class="form-group"><label for="cp-award">Awarding agency or prime contractor</label>
                        <input id="cp-award" name="awarding_party" maxlength="200" value="${escapeHtml(s.awarding_party || '')}"></div>
                    <div class="form-group"><label for="cp-role">The company is the</label>
                        <select id="cp-role" name="role">${roleOpts}</select></div>
                    <div class="form-group"><label for="cp-first">First payroll's week ending</label>
                        <input id="cp-first" name="first_week_ending" type="date" required value="${escapeHtml(s.first_week_ending || '')}">
                        ${hint('The report weeks end on this weekday, seven days apart, and are numbered from it (the first is 1). A number can be corrected on a saved week; the weeks after it follow.', "First payroll's week ending")}</div>
                    <div class="form-group"><label for="cp-det">Wage determination</label>
                        <select id="cp-det" name="determination_local_id">${detOpts}</select>
                        ${hint("An employee with no home local is paid at least the determination's wage for the classification on each time entry, plus its fringes as cash in lieu (less a plan credit). A union employee is paid from the home sheet; the pay run warns when the determination pays more.", 'Wage determination')}</div>
                </div>
                <div class="form-actions" style="justify-content:flex-start;"><button type="submit" class="btn btn-primary" data-write>Save Settings</button></div>
            </form>
        </details>`;
    },

    settingsPayload(v) {
        return {
            required: v.required === 'on',
            project_name: v.project_name || null,
            project_location: v.project_location || null,
            project_number: v.project_number || null,
            awarding_party: v.awarding_party || null,
            role: v.role || 'prime',
            first_week_ending: v.first_week_ending,
            determination_local_id: v.determination_local_id ? Number(v.determination_local_id) : null,
        };
    },

    async saveSettings(e, jobId) {
        e.preventDefault();
        const v = CertifiedPayrollPage._values(e.target);
        try {
            await API.put(`/union/certified/jobs/${Number(jobId)}`, CertifiedPayrollPage.settingsPayload(v));
            toast('Settings saved');
            App.navigate(`#/hr/union/certified/${Number(jobId)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The week chooser: the saved weeks and the weeks with time, and a date
    // for any other week. Pure, so tests read it.
    weekFormHtml(s, week) {
        const opts = s.weeks.map(w => `<option value="${escapeHtml(w.week_ending)}" ${w.week_ending === week ? 'selected' : ''}>${escapeHtml(formatDate(w.week_ending))} (no. ${Number(w.payroll_number)})${w.saved ? '' : ', not saved'}</option>`).join('');
        return `<form id="cp-week" onsubmit="CertifiedPayrollPage.showReport(event)" data-readonly-ok style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:6px 0 8px;">
            ${opts ? `<div class="form-group" style="margin:0;"><label for="cp-week-pick">Week</label>
                <select id="cp-week-pick" onchange="document.getElementById('cp-week-date').value=this.value">${opts}</select></div>` : ''}
            <div class="form-group" style="margin:0;"><label for="cp-week-date">Week ending</label>
                <input id="cp-week-date" name="week_ending" type="date" required value="${escapeHtml(week)}"></div>
            <button type="submit" class="btn btn-primary">Show Report</button>
        </form>`;
    },

    reportQuery(p, extra = {}) {
        const q = new URLSearchParams({ job_id: String(p.job_id), week_ending: p.week_ending });
        for (const [k, v] of Object.entries(extra)) q.set(k, String(v));
        return q.toString();
    },

    async showReport(e, week) {
        if (e) e.preventDefault();
        const s = CertifiedPayrollPage._job;
        if (!s) return;
        const input = document.getElementById('cp-week-date');
        const we = week || (input && input.value);
        if (!we) return;
        CertifiedPayrollPage._week[s.job_id] = we;
        // the Week box follows the week shown (a date typed for another week
        // leaves it on none of its choices)
        const pick = document.getElementById('cp-week-pick');
        if (pick) pick.value = [...pick.options].some(o => o.value === we) ? we : '';
        const out = document.getElementById('cp-out');
        if (!out) return;
        try {
            const rep = await API.get(`/union/certified/report?${CertifiedPayrollPage.reportQuery({ job_id: s.job_id, week_ending: we })}`);
            CertifiedPayrollPage._rep = rep;
            out.innerHTML = CertifiedPayrollPage.reportHtml(rep) + CertifiedPayrollPage.statementFormHtml(rep);
        } catch (err) {
            out.innerHTML = `<p role="alert">${escapeHtml(err.message)}</p>`;
        }
        if (typeof App !== 'undefined' && App.pageWidth) App.pageWidth();
    },

    _h(v) { return v ? Number(v).toFixed(2) : ''; },

    // A day's cell: straight time, and overtime under it. Pure.
    dayCell(st, ot) {
        const h = CertifiedPayrollPage._h;
        return `${h(st)}${ot ? `<span style="display:block;font-size:11px;">OT ${h(ot)}</span>` : ''}`;
    },

    // The report on the screen: the facts, the frozen table (the
    // employee's name stays in view across the days and the money), the
    // pay periods, what was left off, and the buttons. Pure, so tests read it.
    reportHtml(rep) {
        const s = rep.settings;
        const money = v => (v == null ? '' : formatCurrency(v));
        const cell = CertifiedPayrollPage.dayCell;
        const changed = rep.changed_since_printed
            ? `<div class="card note--caution" role="alert" style="padding:8px 12px;margin:6px 0;"><strong>This week has changed since it was printed${rep.printed_at ? ` on ${escapeHtml(formatDate(rep.printed_at.slice(0, 10)))}` : ''}.</strong> A pay run was voided or time was paid since. Print it again and send the corrected report.</div>` : '';
        const head = `<div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:8px 0 6px;font-size:13px;">
            <div><strong>Payroll no. ${Number(rep.payroll_number)}</strong>, week ${escapeHtml(formatDate(rep.week_start))} to ${escapeHtml(formatDate(rep.week_ending))}
                <div style="font-size:12px;color:var(--text-muted);">${escapeHtml(s.project_name)}${s.project_location ? `, ${escapeHtml(s.project_location)}` : ''} · Project or contract no. ${escapeHtml(s.project_number || 'not set')} · ${escapeHtml(s.awarding_party || 'Awarding agency not set')} · ${escapeHtml(rep.role_words)}${rep.determination_name ? ` · ${escapeHtml(rep.determination_name)}` : ''}</div></div>
            ${rep.saved ? '' : '<div style="font-size:12px;">Not saved yet: Save Statement keeps the number and the statement.</div>'}
        </div>`;
        if (rep.no_work) {
            return `<div class="cp-report">${changed}${head}<p><strong>No work performed this week</strong> on this project. Print the report with its statement to send a no-work week.</p>${CertifiedPayrollPage.buttonsHtml(rep)}</div>`;
        }
        const dayHeads = rep.days.map(d => `<th scope="col" class="amount">${escapeHtml(d.name)} ${escapeHtml(d.date.slice(5).replace('-', '/'))}</th>`).join('');
        const body = rep.lines.map(l => {
            const m = l.money;
            const fringe = [l.plan_fringe != null ? `${formatCurrency(l.plan_fringe)} plans` : '', l.cash_fringe ? `${formatCurrency(l.cash_fringe)} cash in lieu` : ''].filter(Boolean).join('<br>');
            return `<tr>
                <th scope="row" style="text-align:left;">${l.first ? escapeHtml(l.name) + (l.employee_number ? `<div style="font-weight:normal;font-size:11px;">No. ${escapeHtml(l.employee_number)}</div>` : '') : `<span class="visually-hidden">${escapeHtml(l.name)}</span>`}</th>
                <td>${l.first ? escapeHtml(l.ssn_masked) : ''}</td>
                <td>${l.needs_classification ? `<span class="badge badge-draft">${escapeHtml(l.classification)}</span>` : escapeHtml(l.classification)}</td>
                ${l.st.map((st, i) => `<td class="amount">${cell(st, l.ot[i])}</td>`).join('')}
                <td class="amount">${cell(l.total_st, l.total_ot) || '0.00'}${l.minimum_hours ? `<span style="display:block;font-size:11px;">Min. pay ${Number(l.minimum_hours).toFixed(2)}</span>` : ''}</td>
                <td class="amount">${formatCurrency(l.rate_st)}<span style="display:block;font-size:11px;">OT ${formatCurrency(l.rate_ot)}${l.rate_dt != null ? `; DT ${formatCurrency(l.rate_dt)}` : ''}</span>${l.premium ? `<span style="display:block;font-size:11px;">Wage ${formatCurrency(l.rate_base)} + ${escapeHtml(l.premium_names || 'premium')} ${formatCurrency(l.premium)}</span>` : ''}</td>
                <td class="amount" style="font-size:12px;">${fringe}</td>
                <td class="amount">${formatCurrency(l.gross_project)}</td>
                <td class="amount">${m ? money(m.gross_all_work) : ''}</td>
                <td class="amount">${m ? money(m.fica) : ''}</td>
                <td class="amount">${m ? money(m.federal) : ''}</td>
                <td class="amount">${m ? money(m.state) : ''}</td>
                <td style="font-size:12px;">${m ? m.other.map(o => `${escapeHtml(o.name)} ${formatCurrency(o.amount)}`).join('<br>') : ''}</td>
                <td class="amount">${m ? money(m.total_deductions) : ''}</td>
                <td class="amount">${m ? money(m.net) : ''}</td>
            </tr>`;
        }).join('');
        const foot = `<tr style="font-weight:600"><th scope="row" style="text-align:left;">Totals</th><td></td><td></td>${'<td></td>'.repeat(7)}
            <td class="amount">${cell(rep.total_st, rep.total_ot) || '0.00'}${rep.total_minimum ? `<span style="display:block;font-size:11px;">Min. pay ${Number(rep.total_minimum).toFixed(2)}</span>` : ''}</td><td></td><td></td><td class="amount">${formatCurrency(rep.total_gross_project)}</td>${'<td></td>'.repeat(7)}</tr>`;
        const grid = rep.lines.length ? `<div class="table-container table-container--frozen" data-page-wide>
            <table class="table--frozen" aria-label="Certified payroll: ${escapeHtml(s.project_name)}, week ending ${escapeHtml(formatDate(rep.week_ending))}">
                <thead><tr><th scope="col">Employee</th><th scope="col">ID no.</th><th scope="col">Work classification</th>${dayHeads}
                    <th scope="col" class="amount">Total hours</th><th scope="col" class="amount">Rate of pay</th><th scope="col" class="amount">Fringes per hour</th><th scope="col" class="amount">Gross this project</th>
                    <th scope="col" class="amount">Gross all work</th><th scope="col" class="amount">Social Security and Medicare</th><th scope="col" class="amount">Federal withholding</th><th scope="col" class="amount">State withholding</th><th scope="col">Other deductions</th><th scope="col" class="amount">Total deductions</th><th scope="col" class="amount">Net pay</th></tr></thead>
                <tbody>${body}</tbody><tfoot>${foot}</tfoot>
            </table></div>` : `<p>${Terms.text('No processed pay for time on this job this week.')}</p>`;
        const periods = rep.lines.filter(l => l.money && l.money.covers_more_than_week)
            .map(l => `<li>${escapeHtml(l.name)}: ${l.money.periods.map(p => `${escapeHtml(formatDate(p.period_start))} to ${escapeHtml(formatDate(p.period_end))}, paid ${escapeHtml(formatDate(p.pay_date))}`).join('; ')}</li>`).join('');
        const unpaid = rep.unpaid.length ? `<div class="card note--caution" role="note" style="padding:8px 12px;margin:8px 0;font-size:12px;"><strong>${Terms.text('Left off: time on this job not yet on a processed pay run.')}</strong> Pay it, then show the week again.
            <ul style="margin:4px 0 0 18px;padding:0;">${rep.unpaid.map(u => `<li>${escapeHtml(u.employee_name)}, ${escapeHtml(formatDate(u.date))}, ${Number(u.hours).toFixed(2)} hours: ${escapeHtml(u.reason)}</li>`).join('')}</ul></div>` : '';
        const allowances = rep.lines.filter(l => l.allowance_taxable || l.allowance_other)
            .map(l => `<li>${escapeHtml(l.name)}, ${escapeHtml(l.classification)}: ${[l.allowance_taxable ? `${formatCurrency(l.allowance_taxable)} taxable` : '', l.allowance_other ? `${formatCurrency(l.allowance_other)} not taxable` : ''].filter(Boolean).join(', ')}</li>`).join('');
        const allowanceNote = allowances ? `<div style="font-size:12px;margin:6px 0;"><strong>Allowances paid for days on this project.</strong> Daily allowances are not wages for the prevailing wage rate and are not in Gross this project; a taxable one is in Gross all work.
            <ul style="margin:4px 0 0 18px;padding:0;">${allowances}</ul></div>` : '';
        return `<div class="cp-report">${changed}${head}${grid}
            <p style="font-size:12px;margin:6px 0;">Straight time is regular hours; OT includes double time. Gross this project is the week's hours here at the rates paid, plus any cash in lieu of fringes at straight time for every hour${rep.total_minimum ? ', plus the hours paid to reach a daily minimum (Min. pay: at the straight-time wage, not hours worked on a day)' : ''}.${rep.lines.some(l => l.premium) ? ' A rate with a premium is the wage and the premium per hour paid on those hours; overtime is figured on both.' : ''}${periods ? ' Gross all work, deductions and net are the pay period\'s when it is longer than the week:' : ''}</p>
            ${periods ? `<ul style="font-size:12px;margin:0 0 6px 18px;padding:0;">${periods}</ul>` : ''}
            ${allowanceNote}
            ${unpaid}
            ${CertifiedPayrollPage.classFormsHtml(rep)}
            ${CertifiedPayrollPage.buttonsHtml(rep)}
        </div>`;
    },

    // A box to type the classification for each employee who has none on
    // this job (remembered for the employee and the job). Pure.
    classFormsHtml(rep) {
        if (!rep.needs_classification.length) return '';
        return `<div class="card" style="padding:8px 12px;margin:8px 0;font-size:12px;"><strong>Classification needed.</strong> These employees' time names no classification; type the work classification for the report (remembered for the employee on this job).
            ${rep.needs_classification.map(n => `<form style="display:flex;gap:8px;align-items:end;margin-top:6px;" onsubmit="CertifiedPayrollPage.saveClass(event, ${Number(n.employee_id)})">
                <div class="form-group" style="margin:0;"><label for="cp-class-${Number(n.employee_id)}">Work classification for ${escapeHtml(n.employee_name)}</label>
                    <input id="cp-class-${Number(n.employee_id)}" name="classification" maxlength="120" required></div>
                <button type="submit" class="btn btn-sm btn-primary" data-write>Save Classification</button></form>`).join('')}</div>`;
    },

    async saveClass(e, employeeId) {
        e.preventDefault();
        const v = CertifiedPayrollPage._values(e.target);
        const s = CertifiedPayrollPage._job;
        try {
            await API.put('/union/certified/classifications', { employee_id: Number(employeeId), job_id: s.job_id, classification: v.classification });
            toast('Classification saved');
            CertifiedPayrollPage.showReport();
        } catch (err) { toast(err.message, 'error'); }
    },

    buttonsHtml(rep) {
        const p = { job_id: rep.job_id, week_ending: rep.week_ending };
        const q = CertifiedPayrollPage.reportQuery(p);
        const qFull = CertifiedPayrollPage.reportQuery(p, { full_ssn: true });
        return `<div class="form-actions" style="justify-content:flex-start;flex-wrap:wrap;">
            <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/certified/report/print?${q}','_blank')">Print</button>
            <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/certified/report/print?${qFull}','_blank')">Print with full SSNs</button>
            <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/certified/report/pdf?${q}','_blank')">Save PDF</button>
            <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/certified/report/pdf?${qFull}','_blank')">Save PDF with full SSNs</button>
            <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/certified/report/csv?${q}','_blank')">Save CSV</button>
            <button type="button" class="btn btn-secondary" onclick="window.open('/api/union/certified/report/csv?${qFull}','_blank')">Save CSV with full SSNs</button>
        </div>`;
    },

    // The Statement of Compliance: signer, number, how fringes were paid,
    // the exceptions and remarks. Pure, so tests read it.
    statementFormHtml(rep) {
        const st = rep.statement;
        const exc = st.exceptions.length ? st.exceptions : [{ classification: '', explanation: '' }];
        const excRows = exc.map((x, i) => CertifiedPayrollPage.exceptionRowHtml(x, i)).join('');
        return `<section class="card" aria-labelledby="cp-stmt-h" style="padding:10px 12px;margin:10px 0;">
            <h3 id="cp-stmt-h" style="margin:0 0 6px;font-size:14px;">Statement of Compliance</h3>
            <p style="font-size:12px;margin:0 0 6px;">Printed with the report: the signer states the persons employed were paid the full weekly wages earned with no deductions but those allowed (${escapeHtml(st.deductions.length ? st.deductions.join(', ') : 'none this week')}), the rates are not less than the wage determination's, the classifications match the work, apprentices are registered, and how fringe benefits were paid.</p>
            <form id="cp-stmt" onsubmit="CertifiedPayrollPage.saveStatement(event)">
                <div class="form-grid">
                    <div class="form-group"><label for="cp-signer">Signer's name</label><input id="cp-signer" name="signer_name" maxlength="120" value="${escapeHtml(st.signer_name)}"></div>
                    <div class="form-group"><label for="cp-title">Signer's title</label><input id="cp-title" name="signer_title" maxlength="120" value="${escapeHtml(st.signer_title)}"></div>
                    <div class="form-group"><label for="cp-number">Payroll number</label><input id="cp-number" name="payroll_number" type="number" step="any" inputmode="numeric" value="${Number(rep.payroll_number)}"></div>
                </div>
                <fieldset style="border:0;padding:0;margin:6px 0;"><legend style="font-weight:600;font-size:12px;">Fringe benefits</legend>
                    ${Object.entries(CertifiedPayrollPage.FRINGE).map(([k, v]) => `<label style="display:block;font-weight:normal;"><input type="radio" name="fringe_choice" value="${k}" style="width:auto;" ${st.fringe_choice === k ? 'checked' : ''}> ${escapeHtml(v)}</label>`).join('')}
                </fieldset>
                <div class="table-container"><table aria-label="Exceptions">
                    <thead><tr><th scope="col">Exception (classification)</th><th scope="col">Explanation</th></tr></thead>
                    <tbody id="cp-exc-rows">${excRows}</tbody></table></div>
                <button type="button" class="btn btn-sm btn-secondary" onclick="CertifiedPayrollPage.addExceptionRow()">+ Add Exception</button>
                <div class="form-group" style="margin-top:8px;"><label for="cp-remarks">Remarks</label><textarea id="cp-remarks" name="remarks" rows="2" maxlength="2000">${escapeHtml(st.remarks)}</textarea></div>
                <div class="form-actions" style="justify-content:flex-start;"><button type="submit" class="btn btn-primary" data-write>Save Statement</button></div>
            </form>
        </section>`;
    },

    exceptionRowHtml(x, i) {
        return `<tr>
            <td><input name="x-${i}-classification" maxlength="120" aria-label="Exception ${i + 1}: classification" value="${escapeHtml(x.classification || '')}"></td>
            <td><input name="x-${i}-explanation" maxlength="1000" aria-label="Exception ${i + 1}: explanation" value="${escapeHtml(x.explanation || '')}"></td>
        </tr>`;
    },

    addExceptionRow() {
        const body = document.getElementById('cp-exc-rows');
        if (!body) return;
        body.insertAdjacentHTML('beforeend', CertifiedPayrollPage.exceptionRowHtml({}, body.rows.length));
    },

    // The statement form's values as the API takes them. Pure.
    statementPayload(v, jobId, week) {
        const exceptions = [];
        for (let i = 0; Object.prototype.hasOwnProperty.call(v, `x-${i}-classification`); i++) {
            const c = (v[`x-${i}-classification`] || '').trim();
            const x = (v[`x-${i}-explanation`] || '').trim();
            if (c || x) exceptions.push({ classification: c, explanation: x });
        }
        const out = {
            job_id: Number(jobId),
            week_ending: week,
            signer_name: v.signer_name || null,
            signer_title: v.signer_title || null,
            fringe_choice: v.fringe_choice || 'plans',
            exceptions,
            remarks: v.remarks || null,
        };
        if (v.payroll_number) out.payroll_number = Number(v.payroll_number);
        return out;
    },

    async saveStatement(e) {
        e.preventDefault();
        const rep = CertifiedPayrollPage._rep;
        if (!rep) return;
        const v = CertifiedPayrollPage._values(e.target);
        try {
            await API.put('/union/certified/report', CertifiedPayrollPage.statementPayload(v, rep.job_id, rep.week_ending));
            toast('Statement saved');
            CertifiedPayrollPage.showReport(null, rep.week_ending);
        } catch (err) { toast(err.message, 'error'); }
    },
};

window.CertifiedPayrollPage = CertifiedPayrollPage;
