/**
 * Cost categories (#1206) for every form that names one: the invoice form
 * and its panel of job costs, the item form, the account form, and the list
 * under Settings. A company with none in use sees no field for one.
 */
const CostCategories = {
    _list: null,

    // The categories in use, in their order; asked for once per page load,
    // and again after the list is changed under Settings. A list that cannot
    // be read is none, and the server fills in what a form leaves out.
    async load(force = false) {
        if (!CostCategories._list || force) {
            try {
                const list = await API.get('/cost-categories');
                CostCategories._list = Array.isArray(list) ? list : [];
            } catch (e) {
                CostCategories._list = null;
            }
        }
        return CostCategories._list || [];
    },

    on() {
        return (CostCategories._list || []).length > 0;
    },

    find(id) {
        return (CostCategories._list || []).find(c => String(c.id) === String(id)) || null;
    },

    // The <option>s of a category select. One that is stored but no longer
    // in use stays listed, so a save never drops it silently.
    optionsHtml(selected, blank = 'None') {
        const kept = selected && !CostCategories.find(selected)
            ? `<option value="${escapeHtml(String(selected))}" selected>A category no longer in use</option>` : '';
        return `<option value="">${escapeHtml(blank)}</option>${kept}`
            + (CostCategories._list || []).map(c => `<option value="${c.id}" ${String(c.id) === String(selected || '') ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('');
    },

    // The Cost category field of the item and account forms, or nothing
    // where there is no category to choose and none stored.
    fieldHtml(id, selected, help, shown = true) {
        if (!CostCategories.on() && !selected) return '';
        return `<div class="form-group" id="${id}-group"${shown ? '' : ' hidden'}><label for="${id}">Cost category ${hint(help, 'Cost category', `${id}-hint`)}</label>
            <select name="cost_category_id" id="${id}" data-no-search aria-describedby="${id}-hint" data-was="${escapeHtml(String(selected || ''))}">${CostCategories.optionsHtml(selected)}</select></div>`;
    },

    // Where a category's costs post, in a few words, for the list
    postsText(c) {
        if (c.posting === 'cost_account') return "The cost's own account";
        if (c.posting === 'income_account') return c.income_account_name || '';
        return "The item's account";
    },
};
window.CostCategories = CostCategories;
