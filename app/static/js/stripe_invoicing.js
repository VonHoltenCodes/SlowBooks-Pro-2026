// Stripe Invoicing (#1692): the invoice view's Stripe panel, the one button in
// Settings, and the fields an item and a customer carry for it. Everything is
// drawn from GET /stripe-invoicing/invoices/{id}, whose sentences are the
// server's; nothing is worked out here. A company that has not turned it on
// sees none of this.
const StripeInvoicing = {
    // the invoice in view and where it stands, for the Void question
    _shown: null,

    on() {
        const s = (typeof App !== 'undefined' && App.settings) || {};
        return s.stripe_invoicing_enabled === 'true' && featureOn('online_payments');
    },

    // An invoice sent this way is still followed after it is turned off
    applies(inv, settings) {
        return !!inv.stripe_invoice_number || StripeInvoicing.on()
            || (inv.no_online_payment && !!settings.stripe_invoicing_key);
    },

    panelHtml(inv, settings) {
        return StripeInvoicing.applies(inv, settings) ? '<div id="inv-stripe" aria-live="polite"></div>' : '';
    },

    async load(id) {
        StripeInvoicing._shown = null;
        if (!document.getElementById('inv-stripe')) return;
        try {
            StripeInvoicing._draw(id, await API.get(`/stripe-invoicing/invoices/${id}`));
        } catch (err) { toast(err.message, 'error'); }
    },

    _STATES: {
        sending: 'Being sent through Stripe now',
        unknown: 'Not known: an answer from Stripe was lost',
        mismatch: 'Final at Stripe, not recorded here',
        recorded: 'Final at Stripe and recorded here, not emailed yet',
        sent: 'Sent by Stripe',
        void: 'Void at Stripe',
    },
    _STATUSES: { open: 'open', paid: 'paid', uncollectible: 'uncollectible', void: 'void', draft: 'draft' },

    _draw(id, data) {
        const el = document.getElementById('inv-stripe');
        if (!el) return;
        StripeInvoicing._shown = { id: Number(id), state: data.state };
        const notSent = data.state === 'not_sent';
        if (notSent && !data.enabled && !data.problem) { el.innerHTML = ''; return; }
        const row = (label, value) => value ? `<strong>${label}:</strong> ${value}<br>` : '';
        const list = (items) => items.length
            ? `<ul style="margin:6px 0 0 18px;">${items.map(t => `<li>${escapeHtml(t)}</li>`).join('')}</ul>` : '';
        const money = (v) => v == null ? '' : formatCurrency(v);
        const button = (label, call, kind = 'secondary') =>
            `<button type="button" class="btn btn-sm btn-${kind}" data-write onclick="StripeInvoicing.${call}(${Number(id)})">${label}</button>`;
        const buttons = [];
        if (notSent && data.enabled && !data.blockers.length) buttons.push(button('Send through Stripe…', 'ask', 'primary'));
        if (data.state === 'unknown' || data.state === 'mismatch' || data.state === 'recorded') buttons.push(button('Send through Stripe', 'send', 'primary'));
        if (data.state === 'unknown' || data.state === 'mismatch') buttons.push(button('Cancel at Stripe', 'cancel'));
        if (!notSent) buttons.push(button('Check Stripe', 'check'));
        if (/^https:\/\//.test(data.hosted_url || '') && data.stripe_status === 'open') {
            buttons.push(`<a class="btn btn-sm btn-secondary" href="${escapeHtml(data.hosted_url)}" target="_blank" rel="noopener noreferrer">Open Stripe's page</a>`);
        }
        const mode = notSent ? data.key_mode : (data.livemode ? 'live' : 'test');
        const status = StripeInvoicing._STATUSES[data.stripe_status];
        const parts = (data.tax_parts || []).map(p =>
            `${p.name}${p.percent ? ` ${p.percent}%` : ''}: ${formatCurrency(p.amount)}`);
        el.innerHTML = `<div role="group" aria-labelledby="inv-stripe-h" style="margin:12px 0; padding:8px 10px; border:1px solid var(--panel-border); border-radius:4px;">
                <h3 id="inv-stripe-h" style="font-size:13px; margin-bottom:6px;">Stripe${mode ? ` <span class="badge" style="font-size:9px">${mode === 'live' ? 'Live key' : 'Test key'}</span>` : ''}</h3>
                ${notSent ? (data.blockers.length ? '<strong>This can\'t be sent through Stripe yet:</strong>' : '')
                    : row('State', escapeHtml(StripeInvoicing._STATES[data.state] || data.state) + (status && data.state === 'sent' ? ` (${status})` : ''))
                        + row('Stripe invoice', escapeHtml(data.stripe_number || ''))
                        + (data.state === 'mismatch' ? row('Before tax here', money(data.books_pretax)) + row('Before tax at Stripe', money(data.stripe_pretax)) : '')
                        + row('Tax worked out by Stripe', money(data.stripe_tax))
                        + row('Total at Stripe', money(data.stripe_total))}
                ${list(data.blockers)}${list(parts)}
                ${data.problem ? `<p style="margin-top:6px; color:var(--danger);">${escapeHtml(data.problem)}</p>` : ''}
                ${list(data.notices)}${notSent ? '' : list(data.remarks)}
                ${buttons.length ? `<div style="margin-top:8px; display:flex; flex-wrap:wrap; gap:6px;">${buttons.join('')}</div>` : ''}
            </div>`;
        if (typeof App !== 'undefined' && App.hideWriteControls) App.hideWriteControls(el);
    },

    // What a person should know first is asked for again, so it is as of now.
    async ask(id) {
        let data;
        try { data = await API.get(`/stripe-invoicing/invoices/${id}`); } catch (err) { toast(err.message, 'error'); return; }
        if (data.blockers.length) { StripeInvoicing._draw(id, data); return; }
        const words = [
            `Stripe works out the sales tax and emails its own invoice to ${data.email}. Once sent, this invoice can't be changed here; to correct it, void it and send a new one.`,
            ...data.remarks,
        ];
        if (await askConfirm(words.join('\n\n'))) await StripeInvoicing.send(id);
    },

    send(id) { return StripeInvoicing._do(id, 'send', 'Asking Stripe…'); },
    check(id) { return StripeInvoicing._do(id, 'check', 'Asking Stripe…'); },

    async cancel(id) {
        if (await askConfirm('Delete or void what Stripe has of this invoice? The invoice here stays, and can be changed and sent again.')) {
            await StripeInvoicing._do(id, 'cancel', 'Asking Stripe…');
        }
    },

    // One request at a time: the buttons are off until it is answered. The
    // server refuses a second send whatever this does.
    async _do(id, step, words) {
        const el = document.getElementById('inv-stripe');
        const buttons = el ? [...el.querySelectorAll('button')] : [];
        buttons.forEach(b => { b.disabled = true; });
        toast(words, 'info');
        try {
            const data = await API.post(`/stripe-invoicing/invoices/${id}/${step}`);
            if (data.problem) toast(data.problem, 'error');
            else if (step === 'send') toast('Sent by Stripe');
            else if (data.notices.length) toast(data.notices[0], 'warning');
            else toast(step === 'cancel' ? 'Canceled at Stripe' : 'Up to date with Stripe');
            // the invoice's own figures moved with it: draw it again
            if (document.getElementById('inv-stripe') === el) await InvoicesPage.view(id);
        } catch (err) {
            toast(err.message, 'error');
            buttons.forEach(b => { b.disabled = false; });
        }
    },

    voidNote(id) {
        const shown = StripeInvoicing._shown;
        return shown && shown.id === Number(id) && (shown.state === 'sent' || shown.state === 'recorded')
            ? ' It is voided at Stripe too, and its page there stops taking payment.' : '';
    },

    // Settings → Connections → Online Payments. The key is saved with the
    // page; this asks Stripe whether the saved one works.
    async checkConnection() {
        const el = document.getElementById('stripe-invoicing-check');
        if (!el) return;
        el.textContent = 'Asking Stripe…';
        try {
            const r = await API.post('/stripe-invoicing/check-connection');
            const states = r.registrations.length ? ` Collecting sales tax in: ${r.registrations.join(', ')}.` : '';
            el.textContent = (r.ok ? `The ${r.key_mode} key works and Stripe Tax is ready.` : r.problems.join(' ')) + states;
        } catch (err) { el.textContent = err.message; }
    },

    settingsHtml(s) {
        const saved = s.stripe_invoicing_key === SettingsPage._SECRET_PLACEHOLDER;
        return `<h4 id="settings-h-stripe-invoicing" style="margin:12px 0 4px; font-size:12px;">Stripe Invoicing</h4>
                    <div class="form-grid" role="group" aria-labelledby="settings-h-stripe-invoicing">
                        <div class="form-group"><label>Send invoices through Stripe</label>
                            <select name="stripe_invoicing_enabled" aria-describedby="settings-stripe-invoicing-help">
                                <option value="false" ${s.stripe_invoicing_enabled !== 'true' ? 'selected' : ''}>Disabled</option>
                                <option value="true" ${s.stripe_invoicing_enabled === 'true' ? 'selected' : ''}>Enabled</option>
                            </select></div>
                        <div class="form-group"><label>Restricted Key <span id="stripe-invoicing-mode"></span></label>
                            <input name="stripe_invoicing_key" type="password" autocomplete="off"${SettingsPage._secretDescribed(s.stripe_invoicing_key, 'stripe-invoicing-key-help')} value="${escapeHtml(s.stripe_invoicing_key || '')}" placeholder="rk_..."></div>
                        ${saved ? `<div class="form-group full-width">
                            <button type="button" class="btn btn-sm btn-secondary" data-admin data-write style="align-self:flex-start;" onclick="StripeInvoicing.checkConnection()">Check connection</button>
                            <div id="stripe-invoicing-check" role="status" style="margin-top:6px;"></div></div>` : ''}
                    </div>`;
    },

    // Whether the saved key is a live or a test one; the key is never sent
    async showMode() {
        const el = document.getElementById('stripe-invoicing-mode');
        if (!el) return;
        try {
            const { key_mode } = await API.get('/stripe-invoicing/status');
            if (key_mode) el.textContent = key_mode === 'live' ? '(live key saved)' : '(test key saved)';
        } catch (_) { /* the field alone still says one is saved */ }
    },

    itemFieldsHtml(item) {
        if (!StripeInvoicing.on()) return '';
        return `<div class="form-group"><label>Stripe tax code ${hint('What Stripe Tax decides the sales tax by on an invoice sent through Stripe. Blank uses General - Services (txcd_20030000) for a service or labor item and General - Tangible Goods (txcd_99999999) for a product or material. A shipping code (txcd_92010001) makes the line the invoice\'s shipping cost.', 'Stripe tax code')}</label>
                        <input name="stripe_tax_code" maxlength="13" placeholder="txcd_..." value="${escapeHtml(item.stripe_tax_code || '')}"></div>
                    <div class="form-group"><label>Stripe product id ${hint('Optional: the product this item is in your Stripe account.', 'Stripe product id')}</label>
                        <input name="stripe_product_id" maxlength="100" placeholder="prod_..." value="${escapeHtml(item.stripe_product_id || '')}"></div>`;
    },

    customerFieldHtml(c) {
        if (!StripeInvoicing.on()) return '';
        return `<div class="form-group"><label>Stripe customer id ${hint('Filled in the first time an invoice is sent through Stripe. Enter one yourself only if this customer is already in your Stripe account.', 'Stripe customer id')}</label>
                        <input name="stripe_customer_id" maxlength="100" placeholder="cus_..." value="${escapeHtml(c.stripe_customer_id || '')}"></div>`;
    },
};
