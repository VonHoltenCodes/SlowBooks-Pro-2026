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
 * A click on such a row selects it, and moves the focus nowhere: Tab after
 * the click goes on from the point clicked, as it did before there was a
 * selection. Enter opens the selected row, and the Up and Down arrows move
 * the selection to the row above or below; that row, chosen by the
 * keyboard, takes the focus (it is no Tab stop, and Tab from it goes on to
 * its own controls). A click or a focus anywhere else ends the selection.
 * A row that opens on a single click keeps doing so; its two clicks are
 * the double-click.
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

    // The row selected, or null; never one a redraw has taken away.
    selected: null,

    current() {
        const row = RowOpen.selected;
        if (row && row.isConnected === false) RowOpen.clear();
        return RowOpen.selected;
    },

    clear() {
        const row = RowOpen.selected;
        RowOpen.selected = null;
        if (!row) return;
        row.classList.remove('row-selected');
        RowOpen._unfocus(row);
    },

    // The row is focusable only while the keyboard has it there: left
    // focusable, a later click on it would put the focus on the row and
    // start Tab from the row's first control, not from the point clicked.
    _unfocus(row) {
        if (row.getAttribute('data-row-focus') === null) return;
        row.removeAttribute('data-row-focus');
        row.removeAttribute('tabindex');
    },

    // A press anywhere but on the selected row's plain cells ends the
    // selection (the click that follows may select another row). Before
    // the browser places the focus: the row stops being focusable, so the
    // press leaves the focus, and where Tab goes on from, as on any row.
    onMouseDown(e) {
        const row = RowOpen.row(e.target);
        if (row && row === RowOpen.selected && !RowOpen.onControl(e.target, row)) RowOpen._unfocus(row);
        else RowOpen.clear();
    },

    // A click on the row, off its controls, selects it.
    onClick(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) return;
        RowOpen.select(row, false);
    },

    // By the pointer the row is marked and the focus stays where the click
    // left it; by the keyboard (an arrow) the row takes the focus too.
    select(row, keyboard) {
        if (RowOpen.selected !== row) RowOpen.clear();
        RowOpen.selected = row;
        row.classList.add('row-selected');
        if (!keyboard || document.activeElement === row) return;
        if (!row.hasAttribute('tabindex')) {
            row.setAttribute('tabindex', '-1');
            row.setAttribute('data-row-focus', '');
        }
        try { row.focus({ focusVisible: true }); } catch (err) { /* not drawn */ }
    },

    // The focus on anything but the selected row, or what holds it (the
    // page, a dialog), ends the selection: Enter is that control's then.
    onFocusIn(e) {
        const row = RowOpen.selected;
        if (!row || e.target === row) return;
        if (e.target && e.target.contains && e.target.contains(row)) return;
        RowOpen.clear();
    },

    onFocusOut(e) {
        if (e.target && e.target === RowOpen.selected) RowOpen._unfocus(e.target);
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

    // Whether a key pressed on `target` is the selected row's: the row has
    // the focus, or nothing does (the key lands on the page, or on the
    // dialog the row is in), and no dialog lies over the row.
    _keyIsFor(row, target) {
        if (!target || !(target === row || (target.contains && target.contains(row)))) return false;
        const over = document.getElementById ? document.getElementById('modal-overlay') : null;
        return !over || over.classList.contains('hidden') || over.contains(row);
    },

    // Enter on the selected row opens it; Up and Down select its neighbor.
    onKeydown(e) {
        if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        if (e.key !== 'Enter' && e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
        const row = RowOpen.current();
        if (!row || !RowOpen._keyIsFor(row, e.target)) return;
        if (e.key === 'Enter') {
            if (!RowOpen.opens(row)) return;
            e.preventDefault();
            RowOpen.open(row);
            return;
        }
        const step = e.key === 'ArrowDown' ? 'nextElementSibling' : 'previousElementSibling';
        let next = row[step];
        while (next && !(RowOpen._usable(next) && RowOpen.opens(next))) next = next[step];
        e.preventDefault();  // the arrows move the selection, not the page
        RowOpen.select(next || row, true);
    },

    init() {
        if (typeof document === 'undefined' || !document.addEventListener) return;
        document.addEventListener('mousedown', RowOpen.onMouseDown, true);
        document.addEventListener('click', RowOpen.onClick);
        document.addEventListener('focusin', RowOpen.onFocusIn);
        document.addEventListener('focusout', RowOpen.onFocusOut);
        if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('hashchange', RowOpen.clear);
        document.addEventListener('dblclick', RowOpen.onDblClick);
        document.addEventListener('keydown', RowOpen.onKeydown);
    },
};

RowOpen.init();
