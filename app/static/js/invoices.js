/**
 * The "Create Invoices" form — QB2003's crown jewel, yellow paper
 * texture and all. We use an HTML table instead of a custom grid;
 * auto-fill on item selection lives in itemSelected() below.
 */

/**
 * Line arithmetic shared by every sales form — invoice, sales receipt,
 * estimate, credit memo and recurring schedule. A line rounds to the cent
 * the way the server stores it (accounting._q, half up), tax is taken on
 * the rounded taxable lines, and the total is their sum, so the figure a
 * form shows is the figure that posts. The credit memo and recurring forms
 * had no arithmetic at all: picking an item filled no price, nothing showed
 * a total, and $0.00 documents were saved (2.17.3 exploratory, W-M1 / F14).
 */
const SalesLines = {
    // To the cent, half away from zero, as the server's _q rounds: -2.005
    // is -2.01, never -2.00. The size is rounded and the sign put back, so a
    // negative half goes away from zero (Math.round(-200.5) is -200). The
    // value is read to 15 significant digits, all a double holds, and the
    // point is moved in that decimal text rather than by multiplying: 1.005
    // * 100 is 100.49999... in floating point, and 0.3 * 2.15 is
    // 0.6449999999999999, which is 0.645 to 15 digits and so $0.65 (#783).
    cents(x) {
        const n = Number(x) || 0;
        if (!Number.isFinite(n)) return n;
        const [digits, exp] = Math.abs(n).toPrecision(15).split('e');
        const r = Math.round(Number(`${digits}e${Number(exp || 0) + 2}`));
        const back = Number(`${r}e-2`); // NaN past 1e21, where r's text has an exponent
        return (n < 0 && r ? -1 : 1) * (Number.isFinite(back) ? back : r / 100);
    },

    // Fill a line from the item picked in its .line-item select: description,
    // price and the item's tax flag. Returns the item, or null for "--".
    // `allowNegative: false` is for a form whose server takes no discount
    // line (estimate, credit memo, recurring schedule): a Discount item's
    // price box keeps its floor there, so the form never offers a negative
    // price the save then refuses.
    fillFromItem(row, items, { allowNegative = true } = {}) {
        const itemId = row.querySelector('.line-item')?.value;
        const item = (items || []).find(i => i.id == itemId);
        if (!item) return null;
        const desc = row.querySelector('.line-desc');
        if (desc) desc.value = item.description || item.name;
        const rate = row.querySelector('.line-rate');
        if (rate) {
            rate.value = item.rate;
            // A Discount item's price is entered negative (-10.00); any other
            // item gets back the floor its box had.
            if (item.is_discount && allowNegative && rate.dataset) {
                if (rate.dataset.floor === undefined) rate.dataset.floor = rate.getAttribute('min') || '';
                rate.removeAttribute('min');
                rate.placeholder = '-10.00';
            } else if (rate.dataset && rate.dataset.floor !== undefined) {
                if (rate.dataset.floor) rate.setAttribute('min', rate.dataset.floor);
                delete rate.dataset.floor;
                rate.placeholder = '';
            }
        }
        const tax = row.querySelector('.line-taxable');
        if (tax) {
            // An exempt customer's boxes are held off (TaxExempt); remember
            // the item's flag for when the form switches back.
            if (tax.disabled) tax.dataset.was = item.is_taxable !== false ? '1' : '0';
            else tax.checked = item.is_taxable !== false;
        }
        return item;
    },

    // The stock a tracked item has, as a small note under the line's
    // quantity box (#642): "2 on hand", in the warning colour once it is
    // below zero. Nothing for a service or an untracked item. Drawn from
    // the items the form already fetched, so it costs no request.
    onHandHtml(itemId, items) {
        const item = (items || []).find(i => i.id == itemId);
        const tracked = !!(item && item.track_inventory);
        const count = tracked ? Number(item.quantity_on_hand || 0) : 0;
        const colour = count < 0 ? 'var(--text-warning)' : 'var(--text-muted)';
        return `<div class="line-on-hand" style="font-size:10px; white-space:nowrap; color:${colour};"${tracked ? '' : ' hidden'}>${tracked ? `${count.toLocaleString()} on hand` : ''}</div>`;
    },

    // Redraw the row's on-hand note for the item now picked.
    showOnHand(row, items) {
        const note = row.querySelector('.line-on-hand');
        if (!note) return;
        note.outerHTML = SalesLines.onHandHtml(row.querySelector('.line-item')?.value, items);
    },

    // Recompute every row of `tbody` and return {subtotal, tax, total}. A
    // row without a Tax box counts as taxable, as it does on the server.
    totals(tbody, taxPct, currency) {
        let subtotal = 0, taxable = 0;
        (tbody ? [...tbody.querySelectorAll('tr')] : []).forEach(row => {
            const qty = parseFloat(row.querySelector('.line-qty')?.value) || 0;
            const rate = parseFloat(row.querySelector('.line-rate')?.value) || 0;
            const amount = SalesLines.cents(qty * rate);
            subtotal += amount;
            if (row.querySelector('.line-taxable')?.checked !== false) taxable += amount;
            const cell = row.querySelector('.line-amount');
            if (cell) cell.textContent = SalesLines.money(amount, currency);
        });
        subtotal = SalesLines.cents(subtotal);
        const tax = SalesLines.tax(SalesLines.cents(taxable), taxPct);
        return { subtotal, tax, total: SalesLines.cents(subtotal + tax) };
    },

    // Tax on an amount at a percent typed on a form, to the cent, half up:
    // the figure the server stores. It is worked in whole cents and
    // ten-thousandths of a percent (a rate keeps four places), because a
    // binary fraction can put a half cent on the wrong side: $175,800.00
    // at 1.0875% is $1,911.825, so $1,911.83, and floating point showed
    // $1,911.82; a purchase order showed $8.41 for 8.25% of $102.00.
    tax(amount, taxPct) {
        const cents = Math.round((Number(amount) || 0) * 100);
        const units = SalesLines.percentUnits(taxPct);
        const product = Math.abs(cents * units) + 500000;
        if (!Number.isSafeInteger(product)) {
            return SalesLines.cents(SalesLines.cents(amount) * (parseFloat(taxPct) || 0) / 100);
        }
        const whole = (product - product % 1000000) / 1000000;
        return ((cents < 0) !== (units < 0) && whole ? -whole : whole) / 100;
    },

    // A typed percent in ten-thousandths ("8.875" is 88750), read from its
    // digits rather than through a binary fraction. A fifth place rounds
    // half up, as the server rounds the rate it is sent.
    percentUnits(taxPct) {
        const text = String(taxPct ?? '').trim();
        const m = /^(\d*)(?:\.(\d*))?$/.exec(text);
        if (!m || !(m[1] || m[2])) return Math.round((parseFloat(text) || 0) * 10000);
        const places = ((m[2] || '') + '00000').slice(0, 5);
        return Number(m[1] || 0) * 10000 + Number(places.slice(0, 4)) + (places[4] >= '5' ? 1 : 0);
    },

    // Write totals into the form's Subtotal / Tax / Total cells (by id).
    show(t, ids, currency) {
        const put = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = SalesLines.money(v, currency); };
        put(ids[0], t.subtotal); put(ids[1], t.tax); put(ids[2], t.total);
    },

    // Money as the document prints it: dollars in the home currency; a
    // foreign document carries its ISO code ("EUR 850.00"), so a euro
    // invoice never reads as $850.00 (W-M2). Matches the PDF's filter.
    money(amount, currency, places = 2) {
        const home = ((typeof App !== 'undefined' && App.settings && App.settings.home_currency) || 'USD').toUpperCase();
        const code = String(currency || '').trim().toUpperCase();
        const n = Number(amount) || 0;
        if (!code || code === home) {
            if (places === 2) return formatCurrency(amount);
            return new Intl.NumberFormat('en-US', { style: 'currency', currency: home, minimumFractionDigits: 2, maximumFractionDigits: places }).format(n);
        }
        const digits = n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: places });
        return `${code} ${digits}`;
    },

    // A unit price: two places, or up to four when it has them ($0.045).
    rate(value, currency) { return SalesLines.money(value, currency, 4); },

    // A document's tax rate (a fraction) as the percent it prints: at least
    // two places, up to the four a rate keeps ("8.875", "8.25", "7.00"), as
    // the PDFs print it (pdf_service's tax_percent filter).
    taxPercent(fraction) {
        return ((parseFloat(fraction) || 0) * 100).toFixed(4).replace(/0{1,2}$/, '');
    },

    // Send a sales document. One that adds up to $0.00 comes back refused
    // (409, code "zero_total") unless the person says it is meant to be:
    // no-charge warranty work is a real invoice, a form that filled in no
    // price was the accident (2.17.3 exploratory, W-M1 / F14). Ask the
    // server's question ("This invoice adds up to $0.00. Save it anyway?")
    // and on yes send it once more with allow_zero_total. `send(allow)`
    // makes the request; resolves to its answer, or null for no.
    // A refused save that needs only the user's say-so is asked and sent
    // again with the flag the server named: a $0.00 document (409
    // "zero_total") and, since 2.22.2, a customer past their credit limit
    // (409 "credit_limit", #256). `send(flags)` makes the request; flags is
    // {} first, then what the server asked for, so both can be granted in
    // one save. Returns null when the user said no.
    async sendAllowingZero(send, flags = {}) {
        try {
            return await send(flags);
        } catch (err) {
            const code = err && err.status === 409 && err.detail && err.detail.code;
            const flag = code === 'zero_total' ? 'allow_zero_total'
                : code === 'credit_limit' ? 'allow_over_credit_limit' : null;
            if (!flag || flags[flag]) throw err;
            if (!(await askConfirm(err.detail.question || err.message))) return null;
            return SalesLines.sendAllowingZero(send, { ...flags, [flag]: true });
        }
    },
};
window.SalesLines = SalesLines;

// Whether a new sales line's Tax box starts ticked and a new item is taxable:
// the company's "New lines and items are taxable" setting (#486), on unless
// it is "false". A stored line or an item that says is_taxable keeps it.
// Here beside SalesLines, which every sales form already loads.
const TaxDefault = {
    on() {
        const s = (typeof App !== 'undefined' && App && App.settings) || {};
        return s.new_lines_taxable !== 'false';
    },
    // The Tax box's attribute for a line drawn from `line` (blank = new).
    checked(line) {
        const flag = line ? line.is_taxable : undefined;
        return (flag === true || (flag !== false && TaxDefault.on())) ? 'checked' : '';
    },
};
window.TaxDefault = TaxDefault;

const InvoicesPage = {
    // The document's literal face, as the PDF prints it: a flagged pledge is a
    // PLEDGE, a sales receipt a SALES RECEIPT (a nonprofit's a DONATION
    // RECEIPT), everything else an INVOICE regardless of company vocabulary.
    docLabel(inv) {
        if (inv.is_sales_receipt) return Terms.isNonprofit() ? 'Donation Receipt' : 'Sales Receipt'; // literal face
        return inv.is_pledge ? 'Pledge' : 'Invoice'; // literal face
    },

    // The form's title, Save button and saved toast. A nonprofit's follow
    // the pledge box (a program fee is an Invoice, a pledge a Pledge); every
    // other company keeps the dictionary's words.
    formTitle(id, pledge) {
        if (!Terms.isNonprofit()) return Terms.text(id ? 'Edit Invoice' : 'New Invoice');
        return `${id ? 'Edit' : 'New'} ${InvoicesPage.docLabel({ is_pledge: pledge })}`; // literal face
    },
    // Whether a nonprofit's form starts with "This is a pledge" ticked: an
    // edit shows the saved flag; a new document is a pledge, except one
    // opened from a grant's Bill grant costs, which asks the donor to repay
    // costs and so is an invoice.
    pledgeStarts(id, inv, opts) {
        if (id) return !!(inv && inv.is_pledge);
        return !(opts && opts.openJobCosts);
    },
    saveNoun(pledge) {
        return Terms.isNonprofit() ? InvoicesPage.docLabel({ is_pledge: pledge }) : T('Invoice');
    },
    saveLabel(id, pledge) {
        return `Save ${InvoicesPage.saveNoun(pledge)}`;
    },
    // The document's word inside the form's sentences (the create note,
    // Save & New, the $0.00 and credit-limit questions), lower case: a
    // nonprofit's follows the pledge box, every other company keeps the
    // dictionary's word.
    noun(pledge) {
        return Terms.isNonprofit() ? InvoicesPage.docLabel({ is_pledge: pledge }).toLowerCase() : T('invoice');
    },
    // Whether the form's pledge box is ticked (a nonprofit's form only)
    formPledge(form) {
        return !!(form && form.is_pledge && form.is_pledge.checked);
    },
    // The view window's word for the document: a nonprofit's names its
    // printed face (a milestone or program-fee invoice is an Invoice);
    // every other company keeps the dictionary's word.
    viewNoun(inv) {
        return Terms.isNonprofit() ? InvoicesPage.docLabel(inv) : T('Invoice');
    },
    // The same word inside a sentence ("on this pledge"), lower case
    viewWord(inv) {
        return Terms.isNonprofit() ? InvoicesPage.docLabel(inv).toLowerCase() : T('invoice');
    },
    // Why a row's Mark Sent or Write Off is unavailable ('' when it is
    // not): the row keeps the button, grayed, with this as its reason (#1647)
    markSentOff(inv) {
        if (inv.status === 'open') return '';
        const w = InvoicesPage.viewWord(inv);
        if (inv.status === 'draft') return `A draft ${w} is not in the books. Post it before marking it sent`;
        return inv.status === 'void' ? `A void ${w} cannot be marked sent` : `This ${w} is already sent`;
    },
    writeOffOff(inv) {
        const w = InvoicesPage.viewWord(inv);
        if (inv.status === 'void') return `A void ${w} has nothing to write off`;
        if (inv.status === 'draft') return `A draft ${w} is not in the books, so there is nothing to write off`;
        return parseFloat(inv.balance_due) > 0 ? '' : `Nothing is open on this ${w}`;
    },
    // viewNoun as an onclick argument, so a dialog or toast opened from the
    // window names the same document the window does
    nounArg(inv) {
        return escapeHtml(JSON.stringify(InvoicesPage.viewNoun(inv)));
    },
    // the invoice's number as an argument of an inline handler, escaped for
    // the attribute it sits in
    numberArg(inv) {
        return escapeHtml(JSON.stringify(String(inv.invoice_number)));
    },
    savedToast(updated, form, draft = false) {
        const pledge = !!(form && form.is_pledge && form.is_pledge.checked);
        if (draft) return `${Terms.isNonprofit() ? InvoicesPage.docLabel({ is_pledge: pledge }) : T('Invoice')} saved as a draft. It is not in the books until you post it.`;
        if (!Terms.isNonprofit()) return Terms.text(updated ? 'Invoice updated' : 'Invoice created');
        return `${InvoicesPage.docLabel({ is_pledge: pledge })} ${updated ? 'updated' : 'created'}`; // literal face
    },
    pledgeToggled(pledge, id) {
        const title = $('#modal-title');
        if (title) title.textContent = InvoicesPage.formTitle(id, pledge);
        const btn = $('#invoice-form .form-actions button[type="submit"]:not([data-save-new])');
        if (btn) btn.textContent = InvoicesPage.saveLabel(id, pledge);
        const noun = InvoicesPage.noun(pledge);
        const said = $('#inv-create-note [data-doc-noun]');
        if (said) said.textContent = noun;
        const andNew = $('#invoice-form [data-save-new]');
        if (andNew) andNew.title = `Save this ${noun} and start the next one`;
    },

    async render() {
        // Sales receipts are invoices under the hood; they get their own
        // page, so keep them out of this list. The first page at once and
        // the rest in the background (#1647; issue #191 is why every row).
        const source = await listSource('/invoices?is_sales_receipt=false');
        const invoices = source.rows;
        return renderListPage({
            title: T('Invoices'),
            headerHtml: `<button class="btn btn-primary" ${App.shortcutAttrs('N', T('New Invoice'))} onclick="InvoicesPage.showForm()">+ ${T('New Invoice')}</button>`
                + (invoices.length ? ` <button class="btn btn-secondary" data-invoice-print-all onclick="InvoicesPage.printAll()" title="Print every ${T('invoice')} the list holds, as filtered and sorted, each on its own page">Print all</button>` : ''),
            filter: {
                id: 'inv-status-filter',
                options: [['draft', 'Draft'], ['open', 'Open'], ['sent', 'Sent'], ['partial', 'Partial'], ['paid', 'Paid'], ['void', 'Void']],
            },
            // From and To (#1909): the invoices dated in the range, which
            // Print all follows as it follows the status filter
            dates: { key: 'date' },
            empty: Terms.text(`<p>No invoices yet.</p>
                <button class="btn btn-primary" onclick="InvoicesPage.showForm()" style="margin-top:10px;">+ Create your first invoice</button>`),
            // Every column but Actions sorts (#650); until a heading is
            // pressed the list keeps the server's order, newest first.
            columns: [
                { label: '#', key: 'invoice_number' },
                { label: T('Customer'), key: 'customer_name' },
                { label: 'Date', key: 'date' },
                { label: 'Due Date', key: 'due_date' },
                { label: 'Status', key: 'status' },
                { label: 'Total', cls: 'amount', key: 'total' },
                { label: 'Balance', cls: 'amount', key: 'balance_due' },
                'Actions',
            ],
            sort: { id: 'inv-list' },
            items: invoices,
            source,
            row: inv => `<tr class="inv-row" data-status="${inv.status}" data-id="${inv.id}">
                    <td><strong>${escapeHtml(inv.invoice_number)}</strong></td>
                    <td>${escapeHtml(inv.customer_name || '')}</td>
                    <td>${formatDate(inv.date)}</td>
                    <td>${formatDate(inv.due_date)}</td>
                    <td>${statusBadge(inv.status)}</td>
                    <td class="amount">${SalesLines.money(inv.total, inv.currency)}</td>
                    <td class="amount">${SalesLines.money(inv.balance_due, inv.currency)}</td>
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="InvoicesPage.view(${inv.id})">View</button>
                        <button class="btn btn-sm btn-secondary" onclick="window.open('/api/invoices/${inv.id}/print-preview','_blank')">Print</button>
                        <button class="btn btn-sm btn-secondary" onclick="InvoicesPage.showForm(${inv.id})">Edit</button>
                        ${rowAction('Mark Sent', `InvoicesPage.markSent(${inv.id}, ${InvoicesPage.nounArg(inv)})`, { cls: 'btn-primary', off: InvoicesPage.markSentOff(inv) })}
                        ${rowAction('Write Off', `InvoicesPage.showWriteOff(${inv.id}, ${parseFloat(inv.balance_due) || 0}, ${InvoicesPage.nounArg(inv)})`, { off: InvoicesPage.writeOffOff(inv) })}
                    </td>
                </tr>`,
        });
    },

    // Print all (#1007): every invoice the list holds, as filtered (its
    // status, and its From and To dates, #1909) and in
    // the order it is sorted, across all its pages (#1647), in one print
    // preview, each on a page of its own. The same window.open as one
    // invoice's Print, so the desktop app opens its print window (#823).
    // Printing marks nothing as sent. A print preview draws up to
    // PRINT_ALL_MAX (the server's print_all.MAX_INVOICES: a Mac prints the
    // run's PDF, about 19 seconds for 200 and a minute and a half for
    // 1,000); a longer list is offered in consecutive parts.
    async printAll() {
        let rows = await ListView.whole('inv-list');
        // A range of dates (#1909) prints without its void invoices,
        // unless the status filter asks for them; with no dates set the
        // list prints as it always has.
        const on = ListView.chosen('inv-list');
        let voids = 0;
        if ((on.from || on.to) && !on.filter) {
            const held = rows.length;
            rows = rows.filter(inv => inv.status !== 'void');
            voids = held - rows.length;
        }
        const ids = rows.map(inv => inv.id).filter(Boolean);
        const leftOut = voids
            ? `${Number(voids).toLocaleString('en-US')} void ${T(voids === 1 ? 'invoice' : 'invoices')} in the range ${voids === 1 ? 'was' : 'were'} left out. Choose Void in the status filter to print ${voids === 1 ? 'it' : 'them'}.` : '';
        if (!ids.length) {
            toast(leftOut || `No ${T('invoices')} in the list to print.`, 'error');
            return;
        }
        if (leftOut) toast(leftOut);
        const max = InvoicesPage.PRINT_ALL_MAX;
        if (ids.length <= max) {
            InvoicesPage.printPart(ids);
            return;
        }
        InvoicesPage._printIds = ids;
        const n = v => Number(v).toLocaleString('en-US');
        const parts = [];
        for (let from = 0; from < ids.length; from += max) {
            const to = Math.min(ids.length, from + max);
            parts.push(`<button type="button" class="btn btn-secondary" data-print-part="${from}" onclick="InvoicesPage.printPartAt(this)">${n(from + 1)}–${n(to)}</button>`);
        }
        openModal(`Print all ${T('invoices')}`, `
            <p style="margin:0 0 10px;">The list holds ${n(ids.length)} ${T('invoices')}. They print ${n(max)} at a time:
                print each part in turn, in the list's order.</p>
            <div class="btn-group" style="flex-wrap:wrap;">${parts.join('')}</div>
            <div class="form-actions"><button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
    },
    PRINT_ALL_MAX: 200,

    // One part of a long Print all; the button says it was opened.
    printPartAt(button) {
        const from = Number(button.dataset.printPart);
        const ids = (InvoicesPage._printIds || []).slice(from, from + InvoicesPage.PRINT_ALL_MAX);
        if (!ids.length) return;
        InvoicesPage.printPart(ids);
        if (!/opened/.test(button.textContent)) button.textContent = `${button.textContent.trim()} (opened)`;
    },

    printPart(ids) {
        window.open(`/api/invoices/print-preview?ids=${ids.join(',')}`, '_blank');
    },

    // Forgive an open balance (a pledge that will never be paid, a balance
    // too small to collect): a write-off credit memo to Bad Debt Expense,
    // applied at once. Any company, since 2.22.2 (#255); it was drawn for
    // a nonprofit only, though the route never minded.
    showWriteOff(id, balance, noun = T('Invoice')) {
        openModal('Write Off Balance', `
            <form onsubmit="InvoicesPage.saveWriteOff(event, ${id})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Date *</label><input name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Amount *</label><input name="amount" class="money" type="number" step="any" required value="${balance.toFixed(2)}"></div>
                    <div class="form-group full-width"><label>Memo</label><input name="memo" placeholder="${Terms.isNonprofit() ? 'e.g. pledge withdrawn' : 'e.g. too small to collect'}"></div>
                </div>
                <div style="font-size:11px;color:var(--gray-500);margin-top:6px">Posts a credit memo to Bad Debt Expense and applies it to this ${noun.toLowerCase()}. Void the credit memo to undo.</div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Write Off</button>
                </div>
            </form>`);
    },

    async saveWriteOff(e, id) {
        e.preventDefault();
        const form = e.target;
        try {
            const cm = await API.post(`/invoices/${id}/write-off`, {
                date: form.date.value, amount: parseFloat(form.amount.value), memo: form.memo.value || null,
            });
            toastPosted(`Written off as credit memo ${cm.memo_number}`);
            closeModal();
            App.navigate('#/invoices');
        } catch (err) { AmountProblem.show(form, err, { amount: ['Write-off'] }); toast(err.message, 'error'); }
    },

    async view(id) {
        const [inv, settings] = await Promise.all([
            API.get(`/invoices/${id}`),
            API.get('/settings'),
        ]);
        // not in the books: posted or deleted from here, and nothing else a
        // posted invoice can do
        const draft = inv.status === 'draft';
        const money = (v) => SalesLines.money(v, inv.currency);
        // the item the line holds, as the server names it: an item made
        // inactive since is still named (NEW-318)
        const itemLabel = (l) => {
            if (!l.item_name) return '';
            return l.item_code ? `${l.item_code} — ${l.item_name}` : l.item_name;
        };
        let linesHtml = inv.lines.map(l =>
            `<tr><td>${escapeHtml(itemLabel(l))}</td><td>${escapeHtml(l.description || '')}${InvoicesPage.categoryBadge(l.cost_category_name)}</td><td class="amount">${l.quantity}</td>
             <td class="amount">${SalesLines.rate(l.rate, inv.currency)}</td><td class="amount">${money(l.amount)}</td></tr>`
        ).join('');
        // A pay application's invoice with no lines (#751, #815): name what it
        // bills (the release, the retainage a lower percent gives back), and
        // drop the $0.00 subtotal, tax and total rows. The rows are the
        // server's (GET /invoices/{id}), never re-derived here.
        const retainageLines = inv.retainage_lines || [];
        const lineless = retainageLines.length > 0;
        if (lineless) {
            linesHtml = retainageLines.map(r =>
                `<tr><td></td><td>${escapeHtml(r.description)}</td><td class="amount">1</td>
             <td class="amount">${money(r.amount)}</td><td class="amount">${money(r.amount)}</td></tr>`
            ).join('');
        }
        const zeroTotal = lineless && !Number(inv.total) && !Number(inv.tax_amount);
        const held = Number(inv.retainage_held);

        openModal(`${InvoicesPage.viewNoun(inv)} #${inv.invoice_number}`, `
            ${InvoicesPage.logoOptionHtml(settings)}
            <div style="margin-bottom:12px;">
                <strong>${T('Customer')}:</strong> ${escapeHtml(inv.customer_name || '')}<br>
                ${inv.contact_name ? `<strong>Attn:</strong> ${escapeHtml(inv.contact_name)}<br>` : ''}
                <strong>Date:</strong> ${formatDate(inv.date)}<br>
                <strong>Due:</strong> ${formatDate(inv.due_date)}<br>
                ${inv.terms ? `<strong>Terms:</strong> ${escapeHtml(inv.terms)}<br>` : ''}
                ${PaymentTerms.viewHtml(inv)}
                <strong>Status:</strong> ${statusBadge(inv.status)}<br>
                ${inv.po_number ? `<strong>${Terms.isNonprofit() ? 'PO / Award #' : 'PO#'}:</strong> ${escapeHtml(inv.po_number)}<br>` : ''}
            </div>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Item</th><th scope="col">Description</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Rate</th><th scope="col" class="amount">Amount</th></tr></thead>
                <tbody>${linesHtml}</tbody>
            </table></div>
            <div class="invoice-totals">
                ${zeroTotal ? '' : `<div class="total-row"><span class="label">Subtotal</span><span class="value">${money(inv.subtotal)}</span></div>
                <div class="total-row"><span class="label">Tax</span><span class="value">${money(inv.tax_amount)}</span></div>
                <div class="total-row grand-total"><span class="label">Total</span><span class="value">${money(inv.total)}</span></div>`}
                ${held > 0 && !lineless ? `<div class="total-row"><span class="label">Retainage withheld this period</span><span class="value">-${money(inv.retainage_held)}</span></div>` : ''}
                ${held < 0 && !lineless ? `<div class="total-row"><span class="label">Retainage reduction this period</span><span class="value">${money((-held).toFixed(2))}</span></div>` : ''}
                ${Number(inv.retainage_released) && !lineless ? `<div class="total-row"><span class="label">Retainage released</span><span class="value">${money(inv.retainage_released)}</span></div>` : ''}
                ${(held || Number(inv.retainage_released)) && !(lineless && inv.status === 'void') ? `<div class="total-row"><span class="label">Current payment due</span><span class="value">${money((Number(inv.total) - Number(inv.retainage_held) + Number(inv.retainage_released)).toFixed(2))}</span></div>` : ''}
                <div class="total-row"><span class="label">Paid</span><span class="value">${money(inv.amount_paid)}</span></div>
                <div class="total-row grand-total"><span class="label">Balance Due</span><span class="value">${money(inv.balance_due)}</span></div>
            </div>
            ${inv.notes ? `<p style="margin-top:12px;color:var(--gray-500);">${escapeHtml(inv.notes)}</p>` : ''}
            ${inv.no_online_payment && !inv.stripe_invoice_number && featureOn('online_payments') ? `<p class="hint" id="inv-no-online-payment" style="margin-top:12px;">No online payment: this ${T('invoice')} has no pay link, and its emails carry none. Record payments for it under Receive Payments.</p>` : ''}
            ${typeof StripeInvoicing === 'undefined' ? '' : StripeInvoicing.panelHtml(inv, settings)}
            <div id="inv-credit-note"></div>
            ${InvoicesPage.appliedMoneyHtml(inv)}
            ${InvoicesPage.linkedPOsPanelHtml(inv)}
            ${InvoicesPage.attachmentsPanelHtml('invoice', inv.id)}
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('invoice', inv.id)}
            ${draft ? `<p class="hint" id="inv-draft-note" style="margin-top:12px;">This ${InvoicesPage.viewWord(inv)} is a draft. It is not in the books: nothing is owed on it, and it can't be emailed, paid or credited until you post it. It posts on its own date, ${formatDate(inv.date)}.</p>` : ''}
            <div class="form-actions">
                <button class="btn btn-secondary" data-invoice-logo-action onclick="window.open('/api/invoices/${inv.id}/pdf','_blank')">Save PDF</button>
                <button class="btn btn-secondary" data-invoice-logo-action onclick="window.open('/api/invoices/${inv.id}/print-preview','_blank')">Print</button>
                <button class="btn btn-secondary" onclick="InvoicesPage.duplicate(${inv.id})">Duplicate</button>
                ${InvoicesPage.canRecur(inv) ? `<button class="btn btn-secondary" data-write onclick="InvoicesPage.makeRecurring(${inv.id})">New ${T('Recurring Invoices').replace(/s$/, '')}</button>` : ''}
                ${draft ? `<button class="btn btn-primary" data-write onclick="InvoicesPage.postDraft(${inv.id}, ${InvoicesPage.nounArg(inv)})">Post ${InvoicesPage.viewNoun(inv)}</button>
                <button data-destructive data-write class="btn btn-danger" onclick="InvoicesPage.deleteDraft(${inv.id}, ${InvoicesPage.numberArg(inv)}, ${InvoicesPage.nounArg(inv)})">Delete Draft</button>`
                : inv.stripe_invoice_number ? '' : `<button class="btn btn-secondary" data-invoice-logo-action onclick="InvoicesPage.emailInvoice(${inv.id})">Email ${InvoicesPage.viewNoun(inv)}</button>`}
                ${draft || inv.no_online_payment || !featureOn('online_payments') ? '' : `<button class="btn btn-secondary" onclick="InvoicesPage.copyPaymentLink(${inv.id})">Copy Payment Link</button>`}
                ${!draft && inv.checkout_provider && inv.status !== 'paid' && inv.status !== 'void' ? `<button class="btn btn-secondary" onclick="InvoicesPage.checkPaymentStatus(${inv.id}, '${inv.checkout_provider}')">Check Payment Status</button>` : ''}
                ${inv.status === 'open' ? `<button class="btn btn-primary" onclick="InvoicesPage.markSent(${inv.id}, ${InvoicesPage.nounArg(inv)})">Mark Sent</button>` : ''}
                ${!draft && inv.status !== 'void' && parseFloat(inv.balance_due) > 0 ? `<button class="btn btn-secondary" onclick="InvoicesPage.showWriteOff(${inv.id}, ${parseFloat(inv.balance_due)}, ${InvoicesPage.nounArg(inv)})">Write Off</button>` : ''}
                ${!draft && inv.status !== 'void' ? `<button data-destructive class="btn btn-danger" onclick="InvoicesPage.void(${inv.id}, ${InvoicesPage.nounArg(inv)})">Void ${InvoicesPage.viewNoun(inv)}</button>` : ''}
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
        // the document's own address, so Back returns to the list and the Open group lists it (NEW-164)
        if (App.documentAddress) App.documentAddress(`#/invoices/${Number(id)}`);
        InvoicesPage.loadAttachments('invoice', inv.id);
        InvoicesPage.loadCreditNote(inv);
        if (typeof StripeInvoicing !== 'undefined') StripeInvoicing.load(inv.id);
    },

    // Payments and credit memos applied to this invoice (#1653), each a
    // link to its own document. The rows come from GET /invoices/{id}
    // (applied_money); the link is marked as the row's opener so a
    // double-click opens it too.
    appliedMoneyHtml(inv) {
        const rows = (inv && inv.applied_money) || [];
        if (!rows.length) return '';
        const money = (v) => SalesLines.money(v, inv.currency);
        const link = (r) => {
            const kind = r.kind || '';
            const href = kind === 'payment' || kind === 'returned' ? `#/payments/${Number(r.id)}` : `#/credit-memos/${Number(r.id)}`;
            const word = kind === 'payment' ? 'Payment'
                : kind === 'returned' ? 'Returned check'
                : kind === 'write_off' ? 'Write-off'
                    : kind === 'discount' ? 'Early-payment credit'
                        : 'Credit memo';
            const num = r.number ? ` ${escapeHtml(r.number)}` : ` #${Number(r.id)}`;
            return `<a href="${href}" data-row-open style="color:var(--text-link); text-decoration:none;">${escapeHtml(word)}${num}</a>`;
        };
        const body = rows.map(r => `<tr>
                <td>${formatDate(r.date)}</td>
                <td>${link(r)}</td>
                <td class="amount">${money(r.amount)}</td>
            </tr>`).join('');
        return `<div class="invoice-applied-money" style="margin-top:16px;">
                <h3 style="font-size:13px; margin-bottom:8px;">Payments and Credit Memos</h3>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Date</th><th scope="col">Applied by</th><th scope="col" class="amount">Amount</th></tr></thead>
                    <tbody>${body}</tbody>
                </table></div>
            </div>`;
    },

    // Credit the customer already holds — the unapplied part of a payment,
    // a credit memo — can be applied to this invoice from here. The apply
    // existed (Receive Payments, the payment, the customer page), but the
    // invoice, where the balance is looked at, had no way to it (found
    // integrating the 2.17.3 exploratory fixes). Only credit in the
    // invoice's own currency can pay it.
    _usableCredits(inv, credits) {
        if (!credits || !Array.isArray(credits.credits)) return [];
        const code = String(inv.currency || credits.home_currency || '').toUpperCase();
        return credits.credits.filter(c =>
            String(c.currency || '').toUpperCase() === code && (parseFloat(c.available) || 0) > 0);
    },

    async loadCreditNote(inv) {
        const el = $('#inv-credit-note');
        // Stripe asks for the whole of an invoice it sent: no credit goes on it
        if (!el || inv.stripe_invoice_number || inv.status === 'void' || inv.status === 'draft' || !((parseFloat(inv.balance_due) || 0) > 0)) return;
        let credits;
        try { credits = await API.get(`/customers/${inv.customer_id}/credits`); } catch (e) { return; }
        const usable = InvoicesPage._usableCredits(inv, credits);
        if (!usable.length) return;
        const held = usable.reduce((sum, c) => sum + PaymentsPage._cents(c.available), 0) / 100;
        el.innerHTML = `<div style="margin:12px 0; padding:8px 10px; border-radius:4px; background:#fff4d6; color:#7a5500;">
                ${escapeHtml(Terms.text(`This customer has ${SalesLines.money(held, inv.currency)} in credit not applied to an invoice yet.`))}
                <button type="button" class="btn btn-sm btn-primary" style="margin-left:8px;" onclick="InvoicesPage.showApplyCredit(${inv.id})">Apply Credit</button>
            </div>`;
    },

    // Each usable credit with an amount to take from it, filled oldest first
    // up to what the invoice still owes; any of it can be changed.
    async showApplyCredit(invoiceId) {
        let inv, credits;
        try {
            inv = await API.get(`/invoices/${invoiceId}`);
            credits = await API.get(`/customers/${inv.customer_id}/credits`);
        } catch (err) { toast(err.message, 'error'); return; }
        const usable = InvoicesPage._usableCredits(inv, credits);
        const cents = PaymentsPage._cents;
        const money = (v) => SalesLines.money(v, inv.currency);
        const due = cents(inv.balance_due);
        InvoicesPage._applying = { due, currency: inv.currency, word: InvoicesPage.viewWord(inv) };
        let left = due;
        const rows = usable.map(c => {
            const take = Math.max(0, Math.min(left, cents(c.available)));
            left -= take;
            const label = PaymentsPage._creditLabel(c);
            return `<tr>
                <td>${escapeHtml(label)}</td>
                <td class="amount">${money(c.available)}</td>
                <td><input class="credit-take money" data-kind="${escapeHtml(c.kind)}" data-id="${c.id}" data-max="${c.available}" data-label="${escapeHtml(label)}"
                    type="number" step="any" value="${take > 0 ? (take / 100).toFixed(2) : ''}"
                    aria-label="Apply from ${escapeHtml(label)}" oninput="InvoicesPage._applyCreditStatus()" style="width:100px;"></td>
            </tr>`;
        }).join('');
        openModal(`Apply Credit to ${InvoicesPage.viewNoun(inv)} #${inv.invoice_number}`, `
            <form onsubmit="InvoicesPage.saveApplyCredit(event, ${inv.id})" data-amount-form>
                <p style="margin-bottom:8px;">${escapeHtml(inv.customer_name || '')} owes <strong>${money(inv.balance_due)}</strong> on this ${InvoicesPage.viewWord(inv)}.</p>
                ${usable.length ? `<div class="table-container"><table><thead><tr>
                    <th scope="col">Credit</th><th scope="col" class="amount">Available</th><th scope="col" class="amount">Apply</th>
                </tr></thead><tbody>${rows}</tbody></table></div>
                <div id="apply-credit-status" style="margin-top:8px; font-size:13px;"></div>`
                : `<p style="color:var(--gray-400);">${Terms.text('This customer has no credit in this currency to apply.')}</p>`}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="InvoicesPage.view(${inv.id})">Cancel</button>
                    ${usable.length ? '<button type="submit" class="btn btn-primary">Apply Credit</button>' : ''}
                </div>
            </form>`);
        InvoicesPage._applyCreditStatus();
    },

    // What the amounts come to against what the invoice owes, as they are typed.
    _applyCreditStatus() {
        const el = $('#apply-credit-status');
        const state = InvoicesPage._applying;
        if (!el || !state) return;
        const money = (c) => SalesLines.money(c / 100, state.currency);
        let used = 0, over = false;
        $$('.credit-take').forEach(input => {
            const c = PaymentsPage._cents(input.value);
            used += c;
            if (c > PaymentsPage._cents(input.dataset.max)) over = true;
        });
        const bad = over || used > state.due;
        el.style.color = bad ? 'var(--text-danger)' : 'var(--gray-600)';
        el.textContent = over
            ? 'One of the amounts is more than that credit has left.'
            : used > state.due
                ? `That is ${money(used - state.due)} more than the ${state.word || T('invoice')} owes.`
                : `Applying ${money(used)}; ${money(state.due - used)} still due.`;
    },

    // One request per credit. Every row is checked before anything is sent
    // (#803, as the Apply Credit dialogs since #747): a credit over what it
    // has, or the rows together over what the invoice owes, is refused whole
    // with the row named. A refusal part-way stops there, says what was
    // applied before it, and opens the dialog again on what remains, so a
    // second Apply never sends a credit the server already took.
    async saveApplyCredit(e, invoiceId) {
        e.preventDefault();
        const form = e.target;
        // a figure finer than a cent, or a minus, at its box (#1442)
        if (AmountProblem.rows(form, $$('.credit-take'))) return;
        const state = InvoicesPage._applying || {};
        const money = (v) => SalesLines.money(v, state.currency);
        const picks = [];
        let total = 0;
        for (const input of $$('.credit-take')) {
            const c = PaymentsPage._cents(input.value);
            if (c <= 0) continue;
            const label = input.dataset.label || `Credit ${input.dataset.id}`;
            if (input.dataset.max !== undefined && c > PaymentsPage._cents(input.dataset.max)) {
                const said = `${label}: ${money(c / 100)} is more than the ${money(input.dataset.max)} it has left. Nothing was applied.`;
                AmountProblem.say(form, input, said);
                toast(said, 'error');
                return;
            }
            total += c;
            picks.push({ kind: input.dataset.kind, id: parseInt(input.dataset.id), amount: c / 100, label });
        }
        if (!picks.length) { toast('Enter an amount to apply', 'error'); return; }
        if (typeof state.due === 'number' && total > state.due) {
            toast(`${money(total / 100)} is more than the ${money(state.due / 100)} the ${state.word || T('invoice')} owes. Nothing was applied.`, 'error');
            return;
        }
        const applied = [];
        for (const p of picks) {
            try {
                await PaymentsPage.applyCredit(p.kind, p.id, [{ invoice_id: invoiceId, amount: p.amount }]);
            } catch (err) {
                const before = applied.map(a => `${money(a.amount)} from ${a.label}`);
                toast(PaymentsPage._stoppedAt(p.label, err, before), 'error');
                if (applied.length) await InvoicesPage.showApplyCredit(invoiceId);
                return;
            }
            applied.push(p);
        }
        toast('Credit applied');
        App.refresh();
    },

    logoOptionHtml(settings) {
        if (!settings.company_logo_path) return '';
        const enabled = settings.invoice_show_logo !== 'false';
        // A company setting: the server takes Settings changes from an
        // administrator only, so another sign-in sees it locked, and why.
        // Marked data-admin as well, for a view opened before the role is
        // known (App.adminPass locks it then).
        const canChange = !App.role || App.role === 'admin';
        return `<div class="invoice-logo-option">
            <img class="invoice-logo-preview" src="${escapeHtml(settings.company_logo_path)}" alt="Company logo" ${enabled ? '' : 'hidden'}>
            <div>
                <label for="inv-show-logo">
                    <input id="inv-show-logo" type="checkbox" data-admin ${enabled ? 'checked' : ''} ${canChange ? '' : 'disabled'} onchange="InvoicesPage.setLogoOption(this)">
                    Show company logo on invoices
                    ${canChange ? hint('Applies to all invoices: PDF, Print, and emailed attachments. Changes save immediately.', 'Show company logo on invoices') : ''}
                </label>
                ${canChange ? '' : '<div class="invoice-logo-help">Applies to all invoices. Only an administrator can change this, in Settings.</div>'}
                <div class="invoice-logo-status" role="status" aria-live="polite"></div>
            </div>
        </div>`;
    },

    async setLogoOption(input) {
        const enabled = input.checked;
        const option = input.closest('.invoice-logo-option');
        const preview = option.querySelector('.invoice-logo-preview');
        const status = option.querySelector('.invoice-logo-status');
        // Keep document actions from using the previous preference while saving.
        const actions = Array.from(input.closest('#modal-body').querySelectorAll('[data-invoice-logo-action]'))
            .map(button => ({ button, disabled: button.disabled }));
        input.disabled = true;
        actions.forEach(({ button }) => { button.disabled = true; });
        status.classList.remove('invoice-logo-error');
        status.textContent = 'Saving logo option…';
        try {
            await API.put('/settings', { invoice_show_logo: String(enabled) });
            App.settings.invoice_show_logo = String(enabled);
            preview.hidden = !enabled;
            status.textContent = 'Saved for all invoices.';
        } catch (err) {
            input.checked = !enabled;
            status.classList.add('invoice-logo-error');
            status.textContent = `Could not save logo option: ${err.message}`;
        } finally {
            input.disabled = false;
            actions.forEach(({ button, disabled }) => { button.disabled = disabled; });
        }
    },

    // `noun` is the document's name as its window gives it (viewNoun)
    async void(id, noun = T('Invoice')) {
        if (!(await askConfirm(`Void this ${noun.toLowerCase()}? This cannot be undone.${typeof StripeInvoicing === 'undefined' ? '' : StripeInvoicing.voidNote(id)}`, { danger: true }))) return;
        try {
            const r = await API.post(`/invoices/${id}/void`);
            toast(`${noun} voided`);
            // where the balance went: one carried over from QuickBooks Online
            if (r && r.notice) toast(r.notice);
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    async markSent(id, noun = T('Invoice')) {
        try {
            await API.post(`/invoices/${id}/send`);
            toast(`${noun} marked as sent`);
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    // Post a draft: the server asks what an ordinary save asks (a $0.00
    // total, the credit limit), and each question is put as it is there.
    async postDraft(id, noun = T('Invoice')) {
        try {
            const inv = await SalesLines.sendAllowingZero(flags =>
                API.post(`/invoices/${id}/post`, Object.keys(flags).length ? flags : undefined));
            if (!inv) return;
            toastPosted(`${noun} #${inv.invoice_number} posted`);
            for (const w of inv.warnings || []) toast(w, 'warning');
            App.refresh();
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteDraft(id, number, noun = T('Invoice')) {
        if (!(await askConfirm(`Delete draft ${noun.toLowerCase()} ${number}? It was never in the books, so nothing else changes. Its number is not used again.`, { danger: true }))) return;
        try {
            await API.del(`/invoices/${id}`);
            toast(`Draft ${noun.toLowerCase()} ${number} deleted`);
            closeModal();
            App.navigate('#/invoices');
        } catch (err) { toast(err.message, 'error'); }
    },

    async duplicate(id) {
        try {
            const inv = await SalesLines.sendAllowingZero(flags =>
                API.post(`/invoices/${id}/duplicate`, Object.keys(flags).length ? flags : undefined));
            if (!inv) return;
            toast(`Duplicated as ${InvoicesPage.viewNoun(inv)} #${inv.invoice_number}`);
            // another customer's job stored on the original was left off
            if (inv.jobs_left_off && inv.jobs_left_off.length) toast(JobPicker.leftOffNote(inv.jobs_left_off), 'info');
            closeModal();
            App.navigate('#/invoices');
        } catch (err) { toast(err.message, 'error'); }
    },

    // A schedule makes ordinary invoices in home currency: not a sales
    // receipt, a pay application's invoice or a foreign one.
    canRecur(inv) {
        const home = String((App.settings && App.settings.home_currency) || 'USD').toUpperCase();
        return !inv.is_sales_receipt && !inv.pay_application_id && (inv.lines || []).length > 0
            && String(inv.currency || home).toUpperCase() === home;
    },

    // The recurring form filled in from this invoice (#1391); Save there
    // makes the schedule, and nothing is made before it.
    async makeRecurring(id) {
        try {
            await RecurringPage.fromInvoice(await API.get(`/invoices/${id}`));
        } catch (err) { toast(err.message, 'error'); }
    },

    async copyPaymentLink(id) {
        let data;
        try {
            // POST makes the link when the invoice has none and answers the
            // same one after (#659); a GET only reads one that exists.
            data = await API.post(`/payments/payment-link/${id}`);
        } catch (err) { toast(err.message, 'error'); return; }
        // Fetching the link and copying it fail for unrelated reasons, and
        // reporting a clipboard refusal as an API error sent people looking
        // in the wrong place.
        return copyToClipboard(data.url, 'Payment link');
    },

    // Desktop-mode fallback: webhooks can't reach 127.0.0.1, so poll the
    // provider for the invoice's last checkout and record it if captured.
    async checkPaymentStatus(id, provider) {
        try {
            const data = await API.post(`/payments/${provider || 'stripe'}/check-status/${id}`);
            if (data.status === 'payment_recorded') {
                toastPosted('Payment received and recorded');
                closeModal();
                App.navigate('#/invoices');
            } else if (data.status === 'already_processed') {
                toast('Payment was already recorded');
            } else if (data.status === 'no_checkout') {
                toast('No checkout has been started for this invoice');
            } else {
                toast(`Not paid yet (provider status: ${data.provider_status || 'unknown'})`);
            }
        } catch (err) { toast(err.message, 'error'); }
    },

    async emailInvoice(id) {
        const inv = await API.get(`/invoices/${id}`);
        // The invoice has no address of its own; send to the customer's. It
        // read a field the invoice never had, so the box was always empty (W-L3).
        // The customer's contacts that receive invoices start in the CC
        // box (#1231); with no email on the customer, the first of them is
        // the recipient. Either box can be changed before sending.
        const sendTo = await ContactsPanel.sendTo(inv.customer_id, 'invoice');
        const email = sendTo.to;
        // titled, and toasted once sent, by the document's own name: a
        // nonprofit's program-fee invoice is an Invoice, a donation receipt
        // a Donation Receipt
        const noun = InvoicesPage.viewNoun(inv);
        openModal(`Email ${noun}`, `
            <form onsubmit="InvoicesPage.sendEmail(event, ${id}, ${InvoicesPage.nounArg(inv)})" data-sends-email>
                <div class="form-grid">
                    <div class="form-group full-width"><label>Recipient Email *</label>
                        <input name="recipient" type="email" required value="${escapeHtml(email)}"></div>
                    <div class="form-group"><label>CC ${hint('Optional. Separate addresses with commas.', 'CC')}</label>
                        <input name="cc" placeholder="office@example.com" value="${escapeHtml(sendTo.cc)}"></div>
                    <div class="form-group"><label>BCC ${hint('Optional. Hidden from the recipient.', 'BCC')}</label>
                        <input name="bcc" placeholder="books@example.com"></div>
                    <div class="form-group full-width"><label>Subject</label>
                        <input name="subject" placeholder="Loading from your template…"></div>
                    <div class="form-group full-width"><label>Message ${hint('Appears at the top of the email. Leave it blank to send your template as it is.', 'Message')}</label>
                        <textarea name="message" oninput="InvoicesPage.queueEmailPreview(${id})"></textarea></div>
                </div>
                <details style="margin-top:4px;" open>
                    <summary style="cursor:pointer; font-size:12px; font-weight:600;">Preview — this is what will be sent</summary>
                    <div id="email-preview" style="border:1px solid var(--border); border-radius:4px; margin-top:6px; background:#fff; color:#333;">
                        <em style="display:block; padding:10px;">Loading…</em>
                    </div>
                </details>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Send Email</button>
                </div>
            </form>`);
        InvoicesPage.refreshEmailPreview(id, true);
    },

    // The preview is rendered by the SAME server code that sends, so what an
    // operator reads here is what the customer receives. Before #140 the
    // dialog showed a hardcoded subject and the saved template was never
    // loaded at all — so there was nothing to preview and no way to tell.
    _previewTimer: null,

    queueEmailPreview(id) {
        clearTimeout(InvoicesPage._previewTimer);
        InvoicesPage._previewTimer = setTimeout(() => InvoicesPage.refreshEmailPreview(id), 350);
    },

    async refreshEmailPreview(id, fillSubject = false) {
        const form = $('#modal-body form');
        if (!form) return;
        const target = $('#email-preview');
        try {
            const out = await API.post(`/invoices/${id}/email-preview`, {
                recipient: form.recipient.value || null,
                subject: fillSubject ? null : (form.subject.value || null),
                message: form.message.value || null,
            }, { readOnly: true });
            if (fillSubject && !form.subject.value) form.subject.value = out.subject;
            if (target) InvoicesPage.showEmailPreview(target, out.html_body);
        } catch (err) {
            if (target) {
                target.textContent = `Preview unavailable: ${err.message}`;
                target.style.padding = '10px';
            }
        }
    },

    // The email is someone's saved template, so it is drawn in a frame that
    // runs nothing and reaches nothing in the app: a sandboxed frame, as the
    // template preview in Settings is. It is never written into this page.
    showEmailPreview(target, html) {
        let frame = target.querySelector('iframe');
        if (!frame) {
            frame = document.createElement('iframe');
            frame.setAttribute('sandbox', '');
            frame.title = 'Email preview';
            frame.style.cssText = 'display:block; width:100%; height:260px; border:0; background:#fff;';
            target.textContent = '';
            target.style.padding = '0';
            target.appendChild(frame);
        }
        drawEmailPreview(frame, html);
    },

    async sendEmail(e, id, noun = T('Invoice')) {
        e.preventDefault();
        const form = e.target;
        try {
            const res = await API.post(`/invoices/${id}/email`, {
                recipient: form.recipient.value,
                cc: form.cc.value.trim() || null,
                bcc: form.bcc.value.trim() || null,
                subject: form.subject.value,
                message: form.message.value,
            });
            // a copy the mail server refused is said with it
            toast(res && res.note ? `${noun} emailed. ${res.note}` : `${noun} emailed`,
                res && res.note ? 'warning' : 'success');
            closeModal();
        } catch (err) {
            // An administrator is offered the Recent sends section, where the
            // failure and its reason are listed (#447). Anyone else cannot
            // open it; the server's message says an administrator can see
            // why, so the toast offers no link.
            if (App.isAdmin()) {
                toastAction(err.message, 'Recent sends', () => {
                    try { sessionStorage.setItem('settings_focus', 'settings-h-email-recent-sends'); } catch (e) {}
                    App.navigate('#/settings');
                }, 8000, null, { type: 'error' });
            } else {
                toast(err.message, 'error');
            }
        }
    },

    lineCount: 0,
    _customers: [],
    _messages: [],

    // A saved message copies its text into Notes, where it can still be
    // edited; the invoice keeps the text, not the choice (#392). Picking a
    // message replaces Notes when they are empty or still hold a saved
    // message's text as it is; when they hold something typed by hand the
    // chosen text is appended on a new line, so nothing is thrown away.
    // "(none)" clears Notes only when they hold a saved message's text.
    messageChosen(id) {
        const notes = $('#invoice-form [name="notes"]');
        if (!notes) return;
        const current = notes.value.trim();
        const isSaved = current === '' || InvoicesPage._messages.some(m => m.body.trim() === current);
        const chosen = InvoicesPage._messages.find(m => String(m.id) === String(id));
        if (chosen) {
            notes.value = isSaved ? chosen.body : `${notes.value.replace(/\s+$/, '')}\n${chosen.body}`;
            return;
        }
        if (isSaved && current !== '') notes.value = '';
    },

    // The date a new invoice starts on: Save & New sets it to the date just
    // used (#1316), and the form takes it once; otherwise today.
    _startDate: null,
    // opts.jobId: a new invoice opened from a job's page starts on that job
    async showForm(id = null, prefillCustomerId = null, opts = {}) {
        const startDate = id ? null : InvoicesPage._startDate;
        InvoicesPage._startDate = null;
        const [customers, items, settings, messages] = await Promise.all([
            API.get('/customers?active_only=true&tree=1'),
            API.get('/items?active_only=true'),
            API.get('/settings'),
            // the saved messages (#392); the form works without the list
            API.get('/invoice-messages').catch(() => []),
            PaymentTerms.load(),
            // the kinds of cost a line can print with (#1206)
            typeof CostCategories === 'undefined' ? null : CostCategories.load(),
        ]);
        InvoicesPage._messages = messages;
        const defaultMessage = messages.find(m => m.is_default);

        let inv = {
            customer_id: prefillCustomerId || '',
            date: startDate || todayISO(),
            terms: settings.default_terms || 'Net 30',
            po_number: '',
            contact_id: null,
            tax_rate: (parseFloat(settings.default_tax_rate || '0') || 0) / 100,
            // a new invoice starts with the default message; with none, the
            // Default Invoice Notes setting as before
            notes: defaultMessage ? defaultMessage.body : (settings.invoice_notes || ''),
            lines: [],
        };
        // opened from a job (Bill job costs, #1206): the job is chosen
        if (!id && opts && opts.jobId) inv.job_id = opts.jobId;
        if (id) inv = await API.get(`/invoices/${id}`);
        // the version the form was opened with: a save after someone else changed it is refused (#1949)
        InvoicesPage._openedVersion = (inv && inv.version) || null;
        if (id) await ItemQuickAdd.hold(items, inv.lines);  // an item made inactive since stays on its line
        // Bill job costs (#1206): what the Job costs to bill panel starts with
        InvoicesPage._jobCosts = [];
        InvoicesPage._jobCostSettings = {
            item: settings.job_cost_item_id || '',
            markupItem: settings.job_cost_markup_item_id || '',
            markup: settings.job_cost_markup_pct || '',
            home: (settings.home_currency || 'USD').toUpperCase(),
        };
        // the invoice being edited, whose own terms answer by its own rule
        InvoicesPage._formInvoiceId = id || null;
        // A tax amount with no rate behind it (QuickBooks Online's, when its
        // tax lines don't make one rate) stays as it is when the invoice is
        // saved, as the server keeps it, until a rate is entered.
        InvoicesPage._keptTax = id && !(parseFloat(inv.tax_rate) > 0) && parseFloat(inv.tax_amount) > 0
            ? parseFloat(inv.tax_amount) : null;
        // what the invoice owed before this edit, for the credit-limit check
        InvoicesPage._editing = id ? { total: parseFloat(inv.total) || 0, paid: parseFloat(inv.amount_paid) || 0, draft: inv.status === 'draft' } : null;
        const classGroup = await classFormGroupHtml(inv.class_id);
        const jobGroup = await jobFormGroupHtml(inv.job_id, 'inv-customer-select');
        if (InvoicesPage.lineClasses()) await Nonprofit.loadFunds();
        // construction: a line's cost code and type (#1055)
        if (InvoicesPage.costCells()) await SalesCost.load();
        // Nonprofit: a pledge prints as one; program fees and rentals stay invoices
        const pledgeGroup = Terms.isNonprofit() ? `<div class="form-group"><label>Document</label><label style="font-weight:normal;"><input type="checkbox" name="is_pledge" ${InvoicesPage.pledgeStarts(id, inv, opts) ? 'checked' : ''} onchange="InvoicesPage.pledgeToggled(this.checked, ${id})"> This is a pledge (prints as PLEDGE)</label></div>` : '';
        // No online payment (#1295): no pay link, no Pay Online in its emails
        const onlineGroup = noOnlinePaymentGroupHtml(inv.no_online_payment, 'Paid some other way: no pay link is made for it and its emails carry none. Payments are entered under Receive Payments.');
        if (inv.lines.length === 0) inv.lines = [{ item_id: '', description: '', quantity: 1, rate: 0 }];

        InvoicesPage.lineCount = inv.lines.length;
        InvoicesPage._items = items;
        InvoicesPage._customers = customers;

        const custOpts = customers.map(c => `<option value="${c.id}" ${inv.customer_id==c.id?'selected':''}>${escapeHtml(customerLabel(c))}</option>`).join('');

        PendingFiles.reset();  // files attached before the first save (#881)
        // Nonprofit: the title and Save button name what the pledge box makes
        const pledgeOn = Terms.isNonprofit() ? InvoicesPage.pledgeStarts(id, inv, opts) : false;
        openModal(InvoicesPage.formTitle(id, pledgeOn), `
            <form id="invoice-form" aria-labelledby="modal-title" data-skip-to="#inv-lines" data-skip-text="Skip to the line items" onsubmit="InvoicesPage.save(event, ${id})">
                ${InvoicesPage.logoOptionHtml(settings)}
                <div class="form-grid">
                    <div class="form-group"><label>${T('Customer')} *</label>
                        <select name="customer_id" id="inv-customer-select" required onchange="InvoicesPage.customerSelected(this.value)"><option value="">Select...</option><option value="__new__">+ ${T('New Customer')}</option>${custOpts}</select>
                        <div id="inv-new-customer-form" style="display:none; margin-top:8px; padding:8px; border:1px solid var(--gray-300); border-radius:4px; background:var(--primary-light);">
                            <div style="font-weight:700; font-size:11px; margin-bottom:6px;">Quick Add ${T('Customer')}</div>
                            <input id="inv-new-cust-name" placeholder="Name *" aria-label="${T('Customer')} name" aria-required="true" style="width:100%; margin-bottom:4px;">
                            <input id="inv-new-cust-email" placeholder="Email" style="width:100%; margin-bottom:4px;">
                            <input id="inv-new-cust-phone" placeholder="Phone" style="width:100%; margin-bottom:4px;">
                            <div style="display:flex; gap:6px;">
                                <button type="button" class="btn btn-sm btn-primary" onclick="InvoicesPage.saveNewCustomer()">Save</button>
                                <button type="button" class="btn btn-sm btn-secondary" onclick="InvoicesPage.cancelNewCustomer()">Cancel</button>
                            </div>
                        </div></div>
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${inv.date}"
                            onchange="InvoicesPage._recomputeDueDate()"></div>
                    <div class="form-group"><label>Terms</label>
                        <select name="terms" id="invoice-terms"
                            onchange="InvoicesPage._recomputeDueDate()">
                            ${PaymentTerms.optionsHtml(inv.terms, null, !id || inv.payment_term_id != null)}
                        </select>
                        <div class="hint" id="invoice-terms-hint">${PaymentTerms.hintHtml({ note: inv.terms_note, discount_line: inv.discount_line })}</div></div>
                    ${PaymentTerms.dueHtml('invoice-due-date', inv.due_date, 'InvoicesPage._recomputeDueDate()')}
                    <div class="form-group"><label>${Terms.isNonprofit() ? 'PO / Award #' : 'PO #'}</label>
                        <input name="po_number" value="${escapeHtml(inv.po_number || '')}"></div>
                    <div class="form-group"><label for="inv-contact-select">Attn:</label>
                        <select name="contact_id" id="inv-contact-select">${InvoicesPage.contactOptions(inv.customer_id, inv.contact_id, inv.contact_name)}</select></div>
                    ${classGroup}${jobGroup}${TaxExempt.switchHtml(!!inv.tax_exempt, 'InvoicesPage.recalc()')}${pledgeGroup}${onlineGroup}
                    ${currencyFormGroupsHtml(inv.currency, inv.exchange_rate)}
                    <div class="form-group"><label>Sales Tax Rate (%)</label>
                        <input name="tax_rate" type="number" step="0.0001" value="${+((inv.tax_rate || 0) * 100).toFixed(4)}"
                            oninput="InvoicesPage.recalc()">
                        ${InvoicesPage._keptTax != null ? `<div class="hint" id="inv-kept-tax">Tax stays at ${formatCurrency(InvoicesPage._keptTax)}, the amount it came in with. Enter a rate to work it out instead, or untick Tax on the lines for none.</div>` : ''}</div>
                </div>
                <h3 style="margin:16px 0 8px; font-size:14px; color:var(--gray-600);">Line Items</h3>
                <table class="line-items-table">
                    <thead><tr>
                        <th scope="col">Item</th><th scope="col">Description</th>${InvoicesPage.lineClasses() ? Nonprofit.classHeadHtml() : ''}${InvoicesPage.costCells() ? SalesCost.headHtml() : ''}<th scope="col" class="col-qty">Qty</th>
                        <th scope="col" class="col-rate">Rate</th><th scope="col" title="Sales tax applies to this line">Tax</th><th scope="col" class="col-amount">Amount</th><th scope="col" class="col-actions"></th>
                    </tr></thead>
                    <tbody id="inv-lines">
                        ${inv.lines.map((l, i) => InvoicesPage.lineRowHtml(i, l, items)).join('')}
                    </tbody>
                </table>
                <button type="button" class="btn btn-sm btn-secondary" style="margin-top:8px;" onclick="InvoicesPage.addLine()">+ Add Line</button>
                <button type="button" class="btn btn-sm btn-secondary" id="inv-add-job-costs" style="margin-top:8px;" data-write hidden aria-expanded="false" aria-controls="inv-job-costs" onclick="InvoicesPage.openJobCosts()">${Terms.text('Add job costs')}</button>
                <div id="inv-job-costs" role="group" aria-labelledby="inv-job-costs-h" hidden style="margin-top:10px; padding:10px; border:1px solid var(--gray-300); border-radius:4px;"></div>
                <div class="invoice-totals" id="inv-totals">
                    <div class="total-row"><span class="label">Subtotal</span><span class="value" id="inv-subtotal">$0.00</span></div>
                    <div class="total-row"><span class="label">Tax</span><span class="value" id="inv-tax">$0.00</span></div>
                    <div class="total-row grand-total"><span class="label">Total</span><span class="value" id="inv-total">$0.00</span></div>
                </div>
                ${messages.length ? `<div class="form-group" style="margin-top:12px;"><label>Message</label>
                    <select name="message_id" id="inv-message-select" onchange="InvoicesPage.messageChosen(this.value)">
                        <option value="">(none)</option>
                        ${messages.map(m => `<option value="${m.id}" ${(inv.notes || '').trim() === m.body.trim() ? 'selected' : ''}>${escapeHtml(m.name)}</option>`).join('')}
                    </select></div>` : ''}
                <div class="form-group" style="margin-top:12px;"><label>Notes</label>
                    <textarea name="notes">${escapeHtml(inv.notes || '')}</textarea></div>
                ${id ? '' : PendingFiles.stripHtml()}
                ${id ? '' : `<div class="hint" id="inv-create-note">Creating this <span data-doc-noun>${InvoicesPage.noun(pledgeOn)}</span> posts it to the books now. Items tracked in inventory come out of stock when it is created. Save As Draft keeps it out of the books until you post it.</div>`}
                ${id && inv.status === 'draft' ? `<div class="hint" id="inv-draft-edit-note">This is a draft. Saving keeps it out of the books; post it from its own window.</div>` : ''}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary" data-invoice-logo-action${id ? '' : ' aria-describedby="inv-create-note"'}>Save ${InvoicesPage.saveNoun(pledgeOn)}</button>
                    ${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html(InvoicesPage.noun(pledgeOn))}
                    ${id ? '' : '<button type="submit" class="btn btn-secondary" data-write data-save-draft title="Save it without posting: nothing in the books changes until you post it">Save As Draft</button>'}
                </div>
            </form>`, { onClose: () => PendingFiles.discard() });
        if (!id && inv.customer_id) InvoicesPage.customerSelected(inv.customer_id);
        // the Tax exempt switch follows a change of job (#864)
        TaxExempt.watchJob($('#invoice-form'), () => InvoicesPage.recalc());
        // opened from a job's page: the switch starts at that job's
        if (!id && inv.job_id && Terms.isNonprofit()) TaxExempt.followJob($('#invoice-form'), () => InvoicesPage.recalc());
        // the totals carry the document's currency; follow a change of it
        $('#invoice-form [name="currency"]')?.addEventListener('change', () => InvoicesPage.recalc());
        // the job costs waiting follow the customer, the job and the currency (#1206)
        for (const name of ['customer_id', 'job_id', 'currency']) {
            $(`#invoice-form [name="${name}"]`)?.addEventListener('change', () => InvoicesPage.refreshJobCosts());
        }
        typeof LineOrder !== 'undefined' && LineOrder.attach('#inv-lines', { add: () => InvoicesPage.addLine(), changed: () => InvoicesPage.recalc() });
        InvoicesPage.recalc();
        // Populate due_date for fresh invoices that don't already have one;
        // one the form opens with that its terms don't give was set by hand
        // and stays (#1496).
        InvoicesPage._recomputeDueDate(true);
        // A pay application's invoice is changed on the application, not here:
        // only the notes and No online payment are editable (the server
        // refuses the rest, #576, #1295).
        InvoicesPage._payAppInvoice = !!inv.pay_application_id;
        if (!InvoicesPage._payAppInvoice) {
            const waiting = InvoicesPage.refreshJobCosts().catch(() => {});
            if (opts && opts.openJobCosts) waiting.then(() => InvoicesPage.openJobCosts());
        }
        if (InvoicesPage._payAppInvoice) {
            $$('#invoice-form input, #invoice-form select, #invoice-form textarea, #invoice-form button[type="button"]').forEach(el => {
                if (el.name !== 'notes' && el.name !== 'no_online_payment' && !/Cancel/.test(el.textContent || '')) el.disabled = true;
            });
            $('#invoice-form .form-actions').insertAdjacentHTML('beforebegin',
                '<div class="form-hint">This invoice comes from a payment application. Change the application to change the amounts; only the notes and No online payment can be edited here.</div>');
        }
    },

    // The contacts the invoice's customer has, for its Attn picker (#1231).
    contactOptions(customerId, selectedId = '', savedName = '') {
        if (typeof ContactsPanel === 'undefined') return '<option value="">None</option>';
        return ContactsPanel.contactOptions(InvoicesPage._customers, customerId, selectedId, savedName);
    },

    customerSelected(customerId) {
        setTimeout(() => InvoicesPage.recalc(), 0);
        if (customerId === '__new__') {
            const form = $('#inv-new-customer-form');
            if (form) form.style.display = 'block';
            return;
        }
        const ncf = $('#inv-new-customer-form');
        if (ncf) ncf.style.display = 'none';
        const contactSel = $('#inv-contact-select');
        if (contactSel) contactSel.innerHTML = InvoicesPage.contactOptions(customerId, '');
        const customer = InvoicesPage._customers.find(c => c.id == customerId);
        const termsField = $('#invoice-terms');
        if (customer && termsField && customer.terms) {
            PaymentTerms.choose(termsField, customer.terms);
            // Setting .value programmatically does NOT fire 'change', so the
            // due-date wouldn't recompute on its own — leaving the form with
            // (e.g.) Net 60 terms but a Net 30 due date. Recompute explicitly.
            InvoicesPage._recomputeDueDate();
        }
    },

    async saveNewCustomer() {
        const name = $('#inv-new-cust-name').value.trim();
        if (!name) { toast(`${T('Customer')} name is required`, 'error'); return; }
        try {
            const cust = await API.post('/customers', {
                name, email: $('#inv-new-cust-email').value.trim() || null,
                phone: $('#inv-new-cust-phone').value.trim() || null,
            });
            InvoicesPage._customers.push(cust);
            const sel = $('#inv-customer-select');
            const opt = document.createElement('option');
            opt.value = cust.id; opt.textContent = cust.name; opt.selected = true;
            sel.appendChild(opt);
            const contactSel = $('#inv-contact-select');
            if (contactSel) contactSel.innerHTML = InvoicesPage.contactOptions(cust.id, '');
            $('#inv-new-customer-form').style.display = 'none';
            InvoicesPage.refreshJobCosts();
            toast(`${T('Customer')} "${cust.name}" created`);
        } catch (err) { toast(err.message, 'error'); }
    },

    cancelNewCustomer() {
        $('#inv-new-customer-form').style.display = 'none';
        $('#inv-customer-select').value = '';
    },

    // The line Class cell is the shared helper in utils.js (#243); the form
    // still renders where that helper is not loaded (the node probes build a
    // bare page from invoices.js alone), as it did before the cell existed.
    lineClasses() { return typeof Nonprofit !== 'undefined' && !!Nonprofit.classCellHtml; },
    // The line's cost code and type cells (#1055), the shared helper in
    // utils.js; a bare page without it keeps them on the row's attributes.
    costCells() { return typeof SalesCost !== 'undefined'; },
    // A line's class for the payload: the cell's choice where one is drawn,
    // else the class the line already carries (data-class-id), so an edit
    // where no cell is drawn keeps a stored class.
    lineClassFromRow(row) {
        if (row.querySelector('.line-class-fund')) return Nonprofit.fundFromRow(row, 'line-class');
        return row.dataset.classId ? parseInt(row.dataset.classId) : null;
    },

    // The line's cost code and type for the payload (#1055): the cells'
    // choice while a job is chosen, else what the line already carries.
    lineCostFromRow(row, form) {
        if (InvoicesPage.costCells()) return SalesCost.fromRow(row, form);
        return {
            cost_code_id: row.dataset.costCodeId ? parseInt(row.dataset.costCodeId) : null,
            cost_type: row.dataset.costType || null,
        };
    },

    // A line with a negative price is a discount a QuickBooks Online invoice
    // came in with (a discount item, or a negative line of its own): its
    // price box takes a negative number, so the invoice saves as it is.
    lineRowHtml(idx, line, items) {
        // The form has no line job cell, but a line may carry one (job
        // costing, the API). Keep it on the row so an edit sends it back
        // instead of stripping it from the line and its posting. The class
        // has a cell of its own (#243), and in construction mode the cost
        // code and type do (#1055); the data attributes still hold them
        // where no cell is drawn.
        const dim = (v) => (v == null ? '' : escapeHtml(String(v)));
        const costAttrs = InvoicesPage.costCells() ? SalesCost.dataAttrs(line) : `data-cost-code-id="${dim(line.cost_code_id)}" data-cost-type="${dim(line.cost_type)}"`;
        // Bill job costs (#1206): the costs the line bills ride on the row, so
        // a save sends them back and removing the row lets them go
        const billed = (line.billed_costs || []).length ? line.billed_costs : null;
        const billedAttr = billed ? ` data-billed-costs="${escapeHtml(JSON.stringify(billed))}"` : '';
        const billedBadge = billed ? ` <span class="badge line-job-cost" style="font-size:9px" title="${escapeHtml(Terms.text('This line bills a job cost. Remove the line to bill the cost later.'))}">${escapeHtml(Terms.text('job cost'))}</span>` : '';
        // the cost category the line prints under, and whether it is that
        // category's markup
        const categoryAttrs = line.cost_category_id
            ? ` data-cost-category-id="${dim(line.cost_category_id)}"${line.is_category_markup ? ' data-category-markup="1"' : ''}` : '';
        const categoryBadge = line.cost_category_id
            ? InvoicesPage.categoryBadge(line.cost_category_name || InvoicesPage.categoryName(line.cost_category_id)) : '';
        return `<tr data-line="${idx}" data-job-id="${dim(line.job_id)}" data-class-id="${dim(line.class_id)}" ${costAttrs}${billedAttr}${categoryAttrs}>
            <td><select class="line-item" onchange="InvoicesPage.itemSelected(${idx})">
                ${ItemQuickAdd.options(items, line.item_id)}</select></td>
            <td><input class="line-desc" value="${escapeHtml(line.description || '')}">${billedBadge}${categoryBadge}</td>
            ${InvoicesPage.lineClasses() ? Nonprofit.classCellHtml('line-class', line.class_id) : ''}
            ${InvoicesPage.costCells() ? SalesCost.cellHtml(line) : ''}
            <td><input class="line-qty" type="number" step="0.0001" value="${line.quantity || 1}" oninput="InvoicesPage.recalc()">${SalesLines.onHandHtml(line.item_id, items)}</td>
            <td><input class="line-rate money" type="number" step="0.0001" ${Number(line.rate) < 0 || items.some(i => i.is_discount && i.id == line.item_id) ? '' : 'min="0" '}value="${Number(line.rate) || 0}" oninput="InvoicesPage.recalc()"></td>
            <td style="text-align:center"><input type="checkbox" class="line-taxable" title="Sales tax applies to this line" ${TaxDefault.checked(line)} onchange="InvoicesPage.recalc()"></td>
            <td class="col-amount line-amount">${formatCurrency((line.quantity||1) * (line.rate||0))}</td>
            <td><button type="button" class="btn btn-sm btn-danger" aria-label="Remove line" onclick="InvoicesPage.removeLine(${idx})">X</button></td>
        </tr>`;
    },

    addLine() {
        const tbody = $('#inv-lines');
        const idx = InvoicesPage.lineCount++;
        tbody.insertAdjacentHTML('beforeend', InvoicesPage.lineRowHtml(idx, {}, InvoicesPage._items));
        InvoicesPage.recalc();
    },

    removeLine(idx) {
        const row = $(`[data-line="${idx}"]`);
        // the shared Remove line: names follow, and the keyboard stays on the form
        if (!row || !LineOrder.removeLine(row, () => InvoicesPage.recalc())) InvoicesPage.recalc();
        // a job cost the line billed is waiting again (#1206)
        InvoicesPage.showJobCostCount();
    },

    // ── Cost categories (#1206) ─────────────────────────────────────────
    // A line in a category prints under its heading. The row carries it, and
    // a badge says so; a company with no category in use sees neither.
    categoryBadge(name) {
        return name ? ` <span class="badge line-cost-category" style="font-size:9px" title="Cost category">${escapeHtml(name)}</span>` : '';
    },

    categoryName(id) {
        return (typeof CostCategories !== 'undefined' && CostCategories.find(id) || {}).name || '';
    },

    // A typed line follows its item's category. A line that bills a job cost
    // or a category's markup stays where it was put.
    followItemCategory(row) {
        if (typeof CostCategories === 'undefined' || !CostCategories.on()) return;
        if (InvoicesPage.rowBilledCosts(row).length || row.dataset.categoryMarkup) return;
        const itemId = ItemQuickAdd.itemId(row.querySelector('.line-item'));
        const item = (InvoicesPage._items || []).find(i => String(i.id) === String(itemId)) || {};
        const category = item.cost_category_id && CostCategories.find(item.cost_category_id);
        row.querySelector('.line-cost-category')?.remove();
        delete row.dataset.costCategoryId;
        if (!category) return;
        row.dataset.costCategoryId = category.id;
        row.querySelector('.line-desc')?.insertAdjacentHTML('afterend', InvoicesPage.categoryBadge(category.name));
    },

    // What a save says of the row's category: nothing where the company has
    // none, so the line is sent as it always was.
    rowCategory(row) {
        const id = row.dataset.costCategoryId;
        if (!id && (typeof CostCategories === 'undefined' || !CostCategories.on())) return {};
        return { cost_category_id: id ? parseInt(id) : null, is_category_markup: !!row.dataset.categoryMarkup };
    },

    // ── Bill job costs (#1206) ──────────────────────────────────────────
    // The costs marked billable on the customer's jobs, picked onto the
    // invoice as lines. "Add job costs (N)" shows while any wait; it opens
    // the Job costs to bill panel inside the form.

    // The costs a row of the form bills: [{bill_line_id, transaction_line_id, amount, markup_pct}]
    rowBilledCosts(row) {
        try { return JSON.parse((row.dataset && row.dataset.billedCosts) || '[]'); } catch (e) { return []; }
    },

    jobCostKey(c) {
        return c.bill_line_id != null ? `b${c.bill_line_id}` : `e${c.transaction_line_id}`;
    },

    // The cost's document as the lists name it: "Bill SC-77", "Card charge 1042"
    jobCostDoc(c) {
        const word = { bill: 'Bill', cc_charge: 'Card charge' }[c.source] || 'Expense';
        return `${word} ${c.number || ''}`.trim();
    },

    // What each waiting cost still has to bill once the form's own rows are
    // counted; only those with something left.
    jobCostsLeft() {
        const onForm = {};
        $$('#inv-lines tr').forEach(row => {
            for (const c of InvoicesPage.rowBilledCosts(row)) {
                const key = InvoicesPage.jobCostKey(c);
                onForm[key] = (onForm[key] || 0) + (parseFloat(c.amount) || 0);
            }
        });
        return (InvoicesPage._jobCosts || [])
            .map(c => ({ ...c, left: SalesLines.cents((parseFloat(c.unbilled) || 0) - (onForm[InvoicesPage.jobCostKey(c)] || 0)) }))
            .filter(c => c.left > 0);
    },

    // Ask the server what waits for this customer (and the header's job, if
    // one is chosen). What the invoice being edited already bills counts as
    // waiting: its rows on the form are taken off again in jobCostsLeft.
    async refreshJobCosts() {
        const form = $('#invoice-form');
        // no button, no asking (a page that draws the form without it)
        if (!form || !$('#inv-add-job-costs')) return;
        const seq = InvoicesPage._jobCostSeq = (InvoicesPage._jobCostSeq || 0) + 1;
        let costs = [];
        // a count that cannot be read leaves the button off, never the form
        try {
            const customerId = parseInt(form.customer_id.value);
            const currency = (form.currency ? form.currency.value : '').toUpperCase();
            const home = (InvoicesPage._jobCostSettings || {}).home || 'USD';
            if (customerId && (!currency || currency === home)) {
                let url = `/reports/unbilled-job-costs?customer_id=${customerId}`;
                const jobId = jobIdFromForm(form);
                if (jobId) url += `&job_id=${jobId}`;
                if (InvoicesPage._formInvoiceId) url += `&invoice_id=${InvoicesPage._formInvoiceId}`;
                const data = await API.get(url);
                costs = ((data && data.jobs) || []).flatMap(j => j.costs || []);
            }
        } catch (e) { costs = []; }
        if (seq !== InvoicesPage._jobCostSeq) return; // a later choice answered first
        InvoicesPage._jobCosts = costs;
        InvoicesPage.closeJobCosts(false);
        InvoicesPage.showJobCostCount();
    },

    showJobCostCount() {
        const btn = $('#inv-add-job-costs');
        if (!btn) return;
        const n = InvoicesPage.jobCostsLeft().length;
        btn.textContent = Terms.text(`Add job costs (${n})`);
        btn.hidden = n === 0;
        if (n === 0) InvoicesPage.closeJobCosts(false);
    },

    openJobCosts() {
        const panel = $('#inv-job-costs');
        const btn = $('#inv-add-job-costs');
        const costs = InvoicesPage.jobCostsLeft();
        if (!panel || !costs.length) return;
        const cfg = InvoicesPage._jobCostSettings || {};
        // never a stock item: a cost line at quantity 1 would sell one from stock
        const items = (InvoicesPage._items || []).filter(i => !i.is_discount && !i.track_inventory);
        const itemOpts = (picked) => '<option value="">Select...</option>'
            + items.map(i => `<option value="${i.id}" ${String(i.id) === String(picked || '') ? 'selected' : ''}>${escapeHtml(ItemQuickAdd.label(i))}</option>`).join('');
        const grouped = typeof CostCategories !== 'undefined' && CostCategories.on();
        const costRow = (c) => {
            const key = InvoicesPage.jobCostKey(c);
            const label = escapeHtml(c.label);
            const doc = InvoicesPage.jobCostDoc(c);
            return `<tr data-cost="${key}">
                        <td style="text-align:center"><input type="checkbox" class="jc-pick" aria-label="Bill ${label}" checked></td>
                        <td>${escapeHtml(c.date)}</td>
                        <td>${escapeHtml(c.vendor_name || '')}</td>
                        <td>${escapeHtml(doc)}</td>
                        <td>${escapeHtml(c.account_name || '')}</td>
                        <td>${escapeHtml(c.description || '')}</td>${grouped ? `
                        <td><select class="jc-category" data-no-search style="min-width:130px" aria-label="Category for ${label}" onchange="InvoicesPage.jobCostCategory(this)">${CostCategories.optionsHtml(c.category)}</select></td>` : ''}
                        <td class="amount">${formatCurrency(c.amount)}</td>
                        <td class="amount">${formatCurrency(SalesLines.cents(c.amount - c.left))}</td>
                        <td><input class="jc-now money" type="number" step="any" value="${c.left.toFixed(2)}" aria-label="Bill now for ${label}" style="width:100px"></td>
                    </tr>`;
        };
        const columns = grouped ? 10 : 9;
        const byJob = (list) => [...new Set(list.map(c => c.job_id))].map(jobId => {
            const mine = list.filter(c => c.job_id === jobId);
            return `<tr class="jc-job"><th scope="colgroup" colspan="${columns}" style="text-align:left; background:var(--gray-50);">${escapeHtml(mine[0].job_name)}</th></tr>`
                + mine.map(costRow).join('');
        }).join('');
        // With categories in use, the costs of each stand together under its
        // name, with a markup of their own; those in none come first.
        let body;
        if (grouped) {
            for (const c of costs) c.category = CostCategories.find(c.cost_category_id) ? c.cost_category_id : '';
            body = [{ id: '', name: 'No category', markup_pct: cfg.markup || '0', markup_own_line: false }, ...CostCategories._list].map(g => {
                const mine = costs.filter(c => String(c.category) === String(g.id));
                const name = escapeHtml(g.name);
                return `<tbody data-category="${g.id}"${mine.length ? '' : ' hidden'}>
                    <tr class="jc-category-head"><th scope="colgroup" colspan="${columns}" style="text-align:left;">
                        <div style="display:flex; flex-wrap:wrap; align-items:center; gap:4px 16px;"><span>${name}</span>
                            <label style="font-weight:normal;">Markup % <input class="jc-group-markup" type="number" step="0.0001" min="0" max="999.9999" value="${Number(g.markup_pct) || 0}" aria-label="Markup % for ${name}" oninput="InvoicesPage.jobCostOwnLine()" style="width:90px"></label>
                            <label style="font-weight:normal;"><input type="checkbox" class="jc-group-own-line" style="width:auto; vertical-align:middle;" aria-label="Markup on its own line for ${name}" onchange="InvoicesPage.jobCostOwnLine()" ${g.markup_own_line ? 'checked' : ''}> Markup on its own line</label></div></th></tr>
                    ${byJob(mine)}</tbody>`;
            }).join('');
        } else {
            body = `<tbody id="jc-costs">${byJob(costs)}</tbody>`;
        }
        const markupFields = grouped ? '' : `
                <div class="form-group"><label for="jc-markup">Markup %</label>
                    <input id="jc-markup" type="number" step="0.0001" min="0" max="999.9999" value="${escapeHtml(cfg.markup || '0')}"></div>`;
        const ownLineField = grouped ? '' : `
                <div class="form-group"><label style="font-weight:normal;"><input type="checkbox" id="jc-own-line" aria-describedby="jc-own-line-help" onchange="InvoicesPage.jobCostOwnLine()"> Markup on its own line</label>
                    <div class="hint" id="jc-own-line-help">${escapeHtml(Terms.text("Off, the markup is in each line's rate. On, the costs go on at cost and one markup line is added per job; that line is yours to change if a cost is taken off later."))}</div></div>`;
        panel.innerHTML = `
            <h3 id="inv-job-costs-h" tabindex="-1" style="margin:0 0 8px; font-size:14px;">${escapeHtml(T('Job'))} costs to bill</h3>
            <div class="form-grid">${markupFields}
                <div class="form-group"><label for="jc-item">Bill on item</label>
                    <select id="jc-item" aria-describedby="jc-item-help">${itemOpts(cfg.item)}</select>
                    <div class="hint" id="jc-item-help">A cost whose bill line has an item of its own is billed on that item.</div></div>${ownLineField}
                <div class="form-group" id="jc-markup-item-group" hidden><label for="jc-markup-item">Item for markup</label>
                    <select id="jc-markup-item">${itemOpts(cfg.markupItem)}</select></div>
            </div>
            ${grouped ? '<div style="overflow-x:auto;">' : ''}<table class="line-items-table"${grouped ? ' id="jc-costs"' : ''}>
                <thead><tr>
                    <th scope="col">Bill</th><th scope="col">Date</th><th scope="col">Vendor</th><th scope="col">Document</th><th scope="col">Account</th><th scope="col">Memo</th>${grouped ? '<th scope="col">Category</th>' : ''}
                    <th scope="col" class="col-amount">Cost</th><th scope="col" class="col-amount">Billed</th><th scope="col" class="col-amount">Bill now</th>
                </tr></thead>
                ${body}
            </table>${grouped ? '</div>' : ''}
            <p id="jc-problem" role="alert" style="color:var(--text-danger); margin:6px 0 0 0;"></p>
            <div style="display:flex; gap:6px; margin-top:8px;">
                <button type="button" class="btn btn-sm btn-primary" id="jc-add" onclick="InvoicesPage.addJobCosts()">Add selected costs</button>
                <button type="button" class="btn btn-sm btn-secondary" onclick="InvoicesPage.closeJobCosts(true)">Cancel</button>
            </div>`;
        InvoicesPage.jobCostOwnLine();
        panel.hidden = false;
        if (btn) btn.setAttribute('aria-expanded', 'true');
        $('#inv-job-costs-h').focus();
    },

    // The item the markup goes on is asked for while some markup has a line
    // of its own and no category says where it posts.
    jobCostOwnLine() {
        const group = $('#jc-markup-item-group');
        if (!group) return;
        const one = $('#jc-own-line');
        group.hidden = one ? !one.checked
            : ![...$$('#jc-costs tbody[data-category]')].some(b => !b.hidden
                && b.querySelector('.jc-group-own-line').checked
                && Number(b.querySelector('.jc-group-markup').value) > 0
                && InvoicesPage.needsItem(CostCategories.find(b.dataset.category), true));
    },

    // A cost put in another category moves under it, with its tick and its
    // amount, and the keyboard stays on it.
    jobCostCategory(select) {
        const row = select.closest('tr[data-cost]');
        const from = row.closest('tbody');
        const to = [...$$('#jc-costs tbody[data-category]')].find(b => b.dataset.category === select.value);
        if (!to || to === from) return;
        // under its job there, after that job's other costs
        const jobRow = (r) => { while (r && !r.classList.contains('jc-job')) r = r.previousElementSibling; return r; };
        const head = jobRow(row);
        const name = head.textContent;
        let there = [...to.querySelectorAll('tr.jc-job')].find(r => r.textContent === name);
        if (!there) {
            there = head.cloneNode(true);
            to.appendChild(there);
        }
        let last = there;
        while (last.nextElementSibling && last.nextElementSibling.dataset.cost) last = last.nextElementSibling;
        last.after(row);
        if (!head.nextElementSibling || !head.nextElementSibling.dataset.cost) head.remove();
        from.hidden = !from.querySelector('tr[data-cost]');
        to.hidden = false;
        InvoicesPage.jobCostOwnLine();
        select.focus();
    },

    closeJobCosts(refocus) {
        const panel = $('#inv-job-costs');
        const btn = $('#inv-add-job-costs');
        if (!panel || panel.hidden) return;
        panel.hidden = true;
        panel.innerHTML = '';
        if (btn) {
            btn.setAttribute('aria-expanded', 'false');
            if (refocus && !btn.hidden) btn.focus();
        }
    },

    // A sentence in the panel, said to a screen reader, with the keyboard
    // put on the field it is about.
    jobCostProblem(text, field) {
        const p = $('#jc-problem');
        if (p) p.textContent = text;
        if (field) field.focus();
        return false;
    },

    // Whether a line of the category must name an item: its account is where
    // the line posts, unless the category says where.
    needsItem(category, markup = false) {
        if (!category) return true;
        if (markup && category.markup_account_id) return false;
        return markup ? category.posting !== 'income_account' : category.posting === 'item';
    },

    // The invoice lines of the picked costs, group by group: a line for each
    // cost, then a line for each job's markup where the group has it apart.
    // Null when one that must have an item has none.
    jobCostLines(picked, groups, item, markupItem) {
        const byId = Object.fromEntries((InvoicesPage._items || []).map(i => [String(i.id), i]));
        // The Tax box follows the line's item, as it does when the item is
        // picked by hand (SalesLines.fillFromItem); an exempt customer's is
        // held off by TaxExempt.enforce in recalc.
        const taxable = (id) => !byId[String(id)] || byId[String(id)].is_taxable !== false;
        const lines = [];
        for (const group of groups) {
            const { markup, ownLine, category } = group;
            const mine = picked.filter(p => p.group === group);
            const inCategory = category ? { cost_category_id: category.id } : {};
            const costLines = mine.map(({ cost, now }) => {
                const doc = InvoicesPage.jobCostDoc(cost);
                const what = [cost.vendor_name, doc].filter(Boolean).join(', ');
                // the bill line's own item when it is still on the list
                const own = cost.item_id && byId[String(cost.item_id)] && !byId[String(cost.item_id)].track_inventory;
                const itemId = own ? cost.item_id : (item ? parseInt(item) : '');
                return {
                    item_id: itemId,
                    is_taxable: itemId || !category ? taxable(itemId) : TaxDefault.on(),
                    description: cost.description ? `${what}: ${cost.description}` : what,
                    quantity: 1,
                    rate: ownLine ? now : SalesLines.cents(now * (1 + markup / 100)),
                    job_id: cost.job_id,
                    cost_code_id: cost.cost_code_id,
                    cost_type: cost.cost_type,
                    billed_costs: [{
                        bill_line_id: cost.bill_line_id,
                        transaction_line_id: cost.transaction_line_id,
                        amount: now.toFixed(2),
                        markup_pct: markup,
                    }],
                    ...inCategory,
                };
            });
            if (InvoicesPage.needsItem(category) && costLines.some(l => !l.item_id)) return null;
            lines.push(...costLines);
            if (!ownLine) continue;
            // one markup line per job, after that job's costs
            for (const jobId of [...new Set(mine.map(p => p.cost.job_id))]) {
                const atCost = mine.filter(p => p.cost.job_id === jobId).reduce((sum, p) => sum + p.now, 0);
                const pct = `Markup ${+markup.toFixed(4)}%`;
                lines.push({
                    item_id: markupItem ? parseInt(markupItem) : '',
                    // with no item of its own, taxed as the costs it is on
                    is_taxable: markupItem ? taxable(markupItem)
                        : costLines.some(l => l.job_id === jobId && l.is_taxable),
                    description: category ? pct : Terms.text(`${pct} on job costs`),
                    quantity: 1,
                    rate: SalesLines.cents(atCost * markup / 100),
                    job_id: jobId,
                    ...inCategory,
                    ...(category ? { is_category_markup: true } : {}),
                });
            }
        }
        return lines;
    },

    addJobCosts() {
        const costs = InvoicesPage.jobCostsLeft();
        const byKey = Object.fromEntries(costs.map(c => [InvoicesPage.jobCostKey(c), c]));
        // the markup each cost takes: the panel's one, or its category's
        const groups = [];
        for (const box of $('#jc-markup') ? [null] : $$('#jc-costs tbody[data-category]')) {
            if (box && ![...box.querySelectorAll('.jc-pick')].some(p => p.checked)) continue;
            const field = box ? box.querySelector('.jc-group-markup') : $('#jc-markup');
            const markup = field.value.trim() === '' ? 0 : Number(field.value);
            if (!(markup >= 0 && markup <= 999.9999)) {
                return InvoicesPage.jobCostProblem('Markup % is a number from 0 to 999.9999.', field);
            }
            const ownLine = (box ? box.querySelector('.jc-group-own-line') : $('#jc-own-line')).checked && markup > 0;
            const category = box && box.dataset.category ? CostCategories.find(box.dataset.category) : null;
            groups.push({ box, markup, ownLine, category });
        }
        const item = $('#jc-item').value;
        const markupItem = $('#jc-markup-item').value;
        const picked = [];
        for (const row of $$('#jc-costs tr[data-cost]')) {
            if (!row.querySelector('.jc-pick').checked) continue;
            const cost = byKey[row.dataset.cost];
            const group = groups.find(g => !g.box || g.box === row.closest('tbody'));
            const field = row.querySelector('.jc-now');
            const now = SalesLines.cents(Number(field.value));
            if (!(now > 0) || now !== Number(field.value)) {
                return InvoicesPage.jobCostProblem(`Bill now for ${cost.label} is an amount in dollars and cents, more than 0.`, field);
            }
            if (now > cost.left) {
                return InvoicesPage.jobCostProblem(`${cost.label} has ${formatCurrency(cost.left)} left to bill.`, field);
            }
            if (!cost.item_id && !item && InvoicesPage.needsItem(group.category)) {
                return InvoicesPage.jobCostProblem('Pick the item to bill these costs on.', $('#jc-item'));
            }
            picked.push({ cost, now, group });
        }
        if (!picked.length) {
            return InvoicesPage.jobCostProblem('Tick at least one cost to bill.', $('#jc-costs .jc-pick'));
        }
        if (!markupItem && groups.some(g => g.ownLine && InvoicesPage.needsItem(g.category, true))) {
            return InvoicesPage.jobCostProblem('Pick the item the markup line goes on.', $('#jc-markup-item'));
        }
        const lines = InvoicesPage.jobCostLines(picked, groups, item, markupItem);
        if (!lines) {
            return InvoicesPage.jobCostProblem('Pick the item to bill these costs on.', $('#jc-item'));
        }
        const tbody = $('#inv-lines');
        // the empty line a new invoice starts with gives way to the costs
        for (const row of $$('#inv-lines tr')) {
            const empty = !ItemQuickAdd.itemId(row.querySelector('.line-item'))
                && !(row.querySelector('.line-desc')?.value || '').trim()
                && !(parseFloat(row.querySelector('.line-rate')?.value) || 0);
            if (empty) row.remove();
        }
        let first = null;
        for (const line of lines) {
            const idx = InvoicesPage.lineCount++;
            tbody.insertAdjacentHTML('beforeend', InvoicesPage.lineRowHtml(idx, line, InvoicesPage._items));
            first = first || tbody.lastElementChild;
        }
        InvoicesPage.recalc();
        InvoicesPage.closeJobCosts(false);
        InvoicesPage.showJobCostCount();
        // the keyboard goes to the first line added
        first?.querySelector('.line-desc')?.focus();
        return true;
    },

    itemSelected(idx) {
        const row = $(`[data-line="${idx}"]`);
        // "+ Add item" opens the quick add; its save picks the item here (#445)
        if (row && ItemQuickAdd.selected(row.querySelector('.line-item'), InvoicesPage._items, () => InvoicesPage.itemSelected(idx))) return;
        if (row) SalesLines.showOnHand(row, InvoicesPage._items);
        if (row) InvoicesPage.followItemCategory(row);
        if (row && SalesLines.fillFromItem(row, InvoicesPage._items)) InvoicesPage.recalc();
    },

    recalc() {
        TaxExempt.enforce(InvoicesPage._customers, $('#inv-customer-select')?.value, $('#inv-lines'), $('#invoice-form'));
        // the cost code and type show while a job is chosen (#1055)
        if (InvoicesPage.costCells()) SalesCost.sync($('#invoice-form'), $('#inv-lines'));
        const cur = $('#invoice-form [name="currency"]')?.value;
        const rate = $('#invoice-form [name="tax_rate"]')?.value;
        const t = SalesLines.totals($('#inv-lines'), rate, cur);
        const kept = InvoicesPage._keptTax;
        const taxable = $$('#inv-lines tr').some(row => row.querySelector('.line-taxable')?.checked !== false);
        const keeping = kept != null && !(parseFloat(rate) > 0) && taxable;
        if (keeping) {
            t.tax = kept;
            t.total = SalesLines.cents(t.subtotal + kept);
        }
        const hint = document.getElementById('inv-kept-tax');
        if (hint) hint.style.display = keeping ? '' : 'none';
        SalesLines.show(t, ['inv-subtotal', 'inv-tax', 'inv-total'], cur);
        return t;
    },

    // Auto-fill due_date from date + terms when either changes, by the
    // server's one terms parser (#664): the terms list's rule, the discount
    // the terms offer, or a sentence when the terms aren't understood. The
    // save makes the same date when due_date arrives null. A due date the
    // person typed stays theirs until cleared or reset (#1496, the bill
    // form's rule too); `opening` when the form has just been drawn.
    async _recomputeDueDate(opening = false) {
        // Scope to the invoice form — a backced report page or another modal
        // could also have a [name="date"] input, and a bare document-level
        // query would grab whichever appears first in the DOM.
        const form = $('#invoice-form');
        if (!form) return;
        const dateEl = form.querySelector('[name="date"]');
        const termsEl = form.querySelector('[name="terms"]');
        const dueDateEl = form.querySelector('[name="due_date"]');
        if (!dateEl || !termsEl || !dueDateEl || !dateEl.value) return;
        const d = await PaymentTerms.followDue(dueDateEl, dateEl.value, termsEl.value, 'invoice', InvoicesPage._formInvoiceId, opening);
        if (!d) return;
        const hint = $('#invoice-terms-hint');
        if (hint) hint.innerHTML = PaymentTerms.hintHtml(d);
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        // Save & New (#1316): a new invoice only
        const andNew = !id && typeof SaveAndNew !== 'undefined' && SaveAndNew.asked(e);
        // Save As Draft, or an edit of one: nothing posts, so what only the
        // books ask (a $0.00 total, the credit limit) waits for the posting
        const draft = id ? !!(InvoicesPage._editing && InvoicesPage._editing.draft)
            : !!(e.submitter && e.submitter.hasAttribute && e.submitter.hasAttribute('data-save-draft'));
        if (id && InvoicesPage._payAppInvoice) {
            try {
                // Notes and No online payment only: nothing reposts, so no
                // closed-period question here.
                await API.put('/invoices/' + id, {
                    notes: form.notes.value || null,
                    no_online_payment: form.no_online_payment ? form.no_online_payment.checked : false,
                }, { version: InvoicesPage._openedVersion });
                toastPosted(InvoicesPage.savedToast(true, form));
                App.refresh();
            } catch (err) { if (err.alreadySaid) return; toast(err.message, 'error'); }
            return;
        }
        const lines = [];
        $$('#inv-lines tr').forEach((row, i) => {
            lines.push({
                item_id: ItemQuickAdd.itemId(row.querySelector('.line-item')),
                description: row.querySelector('.line-desc')?.value || '',
                quantity: parseFloat(row.querySelector('.line-qty')?.value) || 1,
                is_taxable: row.querySelector('.line-taxable') ? row.querySelector('.line-taxable').checked : null,
                rate: parseFloat(row.querySelector('.line-rate')?.value) || 0,
                // a stored line job of another customer is dropped, so the
                // save clears it (the server refuses one it is asked to keep)
                job_id: JobPicker.ownJob(form, row.dataset.jobId ? parseInt(row.dataset.jobId) : null),
                class_id: InvoicesPage.lineClassFromRow(row),
                ...InvoicesPage.lineCostFromRow(row, form),
                line_order: i,
                // the job costs the line bills (#1206); always sent, so a
                // line without them says it bills none
                billed_costs: InvoicesPage.rowBilledCosts(row),
                ...InvoicesPage.rowCategory(row),
            });
        });

        // the terms text, and the id of the list entry when one is picked, so
        // a list pick whose name matches legacy text ties the document (#665)
        const termSel = PaymentTerms.selection(form.terms);
        const data = {
            customer_id: parseInt(form.customer_id.value),
            date: form.date.value,
            due_date: form.due_date.value || null,
            terms: termSel.terms,
            payment_term_id: termSel.payment_term_id,
            po_number: form.po_number.value || null,
            ...(typeof ContactsPanel === 'undefined' ? {} : ContactsPanel.contactPayload(form)),
            is_pledge: form.is_pledge ? form.is_pledge.checked : false,
            no_online_payment: form.no_online_payment ? form.no_online_payment.checked : false,
            class_id: classIdFromForm(form),
            job_id: jobIdFromForm(form),
            tax_exempt: TaxExempt.value(form),
            ...currencyPayloadFromForm(form),
            tax_rate: (parseFloat(form.tax_rate.value) || 0) / 100,
            notes: form.notes.value || null,
            lines,
        };
        if (draft && !id) data.status = 'draft';

        // no lines, or lines that add up to $0.00: asked first (ZeroTotal)
        // a nonprofit's question names the document by its pledge box
        const zero = draft ? {} : Terms.isNonprofit()
            ? await ZeroTotal.ask(InvoicesPage.docLabel({ is_pledge: InvoicesPage.formPledge(form) }), InvoicesPage.recalc().total, true)
            : await ZeroTotal.ask(T('Invoice'), InvoicesPage.recalc().total);
        if (!zero) return;
        if (!(await TxnWarn.ok(form, { editing: !!id }))) return;
        if (!(await ClassWarn.ok(form, { rows: '#inv-lines tr', cls: 'line-class' }))) return;
        // Past the customer's credit limit? Say so, and let the user decide.
        const total = InvoicesPage.recalc().total;
        const before = InvoicesPage._editing;
        InvoicesPage._overLimitOk = false;
        if (!draft && (!before || total > before.total)) {
            const customer = InvoicesPage._customers.find(c => c.id == data.customer_id);
            const owed = (total - (before ? before.paid : 0)) * (data.exchange_rate || 1);
            if (!(await InvoicesPage.creditLimitOk(customer, owed, id, InvoicesPage.noun(InvoicesPage.formPledge(form))))) return;
        }

        try {
            const saved = await SalesLines.sendAllowingZero(flags => {
                const body = { ...data, ...flags };
                // a new invoice carries the files attached before its first save (#881)
                if (!id) body.pending_attachments = PendingFiles.ids();
                return id ? API.put(`/invoices/${id}`, body, { version: InvoicesPage._openedVersion }) : API.post('/invoices', body);
            }, { ...zero, ...(InvoicesPage._overLimitOk ? { allow_over_credit_limit: true } : {}) });
            if (!saved) return; // $0.00 and the user said no: the form stays open
            if (!id) PendingFiles.saved();
            if (draft) toast(InvoicesPage.savedToast(!!id, form, true));
            else toastPosted(InvoicesPage.savedToast(!!id, form));
            // a stock item sold past what is on hand (#642): posted, and said
            for (const w of (saved && saved.warnings) || []) toast(w, 'warning');
            // the next invoice starts on this one's date (#1316)
            if (andNew) {
                await SaveAndNew.next(() => {
                    InvoicesPage._startDate = data.date || null;
                    return InvoicesPage.showForm();
                });
            }
            else App.refresh();
        } catch (err) { if (err.alreadySaid) return; toast(err.message, 'error'); }
    },

    // The customer's credit limit, as a warning the user can pass: an invoice
    // that takes them past it asks first. A $512.13 invoice went to a
    // customer with a $500 limit without a word (2.17.3 exploratory, S-b).
    // What they owe is their open invoices' balances in home dollars, the
    // invoice being edited left out (its new amount is `owed`). Returns true
    // to go ahead; a failure to look is not a reason to stop.
    // `noun` is the document's word in the question (the invoice form's
    // follows its pledge box); left out, the dictionary's.
    async creditLimitOk(customer, owed, editingId = null, noun = null) {
        // set when the user said "save anyway", so the save carries
        // allow_over_credit_limit and the server (which asks too, #256)
        // doesn't ask twice
        InvoicesPage._overLimitOk = false;
        const limit = parseFloat(customer && customer.credit_limit);
        if (!customer || !(limit > 0)) return true;
        let open = 0;
        try {
            const invoices = await fetchAllPages(`/invoices?customer_id=${encodeURIComponent(customer.id)}&open_only=true`);
            invoices.forEach(i => {
                if (i.status === 'void' || (editingId && String(i.id) === String(editingId))) return;
                open += (parseFloat(i.balance_due) || 0) * (parseFloat(i.exchange_rate) || 1);
            });
        } catch (e) { return true; }
        const after = SalesLines.cents(open + (Number(owed) || 0));
        if (after <= limit) return true;
        InvoicesPage._overLimitOk = await askConfirm(`${customer.name}'s credit limit is ${formatCurrency(limit)}. `
            + `With this ${noun || T('invoice')} they would owe ${formatCurrency(after)}. Save it anyway?`);
        return InvoicesPage._overLimitOk;
    },

    // The purchase orders that fill this invoice (#986): one invoice, many
    // POs, each a plain reference (nothing posts, no total changes). Each
    // opens its PO; × unlinks it; Create PO opens a new order with this
    // invoice set, linked on save; Link a PO… offers the open orders that
    // fill no invoice yet. The controls that change a link carry data-write,
    // so a read-only or accountant sign-in sees the list and nothing more.
    // A void invoice keeps its links and takes no new one. With Purchase
    // Orders turned off (Settings → Company → Features, #1636) the section
    // is not drawn: the links stay on the invoice and show again when the
    // area is turned back on.
    linkedPOsPanelHtml(inv) {
        if (inv.is_sales_receipt || !featureOn('purchase_orders')) return '';
        const id = Number(inv.id);
        const pos = inv.linked_purchase_orders || [];
        const rows = pos.map(p => `<tr>
                <td><a href="#" onclick="PurchaseOrdersPage.view(${Number(p.id)}); return false;">${escapeHtml(p.po_number)}</a></td>
                <td>${escapeHtml(p.vendor_name || '')}</td>
                <td>${PurchaseOrdersPage.statusBadge(p.status)}</td>
                <td class="amount">${formatCurrency(p.total)}</td>
                <td><button type="button" data-write class="btn btn-sm btn-danger" aria-label="Unlink purchase order ${escapeHtml(p.po_number)}" title="Unlink" onclick="InvoicesPage.unlinkPO(${id}, ${Number(p.id)})" style="padding:0 4px; font-size:10px;">×</button></td>
            </tr>`).join('');
        const list = pos.length
            ? `<div class="table-container"><table>
                    <thead><tr><th scope="col">PO</th><th scope="col">Vendor</th><th scope="col">Status</th><th scope="col" class="amount">Total</th><th scope="col"><span class="visually-hidden">Unlink</span></th></tr></thead>
                    <tbody>${rows}</tbody>
                </table></div>`
            : `<div style="margin-bottom:8px; font-size:11px; color:var(--text-muted);">No purchase orders fill this ${InvoicesPage.viewWord(inv)}.</div>`;
        const actions = inv.status === 'void' ? '' : `
                <div style="display:flex; flex-wrap:wrap; align-items:center; gap:4px; margin-top:6px;">
                    <button type="button" data-write class="btn btn-sm btn-secondary" onclick="InvoicesPage.createLinkedPO(${id})">Create PO</button>
                    <button type="button" data-write class="btn btn-sm btn-secondary" onclick="InvoicesPage.linkPOPicker(${id})">Link a PO…</button>
                    <span id="inv-po-picker"></span>
                </div>`;
        return `
            <div id="inv-po-links" style="margin-top:16px; border-top:1px solid var(--gray-200); padding-top:12px;">
                <h3 style="font-size:13px; margin-bottom:8px;">Linked purchase orders</h3>
                ${list}${actions}
            </div>`;
    },

    // The orders Link a PO… offers: open (not closed) and filling no
    // invoice yet, by number.
    linkablePOs(pos) {
        return (pos || [])
            .filter(p => !p.invoice_id && p.status !== 'closed')
            .sort((a, b) => String(a.po_number).localeCompare(String(b.po_number), undefined, { numeric: true }));
    },

    poLabel(p) {
        return `${p.po_number} · ${p.vendor_name || ''} · ${formatCurrency(p.total)}`;
    },

    // The box that finds an order older than the list's page (#1848): by its
    // number or its vendor's name, among the ones that can still be linked.
    async findPOs(q) {
        const rows = await API.get(`/purchase-orders?search=${encodeURIComponent(q)}&limit=${FindOlder.FOUND}`);
        return InvoicesPage.linkablePOs(rows).map(p => ({ value: p.id, label: InvoicesPage.poLabel(p) }));
    },

    async linkPOPicker(invId) {
        const el = $('#inv-po-picker');
        if (!el) return;
        let pos;
        try { pos = await API.get('/purchase-orders'); } catch (err) { toast(err.message, 'error'); return; }
        const open = InvoicesPage.linkablePOs(pos);
        // a full page: there are older orders it does not show (#1848)
        const cut = pos.length >= FindOlder.PAGE;
        if (!open.length && !cut) {
            el.innerHTML = '<span style="font-size:11px; color:var(--text-muted);">No open purchase orders to link.</span>';
            return;
        }
        el.innerHTML = `${FindOlder.boxHtml('inv-po-pick', 'linkPO', cut, 'Find a purchase order by number or vendor')}
            <select id="inv-po-pick" data-write aria-label="Purchase order to link">${open.map(p =>
            `<option value="${Number(p.id)}">${escapeHtml(InvoicesPage.poLabel(p))}</option>`).join('')}</select>
            <button type="button" data-write class="btn btn-sm btn-primary" onclick="InvoicesPage.linkPO(${Number(invId)})">Link</button>`;
    },

    async linkPO(invId, poId = null) {
        const pick = poId || parseInt($('#inv-po-pick')?.value);
        if (!pick) return;
        try {
            await API.post(`/invoices/${invId}/purchase-orders/${pick}`, {});
            toast('Purchase order linked');
            InvoicesPage.view(invId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async unlinkPO(invId, poId) {
        try {
            await API.del(`/invoices/${invId}/purchase-orders/${poId}`);
            toast('Purchase order unlinked');
            InvoicesPage.view(invId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // Create PO: a new purchase order with this invoice set, linked when it
    // is saved; the save comes back to the invoice.
    createLinkedPO(invId) {
        return PurchaseOrdersPage.showForm(null, { invoice_id: Number(invId) });
    },

    // A saved document's Attachments panel: an invoice's, and (#881) a
    // sales receipt's (its invoice), an estimate's, a purchase order's and a
    // vendor credit's, each under its own record type. The view calls
    // loadAttachments(entityType, id) once it is open.
    attachmentsPanelHtml(entityType, entityId) {
        const id = Number(entityId);
        const type = escapeHtml(entityType);
        return `
            <div style="margin-top:16px; border-top:1px solid var(--gray-200); padding-top:12px;">
                <h3 style="font-size:13px; margin-bottom:8px;">Attachments</h3>
                <div id="inv-attachments-list" style="margin-bottom:8px; font-size:11px;">Loading...</div>
                <input type="file" id="inv-attach-file" aria-label="File to attach" style="font-size:11px;">
                <button class="btn btn-sm btn-secondary" onclick="InvoicesPage.uploadAttachment(${id}, '${type}')" style="margin-left:4px;">Upload</button>
            </div>`;
    },

    async loadAttachments(entityType, entityId) {
        const el = $('#inv-attachments-list');
        if (!el) return;
        try {
            const attachments = await API.get(`/attachments/${entityType}/${entityId}`);
            if (attachments.length === 0) {
                el.innerHTML = '<span style="color:var(--text-muted);">No attachments</span>';
            } else {
                el.innerHTML = attachments.map(a =>
                    `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                        ${AttachmentPreview.link(a)}
                        ${a.file_size == null ? '' : `<span style="color:var(--gray-400);">(${formatFileSize(a.file_size)})</span>`}
                        <button data-destructive aria-label="Delete attachment" class="btn btn-sm btn-danger" onclick="InvoicesPage.deleteAttachment(${a.id},'${entityType}',${entityId})" style="padding:0 4px; font-size:10px;">X</button>
                        ${storedFileNote(a)}
                    </div>`
                ).join('');
            }
        } catch (e) { el.innerHTML = ''; }
    },

    async uploadAttachment(entityId, entityType = 'invoice') {
        const fileInput = $('#inv-attach-file');
        if (!fileInput?.files[0]) { toast('Select a file first', 'error'); return; }
        const formData = new FormData();
        formData.append('file', fileInput.files[0]);
        try {
            const resp = await API.fetch(`/api/attachments/${encodeURIComponent(entityType)}/${entityId}`, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
            toast('Attachment uploaded');
            fileInput.value = '';
            InvoicesPage.loadAttachments(entityType, entityId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteAttachment(attachId, entityType, entityId) {
        if (!(await askConfirm('Delete this attachment?', { danger: true }))) return;
        try {
            await API.del(`/attachments/${attachId}`);
            toast('Attachment deleted');
            InvoicesPage.loadAttachments(entityType, entityId);
        } catch (err) { toast(err.message, 'error'); }
    },
};

// Top-level const creates no window property — the topbar's
// data-action dispatch (bootstrap.js callByPath) needs this export.
window.InvoicesPage = InvoicesPage;
