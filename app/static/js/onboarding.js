/**
 * Onboarding — admin view of every employee's onboarding checklist
 * Feature 23: New-hire onboarding workflow
 */
const OnboardingPage = {
    _taskLabels: {
        w4:                    'Form W-4',
        i9_section1:           'I-9 Section 1 (Employee)',
        i9_section2:           'I-9 Section 2 (Employer)',
        everify:               'E-Verify',
        direct_deposit:        'Direct Deposit Auth',
        state_new_hire_report: 'State New-Hire Report',
        policy_acknowledgment: 'Policy Acknowledgment',
        emergency_contact:     'Emergency Contact',
    },

    _signableTasks: new Set(['w4', 'i9_section1', 'direct_deposit', 'policy_acknowledgment']),

    async render() {
        const emps = await API.get('/employees?active_only=false');

        // Fetch all checklists in parallel
        const checklists = await Promise.all(
            emps.map(emp => API.get(`/onboarding/${emp.id}`).catch(() => null))
        );

        // The list opens on the people still being onboarded: active
        // employees whose checklist is not finished, by name (#1828). The
        // Show choice brings back the finished, the inactive, or everyone.
        const rows = emps.map((emp, i) => {
            const cl = checklists[i];
            const complete = cl ? cl.complete : 0;
            const total = cl ? cl.total : 0;
            const done = total > 0 && complete >= total;
            return {
                id: emp.id, emp,
                name: `${emp.first_name || ''} ${emp.last_name || ''}`.trim(),
                complete, total,
                pct: cl ? cl.percent_complete : 0,
                show: emp.is_active === false ? 'inactive' : (done ? 'done' : 'todo'),
            };
        });
        return renderListPage({
            title: 'Onboarding Checklists',
            id: 'onboarding-list',
            empty: '<p>No employees found</p>',
            filter: {
                id: 'onboarding-show',
                key: 'show',
                label: 'Show',
                all: 'All employees',
                initial: 'todo',
                options: [['todo', 'Not finished'], ['done', 'Finished'], ['inactive', 'Inactive employees']],
            },
            noneText: 'No employees to show here. Choose another group under Show.',
            columns: [{ label: 'Name', key: 'name' }, { label: 'Complete', cls: 'amount', key: 'complete' }, { label: 'Total', cls: 'amount', key: 'total' },
                { label: '%', cls: 'amount', key: 'pct' }, 'Actions'],
            sort: { id: 'onboarding-list', column: 'name', direction: 'asc' },
            items: rows,
            row: r => `<tr data-id="${Number(r.id)}">
                <td><strong>${escapeHtml(r.emp.first_name)} ${escapeHtml(r.emp.last_name)}</strong></td>
                <td class="amount">${r.complete}</td>
                <td class="amount">${r.total}</td>
                <td class="amount">${r.pct}%</td>
                <td class="actions">
                    <button class="btn btn-sm btn-secondary" onclick="OnboardingPage.viewChecklist(${r.emp.id})">View Checklist</button>
                </td>
            </tr>`,
        });
    },

    async viewChecklist(empId) {
        let cl;
        try {
            cl = await API.get(`/onboarding/${empId}`);
        } catch {
            toast('Failed to load checklist', 'error');
            return;
        }

        // Save the default checklist the first time it is opened: until then
        // the API answers it unsaved, its tasks without ids (#662)
        if (!cl.tasks || cl.tasks.length === 0 || cl.tasks.some(t => t.id == null)) {
            try {
                cl = await API.post(`/onboarding/${empId}/seed`, {});
            } catch {
                toast('Failed to seed tasks', 'error');
                return;
            }
        }

        const tasks = cl.tasks || [];
        let rows = '';
        for (const t of tasks) {
            const label    = escapeHtml(this._taskLabels[t.task_type] || t.task_type);
            const isDone   = t.status === 'complete';
            const signable = this._signableTasks.has(t.task_type);
            const signedChk = signable
                ? `<label style="font-size:.85em;white-space:nowrap">
                       <input type="checkbox" ${t.signed ? 'checked' : ''} aria-label="Signed, ${label}"
                           onchange="OnboardingPage.signTask(${t.id}, this.checked, ${empId})">
                       Signed
                   </label>`
                : '';
            rows += `<tr>
                <td>${label}</td>
                <td>${statusBadge(t.status)}</td>
                <td>${signedChk}</td>
                <td class="actions">
                    <button class="btn btn-sm btn-primary" ${isDone ? 'disabled' : ''}
                        onclick="OnboardingPage.completeTask(${t.id}, ${empId})">
                        ${isDone ? 'Done' : 'Complete'}
                    </button>
                </td>
            </tr>`;
        }

        const html = `
            <div style="margin-bottom:.5rem">
                <strong>${escapeHtml(cl.employee_name || '')}</strong>
                &nbsp;—&nbsp;${cl.complete} / ${cl.total} tasks complete (${cl.percent_complete}%)
            </div>
            <div class="table-container">
                <table>
                    <thead><tr>
                        <th scope="col">Task</th><th scope="col">Status</th><th scope="col">Signed</th><th scope="col" class="actions">Actions</th>
                    </tr></thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>
            <div class="form-actions" style="margin-top:1rem">
                <button class="btn btn-secondary" onclick="OnboardingPage.downloadReport(${empId})">New-Hire Report PDF</button>
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`;

        openModal('Onboarding Checklist', html);
    },

    async completeTask(taskId, empId) {
        try {
            await API.post(`/onboarding/tasks/${taskId}/complete?completed_by=admin`, {});
            toast('Task marked complete');
            closeModal();
            await this.viewChecklist(empId);
        } catch (err) {
            toast(err.message || 'Failed to complete task', 'error');
        }
    },

    async signTask(taskId, signed, empId) {
        try {
            await API.put(`/onboarding/tasks/${taskId}`, { signed });
            toast(signed ? 'Task marked signed' : 'Signature removed');
            closeModal();
            await this.viewChecklist(empId);
        } catch (err) {
            toast(err.message || 'Failed to update task', 'error');
        }
    },

    downloadReport(empId) {
        // The New-Hire Report is this PDF. A second button showed the owner
        // the report's raw JSON, SSN digits included (2.18.0 gate, NEW-4);
        // GET /api/onboarding/{id}/new-hire-report stays for API clients.
        // Opened like an invoice PDF (the desktop shim shows it in the
        // native viewer); a fetched blob: window opened nothing on the Mac.
        window.open(`/api/onboarding/${empId}/new-hire-report/pdf`, '_blank');
    },
};
