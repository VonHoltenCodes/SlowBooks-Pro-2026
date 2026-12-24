/** Year-end tax planning (#1765). All drafts live only in the current page. */
const TaxPlanningPage = {
    years: [2026, 2027],
    statuses: [['single', 'Single'], ['joint', 'Married filing jointly / surviving spouse'],
        ['separate', 'Married filing separately'], ['head', 'Head of household']],
    kinds: [['income', 'Ordinary income'], ['expense', 'Ordinary expense'],
        ['commodity', 'Deferred commodity sale'], ['prepaid_supplies', 'Prepaid farm supplies'],
        ['crop_insurance', 'Crop insurance (yield loss)'], ['weather_livestock', 'Weather-related livestock sale']],
    options(items) {
        return items.map(([v, label]) => `<option value="${v}">${escapeHtml(label)}</option>`).join('');
    },
    field(name, label, value = '0', signed = false, optional = false) {
        return `<label class="tp-field">${escapeHtml(label)}
            <input type="number" name="${name}" step="0.01" ${signed ? '' : 'min="0"'} max="100000000000"
                value="${value}" ${optional ? '' : 'required'}></label>`;
    },
    check(name, label, checked = false) {
        return `<label class="tp-check"><input type="checkbox" name="${name}" ${checked ? 'checked' : ''}> ${escapeHtml(label)}</label>`;
    },
    assets() {
        return `<div class="tp-assets tp-fields">
            ${this.field('basis', 'Eligible new equipment basis (cash purchase)')}
            ${this.field('section179_election', 'Section 179 elected cost')}
            ${this.field('other_section179_property', 'Other Section 179 property placed in service')}
            ${this.field('section179_income_limit', 'CPA-calculated Section 179 business income limit')}
            ${this.check('bonus', '100% bonus on remaining eligible basis')}
            ${this.check('eligibility_confirmed', 'Eligible non-vehicle equipment acquired after Jan 19, 2025 and placed in service in this year')}
        </div>`;
    },
    yearCard(y) {
        return `<fieldset class="tp-panel tp-year" data-year="${y}">
            <legend>${y} baseline forecast</legend>
            <button class="btn btn-secondary" type="button" onclick="TaxPlanningPage.loadBooks(this, ${y})">Start from book P&amp;L</button>
            <p class="tp-note">Full-year forecast; include receipts and expenses to be shifted. Exclude new equipment basis and deductions below. Book numbers require tax adjustments.</p>
            <div class="tp-fields">
                ${this.field('gross_receipts', 'Taxable business receipts')}
                ${this.field('deductible_expenses', 'Deductible business expenses incl. existing depreciation')}
                ${this.field('cash_before_tax', 'Net cash flow before federal tax & new equipment', '0', true)}
                ${this.field('own_wages', 'Your taxable W-2 wages')}
                ${this.field('spouse_wages', 'Spouse taxable W-2 wages (joint only)')}
                ${this.field('other_income', 'Other household ordinary income')}
            </div>
            <details><summary>Adjustments and special deductions</summary>
                <div class="tp-fields">
                    ${this.field('other_adjustments', 'Business-related above-line adjustments (exclude half SE tax)')}
                    ${this.field('itemized_deduction', 'Itemized / CPA-calculated deduction (blank = standard)', '', false, true)}
                    ${this.field('own_ss_wages', 'Your Social Security wages (blank = W-2 wages)', '', false, true)}
                    ${this.field('household_medicare_wages', 'Household Medicare wages (blank = W-2 wages)', '', false, true)}
                    ${this.field('reviewed_qbi_deduction', 'CPA-reviewed QBI deduction (blank = calculate)', '', false, true)}
                    ${this.field('qbi_w2_wages', 'Qualified W-2 wages paid by business (blank if unknown)', '', false, true)}
                    ${this.field('qbi_ubia', 'Qualified property UBIA (blank if unknown)', '', false, true)}
                    ${this.field('schedule_j_election', 'Schedule J elected taxable farm income')}
                    ${this.check('schedule_j_confirmed', 'CPA confirms eligible elected taxable farm income')}
                </div>
                <h4>Equipment deductions</h4>${this.assets()}
            </details>
        </fieldset>`;
    },
    async render() {
        const rules = await API.get('/tax/planning/rules');
        this.rules = rules;
        this.last = null;
        this.seq = 0;
        return `<div class="page-header"><h2>Year-End Tax Planning</h2><a class="btn btn-secondary" href="#/tax">Back to Tax Reports</a></div>
            <style>
                .tp-panel { border:1px solid var(--border-color, #9996); border-radius:6px; padding:12px; margin:0 0 12px; min-width:0 }
                .tp-panel legend { font-weight:700; padding:0 5px }
                .tp-fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin:10px 0 }
                .tp-field { display:flex; flex-direction:column; gap:4px; font-weight:600; min-width:0 }
                .tp-field input,.tp-field select { width:100%; min-width:0; box-sizing:border-box }
                .tp-check { display:flex; gap:6px; align-items:flex-start; font-weight:400 }
                .tp-check input { flex:none; margin-top:2px }
                .tp-note { color:var(--text-muted); margin:6px 0 }
                .tp-pair { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,350px),1fr)); gap:12px }
                .tp-scroll { overflow-x:auto; margin:8px 0 16px }
                .tp-scroll table { min-width:620px; width:100% }
                .tp-plot { padding:10px 0 16px; }
                .tp-group { margin:12px 0; }
                .tp-series { display:grid; grid-template-columns:minmax(105px,150px) minmax(80px,1fr) minmax(90px,125px); align-items:center; gap:8px; margin:4px 0; }
                .tp-track { background:var(--gray-200,#9ca3af33); border-radius:3px; height:16px; overflow:hidden; }
                .tp-bar { display:block; height:100%; border-radius:3px; background:#2563eb; min-width:0 }
                .tp-value { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap }
                .tp-warning { padding:8px 10px; border:1px solid #d97706; border-radius:4px; margin:8px 0; }
                @media(max-width:520px) { .tp-series { grid-template-columns:minmax(75px,105px) minmax(35px,1fr) minmax(72px,105px); gap:5px; } }
                .tp-change { border-top:1px solid var(--border-color,#9996); padding:8px 0 }
                .tp-override { margin:8px 0; }
            </style>
            <div class="tp-warning"><strong>Planning only — no ledger changes.</strong> Federal ordinary-income estimates for calendar years 2026 and 2027. CPA review required. Not a tax return or automatic election. A higher bracket applies only to additional taxable income in that bracket.</div>
            <form id="tp-form" data-readonly-ok onsubmit="event.preventDefault(); TaxPlanningPage.run()" oninput="TaxPlanningPage.invalidate()">
                <fieldset class="tp-panel"><legend>Household and business assumptions</legend>
                    <div class="tp-fields">
                        <label class="tp-field">Filing status<select name="filing_status">${this.options(this.statuses)}</select></label>
                        <label class="tp-field">Business income type<select name="business">
                            ${this.options([['sole_proprietor','Sole proprietor (Schedule C)'], ['farm','Farm (Schedule F)'], ['pass_through','Pass-through owner (allocated share)']])}</select></label>
                        <label class="tp-field">Tax accounting method<select name="accounting_method">${this.options([['cash','Cash'],['accrual','Accrual (no timing changes)']])}</select></label>
                        ${this.field('opening_cash', 'Opening available cash, Jan 1 2026', '0', true)}
                        ${this.field('qbi_loss_carryforward', 'Prior QBI loss carryforward')}
                        ${this.check('qbi_eligible', 'Eligible active QBI trade or business', true)}
                        ${this.check('qbi_sstb', 'Specified service trade or business (SSTB)')}
                        ${this.check('pass_through_se', 'Pass-through income is subject to self-employment tax')}
                        ${this.check('cooperative_patron', 'Agricultural cooperative patron (CPA QBI required)')}
                    </div>
                </fieldset>
                <div class="tp-pair">${this.years.map(y => this.yearCard(y)).join('')}</div>
                <details class="tp-panel"><summary>Schedule J prior-year inputs (farm only)</summary>
                    <p class="tp-note">Enter all three CPA-adjusted taxable amounts from prior returns / Schedule J worksheets, including negatives. Blank amounts mean no history supplied. Ordinary-income calculations only.</p>
                    <div class="tp-fields">${[2023,2024,2025].map(y => `<div class="tp-prior" data-year="${y}">
                        ${this.field('taxable_income', y + ' adjusted taxable income', '', true, true)}
                        <label class="tp-field">Filing status<select name="filing_status">${this.options(this.statuses)}</select></label>
                    </div>`).join('')}</div>
                </details>
                <h3>Compare alternatives</h3>
                <p class="tp-note">Each alternative starts from the same baseline. Move income or expenses, or override equipment and Schedule J elections. Confirm eligibility before calculating. Baseline cash flow already includes ordinary receipts and payments. Provide a separate reviewed QBI deduction for each scenario if needed.</p>
                <div id="tp-scenarios"></div>
                <div class="toolbar">
                    <button class="btn btn-secondary" type="button" onclick="TaxPlanningPage.addScenario()">Add scenario</button>
                    <button class="btn btn-primary" id="tp-run" type="submit">Compare scenarios</button>
                    <button class="btn btn-secondary" id="tp-export" type="button" onclick="TaxPlanningPage.export()" disabled>CPA review CSV</button>
                </div>
            </form>
            <div id="tp-message" role="status" aria-live="polite"></div>
            <div id="tp-result"></div>
            <details class="tp-panel"><summary>Rules, IRS references and limitations</summary>
                <ul>${rules.limitations.map(x => `<li>${escapeHtml(x)}</li>`).join('')}</ul>
                <ul>${Object.entries(rules.years).map(([y,r]) => `<li><a href="${escapeHtml(r.source)}" target="_blank" rel="noopener">${y} ${escapeHtml(r.version)}</a></li>`).join('')}
                ${Object.entries(rules.sources).map(([k,url]) => `<li><a href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(k.replaceAll('_',' '))}</a></li>`).join('')}</ul>
            </details>`;
    },
    invalidate() {
        this.last = null;
        this.revision = (this.revision || 0) + 1;
        const exportBtn = $('#tp-export');
        if (exportBtn) exportBtn.disabled = true;
        if ($('#tp-result')?.innerHTML) $('#tp-message').textContent = 'Inputs changed. Compare again to refresh results.';
    },
    addScenario() {
        const host = $('#tp-scenarios');
        if (host.children.length >= 12) return;
        const id = ++this.seq;
        host.insertAdjacentHTML('beforeend', `<fieldset class="tp-panel tp-scenario">
            <legend>Scenario ${id}</legend>
            <div class="toolbar">
                <label class="tp-field">Scenario name<input name="scenario_name" required maxlength="100" value="Scenario ${id}"></label>
                <button type="button" class="btn btn-secondary" onclick="this.closest('.tp-scenario').remove(); TaxPlanningPage.invalidate()">Remove scenario</button>
            </div>
            <div class="tp-changes"></div>
            <button type="button" class="btn btn-secondary" onclick="TaxPlanningPage.addChange(this)">Add timing change</button>
            <details><summary>Alternative equipment, QBI and Schedule J</summary>
            ${this.years.map(y => `<div class="tp-override" data-year="${y}">
                <h4>${y}</h4>
                ${this.check('replace_assets', 'Replace baseline equipment plan for ' + y)}
                ${this.assets()}
                <div class="tp-fields">
                    ${this.field('reviewed_qbi_deduction', 'CPA-reviewed QBI for this scenario (blank = calculate)', '', false, true)}
                    ${this.field('qbi_w2_wages', 'Qualified business W-2 wages override (blank = baseline)', '', false, true)}
                    ${this.field('qbi_ubia', 'Qualified property UBIA override (blank = baseline)', '', false, true)}
                    ${this.field('schedule_j_election', 'Schedule J election override (blank = baseline)', '', false, true)}
                    ${this.check('schedule_j_confirmed', 'CPA confirms eligible Schedule J election')}
                </div>
            </div>`).join('')}
            </details>
        </fieldset>`);
        this.addChange(host.lastElementChild.querySelector('.tp-changes'), true);
        this.invalidate();
    },
    addChange(button, isHost = false) {
        const host = isHost ? button : button.closest('.tp-scenario').querySelector('.tp-changes');
        if (host.children.length >= 40) return;
        host.insertAdjacentHTML('beforeend', `<div class="tp-change"><div class="tp-fields">
            <label class="tp-field">Timing change<select name="kind" onchange="TaxPlanningPage.updateEligibility(this)">${this.options(this.kinds)}</select></label>
            ${this.field('amount', 'Amount (0 = ignore)')}
            <label class="tp-field">Move from<select name="from_year"><option value="2026">2026 → 2027</option><option value="2027">2027 → 2026</option></select></label>
            <label class="tp-field">CPA notes / contract details<input name="note" maxlength="500"></label>
        </div>
        <p class="tp-eligibility tp-note"></p>
        ${this.check('eligibility_confirmed', 'Confirm these eligibility assumptions')}
        <button class="btn btn-secondary" type="button" onclick="this.closest('.tp-change').remove(); TaxPlanningPage.invalidate()">Remove change</button>
        </div>`);
        this.updateEligibility(host.lastElementChild.querySelector('[name=kind]'));
        this.invalidate();
    },
    updateEligibility(select) {
        const row = select.closest('.tp-change');
        row.querySelector('.tp-eligibility').textContent = this.rules.eligibility[select.value];
        row.querySelector('[name=eligibility_confirmed]').checked = false;
        if (select.value === 'prepaid_supplies') row.querySelector('[name=from_year]').value = '2027';
        else if (['commodity','crop_insurance','weather_livestock'].includes(select.value)) row.querySelector('[name=from_year]').value = '2026';
        this.invalidate();
    },
    value(el, name) {
        const input = el.querySelector(`[name="${name}"]`);
        return input.type === 'checkbox' ? input.checked : input.value;
    },
    values(el, names) {
        return Object.fromEntries(names.map(n => [n, this.value(el,n)]).filter(([,v]) => v !== ''));
    },
    readAssets(el) {
        return this.values(el.querySelector('.tp-assets'), ['basis','section179_election','other_section179_property','section179_income_limit','bonus','eligibility_confirmed']);
    },
    readPlan(form) {
        const get = (el,n) => this.value(el,n);
        return {
            ...this.values(form, ['filing_status','business','accounting_method','opening_cash','qbi_loss_carryforward','qbi_eligible','qbi_sstb','pass_through_se','cooperative_patron']),
            years: Array.from(form.querySelectorAll('.tp-year'), el => ({
                year: Number(el.dataset.year),
                ...this.values(el,['gross_receipts','deductible_expenses','cash_before_tax','own_wages','spouse_wages','other_income',
                    'other_adjustments','itemized_deduction','own_ss_wages','household_medicare_wages','reviewed_qbi_deduction','qbi_w2_wages','qbi_ubia','schedule_j_election','schedule_j_confirmed']),
                assets: this.readAssets(el),
            })),
            prior_years: Array.from(form.querySelectorAll('.tp-prior'), el => ({
                year:Number(el.dataset.year), ...this.values(el,['taxable_income','filing_status'])
            })).filter(p => p.taxable_income !== undefined),
            scenarios: Array.from(form.querySelectorAll('.tp-scenario'), el => ({
                name: get(el,'scenario_name'),
                changes: Array.from(el.querySelectorAll('.tp-change'), row => ({
                    ...this.values(row,['kind','amount','eligibility_confirmed','note']), from_year:Number(get(row,'from_year'))
                })).filter(c => Number(c.amount) !== 0),
                overrides: Array.from(el.querySelectorAll('.tp-override'), row => {
                    const out = { year:Number(row.dataset.year), ...this.values(row,['reviewed_qbi_deduction','qbi_w2_wages','qbi_ubia','schedule_j_election']) };
                    if (get(row,'replace_assets')) out.assets = this.readAssets(row);
                    if (out.schedule_j_election !== undefined) out.schedule_j_confirmed = get(row,'schedule_j_confirmed');
                    return out;
                }).filter(x => Object.keys(x).length > 1)
            }))
        };
    },
    async loadBooks(button, year) {
        const form = button.closest('form'), section = button.closest('.tp-year');
        const basis = this.value(form,'accounting_method');
        if (!confirm('Replace receipts and expenses with recorded calendar-year P&L totals? Adjust them for tax and future activity. Cash forecast is not replaced.')) return;
        button.disabled = true;
        try {
            const data = await API.get(`/tax/planning/book-baseline?year=${year}&basis=${basis}`);
            section.querySelector('[name=gross_receipts]').value = data.gross_receipts;
            section.querySelector('[name=deductible_expenses]').value = data.deductible_expenses;
            this.invalidate();
            if (form.isConnected) $('#tp-message').textContent = data.note;
        } catch (err) { if (form.isConnected) $('#tp-message').textContent = err.message; }
        finally {button.disabled = false;}
    },
    async run() {
        const form = $('#tp-form'), button = $('#tp-run'), output = $('#tp-result');
        this.invalidate();
        output.innerHTML = '';
        const revision = this.revision;
        button.disabled = true;
        $('#tp-message').textContent = 'Calculating estimates…';
        try {
            const plan = this.readPlan(form);
            const result = await API.post('/tax/planning/calculate', plan, {readOnly:true});
            if (!form.isConnected || revision !== this.revision) return;
            this.last = { plan, result };
            output.innerHTML = this.results(result);
            $('#tp-export').disabled = false;
            $('#tp-message').textContent = 'Estimates calculated. Review differences and limitations before acting.';
        } catch (err) {
            if (form.isConnected && revision === this.revision) $('#tp-message').textContent = err.message;
        } finally { if (form.isConnected) button.disabled = false; }
    },
    dollars(value) { return value === null || value === undefined ? '—' : formatCurrency(Number(value)); },
    pct(value) { return value === null || value === undefined ? '—' : (Number(value)*100).toFixed(2)+'%'; },
    // Grouped horizontal plots: shared zero baseline and scale, labeled
    // values and a table for keyboard/screen-reader users (no canvas dependency).
    plot(title, scenarios, series) {
        const max = Math.max(1,...scenarios.flatMap(s => series.map(x => Number(x.get(s) || 0))));
        return `<div class="tp-panel tp-plot"><h3>${escapeHtml(title)}</h3>
            <p class="tp-note">US dollars · shared scale: $0 to ${this.dollars(max)}</p>
            ${scenarios.map(s=>`<div class="tp-group"><strong>${escapeHtml(s.name)}${s.incomplete ? ' (incomplete)' : ''}</strong>
                ${series.map(x=>{ const val=Number(x.get(s)||0);
                    return `<div class="tp-series"><span>${escapeHtml(x.label)}</span>
                        <div class="tp-track" aria-hidden="true"><span class="tp-bar" style="width:${val/max*100}%;background:${x.color}"></span></div>
                        <span class="tp-value">${this.dollars(val)}</span></div>`;
                }).join('')}</div>`).join('')}
        </div>`;
    },
    results(result) {
        const ss = result.scenarios, d = x => this.dollars(x), e = x => escapeHtml(String(x));
        const taxPlot = this.plot('Federal tax by year', ss, [
            {label:'2026',color:'#2563eb',get:s=>s.years[0].federal_tax},
            {label:'2027',color:'#0f766e',get:s=>s.years[1].federal_tax},
            {label:'Two-year total',color:'#64748b',get:s=>s.total_federal_tax}]);
        const timingPlot = this.plot('Timing into 2027', ss, [
            {label:'Income deferred',color:'#2563eb',get:s=>s.timing.income_carried_forward},
            {label:'Expenses deferred',color:'#b45309',get:s=>s.timing.expenses_carried_forward},
            {label:'Prepaid deduction left for 2027',color:'#7c3aed',get:s=>s.timing.prepaid_expenses_deducted_next_year},
            {label:'Section 179 carryforward',color:'#64748b',get:s=>s.timing.section179_carryforward}]);
        const details = s => s.years.map(y => `<tr>
            <td>${e(s.name)}</td><td>${y.year}</td><td>${d(y.gross_receipts)}</td><td>${d(y.deductible_expenses)}</td><td>${d(y.net_business_income)}</td><td>${d(y.taxable_income)}</td>
            <td>${this.pct(y.marginal_bracket_rate)}</td><td>${d(y.taxable_income_to_next_bracket)}</td><td>${this.pct(y.effective_tax_rate)}</td>
            <td>${d(y.ordinary_income_tax)}</td><td>${d(y.schedule_j_income_tax)}</td><td>${d(y.self_employment_tax)}</td>
            <td>${d(y.additional_medicare_tax)}</td><td>${d(y.qbi_deduction)}</td><td>${d(y.section179)}</td><td>${d(y.bonus_depreciation)}</td>
            <td>${d(y.federal_tax)}${y.incomplete?'*':''}</td><td>${d(y.cash_before_tax)}</td><td>${d(y.cash_after_tax)}</td><td>${d(y.closing_cash)}</td>
            </tr>`).join('');
        const complete = ss.filter(s => !s.incomplete);
        const lowest = complete.reduce((best, s) => !best || Number(s.total_federal_tax) < Number(best.total_federal_tax) ? s : best, null);
        const summary = lowest ? `<p><strong>Lowest modeled two-year federal tax among complete scenarios:</strong>
            ${e(lowest.name)} · ${d(lowest.total_federal_tax)}. Projected closing cash: ${d(lowest.closing_cash)}.
            This is a comparison, not a recommendation to make the election.</p>` : '';
        return `<h2>Scenario comparison</h2>${summary}
            ${ss.some(s=>s.incomplete)?'<p class="tp-warning">* Incomplete tax estimates — review scenario warnings. Savings comparisons suppressed.</p>':''}
            <div class="tp-pair">${taxPlot}${timingPlot}</div>
            <h3>Two-year totals and carryforwards</h3>
            <div class="tp-scroll"><table class="data-table"><thead><tr>
            ${['Scenario','Federal tax','Tax savings vs baseline','Income to 2027','Expenses to 2027','Income to 2026','Expenses to 2026','Prepaid deduction in 2027','§179 carry into 2027','QBI loss into 2027','Closing cash'].map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead>
            <tbody>${ss.map((s,i)=>`<tr><td>${e(s.name)}</td><td>${d(s.total_federal_tax)}${s.incomplete?'*':''}</td>
            <td>${i?d(s.tax_savings_vs_baseline):'—'}</td>
            ${['income_carried_forward','expenses_carried_forward','income_accelerated','expenses_accelerated','prepaid_expenses_deducted_next_year','section179_carryforward','qbi_loss_carryforward'].map(k=>`<td>${d(s.timing[k])}</td>`).join('')}
            <td>${d(s.closing_cash)}</td></tr>`).join('')}</tbody></table></div>
            <h3>Annual projection</h3><p class="tp-note">Marginal rate and bracket headroom use ordinary taxable income before Schedule J averaging. Effective rate = modeled federal tax / household income before adjustments.</p>
            <div class="tp-scroll"><table class="data-table"><thead><tr>
            ${['Scenario','Year','Business receipts','Ordinary deductions','Net business income','Taxable income','Marginal bracket','Bracket headroom','Effective rate','Regular income tax','Schedule J tax','SE tax','Addl. Medicare','QBI deduction','Section 179','Bonus','Federal tax','Cash before tax','Cash after tax','Closing cash'].map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead>
            <tbody>${ss.map(details).join('')}</tbody></table></div>
            <h3>CPA review notes</h3>
            ${ss.flatMap(s=>s.years.filter(y=>y.warnings.length).map(y=>`<div class="tp-warning"><strong>${e(s.name)} · ${y.year}</strong><ul>${y.warnings.map(w=>`<li>${e(w)}</li>`).join('')}</ul></div>`)).join('') || '<p>No scenario-specific flags. General limitations still apply.</p>'}
            <p class="tp-note">Cash-only payments and tax-only elections are tracked separately. Equipment deductions do not create cash. CPA review CSV contains inputs, calculations, warnings and IRS sources.</p>`;
    },
    async export() {
        if (!this.last) return;
        const button = $('#tp-export'), snapshot = this.last;
        button.disabled = true;
        try {
            const headers = {'Content-Type':'application/json'};
            try { const id=localStorage.getItem('slowbooks_company'); if(id) headers['X-Company-Id']=id; } catch(e) {}
            const response = await API.fetch('/api/tax/planning/report',{method:'POST', credentials:'same-origin', headers, body:JSON.stringify(snapshot.plan)});
            if(!response.ok) throw new Error('Unable to generate CPA review CSV.');
            if (this.last !== snapshot || !button.isConnected) return;
            const url=URL.createObjectURL(await response.blob()), a=document.createElement('a');
            a.href=url; a.download='tax_planning_cpa_review.csv'; a.click();
            setTimeout(()=>URL.revokeObjectURL(url),1000);
        } catch(err) { if(button.isConnected) $('#tp-message').textContent=err.message; }
        finally { if(button.isConnected) button.disabled=!this.last; }
    },
};
