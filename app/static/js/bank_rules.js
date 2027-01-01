/**
 * Bank Rules — auto-categorize imported bank transactions by payee pattern
 * Phase 10: Quick Wins + Medium Effort Features
 */
const BankRulesPage = {
    async render() {
        const rules = await API.get('/bank-rules');
        let html = `
            <div class="page-header">
                <div style="display:flex; gap:4px; align-items:center;"><h2>Bank Rules</h2>${hint('Rules auto-match imported bank transactions by payee name. Higher priority rules are checked first.', 'Bank Rules')}</div>
                <div class="btn-group">
                    <button class="btn btn-primary" onclick="BankRulesPage.showForm()">+ New Rule</button>
                    <button class="btn btn-secondary" onclick="BankRulesPage.applyAll()" title="Run the rules on the lines waiting in To Review in every bank and card account">Apply Rules Now</button>
                </div>
            </div>`;

        if (rules.length === 0) {
            html += '<div class="empty-state"><p>No bank rules yet. Create one to auto-categorize transactions.</p></div>';
        } else {
            // the Class and Job columns (#675) once a rule names one
            const withClass = rules.some(r => r.class_id);
            const withJob = rules.some(r => r.job_id);
            // the Customer column (#1075) once a rule names one
            const withCustomer = rules.some(r => r.customer_id);
            html += listViewHtml({
                id: 'rules-list',
                columns: [
                    { label: 'Name', key: 'name' }, 'Look For',
                    { label: 'Category Account', key: 'account_name' },
                    { label: 'Vendor', key: 'vendor_name' },
                    ...(withCustomer ? [{ label: T('Customer'), key: 'customer_name' }] : []),
                    ...(withClass ? ClassPick.column('class_name') : []),
                    ...(withJob ? [{ label: T('Job'), key: 'job_name' }] : []),
                    { label: 'Priority', key: 'priority' }, 'Active', 'Actions'],
                sort: { id: 'rules-list' },
                items: rules,
                row: r => `<tr data-id="${Number(r.id)}">
                    <td><strong>${escapeHtml(r.name)}</strong></td>
                    <td>${BankRulesPage.patternCell(r)}</td>
                    <td>${r.account_name ? escapeHtml(r.account_name) : '—'}</td>
                    <td>${r.vendor_name ? escapeHtml(r.vendor_name) : '—'}</td>
                    ${withCustomer ? `<td>${r.customer_name ? escapeHtml(r.customer_name) : '—'}</td>` : ''}
                    ${withClass ? ClassPick.text(r.class_name, { empty: '—' }) : ''}
                    ${withJob ? `<td>${r.job_name ? escapeHtml(r.job_name) : '—'}</td>` : ''}
                    <td>${r.priority}</td>
                    <td>${r.is_active ? 'Yes' : 'No'}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="BankRulesPage.showForm(${r.id})">Edit</button>
                        <button data-destructive class="btn btn-sm btn-danger" onclick="BankRulesPage.deleteRule(${r.id})">Delete</button>
                    </td>
                </tr>`,
            });
        }
        return html;
    },

    // What a rule made from elsewhere does when saved (the banking page's
    // "Rule…" on a statement line, #259): run, then return there. The
    // rules list is the default.
    _afterSave: null,

    // The kinds of account a rule can file a line under.
    CATEGORY_TYPES: ['expense', 'income', 'asset', 'liability', 'cogs'],
    _accounts: [],

    // The form's Vendor box takes a new vendor (#1221): "+ New Vendor" and
    // the name box of the Bill and Expense forms (VendorQuickAdd).
    VENDOR_ID: 'bank-rule-vendor',
    _vqa() { return typeof VendorQuickAdd !== 'undefined' ? VendorQuickAdd : null; },

    // prefill: a rule's fields filled in from another screen (#259);
    // new_vendor, a name that is no vendor's (a statement line's Name box),
    // opens the Vendor box on "+ New Vendor" with it filled in (#1221).
    async showForm(id = null, prefill = null) {
        let rule = { name: '', pattern: '', account_id: '', vendor_id: '', class_id: '', job_id: '', cost_code_id: '', cost_type: '', customer_id: '', memo: '', amount_min: '', amount_max: '', amount_direction: '', rule_type: 'contains', description_join: 'none', description_pattern: '', description_rule_type: 'contains', priority: 0, is_active: true };
        if (id) rule = await API.get(`/bank-rules/${id}`);
        let newVendor = '';
        if (prefill) {
            const { afterSave, from, new_vendor, ...fields } = prefill;
            newVendor = (new_vendor || '').trim();
            rule = { ...rule, ...fields };
            BankRulesPage._afterSave = afterSave || null;
        } else {
            BankRulesPage._afterSave = null;
        }

        const [accounts, vendors, classes, jobs, customers] = await Promise.all([
            API.get('/accounts'),
            API.get('/vendors').catch(() => []),
            API.get('/classes?include_archived=true').catch(() => []),
            API.get('/jobs?include_inactive=true').catch(() => []),
            API.get('/customers?tree=1').catch(() => []),
            // the Cost Code and Cost Type beside the Job (#1501)
            BankRulesPage._loadCosts(),
        ]);
        BankRulesPage._accounts = accounts;
        // the vendor a matched line is posted for (#493): active vendors,
        // and the rule's own even when it has been made inactive
        const vendorOpts = vendors
            .filter(v => v.is_active !== false || v.id == rule.vendor_id)
            .map(v => `<option value="${v.id}" ${rule.vendor_id==v.id?'selected':''}>${escapeHtml(v.name)}</option>`).join('');
        // the customer a matched money-in line is added for (#1075): active
        // customers, and the rule's own even when it has been made inactive
        const customerOpts = customers
            .filter(c => c.is_active !== false || c.id == rule.customer_id)
            .map(c => `<option value="${c.id}" ${rule.customer_id==c.id?'selected':''}>${escapeHtml(customerLabel(c))}</option>`).join('');
        // the class and job a matched line comes in with (#675): live ones,
        // and the rule's own even when archived or made inactive. Each
        // picker shows once the company has classes, or jobs.
        const jobOpts = jobs
            .filter(j => j.is_active !== false || j.id == rule.job_id)
            .map(j => `<option value="${j.id}" ${rule.job_id==j.id?'selected':''}>${escapeHtml(j.full_name || j.name)}</option>`).join('');
        const classGroup = classes.some(c => !c.is_archived || c.id == rule.class_id)
            ? ClassPick.group({ id: 'bank-rule-class', name: 'class_id', list: classes, selected: rule.class_id || null,
                archived: 'own', lead: '<option value="">-- None --</option>' }) : '';
        const jobGroup = jobOpts ? `<div class="form-group"><label for="bank-rule-job">${T('Job')}</label>
                        <select id="bank-rule-job" name="job_id" onchange="BankRulesPage.syncCosts()"><option value="">-- None --</option>${jobOpts}</select></div>` : '';
        const costGroups = jobOpts ? BankRulesPage.costGroupsHtml(rule) : '';
        BankRulesPage._ruleCosts = { costCodeId: rule.cost_code_id ? String(rule.cost_code_id) : '', costType: rule.cost_type || '' };
        // "+ New Vendor", for a sign-in that can add one
        const vqa = BankRulesPage._vqa();
        const addVendor = !!(vqa && vqa.canAdd());
        const vid = BankRulesPage.VENDOR_ID;
        if (vqa && vqa.made) delete vqa.made[vid];
        const acctOpts = accounts
            .filter(a => BankRulesPage.CATEGORY_TYPES.includes(a.account_type))
            .map(a => `<option value="${a.id}" ${rule.account_id==a.id?'selected':''}>${accountLabel(a)}</option>`).join('');

        const typeOpts = (v) => [['contains', 'Contains'], ['starts_with', 'Starts With'], ['exact', 'Exact Match']]
            .map(([val, label]) => `<option value="${val}" ${v === val ? 'selected' : ''}>${label}</option>`).join('');
        const joined = rule.description_join === 'and' || rule.description_join === 'or';
        openModal(id ? 'Edit Bank Rule' : 'New Bank Rule', `
            <form onsubmit="BankRulesPage.save(event, ${id})">
                <div class="form-grid">
                    <div class="form-group full-width"><label for="bank-rule-name">Rule Name *</label>
                        <input id="bank-rule-name" name="name" required value="${escapeHtml(rule.name)}"></div>
                </div>
                <fieldset class="rule-section">
                    <legend>Look for</legend>
                    <div class="rule-look-row">
                        <div class="form-group"><label for="bank-rule-type">Match Type</label>
                            <select id="bank-rule-type" aria-label="Payee match type" name="rule_type">${typeOpts(rule.rule_type)}</select></div>
                        <div class="form-group"><label for="bank-rule-pattern">Payee Pattern ${hint(`${prefill && prefill.from ? `From ${escapeHtml(prefill.from)}: the pattern is its payee, matched by Contains in any case. A shorter pattern catches other spellings, and a very short one ("CO") catches too much. ` : ''}A <code>*</code> stands for anything: <code>T-MOBILE*</code> matches "T-MOBILE AUTOPAY". A star the bank prints is typed <code>\\*</code>: <code>SQ \\*</code> matches "SQ *JOES DELI" and not "MSQ LLC PARTS". A rule made before SlowBooks Pro 2.32.0 had its stars written that way, so it matches what it matched before.`, 'Payee Pattern', 'bank-rule-pattern-hint')}</label>
                            <input id="bank-rule-pattern" name="pattern" value="${escapeHtml(rule.pattern)}" placeholder="${joined ? 'blank = any payee' : 'e.g. AMZN or Amazon'}" aria-describedby="bank-rule-pattern-hint bank-rule-pattern-reads" oninput="BankRulesPage.showReading(this)">
                            <div id="bank-rule-pattern-reads" class="rule-pattern-reads" aria-live="polite">${BankRulesPage.readingText(rule.pattern)}</div></div>
                        <div class="form-group"><label for="bank-rule-join">Description ${hint('The description is the longer text the bank prints with the payee: on To Review it is the small line under the payee. Some banks put a meter number, a service address or a reference there, so two charges with one payee can be told apart. <strong>AND description</strong>: both patterns must match. <strong>OR description</strong>: either one may. With either, a blank payee pattern leaves it to the description alone.', 'Description', 'bank-rule-join-hint')}</label>
                            <select id="bank-rule-join" name="description_join" aria-describedby="bank-rule-join-hint" onchange="BankRulesPage.joinChanged(this)">
                                <option value="none" ${!joined ? 'selected' : ''}>any</option>
                                <option value="and" ${rule.description_join === 'and' ? 'selected' : ''}>AND description</option>
                                <option value="or" ${rule.description_join === 'or' ? 'selected' : ''}>OR description</option>
                            </select></div>
                    </div>
                    <div class="rule-look-row" id="bank-rule-desc-row"${joined ? '' : ' hidden'}>
                        <div class="form-group"><label for="bank-rule-desc-type">Match Type</label>
                            <select id="bank-rule-desc-type" aria-label="Description match type" name="description_rule_type">${typeOpts(rule.description_rule_type || 'contains')}</select></div>
                        <div class="form-group"><label for="bank-rule-desc-pattern">Description Pattern</label>
                            <input id="bank-rule-desc-pattern" name="description_pattern" value="${escapeHtml(rule.description_pattern || '')}" placeholder="e.g. a meter number" oninput="this.setCustomValidity('')"></div>
                        <div></div>
                    </div>
                    <div class="rule-amount-row">
                    <div class="form-group"><label for="bank-rule-amount-min">Amount from ${hint('A rule with an amount matches only lines of that amount, compared without the sign, to the cent. Leave both boxes blank for any amount; fill in one for no limit the other way; the same figure in both matches that amount exactly. Give it a priority at or above the same payee\'s rule without an amount.', 'Amount', 'bank-rule-amount-hint')}</label>
                        <input id="bank-rule-amount-min" name="amount_min" class="money" type="number" step="any" inputmode="decimal" autocomplete="off" value="${escapeHtml(BankRulesPage.amountValue(rule.amount_min))}" aria-describedby="bank-rule-amount-hint bank-rule-amount-error" oninput="BankRulesPage.clearAmountProblem()"></div>
                    <div class="form-group"><label for="bank-rule-amount-max">Amount to</label>
                        <input id="bank-rule-amount-max" name="amount_max" class="money" type="number" step="any" inputmode="decimal" autocomplete="off" value="${escapeHtml(BankRulesPage.amountValue(rule.amount_max))}" aria-describedby="bank-rule-amount-hint bank-rule-amount-error" oninput="BankRulesPage.clearAmountProblem()"></div>
                    <div class="form-group"><label for="bank-rule-direction">Direction</label>
                        <select id="bank-rule-direction" name="amount_direction">
                            <option value="" ${!rule.amount_direction ? 'selected' : ''}>Money in or out</option>
                            <option value="out" ${rule.amount_direction === 'out' ? 'selected' : ''}>Money out</option>
                            <option value="in" ${rule.amount_direction === 'in' ? 'selected' : ''}>Money in</option>
                        </select></div>
                                        </div>
                    <div id="bank-rule-amount-error" role="alert" hidden style="color:var(--danger); font-size:12px;"></div>
                </fieldset>
                <fieldset class="rule-section">
                    <legend>Change to</legend>
                <div class="form-grid">
                    <div class="form-group"><label>Category Account</label>
                        ${AccountQuickAdd.picker(`<select name="account_id" id="rule-account"><option value="">-- None --</option>${acctOpts}</select>`, 'bank-rule')}</div>
                    <div class="form-group"><label for="bank-rule-vendor">Vendor ${hint("A line this rule matches is added for this vendor. The vendor's own name matches too.", 'Vendor', 'bank-rule-vendor-hint')}</label>
                        <select id="bank-rule-vendor" name="vendor_id" aria-describedby="bank-rule-vendor-hint"${addVendor ? ' onchange="BankRulesPage.vendorPicked()"' : ''}><option value="">-- None --</option>${addVendor ? vqa.option({ explicit: true }) : ''}${vendorOpts}</select>${addVendor ? vqa.panel(vid) : ''}</div>
                    <div class="form-group"><label for="bank-rule-customer">${T('Customer')} ${hint('A deposit this rule matches is added for this customer. Money out takes the vendor.', T('Customer'), 'bank-rule-customer-hint')}</label>
                        <select id="bank-rule-customer" name="customer_id" aria-describedby="bank-rule-customer-hint"><option value="">-- None --</option>${customerOpts}</select></div>
                    ${classGroup}
                    ${jobGroup}
                    ${costGroups}
                    <div class="form-group full-width"><label for="bank-rule-memo">Memo ${hint('The memo a line this rule matches is added with, unless one is typed on the line.', 'Memo', 'bank-rule-memo-hint')}</label>
                        <input id="bank-rule-memo" name="memo" maxlength="500" autocomplete="off" value="${escapeHtml(rule.memo || '')}" aria-describedby="bank-rule-memo-hint"></div>
                </div>
                </fieldset>
                <div class="form-grid">
                    <div class="form-group"><label>Priority</label>
                        <input name="priority" type="number" value="${rule.priority}" title="Higher = checked first"></div>
                    <div class="form-group"><label>Active</label>
                        <select name="is_active">
                            <option value="true" ${rule.is_active !== false ? 'selected' : ''}>Yes</option>
                            <option value="false" ${rule.is_active === false ? 'selected' : ''}>No</option>
                        </select></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Bank Rule</button>
                </div>
            </form>`);
        // a name that is no vendor's: "+ New Vendor" with it filled in, to
        // confirm; a vendor named on the line stays picked as before
        if (addVendor && newVendor && !rule.vendor_id) {
            const sel = document.getElementById(vid);
            const box = document.getElementById(`${vid}-new-name`);
            if (sel && box) {
                box.value = newVendor;
                sel.value = vqa.NEW;
                BankRulesPage.vendorPicked();
            }
        }
    },

    // A rule's cost code and cost type (#1501): where on its job a matched
    // line's cost belongs. Beside the Job box under the register form's
    // gate (the Cost Code box once the company has cost codes, the Cost Type
    // box beside it in construction mode), shown while a job is chosen: with
    // no job the rule saves none, and the server refuses them.
    async _loadCosts() {
        if (typeof CostCodes === 'undefined') return;
        try { await Promise.all([CostCodes.load(), CostTypes.load()]); } catch (e) { /* no boxes */ }
    },
    _costsOn() { return typeof CostCodes !== 'undefined' && CostCodes.any(); },
    _typesOn() { return BankRulesPage._costsOn() && CostTypes.any(); },
    costGroupsHtml(rule) {
        if (!BankRulesPage._costsOn()) return '';
        const shown = rule.job_id ? '' : ' style="display:none;"';
        const code = rule.cost_code_id ? Number(rule.cost_code_id) : null;
        let codeOpts = CostCodes.optionsHtml(code);
        // the rule's own code, archived since, stays a choice
        if (code && !(CostCodes._list || []).some(c => c.id === code)) {
            codeOpts += `<option value="${code}" selected>${escapeHtml(rule.cost_code_name || `Cost code ${code}`)} (archived)</option>`;
        }
        let html = `<div class="form-group bank-rule-cost-group"${shown}><label for="bank-rule-cost-code">Cost Code ${hint("Where on the job a line this rule matches is costed. A cost code or type picked on the line wins.", 'Cost Code', 'bank-rule-cost-hint')}</label>
                        <select id="bank-rule-cost-code" name="cost_code_id" aria-describedby="bank-rule-cost-hint">${codeOpts}</select></div>`;
        if (BankRulesPage._typesOn()) {
            html += `<div class="form-group bank-rule-cost-group"${shown}><label for="bank-rule-cost-type">Cost Type ${hint("(blank uses the cost code's own type)", 'Cost Type')}</label>
                        <select id="bank-rule-cost-type" name="cost_type">${CostTypes.optionsHtml(rule.cost_type || null)}</select></div>`;
        }
        return html;
    },
    syncCosts() {
        const job = document.getElementById('bank-rule-job');
        const on = !!(job && job.value);
        document.querySelectorAll('.bank-rule-cost-group').forEach(el => { el.style.display = on ? '' : 'none'; });
    },
    // The pair a save sends, from the form's fields (FormData): none with
    // no job; with no Cost Code box, nothing (the rule keeps its own); with
    // no Cost Type box, the type the rule had stays while its code does.
    costsData(data, carried) {
        if (!('cost_code_id' in data)) {
            delete data.cost_type;
            return data;
        }
        if (!data.job_id) {
            data.cost_code_id = null;
            data.cost_type = null;
            return data;
        }
        const code = data.cost_code_id ? parseInt(data.cost_code_id, 10) : null;
        let type;
        if ('cost_type' in data) type = data.cost_type || null;
        else type = String(code || '') === String((carried || {}).costCodeId || '') ? ((carried || {}).costType || null) : null;
        data.cost_code_id = code;
        data.cost_type = type;
        return data;
    },

    // The Vendor box changed: the name box shows for "+ New Vendor" and
    // hides otherwise. The keyboard stays on the box: arrowing through a
    // plain select passes "+ New Vendor" on the way to a vendor (#1221).
    vendorPicked() {
        const vid = BankRulesPage.VENDOR_ID;
        const sel = document.getElementById(vid);
        const panel = document.getElementById(`${vid}-new`);
        const vqa = BankRulesPage._vqa();
        if (sel && panel && vqa) panel.style.display = sel.value === vqa.NEW ? 'block' : 'none';
    },

    // The vendor the form's own "+ New Vendor" made or took, when the Vendor
    // box still holds it at save: by the panel's Save, or on an earlier
    // try whose rule was refused (#1221). Null otherwise.
    _formVendor(vendorId) {
        const vqa = BankRulesPage._vqa();
        const made = vqa && vqa.made ? vqa.made[BankRulesPage.VENDOR_ID] : null;
        return made && vendorId && String(made.id) === String(vendorId) ? { ...made } : null;
    },

    // The Vendor box at save (#1221): "+ New Vendor" is made first, through
    // VendorQuickAdd (a near match to an active vendor is used instead, as
    // on a bill); the box then picks it. Returns {id, name, added} for a
    // vendor from the name box, null for a vendor picked or none; throws,
    // in a sentence, when none could be made.
    async _newVendor(form) {
        const vqa = BankRulesPage._vqa();
        const sel = form.querySelector(`#${BankRulesPage.VENDOR_ID}`);
        if (!vqa || !sel || sel.value !== vqa.NEW) return null;
        const box = form.querySelector(`#${BankRulesPage.VENDOR_ID}-new-name`);
        if (!box || !box.value.trim()) {
            if (box) box.focus();
            throw new Error('The rule was not saved: enter a name for the new vendor.');
        }
        let vendorId;
        try {
            vendorId = await vqa.ensure(BankRulesPage.VENDOR_ID);
        } catch (err) {
            box.focus();
            const why = String(err.message || '').trim();
            throw new Error(`The rule was not saved: the vendor could not be added. ${why}${/[.!?]$/.test(why) ? '' : '.'}`);
        }
        const made = BankRulesPage._formVendor(vendorId);
        if (made) return made;
        const opt = sel.querySelector(`option[value="${vendorId}"]`);
        return { id: vendorId, name: opt ? opt.textContent : '', added: false };
    },

    // A rule's payee pattern (#1064, NEW-259), read as the server reads it
    // (bank_rules_engine.pattern_parts): `*` is anything, `\*` a star
    // itself, `\\` a backslash before a star; text runs and wildcards
    // (null) in order.
    patternParts(pattern) {
        const chars = String(pattern || '').trim();
        const parts = [];
        let text = '';
        for (let i = 0; i < chars.length; i++) {
            const c = chars[i];
            if (c === '\\' && i + 1 < chars.length && (chars[i + 1] === '*' || chars[i + 1] === '\\')) {
                text += chars[i + 1];
                i++;
            } else if (c === '*') {
                if (text) { parts.push(text); text = ''; }
                if (!parts.length || parts[parts.length - 1] !== null) parts.push(null);
            } else {
                text += c;
            }
        }
        if (text) parts.push(text);
        return parts;
    },

    // A payee or a name as a pattern that matches it as written: each star
    // in it is the bank's own (Rule… from a statement line).
    escapePattern(text) {
        const s = String(text || '');
        let out = '';
        for (let i = 0; i < s.length; i++) {
            const c = s[i];
            if (c === '*') out += '\\*';
            else if (c === '\\' && i + 1 < s.length && (s[i + 1] === '*' || s[i + 1] === '\\')) out += '\\\\';
            else out += c;
        }
        return out;
    },

    // The server's sentence for a pattern with no text to match (W-193).
    PATTERN_EMPTY: 'A payee pattern needs some of the text the bank prints; a pattern of only * or spaces would match nothing. To match a star the bank prints, type \\*.',

    // The server's sentence for a description pattern with no text.
    DESCRIPTION_EMPTY: 'A description pattern needs some of the text the bank prints; a pattern of only * or spaces would match nothing. To match a star the bank prints, type \\*.',

    // What the server refuses (bank_rules_engine.rule_problem), and the
    // box it is about: payee only needs a payee pattern; with the
    // description joined, the description pattern needs text and the payee
    // pattern may be blank.
    ruleProblem(data) {
        const join = data.description_join || 'none';
        if (join === 'none') {
            const p = BankRulesPage.patternProblem(data.pattern);
            return p ? { problem: p, field: 'pattern' } : null;
        }
        if (BankRulesPage.patternProblem(data.description_pattern)) return { problem: BankRulesPage.DESCRIPTION_EMPTY, field: 'description_pattern' };
        if (String(data.pattern || '').trim()) {
            const p = BankRulesPage.patternProblem(data.pattern);
            if (p) return { problem: p, field: 'pattern' };
        }
        return null;
    },

    // The Description box: AND or OR opens the description's own row.
    joinChanged(sel) {
        const joined = sel.value === 'and' || sel.value === 'or';
        const row = document.getElementById('bank-rule-desc-row');
        if (row) row.hidden = !joined;
        const pat = document.getElementById('bank-rule-pattern');
        if (pat) pat.placeholder = joined ? 'blank = any payee' : 'e.g. AMZN or Amazon';
        // What Save refused is judged by this box too: a blank payee is
        // fine once a description is read, and a description nobody reads
        // is not checked. So a refusal left on either box is dropped here,
        // or the browser stops Save before it is checked again, with no
        // message when the box is the hidden one (NEW-303).
        const desc = document.getElementById('bank-rule-desc-pattern');
        for (const box of [pat, desc]) if (box) box.setCustomValidity('');
        // The keyboard stays on this box. On Windows an arrow key changes a
        // closed select at once, so arrowing from "any" to "OR description"
        // passes AND on the way; moving the focus to the description
        // pattern there pulled the keyboard out of the box mid-choice. A
        // refused Save still puts the keyboard on the box it is about.
    },

    // The list's Look For cell: each pattern under a small line saying
    // what it is matched against and how ("Payee contains", "AND
    // description starts with"), and the amount a rule asks for (#1351)
    // under "AND amount", so the match type and the amount need no column.
    patternCell(r) {
        const how = (t) => ({ contains: 'contains', starts_with: 'starts with', exact: 'is exactly' }[t || 'contains'] || escapeHtml(t));
        const head = (text) => `<div class="text-muted" style="font-size:11px;">${text}</div>`;
        const joined = r.description_join === 'and' || r.description_join === 'or';
        const payee = String(r.pattern || '').trim()
            ? `${head(`Payee ${how(r.rule_type)}`)}<code>${escapeHtml(r.pattern)}</code>${BankRulesPage.patternReading(r.pattern)}`
            : head('Any payee');
        const amount = BankRulesPage.amountText(r);
        const amountLine = amount ? `${head('AND amount')}${escapeHtml(amount)}` : '';
        if (!joined) return payee + amountLine;
        const join = r.description_join === 'and' ? 'AND' : 'OR';
        return `${payee}${head(`${join} description ${how(r.description_rule_type)}`)}<code>${escapeHtml(r.description_pattern || '')}</code>${BankRulesPage.patternReading(r.description_pattern)}${amountLine}`;
    },

    patternProblem(pattern) {
        return BankRulesPage.patternParts(pattern).some(p => p !== null && p.trim()) ? null : BankRulesPage.PATTERN_EMPTY;
    },

    // How a pattern with a star or a backslash in it reads, in words: its
    // text in quotes, a wildcard as "anything" ('' for plain text, which
    // reads as itself).
    readingText(pattern) {
        const p = String(pattern || '');
        if (!/[*\\]/.test(p) || BankRulesPage.patternProblem(p)) return '';
        const words = BankRulesPage.patternParts(p).map(x => (x === null ? 'anything' : `“${escapeHtml(x)}”`));
        return `Reads: ${words.join(', then ')}`;
    },

    patternReading(pattern) {
        const text = BankRulesPage.readingText(pattern);
        return text ? `<div class="rule-pattern-reads">${text}</div>` : '';
    },

    showReading(input) {
        const out = document.getElementById('bank-rule-pattern-reads');
        if (out) out.innerHTML = BankRulesPage.readingText(input.value);
        input.setCustomValidity('');
    },

    // A rule's amount as the form shows it: the API's figure ("25.00"),
    // or blank for none.
    amountValue(v) {
        return v === null || v === undefined ? '' : String(v);
    },

    // A box's figure as the API takes it: blank is none (null), anything
    // else goes as typed, for the server to check in a sentence.
    amountField(v) {
        const text = String(v ?? '').trim();
        return text === '' ? null : text;
    },

    // The two amount boxes are the app's amount box (class "money": the
    // calculator tape and the decimal-point preference) with no browser
    // limits of their own, so a minus or a figure finer than a cent reaches
    // the server and its sentence is the one shown. The Amount-from-above-
    // Amount-to sentence starts with this, and is about Amount from.
    AMOUNT_ORDER_LEAD: "The rule's Amount from (",

    // The amount box a refused save is about ('amount_min', 'amount_max'),
    // and the server's sentence for it; null when the refusal is about
    // something else.
    amountProblem(err) {
        if (!err || err.status !== 422) return null;
        const detail = err.detail;
        if (typeof detail === 'string') {
            return detail.startsWith(BankRulesPage.AMOUNT_ORDER_LEAD) ? { field: 'amount_min', message: detail } : null;
        }
        if (!Array.isArray(detail)) return null;
        let field = null;
        const said = [];
        for (const d of detail) {
            const loc = (d && d.loc) || [];
            const key = loc.includes('amount_min') ? 'amount_min' : loc.includes('amount_max') ? 'amount_max' : null;
            if (!key) continue;
            field = field || key;
            said.push(d.message || d.msg);
        }
        return field ? { field, message: said.filter(Boolean).join(' ') || err.message } : null;
    },

    _amountBox(field) {
        return document.getElementById(field === 'amount_max' ? 'bank-rule-amount-max' : 'bank-rule-amount-min');
    },

    // The sentence under the amount boxes, said to a screen reader (the
    // boxes are described by it), the box marked invalid and the keyboard
    // put on it.
    showAmountProblem(problem) {
        BankRulesPage.clearAmountProblem();
        const out = document.getElementById('bank-rule-amount-error');
        if (out) { out.textContent = problem.message; out.hidden = false; }
        const box = BankRulesPage._amountBox(problem.field);
        if (box) {
            if (box.setAttribute) box.setAttribute('aria-invalid', 'true');
            if (box.focus) box.focus();
        }
    },

    clearAmountProblem() {
        const out = document.getElementById('bank-rule-amount-error');
        if (out) { out.textContent = ''; out.hidden = true; }
        for (const field of ['amount_min', 'amount_max']) {
            const box = BankRulesPage._amountBox(field);
            if (box && box.removeAttribute) box.removeAttribute('aria-invalid');
        }
    },

    // What a rule's amount asks for, in words, for the list ('' for none):
    // "25.00 out", "20.00 to 30.00", "300.00 or more in".
    amountText(r) {
        const money = v => Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        const lo = r.amount_min === null || r.amount_min === undefined ? null : money(r.amount_min);
        const hi = r.amount_max === null || r.amount_max === undefined ? null : money(r.amount_max);
        let text = '';
        if (lo !== null && hi !== null) text = lo === hi ? lo : `${lo} to ${hi}`;
        else if (lo !== null) text = `${lo} or more`;
        else if (hi !== null) text = `${hi} or less`;
        const way = r.amount_direction === 'out' ? 'money out' : r.amount_direction === 'in' ? 'money in' : '';
        if (!way) return text;
        return text ? `${text}, ${way}` : `Any amount, ${way}`;
    },

    // One save at a time: a second click or Enter while the first is still
    // out would post the vendor and the rule twice (#1221).
    async save(e, id) {
        e.preventDefault();
        if (BankRulesPage._saving) return;
        BankRulesPage._saving = true;
        const btn = e.target.querySelector ? e.target.querySelector('button[type="submit"]') : null;
        if (btn) btn.disabled = true;
        try {
            await BankRulesPage._save(e, id);
        } finally {
            BankRulesPage._saving = false;
            if (btn) btn.disabled = false;
        }
    },

    async _save(e, id) {
        const data = Object.fromEntries(new FormData(e.target).entries());
        // a pattern of only `*` or spaces is refused here as the server
        // refuses it, in its sentence (W-193)
        const bad = BankRulesPage.ruleProblem(data);
        if (bad) {
            const input = e.target.querySelector(`[name="${bad.field}"]`);
            if (input) { input.setCustomValidity(bad.problem); input.reportValidity(); input.focus(); }
            toast(bad.problem, 'error');
            return;
        }
        BankRulesPage.clearAmountProblem();
        // "any" reads the payee alone: the description box is hidden and
        // its text, whatever is left in it, is not kept with the rule
        data.description_pattern = (data.description_join || 'none') === 'none'
            ? null : ((data.description_pattern || '').trim() || null);
        let vendor = null;
        try { vendor = await BankRulesPage._newVendor(e.target); } catch (err) { toast(err.message, 'error'); return; }
        if (vendor) data.vendor_id = vendor.id;
        data.account_id = data.account_id ? parseInt(data.account_id) : null;
        data.vendor_id = data.vendor_id ? parseInt(data.vendor_id) : null;
        data.customer_id = data.customer_id ? parseInt(data.customer_id) : null;
        data.memo = (data.memo || '').trim() || null;
        // a rule's amount (#1351): a blank box is no limit, and no
        // direction is either; the server checks the figures
        data.amount_min = BankRulesPage.amountField(data.amount_min);
        data.amount_max = BankRulesPage.amountField(data.amount_max);
        data.amount_direction = data.amount_direction || null;
        // a picker that isn't on the form (no classes, no jobs) leaves the
        // rule's own as it is
        if ('class_id' in data) data.class_id = data.class_id ? parseInt(data.class_id) : null;
        if ('job_id' in data) data.job_id = data.job_id ? parseInt(data.job_id) : null;
        // where on that job the cost belongs (#1501)
        BankRulesPage.costsData(data, BankRulesPage._ruleCosts);
        data.priority = parseInt(data.priority) || 0;
        data.is_active = data.is_active === 'true';
        const made = vendor && vendor.added ? `; vendor "${vendor.name}" added` : '';
        try {
            if (id) { await API.put(`/bank-rules/${id}`, data); toast(`Rule updated${made}`); }
            else { await API.post('/bank-rules', data); toast(`Rule created${made}`); }
        } catch (err) {
            // an amount the server refuses: its sentence under the boxes,
            // on the box it is about; the form stays open as typed
            const amount = BankRulesPage.amountProblem(err);
            if (amount) BankRulesPage.showAmountProblem(amount);
            // the vendor is made and stays picked on the form; only the rule is not
            toast(made ? `Vendor "${vendor.name}" was added, but the rule was not saved: ${err.message}` : err.message, 'error');
            return;
        }
        try {
            const after = BankRulesPage._afterSave;
            BankRulesPage._afterSave = null;
            // a vendor this form made, now or on an earlier try or by the
            // panel's own Save, goes to the screen that opened it
            if (after) { await after({ vendor: vendor || BankRulesPage._formVendor(data.vendor_id) }); return; }
            closeModal();
            App.navigate('#/bank-rules');
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteRule(id) {
        if (!(await askConfirm('Delete this rule?', { danger: true }))) return;
        try {
            const out = await API.del(`/bank-rules/${id}`);
            // the category it set on lines waiting in To Review goes with
            // it (#1578)
            const n = (out && out.lines_changed) || 0;
            toast(n ? `Rule deleted; the category it set changed on ${BankRulesPage.lineCount(n)} in To Review` : 'Rule deleted');
            App.navigate('#/bank-rules');
        } catch (err) { toast(err.message, 'error'); }
    },

    // every bank and card account's To Review (#1577); an account's own
    // To Review has its own Apply rules
    async applyAll() {
        try {
            const result = await API.post('/bank-rules/apply');
            toast(BankRulesPage.applyMessage(result));
        } catch (err) { toast(err.message, 'error'); }
    },

    lineCount(n) { return `${n} line${n === 1 ? '' : 's'}`; },

    // Why a run changed nothing: no rule is on, no line matches one, or the
    // lines the rules match were left as they are, and for which reason. An
    // answer without the counts (an older server) says nothing more.
    whyUnchanged(result) {
        const r = result || {};
        if (typeof r.rules_matched !== 'number') return '';
        if (!r.active_rules) return 'No rule is active.';
        if (!r.rules_matched) return 'No line there matches an active rule.';
        const of = (n, one, many) => `${n} ${n === 1 ? one : many}`;
        const parts = [];
        if (r.already_set) parts.push(of(r.already_set, 'already has its rule’s category', 'already have their rule’s category'));
        if (r.kept_by_hand) parts.push(of(r.kept_by_hand, 'keeps a category picked by hand', 'keep a category picked by hand'));
        if (r.without_category) parts.push(of(r.without_category, 'follows a rule that sets no category', 'follow a rule that sets no category'));
        const lines = BankRulesPage.lineCount(r.rules_matched);
        return parts.length ? `The rules match ${lines}: ${parts.join(', ')}.` : `The rules match ${lines}.`;
    },

    // What a run of the rules did (#1578): the lines whose category
    // changed, by account (#1577); a category picked by hand is never
    // replaced, so it is not counted. `where` names the one account a run
    // was on ("Checking"); left out, the run was on every account.
    applyMessage(result, where = null) {
        const n = (result && result.matched) || 0;
        const accounts = (result && result.accounts) || [];
        if (!n) {
            const none = where ? `No categories changed in ${where}'s To Review.` : 'No categories changed in To Review.';
            const why = BankRulesPage.whyUnchanged(result);
            return why ? `${none} ${why}` : none;
        }
        const lines = BankRulesPage.lineCount(n);
        if (accounts.length <= 1) {
            const name = where || (accounts[0] && accounts[0].name);
            return name ? `Categories changed on ${lines} in ${name}.` : `Categories changed on ${lines}.`;
        }
        return `Categories changed on ${lines}: ${accounts.map(a => `${a.changed} in ${a.name}`).join(', ')}.`;
    },
};

// The rule's Category Account adds a new account (#492, the shared quick
// add of #485): of the kinds a rule files under, picked on save, and the
// keyboard goes back to the picker.
if (typeof AccountQuickAdd !== 'undefined') {
    AccountQuickAdd.register('bank-rule', {
        types: BankRulesPage.CATEGORY_TYPES,
        compact: true,
        chart: () => BankRulesPage._accounts,
    });
}
