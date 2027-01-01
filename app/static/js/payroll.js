/**
 * Payroll — pay runs and pay stubs
 * Feature 17: Process payroll with withholding calculations
 */
const PayrollPage = {
    // An S corporation (#488 / #557): the owner's pay is W-2 wages here,
    // before any distribution; the sentence is TaxPage's, shown once.
    _sCorpNote() {
        const entity = (typeof App !== 'undefined' && App.settings && App.settings.entity) || {};
        if (entity.return_form !== 'Form 1120-S' || typeof TaxPage === 'undefined') return '';
        return `<div style="font-size:10px;color:var(--text-muted);margin-bottom:12px;">${escapeHtml(TaxPage.S_CORP_NOTE)}</div>`;
    },

    async render() {
        // every pay run, the first page at once (#1647)
        const source = await listSource('/payroll');
        const runs = source.rows;
        let html = `
            <div class="page-header">
                <h2>Payroll</h2>
                <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                    <a href="/api/payroll/opening-ytd/template" download style="font-size:12px">Opening balance template</a>
                    <a class="btn btn-secondary" href="#/payroll/register">Payroll Register</a>
                    <button class="btn btn-secondary" onclick="PayrollPage.showOpeningImport()">Import opening balances</button>
                    <button class="btn btn-primary" onclick="PayrollPage.showRunForm()">+ New Pay Run</button>
                </div>
            </div>
            <div style="background:#fef3c7;border:1px solid #fbbf24;padding:6px 10px;margin-bottom:12px;font-size:10px;color:#92400e;">
                <strong>Disclaimer:</strong> Tax calculations are approximate. Verify with a tax professional before filing.
            </div>${PayrollPage._sCorpNote()}${typeof StubEmails !== 'undefined' ? await StubEmails.pageNote() : ''}`;

        if (runs.length === 0) {
            html += '<div class="empty-state"><p>No payroll runs yet</p></div>';
        } else {
            html += listViewHtml({
                id: 'payroll-list',
                columns: [
                    { label: 'Period', key: 'period_start' },
                    { label: 'Pay Date', key: 'pay_date' },
                    { label: 'Status', key: 'status' },
                    { label: 'Gross', cls: 'amount', key: 'total_gross' },
                    { label: 'Taxes', cls: 'amount', key: 'total_taxes' },
                    { label: 'Net', cls: 'amount', key: 'total_net' },
                    'Actions'],
                sort: { id: 'payroll-list' },
                items: runs,
                source,
                row: r => `<tr data-id="${Number(r.id)}">
                    <td>${formatDate(r.period_start)} - ${formatDate(r.period_end)}</td>
                    <td>${formatDate(r.pay_date)}</td>
                    <td>${statusBadge(r.status)}${r.status === 'draft' && r.stale_reason
                        ? ` <span style="color:var(--text-warning);font-size:11px" title="${escapeHtml(r.stale_reason)}">figured before its year-to-date changed: process as figured, or discard it</span>` : ''}${PayrollPage._tablesBadge(r)}</td>
                    <td class="amount">${formatCurrency(r.total_gross)}</td>
                    <td class="amount">${formatCurrency(r.total_taxes)}</td>
                    <td class="amount">${formatCurrency(r.total_net)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="PayrollPage.view(${r.id})">View</button>
                        ${rowAction('Process', `PayrollPage.process(${r.id})`, { cls: 'btn-primary', off: PayrollPage.rowOff(r, 'process') })}
                        ${rowAction('Discard draft', `PayrollPage.discard(${r.id})`, { cls: 'btn-danger', attrs: 'title="Delete this draft and its stubs, and undo what creating it changed"', off: PayrollPage.rowOff(r, 'discard') })}
                        ${rowAction('Void', `PayrollPage.void(${r.id})`, { attrs: 'data-destructive', off: PayrollPage.rowOff(r, 'void') })}
                    </td>
                </tr>`,
            });
        }
        return html;
    },

    // Why a row's Process, Discard draft or Void ('process', 'discard',
    // 'void') is unavailable ('' when it is not), said on the grayed button
    // (#1647).
    rowOff(r, action) {
        const needs = action === 'void' ? 'processed' : 'draft';
        if (r.status === needs) return '';
        if (r.status === 'void') return action === 'void' ? 'This pay run is already void' : 'This pay run is void';
        if (action === 'process') return 'This pay run is already processed';
        return action === 'discard' ? 'A processed pay run is voided, not discarded' : 'A draft pay run is discarded, not voided';
    },

    // A run figured with another year's tables says so in the list: by a
    // person's choice when the run was made (#1590), or because a state had
    // no tables of the pay date's year (a December 2025 run). Its title is
    // the run's own sentence, the choice first.
    _tablesBadge(r) {
        const said = [...(r.tables_choice || []), ...(r.warnings || [])];
        if (!said.length) return '';
        return ` <span style="color:var(--text-warning);font-size:11px" title="${escapeHtml(said.join(' '))}">figured with another year's tables</span>`;
    },

    // ---- Opening YTD import (#433) ----------------------------------------
    // Every employee's opening balance from one CSV, the template. A dry
    // run first shows the plan (rows, notes, errors); Apply posts the same
    // file again.
    showOpeningImport() {
        openModal('Import opening balances', `
            <form onsubmit="PayrollPage.previewOpeningImport(event)">
                <div class="form-group"><label>File ${hint(`What each employee was paid this year before the first SlowBooks Pro pay run: the
                    <a href="/api/payroll/opening-ytd/template" download>SlowBooks Pro template</a>
                    (one row per employee; a second state on a row with only the state columns).
                    A row with an Employee number is matched by that number; one without, by the name.
                    No journal entry is made.`, 'File')}</label>
                    <input type="file" name="file" accept=".csv,.txt" required></div>
                <div class="form-group"><label>Reason (only to correct an employee whose balance is locked by a processed pay run)</label>
                    <input name="reason" maxlength="300"></div>
                <div id="opening-import-preview"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Preview</button>
                    <button type="button" class="btn btn-primary" id="opening-import-apply" hidden
                        onclick="PayrollPage.applyOpeningImport()">Apply</button>
                </div>
            </form>`);
    },

    async _postOpeningImport(form, dryRun) {
        const fd = new FormData();
        fd.append('file', form.file.files[0]);
        const q = new URLSearchParams({ dry_run: dryRun ? '1' : '0' });
        if (form.reason.value.trim()) q.append('reason', form.reason.value.trim());
        const resp = await API.fetch(`/api/payroll/opening-ytd/import?${q.toString()}`,
            { method: 'POST', body: fd, headers: { 'X-Slowbooks-Desktop': '1' } });
        if (!resp.ok) throw new Error(await API.responseError(resp, 'Import failed'));
        return resp.json();
    },

    _renderOpeningPlan(plan) {
        const label = { create: 'Create', replace: 'Replace', error: 'Error' };
        const rows = plan.rows.map(r => `<tr>
            <td>${label[r.action] || escapeHtml(r.action)}</td>
            <td>${escapeHtml(r.employee || '')}</td>
            <td>${escapeHtml(r.as_of || '')}</td>
            <td class="amount">${formatCurrency(r.gross)}</td>
            <td class="amount">${formatCurrency(r.federal_tax)}</td>
            <td class="amount">${formatCurrency(r.net)}</td>
            <td style="font-size:11px;color:${r.action === 'error' ? 'var(--danger)' : 'var(--text-muted)'};">${escapeHtml(r.note || '')}</td>
        </tr>`).join('');
        const errs = [...(plan.errors || []), ...(plan.warnings || [])].map(x => `<li>${escapeHtml(x)}</li>`).join('');
        const c = plan.counts || {};
        return `
            <p style="margin:8px 0;"><strong>${c.create || 0} to create, ${c.replace || 0} to replace, ${c.error || 0} with errors.</strong>
            ${plan.dry_run ? 'Nothing has been written yet.' : `${plan.applied} written.`}</p>
            ${errs ? `<ul style="color:var(--danger);font-size:11px;margin:0 0 8px 16px;">${errs}</ul>` : ''}
            <div class="table-container" style="max-height:320px;overflow:auto;"><table>
                <thead><tr><th scope="col">Action</th><th scope="col">Employee</th><th scope="col">As of</th><th scope="col" class="amount">Gross</th><th scope="col" class="amount">Federal</th><th scope="col" class="amount">Net</th><th scope="col">Note</th></tr></thead>
                <tbody>${rows}</tbody></table></div>`;
    },

    async previewOpeningImport(e) {
        e.preventDefault();
        const form = e.target;
        PayrollPage._openingImportForm = form;
        const box = $('#opening-import-preview');
        box.innerHTML = '<p class="hint">Reading the file…</p>';
        try {
            const plan = await PayrollPage._postOpeningImport(form, true);
            box.innerHTML = PayrollPage._renderOpeningPlan(plan);
            const writes = (plan.counts.create || 0) + (plan.counts.replace || 0);
            const apply = $('#opening-import-apply');
            apply.hidden = writes === 0 || (plan.errors || []).length > 0;
            apply.textContent = `Apply ${writes} opening balance${writes === 1 ? '' : 's'}`;
        } catch (err) {
            box.innerHTML = `<p style="color:var(--danger);">${escapeHtml(err.message)}</p>`;
        }
    },

    async applyOpeningImport() {
        const form = PayrollPage._openingImportForm;
        if (!form) return;
        try {
            const plan = await PayrollPage._postOpeningImport(form, false);
            $('#opening-import-preview').innerHTML = PayrollPage._renderOpeningPlan(plan);
            $('#opening-import-apply').hidden = true;
            toast(`${plan.applied} opening balance${plan.applied === 1 ? '' : 's'} imported`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // What an hourly employee's Hours box starts at on a new pay run
    // (#1966): the company's "Hours on a new pay run" (Settings, Pay Runs).
    // Never set, 80 as it always was; saved empty, the box starts empty and
    // the hours are typed. A value that is not hours from 0 to 744 is 80.
    _startingHours(settings) {
        const raw = (settings || {}).pay_run_default_hours;
        if (raw === undefined || raw === null) return '80';
        const text = String(raw).trim();
        if (text === '') return '';
        const n = Number(text);
        return Number.isFinite(n) && n >= 0 && n <= 744 ? String(n) : '80';
    },

    async showRunForm() {
        const emps = await API.get('/employees?active_only=true');
        if (emps.length === 0) {
            toast('Add employees first', 'error');
            return;
        }
        // read fresh, so a change saved in Settings a moment ago counts; the
        // window's own copy if the read fails
        const known = (typeof App !== 'undefined' && App.settings) || {};
        const startHours = PayrollPage._startingHours(await API.get('/settings').catch(() => known));

        // the company's own pay items, when it has set any up (#1690)
        const otherPay = typeof EarningsTypesPage !== 'undefined';
        if (otherPay) await EarningsTypesPage.loadForRun(emps);

        let empRows = emps.map(e => `
            <tr data-emp-row="${e.id}">
                <td><input type="checkbox" class="pr-check" data-emp="${e.id}" checked onchange="PayrollPage._clearPriorTables()" aria-label="Pay ${escapeHtml(e.first_name)} ${escapeHtml(e.last_name)}"></td>
                <td>${escapeHtml(e.first_name)} ${escapeHtml(e.last_name)}</td>
                <td>${e.pay_type}</td>
                <td class="amount">${formatCurrency(e.pay_rate)}${e.pay_type==='hourly'?'/hr':'/yr'}</td>
                <td><input type="number" step="any" class="pr-hours" data-emp="${e.id}" value="${e.pay_type==='hourly'?escapeHtml(startHours):'0'}" style="width:60px;"></td>
                <td class="pr-te-summary" data-emp="${e.id}" style="font-size:12px;color:var(--text-muted);">—</td>
            </tr>`).join('');

        openModal('New Pay Run', `
            <form onsubmit="PayrollPage.createRun(event)">
                <div class="form-grid">
                    <div class="form-group"><label>Period Start *</label>
                        <input name="period_start" type="date" required value="${todayISO()}" onchange="PayrollPage._refreshTimeEntryPreview()"></div>
                    <div class="form-group"><label>Period End *</label>
                        <input name="period_end" type="date" required onchange="PayrollPage._refreshTimeEntryPreview()"></div>
                    <div class="form-group"><label>Pay Date *</label>
                        <input name="pay_date" type="date" required onchange="PayrollPage._clearPriorTables()"></div>
                </div>
                <label style="display:flex;align-items:center;gap:8px;margin:8px 0 12px;font-size:13px;">
                    <input type="checkbox" id="pr-use-time-entries" onchange="PayrollPage._toggleTimeEntryMode()">
                    Use approved time entries for hourly employees (auto-fill hours from approved + unpaid entries in this period)
                </label>
                <h3 style="margin:12px 0 8px;font-size:14px;">Employee Hours</h3>
                <div class="table-container"><table>
                    <thead><tr><th scope="col" style="width:30px;"></th><th scope="col">Employee</th><th scope="col">Type</th><th scope="col" class="amount">Rate</th><th scope="col">Hours</th><th scope="col">Time Entries</th></tr></thead>
                    <tbody>${empRows}</tbody>
                </table></div>
                ${otherPay ? EarningsTypesPage.runFormHtml() : ''}
                <div id="pr-prior-tables" hidden></div>
                <div id="pr-error" role="alert" style="color:var(--danger);font-size:12px;margin-top:8px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Calculate Payroll</button>
                </div>
            </form>`);
    },

    async _refreshTimeEntryPreview() {
        const start = $('[name="period_start"]').value;
        const end = $('[name="period_end"]').value;
        if (!start || !end) return;
        try {
            const summary = await API.get(`/time-entries/summary?period_start=${start}&period_end=${end}`);
            const byEmp = {};
            for (const row of summary) byEmp[row.employee_id] = row;
            $$('.pr-te-summary').forEach(cell => {
                const empId = parseInt(cell.dataset.emp);
                const row = byEmp[empId];
                if (row) {
                    // Time still waiting for approval is not paid by this
                    // run: say so before the run is calculated.
                    const waiting = row.pending_count
                        ? ` · ${row.pending_count} not approved (${row.pending_hours.toFixed(1)} hrs, not paid)`
                        : '';
                    cell.textContent = `${row.total.toFixed(1)} hrs (${row.entry_count} entries)${waiting}`;
                    cell.style.color = row.pending_count ? 'var(--text-danger)' : 'var(--qb-navy)';
                    cell.style.fontWeight = '600';
                } else {
                    cell.textContent = '—';
                    cell.style.color = 'var(--text-muted)';
                    cell.style.fontWeight = 'normal';
                }
            });
        } catch (_) { /* preview is best-effort; ignore errors */ }
    },

    // A state with no tables of the pay date's year (#1590): the run is
    // refused until a person ticks to figure it with the newest tables
    // SlowBooks Pro keeps for it. The tick is shown only after the refusal,
    // names each state and year, and starts unticked; changing the pay date
    // or who is paid takes it away again, so it always names the run saved.
    _listed(names) {
        return names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
    },

    _priorTablesWords(year, states) {
        // a state that has published figures of the run's year comes last,
        // with the words that say they are used (#1392), as in the refusal
        const words = [];
        for (const published of [false, true]) {
            const byYear = {};
            for (const s of states) {
                if (!!s.published === published) (byYear[s.year] = byYear[s.year] || []).push(s.name);
            }
            for (const y of Object.keys(byYear).sort()) {
                const its = byYear[y].length === 1 ? 'its' : 'their';
                words.push(`${PayrollPage._listed(byYear[y])} with ${its} ${y} tables`
                    + (published ? `, using ${its} published ${year} figures in place of the matching ${y} ones` : ''));
            }
        }
        return words.join(', and ');
    },

    _showPriorTables(year, states) {
        const box = $('#pr-prior-tables');
        if (!box || !states || !states.length) return;
        const names = PayrollPage._listed(states.map(s => s.name));
        const words = PayrollPage._priorTablesWords(year, states);
        // what such a run leaves out although the state has published it (#1392)
        const leftOut = states.filter(s => s.not_figured)
            .map(s => `<p style="margin:0 0 6px">${escapeHtml(s.not_figured)}</p>`).join('');
        box.className = 'card note--caution';
        box.setAttribute('role', 'note');
        box.style.cssText = 'padding:10px 12px;margin:8px 0;font-size:12px;';
        box.innerHTML = `
            <p style="margin:0 0 6px">SlowBooks Pro does not yet have ${escapeHtml(String(year))} payroll tables for ${escapeHtml(names)}.
            To run payroll now, figure ${escapeHtml(words)}; federal taxes stay ${escapeHtml(String(year))}'s. The choice is recorded on the run and in the audit log.</p>
            ${leftOut}
            <label style="display:flex;align-items:center;gap:8px;">
                <input type="checkbox" id="pr-prior-state-tables">
                Figure ${escapeHtml(words)}
            </label>`;
        box.hidden = false;
    },

    _clearPriorTables() {
        const box = $('#pr-prior-tables');
        if (!box || box.hidden) return;
        box.hidden = true;
        box.innerHTML = '';
        // the red refusal under the table was the card's reason: it goes
        // with the card, not at the next Calculate
        const err = $('#pr-error');
        if (err) err.textContent = '';
    },

    _toggleTimeEntryMode() {
        const useTE = $('#pr-use-time-entries').checked;
        $$('.pr-hours').forEach(inp => {
            inp.disabled = useTE;
            inp.style.background = useTE ? 'var(--gray-100)' : '';
        });
        if (useTE) PayrollPage._refreshTimeEntryPreview();
    },

    async createRun(e) {
        e.preventDefault();
        const form = e.target;
        const useTE = $('#pr-use-time-entries')?.checked || false;
        const stubs = [];
        $$('.pr-check:checked').forEach(cb => {
            const empId = parseInt(cb.dataset.emp);
            const hours = parseFloat($(`.pr-hours[data-emp="${empId}"]`).value) || 0;
            const stub = { employee_id: empId, hours };
            if (useTE) stub.use_time_entries = true;
            stubs.push(stub);
        });
        if (stubs.length === 0) { toast('Select employees', 'error'); return; }
        if (typeof EarningsTypesPage !== 'undefined') {
            try {
                const lines = EarningsTypesPage.runLines(stubs.map(s => s.employee_id));
                for (const stub of stubs) if (lines[stub.employee_id]) stub.earnings = lines[stub.employee_id];
            } catch (err) {
                const box = $('#pr-error');
                if (box) box.textContent = err.message;
                toast(err.message, 'error');
                return;
            }
        }
        const body = {
            period_start: form.period_start.value,
            period_end: form.period_end.value,
            pay_date: form.pay_date.value,
            stubs,
        };
        if ($('#pr-prior-state-tables')?.checked) body.use_prior_state_tables = true;

        try {
            const run = await API.post('/payroll', body);
            toast('Pay run created');
            closeModal();
            App.navigate('#/payroll');
            // Time left unapproved in the period was not paid, the pay
            // date's year has no Social Security wage base here, or a state
            // was figured with an earlier year's tables by the choice just
            // made (#1590, said first and once); a toast is gone before it
            // can be read, so this waits to be closed.
            const said = [...(run.tables_choice || []), ...(run.warnings || [])];
            if (said.length) {
                openModal('Pay run created: read this before processing', `
                    <ul>${said.map(w => `<li>${escapeHtml(w)}</li>`).join('')}</ul>
                    <div class="form-actions"><button class="btn btn-primary" onclick="closeModal()">OK</button></div>`);
            }
        } catch (err) {
            // A refused run names every employee it could not pay; keep that
            // on the open form, where the fix (untick, or approve time) is.
            const box = $('#pr-error');
            if (box) box.textContent = err.message;
            // no tables of the year for a state: offer the tick (#1590)
            const prior = err.body && err.body.prior_state_tables;
            if (prior && prior.length && !$('#pr-prior-state-tables')) {
                PayrollPage._showPriorTables(err.body.pay_date_year, prior);
            }
            // the card and the sentence sit at the foot of a tall form: bring
            // the sentence (the card is just above it) into view
            if (box && err.message && typeof box.scrollIntoView === 'function') {
                box.scrollIntoView({ block: 'nearest' });
            }
            toast(err.message, 'error');
        }
    },

    async view(id) {
        const run = await API.get(`/payroll/${id}`);
        const benefitCell = (s) => {
            const b = s.benefits || [];
            if (!b.length) return '—';
            return b.map(x => `${escapeHtml(String(x.code || '').startsWith('UNION-F') && x.name ? x.name : x.code)} ${formatCurrency(x.employee_amount)}${x.employer_amount ? ` <span style="color:var(--gray-400)">(+${formatCurrency(x.employer_amount)} ER)</span>` : ''}`).join('<br>');
        };
        // Every amount between Gross and Net has a column, so a row adds up:
        // "Other" is what is withheld besides income tax, SS and Medicare
        // (Oregon's transit tax, disability and family-leave premiums) plus
        // garnishments; reimbursements get a column when the run has any.
        const anyReimb = run.stubs.some(s => s.reimbursements);
        // Each Stub PDF names its employee, and the Employee column stays in
        // view while the table scrolls sideways: the dialog opened scrolled
        // to the first Stub PDF, with no name in sight (2.18.0 gate, macbase1
        // NEW-3).
        const who = (s) => s.employee_name || `Employee ${s.employee_id}`;
        // the run's own sentences (which paid-leave employer share applied
        // by the setting, #825) are said once above, not again per stub
        const runNotes = new Set(run.notes || []);
        const stubNotes = (r) => r.stubs.flatMap(s => (s.notes || []).filter(n => !runNotes.has(n)).map(n => [s, n]));
        let rows = run.stubs.map(s => `
            <tr>
                <td>${escapeHtml(who(s))}</td>
                <td class="amount">${s.hours}</td>
                <td class="amount">${formatCurrency(s.gross_pay)}</td>
                <td class="amount">${formatCurrency(s.federal_tax)}</td>
                <td class="amount">${formatCurrency(s.state_tax)}</td>
                <td class="amount">${formatCurrency(s.ss_tax)}</td>
                <td class="amount">${formatCurrency(s.medicare_tax)}</td>
                <td class="amount" title="${escapeHtml(`State and local taxes besides state income tax ${formatCurrency(s.state_other_employee || 0)} · Garnishments ${formatCurrency(s.garnishments || 0)}`)}">${formatCurrency((s.state_other_employee || 0) + (s.garnishments || 0))}</td>
                <td style="font-size:12px;">${benefitCell(s)}</td>
                <td class="amount">${formatCurrency((s.pretax_deductions || 0) + (s.posttax_deductions || 0))}</td>
                ${anyReimb ? `<td class="amount">${formatCurrency(s.reimbursements || 0)}</td>` : ''}
                <td class="amount" style="font-weight:700;">${formatCurrency(s.net_pay)}</td>
                <td>${s.direct_deposit ? 'Direct deposit' : 'Check'}</td>
                <td class="actions"><button class="btn btn-sm btn-secondary" aria-label="${escapeHtml(`Stub PDF — ${who(s)}`)}" title="Printable pay stub (PDF)" onclick="window.open('/api/payroll/${run.id}/paystub/${s.id}','_blank')">Stub PDF — ${escapeHtml(who(s))}</button></td>
            </tr>`).join('');

        openModal(`Pay Run: ${run.period_start} to ${run.period_end}`, `
            <div class="table-container table-container--scroll"><table class="pay-run-table">
                <thead><tr><th scope="col">Employee</th><th scope="col" class="amount">Hours</th><th scope="col" class="amount">Gross</th>
                <th scope="col" class="amount">Fed</th><th scope="col" class="amount">State</th><th scope="col" class="amount">SS</th>
                <th scope="col" class="amount">Med</th><th scope="col" class="amount">Other ${hint(`Other: state and local taxes withheld besides state income tax (disability, family leave, transit, local taxes) and garnishments. Gross − Fed − State − SS − Med − Other − Deductions${anyReimb ? ' + Reimb.' : ''} = Net.`, 'Other')}</th><th scope="col">Benefits (EE, +ER)</th><th scope="col" class="amount">Deductions</th>${anyReimb ? '<th scope="col" class="amount">+ Reimb.</th>' : ''}<th scope="col" class="amount">Net</th><th scope="col">Paid by</th><th scope="col">Stub</th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <div class="invoice-totals">
                <div class="total-row"><span class="label">Total Gross</span><span class="value">${formatCurrency(run.total_gross)}</span></div>
                <div class="total-row"><span class="label">Total Taxes</span><span class="value">${formatCurrency(run.total_taxes)}</span></div>
                <div class="total-row"><span class="label">Employer Taxes</span><span class="value">${formatCurrency(run.total_employer_taxes)}</span></div>
                <div class="total-row"><span class="label">Employer Benefits</span><span class="value">${formatCurrency(run.total_employer_benefits || 0)}</span></div>
                <div class="total-row grand-total"><span class="label">Total Net</span><span class="value">${formatCurrency(run.total_net)}</span></div>
                ${run.burden_job_cost_id ? `<div class="total-row"><span class="label">Labor burden distributed</span><span class="value"><a href="#/job-costs">${T('Job')} cost entry #${run.burden_job_cost_id}</a></span></div>` : ''}
            </div>
            ${PayrollPage._directDepositNote(run)}
            ${run.warnings && run.warnings.length ? `<div class="card note--caution" role="note" style="padding:10px 12px;margin:8px 0">${run.warnings.map(w => `<p style="margin:0">${escapeHtml(w)}</p>`).join('')}</div>` : ''}
            ${(run.notes || []).length ? `<div class="card" role="note" style="padding:10px 12px;margin:8px 0">${run.notes.map(n => `<p style="margin:0">${escapeHtml(n)}</p>`).join('')}</div>` : ''}
            ${typeof EarningsTypesPage !== 'undefined' ? EarningsTypesPage.runCardHtml(run, who) : ''}
            ${typeof LocalTaxPage !== 'undefined' ? LocalTaxPage.runLinesHtml(run) : ''}
            ${typeof UnionPage !== 'undefined' ? run.stubs.map(s => UnionPage.payBreakdownHtml(s, who(s))).join('') : ''}
            ${stubNotes(run).length ? `<div class="card" role="note" style="padding:10px 12px;margin:8px 0">${stubNotes(run).map(([s, n]) => `<p style="margin:0">${escapeHtml(n.startsWith(`${who(s)}:`) ? n : `${who(s)}: ${n}`)}</p>`).join('')}</div>` : ''}
            <div class="form-actions">
                ${run.status === 'processed' && run.stubs.some(s => s.direct_deposit) ? (typeof App === 'undefined' || typeof App.isAdmin !== 'function' || App.isAdmin() || (typeof App.mayRunPayroll === 'function' && App.mayRunPayroll())
                    ? `<button class="btn btn-primary" onclick="PayrollPage.downloadDirectDeposit(${run.id})" title="The ACH file to upload to the bank">Direct deposit file</button>`
                    : `<span style="font-size:11px;color:var(--gray-500);align-self:center;">The direct deposit file holds bank account numbers: an administrator, or a Bookkeeper who can run payroll, downloads it.</span>`) : ''}
                ${run.status === 'processed' && typeof StubEmails !== 'undefined' && (typeof App === 'undefined' || typeof App.isAdmin !== 'function' || App.isAdmin()) ? `<button class="btn btn-secondary" onclick="StubEmails.open(${run.id})" title="Email each employee their pay stub as a PDF locked with a password">Email stubs</button>` : ''}
                ${run.status === 'processed' ? `<button class="btn btn-secondary" data-destructive onclick="PayrollPage.void(${run.id})">Void</button>` : ''}
                ${run.status === 'draft' ? `<button class="btn btn-danger" onclick="PayrollPage.discard(${run.id})">Discard draft</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`, { wide: true });
    },

    // Who the ACH file pays and who it does not (discussion #211): the next
    // step after Process was a question nobody could answer from the page.
    _directDepositNote(run) {
        const dd = run.stubs.filter(s => s.direct_deposit).length;
        const checks = run.stubs.length - dd;
        if (run.status !== 'processed') {
            return dd ? `<p style="font-size:11px;color:var(--gray-500);margin:4px 0 8px;">Once processed, the run has a direct deposit file for the ${dd === 1 ? 'employee' : `${dd} employees`} paid by direct deposit.</p>` : '';
        }
        if (!dd) return `<p style="font-size:11px;color:var(--gray-500);margin:4px 0 8px;">No one on this run has a direct-deposit account; pay each stub by check. Accounts are entered on the employee.</p>`;
        return `<p style="font-size:11px;color:var(--gray-500);margin:4px 0 8px;">Direct deposit file: ${dd === 1 ? '1 employee' : `${dd} employees`}${checks ? `; ${checks === 1 ? '1 is' : `${checks} are`} paid by check` : ''}. Upload the file to the bank; the bank's details are under Settings → Direct Deposit (ACH).</p>`;
    },

    // Saves the run's ACH file. A refusal (the bank's details not set up,
    // nobody on the run with an account) is a sentence to read, so this
    // fetches rather than opening the address in a window.
    async downloadDirectDeposit(id) {
        try {
            const res = await API.fetch(`/api/payroll/${id}/nacha`, { headers: { 'X-Slowbooks-Desktop': '1' } });
            if (!res.ok) throw new Error(await API.responseError(res, 'Direct deposit file failed'));
            const disposition = res.headers.get('Content-Disposition') || '';
            const match = disposition.match(/filename="?([^";]+)"?/);
            const filename = match ? match[1] : `Direct-Deposit_${id}.ach`;
            const blob = await res.blob();
            const desktop = window.SlowbooksDesktop;
            if (!(desktop && await desktop.saveFile(blob, filename))) {
                const a = document.createElement('a');
                a.href = URL.createObjectURL(blob);
                a.download = filename;
                a.click();
                setTimeout(() => URL.revokeObjectURL(a.href), 30000);
                toast(`Saved ${filename}`);
            }
        } catch (err) { toast(err.message, 'error'); }
    },

    // Discard a draft (never a processed run): its stubs go, and what
    // creating it changed — benefit year-to-date, loan balances, the time
    // entries it paid — is undone.
    async discard(id, question) {
        if (!(await askConfirm(question || 'Discard this draft pay run? Its stubs are deleted, and the benefit year-to-date, loan balances and time entries it took are put back as they were.', { danger: true }))) return;
        try {
            const res = await API.del(`/payroll/${id}`);
            const flagged = (res && res.flagged_runs) || [];
            toast(flagged.length
                ? `Draft discarded. ${flagged.length === 1 ? 'A later draft was' : `${flagged.length} later drafts were`} figured while it counted and ${flagged.length === 1 ? 'is' : 'are'} flagged.`
                : 'Draft discarded');
            closeModal();
            App.navigate('#/payroll');
        } catch (err) { toast(err.message, 'error'); }
    },

    async process(id) {
        if (!(await askConfirm('Process this pay run? This will create journal entries.'))) return;
        // Net pay leaves the net pay account when the run is processed: the
        // one chosen under Settings → Payroll Accounts (#620), 1000 Checking
        // when none is. Ask first if that would overdraw it, as expenses and
        // Pay Bills do (macbase1: payroll took Checking to -$2,986.90 without
        // a word). A liability chosen there (wages paid later) is not a bank,
        // so there is nothing to ask.
        let stale = null;
        try {
            const run = await API.get(`/payroll/${id}`);
            stale = run.stale_reason;
            const chosen = (typeof App !== 'undefined' && App.settings && App.settings.payroll_net_pay_account_id) || '';
            const netPayAcct = chosen ? Number(chosen) : null;
            if (!(await Overdraft.confirm(netPayAcct, Number(run.total_net) || 0, '1000', 'Process'))) return;
        } catch (e) { /* a failed lookup never blocks processing */ }
        // A draft figured before an employee's opening YTD changed (#433):
        // say so, and process it as figured only when asked to; otherwise
        // offer to discard it, so the run can be created again.
        if (stale && !(await askConfirm(`${stale}\n\nProcess it as figured anyway?`))) {
            PayrollPage.discard(id, 'Discard this draft instead, so the run can be created again with the new figures?');
            return;
        }
        try {
            await (stale
                ? API.post(`/payroll/${id}/process?acknowledge_stale=1`)
                : API.post(`/payroll/${id}/process`));
            toastPosted('Payroll processed');
            App.navigate('#/payroll');
        } catch (err) { toast(err.message, 'error'); }
    },

    // Void a processed run (#432): reverse the payroll journal entry, free
    // the time entries, mark the stubs void. When the server needs a second
    // look (a NACHA file was made, the run's liabilities were since paid,
    // its quarter's 941 or year's W-2s were generated) it answers 409 with
    // the warnings; they are shown and the void is sent again with
    // confirm=true only if the user says so.
    async void(id) {
        if (!(await askConfirm('Void this pay run? The payroll journal entry is reversed, the time entries go back to approved, and the stubs are marked void.', { danger: true }))) return;
        try {
            let run;
            try {
                run = await API.post(`/payroll/${id}/void`);
            } catch (err) {
                if (!(err.status === 409 && err.detail && err.detail.code === 'confirm_void')) throw err;
                const list = (err.detail.warnings || []).map(w => '\u2022 ' + w).join('\n\n');
                if (!(await askConfirm('Before voiding this pay run:\n\n' + list + '\n\nVoid it anyway?', { danger: true }))) return;
                run = await API.post(`/payroll/${id}/void`, undefined, { query: { confirm: true } });
            }
            toast('Pay run voided');
            for (const w of (run.warnings || [])) toast(w, 'warning');
            App.navigate('#/payroll');
        } catch (err) { toast(err.message, 'error'); }
    },
};
