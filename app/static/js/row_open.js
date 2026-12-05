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
 * A click on such a row selects it: the row takes the focus (it is no Tab
 * stop, so Tab walks the page as before), the Up and Down arrows move to
 * the row above or below, and Enter opens the selected row. A row that
 * opens on a single click keeps doing so; its two clicks are the
 * double-click.
 *
 * One delegated set of handlers on the document, so a list drawn later,
 * on the page or in a dialog, needs no wiring of its own. A row can name
 * its opener outright with data-row-open on the control.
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

    // The control that opens the row: the one marked data-row-open, else
    // its View (Details, Open) button, else its Edit button. Never one
    // that is hidden or disabled, and never one in a table inside the row.
    opener(row) {
        if (!row || !row.querySelectorAll) return null;
        const own = [...row.querySelectorAll('button, a')]
            .filter(el => el.closest('tr') === row && RowOpen._usable(el));
        const marked = own.find(el => el.hasAttribute('data-row-open'));
        if (marked) return marked;
        const said = (el) => (el.textContent || '').replace(/\s+/g, ' ').trim();
        for (const label of RowOpen.LABELS) {
            const found = own.find(el => label.test(said(el)));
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

    // A click on the row, off its controls, selects it.
    onClick(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) return;
        RowOpen.select(row, false);
    },

    select(row, keyboard) {
        row.classList.add('row-open');
        if (!row.hasAttribute('tabindex')) row.setAttribute('tabindex', '-1');
        if (document.activeElement === row) return;
        try { row.focus(keyboard ? { focusVisible: true } : { preventScroll: true }); } catch (err) { /* not drawn */ }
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

    // Enter on the selected row opens it; Up and Down select its neighbor.
    onKeydown(e) {
        if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        const row = e.target;
        if (!row || row.tagName !== 'TR' || !row.classList || !row.classList.contains('row-open')) return;
        if (e.key === 'Enter') {
            if (!RowOpen.opens(row)) return;
            e.preventDefault();
            RowOpen.open(row);
            return;
        }
        if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
        const step = e.key === 'ArrowDown' ? 'nextElementSibling' : 'previousElementSibling';
        let next = row[step];
        while (next && !(RowOpen._usable(next) && RowOpen.opens(next))) next = next[step];
        e.preventDefault();  // the arrows move the selection, not the page
        if (next) RowOpen.select(next, true);
    },

    init() {
        if (typeof document === 'undefined' || !document.addEventListener) return;
        document.addEventListener('click', RowOpen.onClick);
        document.addEventListener('dblclick', RowOpen.onDblClick);
        document.addEventListener('keydown', RowOpen.onKeydown);
    },
};

RowOpen.init();
