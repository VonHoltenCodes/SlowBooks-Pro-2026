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
 * row, or its first row that opens while none is (tabindex 0, the row that
 * was the stop -1). Tab reaches it and selects it; Up and Down move the
 * selection and the stop to the row above or below, Home and End to the
 * first and the last; Enter opens the row as a double-click does. Tab from
 * the row goes on into the row's own buttons and on through the list as
 * before. A click on the row, off its controls, selects it and leaves the
 * focus where a click on a row's words always left it, so Tab after the
 * click goes on from the point clicked (2.22.0); until the focus or a press
 * goes elsewhere, the keys pressed on the page are the clicked row's, and
 * an arrow, Home or End gives the row it chose the focus. A list keeps its
 * selected row while the focus is elsewhere, until another of its rows is
 * selected or the list is drawn again; the keys are the row's only while
 * the row itself, or the page it was clicked on, has them. The stop is set
 * again before every Tab, so a list drawn, filtered or hidden since needs
 * nothing of its own. A row that opens on a single click keeps doing so,
 * is no stop, and its two clicks are the double-click.
 *
 * A Tab touches one or two rows of a list, not every row (#663's rule: a
 * key that rewrote every row's tabindex took 134 ms at 15,000 rows). Each
 * list keeps its stop and its selected row, and a list nothing has changed
 * in since its stop was found (a MutationObserver says what changed) is
 * not read again: a long report whose rows open nothing is walked once,
 * not on every Tab.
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
        // a button folded into the row's More (#1682) is the row's still
        if (typeof TableFit !== 'undefined' && TableFit.folded(el)) return true;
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

    // Each list's selected row, its Tab stop, and the lists whose stop is
    // known: nothing in them has changed since it was found.
    _sel: new WeakMap(),
    _stops: new WeakMap(),
    _known: new WeakSet(),
    _watch: null,

    // The row selected in `body`'s list: a list keeps its own, until
    // another of its rows is selected or the list is drawn again.
    selectedIn(body) {
        const row = body ? RowOpen._sel.get(body) : null;
        return row && row.parentElement === body && row.classList.contains('row-selected') ? row : null;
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
    // first row that opens where none is (tabindex 0); the row that was the
    // stop is -1 (data-row-tab marks a tabindex this file set, so no other
    // is touched). Done before every Tab, so the stop is there for the
    // browser's Tab and the dialog's alike, whatever was drawn, filtered or
    // hidden since. A list nothing has changed in keeps the stop it had,
    // unread; otherwise the walk stops at the first row that opens.
    rove(body) {
        if (!body || !body.children) return null;
        const was = RowOpen._stops.get(body) || null;
        let stop;
        if (RowOpen._known.has(body) && (!was || was.parentElement === body)) {
            stop = was;
        } else {
            const chosen = RowOpen.selectedIn(body);
            stop = chosen && RowOpen.opens(chosen) ? chosen
                : RowOpen._from(body.firstElementChild, 'nextElementSibling');
        }
        if (was && was !== stop && was.parentElement === body) RowOpen._tab(was, '-1');
        if (stop) RowOpen._tab(stop, '0');
        RowOpen._stops.set(body, stop);
        if (RowOpen._watch) RowOpen._known.add(body);
        return stop;
    },

    // What changed since the last look: a list with a change in it (a row
    // drawn, hidden, a button's word or its class) is read again.
    _changed(records) {
        for (const rec of records) {
            const t = rec.target;
            const el = t && t.closest ? t : t && t.parentElement;
            const body = el && el.closest ? el.closest('tbody') : null;
            if (body) RowOpen._known.delete(body);
        }
    },

    _tab(row, value) {
        if (row.getAttribute('data-row-tab') === value && row.getAttribute('tabindex') === value) return;
        row.setAttribute('data-row-tab', value);
        row.setAttribute('tabindex', value);
    },

    // Every list drawn on the page and in a dialog.
    roveAll() {
        if (typeof document === 'undefined' || !document.querySelectorAll) return;
        if (RowOpen._watch) RowOpen._changed(RowOpen._watch.takeRecords());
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
        RowOpen._sel.set(body, row);
        RowOpen._known.delete(body);
        RowOpen.rove(body);
        if (!focus || document.activeElement === row) return;
        try { row.focus({ focusVisible: !!keyboard }); } catch (err) { /* not drawn */ }
    },

    // The row a click selected last: the keys pressed on the page are its
    // own, until the focus or a press goes elsewhere.
    _clicked: null,
    // The row under a press, not focusable until the press is over.
    _pressed: null,

    // A press on the row, off its controls, selects it before the browser
    // places the focus, and takes the row's tabindex away for the press:
    // the press leaves the focus where a press on a row's words always
    // has, and Tab goes on from the point clicked (2.22.0). The release
    // gives the row its stop back.
    onMouseDown(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) {
            RowOpen._clicked = null;
            return;
        }
        RowOpen.select(row, false, false);
        RowOpen._clicked = row;
        if (row.hasAttribute('tabindex')) {
            row.removeAttribute('tabindex');
            RowOpen._pressed = row;
        }
    },

    onMouseUp() {
        const row = RowOpen._pressed;
        RowOpen._pressed = null;
        if (row && row.parentElement) RowOpen.rove(row.parentElement);
    },

    // A click on the row, off its controls, selects it (the press did, as
    // a rule) and leaves the focus where it is.
    onClick(e) {
        if (e.defaultPrevented || e.button) return;
        const row = RowOpen.row(e.target);
        if (!row || RowOpen.onControl(e.target, row) || !RowOpen.opens(row)) return;
        RowOpen.select(row, false, false);
        RowOpen._clicked = row;
    },

    // The focus on a row that opens (Tab to its list's stop) selects it.
    // The focus anywhere else leaves every list's selection as it is (the
    // row stays its list's Tab stop), and the keys are no longer the
    // clicked row's unless the focus is on what holds it (a dialog).
    onFocusIn(e) {
        const t = e.target;
        const clicked = RowOpen._clicked;
        if (clicked && t !== clicked && !(t && t.contains && t.contains(clicked))) RowOpen._clicked = null;
        const row = t && t.tagName === 'TR' ? RowOpen.row(t) : null;
        if (row && RowOpen.opens(row)) RowOpen.select(row, false, false);
    },

    // The clicked row, where a key pressed on `target` is its: the key
    // lands on the page, or on the dialog the row is in, the row is still
    // its list's selected row, and no dialog lies over it.
    _clickedFor(target) {
        const row = RowOpen._clicked;
        if (!row || !target || !target.contains || !target.contains(row)) return null;
        if (RowOpen.selectedIn(row.parentElement) !== row) return null;
        const over = document.getElementById ? document.getElementById('modal-overlay') : null;
        return !over || over.classList.contains('hidden') || over.contains(row) ? row : null;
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

    // On the row itself, or on the page after a click on the row: Enter
    // opens it, Up and Down select the row above or below, Home and End
    // the first or the last; the keys of a control are that control's.
    onKeydown(e) {
        if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        const row = (e.target && e.target.tagName === 'TR' ? RowOpen.row(e.target) : null)
            || RowOpen._clickedFor(e.target);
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
        document.addEventListener('mouseup', RowOpen.onMouseUp, true);
        document.addEventListener('click', RowOpen.onClick);
        document.addEventListener('focusin', RowOpen.onFocusIn);
        document.addEventListener('dblclick', RowOpen.onDblClick);
        document.addEventListener('keydown', RowOpen.onKeydown);
        if (typeof MutationObserver === 'function' && document.documentElement) {
            RowOpen._watch = new MutationObserver(RowOpen._changed);
            RowOpen._watch.observe(document.documentElement, {
                subtree: true, childList: true, characterData: true, attributes: true,
                attributeFilter: ['class', 'style', 'hidden', 'disabled', 'aria-disabled',
                    'onclick', 'data-row-open', 'open', 'href'],
            });
        }
    },
};

RowOpen.init();
