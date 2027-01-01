/**
 * Item list — QB2003 supported a parent/sub-item tree with inherited
 * accounts. We skipped the hierarchy. Life is too short.
 */
const ItemsPage = {
    // "To reorder" (#261): the items at or under their reorder point, which
    // GET /api/items/low-stock has always returned and no page showed. Off
    // by default, and not drawn at all when nothing is short, so a company
    // that doesn't track stock sees nothing new.
    _reorderOnly: false,
    // The search box (#445): name or code, over the list already loaded.
    _query: '',

    // A count below zero (#642): the sale posted before the receiving bill
    // was entered. The list says it in a title; the item's own form, Adjust
    // and History say it in words.
    belowZeroTitle: 'Below zero: more has been sold than received. Enter the receiving bill, or adjust the count.',
    belowZeroHtml(item) {
        if (!item || !item.track_inventory || !(Number(item.quantity_on_hand || 0) < 0)) return '';
        const count = Number(item.quantity_on_hand || 0).toLocaleString();
        return `<div class="qty-below-zero-note" style="font-size:11px; color:var(--text-warning); margin-top:4px;">${count} on hand: more of this item has been sold than received. Enter the receiving bill, or adjust the count.</div>`;
    },

    // Whole quantities (#1885). The company's "Allow fractional
    // quantities" setting off, every item takes whole quantities and the
    // item's own box is not shown; on, the box decides, and a new item's
    // starts as "New items allow fractional quantities" says.
    companyAllowsFractions() {
        const s = (typeof App !== 'undefined' && App && App.settings) || {};
        return s.allow_fractional_quantities !== 'false';
    },
    newItemsAllowFractions() {
        const s = (typeof App !== 'undefined' && App && App.settings) || {};
        return s.new_items_allow_fractional_quantities !== 'false';
    },
    // The company's own fields on an item (#2015): the ones it has named in
    // Settings (item_custom1_name ... item_custom5_name), in order. A field
    // with no name is not in use and shows nowhere.
    customFields() {
        const s = (typeof App !== 'undefined' && App && App.settings) || {};
        return [1, 2, 3, 4, 5]
            .map(n => ({ key: `custom${n}`, name: String(s[`item_custom${n}_name`] || '').trim() }))
            .filter(f => f.name);
    },
    // The group of the form that holds them: a labeled text box for each
    // field in use, and nothing at all when the company uses none.
    customFieldsHtml(item) {
        const fields = ItemsPage.customFields();
        if (!fields.length) return '';
        return `<fieldset id="item-custom-fields" style="margin-top:16px; padding:10px 14px; border:1px solid var(--panel-border); border-radius:4px;">
                    <legend style="font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.5px; color:var(--text-muted); padding:0 6px;">Custom fields</legend>
                    <div class="form-grid">
                        ${fields.map(f => `<div class="form-group"><label for="item-${f.key}">${escapeHtml(f.name)}</label>
                            <input id="item-${f.key}" name="${f.key}" maxlength="200" value="${escapeHtml((item && item[f.key]) || '')}"></div>`).join('')}
                    </div>
                </fieldset>`;
    },
    isWhole(value) {
        const n = Number(value || 0);
        return !Number.isFinite(n) || Math.abs(n - Math.round(n)) < 1e-9;
    },
    // What the form says when the item takes whole quantities and its
    // count on hand is not one: nothing is rounded, an adjustment puts it
    // right.
    fractionOnHandText(onHand) {
        return `The quantity on hand, ${Number(onHand || 0).toLocaleString(undefined, { maximumFractionDigits: 4 })}, is not a whole number. An inventory adjustment can make it one.`;
    },
    // The item form's quantity boxes step by whole numbers for an item
    // that takes whole quantities, and take any figure otherwise; the note
    // about a count that is not whole shows only while it applies.
    syncWholeQuantities(form) {
        if (!form) return;
        const box = form.allows_fractional_quantity;
        const wholeOnly = !ItemsPage.companyAllowsFractions() || (box ? !box.checked : false);
        for (const name of ['quantity_on_hand', 'reorder_point']) {
            // a figure saved with a fraction keeps a box that takes it, so
            // the form can be saved with the figure as it is
            if (form[name]) form[name].step = wholeOnly && ItemsPage.isWhole(form[name].defaultValue) ? '1' : 'any';
        }
        const note = form.querySelector('#item-fraction-on-hand');
        if (note) {
            const onHand = form.quantity_on_hand ? form.quantity_on_hand.dataset.original : 0;
            const show = wholeOnly && form.dataset.itemId && !ItemsPage.isWhole(onHand);
            note.textContent = show ? ItemsPage.fractionOnHandText(onHand) : '';
            note.hidden = !show;
        }
    },

    _matches(item, query) {
        const q = (query || '').trim().toLowerCase();
        // name or code, and what is in a custom field the company uses (#2015)
        const custom = ItemsPage.customFields().map(f => item[f.key] || '').join(' ');
        return !q || `${item.name || ''} ${item.code || ''} ${custom}`.toLowerCase().includes(q);
    },

    filter(query) {
        ItemsPage._query = query;
        // every page of the list, not only the one in view (#1647)
        ListView.refresh('items-list');
    },

    toggleReorder() {
        ItemsPage._reorderOnly = !ItemsPage._reorderOnly;
        App.navigate(location.hash || '#/items');
    },

    async render() {
        const all = await API.get(`/items${ActiveLists.query('items')}`);
        ActiveLists.remember('items', all);
        let low = [];
        try { low = await API.get('/items/low-stock'); } catch (e) { low = []; }
        const lowById = Object.fromEntries(low.map(l => [l.id, l]));
        const reorderOnly = ItemsPage._reorderOnly && low.length > 0;
        const items = reorderOnly ? all.filter(i => lowById[i.id]) : all;
        const reorderBtn = low.length
            ? `<button type="button" class="btn btn-sm ${reorderOnly ? 'btn-primary' : 'btn-secondary'}" aria-pressed="${reorderOnly}" onclick="ItemsPage.toggleReorder()" title="Items at or under their reorder point">To reorder (${low.length})</button>`
            : '';
        let html = `
            <div class="page-header">
                <h2>Items & Services</h2>
                <div>
                    <button class="btn btn-secondary" onclick="ItemsPage.showAdjustMany()" title="One adjustment for several items: a physical count, shrinkage, a correction">Adjust Inventory</button>
                    <button class="btn btn-primary" onclick="ItemsPage.showForm()">+ New Item</button>
                </div>
            </div>
            <div class="toolbar">${ActiveLists.pickerHtml('items')} ${reorderBtn}
                <input type="search" id="items-search" placeholder="Search name or code" aria-label="Search items by name or code" value="${escapeHtml(ItemsPage._query)}" oninput="ItemsPage.filter(this.value)"></div>`;

        if (reorderOnly && items.length === 0) {
            html += `<div class="empty-state"><p>Nothing to reorder in this list.</p></div>`;
        } else if (items.length === 0 && ActiveLists.emptyText('items')) {
            html += `<div class="empty-state"><p>${ActiveLists.emptyText('items')}</p></div>`;
        } else if (items.length === 0) {
            html += `<div class="empty-state">
                <p>No items yet.</p>
                <button class="btn btn-primary" onclick="ItemsPage.showForm()" style="margin-top:10px;">+ Create your first item</button>
            </div>`;
        } else {
            html += listViewHtml({
                id: 'items-list',
                tableId: 'items-table',
                columns: ['Name', 'Code', 'Type', 'Description',
                    { label: 'Rate', cls: 'amount' }, { label: 'Cost', cls: 'amount' }, { label: 'Qty on Hand', cls: 'amount' },
                    ...(reorderOnly ? [{ label: 'Reorder point', cls: 'amount' }, { label: 'Short by', cls: 'amount' }] : []),
                    'Actions'],
                items,
                // the search box (#445) keeps the rows it matches, on every page
                match: item => ItemsPage._matches(item, ItemsPage._query),
                row: item => {
                    const short = lowById[item.id];
                    // A count below zero (#642): more sold than received, in the
                    // warning colour, with the title saying so.
                    const belowZero = item.track_inventory && Number(item.quantity_on_hand || 0) < 0;
                    const qtyCell = item.track_inventory
                        ? `<strong${belowZero ? ` class="qty-below-zero" style="color:var(--text-warning);" title="${escapeHtml(ItemsPage.belowZeroTitle)}"` : ''}>${Number(item.quantity_on_hand || 0).toLocaleString()}</strong>${short && !reorderOnly ? ' <span style="color:var(--text-danger); font-weight:700;" title="At or under the reorder point">↓</span>' : ''}`
                        : `<span style="color:var(--text-muted)">—</span>`;
                    const reorderCells = reorderOnly
                        ? `<td class="amount">${Number(short.reorder_point || 0).toLocaleString()}</td><td class="amount" style="color:var(--text-danger); font-weight:700;">${Number(short.shortage || 0).toLocaleString()}</td>`
                        : '';
                    // an item that keeps no count has them grayed, saying why (#1647)
                    const noCount = item.track_inventory ? '' : 'This item does not track quantity on hand';
                    const adjustBtn = rowAction('Adjust', `ItemsPage.showAdjust(${item.id})`, { attrs: 'title="Adjust quantity on hand"', off: noCount })
                        + `
                       ${rowAction('History', `ItemsPage.showMovements(${item.id})`, { attrs: 'title="Inventory movement history"', off: noCount, read: true })}`;
                    // An inactive item stays in the list, marked, so it can be
                    // opened and made active again; the pickers leave it out.
                    const inactive = item.is_active === false;
                    return `<tr${inactive ? ' class="row--dim"' : ''} data-id="${Number(item.id)}">
                    <td><strong>${escapeHtml(item.name)}</strong>${inactive ? ' <span class="badge badge-draft">inactive</span>' : ''}</td>
                    <td>${escapeHtml(item.code || '')}</td>
                    <td>${statusBadge(item.item_type)}</td>
                    <td>${escapeHtml(item.description) || ''}</td>
                    <td class="amount">${formatCurrency(item.rate)}</td>
                    <td class="amount">${formatCurrency(item.cost)}</td>
                    <td class="amount">${qtyCell}</td>${reorderCells}
                    <td class="actions">
                        <button class="btn btn-sm btn-secondary" onclick="ItemsPage.showForm(${item.id})">Edit</button>
                        ${ActiveLists.buttonHtml('items', item)}
                        ${adjustBtn}
                    </td>
                </tr>`;
                },
            });
        }
        return html;
    },

    // The accounts of `types` (active, and the one the item already uses),
    // then the balance-sheet accounts a bill line may post to (#1038):
    // liabilities, assets and equity, never a bank or card account nor
    // Accounts Receivable, Accounts Payable, Undeposited Funds or
    // Inventory, whose figures the invoices, bills, deposits and items
    // keep. PurchaseAccounts.isBalanceSheet is that one rule.
    // `refused` is the server's list of the other accounts Books Check ties
    // to a sub-ledger (Sales Tax Payable, Accrued Job Costs, the payroll
    // liabilities, retainage, W-196): not offered either, but the one the
    // item already uses stays, as an import may have given it one.
    withOtherAccounts(accounts, types, keepId, refused = new Set()) {
        const keep = Number(keepId);
        const own = pickerAccounts(accounts, types, keepId)
            .filter(a => !refused.has(Number(a.id)) || Number(a.id) === keep);
        const ids = new Set(own.map(a => Number(a.id)));
        return own.concat((accounts || []).filter(a => !ids.has(Number(a.id))
            && a.is_active !== false && PurchaseAccounts.isBalanceSheet(a)
            && !refused.has(Number(a.id))));
    },
    // The income accounts, then everything else under Other accounts, as
    // the bill line's picker groups them.
    incomeOptions(accounts, selectedId) {
        const opt = a => `<option value="${a.id}" ${selectedId && a.id == selectedId ? 'selected' : ''}>`
            + `${accountLabel(a)}</option>`;
        const income = accounts.filter(a => a.account_type === 'income');
        const rest = accounts.filter(a => a.account_type !== 'income');
        let html = '';
        if (income.length) html += `<optgroup label="${T('Income')}">${income.map(opt).join('')}</optgroup>`;
        if (rest.length) html += `<optgroup label="Other accounts">${rest.map(opt).join('')}</optgroup>`;
        return html;
    },

    async showForm(id = null) {
        let item = { name:'', code:'', item_type:'service', description:'', rate:0, cost:0,
            income_account_id:'', expense_account_id:'', is_taxable: TaxDefault.on(),
            allows_negative_price:false,
            allows_fractional_quantity: ItemsPage.newItemsAllowFractions(),
            track_inventory:false, quantity_on_hand:0, reorder_point:0,
            asset_account_id:'', avg_cost:0 };
        if (id) item = await API.get(`/items/${id}`);
        // the version the form was opened with: a save after someone else changed it is refused (#1949)
        ItemsPage._openedVersion = (item && item.version) || null;

        const accounts = await API.get('/accounts');
        let refused = new Set();
        try { refused = new Set((await API.get('/items/refused-accounts')).map(r => Number(r.account_id))); } catch (e) { refused = new Set(); }
        // Income means income accounts only — the list used to offer COGS
        // and expense accounts too, and a business's 4400 In-Kind
        // Contributions (W-L13). The account an item already uses stays
        // listed, so saving the form never drops it.
        // Both also offer, as Other accounts, the balance-sheet accounts a
        // bill line offers (#1038): a security deposit invoiced through an
        // item credits a liability, not income.
        const incomeAccts = ItemsPage.withOtherAccounts(accounts, ['income'], item.income_account_id, refused);
        const expenseAccts = ItemsPage.withOtherAccounts(accounts, ['expense','cogs'], item.expense_account_id, refused);
        // The inventory asset account (W-207): the server's list of every
        // account it would refuse there (a bank, Accounts Receivable,
        // Undeposited Funds, retainage, any account not an Other Current
        // Asset, one an item sells or buys through), so the list offers
        // only the ones a stock item's purchases and sales can post to. The
        // one the item already uses stays.
        let refusedAsset = new Set();
        try { refusedAsset = new Set((await API.get('/items/refused-accounts?field=asset_account_id')).map(r => Number(r.account_id))); } catch (e) { refusedAsset = new Set(); }
        const assetAccts = pickerAccounts(accounts, ['asset'], item.asset_account_id)
            .filter(a => !refusedAsset.has(Number(a.id)) || Number(a.id) === Number(item.asset_account_id));
        const acctLabel = a => accountLabel(a);
        if (typeof CostCategories !== 'undefined') await CostCategories.load();

        // Phase 11 inventory only makes sense for tangible items.
        const trackable = ['product','material'].includes(item.item_type);
        const showInv = trackable && item.track_inventory;
        // A discount or concession (#639) is a product or service item; a
        // line on it may carry a negative price.
        const canDiscount = ['product','service'].includes(item.item_type);
        const qtyEditableOnCreate = !id;

        openModal(id ? 'Edit Item' : 'New Item', `
            <form id="item-form" data-item-id="${id || ''}" onsubmit="ItemsPage.save(event, ${id})">
                <div class="form-grid">
                    <div class="form-group"><label>Name *</label>
                        <input name="name" required maxlength="200" value="${escapeHtml(item.name)}"></div>
                    <div class="form-group"><label>Code</label>
                        <input name="code" maxlength="50" placeholder="Optional, e.g. 2x6-16" value="${escapeHtml(item.code || '')}"></div>
                    <div class="form-group"><label>Type * ${hint("What kind of thing the item is. <strong>Service</strong>: work sold at a price, such as a repair or a flat fee. <strong>Labor</strong>: time you bill, by the hour or the day. <strong>Product</strong>: goods you sell. <strong>Material</strong>: parts and supplies bought for a job or passed on to a customer. A product or a material can track inventory, and a product or a service can be a discount item. The type shows on the item reports and exports; the accounts are yours to choose below.", 'Type')}</label>
                        <select name="item_type" id="item-type-sel">
                            ${['service','product','material','labor'].map(t =>
                                `<option value="${t}" ${item.item_type===t?'selected':''}>${t.charAt(0).toUpperCase()+t.slice(1)}</option>`).join('')}
                        </select></div>
                    <div class="form-group full-width"><label>Description</label>
                        <textarea name="description">${escapeHtml(item.description || '')}</textarea></div>
                    <div class="form-group"><label>Rate (sell price)</label>
                        <input name="rate" type="number" step="0.0001" value="${item.rate}"></div>
                    <div class="form-group"><label>Cost</label>
                        <input name="cost" type="number" step="0.0001" value="${item.cost}"></div>
                    <div class="form-group"><label>${T('Income')} Account</label>
                        <select name="income_account_id">
                            <option value="">-- None --</option>
                            ${ItemsPage.incomeOptions(incomeAccts, item.income_account_id)}
                        </select></div>
                    <div class="form-group"><label>Expense or COGS Account</label>
                        <select name="expense_account_id">
                            <option value="">-- None --</option>
                            ${PurchaseAccounts.options(expenseAccts, item.expense_account_id)}
                        </select></div>
                    ${typeof CostCategories === 'undefined' ? '' : CostCategories.fieldHtml('item-cost-category', item.cost_category_id, Terms.text('An invoice line on this item prints with the costs of this category: mileage or in-house printing, say. A job cost bought on it starts there too.'))}
                    <div class="form-group"><label>
                        <input type="checkbox" name="is_taxable" ${item.is_taxable?'checked':''}>
                        Taxable</label></div>
                    ${typeof StripeInvoicing === 'undefined' ? '' : StripeInvoicing.itemFieldsHtml(item)}
                    <div class="form-group full-width" id="neg-price-group" style="${canDiscount ? '' : 'display:none;'}"><label>
                        <input type="checkbox" name="allows_negative_price" id="neg-price-chk" ${item.allows_negative_price ? 'checked' : ''}>
                        Discount or concession: may carry a negative price ${hint("A line on this item can be entered at a negative price on an invoice or sales receipt, and the amount comes off the item's income account. Every other item's price stays at zero or more; a refund belongs on a credit memo.", 'Discount or concession')}</label></div>
                    ${ItemsPage.companyAllowsFractions() ? `<div class="form-group full-width" id="fractional-qty-group"><label>
                        <input type="checkbox" name="allows_fractional_quantity" id="fractional-qty-chk" aria-describedby="item-fraction-on-hand" ${item.allows_fractional_quantity !== false ? 'checked' : ''}>
                        Allow fractional quantities ${hint('Ticked, a line can carry part of this item, such as 2.5. Unticked, every quantity of it is a whole number, wherever it is entered. Quantities already saved are left as they are.', 'Allow fractional quantities')}</label>
                        <div id="item-fraction-on-hand" class="field-note" role="status" style="font-size:11px; color:var(--text-warning); margin-top:4px;" hidden></div></div>` : `<div class="form-group full-width"><div id="item-fraction-on-hand" class="field-note" role="status" style="font-size:11px; color:var(--text-warning);" hidden></div></div>`}
                    ${id ? `<div class="form-group"><label>
                        <input type="checkbox" name="is_active" ${item.is_active !== false ? 'checked' : ''}>
                        Active ${hint('An inactive item stays on the documents that use it but is left out of every item picker.', 'Active')}</label></div>` : ''}
                </div>

                ${ItemsPage.customFieldsHtml(item)}

                <fieldset id="inv-fieldset" style="margin-top:16px; padding:10px 14px; border:1px solid var(--panel-border); border-radius:4px; ${trackable ? '' : 'display:none;'}">
                    <legend style="font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.5px; color:var(--text-muted); padding:0 6px;">Inventory Tracking</legend>
                    <div class="form-group">
                        <label>
                            <input type="checkbox" name="track_inventory" id="track-inv-chk" ${item.track_inventory?'checked':''}>
                            Track inventory for this item ${hint('Posting an invoice or bill that uses this item will adjust quantity on hand and post to the asset account below.', 'Track inventory')}
                        </label>
                    </div>
                    <div id="inv-detail-grid" class="form-grid" style="${showInv ? '' : 'display:none;'}">
                        <div class="form-group"><label>Quantity on Hand
                            ${id ? '<span style="font-size:10px;color:var(--text-muted)">(saving a change posts an inventory adjustment)</span>' : ''}
                        </label>
                            <input name="quantity_on_hand" type="number" step="1" min="0"
                                   value="${item.quantity_on_hand || 0}"
                                   data-original="${item.quantity_on_hand || 0}">${ItemsPage.belowZeroHtml(item)}</div>
                        ${id ? '' : `<div class="form-group"><label>Opening as of
                            <span style="font-size:10px;color:var(--text-muted)">(blank = today)</span></label>
                            <input name="opening_as_of" type="date"></div>
                        <div class="form-group full-width" style="font-size:10px; color:var(--gray-500);">
                            Posts the starting stock at cost (DR Inventory / CR Opening Balance Equity).
                            If your opening trial balance already includes this stock in 1300 Inventory,
                            leave the quantity at 0 so it isn't counted twice.</div>`}
                        <div class="form-group"><label>Reorder Point</label>
                            <input name="reorder_point" type="number" step="1" min="0" value="${item.reorder_point || 0}"></div>
                        <div class="form-group"><label>Asset Account ${id ? '' : '<span style="font-size:10px;color:var(--text-muted)">(blank = Inventory 1300)</span>'}</label>
                            <select name="asset_account_id">
                                <option value="">-- Default (Inventory 1300) --</option>
                                ${assetAccts.map(a => `<option value="${a.id}" ${item.asset_account_id==a.id?'selected':''}>${acctLabel(a)}</option>`).join('')}
                            </select></div>
                        ${id ? `<div class="form-group"><label>Avg Cost ${hint('Weighted, computed from movements.', 'Avg Cost')}</label>
                            <div style="padding:8px 10px; border:1px solid var(--panel-border); border-radius:4px; background:transparent; color:var(--text-primary); font-variant-numeric:tabular-nums;">${formatCurrency(item.avg_cost || 0)}</div></div>` : ''}
                    </div>
                </fieldset>

                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Item</button>
                    ${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html('item')}
                </div>
            </form>`);

        // Wire conditional visibility: fieldset shown only for product/material;
        // detail grid shown only when the track checkbox is on.
        const typeSel = document.getElementById('item-type-sel');
        const fs = document.getElementById('inv-fieldset');
        const trackChk = document.getElementById('track-inv-chk');
        const detailGrid = document.getElementById('inv-detail-grid');
        const negGroup = document.getElementById('neg-price-group');
        const negChk = document.getElementById('neg-price-chk');

        const syncFieldset = () => {
            const isTrackable = ['product','material'].includes(typeSel.value);
            fs.style.display = isTrackable ? '' : 'none';
            if (!isTrackable) trackChk.checked = false;
            detailGrid.style.display = (isTrackable && trackChk.checked) ? '' : 'none';
            // The discount box is offered to product and service items.
            const discountable = ['product','service'].includes(typeSel.value);
            if (negGroup) negGroup.style.display = discountable ? '' : 'none';
            if (negChk && !discountable) negChk.checked = false;
        };
        if (typeSel) typeSel.addEventListener('change', syncFieldset);
        if (trackChk) trackChk.addEventListener('change', syncFieldset);
        // whole quantities (#1885): the quantity boxes follow the box
        const itemForm = document.getElementById('item-form');
        const fractionChk = document.getElementById('fractional-qty-chk');
        if (fractionChk) fractionChk.addEventListener('change', () => ItemsPage.syncWholeQuantities(itemForm));
        ItemsPage.syncWholeQuantities(itemForm);
    },

    async save(e, id) {
        e.preventDefault();
        const form = e.target;
        // Save & New (#1316): a new item only
        const andNew = !id && typeof SaveAndNew !== 'undefined' && SaveAndNew.asked(e);
        const trackInv = form.track_inventory ? form.track_inventory.checked : false;
        const data = {
            name: form.name.value,
            // blank clears it; the server trims and keeps it unique (#445)
            code: form.code.value.trim() || null,
            item_type: form.item_type.value,
            description: form.description.value,
            rate: parseFloat(form.rate.value) || 0,
            cost: parseFloat(form.cost.value) || 0,
            income_account_id: form.income_account_id.value ? parseInt(form.income_account_id.value) : null,
            expense_account_id: form.expense_account_id.value ? parseInt(form.expense_account_id.value) : null,
            is_taxable: form.is_taxable.checked,
            allows_negative_price: form.allows_negative_price ? form.allows_negative_price.checked : false,
            track_inventory: trackInv,
            reorder_point: trackInv && form.reorder_point ? parseFloat(form.reorder_point.value) || 0 : 0,
            asset_account_id: trackInv && form.asset_account_id && form.asset_account_id.value
                ? parseInt(form.asset_account_id.value) : null,
        };
        // only where the form shows the box (the company allows fractional
        // quantities, #1885), so a save never changes what it cannot show
        if (form.allows_fractional_quantity) data.allows_fractional_quantity = form.allows_fractional_quantity.checked;
        // only when the form asked (Stripe Invoicing on), so a save never clears them
        if (form.stripe_tax_code) data.stripe_tax_code = form.stripe_tax_code.value;
        if (form.stripe_product_id) data.stripe_product_id = form.stripe_product_id.value;
        // the company's own fields (#2015), only the ones the form shows; a
        // blank box clears the value
        for (const f of ItemsPage.customFields()) {
            if (form[f.key]) data[f.key] = form[f.key].value.trim() || null;
        }
        // sent only where the form asks for it (#1206)
        if (form.cost_category_id) data.cost_category_id = form.cost_category_id.value ? parseInt(form.cost_category_id.value) : null;
        // Active/inactive is an edit (a new item is active).
        if (id && form.is_active) data.is_active = form.is_active.checked;
        // Initial quantity is only settable on create — backend recomputes
        // it from inventory_movements after that, so PUT silently ignores it.
        if (!id && trackInv && form.quantity_on_hand) {
            data.quantity_on_hand = parseFloat(form.quantity_on_hand.value) || 0;
            // Date the opening entry (books set up as of a prior year-end);
            // the backend defaults to today when this is blank.
            if (form.opening_as_of && form.opening_as_of.value) {
                data.as_of = form.opening_as_of.value;
            }
        }

        // For an existing item, detect a manual qty edit and convert it to
        // an /adjust call so the inventory_movements ledger stays coherent
        // (PUT alone can't change qty_on_hand by design).
        let pendingAdjust = null;
        if (id && trackInv && form.quantity_on_hand) {
            const original = parseFloat(form.quantity_on_hand.dataset.original) || 0;
            const requested = parseFloat(form.quantity_on_hand.value) || 0;
            if (requested < 0) {
                toast('Quantity on hand cannot be negative', 'error');
                return;
            }
            const delta = requested - original;
            if (Math.abs(delta) > 1e-9) {
                pendingAdjust = { quantity_delta: delta, memo: 'Direct edit via item form' };
            }
        }

        try {
            if (id) { await API.put(`/items/${id}`, data, { version: ItemsPage._openedVersion }); }
            else { await API.post('/items', data); }
            if (pendingAdjust) {
                await API.post(`/items/${id}/adjust`, pendingAdjust);
                toast('Item updated and quantity adjusted');
            } else {
                toast(id ? 'Item updated' : 'Item created');
            }
            if (andNew) await SaveAndNew.next(() => ItemsPage.showForm());
            else App.refresh();
        } catch (err) { if (err.alreadySaid) return; toast(err.message, 'error'); }
    },

    // ----- Phase 11: manual inventory adjustment -----
    // POST /items/{id}/adjust accepts {quantity_delta, unit_cost?, memo?}.
    // The form lets the user think in three modes (Add / Remove / Set to)
    // and computes the delta for them. unit_cost is only relevant on Add
    // (i.e., a receipt that changes the weighted-average cost).

    async showMovements(id) {
        const [item, movements] = await Promise.all([
            API.get(`/items/${id}`),
            API.get(`/items/${id}/movements`),
        ]);
        // Movement type → human label + color. Receipts add stock, sales +
        // negative adjustments remove it.
        const typeLabel = {
            purchase: ['Purchase', 'badge-paid'],
            sale: ['Sale', 'badge-sent'],
            adjustment: ['Adjustment', 'badge-draft'],
            return: ['Return', 'badge-paid'],
        };
        let rows = movements.map(m => {
            const [label, cls] = typeLabel[m.movement_type] || [m.movement_type, 'badge-draft'];
            const qty = Number(m.quantity);
            const qtyStr = (qty > 0 ? '+' : '') + qty.toLocaleString();
            // an adjustment of several items (#801) is named as one, with
            // its number, so the line says which adjustment it was part of;
            // its name opens the adjustment whole, every item's line
            const srcWord = m.source_type === 'inventory_adjustment' ? 'Inventory adjustment' : m.source_type;
            // a starting quantity from before 2.27.0, recorded by an update:
            // it has no document to number, and its memo says what it is
            const src = m.source_type === 'starting_quantity' ? 'Starting quantity'
                : m.source_type === 'inventory_adjustment' && m.source_id
                ? `<button type="button" class="btn btn-sm btn-secondary" onclick="ItemsPage.showAdjustment(${Number(m.source_id)}, ${Number(id)})" title="Open this adjustment: every item it changed">Inventory adjustment #${Number(m.source_id)}</button>`
                : m.source_type
                    ? `${escapeHtml(srcWord)}${m.source_id ? ' #' + m.source_id : ''}`
                    : '';
            return `<tr>
                <td style="white-space:nowrap;font-size:11px;">${formatDate(m.date)}</td>
                <td><span class="badge ${cls}">${label}</span></td>
                <td class="amount" style="${qty < 0 ? 'color:var(--qb-red);' : ''}">${qtyStr}</td>
                <td class="amount">${formatCurrency(m.unit_cost)}</td>
                <td class="amount"><strong>${Number(m.balance_qty).toLocaleString()}</strong></td>
                <td class="amount">${formatCurrency(m.balance_avg_cost)}</td>
                <td style="font-size:11px;">${src}${m.memo ? '<br><span style="color:var(--text-muted);">' + escapeHtml(m.memo) + '</span>' : ''}</td>
            </tr>`;
        }).join('');
        if (!rows) {
            rows = '<tr><td colspan="7" style="text-align:center;color:var(--gray-400);">No movements recorded yet</td></tr>';
        }
        openModal(`Inventory History — ${escapeHtml(item.name)}`, `
            <div style="margin-bottom:10px;font-size:12px;color:var(--text-muted);">
                On hand: <strong>${Number(item.quantity_on_hand || 0).toLocaleString()}</strong>
                &nbsp;·&nbsp; Weighted avg cost: <strong>${formatCurrency(item.avg_cost || 0)}</strong>
                ${ItemsPage.belowZeroHtml(item)}
            </div>
            <div class="table-container" style="max-height:calc(60vh / var(--ui-scale, 1));overflow:auto;"><table>
                <thead><tr>
                    <th scope="col">Date</th><th scope="col">Type</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Unit Cost</th>
                    <th scope="col" class="amount">Bal Qty</th><th scope="col" class="amount">Bal Avg</th><th scope="col">Source</th>
                </tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <div class="form-actions"><button class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
    },

    // ----- #801: one adjustment, read back -----
    // GET /inventory/adjustments/{id}: the item history names the adjustment
    // a movement was part of; this opens it whole, a line per item, with
    // what each change cost and what it left on hand.
    async showAdjustment(id, itemId) {
        const adj = await API.get(`/inventory/adjustments/${id}`);
        let rows = (adj.lines || []).map(l => {
            const qty = Number(l.quantity_delta);
            return `<tr>
                <td>${escapeHtml(l.item_name)}</td>
                <td class="amount" style="${qty < 0 ? 'color:var(--qb-red);' : ''}">${(qty > 0 ? '+' : '') + qty.toLocaleString()}</td>
                <td class="amount">${formatCurrency(l.unit_cost)}</td>
                <td class="amount">${formatCurrency(l.amount)}</td>
                <td class="amount"><strong>${Number(l.balance_qty).toLocaleString()}</strong></td>
                <td style="font-size:11px;color:var(--text-muted);">${l.memo ? escapeHtml(l.memo) : ''}</td>
            </tr>`;
        }).join('');
        if (!rows) {
            rows = '<tr><td colspan="6" style="text-align:center;color:var(--gray-400);">No lines</td></tr>';
        }
        openModal(`Inventory Adjustment #${adj.id}`, `
            <div style="margin-bottom:10px;font-size:12px;color:var(--text-muted);">
                ${formatDate(adj.date)} &nbsp;·&nbsp; ${adj.line_count} item${adj.line_count === 1 ? '' : 's'}
                &nbsp;·&nbsp; Net: <strong>${formatCurrency(adj.net_amount)}</strong>
                ${adj.memo ? '<br>' + escapeHtml(adj.memo) : ''}
            </div>
            <div class="table-container" style="max-height:calc(60vh / var(--ui-scale, 1));overflow:auto;"><table>
                <thead><tr>
                    <th scope="col">Item</th><th scope="col" class="amount">Qty</th><th scope="col" class="amount">Unit Cost</th>
                    <th scope="col" class="amount">Amount</th><th scope="col" class="amount">On Hand After</th><th scope="col">Memo</th>
                </tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <div class="form-actions">
                ${itemId ? `<button type="button" class="btn btn-secondary" onclick="ItemsPage.showMovements(${Number(itemId)})">Back to History</button>` : ''}
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
    },

    async showAdjust(id) {
        const item = await API.get(`/items/${id}`);
        if (!item.track_inventory) {
            toast('This item is not inventory-tracked', 'error');
            return;
        }
        const currentQty = Number(item.quantity_on_hand || 0);
        const currentAvg = Number(item.avg_cost || 0);

        openModal('Adjust Inventory — ' + item.name, `
            <form id="adjust-form" onsubmit="ItemsPage.submitAdjust(event, ${id})">
                <div class="form-grid">
                    <div class="form-group full-width">
                        <label>Current</label>
                        <div style="font-size:14px;">
                            <strong>${currentQty.toLocaleString()}</strong> on hand
                            &middot; avg cost <strong>${formatCurrency(currentAvg)}</strong>
                        </div>
                        ${ItemsPage.belowZeroHtml(item)}
                    </div>
                    <div class="form-group">
                        <label>Mode *</label>
                        <select name="mode" id="adjust-mode">
                            <option value="add">Add stock (receipt / found)</option>
                            <option value="remove">Remove stock (shrinkage / spoilage)</option>
                            <option value="set">Set to count (physical-count correction)</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="adjust-qty"><span id="adjust-qty-label">Quantity to add *</span> ${hint('Enter a quantity to see the resulting balance.', 'Quantity')}</label>
                        <input name="quantity" id="adjust-qty" type="number" step="1" min="0" required>
                    </div>
                    <div class="form-group" id="adjust-cost-wrap">
                        <label>Unit cost (optional)
                            <span style="font-size:10px;color:var(--text-muted)">— affects avg cost</span>
                        </label>
                        <input name="unit_cost" type="number" step="0.0001" min="0"
                               placeholder="${currentAvg.toFixed(2)}">
                    </div>
                    <div class="form-group full-width">
                        <label>Memo</label>
                        <input name="memo" placeholder="e.g. Annual physical count, vendor return, etc.">
                    </div>
                    <div class="form-group full-width" id="adjust-preview"
                         style="font-size:12px; color:var(--text-muted); padding:8px 10px;
                                background:var(--gray-100,#f7f7fa); border-radius:4px; display:none;">
                    </div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Adjustment</button>
                </div>
            </form>`);

        // Live label/preview wiring
        const modeSel = document.getElementById('adjust-mode');
        const qtyInp = document.getElementById('adjust-qty');
        const lbl = document.getElementById('adjust-qty-label');
        const costWrap = document.getElementById('adjust-cost-wrap');
        const preview = document.getElementById('adjust-preview');

        const sync = () => {
            const mode = modeSel.value;
            const qty = parseFloat(qtyInp.value) || 0;
            // Label
            if (mode === 'add') lbl.textContent = 'Quantity to add *';
            else if (mode === 'remove') lbl.textContent = 'Quantity to remove *';
            else lbl.textContent = 'New quantity *';
            // Cost only meaningful for receipts
            costWrap.style.display = mode === 'add' ? '' : 'none';
            // Preview
            let delta = 0, newQty = currentQty;
            if (mode === 'add') { delta = qty; newQty = currentQty + qty; }
            else if (mode === 'remove') { delta = -qty; newQty = currentQty - qty; }
            else { delta = qty - currentQty; newQty = qty; }
            const sign = delta >= 0 ? '+' : '';
            preview.style.display = '';
            preview.innerHTML =
                `Delta: <strong>${sign}${delta.toLocaleString()}</strong>` +
                ` &nbsp;&middot;&nbsp; New on-hand: <strong>${newQty.toLocaleString()}</strong>`;
        };
        modeSel.addEventListener('change', sync);
        qtyInp.addEventListener('input', sync);
    },

    async submitAdjust(e, id) {
        e.preventDefault();
        const form = e.target;
        const mode = form.mode.value;
        const qty = parseFloat(form.quantity.value);
        if (!isFinite(qty) || qty < 0) {
            toast('Quantity must be a non-negative number', 'error');
            return;
        }

        // Recompute current qty fresh — modal value could be stale if user
        // sat on it for a while.
        const item = await API.get(`/items/${id}`);
        const currentQty = Number(item.quantity_on_hand || 0);

        let delta;
        if (mode === 'add') delta = qty;
        else if (mode === 'remove') delta = -qty;
        else delta = qty - currentQty;

        if (delta === 0) {
            toast('No change to post (delta is zero)', 'error');
            return;
        }

        const payload = { quantity_delta: delta };
        if (mode === 'add' && form.unit_cost.value) {
            const c = parseFloat(form.unit_cost.value);
            if (isFinite(c) && c >= 0) payload.unit_cost = c;
        }
        if (form.memo.value.trim()) payload.memo = form.memo.value.trim();

        try {
            await API.post(`/items/${id}/adjust`, payload);
            toast('Inventory adjusted');
            App.refresh();
        } catch (err) {
            toast(err.message || 'Adjustment failed', 'error');
        }
    },

    // ----- #801: one adjustment of several items -----
    // POST /inventory/adjustments takes {memo, lines: [{item_id,
    // quantity_delta | new_quantity, unit_cost?, memo?}]}: one journal entry
    // for the lot, one movement per item. Each row thinks in the one-item
    // form's three modes; "Set to count" sends new_quantity, so the server
    // works the change out from the count as it stands when it posts.
    _adjustItems: [],

    adjustRowHtml() {
        const options = ItemsPage._adjustItems.map(it =>
            `<option value="${it.id}">${escapeHtml(it.code ? `${it.code} — ${it.name}` : it.name)} (${Number(it.quantity_on_hand || 0).toLocaleString()} on hand)</option>`
        ).join('');
        return `<tr class="adjust-line">
            <td><select class="adj-item" aria-label="Item" onchange="ItemsPage.syncAdjustRow(this)"><option value="">Choose an item</option>${options}</select></td>
            <td><select class="adj-mode" aria-label="Mode" onchange="ItemsPage.syncAdjustRow(this)">
                <option value="add">Add</option>
                <option value="remove">Remove</option>
                <option value="set">Set to count</option>
            </select></td>
            <td><input class="adj-qty" type="number" step="any" min="0" aria-label="Quantity" oninput="ItemsPage.syncAdjustRow(this)" style="width:90px;"></td>
            <td><input class="adj-cost" type="number" step="0.0001" min="0" aria-label="Unit cost" placeholder="Average" style="width:100px;"></td>
            <td><input class="adj-memo" aria-label="Line memo" placeholder="Memo"></td>
            <td class="adj-after amount" style="font-size:11px; white-space:nowrap;"></td>
            <td><button type="button" class="btn btn-sm btn-secondary" aria-label="Remove line" onclick="ItemsPage.removeAdjustLine(this)">×</button></td>
        </tr>`;
    },

    async showAdjustMany() {
        const items = await API.get('/items?active_only=true');
        ItemsPage._adjustItems = items.filter(it => it.track_inventory);
        if (!ItemsPage._adjustItems.length) {
            toast('No item is inventory-tracked yet, so there is no count to adjust.', 'error');
            return;
        }
        openModal('Adjust Inventory', `
            <form id="adjust-many-form" onsubmit="ItemsPage.submitAdjustMany(event)">
                <div class="form-group full-width">
                    <label for="adjust-many-memo">Memo</label>
                    <input id="adjust-many-memo" name="memo" placeholder="e.g. Year-end physical count">
                </div>
                <div class="table-container" style="max-height:calc(50vh / var(--ui-scale, 1));overflow:auto;"><table id="adjust-many-lines">
                    <thead><tr>
                        <th scope="col">Item</th><th scope="col">Mode</th><th scope="col">Quantity</th>
                        <th scope="col">Unit cost</th><th scope="col">Memo</th><th scope="col" class="amount">After</th><th scope="col"><span class="visually-hidden">Remove</span></th>
                    </tr></thead>
                    <tbody>${ItemsPage.adjustRowHtml()}</tbody>
                </table></div>
                <div style="margin:8px 0;">
                    <button type="button" class="btn btn-sm btn-secondary" onclick="ItemsPage.addAdjustLine()">+ Add line</button>
                    ${hint("A unit cost applies to stock added; left blank, the item's average cost is used.", 'Unit cost')}
                </div>
                <div id="adjust-many-problems" role="alert" style="font-size:12px; color:var(--text-danger);"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Adjustment</button>
                </div>
            </form>`);
    },

    addAdjustLine() {
        const body = document.querySelector('#adjust-many-lines tbody');
        if (!body) return;
        body.insertAdjacentHTML('beforeend', ItemsPage.adjustRowHtml());
        const rows = body.querySelectorAll('tr.adjust-line');
        const last = rows[rows.length - 1];
        const pick = last && last.querySelector('.adj-item');
        if (pick) pick.focus();
    },

    removeAdjustLine(btn) {
        const row = btn.closest('tr');
        const body = row && row.parentElement;
        if (!row || !body) return;
        // the last row stays, emptied, so there is always a line to fill
        if (body.querySelectorAll('tr.adjust-line').length > 1) row.remove();
        else row.querySelectorAll('input').forEach(i => { i.value = ''; });
    },

    // The count a row leaves, beside it; the cost box only where stock comes in.
    syncAdjustRow(el) {
        const row = el.closest('tr');
        if (!row) return;
        const read = ItemsPage.readAdjustRow(row);
        const item = ItemsPage._adjustItems.find(it => String(it.id) === String(read.item_id));
        const cost = row.querySelector('.adj-cost');
        if (cost) cost.disabled = read.mode === 'remove';
        const after = row.querySelector('.adj-after');
        if (!after) return;
        const qty = parseFloat(read.quantity);
        if (!item || !isFinite(qty)) { after.textContent = ''; return; }
        const onHand = Number(item.quantity_on_hand || 0);
        const next = read.mode === 'add' ? onHand + qty : read.mode === 'remove' ? onHand - qty : qty;
        after.textContent = `${onHand.toLocaleString()} → ${next.toLocaleString()}`;
    },

    readAdjustRow(row) {
        const val = (sel) => { const el = row.querySelector(sel); return el ? String(el.value || '').trim() : ''; };
        return { item_id: val('.adj-item'), mode: val('.adj-mode') || 'add', quantity: val('.adj-qty'), unit_cost: val('.adj-cost'), memo: val('.adj-memo') };
    },

    // The rows as the request's lines, or the sentences that stop it: the
    // server's own sentences, numbered as it numbers the lines it is sent
    // (a row with no item and no quantity is left out, not counted).
    adjustLinesFrom(rows, items) {
        const byId = Object.fromEntries((items || []).map(it => [String(it.id), it]));
        const sent = rows.filter(r => r.item_id || r.quantity);
        const problems = [];
        const lines = [];
        const seen = {};
        sent.forEach((r, i) => {
            const n = i + 1;
            const item = byId[String(r.item_id)];
            if (!item) { problems.push(`Line ${n}: choose an item.`); return; }
            const where = `Line ${n} (${item.name})`;
            if (seen[item.id]) {
                problems.push(`${where}: ${item.name} is on line ${seen[item.id]} already; put its whole change on one line.`);
                return;
            }
            seen[item.id] = n;
            const qty = Number(r.quantity);
            if (r.quantity === '' || !isFinite(qty)) {
                problems.push(`${where}: give the change or the new quantity, one of the two.`);
                return;
            }
            if (qty < 0) {
                problems.push(r.mode === 'set'
                    ? `${where}: a new quantity cannot be below zero.`
                    : `${where}: a quantity to ${r.mode === 'remove' ? 'remove' : 'add'} cannot be below zero.`);
                return;
            }
            const line = { item_id: item.id };
            if (r.mode === 'set') {
                const onHand = Number(item.quantity_on_hand || 0);
                if (qty === onHand) {
                    problems.push(`${where}: the count is ${onHand} already; take the line out or enter the new count.`);
                    return;
                }
                line.new_quantity = qty;
            } else {
                if (qty === 0) {
                    problems.push(`${where}: the change is zero; take the line out or enter the change.`);
                    return;
                }
                line.quantity_delta = r.mode === 'remove' ? -qty : qty;
            }
            if (r.mode !== 'remove' && r.unit_cost !== '' && r.unit_cost != null) {
                const cost = Number(r.unit_cost);
                if (!isFinite(cost) || cost < 0) {
                    problems.push(`${where}: a unit cost cannot be below zero.`);
                    return;
                }
                line.unit_cost = cost;
            }
            if (r.memo) line.memo = r.memo;
            lines.push(line);
        });
        if (!sent.length) problems.push('An adjustment needs at least one line: an item and its change or new quantity.');
        return { lines, problems };
    },

    async submitAdjustMany(e) {
        e.preventDefault();
        const form = e.target;
        const box = document.getElementById('adjust-many-problems');
        const rows = [...form.querySelectorAll('tr.adjust-line')].map(r => ItemsPage.readAdjustRow(r));
        const { lines, problems } = ItemsPage.adjustLinesFrom(rows, ItemsPage._adjustItems);
        if (problems.length) {
            if (box) box.textContent = 'Nothing was posted. ' + problems.join(' ');
            toast(problems[0], 'error');
            return;
        }
        if (box) box.textContent = '';
        const payload = { lines };
        const memo = form.memo.value.trim();
        if (memo) payload.memo = memo;
        try {
            const adj = await API.post('/inventory/adjustments', payload);
            toast(`Inventory adjustment #${adj.id} posted: ${adj.line_count} item${adj.line_count === 1 ? '' : 's'}`);
            closeModal();
            App.refresh();
        } catch (err) {
            if (box) box.textContent = err.message || 'The adjustment was not posted.';
            toast(err.message || 'Adjustment failed', 'error');
        }
    },
};
