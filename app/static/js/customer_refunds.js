/**
 * Refund a customer's credit (#1840): the part of a payment not applied to an
 * invoice, or what is left of a credit memo, paid back from a bank or credit
 * card account. Opened from the payment, the credit memo and the customer.
 */
const CustomerRefunds = {
    // back to the document the refund was opened from, its figures read again
    _open(kind, id) {
        return kind === 'credit_memo' ? CreditMemosPage.view(id) : PaymentsPage.view(id);
    },

    // The bank and credit card accounts money can be paid from
    _accountOptions(accounts) {
        return accounts
            .filter(a => a.bank_kind && a.is_active !== false)
            .map(a => `<option value="${Number(a.id)}">${accountLabel(a)}${a.bank_kind === 'credit_card' ? ' (credit card)' : ''}</option>`)
            .join('');
    },

    async show(kind, id) {
        let doc, accounts;
        try {
            [doc, accounts] = await Promise.all([
                kind === 'credit_memo' ? API.get(`/credit-memos/${Number(id)}`) : API.get(`/payments/${Number(id)}`),
                API.get('/accounts'),
            ]);
        } catch (err) { toast(err.message, 'error'); return; }
        const left = parseFloat(kind === 'credit_memo' ? doc.balance_remaining : doc.unapplied) || 0;
        if (!(left > 0)) { toast('Nothing is left of this credit to refund', 'error'); return; }
        // a new form, a new key: a second click sends the same refund again
        CustomerRefunds._key = App.requestKey ? App.requestKey() : 'k-' + Date.now();
        const from = kind === 'credit_memo'
            ? `credit memo ${escapeHtml(doc.memo_number)}`
            : `the payment of ${formatDate(doc.date)}`;
        openModal(`Refund ${escapeHtml(doc.customer_name || '')}`, `
            <form id="customer-refund-form" onsubmit="CustomerRefunds.save(event, '${kind}', ${Number(id)})" data-amount-form>
                <p style="font-size:13px; margin:0 0 8px;">${formatCurrency(left)} of ${from} is still a credit for this ${Terms.text('customer')}.</p>
                <div class="form-grid">
                    <div class="form-group"><label for="customer-refund-amount">Amount * ${hint('What you pay back now. The rest stays a credit that can be applied or refunded later.', 'Amount', 'customer-refund-amount-hint')}</label>
                        <input id="customer-refund-amount" name="amount" class="money" type="number" step="any" required value="${left.toFixed(2)}"></div>
                    <div class="form-group"><label for="customer-refund-date">Date *</label>
                        <input id="customer-refund-date" name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label for="customer-refund-account">Paid From *</label>
                        <select id="customer-refund-account" name="account_id" required><option value="">Select...</option>${CustomerRefunds._accountOptions(accounts)}</select></div>
                    <div class="form-group"><label for="customer-refund-reference">Check # or Reference</label>
                        <input id="customer-refund-reference" name="reference" maxlength="100"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="CustomerRefunds._open('${kind}', ${Number(id)})">Back</button>
                    <button type="submit" class="btn btn-primary">Refund</button>
                </div>
            </form>`);
    },

    async save(e, kind, id) {
        e.preventDefault();
        const form = e.target;
        const body = {
            date: form.date.value,
            amount: parseFloat(form.amount.value) || 0,
            account_id: parseInt(form.account_id.value) || null,
            reference: form.reference.value.trim() || null,
        };
        const key = { 'Idempotency-Key': CustomerRefunds._key };
        const send = (query) => (kind === 'credit_memo'
            ? API.post(`/credit-memos/${Number(id)}/refund`, body, query, key)
            : API.post(`/payments/${Number(id)}/refund`, body, query, key));
        try {
            const saved = await CheckNumberWarn.send(send, form.reference);
            if (!saved) return;
            toastPosted('Refund recorded');
            CustomerRefunds._open(kind, id);
        } catch (err) { AmountProblem.show(form, err, { amount: ['The refund amount'] }); toast(err.message, 'error'); }
    },

    // The refunds that stand, on the payment's and the credit memo's window
    listHtml(kind, doc) {
        const refunds = doc.refunds || [];
        if (!refunds.length) return '';
        return `<h4 style="margin:12px 0 8px;">Refunds</h4>
            <div class="table-container"><table><thead><tr>
                <th scope="col">Date</th><th scope="col">Paid From</th><th scope="col">Check # or Reference</th><th scope="col" class="amount">Amount</th><th scope="col" class="actions">Actions</th></tr></thead><tbody>
                ${refunds.map(r => `<tr><td>${formatDate(r.date)}</td><td>${escapeHtml(r.account_name)}</td><td>${escapeHtml(r.reference)}</td>
                    <td class="amount">${formatCurrency(r.amount)}</td>
                    <td class="actions">${r.printable ? `<button type="button" class="btn btn-sm btn-secondary" onclick="window.open('/api/checks/print?transaction_id=${Number(r.id)}','_blank')">Print Check</button> ` : ''}<button type="button" data-destructive class="btn btn-sm btn-danger" onclick="CustomerRefunds.void('${kind}', ${Number(doc.id)}, ${Number(r.id)})">Void</button></td></tr>`).join('')}
            </tbody></table></div>`;
    },

    async void(kind, id, refundId) {
        if (!(await askConfirm(`Void this refund? The amount becomes a credit for the ${Terms.text('customer')} again.`, { danger: true }))) return;
        try {
            await (kind === 'credit_memo'
                ? API.post(`/credit-memos/${Number(id)}/refunds/${Number(refundId)}/void`, {})
                : API.post(`/payments/${Number(id)}/refunds/${Number(refundId)}/void`, {}));
            toast('Refund voided');
            CustomerRefunds._open(kind, id);
        } catch (err) { toast(err.message, 'error'); }
    },
};
