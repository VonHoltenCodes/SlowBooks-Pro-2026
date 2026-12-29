/**
 * The frame of the app's dialog (#1835): moved by its title bar, resized
 * from its edges and corners, made as large as the window and put back.
 * One shell (#modal in index.html, openModal in utils.js), so every form,
 * document and report gets it.
 *
 * Pointer: drag the title bar, drag an edge or a corner, double-click the
 * title bar to fill the window. Keyboard: the title bar's move button takes
 * the arrow keys (move), Shift and an arrow (resize) and Home (put back),
 * and the button beside it fills the window. Nothing is kept: the next
 * dialog opens at its usual size and place. Only a report's Fill window is
 * remembered (#1785, ReportsPage.keepFill), and it is this same fill.
 *
 * Positions are in the page's own CSS pixels, which Text size makes larger
 * than the window's (text_size.js), and are handed to the stylesheet as
 * custom properties that only its screen rules read, so a print of a
 * dialog is laid out as if it had never been moved. No transform: the
 * attachment preview and the calculator tape are fixed to the window from
 * inside the dialog, and a transform would make them fixed to the dialog.
 */

const DialogFrame = {
    MIN_W: 360,      // the smallest a drag makes it; a smaller one stays as it is
    MIN_H: 180,
    KEEP: 120,       // of the title bar, always inside the window at its sides
    ROOM_W: 640,     // a page smaller than this has nowhere to move a dialog
    ROOM_H: 420,
    STEP: 20,        // an arrow key's
    EDGE: 8,         // how far outside the dialog an edge can be taken hold of
    CORNER: 14,
    SLACK: 3,        // a press that moves less than this is a click

    // Where it was put: { left, top, width, height }, or null in its usual
    // place. A null width or height is the dialog's own, which goes on
    // following its contents.
    _at: null,
    _drag: null,
    _frame: 0,

    // ---- the arithmetic (tests/js/dialog_frame_1835.test.cjs) ----------
    _between(low, v, high) { return Math.max(low, Math.min(v, high)); },

    // A place where the title bar can still be taken hold of: all of its
    // height in the window, and KEEP of its width. The rest may hang off
    // the side, which is what shows the list behind a wide form.
    clampPlace(box, win, head) {
        const keep = Math.min(DialogFrame.KEEP, box.width, win.width);
        return {
            left: DialogFrame._between(keep - box.width, box.left, win.width - keep),
            top: DialogFrame._between(0, box.top, Math.max(0, win.height - head)),
        };
    },

    // `box` with the edges named in `edge` ('e', 'nw', …) moved by dx, dy.
    // The opposite edges stay where they are, and no edge is pulled past
    // the window's (one already past it can only come back).
    resizeBox(box, edge, dx, dy, win) {
        const { MIN_W, MIN_H, _between } = DialogFrame;
        const right = box.left + box.width, bottom = box.top + box.height;
        const minW = Math.min(MIN_W, box.width), minH = Math.min(MIN_H, box.height);
        const out = { ...box };
        if (edge.includes('e')) {
            out.width = _between(minW, Math.min(box.width + dx, Math.max(win.width, right) - box.left), Math.max(win.width, minW));
        } else if (edge.includes('w')) {
            out.width = _between(minW, Math.min(box.width - dx, right - Math.min(0, box.left)), Math.max(win.width, minW));
            out.left = right - out.width;
        }
        if (edge.includes('s')) {
            out.height = _between(minH, Math.min(box.height + dy, Math.max(win.height, bottom) - box.top), Math.max(win.height, minH));
        } else if (edge.includes('n')) {
            out.height = _between(minH, Math.min(box.height - dy, bottom), Math.max(win.height, minH));
            out.top = bottom - out.height;
        }
        return out;
    },

    // Shift and an arrow: the right or the bottom edge, and once that is at
    // the window's own edge the dialog moves over to make the room.
    growBox(box, dx, dy, win) {
        const { MIN_W, MIN_H, _between } = DialogFrame;
        const out = { ...box };
        if (dx) {
            out.width = _between(Math.min(MIN_W, box.width), box.width + dx, win.width);
            if (dx > 0) out.left = Math.min(box.left, Math.max(win.width - out.width, box.left - dx));
        }
        if (dy) {
            out.height = _between(Math.min(MIN_H, box.height), box.height + dy, win.height);
            if (dy > 0) out.top = Math.min(box.top, Math.max(win.height - out.height, box.top - dy));
        }
        return out;
    },

    // The edge or corner at a point, '' for none: `out` outside the box and
    // a hair inside it. On the right only the border counts, or the
    // dialog's own scrollbar could not be used.
    edgeAt(box, x, y, out) {
        const right = box.left + box.width, bottom = box.top + box.height;
        if (x < box.left - out || x > right + out || y < box.top - out || y > bottom + out) return '';
        const n = y <= box.top + 3, s = y >= bottom - 3;
        const w = x <= box.left + 3, e = x >= right - 2;
        if (!n && !s && !w && !e) return '';
        const c = DialogFrame.CORNER;
        const up = n || (!s && y <= box.top + c), down = s || (!n && y >= bottom - c);
        const west = w || (!e && x <= box.left + c), east = e || (!w && x >= right - c);
        return (up ? 'n' : down ? 's' : '') + (west ? 'w' : east ? 'e' : '');
    },

    // ---- what is on the screen -------------------------------------------
    _els() {
        const overlay = document.getElementById('modal-overlay'), modal = document.getElementById('modal');
        return { overlay, modal, head: modal && modal.querySelector('.modal-header') };
    },
    // The window in the page's pixels, and how many of them one of a mouse
    // event's is. The overlay is the window's size, so its used width says
    // it exactly, whatever an engine's zoom does to the rectangles.
    _window() {
        const cs = getComputedStyle(DialogFrame._els().overlay);
        const width = parseFloat(cs.width) || window.innerWidth, height = parseFloat(cs.height) || window.innerHeight;
        return { width, height, k: width / (window.innerWidth || width) };
    },
    // The dialog in the same pixels: measured against the overlay, which
    // cancels whatever the engine's zoom put into both.
    _box() {
        const { overlay, modal } = DialogFrame._els();
        const o = overlay.getBoundingClientRect(), m = modal.getBoundingClientRect();
        const k = o.width ? DialogFrame._window().width / o.width : 1;
        return { left: (m.left - o.left) * k, top: (m.top - o.top) * k, width: m.width * k, height: m.height * k };
    },
    _shown() {
        const { overlay } = DialogFrame._els();
        return !!overlay && !overlay.classList.contains('hidden');
    },
    filled() {
        const { modal } = DialogFrame._els();
        return !!modal && modal.classList.contains('modal--fill');
    },
    // Whether it can be moved now: not on a small window, nor while it
    // fills the window, nor beside an attachment's preview, where the two
    // are docked side by side.
    _free() {
        const { overlay, modal } = DialogFrame._els();
        return DialogFrame._shown() && overlay.classList.contains('modal-overlay--roomy')
            && !DialogFrame.filled() && !modal.classList.contains('has-file-preview');
    },
    // Whether a moved dialog lies over `el`: a report's dialog leaves the
    // bar's Back above its overlay (App.syncBack), but not over its title.
    covers(el) {
        if (!DialogFrame._at || !DialogFrame._shown() || !el) return false;
        const a = DialogFrame._els().modal.getBoundingClientRect(), b = el.getBoundingClientRect();
        return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    },

    // ---- placing it -------------------------------------------------------
    _apply() {
        const { modal } = DialogFrame._els();
        const at = DialogFrame._roomy() ? DialogFrame._at : null;
        modal.classList.toggle('modal--placed', !!at);
        modal.classList.toggle('modal--own-width', !!at && at.width !== null);
        modal.classList.toggle('modal--own-height', !!at && at.height !== null);
        for (const side of ['left', 'top', 'width', 'height']) {
            if (at && at[side] !== null) modal.style.setProperty(`--dialog-${side}`, `${at[side]}px`);
            else modal.style.removeProperty(`--dialog-${side}`);
        }
    },
    _roomy() { return DialogFrame._els().overlay.classList.contains('modal-overlay--roomy'); },

    _put(box, sized) {
        const was = DialogFrame._at || { width: null, height: null };
        const place = DialogFrame.clampPlace(box, DialogFrame._window(), DialogFrame._els().head.offsetHeight);
        DialogFrame._at = {
            ...place,
            width: sized.includes('w') ? box.width : was.width,
            height: sized.includes('h') ? box.height : was.height,
        };
        DialogFrame._apply();
        DialogFrame._changedSoon(!!sized);
    },
    // Back to the usual place and size
    putBack() {
        if (!DialogFrame._at) return;
        DialogFrame._at = null;
        DialogFrame._apply();
        DialogFrame._changed(true);
    },

    // What is laid out from the window or the dialog follows it: an open
    // type-ahead list, the calculator tape and a note as they follow a
    // scroll; a report's grid and a bill's summary as they follow the
    // window's size. The bar's Back and the raised sidebar as well.
    _changed(sized) {
        cancelAnimationFrame(DialogFrame._frame);
        DialogFrame._frame = 0;
        DialogFrame._sized = false;
        if (sized) window.dispatchEvent(new Event('resize'));
        document.dispatchEvent(new Event('scroll'));
        if (window.App && typeof window.App.syncBack === 'function') window.App.syncBack();
    },
    _sized: false,
    _changedSoon(sized) {
        DialogFrame._sized = DialogFrame._sized || sized;
        if (!DialogFrame._frame) DialogFrame._frame = requestAnimationFrame(() => DialogFrame._changed(DialogFrame._sized));
    },

    // ---- filling the window (#1785's mode, for every dialog) --------------
    // The same words as the report's own button (ReportsPage._fillLabel)
    label(fills) { return fills ? 'Smaller window' : 'Fill window'; },
    _setFill(fills) {
        const { overlay, modal } = DialogFrame._els();
        modal.classList.toggle('modal--fill', fills);
        overlay.classList.toggle('modal-overlay--fill', fills);
        // A short report is only as tall as its rows (#1785). A form takes
        // the whole height, as does a report the user had made taller.
        const report = document.getElementById('report-fill-btn');
        const tall = !report || !!(DialogFrame._at && DialogFrame._at.height !== null);
        modal.classList.toggle('modal--fill-tall', fills && tall);
        const btn = document.getElementById('modal-fill-btn');
        if (btn) {
            btn.setAttribute('aria-label', DialogFrame.label(fills));
            btn.title = fills ? 'Smaller window: put it back to the size and place it had'
                : 'Fill window: as large as the app window. Double-clicking the title bar does the same.';
        }
    },
    toggleFill() {
        if (!DialogFrame._shown()) return;
        const fills = !DialogFrame.filled();
        DialogFrame._stop();
        DialogFrame._setFill(fills);
        // a report keeps the choice, and its own button says it
        if (document.getElementById('report-fill-btn')) ReportsPage.keepFill(fills);
        DialogFrame._holdFocus();
        DialogFrame._changed(true);
    },
    // The move button goes away while the window is filled or small: focus
    // left on it goes to the button beside it, never out of the dialog.
    _holdFocus() {
        const move = document.getElementById('modal-move-btn'), fill = document.getElementById('modal-fill-btn');
        const at = document.activeElement;
        if ((at !== move && at !== fill) || !at || _drawn(at)) return;
        focusFor(_drawn(fill) ? fill : DialogFrame._els().modal, _byKeyboard());
    },

    // ---- opened, closed, and the window around it changed -----------------
    // openModal, with the dialog drawn; `fills` for a report asked to
    opened(fills) {
        DialogFrame._reset();
        DialogFrame._setFill(fills);
        DialogFrame.refit();
    },
    // closeModal
    closed() {
        DialogFrame._reset();
        DialogFrame._setFill(false);
    },
    _reset() {
        DialogFrame._stop();
        cancelAnimationFrame(DialogFrame._frame);
        DialogFrame._frame = 0;
        DialogFrame._sized = false;
        DialogFrame._at = null;
        DialogFrame._wide = DialogFrame._els().modal.classList.contains('modal--wide');
        DialogFrame._apply();
    },
    // The window or the text size changed: a moved dialog stays in reach,
    // and in a window too small it is where every dialog is, its place
    // kept for when the window is large again.
    refit() {
        if (!DialogFrame._shown()) return;
        const { overlay, head } = DialogFrame._els();
        const win = DialogFrame._window();
        const roomy = win.width >= DialogFrame.ROOM_W && win.height >= DialogFrame.ROOM_H;
        overlay.classList.toggle('modal-overlay--roomy', roomy);
        if (!roomy) DialogFrame._stop();
        DialogFrame._apply();
        DialogFrame._holdFocus();
        const at = DialogFrame._at;
        if (!roomy || !at) return;
        if (at.width !== null) at.width = Math.min(at.width, win.width);
        if (at.height !== null) at.height = Math.min(at.height, win.height);
        DialogFrame._apply();
        if (!DialogFrame._free()) return;  // not at its place now: _box is another one's
        Object.assign(at, DialogFrame.clampPlace(DialogFrame._box(), win, head.offsetHeight));
        DialogFrame._apply();
    },
    // A form that turns wide while it is open (a register entry split into
    // lines, a report's comparison) takes the wide width, moved over to be
    // inside the window, rather than growing off its side.
    _wide: false,
    _docked: false,
    _onClass() {
        const { modal } = DialogFrame._els();
        // out of the filled window, or the preview beside it closed: back at
        // its place, in reach should the window have changed meanwhile
        const docked = modal.classList.contains('modal--fill') || modal.classList.contains('has-file-preview');
        const freed = DialogFrame._docked && !docked;
        DialogFrame._docked = docked;
        if (freed) DialogFrame.refit();
        const wide = modal.classList.contains('modal--wide');
        if (wide === DialogFrame._wide) return;
        DialogFrame._wide = wide;
        const at = DialogFrame._at;
        if (!wide || !at || !DialogFrame._shown()) return;
        at.width = null;
        DialogFrame._apply();
        if (!DialogFrame._free()) return;
        const box = DialogFrame._box();
        at.left = Math.max(0, Math.min(at.left, DialogFrame._window().width - box.width));
        DialogFrame._apply();
        DialogFrame._changedSoon(true);
    },

    // ---- the pointer ------------------------------------------------------
    _CONTROL: 'a, button, input, select, textarea, label, summary, [contenteditable]',
    // What a press at the event would take hold of: an edge ('se'), the
    // title bar ('move'), or nothing.
    _grip(e) {
        if (!DialogFrame._free()) return '';
        const { overlay, head } = DialogFrame._els();
        const t = e.target;
        if (!t || !t.closest || !overlay.contains(t)) return '';
        const control = t.closest(DialogFrame._CONTROL);
        if (control) return control.id === 'modal-move-btn' ? 'move' : '';
        const k = DialogFrame._window().k;
        const out = e.pointerType === 'touch' ? DialogFrame.EDGE * 2 : DialogFrame.EDGE;
        return DialogFrame.edgeAt(DialogFrame._box(), e.clientX * k, e.clientY * k, out)
            || (head.contains(t) ? 'move' : '');
    },
    _cursor(grip) {
        const { overlay } = DialogFrame._els();
        if ((overlay.dataset.grip || '') === grip) return;
        if (grip) overlay.dataset.grip = grip;
        else delete overlay.dataset.grip;
    },
    onPointerDown(e) {
        if (e.button || e.isPrimary === false || DialogFrame._drag) return;
        const grip = DialogFrame._grip(e);
        if (!grip) return;
        const { overlay, head } = DialogFrame._els();
        const drag = {
            grip, id: e.pointerId, x: e.clientX, y: e.clientY, moved: false,
            box: DialogFrame._box(), was: DialogFrame._at, k: DialogFrame._window().k,
            // the title bar holds its own press, so its double-click is its own
            by: grip === 'move' ? head : overlay,
        };
        DialogFrame._drag = drag;
        try { drag.by.setPointerCapture(e.pointerId); } catch (err) { /* the pointer is already up */ }
        document.addEventListener('keydown', DialogFrame.onDragKey, true);
    },
    // A press that moves the dialog moves no focus and selects no words: a
    // half-typed field keeps the caret.
    onMouseDown(e) {
        const t = e.target;
        const { overlay, head } = DialogFrame._els();
        const control = t && t.closest && t.closest(DialogFrame._CONTROL);
        if (control || !overlay.classList.contains('modal-overlay--roomy')) return;
        if (DialogFrame._drag || head.contains(t)) e.preventDefault();
    },
    onPointerMove(e) {
        const drag = DialogFrame._drag;
        if (!drag) {
            if (e.pointerType !== 'touch') DialogFrame._cursor(e.buttons ? '' : DialogFrame._grip(e));
            return;
        }
        if (e.pointerId !== drag.id) return;
        if (!e.buttons) { DialogFrame._stop(); return; }  // let go where no event reached us
        const px = e.clientX - drag.x, py = e.clientY - drag.y;
        if (!drag.moved && Math.abs(px) < DialogFrame.SLACK && Math.abs(py) < DialogFrame.SLACK) return;
        drag.moved = true;
        const dx = px * drag.k, dy = py * drag.k;
        if (drag.grip === 'move') {
            DialogFrame._put({ ...drag.box, left: drag.box.left + dx, top: drag.box.top + dy }, '');
        } else {
            const sized = (/[ew]/.test(drag.grip) ? 'w' : '') + (/[ns]/.test(drag.grip) ? 'h' : '');
            DialogFrame._put(DialogFrame.resizeBox(drag.box, drag.grip, dx, dy, DialogFrame._window()), sized);
        }
    },
    onPointerUp(e) {
        if (DialogFrame._drag && e.pointerId === DialogFrame._drag.id) DialogFrame._stop();
    },
    // Escape while dragging lets go and puts it where the drag began; it
    // does not close the form under the pointer.
    onDragKey(e) {
        const drag = DialogFrame._drag;
        if (!drag || e.key !== 'Escape') return;
        e.preventDefault();
        e.stopImmediatePropagation();
        DialogFrame._stop();
        if (!drag.moved) return;
        DialogFrame._at = drag.was;
        DialogFrame._apply();
        DialogFrame._changed(true);
    },
    _stop() {
        const drag = DialogFrame._drag;
        DialogFrame._cursor('');
        if (!drag) return;
        DialogFrame._drag = null;
        document.removeEventListener('keydown', DialogFrame.onDragKey, true);
        try { drag.by.releasePointerCapture(drag.id); } catch (err) { /* released already */ }
    },
    onDblClick(e) {
        const { overlay } = DialogFrame._els();
        if (e.target.closest(DialogFrame._CONTROL)) return;
        if (overlay.classList.contains('modal-overlay--roomy') || DialogFrame.filled()) DialogFrame.toggleFill();
    },

    // ---- the keyboard: the move button's keys ------------------------------
    onMoveKey(e) {
        if (e.altKey || e.ctrlKey || e.metaKey) return;
        const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
        if (!step && e.key !== 'Home') return;
        e.preventDefault();
        if (!DialogFrame._free()) return;
        if (!step) { DialogFrame.putBack(); return; }
        const dx = step[0] * DialogFrame.STEP, dy = step[1] * DialogFrame.STEP;
        const box = DialogFrame._box();
        if (e.shiftKey) DialogFrame._put(DialogFrame.growBox(box, dx, dy, DialogFrame._window()), dx ? 'w' : 'h');
        else DialogFrame._put({ ...box, left: box.left + dx, top: box.top + dy }, '');
    },

    init() {
        const { overlay, modal, head } = DialogFrame._els();
        if (!overlay || !modal || !head) return;
        overlay.addEventListener('pointerdown', DialogFrame.onPointerDown);
        overlay.addEventListener('pointermove', DialogFrame.onPointerMove);
        overlay.addEventListener('pointerup', DialogFrame.onPointerUp);
        overlay.addEventListener('pointercancel', DialogFrame.onPointerUp);
        overlay.addEventListener('mousedown', DialogFrame.onMouseDown);
        head.addEventListener('dblclick', DialogFrame.onDblClick);
        document.getElementById('modal-fill-btn').addEventListener('click', DialogFrame.toggleFill);
        document.getElementById('modal-move-btn').addEventListener('keydown', DialogFrame.onMoveKey);
        // the overlay's size in the page's pixels changes with the window
        // and with Text size alike
        if (typeof ResizeObserver === 'function') new ResizeObserver(DialogFrame.refit).observe(overlay);
        else window.addEventListener('resize', DialogFrame.refit);
        new MutationObserver(DialogFrame._onClass).observe(modal, { attributes: true, attributeFilter: ['class'] });
    },
};

if (typeof window !== 'undefined') window.DialogFrame = DialogFrame;
if (typeof document !== 'undefined' && typeof document.getElementById === 'function') DialogFrame.init();
