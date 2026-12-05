/**
 * A list row opens on a double-click, and on Enter while it is the row
 * selected (#1317).
 *
 * Every list has its own way to open a row: a View button, an Edit button,
 * or a click on the row itself (Customers, Vendors, Jobs). Only some of
 * them answered a double-click. Now a double-click anywhere on a row that
 * is not one of the row's own controls does what the row's View button
 * does, or its Edit button where the row has no View: the button itself is
 * clicked, so the row opens exactly as the button opens it (the same
 * dialog or page, the same address, the same check of the sign-in's role).
 * A row with no such button in sight, or one hidden from a read-only
 * sign-in, opens nothing.
 *
 * Such a row can be selected, by the mouse or the keyboard alone. Each
 * list has one Tab stop among its rows (a roving tabindex): its selected
 * row, or its first row that opens while none is (tabindex 0, the list's
 * other rows -1 or none). Tab reaches it and selects it; Up and Down move
 * the selection and the stop to the row above or below, Home and End to
 * the first and the last; Enter opens the row as a double-click does. Tab
 * from the row goes on into the row's own buttons and on through the list
 * as before. A click on the row, off its controls, selects it and gives it
 * the focus. A list keeps its selected row while the focus is elsewhere,
 * until another of its rows is selected or the list is drawn again; the
 * keys are the row's only while the row itself has the focus. The stop is
 * set again before every Tab, so a list drawn, filtered or hidden since
 * needs nothing of its own. A row that opens on a single click keeps doing
 * so, is no stop, and its two clicks are the double-click.
 *
 * One delegated set of handlers on the document, so a list drawn later,
 * on the page or in a dialog, needs no wiring of its own.
 *
 * The opener is found among the row's action buttons alone (a button, or
 * a link drawn as one), by the button's word. A plain link is the row's
 * data (an account's name, a memo), whatever it says, and is the opener
 * only where the list marks it with data-row-open: a bank register's
 * entry link, a report line's link to its document.
 */
const RowOpen = {
    // What a double-click on it belongs to: the control, not the row.
    CONTROLS: 'a[href], button, input, select, textarea, summary, label, option, '
        + '[role="button"], [role="link"], [role="checkbox"], [contenteditable]:not([contenteditable="false"])',

    // The words of a row's opener, the first that the row has: View shows
    // the record, so it comes before Edit.
    LABELS: [/^View(\s|$)/, /^Details$/, /^Open$/, /^Edit$/],

    // The list row an event landed in: a table body's row, the innermost.
    row(target) {
        const row = target && target.closest ? target.closest('tr') : null;
        const body = row && row.parentElement;
        return body && body.tagName === 'TBODY' ? row : null;
    },

    // Whether `target` is, or sits inside, a control of the row's own (a
    // button, a link, a tick box, a field, or anything with a click of
    // its own between it and the row).
    onControl(target, row) {
        for (let el = target; el && el !== row; el = el.parentElement) {
            if (!el.matches) continue;
            if (el.matches(RowOpen.CONTROLS) || el.hasAttribute('onclick')) return true;
        }
        return false;
    },

    _usable(el) {
        if (el.disabled || el.getAttribute('aria-disabled') === 'true') return false;
        return typeof _drawn === 'function' ? _drawn(el) : true;
    },

    // An action button of the row: a button, or a link drawn as one. A
    // plain link's words are the record's own (a name, a memo), so they
    // are never read for "View" or "Edit".
    _button(el) {
        return el.tagName === 'BUTTON' || (!!el.classList && el.classList.contains('btn'));
    },

    // The control that opens the row: the one marked data-row-open, else
    // its View (Details, Open) button, else its Edit button. Never one
    // that is hidden or disabled, and never one in a table inside the row.
    opener(row) {
        if (!row || !row.querySelectorAll) return null;
        const own = [...row.querySelectorAll('button, a')]
            .filter(el => el.closest('tr') === row && RowOpen._usable(el));
        const marked = own.find(el => el.hasAttribute('data-row-open'));
        if (marked) return marked;
        const buttons = own.filter(RowOpen._button);
        const said = (el) => (el.textContent || '').replace(/\s+/g, ' ').trim();
        for (const label of RowOpen.LABELS) {
            const found = buttons.find(el => label.test(said(el)));
            if (found) return found;
        }
        return null;
    },

    // A row this file opens: it has an opener, and no click of its own (a
    // row with one opens on the first click already).
    opens(row) {
        return !!row && !row.hasAttribute('onclick') && !!RowOpen.opener(row);
    },

    open(row) {
        const opener = RowOpen.opener(row);
        if (!opener) return false;
        opener.click();
        return true;
    },

    // The row selected in `row`'s list: a list keeps its own, until
    // another of its rows is selected or the list is drawn again.
    selectedIn(body) {
        if (!body || !body.children) return null;
        return [...body.children].find(r => r.classList && r.classList.contains('row-selected')) || null;
    },

    // From `row` on, by `step` (nextElementSibling or previousElementSibling),
    // the first row that opens, `row` itself included; one row at a time, so
    // a list of thousands is not read whole for a key.
    _from(row, step) {
        let r = row;
        while (r && !(r.tagName === 'TR' && RowOpen.opens(r))) r = r[step];
        return r || null;
    },

    // The list's one Tab stop among its rows: its selected row, or its
    // first row that opens where none is selected (tabindex 0); a row that
    // was the stop is -1 (data-row-tab marks a tabindex this file set, so
    // no other is touched). Done before every Tab, so the stop is there
    // for the browser's Tab and the dialog's alike, whatever was drawn,
    // filtered or hidden since.
    rove(body) {
        if (!body || !body.children) return null;
        const chosen = RowOpen.selectedIn(body);
        const stop = chosen && RowOpen.opens(chosen) ? chosen : RowOpen._from(body.firstElementChild, 'nextElementSibling');
        for (const r of body.children) {
            if (r !== stop && r.getAttribute && r.getAttribute('data-row-tab') !== null) RowOpen._tab(r, '-1');
        }
        if (stop) RowOpen._tab(stop, '0');
        return stop;
    },

    _tab(row, value) {
        if (row.getAttribute('data-row-tab') === value && row.getAttribute('tabindex') === value) return;
        row.setAttribute('data-row-tab', value);
        row.setAttribute('tabindex', value);
    },

    // Every list drawn on the page and in a dialog.
    roveAll() {
        if (typeof document === 'undefined' || !document.querySelectorAll) return;
        for (const body of document.querySelectorAll('tbody')) {
            // a list with no button or link has no row that opens
            if (body.querySelector && !body.querySelector('button, a')) continue;
            if (typeof _drawn === 'function' && !_drawn(body)) continue;
            RowOpen.rove(body);
        }
    },

    // A row selected: drawn as selected, its list's Tab stop, and (by a
    // click or a key) the focus. `keyboard` says the keyboard chose it, so
    // the row draws the keyboard's ring.
    select(row, focus, keyboard) {
        const body = row.parentElement;
        const before = RowOpen.selectedIn(body);
        if (before && before !== row) before.classList.remove('row-selected');
        row.classList.add('row-selected');
        RowOpen.rove(body);
        if (!focus || document.activeElement === row) return;
        try { row.focus({ focusVisible: !!keyboard }); } catch (err) { /* not drawn */ }
    },

    // A press on the row, off its controls, selects it before the browser
    // places the focus: the row is a stop by then, so the browser gives it
    // the focus as a click's (no ring), whatever engine draws it.
    onMouseDown(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) return;
        RowOpen.select(row, false, false);
    },

    // A click on the row, off its controls, selects it and gives it the
    // focus (the press gave it already, as a rule).
    onClick(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) return;
        RowOpen.select(row, true, false);
    },

    // The focus on a row that opens (Tab to its list's stop, a press on
    // it) selects it. The focus anywhere else leaves every list's
    // selection as it is: the row stays its list's Tab stop.
    onFocusIn(e) {
        const row = e.target && e.target.tagName === 'TR' ? RowOpen.row(e.target) : null;
        if (row && RowOpen.opens(row)) RowOpen.select(row, false, false);
    },

    onDblClick(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) return;
        e.preventDefault();
        // the second click selected a word of the row: not what was meant
        const picked = typeof window !== 'undefined' && window.getSelection ? window.getSelection() : null;
        if (picked && picked.removeAllRanges) picked.removeAllRanges();
        RowOpen.open(row);
    },

    // Before Tab moves the focus, every list has its stop: in the capture,
    // ahead of the dialog's own Tab (modalKeydown) and the browser's.
    onTabKey(e) {
        if (e.key === 'Tab' && !e.altKey && !e.ctrlKey && !e.metaKey) RowOpen.roveAll();
    },

    // On the row itself: Enter opens it, Up and Down select the row above
    // or below, Home and End the first or the last; the keys of a control
    // inside the row are that control's.
    onKeydown(e) {
        if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        const row = e.target && e.target.tagName === 'TR' ? RowOpen.row(e.target) : null;
        if (!row || !RowOpen.opens(row)) return;
        if (e.key === 'Enter') {
            e.preventDefault();
            RowOpen.open(row);
            return;
        }
        const body = row.parentElement;
        const to = {
            ArrowDown: () => RowOpen._from(row.nextElementSibling, 'nextElementSibling'),
            ArrowUp: () => RowOpen._from(row.previousElementSibling, 'previousElementSibling'),
            Home: () => RowOpen._from(body.firstElementChild, 'nextElementSibling'),
            End: () => RowOpen._from(body.lastElementChild, 'previousElementSibling'),
        }[e.key];
        if (!to) return;
        e.preventDefault();  // the keys move the selection, not the page
        RowOpen.select(to() || row, true, true);  // at an end, the row stays
    },

    init() {
        if (typeof document === 'undefined' || !document.addEventListener) return;
        document.addEventListener('keydown', RowOpen.onTabKey, true);
        document.addEventListener('mousedown', RowOpen.onMouseDown, true);
        document.addEventListener('click', RowOpen.onClick);
        document.addEventListener('focusin', RowOpen.onFocusIn);
        document.addEventListener('dblclick', RowOpen.onDblClick);
        document.addEventListener('keydown', RowOpen.onKeydown);
    },
};

RowOpen.init();
