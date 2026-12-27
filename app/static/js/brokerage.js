/**
 * Brokerage (#1696): a real estate company's deals, agents and commission
 * plans.
 *
 *   #/brokerage/deals       the deals
 *   #/brokerage/deals/12    one deal: its commission statement in full, Close
 *                           Deal, Reopen, the two papers that print, and its
 *                           earnest money, whoever holds it
 *   #/brokerage/agents      the agents, what each owes, and the teams
 *   #/brokerage/plans       the commission plans
 *   #/brokerage/trust       the bank accounts that hold earnest money, and what
 *                           the state's trust account rule asks for
 *   #/brokerage/trust/2     one of them: its bank, the brokerage's own money in
 *                           it, and its monthly statements
 *
 * An administrator's pages, shown to a Real Estate company that turned
 * Brokerage on (Settings → Company → Features). Every figure comes from the
 * server (app/services/brokerage.py); nothing here works out a commission.
 */
const BrokeragePage = {
    SIDES: { listing: 'Listing side', buyer: 'Buyer side', both: 'Both sides' },
    DEAL_TYPES: { sale: 'Sale', lease: 'Lease' },
    STATUSES: { pending: 'Pending', closed: 'Closed', fell_through: 'Fell through' },
    _BADGES: { pending: 'badge-sent', closed: 'badge-paid', fell_through: 'badge-void' },
    FEE_KINDS: { fee: 'Per-deal fee', franchise: 'Franchise fee', team: 'Team split' },
    TIMINGS: {
        before_split: 'Before the split',
        agent_share: "From the agent's share",
        company_share: "From the company's share",
    },
    TIER_METHODS: {
        split_deal: 'Split that deal at the tier',
        next_deal: 'Start with the next deal',
    },
    HOLDERS: {
        title_company: 'Title company', closing_company: 'Closing company', attorney: 'Attorney',
        other_brokerage: 'The other brokerage', other: 'Someone else',
    },
    RELEASES: { closing: 'At the closing', fell_through: 'The deal fell through' },
    PAID_BY: { check: 'Check', cash: 'Cash', electronic: 'Electronic payment', other: 'Another way' },
    CLOCKS: { contract: 'The day the contract was accepted and signed', receipt: 'The day the money was received' },
    DIRECTIONS: { written: 'Written direction of all principals', contract: "The signed contract's own terms", court: 'A court order' },
    OUTCOMES: { release: 'Written release from all parties', court: 'A civil action was filed', state: 'The money was turned over to the State' },
    OWN_KINDS: { in: 'Put Money In', fee: 'Bank Service Charge', out: 'Take Money Out' },
    // how an item under a state's rule is marked: [words, badge]
    _ITEMS: {
        late: ['Late', 'badge-void'], hold: ['Hold', 'badge-void'], due: ['Due', 'badge-sent'],
        todo: ['To do', 'badge-sent'], past: ['On file', 'badge-draft'], note: ['Note', 'badge-draft'],
    },
    MONTHS: ['January', 'February', 'March', 'April', 'May', 'June', 'July',
        'August', 'September', 'October', 'November', 'December'],

    _teams: [],
    _choices: { agents: [], plans: [], vendors: [] },
    _row: 0,

    // ---- small helpers -------------------------------------------------------
    // a box's value, trimmed; blank is null
    _blank(v) {
        const t = v === undefined || v === null ? '' : String(v).trim();
        return t === '' ? null : t;
    },

    _id(v) { return v ? parseInt(v, 10) : null; },

    _val(v) { return v === undefined || v === null ? '' : escapeHtml(String(v)); },

    // The form's named boxes; the repeating rows' boxes carry data-field instead.
    _values(form) {
        const out = {};
        for (const el of form.querySelectorAll('input, select, textarea')) {
            if (el.name) out[el.name] = el.type === 'checkbox' ? el.checked : el.value;
        }
        return out;
    },

    // What the repeating rows of one kind hold, in the order shown.
    _rows(form, kind) {
        return [...form.querySelectorAll(`[data-brk-row="${kind}"]`)].map(tr => {
            const out = {};
            for (const el of tr.querySelectorAll('[data-field]')) out[el.dataset.field] = el.type === 'checkbox' ? el.checked : el.value;
            return out;
        });
    },

    // A percent as it reads: "70%", "2.75%".
    pctWords(v) { return `${Number(v || 0)}%`; },

    _opts(map, value) {
        return Object.entries(map).map(([k, words]) => `<option value="${k}" ${k === value ? 'selected' : ''}>${words}</option>`).join('');
    },

    // A choice of records; one chosen before that is no longer offered (made
    // inactive since) stays, by the name the record carries.
    _pick(list, value, blank, name) {
        const rows = [...list];
        if (value && !rows.some(x => x.id === value)) rows.push({ id: value, name: name || 'Inactive' });
        return `${blank === null ? '' : `<option value="">${blank}</option>`}${rows.map(x =>
            `<option value="${Number(x.id)}" ${x.id === value ? 'selected' : ''}>${escapeHtml(x.name)}</option>`).join('')}`;
    },

    _problem(err) { return `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`; },

    // ---- deals ---------------------------------------------------------------
    async renderDeals() {
        let list;
        try { list = await API.get('/brokerage/deals'); }
        catch (err) { return BrokeragePage._problem(err); }
        return `
            <div class="page-header"><h2>Deals</h2>${hintList('Deals', [
                { text: "One record for each side of a sale or a lease. Each deal has a job of its own, so what it brought in, what it cost and its profit show on the job too." },
                { name: 'Closing a deal', text: 'Open the deal to see its commission statement in full. Nothing posts until Close Deal.' },
                { name: 'Fell through', text: 'A deal that will not close stays on file, marked fell through, and posts nothing.' },
            ])}
                <div class="btn-group"><button class="btn btn-primary" data-write onclick="BrokeragePage.showDealForm()">+ New Deal</button></div>
            </div>
            ${BrokeragePage.dealListHtml(list)}`;
    },

    // Pure, so tests read it.
    dealListHtml(list) {
        if (!list.length) return '<div class="empty-state"><p>No deals yet. Set up a commission plan and an agent first, then add each sale or lease side you are working on.</p></div>';
        return listViewHtml({
            id: 'brokerage-deal-list',
            name: 'deals',
            columns: [
                { label: 'Property', key: 'property_address' }, { label: 'Client', key: 'customer_name' },
                { label: 'Side', key: 'side_words' }, 'Agents',
                { label: 'Price', cls: 'amount', key: 'price' }, { label: 'Commission', cls: 'amount', key: 'gross_commission' },
                { label: 'Closing', key: 'closing' },
                { label: 'Status', key: 'status_words' }, 'Actions',
            ],
            sort: { id: 'brokerage-deal-list' },
            filter: {
                id: 'brokerage-deal-status', label: 'Status',
                options: Object.entries(BrokeragePage.STATUSES),
            },
            items: list.map(d => ({ ...d, closing: d.closed_date || d.expected_closing_date || '' })),
            row: BrokeragePage.dealRowHtml,
        });
    },

    _badge(d) {
        return `<span class="badge ${BrokeragePage._BADGES[d.status] || 'badge-draft'}">${escapeHtml(d.status_words)}</span>`;
    },

    dealRowHtml(d) {
        const id = Number(d.id);
        const says = verb => `aria-label="${escapeHtml(`${verb} ${d.property_address}`)}"`;
        const when = d.closed_date ? formatDate(d.closed_date) : d.expected_closing_date ? `${formatDate(d.expected_closing_date)} (expected)` : 'not set';
        return `<tr data-id="${id}"${d.status === 'fell_through' ? ' class="row--dim"' : ''}>
            <td><a href="#/brokerage/deals/${id}">${escapeHtml(d.property_address)}</a></td>
            <td>${escapeHtml(d.customer_name)}</td>
            <td>${escapeHtml(d.side_words)}</td>
            <td>${d.agent_names.length ? escapeHtml(d.agent_names.join(', ')) : 'none yet'}</td>
            <td class="amount">${formatCurrency(d.price)}</td>
            <td class="amount">${formatCurrency(d.gross_commission)}</td>
            <td>${when}</td>
            <td>${BrokeragePage._badge(d)}</td>
            <td class="actions">
                ${rowAction('Open', `App.navigate('#/brokerage/deals/${id}')`, { attrs: says('Open'), read: true })}
                ${rowAction('Edit', `BrokeragePage.showDealForm(${id})`, { attrs: `data-write ${says('Edit')}` })}
                ${rowAction('Delete', `BrokeragePage.removeDeal(${id})`, { cls: 'btn-danger', attrs: `data-write data-destructive ${says('Delete')}`, off: d.can_delete ? '' : d.cannot_delete_reason })}
            </td>
        </tr>`;
    },

    async removeDeal(id) {
        if (!(await askConfirm('Delete this deal? Its job goes with it when nothing else is on the job.', { danger: true }))) return;
        try {
            const r = await API.del(`/brokerage/deals/${Number(id)}`);
            toast((r && r.message) || 'Deal deleted');
            App.navigate('#/brokerage/deals');
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- one deal ------------------------------------------------------------
    // The statement for a day, or why there is none yet.
    async _statement(id, on) {
        const q = on ? `?on=${encodeURIComponent(on)}` : '';
        try { return { s: await API.get(`/brokerage/deals/${Number(id)}/statement${q}`), why: '' }; }
        catch (err) { return { s: null, why: err.message }; }
    },

    async renderDeal(id) {
        let deal;
        try { deal = await API.get(`/brokerage/deals/${Number(id)}`); }
        catch (err) { return BrokeragePage._problem(err); }
        const st = deal.status === 'fell_through' ? { s: null, why: '' } : await BrokeragePage._statement(id);
        return BrokeragePage.dealHtml(deal, st);
    },

    // Pure, so tests read it.
    dealHtml(d, st) {
        const id = Number(d.id);
        const closed = d.status === 'closed';
        const fact = (label, value) => (value ? `<div><dt style="font-size:12px;color:var(--text-muted);">${label}</dt><dd style="margin:0;">${value}</dd></div>` : '');
        const place = [d.property_city, [d.property_state, d.property_zip].filter(Boolean).join(' ')].filter(Boolean).join(', ');
        const paper = (label, doc) => `<span style="margin-right:18px;">${label}
                ${rowAction('Print', `BrokeragePage.printDoc(${id}, '${doc}')`, { attrs: `aria-label="Print the ${label.toLowerCase()}"`, read: true })}
                ${rowAction('Save PDF', `BrokeragePage.savePdf(${id}, '${doc}')`, { attrs: `aria-label="Save PDF of the ${label.toLowerCase()}"`, read: true })}</span>`;
        const buttons = closed
            ? rowAction('Reopen', `BrokeragePage.reopen(${id})`, { cls: 'btn-danger', attrs: 'data-write data-destructive', off: d.cannot_reopen_reason || '' })
            : d.status === 'fell_through'
                ? rowAction('Back to Pending', `BrokeragePage.setStatus(${id}, 'pending')`, { attrs: 'data-write' })
                : `${rowAction('Close Deal', `BrokeragePage.showClose(${id})`, { cls: 'btn-primary', attrs: 'data-write', off: st.s ? '' : st.why })}
                   ${rowAction('Fell Through', `BrokeragePage.setStatus(${id}, 'fell_through')`, { attrs: 'data-write' })}`;
        const bills = d.bills.length ? `<h3 style="font-size:14px;margin:20px 0 6px;">Bills this deal made</h3>
            <div class="table-container"><table aria-label="Bills this deal made">
                <thead><tr><th scope="col">Bill</th><th scope="col">Payee</th><th scope="col" class="amount">Amount</th><th scope="col" class="amount">Still owed</th><th scope="col">Status</th></tr></thead>
                <tbody>${d.bills.map(b => `<tr><td><a href="#/bills/${Number(b.id)}">${escapeHtml(b.bill_number)}</a></td><td>${escapeHtml(b.vendor_name)}</td>
                    <td class="amount">${formatCurrency(b.total)}</td><td class="amount">${formatCurrency(b.balance_due)}</td><td>${statusBadge(b.status)}</td></tr>`).join('')}</tbody>
            </table></div>` : '';
        const nothing = d.status === 'fell_through'
            ? '<p>This deal fell through, so nothing was posted.</p>'
            : `<p role="note">${escapeHtml(st.why)}</p>`;
        return `
            <div class="page-header"><h2>${escapeHtml(d.property_address)} ${BrokeragePage._badge(d)}</h2>
                <div class="btn-group">
                    ${rowAction('Edit', `BrokeragePage.showDealForm(${id}, true)`, { attrs: 'data-write' })}
                    ${buttons}
                </div>
            </div>
            <dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px 18px;margin:0 0 16px;">
                ${fact('Client', escapeHtml(d.customer_name))}
                ${fact('City', escapeHtml(place))}
                ${fact('Side', escapeHtml(d.side_words))}
                ${fact(d.deal_type === 'lease' ? 'Rent' : 'Price', formatCurrency(d.price))}
                ${fact('Contract date', formatDate(d.contract_date))}
                ${fact('Expected closing', formatDate(d.expected_closing_date))}
                ${fact('Closed', formatDate(d.closed_date))}
                ${fact('Lead source', escapeHtml(d.lead_source || ''))}
                ${fact('Office', escapeHtml(d.office || ''))}
                ${fact('Closing company', escapeHtml([d.closing_company, d.closing_file_number && `file ${d.closing_file_number}`].filter(Boolean).join(', ')))}
                ${fact(T('Job'), `<a href="#/jobs/${Number(d.job_id)}">${escapeHtml(d.job_name)}</a>`)}
                ${fact('Notes', escapeHtml(d.notes || ''))}
            </dl>
            <div class="settings-h-row"><h3 style="margin:0;font-size:14px;">Commission Statement</h3>${hintList('Commission Statement', [
                { text: "The commission, each agent's part line by line under the agent's plan, and the company's share." },
                { name: 'Before closing', text: 'The figures are for the expected closing date, or today without one. Close Deal shows them again for the date you choose.' },
                { name: 'Correcting a closed deal', text: 'Reopen reverses what it posted and makes it pending again. Correct it and close it again; the audit log keeps both. Void the payment first if the bill is already paid.' },
            ])}</div>
            ${st.s ? `${BrokeragePage.statementHtml(st.s)}
            <p style="margin:12px 0;">${paper('Commission statement', 'statement')} ${paper('Disbursement instruction', 'disbursement')}
                ${hint('The disbursement instruction tells the closing company who to pay out of the commission: each agent and brokerage paid at closing, and the rest to you.', 'Disbursement instruction')}</p>` : nothing}
            ${bills}
            ${BrokeragePage.earnestHtml(d)}`;
    },

    // The statement as the server figured it, every line of it. Pure, so
    // tests read it.
    statementHtml(s) {
        const row = l => `<tr${l.kind === 'line' ? '' : ' style="font-weight:600"'}><td>${escapeHtml(l.label)}</td><td class="amount">${formatCurrency(l.amount)}</td></tr>`;
        const table = (name, rows) => `<div class="table-container" style="margin-bottom:12px;"><table aria-label="${escapeHtml(name)}">
                <thead><tr><th scope="col">${escapeHtml(name)}</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${rows}</tbody></table></div>`;
        const total = (label, amount) => ({ label, amount, kind: 'total' });
        const how = p => (p.paid_at_closing ? 'Paid by the closing company' : s.posted ? 'On a bill' : 'A bill is made');
        return `<div class="brokerage-statement">
            <p style="margin:6px 0 10px;"><strong>${s.posted ? 'Closed' : 'If it closes'} ${formatDate(s.date)}.</strong> ${s.posted ? 'This is what was posted.' : 'Nothing is posted yet.'}</p>
            ${s.warnings.map(w => `<p role="note" style="border-left:3px solid #b45309;padding-left:8px;margin:0 0 8px;">${escapeHtml(w)}</p>`).join('')}
            ${table('Commission', [total(s.gross_label, s.gross), ...s.referrals.map(r => ({ ...r, kind: 'line' }))].map(row).join(''))}
            ${s.agents.map(a => table(`${a.name}, ${a.plan_name} plan`, a.lines.map(row).join(''))
                + a.notes.map(n => `<p style="font-size:12px;color:var(--text-muted);margin:-6px 0 12px;">${escapeHtml(n)}</p>`).join('')).join('')}
            ${table("Company's share", [...s.company_lines, total("Company's share", s.company_share)].map(row).join(''))}
            ${s.payables.length ? `<div class="table-container"><table aria-label="Who is paid">
                <thead><tr><th scope="col">Who is paid</th><th scope="col">For</th><th scope="col">How</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${s.payables.map(p => `<tr><td>${escapeHtml(p.name)}</td><td>${escapeHtml(p.label)}</td><td>${how(p)}</td><td class="amount">${formatCurrency(p.amount)}</td></tr>`).join('')}
                <tr style="font-weight:600"><td colspan="3">The brokerage receives</td><td class="amount">${formatCurrency(s.to_brokerage)}</td></tr>
                ${Number(s.from_trust) ? `<tr><td colspan="3">Out of the earnest money you hold in trust</td><td class="amount">${formatCurrency(s.from_trust)}</td></tr>
                <tr><td colspan="3">From the closing company</td><td class="amount">${formatCurrency(s.from_closing)}</td></tr>` : ''}</tbody></table></div>` : ''}
        </div>`;
    },

    // ---- earnest money, whoever holds it -------------------------------------
    // Pure, so tests read it.
    earnestHtml(d) {
        if (!d.trust) return '';
        const id = Number(d.id);
        const says = (verb, what) => `aria-label="${escapeHtml(`${verb} ${what}`)}"`;
        const outside = d.earnest_held.map(h => `<tr>
                <td>${escapeHtml(h.holder_name)}</td><td>${BrokeragePage.HOLDERS[h.holder_kind] || ''}</td>
                <td class="amount">${formatCurrency(h.amount)}</td><td>${h.delivered_date ? formatDate(h.delivered_date) : 'not yet'}</td>
                <td>${h.released_date ? escapeHtml([formatDate(h.released_date), BrokeragePage.RELEASES[h.release_reason], h.released_to && `to ${h.released_to}`].filter(Boolean).join(', ')) : 'still held'}</td>
                <td class="actions">
                    ${rowAction('Edit', `BrokeragePage.showHeldForm(${id}, ${Number(h.id)})`, { attrs: `data-write ${says('Edit earnest money held by', h.holder_name)}` })}
                    ${rowAction('Delete', `BrokeragePage.removeHeld(${id}, ${Number(h.id)})`, { cls: 'btn-danger', attrs: `data-write data-destructive ${says('Delete earnest money held by', h.holder_name)}` })}
                </td></tr>`).join('');
        const t = d.trust;
        const state = t.state || { rule: null, items: [] };
        // under a state's rule its own items say what is left to do
        const said = state.items.some(i => ['late', 'hold', 'due', 'todo'].includes(i.kind));
        const held = Number(t.balance) > 0;
        const due = Number(t.commission_due) > 0;
        const why = held ? '' : 'This deal has no money in trust';
        const over = held && d.status !== 'pending' && !due && !said
            ? `<p role="note">${formatCurrency(t.balance)} is still held in trust for this deal, which ${d.status === 'closed' ? 'has closed' : 'fell through'}. Pay it out to whoever it belongs to.</p>` : '';
        const buttons = t.has_account ? `<p style="margin:8px 0;">
                ${rowAction('Receive Money', `BrokeragePage.showTrustForm(${id}, 'receipt')`, { attrs: 'data-write' })}
                ${rowAction('Pay Out', `BrokeragePage.showTrustForm(${id}, 'closing')`, { attrs: 'data-write', off: why })}
                ${due ? rowAction('Move Commission', `BrokeragePage.showTrustForm(${id}, 'commission')`, { attrs: 'data-write', off: why }) : ''}
                ${state.rule ? rowAction('Escrow Record', `BrokeragePage.showEscrowForm(${id})`, { attrs: 'data-write' }) : ''}
                ${t.ledgers.length ? `<a href="#/reports/brokerage-trust-ledger?deal_id=${id}" style="margin-left:8px;">Trust ledger to print</a>` : ''}</p>`
            : '<p>To hold earnest money yourself, mark the bank account it is kept in under <a href="#/brokerage/trust">Trust Accounts</a>.</p>';
        return `<section aria-labelledby="brokerage-earnest-h" style="margin-top:24px;">
            <div class="settings-h-row"><h3 id="brokerage-earnest-h" style="margin:0;font-size:14px;">Earnest Money</h3>${hintList('Earnest Money', [
                { name: 'Held by someone else', text: 'A record of who holds it, when it was delivered and when it was released. Nothing posts to your books.' },
                { name: 'Held by you', text: "Kept in a bank account marked as a trust account, on this deal's own ledger. It is money you owe to others, not income, and the ledger can't go below zero." },
                { name: 'Corrections', text: 'Void an entry to reverse it, then enter it again. The ledger and the audit log keep both.' },
            ])}</div>
            <h4 style="font-size:13px;margin:12px 0 6px;">Held by someone else</h4>
            ${outside ? `<div class="table-container"><table aria-label="Earnest money held by someone else">
                <thead><tr><th scope="col">Holder</th><th scope="col">Who that is</th><th scope="col" class="amount">Amount</th><th scope="col">Delivered</th><th scope="col">Released</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${outside}</tbody></table></div>` : ''}
            <p style="margin:8px 0;">${outside ? '' : 'None. '}${rowAction('Add Holder', `BrokeragePage.showHeldForm(${id})`, { attrs: 'data-write' })}</p>
            <h4 style="font-size:13px;margin:12px 0 6px;">Held by you, in trust: ${formatCurrency(t.balance)}</h4>
            ${due ? `<p role="note">${formatCurrency(t.commission_due)} of your commission on this deal is still in trust. Move it to your operating account.</p>` : ''}${over}
            ${state.rule ? `${BrokeragePage.itemsHtml(state.items)}<p style="font-size:12px;color:var(--text-muted);">${escapeHtml(state.rule)}</p>` : ''}
            ${t.ledgers.map(l => BrokeragePage.ledgerHtml(id, l, !!state.rule)).join('')}
            ${buttons}
        </section>`;
    },

    // Due dates and warnings under a state's rule, each with its subsection.
    // Pure, so tests read it.
    itemsHtml(items) {
        if (!items.length) return '';
        return `<ul aria-label="Due dates and warnings" style="list-style:none;margin:8px 0;padding:0;">${items.map(i => {
            const [words, badge] = BrokeragePage._ITEMS[i.kind];
            return `<li style="margin:0 0 6px;"><span class="badge ${badge}">${words}</span> ${escapeHtml(i.text)} <span style="font-size:12px;color:var(--text-muted);">${escapeHtml(i.cite)}</span></li>`;
        }).join('')}</ul>`;
    },

    // One deal's ledger in one trust account; `details` where a state's rule
    // asks when a receipt was deposited. Pure, so tests read it.
    ledgerHtml(dealId, l, details = false) {
        const rows = l.entries.map(e => {
            const eid = Number(e.id);
            const receipt = e.kind === 'receipt';
            const what = `${e.kind_words}, ${formatDate(e.date)}, ${formatCurrency(e.amount)}`;
            const says = verb => `aria-label="${escapeHtml(`${verb}: ${what}`)}"`;
            const amount = on => (on && !e.voided ? formatCurrency(e.amount) : '');
            return `<tr${e.voided ? ' class="row--dim"' : ''}>
                <td>${formatDate(e.date)}</td>
                <td><a href="#/journal/${Number(e.transaction_id)}">${escapeHtml(e.kind_words)}</a>${e.voided ? ` <span class="badge badge-void">void</span> ${formatCurrency(e.amount)}` : ''}</td>
                <td>${escapeHtml(e.party || e.to_account_name || '')}</td><td>${escapeHtml(e.reference || '')}</td>
                <td class="amount">${amount(receipt)}</td><td class="amount">${amount(!receipt)}</td><td class="amount">${formatCurrency(e.running)}</td>
                <td class="actions">
                    ${receipt ? rowAction('Print Receipt', `BrokeragePage.printReceipt(${eid})`, { attrs: says('Print the receipt'), read: true }) : ''}
                    ${receipt ? rowAction('Save PDF', `BrokeragePage.saveReceipt(${eid})`, { attrs: says('Save PDF of the receipt'), read: true }) : ''}
                    ${receipt && details ? rowAction('Deposit Details', `BrokeragePage.showReceiptForm(${Number(dealId)}, ${eid})`, { attrs: `data-write ${says('Deposit details')}`, off: e.voided ? 'This receipt is void' : '' }) : ''}
                    ${rowAction('Void', `BrokeragePage.voidTrust(${Number(dealId)}, ${eid})`, { cls: 'btn-danger', attrs: `data-write data-destructive ${says('Void')}`, off: e.voided ? 'Already void' : e.cannot_void_reason || '' })}
                </td></tr>`;
        }).join('');
        const name = escapeHtml(l.account_name);
        return `<div class="table-container" style="margin-bottom:8px;"><table aria-label="Trust ledger, ${name}">
                <thead><tr><th scope="col">Date</th><th scope="col">${name}</th><th scope="col">From or to</th><th scope="col">Check or reference</th><th scope="col" class="amount">Received</th><th scope="col" class="amount">Paid out</th><th scope="col" class="amount">Balance</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody></table></div>`;
    },

    printReceipt(id) { window.open(`/api/brokerage/trust/${Number(id)}/receipt/print`, '_blank'); },
    saveReceipt(id) { window.open(`/api/brokerage/trust/${Number(id)}/receipt/pdf`, '_blank'); },

    async voidTrust(dealId, id) {
        if (!(await askConfirm("Void this entry? It is reversed in the books, and both stay on the deal's ledger.", { danger: true }))) return;
        try {
            await API.post(`/brokerage/trust/${Number(id)}/void`, {});
            toast('Entry voided');
            App.navigate(`#/brokerage/deals/${Number(dealId)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // `kind`: receipt, commission, or what Pay Out starts on
    async showTrustForm(id, kind) {
        let deal, trusts, accounts;
        try {
            [deal, trusts, accounts] = await Promise.all([API.get(`/brokerage/deals/${Number(id)}`),
                API.get('/brokerage/trust-accounts'), API.get('/accounts?active_only=true')]);
        } catch (err) { toast(err.message, 'error'); return; }
        const marked = new Set(trusts.map(t => t.account_id));
        const from = kind === 'receipt' ? trusts.filter(t => t.is_active).map(t => ({ id: t.account_id, name: t.name }))
            : deal.trust.ledgers.filter(l => Number(l.balance) > 0).map(l => ({ id: l.account_id, name: `${l.account_name} (${formatCurrency(l.balance)})` }));
        const title = { receipt: 'Receive Money', commission: 'Move Commission' }[kind] || 'Pay Out';
        openModal(`${title}: ${escapeHtml(deal.property_address)}`,
            BrokeragePage.trustFormHtml(deal, kind, from, accounts.filter(a => a.bank_kind === 'bank' && !marked.has(a.id))));
    },

    // Who a payment goes to, in a sale's words or a lease's.
    _payKinds(d) {
        const lease = d.deal_type === 'lease';
        return {
            closing: 'The closing company', refund: `Back to the ${lease ? 'tenant' : 'buyer'}`,
            default: `The ${lease ? 'landlord' : 'seller'}, on a default`, other: 'Someone else',
        };
    },

    // Pure, so tests read it.
    trustFormHtml(d, kind, from, banks) {
        const v = BrokeragePage._val;
        const receipt = kind === 'receipt';
        const move = kind === 'commission';
        const amount = move ? Math.min(Number(d.trust.commission_due), Number(d.trust.balance)).toFixed(2) : '';
        const state = d.trust.state || { rule: null };
        const notes = receipt || move ? [] : state.pay_notes || [];
        return `<form id="brokerage-trust-form" data-kind="${escapeHtml(kind)}" onsubmit="BrokeragePage.saveTrust(event, ${Number(d.id)}, this.dataset.kind)" data-amount-form>
                ${notes.map(n => `<p role="note" style="margin:0 0 10px;">${escapeHtml(n)}</p>`).join('')}
                <div class="form-grid">
                    <div class="form-group"><label for="brk-trust-date">Date *</label>
                        <input id="brk-trust-date" name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label for="brk-trust-account">${receipt ? 'Trust account' : 'Out of trust account'} *</label>
                        <select id="brk-trust-account" name="account_id" required>${BrokeragePage._pick(from, null, from.length === 1 ? null : 'Select...')}</select></div>
                    ${receipt || move ? '' : `<div class="form-group"><label for="brk-trust-kind">Paid to</label>
                        <select id="brk-trust-kind" name="kind" onchange="BrokeragePage.payKindChanged(this)" data-closer="${v(d.closing_company)}">${BrokeragePage._opts(BrokeragePage._payKinds(d), kind)}</select></div>`}
                    ${move ? `<div class="form-group"><label for="brk-trust-to">To operating account *</label>
                        <select id="brk-trust-to" name="to_account_id" required>${BrokeragePage._pick(banks, null, banks.length === 1 ? null : 'Select...')}</select></div>`
        : `<div class="form-group"><label for="brk-trust-party">${receipt ? 'Received from' : 'Name'} *</label>
                        <input id="brk-trust-party" name="party" required maxlength="200" autocomplete="off" value="${receipt ? '' : v(d.closing_company)}"></div>`}
                    <div class="form-group"><label for="brk-trust-amount">Amount ($) *</label>
                        <input id="brk-trust-amount" name="amount" class="money" type="number" step="any" required value="${amount}"></div>
                    <div class="form-group"><label for="brk-trust-ref">Check or reference</label>
                        <input id="brk-trust-ref" name="reference" maxlength="60" autocomplete="off"></div>
                    <div class="form-group full-width"><label for="brk-trust-memo">Memo</label>
                        <input id="brk-trust-memo" name="memo" maxlength="500"></div>
                    ${receipt && state.rule ? BrokeragePage._receiptFields({}) : ''}
                </div>
                ${BrokeragePage._saveButtons(receipt ? 'Save Receipt' : move ? 'Move Commission' : 'Save Payment')}
            </form>`;
    },

    // The closing company's name is on the deal; anyone else's is typed.
    payKindChanged(sel) {
        const name = document.getElementById('brk-trust-party');
        if (!name) return;
        const closer = sel.dataset.closer || '';
        if (sel.value === 'closing') name.value = name.value || closer;
        else if (name.value === closer) name.value = '';
    },

    // The form as the API takes it. Pure, so tests read it.
    trustPayload(v, kind) {
        const b = BrokeragePage._blank;
        const out = {
            kind: v.kind || kind, account_id: BrokeragePage._id(v.account_id), date: v.date, amount: b(v.amount),
            reference: b(v.reference), memo: b(v.memo),
        };
        if (kind === 'commission') out.to_account_id = BrokeragePage._id(v.to_account_id);
        else out.party = b(v.party);
        return 'deposited_date' in v ? { ...out, ...BrokeragePage.receiptPayload(v) } : out;
    },

    // ---- what a state's rule asks to have on file ----------------------------
    _receiptFields(e) {
        const v = BrokeragePage._val;
        return `<div class="form-group"><label for="brk-rc-paid">Paid by</label>
                        <select id="brk-rc-paid" name="paid_by"><option value="">Select...</option>${BrokeragePage._opts(BrokeragePage.PAID_BY, e.paid_by)}</select></div>
                    <div class="form-group"><label for="brk-rc-for">On behalf of ${hint('Only when the money is for someone other than the person who handed it over.', 'On behalf of')}</label>
                        <input id="brk-rc-for" name="on_behalf_of" maxlength="200" autocomplete="off" value="${v(e.on_behalf_of)}"></div>
                    <div class="form-group"><label for="brk-rc-deposited">Deposited in the bank</label>
                        <input id="brk-rc-deposited" name="deposited_date" type="date" value="${v(e.deposited_date)}"></div>
                    <div class="form-group"><label for="brk-rc-clock">Time to deposit runs from ${hint('Left alone, it runs from the contract date on the deal, or from the day the money was received when that is later. Choose one if the contract says otherwise.', 'Time to deposit')}</label>
                        <select id="brk-rc-clock" name="deposit_clock"><option value="">The dates on the deal</option>${BrokeragePage._opts(BrokeragePage.CLOCKS, e.deposit_clock)}</select></div>
                    <div class="form-group"><label for="brk-rc-given">Receipt given for cash</label>
                        <input id="brk-rc-given" name="receipt_given_date" type="date" value="${v(e.receipt_given_date)}"></div>`;
    },

    // Pure, so tests read it.
    receiptPayload(v) {
        const b = BrokeragePage._blank;
        return {
            paid_by: b(v.paid_by), on_behalf_of: b(v.on_behalf_of), deposited_date: b(v.deposited_date),
            deposit_clock: b(v.deposit_clock), receipt_given_date: b(v.receipt_given_date),
        };
    },

    async showReceiptForm(dealId, id) {
        let deal;
        try { deal = await API.get(`/brokerage/deals/${Number(dealId)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        const entry = deal.trust.ledgers.flatMap(l => l.entries).find(x => x.id === id) || {};
        openModal(`Deposit Details: ${formatCurrency(entry.amount)} from ${escapeHtml(entry.party)}`,
            `<form id="brokerage-receipt-form" onsubmit="BrokeragePage.saveReceiptForm(event, ${Number(dealId)}, ${Number(id)})">
                <div class="form-grid">${BrokeragePage._receiptFields(entry)}</div>${BrokeragePage._saveButtons('Save Details')}</form>`);
    },

    async saveReceiptForm(e, dealId, id) {
        e.preventDefault();
        try {
            await API.put(`/brokerage/trust/${Number(id)}`, BrokeragePage.receiptPayload(BrokeragePage._values(e.target)));
            toast('Deposit details saved');
            closeModal();
            App.navigate(`#/brokerage/deals/${Number(dealId)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async showEscrowForm(id) {
        let deal;
        try { deal = await API.get(`/brokerage/deals/${Number(id)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Escrow Record: ${escapeHtml(deal.property_address)}`, BrokeragePage.escrowFormHtml(deal));
    },

    // Pure, so tests read it.
    escrowFormHtml(d) {
        const v = BrokeragePage._val;
        const lease = d.deal_type === 'lease';
        const box = (id, name, label, more = '') => `<div class="form-group"><label for="${id}">${label}</label>
                        <input id="${id}" name="${name}" value="${v(d[name])}" ${more}></div>`;
        const head = words => `<h4 class="full-width" style="font-size:13px;margin:8px 0 0;">${words}</h4>`;
        return `<form id="brokerage-escrow-form" onsubmit="BrokeragePage.saveEscrow(event, ${Number(d.id)})">
                <div class="form-grid">
                    ${head('Parties and dates')}
                    ${box('brk-es-seller', 'seller_names', lease ? 'Landlord' : 'Seller', 'maxlength="400" autocomplete="off"')}
                    ${box('brk-es-buyer', 'buyer_names', lease ? 'Tenant' : 'Buyer', 'maxlength="400" autocomplete="off"')}
                    ${box('brk-es-contract', 'contract_date', lease ? 'Lease agreed to' : 'Contract accepted and signed', 'type="date"')}
                    ${box('brk-es-notice', 'notice_date', 'Notice received that it closed or ended', 'type="date"')}
                    ${head('What the money is paid out under')}
                    <div class="form-group"><label for="brk-es-kind">Paid out under ${hint('Leave blank when the money is paid out because the deal closed or ended.', 'Paid out under')}</label>
                        <select id="brk-es-kind" name="direction_kind"><option value="">The closing or the end of the deal</option>${BrokeragePage._opts(BrokeragePage.DIRECTIONS, d.direction_kind)}</select></div>
                    ${box('brk-es-directed', 'direction_date', 'Its date (the last one received)', 'type="date"')}
                    ${box('brk-es-who', 'direction_note', 'Who gave it', 'maxlength="400" autocomplete="off"')}
                    ${head('A dispute over the money')}
                    ${box('brk-es-disputed', 'disputed_date', 'In dispute since', 'type="date"')}
                    ${box('brk-es-why', 'dispute_note', 'What it is about', 'maxlength="500"')}
                    <div class="form-group"><label for="brk-es-outcome">How it ended</label>
                        <select id="brk-es-outcome" name="dispute_outcome"><option value="">Not ended</option>${BrokeragePage._opts(BrokeragePage.OUTCOMES, d.dispute_outcome)}</select></div>
                    ${box('brk-es-ended', 'dispute_outcome_date', 'Ended on', 'type="date"')}
                </div>
                ${BrokeragePage._saveButtons('Save Record')}
            </form>`;
    },

    async saveEscrow(e, id) {
        e.preventDefault();
        const body = Object.fromEntries(Object.entries(BrokeragePage._values(e.target)).map(([k, v]) => [k, BrokeragePage._blank(v)]));
        try {
            await API.put(`/brokerage/deals/${Number(id)}/escrow`, body);
            toast('Escrow record saved');
            closeModal();
            App.navigate(`#/brokerage/deals/${Number(id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async saveTrust(e, id, kind) {
        e.preventDefault();
        try {
            await API.post(`/brokerage/deals/${Number(id)}/trust`, BrokeragePage.trustPayload(BrokeragePage._values(e.target), kind));
            toast({ receipt: 'Money received', commission: 'Commission moved' }[kind] || 'Payment saved');
            closeModal();
            App.navigate(`#/brokerage/deals/${Number(id)}`);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async showHeldForm(dealId, id = null) {
        let deal;
        try { deal = await API.get(`/brokerage/deals/${Number(dealId)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        const h = deal.earnest_held.find(x => x.id === id) || { holder_kind: 'title_company', holder_name: deal.closing_company };
        openModal('Earnest Money Held by Someone Else', BrokeragePage.heldFormHtml(dealId, h));
    },

    // Pure, so tests read it.
    heldFormHtml(dealId, h) {
        const v = BrokeragePage._val;
        return `<form id="brokerage-held-form" onsubmit="BrokeragePage.saveHeld(event, ${Number(dealId)}, ${h.id ? Number(h.id) : 'null'})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label for="brk-held-kind">Held by</label>
                        <select id="brk-held-kind" name="holder_kind">${BrokeragePage._opts(BrokeragePage.HOLDERS, h.holder_kind)}</select></div>
                    <div class="form-group"><label for="brk-held-name">Name *</label>
                        <input id="brk-held-name" name="holder_name" required maxlength="200" autocomplete="off" value="${v(h.holder_name)}"></div>
                    <div class="form-group"><label for="brk-held-amount">Amount ($) *</label>
                        <input id="brk-held-amount" name="amount" class="money" type="number" step="any" required value="${v(h.amount)}"></div>
                    <div class="form-group"><label for="brk-held-delivered">Delivered</label>
                        <input id="brk-held-delivered" name="delivered_date" type="date" value="${v(h.delivered_date)}"></div>
                    <div class="form-group"><label for="brk-held-released">Released</label>
                        <input id="brk-held-released" name="released_date" type="date" value="${v(h.released_date)}"></div>
                    <div class="form-group"><label for="brk-held-reason">Why it was released</label>
                        <select id="brk-held-reason" name="release_reason"><option value="">Not released</option>${BrokeragePage._opts(BrokeragePage.RELEASES, h.release_reason)}</select></div>
                    <div class="form-group"><label for="brk-held-to">Released to</label>
                        <input id="brk-held-to" name="released_to" maxlength="200" value="${v(h.released_to)}"></div>
                    <div class="form-group full-width"><label for="brk-held-notes">Notes</label>
                        <textarea id="brk-held-notes" name="notes" rows="2" maxlength="500">${v(h.notes)}</textarea></div>
                </div>
                ${BrokeragePage._saveButtons('Save Holder')}
            </form>`;
    },

    // The form as the API takes it. Pure, so tests read it.
    heldPayload(v) {
        const b = BrokeragePage._blank;
        return {
            holder_kind: v.holder_kind, holder_name: v.holder_name, amount: b(v.amount), delivered_date: b(v.delivered_date),
            released_date: b(v.released_date), release_reason: b(v.release_reason), released_to: b(v.released_to), notes: b(v.notes),
        };
    },

    async saveHeld(e, dealId, id) {
        e.preventDefault();
        const body = BrokeragePage.heldPayload(BrokeragePage._values(e.target));
        try {
            if (id) await API.put(`/brokerage/earnest-money/${Number(id)}`, body);
            else await API.post(`/brokerage/deals/${Number(dealId)}/earnest-money`, body);
            toast('Earnest money saved');
            closeModal();
            App.navigate(`#/brokerage/deals/${Number(dealId)}`);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async removeHeld(dealId, id) {
        if (!(await askConfirm('Delete this record of earnest money? Nothing was posted for it.', { danger: true }))) return;
        try { await API.del(`/brokerage/earnest-money/${Number(id)}`); toast('Record deleted'); App.navigate(`#/brokerage/deals/${Number(dealId)}`); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- trust accounts ------------------------------------------------------
    async renderTrust() {
        let list, accounts, rules;
        try {
            [list, accounts, rules] = await Promise.all([API.get('/brokerage/trust-accounts'), API.get('/accounts?active_only=true'), API.get('/brokerage/trust-rules')]);
        }
        catch (err) { return BrokeragePage._problem(err); }
        const marked = new Set(list.map(t => t.account_id));
        BrokeragePage._rules = rules;
        return BrokeragePage.trustHtml(list, accounts.filter(a => a.bank_kind === 'bank' && !marked.has(a.id)), rules);
    },

    // Pure, so tests read it.
    trustHtml(list, banks, rules = null) {
        return `
            <div class="page-header"><h2>Trust Accounts</h2>${hintList('Trust Accounts', [
                { text: "A bank account that holds other people's money. Every receipt and payment in it is on a deal's own ledger, entered on the deal." },
                { name: 'Your own money', text: "The brokerage's own funds in the account, and the bank's charges on it, have a ledger of their own. Open the account to enter them." },
                { name: 'What it refuses', text: 'Bills, checks, payroll, transfers, deposits and journal entries. Use your operating account for those.' },
                { name: 'Reconciling', text: 'Reconcile it with the bank statement under Banking, then open the three-way reconciliation.' },
            ])}</div>
            ${list.length ? listViewHtml({
        id: 'brokerage-trust-list',
        name: 'trust accounts',
        columns: [
            { label: 'Account', key: 'name' }, { label: 'In the books', cls: 'amount', key: 'book_balance' },
            { label: "On deals' ledgers", cls: 'amount', key: 'held' }, { label: "Brokerage's own", cls: 'amount', key: 'own_funds' }, { label: 'Deals with money', cls: 'amount', key: 'deal_count' }, 'Actions',
        ],
        sort: { id: 'brokerage-trust-list' },
        items: list,
        row: BrokeragePage.trustRowHtml,
    }) : '<div class="empty-state"><p>No trust accounts. You need one only if you hold earnest money yourself.</p></div>'}
            <form id="brokerage-mark-form" onsubmit="BrokeragePage.markTrust(event)" style="display:flex;gap:8px;align-items:end;margin-top:16px;">
                <div class="form-group" style="margin:0;"><label for="brk-mark-account">Mark a bank account as a trust account ${hint('Only an account with a zero balance: what is in it has to be on a deal\'s ledger. Add a new bank account under Chart of Accounts first if you need one.', 'Mark a bank account')}</label>
                    <select id="brk-mark-account" name="account_id" required>${BrokeragePage._pick(banks, null, 'Select...')}</select></div>
                <button type="submit" class="btn btn-secondary" data-write>Mark Account</button>
            </form>
            ${rules ? BrokeragePage.rulesHtml(rules) : ''}`;
    },

    // The state's trust account rule: what is still to do, the records it
    // requires and what it asks to keep; or that the state is not here yet.
    // Pure, so tests read it.
    rulesHtml(r) {
        const cite = c => `<span style="font-size:12px;color:var(--text-muted);">${escapeHtml(c)}</span>`;
        const own = r.states.find(s => s.code === r.state);
        const pick = `<div class="form-group" style="margin:0;max-width:320px;"><label for="brk-rule-state">State ${hint("The state whose trust account rules apply. It is your company's own state unless you choose another here.", 'State')}</label>
                <select id="brk-rule-state" onchange="BrokeragePage.saveRules({ state: this.value || null })" data-write>
                    <option value="">The company's own state${!r.chosen && own ? ` (${escapeHtml(own.name)})` : ''}</option>
                    ${r.states.map(s => `<option value="${escapeHtml(s.code)}" ${s.code === r.chosen ? 'selected' : ''}>${escapeHtml(s.name)}</option>`).join('')}</select></div>`;
        const open = r.open.length ? `<div class="table-container"><table aria-label="Still to do">
                <thead><tr><th scope="col">Deal or account</th><th scope="col">Still to do</th><th scope="col">Due</th></tr></thead>
                <tbody>${r.open.map(i => `<tr><td><a href="${escapeHtml(i.link)}">${escapeHtml(i.what)}</a></td>
                    <td><span class="badge ${BrokeragePage._ITEMS[i.kind][1]}">${BrokeragePage._ITEMS[i.kind][0]}</span> ${escapeHtml(i.text)} ${cite(i.cite)}</td><td>${i.due ? formatDate(i.due) : ''}</td></tr>`).join('')}</tbody></table></div>`
            : '<p>Nothing is due or missing.</p>';
        const closed = `<h4 style="font-size:13px;margin:16px 0 6px;">Days your bank was closed ${hint('Business days here are weekdays that are not federal holidays. Add any other day your bank was closed, and due dates move past it.', 'Days your bank was closed')}</h4>
            <p style="margin:0 0 6px;">${r.closed_days.map(d => `${formatDate(d)} ${rowAction('Remove', 'BrokeragePage.closedDay(this.dataset.day, false)', { attrs: `data-write data-day="${escapeHtml(d)}" aria-label="Remove ${escapeHtml(formatDate(d))}"` })}`).join(' ')}</p>
            <div style="display:flex;gap:8px;align-items:end;"><div class="form-group" style="margin:0;"><label for="brk-rule-closed">Another day</label><input id="brk-rule-closed" type="date"></div>
                <button type="button" class="btn btn-secondary" data-write onclick="BrokeragePage.closedDay(document.getElementById('brk-rule-closed').value, true)">Add Day</button></div>`;
        return `<section aria-labelledby="brokerage-rules-h" style="margin-top:28px;">
            <h3 id="brokerage-rules-h" style="margin:0 0 6px;font-size:14px;">State Trust Account Rules</h3>
            ${r.rule ? `<p style="margin:0 0 4px;"><strong>${escapeHtml(r.rule)}</strong></p>` : ''}
            <p style="margin:0 0 10px;">${escapeHtml(r.sentence)}</p>
            ${pick}
            ${r.rule ? `<h4 style="font-size:13px;margin:16px 0 6px;">Still to do</h4>${open}
            <h4 style="font-size:13px;margin:16px 0 6px;">Records to print</h4>
            <ul style="margin:0;padding-left:18px;">${r.records.map(x => `<li><a href="#/reports/brokerage-state-record?record=${escapeHtml(x.key)}">${escapeHtml(x.title)}</a> ${cite(x.cite)}</li>`).join('')}</ul>
            ${closed}
            <h4 style="font-size:13px;margin:16px 0 6px;">What to keep yourself</h4>
            <ul style="margin:0;padding-left:18px;">${r.checklist.map(x => `<li>${escapeHtml(x.text)} ${cite(x.cite)}</li>`).join('')}</ul>` : ''}
        </section>`;
    },

    _rules: null,

    async saveRules(change) {
        const r = BrokeragePage._rules;
        try {
            await API.put('/brokerage/trust-rules', { state: r.chosen, closed_days: r.closed_days, ...change });
            toast('Saved');
        } catch (err) { toast(err.message, 'error'); }
        App.navigate('#/brokerage/trust');
    },

    async closedDay(day, add) {
        if (!day) { toast('Choose the day.', 'error'); return; }
        const rest = BrokeragePage._rules.closed_days.filter(d => d !== day);
        await BrokeragePage.saveRules({ closed_days: add ? [...rest, day] : rest });
    },

    // ---- one trust account ---------------------------------------------------
    async renderTrustAccount(id) {
        let t;
        try { t = await API.get(`/brokerage/trust-accounts/${Number(id)}`); }
        catch (err) { return BrokeragePage._problem(err); }
        return BrokeragePage.trustAccountHtml(t);
    },

    // Pure, so tests read it.
    trustAccountHtml(t) {
        const id = Number(t.id);
        const account = Number(t.account_id);
        const fact = (label, value) => `<div><dt style="font-size:12px;color:var(--text-muted);">${label}</dt><dd style="margin:0;white-space:pre-line;">${value || 'Not entered'}</dd></div>`;
        const amount = (e, on) => (on && !e.voided ? formatCurrency(e.amount) : '');
        const own = t.own_entries.map(e => {
            const what = `${e.kind_words}, ${formatDate(e.date)}, ${formatCurrency(e.amount)}`;
            return `<tr${e.voided ? ' class="row--dim"' : ''}>
                <td>${formatDate(e.date)}</td>
                <td><a href="#/journal/${Number(e.transaction_id)}">${escapeHtml(e.kind_words)}</a>${e.voided ? ` <span class="badge badge-void">void</span> ${formatCurrency(e.amount)}` : ''}</td>
                <td>${escapeHtml(e.other_account_name)}</td><td>${escapeHtml([e.reference, e.memo].filter(Boolean).join(', '))}</td>
                <td class="amount">${amount(e, e.kind === 'in')}</td><td class="amount">${amount(e, e.kind !== 'in')}</td><td class="amount">${formatCurrency(e.running)}</td>
                <td class="actions">${rowAction('Void', `BrokeragePage.voidOwn(${id}, ${Number(e.id)})`, { cls: 'btn-danger', attrs: `data-write data-destructive aria-label="${escapeHtml(`Void: ${what}`)}"`, off: e.cannot_void_reason || '' })}</td></tr>`;
        }).join('');
        const months = t.months.map(m => {
            const name = escapeHtml(new Date(`${m.month}T12:00:00`).toLocaleDateString('en-US', { month: 'long', year: 'numeric' }));
            const day = d => (d ? formatDate(d) : '');
            return `<tr><td>${name}${m.activity ? '' : ' (no activity)'}</td><td>${day(m.statement_date)}</td><td>${day(m.received_date)}</td>
                <td>${m.activity ? day(m.due) : 'Not required'}</td><td>${day(m.reconciled_date)}</td><td>${day(m.keep_until)}</td>
                <td class="actions">${rowAction('Enter Dates', `BrokeragePage.showStatementForm(${id}, this.dataset.month)`, { attrs: `data-write data-month="${escapeHtml(m.month)}" aria-label="Enter dates for ${name}"` })}
                    ${rowAction('Remove Dates', `BrokeragePage.removeStatement(${id}, ${Number(m.statement_id)})`, { cls: 'btn-danger', attrs: `data-write data-destructive aria-label="Remove dates for ${name}"`, off: m.statement_id ? '' : 'No dates entered' })}
                    ${rowAction('Work Sheet', 'App.navigate(this.dataset.to)', { attrs: `data-to="#/reports/brokerage-state-record?record=reconciliation&amp;account_id=${account}&amp;start_date=${encodeURIComponent(m.month)}&amp;end_date=${encodeURIComponent(m.month)}" aria-label="Reconciliation work sheet for ${name}"`, read: true })}</td></tr>`;
        }).join('');
        return `
            <div class="page-header"><h2>${escapeHtml(t.name)}</h2>
                <div class="btn-group">${rowAction('Edit', `BrokeragePage.showTrustDetails(${id})`, { attrs: 'data-write' })}
                    ${rowAction('Three-Way Reconciliation', `App.navigate('#/reports/brokerage-trust-reconciliation?account_id=${account}')`, { read: true })}</div>
            </div>
            <dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px 18px;margin:0 0 16px;">
                ${fact('In the books', formatCurrency(t.book_balance))}
                ${fact("On deals' ledgers", formatCurrency(t.held))}
                ${fact("The brokerage's own funds", formatCurrency(t.own_funds))}
                ${fact('Bank', escapeHtml(t.bank_name || ''))}
                ${fact("Bank's address", escapeHtml(t.bank_address || ''))}
                ${fact('Account number', t.account_number_last_four ? `ends in ${escapeHtml(t.account_number_last_four)}` : '')}
                ${t.rule ? fact('Least to keep for no service charge', t.own_minimum === null ? '' : formatCurrency(t.own_minimum)) + fact('Proof of that', escapeHtml(t.own_minimum_proof || '')) : ''}
                ${t.deal_id ? fact('Opened for one deal', `<a href="#/brokerage/deals/${Number(t.deal_id)}">${escapeHtml(t.deal_address)}</a>`) : ''}
            </dl>
            ${t.rule ? `${BrokeragePage.itemsHtml(t.items)}<p style="font-size:12px;color:var(--text-muted);">${escapeHtml(t.rule)}</p>` : ''}
            <section aria-labelledby="brokerage-own-h" style="margin-top:20px;">
                <h3 id="brokerage-own-h" style="margin:0 0 6px;font-size:14px;">The Brokerage's Own Funds: ${formatCurrency(t.own_funds)}</h3>
                ${t.own_note ? `<p style="margin:0 0 8px;">${escapeHtml(t.own_note)}</p>` : ''}
                ${t.own_warning ? `<p role="note">${escapeHtml(t.own_warning)}</p>` : ''}
                ${own ? `<div class="table-container"><table aria-label="The brokerage's own funds">
                    <thead><tr><th scope="col">Date</th><th scope="col">What</th><th scope="col">From, to or for</th><th scope="col">Reference and memo</th><th scope="col" class="amount">In</th><th scope="col" class="amount">Out</th><th scope="col" class="amount">Balance</th><th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody>${own}</tbody></table></div>` : ''}
                <p style="margin:8px 0;">${own ? '' : 'None. '}${Object.entries(BrokeragePage.OWN_KINDS).map(([k, words]) => rowAction(words, `BrokeragePage.showOwnForm(${id}, '${k}')`, { attrs: 'data-write', off: k === 'out' && !(Number(t.own_funds) > 0) ? 'The brokerage has no money of its own here' : '' })).join(' ')}</p>
            </section>
            ${t.rule ? `<section aria-labelledby="brokerage-months-h" style="margin-top:20px;">
                <div class="settings-h-row"><h3 id="brokerage-months-h" style="margin:0;font-size:14px;">Monthly Statements</h3>${hintList('Monthly Statements', [
        { text: "Each month's bank statement: the day you received it, and the day it has to be reconciled by." },
        { name: 'Reconciled', text: 'The day you finished the bank reconciliation under Banking, unless you enter another here.' },
        { name: 'No activity', text: 'A month with nothing received, deposited or paid out needs no reconciliation.' },
    ])}</div>
                ${months ? `<div class="table-container"><table aria-label="Monthly statements">
                    <thead><tr><th scope="col">Month</th><th scope="col">Statement ends</th><th scope="col">Received</th><th scope="col">Reconcile by</th><th scope="col">Reconciled</th><th scope="col">Keep until</th><th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody>${months}</tbody></table></div>` : '<p>No full month has passed since the first entry.</p>'}
            </section>` : ''}`;
    },

    async showTrustDetails(id) {
        let t, deals;
        try { [t, deals] = await Promise.all([API.get(`/brokerage/trust-accounts/${Number(id)}`), API.get('/brokerage/deals')]); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Trust Account: ${escapeHtml(t.name)}`, BrokeragePage.trustDetailsHtml(t, deals.map(d => ({ id: d.id, name: d.property_address }))));
    },

    // Pure, so tests read it.
    trustDetailsHtml(t, deals) {
        const v = BrokeragePage._val;
        const last = v(t.account_number_last_four);
        return `<form id="brokerage-trust-details" onsubmit="BrokeragePage.saveTrustDetails(event, ${Number(t.id)})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label for="brk-td-bank">Bank</label>
                        <input id="brk-td-bank" name="bank_name" maxlength="100" value="${v(t.bank_name)}"></div>
                    <div class="form-group"><label for="brk-td-number">Account number ${hint("Kept encrypted, and shared with this account's check printing details. Only the last four digits are shown again.", 'Account number')}</label>
                        <input id="brk-td-number" name="account_number" maxlength="17" inputmode="numeric" autocomplete="off" placeholder="${last ? `Ends in ${last}; leave blank to keep it` : ''}"></div>
                    <div class="form-group full-width"><label for="brk-td-address">Bank's address</label>
                        <textarea id="brk-td-address" name="bank_address" rows="2" maxlength="500">${v(t.bank_address)}</textarea></div>
                    ${t.rule ? `<div class="form-group"><label for="brk-td-minimum">Least to keep for no service charge ($)</label>
                        <input id="brk-td-minimum" name="own_minimum" class="money" type="number" step="any" value="${v(t.own_minimum)}"></div>
                    <div class="form-group"><label for="brk-td-proof">Proof of that ${hint("What shows the bank's minimum and where it is kept, like its fee schedule and the date on it.", 'Proof of that')}</label>
                        <input id="brk-td-proof" name="own_minimum_proof" maxlength="300" value="${v(t.own_minimum_proof)}"></div>` : ''}
                    <div class="form-group full-width"><label for="brk-td-deal">Opened for one deal</label>
                        <select id="brk-td-deal" name="deal_id">${BrokeragePage._pick(deals, t.deal_id, 'No, it holds money for any deal', t.deal_address)}</select></div>
                </div>
                ${BrokeragePage._saveButtons('Save Account')}
            </form>`;
    },

    // A blank account number keeps the one saved. Pure, so tests read it.
    trustDetailsPayload(v) {
        const b = BrokeragePage._blank;
        const out = { bank_name: b(v.bank_name), bank_address: b(v.bank_address), deal_id: BrokeragePage._id(v.deal_id) };
        // asked for only under a state's rule
        if ('own_minimum' in v) Object.assign(out, { own_minimum: b(v.own_minimum), own_minimum_proof: b(v.own_minimum_proof) });
        if (b(v.account_number)) out.account_number = b(v.account_number);
        return out;
    },

    async saveTrustDetails(e, id) {
        e.preventDefault();
        try {
            await API.put(`/brokerage/trust-accounts/${Number(id)}`, BrokeragePage.trustDetailsPayload(BrokeragePage._values(e.target)));
            toast('Trust account saved');
            closeModal();
            App.navigate(`#/brokerage/trust/${Number(id)}`);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async showOwnForm(id, kind) {
        let t, trusts, accounts;
        try {
            [t, trusts, accounts] = await Promise.all([API.get(`/brokerage/trust-accounts/${Number(id)}`),
                API.get('/brokerage/trust-accounts'), API.get('/accounts?active_only=true')]);
        } catch (err) { toast(err.message, 'error'); return; }
        const marked = new Set(trusts.map(x => x.account_id));
        const choices = accounts.filter(a => (kind === 'fee' ? a.account_type === 'expense'
            : (a.bank_kind === 'bank' && !marked.has(a.id)) || a.account_type === 'equity'));
        openModal(`${BrokeragePage.OWN_KINDS[kind]}: ${escapeHtml(t.name)}`, BrokeragePage.ownFormHtml(t, kind, choices));
    },

    // Pure, so tests read it.
    ownFormHtml(t, kind, choices) {
        const from = { in: 'From account', fee: 'Expense account', out: 'To account' }[kind];
        return `<form id="brokerage-own-form" data-kind="${escapeHtml(kind)}" onsubmit="BrokeragePage.saveOwn(event, ${Number(t.id)}, this.dataset.kind)" data-amount-form>
                ${kind === 'in' && t.own_note ? `<p style="margin:0 0 10px;">${escapeHtml(t.own_note)}</p>` : ''}
                <div class="form-grid">
                    <div class="form-group"><label for="brk-own-date">Date *</label>
                        <input id="brk-own-date" name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label for="brk-own-amount">Amount ($) *</label>
                        <input id="brk-own-amount" name="amount" class="money" type="number" step="any" required></div>
                    <div class="form-group"><label for="brk-own-other">${from} *</label>
                        <select id="brk-own-other" name="other_account_id" required>${BrokeragePage._pick(choices, null, 'Select...')}</select></div>
                    <div class="form-group"><label for="brk-own-ref">Check or reference</label>
                        <input id="brk-own-ref" name="reference" maxlength="60" autocomplete="off"></div>
                    <div class="form-group full-width"><label for="brk-own-memo">Memo</label>
                        <input id="brk-own-memo" name="memo" maxlength="500"></div>
                </div>
                ${BrokeragePage._saveButtons('Save')}
            </form>`;
    },

    async saveOwn(e, id, kind) {
        e.preventDefault();
        const v = BrokeragePage._values(e.target);
        const b = BrokeragePage._blank;
        try {
            await API.post(`/brokerage/trust-accounts/${Number(id)}/own-funds`, {
                kind, date: v.date, amount: b(v.amount), other_account_id: BrokeragePage._id(v.other_account_id), reference: b(v.reference), memo: b(v.memo),
            });
            toast('Saved');
            closeModal();
            App.navigate(`#/brokerage/trust/${Number(id)}`);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async voidOwn(trustId, id) {
        if (!(await askConfirm('Void this entry? It is reversed in the books, and both stay on file.', { danger: true }))) return;
        try { await API.post(`/brokerage/trust-own/${Number(id)}/void`, {}); toast('Entry voided'); App.navigate(`#/brokerage/trust/${Number(trustId)}`); }
        catch (err) { toast(err.message, 'error'); }
    },

    async showStatementForm(id, month) {
        let t;
        try { t = await API.get(`/brokerage/trust-accounts/${Number(id)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Bank Statement: ${escapeHtml(t.name)}`, BrokeragePage.statementFormHtml(t, t.months.find(m => m.month === month) || { month }));
    },

    // Pure, so tests read it.
    statementFormHtml(t, m) {
        const v = BrokeragePage._val;
        const kept = m.statement_date;
        return `<form id="brokerage-statement-form" onsubmit="BrokeragePage.saveStatement(event, ${Number(t.id)})">
                <div class="form-grid">
                    <div class="form-group"><label for="brk-st-ends">Statement ends *</label>
                        <input id="brk-st-ends" name="statement_date" type="date" required value="${v(kept || m.month)}"${kept ? ' readonly' : ''}></div>
                    <div class="form-group"><label for="brk-st-received">Received *</label>
                        <input id="brk-st-received" name="received_date" type="date" required value="${v(m.received_date)}"></div>
                    <div class="form-group"><label for="brk-st-done">Reconciled ${hint('Leave blank to use the day you finish the bank reconciliation under Banking.', 'Reconciled')}</label>
                        <input id="brk-st-done" name="reconciled_date" type="date" value="${v(kept ? m.entered_reconciled_date : '')}"></div>
                </div>
                ${BrokeragePage._saveButtons('Save Dates')}
            </form>`;
    },

    async saveStatement(e, id) {
        e.preventDefault();
        const v = BrokeragePage._values(e.target);
        try {
            await API.post(`/brokerage/trust-accounts/${Number(id)}/statements`, {
                statement_date: v.statement_date, received_date: v.received_date, reconciled_date: BrokeragePage._blank(v.reconciled_date),
            });
            toast('Statement dates saved');
            closeModal();
            App.navigate(`#/brokerage/trust/${Number(id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async removeStatement(trustId, id) {
        if (!(await askConfirm('Remove the dates entered for this statement?', { danger: true }))) return;
        try { await API.del(`/brokerage/trust-statements/${Number(id)}`); toast('Dates removed'); App.navigate(`#/brokerage/trust/${Number(trustId)}`); }
        catch (err) { toast(err.message, 'error'); }
    },

    trustRowHtml(t) {
        const id = Number(t.id);
        const account = Number(t.account_id);
        const says = verb => `aria-label="${escapeHtml(`${verb} ${t.name}`)}"`;
        return `<tr data-id="${id}"${t.is_active ? '' : ' class="row--dim"'}>
            <td><a href="#/brokerage/trust/${id}">${escapeHtml(t.name)}</a></td>
            <td class="amount">${formatCurrency(t.book_balance)}</td>
            <td class="amount">${formatCurrency(t.held)}</td>
            <td class="amount">${formatCurrency(t.own_funds)}</td>
            <td class="amount">${Number(t.deal_count)}</td>
            <td class="actions">
                ${rowAction('Balances', `App.navigate('#/reports/brokerage-trust-balances?account_id=${account}')`, { attrs: says("Deals' balances in"), read: true })}
                ${rowAction('Three-Way Reconciliation', `App.navigate('#/reports/brokerage-trust-reconciliation?account_id=${account}')`, { attrs: says('Three-way reconciliation of'), read: true })}
                ${rowAction('Unmark', `BrokeragePage.unmarkTrust(${id})`, { cls: 'btn-danger', attrs: `data-write data-destructive ${says('Unmark')}`, off: t.can_unmark ? '' : t.cannot_unmark_reason })}
            </td>
        </tr>`;
    },

    async markTrust(e) {
        e.preventDefault();
        try {
            await API.post('/brokerage/trust-accounts', { account_id: BrokeragePage._id(BrokeragePage._values(e.target).account_id) });
            toast('Marked as a trust account');
            App.navigate('#/brokerage/trust');
        } catch (err) { toast(err.message, 'error'); }
    },

    async unmarkTrust(id) {
        if (!(await askConfirm('Make this an ordinary bank account again?'))) return;
        try { await API.del(`/brokerage/trust-accounts/${Number(id)}`); toast('An ordinary bank account again'); App.navigate('#/brokerage/trust'); }
        catch (err) { toast(err.message, 'error'); }
    },

    // `doc`: statement or disbursement
    printDoc(id, doc) { window.open(`/api/brokerage/deals/${Number(id)}/${doc}/print`, '_blank'); },
    savePdf(id, doc) { window.open(`/api/brokerage/deals/${Number(id)}/${doc}/pdf`, '_blank'); },

    async setStatus(id, status) {
        try {
            await API.put(`/brokerage/deals/${Number(id)}`, { status });
            toast(status === 'pending' ? 'Deal is pending again' : 'Deal marked fell through');
            App.navigate(`#/brokerage/deals/${Number(id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async showClose(id) {
        let deal, accounts;
        try {
            [deal, accounts] = await Promise.all([API.get(`/brokerage/deals/${Number(id)}`), API.get('/accounts?active_only=true')]);
        } catch (err) { toast(err.message, 'error'); return; }
        const banks = accounts.filter(a => a.bank_kind === 'bank');
        const on = deal.expected_closing_date && deal.expected_closing_date < todayISO() ? deal.expected_closing_date : todayISO();
        const st = await BrokeragePage._statement(id, on);
        openModal(`Close Deal: ${escapeHtml(deal.property_address)}`, BrokeragePage.closeHtml(deal, banks, on, st));
    },

    // Pure, so tests read it.
    closeHtml(d, banks, on, st) {
        return `<form id="brokerage-close-form" onsubmit="BrokeragePage.close(event, ${Number(d.id)})">
                <div class="form-grid">
                    <div class="form-group"><label for="brk-close-date">Closing date *</label>
                        <input id="brk-close-date" name="date" type="date" required value="${escapeHtml(on)}" onchange="BrokeragePage.closeDateChanged(${Number(d.id)}, this.value)"></div>
                    <div class="form-group"><label for="brk-close-bank">Commission deposited to ${hint('Undeposited Funds holds the check until Make Deposits puts it in the bank with the others. Choose a bank account when the closing company wires it there. Commission the closing company pays an agent directly never passes through either.', 'Commission deposited to')}</label>
                        <select id="brk-close-bank" name="deposit_account_id">${BrokeragePage._pick(banks, null, 'Undeposited Funds (deposit later)')}</select></div>
                </div>
                <div id="brk-close-statement" aria-live="polite">${BrokeragePage._closeStatement(st)}</div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary" data-write>Close Deal</button>
                </div>
            </form>`;
    },

    _closeStatement(st) {
        return st.s ? BrokeragePage.statementHtml(st.s) : `<p role="alert">${escapeHtml(st.why)}</p>`;
    },

    // The tiers, the cap and the charges depend on the day, so the statement
    // is figured again before the deal can be closed on another one.
    _closeAsk: 0,
    async closeDateChanged(id, on) {
        const out = document.getElementById('brk-close-statement');
        if (!out || !on) return;
        const ask = ++BrokeragePage._closeAsk;
        const go = document.querySelector('#brokerage-close-form [type="submit"]');
        if (go) go.disabled = true;
        const st = await BrokeragePage._statement(id, on);
        if (ask !== BrokeragePage._closeAsk) return;
        out.innerHTML = BrokeragePage._closeStatement(st);
        if (go) go.disabled = !st.s;
    },

    async close(e, id) {
        e.preventDefault();
        const v = BrokeragePage._values(e.target);
        try {
            await API.post(`/brokerage/deals/${Number(id)}/close`, { date: v.date, deposit_account_id: BrokeragePage._id(v.deposit_account_id) });
            toast('Deal closed');
            closeModal();
            App.navigate(`#/brokerage/deals/${Number(id)}`);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async reopen(id) {
        if (!(await askConfirm('Reopen this deal? What it posted is reversed and its bills are voided. Correct it, then close it again.', { danger: true }))) return;
        try {
            await API.post(`/brokerage/deals/${Number(id)}/reopen`, {});
            toast('Deal reopened');
            App.navigate(`#/brokerage/deals/${Number(id)}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- the deal form -------------------------------------------------------
    // `onPage`: opened from the deal's own page, which Save goes back to.
    async showDealForm(id = null, onPage = false) {
        let d = { deal_type: 'sale', side: 'listing', agents: [], referrals: [] }, customers;
        try {
            if (id) d = await API.get(`/brokerage/deals/${Number(id)}`);
            const [agents, plans, vendors, clients] = await Promise.all([
                API.get('/brokerage/agents'), API.get('/brokerage/plans'),
                API.get('/vendors?active_only=true'), API.get('/customers?active_only=true&tree=1'),
            ]);
            BrokeragePage._choices = { agents, plans, vendors };
            customers = clients.map(c => ({ id: c.id, name: customerLabel(c) }));
        } catch (err) { toast(err.message, 'error'); return; }
        if (!id && BrokeragePage._choices.agents.length === 1) d.agents = [{ agent_id: BrokeragePage._choices.agents[0].id, share_percent: 100 }];
        openModal(id ? 'Edit Deal' : 'New Deal', d.status === 'closed'
            ? BrokeragePage.closedFormHtml(d, onPage) : BrokeragePage.dealFormHtml(d, customers, onPage),
        { wide: d.status !== 'closed' });
    },

    _closingFields(d) {
        const v = BrokeragePage._val;
        return `<div class="form-group"><label for="brk-lead">Lead source</label>
                <input id="brk-lead" name="lead_source" maxlength="120" value="${v(d.lead_source)}"></div>
            <div class="form-group"><label for="brk-office">Office ${hint("For Commission by Office. A new deal left blank takes its first agent's office.", 'Office')}</label>
                <input id="brk-office" name="office" maxlength="120" value="${v(d.office)}"></div>
            <div class="form-group"><label for="brk-closer">Closing company</label>
                <input id="brk-closer" name="closing_company" maxlength="200" value="${v(d.closing_company)}"></div>
            <div class="form-group"><label for="brk-file">Its file number</label>
                <input id="brk-file" name="closing_file_number" maxlength="60" value="${v(d.closing_file_number)}"></div>
            <div class="form-group full-width"><label for="brk-closer-address">Its address</label>
                <textarea id="brk-closer-address" name="closing_company_address" rows="2" maxlength="500">${v(d.closing_company_address)}</textarea></div>
            <div class="form-group full-width"><label for="brk-notes">Notes</label>
                <textarea id="brk-notes" name="notes" rows="2" maxlength="2000">${v(d.notes)}</textarea></div>`;
    },

    _saveButtons(label) {
        return `<div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                <button type="submit" class="btn btn-primary" data-write>${label}</button>
            </div>`;
    },

    // A closed deal takes only what changes no figure.
    closedFormHtml(d, onPage = false) {
        return `<form id="brokerage-deal-form" onsubmit="BrokeragePage.saveDeal(event, ${Number(d.id)}, true, ${!!onPage})">
                <p style="margin:0 0 10px;">This deal is closed. To change its commission, agents or fees, reopen it first.</p>
                <div class="form-grid">${BrokeragePage._closingFields(d)}</div>
                ${BrokeragePage._saveButtons('Save Deal')}
            </form>`;
    },

    // Pure, so tests read it.
    dealFormHtml(d, customers, onPage = false) {
        const v = BrokeragePage._val;
        const part = (kind, heading, heads, rows, add) => `<div class="form-group full-width">
                <h3 style="font-size:14px;margin:8px 0 4px;">${heading}</h3>
                <div class="table-container"><table aria-label="${kind === 'agent' ? 'Agents on the deal' : 'Referral fees'}">
                    <thead><tr>${heads.map(h => `<th scope="col">${h}</th>`).join('')}<th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody id="brk-${kind}-rows">${rows.map(r => BrokeragePage[`${kind}RowHtml`](r)).join('')}</tbody>
                </table></div>
                <button type="button" class="btn btn-sm btn-secondary" style="align-self:flex-start;margin-top:4px;" onclick="BrokeragePage.addRow('${kind}')">${add}</button></div>`;
        return `<form id="brokerage-deal-form" onsubmit="BrokeragePage.saveDeal(event, ${d.id ? Number(d.id) : 'null'}, false, ${!!onPage})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group full-width"><label for="brk-address">Property address *</label>
                        <input id="brk-address" name="property_address" required maxlength="180" autocomplete="off" value="${v(d.property_address)}"></div>
                    <div class="form-group"><label for="brk-city">City</label>
                        <input id="brk-city" name="property_city" maxlength="100" value="${v(d.property_city)}"></div>
                    <div class="form-group"><label for="brk-state">State</label>
                        <input id="brk-state" name="property_state" maxlength="2" pattern="[A-Za-z]{2}" title="Two-letter state code, like OH" value="${v(d.property_state)}"></div>
                    <div class="form-group"><label for="brk-zip">ZIP code</label>
                        <input id="brk-zip" name="property_zip" maxlength="20" value="${v(d.property_zip)}"></div>
                    <div class="form-group"><label for="brk-client">Client * ${hint('The seller, buyer, landlord or tenant you represent. The deal gets a job of its own under this customer.', 'Client')}</label>
                        <select id="brk-client" name="customer_id" required>${BrokeragePage._pick(customers, d.customer_id, 'Select...', d.customer_name)}</select></div>
                    <div class="form-group"><label for="brk-type">Sale or lease</label>
                        <select id="brk-type" name="deal_type">${BrokeragePage._opts(BrokeragePage.DEAL_TYPES, d.deal_type)}</select></div>
                    <div class="form-group"><label for="brk-side">Side *</label>
                        <select id="brk-side" name="side">${BrokeragePage._opts(BrokeragePage.SIDES, d.side)}</select></div>
                    <div class="form-group"><label for="brk-price">Price ($) ${hint("The sale price, or a lease's total rent.", 'Price')}</label>
                        <input id="brk-price" name="price" class="money" type="number" step="any" value="${v(d.price)}"></div>
                    <div class="form-group"><label for="brk-percent">Commission (% of the price) ${hint('The commission on this side: fill in a percent of the price or a dollar amount, not both.', 'Commission')}</label>
                        <input id="brk-percent" name="commission_percent" type="number" min="0" max="100" step="0.0001" value="${v(d.commission_percent)}"></div>
                    <div class="form-group"><label for="brk-amount">Or commission ($)</label>
                        <input id="brk-amount" name="commission_amount" class="money" type="number" step="any" value="${v(d.commission_amount)}"></div>
                    <div class="form-group"><label for="brk-contract">Contract date</label>
                        <input id="brk-contract" name="contract_date" type="date" value="${v(d.contract_date)}"></div>
                    <div class="form-group"><label for="brk-expected">Expected closing</label>
                        <input id="brk-expected" name="expected_closing_date" type="date" value="${v(d.expected_closing_date)}"></div>
                    <div class="form-group"><label for="brk-from-trust">Commission from trust ($) ${hint('How much of your commission comes out of earnest money you hold for this deal, rather than from the closing company. Blank is none.', 'Commission from trust')}</label>
                        <input id="brk-from-trust" name="commission_from_trust" class="money" type="number" step="any" value="${v(d.commission_from_trust)}"></div>
                    ${part('agent', `Agents ${hintList('Agents on the deal', [
                        { text: "Each agent's part of the commission, divided under the agent's own plan unless another is chosen here. The parts add up to 100%." },
                        { name: 'Paid at closing', text: 'The closing company pays this agent directly, so the brokerage never receives that money. It is still recorded as income and expense.' },
                        { name: 'Most toward charges', text: 'The most of this commission to take toward what the agent owes. Blank takes all that is owed, 0 takes none.' },
                    ])}`, ['Agent', 'Part (%)', 'Plan', 'Paid at closing', 'Most toward charges ($)'], d.agents, '+ Add Agent')}
                    ${part('referral', `Referral fees ${hint('Owed to another brokerage: a percent of the commission or a dollar amount, not both. The other brokerage is a vendor.', 'Referral fees')}`,
                        ['Brokerage', 'Percent (%)', 'Or amount ($)', 'Paid at closing'], d.referrals, '+ Add Referral Fee')}
                    ${BrokeragePage._closingFields(d)}
                </div>
                ${BrokeragePage._saveButtons('Save Deal')}
            </form>`;
    },

    _removeCell(what) {
        return `<td class="actions"><button type="button" class="btn btn-sm btn-secondary" aria-label="Remove ${what}" onclick="this.closest('tr').remove()">Remove</button></td>`;
    },

    agentRowHtml(a = {}) {
        const n = ++BrokeragePage._row;
        const c = BrokeragePage._choices;
        const v = BrokeragePage._val;
        return `<tr data-brk-row="agent">
            <td><select data-field="agent_id" aria-label="Agent, row ${n}" required>${BrokeragePage._pick(c.agents, a.agent_id, 'Select...', a.name)}</select></td>
            <td><input data-field="share_percent" aria-label="Part of the commission in percent, row ${n}" type="number" min="0" max="100" step="0.0001" required style="width:90px;" value="${v(a.share_percent)}"></td>
            <td><select data-field="plan_id" aria-label="Commission plan, row ${n}">${BrokeragePage._pick(c.plans, a.plan_id, "The agent's own plan", a.plan_name)}</select></td>
            <td><input data-field="paid_at_closing" aria-label="Paid at closing, row ${n}" type="checkbox" style="width:auto;" ${a.paid_at_closing ? 'checked' : ''}></td>
            <td><input data-field="charges_limit" aria-label="Most toward charges, row ${n}" class="money" type="number" step="any" style="width:110px;" value="${v(a.charges_limit)}"></td>
            ${BrokeragePage._removeCell(`agent, row ${n}`)}</tr>`;
    },

    referralRowHtml(r = {}) {
        const n = ++BrokeragePage._row;
        const v = BrokeragePage._val;
        return `<tr data-brk-row="referral">
            <td><select data-field="vendor_id" aria-label="Brokerage paid, row ${n}" required>${BrokeragePage._pick(BrokeragePage._choices.vendors, r.vendor_id, 'Select...', r.name)}</select></td>
            <td><input data-field="percent" aria-label="Referral percent, row ${n}" type="number" min="0" max="100" step="0.0001" style="width:90px;" value="${v(r.percent)}"></td>
            <td><input data-field="amount" aria-label="Referral amount, row ${n}" class="money" type="number" step="any" style="width:110px;" value="${v(r.amount)}"></td>
            <td><input data-field="paid_at_closing" aria-label="Referral paid at closing, row ${n}" type="checkbox" style="width:auto;" ${r.paid_at_closing ? 'checked' : ''}></td>
            ${BrokeragePage._removeCell(`referral fee, row ${n}`)}</tr>`;
    },

    // Another row of a kind (agent, referral, tier, fee), focused.
    addRow(kind) {
        const body = document.getElementById(`brk-${kind}-rows`);
        if (!body) return;
        body.insertAdjacentHTML('beforeend', BrokeragePage[`${kind}RowHtml`]());
        const first = body.lastElementChild && body.lastElementChild.querySelector('[data-field]');
        if (first) first.focus();
    },

    // What a closed deal still takes.
    closedPayload(v) {
        const b = BrokeragePage._blank;
        return {
            lead_source: b(v.lead_source), office: b(v.office), notes: b(v.notes),
            closing_company: b(v.closing_company), closing_company_address: b(v.closing_company_address),
            closing_file_number: b(v.closing_file_number),
        };
    },

    // The form as the API takes it. Pure, so tests read it.
    dealPayload(v, agents, referrals) {
        const b = BrokeragePage._blank;
        const id = BrokeragePage._id;
        return {
            customer_id: id(v.customer_id), property_address: v.property_address,
            property_city: b(v.property_city), property_state: b(v.property_state), property_zip: b(v.property_zip),
            deal_type: v.deal_type, side: v.side, price: b(v.price) || '0',
            commission_percent: b(v.commission_percent), commission_amount: b(v.commission_amount),
            commission_from_trust: b(v.commission_from_trust),
            contract_date: b(v.contract_date), expected_closing_date: b(v.expected_closing_date),
            ...BrokeragePage.closedPayload(v),
            agents: agents.map(a => ({
                agent_id: id(a.agent_id), share_percent: b(a.share_percent), plan_id: id(a.plan_id),
                paid_at_closing: !!a.paid_at_closing, charges_limit: b(a.charges_limit),
            })),
            referrals: referrals.map(r => ({
                vendor_id: id(r.vendor_id), percent: b(r.percent), amount: b(r.amount), paid_at_closing: !!r.paid_at_closing,
            })),
        };
    },

    async saveDeal(e, id, closed, onPage) {
        e.preventDefault();
        const v = BrokeragePage._values(e.target);
        const body = closed ? BrokeragePage.closedPayload(v)
            : BrokeragePage.dealPayload(v, BrokeragePage._rows(e.target, 'agent'), BrokeragePage._rows(e.target, 'referral'));
        try {
            const d = id ? await API.put(`/brokerage/deals/${Number(id)}`, body) : await API.post('/brokerage/deals', body);
            toast(id ? 'Deal saved' : 'Deal added');
            closeModal();
            App.navigate(id && !onPage ? '#/brokerage/deals' : `#/brokerage/deals/${Number(d.id)}`);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    // ---- agents --------------------------------------------------------------
    async renderAgents() {
        let agents, teams;
        try { [agents, teams] = await Promise.all([API.get('/brokerage/agents?include_inactive=true'), API.get('/brokerage/teams')]); }
        catch (err) { return BrokeragePage._problem(err); }
        BrokeragePage._teams = teams;
        return `
            <div class="page-header"><h2>Agents</h2>${hintList('Agents', [
                { text: 'An agent is a vendor with an agent profile, so commissions are paid through Pay Bills and 1099s work as for any vendor.' },
                { name: 'Plan year', text: "Tiers and the cap count from the day the agent's plan year starts, from the deals closed in it." },
                { name: 'Charges', text: "What an agent owes the brokerage, such as a desk fee, insurance or dues. Each closing takes them out of the agent's commission, oldest first; bill what is left with an invoice." },
            ])}
                <div class="btn-group"><button class="btn btn-primary" data-write onclick="BrokeragePage.showAgentForm()">+ Add Agent</button></div>
            </div>
            ${BrokeragePage.agentListHtml(agents)}
            ${BrokeragePage.teamsHtml(teams)}`;
    },

    // Pure, so tests read it.
    agentListHtml(list) {
        if (!list.length) return '<div class="empty-state"><p>No agents yet. Add each agent with their license, plan and the day their plan year starts.</p></div>';
        return listViewHtml({
            id: 'brokerage-agent-list',
            name: 'agents',
            columns: [
                { label: 'Agent', key: 'name' }, { label: 'License', key: 'license_number' },
                { label: 'License expires', key: 'license_expires' }, { label: 'Team', key: 'team_name' }, { label: 'Plan', key: 'plan_name' },
                { label: 'Commission this plan year', cls: 'amount', key: 'year_commission' },
                { label: "Company's share", cls: 'amount', key: 'year_company_share' },
                { label: 'Owes', cls: 'amount', key: 'owed' }, 'Actions',
            ],
            sort: { id: 'brokerage-agent-list' },
            items: list,
            row: BrokeragePage.agentListRowHtml,
        });
    },

    agentListRowHtml(a) {
        const id = Number(a.id);
        const says = verb => `data-write aria-label="${escapeHtml(`${verb} ${a.name}`)}"`;
        return `<tr data-id="${id}"${a.is_active ? '' : ' class="row--dim"'}>
            <td>${escapeHtml(a.name)}${a.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
            <td>${escapeHtml(a.license_number || '')}</td>
            <td>${formatDate(a.license_expires)}${a.license_expired ? ' <span class="badge badge-overdue">expired</span>' : ''}</td>
            <td>${escapeHtml(a.team_name || '')}${a.leads_team ? ' (lead)' : ''}</td>
            <td>${a.plan_name ? escapeHtml(a.plan_name) : 'not set'}</td>
            <td class="amount">${formatCurrency(a.year_commission)}</td>
            <td class="amount">${formatCurrency(a.year_company_share)}</td>
            <td class="amount">${formatCurrency(a.owed)}</td>
            <td class="actions">
                ${rowAction('Edit', `BrokeragePage.showAgentForm(${id})`, { attrs: says('Edit') })}
                ${rowAction('Charges', `BrokeragePage.showCharges(${id})`, { attrs: says('Charges of') })}
                ${rowAction('Delete', `BrokeragePage.removeAgent(${id})`, { cls: 'btn-danger', attrs: `data-destructive ${says('Delete')}`, off: a.can_delete ? '' : a.cannot_delete_reason })}
            </td>
        </tr>`;
    },

    async showAgentForm(id = null) {
        let a = { plan_year_month: 1, plan_year_day: 1, is_active: true }, data;
        try {
            const [plans, teams, vendors, customers, agents] = await Promise.all([
                API.get('/brokerage/plans'), API.get('/brokerage/teams'), API.get('/vendors?active_only=true'),
                API.get('/customers?active_only=true&tree=1'), API.get('/brokerage/agents?include_inactive=true'),
            ]);
            const taken = new Set(agents.map(x => x.vendor_id));
            data = {
                plans, teams: teams.filter(t => t.is_active), vendors: vendors.filter(x => !taken.has(x.id)),
                customers: customers.map(c => ({ id: c.id, name: customerLabel(c) })),
            };
            if (id) a = await API.get(`/brokerage/agents/${Number(id)}`);
        } catch (err) { toast(err.message, 'error'); return; }
        openModal(id ? `Edit Agent: ${escapeHtml(a.name)}` : 'Add Agent', BrokeragePage.agentFormHtml(a, data));
    },

    // Pure, so tests read it.
    agentFormHtml(a, data) {
        const v = BrokeragePage._val;
        const pick = BrokeragePage._pick;
        const months = BrokeragePage.MONTHS.map((m, i) => `<option value="${i + 1}" ${i + 1 === a.plan_year_month ? 'selected' : ''}>${m}</option>`).join('');
        return `<form id="brokerage-agent-form" onsubmit="BrokeragePage.saveAgent(event, ${a.id ? Number(a.id) : 'null'})" data-amount-form>
                <div class="form-grid">
                    ${a.id ? '' : `<div class="form-group"><label for="brk-agent-vendor">Vendor ${hint('Choose the vendor this agent already is, or leave it on New vendor and type the name: a new vendor is made and marked for a 1099.', 'Vendor')}</label>
                        <select id="brk-agent-vendor" name="vendor_id" onchange="BrokeragePage.agentVendorChanged(this)">${pick(data.vendors, null, 'New vendor')}</select></div>
                    <div class="form-group"><label for="brk-agent-name">New agent's name *</label>
                        <input id="brk-agent-name" name="name" required maxlength="200" autocomplete="off"></div>`}
                    <div class="form-group"><label for="brk-license">License number</label>
                        <input id="brk-license" name="license_number" maxlength="100" autocomplete="off" value="${v(a.license_number)}"></div>
                    <div class="form-group"><label for="brk-license-to">License expires</label>
                        <input id="brk-license-to" name="license_expires" type="date" value="${v(a.license_expires)}"></div>
                    <div class="form-group"><label for="brk-start">Start date</label>
                        <input id="brk-start" name="start_date" type="date" value="${v(a.start_date)}"></div>
                    <div class="form-group"><label for="brk-plan">Commission plan</label>
                        <select id="brk-plan" name="plan_id">${pick(data.plans, a.plan_id, 'Not set', a.plan_name)}</select></div>
                    <div class="form-group"><label for="brk-year-month">Plan year starts in ${hint('Tiers and the cap start over on this day each year.', 'Plan year')}</label>
                        <select id="brk-year-month" name="plan_year_month">${months}</select></div>
                    <div class="form-group"><label for="brk-year-day">On day</label>
                        <input id="brk-year-day" name="plan_year_day" type="number" min="1" max="31" step="1" required value="${v(a.plan_year_day)}"></div>
                    <div class="form-group"><label for="brk-team">Team</label>
                        <select id="brk-team" name="team_id">${pick(data.teams, a.team_id, 'No team', a.team_name)}</select></div>
                    <div class="form-group"><label for="brk-leads" style="font-weight:normal;">
                        <input type="checkbox" id="brk-leads" name="leads_team" style="width:auto;" ${a.leads_team ? 'checked' : ''}> Leads the team</label>
                        ${hint("A team split in an agent's plan is paid to the team's lead.", 'Leads the team')}</div>
                    <div class="form-group"><label for="brk-agent-office">Office ${hint("A new deal takes its first agent's office.", 'Office')}</label>
                        <input id="brk-agent-office" name="office" maxlength="120" value="${v(a.office)}"></div>
                    <div class="form-group"><label for="brk-customer">Bill charges to ${hint('The customer record for this agent. Charges a commission has not covered can be billed there with an invoice.', 'Bill charges to')}</label>
                        <select id="brk-customer" name="customer_id">${pick(data.customers, a.customer_id, 'Not set', a.customer_name)}</select></div>
                    <div class="form-group full-width"><h3 style="font-size:14px;margin:8px 0 0;">So far this plan year ${hint('For an agent whose plan year began before the deals were kept here: the commission already brought in and the share the company kept of it, up to a date. Tiers and the cap count on from there.', 'So far this plan year')}</h3></div>
                    <div class="form-group"><label for="brk-open-date">Up to</label>
                        <input id="brk-open-date" name="opening_date" type="date" value="${v(a.opening_date)}"></div>
                    <div class="form-group"><label for="brk-open-commission">Commission brought in ($)</label>
                        <input id="brk-open-commission" name="opening_commission" class="money" type="number" step="any" value="${Number(a.opening_commission) ? v(a.opening_commission) : ''}"></div>
                    <div class="form-group"><label for="brk-open-share">Company's share of it ($)</label>
                        <input id="brk-open-share" name="opening_company_share" class="money" type="number" step="any" value="${Number(a.opening_company_share) ? v(a.opening_company_share) : ''}"></div>
                    <div class="form-group full-width"><label for="brk-agent-notes">Notes</label>
                        <textarea id="brk-agent-notes" name="notes" rows="2" maxlength="2000">${v(a.notes)}</textarea></div>
                    ${a.id ? `<div class="form-group full-width"><label for="brk-agent-active" style="font-weight:normal;">
                        <input type="checkbox" id="brk-agent-active" name="is_active" style="width:auto;" ${a.is_active ? 'checked' : ''}> Active</label></div>` : ''}
                </div>
                ${BrokeragePage._saveButtons('Save Agent')}
            </form>`;
    },

    // An agent who is a vendor already has a name.
    agentVendorChanged(sel) {
        const name = document.getElementById('brk-agent-name');
        if (!name) return;
        name.disabled = !!sel.value;
        if (sel.value) name.value = '';
    },

    // The agent form as the API takes it. Pure, so tests read it.
    agentPayload(v, id) {
        const b = BrokeragePage._blank;
        const num = BrokeragePage._id;
        const out = {
            license_number: b(v.license_number), license_expires: b(v.license_expires), start_date: b(v.start_date),
            plan_id: num(v.plan_id), plan_year_month: num(v.plan_year_month), plan_year_day: num(v.plan_year_day),
            office: b(v.office), team_id: num(v.team_id), leads_team: !!v.leads_team, customer_id: num(v.customer_id),
            opening_date: b(v.opening_date), opening_commission: b(v.opening_commission) || '0',
            opening_company_share: b(v.opening_company_share) || '0', notes: b(v.notes),
        };
        if (id) out.is_active = !!v.is_active;
        else if (num(v.vendor_id)) out.vendor_id = num(v.vendor_id);
        else out.name = v.name;
        return out;
    },

    async saveAgent(e, id) {
        e.preventDefault();
        const body = BrokeragePage.agentPayload(BrokeragePage._values(e.target), id);
        try {
            if (id) await API.put(`/brokerage/agents/${Number(id)}`, body);
            else await API.post('/brokerage/agents', body);
            toast(id ? 'Agent saved' : 'Agent added');
            closeModal();
            App.navigate('#/brokerage/agents');
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async removeAgent(id) {
        if (!(await askConfirm('Delete this agent profile? The vendor stays on file.', { danger: true }))) return;
        try { await API.del(`/brokerage/agents/${Number(id)}`); toast('Agent deleted'); App.navigate('#/brokerage/agents'); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- what an agent owes --------------------------------------------------
    async showCharges(id, editing = null) {
        let a;
        try { a = await API.get(`/brokerage/agents/${Number(id)}`); }
        catch (err) { toast(err.message, 'error'); return; }
        openModal(`Charges: ${escapeHtml(a.name)}`, BrokeragePage.chargesHtml(a, editing));
    },

    // Pure, so tests read it.
    chargesHtml(a, editing = null) {
        const aid = Number(a.id);
        const old = a.charges.find(c => c.id === editing);
        const how = c => [
            ...c.taken_on.map(t => `${formatCurrency(t.amount)} from <a href="#/brokerage/deals/${Number(t.deal_id)}" onclick="closeModal()">${escapeHtml(t.property_address)}</a>`),
            c.invoice_id ? `${formatCurrency(c.billed)} on invoice <a href="#/invoices/${Number(c.invoice_id)}" onclick="closeModal()">${escapeHtml(c.invoice_number)}</a>` : '',
        ].filter(Boolean).join(', ') || 'Nothing yet';
        const rows = a.charges.map(c => {
            const off = Number(c.billed) ? 'Billed already: void its invoice first'
                : Number(c.taken) ? 'Taken out of a commission: reopen that deal first' : '';
            const says = verb => `aria-label="${escapeHtml(`${verb} ${c.description}, ${formatDate(c.date)}`)}"`;
            return `<tr><td><input type="checkbox" data-charge="${Number(c.id)}" ${says('Bill')} style="width:auto;" ${Number(c.owed) > 0 && !Number(c.billed) ? '' : 'disabled'}></td>
                <td>${formatDate(c.date)}</td><td>${escapeHtml(c.description)}</td><td class="amount">${formatCurrency(c.amount)}</td>
                <td>${how(c)}</td><td class="amount">${formatCurrency(c.owed)}</td>
                <td class="actions">
                    ${rowAction('Edit', `BrokeragePage.showCharges(${aid}, ${Number(c.id)})`, { attrs: `data-write ${says('Edit')}`, off })}
                    ${rowAction('Delete', `BrokeragePage.removeCharge(${aid}, ${Number(c.id)})`, { cls: 'btn-danger', attrs: `data-write data-destructive ${says('Delete')}`, off })}
                </td></tr>`;
        }).join('');
        const v = k => BrokeragePage._val(old && old[k]);
        return `
            ${rows ? `<div class="table-container"><table aria-label="Charges">
                <thead><tr><th scope="col">Bill</th><th scope="col">Date</th><th scope="col">Charge</th><th scope="col" class="amount">Amount</th><th scope="col">Paid by</th><th scope="col" class="amount">Still owed</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody></table></div>
            <p style="margin:8px 0;"><strong>${formatCurrency(a.owed)} owed.</strong> The next closing takes it out of the commission.
                ${rowAction('Bill Ticked Charges', `BrokeragePage.billCharges(${aid})`, { attrs: 'data-write', off: a.customer_id ? '' : 'Choose who to bill on the agent first (Edit, Bill charges to)' })}</p>`
        : '<p>This agent owes nothing.</p>'}
            <h3 style="margin:16px 0 8px;font-size:14px;">${old ? 'Change the charge' : 'Add a charge'}</h3>
            <form id="brokerage-charge-form" onsubmit="BrokeragePage.saveCharge(event, ${aid}, ${old ? Number(old.id) : 'null'})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label for="brk-charge-date">Date *</label>
                        <input id="brk-charge-date" name="date" type="date" required value="${old ? v('date') : todayISO()}"></div>
                    <div class="form-group"><label for="brk-charge-what">What for *</label>
                        <input id="brk-charge-what" name="description" required maxlength="200" placeholder="Desk fee, insurance, dues" value="${v('description')}"></div>
                    <div class="form-group"><label for="brk-charge-amount">Amount ($) *</label>
                        <input id="brk-charge-amount" name="amount" class="money" type="number" step="any" required value="${v('amount')}"></div>
                </div>
                <div class="form-actions">
                    ${old ? `<button type="button" class="btn btn-secondary" onclick="BrokeragePage.showCharges(${aid})">Cancel</button>` : '<button type="button" class="btn btn-secondary" onclick="BrokeragePage.closeCharges()">Close</button>'}
                    <button type="submit" class="btn btn-primary" data-write>Save Charge</button>
                </div>
            </form>`;
    },

    closeCharges() { closeModal(); App.navigate('#/brokerage/agents'); },

    async saveCharge(e, agentId, id) {
        e.preventDefault();
        const v = BrokeragePage._values(e.target);
        const body = { date: v.date, description: v.description, amount: v.amount };
        try {
            if (id) await API.put(`/brokerage/charges/${Number(id)}`, body);
            else await API.post(`/brokerage/agents/${Number(agentId)}/charges`, body);
            toast('Charge saved');
            BrokeragePage.showCharges(agentId);
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async removeCharge(agentId, id) {
        if (!(await askConfirm('Delete this charge?', { danger: true }))) return;
        try { await API.del(`/brokerage/charges/${Number(id)}`); toast('Charge deleted'); BrokeragePage.showCharges(agentId); }
        catch (err) { toast(err.message, 'error'); }
    },

    async billCharges(agentId) {
        const ids = [...document.querySelectorAll('#modal-body [data-charge]:checked')].map(el => Number(el.dataset.charge));
        if (!ids.length) { toast('Tick the charges to bill first', 'error'); return; }
        if (!(await askConfirm('Make an invoice for what is still owed on the ticked charges?'))) return;
        try {
            await API.post(`/brokerage/agents/${Number(agentId)}/charges/bill`, { charge_ids: ids });
            toast(Terms.text('Invoice made'));
            BrokeragePage.showCharges(agentId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // ---- teams ---------------------------------------------------------------
    // Pure, so tests read it.
    teamsHtml(teams) {
        const rows = teams.map(t => {
            const id = Number(t.id);
            const says = verb => `data-write aria-label="${escapeHtml(`${verb} ${t.name}`)}"`;
            return `<tr><td>${escapeHtml(t.name)}</td><td>${t.lead_name ? escapeHtml(t.lead_name) : 'none'}</td><td class="amount">${Number(t.agent_count)}</td>
                <td class="actions">
                    ${rowAction('Rename', `BrokeragePage.renameTeam(${id})`, { attrs: says('Rename') })}
                    ${rowAction('Delete', `BrokeragePage.removeTeam(${id})`, { cls: 'btn-danger', attrs: `data-destructive ${says('Delete')}`, off: t.agent_count ? 'Take its agents off the team first' : '' })}
                </td></tr>`;
        }).join('');
        return `<section aria-labelledby="brokerage-teams-h" style="margin-top:24px;">
            <div class="settings-h-row"><h3 id="brokerage-teams-h" style="margin:0;font-size:14px;">Teams</h3>${hint("Agents who work together. Choose each agent's team, and who leads it, on the agent; a team split in a commission plan is paid to the lead.", 'Teams')}</div>
            ${rows ? `<div class="table-container"><table aria-labelledby="brokerage-teams-h">
                <thead><tr><th scope="col">Team</th><th scope="col">Lead</th><th scope="col" class="amount">Agents</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows}</tbody></table></div>` : '<p>No teams.</p>'}
            <form onsubmit="BrokeragePage.addTeam(event)" style="display:flex;gap:8px;align-items:end;margin-top:8px;">
                <div class="form-group" style="margin:0;"><label for="brk-new-team">New team</label>
                    <input id="brk-new-team" name="name" required maxlength="120" autocomplete="off"></div>
                <button type="submit" class="btn btn-secondary" data-write>Save Team</button>
            </form>
        </section>`;
    },

    async addTeam(e) {
        e.preventDefault();
        try {
            await API.post('/brokerage/teams', { name: BrokeragePage._values(e.target).name });
            toast('Team added');
            App.navigate('#/brokerage/agents');
        } catch (err) { toast(err.message, 'error'); }
    },

    async renameTeam(id) {
        const team = BrokeragePage._teams.find(t => t.id === id);
        const name = await askText('Team name:', team ? team.name : '');
        if (name === null || !name.trim()) return;
        try { await API.put(`/brokerage/teams/${Number(id)}`, { name: name.trim() }); toast('Team saved'); App.navigate('#/brokerage/agents'); }
        catch (err) { toast(err.message, 'error'); }
    },

    async removeTeam(id) {
        if (!(await askConfirm('Delete this team?', { danger: true }))) return;
        try { await API.del(`/brokerage/teams/${Number(id)}`); toast('Team deleted'); App.navigate('#/brokerage/agents'); }
        catch (err) { toast(err.message, 'error'); }
    },

    // ---- commission plans ----------------------------------------------------
    async renderPlans() {
        let list;
        try { list = await API.get('/brokerage/plans?include_inactive=true'); }
        catch (err) { return BrokeragePage._problem(err); }
        return `
            <div class="page-header"><h2>Commission Plans</h2>${hintList('Commission Plans', [
                { text: "How a commission is divided between an agent and the company. SlowBooks Pro ships none: enter your own from your agents' agreements." },
                { name: 'Changing a plan', text: 'Deals already closed keep what they posted. Open deals use the plan as it is now.' },
            ])}
                <div class="btn-group"><button class="btn btn-primary" data-write onclick="BrokeragePage.showPlanForm()">+ Add Plan</button></div>
            </div>
            ${BrokeragePage.planListHtml(list)}`;
    },

    // Pure, so tests read it.
    planListHtml(list) {
        if (!list.length) return "<div class=\"empty-state\"><p>No commission plans yet. Add one for each way your agents' agreements divide a commission.</p></div>";
        return listViewHtml({
            id: 'brokerage-plan-list',
            name: 'commission plans',
            columns: [
                { label: 'Plan', key: 'name' }, { label: "Agent's percent", cls: 'amount', key: 'agent_percent' }, 'Tiers',
                { label: "Cap on the company's share", cls: 'amount', key: 'cap_amount' }, 'Fees',
                { label: 'Agents', cls: 'amount', key: 'agent_count' }, 'Actions',
            ],
            sort: { id: 'brokerage-plan-list' },
            items: list,
            row: BrokeragePage.planRowHtml,
        });
    },

    // "80% from $50,000.00"
    tierWords(t) { return `${BrokeragePage.pctWords(t.agent_percent)} from ${formatCurrency(t.threshold)}`; },

    // "Transaction fee, $250.00" or "Franchise fee, 6%"
    feeWords(f) { return `${f.name}, ${f.percent === null || f.percent === undefined ? formatCurrency(f.amount) : BrokeragePage.pctWords(f.percent)}`; },

    planRowHtml(p) {
        const id = Number(p.id);
        const says = verb => `data-write aria-label="${escapeHtml(`${verb} ${p.name}`)}"`;
        const words = (list, fn) => (list.length ? list.map(x => escapeHtml(fn(x))).join('<br>') : 'none');
        return `<tr data-id="${id}"${p.is_active ? '' : ' class="row--dim"'}>
            <td>${escapeHtml(p.name)}${p.is_active ? '' : ' <span class="badge badge-draft">inactive</span>'}</td>
            <td class="amount">${BrokeragePage.pctWords(p.agent_percent)}</td>
            <td>${words(p.tiers, BrokeragePage.tierWords)}</td>
            <td class="amount">${p.cap_amount === null ? 'none' : formatCurrency(p.cap_amount)}</td>
            <td>${words(p.fees, BrokeragePage.feeWords)}</td>
            <td class="amount">${Number(p.agent_count)}</td>
            <td class="actions">
                ${rowAction('Edit', `BrokeragePage.showPlanForm(${id})`, { attrs: says('Edit') })}
                ${rowAction('Delete', `BrokeragePage.removePlan(${id})`, { cls: 'btn-danger', attrs: `data-destructive ${says('Delete')}`, off: p.can_delete ? '' : p.cannot_delete_reason })}
            </td>
        </tr>`;
    },

    async showPlanForm(id = null) {
        let p = { tier_method: 'split_deal', referral_timing: 'before_split', is_active: true, tiers: [], fees: [] };
        try {
            BrokeragePage._choices.vendors = await API.get('/vendors?active_only=true');
            if (id) p = await API.get(`/brokerage/plans/${Number(id)}`);
        } catch (err) { toast(err.message, 'error'); return; }
        openModal(id ? 'Edit Commission Plan' : 'Add Commission Plan', BrokeragePage.planFormHtml(p), { wide: true });
    },

    // Pure, so tests read it.
    planFormHtml(p) {
        const v = BrokeragePage._val;
        const part = (kind, heading, name, heads, rows, add) => `<div class="form-group full-width">
                <h3 style="font-size:14px;margin:8px 0 4px;">${heading}</h3>
                <div class="table-container"><table aria-label="${name}">
                    <thead><tr>${heads.map(h => `<th scope="col">${h}</th>`).join('')}<th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody id="brk-${kind}-rows">${rows.map(r => BrokeragePage[`${kind}RowHtml`](r)).join('')}</tbody>
                </table></div>
                <button type="button" class="btn btn-sm btn-secondary" style="align-self:flex-start;margin-top:4px;" onclick="BrokeragePage.addRow('${kind}')">${add}</button></div>`;
        return `<form id="brokerage-plan-form" onsubmit="BrokeragePage.savePlan(event, ${p.id ? Number(p.id) : 'null'})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label for="brk-plan-name">Plan name *</label>
                        <input id="brk-plan-name" name="name" required maxlength="120" autocomplete="off" value="${v(p.name)}"></div>
                    <div class="form-group"><label for="brk-plan-percent">Agent's percent *</label>
                        <input id="brk-plan-percent" name="agent_percent" type="number" min="0" max="100" step="0.0001" required value="${v(p.agent_percent)}"></div>
                    <div class="form-group"><label for="brk-plan-cap">Cap on the company's share ($) ${hint("The most the company's split keeps in one plan year. After that the agent's percent is 100. Fees are still taken. Blank is no cap.", 'Cap')}</label>
                        <input id="brk-plan-cap" name="cap_amount" class="money" type="number" step="any" value="${v(p.cap_amount)}"></div>
                    <div class="form-group"><label for="brk-plan-referral">Referral fees come out</label>
                        <select id="brk-plan-referral" name="referral_timing">${BrokeragePage._opts(BrokeragePage.TIMINGS, p.referral_timing)}</select></div>
                    ${part('tier', `Tiers ${hint("Once the agent has brought in this much commission in the plan year, the agent's percent becomes this one. Leave out for one percent all year.", 'Tiers')}`,
                        'Tiers', ['Commission brought in ($)', "Agent's percent"], p.tiers, '+ Add Tier')}
                    <div class="form-group"><label for="brk-plan-method">A deal that reaches a tier ${hintList('A deal that reaches a tier', [
                        { name: 'Split that deal at the tier', text: 'The part of its commission past the tier takes the new percent.' },
                        { name: 'Start with the next deal', text: 'The whole deal keeps the percent it started at; the next deal takes the new one.' },
                    ])}</label>
                        <select id="brk-plan-method" name="tier_method">${BrokeragePage._opts(BrokeragePage.TIER_METHODS, p.tier_method)}</select></div>
                    ${part('fee', `Fees on every deal ${hintList('Fees on every deal', [
                        { text: "Each is a percent or a dollar amount, not both, taken when the plan says. A percent is of the agent's part of the commission, or of what is left when the fee is taken." },
                        { name: 'Per-deal fee', text: 'Kept by the company unless it is paid to someone.' },
                        { name: 'Franchise fee', text: 'Paid to the franchisor, a vendor.' },
                        { name: 'Team split', text: "Paid to the lead of the agent's team. Nothing is taken from the lead, or from an agent on no team." },
                    ])}`, 'Fees on every deal', ['Name', 'Kind', 'When', 'Percent (%)', 'Percent of', 'Or amount ($)', 'Paid to'], p.fees, '+ Add Fee')}
                    <div class="form-group full-width"><label for="brk-plan-notes">Notes</label>
                        <textarea id="brk-plan-notes" name="notes" rows="2" maxlength="2000">${v(p.notes)}</textarea></div>
                    ${p.id ? `<div class="form-group full-width"><label for="brk-plan-active" style="font-weight:normal;">
                        <input type="checkbox" id="brk-plan-active" name="is_active" style="width:auto;" ${p.is_active ? 'checked' : ''}> Active</label></div>` : ''}
                </div>
                ${BrokeragePage._saveButtons('Save Plan')}
            </form>`;
    },

    tierRowHtml(t = {}) {
        const n = ++BrokeragePage._row;
        const v = BrokeragePage._val;
        return `<tr data-brk-row="tier">
            <td><input data-field="threshold" aria-label="Commission brought in, row ${n}" class="money" type="number" step="any" required value="${v(t.threshold)}"></td>
            <td><input data-field="tier_percent" aria-label="Agent's percent, row ${n}" type="number" min="0" max="100" step="0.0001" required value="${v(t.agent_percent)}"></td>
            ${BrokeragePage._removeCell(`tier, row ${n}`)}</tr>`;
    },

    feeRowHtml(f = {}) {
        const n = ++BrokeragePage._row;
        const v = BrokeragePage._val;
        const opts = BrokeragePage._opts;
        return `<tr data-brk-row="fee">
            <td><input data-field="fee_name" aria-label="Fee name, row ${n}" required maxlength="120" value="${v(f.name)}"></td>
            <td><select data-field="kind" aria-label="Kind of fee, row ${n}">${opts(BrokeragePage.FEE_KINDS, f.kind)}</select></td>
            <td><select data-field="timing" aria-label="When the fee is taken, row ${n}">${opts(BrokeragePage.TIMINGS, f.timing)}</select></td>
            <td><input data-field="percent" aria-label="Fee percent, row ${n}" type="number" min="0" max="100" step="0.0001" style="width:80px;" value="${v(f.percent)}"></td>
            <td><select data-field="percent_of" aria-label="What the fee percent is of, row ${n}">${opts({ commission: 'The commission', remaining: 'What is left' }, f.percent_of)}</select></td>
            <td><input data-field="amount" aria-label="Fee amount, row ${n}" class="money" type="number" step="any" style="width:100px;" value="${v(f.amount)}"></td>
            <td><select data-field="payee_vendor_id" aria-label="Who the fee is paid to, row ${n}">${BrokeragePage._pick(BrokeragePage._choices.vendors, f.payee_vendor_id, 'The company keeps it', f.payee_name)}</select></td>
            ${BrokeragePage._removeCell(`fee, row ${n}`)}</tr>`;
    },

    // The plan form as the API takes it. Pure, so tests read it.
    planPayload(v, tiers, fees, id) {
        const b = BrokeragePage._blank;
        const out = {
            name: v.name, agent_percent: b(v.agent_percent), tier_method: v.tier_method, cap_amount: b(v.cap_amount),
            referral_timing: v.referral_timing, notes: b(v.notes),
            tiers: tiers.map(t => ({ threshold: b(t.threshold), agent_percent: b(t.tier_percent) })),
            fees: fees.map(f => ({
                name: f.fee_name, kind: f.kind, timing: f.timing, percent: b(f.percent), percent_of: f.percent_of,
                amount: b(f.amount), payee_vendor_id: BrokeragePage._id(f.payee_vendor_id),
            })),
        };
        if (id) out.is_active = !!v.is_active;
        return out;
    },

    async savePlan(e, id) {
        e.preventDefault();
        const body = BrokeragePage.planPayload(BrokeragePage._values(e.target),
            BrokeragePage._rows(e.target, 'tier'), BrokeragePage._rows(e.target, 'fee'), id);
        try {
            if (id) await API.put(`/brokerage/plans/${Number(id)}`, body);
            else await API.post('/brokerage/plans', body);
            toast(id ? 'Plan saved' : 'Plan added');
            closeModal();
            App.navigate('#/brokerage/plans');
        } catch (err) { AmountProblem.show(e.target, err); toast(err.message, 'error'); }
    },

    async removePlan(id) {
        if (!(await askConfirm('Delete this commission plan?', { danger: true }))) return;
        try { await API.del(`/brokerage/plans/${Number(id)}`); toast('Plan deleted'); App.navigate('#/brokerage/plans'); }
        catch (err) { toast(err.message, 'error'); }
    },
};
