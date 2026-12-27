/**
 * A customer's payment the bank sent back (#1841): the money comes out of the
 * bank account again and the invoices it paid are owed again. Opened from the
 * payment, which keeps its place in the books and shows the return.
 */
const ReturnedChecks = {
    _options(accounts, wanted) {
        return accounts
            .filter(a => a.is_active !== false && wanted(a))
            .map(a => `<option value="${Number(a.id)}">${accountLabel(a)}</option>`)
            .join('');
    },

    async show(id) {
        let p, accounts;
        try {
            [p, accounts] = await Promise.all([API.get(`/payments/${Number(id)}`), API.get('/accounts')]);
        } catch (err) { toast(err.message, 'error'); return; }
        // a new form, a new key: a second click sends the same return again
        ReturnedChecks._key = App.requestKey ? App.requestKey() : 'k-' + Date.now();
        const onLedger = (p.ledger_applications || []).length;
        const paid = (p.allocations || []).length
            ? `The ${Terms.text('invoices')} ${onLedger ? 'and journal entries ' : ''}it paid are owed again`
            : onLedger ? 'The journal entries it paid are owed again' : 'It stops being a credit';
        openModal('Returned Check', `
            <form id="returned-check-form" onsubmit="ReturnedChecks.save(event, ${Number(id)})" data-amount-form>
                <p style="font-size:13px; margin:0 0 8px;">The bank sent back the ${formatCurrency(p.amount)} payment of ${formatDate(p.date)} from ${escapeHtml(p.customer_name || '')}. ${paid}, and the money comes out of the bank account on the date below. The payment and its deposit stay as they are.</p>
                <div class="form-grid">
                    <div class="form-group"><label for="returned-check-date">Date Returned * ${hint('The day the bank took the money back, as it is on the bank statement.', 'Date Returned', 'returned-check-date-hint')}</label>
                        <input id="returned-check-date" name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label for="returned-check-bank">Bank Account ${hint('Known from the payment or its deposit. Choose one only when the deposit does not say which payments it held.', 'Bank Account', 'returned-check-bank-hint')}</label>
                        <select id="returned-check-bank" name="bank_account_id"><option value="">The one it was deposited to</option>${ReturnedChecks._options(accounts, a => a.bank_kind === 'bank')}</select></div>
                    <div class="form-group"><label for="returned-check-bank-fee">Bank's Fee ${hint('What the bank charged you for the returned check. Leave it empty if it charged nothing.', "Bank's Fee", 'returned-check-bank-fee-hint')}</label>
                        <input id="returned-check-bank-fee" name="bank_fee" class="money" type="number" step="any"></div>
                    <div class="form-group"><label for="returned-check-bank-fee-account">Expense Account for the Bank's Fee</label>
                        <select id="returned-check-bank-fee-account" name="bank_fee_account_id"><option value="">Select...</option>${ReturnedChecks._options(accounts, a => a.account_type === 'expense')}</select></div>
                    <div class="form-group"><label for="returned-check-customer-fee">Charge the ${T('Customer')} ${hint(`Makes a new ${Terms.text('invoice')} for this amount, dated the same day. Leave it empty to charge nothing.`, `Charge the ${T('Customer')}`, 'returned-check-customer-fee-hint')}</label>
                        <input id="returned-check-customer-fee" name="customer_fee" class="money" type="number" step="any"></div>
                    <div class="form-group"><label for="returned-check-customer-fee-account">${T('Income')} Account for the Charge</label>
                        <select id="returned-check-customer-fee-account" name="customer_fee_account_id"><option value="">Default income account</option>${ReturnedChecks._options(accounts, a => a.account_type === 'income')}</select></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="PaymentsPage.view(${Number(id)})">Back</button>
                    <button type="submit" class="btn btn-primary">Save Returned Check</button>
                </div>
            </form>`);
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        const bankFee = parseFloat(form.bank_fee.value) || 0;
        const customerFee = parseFloat(form.customer_fee.value) || 0;
        const body = {
            date: form.date.value,
            bank_account_id: parseInt(form.bank_account_id.value) || null,
            bank_fee: bankFee || null,
            // an account left chosen beside an empty fee means nothing
            bank_fee_account_id: bankFee ? parseInt(form.bank_fee_account_id.value) || null : null,
            customer_fee: customerFee || null,
            customer_fee_account_id: customerFee ? parseInt(form.customer_fee_account_id.value) || null : null,
        };
        try {
            await API.post(`/payments/${Number(id)}/return`, body, null, { 'Idempotency-Key': ReturnedChecks._key });
            toastPosted('Returned check recorded');
            PaymentsPage.view(id);
        } catch (err) {
            AmountProblem.show(form, err, { bank_fee: ["The bank's fee"], customer_fee: ["The customer's fee"] });
            toast(err.message, 'error');
        }
    },

    // The return that stands, on the payment's window
    noticeHtml(p) {
        const r = p.returned;
        if (!r) return '';
        const bankFee = parseFloat(r.bank_fee) > 0 ? ` The bank charged ${formatCurrency(r.bank_fee)}.` : '';
        const invoice = r.fee_invoice_id
            ? ` The ${Terms.text('customer')} was charged on <a href="#/invoices/${Number(r.fee_invoice_id)}" style="color:var(--text-link); text-decoration:none;">#${escapeHtml(r.fee_invoice_number || '')}</a>.` : '';
        return `<div style="margin:12px 0; padding:8px 10px; border-radius:4px; background:#fff4d6; color:#7a5500;">
                <strong>Returned check.</strong> The bank returned this payment on ${formatDate(r.date)}: ${formatCurrency(r.amount)} out of ${escapeHtml(r.account_name)}.${bankFee}${invoice}
                <button type="button" data-destructive class="btn btn-sm btn-danger" style="margin-left:8px;" onclick="ReturnedChecks.void(${Number(p.id)})">Void Return</button>
            </div>`;
    },

    async void(id) {
        if (!(await askConfirm(`Void this return? The ${Terms.text('invoices')} the payment paid are paid again, and an unpaid charge for the returned check is voided.`, { danger: true }))) return;
        try {
            const p = await API.post(`/payments/${Number(id)}/return/void`, {});
            toast(p && p.notice ? `Return voided. ${p.notice}` : 'Return voided');
            PaymentsPage.view(id);
        } catch (err) { toast(err.message, 'error'); }
    },
};
