/**
 * Line order — move lines up and down, drag them, and insert one above or
 * below any line, on every document line grid (invoices, estimates, sales
 * receipts, credit memos, bills, vendor credits, purchase orders, recurring
 * invoices). Alt+Enter inserts a line below the line the keyboard is on,
 * Alt+Shift+Enter one above it (#1411; Option on a Mac); Alt+Shift+Up and
 * Alt+Shift+Down move that line up or down (#1458).
 *
 * A grid opts in with one call once its <tbody> is on the page:
 *
 *   LineOrder.attach('#inv-lines', {
 *       add: () => InvoicesPage.addLine(),   // appends one blank row; given
 *                                            // the line it will go under
 *       changed: () => InvoicesPage.recalc(), // totals after a move/insert
 *       remove: true,  // a grid with no Remove line button of its own
 *   });
 *
 * The saved order is the order of the rows when the form is collected (each
 * grid sends line_order from its row position), so moving a row is all it
 * takes. Rows are told apart by their own data attribute, never by position,
 * so moving one does not disturb the grid's handlers.
 *
 * Every line form, attached here or not, removes a line through
 * LineOrder.removeLine: one rule for the names and for where the keyboard
 * goes (see "The one rule" below).
 *
 * A row marked data-line-part is not a line: it belongs to the line above it
 * (the nonprofit Split chooser). It has no place of its own, takes no
 * controls, travels with its line when the line moves and goes when the line
 * is removed.
 */
const LineOrder = {
    _opts: new WeakMap(),

    // Make a grid's rows movable. Rows added later get their controls too.
    attach(tbody, opts = {}) {
        if (typeof tbody === 'string') tbody = document.querySelector(tbody);
        if (!tbody || LineOrder._opts.has(tbody)) return;
        LineOrder._opts.set(tbody, opts);
        const head = tbody.closest && tbody.closest('table')?.tHead?.rows[0];
        if (head && !head.querySelector('.col-order')) {
            head.insertAdjacentHTML('beforeend', '<th scope="col" class="col-order" aria-label="Order"></th>');
        }
        tbody.addEventListener('click', (e) => LineOrder._click(tbody, e));
        tbody.addEventListener('dragstart', (e) => LineOrder._dragStart(tbody, e));
        tbody.addEventListener('dragover', (e) => LineOrder._dragOver(tbody, e));
        tbody.addEventListener('drop', (e) => LineOrder._drop(tbody, e));
        tbody.addEventListener('dragend', () => LineOrder._dragEnd(tbody));
        if (typeof MutationObserver !== 'undefined') {
            new MutationObserver(() => LineOrder.refresh(tbody)).observe(tbody, { childList: true });
        }
        LineOrder.refresh(tbody);
    },

    // A grid's lines, in order: its rows but the ones that belong to a line.
    rows(tbody) {
        return Array.from((tbody && tbody.children) || []).filter(r => r.tagName === 'TR' && !LineOrder._isPart(r));
    },

    _isPart(row) {
        return !!(row && row.hasAttribute && row.hasAttribute('data-line-part'));
    },

    // The rows that belong to a line: the marked rows right under it.
    _parts(row) {
        const parts = [];
        for (let r = row.nextElementSibling; LineOrder._isPart(r); r = r.nextElementSibling) parts.push(r);
        return parts;
    },

    // The line a row is, or belongs to.
    lineOf(row) {
        while (LineOrder._isPart(row) && row.previousElementSibling) row = row.previousElementSibling;
        return row;
    },

    // Give every line its controls and set which arrows are available.
    refresh(tbody) {
        const rows = LineOrder.rows(tbody);
        rows.forEach((row, i) => {
            if (!row.querySelector('.line-order-cell')) {
                row.insertAdjacentHTML('beforeend', LineOrder.cellHtml((LineOrder._opts.get(tbody) || {}).remove));
            }
            const up = row.querySelector('[data-line-order="up"]');
            const down = row.querySelector('[data-line-order="down"]');
            if (up) up.disabled = i === 0;
            if (down) down.disabled = i === rows.length - 1;
            // the insert buttons say which line they insert next to (#1411),
            // the way a line's fields say theirs ("Rate, line 2")
            for (const [what, words] of [['insert-above', 'Insert line above'], ['insert', 'Insert line below']]) {
                const b = row.querySelector(`[data-line-order="${what}"]`);
                if (b) b.setAttribute('aria-label', `${words}, line ${i + 1}`);
            }
        });
    },

    // The insert keys (#1411): Alt+Enter below the line, Alt+Shift+Enter
    // above it; Option on a Mac. As a person reads them, and as
    // aria-keyshortcuts spells them.
    insertKeys() {
        const mac = typeof App !== 'undefined' && App && typeof App.isMac === 'function' && App.isMac();
        return {
            below: { text: mac ? '\u2325Return' : 'Alt+Enter', aria: 'Alt+Enter' },
            above: { text: mac ? '\u2325\u21e7Return' : 'Alt+Shift+Enter', aria: 'Alt+Shift+Enter' },
        };
    },

    // The move keys (#1458), beside the insert keys: Alt+Shift+Up moves
    // the line the keyboard is on up one place, Alt+Shift+Down down one;
    // Option on a Mac.
    moveKeys() {
        const mac = typeof App !== 'undefined' && App && typeof App.isMac === 'function' && App.isMac();
        return {
            up: { text: mac ? '\u2325\u21e7\u2191' : 'Alt+Shift+\u2191', aria: 'Alt+Shift+ArrowUp' },
            down: { text: mac ? '\u2325\u21e7\u2193' : 'Alt+Shift+\u2193', aria: 'Alt+Shift+ArrowDown' },
        };
    },

    // The insert buttons carry their keys (#1411) and data-write: a
    // read-only sign-in is offered no way to add a line (App.hideWriteControls).
    // The move buttons carry theirs (#1458).
    cellHtml(remove = false) {
        const keys = LineOrder.insertKeys();
        const moves = LineOrder.moveKeys();
        return `<td class="line-order-cell"><span class="line-order-controls">
            <span class="line-order-handle" draggable="true" data-line-order="drag" title="Drag to move this line" aria-hidden="true"></span>
            <button type="button" class="btn btn-sm btn-secondary" data-line-order="up" aria-label="Move line up" aria-keyshortcuts="${moves.up.aria}" title="Move line up (${moves.up.text})">&#9650;</button>
            <button type="button" class="btn btn-sm btn-secondary" data-line-order="down" aria-label="Move line down" aria-keyshortcuts="${moves.down.aria}" title="Move line down (${moves.down.text})">&#9660;</button>
            <button type="button" class="btn btn-sm btn-secondary line-order-insert" data-write data-line-order="insert-above" aria-label="Insert line above" aria-keyshortcuts="${keys.above.aria}" title="Insert line above (${keys.above.text})"><span aria-hidden="true">+&#8593;</span></button>
            <button type="button" class="btn btn-sm btn-secondary line-order-insert" data-write data-line-order="insert" aria-label="Insert line below" aria-keyshortcuts="${keys.below.aria}" title="Insert line below (${keys.below.text})"><span aria-hidden="true">+&#8595;</span></button>${remove ? `
            <button type="button" class="btn btn-sm btn-danger" data-line-order="remove" aria-label="Remove line" title="Remove line">X</button>` : ''}
        </span></td>`;
    },

    // Swap a line with its neighbour, each with the rows that belong to it;
    // false at the ends.
    moveRow(row, dir) {
        const parent = row.parentNode;
        const rows = LineOrder.rows(parent);
        const other = rows[rows.indexOf(row) + (dir < 0 ? -1 : 1)];
        if (!other) return false;
        // the lower of the two goes above the upper
        const [mover, ref] = dir < 0 ? [row, other] : [other, row];
        [mover, ...LineOrder._parts(mover)].forEach(r => parent.insertBefore(r, ref));
        return true;
    },

    // Take a line out, with the rows that belong to it (NEW-278: the
    // purchase order's form had no way to); returns the line that takes its
    // place: the one below, else above.
    removeRow(row) {
        const parent = row.parentNode;
        const rows = LineOrder.rows(parent);
        const at = rows.indexOf(row);
        const next = rows[at + 1] || rows[at - 1] || null;
        [...LineOrder._parts(row), row].forEach(r => parent.removeChild(r));
        return next;
    },

    // Put a line before or after another (the drop), with the rows that
    // belong to it. A drop on a row that belongs to a line lands after
    // that line.
    moveNextTo(row, target, after) {
        if (LineOrder._isPart(target)) { target = LineOrder.lineOf(target); after = true; }
        if (row === target) return false;
        const parent = row.parentNode;
        const group = [row, ...LineOrder._parts(row)];
        let ref = target;
        if (after) {
            const under = LineOrder._parts(target);
            ref = (under.length ? under[under.length - 1] : target).nextElementSibling;
        }
        if (group.includes(ref)) ref = group[group.length - 1].nextElementSibling;
        group.forEach(r => parent.insertBefore(r, ref));
        return true;
    },

    // Add a blank row with the grid's own add function, then slot it under
    // `row`. The add function is handed `row`, for a grid whose new line
    // starts from the line above it (Bill Quick Entry's class).
    insertBelow(tbody, row) {
        const opts = LineOrder._opts.get(tbody) || {};
        if (!opts.add) return null;
        opts.add(row);
        const fresh = tbody.lastElementChild;
        if (!fresh || fresh === row) return null;
        // under the line and the rows that belong to it
        const parts = LineOrder._parts(row);
        const under = (parts.length ? parts[parts.length - 1] : row).nextElementSibling;
        if (under !== fresh) tbody.insertBefore(fresh, under);
        return fresh;
    },

    // Add a blank row with the grid's own add function, then slot it above
    // `row` (#1411). The add function is handed the line the new one goes
    // under (the one above `row`), or `row` itself at the top, so Bill Quick
    // Entry's new line takes a neighbour's class.
    insertAbove(tbody, row) {
        const opts = LineOrder._opts.get(tbody) || {};
        if (!opts.add) return null;
        const rows = LineOrder.rows(tbody);
        opts.add(rows[rows.indexOf(row) - 1] || row);
        const fresh = tbody.lastElementChild;
        if (!fresh || fresh === row) return null;
        if (fresh.nextElementSibling !== row) tbody.insertBefore(fresh, row);
        return fresh;
    },

    // An insert, from its button or its key: the blank line goes in, the
    // lines are named by their places again, the totals follow, and the
    // keyboard goes to the new line's first field.
    insert(tbody, row, above) {
        const fresh = above ? LineOrder.insertAbove(tbody, row) : LineOrder.insertBelow(tbody, row);
        LineOrder._changed(tbody);
        LineOrder.focusFirst(fresh);
        return fresh;
    },

    // The insert keys, from any control on a line of an attached grid. A key
    // does what the line's button does, and only where that button can be
    // pressed: never on a read-only sign-in's or a locked document's lines,
    // whose buttons are hidden or disabled. The amount calculator's tape
    // keeps its own keys, and so does anything else open on the line (a
    // Split chooser's button). A line's type-ahead picker is the exception
    // (#1486): a click in it opens its list, and the keys did nothing from
    // it after a click; its list has no Alt+Enter of its own, so the list
    // closes as Tab closes it (the highlighted name taken, else the box goes
    // back to what was chosen), and the line goes in.
    onKey(e) {
        if (LineOrder._isMoveKey(e)) return LineOrder.onMoveKey(e);
        if (!e || !LineOrder._isEnter(e) || !e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return false;
        if (e.defaultPrevented) return false;
        const el = e.target;
        if (!el || !el.closest) return false;
        if (typeof QuickMath !== 'undefined' && QuickMath && QuickMath._open && el === QuickMath._open.input) return false;
        const list = LineOrder._openList(el);
        if (!list && el.getAttribute && el.getAttribute('aria-expanded') === 'true') return false;
        const tr = el.closest('tr');
        const tbody = tr && tr.parentNode;
        if (!tbody || !LineOrder._opts.has(tbody)) return false;
        const row = LineOrder.lineOf(tr);
        const btn = row.querySelector(`[data-line-order="${e.shiftKey ? 'insert-above' : 'insert'}"]`);
        if (!btn || btn.disabled || btn.offsetParent === null) return false;
        e.preventDefault();
        e.stopPropagation();
        if (e.repeat) return true;
        if (list) LineOrder._closeList(list);
        LineOrder.insert(tbody, row, e.shiftKey);
        return true;
    },

    // Alt+Shift+Up or Alt+Shift+Down (#1458): the arrow by the key it is as
    // well as by what it reports, as Return is read below.
    _isMoveKey(e) {
        if (!e || !e.altKey || !e.shiftKey || e.ctrlKey || e.metaKey || e.isComposing) return false;
        return LineOrder._moveDir(e) !== 0;
    },

    _moveDir(e) {
        if (e.key === 'ArrowUp' || e.code === 'ArrowUp') return -1;
        if (e.key === 'ArrowDown' || e.code === 'ArrowDown') return 1;
        return 0;
    },

    // The move keys (#1458), from any control on a line of an attached grid:
    // they do what the line's Move line up or Move line down button does,
    // and only where that button can be pressed (not at the ends, not on a
    // locked document's lines). The keyboard stays on the control it was
    // on, which goes with its line and is named by the line's new place, so
    // a screen reader hears the new place as the keyboard lands on it, the
    // way it hears an inserted line's first field ("Rate, line 2"). An open
    // picker list closes first, as for the insert keys; the amount
    // calculator's tape keeps its own keys.
    onMoveKey(e) {
        if (e.defaultPrevented) return false;
        const el = e.target;
        if (!el || !el.closest) return false;
        if (typeof QuickMath !== 'undefined' && QuickMath && QuickMath._open && el === QuickMath._open.input) return false;
        const list = LineOrder._openList(el);
        if (!list && el.getAttribute && el.getAttribute('aria-expanded') === 'true') return false;
        const tr = el.closest('tr');
        const tbody = tr && tr.parentNode;
        if (!tbody || !LineOrder._opts.has(tbody)) return false;
        const dir = LineOrder._moveDir(e);
        const row = LineOrder.lineOf(tr);
        const btn = row.querySelector(`[data-line-order="${dir < 0 ? 'up' : 'down'}"]`);
        if (!btn || btn.disabled || btn.offsetParent === null) return false;
        e.preventDefault();
        e.stopPropagation();
        if (list) LineOrder._closeList(list);
        LineOrder.moveByKey(tbody, row, dir, el);
        return true;
    },

    // Move a line one place by its key, the keyboard staying on `control`
    // (#1458). The line itself is what moves, so the control is taken out
    // and put back and the keyboard is placed on it again; a screen reader
    // reads its name, now with the line's new number.
    moveByKey(tbody, row, dir, control) {
        const rows = LineOrder.rows(tbody);
        const other = rows[rows.indexOf(row) + (dir < 0 ? -1 : 1)];
        if (!other || !LineOrder.moveNextTo(row, other, dir > 0)) return false;
        LineOrder._changed(tbody);
        if (control && control.isConnected && !control.disabled) {
            if (document.activeElement === control) control.blur();
            control.focus();
        }
        return true;
    },

    // The Return key, by the key it is (e.code) as well as by what it types
    // (e.key): with Option and Shift held on a Mac, what a key types is the
    // keyboard layout's to say, and the key itself is the same key.
    _isEnter(e) {
        return e.key === 'Enter' || e.code === 'Enter' || e.code === 'NumpadEnter';
    },

    // The type-ahead picker (combobox.js) whose list is open from `el`, if any
    _openList(el) {
        if (typeof Combobox === 'undefined' || !Combobox || !Combobox._open) return null;
        const open = Combobox._open;
        return open.box === el && typeof open._accept === 'function' ? open : null;
    },

    _closeList(list) {
        if (list.active >= 0) list._accept(list.shown[list.active]);
        else list._revert();
    },

    // The keyboard goes to the new row's first control. A picker's <select>
    // becomes a type-ahead box a moment after the row lands (combobox.js
    // re-parents it, which drops any focus it had), so the focus is placed
    // once that pass is over, on the box when there is one (W-53).
    focusFirst(row) {
        if (!row) return;
        setTimeout(() => {
            const first = row.querySelector('input:not([type=hidden]), select:not(.cbx-select), textarea');
            if (first && !first.disabled) first.focus();
        }, 0);
    },

    // ---- The one rule for every line form --------------------------------
    // After ANY change to the set or the order of a grid's lines (insert,
    // remove, move, drop), every line's fields and buttons are named by
    // their current place; and after Remove line the keyboard goes to the
    // same control on the line that took its place, else on the line before,
    // else to the form's Add line control: never to the document body.
    // LineOrder's own buttons come here, and so does every form with a
    // Remove line button of its own (removeLine below).

    // Name every line by where it is now. A field the page named from its
    // column and its line ("Rate, line 2") is renamed by nameFields; a name
    // a form wrote itself with the place at its start or end ("Line 2 memo",
    // "Remove line 2") has the number put right here.
    renumber(tbody) {
        if (!tbody || !tbody.children) return;
        if (typeof nameFields === 'function') nameFields(tbody);
        LineOrder.rows(tbody).forEach((row, i) => {
            if (!row.querySelectorAll) return;
            row.querySelectorAll('[aria-label]:not([data-line-name])').forEach(el => {
                const was = el.getAttribute('aria-label');
                const now = was.replace(/^(line) \d+\b/i, `$1 ${i + 1}`).replace(/\b(line) \d+$/i, `$1 ${i + 1}`);
                if (now !== was) el.setAttribute('aria-label', now);
            });
        });
    },

    // The lines changed: arrows, names, then the form's own totals (the
    // grid's `changed`, or the one a form hands in with its Remove line).
    _changed(tbody, changed) {
        if (LineOrder._opts.has(tbody)) LineOrder.refresh(tbody);
        LineOrder.renumber(tbody);
        const then = changed || (LineOrder._opts.get(tbody) || {}).changed;
        if (then) then();
    },

    // Remove line, for every line form. `from` is the pressed button (or
    // the row); `changed` is the form's recalc where the grid is not
    // attached with one. False when there was no row to take out.
    removeLine(from, changed) {
        const row = from && from.closest ? from.closest('tr') : null;
        const tbody = row && row.parentNode;
        if (!tbody) return false;
        const pressed = from !== row ? from
            : Array.from(row.querySelectorAll('button')).find(b => /^Remove\b/.test(b.getAttribute('aria-label') || ''));
        const like = LineOrder._like(pressed);
        const at = LineOrder.rows(tbody).indexOf(row);
        LineOrder.removeRow(row);
        LineOrder._changed(tbody, changed);
        LineOrder._focusAfterRemove(tbody, at, like);
        return true;
    },

    // What tells a control apart on its row: LineOrder's own mark, else its
    // name without the place, else the column it sits in.
    _like(control) {
        if (!control || !control.getAttribute) return null;
        const cell = control.closest('td');
        return {
            what: control.dataset ? control.dataset.lineOrder : '',
            name: LineOrder._nameKey(control),
            tag: control.tagName,
            cell: cell ? cell.cellIndex : -1,
        };
    },

    _nameKey(el) {
        return (el.getAttribute('aria-label') || '').replace(/\d+/g, '').replace(/\s+/g, ' ').trim();
    },

    _twin(row, like) {
        if (!row || !like) return null;
        if (like.what) return row.querySelector(`[data-line-order="${like.what}"]`);
        const controls = Array.from(row.querySelectorAll('button, input:not([type=hidden]), select, textarea'));
        const named = like.name && controls.find(c => c.tagName === like.tag && LineOrder._nameKey(c) === like.name);
        if (named) return named;
        const cell = like.cell >= 0 ? row.cells[like.cell] : null;
        return (cell && controls.find(c => c.tagName === like.tag && cell.contains(c))) || null;
    },

    _takes(el) {
        if (!el || el.disabled || el.offsetParent === null) return false;
        el.focus();
        return document.activeElement === el;
    },

    // The form's Add line control: the nearest button around the grid that
    // adds a line to it (marked data-line-add, or calling the form's
    // add-line function), the one after the table before any other.
    addControl(tbody) {
        const table = tbody.closest('table');
        const adds = b => !b.disabled && b.offsetParent !== null && !b.closest('tbody')
            && (b.hasAttribute('data-line-add') || /add\w*line\w*\(/i.test(b.getAttribute('onclick') || ''));
        for (let box = table && table.parentNode; box && box.querySelectorAll; box = box.parentNode) {
            const found = Array.from(box.querySelectorAll('button')).filter(adds);
            if (found.length) {
                return found.find(b => table.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) || found[0];
            }
        }
        return null;
    },

    _focusAfterRemove(tbody, at, like) {
        const rows = LineOrder.rows(tbody);
        if (LineOrder._takes(LineOrder._twin(rows[at], like))) return;
        if (at > 0 && LineOrder._takes(LineOrder._twin(rows[at - 1], like))) return;
        if (LineOrder._takes(LineOrder.addControl(tbody))) return;
        // a form with no Add line in reach: its first open control, so the
        // keyboard still stays inside the form
        const form = tbody.closest('form, .modal, [role="dialog"]');
        const first = form && Array.from(form.querySelectorAll('input:not([type=hidden]), select, textarea, button'))
            .find(el => !el.disabled && el.offsetParent !== null && el.tabIndex >= 0);
        if (first) first.focus();
    },

    // A copy of a line, to stand as a line of its own. A type-ahead picker
    // in the copy is put back to its plain select (the copied box is tied
    // to nothing and would keep the old line's name; the page gives the
    // select a box of its own once the row lands), and each select keeps
    // the choice the line had, which a copy alone drops.
    cloneRow(row) {
        const clone = row.cloneNode(true);
        clone.querySelectorAll('.cbx').forEach(wrap => {
            const sel = wrap.querySelector('select');
            if (!sel) { wrap.remove(); return; }
            sel.classList.remove('cbx-select');
            sel.removeAttribute('aria-hidden');
            sel.removeAttribute('tabindex');
            wrap.replaceWith(sel);
        });
        const copies = clone.querySelectorAll('select');
        row.querySelectorAll('select').forEach((sel, k) => { if (copies[k]) copies[k].value = sel.value; });
        return clone;
    },

    // One line becomes several (a split): the new lines take its place,
    // under the one rule. Every line is named by its place again, and a
    // keyboard that was on the line, or was left nowhere when the control
    // that asked for this went away, goes to `control`'s like on the first
    // new line (else that line's first field): never to the document body.
    replaceRow(row, fresh, changed, control) {
        const tbody = row && row.parentNode;
        if (!tbody || !fresh || !fresh.length) return false;
        const active = document.activeElement;
        const lost = !active || active === document.body || active === document.documentElement
            || !active.isConnected || row.contains(active)
            || LineOrder._parts(row).some(p => p.contains(active));
        const like = LineOrder._like(control);
        LineOrder._parts(row).forEach(p => tbody.removeChild(p));
        fresh.forEach(r => tbody.insertBefore(r, row));
        tbody.removeChild(row);
        LineOrder._changed(tbody, changed);
        if (lost && !LineOrder._takes(LineOrder._twin(fresh[0], like))) {
            const first = Array.from(fresh[0].querySelectorAll('input:not([type=hidden]), select, textarea, button'))
                .find(el => !el.disabled && el.offsetParent !== null && el.tabIndex >= 0);
            if (first) first.focus();
        }
        return true;
    },

    _click(tbody, e) {
        const btn = e.target.closest && e.target.closest('[data-line-order]');
        if (!btn || btn.disabled) return;
        const row = LineOrder.lineOf(btn.closest('tr'));
        const what = btn.dataset.lineOrder;
        if (what === 'insert' || what === 'insert-above') {
            LineOrder.insert(tbody, row, what === 'insert-above');
        } else if (what === 'remove') {
            LineOrder.removeLine(btn);
        } else if (what === 'up' || what === 'down') {
            if (!LineOrder.moveRow(row, what === 'up' ? -1 : 1)) return;
            LineOrder._changed(tbody);
            // keep the keyboard on the moved row: the same arrow, or the other at the end
            const same = row.querySelector(`[data-line-order="${what}"]`);
            const other = row.querySelector(`[data-line-order="${what === 'up' ? 'down' : 'up'}"]`);
            (same && !same.disabled ? same : other)?.focus();
        }
    },

    // Mouse drag: only the handle starts one, so selecting text in a box still works.
    _dragStart(tbody, e) {
        const handle = e.target.closest && e.target.closest('[data-line-order="drag"]');
        if (!handle) return;
        const row = handle.closest('tr');
        LineOrder._dragging = row;
        row.classList.add('line-order-dragging');
        if (e.dataTransfer) {
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', 'line');
            if (e.dataTransfer.setDragImage) e.dataTransfer.setDragImage(row, 10, 10);
        }
    },

    _dragOver(tbody, e) {
        if (!LineOrder._dragging) return;
        e.preventDefault();
        const target = e.target.closest && e.target.closest('tr');
        Array.from(tbody.children).forEach(r => r.classList.remove('line-order-over-top', 'line-order-over-bottom'));
        if (!target || LineOrder.lineOf(target) === LineOrder._dragging || target.parentNode !== tbody) return;
        target.classList.add(LineOrder._after(target, e) ? 'line-order-over-bottom' : 'line-order-over-top');
    },

    _drop(tbody, e) {
        const row = LineOrder._dragging;
        if (!row) return;
        e.preventDefault();
        const target = e.target.closest && e.target.closest('tr');
        if (target && target.parentNode === tbody && LineOrder.moveNextTo(row, target, LineOrder._after(target, e))) {
            LineOrder._changed(tbody);
        }
        LineOrder._dragEnd(tbody);
    },

    _dragEnd(tbody) {
        LineOrder._dragging = null;
        Array.from(tbody.children).forEach(r => r.classList.remove('line-order-dragging', 'line-order-over-top', 'line-order-over-bottom'));
    },

    // Whether the pointer is in the lower half of the row.
    _after(target, e) {
        const box = target.getBoundingClientRect();
        return e.clientY > box.top + box.height / 2;
    },
};

// The insert keys (#1411) and the move keys (#1458), in the capture phase
// so a line's type-ahead picker does not take them first.
if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('keydown', (e) => LineOrder.onKey(e), true);
}

/**
 * Room to read a long description (#1411), on every line form whose
 * Description is a .line-desc box (the line grids above, Bill Quick Entry,
 * Enter Expense). The box stays a one-line box: Enter, Tab, the save keys
 * and what is saved and printed are as they were. While the box has the
 * keyboard and its words are wider than it, the whole text is shown under
 * it, wrapped to the column's width, and follows the typing; the row's
 * other fields stay level with it at the top of the row. The copy is for
 * the eye alone (a screen reader reads the box's value in full already),
 * and a click on it goes back to the box. A mouse press that takes the
 * keyboard elsewhere leaves the copy in place until the press is over, so
 * nothing moves under the pointer (#1485). A pointer resting on a box whose
 * words run past it gets them as the box's tooltip; the tooltip is taken
 * off once the box has the keyboard, so a screen reader does not hear the
 * text twice.
 */
const LineDesc = {
    SEL: 'input.line-desc',

    // Whether the box's words are wider than the box.
    overflows(box) {
        return !!box && !!box.value && box.scrollWidth > box.clientWidth + 1;
    },

    _fullOf(box) {
        const next = box && box.nextElementSibling;
        return next && next.classList && next.classList.contains('line-desc-full') ? next : null;
    },

    // Show, refresh or take away the whole text under a box with the keyboard.
    show(box) {
        if (!box || box.disabled) return;
        let full = LineDesc._fullOf(box);
        if (!LineDesc.overflows(box)) {
            if (full) LineDesc.hide(box);
            return;
        }
        if (!full) {
            full = document.createElement('div');
            full.className = 'line-desc-full';
            full.setAttribute('aria-hidden', 'true');
            // a click on the copy keeps the keyboard in the box
            full.addEventListener('mousedown', (ev) => { ev.preventDefault(); box.focus(); });
            box.insertAdjacentElement('afterend', full);
            const row = box.closest && box.closest('tr');
            if (row) row.classList.add('line-desc-open');
        }
        full.textContent = box.value;
    },

    // A mouse press under way (#1485). A press that takes the keyboard out
    // of the box (Insert line above on its line, Remove line, Split,
    // another field) moves the focus on mousedown; taking the copy away
    // then shrank the row, the button moved out from under the pointer, and
    // the release, and so the click, landed beside it. The copy now stays
    // until the press is over, its click included, and then goes, unless
    // the box has the keyboard again. Leaving the box from the keyboard
    // takes the copy away at once, as before.
    _pressing: false,
    _held: [],

    // The box lost the keyboard.
    leave(box) {
        if (!LineDesc._pressing) {
            LineDesc.hide(box);
            return;
        }
        if (!LineDesc._held.includes(box)) LineDesc._held.push(box);
    },

    pressed() {
        LineDesc._pressing = true;
    },

    // The press is over: once its click has been handled, the copies held
    // for it go (a new press by then holds them on to its own end).
    released() {
        if (!LineDesc._pressing) return;
        LineDesc._pressing = false;
        setTimeout(() => {
            if (LineDesc._pressing) return;
            LineDesc._held.splice(0).forEach((box) => {
                if (box !== document.activeElement) LineDesc.hide(box);
            });
        }, 0);
    },

    hide(box) {
        const full = LineDesc._fullOf(box);
        if (full) full.remove();
        const row = box && box.closest && box.closest('tr');
        if (row && !row.querySelector('.line-desc-full')) row.classList.remove('line-desc-open');
    },

    // The tooltip for a pointer resting on a box (a disabled one included,
    // whose events land on its cell): the whole text when it runs past the
    // box, else none; a tooltip the page wrote itself is left alone.
    tip(box) {
        if (!box || box === document.activeElement) return;
        if (LineDesc.overflows(box)) {
            if (!box.title || box.dataset.descTip === '1') {
                box.title = box.value;
                box.dataset.descTip = '1';
            }
        } else if (box.dataset.descTip === '1') {
            box.removeAttribute('title');
            delete box.dataset.descTip;
        }
    },

    _box(target) {
        if (!target || !target.closest) return null;
        if (target.matches && target.matches(LineDesc.SEL)) return target;
        const cell = target.closest('td');
        return cell ? cell.querySelector(LineDesc.SEL) : null;
    },
};

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('focusin', (e) => {
        const box = e.target;
        if (!box || !box.matches || !box.matches(LineDesc.SEL)) return;
        if (box.dataset.descTip === '1') {
            box.removeAttribute('title');
            delete box.dataset.descTip;
        }
        LineDesc.show(box);
    });
    document.addEventListener('input', (e) => {
        if (e.target && e.target.matches && e.target.matches(LineDesc.SEL) && e.target === document.activeElement) {
            LineDesc.show(e.target);
        }
    });
    document.addEventListener('focusout', (e) => {
        if (e.target && e.target.matches && e.target.matches(LineDesc.SEL)) LineDesc.leave(e.target);
    });
    // a press, from before its mousedown moves the focus to its end (a
    // drag ends without a mouseup, and so may a press the window loses)
    document.addEventListener('mousedown', () => LineDesc.pressed(), true);
    document.addEventListener('mouseup', () => LineDesc.released(), true);
    document.addEventListener('dragend', () => LineDesc.released(), true);
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
        window.addEventListener('blur', () => LineDesc.released());
    }
    document.addEventListener('mouseover', (e) => LineDesc.tip(LineDesc._box(e.target)));
}
