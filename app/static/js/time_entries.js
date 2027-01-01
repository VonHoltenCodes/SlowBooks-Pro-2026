/**
 * Time Entries — admin view of employee time entries
 * Feature 17: Payroll basics
 */
const TimeEntriesPage = {
    async render() {
        const [entries, emps] = await Promise.all([
            API.get('/time-entries'),
            API.get('/employees?active_only=false'),
        ]);

        const empMap = {};
        for (const e of emps) {
            empMap[e.id] = `${e.first_name} ${e.last_name}`;
        }

        // Union Payroll (#1654): the classification each entry was worked in
        const union = typeof App !== 'undefined' && App.featureOn('union_payroll') && typeof UnionPage !== 'undefined';
        // an administrator, or a Bookkeeper who can run payroll (#2010)
        const admin = typeof App !== 'undefined' && (App.role === 'admin' || (typeof App.mayRunPayroll === 'function' && App.mayRunPayroll()));
        // what the office sets on a portal row (its hours stay the employee's)
        if (admin && entries.some(en => en.portal_entered)) await CostCodes.load();
        const coding = admin && (union || (typeof CostCodes !== 'undefined' && CostCodes.any()));
        // Employee Timesheets off: no button for a review nobody uses, but
        // time entered before it was turned off can still be reviewed
        const reviews = admin && (App.featureOn('portal_timesheets') || entries.some(en => en.portal_entered));
        const hrs = (v) => Number(v || 0).toFixed(2);
        // the employee filter sits in the heading row and keeps that
        // employee's entries on every page of the list (#1647)
        return renderListPage({
            title: 'Time Entries',
            headerHtml: `<button class="btn btn-primary" onclick="TimeEntriesPage.showForm()">+ Log Time</button>${reviews ? ' <button class="btn btn-secondary" onclick="TimeEntriesPage.weeklyPicker()">Weekly Review</button>' : ''}${admin ? ' <button class="btn btn-secondary" onclick="TimeEntriesPage.hoursReport()">Hours Report</button>' : ''}`,
            filter: {
                id: 'te-emp-filter',
                key: 'employee_id',
                label: 'Employee',
                all: 'All Employees',
                options: emps.map(e => [String(e.id), `${escapeHtml(e.first_name)} ${escapeHtml(e.last_name)}`]),
            },
            empty: '<p>No time entries found</p>',
            columns: [
                { label: 'Date', key: 'date' },
                'Employee',
                T('Customer'),
                T('Job'),
                'Work Type',
                { label: 'Regular Hrs', cls: 'amount', key: 'hours_regular' },
                { label: 'OT Hrs', cls: 'amount', key: 'hours_overtime' },
                { label: 'DT Hrs', cls: 'amount', key: 'hours_doubletime' },
                ...(union ? ['Classification'] : []),
                'Description',
                { label: 'Status', key: 'status' },
                'Actions'],
            sort: { id: 'te-list' },
            items: entries,
            row: en => {
                const empName = escapeHtml(empMap[en.employee_id] || `Employee ${en.employee_id}`);
                // A new entry is a draft; the employee portal submits one.
                // Either can be approved (only approved time is paid) or
                // rejected, until a pay run has paid it.
                const undecided = (en.status === 'draft' || en.status === 'submitted') && !en.pay_run_id;
                return `<tr data-id="${Number(en.id)}">
                    <td>${formatDate(en.date)}</td>
                    <td>${empName}</td>
                    <td>${escapeHtml(en.customer_name || "")}</td>
                    <td>${escapeHtml(en.job_name || en.customer_job || '')}${en.cost_code_label ? ` <span style="font-size:10px;color:var(--text-muted)">${escapeHtml(en.cost_code_label)}</span>` : ''}${en.service ? ` <span style="font-size:10px;color:var(--text-muted)">${escapeHtml(en.service)}${en.billing ? ` · ${escapeHtml(en.billing.replace('_', ' '))}` : ''}</span>` : ''}${en.job_cost_id ? ' <span class="badge" style="font-size:9px">posted</span>' : ''}</td>
                    <td>${escapeHtml(en.work_type_name || "")}${en.billable ? " · Billable" : ""}</td>
                    <td class="amount">${hrs(en.hours_regular)}</td>
                    <td class="amount">${hrs(en.hours_overtime)}</td>
                    <td class="amount">${hrs(en.hours_doubletime)}</td>
                    ${union ? `<td>${UnionPage.timeEntryClassCell(en)}</td>` : ''}
                    <td>${escapeHtml(en.notes || '')}</td>
                    <td>${statusBadge(en.status)}${en.pay_run_id ? ' <span class="badge" style="font-size:9px">paid</span>' : ''}${en.source ? ' <span class="badge" style="font-size:9px" title="Imported from QuickBooks; never paid by a pay run">QuickBooks</span>' : ''}</td>
                    <td class="actions">
                        ${en.portal_entered ? (admin ? rowAction('Review week', `TimeEntriesPage.reviewEntry(${Number(en.employee_id)}, '${en.date}')`) : '') : rowAction('Approve', `TimeEntriesPage.approve(${en.id})`, { cls: 'btn-primary', off: undecided ? '' : TimeEntriesPage.decidedWhy(en) })}
                        ${en.portal_entered ? (coding ? rowAction('Set coding', `TimeEntriesPage.showCoding(${Number(en.id)})`, { off: TimeEntriesPage.codingWhy(en) }) : '') : rowAction('Reject', `TimeEntriesPage.reject(${en.id})`, { off: undecided ? '' : TimeEntriesPage.decidedWhy(en) })}
                    </td>
                </tr>`;
            },
        });
    },

    // Why a row's Approve and Reject are unavailable, said on the grayed
    // buttons (#1647): a pay run paid it, or it is already decided.
    decidedWhy(en) {
        if (en.pay_run_id) return 'A pay run has paid this time';
        return en.status === 'approved' ? 'This time is already approved' : 'This time was rejected';
    },

    // Why a portal row's coding cannot be set, for the grayed button.
    codingWhy(en) {
        if (en.pay_run_id) return 'This time is on a pay run';
        return en.job_cost_id ? `This time is posted to its ${T('job')}` : '';
    },

    // An administrator's side of a portal row (#1805): the union or wage
    // determination classification and options it is paid by, and its cost
    // code. The form carries the row's employee, date and job unseen, as the
    // union fields read them from the Log Time form.
    async showCoding(id) {
        try {
            const [entries, emps] = await Promise.all([API.get('/time-entries'), API.get('/employees?active_only=false')]);
            const en = entries.find(e => e.id === id);
            if (!en) throw new Error('This time entry is no longer there');
            await CostCodes.load();
            const codeGroup = CostCodes.any() ? `<div class="form-group"><label for="te-coding-code">Cost Code</label><select id="te-coding-code" name="cost_code_id">${CostCodes.optionsHtml(en.cost_code_id)}</select></div>` : '';
            const unionGroup = typeof UnionPage !== 'undefined' ? await UnionPage.timeEntryFieldsHtml(emps) : '';
            const hours = [en.hours_regular, en.hours_overtime, en.hours_doubletime].reduce((n, h) => n + Number(h || 0), 0);
            openModal('Set Coding', `
                <form data-coding-only onsubmit="TimeEntriesPage.saveCoding(event, ${Number(en.id)})">
                    <p><strong>${escapeHtml(en.employee_name || '')}</strong> · ${formatDate(en.date)} · ${escapeHtml(en.job_name || en.customer_name || '')} · ${hours.toFixed(2)} hours</p>
                    <p>The hours, date, ${T('customer')} and ${T('job')} are the employee's. To correct those, return the week.</p>
                    <input type="hidden" name="employee_id" value="${Number(en.employee_id)}">
                    <input type="hidden" name="date" value="${escapeHtml(en.date)}">
                    <input type="hidden" name="job_id" value="${en.job_id ? Number(en.job_id) : ''}">
                    <div class="form-grid">${codeGroup}${unionGroup}</div>
                    <div class="form-actions">
                        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                        <button type="submit" class="btn btn-primary">Save Coding</button>
                    </div>
                </form>`);
            if (unionGroup) await UnionPage.timeEntryShow(en);
        } catch (err) { toast(err.message, 'error'); }
    },

    async saveCoding(e, id) {
        e.preventDefault();
        const form = Object.fromEntries(new FormData(e.target).entries());
        const data = typeof UnionPage !== 'undefined' ? UnionPage.timeEntryCodingPayload(form) : {};
        if ('cost_code_id' in form) data.cost_code_id = form.cost_code_id ? Number(form.cost_code_id) : null;
        try {
            await API.put(`/time-entries/${id}`, data);
            toast('Coding saved');
            closeModal();
            App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },

    async showForm() {
        const emps = await API.get('/employees?active_only=false');
        const [customers, items] = await Promise.all([API.get('/customers'), API.get('/items?active_only=true')]);
        const customersHtml = customers.filter(c => c.is_active).map(c => `<option value="${Number(c.id)}">${escapeHtml(c.full_name || c.name)}</option>`).join('');
        const itemsHtml = items.filter(i => i.is_active && ['service', 'labor'].includes(i.item_type)).map(i => `<option value="${Number(i.id)}">${escapeHtml(i.name)}</option>`).join('');
        const jobGroup = await jobFormGroupHtml(null);
        await CostCodes.load();
        const codeGroup = CostCodes.any() ? `<div class="form-group"><label>Cost Code</label><select name="cost_code_id">${CostCodes.optionsHtml(null)}</select></div>` : '';
        const empOptions = emps.map(e =>
            `<option value="${e.id}">${escapeHtml(e.first_name)} ${escapeHtml(e.last_name)}</option>`
        ).join('');
        // Union Payroll (#1654): the classification and the shift mark, shown
        // for an employee with a home local while the area is on
        const unionGroup = typeof UnionPage !== 'undefined' ? await UnionPage.timeEntryFieldsHtml(emps) : '';

        openModal('Log Time Entry', `
            <form onsubmit="TimeEntriesPage.save(event)">
                <div class="form-grid">
                    <div class="form-group"><label>Employee *</label>
                        <select name="employee_id" required${unionGroup ? ' onchange="UnionPage.timeEntryEmployeeChanged(this.value)"' : ''}>
                            <option value="">Select employee…</option>
                            ${empOptions}
                        </select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}"${unionGroup ? ' onchange="UnionPage.timeEntryContextChanged()"' : ''}></div>
                    <div class="form-group"><label>Regular Hours *</label>
                        <input name="regular_hours" type="number" step="0.01" min="0" required value="0"${unionGroup ? ' oninput="UnionPage.timeEntrySplitTyped(this)"' : ''}></div>
                    <div class="form-group"><label>Overtime Hours</label>
                        <input name="overtime_hours" type="number" step="0.01" min="0" value="0"${unionGroup ? ' oninput="UnionPage.timeEntrySplitTyped(this)"' : ''}></div>
                    <div class="form-group"><label>Double-Time Hours</label>
                        <input name="doubletime_hours" type="number" step="0.01" min="0" value="0"${unionGroup ? ' oninput="UnionPage.timeEntrySplitTyped(this)"' : ''}></div>
                    <div class="form-group"><label>Clock In (optional)</label>
                        <input name="clock_in" type="time" oninput="TimeEntriesPage._hoursFromClock(this.form)"></div>
                    <div class="form-group"><label>Clock Out (optional) ${hint('Clock times work out Regular Hours', 'Clock Out')}</label>
                        <input name="clock_out" type="time" oninput="TimeEntriesPage._hoursFromClock(this.form)"></div>
                    <div class="form-group"><label>Break (minutes)</label>
                        <input name="break_minutes" type="number" min="0" value="0" oninput="TimeEntriesPage._hoursFromClock(this.form)"></div>
                    <div class="form-group"><label>${T('Customer')}</label><select name="customer_id"><option value="">Internal / unspecified</option>${customersHtml}</select></div>
                    <div class="form-group"><label>Work type</label><select name="work_type_id"><option value="">Unspecified</option>${itemsHtml}</select></div>
                    <div class="form-group"><label><input type="checkbox" name="billable"> Billable</label></div>
                    ${jobGroup}${codeGroup}${unionGroup}
                </div>
                <div class="form-group"><label>Description</label>
                    <textarea name="description" rows="3" style="width:100%;box-sizing:border-box;"></textarea></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Time Entry</button>
                </div>
            </form>`);
    },

    // Clock In / Clock Out less the break fill Regular Hours. The entry
    // stores hours, not clock times, so the times themselves are not sent.
    _hoursFromClock(form) {
        const minutes = (v) => {
            const m = /^(\d{1,2}):(\d{2})/.exec(v || '');
            return m ? Number(m[1]) * 60 + Number(m[2]) : null;
        };
        const start = minutes(form.clock_in.value);
        const end = minutes(form.clock_out.value);
        if (start === null || end === null) return;
        let worked = end - start;
        if (worked <= 0) worked += 24 * 60; // a shift that runs past midnight
        worked -= parseFloat(form.break_minutes.value) || 0;
        form.regular_hours.value = (Math.max(0, worked) / 60).toFixed(2);
    },

    async approve(id) {
        try {
            // The approver is recorded from the signed-in user server-side
            //; no name is sent from here.
            await API.post(`/time-entries/${id}/approve`, {});
            toast('Time entry approved');
            App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },

    async reject(id) {
        try {
            await API.post(`/time-entries/${id}/reject`, {});
            toast('Time entry rejected');
            App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },

    async save(e) {
        e.preventDefault();
        const data = Object.fromEntries(new FormData(e.target).entries());
        data.employee_id = parseInt(data.employee_id) || 0;
        // The API's field names differ from the form's (hours_regular etc.)
        data.hours_regular = parseFloat(data.regular_hours) || 0;
        data.hours_overtime = parseFloat(data.overtime_hours) || 0;
        data.hours_doubletime = parseFloat(data.doubletime_hours) || 0;
        delete data.regular_hours; delete data.overtime_hours; delete data.doubletime_hours;
        data.notes = data.description || null; delete data.description;
        data.job_id = data.job_id ? parseInt(data.job_id) : null;
        data.customer_id = data.customer_id ? Number(data.customer_id) : null;
        data.work_type_id = data.work_type_id ? Number(data.work_type_id) : null;
        data.billable = e.target.billable.checked;
        data.cost_code_id = data.cost_code_id ? parseInt(data.cost_code_id) : null;
        // The clock times have already worked out Regular Hours on the form
        // (_hoursFromClock); an entry stores hours only, and the API refuses
        // fields it does not know.
        delete data.break_minutes; delete data.clock_in; delete data.clock_out;
        if (typeof UnionPage !== 'undefined') UnionPage.timeEntryPayload(data);
        try {
            await API.post('/time-entries', data);
            toast('Time entry logged');
            closeModal();
            App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },

    weekOf(day) {
        const d = new Date(day + 'T12:00:00Z');
        d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
        return d.toISOString().slice(0, 10);
    },

    async weeklyPicker() {
        const employees = await API.get('/employees?active_only=false');
        openModal('Weekly Review', `<form onsubmit="event.preventDefault(); TimeEntriesPage.reviewEntry(Number(this.employee.value), this.week.value)">
            <div class="form-group"><label>Employee</label><select name="employee" required>${employees.map(e => `<option value="${Number(e.id)}">${escapeHtml(e.first_name + ' ' + e.last_name)}</option>`).join('')}</select></div>
            <div class="form-group"><label>Week beginning</label><input type="date" name="week" required value="${this.weekOf(todayISO())}"></div>
            <button type="submit" class="btn btn-primary">Open week</button></form>`);
    },

    async reviewEntry(employee, day) {
        const week = this.weekOf(day);
        try {
            const sheet = await API.get(`/time-entries/weekly?employee_id=${employee}&week=${week}`);
            this.reviewing = {employee_id: employee, week, version: sheet.version};
            openModal('Weekly Review', `<p><strong>${escapeHtml(sheet.employee_name)}</strong> · Week beginning ${escapeHtml(week)} · ${escapeHtml(sheet.total)} total native hours</p>
                <div style="overflow-x:auto"><table class="data-table"><thead><tr><th scope="col">Date</th><th scope="col">${T('Customer')}</th><th scope="col">${T('Job')}</th><th scope="col">Work type</th><th scope="col">Hours</th><th scope="col">Billable</th><th scope="col">Description</th><th scope="col">Status</th></tr></thead><tbody>${sheet.entries.map(e => `<tr><td>${escapeHtml(e.date)}</td><td>${escapeHtml(e.customer_name || 'Internal / unspecified')}</td><td>${escapeHtml(e.job_name || '')}</td><td>${escapeHtml(e.work_type_name || '')}</td><td>${escapeHtml(e.hours)}</td><td>${e.billable ? 'Yes' : 'No'}</td><td>${escapeHtml(e.notes || '')}</td><td>${escapeHtml(e.status)}${e.historical ? ' (history)' : ''}${e.locked ? ' (locked)' : ''}${e.return_reason ? ': ' + escapeHtml(e.return_reason) : ''}</td></tr>`).join('')}</tbody></table></div>
                ${this.reviewActionsHtml(sheet.entries)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // What an administrator can do with the week, as the server allows it
    // (review_week): approve a submitted one, return a submitted or an
    // approved one until its time is paid or posted to a job. Pure.
    reviewActionsHtml(entries) {
        const portal = entries.filter(e => e.portal_entered);
        if (!portal.length) return '<p>The employee entered no time in the portal this week.</p>';
        const unfinished = portal.every(e => !e.locked && ['draft', 'rejected'].includes(e.status));
        if (!unfinished && entries.some(e => e.locked)) return `<p>Time in this week is paid or posted to a ${T('job')}, so the week cannot change. To correct it, first void the pay run (or discard its draft) or the ${T('job')} cost entry.</p>`;
        const all = (...statuses) => portal.every(e => statuses.includes(e.status));
        if (unfinished) return '<p>The employee has not submitted this week. Delete it if nobody will finish it, such as the draft of an employee who left.</p><button class="btn btn-danger" data-destructive onclick="TimeEntriesPage.deleteWeek()">Delete week</button>';
        if (!all('submitted', 'approved')) return '<p>The employee has not submitted this week.</p>';
        const approve = all('submitted');
        return `<p>${approve ? 'Verify the hours and applicable overtime rules before approving; approval uses existing overtime and union rules.' : 'This week is approved. Return it if the employee needs to correct it; it is then submitted and approved again.'}</p>
            <div class="form-group"><label for="ts-return-reason">Reason for return</label><textarea id="ts-return-reason" maxlength="2000"></textarea></div>
            ${approve ? '<button class="btn btn-primary" onclick="TimeEntriesPage.decideWeek(true)">Approve week</button> ' : ''}<button class="btn btn-secondary" onclick="TimeEntriesPage.decideWeek(false)">Return week</button>`;
    },

    async decideWeek(approve) {
        try {
            await API.post('/time-entries/weekly/review', {...this.reviewing, approve, reason: document.getElementById('ts-return-reason').value});
            toast(approve ? 'Week approved' : 'Week returned'); closeModal(); App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteWeek() {
        const { employee_id, week, version } = this.reviewing;
        if (!(await askConfirm('Delete the time this employee entered for the week? Time the office entered stays.', { danger: true }))) return;
        try {
            await API.del('/time-entries/weekly?' + new URLSearchParams({ employee_id, week, version }));
            toast('Week deleted'); closeModal(); App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },

    hoursReport() {
        openModal('Time Hours Report', `<form onsubmit="event.preventDefault(); TimeEntriesPage.loadHoursReport(this)">
            <div class="form-grid"><div class="form-group"><label>Start</label><input name="start" type="date" value="${this.weekOf(todayISO())}" required></div><div class="form-group"><label>End</label><input name="end" type="date" value="${todayISO()}" required></div><div class="form-group"><label>Status</label><select name="status"><option value="">All</option><option value="approved">Approved</option><option value="submitted">Submitted</option><option value="draft">Draft</option><option value="rejected">Returned</option></select></div></div>
            <button class="btn btn-primary" type="submit">Run report</button></form><div id="ts-hours-results"></div>`);
    },

    async loadHoursReport(form) {
        const params = new URLSearchParams(new FormData(form)); if (!params.get('status')) params.delete('status');
        try {
            const rows = await API.get('/time-entries/hours-report?' + params.toString());
            document.getElementById('ts-hours-results').innerHTML = `<p><a class="btn btn-secondary" href="/api/time-entries/hours-report?${escapeHtml(params.toString())}&amp;csv_export=true" target="_blank">Save CSV</a></p><div style="overflow-x:auto"><table class="data-table"><thead><tr><th scope="col">Employee</th><th scope="col">${T('Customer')}</th><th scope="col">Work type</th><th scope="col">Status</th><th scope="col">Hours</th><th scope="col">Billable</th><th scope="col">Nonbillable</th></tr></thead><tbody>${rows.map(r => `<tr><td>${escapeHtml(r.employee_name)}</td><td>${escapeHtml(r.customer_name || 'Internal / unspecified')}</td><td>${escapeHtml(r.work_type_name || '')}</td><td>${escapeHtml(r.status)}${r.historical ? ' (history)' : ''}</td><td>${escapeHtml(r.hours)}</td><td>${escapeHtml(r.billable_hours)}</td><td>${escapeHtml(r.nonbillable_hours)}</td></tr>`).join('')}</tbody></table></div>`;
        } catch (err) { toast(err.message, 'error'); }
    },

    async postToJob(id) {
        try {
            const r = await API.post(`/time-entries/${id}/post-to-job`, {});
            toastPosted(`${r.number} posted: ${formatCurrency(r.total)}`);
            App.navigate('#/hr/time-entries');
        } catch (err) { toast(err.message, 'error'); }
    },
};
