/**
 * Type-ahead in the pickers. A <select> of customers, vendors, items,
 * accounts, employees, jobs or classes, and any other list of SHOW_MIN or
 * more, becomes a box you type into, as in QuickBooks: "harb" finds Harbor
 * Light Bakery, "6500" finds 6500 - Rent or Lease, and Enter, Tab or a click
 * takes the highlighted one.
 *
 * Which pickers: Combobox.wants(). A template opts one in with data-search,
 * or out with data-no-search.
 *
 * The <select> stays, and stays the answer. Every form still reads
 * select.value and every onchange still runs: choosing an option selects it
 * and fires the select's input and change, and whatever sets the select (a
 * quick add picking the new customer, an item filling its line's account)
 * shows in the box. The select is kept out of sight, out of the Tab order and
 * out of the accessibility tree, and the label that named it (#198) names the
 * box.
 *
 * WAI-ARIA 1.2 editable combobox with list autocomplete: the box is
 * role=combobox, the list one role=listbox on <body> (a table's overflow
 * can't clip it, and it sits above a dialog), and the highlighted option is
 * the box's aria-activedescendant.
 */
const Combobox = {
    SHOW_MIN: 15,     // a list this long gets type-ahead whatever it holds
    MAX_SHOWN: 50,    // matches drawn at once; the rest say "keep typing"
    MAX_ALL: 300,     // drawn when nothing is typed yet

    // Words in a picker's name, id or class that say it lists things you'd
    // type the name of...
    PICKS: new Set([
        'customer', 'customers', 'vendor', 'vendors', 'payee', 'donor', 'donors', 'entity',
        'item', 'items', 'account', 'accounts', 'acct', 'category', 'debit', 'credit',
        'employee', 'employees', 'who', 'job', 'jobs', 'class', 'classes', 'fund', 'invoice', 'code',
    ]),
    // ...unless another word says it lists kinds of them, or settings for
    // them: account_type, is_1099_vendor, job-filter-status, invoice-terms,
    // email-template-invoice.
    KINDS: new Set([
        'type', 'types', 'kind', 'method', 'mode', 'status', 'role', 'basis', 'frequency',
        'template', 'is', 'function', 'period', 'rule', 'terms',
    ]),

    _seq: 0,
    _open: null,      // the box whose list is showing
    _pop: null,

    wants(sel) {
        if (sel._cbx || sel.multiple || sel.size > 1) return false;
        if (sel.hasAttribute('data-no-search')) return false;
        if (sel.hasAttribute('data-search')) return true;
        const words = `${sel.name || ''} ${sel.id || ''} ${sel.getAttribute('class') || ''}`
            .toLowerCase().split(/[^a-z0-9]+/);
        if (words.some(w => this.PICKS.has(w)) && !words.some(w => this.KINDS.has(w))) return true;
        return sel.options.length >= this.SHOW_MIN;
    },

    scan(root = document) {
        for (const sel of root.querySelectorAll('select')) {
            if (this.wants(sel)) new ComboBox(sel);
        }
    },

    // The one list every box shows its matches in, made on first use.
    popup() {
        if (this._pop) return this._pop;
        const pop = document.createElement('div');
        pop.className = 'cbx-popup';
        pop.hidden = true;
        pop.innerHTML = '<ul id="cbx-listbox" role="listbox"></ul>'
            + '<div class="cbx-note" aria-hidden="true"></div>'
            + '<div id="cbx-status" class="cbx-sr" role="status" aria-live="polite"></div>';
        // A press on the list keeps the typing where it is.
        pop.addEventListener('mousedown', e => e.preventDefault());
        pop.addEventListener('click', (e) => {
            const li = e.target.closest('[role="option"]');
            if (li && this._open) this._open._accept(this._open.shown[+li.dataset.i]);
        });
        pop.addEventListener('mousemove', (e) => {
            const li = e.target.closest('[role="option"]');
            if (li && this._open && +li.dataset.i !== this._open.active) this._open._setActive(+li.dataset.i, false);
        });
        document.body.appendChild(pop);
        this._pop = pop;
        return pop;
    },

    _inPopup(node) {
        return !!(this._pop && node && this._pop.contains(node));
    },

    // A "Customer: Job" name cut to `width` as `measure` (text -> width)
    // finds it, for a closed box that opts in with data-cbx-fit (Bill Quick
    // Entry's line Job, rounds 14 to 16, NEW-309, NEW-312 and NEW-314). The
    // job is what tells a customer's jobs apart, so the cut gives up the
    // customer first and the job last, taking the first of these that fits:
    //   the whole name;
    //   "Riverfr…: O1 Job A", the customer cut, at least its first letter;
    //   "…: O1 Job A", the customer gone;
    //   "O1 Job A", the job alone;
    //   "Harbor…Phase 1", the job alone cut in its middle.
    // The middle, because jobs that start alike differ at their ends
    // ("Harbor Street Phase 1" and "Phase 2" both read "Harbor Street…" cut
    // at the end, NEW-314) and jobs that end alike differ at their starts:
    // both ends are kept, the start with the odd letter.
    // A name with ": " and a job never reads as its customer alone. A name
    // with no ": " (or nothing after it) is cut at its end as any box cuts
    // it. Each rung is a binary search on `measure`, a few calls at most.
    //
    // Round 16 (P16-1, P16-2): a cut keeps whole words where a whole-word
    // cut fits ("Ashfield…Addition", not "Ashfi…ition"; "Riverfront…: Job"),
    // falling back to a cut inside a word only where none fits. And `others`,
    // the other names in the box's list, are what the job's middle cut is
    // read against: jobs that differ only in their middle ("Maple Court
    // Unit 12 Kitchen" and "… Unit 14 Kitchen") read alike in any cut that
    // drops the middle, so the cut keeps as much of the start or the end as
    // tells the job from every other where the width allows it
    // ("Maple…12 Kitchen"). In order, the job's cut is the first of: one
    // that reads apart from the others, keeps both ends, keeps whole words
    // at both ends, reads apart by an end of whole words, keeps whole words
    // at one end, shows the most letters, keeps its two ends the most even,
    // shows the most of the start.
    shortName(full, measure, width, others) {
        const text = String(full || '');
        if (!text || measure(text) <= width) return text;
        const fits = s => measure(s) <= width;
        // the most of `head` (`least` to n characters) that fits before
        // `tail`, cut after a whole word where one fits
        const most = (head, tail, least) => {
            let lo = least, hi = head.length, best = -1;
            while (lo <= hi) {
                const mid = (lo + hi) >> 1;
                if (fits(head.slice(0, mid).trimEnd() + '…' + tail)) { best = mid; lo = mid + 1; } else hi = mid - 1;
            }
            if (best < 0) return null;
            const word = Combobox._wordEnd(head, best);
            return head.slice(0, word > 0 ? word : best).trimEnd() + '…' + tail;
        };
        const at = text.indexOf(': ');
        const job = at > 0 ? text.slice(at + 2).trim() : '';
        if (job) {
            // the customer cut to as little as nothing ("…: Job")
            const cut = most(text.slice(0, at), text.slice(at), 0);
            if (cut) return cut;
            if (fits(job)) return job;
            return Combobox._middleCut(job, fits, Combobox._otherJobs(job, others));
        }
        return most(text, '', 0) || '…';
    },

    // The end of the last whole word in `s` at or before `n` characters
    // (0 with none): a word ends at a space or at the end of `s`.
    _wordEnd(s, n) {
        if (n >= s.length) return s.length;
        for (let i = n; i > 0; i--) {
            if (/\s/.test(s[i]) && !/\s/.test(s[i - 1])) return i;
        }
        return 0;
    },

    // The jobs of the other names in the list, each its job part (after
    // ": ") as the middle cut shows it; the same job as this one's is left
    // out, as no cut could tell the two apart.
    _otherJobs(job, others) {
        const seen = new Set();
        for (const o of others || []) {
            const s = String(o || '');
            const at = s.indexOf(': ');
            const j = (at > 0 ? s.slice(at + 2) : s).trim();
            if (j && j !== job) seen.add(j);
        }
        return [...seen];
    },

    // The job cut in its middle to fit (`fits`), read against `others`
    // (shortName's order). Each start of 1 to n-1 characters is tried with
    // the most of the end that fits after it (a binary search), and with
    // that end cut back to a whole word.
    _middleCut(job, fits, others) {
        const n = job.length;
        const space = i => /\s/.test(job[i]);
        // a start of `a` characters ends a word, an end of `b` starts one
        const headWhole = a => a >= n || (space(a) && !space(a - 1));
        const tailWhole = b => b > 0 && (b >= n || (space(n - b - 1) && !space(n - b)));
        const read = (a, b) => job.slice(0, a).trimEnd() + '…' + (b ? job.slice(n - b).trimStart() : '');
        // whether the cut reads apart from every other job, and whether the
        // end that does it is whole words ("Mapl…12 Kitchen", where
        // "Maple…2 Kitchen" would read as a Unit 2)
        const apart = (a, b, hw, tw) => {
            const head = job.slice(0, a), tail = b ? job.slice(n - b) : '';
            if (others.some(o => o.length >= a + b && o.startsWith(head) && o.endsWith(tail))) return 0;
            if (hw && tw) return 2;
            if (hw && !others.some(o => o.startsWith(head))) return 2;
            if (tw && !others.some(o => o.endsWith(tail))) return 2;
            return 1;
        };
        let best = null;
        const consider = (a, b) => {
            const s = read(a, b);
            const hw = headWhole(a), tw = tailWhole(b);
            const evenness = -Math.abs(job.slice(0, a).trimEnd().length - (b ? job.slice(n - b).trimStart().length : 0));
            const key = [apart(a, b, hw, tw) ? 1 : 0, b > 0 ? 1 : 0, hw && tw ? 1 : 0, apart(a, b, hw, tw) === 2 ? 1 : 0, hw || tw ? 1 : 0, s.length, evenness, a];
            if (!best) { best = { s, key }; return; }
            for (let i = 0; i < key.length; i++) {
                if (key[i] !== best.key[i]) { if (key[i] > best.key[i]) best = { s, key }; return; }
            }
        };
        for (let a = 1; a < n; a++) {
            if (!fits(read(a, 0))) break;  // a longer start fits no better
            let lo = 1, hi = n - a - 1, b = 0;
            while (lo <= hi) {
                const mid = (lo + hi) >> 1;
                if (fits(read(a, mid))) { b = mid; lo = mid + 1; } else hi = mid - 1;
            }
            consider(a, b);
            // the end cut back to its whole words, where that is not all of it
            let w = b;
            while (w > 0 && !tailWhole(w)) w--;
            if (w > 0 && w !== b) consider(a, w);
        }
        return best ? best.s : '…';
    },

    // One canvas to measure the cut against, made on first use.
    _measurer(font) {
        if (!this._ctx) this._ctx = document.createElement('canvas').getContext('2d');
        this._ctx.font = font;
        return s => this._ctx.measureText(s).width;
    },
};

function _cbxText(opt) {
    return (opt.textContent || '').replace(/\s+/g, ' ').trim();
}

function _cbxHidden(el) {
    return el.hidden || el.style.display === 'none' || el.classList.contains('hidden');
}

class ComboBox {
    constructor(sel) {
        this.sel = sel;
        sel._cbx = this;
        this.shown = [];
        this.active = -1;
        this.editing = false;
        this._items = null;
        this._query = '';

        const box = document.createElement('input');
        box.type = 'text';
        box.id = sel.id ? `${sel.id}-box` : `cbx-${++Combobox._seq}`;
        box.className = 'cbx-input';
        box.autocomplete = 'off';
        box.spellcheck = false;
        box.setAttribute('role', 'combobox');
        box.setAttribute('aria-autocomplete', 'list');
        box.setAttribute('aria-expanded', 'false');
        box.setAttribute('aria-controls', 'cbx-listbox');
        this.box = box;

        const wrap = document.createElement('span');
        wrap.className = 'cbx';
        this.wrap = wrap;
        this._size();
        this._takeName();
        sel.parentNode.insertBefore(wrap, sel);
        wrap.append(box, sel);
        sel.classList.add('cbx-select');
        sel.setAttribute('aria-hidden', 'true');
        sel.tabIndex = -1;

        // the closed box's shortened reading (data-cbx-fit, shortName)
        if (sel.hasAttribute('data-cbx-fit')) this._fitSetUp();

        this._wrapSetters();
        box.disabled = sel.disabled;
        box.required = sel.required;
        this._mirrorHidden();
        this.sync();

        box.addEventListener('input', (e) => { e.stopPropagation(); this._typed(); });
        box.addEventListener('change', e => e.stopPropagation());  // the select's change is the one that counts
        box.addEventListener('keydown', e => this._key(e));
        box.addEventListener('focus', () => { this.sync(); box.select(); });
        box.addEventListener('blur', () => this._left());
        // A press opens the whole list, or closes it again; a press while
        // typing only moves the caret.
        box.addEventListener('mousedown', () => {
            if (box.disabled || this.editing) return;
            if (Combobox._open === this) this.close();
            else this.open('');
        });
        // Whatever focuses the select (a dialog's first field) reaches the box.
        sel.addEventListener('focus', () => box.focus());
        sel.addEventListener('change', () => this.sync());
        // The box reports a required choice; the select, out of sight, can't.
        sel.addEventListener('invalid', e => e.preventDefault());
        new MutationObserver(recs => this._changed(recs)).observe(sel, {
            childList: true, subtree: true, characterData: true, attributes: true,
            attributeFilter: ['disabled', 'required', 'hidden', 'style', 'class', 'label', 'title'],
        });
    }

    // In a form group or a table cell the select filled its column, and so
    // does the box; elsewhere the box takes the select's own width.
    _size() {
        const sel = this.sel, wrap = this.wrap, parent = sel.parentElement;
        for (const p of ['width', 'minWidth', 'maxWidth', 'flex', 'marginLeft', 'marginRight', 'marginTop', 'marginBottom']) {
            if (sel.style[p]) wrap.style[p] = sel.style[p];
        }
        // The select's own classes, as cbx--<class> on the visible box, so a
        // stylesheet can size what is drawn: a width rule on the select itself
        // reaches a 1px hidden element and does nothing (2.23.1 gate, NEW-103 /
        // W-5: the bill form's Account box stayed 55px wide).
        for (const c of sel.classList) if (c !== 'cbx-select') wrap.classList.add(`cbx--${c}`);
        // A picker with an Add button beside it (AccountQuickAdd.picker,
        // the Account cell of Enter Expense, a vendor credit, Bill Quick
        // Entry, the bank review, converting a purchase order...) fills the
        // room the button leaves, too: given the select's own width it took
        // the width of the longest account name in the chart, and the line
        // table grew past its dialog (#1452 on the bill, #1475 on the rest).
        const filled = parent && (parent.classList.contains('form-group') || /^(TD|TH)$/.test(parent.tagName)
            || parent.classList.contains('aqa-wrap'));
        if (filled) {
            wrap.classList.add('cbx--fill');
        } else if (!sel.style.width && sel.offsetWidth) {
            wrap.style.width = `${sel.offsetWidth}px`;
        }
    }

    // The select's name is the box's: a <label for> now points at the box,
    // a label around the select has the box as its first field, and an
    // aria-label (a grid cell's "Item, line 1") comes along.
    _takeName() {
        const sel = this.sel, box = this.box;
        for (const label of Array.from(sel.labels || [])) {
            if (sel.id && label.htmlFor === sel.id) label.htmlFor = box.id;
        }
        for (const a of ['aria-label', 'aria-labelledby', 'aria-describedby', 'title', 'aria-required']) {
            const v = sel.getAttribute(a);
            if (v) box.setAttribute(a, v);
        }
        // the label's own words, set apart from its tortoise (Hints.nameFields,
        // NEW-263), name the box alone: the select is out of sight
        if (/^hint-name-/.test(sel.getAttribute('aria-labelledby') || '')) sel.removeAttribute('aria-labelledby');
        // and its marks: a sign-in that can't write (or isn't the
        // administrator) gets the box locked, as it got the select
        for (const a of ['data-write', 'data-admin', 'data-readonly-ok']) {
            if (sel.hasAttribute(a)) box.setAttribute(a, sel.getAttribute(a));
        }
    }

    // Code that sets the select by value or index shows in the box.
    _wrapSetters() {
        const me = this, proto = HTMLSelectElement.prototype;
        for (const prop of ['value', 'selectedIndex']) {
            const d = Object.getOwnPropertyDescriptor(proto, prop);
            Object.defineProperty(this.sel, prop, {
                configurable: true,
                enumerable: true,
                get() { return d.get.call(this); },
                set(v) { d.set.call(this, v); me.sync(); },
            });
        }
    }

    _mirrorHidden() {
        this.wrap.hidden = _cbxHidden(this.sel);
    }

    // A tooltip set on the select after the box was made (the chosen
    // account's whole name, #1502, or a hint, "The vendor's terms…") is the
    // box's: the select is out of sight. With none, the box's tooltip is
    // the chosen name in full (round 14, NEW-309: a narrow line box cut a
    // job's name and nothing showed the rest), none with nothing chosen.
    // That one is taken off while the box has the keyboard, where the whole
    // name is the box's value, so a screen reader does not hear it twice
    // (as LineDesc does for a long description).
    _mirrorTitle() {
        const box = this.box;
        const own = this.sel.getAttribute('title');
        const doc = box.ownerDocument;
        const focused = !!doc && doc.activeElement === box;
        const t = own || (focused ? '' : this._chosenText());
        if (t) box.setAttribute('title', t);
        else box.removeAttribute('title');
    }

    // The chosen option's words, or '' with no choice (a "Select..." blank).
    _chosenText() {
        const sel = this.sel;
        const opt = sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex] : null;
        return opt && (opt.value !== '' || opt.hasAttribute('data-choice')) ? _cbxText(opt) : '';
    }

    // A closed box that opts in (data-cbx-fit) and whose chosen name is
    // wider than it reads Combobox.shortName's cut instead of the end cut.
    // The box's value stays the whole name, for the page's code and for a
    // screen reader alike: the cut is a copy drawn over the box for the eye
    // alone (aria-hidden) while the box's own words are made transparent,
    // and with the keyboard in the box (the stylesheet's :focus) the copy
    // is gone and the box reads and works as every other. The cut is
    // measured once per frame at most, after the layout: when the choice
    // changes and when the box changes width (a Class column, the window).
    _fitSetUp() {
        const short = document.createElement('span');
        short.className = 'cbx-short';
        short.setAttribute('aria-hidden', 'true');
        this.wrap.appendChild(short);
        this._short = short;
        if (typeof ResizeObserver === 'function') {
            new ResizeObserver(() => this._fitLater()).observe(this.box);
        }
    }

    _fitLater() {
        if (!this._short || this._fitting) return;
        this._fitting = requestAnimationFrame(() => { this._fitting = 0; this._fit(); });
    }

    _fit() {
        const box = this.box, short = this._short, wrap = this.wrap;
        const text = this._chosenText();
        let cut = text;
        let cs = null, room = 0, font = '';
        if (text && box.isConnected && box.offsetParent !== null) {
            cs = getComputedStyle(box);
            room = box.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 1;
            font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
            // read against the list's other names, so jobs alike but for
            // their middle read apart (round 16, P16-1)
            const others = [...this.sel.options].filter(o => o.value !== '').map(_cbxText);
            if (room > 0) cut = Combobox.shortName(text, Combobox._measurer(font), room, others);
        }
        if (!cs || cut === text) {
            wrap.classList.remove('cbx--shortened');
            short.textContent = '';
            return;
        }
        short.textContent = cut;
        const s = short.style;
        s.left = `${box.offsetLeft + box.clientLeft + parseFloat(cs.paddingLeft)}px`;
        s.top = `${box.offsetTop + box.clientTop}px`;
        s.width = `${room + 1}px`;
        // the font first: the shorthand puts the line height back to normal
        s.font = font;
        s.height = s.lineHeight = `${box.clientHeight}px`;
        wrap.classList.add('cbx--shortened');
    }

    _changed(recs) {
        let options = false;
        for (const r of recs) {
            if (r.type !== 'attributes' || r.target !== this.sel) { options = true; continue; }
            if (r.attributeName === 'disabled') this.box.disabled = this.sel.disabled;
            else if (r.attributeName === 'required') this.box.required = this.sel.required;
            else if (r.attributeName === 'title') this._mirrorTitle();
            else if (r.attributeName !== 'label') this._mirrorHidden();
        }
        if (options) this._items = null;
        this.sync();
        if (Combobox._open === this) this._draw(this._query);
    }

    // The options as the list shows them: hidden and disabled ones (a
    // permit's vendor group while the form is for a customer) left out.
    items() {
        if (this._items) return this._items;
        const out = [];
        for (const opt of this.sel.options) {
            const group = opt.parentElement && opt.parentElement.tagName === 'OPTGROUP' ? opt.parentElement : null;
            if (opt.disabled || _cbxHidden(opt)) continue;
            if (group && (group.disabled || _cbxHidden(group))) continue;
            const text = _cbxText(opt);
            out.push({
                opt,
                text,
                lower: text.toLowerCase(),
                words: text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean),
                group: group ? group.label : '',
                action: /^__/.test(opt.value),  // "+ New Vendor" and the like
                // an action taken only when chosen (an arrow and Enter, or a
                // click), never as what an unmatched name falls to: "+ Add
                // item" (#445), whose form would take the focus from a
                // keyboard user tabbing past the cell
                explicit: opt.hasAttribute('data-explicit'),
                blank: opt.value === '',        // "Select...": no choice
                // ...unless its words are a choice: a report's "All" or
                // "All classes" is the whole list, and Deposit To's
                // "Undeposited Funds (deposit later)" (data-choice) is an
                // account; each is found by typing it (#813)
                every: opt.value === '' && (/^all\b/i.test(text) || opt.hasAttribute('data-choice')),
            });
        }
        this._items = out;
        return out;
    }

    // What `query` finds: every word of it somewhere in the name, the names
    // that start with it first, then those with a word that does. An action
    // ("+ New Vendor") is always there.
    match(query) {
        const items = this.items();
        const q = query.toLowerCase().replace(/\s+/g, ' ').trim();
        if (!q) {
            const list = items.slice(0, Combobox.MAX_ALL);
            return { list, more: items.length - list.length, total: items.length };
        }
        const words = q.split(' ');
        const hits = [];
        items.forEach((it, i) => {
            if (it.action || (it.blank && !it.every)) return;
            if (!words.every(w => it.lower.includes(w))) return;
            const rank = it.lower.startsWith(q) ? 0
                : words.every(w => it.words.some(x => x.startsWith(w))) ? 1 : 2;
            hits.push([rank, i, it]);
        });
        hits.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
        const list = hits.slice(0, Combobox.MAX_SHOWN).map(h => h[2]);
        const more = hits.length - list.length;
        list.push(...items.filter(it => it.action));
        return { list, more, total: hits.length };
    }

    // An empty-valued option marked data-choice is a choice, not a
    // prompt: its words are the box's value, never its placeholder, which
    // VoiceOver read Deposit To's "Undeposited Funds (deposit later)" as
    // (2.31.7 gate, #813).
    sync() {
        const sel = this.sel, box = this.box;
        const opt = sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex] : null;
        const blank = Array.from(sel.options).find(o => o.value === '');
        const chosen = o => !!o && (o.value !== '' || o.hasAttribute('data-choice'));
        box.placeholder = blank && !chosen(blank) ? _cbxText(blank) : '';
        if (!this.editing) box.value = chosen(opt) ? _cbxText(opt) : '';
        box.setCustomValidity(sel.required && !sel.value ? 'Choose one from the list.' : '');
        this._mirrorTitle();
        if (this._short) this._fitLater();
    }

    open(query) {
        if (this.box.disabled) return;
        const was = Combobox._open;
        if (was && was !== this) was._revert();
        Combobox._open = this;
        const pop = Combobox.popup();
        pop.hidden = false;
        if (was !== this) this._layer();
        this.box.setAttribute('aria-expanded', 'true');
        const list = pop.querySelector('#cbx-listbox');
        const name = this.box.labels && this.box.labels.length ? _cbxText(this.box.labels[0]).replace(/\s*\*$/, '')
            : (this.box.getAttribute('aria-label') || '');
        if (name) list.setAttribute('aria-label', name);
        else list.removeAttribute('aria-label');
        this._draw(query);
        if (!this._onScroll) {
            this._onScroll = (e) => { if (!Combobox._inPopup(e.target)) this._place(); };
            window.addEventListener('scroll', this._onScroll, true);
            window.addEventListener('resize', this._onScroll);
        }
    }

    close() {
        if (Combobox._open === this) {
            Combobox._open = null;
            const pop = Combobox.popup();
            pop.hidden = true;
            pop.style.zIndex = '';
            pop.querySelector('#cbx-listbox').innerHTML = '';
        }
        this.box.setAttribute('aria-expanded', 'false');
        this.box.removeAttribute('aria-activedescendant');
        this.active = -1;
        if (this._onScroll) {
            window.removeEventListener('scroll', this._onScroll, true);
            window.removeEventListener('resize', this._onScroll);
            this._onScroll = null;
        }
    }

    _draw(query) {
        this._query = query;
        const pop = Combobox.popup();
        const list = pop.querySelector('#cbx-listbox');
        const q = query.trim();
        const { list: shown, more, total } = this.match(query);
        this.shown = shown;
        let html = '', group = null;
        shown.forEach((it, i) => {
            // grouped (Employees, Equipment) when the whole list shows
            if (!q && it.group !== group) {
                if (group) html += '</ul></li>';
                if (it.group) html += `<li role="group" aria-labelledby="cbx-g-${i}"><span class="cbx-group" id="cbx-g-${i}">${escapeHtml(it.group)}</span><ul role="none">`;
                group = it.group;
            }
            const cls = `cbx-opt${it.action ? ' cbx-action' : ''}${it.opt.selected ? ' cbx-current' : ''}`;
            const where = q && it.group ? ` <span class="cbx-in">${escapeHtml(it.group)}</span>` : '';
            html += `<li role="option" id="cbx-opt-${i}" class="${cls}" data-i="${i}" aria-selected="false">${this._mark(it.text, q)}${where}</li>`;
        });
        if (group) html += '</ul></li>';
        list.innerHTML = html;
        const note = pop.querySelector('.cbx-note');
        note.textContent = q && !total ? 'No match' : more > 0 ? `${more} more — keep typing` : '';
        note.hidden = !note.textContent;
        this._say(q ? (total ? `${total} match${total === 1 ? '' : 'es'}` : 'No match') : '');
        // Typing: the top match is highlighted, so Enter or Tab takes it (or,
        // with nothing found, "+ New Vendor"; an explicit action such as
        // "+ Add item" waits to be chosen). Opening: the current choice.
        let i = q ? shown.findIndex(it => !it.action) : shown.findIndex(it => it.opt.selected && !it.blank);
        if (i < 0 && q) i = shown.findIndex(it => it.action && !it.explicit);
        if (i < 0 && !q && shown.length) i = 0;
        this._setActive(i, true);
        this._place();
    }

    // The words typed, in bold where they're found.
    _mark(text, q) {
        if (!q) return escapeHtml(text);
        const lower = text.toLowerCase();
        const spots = [];
        for (const w of q.toLowerCase().split(/\s+/).filter(Boolean)) {
            const at = lower.indexOf(w);
            if (at >= 0) spots.push([at, at + w.length]);
        }
        spots.sort((a, b) => a[0] - b[0]);
        let out = '', pos = 0;
        for (const [a, b] of spots) {
            if (a < pos) continue;
            out += escapeHtml(text.slice(pos, a)) + '<mark>' + escapeHtml(text.slice(a, b)) + '</mark>';
            pos = b;
        }
        return out + escapeHtml(text.slice(pos));
    }

    _say(text) {
        clearTimeout(this._sayLater);
        const status = Combobox.popup().querySelector('#cbx-status');
        this._sayLater = setTimeout(() => { status.textContent = text; }, 300);
    }

    // The list's layer follows its box. The stylesheet's (over a dialog,
    // under the splash) holds for a box on a page or in a dialog; a box in
    // something layered higher (the setup and sign-in screen, the splash)
    // has its list one above that while it shows, or the list opened
    // behind the very screen its box is on. Only the outermost layered
    // ancestor counts: the list sits on <body>, beside that ancestor, and
    // a layer inside it is ordered only within it. Layers made without
    // `position` (a z-index on a flex or grid item) are not looked for, so
    // such a box keeps the stylesheet's layer.
    _layer() {
        const pop = Combobox.popup();
        pop.style.zIndex = '';
        const own = parseInt(getComputedStyle(pop).zIndex, 10) || 0;
        let outer = NaN;
        for (let el = this.box.parentElement; el && el !== document.body; el = el.parentElement) {
            const cs = getComputedStyle(el);
            const z = parseInt(cs.zIndex, 10);
            if (cs.position !== 'static' && !Number.isNaN(z)) outer = z;
        }
        if (outer >= own) pop.style.zIndex = String(Math.min(outer + 1, 2147483647));
    }

    // Under the box (or over it, near the bottom of the window), fixed to
    // the window, so no table or dialog clips it.
    _place() {
        const box = this.box, pop = Combobox.popup();
        if (!box.isConnected || box.offsetParent === null) { this._revert(); return; }
        // measured in the window's pixels, set in the page's: at a text
        // size above 100% (text_size.js) one of the page's covers more
        const z = typeof SlowbooksTextSize !== 'undefined' ? SlowbooksTextSize.ratio() : 1;
        const raw = box.getBoundingClientRect();
        const r = { left: raw.left / z, top: raw.top / z, bottom: raw.bottom / z, width: raw.width / z };
        const winW = window.innerWidth / z, winH = window.innerHeight / z;
        const below = winH - r.bottom - 8, above = r.top - 8;
        const up = below < 160 && above > below;
        pop.style.left = `${Math.max(4, Math.min(r.left, winW - Math.max(r.width, 200) - 4))}px`;
        pop.style.minWidth = `${r.width}px`;
        pop.style.maxWidth = `${Math.max(r.width, Math.min(480, winW - 8))}px`;
        pop.style.maxHeight = `${Math.max(120, Math.min(280, up ? above : below))}px`;
        if (up) { pop.style.top = ''; pop.style.bottom = `${winH - r.top + 1}px`; }
        else { pop.style.bottom = ''; pop.style.top = `${r.bottom + 1}px`; }
    }

    _setActive(i, scroll) {
        const list = Combobox.popup().querySelector('#cbx-listbox');
        const prev = list.querySelector('[aria-selected="true"]');
        if (prev) prev.setAttribute('aria-selected', 'false');
        this.active = i;
        const li = i >= 0 ? document.getElementById(`cbx-opt-${i}`) : null;
        if (!li) { this.box.removeAttribute('aria-activedescendant'); return; }
        li.setAttribute('aria-selected', 'true');
        this.box.setAttribute('aria-activedescendant', li.id);
        if (scroll) li.scrollIntoView({ block: 'nearest' });
    }

    _move(delta) {
        const n = this.shown.length;
        if (!n) return;
        const i = this.active < 0 ? (delta > 0 ? 0 : n - 1) : Math.min(n - 1, Math.max(0, this.active + delta));
        this._setActive(i, true);
    }

    _typed() {
        this.editing = true;
        this.open(this.box.value);
    }

    _key(e) {
        const open = Combobox._open === this;
        switch (e.key) {
        case 'ArrowDown':
            e.preventDefault();
            if (!open) this.open('');
            else if (!e.altKey) this._move(1);
            return;
        case 'ArrowUp':
            e.preventDefault();
            if (!open) this.open('');
            else if (e.altKey) this._accept(this.shown[this.active]);
            else this._move(-1);
            return;
        case 'PageDown':
        case 'PageUp':
            if (open) { e.preventDefault(); this._move(e.key === 'PageDown' ? 10 : -10); }
            return;
        case 'Enter':
            // Ctrl+Enter (⌘Return on a Mac), the save key (utils.js
            // SaveKeys, #1316), saves from a picker as from any field. A
            // closed box leaves the key to the form. An open list takes its
            // highlighted name first, and the form saves once that name's
            // own work is done (SaveKeys.saveWhenSettled: an invoice's
            // terms and due date, a payment's open invoices). Words
            // typed that match no name (the list says "No match", or offers
            // only "+ New Vendor") save nothing: the box stays open with
            // them, so the form is never sent with the old choice under
            // text that names something else. Quick Entry's own Ctrl+Enter
            // is left as it was.
            if (this._saveKey(e)) {
                if (!open && !this.editing) return;
                const it = open && this.active >= 0 ? this.shown[this.active] : null;
                if (it && !it.action) {
                    e.preventDefault();
                    const form = SaveKeys.formOf(this.box);
                    this._accept(it);
                    if (!e.repeat) SaveKeys.saveWhenSettled(form);
                    return;
                }
                e.preventDefault();
                return;
            }
            // With "Enter key moves between fields" on, a closed box with
            // nothing half-typed (a name chosen, or empty) leaves Enter to the
            // form, which moves on (utils.js _ownsEnter); an open list keeps
            // it to take the highlighted name. A line's Item and Account
            // pickers stopped the walk otherwise.
            if (!open && !this.editing && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey
                && typeof DataEntryPrefs !== 'undefined' && DataEntryPrefs.enter_moves) return;
            // A select never sent its form on Enter, and the box doesn't either.
            e.preventDefault();
            if (!open) this.open('');
            else if (this.active >= 0) this._accept(this.shown[this.active]);
            return;
        case 'Tab':
            // A box emptied by hand and left by Tab goes back to no choice,
            // as one left by a click elsewhere does (_left): the whole list
            // shows with the old choice highlighted, and taking that
            // brought it back, so only picking the blank cleared it. A box
            // with no blank choice goes back to what was chosen.
            if (this.editing && !this.box.value.trim()) this._left();
            else if (open && this.active >= 0) this._accept(this.shown[this.active]);
            else if (open) this._revert();
            return;  // and on to the next field
        case 'Escape':
            // An open list closes, and the dialog stays; a closed one lets
            // Escape close the dialog, as before.
            if (open || this.editing) {
                e.preventDefault();
                e.stopPropagation();
                this._revert();
            }
            return;
        default:
        }
    }

    // Whether `e` is the save key in a box whose form these keys save
    // (not Quick Entry's, nor sign-in's, which keep their own).
    _saveKey(e) {
        if (typeof SaveKeys === 'undefined' || !SaveKeys.isSaveKey(e)) return false;
        return !!SaveKeys.formOf(this.box);
    }

    // Leaving the box: a name typed in full is taken, a box emptied goes
    // back to no choice, and anything else goes back to what was chosen.
    _left() {
        if (!this.editing) { this.close(); this.sync(); return; }
        const text = this.box.value.replace(/\s+/g, ' ').trim().toLowerCase();
        const items = this.items();
        const it = text ? items.find(x => !x.action && x.lower === text) : items.find(x => x.blank);
        if (it) this._accept(it);
        else this._revert();
    }

    _revert() {
        this.editing = false;
        this.close();
        this.sync();
    }

    _accept(it) {
        const typed = this.editing ? this.box.value.replace(/\s+/g, ' ').trim() : '';
        this.editing = false;
        this.close();
        if (!it) { this.sync(); return; }
        const sel = this.sel;
        if (!it.opt.selected) {
            it.opt.selected = true;  // the option itself: two can share a value
            sel.dispatchEvent(new Event('input', { bubbles: true }));
            sel.dispatchEvent(new Event('change', { bubbles: true }));
        }
        this.sync();
        if (it.action && typed) this._handOn(typed);
    }

    // "+ New Vendor" taken with a name typed that is not in the list: the
    // quick add opens with that name in it, as QuickBooks' Quick Add does.
    _handOn(typed) {
        const lower = typed.toLowerCase();
        if (this.items().some(it => !it.action && it.lower === lower)) return;
        const scope = this.wrap.closest('.form-group') || this.wrap.parentElement;
        const name = scope && Array.from(scope.querySelectorAll('input[aria-required="true"]')).find(n =>
            n !== this.box && n.offsetParent !== null && !n.value && / name$/i.test(n.getAttribute('aria-label') || ''));
        if (name) {
            name.value = typed;
            name.focus();
        }
    }
}

// Whatever a page or a dialog draws, as it is drawn, after #198's naming
// (utils.js observes first, so a select is named before its box takes the
// name). The list's own redrawing is left alone.
// (The node tests that load page scripts have no MutationObserver or body.)
if (typeof MutationObserver === 'function' && typeof document !== 'undefined' && document.body) {
    new MutationObserver((recs) => {
        if (recs.every(r => Combobox._inPopup(r.target))) return;
        Combobox.scan(document);
    }).observe(document.body, { childList: true, subtree: true });
    Combobox.scan(document);
    // A form reset puts each select back without a word: the boxes follow.
    document.addEventListener('reset', (e) => {
        setTimeout(() => e.target.querySelectorAll('select.cbx-select')
            .forEach(s => s._cbx && s._cbx.sync()), 0);
    });
}
