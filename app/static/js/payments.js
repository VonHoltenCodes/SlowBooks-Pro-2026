/**
 * Receive Payments — applies a payment across a customer's open invoices.
 * Typing the amount fills the Apply column oldest invoice first, as
 * QuickBooks does; any of it can be changed. Money left over is kept as a
 * credit only when the user ticks the box that says so, and credits the
 * customer already holds (unapplied payments, credit memos) can be applied
 * to open invoices from here, from the payment and from the customer page.
 */
const PaymentsPage = {
    async render() {
        // every payment, the first page at once (#1647)
        const source = await listSource('/payments');
        return renderListPage({
            title: 'Payments',
            headerHtml: `<button class="btn btn-primary" ${App.shortcutAttrs('P', 'Record Payment')} onclick="PaymentsPage.showForm()">+ Record Payment</button>`,
            empty: `<p>No payments recorded yet.</p>
                <button class="btn btn-primary" onclick="PaymentsPage.showForm()" style="margin-top:10px;">+ Record your first payment</button>`,
            columns: [
                { label: 'Date', key: 'date' },
                { label: T('Customer'), key: 'customer_name' },
                { label: 'Method', key: 'method' },
                { label: 'Reference', key: 'reference' },
                { label: 'Amount', cls: 'amount', key: 'amount' },
                { label: 'Not Applied', cls: 'amount', key: 'unapplied' },
                'Actions'],
            sort: { id: 'pay-list' },
            items: source.rows,
            source,
            row: p => {
                const unapplied = parseFloat(p.unapplied) || 0;
                return `<tr data-id="${Number(p.id)}">
                    <td>${formatDate(p.date)}</td>
                    <td>${escapeHtml(p.customer_name || '')}</td>
                    <td>${escapeHtml(p.method || '')}${p.is_voided ? ' <span style="color:var(--danger);font-weight:700;">[VOID]</span>' : ''}${p.returned ? ' <span style="color:var(--danger);font-weight:700;">[RETURNED]</span>' : ''}</td>
                    <td>${escapeHtml(p.reference || p.check_number || '')}</td>
                    <td class="amount">${formatCurrency(p.amount)}</td>
                    <td class="amount">${unapplied > 0 ? formatCurrency(unapplied) : ''}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="PaymentsPage.view(${p.id})">View</button>
                    </td>
                </tr>`;
            },
        });
    },

    async view(id) {
        const p = await API.get(`/payments/${id}`);
        // Nonprofit: a pledge payment or an unapplied gift gets a letter; a
        // receipt's own payment does not (the receipt is acknowledged).
        let ack = null;
        if (Terms.isNonprofit() && !p.is_voided && !p.returned) {
            try { ack = await API.get(`/donors/gifts/payment/${id}/acknowledgment/preview`); } catch (e) { ack = null; }
        }
        // Every invoice and credit memo named here opens its own document
        // (#1653): a click on its link, or a double-click on its row.
        const invoiceLink = (id, number) => `<a href="#/invoices/${Number(id)}" data-row-open style="color:var(--text-link); text-decoration:none;">#${escapeHtml(number || String(id))}</a>`;
        const creditMemoLink = (id, number) => `<a href="#/credit-memos/${Number(id)}" style="color:var(--text-link); text-decoration:none;">${escapeHtml(number || `#${Number(id)}`)}</a>`;
        let allocHtml = '';
        if (p.allocations.length) {
            allocHtml = `<h4 style="margin:12px 0 8px;">Applied to ${T('Invoices')}</h4>
                <div class="table-container"><table><thead><tr>
                <th scope="col">${T('Invoice')}</th><th scope="col" class="amount">Amount</th></tr></thead><tbody>`;
            const discounted = new Set((p.discounts || []).map(d => d.invoice_id));
            for (const a of p.allocations) {
                // a discount not taken with the payment can be taken now, but
                // only where the server says it still can (#665); an older
                // response without the field still offers it
                const take = !p.is_voided && !p.returned && !discounted.has(a.invoice_id) && a.can_take_discount !== false
                    ? ` <button type="button" class="btn btn-sm btn-secondary" data-write onclick="PaymentsPage.showTakeDiscount(${p.id}, ${a.invoice_id})">Take discount</button>` : '';
                allocHtml += `<tr><td>${invoiceLink(a.invoice_id, a.invoice_number)}</td><td class="amount">${formatCurrency(a.amount)}${take}</td></tr>`;
            }
            allocHtml += `</tbody></table></div>`;
        }
        // the journal lines it settles (#1288), each opening its entry
        if ((p.ledger_applications || []).length) {
            allocHtml += `<h4 style="margin:12px 0 8px;">Applied to Journal Entries</h4>
                <div class="table-container"><table><thead><tr>
                <th scope="col">Date</th><th scope="col">Journal Entry</th><th scope="col">Description</th><th scope="col" class="amount">Amount</th></tr></thead><tbody>
                ${p.ledger_applications.map(a => `<tr><td>${formatDate(a.date)}</td><td><a href="#/journal/${Number(a.transaction_id)}" data-row-open style="color:var(--text-link); text-decoration:none;">${escapeHtml(a.reference || `#${Number(a.transaction_id)}`)}</a></td><td>${escapeHtml(a.description || '')}</td><td class="amount">${formatCurrency(a.amount)}</td></tr>`).join('')}
                </tbody></table></div>`;
        }
        // the early-payment discounts the customer took with it (#664)
        if ((p.discounts || []).length) {
            allocHtml += `<h4 style="margin:12px 0 8px;">Discounts taken</h4>
                <div class="table-container"><table><thead><tr>
                <th scope="col">${T('Invoice')}</th><th scope="col">Credit memo</th><th scope="col" class="amount">Discount</th></tr></thead><tbody>
                ${p.discounts.map(d => `<tr><td>${invoiceLink(d.invoice_id, d.invoice_number)}</td><td>${creditMemoLink(d.credit_memo_id, d.memo_number)}${d.override ? ' (against the terms)' : ''}</td><td class="amount">${formatCurrency(d.amount)}</td></tr>`).join('')}
                </tbody></table></div>`;
        }
        // a discount taken against the terms says who and why (#665)
        if (p.discount_override_note) {
            allocHtml += `<div class="terms-note" style="margin:8px 0; padding:6px 10px; border-radius:4px; background:#fff4d6; color:#7a5500;">${escapeHtml(p.discount_override_note)}</div>`;
        }
        // what was paid back to the customer from it (#1840)
        if ((p.refunds || []).length) allocHtml += CustomerRefunds.listHtml('payment', p);
        const unapplied = p.is_voided || p.returned ? 0 : (parseFloat(p.unapplied) || 0);

        // No "Print Check" here: this is money the customer paid US. A
        // check is printed for money going out (a bill payment).
        openModal('Payment Details', `
            <div style="margin-bottom:12px;">
                <strong>${T('Customer')}:</strong> ${escapeHtml(p.customer_name || '')}<br>
                <strong>Date:</strong> ${formatDate(p.date)}<br>
                <strong>Amount:</strong> ${formatCurrency(p.amount)}<br>
                ${PaymentsPage._feeHtml(p)}
                <strong>Method:</strong> ${escapeHtml(p.method || 'N/A')}<br>
                ${p.check_number ? `<strong>Check #:</strong> ${escapeHtml(p.check_number)}<br>` : ''}
                ${p.reference ? `<strong>Reference:</strong> ${escapeHtml(p.reference)}<br>` : ''}
                ${p.notes ? `<strong>Notes:</strong> ${escapeHtml(p.notes)}<br>` : ''}
                ${p.deposited_in ? `<strong>Deposited:</strong> in ${escapeHtml(p.deposited_in)}<br>` : ''}
                ${ClassPick.said(p.class_name)}
            </div>
            ${allocHtml}
            ${unapplied > 0 ? `<div style="margin:12px 0; padding:8px 10px; border-radius:4px; background:#fff4d6; color:#7a5500;">
                ${formatCurrency(unapplied)} of this payment is not applied to any ${Terms.text('invoice')}${(p.ledger_applications || []).length ? ' or journal entry' : ''} yet; it is a credit for this ${Terms.text('customer')}.
                <button class="btn btn-sm btn-primary" style="margin-left:8px;" onclick="PaymentsPage.showApplyCredit('payment', ${p.id}, ${p.customer_id})">Apply to ${T('Invoices')}</button>
                <button class="btn btn-sm btn-secondary" data-write onclick="CustomerRefunds.show('payment', ${p.id})">Refund</button>
            </div>` : ''}
            ${p.is_voided ? '<div style="color:var(--danger);font-weight:700;margin:12px 0;">This payment has been voided.</div>' : ''}
            ${p.returned ? ReturnedChecks.noticeHtml(p) : ''}
            ${typeof Replace === 'undefined' ? '' : Replace.links(p, 'payment', n => `#/payments/${n}`)}
            ${typeof RecordAttachments === 'undefined' ? '' : RecordAttachments.html('payment', p.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('payment', p.id)}
            <div class="form-actions">
                ${ack && ack.eligible ? `<button class="btn btn-secondary" onclick="window.open('/api/donors/gifts/payment/${p.id}/acknowledgment/pdf','_blank')">Acknowledgment (PDF)</button>
                <button class="btn btn-secondary" onclick="Donors.emailAcknowledgment('payment', ${p.id})">Email Acknowledgment</button>` : ''}
                ${!p.is_voided && !p.returned ? `<button class="btn btn-secondary" data-write onclick="ReturnedChecks.show(${p.id})">Returned Check</button>
                <button data-destructive class="btn btn-danger" onclick="PaymentsPage.void(${p.id}, ${p.has_provider_fee ? 'true' : 'false'})">Void Payment</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        if (typeof RecordAttachments !== 'undefined') RecordAttachments.load($('#modal-body'));
        // the document's own address, so Back returns to the list and the Open group lists it (NEW-164)
        if (App.documentAddress) App.documentAddress(`#/payments/${Number(id)}`);
    },

    // What a card processor kept out of the payment (#1689): the invoices
    // were paid the whole amount, the bank got the rest.
    _feeHtml(p) {
        if (!(parseFloat(p.processing_fee) > 0)) return '';
        return `<strong>Processing fee:</strong> ${formatCurrency(p.processing_fee)}${p.processing_fee_account_name ? ` to ${escapeHtml(p.processing_fee_account_name)}` : ''}<br>
                <strong>Received after the fee:</strong> ${formatCurrency(p.net_received)}<br>`;
    },

    // A discount the customer took that wasn't recorded with the payment
    // (#665): suggested from the invoice's terms on the payment's date and
    // its balance before the payment, posted against this payment.
    async showTakeDiscount(paymentId, invoiceId) {
        const [p, inv, accounts] = await Promise.all([
            API.get(`/payments/${paymentId}`),
            API.get(`/invoices/${invoiceId}`),
            API.get('/accounts'),
        ]);
        const cents = PaymentTerms.suggestedCents(inv, p.date);
        openModal(`Take a discount on ${escapeHtml(invoiceDocName(inv))} #${escapeHtml(inv.invoice_number)}`, `
            <form id="take-discount-form" onsubmit="PaymentsPage.saveTakeDiscount(event, ${paymentId}, ${invoiceId})" data-amount-form>
                <p style="font-size:13px; margin:0 0 8px;">${escapeHtml(PaymentTerms.dueSentence(inv.discount_line))}
                    ${formatCurrency(inv.balance_due)} is still due on it; the discount is dated ${formatDate(p.date)}, as the payment is.</p>
                <div class="form-grid">
                    <div class="form-group"><label for="take-discount-amount">Discount</label>
                        <input id="take-discount-amount" name="discount" class="money" type="number" step="any" required value="${cents > 0 ? (cents / 100).toFixed(2) : ''}"></div>
                    <div class="form-group"><label for="take-discount-account">Discount account</label>
                        <select id="take-discount-account" name="account" data-no-search required>${PaymentTerms.discountAccountOptions(accounts, 'sales')}</select>
                        ${PaymentTerms.createDiscountAccountHtml(accounts, 'sales', 'take-discount-account')}</div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="PaymentsPage.view(${paymentId})">Back</button>
                    <button type="submit" class="btn btn-primary">Take Discount</button>
                </div>
            </form>`);
    },

    async saveTakeDiscount(e, paymentId, invoiceId) {
        e.preventDefault();
        const form = e.target;
        const body = {
            invoice_id: invoiceId,
            discount: parseFloat(form.discount.value) || 0,
            discount_account_id: parseInt(form.account.value) || null,
        };
        const send = () => API.post(`/payments/${paymentId}/discount`, body);
        try {
            try { await send(); } catch (err) {
                if (!(await PaymentTerms.asksOverride(err, body))) throw err;
                body.allow_discount_override = true;
                await send();
            }
            PaymentTerms.rememberDiscountAccount('sales', body.discount_account_id);
            toastPosted('Discount taken');
            PaymentsPage.view(paymentId);
        } catch (err) { AmountProblem.show(form, err, { discount: ['A discount'] }); toast(err.message, 'error'); }
    },

    // An online payment with a booked processing fee asks one more thing:
    // whether the provider gave the fee back (#597). Other payments keep
    // the plain confirm.
    async void(id, hasFee = false) {
        if (hasFee) {
            openModal('Void Payment', `
                <p>Void this payment? ${T('Invoice')} balances will be restored.</p>
                <label style="display:flex;gap:8px;align-items:center;margin:12px 0;">
                    <input type="checkbox" id="void-fee-refunded"> The provider refunded its processing fee
                </label>
                <div class="form-actions">
                    <button data-destructive class="btn btn-danger" onclick="PaymentsPage.doVoid(${Number(id)})">Void Payment</button>
                    <button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                </div>`);
            return;
        }
        if (!(await askConfirm(`Void this payment? ${T('Invoice')} balances will be restored.`, { danger: true }))) return;
        await PaymentsPage.doVoid(id, false);
    },

    async doVoid(id, ask = true) {
        const box = ask ? document.getElementById('void-fee-refunded') : null;
        const query = box && box.checked ? '?fee_refunded=true' : '';
        try {
            const r = await API.post(`/payments/${id}/void${query}`);
            if (ask) closeModal();
            toast('Payment voided');
            // where the balance went: one carried over from QuickBooks Online
            if (r && r.notice) toast(r.notice);
            // e.g. already paid out by its online provider (#584)
            if (r && r.warning) toast(r.warning, 'error');
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    _invoices: [],

    // Every invoice still owing, one not marked sent included: it is in the
    // books, so a customer can pay it. A draft is not. Oldest first, the
    // order money is applied in.
    _openInvoices(invoices) {
        return invoices
            .filter(i => i.status !== 'void' && i.status !== 'draft' && (parseFloat(i.balance_due) || 0) > 0)
            .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.id - b.id));
    },

    _cents(v) { return Math.round((parseFloat(v) || 0) * 100); },

    // Edit from a report line (#689): Record Payment filled in with the
    // payment; Save voids it (its invoices given their balances back, its
    // discounts with it) and posts the new one in its place. The invoices it
    // paid are offered at the balance the void gives back, the amounts it
    // applied filled in.
    async replace(id) {
        const p = await API.get(`/payments/${id}`);
        if (p.is_voided) { toast('This payment is void; there is nothing to change.', 'error'); return; }
        // its own Deposit To and Method, even when the form's lists leave
        // them out (#1237): a liability such as Customer Deposits, a method
        // an import or the API wrote
        await PaymentsPage.showForm(null, null, p.deposit_to_account_id || null, p.method || null);
        const form = $('#payment-form');
        if (!form) return;
        const back = {};
        for (const a of p.allocations || []) back[a.invoice_id] = (back[a.invoice_id] || 0) + (parseFloat(a.amount) || 0);
        for (const d of p.discounts || []) back[d.invoice_id] = (back[d.invoice_id] || 0) + (parseFloat(d.amount) || 0);
        PaymentsPage._giveBack = back;
        // the edited payment's own Deposit To, what it left unapplied and
        // its home-currency amount, in cents: an edit keeping a customer
        // deposit or retainer account is weighed against them on Save
        // (#1237). A foreign payment's home amount is the server's to say
        // (null): the form leaves that question to the server's answer.
        const homeCur = String((typeof App !== 'undefined' && App.settings && App.settings.home_currency) || 'USD').toUpperCase();
        const foreignPay = !!p.currency && String(p.currency).toUpperCase() !== homeCur;
        // what it has on journal entries (#1288) stays there on Save
        const onLedger = (p.ledger_applications || []).reduce((sum, a) => sum + PaymentsPage._cents(a.amount), 0);
        PaymentsPage._onLedger = onLedger ? { customer: String(p.customer_id), cents: onLedger } : null;
        PaymentsPage._giveBackDeposit = {
            id: String(p.deposit_to_account_id || ''),
            unapplied: PaymentsPage._cents(p.unapplied),
            home: foreignPay ? null : PaymentsPage._cents(p.amount),
        };
        Replace.set(form, 'customer_id', p.customer_id);
        Replace.set(form, 'date', p.date);
        Replace.set(form, 'amount', Number(p.amount).toFixed(2));
        Replace.set(form, 'method', p.method || '');
        Replace.set(form, 'check_number', p.check_number || '');
        Replace.set(form, 'reference', p.reference || '');
        Replace.set(form, 'deposit_to_account_id', p.deposit_to_account_id || '');
        Replace.set(form, 'notes', p.notes || '');
        // its own class, before the invoices are loaded and the box follows them
        if (typeof PaymentClass !== 'undefined') PaymentClass.keep(document.getElementById('payment-class'), p.class_id);
        await PaymentsPage.loadInvoices(p.customer_id);
        // loading the invoices filled Apply oldest first, as for a new
        // payment: only this payment's own amounts go in (#1710), and its
        // rows count as typed, so a new date leaves them
        for (const input of $$('#payment-invoices .alloc-amount, #payment-invoices .alloc-discount')) {
            input.value = '';
            if (input.dataset.invoice in back) input.dataset.edited = '1';
        }
        for (const a of p.allocations || []) {
            const input = document.querySelector(`#payment-invoices .alloc-amount[data-invoice="${Number(a.invoice_id)}"]`);
            if (input) input.value = Number(a.amount).toFixed(2);
        }
        for (const d of p.discounts || []) {
            const input = document.querySelector(`#payment-invoices .alloc-discount[data-invoice="${Number(d.invoice_id)}"]`);
            if (input) input.value = Number(d.amount).toFixed(2);
        }
        if ((parseFloat(p.unapplied) || 0) > 0 && $('#keep-credit')) $('#keep-credit').checked = true;
        PaymentsPage._discountChanged();
        // a processing fee the payment came in net of stays on it (#1689)
        if (parseFloat(p.processing_fee) > 0) {
            form.insertAdjacentHTML('afterbegin', `<p id="payment-fee-note" style="font-size:12px; margin:0 0 8px;">${formatCurrency(p.processing_fee)} of this payment is a processing fee, and stays one when you save. To change the fee, void the payment and receive it again from its bank line.</p>`);
        }
        if (onLedger) {
            form.insertAdjacentHTML('afterbegin', `<p id="payment-ledger-note" style="font-size:12px; margin:0 0 8px;">${formatCurrency(onLedger / 100)} of this payment is applied to journal entries, and stays applied when you save. To take it off, void the payment and receive it again.</p>`);
        }
        // an edit is one payment: no Save & New (#1006)
        form.querySelector('[data-save-new]')?.remove();
        Replace.mark(form, 'payment', id);
    },
    _giveBack: null,
    _giveBackDeposit: null,
    // An edited payment's part on journal entries (#1288): the server keeps
    // it on the new payment while the customer is the same.
    _onLedger: null,
    _ledgerCents() {
        const kept = PaymentsPage._onLedger;
        return kept && String($('#payment-form [name="customer_id"]')?.value) === kept.customer ? kept.cents : 0;
    },
    // Customer deposit and retainer accounts on the open form (#1237)
    _retainerIds: new Set(),

    // `keepDepositId`: Edit's payment's own Deposit To account, offered even
    // when Settings' "Deposit into these accounts" leaves it out (#735), or
    // when it is no bank account at all (#1237: a pay application's deposit
    // applied to Customer Deposits, a retainer imported to a liability).
    // `keepMethod`: its own Method, offered when the list lacks it (#1237).
    async showForm(_ignoredId = null, prefillCustomerId = null, keepDepositId = null, keepMethod = null) {
        PaymentsPage._requestKey = null; // a new form, a new key (#292)
        PaymentsPage._giveBack = null;
        PaymentsPage._giveBackDeposit = null;
        PaymentsPage._onLedger = null;
        const [customers, accounts] = await Promise.all([
            API.get('/customers?active_only=true&tree=1'),
            API.get('/accounts'),
            // the payment's class (#686)
            PaymentClass.load(),
        ]);
        const bankAccts = accounts.filter(a => a.bank_kind === 'bank');
        PaymentsPage._accounts = accounts;

        const custOpts = customers.map(c => `<option value="${c.id}"${prefillCustomerId === c.id ? ' selected' : ''}>${escapeHtml(customerLabel(c))}</option>`).join('');
        // A blank Deposit To posts to Undeposited Funds (1200) — say so, the
        // way QuickBooks names it, when the company has that account (#709).
        const undeposited = accounts.some(a => a.is_control && a.account_number === '1200');
        const blankDeposit = undeposited ? 'Undeposited Funds (deposit later)' : '--';
        // Settings' default deposit account (#734) is the first bank under
        // Undeposited Funds, which stays the opening choice; a company with
        // no Undeposited Funds account posts straight to a bank, so the box
        // starts on the default there.
        // "Deposit into these accounts" (#735) narrows the bank accounts.
        const depositBanks = typeof DepositAccounts !== 'undefined'
            ? DepositAccounts.defaultFirst(DepositAccounts.banks(bankAccts, null, keepDepositId)) : bankAccts;
        const startBank = !undeposited && typeof DepositAccounts !== 'undefined' ? DepositAccounts.startId(depositBanks) : '';
        let bankOpts = depositBanks.map(a => `<option value="${a.id}"${String(a.id) === startBank ? ' selected' : ''}>${escapeHtml(a.name)}</option>`).join('');
        // Customer deposits and retainers (#1237): the liability accounts
        // Settings → Deposits lists, in a group of their own, each saying
        // it applies money held rather than deposits any; none listed, no
        // group
        const retainers = typeof DepositAccounts !== 'undefined' && DepositAccounts.customerDeposits
            ? DepositAccounts.customerDeposits(accounts, null, keepDepositId) : [];
        PaymentsPage._retainerIds = new Set(retainers.map(a => String(a.id)));
        bankOpts += PaymentsPage._keptAccountOption(accounts, depositBanks.concat(retainers), keepDepositId);
        if (retainers.length) {
            bankOpts += '<optgroup label="' + escapeHtml(Terms.text('Apply a customer deposit or retainer (no money moves)')) + '">'
                + retainers.map(a => `<option value="${Number(a.id)}" data-retainer>${escapeHtml(a.name)}</option>`).join('')
                + '</optgroup>';
        }
        const methods = ['Check', 'Cash', 'Credit Card', 'ACH/EFT', 'Other'];
        const methodOpts = methods.map(m => `<option>${m}</option>`).join('')
            + (keepMethod && !methods.includes(String(keepMethod))
                ? `<option value="${escapeHtml(keepMethod)}">${escapeHtml(keepMethod)}</option>` : '');

        openModal('Record Payment', `
            <form id="payment-form" onsubmit="PaymentsPage.save(event)" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>${T('Customer')} *</label>
                        <select name="customer_id" required onchange="PaymentsPage.loadInvoices(this.value)">
                            <option value="">Select...</option>${custOpts}</select></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${todayISO()}" onchange="PaymentsPage._dateChanged()"></div>
                    <div class="form-group"><label>Amount *</label>
                        <input name="amount" class="money" type="number" step="any" required oninput="PaymentsPage._autoApply()"></div>
                    <div class="form-group"><label>Method</label>
                        <select name="method">
                            <option value="">--</option>${methodOpts}
                        </select></div>
                    <div class="form-group"><label>Check #</label>
                        <input name="check_number"></div>
                    <div class="form-group"><label>Reference</label>
                        <input name="reference"></div>
                    <div class="form-group"><label>Deposit To</label>
                        <select name="deposit_to_account_id">
                            <option value=""${undeposited ? ' data-choice' : ''}>${blankDeposit}</option>${bankOpts}</select></div>
                    ${PaymentClass.groupHtml('payment-class')}
                    <div class="form-group full-width"><label>Notes</label>
                        <textarea name="notes"></textarea></div>
                </div>
                <div id="payment-invoices" style="margin-top:16px;"></div>
                <div id="keep-credit-row" hidden style="margin-top:8px; font-size:13px;">
                    <label style="font-weight:normal;"><input type="checkbox" id="keep-credit">
                        <span id="keep-credit-text"></span></label>
                </div>
                <div id="payment-credits" style="margin-top:12px;"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Payment</button>
                    <button type="submit" class="btn btn-primary" data-write data-save-new
                        title="Save this payment and start the next one">Save &amp; New</button>
                </div>
            </form>`);
        // If we opened from the customer details flow, the customer is
        // already selected but the change event didn't fire — trigger the
        // invoice list manually so the operator sees the unpaid invoices.
        if (prefillCustomerId) PaymentsPage.loadInvoices(prefillCustomerId);
    },

    // the customer deposit or retainer account chosen in Deposit To
    // (#1237), or null
    _retainerAccount(form) {
        const v = form && form.deposit_to_account_id ? String(form.deposit_to_account_id.value || '') : '';
        if (!v || !PaymentsPage._retainerIds.has(v)) return null;
        return (PaymentsPage._accounts || []).find(a => String(a.id) === v) || null;
    },

    // The server's "holds less than applied" refusal for a customer deposit
    // or retainer account (#1237), when the form did not ask (a foreign
    // amount rounded a cent apart): the same question, true on Yes. Once
    // the override was sent it is never asked again.
    OVERDRAW: 'confirm applying more than it holds',
    async _asksOverdraw(err, data) {
        const msg = String((err && err.message) || '');
        if (data.allow_overdraw || err?.status !== 422 || !msg.includes(PaymentsPage.OVERDRAW)) return false;
        const at = msg.indexOf(' Lower the amount');
        const why = at > 0 ? msg.slice(0, at) : msg;
        return await askConfirm(`${why} Apply it anyway?`);
    },

    // Edit's own Deposit To when no list above offers it (#1237): the
    // account itself, so Save sends it back instead of a blank that would
    // move the payment to Undeposited Funds. Undeposited Funds is the blank
    // option already; '' when there is nothing to add.
    _keptAccountOption(accounts, listed, keepId) {
        if (keepId === null || keepId === undefined || keepId === '') return '';
        const keep = String(keepId);
        if ((listed || []).some(a => String(a.id) === keep)) return '';
        const acct = (accounts || []).find(a => String(a.id) === keep);
        if (!acct || (acct.is_control && acct.account_number === '1200')) return '';
        return `<option value="${Number(acct.id)}">${escapeHtml(acct.name)}</option>`;
    },

    async loadInvoices(customerId) {
        if (!customerId) {
            $('#payment-invoices').innerHTML = '';
            $('#payment-credits').innerHTML = '';
            PaymentsPage._invoices = [];
            PaymentsPage._updateAllocStatus();
            return;
        }
        const [invoices, credits] = await Promise.all([
            fetchAllPages(`/invoices?customer_id=${customerId}&open_only=true&billed_to=true`),
            API.get(`/customers/${customerId}/credits`).catch(() => null),
        ]);
        // One payment is in one currency (the server refuses a mix), so the
        // customer's open invoices are offered one currency at a time. A
        // foreign-currency invoice could only be paid through the API: the
        // form sent no currency at all (found integrating 2.17.3's fixes).
        PaymentsPage._home = String(
            (credits && credits.home_currency)
            || (typeof App !== 'undefined' && App.settings && App.settings.home_currency)
            || 'USD').toUpperCase();
        // replacing a payment (#689): the invoices it paid, at the balance
        // its void gives back
        const back = PaymentsPage._giveBack || {};
        for (const [invId, amt] of Object.entries(back)) {
            let inv = invoices.find(i => String(i.id) === String(invId));
            if (!inv) {
                try { inv = await API.get(`/invoices/${Number(invId)}`); } catch (e) { inv = null; }
                if (inv) invoices.push(inv);
            }
            if (inv && !inv._givenBack) {
                inv.balance_due = Math.round(((parseFloat(inv.balance_due) || 0) + amt) * 100) / 100;
                inv._givenBack = true;
            }
        }
        const open = PaymentsPage._openInvoices(invoices);
        PaymentsPage._currencies = [...new Set(open.map(i => (i.currency || PaymentsPage._home).toUpperCase()))];
        if (PaymentsPage._currencyFor !== String(customerId)
            || !PaymentsPage._currencies.includes(PaymentsPage._currency)) {
            PaymentsPage._currencyFor = String(customerId);
            PaymentsPage._currency = PaymentsPage._currencies.includes(PaymentsPage._home)
                ? PaymentsPage._home : (PaymentsPage._currencies[0] || PaymentsPage._home);
        }
        PaymentsPage._invoices = open.filter(i => (i.currency || PaymentsPage._home) === PaymentsPage._currency);
        PaymentsPage._renderCredits(credits, customerId);

        if (PaymentsPage._invoices.length === 0) {
            $('#payment-invoices').innerHTML = PaymentsPage._currencyHtml() + `<p style="color:var(--gray-400);">${Terms.text('No outstanding invoices')}</p>`;
            PaymentsPage._updateAllocStatus();
            return;
        }

        let html = PaymentsPage._currencyHtml() + `<h4 style="margin-bottom:8px;">Apply to ${T('Invoices')}</h4>
            <div class="table-container"><table><thead><tr>
            <th scope="col">${T('Invoice')}</th><th scope="col">Date</th><th scope="col">Due</th><th scope="col" class="amount">Balance</th>
            <th scope="col" title="The last day the terms' early-payment discount can be taken">Disc. Date</th><th scope="col" class="amount">Discount</th><th scope="col" class="amount">Apply</th>
            </tr></thead><tbody>`;
        for (const inv of PaymentsPage._invoices) {
            html += `<tr>
                <td>#${escapeHtml(inv.invoice_number)}${inv.status === 'open' ? ' <span style="color:var(--text-muted);">(not marked sent)</span>' : ''}</td>
                <td>${formatDate(inv.date)}</td>
                <td>${formatDate(inv.due_date)}</td>
                <td class="amount">${PaymentsPage._fmt(inv.balance_due)}</td>
                <td>${inv.discount_date ? formatDate(inv.discount_date) : ''}</td>
                <td><input class="alloc-discount money" data-invoice="${inv.id}"
                    type="number" step="any"
                    aria-label="Discount on ${escapeHtml(inv.invoice_number)}"
                    oninput="PaymentsPage._discountChanged(this)"
                    style="width:80px;"></td>
                <td><input class="alloc-amount money" data-invoice="${inv.id}" data-max="${inv.balance_due}"
                    type="number" step="any"
                    aria-label="Apply to ${escapeHtml(inv.invoice_number)}"
                    oninput="PaymentsPage._applyChanged(this)"
                    style="width:100px;"></td>
            </tr>`;
        }
        // Running total — updated live as the user types into any allocation
        // field. Catches over-allocation BEFORE the submit fires.
        html += `</tbody></table></div>
            <div style="margin-top:6px;"><button type="button" class="btn btn-sm btn-secondary" onclick="PaymentsPage._autoApply()">Apply oldest first</button></div>
            <div class="form-group" id="discount-account-row" hidden style="margin-top:8px; max-width:360px;">
                <label for="discount-account">Discount account ${hint(`Where the discounts the ${T('customer')} took post, as a credit memo applied to each ${T('invoice')}.`, 'Discount account')}</label>
                <select id="discount-account" data-no-search>${PaymentTerms.discountAccountOptions(PaymentsPage._accounts || [], 'sales')}</select>
                ${PaymentTerms.createDiscountAccountHtml(PaymentsPage._accounts || [], 'sales', 'discount-account')}</div>
            <div id="alloc-status" style="margin-top:8px; padding:8px 10px; border-radius:4px;
                background:var(--gray-100); font-size:13px;"></div>`;
        $('#payment-invoices').innerHTML = html;
        PaymentsPage._suggestDiscounts();
        PaymentsPage._prefillRate();
    },

    // Money in the currency the payment is being taken in.
    _fmt(v) {
        return typeof SalesLines !== 'undefined'
            ? SalesLines.money(v, PaymentsPage._currency) : formatCurrency(v);
    },

    _isForeign() {
        return !!PaymentsPage._currency && PaymentsPage._currency !== PaymentsPage._home;
    },

    // Currency picker (only when the customer has invoices in more than one
    // currency, or in a foreign one) and, for a foreign currency, the rate on
    // the payment date.
    _currencyHtml() {
        const list = PaymentsPage._currencies || [];
        if (list.length < 2 && !PaymentsPage._isForeign()) return '';
        const opts = list.map(c => `<option ${c === PaymentsPage._currency ? 'selected' : ''}>${escapeHtml(c)}</option>`).join('');
        const cur = escapeHtml(PaymentsPage._currency);
        return `<div class="form-grid" style="margin-bottom:8px;">
                <div class="form-group"><label>Currency</label>
                    <select name="pay_currency" onchange="PaymentsPage.setCurrency(this.value)">${opts}</select></div>
                ${PaymentsPage._isForeign() ? `<div class="form-group"><label>Exchange rate on the payment date (${escapeHtml(PaymentsPage._home)} per ${cur}) ${hint(`Enter the amount received in ${cur}. The rate converts it for the books; a difference from the invoices' own rates posts as an exchange gain or loss.`, 'Exchange rate')}</label>
                    <input name="pay_exchange_rate" type="number" step="0.00000001" min="0" required></div>` : ''}
            </div>`;
    },

    setCurrency(code) {
        PaymentsPage._currency = String(code || '').toUpperCase();
        const customerId = $('#payment-form [name="customer_id"]')?.value;
        if (customerId) PaymentsPage.loadInvoices(customerId);
    },

    // The rate for the payment date: the exchange-rate feed, else the most
    // recent invoice's booked rate. The person can always change it.
    async _prefillRate() {
        const input = $('#payment-form [name="pay_exchange_rate"]');
        if (!input || input.value) return;
        let rate = null;
        try {
            const d = await API.get(`/fx/rate?from_currency=${encodeURIComponent(PaymentsPage._currency)}`);
            rate = d && d.rate;
        } catch (e) { /* offline: fall back to the invoice's rate */ }
        if (!rate) {
            const last = PaymentsPage._invoices[PaymentsPage._invoices.length - 1];
            rate = last && last.exchange_rate;
        }
        if (rate && !input.value) input.value = rate;
    },

    // Fill the Apply column oldest invoice first with the amount received
    // (QuickBooks' behaviour). The user can change any of it afterwards;
    // changing the amount fills it again.
    _autoApply() {
        const host = $('#payment-invoices');
        const inputs = host ? [...host.querySelectorAll('.alloc-amount')] : [];
        let left = PaymentsPage._cents($('[name="amount"]')?.value) - PaymentsPage._ledgerCents();
        for (const input of inputs) {
            // what is left to pay once the discount on it is taken (#664):
            // the one the person typed, else the one the terms suggest
            const disc = $(`#payment-invoices .alloc-discount[data-invoice="${input.dataset.invoice}"]`);
            const planned = disc ? PaymentsPage._cents(disc.dataset.edited ? disc.value : disc.dataset.suggested) : 0;
            const owed = PaymentsPage._cents(input.dataset.max) - planned;
            const take = Math.max(0, Math.min(left, owed));
            input.value = take > 0 ? (take / 100).toFixed(2) : '';
            // filled here, so no longer an amount the person typed (#1639)
            delete input.dataset.edited;
            // a discount comes with a payment: none on a row this one doesn't reach
            if (disc) disc.value = take > 0 && planned > 0 ? (planned / 100).toFixed(2) : '';
            left -= take;
        }
        const row = $('#discount-account-row');
        if (row) row.hidden = !PaymentsPage._anyDiscount();
        PaymentsPage._updateAllocStatus();
    },

    // The early-payment discount on each open invoice (#664): its terms'
    // percent of the total while the payment date is on or before the
    // discount date, else none. The person can change any of them.
    _suggestDiscounts() {
        const host = $('#payment-invoices');
        if (!host) return;
        const payDate = $('#payment-form [name="date"]')?.value;
        for (const input of host.querySelectorAll('.alloc-discount')) {
            const inv = (PaymentsPage._invoices || []).find(i => String(i.id) === input.dataset.invoice);
            const cents = inv ? PaymentTerms.suggestedCents(inv, payDate) : 0;
            input.dataset.suggested = cents > 0 ? (cents / 100).toFixed(2) : '';
            delete input.dataset.edited;
        }
        PaymentsPage._autoApply();
    },

    // An Apply amount typed by hand is marked, so a date change knows the
    // person has set the amounts (#1639).
    _applyChanged(input) {
        if (input && input.dataset) input.dataset.edited = '1';
        PaymentsPage._updateAllocStatus();
    },

    // The payment date changed (#1639). Only the early-payment discounts
    // depend on the date, so a date that moves no discount leaves the form
    // as the person has it; before, any date change filled Apply again
    // oldest first and dropped what had been typed. When a suggested
    // discount does move: with nothing typed in Apply or Discount the
    // column is filled again, as before; with an amount typed, every
    // Apply and typed discount stays, and only the discounts the person
    // did not type follow the terms, on the rows a payment is applied to.
    _dateChanged() {
        const host = $('#payment-invoices');
        if (!host) return;
        const payDate = $('#payment-form [name="date"]')?.value;
        const discounts = [...host.querySelectorAll('.alloc-discount')];
        const applies = [...host.querySelectorAll('.alloc-amount')];
        let moved = false;
        for (const input of discounts) {
            const inv = (PaymentsPage._invoices || []).find(i => String(i.id) === input.dataset.invoice);
            const cents = inv ? PaymentTerms.suggestedCents(inv, payDate) : 0;
            const next = cents > 0 ? (cents / 100).toFixed(2) : '';
            if ((input.dataset.suggested || '') !== next) moved = true;
            input.dataset.suggested = next;
        }
        if (!moved) return;
        if (![...applies, ...discounts].some(i => i.dataset.edited)) {
            PaymentsPage._autoApply();
            return;
        }
        for (const input of discounts) {
            if (input.dataset.edited) continue;
            const apply = applies.find(a => a.dataset.invoice === input.dataset.invoice);
            input.value = apply && PaymentsPage._cents(apply.value) > 0 ? input.dataset.suggested : '';
        }
        const row = $('#discount-account-row');
        if (row) row.hidden = !PaymentsPage._anyDiscount();
        PaymentsPage._updateAllocStatus();
    },

    _discountCents(invoiceId) {
        const input = $(`#payment-invoices .alloc-discount[data-invoice="${invoiceId}"]`);
        return input ? PaymentsPage._cents(input.value) : 0;
    },

    _anyDiscount() {
        return [...$$('#payment-invoices .alloc-discount')].some(i => PaymentsPage._cents(i.value) > 0);
    },

    // The discount account shows while a discount is taken. A discount the
    // person typed stays what they typed when Apply is filled again.
    _discountChanged(input) {
        if (input && input.dataset) input.dataset.edited = '1';
        const row = $('#discount-account-row');
        if (row) row.hidden = !PaymentsPage._anyDiscount();
        PaymentsPage._updateAllocStatus();
    },

    _remainingCents() {
        const total = PaymentsPage._cents($('[name="amount"]')?.value);
        let allocated = PaymentsPage._ledgerCents();
        // Scope to the invoice table so we never pick up a stray .alloc-amount
        // from another view that happens to be in the DOM.
        const host = $('#payment-invoices');
        (host ? host.querySelectorAll('.alloc-amount') : []).forEach(input => {
            allocated += PaymentsPage._cents(input.value);
        });
        return { total, allocated, remaining: total - allocated };
    },

    // The first Apply amount over its invoice's balance, if any.
    _overBalance() {
        const host = $('#payment-invoices');
        for (const input of (host ? host.querySelectorAll('.alloc-amount') : [])) {
            const max = PaymentsPage._cents(input.dataset.max);
            const discount = PaymentsPage._discountCents(input.dataset.invoice);
            if (PaymentsPage._cents(input.value) + discount > max) {
                const inv = (PaymentsPage._invoices || [])
                    .find(i => String(i.id) === String(input.dataset.invoice));
                // named by its own document: a nonprofit's program-fee
                // invoice is an Invoice, its pledge a Pledge
                return { number: inv && inv.invoice_number, noun: inv ? invoiceDocName(inv) : T('Invoice'), max, discount };
            }
        }
        return null;
    },

    // The Class box follows the invoices applied (#686): their class when
    // every one has the same, else the default.
    _followClass() {
        if (typeof document === 'undefined') return;  // the form probe has no DOM
        const select = document.getElementById('payment-class');
        if (!select) return;
        const applied = [...$$('#payment-invoices .alloc-amount')]
            .filter(i => PaymentsPage._cents(i.value) > 0)
            .map(i => (PaymentsPage._invoices || []).find(inv => String(inv.id) === i.dataset.invoice))
            .filter(Boolean);
        PaymentClass.follow(select, applied.map(inv => inv.class_id));
    },

    _updateAllocStatus() {
        PaymentsPage._followClass();
        const { total, allocated, remaining } = PaymentsPage._remainingCents();
        // Money left over is kept as a customer credit only when the user
        // says so: the box appears with the amount and starts unticked.
        const keepRow = $('#keep-credit-row');
        if (keepRow) {
            const leftOver = total > 0 && remaining > 0;
            keepRow.hidden = !leftOver;
            if (leftOver) {
                const none = PaymentsPage._invoices.length === 0;
                $('#keep-credit-text').textContent = none
                    ? Terms.text(`Keep the whole ${PaymentsPage._fmt(remaining / 100)} as a credit on this customer's account (there are no open invoices); it can be applied to an invoice later.`)
                    : Terms.text(`Keep the ${PaymentsPage._fmt(remaining / 100)} not applied as a credit on this customer's account; it can be applied to an invoice later.`);
            } else {
                const box = $('#keep-credit');
                if (box) box.checked = false;
            }
        }
        const status = $('#alloc-status');
        if (!status) return;
        const over = PaymentsPage._overBalance();
        if (over) {
            // The field's max blocks the save, so nothing may read as done.
            status.style.background = '#fde2e2';
            status.style.color = '#a4242b';
            // the invoice by its own name, outside the vocabulary swap (the
            // rest of the sentence holds no word the swap changes)
            const which = over.number ? `${over.noun.toLowerCase()} #${over.number}` : Terms.text('an invoice');
            status.textContent = over.discount
                ? `The Apply amount and discount for ${which} are more than ` +
                  `its balance of ${PaymentsPage._fmt(over.max / 100)}. Lower one of them.`
                : `The Apply amount for ${which} is more than ` +
                  `its balance of ${PaymentsPage._fmt(over.max / 100)}. Apply at most the balance; ` +
                  `money left over can be kept as a credit.`;
        } else if (total === 0 && allocated > 0) {
            // Amount cleared (or never entered) but money is allocated — this
            // would submit a NaN/zero payment with real allocations. Warn.
            status.style.background = '#fde2e2';
            status.style.color = '#a4242b';
            status.textContent =
                `${PaymentsPage._fmt(allocated / 100)} allocated but the Payment amount is empty. ` +
                `Enter the amount you received above.`;
        } else if (total === 0) {
            status.style.background = 'var(--gray-100)';
            status.style.color = 'var(--gray-600)';
            status.textContent = 'Enter a payment amount above to begin allocating.';
        } else if (remaining > 0) {
            status.style.background = '#fff4d6';
            status.style.color = '#7a5500';
            status.textContent =
                `${PaymentsPage._fmt(remaining / 100)} not applied of ${PaymentsPage._fmt(total / 100)}.`;
        } else if (remaining < 0) {
            status.style.background = '#fde2e2';
            status.style.color = '#a4242b';
            status.textContent =
                `Over-allocated by ${PaymentsPage._fmt(-remaining / 100)}. ` +
                `Reduce one of the Apply amounts or increase the Payment amount.`;
        } else {
            status.style.background = '#d6f4e0';
            status.style.color = '#1f6f3a';
            status.textContent = `Fully allocated (${PaymentsPage._fmt(total / 100)}).`;
        }
    },

    // Credits the customer already holds, each with an Apply action.
    _renderCredits(credits, customerId) {
        const host = $('#payment-credits');
        if (!host) return;
        if (!credits || !credits.credits.length) { host.innerHTML = ''; return; }
        const items = credits.credits.map(c => `<li style="margin:2px 0;">
                ${escapeHtml(PaymentsPage._creditLabel(c))}: <strong>${formatCurrency(c.available)}</strong>${c.currency !== credits.home_currency ? ` ${escapeHtml(c.currency)}` : ''}
                <button type="button" class="btn btn-sm btn-secondary" style="margin-left:6px;"
                    onclick="PaymentsPage.showApplyCredit('${c.kind}', ${c.id}, ${customerId}, true)">Apply</button>
            </li>`).join('');
        host.innerHTML = `<div style="padding:8px 10px; border-radius:4px; background:var(--gray-100); font-size:13px;">
            ${Terms.text(`This customer has ${formatCurrency(credits.total)} in credits not applied to an invoice yet:`)}
            <ul style="margin:6px 0 0 18px;">${items}</ul></div>`;
    },

    _creditLabel(c) {
        if (c.kind === 'credit_memo') return `Credit memo ${c.number} of ${formatDate(c.date)}`;
        const how = [c.method, c.number ? `#${c.number}` : ''].filter(Boolean).join(' ');
        return `Payment of ${formatDate(c.date)}${how ? ` (${how})` : ''}`;
    },

    // Apply one credit — the unapplied part of a payment, or a credit memo —
    // to the customer's open invoices, filled oldest first up to what the
    // credit has left. Opened again after a refusal part-way (#803),
    // `resume` = { keep: {invoice id: amount typed}, skip: [invoice ids
    // applied] }: the rows applied are left out and the rest keep what was
    // typed, so nothing is refilled onto an invoice the credit just paid.
    async showApplyCredit(kind, creditId, customerId, backToForm = false, resume = null) {
        let credits, invoices;
        try {
            [credits, invoices] = await Promise.all([
                API.get(`/customers/${customerId}/credits`),
                // a payment's credit, and a credit memo's, may go to a
                // sub-customer billed with the customer (#638)
                fetchAllPages(`/invoices?customer_id=${customerId}&open_only=true&billed_to=true`),
            ]);
        } catch (err) { toast(err.message, 'error'); return; }
        const credit = credits.credits.find(c => c.kind === kind && c.id === creditId);
        if (!credit) { toast('That credit has already been applied', 'error'); return; }
        const skip = new Set(((resume && resume.skip) || []).map(String));
        const open = PaymentsPage._openInvoices(invoices)
            .filter(i => (i.currency || credits.home_currency) === credit.currency)
            .filter(i => !skip.has(String(i.id)));
        let left = PaymentsPage._cents(credit.available);
        const rows = open.map(i => {
            let take = Math.max(0, Math.min(left, PaymentsPage._cents(i.balance_due)));
            if (resume) take = PaymentsPage._cents((resume.keep || {})[i.id]);
            left -= take;
            return `<tr>
                <td>#${escapeHtml(i.invoice_number)}</td>
                <td>${formatDate(i.date)}</td>
                <td class="amount">${formatCurrency(i.balance_due)}</td>
                <td><input class="credit-alloc money" data-invoice="${i.id}" data-number="${escapeHtml(i.invoice_number)}" data-noun="${escapeHtml(invoiceDocName(i))}" data-max="${i.balance_due}" type="number" step="any"
                    value="${take > 0 ? (take / 100).toFixed(2) : ''}" aria-label="Apply to ${escapeHtml(i.invoice_number)}"
                    oninput="PaymentsPage._creditStatus(${PaymentsPage._cents(credit.available)})" style="width:100px;"></td>
            </tr>`;
        }).join('');
        openModal(`Apply Credit — ${credits.customer_name}`, `
            <form onsubmit="PaymentsPage.saveApplyCredit(event, '${kind}', ${creditId}, ${customerId}, ${backToForm ? 'true' : 'false'})" data-amount-form>
                <p style="margin-bottom:8px;">${escapeHtml(PaymentsPage._creditLabel(credit))}: <strong>${formatCurrency(credit.available)}</strong> available.</p>
                ${open.length ? `<div class="table-container"><table><thead><tr>
                    <th scope="col">${T('Invoice')}</th><th scope="col">Date</th><th scope="col" class="amount">Balance</th><th scope="col" class="amount">Apply</th>
                </tr></thead><tbody>${rows}</tbody></table></div>
                <div id="credit-status" style="margin-top:8px; font-size:13px;"></div>`
                : `<p style="color:var(--gray-400);">${Terms.text('No open invoices to apply it to.')}</p>`}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="${backToForm ? `PaymentsPage.showForm(null, ${customerId})` : 'closeModal()'}">Cancel</button>
                    ${open.length ? '<button type="submit" class="btn btn-primary">Apply Credit</button>' : ''}
                </div>
            </form>`);
        PaymentsPage._applyAvailable = PaymentsPage._cents(credit.available);
        PaymentsPage._creditStatus(PaymentsPage._cents(credit.available));
    },

    // An Apply Credit row's document, as the dialog named it (data-noun:
    // a nonprofit's program-fee invoice is an Invoice, its pledge a
    // Pledge); a row drawn without one takes the company's word.
    _rowNoun(input) {
        return (input && input.dataset && input.dataset.noun) || T('Invoice');
    },

    _creditStatus(availableCents) {
        const el = $('#credit-status');
        if (!el) return;
        let used = 0, over = null;
        $$('.credit-alloc').forEach(i => {
            const cents = PaymentsPage._cents(i.value);
            used += cents;
            // over its invoice's balance: the field's max blocks the save
            if (!over && i.dataset.max !== undefined && cents > PaymentsPage._cents(i.dataset.max)) over = i;
        });
        el.style.color = over || used > availableCents ? 'var(--text-danger)' : 'var(--gray-600)';
        el.textContent = over
            ? `The Apply amount for ${PaymentsPage._rowNoun(over).toLowerCase()} #${over.dataset.number} is more than its balance of ${formatCurrency(over.dataset.max)}.`
            : used > availableCents
            ? `That is ${formatCurrency((used - availableCents) / 100)} more than the credit has.`
            : `Applying ${formatCurrency(used / 100)}; ${formatCurrency((availableCents - used) / 100)} stays as a credit.`;
    },

    // Apply one credit to invoices: an unapplied payment in one request,
    // which the server applies whole or not at all, a credit memo one
    // invoice at a time (its own endpoint). The invoice view's Apply Credit
    // sends through here too. A credit memo row refused part-way throws with
    // err.row (the refused allocation's index) and err.applied (the
    // allocations applied before it), so the caller can say what was
    // applied and never send those again (#803).
    async applyCredit(kind, creditId, allocations) {
        if (kind === 'payment') {
            await API.post(`/payments/${creditId}/apply`, { allocations });
            return;
        }
        const applied = [];
        for (const [i, a] of allocations.entries()) {
            try {
                await API.post(`/credit-memos/${creditId}/apply`, a);
            } catch (err) {
                err.row = i;
                err.applied = applied.slice();
                throw err;
            }
            applied.push(a);
        }
    },

    // A refusal part-way, in one sentence: the refused row, the server's
    // reason with its full stop, and what was applied before it (#803).
    // `applied` is a list of phrases ("$5.00 to invoice #1001").
    _stoppedAt(label, err, applied) {
        let why = String((err && err.message) || 'The server refused it').trim();
        if (!/[.!?]$/.test(why)) why += '.';
        const before = applied.length
            ? ` ${applied.join(', ')} ${applied.length === 1 ? 'was' : 'were'} applied before it; the dialog shows what remains now.`
            : ' Nothing was applied.';
        return `${label}: ${why}${before}`;
    },

    // Every row is checked before anything is sent (#803, as the credit
    // memo's own dialog since #747): a row over its invoice's balance, or
    // the rows together over what the credit has, is refused whole with the
    // row named. A credit memo row the server refuses part-way says what
    // was applied before it and opens the dialog again on what remains.
    async saveApplyCredit(e, kind, creditId, customerId, backToForm) {
        e.preventDefault();
        const form = e.target;
        // a figure finer than a cent or a minus, at its box (#1442)
        if (AmountProblem.rows(form, $$('.credit-alloc'))) return;
        const allocations = [], numbers = [], nouns = [];
        let total = 0;
        for (const input of $$('.credit-alloc')) {
            const cents = PaymentsPage._cents(input.value);
            if (cents <= 0) continue;
            const number = input.dataset.number || input.dataset.invoice;
            const noun = PaymentsPage._rowNoun(input);
            if (input.dataset.max !== undefined && cents > PaymentsPage._cents(input.dataset.max)) {
                const said = `${noun} #${number}: ${formatCurrency(cents / 100)} is more than its ${formatCurrency(input.dataset.max)} balance. Nothing was applied.`;
                AmountProblem.say(form, input, said);
                toast(said, 'error');
                return;
            }
            total += cents;
            allocations.push({ invoice_id: parseInt(input.dataset.invoice), amount: cents / 100 });
            numbers.push(number);
            nouns.push(noun);
        }
        if (!allocations.length) { toast('Enter an amount to apply', 'error'); return; }
        const available = PaymentsPage._applyAvailable;
        if (typeof available === 'number' && total > available) {
            toast(`${formatCurrency(total / 100)} is more than the ${formatCurrency(available / 100)} the credit has. Nothing was applied.`, 'error');
            return;
        }
        try {
            await PaymentsPage.applyCredit(kind, creditId, allocations);
        } catch (err) {
            if (err.row === undefined) { AmountProblem.show(form, err); toast(err.message, 'error'); return; }
            const before = err.applied.map((a, i) => `${formatCurrency(a.amount)} to ${nouns[i].toLowerCase()} #${numbers[i]}`);
            toast(PaymentsPage._stoppedAt(`${nouns[err.row]} #${numbers[err.row]}`, err, before), 'error');
            if (err.applied.length) {
                // the refused row and those after it keep what was typed
                const keep = {};
                for (const a of allocations.slice(err.row)) keep[a.invoice_id] = a.amount;
                await PaymentsPage.showApplyCredit(kind, creditId, customerId, backToForm,
                    { keep, skip: err.applied.map(a => a.invoice_id) });
            }
            return;
        }
        toast('Credit applied');
        if (backToForm) { PaymentsPage.showForm(null, customerId); return; }
        App.refresh();
    },

    async save(e) {
        e.preventDefault();
        const form = e.target;
        // a minus is not a payment: the server's own sentence, at the box,
        // not the Apply amounts' (the box no longer stops it, #1442)
        if (form.amount && parseFloat(form.amount.value) < 0) {
            const said = 'Payment amount must be positive; use a credit memo for refunds';
            AmountProblem.say(form, form.amount, said);
            toast(said, 'error');
            return;
        }
        // the Discount and Apply rows: a figure finer than a cent or a minus
        // is refused at its box before the rows are added up in cents (#1442)
        if (AmountProblem.rows(form, $$('#payment-invoices .alloc-discount, #payment-invoices .alloc-amount'))) return;
        const { remaining } = PaymentsPage._remainingCents();
        if (remaining < 0) {
            toast('The Apply amounts add up to more than the payment. Lower one of them or raise the amount.', 'error');
            return;
        }
        // A customer deposit or retainer account (#1237) is applied in full:
        // money left over would be a customer credit taken out of it. An
        // edit keeping its own account may leave no more unapplied than the
        // payment had (one saved before the account was ticked may have
        // left some), as the server weighs it
        const retainer = PaymentsPage._retainerAccount(form);
        const kept = PaymentsPage._giveBackDeposit;
        const keptHere = retainer && kept && kept.id === String(retainer.id) ? kept : null;
        if (retainer && remaining > (keptHere ? keptHere.unapplied || 0 : 0)) {
            toast(`Deposit To is ${retainer.name}, ${Terms.text('a customer deposit or retainer account, so the whole payment must be applied to invoices;')} ${PaymentsPage._fmt(remaining / 100)} is not applied. Apply it, or lower the amount.`, 'error');
            return;
        }
        // Leaving money unapplied is a choice the user makes, not a default.
        if (remaining > 0 && !$('#keep-credit')?.checked) {
            toast(Terms.text(`${PaymentsPage._fmt(remaining / 100)} is not applied to an invoice. Apply it, or tick the box to keep it as a credit.`), 'error');
            return;
        }
        const allocations = [];
        let unpaid = null, over = null;
        $$('#payment-invoices .alloc-amount').forEach(input => {
            const cents = PaymentsPage._cents(input.value);
            const discount = PaymentsPage._discountCents(input.dataset.invoice);
            if (discount > 0 && cents === 0) unpaid = unpaid || input;
            // every row is checked before anything is sent (#803): the
            // server applies them together or not at all
            if (!over && input.dataset.max !== undefined && cents + discount > PaymentsPage._cents(input.dataset.max)) {
                over = { input, cents: cents + discount };
            }
            if (cents > 0 || discount > 0) {
                const row = { invoice_id: parseInt(input.dataset.invoice), amount: cents / 100 };
                if (discount > 0) row.discount = discount / 100;
                allocations.push(row);
            }
        });
        if (over) {
            const inv = (PaymentsPage._invoices || []).find(i => String(i.id) === String(over.input.dataset.invoice));
            const said = `${inv ? invoiceDocName(inv) : T('Invoice')} #${inv ? inv.invoice_number : over.input.dataset.invoice}: ${PaymentsPage._fmt(over.cents / 100)} is more than its ${PaymentsPage._fmt(over.input.dataset.max)} balance. Nothing was recorded.`;
            AmountProblem.say(form, over.input, said);
            toast(said, 'error');
            return;
        }
        // a discount comes with a payment on its invoice (#664)
        if (unpaid) {
            const inv = (PaymentsPage._invoices || []).find(i => String(i.id) === String(unpaid.dataset.invoice));
            toast(Terms.text(`Invoice #${inv ? inv.invoice_number : unpaid.dataset.invoice} has a discount but nothing applied to it. Apply some of the payment to it, or clear its discount.`), 'error');
            return;
        }
        // the discounts post to the account picked beside them
        let discountAccountId = null;
        if (allocations.some(a => a.discount)) {
            discountAccountId = parseInt($('#discount-account')?.value) || null;
            if (!discountAccountId) { toast('Pick the account the discount posts to.', 'error'); return; }
            PaymentTerms.rememberDiscountAccount('sales', discountAccountId);
        }

        const foreign = PaymentsPage._isForeign();
        const rate = foreign ? parseFloat(form.pay_exchange_rate?.value) : null;
        if (foreign && !(rate > 0)) {
            toast(`Enter the exchange rate for ${PaymentsPage._currency} on the payment date.`, 'error');
            return;
        }
        const data = {
            customer_id: parseInt(form.customer_id.value),
            date: form.date.value,
            amount: parseFloat(form.amount.value),
            currency: PaymentsPage._currency || null,
            exchange_rate: foreign ? rate : null,
            method: form.method.value || null,
            check_number: form.check_number.value || null,
            reference: form.reference.value || null,
            deposit_to_account_id: form.deposit_to_account_id.value ? parseInt(form.deposit_to_account_id.value) : null,
            notes: form.notes.value || null,
            allocations,
            discount_account_id: discountAccountId,
            class_id: classIdFromForm(form),
        };

        // more than the retainer account holds: asked, then sent with the
        // server's override (#1237). An edit keeping its own account gets
        // the payment's money back from its void first, and is asked only
        // when it takes more than the payment did. A foreign amount the
        // form rounds a cent apart from the server is asked on the server's
        // answer instead (`_asksOverdraw`).
        if (retainer && !(keptHere && keptHere.home === null)) {
            const keptHome = keptHere ? keptHere.home || 0 : 0;
            const held = PaymentsPage._cents(retainer.balance) + keptHome;
            const wanted = Math.round(data.amount * (foreign ? rate : 1) * 100);
            if (wanted > held && !(keptHere && wanted <= keptHome)) {
                if (!(await askConfirm(`${retainer.name} holds ${PaymentsPage._fmt(held / 100)}, less than the ${PaymentsPage._fmt(wanted / 100)} applied from it. Apply it anyway?`))) return;
                data.allow_overdraw = true;
            }
        }

        if (!(await TxnWarn.ok(form))) return;
        if (!(await ClassWarn.ok(form))) return;

        // One key per form: a second Save while the first is in flight is
        // ignored, and a Save sent again after a lost response answers with
        // the payment already recorded instead of a second one (#292)
        if (PaymentsPage._saving) return;
        PaymentsPage._saving = true;
        // Save & New (#1006): the same payment, then a blank form for the next
        const andNew = !!(e.submitter && e.submitter.hasAttribute && e.submitter.hasAttribute('data-save-new'))
            && !(typeof Replace !== 'undefined' && Replace.replacing(form));
        const buttons = form.querySelectorAll ? [...form.querySelectorAll('button[type="submit"]')] : [];
        buttons.forEach(b => { b.disabled = true; });
        if (!PaymentsPage._requestKey) PaymentsPage._requestKey = App.requestKey ? App.requestKey() : 'k-' + Date.now();
        let saved = null;
        try {
            // each override is asked at most once: once sent, its question
            // no longer matches, and the refusal is shown
            for (;;) {
                try {
                    saved = await API.post('/payments' + (typeof Replace === 'undefined' ? '' : Replace.suffix(form)), data, null, { 'Idempotency-Key': PaymentsPage._requestKey });
                    break;
                } catch (err) {
                    // a discount the terms don't offer is the person's call:
                    // asked, and sent again with the override (#664)
                    if (await PaymentTerms.asksOverride(err, data)) data.allow_discount_override = true;
                    // more than a retainer account holds, by the server's
                    // own rounding (#1237): asked, and sent again with it
                    else if (retainer && await PaymentsPage._asksOverdraw(err, data)) data.allow_overdraw = true;
                    else throw err;
                    PaymentsPage._requestKey = App.requestKey ? App.requestKey() : 'k-' + Date.now();
                }
            }
            PaymentsPage._requestKey = null;
            if ((typeof Replace !== 'undefined' && Replace.replacing(form)) && saved) toastPosted(`Payment voided and replaced by payment #${saved.id}`);
            else toastPosted('Payment recorded');
            if (andNew) await PaymentsPage._newAfterSave(data.date);
            else App.refresh();
        } catch (err) {
            AmountProblem.show(form, err, { amount: ['Payment amount'] });
            toast(err.message, 'error');
        } finally {
            PaymentsPage._saving = false;
            buttons.forEach(b => { b.disabled = false; });
        }
    },

    // After Save & New: the page under redrawn as Record Payment's own
    // refresh does, then a blank Record Payment over it with the date kept.
    // A document under the form (an invoice opened over its list) is left
    // as it is: its route would open it again over the new form.
    async _newAfterSave(date) {
        const { route, param } = App.matchRoute(App.parseHash(location.hash || '#/').path);
        if (!App._dialogUnder && !(route && route.document && param !== null)) {
            closeModal({ keepAddress: true });
            await App.navigate(location.hash);
        }
        await PaymentsPage.showForm();
        const box = $('#payment-form [name="date"]');
        if (box && date) box.value = date;
    },
};

// Top-level const creates no window property — the topbar's
// data-action dispatch (bootstrap.js callByPath) needs this export.
window.PaymentsPage = PaymentsPage;
