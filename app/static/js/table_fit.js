/**
 * A list's row buttons are in view at every text size and window width
 * (#1682).
 *
 * A bank register at Text size 150% beside the sidebar, or any list in the
 * smallest window the desktop app opens (900 x 600), needs more width than
 * the window has left, and the last column, the row's buttons, was cut off
 * at the right edge with nothing to say there was more. Now a table with a
 * buttons column (its last heading is "Actions", th.actions, or its box is
 * marked data-row-buttons, as the register's is) is measured, and while it
 * is wider than its box it gives way a step at a time:
 *   1. tf-tight: the columns. The cells stand closer together, and in the
 *      register a long word in Payee, Memo or Category breaks and the entry
 *      row's boxes narrow;
 *   2. tf-fold: the buttons. A row with more than one gets them all in the
 *      shared More menu (rowMore, utils.js, #1647), in the same order; a
 *      row's only button stays, and so does a row that has a More already;
 *   3. tf-pinned: the table scrolls sideways under its buttons column,
 *      which is held at the right edge.
 * A record list with no buttons column (Job Cost Entries: its rows open on
 * a click) takes the first step only, and scrolls sideways past that.
 * A table that fits is left as it is. All three are screen only
 * (style.css, "A list's buttons stay in view"): nothing printed moves.
 *
 * Measured, not a width rule: a rule reads the window, and what is left for
 * the table depends on the text size, the sidebar, the fonts and the rows
 * (topbar_fit.js measures the bar for the same reasons). Measured again
 * when the box's width changes and when the list is drawn again, before the
 * next paint. A dialog's tables are not measured.
 */
const TableFit = {
    SPARE: 2,  // of the last cell's 10px of padding: a ring's halo takes 8
    STEPS: ['tf-tight', 'tf-fold', 'tf-pinned'],
    _seen: new WeakMap(),  // each box measured, and the width it was measured at
    _due: new Set(),
    _watch: null,
    _resize: null,

    // Whether the box's table ends in a column of row buttons
    _buttons(box) {
        return box.hasAttribute('data-row-buttons') || !!box.querySelector('thead th.actions:last-child');
    },

    // The boxes measured: those, and every record list's. A months grid with
    // its first column frozen has its own way to scroll.
    boxes() {
        return [...document.querySelectorAll('#page-content .table-container')].filter(box =>
            !box.classList.contains('table-container--frozen')
            && (box.classList.contains('list-scroll') || TableFit._buttons(box)));
    },

    // The row's last cell, where its buttons are (not one cell across the row)
    _cell(row) {
        const cell = row.lastElementChild;
        return cell && !cell.hasAttribute('colspan') ? cell : null;
    },

    // The More of a row with more than one button, made the first time its
    // list folds. An item has its button's call and marks, so what hides a
    // button from a sign-in (App.rolePass) hides the item, and an
    // unavailable one says why, as in every More.
    _more(cell) {
        if (cell.querySelector('[data-row-more]')) return;
        const buttons = [...cell.querySelectorAll('button, a.btn')];
        if (buttons.length < 2) return;
        const holder = document.createElement('div');
        holder.innerHTML = rowMore(buttons.map(b => rowMenuItem(b.innerHTML, '', {
            read: true,
            cls: b.classList.contains('btn-danger') ? 'btn-danger' : '',
            off: b.getAttribute('aria-disabled') === 'true' ? b.title : '',
        })));
        const more = holder.firstElementChild;
        more.setAttribute('data-tf-more', '');
        more.querySelectorAll('[role="menuitem"]').forEach((item, i) => {
            const b = buttons[i];
            for (const { name, value } of b.attributes) {
                if ((name.startsWith('data-') && name !== 'data-row-open') || name === 'aria-label'
                    || (name === 'title' && !item.title)) item.setAttribute(name, value);
            }
            // a call written on the button is the item's own; a link, or a
            // button wired by script, is pressed for it
            if (b.hasAttribute('onclick')) item.setAttribute('onclick', b.getAttribute('onclick'));
            else {
                item.removeAttribute('onclick');
                item.addEventListener('click', () => b.click());
            }
            const within = b.parentElement.closest('[data-write]');
            if (within && cell.contains(within)) item.setAttribute('data-write', '');
            if (b.disabled) item.disabled = true;
            if (b.closest('.hidden, [hidden]')) item.classList.add('hidden');
            b.classList.add('tf-away');
        });
        cell.appendChild(more);
        RowMore.prune(cell);
    },

    // A row button folded into More right now: still the row's own, so a
    // double-click on the row opens it by its Edit or View (row_open.js).
    folded(el) {
        return !!el.classList && el.classList.contains('tf-away') && !!el.closest('.tf-fold')
            && !el.closest('.hidden, [hidden]');
    },

    // The place of the keyboard when its button folds away, or comes back.
    _standIn(el) {
        const cell = el.closest('td');
        if (!cell) return null;
        return el.classList.contains('tf-away') ? cell.querySelector('.row-more-btn')
            : [...cell.querySelectorAll('.tf-away')].find(b => b.offsetParent) || null;
    },

    fit(box) {
        const table = box.querySelector('table');
        if (!table || !box.clientWidth) return;  // not drawn: measured once it is
        const at = document.activeElement;
        const mine = at && at !== document.body && box.contains(at);
        const scrolled = box.scrollLeft;
        box.classList.remove(...TableFit.STEPS);
        for (const step of TableFit._buttons(box) ? TableFit.STEPS : ['tf-tight']) {
            // a pixel or two of the last cell's own padding past the edge:
            // its buttons and their rings are whole, the list is left as it is
            const spare = step === 'tf-tight' ? TableFit.SPARE : 0;
            if (box.scrollWidth <= box.clientWidth + spare) break;
            if (step === 'tf-fold') {
                for (const row of table.querySelectorAll('tbody > tr, tfoot > tr')) {
                    const cell = TableFit._cell(row);
                    if (cell) TableFit._more(cell);
                }
            }
            box.classList.add(step);
        }
        if (box.scrollLeft !== scrolled) box.scrollLeft = scrolled;
        TableFit._seen.set(box, box.clientWidth);
        if (!mine) return;
        const to = at.offsetParent ? at : TableFit._standIn(at);
        if (to && to !== document.activeElement) to.focus({ preventScroll: true });
    },

    // Before the next paint, once, whatever changed
    _soon(box) {
        if (!TableFit._due.size) {
            requestAnimationFrame(() => {
                const due = [...TableFit._due];
                TableFit._due.clear();
                due.forEach(b => { if (b.isConnected) TableFit.fit(b); });
                if (TableFit._watch) TableFit._watch.takeRecords();  // our own changes, not news
            });
        }
        TableFit._due.add(box);
    },

    // The keyboard's stop in a table with its buttons column held: clear of
    // the column and its shadow, its halo too (App.revealInTable has brought
    // it into the box).
    clearPinned(box, el) {
        if (!box.classList.contains('tf-pinned')) return;
        const cell = el.closest('td, th');
        const row = cell && cell.parentElement;
        if (!row || cell === row.lastElementChild) return;
        const head = box.querySelector('thead th:last-child');
        if (!head) return;
        const past = el.getBoundingClientRect().right + 16 - head.getBoundingClientRect().left;
        if (past > 0) box.scrollLeft += past * (box.offsetWidth / box.getBoundingClientRect().width);
    },

    // What a change on the page asks for: a box not seen before, or one
    // whose rows were drawn again, is measured. A change inside one cell (a
    // line marked cleared) is not, unless it made the table too wide: a
    // register of thousands of rows takes seconds to lay out at each step.
    // Buttons drawn again in the last cell get their More again.
    _changed(records) {
        const drawn = records.filter(r => {
            const cell = r.target.closest && r.target.closest('td, th');
            if (!cell) return true;
            const more = cell.querySelector('[data-tf-more]');
            if (!more || more.contains(r.target)
                || !cell.querySelector('button:not(.tf-away):not(.row-more-btn):not(.row-more-item)')) return false;
            more.remove();
            return true;
        });
        for (const box of TableFit.boxes()) {
            if (!TableFit._seen.has(box)) {
                TableFit._seen.set(box, null);
                if (TableFit._resize) TableFit._resize.observe(box);
                TableFit._soon(box);
            } else if (drawn.some(r => box.contains(r.target)) || (records.some(r => box.contains(r.target))
                && !box.classList.contains('tf-pinned') && box.scrollWidth > box.clientWidth + TableFit.SPARE)) {
                TableFit._soon(box);
            }
        }
    },

    init() {
        const page = document.getElementById('page-content');
        if (!page || typeof MutationObserver !== 'function') return;
        if (typeof ResizeObserver === 'function') {
            TableFit._resize = new ResizeObserver(entries => entries.forEach(({ target }) => {
                if (target.clientWidth !== TableFit._seen.get(target)) TableFit._soon(target);
            }));
        }
        TableFit._watch = new MutationObserver(TableFit._changed);
        TableFit._watch.observe(page, { childList: true, subtree: true });
        if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => TableFit.boxes().forEach(TableFit._soon));
        TableFit._changed([]);
    },
};
if (typeof window !== 'undefined') window.TableFit = TableFit;
if (typeof document !== 'undefined' && typeof document.getElementById === 'function') TableFit.init();
