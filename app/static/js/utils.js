/**
 * Shared formatting + DOM helpers. Negative currency prints with the
 * minus before the dollar sign ("-$10.00"), as the printed documents do.
 */

function $(sel, parent = document) { return parent.querySelector(sel); }
function $$(sel, parent = document) { return [...parent.querySelectorAll(sel)]; }

// One formatter each, made once: a new Intl formatter per call cost a list
// of thousands of rows seconds to draw (#663).
const _CURRENCY = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const _SHORT_DATE = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric' });

function formatCurrency(amount) {
    return _CURRENCY.format(amount || 0);
}

// An email preview: the email drawn in a sandboxed frame (the caller makes the
// frame, with sandbox=""). An email that names no typeface would come out in
// the browser's serif face, while most mail programs draw one in a sans-serif
// (#1943), so the frame starts from that. This is the app's own fixed text,
// closed before the email begins and never built from it; a typeface the email
// names itself wins. The preview only: the email sent does not carry it.
const EMAIL_PREVIEW_STYLE = '<style>html{font-family:Arial,Helvetica,sans-serif}</style>';
function drawEmailPreview(frame, html) {
    frame.srcdoc = EMAIL_PREVIEW_STYLE + html;
}

// The line under a customer's or a vendor's balance when some of it is dated
// after today (#1843): the balance counts every document, the agings and a
// statement of today only the ones dated by today. '' when they are one figure.
function datedAheadHtml(balance, today) {
    if (today === null || today === undefined) return '';
    const now = parseFloat(today) || 0;
    const ahead = Math.round((balance - now) * 100) / 100;
    if (!ahead) return '';
    const said = balance > 0 && ahead > 0 && now >= 0
        ? `of which ${formatCurrency(ahead)} is dated after today`
        : `${formatCurrency(Math.abs(now))}${now < 0 ? ' credit' : ''} as of today, before what is dated later`;
    return `<div class="dated-ahead" style="font-size:12px; color:var(--text-muted)">${said}</div>`;
}

// A file's size for a person: "18 bytes", "4.2 KB", "1.3 MB". Everything
// was shown in KB to one decimal, so an 18-byte attachment read "0.0 KB"
// (2.17.3 exploratory test, W-L7).
function formatFileSize(bytes) {
    const n = Math.max(0, Number(bytes) || 0);
    if (n < 1024) return `${n} ${n === 1 ? 'byte' : 'bytes'}`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

// The note beside an attachment or document the upgrade to 2.18.0 copied in
// from the folder every company shared before (nothing there said whose a
// file was, so it may be another company's), or found missing from it.
// `verb` is what the person does to put it right: 'attach' or 'upload'.
function storedFileNote(file, verb = 'attach') {
    if (!file) return '';
    let text = '';
    if (file.missing) {
        text = `Missing: this file was not in the shared folder when these books were upgraded. Delete this entry and ${verb} the file again.`;
    } else if (file.from_shared_folder) {
        text = `Copied from the folder earlier versions shared between companies. If it isn't the right file, delete it and ${verb} the right one.`;
    }
    // flex-basis: a line of its own under the file's name in a flex row
    return text ? `<div class="stored-file-note" style="flex-basis:100%; font-size:10px; color:var(--text-muted);">${escapeHtml(text)}</div>` : '';
}

// A moment the server stored, shown in this computer's own time. The server
// writes UTC, so a stamp with no offset is read as UTC.
const _DATE_TIME = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
function formatDateTime(stamp) {
    if (!stamp) return '';
    const d = new Date(/([zZ]|[+-]\d\d:?\d\d)$/.test(stamp) ? stamp : stamp + 'Z');
    if (Number.isNaN(d.getTime())) return String(stamp).replace('T', ' ');
    return _DATE_TIME.format(d);
}

function formatDate(dateStr) {
    if (!dateStr) return '';
    const d = dateStr.includes('T')
        ? new Date(dateStr)
        : new Date(dateStr + 'T00:00:00');
    if (Number.isNaN(d.getTime())) return 'Invalid date';
    return _SHORT_DATE.format(d);  // what toLocaleDateString gave, made once
}

// One invoice-kind document named on the screen (a toast, a label): a
// nonprofit's by its printed face (Pledge, Invoice, Donation Receipt), since
// a nonprofit invoices program fees too; any other company's by its word for
// an invoice, as before.
function invoiceDocName(inv) {
    if (!Terms.isNonprofit()) return T('Invoice');
    if (inv && inv.is_sales_receipt) return 'Donation Receipt'; // literal face
    return inv && inv.is_pledge ? 'Pledge' : 'Invoice'; // literal face
}

// A posting's kind in the app's words rather than its source_type key: a
// drill-down line says "Bill payment #3", "Card charge #2223", "Journal
// entry #2224" (NEW-40). A void, an edit or an applied payment says so
// after the document's word; a key nobody listed is spelled out. `kind` is
// an import's own word for the row (source_kind): QuickBooks Desktop's
// "Check" reads "Check (imported)" (#663). `doc` is an invoice row's own
// document name (the server's doc_label): on a nonprofit a program-fee
// invoice reads "Invoice" and its void "Invoice void", where the company's
// word would say Pledge.
function sourceWord(type, kind, doc) {
    const words = {
        invoice: () => T('Invoice'), bill: 'Bill', payment: 'Payment', bill_payment: 'Bill payment',
        vendor_credit: 'Vendor credit', credit_memo: 'Credit memo', sales_receipt: 'Sales receipt',
        payment_refund: 'Refund', credit_memo_refund: 'Refund', payment_return: 'Returned check',
        journal: 'Journal entry', manual_journal: 'Journal entry', manual: 'Journal entry',
        expense: 'Expense', deposit: 'Deposit', cc_charge: 'Card charge', transfer: 'Transfer',
        bank_entry: 'Bank entry', opening_balance: 'Opening balance', item_opening: 'Opening inventory', check: 'Check',
        job_cost: () => `${T('Job')} cost`, job_cost_reversal: () => `${T('Job')} cost reversal`,
        job_deposit: () => `${T('Job')} deposit`, commission_closing: 'Commission closing', trust_receipt: 'Trust receipt', trust_payment: 'Trust payment', trust_commission: 'Commission from trust', trust_own_in: 'Own funds put in trust', trust_own_fee: 'Trust service charge', trust_own_out: 'Own funds out of trust', payroll: 'Pay run', pto: 'Time off accrual',
        in_kind_gift: 'In-kind gift', restriction_release: 'Release from restriction',
        functional_allocation: 'Functional allocation', late_fee: 'Late fee',
        adjustment: 'Inventory adjustment', inventory_adjustment: 'Inventory adjustment', sales_tax_payment: 'Sales tax payment',
        iif_import: 'IIF import', depreciation: 'Depreciation',
        asset_acquisition: 'Asset acquisition', asset_disposal: 'Asset disposal',
        qbo_ledger: 'QuickBooks import', qbo_journal: 'QuickBooks journal', qbo_cogs: 'QuickBooks cost of goods',
        qbo_export_import: 'QuickBooks Online export', xero_import: 'Xero import', myob_import: 'MYOB import',
        sage_import: 'Sage 50 import', wave_import: 'Wave import', zoho_import: 'Zoho Books import',
        gnucash_import: 'GnuCash import', qb_ledger_import: 'QuickBooks Desktop import',
        // read as they always have (each key spelled out), listed so every
        // kind the server posts has its word here
        wip_adjustment: 'Wip adjustment', wip_reversal: 'Wip reversal', accountants_copy: 'Accountants copy',
        qbo_carry_bill: 'Qbo carry bill', qbo_carry_vendor_credit: 'Qbo carry vendor credit',
        qbo_carry_bill_payment: 'Qbo carry bill payment',
    };
    if (kind) return `${kind} (imported)`;
    const t = String(type || 'journal');
    for (const [end, word] of [['_void', 'void'], ['_edit', 'edit'], ['_apply', 'applied']]) {
        if (t.endsWith(end) && t.length > end.length) return `${sourceWord(t.slice(0, -end.length), null, doc)} ${word}`;
    }
    if (t === 'invoice' && doc && Terms.isNonprofit()) return doc;
    const w = words[t];
    if (w) return typeof w === 'function' ? w() : w;
    const plain = t.replace(/_/g, ' ');
    return plain.charAt(0).toUpperCase() + plain.slice(1);
}

// The dates an address (or a saved report's parameters) carries:
// start_date and end_date must each be a date, and From must not be after
// To. What is not is said so and comes back as '' — ignored, so the page
// starts on its usual period and rewrites the address to the dates in use
// (docs/dev/report-views.md; NEW-35).
function datesFromQuery(q) {
    q = q || {};
    // A real calendar date, not just the shape of one: Chromium's Date
    // rolls an impossible day over (new Date('2026-02-30') is March 2),
    // so 2026-02-30 passed as a date, the date box then refused it, and
    // the report opened on another day without a word (W-5). The day the
    // Date gives back must be the day asked for.
    const isDate = (v) => {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(v || '')) return false;
        const d = new Date(v);
        return !isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v;
    };
    const out = {};
    for (const key of ['start_date', 'end_date']) {
        if (q[key] && !isDate(q[key])) toast(`${key} in the address is not a date (${q[key]}) — ignored`, 'error');
        out[key] = isDate(q[key]) ? q[key] : '';
    }
    if (out.start_date && out.end_date && out.start_date > out.end_date) {
        toast(`start_date in the address (${out.start_date}) is after end_date (${out.end_date}) — both ignored`, 'error');
        out.start_date = '';
        out.end_date = '';
    }
    return out;
}

// From after To typed into a page's boxes — a report's custom range, the
// Classes list's or a class page's, a register's, the job page's — is
// refused the one way (NEW-35; W-3, W-4): said, naming both dates and the
// range kept, which the page stays on. The caller puts the boxes back and
// leaves the address alone. `kept` is { start, end }; a register or the
// job page may have one of them (or, off the boxes, neither). True when
// refused.
function reversedRangeRefused(start, end, kept) {
    if (!(start && end && start > end)) return false;
    const k = kept || {};
    const was = k.start && k.end ? `${formatDate(k.start)} to ${formatDate(k.end)}`
        : k.start ? `from ${formatDate(k.start)}`
            : k.end ? `to ${formatDate(k.end)}` : 'every date';
    toast(`From (${formatDate(start)}) is after To (${formatDate(end)}) — kept ${was}`, 'error');
    return true;
}

// A date being typed into a date box (#1866). A browser reports every
// keystroke's result as the box's date: typing 12/31/2027 over 09/30/2026
// reads 01/30/2026 after the first digit, and the year reads 0002, 0020
// and 0202 before it is 2027. A page that took each of those as the date
// asked for refused the ones before From and put the old date back under
// the typing. A page asks here first and leaves its range alone while the
// answer is true: until the year's last digit goes in, Enter is pressed or
// the focus leaves the box, when the box says "change" once more. A date
// picked from the calendar, or stepped with the arrow keys, is not typing
// and is taken at once, as before.
function dateStillTyped(el) {
    // (not document.activeElement: as the typing moves from the month to
    // the day the browser reports the page's body there for a moment)
    if (!el || !el._typing) return false;
    const v = el.value || '';
    if (/^[1-9]\d{3}-/.test(v) && el._halfYear) {
        el._typing = el._halfYear = el._held = false;
        return false;
    }
    if (/^0\d{3}-/.test(v)) el._halfYear = true;
    el._held = true;
    return true;
}
(function () {
    const box = (e) => (e.target && e.target.matches && e.target.matches('input[type="date"]') ? e.target : null);
    const said = (el) => {
        const held = el._held;
        el._typing = el._halfYear = el._held = false;
        // only a box whose page was waiting says it again
        if (held) el.dispatchEvent(new Event('change', { bubbles: true }));
    };
    document.addEventListener('keydown', (e) => {
        const el = box(e);
        if (!el) return;
        if (/^\d$/.test(e.key)) el._typing = true;
        else if (e.key === 'Enter' && el._typing) said(el);
    }, true);
    document.addEventListener('focusout', (e) => {
        const el = box(e);
        if (el && el._typing) said(el);
    }, true);
})();

// Whether the company uses account numbers (Settings → Company, #567):
// on unless the setting says "false". Off, every label, picker, report
// and the chart print the name alone; an account keeps whatever number
// it has.
function accountNumbersOn() {
    const s = (typeof App !== 'undefined' && App && App.settings) || {};
    return s.use_account_numbers !== 'false';
}

// An account's words in a picker or a list: "1000 - Checking", and for an
// account with no number (optional since 2.23.5) its name alone, not
// "- Checking" at the top of the list (2.23.5 round 2, NEW-144), as for
// every account when the company does not use account numbers (#567).
// `name` overrides the name shown (a path, say); `sep` joins the two
// where a page prints "1000 Checking". The Python twin is
// app/services/account_label.py. accountWords is the plain text;
// accountLabel is the same, HTML-escaped for markup.
function accountWords(a, name = null, sep = ' - ') {
    const shown = name !== null ? name : (a.name || '');
    const number = accountNumbersOn() ? (a.account_number || '') : '';
    return number ? `${number}${sep}${shown}` : shown;
}

function accountLabel(a, name = null, sep = ' - ') {
    return escapeHtml(accountWords(a, name, sep));
}

function todayISO() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth()+1).padStart(2,'0') + '-' + String(d.getDate()).padStart(2,'0');
}

// How long a toast stays: long enough to read. Three seconds for a few
// words, more for a longer message, at least six for an error, never more
// than fifteen. Every toast went after three seconds, so a two-line
// refusal (the closing-date lock) was gone before it was read (2.18.0
// gate, macbase1 NEW-13). A toast takes no clicks: #toast-container has
// pointer-events: none, so a click where one sits reaches the button
// beneath it (W-35: "Settings saved" over Save Settings swallowed the next
// save). Only a toast question's buttons (toastAction) take their own.
function toastMs(message, type) {
    const length = String(message == null ? '' : message).length;
    const ms = 3000 + Math.max(0, length - 40) * 60;
    return Math.min(15000, Math.max(type === 'error' ? 6000 : 3000, ms));
}

// An optional short chime when a transaction posts (#476, asked for by a
// QuickBooks Desktop user who keys a stack and misses the toast). Off by
// default, per-user (the preference post_sound, set on the Settings page).
// It rings only where a transaction posts — the posting paths call
// toastPosted() (or toastAction with opts.posted) — never on a plain toast,
// so a delete, a void, a copy or a saved setting stays silent. App.init
// reads the preference once and calls setPostSoundEnabled (the fetch lives
// in app.js, which already sends its own; this file never does), the
// Settings toggle keeps the cache current, and playPostSound() reads the
// cache so the toast stays synchronous.
let _postSoundOn = false;
let _postAudioCtx = null;

function setPostSoundEnabled(on) {
    _postSoundOn = !!on;
    if (_postSoundOn) _armPostAudio();
}

// The AudioContext is made (or resumed) inside a user gesture: a context
// created outside one starts suspended in WKWebView (macOS) and stays
// silent, and a toast after an awaited save is no longer in the gesture.
// So the setting's change handler primes it, and so does the first click or
// key press once the sound is on.
function primePostAudio() {
    if (!_postSoundOn) return;
    try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        if (!_postAudioCtx) _postAudioCtx = new Ctx();
        if (_postAudioCtx.state === 'suspended' && _postAudioCtx.resume) {
            _postAudioCtx.resume().catch(() => {});
        }
    } catch (e) { /* no audio: silent */ }
}

let _postAudioArmed = false;
function _armPostAudio() {
    if (_postAudioArmed || typeof document === 'undefined' || !document.addEventListener) return;
    _postAudioArmed = true;
    const prime = () => {
        primePostAudio();
        if (_postAudioCtx && _postAudioCtx.state === 'running') {
            document.removeEventListener('pointerdown', prime, true);
            document.removeEventListener('keydown', prime, true);
            _postAudioArmed = false;
        }
    };
    document.addEventListener('pointerdown', prime, true);
    document.addEventListener('keydown', prime, true);
}

// Two short sine tones, about 120 ms, quiet — an original chime, not the
// QuickBooks sound, and no audio asset. Guarded for a browser or WebView
// with no AudioContext and for an autoplay refusal: both are caught, so a
// post never throws because of the sound.
function playPostSound() {
    if (!_postSoundOn) return;
    try {
        if (!_postAudioCtx) primePostAudio();
        const ctx = _postAudioCtx;
        if (!ctx) return;
        if (ctx.state === 'suspended' && ctx.resume) ctx.resume().catch(() => {});
        const now = ctx.currentTime;
        // a rising two-note chime; each tone fades in and out so it doesn't click
        [[880, 0], [1320, 0.06]].forEach(([freq, at]) => {
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = 'sine';
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0.0001, now + at);
            gain.gain.exponentialRampToValueAtTime(0.05, now + at + 0.01);
            gain.gain.exponentialRampToValueAtTime(0.0001, now + at + 0.06);
            osc.connect(gain).connect(ctx.destination);
            osc.start(now + at);
            osc.stop(now + at + 0.06);
        });
    } catch (e) { /* no audio, or autoplay refused: silent */ }
}

function toast(message, type = 'success') {
    const container = $('#toast-container');
    const el = document.createElement('div');
    el.className = `toast toast-${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), toastMs(message, type));
}

// The success toast of a posting path — an invoice, bill, payment, sales
// receipt, deposit, check or expense, journal entry, transfer, pay run,
// credit memo, a register row — with the post chime when it is on (#476).
function toastPosted(message) {
    toast(message);
    playPostSound();
}

// Chart colours for the current theme, from the --chart-* colours the
// stylesheets set per theme. A chart's lines, bars and legend keys are
// graphics, which need 3:1 on the card (WCAG 1.4.11): the bright colours
// read well on the dark card but were too faint on the light one (#00c48f
// was 2.26:1, #facc15 1.53). A legend key in HTML uses var(--chart-*)
// itself, so it follows a theme switch at once; a canvas reads this when
// it draws, and the pages redraw on slowbooks:themechange.
const CHART_FALLBACK = {
    green: '#0a9a6c', red: '#e5484d', orange: '#d9730d', amber: '#cc6a0a', crimson: '#d63240',
    blue: '#4c6ef5', purple: '#8b5cf6', pink: '#c026d3', sky: '#0b8bc4', yellow: '#b08900',
};
function chartColor(name) {
    let value = '';
    try {
        value = getComputedStyle(document.documentElement).getPropertyValue('--chart-' + name).trim();
    } catch (e) { /* no stylesheet (a probe) */ }
    return value || CHART_FALLBACK[name] || name;
}

// Money the size a chart label can hold: $1.2k, $12k, $3.4M, -$850, $45.50.
function compactMoney(v) {
    const n = Number(v) || 0;
    const a = Math.abs(n);
    let body;
    if (a >= 1e6) body = (a / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace(/\.0$/, '') + 'M';
    else if (a >= 1e3) body = (a / 1e3).toFixed(a >= 1e4 ? 0 : 1).replace(/\.0$/, '') + 'k';
    else if (a >= 100 || a === Math.round(a)) body = String(Math.round(a));
    else body = a.toFixed(2);
    return `${n < 0 ? '-' : ''}$${body}`;
}

// A colour as the three channels it shows over the page: a translucent one
// blended with the theme's ground first (a pale green at 35% is pale,
// whatever its RGB). null for a colour that cannot be read.
function _channels(color, dark) {
    const hex = /^#?([0-9a-f]{6})$/i.exec(String(color || '').trim());
    const rgb = /^rgba?\(([^)]+)\)/i.exec(String(color || ''));
    let r, g, b, a = 1;
    if (hex) { const n = parseInt(hex[1], 16); r = n >> 16; g = (n >> 8) & 255; b = n & 255; }
    else if (rgb) { [r, g, b, a] = rgb[1].split(',').map(x => parseFloat(x)); if (Number.isNaN(a)) a = 1; }
    else return null;
    const ground = dark ? [30, 34, 48] : [255, 255, 255];
    return [r, g, b].map((c, i) => a * c + (1 - a) * ground[i]);
}

// WCAG relative luminance and contrast, as the accessibility sweep measures
function _luminance([r, g, b]) {
    const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function _contrast(l1, l2) { return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); }
const _INK = '#1a1a28', _INK_LUM = _luminance([26, 26, 40]);

// The text that reads best on a colour (a bar's, a slice's, a segment's):
// the app's ink or white, whichever contrasts more, with the ratio it
// gets. A caller that must meet AA (text in the page) leaves the figure
// off under 4.5; a chart label takes the better of the two.
function figureTextOn(color, dark) {
    const ch = _channels(color, dark);
    if (!ch) return { fill: dark ? '#e6e6f0' : _INK, ratio: 0 };
    const l = _luminance(ch);
    const onInk = _contrast(l, _INK_LUM), onWhite = _contrast(l, 1);
    return onInk >= onWhite ? { fill: _INK, ratio: onInk } : { fill: '#ffffff', ratio: onWhite };
}

function _textOn(color, dark) {
    return figureTextOn(color, dark).fill;
}

// A theme variable's value ('' in a probe with no stylesheet)
function cssVar(name) {
    try { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); } catch (e) { return ''; }
}

// Does a line's own path run through a box? The segments into and out of
// point `i`, each sampled along its curve (Chart.js keeps a tension line's
// bezier control points on the point elements as cp1x/cp1y/cp2x/cp2y; a
// straight segment when there are none), the box grown by the stroke's
// half-width. Used to keep a point's figure off its own line (W-6).
function _lineCrosses(points, i, box, grow) {
    const x0 = box.x - grow, x1 = box.x + box.w + grow, y0 = box.y - grow, y1 = box.y + box.h + grow;
    const hit = (x, y) => x > x0 && x < x1 && y > y0 && y < y1;
    const pairs = [[points[i - 1], points[i]], [points[i], points[i + 1]]];
    for (const [a, b] of pairs) {
        if (!a || !b || a.skip || b.skip) continue;
        const curved = [a.cp2x, a.cp2y, b.cp1x, b.cp1y].every((v) => typeof v === 'number' && !Number.isNaN(v));
        for (let k = 0; k <= 24; k++) {
            const t = k / 24, u = 1 - t;
            let x, y;
            if (curved) {
                x = u * u * u * a.x + 3 * u * u * t * a.cp2x + 3 * u * t * t * b.cp1x + t * t * t * b.x;
                y = u * u * u * a.y + 3 * u * u * t * a.cp2y + 3 * u * t * t * b.cp1y + t * t * t * b.y;
            } else {
                x = a.x + (b.x - a.x) * t;
                y = a.y + (b.y - a.y) * t;
            }
            if (hit(x, y)) return true;
        }
    }
    return false;
}

// A Chart.js plugin: every bar, slice and point gets its figure as text on
// or beside the mark (#265), so the colour is not the only way from a mark
// to its amount — the legend and the table under the chart stay. A bar's
// figure sits past its end, inside the bar when the chart area has no room
// there; a stacked segment's sits in the segment when it fits; a slice's
// sits in the slice (one under 4% is too thin to hold text); a point's
// sits above it (below, for every other line), sliding sideways to stay in
// the chart area at a first or last point, and moving to the other side,
// beside the point or to a corner when its own line would run through it.
// A label that would land on one already drawn, or outside the chart area,
// or across its own line wherever it goes, is left off, and so is one
// on a mark whose colour gives neither ink nor white 4.5:1: a crowded line
// shows what fits, and the table has the rest. Colours follow the theme at
// draw time, so a theme change needs only a redraw.
function chartFigures(opts = {}) {
    const fmt = opts.format || compactMoney;
    const size = opts.size || 10;
    return {
        id: 'sbFigures',
        afterDatasetsDraw(chart) {
            const ctx = chart.ctx, area = chart.chartArea;
            if (!ctx || !area || !chart.data || !chart.data.datasets) return;
            const dark = typeof document !== 'undefined' && document.documentElement.getAttribute('data-theme') === 'dark';
            const ink = opts.color || (dark ? '#e6e6f0' : '#1a1a28');
            const placed = [];
            const inside = (b) => b.x >= area.left && b.x + b.w <= area.right && b.y >= area.top && b.y + b.h <= area.bottom;
            const free = (b) => !placed.some(p => !(b.x + b.w < p.x || p.x + p.w < b.x || b.y + b.h < p.y || p.y + p.h < b.y));
            // 'drawn', or why not: 'outside' the chart area, 'taken' by a label
            // already there, or 'contrast' — no fill reads on the mark
            // 'crossed' — the mark's own line runs through the label (W-6)
            const draw = (text, cx, cy, fill, keepIn, crossed) => {
                if (!fill) return 'contrast';
                const w = ctx.measureText(text).width + 4, h = size + 2;
                // a point's label slides sideways to stay in the chart area (a
                // first or last month's point sits on the area's edge — NEW-81
                // / W-5); a bar's does not, since 'outside' is how it learns
                // to go inside the bar instead
                if (keepIn) cx = Math.min(Math.max(cx, area.left + w / 2), area.right - w / 2);
                const box = { x: cx - w / 2, y: cy - h / 2, w, h };
                if (!inside(box)) return 'outside';
                if (!free(box)) return 'taken';
                if (crossed && crossed(box)) return 'crossed';
                ctx.fillStyle = fill;
                ctx.fillText(text, cx, cy);
                placed.push(box);
                return 'drawn';
            };
            // text on a mark: ink or white, whichever reads better, and only
            // when it reaches AA (4.5:1) — a slice or segment where neither
            // does keeps its figure in the table, as the dashboard's aging
            // bar does (2.22.3 gate, NEW-75: the doughnut's red, blue and
            // purple drew figures at 4.2–4.4:1)
            const on = (color) => { const t = figureTextOn(color, dark); return t.ratio >= 4.5 ? t.fill : null; };
            ctx.save();
            ctx.font = `${size}px ${opts.family || 'system-ui, sans-serif'}`;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            chart.data.datasets.forEach((ds, di) => {
                const meta = chart.getDatasetMeta(di);
                if (!meta || meta.hidden || !meta.data) return;
                const total = (meta.type === 'doughnut' || meta.type === 'pie')
                    ? ds.data.reduce((a, b) => a + Math.abs(Number(b) || 0), 0) : 0;
                meta.data.forEach((el, i) => {
                    const v = ds.data[i];
                    const n = Number(v);
                    if (v == null || Number.isNaN(n) || n === 0) return;
                    const text = fmt(n, ds, i);
                    const w = ctx.measureText(text).width + 4, h = size + 2;
                    const own = el.options && el.options.backgroundColor;
                    if (meta.type === 'doughnut' || meta.type === 'pie') {
                        if (total && Math.abs(n) / total < 0.04) return;
                        const p = el.tooltipPosition ? el.tooltipPosition() : el.getCenterPoint();
                        draw(text, p.x, p.y, on(own));
                    } else if (meta.type === 'bar') {
                        const base = el.base == null ? el.y : el.base;
                        const stacked = ds.stack != null;
                        // text inside a bar needs the bar's thickness as well as
                        // its length (gate round 1, NEW-61 / W-5: ~7px bars)
                        if (el.horizontal) {
                            const left = Math.min(el.x, base), right = Math.max(el.x, base);
                            const thick = el.height == null || el.height >= h;
                            if (stacked) {
                                if (thick && right - left >= w + 2) draw(text, (left + right) / 2, el.y, on(own));
                                return;
                            }
                            const past = n >= 0 ? el.x + w / 2 + 2 : el.x - w / 2 - 2;
                            if (draw(text, past, el.y, ink) !== 'drawn' && thick) draw(text, n >= 0 ? el.x - w / 2 - 2 : el.x + w / 2 + 2, el.y, on(own));
                        } else {
                            const top = Math.min(el.y, base), bottom = Math.max(el.y, base);
                            const thick = el.width == null || el.width >= w;
                            if (stacked) {
                                if (thick && bottom - top >= h + 2) draw(text, el.x, (top + bottom) / 2, on(own));
                                return;
                            }
                            const past = n >= 0 ? el.y - h / 2 - 2 : el.y + h / 2 + 2;
                            if (draw(text, el.x, past, ink) !== 'drawn' && thick) draw(text, el.x, n >= 0 ? el.y + h / 2 + 2 : el.y - h / 2 - 2, on(own));
                        }
                    } else {
                        // a point: above it, below for every other line — its
                        // own side, so a label never reads as the other
                        // line's; then the other side, beside the point, and
                        // the four corners, the first place that is on the
                        // chart, free, and not crossed by the point's own line
                        // (the segments into and out of it, along their curve
                        // — 2.22.3 gate, W-6: a label under a peak sat on the
                        // line rising into it); one with no such place is left
                        // off, and the table has it
                        const crossed = (box) => _lineCrosses(meta.data, i, box, 2);
                        // its own side first — straight, then the two corners —
                        // so a moved label still reads as this line's; then
                        // beside the point; the other side last
                        const up = di % 2 ? 1 : -1, gx = w / 2 + 10, gy = h / 2 + 6;
                        const spots = [
                            [0, up], [-gx, up], [gx, up], [-gx, 0], [gx, 0],
                            [0, -up], [-gx, -up], [gx, -up],
                        ];
                        for (const [sx, sy] of spots) {
                            if (draw(text, el.x + sx, el.y + sy * gy, ink, true, crossed) === 'drawn') break;
                        }
                    }
                });
            });
            ctx.restore();
        },
    };
}

// A toast that carries one action (e.g. "Saved to … [Show in folder]").
// Stays longer than a plain toast because the user has to read a path.
// With dismissLabel it is a question ("Add … as a vendor?" Add / Not now):
// the second button only closes it, as the timeout does.
//
// opts (#386 review — a question has to be answerable by keyboard):
//   focusOnShow  move focus to the action button when the toast appears
//   returnFocus  an element, or a function returning one, to focus when the
//                toast goes (the row the question is about)
//   posted       the toast confirms a transaction that posted: ring the
//                post chime when it is on (#476), as toastPosted() does
//   type         'success' (the default) or 'error': an error is styled as
//                one and stays at least as long as a plain error toast
//                (toastMs's 6 s minimum)
// The auto-dismiss never fires while the toast has focus or the pointer is
// over it, so a keyboard user is not raced; it re-arms when both leave.
function toastAction(message, actionLabel, onClick, ms = 8000, dismissLabel = null, opts = {}) {
    const container = $('#toast-container');
    const el = document.createElement('div');
    const type = opts.type === 'error' ? 'error' : 'success';
    if (type === 'error') ms = Math.max(ms, toastMs(message, 'error'));
    el.className = `toast toast-${type}`;
    el.style.display = 'flex';
    el.style.alignItems = 'center';
    el.style.gap = '10px';
    const text = document.createElement('span');
    text.textContent = message;
    text.style.overflowWrap = 'anywhere';  // a long path breaks, the words around it do not
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn btn-sm btn-secondary';
    btn.textContent = actionLabel;
    let gone = false;
    // answered: the action or dismiss button was clicked. Focus goes back to
    // the row only when the toast is answered, or the toast itself still had
    // focus as it went — never on a plain auto-dismiss, which would yank the
    // caret out of whatever the user moved on to (#386 review: typing in Memo
    // past the timeout jumped to Payee).
    const remove = (answered) => {
        if (gone) return;
        gone = true;
        const hadFocus = el.contains(document.activeElement);
        el.remove();
        if (!answered && !hadFocus) return;
        const back = typeof opts.returnFocus === 'function' ? opts.returnFocus() : opts.returnFocus;
        if (back && document.contains(back) && typeof back.focus === 'function') focusFor(back, true);
    };
    btn.addEventListener('click', () => { try { onClick(); } finally { remove(true); } });
    el.appendChild(text);
    el.appendChild(btn);
    if (dismissLabel) {
        const no = document.createElement('button');
        no.type = 'button';
        no.className = 'btn btn-sm btn-secondary';
        no.textContent = dismissLabel;
        no.addEventListener('click', () => remove(true));
        el.appendChild(no);
    }
    container.appendChild(el);
    if (opts.posted) playPostSound();
    if (opts.focusOnShow) focusFor(btn, true);
    // auto-dismiss, but hold while the pointer or the keyboard is on it
    const arm = () => setTimeout(() => {
        if (gone) return;
        if (el.matches(':hover') || el.contains(document.activeElement)) { arm(); return; }
        remove(false);
    }, ms);
    arm();
}

// Modal accessibility: the dialog takes focus when it opens, Tab and
// Shift+Tab cycle inside it, Escape closes it, and focus returns to
// whatever opened it. (Audit finding 3: role/aria-modal live on #modal in
// index.html; this is the behaviour half.)
let _modalOpener = null;

// Each close of a dialog counts (closeModal). A step that waited on the
// server asks whether the dialog it came from was closed meanwhile before
// it opens a dialog again: one closed while a save was still finishing
// stays closed (the Bills list's waivers and holds, 2.33.1).
let _modalCloses = 0;
function modalCloseCount() { return _modalCloses; }

// The control the open dialog hands focus back to when it closes, and a
// stand-in for it: a page drawn again under the dialog replaces its
// controls, the opener with them (BillsPage.listBehind).
function modalOpener() { return _modalOpener; }
function setModalOpener(el) { _modalOpener = el || null; }

// The control a dialog opens from (NEW-320). The focused control, as a
// rule; but WebKit (Safari, the Mac app) does not focus a button that is
// clicked, so a dialog opened with the mouse found the page's body
// focused, and closing it left the keyboard on the page. The control last
// pressed (a pointer press or a click on a button, a link or another
// control, caught at the document before its own handler) stands in for
// it then: while the body (or a box holding the pressed control, not a
// control itself) has focus, the press is the latest input (no key since)
// and is under _PRESSED_FRESH_MS old, and the control is still in the
// document. One press opens one dialog. Where the browser focused the
// pressed control (Chromium), it is the focused control: nothing changes.
let _pressed = null;  // { el, at }
const _PRESSED_FRESH_MS = 10000;
const _PRESSED_CONTROL = 'button, a[href], input, select, textarea, summary, [role="button"], [role="menuitem"]';
const _PRESSED_SEL = `${_PRESSED_CONTROL}, [tabindex]:not([tabindex="-1"])`;
function _notePressed(e) {
    const el = e && e.target && e.target.closest ? e.target.closest(_PRESSED_SEL) : null;
    _pressed = el ? { el, at: Date.now() } : null;
}
if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('pointerdown', _notePressed, true);
    // a click with no press before it: a screen reader's (VoiceOver's
    // VO-Space clicks without focusing either); one a script makes does
    // not replace a person's press
    document.addEventListener('click', (e) => { if (e.isTrusted || !_pressed) _notePressed(e); }, true);
    // a key pressed since: the keyboard's focus is the answer again
    document.addEventListener('keydown', (e) => {
        if (!['Shift', 'Control', 'Alt', 'Meta', 'CapsLock'].includes(e.key)) _pressed = null;
    }, true);
}
function dialogOpener() {
    const active = document.activeElement;
    const p = _pressed;
    _pressed = null;
    if (!p || Date.now() - p.at >= _PRESSED_FRESH_MS || !document.contains(p.el) || p.el === active) return active;
    const bare = !active || active === document.body || active === document.documentElement;
    // a box that took focus around the control (a scrolling list), not a
    // control of its own
    const box = !bare && active.contains(p.el) && !active.matches(_PRESSED_CONTROL);
    return bare || box ? p.el : active;
}

// What Tab can land on, before the browser's own rules thin it out.
const _TAB_SEL = 'a[href], area[href], button, input, select, textarea, summary, iframe, [tabindex], [contenteditable]:not([contenteditable="false"])';

// Drawn, as the browser's Tab judges it: display, visibility and a folded
// <details> all count. checkVisibility is the browser's own answer; an
// older browser is asked the long way.
function _drawn(el) {
    if (typeof el.checkVisibility === 'function') return el.checkVisibility({ visibilityProperty: true });
    return el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
}

// The controls Tab walks under `root`, in the order the browser's own Tab
// takes them: a tabindex above 0 first, lowest first, then everything
// else as the document has it. What the browser skips, this skips: a
// disabled control (a disabled fieldset's too), tabindex="-1" (a
// type-ahead's hidden select), anything not drawn (a folded chooser, a
// hidden input), and the radios of a group bar one: the checked one, or
// the first where none is checked (Chromium lands there from either
// side). From one of its own (`from`, the control Tab leaves) the whole
// group is stepped over.
function _tabStops(root, from) {
    const radio = (el) => (el.tagName === 'INPUT' && el.type === 'radio' && el.name) ? el.name : null;
    const all = [...root.querySelectorAll(_TAB_SEL)]
        .filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && _drawn(el));
    const picked = new Set(all.filter(el => radio(el) && el.checked).map(radio));
    const leaving = from ? radio(from) : null;
    const seen = new Set();
    const stops = all.filter(el => {
        const g = radio(el);
        if (!g) return true;
        if (g === leaving) return false;
        if (picked.has(g)) return el.checked;
        if (seen.has(g)) return false;
        seen.add(g);
        return true;
    });
    const ahead = stops.filter(el => el.tabIndex > 0).sort((a, b) => a.tabIndex - b.tabIndex);
    return ahead.concat(stops.filter(el => el.tabIndex === 0));
}

// A date or time field: Tab walks its own segments (month, day, year)
// before leaving it, and only the browser knows which has the caret.
function _hasSegments(el) {
    return !!el && el.tagName === 'INPUT' && /^(date|time|datetime-local|month|week)$/.test(el.type);
}

// Escape in a date or time field closes the field's calendar; WebKit
// sends the key on to the page too, where it closed the whole dialog with
// it, an unsaved invoice lost (macOS gate NEW-33, the owner's own
// keyboard). That Escape leaves the field instead, the dialog itself
// taking focus, so the next one closes the dialog. True when it was one.
// (Both Escape handlers, this file's and app.js's, ask.)
function escapeLeavesPicker(e) {
    if (!_hasSegments(e.target)) return false;
    const modal = document.getElementById('modal');
    const overlay = document.getElementById('modal-overlay');
    if (modal && overlay && !overlay.classList.contains('hidden') && modal.contains(e.target)) modal.focus();
    return true;
}

// Focus the app moves itself because of the keyboard — Tab inside a
// dialog, Back's return to the row left, a disabled button handing over —
// says so outright. WebKit counts focus moved in script as the keyboard's,
// and draws :focus-visible (the ring), only when the focus before it was
// the keyboard's, so in a dialog opened with a click Tab moved focus with
// no ring to see (macOS gate NEW-43, round 3). After a pointer, plain
// focus leaves the browser's own rule: no ring for a click.
function focusFor(el, keyboard) {
    if (!el) return false;
    try { el.focus(keyboard ? { focusVisible: true } : undefined); return true; } catch (e) { return false; }
}

// A skip link inside a long form or page (#266): hidden until the keyboard
// reaches it, then shown where it sits, so Tab from the top of an invoice
// offers "Skip to the line items" before the forty stops of the address
// block. The landing is the first control inside the target (a line's
// first box, the chart's filter), with the keyboard's ring on it.
function skipLinkHtml(target, text) {
    return `<a href="#" class="skip-link skip-link--inline" onclick="return skipTo(event, '${escapeHtml(target)}')">${escapeHtml(text)}</a>`;
}

function skipTo(e, target) {
    if (e && e.preventDefault) e.preventDefault();
    const root = document.querySelector(target);
    if (!root) return false;
    const into = root.matches(_TAB_SEL) && root.tabIndex >= 0 ? root : _tabStops(root, null)[0];
    if (into) { focusFor(into, true); return false; }
    // nothing to land on inside: the place itself, as the main skip link does
    root.setAttribute('tabindex', '-1');
    root.addEventListener('blur', () => root.removeAttribute('tabindex'), { once: true });
    focusFor(root, true);
    return false;
}

// Whether the last input was the keyboard (App.keyboardFocus), for focus
// the app moves after either.
function _byKeyboard() {
    return !!(window.App && typeof window.App.keyboardFocus === 'function' && window.App.keyboardFocus());
}

// Focus as Tab gives it: a text box's words selected, as the browser
// does; a textarea keeps its caret (the browser selects nothing there,
// and a note being edited must not vanish under the next keystroke).
function _tabTo(el) {
    if (!focusFor(el, true)) return;
    if (el.tagName === 'INPUT' && /^(text|search|url|tel|password|email|number)$/.test(el.type)) {
        try { el.select(); } catch (e) { /* not selectable */ }
    }
}

// ---- Data-entry preferences (#480) ---------------------------------------
// Two QuickBooks Desktop preferences, per user (the preference data_entry,
// set under Settings → My Preferences), both off by default so nothing
// changes for anyone who leaves them alone:
//   enter_moves   Enter in a form field moves to the next field; on the
//                 last field of a form that saves a record it moves to the
//                 Save button (#1316), and Enter there presses it. A
//                 type-ahead box and a text area keep their own Enter.
//   auto_decimal  a money field (class "money") typed without a decimal
//                 point takes the last two digits as cents: 12345 is
//                 $123.45, 5 is $0.05.
// App.init reads the preference once (DataEntryPrefs.load); the Settings
// checkboxes keep this copy current, so the key handlers stay synchronous.
const DataEntryPrefs = {
    enter_moves: false,
    auto_decimal: false,
    set(value) {
        const v = value || {};
        DataEntryPrefs.enter_moves = v.enter_moves === true;
        DataEntryPrefs.auto_decimal = v.auto_decimal === true;
    },
    value() {
        return { enter_moves: DataEntryPrefs.enter_moves, auto_decimal: DataEntryPrefs.auto_decimal };
    },
    // A raw fetch, as the theme's: the API wrapper's 401 handler would put
    // the sign-in up before auth.js has decided which one to show. Before
    // sign-in both stay off; auth.js reloads the page once signed in.
    load() {
        if (typeof fetch !== 'function') return Promise.resolve();
        const headers = {};
        try {
            const company = Store.get('slowbooks_company');
            if (company) headers['X-Company-Id'] = company;
        } catch (e) { /* no storage */ }
        return fetch('/api/preferences/data_entry', { credentials: 'same-origin', headers })
            .then(res => (res.ok ? res.json() : null))
            .then(data => DataEntryPrefs.set(data && data.value))
            .catch(() => { /* off */ });
    },
};

// The amount "12345" as "123.45" when the decimal point places itself; null
// when the text is left as typed (it has a point, or is not whole digits).
function autoDecimalValue(raw) {
    const s = String(raw == null ? '' : raw).trim();
    if (!/^-?\d+$/.test(s)) return null;
    const negative = s.startsWith('-');
    const cents = parseInt(s.replace('-', ''), 10);
    return (negative && cents ? '-' : '') + (cents / 100).toFixed(2);
}

function _isMoneyField(el) {
    return !!el && el.tagName === 'INPUT' && el.classList && el.classList.contains('money');
}

// A money field remembers, from the moment it takes focus, whether anything
// was typed and whether a decimal point was: a value already there (a saved
// bill's 500) is never divided, and "100." stays $100.00 even where the
// browser reports a number field's "100." as "100".
document.addEventListener('focusin', (e) => {
    if (!_isMoneyField(e.target)) return;
    e.target.dataset.typed = '';
    e.target.dataset.point = '';
}, true);
document.addEventListener('keydown', (e) => {
    if (!_isMoneyField(e.target)) return;
    if (e.key === '.' || e.key === ',' || e.key === 'Decimal') e.target.dataset.point = '1';
}, true);
document.addEventListener('input', (e) => {
    const el = e.target;
    if (!_isMoneyField(el) || el.dataset.placing) return;
    el.dataset.typed = '1';
    if (/[.,]/.test(el.value)) el.dataset.point = '1';
}, true);

// Places the point in one money field when the preference is on and the
// field was typed into without one. The page's own input listeners hear
// the new value (a line total, a running balance). True when it changed.
function placeDecimal(el) {
    if (!DataEntryPrefs.auto_decimal || !_isMoneyField(el)) return false;
    if (el.dataset.typed !== '1' || el.dataset.point === '1') return false;
    const placed = autoDecimalValue(el.value);
    el.dataset.typed = '';
    if (placed === null) return false;
    el.value = placed;
    el.dataset.point = '1';
    el.dataset.placing = '1';
    try { el.dispatchEvent(new Event('input', { bubbles: true })); } finally { delete el.dataset.placing; }
    return true;
}

// Leaving the field (change comes before the field's own onchange, in the
// capture phase), Enter in it (before the quick row's post or the form's
// submit read it) and a form being sent (Save clicked with the caret
// still in an amount) all place the point first.
document.addEventListener('change', (e) => { placeDecimal(e.target); }, true);
document.addEventListener('keydown', (e) => { if (e.key === 'Enter') placeDecimal(e.target); }, true);
document.addEventListener('submit', (e) => {
    if (!DataEntryPrefs.auto_decimal || !e.target || !e.target.querySelectorAll) return;
    e.target.querySelectorAll('input.money').forEach(placeDecimal);
}, true);

// ---- An amount refused in SlowBooks Pro's own words (#1442) ---------------
// An amount box is the app's amount box (class "money", type "number") with
// no browser limits of its own: no min, step "any". A minus, a zero where an
// amount is wanted or a figure finer than a cent is sent, and the server's
// sentence is the one shown; the browser's own bubble stopped the save
// before, and in the desktop app's window it never showed, so Save did
// nothing visible. A form opts in with data-amount-form, and its save hands
// a refusal to AmountProblem.show(form, err) beside its toast:
//   - the sentence goes under the box it is about, said to a screen reader
//     (role="alert", the box described by it); the box is marked invalid and
//     has the keyboard; typing in it takes the sentence away
//   - the box is the field a 422 entry's loc names, found in the form by
//     data-field or name; a sentence about a line of a table, or about no
//     one field, goes on the form's own line above its buttons
//   - a route's own sentence (a 400, or a 422 in words) is put at a box by
//     how it starts: AmountProblem.show(form, err, { amount: ['Transfer
//     amount'] }); a 400 about no box stays a toast only
// A required amount left blank, or one the browser cannot read as a number,
// is said the same way, in the words the server uses for those ("Amount is
// required.", "Amount must be a number."), in place of the browser's bubble.
// The Bank Rule form (#1428) has its own fixed line under its two boxes.
const AmountProblem = {
    _seq: 0,
    // The field a 422 entry is about: the last name in its loc, or null for
    // an entry about a line (its loc has the line's number) or the whole body.
    field(loc) {
        const parts = (Array.isArray(loc) ? loc : []).filter(p => p !== 'body');
        if (!parts.length || parts.some(p => typeof p !== 'string')) return null;
        return parts[parts.length - 1];
    },
    // The form's field of that name (data-field first, then name).
    box(form, field) {
        if (!form || !field || typeof form.querySelector !== 'function') return null;
        const key = String(field).replace(/["\\\]]/g, '');
        const el = form.querySelector(`[data-field="${key}"]`) || form.querySelector(`[name="${key}"]`);
        return el && el.type !== 'hidden' ? el : null;
    },
    // The field a route's own sentence is about, by how it starts: `about`
    // is { field: ['Transfer amount', ...] }.
    aboutField(detail, about) {
        if (typeof detail !== 'string' || !about) return null;
        for (const [field, leads] of Object.entries(about)) {
            if ((leads || []).some(lead => detail.startsWith(lead))) return field;
        }
        return null;
    },
    // A refused save: the box it is about (or null) and the sentence, or null
    // when it is not shown on the form. A 422 always is: at the field its loc
    // names, or on the form's own line. A route's own sentence (a 400 or a
    // 422 with words, not a list) goes at the field `about` names for it; a
    // 400 about no amount is left to the toast, as a 409's dialog or a 403's
    // password is left to its own way of being shown.
    read(form, err, about) {
        if (!err || (err.status !== 422 && err.status !== 400)) return null;
        const detail = err.detail;
        if (Array.isArray(detail)) {
            if (err.status !== 422) return null;
            const boxOf = d => AmountProblem.box(form, AmountProblem.field(d && d.loc));
            const first = detail.map(boxOf).find(Boolean) || null;
            if (!first) return { box: null, message: err.message };
            const said = detail.filter(d => boxOf(d) === first).map(d => d && (d.message || d.msg)).filter(Boolean);
            return { box: first, message: said.join(' ') || err.message };
        }
        const field = AmountProblem.aboutField(detail, about);
        const box = field ? AmountProblem.box(form, field) : null;
        if (!box && err.status !== 422) return null;
        return { box, message: err.message };
    },
    // Shows a refused save on its form; true when it was a 422 and is shown.
    show(form, err, about) {
        const problem = AmountProblem.read(form, err, about);
        if (!problem || !problem.message) return false;
        AmountProblem.say(form, problem.box, problem.message);
        return true;
    },
    // The sentence on the form, at `box` when there is one.
    say(form, box, message) {
        if (!form) return;
        AmountProblem.clear(form);
        const line = document.createElement('div');
        line.id = `amount-problem-${++AmountProblem._seq}`;
        line.className = 'amount-problem';
        line.setAttribute('role', 'alert');
        line.style.cssText = 'color:var(--danger); font-size:12px; margin-top:4px;';
        line.textContent = message;
        const group = box && box.closest ? box.closest('.form-group') : null;
        if (group && form.contains(group)) {
            group.appendChild(line);
        } else {
            // its own line above the buttons. Where the buttons sit in a
            // footer row beside the totals (a flex row: the journal entry
            // form, Quick Entry, Edit Deposit), the line goes above that row:
            // inside it, it took a place in the row and squeezed Save Journal
            // Entry onto three lines (#1455)
            const actions = form.querySelector('.form-actions');
            const row = actions ? actions.parentNode : null;
            const inRow = row && row !== form && row.style && /flex/.test(row.style.display || '');
            const before = inRow ? row : actions;
            if (before && before.parentNode) before.parentNode.insertBefore(line, before);
            else form.appendChild(line);
        }
        const kept = box ? box.getAttribute('aria-describedby') : null;
        if (box) {
            box.setAttribute('aria-describedby', kept ? `${kept} ${line.id}` : line.id);
            box.setAttribute('aria-invalid', 'true');
        }
        form._amountProblem = { box, line, kept };
        if (box && typeof box.focus === 'function') box.focus();
    },
    clear(form) {
        const p = form && form._amountProblem;
        if (!p) return;
        form._amountProblem = null;
        if (p.line && p.line.parentNode) p.line.parentNode.removeChild(p.line);
        if (p.box) {
            if (p.kept) p.box.setAttribute('aria-describedby', p.kept);
            else p.box.removeAttribute('aria-describedby');
            p.box.removeAttribute('aria-invalid');
        }
    },
    // What the box is called, for "<name> is required.": its label's own
    // words (not its hint's), or what the calculator tape calls it.
    label(el) {
        const clean = s => String(s || '').replace(/\s+/g, ' ').replace(/\s*\*\s*$/, '').trim();
        const words = (node) => {
            let s = '';
            for (const n of node.childNodes || []) {
                if (n.nodeType === 3) s += n.textContent;
                else if (n.nodeType === 1 && !(n.classList && n.classList.contains('hint-wrap'))
                    && n.getAttribute('aria-hidden') !== 'true' && n.tagName !== 'BUTTON') s += words(n);
            }
            return s;
        };
        const aria = clean(el.getAttribute('aria-label'));
        if (aria) return aria;
        const label = el.labels && el.labels[0];
        const named = label ? clean(words(label)) : '';
        return named || QuickMath.boxName(el);
    },
    // The amount boxes in the rows of a table (a bill's lines, a payment's
    // Apply column, a deposit's other lines): their form adds them up in
    // cents before it sends them, so a figure finer than a cent would be
    // rounded there and never reach the server's refusal. The save hands its
    // row boxes here first, before its own sums: the first one finer than a
    // cent, or with a minus where the rows take none, is said at that box in
    // the server's words ("Apply to 1001 is in whole cents; 10.005 isn't.")
    // and as a toast. True when one was refused (the save stops there).
    rows(form, boxes, { negative = false } = {}) {
        for (const box of boxes || []) {
            const message = AmountProblem.rowProblem(box, negative);
            if (!message) continue;
            AmountProblem.say(form, box, message);
            toast(message, 'error');
            return true;
        }
        return false;
    },
    // What is wrong with one row's figure, or null.
    rowProblem(box, negative) {
        if (!box || box.disabled || box.readOnly) return null;
        const raw = String(box.value == null ? '' : box.value).trim();
        if (raw === '') {
            return box.validity && box.validity.badInput ? `${AmountProblem.label(box)} must be a number.` : null;
        }
        const n = Number(raw);
        if (!Number.isFinite(n)) return `${AmountProblem.label(box)} must be a number.`;
        if (AmountProblem.finerThanCents(raw, n)) {
            return `${AmountProblem.label(box)} is in whole cents; ${AmountProblem.plain(raw, n)} isn't.`;
        }
        if (!negative && n < 0) return `${AmountProblem.label(box)} can't be negative.`;
        return null;
    },
    // Whether a figure has a digit other than 0 past the cents, judged on
    // the digits typed (as the server judges them), not on a float.
    finerThanCents(raw, n) {
        const m = /^[+-]?\d*(?:\.(\d*))?$/.exec(raw);
        if (m) return /[1-9]/.test((m[1] || '').slice(2));
        const c = n * 100;
        return Math.abs(c - Math.round(c)) > 1e-9 * Math.max(1, Math.abs(c));
    },
    // The figure as the server's sentence writes it: no trailing zeros.
    plain(raw, n) {
        if (!/^[+-]?\d*(?:\.\d*)?$/.test(raw)) return String(n);
        const s = raw.replace(/^\+/, '');
        return s.includes('.') ? s.replace(/0+$/, '').replace(/\.$/, '') : s;
    },
    // The browser's own check, said in the app's words: only for an amount
    // box that is the first field the browser would stop on.
    invalid(e) {
        const el = e.target;
        const form = el && el.form;
        if (!form || !form.hasAttribute || !form.hasAttribute('data-amount-form')) return;
        if (AmountProblem._said === form) { e.preventDefault(); return; }
        const first = [...form.elements].find(f => f.willValidate && f.validity && !f.validity.valid);
        if (first !== el || el.tagName !== 'INPUT' || el.type !== 'number'
            || !(el.classList && el.classList.contains('money'))) return;
        const v = el.validity;
        const name = AmountProblem.label(el);
        const message = v.badInput ? `${name} must be a number.` : v.valueMissing ? `${name} is required.` : '';
        if (!message) return;
        e.preventDefault();
        // the other fields the browser stops on wait for the next Save
        AmountProblem._said = form;
        setTimeout(() => { AmountProblem._said = null; }, 0);
        AmountProblem.say(form, el, message);
        toast(message, 'error');
    },
};
// invalid does not bubble: caught on the way down
document.addEventListener('invalid', (e) => { AmountProblem.invalid(e); }, true);
document.addEventListener('input', (e) => {
    // a form, or a dialog of rows saved by a button (data-amount-form)
    const form = e.target && (e.target.form || (e.target.closest && e.target.closest('form, [data-amount-form]')));
    const p = form && form._amountProblem;
    if (p && (!p.box || p.box === e.target)) AmountProblem.clear(form);
}, true);
document.addEventListener('submit', (e) => { AmountProblem.clear(e.target); }, true);

// The fields Enter moves between: what Tab reaches, less the buttons and
// links (Enter on one of those does what it says).
function _enterFields(root) {
    return _tabStops(root, null).filter(el =>
        /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)
        && !/^(button|submit|reset|image|file)$/.test(el.type));
}

// Whether Enter in this control is the control's own: a text area's new
// line, a type-ahead box's pick while its list is open, a button's press.
// Those never move. A type-ahead box whose list is closed moves on, as a
// select does (the box's own handler has already taken an Enter it needed:
// it prevents it, and the form's handler leaves a prevented key alone).
function _ownsEnter(el) {
    if (!el || !el.tagName) return true;
    if (el.tagName === 'TEXTAREA' || el.isContentEditable) return true;
    if (el.getAttribute && el.getAttribute('role') === 'combobox') {
        return el.getAttribute('aria-expanded') === 'true' || !el.closest('.cbx');
    }
    if (el.tagName !== 'INPUT' && el.tagName !== 'SELECT') return true;
    return el.tagName === 'INPUT' && /^(button|submit|reset|image|file)$/.test(el.type);
}

// Enter moves to the next field when the preference is on. Returns true
// when the key was taken (moved); false leaves Enter to the caller: in a
// form that saves a record the last field goes on to Save (SaveKeys,
// below), in the register's quick row the last amount posts. `root` holds the fields in order (a form, the
// register's quick row).
function enterMovesOn(e, root) {
    if (!DataEntryPrefs.enter_moves || e.key !== 'Enter') return false;
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.isComposing) return false;
    if (e.defaultPrevented) return false;  // a control took it (a pick from an open list)
    const el = e.target;
    if (_ownsEnter(el) || !root || !root.contains(el)) return false;
    const fields = _enterFields(root);
    const i = fields.indexOf(el);
    if (i < 0 || i === fields.length - 1) return false;  // the last one stays
    e.preventDefault();
    _tabTo(fields[i + 1]);
    return true;
}

// The save keys (#1316), one rule for every form (a dialog's, Settings, a
// page's own): Ctrl+Enter (⌘Return on a Mac) saves through the form's main
// button, from any of its fields, a notes box included; on Record Payment
// and the card charge too, whose Save & New has no key of its own. Plain
// Enter never saves a record: in a form with lines it belongs to the line,
// in a notes box it breaks the line, and a save there would post a
// half-finished document. It moves on when the Enter preference is on, and
// from the last field on to the main button, and otherwise stays where it
// is. Enter on a button still presses that button. Which
// forms save a record is read off the form itself (SaveKeys.savesRecord):
// a main button that reads "Save <Thing>". Every other form (Pay Bills, a
// statement's Generate PDF, Begin Reconciliation, a passphrase) keeps plain
// Enter as the browser has it. The Quick Entry screens and the register's
// quick row keep their own keys, and sign-in is not a save.
const SaveKeys = {
    EXEMPT: '#qe-form, #bqe-form, #auth-form',
    // A form whose main button reads "Save …" but which asks one thing
    // rather than saving a record (Set your password, a bank connection's
    // new token or webhook secret) says so with this mark, and plain Enter
    // answers it
    PROMPT: 'data-enter-submits',
    // Whether this is a Mac, as the app tells (App.isMac, navigator.platform)
    mac() {
        return typeof App !== 'undefined' && !!App && typeof App.isMac === 'function' && !!App.isMac();
    },
    // The save keys' modifier: Ctrl, or on a Mac ⌘ or Ctrl (one of them,
    // not both); never with Alt or Shift
    _mod(e) {
        if (!e || e.altKey || e.shiftKey || e.isComposing) return false;
        return SaveKeys.mac() ? (e.metaKey !== e.ctrlKey) : (e.ctrlKey && !e.metaKey);
    },
    // Ctrl+Enter, or ⌘Return on a Mac (where Ctrl+Return saves too)
    isSaveKey(e) {
        return !!e && e.key === 'Enter' && SaveKeys._mod(e);
    },
    // Ctrl+S, or ⌘S on a Mac (Ctrl+S there too): the open dialog's form
    // is sent (app.js)
    isSaveS(e) {
        return !!e && (e.key === 's' || e.key === 'S') && SaveKeys._mod(e);
    },
    // The key as a person reads it, and as aria-keyshortcuts spells it
    shown() {
        return SaveKeys.mac() ? { text: '⌘Return', aria: 'Meta+Enter' } : { text: 'Ctrl+Enter', aria: 'Control+Enter' };
    },
    // The form a key in `el` belongs to, or null where these keys are not
    // the rule (Quick Entry, the register's quick row, sign-in)
    formOf(el) {
        const form = el && (el.form || (el.closest && el.closest('form')));
        if (!form || !form.matches || form.matches(SaveKeys.EXEMPT)) return null;
        if (el.closest && el.closest('#reg-quick-entry')) return null;
        return form;
    },
    // The form's main button: its first submit that is not Save & New. A
    // button outside the form names it with form="…" (Settings).
    mainButton(form) {
        const own = [...form.querySelectorAll('button[type="submit"], input[type="submit"], button:not([type])')];
        const out = form.id ? [...document.querySelectorAll(`button[type="submit"][form="${form.id}"]`)] : [];
        return own.concat(out).find(b => !b.hasAttribute('data-save-new')) || null;
    },
    // Whether the form saves a record, the one thing that decides what
    // plain Enter does in it: its main button reads "Save <Thing>" (Save
    // Customer, Save Transfer), or it is an edit opened from a report line,
    // whose Save reads Void and Replace (Replace.mark). A form whose main
    // button says something else (Pay Selected Bills, Generate PDF, Begin
    // Reconciliation, Make this change) does not, and neither does a form
    // with no button to send it, or one marked a prompt (PROMPT).
    savesRecord(form) {
        if (!form || (form.hasAttribute && form.hasAttribute(SaveKeys.PROMPT))) return false;
        if (form.dataset && form.dataset.replaceOf) return true;
        const button = SaveKeys.mainButton(form);
        return !!button && /^Save\b/.test(String(button.textContent || '').trim());
    },
    // Sends the form through its main button; a button that is disabled or
    // hidden (a read-only sign-in, a save under way) sends nothing.
    save(form) {
        const button = SaveKeys.mainButton(form);
        if (!button || button.disabled || (button.closest && button.closest('.hidden, [hidden]'))) return false;
        form.requestSubmit(button);
        return true;
    },
    // Ctrl+Enter that took a picker's highlighted name (combobox.js): the
    // form is sent once the name's own change work is done, as if the key
    // had come a moment later. That work runs after a tick (an invoice's
    // totals and tax) or over the network (its terms' due date, a payment's
    // open invoices), and a save sent at once carried the old values with
    // the new name.
    async saveWhenSettled(form) {
        if (!form || !form.dataset || form.dataset.savePending) return;
        form.dataset.savePending = '1';
        try {
            for (;;) {
                await new Promise(resolve => setTimeout(resolve, 0));
                if (typeof API === 'undefined' || typeof API.busy !== 'function' || !API.busy()) break;
                await API.idle();
            }
        } finally {
            delete form.dataset.savePending;
        }
        if (!form.isConnected) return;
        SaveKeys.save(form);
    },
    // A form that keeps its own keys (Quick Entry, sign-in) still walks its
    // fields when the Enter preference is on, as it did before these keys:
    // Enter moves on, and from the last field, a select, it sends the form
    // (a select's Enter never sends one by itself).
    ownKeys(e) {
        if (!DataEntryPrefs.enter_moves) return;
        const el = e.target;
        const form = el && el.form;
        if (!form || !form.matches || !form.matches(SaveKeys.EXEMPT)) return;
        if (enterMovesOn(e, form)) return;
        if (el.tagName === 'SELECT' && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey
            && form.querySelector('button[type="submit"], input[type="submit"], button:not([type])')) {
            e.preventDefault();
            form.requestSubmit();
        }
    },
    handle(e) {
        if (e.key !== 'Enter' || e.defaultPrevented || e.isComposing) return;
        const el = e.target;
        const form = SaveKeys.formOf(el);
        if (!form) { SaveKeys.ownKeys(e); return; }
        if (SaveKeys.isSaveKey(e)) {
            e.preventDefault();
            // a key held down is one save, not one for every repeat, and
            // none while a picker's save waits (saveWhenSettled)
            if (!e.repeat && !(form.dataset && form.dataset.savePending)) SaveKeys.save(form);
            return;
        }
        if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        if (_ownsEnter(el)) return;  // a notes box's new line, a button's press, an open list's pick
        if (enterMovesOn(e, form)) return;
        // the last field of a form that saves a record, with the Enter
        // preference on, goes on to its main button; Enter there presses
        // it, as on any button
        if (DataEntryPrefs.enter_moves && SaveKeys.savesRecord(form)) {
            e.preventDefault();
            SaveKeys.toSave(form, el);
            return;
        }
        // a form that saves no record (Pay Bills, Generate PDF, a
        // passphrase) is sent by Enter, as the browser does it; from its
        // last field, a select, with the Enter preference on, it is sent
        // here (a select's Enter never sends a form by itself)
        if (!SaveKeys.savesRecord(form)) {
            if (DataEntryPrefs.enter_moves && el.tagName === 'SELECT') {
                e.preventDefault();
                SaveKeys.save(form);
            }
            return;
        }
        e.preventDefault();  // plain Enter never saves a record
    },
    // Enter in the last field of a form that saves a record, with the
    // Enter preference on: focus goes to the main button, when it can be
    // pressed. Any other field stays where it is.
    toSave(form, el) {
        const fields = _enterFields(form);
        if (!fields.length || fields[fields.length - 1] !== el) return false;
        const button = SaveKeys.mainButton(form);
        if (!button || button.disabled || (button.closest && button.closest('.hidden, [hidden]'))) return false;
        _tabTo(button);
        return document.activeElement === button;
    },
    // The main button of each form under `root` (or of `root`, a form) says
    // its key: openModal, and Replace.mark after it changes the button's
    // words. A title a page wrote is left alone.
    label(root) {
        if (!root || !root.querySelectorAll) return;
        const key = SaveKeys.shown();
        const forms = root.matches && root.matches('form') ? [root] : root.querySelectorAll('form');
        for (const form of forms) {
            if (form.matches(SaveKeys.EXEMPT)) continue;
            const button = SaveKeys.mainButton(form);
            if (!button) continue;
            const ours = button.dataset && button.dataset.saveKey === '1';
            if (button.hasAttribute('aria-keyshortcuts') && !ours) continue;
            button.setAttribute('aria-keyshortcuts', key.aria);
            if (!button.title || ours) {
                button.title = `${button.textContent.trim()} (${key.text})`;
                if (button.dataset) button.dataset.saveKey = '1';
            }
        }
    },
};
if (typeof document !== 'undefined') document.addEventListener('keydown', SaveKeys.handle);

// Save & New (#1316; Receive Payment's #1006 and the card charge's #1011
// were the first): a second submit beside the main one on the forms people
// enter in runs. It saves as the main button does, then opens a fresh form
// of the same kind. A form opened to change a record has no Save & New.
const SaveAndNew = {
    // The button, after the form's main one so the main one stays the
    // form's first submit. `thing` is the record's word, lower case.
    html(thing) {
        return `<button type="submit" class="btn btn-primary" data-write data-save-new
                        title="Save this ${escapeHtml(thing)} and start the next one">Save &amp; New</button>`;
    },
    // Whether this submit came from Save & New
    asked(e) {
        return !!(e && e.submitter && e.submitter.hasAttribute && e.submitter.hasAttribute('data-save-new'));
    },
    // After the save: the page under is redrawn as App.refresh redraws it,
    // then `open` puts the fresh form over it. A document under the form (a
    // customer's page the invoice was started from) is left as it is: its
    // route would open it again over the new form.
    async next(open) {
        const { route, param } = App.matchRoute(App.parseHash(location.hash || '#/').path);
        if (!App._dialogUnder && !(route && route.document && param !== null)) {
            closeModal({ keepAddress: true });
            await App.navigate(location.hash);
        }
        await open();
    },
};

// The date keys (#566), QuickBooks-style, in every <input type="date">:
// + and - step the date a day, T is today, M and H the first and last day
// of its month, Y and R the first and last day of its year. One delegated
// handler, so a date box drawn later gets them too. The box's own change
// and input events fire, so a filter wired to onchange still redraws.
const DateKeys = {
    // The date the key makes from `iso` (today when the box is empty), or
    // null for a key that is not one of these.
    step(iso, key, today = new Date()) {
        const k = String(key || '');
        const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
        const base = m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]))
            : new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()));
        const y = base.getUTCFullYear(), mo = base.getUTCMonth(), d = base.getUTCDate();
        let out;
        if (k === '+' || k === '=' || k === 'Add') out = Date.UTC(y, mo, d + 1);
        else if (k === '-' || k === 'Subtract') out = Date.UTC(y, mo, d - 1);
        else if (k === 't' || k === 'T') out = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
        else if (k === 'm' || k === 'M') out = Date.UTC(y, mo, 1);
        else if (k === 'h' || k === 'H') out = Date.UTC(y, mo + 1, 0);
        else if (k === 'y' || k === 'Y') out = Date.UTC(y, 0, 1);
        else if (k === 'r' || k === 'R') out = Date.UTC(y, 11, 31);
        else return null;
        return new Date(out).toISOString().slice(0, 10);
    },
    // True when the key was taken: the box's value is the new date.
    handle(e) {
        const el = e.target;
        if (!el || el.tagName !== 'INPUT' || el.type !== 'date') return false;
        if (el.readOnly || el.disabled || e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return false;
        const next = DateKeys.step(el.value, e.key);
        if (next === null) return false;
        e.preventDefault();
        if (next !== el.value) {
            el.value = next;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }
        return true;
    },
};
document.addEventListener('keydown', DateKeys.handle, true);

// QuickMath (#696), as QuickBooks Desktop has it: +, -, * or / typed in an
// amount box that already holds a figure opens a calculator tape under the
// box, its first term the box's figure ("12.50 + "). The tape is a text
// box (a number box shows no expression and reports none). = or Enter
// works the sum out and puts it in the amount box, rounded to the box's
// own places, with the box's input and change events, so the line and the
// form total follow; Tab does the same and moves on; Escape closes the
// tape and leaves the amount as it was. A minus typed in an empty box is
// still a sign. One delegated handler, as DateKeys.
const QuickMath = {
    // The sum as a fraction of BigInts [numerator, denominator], worked out
    // exactly (no eval): a recursive descent over numbers, + - * / and
    // parentheses, * and / before + and -. { value } or { error } where the
    // error is 'divide' (by zero), 'unfinished' (an operator or a
    // parenthesis waiting for more) or 'invalid' (anything else).
    evaluate(text) {
        const src = String(text == null ? '' : text)
            .replace(/[−–]/g, '-').replace(/×/g, '*').replace(/÷/g, '/');
        const tokens = [];
        const re = /\s*(?:(\d[\d,]*\.?\d*|\.\d+)|([-+*/()]))/y;
        let at = 0;
        while (at < src.length) {
            if (/^\s*$/.test(src.slice(at))) break;
            re.lastIndex = at;
            const m = re.exec(src);
            if (!m) return { error: 'invalid' };
            tokens.push(m[1] !== undefined ? { num: QuickMath._parse(m[1].replace(/,/g, '')) } : { op: m[2] });
            at = re.lastIndex;
        }
        if (!tokens.length) return { error: 'unfinished' };
        let i = 0;
        const fail = (kind) => { throw new Error(kind); };
        const peek = () => tokens[i];
        const factor = () => {
            const t = tokens[i++];
            if (!t) fail('unfinished');
            if (t.op === '-') { const [n, d] = factor(); return [-n, d]; }
            if (t.op === '+') return factor();
            if (t.op === '(') {
                const v = sum();
                if (!peek()) fail('unfinished');
                if (peek().op !== ')') fail('invalid');
                i++;
                return v;
            }
            if (t.num) return t.num;
            return fail('invalid');
        };
        const term = () => {
            let v = factor();
            while (peek() && (peek().op === '*' || peek().op === '/')) {
                const op = tokens[i++].op;
                const w = factor();
                if (op === '*') v = QuickMath._norm(v[0] * w[0], v[1] * w[1]);
                else {
                    if (w[0] === 0n) fail('divide');
                    v = QuickMath._norm(v[0] * w[1], v[1] * w[0]);
                }
            }
            return v;
        };
        const sum = () => {
            let v = term();
            while (peek() && (peek().op === '+' || peek().op === '-')) {
                const op = tokens[i++].op;
                const w = term();
                const n = op === '+' ? v[0] * w[1] + w[0] * v[1] : v[0] * w[1] - w[0] * v[1];
                v = QuickMath._norm(n, v[1] * w[1]);
            }
            return v;
        };
        try {
            const value = sum();
            if (i < tokens.length) return { error: 'invalid' };
            return { value };
        } catch (e) {
            if (/^(divide|unfinished|invalid)$/.test(e.message)) return { error: e.message };
            throw e;
        }
    },
    _parse(s) {
        const [whole, frac = ''] = s.split('.');
        return QuickMath._norm(BigInt((whole || '0') + frac), 10n ** BigInt(frac.length));
    },
    _norm(n, d) {
        if (d < 0n) { n = -n; d = -d; }
        let a = n < 0n ? -n : n, b = d;
        while (b) [a, b] = [b, a % b];
        return a > 1n ? [n / a, d / a] : [n, d];
    },
    // The fraction as the box shows a figure: rounded half away from zero
    // to `places`, and never fewer than two decimals ("150.00").
    format(value, places = 2) {
        const [n, d] = value;
        const scale = 10n ** BigInt(places);
        const abs = n < 0n ? -n : n;
        let q = (abs * scale) / d;
        if ((abs * scale) % d * 2n >= d) q += 1n;
        let digits = q.toString().padStart(places + 1, '0');
        let out = places ? `${digits.slice(0, -places)}.${digits.slice(-places)}` : digits;
        if (places > 2) out = out.replace(/0+$/, '').replace(/\.(\d?)$/, (m, x) => `.${x.padEnd(2, '0')}`);
        return (n < 0n && q > 0n ? '-' : '') + out;
    },
    // The sum worked out for the box: { text } or { error, message }.
    result(expr, places = 2) {
        const r = QuickMath.evaluate(expr);
        if (r.error) return { error: r.error, message: QuickMath.MESSAGES[r.error] };
        return { text: QuickMath.format(r.value, places) };
    },
    MESSAGES: {
        divide: 'This divides by zero. Change the sum, or press Escape to keep the amount as it was.',
        unfinished: 'The sum is not finished. Add a number, or press Escape to keep the amount as it was.',
        invalid: 'Only numbers, + - * / and parentheses work here. Fix the sum, or press Escape.',
    },
    // The boxes it works in: an amount (step 0.01, or a money field such as
    // a line's rate) that can be typed in.
    isAmountBox(el) {
        if (!el || el.tagName !== 'INPUT' || el.type !== 'number') return false;
        if (el.readOnly || el.disabled) return false;
        const step = el.getAttribute ? el.getAttribute('step') : el.step;
        return step === '0.01' || !!(el.classList && el.classList.contains('money'));
    },
    // The box's decimal places: its step's, two at least.
    places(el) {
        const step = String((el.getAttribute ? el.getAttribute('step') : el.step) || '');
        const m = /^0?\.(\d+)$/.exec(step);
        return Math.max(2, m ? m[1].length : 2);
    },
    // What the box is called, for the tape's own name: its label, its
    // aria-label, or a line table's column ("Rate, line 2").
    boxName(el) {
        const clean = (s) => String(s || '').replace(/\s+/g, ' ').replace(/\s*\*\s*$/, '').trim();
        const aria = clean(el.getAttribute('aria-label'));
        if (aria) return aria;
        const by = el.getAttribute('aria-labelledby');
        if (by) {
            const t = clean(by.split(/\s+/).map(id => (document.getElementById(id) || {}).textContent || '').join(' '));
            if (t) return t;
        }
        if (el.labels && el.labels.length) {
            const t = clean(el.labels[0].textContent);
            if (t) return t;
        }
        const cell = el.closest && el.closest('td');
        const table = cell && cell.closest('table');
        if (table && table.tHead && table.tHead.rows.length) {
            const head = table.tHead.rows[table.tHead.rows.length - 1].cells[cell.cellIndex];
            const t = clean(head && head.textContent);
            const row = cell.parentElement;
            const body = row && row.parentElement;
            const n = body && body.tagName === 'TBODY' ? [...body.rows].indexOf(row) + 1 : 0;
            if (t) return n > 0 ? `${t}, line ${n}` : t;
        }
        return clean(el.placeholder) || 'the amount';
    },
    _open: null,
    // The keydown handler: opens the tape from an amount box, and keeps the
    // tape's own keys. True when the key was taken.
    handle(e) {
        const open = QuickMath._open;
        if (open && e.target === open.input) return QuickMath._tapeKey(e, open);
        const el = e.target;
        if (!QuickMath.isAmountBox(el) || e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return false;
        if (!['+', '-', '*', '/'].includes(e.key)) return false;
        if (typeof placeDecimal === 'function') placeDecimal(el);
        if (String(el.value).trim() === '') return false;  // a leading minus is a sign
        e.preventDefault();
        e.stopPropagation();
        QuickMath.show(el, e.key);
        return true;
    },
    _tapeKey(e, open) {
        e.stopPropagation();  // the tape's keys are its own: no dialog Escape, no form Enter
        if (e.key === 'Escape') { e.preventDefault(); QuickMath.close(true); return true; }
        if (e.key === 'Enter' || e.key === '=') { e.preventDefault(); QuickMath.commit(); return true; }
        if (e.key === 'Tab') { e.preventDefault(); QuickMath.commit(e.shiftKey ? -1 : 1); return true; }
        if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return false;
        if (e.code === 'NumpadDecimal' && e.key !== '.') {
            e.preventDefault();
            open.input.setRangeText('.', open.input.selectionStart, open.input.selectionEnd, 'end');
            open.input.dispatchEvent(new Event('input', { bubbles: true }));
            return true;
        }
        if (e.key.length === 1 && !/[\d.,+\-*/() ]/.test(e.key)) { e.preventDefault(); return true; }
        return false;
    },
    show(box, op) {
        QuickMath.close(false);
        const tape = document.createElement('div');
        tape.className = 'qmath';
        tape.id = 'qmath';
        const name = `Calculator for ${QuickMath.boxName(box)}`;
        tape.innerHTML = `<input id="qmath-input" class="qmath-input" type="text" inputmode="decimal"
                autocomplete="off" spellcheck="false" aria-describedby="qmath-hint qmath-status">
            <div id="qmath-status" class="qmath-status" role="status" aria-live="polite"></div>
            <div id="qmath-hint" class="qmath-hint">Enter or = puts it in · Esc cancels</div>`;
        const input = tape.querySelector('input');
        input.setAttribute('aria-label', name);
        input.value = `${box.value} ${op} `;
        // in the box's own place in the page, so a dialog's name and its
        // modal reading take it in; outside a label that wraps the box
        const wrap = box.closest('label');
        (wrap || box).insertAdjacentElement('afterend', tape);
        const open = { box, tape, input, status: tape.querySelector('.qmath-status'), places: QuickMath.places(box) };
        open.place = () => QuickMath._place(open);
        open.left = () => setTimeout(() => {
            if (QuickMath._open !== open) return;
            if (!box.isConnected || (document.activeElement !== input && !tape.contains(document.activeElement))) {
                QuickMath.close(false);
            }
        }, 0);
        QuickMath._open = open;
        input.addEventListener('input', () => QuickMath._preview(open));
        input.addEventListener('focusout', open.left);
        window.addEventListener('scroll', open.place, true);
        window.addEventListener('resize', open.place);
        QuickMath._place(open);
        input.focus();
        const end = input.value.length;
        input.setSelectionRange(end, end);
    },
    // Under the box (over it near the bottom of the window), inside the
    // window from side to side, as the type-ahead's list sits.
    _place(open) {
        const { box, tape } = open;
        if (!box.isConnected) { QuickMath.close(false); return; }
        // in the page's pixels, as the type-ahead's list (Combobox._place)
        const z = typeof SlowbooksTextSize !== 'undefined' ? SlowbooksTextSize.ratio() : 1;
        const raw = box.getBoundingClientRect();
        const r = { left: raw.left / z, top: raw.top / z, bottom: raw.bottom / z };
        const winW = window.innerWidth / z, winH = window.innerHeight / z;
        const w = Math.min(260, winW - 8);
        tape.style.width = `${w}px`;
        tape.style.left = `${Math.max(4, Math.min(r.left, winW - w - 4))}px`;
        const h = tape.offsetHeight || 70;
        const below = winH - r.bottom - 4;
        if (below < h && r.top - 4 > below) tape.style.top = `${Math.max(4, r.top - h - 2)}px`;
        else tape.style.top = `${r.bottom + 2}px`;
    },
    // The running total, said politely as the sum is typed; nothing while
    // it is unfinished (a sentence only when = asks for the total).
    _preview(open) {
        const r = QuickMath.result(open.input.value, open.places);
        open.tape.classList.remove('qmath--error');
        open.input.removeAttribute('aria-invalid');
        open.status.textContent = r.error ? '' : `= ${r.text}`;
    },
    // Works the sum out into the box and closes; `move` (1 or -1) goes on
    // to the next or previous field, as Tab. A sum that cannot be worked
    // out says why and the tape stays open.
    commit(move) {
        const open = QuickMath._open;
        if (!open) return false;
        const r = QuickMath.result(open.input.value, open.places);
        if (r.error) {
            open.tape.classList.add('qmath--error');
            open.input.setAttribute('aria-invalid', 'true');
            open.status.textContent = r.message;
            return false;
        }
        const box = open.box;
        QuickMath.close(false);
        box.value = r.text;
        box.dispatchEvent(new Event('input', { bubbles: true }));
        box.dispatchEvent(new Event('change', { bubbles: true }));
        if (!move) { focusFor(box, true); return true; }
        const modal = box.closest('#modal');
        const root = modal || document.body;
        const stops = _tabStops(root, box);
        const i = stops.indexOf(box);
        let next = i < 0 ? null : stops[i + move];
        if (!next && modal && stops.length) next = stops[(i + move + stops.length) % stops.length];
        if (next) _tabTo(next); else focusFor(box, true);
        return true;
    },
    // Takes the tape away; `refocus` puts the caret back in the box.
    close(refocus) {
        const open = QuickMath._open;
        if (!open) return;
        QuickMath._open = null;
        window.removeEventListener('scroll', open.place, true);
        window.removeEventListener('resize', open.place);
        open.input.removeEventListener('focusout', open.left);
        const hadFocus = document.activeElement === open.input;
        open.tape.remove();
        if (refocus || hadFocus) focusFor(open.box, true);
    },
};
document.addEventListener('keydown', QuickMath.handle, true);

// Test mode for outgoing email (#1556): while Settings → Email (SMTP) has
// "Send all email to a test address" on, every email goes to that address
// instead of the recipient. Every place that sends says so before the send
// (a dialog's form or block marked data-sends-email gets the notice from
// openModal; an askConfirm adds confirmText), and the answer to a send says
// where it went (the server's `note`, or a batch's `test_mode_note`). Read
// from the shell's copy of the settings, which a Save and a change made
// elsewhere both refresh.
const EmailTestMode = {
    // null while it is off; the test address ('' when none is set) while on
    address(settings) {
        const s = settings || (typeof App !== 'undefined' && App.settings) || {};
        if (String(s.email_safe_mode_enabled || '').trim().toLowerCase() !== 'true') return null;
        return String(s.email_safe_mode_redirect_to || '').trim();
    },
    // the sentence, or '' while it is off
    text(settings) {
        const address = EmailTestMode.address(settings);
        if (address === null) return '';
        return address
            ? `Test mode is on: every email goes to ${address}, not to the recipient.`
            : 'Test mode is on with no test address: no email will be sent.';
    },
    noticeHtml(settings) {
        const text = EmailTestMode.text(settings);
        return text ? `<div class="email-test-mode-notice" role="note">${escapeHtml(text)}</div>` : '';
    },
    // an askConfirm question with the sentence under it while test mode is on
    confirmText(question, settings) {
        const text = EmailTestMode.text(settings);
        return text ? `${question}\n\n${text}` : question;
    },
    // a batch's headline with where the emails went, when the run says
    withResult(headline, res) {
        const note = res && res.test_mode_note;
        return note ? `${headline} ${note}` : headline;
    },
    // the notice at the top of each marked form or block in `root` (just
    // drawn by openModal, so none is there yet)
    mark(root) {
        const html = EmailTestMode.noticeHtml();
        if (!html || !root || typeof root.querySelectorAll !== 'function') return;
        for (const el of root.querySelectorAll('[data-sends-email]')) {
            if (el && typeof el.insertAdjacentHTML === 'function') el.insertAdjacentHTML('afterbegin', html);
        }
    },
};
window.EmailTestMode = EmailTestMode;

// opts.wide: a form whose rows are wider than a dialog — the line-item
// tables with ten or eleven columns (job cost entry). The default 700px
// dialog clipped the last columns of that table with no scrollbar (#174).
let _modalOnClose = null;
let _modalOpenerPressed = false;
function openModal(title, html, opts) {
    AttachmentPreview.close(false);
    // A dialog drawn over an open one (a bill's Lien waivers, its hold
    // form, the bill again after a save) keeps the first one's opener:
    // the control focus is on now belongs to the dialog being replaced,
    // so Close had nothing left to go back to and focus fell to the page.
    const active = document.activeElement;
    const replacing = !$('#modal-overlay').classList.contains('hidden')
        && (!active || active === document.body || $('#modal-overlay').contains(active));
    // the focused control, or the one just pressed where WebKit focused
    // none (dialogOpener, NEW-320)
    const opener = dialogOpener();
    if (!replacing) {
        // an item of a row's More hands back to More: the menu closes
        _modalOpener = RowMore.buttonOf(opener);
        _modalOpenerPressed = opener !== active;
    }
    // opts.onClose runs once, however the dialog closes: a button, ×, Escape
    // or a page change. A dialog that asks a question treats every way out
    // but its yes as no (the first-run reminder preview, W-131).
    _modalOnClose = opts && typeof opts.onClose === 'function' ? opts.onClose : null;
    const wasOpen = !$('#modal-overlay').classList.contains('hidden');
    $('#modal-title').textContent = title;
    $('#modal-body').innerHTML = html;
    // A read-only sign-in sees the form locked, not a 403 after filling it
    // in (app.js App.lockForms).
    if (window.App && typeof window.App.lockForms === 'function') window.App.lockForms($('#modal-body'));
    if (window.App && typeof window.App.hideWriteControls === 'function') window.App.hideWriteControls($('#modal-body'));
    // each form's main button says the key that saves it (#1316)
    SaveKeys.label($('#modal-body'));
    // a form that sends email says where it will go while test mode is on
    EmailTestMode.mark($('#modal-body'));
    // A long form names where its lines are (data-skip-to, with the link's
    // words in data-skip-text) and gets a skip link as its first child
    // (#266) — placed here, so the page scripts call nothing new and the
    // link is the dialog's first stop wherever the form came from.
    for (const form of $('#modal-body').querySelectorAll('form[data-skip-to]')) {
        if (!form.querySelector(':scope > a.skip-link--inline')) {
            form.insertAdjacentHTML('afterbegin', skipLinkHtml(form.dataset.skipTo, form.dataset.skipText || 'Skip to the lines'));
        }
    }
    $('#modal-overlay').classList.remove('hidden');
    const modal = $('#modal');
    modal.classList.toggle('modal--wide', !!(opts && opts.wide));
    // opts.fill: as large as the window allows (a report asked to fill it,
    // #1785); the overlay gives up its margin at the top for it
    // Every dialog opens at its usual size and place, whatever was done to
    // the one before it (dialog_frame.js, #1835).
    if (typeof DialogFrame !== 'undefined') DialogFrame.opened(!!(opts && opts.fill));
    // No address of its own until the router gives it one (a document, a
    // page, a report view: App.dialogAddressed); over a plain form the
    // toolbar's Back is inert, and sits under the overlay (App.syncBack).
    // A mark that is the opener's own stays: one found while no dialog was
    // open (set since the last close, so by this opener, its fetch awaited
    // or not), or one set in this very task over an open dialog (a view
    // that put its address on the bar and opens at once). Any other — a
    // form over an addressed dialog — goes.
    const own = modal.dataset.address === (location.hash || '#/') && (!wasOpen || !!(window.App && window.App._marking));
    if (!own) delete modal.dataset.address;
    if (window.App && typeof window.App.syncBack === 'function') window.App.syncBack();
    // The first control takes focus once the dialog's own enhancements (the
    // type-ahead boxes) are in place. Never a control that undoes (Void,
    // Delete: data-destructive), where Return would do it: the dialog takes
    // focus itself then, as one with no control does, and a screen reader
    // says its title (macOS gate NEW-32: the journal entry, job cost and
    // deposit views opened on Void).
    // A form's own skip link (skipLinkHtml) is the first stop for Tab and
    // a screen reader, not where a dialog opens: the first field is. Nor a
    // field's tortoise (hint(), [data-hint], #977): it opens on the field's
    // help, not on the help's button; it stays in the Tab order. Nor the
    // Activity panel's toggle (ActivityPanel, data-activity-toggle): a
    // history under the record, not where the record starts; a view whose
    // next control is Void opens on the dialog itself (NEW-32), and the
    // toggle stays in the Tab order.
    setTimeout(() => {
        const target = _modalLanding();
        focusFor(target, _byKeyboard());
    }, 0);
}

// Where an open dialog's focus belongs (openModal, above): its first
// control, passing over a skip link, a tortoise and the Activity toggle,
// or the dialog itself when that control undoes something. Also used when
// the control focus landed on is disabled after the dialog opened
// (ScanHelper.wire).
function _modalLanding() {
    const modal = $('#modal');
    const stops = _tabStops($('#modal-body'), null);
    const first = stops.find(el => !el.matches('.skip-link, [data-hint], [data-activity-toggle]')) || stops.find(el => !el.matches('[data-hint], [data-activity-toggle]'));
    const target = first && !first.matches('[data-destructive]') ? first : modal;
    return target;
}

// opts.keepAddress: the app is moving on by itself (App.navigate, Back or
// Forward, a view's "Back to …"), and the address is the move's to set.
// Without it the dialog was dismissed — Close, ×, Escape — and one that
// had an address of its own (a report view, a customer's page) leaves
// it: the page under it goes on the bar (App.dialogClosed), so the next
// refresh, reload or Back does not reopen what was closed (NEW-23).
function closeModal(opts) {
    AttachmentPreview.close(false);
    const overlay = $('#modal-overlay');
    const wasOpen = !overlay.classList.contains('hidden');
    overlay.classList.add('hidden');
    $('#modal').classList.remove('modal--wide');
    if (typeof DialogFrame !== 'undefined') DialogFrame.closed();
    delete $('#modal').dataset.address;
    if (window.App && typeof window.App.syncBack === 'function') window.App.syncBack();
    if (wasOpen) _modalCloses++;
    const opener = _modalOpener;
    const pressed = _modalOpenerPressed;
    _modalOpener = null;
    _modalOpenerPressed = false;
    const onClose = _modalOnClose;
    _modalOnClose = null;
    // a pressed control that was never focused (WebKit) takes focus where
    // it stands: the page is not scrolled to it
    if (opener && document.contains(opener)) {
        if (pressed) {
            try { opener.focus(_byKeyboard() ? { preventScroll: true, focusVisible: true } : { preventScroll: true }); } catch (e) { /* gone */ }
        } else focusFor(opener, _byKeyboard());
    }
    if (wasOpen && !(opts && opts.keepAddress) && window.App && typeof App.dialogClosed === 'function') App.dialogClosed();
    if (wasOpen && onClose) onClose(!!(opts && opts.chosen === true));
}

// Escape closes an attachment's preview, and the dialog under it stays. On
// the way up, so whatever has the key first (an open type-ahead list, a
// note, a question, a date field's calendar) closes first, as it does with
// no preview open; and before modalKeydown and app.js's Escape, below.
function previewEscape(e) {
    if (e.key !== 'Escape' || e.isComposing || !AttachmentPreview.active || _hasSegments(e.target)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    AttachmentPreview.close();
}
document.addEventListener('keydown', previewEscape);

// Keys inside an open dialog. Escape closes it. Tab and Shift+Tab are
// moved in script, through every control the browser's own Tab would
// reach, in its order, wrapping at the ends: WebKit's Tab, under macOS's
// default keyboard setting ("text boxes and lists only"), skipped buttons
// and links and left the dialog for the page, so "Back to …", Prev/Next
// and a report's links were out of reach (macOS gate NEW-25). Chromium
// walks the same sequence either way. A date or time field is the one
// place the browser keeps Tab (its segments, _hasSegments): a Tab from
// one moves to its next segment or leaves it, and a Tab into one lands
// on the segment the browser chooses; where the browser then leaves the
// control for the wrong one, the walk puts that right a moment later. A
// control that has already claimed the key (e.defaultPrevented) is left
// alone.
let _tabFix = null;
function modalKeydown(e) {
    const overlay = document.getElementById('modal-overlay');
    if (!overlay || overlay.classList.contains('hidden')) return;
    if (e.key === 'Escape') {
        if (escapeLeavesPicker(e)) return;
        e.preventDefault(); closeModal(); return;
    }
    if (e.key !== 'Tab' || e.defaultPrevented) return;
    clearTimeout(_tabFix);
    const modal = document.getElementById('modal');
    const active = document.activeElement;
    // A toastAction toast sits outside the dialog (in #toast-container), so
    // the dialog's trapped Tab could never reach its buttons: the + Entry
    // form's "Add this payee?" offer was unanswerable by keyboard (#386
    // review). Fold the toast's stops into the cycle so Tab walks out to it
    // and wraps back into the form.
    const toasts = document.getElementById('toast-container');
    const preview = AttachmentPreview.active?.panel;
    const stops = preview && window.matchMedia('(max-width: 899px)').matches
        ? _tabStops(preview, active)
        : _tabStops(modal, active).concat(toasts ? _tabStops(toasts, active) : []);
    if (!stops.length) { e.preventDefault(); modal.focus(); return; }
    const back = e.shiftKey;
    const i = stops.indexOf(active);
    let next;
    if (i >= 0) {
        next = stops[(i + (back ? -1 : 1) + stops.length) % stops.length];
    } else if (active && modal.contains(active)) {
        // from something that is not a stop (the dialog itself, a button
        // disabled while it had focus): the next stop along from it
        const follows = (s) => active.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING;
        next = back ? (stops.filter(s => !follows(s)).pop() || stops[stops.length - 1]) : (stops.find(follows) || stops[0]);
    } else {
        next = back ? stops[stops.length - 1] : stops[0];
    }
    const inDialog = !!active && active !== modal && modal.contains(active);
    if (inDialog && (_hasSegments(active) || _hasSegments(next))) {
        // The control says when the browser's Tab leaves it, and for where
        // (relatedTarget); a segment move leaves it on, and the listener
        // is taken off again once this key is done with.
        const left = (ev) => { if (ev.relatedTarget !== next) _tabFix = setTimeout(() => _tabTo(next), 0); };
        active.addEventListener('focusout', left, { once: true });
        setTimeout(() => active.removeEventListener('focusout', left), 0);
        return;
    }
    e.preventDefault();
    _tabTo(next);
}
document.addEventListener('keydown', modalKeydown);

// Whether `el` is behind something: the point at its middle belongs to
// another part of the page. One out of the window's view counts as behind.
function _isCovered(el) {
    const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !hit || !el.contains(hit);
}

// Keeps the keyboard on a layer that covers the page and is not a dialog:
// the splash (bootstrap.js), sign-in and first-run Setup (auth.js).
// `layer()` answers with its element while it is up and on top, else null.
//
// The browser's own Tab walks the layer, and is turned round at its first
// and last stop. That alone left a hole on a Mac (#1736): with Full
// Keyboard Access off, as macOS ships, WebKit's Tab passes over buttons and
// links, so it never stopped on a first or last stop that is one, and went
// on to the search box under the layer. So focus that lands on something
// the layer covers is sent back as it lands: after a Tab to the stop next
// along from where it was (a button takes focus from a script whatever the
// setting), else to where it was. What opens over the layer keeps its focus.
function keepFocusOn(layer) {
    let tab = null;  // the Tab now down: which way, and where it was pressed
    document.addEventListener('keydown', (e) => {
        tab = e.key === 'Tab' ? { back: e.shiftKey, from: document.activeElement } : null;
    }, true);
    document.addEventListener('keyup', () => { tab = null; }, true);
    document.addEventListener('keydown', (e) => {
        const el = e.key === 'Tab' ? layer() : null;
        if (!el) return;
        const at = document.activeElement;
        // a dialog open under the layer took this Tab (modalKeydown), and
        // the focus it moved has been sent back already, below
        if (e.defaultPrevented && el.contains(at)) return;
        const stops = _tabStops(el, null);
        if (!stops.length) return;
        const first = stops[0], last = stops[stops.length - 1];
        if (el.contains(at) && at !== (e.shiftKey ? first : last)) return;
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
    });
    document.addEventListener('focusin', (e) => {
        const el = layer();
        if (!el || el.contains(e.target) || !_isCovered(e.target)) return;
        const from = [tab && tab.from, e.relatedTarget].find(n => n && el.contains(n));
        const stops = _tabStops(el, from);
        if (!tab) {
            const to = from || stops[0];
            if (to) to.focus({ preventScroll: true });
            return;
        }
        const after = (s) => from && s !== from
            && !!(from.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING);
        const to = tab.back
            ? (from && stops.filter(s => s !== from && !after(s)).pop()) || stops[stops.length - 1]
            : stops.find(after) || stops[0];
        if (to) _tabTo(to);
    }, true);
}

function statusBadge(status) {
    return `<span class="badge badge-${status}">${status}</span>`;
}

// Per-computer conveniences live in localStorage. Under WebKitGTK in
// pywebview's private mode `window.localStorage` is null, and a browser with
// storage blocked throws on touching it; either way the app must start and
// simply forget the preference (2.31.5 gate: the Linux desktop window died
// at start on a null localStorage). Every read and write goes through here.
const Store = {
    get(key) { try { return window.localStorage ? window.localStorage.getItem(key) : null; } catch (e) { return null; } },
    set(key, value) { try { if (window.localStorage) window.localStorage.setItem(key, value); } catch (e) { /* this page load only */ } },
    remove(key) { try { if (window.localStorage) window.localStorage.removeItem(key); } catch (e) { /* nothing kept */ } },
};

function escapeHtml(str) {
    str = String(str ?? '');
    return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function disableSubmitButtons() {
    document.querySelectorAll('#modal .btn-primary').forEach(b => { b.disabled = true; b.dataset.origText = b.textContent; b.textContent = 'Saving...'; });
}
function enableSubmitButtons() {
    document.querySelectorAll('#modal .btn-primary').forEach(b => { b.disabled = false; if(b.dataset.origText) b.textContent = b.dataset.origText; });
}

// The accounts an account picker offers for a new entry: active ones of the
// given types, and — for a business — not the nonprofit-only ones (net
// assets, 4400 In-Kind Contributions; the API marks them nonprofit_only).
// keepId: the account the record already uses, listed whatever it is so a
// save never silently drops it.
function pickerAccounts(accounts, types, keepId) {
    const nonprofit = typeof Terms !== 'undefined' && Terms.isNonprofit();
    return (accounts || []).filter(a => (keepId && a.id == keepId) || (
        types.includes(a.account_type)
        && a.is_active !== false
        && !(a.nonprofit_only && !nonprofit)));
}

function closeSearchDropdown() {
    if (window.App) {
        App._searchVersion++;
        clearTimeout(App._searchTimeout);
    }
    const dd = $('#search-results');
    if (dd) dd.classList.add('hidden');
    const input = $('#global-search');
    if (input) input.value = '';
}

/**
 * Record lists: one way for every list of records in the app (#1647).
 *
 * A list of records (invoices, bills, customers, the audit log...) is drawn
 * by listViewHtml(): its table in a box that scrolls inside the page with
 * the column headings held at its top, and under it the one pager every
 * list shares: Rows per page (50, 100, 200, 500, All), "Records 1–100 of
 * 432", and First / Previous / Next / Last. renderListPage() adds the
 * page's heading row (the title, the status filter beside it, the page's
 * buttons) for the document lists.
 *
 * The list's rows all live in the page's memory and only the page in view
 * is in the document, so the status filter, the column sort (#650) and the
 * count always mean the whole list. A paged endpoint is read by
 * listSource(): the first rows at once, so the list opens as quickly with
 * 50,000 invoices as with 50, and the rest a thousand at a time in the
 * background (the pager says "so far" until they are in; issue #191 is why
 * no list stops at the newest 500 any more). Sorting or filtering goes back
 * to the first page; coming back to a list keeps its page, sort and filter;
 * the rows-per-page choice is kept per computer, one for every list, like
 * the text size.
 *
 * renderListPage({ title, headerHtml, filter, empty, columns, items, row, sort, source })
 *   title:      page heading text
 *   headerHtml: raw HTML at the right of the heading row (the page's buttons)
 *   filter:     optional {id, options: [[value, label], ...], key, label}
 *               a select in the heading row, beside the title; it keeps
 *               the rows whose item[key] (default 'status') is the value
 *   dates:      optional {key}: From and To date boxes beside the status
 *               filter (#1909); the list keeps the rows whose item[key]
 *               (default 'date', an ISO day) lies in the range, both ends
 *               included, an empty end open. Kept with the page, sort and
 *               filter. A list in the server's order reads oldest first
 *               while a range is set, until a heading is pressed.
 *   empty:      raw HTML rendered inside .empty-state when items is empty
 *   columns:    array of header labels; use {label, cls} for styled columns.
 *               Add `key` to make a column sortable: the value at
 *               item[key] is compared numerically when both sides parse
 *               as numbers, otherwise as case-insensitive strings. A
 *               column labelled 'Actions' (or cls 'actions') is only as
 *               wide as its buttons. `title`: the heading's tooltip.
 *   items:      the fetched rows (listSource(path).rows for a paged endpoint)
 *   row:        item => '<tr ...>...</tr>' (page keeps escaping/actions)
 *   sort:       {id, column, direction}: the list's id (every list has one)
 *               and its first order ('asc'|'desc', default 'asc'); columns
 *               with a `key` sort on click
 *   source:     what listSource() returned, so the rest is read in the
 *               background
 */
const _listSortState = {};

// Rows per page: 0 is All. Kept per computer (Store), one choice for every
// list, as the text size is.
const LIST_ROWS_CHOICES = [50, 100, 200, 500, 0];
const LIST_ROWS_KEY = 'slowbooks.list.rows';
const LIST_ROWS_DEFAULT = 100;
// A paged endpoint is read this many rows at a time after its first page.
const LIST_CHUNK = 1000;

function listRowsPerPage() {
    const kept = typeof Store !== 'undefined' ? Store.get(LIST_ROWS_KEY) : null;
    if (kept === 'all') return 0;
    const n = Number(kept);
    return kept && LIST_ROWS_CHOICES.includes(n) && n > 0 ? n : LIST_ROWS_DEFAULT;
}

// A value sorts as a number only when it is one: a number, or text that is
// wholly a number ("1001", "-12.50"). parseFloat read "2026-05-15" as 2026,
// so the Date columns sorted by year alone (2.31.1 gate, W-82); anything
// else compares as text, which puts ISO dates in date order.
const _LIST_SORT_NUMBER = /^\s*-?\d+(\.\d+)?\s*$/;
function _listSortNumber(v) {
    if (typeof v === 'number') return v;
    return typeof v === 'string' && _LIST_SORT_NUMBER.test(v) ? Number(v) : NaN;
}

function _listSortCompare(a, b, key) {
    const av = a?.[key], bv = b?.[key];
    const an = _listSortNumber(av), bn = _listSortNumber(bv);
    if (!Number.isNaN(an) && !Number.isNaN(bn)) return an - bn;
    return String(av ?? '').toLowerCase().localeCompare(String(bv ?? '').toLowerCase());
}

// The whole list in the order and under the filter chosen, and the page of
// it in view: page maths in one place, for every list.
function _listPageOf(state) {
    let rows = state.items || [];
    const f = state.filter;
    if (f && state.filterValue) {
        const key = f.key || 'status';
        rows = rows.filter(r => String(r?.[key] ?? '') === state.filterValue);
    }
    // From and To (#1909): the rows dated in the range, both ends included
    const dates = state.dates;
    const dateKey = dates ? dates.key || 'date' : null;
    if (dates && (state.dateFrom || state.dateTo)) {
        rows = rows.filter(r => {
            const day = String(r?.[dateKey] ?? '').slice(0, 10);
            return !!day && (!state.dateFrom || day >= state.dateFrom) && (!state.dateTo || day <= state.dateTo);
        });
    }
    if (typeof state.match === 'function') rows = rows.filter(state.match);
    const sort = state.sort;
    if (sort && sort.column) {
        const sign = sort.direction === 'desc' ? -1 : 1;
        // by its date, a dated list keeps one day's rows in the order
        // entered (by id), turned with the sort: oldest first puts the
        // day's first document first
        const tie = sort.column === dateKey ? 'id' : null;
        rows = rows.slice().sort((a, b) => sign * (_listSortCompare(a, b, sort.column) || (tie ? _listSortCompare(a, b, tie) : 0)));
    }
    const per = state.perPage === undefined ? listRowsPerPage() : state.perPage;
    const total = rows.length;
    const pages = per ? Math.max(1, Math.ceil(total / per)) : 1;
    const page = Math.min(Math.max(0, Number(state.page) || 0), pages - 1);
    const start = per ? page * per : 0;
    const end = per ? Math.min(total, start + per) : total;
    return { rows, total, per, pages, page, start, end, shown: rows.slice(start, end) };
}

function _listColumn(c) {
    const col = typeof c === 'string' ? { label: c } : { ...c };
    // the buttons' column is only as wide as its buttons (#1647)
    if (col.label === 'Actions' && !col.cls) col.cls = 'actions';
    return col;
}

// A sortable heading is a button, so the keyboard reaches it (Tab, then
// Enter or Space), and the header cell says how the column is sorted
// (aria-sort) for a screen reader (#650). `col`: {label, key, cls, title};
// `sort`: {column, direction}; `press`: the button's onclick.
function sortableTh(col, sort, press) {
    const cls = [col.cls || '', 'sortable'];
    let arrow = '', ariaSort = 'none';
    if (sort.column === col.key) {
        cls.push('sort-active');
        ariaSort = sort.direction === 'asc' ? 'ascending' : 'descending';
        arrow = ` <span class="sort-arrow" aria-hidden="true">${sort.direction === 'asc' ? '▲' : '▼'}</span>`;
    }
    return `<th scope="col" class="${cls.filter(Boolean).join(' ')}" aria-sort="${ariaSort}"${col.title ? ` title="${col.title}"` : ''}>`
        + `<button type="button" class="th-sort" onclick="${press}">${col.label}${arrow}</button></th>`;
}

function _listTableHtml(state) {
    const { columns, row, sort } = state;
    const view = _listPageOf(state);
    // While rows are still being read the page asked for is kept, even past
    // the rows in so far: a list left on its third page comes back on it as
    // the rest arrives (NEW-317). Once all are in, a page the list no longer
    // has settles on its last.
    if (!state.loading) state.page = view.page;
    const rows = state.printing ? view.rows : view.shown;
    if (!state.printing) state._shownIds = view.shown.map(r => r && r.id).join(',');
    const cols = columns.map(_listColumn);
    const ths = cols.map(col => {
        if (sort && col.key) return sortableTh(col, sort, `sortListRows('${sort.id}', '${col.key}')`);
        const label = col.hidden ? `<span class="visually-hidden">${col.label}</span>` : col.label;
        return `<th scope="col"${col.cls ? ` class="${col.cls}"` : ''}${col.title ? ` title="${col.title}"` : ''}>${label}</th>`;
    }).join('');
    // the filter left nothing: say so in the list's own box
    const backwards = state.dates && state.dateFrom && state.dateTo && state.dateFrom > state.dateTo;
    const none = !rows.length && (state.items || []).length
        ? `<tr class="list-none"><td colspan="${cols.length}">${backwards ? 'The From date is after the To date.' : state.noneText || 'No records match.'}</td></tr>` : '';
    return `<table${state.tableId ? ` id="${state.tableId}"` : ''}${state.tableClass ? ` class="${state.tableClass}"` : ''}${state.labelledBy ? ` aria-labelledby="${state.labelledBy}"` : ''}>
        <thead><tr>${ths}</tr></thead><tbody${state.tbodyId ? ` id="${state.tbodyId}"` : ''}>${rows.map(row).join('')}${none}</tbody>${state.foot ? state.foot(view) : ''}</table>`;
}

// A list of a few rows is as tall as its rows; a longer one keeps room for
// some rows however little the window leaves it (#1647)
function _listTall(state) {
    return _listPageOf(state).shown.length > 4;
}

function _listCountText(state, view) {
    const n = v => Number(v).toLocaleString('en-US');
    const more = state.loading && state.likelyMore;
    if (!view.total) return (state.items || []).length ? 'No records match' : 'No records';
    const of = `of ${n(view.total)}${more ? ' so far, more loading' : ''}`;
    return `Records ${n(view.start + 1)}–${n(view.end)} ${of}`;
}

// The pager under a list: Rows per page, the count, First / Previous /
// Next / Last. Page buttons only when there is more than one page; Rows
// per page only when the whole list is longer than the smallest page.
function _listPagerHtml(state) {
    const id = state.id;
    const view = _listPageOf(state);
    const per = view.per;
    const said = state.name ? `, ${state.name}` : '';
    const rowsChoice = (state.items || []).length > LIST_ROWS_CHOICES[0] || state.loading
        ? `<span class="list-pager__rows"><label for="${id}-rows">Rows per page</label>
            <select id="${id}-rows" data-no-search data-pager="rows"${said ? ` aria-label="Rows per page${said}"` : ''} onchange="ListView.setRows('${id}', this.value)">${LIST_ROWS_CHOICES.map(c =>
                `<option value="${c || 'all'}"${c === per ? ' selected' : ''}>${c || 'All'}</option>`).join('')}</select></span>` : '';
    const btn = (which, label, name, off) =>
        `<button type="button" class="btn btn-sm btn-secondary" data-pager="${which}" aria-label="${name}${said}"${off ? ' disabled' : ''} onclick="ListView.go('${id}', '${which}')">${label}</button>`;
    const turns = view.pages > 1
        ? `<span class="list-pager__turn">${btn('first', 'First', 'First page', view.page === 0)}${btn('prev', 'Previous', 'Previous page', view.page === 0)}`
            + `${btn('next', 'Next', 'Next page', view.page >= view.pages - 1)}${btn('last', 'Last', 'Last page', view.page >= view.pages - 1)}</span>`
        : '';
    return `${rowsChoice}<span class="list-pager__count" id="${id}-count" role="status" aria-live="polite">${_listCountText(state, view)}</span>${turns}`;
}

// A record list: its box, its table, its pager. `state` as renderListPage
// takes it, with `id` (or sort.id), and optionally `match` (item => bool,
// the page's own filters: a search box, a Show choice), `name` (said after
// each pager control where a page has several lists), `noneText`,
// `tableClass`, `labelledBy` (the id of the heading that names the table),
// `foot` (view => '<tfoot>…</tfoot>'), `source` (listSource), `drawn`
// (state => …, called each time the rows are drawn again after the first).
function listViewHtml(opts) {
    const id = opts.id || (opts.sort && opts.sort.id);
    const kept = _listSortState[id];
    const sort = opts.sort ? { ...opts.sort, id } : null;
    // Coming back to the list (after an edit, or from another page) keeps
    // the order last chosen on it (#650), and its page and filter (#1647).
    if (sort) {
        const keptSort = kept?.sort;
        if (keptSort && keptSort.column) {
            sort.column = keptSort.column;
            sort.direction = keptSort.direction;
        }
        sort.direction = sort.direction || 'asc';
    }
    const source = opts.source || null;
    // the same list read under other filters (the audit log's) is another
    // list: it opens on its first page
    const samePath = !(kept && kept.source && source && kept.source.path !== source.path);
    const state = {
        ...opts, id, sort,
        items: opts.items || [],
        page: kept && samePath ? kept.page : 0,
        // a list never opened starts on its filter's `initial` choice (the
        // onboarding list's, #1828); after that, whatever was last chosen,
        // "all" included
        filterValue: opts.filter ? (kept ? kept.filterValue || '' : opts.filter.initial || '') : '',
        // the From and To dates (#1909), kept as the filter is
        dateFrom: opts.dates && kept ? kept.dateFrom || '' : '',
        dateTo: opts.dates && kept ? kept.dateTo || '' : '',
        rangeSort: !!(opts.dates && kept && kept.rangeSort),
        loading: !!source,
        likelyMore: !!source && !source.ended && (opts.items || []).length >= source.asked,
        seq: typeof App !== 'undefined' ? App._navSeq : 0,
    };
    _listSortState[id] = state;
    if (source) setTimeout(() => ListView._more(state), 0);
    return `<div class="list-view${_listTall(state) ? ' list-view--tall' : ''}" data-list-view id="${id}-view">
        <div class="table-container list-scroll" id="${id}-table">${_listTableHtml(state)}</div>
        <div class="list-pager" id="${id}-pager" role="group" aria-label="${state.name ? `Pages of ${state.name}` : 'Pages of the list'}">${_listPagerHtml(state)}</div>
    </div>`;
}

// The status filter of a document list, in its heading row (#1647).
function _listFilterHtml(filter, value) {
    const opts = filter.options
        .map(([v, label]) => `<option value="${v}"${v === value ? ' selected' : ''}>${label}</option>`)
        .join('');
    return `<select id="${filter.id}" aria-label="${filter.label || 'Status'}" data-no-search onchange="ListView.setFilter('${filter.listId}', this.value)">
                <option value="">${filter.all || 'All Statuses'}</option>${opts}</select>`;
}

// The From and To dates of a document list, in its heading row beside the
// status filter (#1909). Plain date boxes, so the date keys work in them
// (DateKeys); each change redraws the list from its first page.
function _listDatesHtml(dates, from, to) {
    const box = (which, label, value) => `<label for="${dates.listId}-${which}">${label}</label>`
        + `<input type="date" id="${dates.listId}-${which}" value="${escapeHtml(value || '')}" onchange="ListView.setDates('${dates.listId}', '${which}', this.value)">`;
    return `<span class="page-header__dates">${box('from', 'From', from)}${box('to', 'To', to)}</span>`;
}

function renderListPage({ title, headerHtml = '', filter = null, dates = null, empty, columns, items, row, sort = null, source = null, id = null, noneText = null }) {
    const listId = id || (sort && sort.id);
    if (filter) filter = { ...filter, listId };
    if (dates) dates = { ...dates, listId };
    const kept = _listSortState[listId];
    const filterHtml = (filter || dates) && items.length
        ? `<div class="page-header__filters">${filter ? _listFilterHtml(filter, kept ? kept.filterValue || '' : filter.initial || '') : ''}`
            + `${dates ? _listDatesHtml(dates, kept ? kept.dateFrom : '', kept ? kept.dateTo : '') : ''}</div>` : '';
    const html = `
        <div class="page-header${filterHtml ? ' page-header--filters' : ''}">
            <h2>${title}</h2>
            ${filterHtml}
            ${headerHtml}
        </div>`;
    if (items.length === 0) {
        delete _listSortState[listId];
        return html + `<div class="empty-state">${empty}</div>`;
    }
    return html + listViewHtml({ id: listId, columns, items, row, sort, filter, dates, source, noneText });
}

// The first rows of a paged list endpoint (newest first), for the list to
// open with at once; listViewHtml reads the rest in the background.
// `chunk`: the most the endpoint sends at once (the audit log's 500);
// `skipParam`: what it calls the rows to pass over (the audit log's offset).
async function listSource(path, { chunk = LIST_CHUNK, skipParam = 'skip' } = {}) {
    const per = listRowsPerPage();
    const asked = Math.min(chunk, per ? Math.max(per, 200) : chunk);
    const sep = path.includes('?') ? '&' : '?';
    const rows = await API.get(path + sep + 'limit=' + asked);
    let ended = !rows || rows.length < asked;
    // Coming back to a list left past the rows read first (its third page
    // of 100, say): read on until that page is there, so the list opens on
    // it rather than on its second and moving after (NEW-317). The page
    // waits meanwhile with its usual "Loading" status.
    const kept = Object.values(_listSortState)
        .find(s => s && s.source && s.source.path === path && s.page > 0);
    if (kept && rows && !ended) {
        const covers = () => _listPageOf({ ...kept, items: rows, match: null }).pages > kept.page;
        const seen = new Set(rows.map(r => r && r.id));
        let skip = rows.length;
        while (!covers()) {
            let part;
            try {
                part = await API.get(path + sep + skipParam + '=' + skip + '&limit=' + chunk);
            } catch (err) {
                break;  // the background read tries again; the page moves then
            }
            const fresh = (part || []).filter(r => !(r && r.id !== undefined && seen.has(r.id)));
            fresh.forEach(r => { seen.add(r && r.id); rows.push(r); });
            skip += (part || []).length;
            if (!fresh.length || part.length < chunk) { ended = true; break; }
        }
    }
    return { path, asked, rows, chunk, skipParam, ended };
}

const ListView = {
    // The whole list as it shows: filtered and in its order, every page.
    rows(id) {
        const state = _listSortState[id];
        return state ? _listPageOf(state).rows : [];
    },

    // What is chosen on the list: the column it is sorted by (null until
    // a heading is pressed), which way, its status filter's value and its
    // From and To dates.
    chosen(id) {
        const state = _listSortState[id];
        const sort = (state && state.sort) || {};
        return {
            column: sort.column || null,
            direction: sort.direction || 'asc',
            filter: (state && state.filterValue) || '',
            from: (state && state.dateFrom) || '',
            to: (state && state.dateTo) || '',
        };
    },

    // The page in view: its rows (`shown`) and where it stands in the list.
    // null for a list not drawn.
    pageOf(id) {
        const state = _listSortState[id];
        return state ? _listPageOf(state) : null;
    },

    // A page that put the page's rows in the document itself (To review
    // keeps the rows it has and adds or drops the ones that changed, so
    // what is typed on a row stays) says so: the pager and the count are
    // drawn to match.
    shown(id) {
        const state = _listSortState[id];
        if (!state) return;
        const view = _listPageOf(state);
        state.page = view.page;
        state._shownIds = view.shown.map(r => r && r.id).join(',');
        document.getElementById(`${id}-view`)?.classList.toggle('list-view--tall', _listTall(state));
        ListView._redrawPager(state);
    },

    // The same, once every row has been read (Print all waits for it).
    async whole(id) {
        const state = _listSortState[id];
        if (!state) return [];
        // asked before the background read began: begin it now
        if (state.loading) await ListView._more(state);
        return ListView.rows(id);
    },

    // The rest of a paged endpoint, a thousand at a time, until a page
    // comes back empty; stops once the list was drawn again or the page
    // left. Rows already held (one added meanwhile moves the pages) are
    // not taken twice.
    _more(state) {
        if (state.done) return state.done;  // already reading (or read)
        let finish;
        state.done = new Promise(resolve => { finish = resolve; });
        const run = async () => {
            const sep = state.source.path.includes('?') ? '&' : '?';
            const seen = new Set(state.items.map(r => r && r.id));
            let skip = state.items.length;
            for (let n = 0; n < 1000; n++) {
                let page;
                try {
                    const url = state.source.path + sep + (state.source.skipParam || 'skip') + '=' + skip + '&limit=' + (state.source.chunk || LIST_CHUNK);
                    page = await API.get(url);
                } catch (err) {
                    break;  // the rows read so far stay; the count says "so far"
                }
                if (_listSortState[state.id] !== state) return;
                if (typeof App !== 'undefined' && App._navSeq !== state.seq) return;
                if (!page || !page.length) break;
                const fresh = page.filter(r => !(r && r.id !== undefined && seen.has(r.id)));
                if (!fresh.length) break;  // an endpoint that ignores skip
                fresh.forEach(r => seen.add(r && r.id));
                state.items = state.items.concat(fresh);
                skip += page.length;
                state.likelyMore = true;
                ListView._update(state);
            }
            state.loading = false;
            ListView._update(state);
        };
        run().finally(() => finish());
        return state.done;
    },

    // New rows came in: the count and the page buttons always; the table
    // only when the rows in view changed (a sort or a filter spans the rows
    // read so far).
    _update(state) {
        const wrap = document.getElementById(`${state.id}-table`);
        if (!wrap) return;
        const ids = _listPageOf(state).shown.map(r => r && r.id).join(',');
        if (ids !== state._shownIds) ListView.redraw(state.id);
        else ListView._redrawPager(state);
    },

    _redrawPager(state) {
        const pager = document.getElementById(`${state.id}-pager`);
        if (!pager) return;
        const had = document.activeElement;
        const which = had && pager.contains(had) ? had.getAttribute('data-pager') : null;
        pager.innerHTML = _listPagerHtml(state);
        if (which) ListView._focusPager(state.id, which);
    },

    // The keyboard stays on the control it pressed; a page button the turn
    // made unavailable (Next on the last page) passes it to the one beside
    // it the other way, as the drill-down's Previous / Next do.
    _focusPager(id, which) {
        const pager = document.getElementById(`${id}-pager`);
        if (!pager) return;
        const order = { first: ['first', 'next', 'last'], prev: ['prev', 'next', 'last'], next: ['next', 'prev', 'first'], last: ['last', 'prev', 'first'], rows: ['rows'] }[which] || [which];
        for (const w of order) {
            const el = pager.querySelector(`[data-pager="${w}"]`);
            if (el && !el.disabled) { el.focus(); return; }
        }
        const count = document.getElementById(`${id}-count`);
        if (count) { count.setAttribute('tabindex', '-1'); count.focus(); }
    },

    // The list drawn again from what it holds: the table and the pager.
    redraw(id, { focus = null, top = false } = {}) {
        const state = _listSortState[id];
        const wrap = document.getElementById(`${id}-table`);
        if (!state || !wrap) return;
        const had = document.activeElement;
        const inRows = had && wrap.contains(had) && had.closest('tbody');
        let keep = null;
        if (inRows) {
            const tr = had.closest('tr');
            const ctl = [...tr.querySelectorAll('button, a, input, select')];
            keep = { id: tr.dataset.id, index: ctl.indexOf(had) };
        }
        wrap.innerHTML = _listTableHtml(state);
        document.getElementById(`${id}-view`)?.classList.toggle('list-view--tall', _listTall(state));
        if (top) wrap.scrollTop = 0;
        ListView._redrawPager(state);
        if (focus) ListView._focusPager(id, focus);
        else if (keep && keep.id !== undefined) {
            const tr = wrap.querySelector(`tbody tr[data-id="${CSS.escape(String(keep.id))}"]`);
            const ctl = tr ? [...tr.querySelectorAll('button, a, input, select')][keep.index] : null;
            if (ctl) ctl.focus();
        }
        ListView._drawn(state);
    },

    // A list whose rows need more than their HTML once they are in the
    // document (a picker filled from another read) says so with `drawn`:
    // called after each time the rows are drawn again.
    _drawn(state) {
        if (typeof state.drawn !== 'function') return;
        try { state.drawn(state); } catch (err) { /* the rows stay as drawn */ }
    },

    go(id, which) {
        const state = _listSortState[id];
        if (!state) return;
        const view = _listPageOf(state);
        const to = { first: 0, prev: view.page - 1, next: view.page + 1, last: view.pages - 1 }[which];
        state.page = Math.min(Math.max(0, to), view.pages - 1);
        ListView.redraw(id, { focus: which, top: true });
    },

    setRows(id, value) {
        const state = _listSortState[id];
        const n = value === 'all' ? 0 : Number(value);
        if (!LIST_ROWS_CHOICES.includes(n)) return;
        Store.set(LIST_ROWS_KEY, n ? String(n) : 'all');
        if (!state) return;
        // the first record in view stays in view
        const first = _listPageOf(state).start;
        delete state.perPage;
        state.page = n ? Math.floor(first / n) : 0;
        ListView.redraw(id, { focus: 'rows', top: true });
    },

    // The status filter (renderListPage): the whole list, from its first page.
    setFilter(id, value) {
        const state = _listSortState[id];
        if (!state) return;
        state.filterValue = value || '';
        state.page = 0;
        ListView.redraw(id, { top: true });
    },

    // The From or To date (renderListPage's `dates`, #1909): the whole
    // list, from its first page. A list still in the server's order reads
    // oldest first while a range is set, as a run of documents is read and
    // printed; a heading pressed is the person's own order and is left
    // alone, and with the range taken off the server's order comes back.
    setDates(id, which, value) {
        const state = _listSortState[id];
        if (!state || !state.dates) return;
        state[which === 'to' ? 'dateTo' : 'dateFrom'] = value || '';
        const ranged = !!(state.dateFrom || state.dateTo);
        if (state.sort) {
            if (ranged && !state.sort.column) {
                state.sort.column = state.dates.key || 'date';
                state.sort.direction = 'asc';
                state.rangeSort = true;
            } else if (!ranged && state.rangeSort) {
                state.sort.column = null;
                state.sort.direction = 'asc';
                state.rangeSort = false;
            }
        }
        state.page = 0;
        ListView.redraw(id, { top: true });
    },

    // The page's own filters changed (state.match reads them): from the
    // first page.
    refresh(id) {
        const state = _listSortState[id];
        if (!state) return;
        state.page = 0;
        ListView.redraw(id, { top: true });
    },

    // Printing a list prints every row of it, as filtered and sorted, not
    // the page in view; the page comes back after (App.printClasses).
    printing(on) {
        Object.values(_listSortState).forEach(state => {
            if (!document.getElementById(`${state.id}-table`)) return;
            if (!!state.printing === !!on) return;
            state.printing = !!on;
            const wrap = document.getElementById(`${state.id}-table`);
            wrap.innerHTML = _listTableHtml(state);
            ListView._drawn(state);
        });
    },
};
if (typeof window !== 'undefined') window.ListView = ListView;

function sortListRows(sortId, key) {
    const state = _listSortState[sortId];
    if (!state) return;
    if (state.sort.column === key) {
        state.sort.direction = state.sort.direction === 'asc' ? 'desc' : 'asc';
    } else {
        state.sort.column = key;
        // Date-like columns feel more natural newest-first on first
        // click; everything else (text, money) defaults to ascending.
        state.sort.direction = /(^|_)date$/.test(key) ? 'desc' : 'asc';
    }
    // the order is the person's own now, not a date range's (#1909)
    state.rangeSort = false;
    // the whole list in the new order, from its first page
    state.page = 0;
    const wrap = document.getElementById(`${sortId}-table`);
    if (!wrap) return;
    ListView.redraw(sortId, { top: true });
    // the keyboard stays on the heading it pressed
    wrap.querySelector(`th.sort-active .th-sort`)?.focus();
}

/**
 * A record list's action button, in its place on every row (#1647).
 *
 * A button a row cannot use because of the row itself (a paid invoice's
 * Write Off, a void bill's Edit) is still drawn where it always sits, so
 * every row's buttons line up and a missing action is never mistaken for
 * one that is merely not possible: grayed, aria-disabled (as the import
 * review's boxes that cannot be ticked, IIFPage), the reason as its tooltip
 * and its accessible description, and nothing happens on a click, Enter or
 * Space. It stays a Tab stop, so the keyboard and a screen reader reach it
 * and hear why. A button a sign-in may not use (read-only, an accountant's,
 * not the administrator's) or a feature switched off leaves out stays out,
 * as before: the page leaves it out, and the read-only rules hide a live
 * one as they always have (App.hideWriteControls); an unavailable one is
 * never drawn for a locked sign-in at all, so it gains no grayed writes.
 *
 * rowAction(label, onclick, { cls, attrs, off, read })
 *   label:   the button's words (markup: the caller escapes what a user typed)
 *   onclick: the call the live button makes (kept on the unavailable one,
 *            so the read-only rules that read it still apply)
 *   cls:     'btn-secondary' (default), 'btn-primary' or 'btn-danger'
 *   attrs:   its other attributes as written ('data-write title="…"')
 *   off:     '' when the row can use it; otherwise why not, in plain words
 *            (plain text, through T()/Terms.text where it names a document
 *            or a party)
 *   read:    the action only reads (History): a locked sign-in sees it
 *            unavailable too
 */
let _rowActionSeq = 0;
function rowAction(label, onclick, { cls = 'btn-secondary', attrs = '', off = '', read = false } = {}) {
    attrs = attrs ? ` ${attrs.trim()}` : '';
    if (!off) return `<button class="btn btn-sm ${cls}"${attrs} onclick="${onclick}">${label}</button>`;
    if (typeof App !== 'undefined') {
        if (!read && typeof App.isLocked === 'function' && App.isLocked()) return '';
        if (/\sdata-admin\b/.test(attrs) && typeof App.isAdmin === 'function' && !App.isAdmin()) return '';
    }
    const id = `row-action-why-${++_rowActionSeq}`;
    const why = escapeHtml(off);
    // the reason is the tooltip, not a title the live button carries
    attrs = attrs.replace(/\stitle="[^"]*"/, '');
    return `<button class="btn btn-sm ${cls} btn-unavailable"${attrs} onclick="${onclick}" aria-disabled="true" data-unavailable`
        + ` title="${why}" aria-describedby="${id}">${label}</button><span hidden id="${id}">${why}</span>`;
}

// An unavailable row action (rowAction) does nothing: its click, and the
// click Enter or Space makes, stops here, before the button's own call or
// the row's.
if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('click', (e) => {
        const el = e.target && e.target.closest ? e.target.closest('[data-unavailable]') : null;
        if (!el) return;
        e.preventDefault();
        e.stopImmediatePropagation();
    }, true);
}

/**
 * A row's less-used actions under one More button (#1647), so a row with
 * many buttons stays on one line: the WAI-ARIA menu button, the same on
 * every list that uses it.
 *
 * rowMore(items) draws the button and its menu, last on the row; each
 * item is rowMenuItem(label, onclick, { cls, attrs, off, read }), the
 * action rowAction draws on the row, with the same arguments and the same
 * rules. A live item carries its call and its attributes (data-write,
 * data-destructive, data-admin), so the read-only, bookkeeper, accountant
 * and administrator passes hide it as they hide a row's button
 * (App.hideWriteControls, App.adminPass); one the row cannot use is
 * listed in its place, grayed and aria-disabled, its reason written under
 * its words and as its description, and choosing it does nothing (the
 * capture listener above); one a locked sign-in may not use is never drawn
 * (as rowAction leaves it out). A menu with nothing drawn draws no button,
 * and one whose items the passes hid all is hidden with its button
 * (RowMore.prune, from App.rolePass). `label` names the button where it is
 * not a row's More (a report's Save As). cls 'btn-danger' or data-destructive
 * marks the destructive item (Void), drawn in the danger color.
 *
 * Enter, Space or Down on the button open the menu at its first item (Up
 * at its last), Up and Down move round it, Home and End go to its ends,
 * Escape closes it back to the button, Tab closes it and moves on, and a
 * click elsewhere closes it; one is open at a time. It opens fixed to the
 * window beside its button, under it or else over it, kept inside the
 * window, so a list's scrolling box never clips it; a scroll that moves
 * the button, or the window's resize, closes it. Open, it is in the
 * window's top layer where the engine has one (a popover, shown by hand):
 * WebKit cut a menu in a held buttons column off at the list's box, fixed
 * or not (#1819).
 *
 * A row that opens on a click (Jobs, Customers, Vendors) never hears a
 * click on its own More or in its menu: the row's call is written on the
 * row and runs before a listener on the document can, so More opened the
 * job (#1819). The button's click is taken on the way down, and an item's
 * goes no further than the item once its own call has run.
 */
let _rowMoreSeq = 0;
function rowMenuItem(label, onclick, { cls = '', attrs = '', off = '', read = false } = {}) {
    attrs = attrs ? ` ${attrs.trim()}` : '';
    const item = `type="button" role="menuitem" tabindex="-1" class="row-more-item${cls === 'btn-danger' ? ' row-more-item--danger' : ''}"`;
    if (!off) return `<button ${item}${attrs} onclick="${onclick}">${label}</button>`;
    if (typeof App !== 'undefined') {
        if (!read && typeof App.isLocked === 'function' && App.isLocked()) return '';
        if (/\sdata-admin\b/.test(attrs) && typeof App.isAdmin === 'function' && !App.isAdmin()) return '';
    }
    const id = `row-more-why-${++_rowMoreSeq}`;
    const why = escapeHtml(off);
    attrs = attrs.replace(/\stitle="[^"]*"/, '');
    // named by its words, described by its reason (written under them)
    return `<button ${item}${attrs} onclick="${onclick}" aria-disabled="true" data-unavailable`
        + ` title="${why}" aria-labelledby="${id}-label" aria-describedby="${id}">`
        + `<span id="${id}-label">${label}</span><span class="row-more-why" id="${id}">${why}</span></button>`;
}
function rowMore(items, label = 'More') {
    const drawn = (items || []).filter(Boolean);
    if (!drawn.length) return '';
    const n = ++_rowMoreSeq;
    return `<span class="row-more" data-row-more><button type="button" class="btn btn-sm btn-secondary row-more-btn"`
        + ` id="row-more-btn-${n}" aria-haspopup="menu" aria-expanded="false" aria-controls="row-more-${n}">${label}</button>`
        + `<span class="row-more-menu" role="menu" id="row-more-${n}" aria-labelledby="row-more-btn-${n}" hidden>${drawn.join('')}</span></span>`;
}
const RowMore = {
    _open: null,  // { btn, menu, at: the button's place when it opened }

    // the More button of an item in its menu; any other control is itself
    buttonOf(el) {
        const w = el && el.closest && el.closest('.row-more-menu') ? el.closest('[data-row-more]') : null;
        return (w && w.querySelector('.row-more-btn')) || el;
    },

    // the items a sign-in is offered: not hidden by the role passes
    items(menu) {
        return [...menu.querySelectorAll('[role="menuitem"]')]
            .filter(el => !el.hidden && !el.classList.contains('hidden'));
    },

    // A More whose items the role passes hid all is hidden itself.
    prune(root) {
        if (!root || !root.querySelectorAll) return;
        root.querySelectorAll('[data-row-more]').forEach(w => {
            const menu = w.querySelector('[role="menu"]');
            w.classList.toggle('hidden', !menu || !RowMore.items(menu).length);
        });
    },

    open(btn, last) {
        const menu = document.getElementById(btn.getAttribute('aria-controls'));
        RowMore.close(false);
        const items = menu ? RowMore.items(menu) : [];
        if (!items.length) return;
        menu.hidden = false;
        RowMore.lift(menu, true);
        items.forEach(item => item.addEventListener('click', RowMore.onItem));
        btn.setAttribute('aria-expanded', 'true');
        RowMore._open = { btn, menu, at: null };
        // over the cells under it where the column is held (#1682)
        if (btn.closest('td')) btn.closest('td').classList.add('row-more-open');
        RowMore.place(btn, menu);
        items[last ? items.length - 1 : 0].focus({ preventScroll: true });
    },

    close(refocus) {
        const o = RowMore._open;
        if (!o) return;
        RowMore._open = null;
        RowMore.lift(o.menu, false);
        o.menu.hidden = true;
        o.btn.setAttribute('aria-expanded', 'false');
        if (o.btn.closest('td')) o.btn.closest('td').classList.remove('row-more-open');
        if (refocus && o.btn.isConnected) o.btn.focus();
    },

    // Into the window's top layer and out of it, where the engine has one.
    // Shown by hand (popover="manual"): the keys, the click elsewhere and
    // the focus are RowMore's own, as they are without it.
    lift(menu, up) {
        if (typeof menu.showPopover !== 'function') return;
        try {
            if (up) {
                menu.setAttribute('popover', 'manual');
                menu.showPopover();
            } else if (menu.hasAttribute('popover')) {
                // hiding one gives the focus in it back to what had it
                // before; where the focus goes next is close()'s to say
                const at = document.activeElement;
                if (at && menu.contains(at)) at.blur();
                if (menu.isConnected && menu.matches(':popover-open')) menu.hidePopover();
                menu.removeAttribute('popover');
            }
        } catch (e) {
            menu.removeAttribute('popover');
        }
    },

    // Fixed to the window: under the button, its right edge at the
    // button's, or over it where the window has no room below; inside the
    // window. Measured where the menu lies at the window's corners, so the
    // page's text size (html zoom) is counted however the engine reports it.
    place(btn, menu) {
        const s = menu.style;
        Object.assign(s, { left: '0px', top: '0px', right: 'auto', bottom: 'auto' });
        const o = menu.getBoundingClientRect();
        Object.assign(s, { left: 'auto', top: 'auto', right: '0px', bottom: '0px' });
        const e = menu.getBoundingClientRect();
        const k = o.width ? menu.offsetWidth / o.width : 1;
        const b = btn.getBoundingClientRect();
        const w = o.width, h = o.height, gap = 2 / k;
        const x = Math.max(o.left + gap, Math.min(b.right - w, e.right - w - gap));
        let y = b.bottom + gap;
        if (y + h > e.bottom - gap) y = b.top - gap - h >= o.top + gap ? b.top - gap - h : Math.max(o.top + gap, e.bottom - gap - h);
        Object.assign(s, { left: `${(x - o.left) * k}px`, top: `${(y - o.top) * k}px`, right: 'auto', bottom: 'auto' });
        RowMore._open.at = `${b.left},${b.top}`;
    },

    // what is open, still on the page (a list drawn again drops it)
    current() {
        const o = RowMore._open;
        if (o && !o.menu.isConnected) RowMore._open = null;
        return RowMore._open;
    },

    onKeydown(e) {
        if (e.altKey || e.ctrlKey || e.metaKey) return;
        const t = e.target;
        const o = RowMore.current();
        if (t && t.classList && t.classList.contains('row-more-btn')) {
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                e.stopPropagation();
                RowMore.open(t, e.key === 'ArrowUp');
            } else if (e.key === 'Escape' && o && o.btn === t) {
                e.preventDefault();
                e.stopPropagation();
                RowMore.close(true);
            }
            return;
        }
        if (!o || !o.menu.contains(t)) return;
        if (e.key === 'Tab') {
            // on from the button, as if the menu were not there
            RowMore.close(true);
            return;
        }
        const items = RowMore.items(o.menu);
        const at = items.indexOf(t);
        const to = {
            ArrowDown: () => items[(at + 1) % items.length],
            ArrowUp: () => items[(at - 1 + items.length) % items.length],
            Home: () => items[0],
            End: () => items[items.length - 1],
        }[e.key];
        if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            RowMore.close(true);
        } else if (to) {
            e.preventDefault();
            e.stopPropagation();
            to().focus({ preventScroll: true });
        }
    },

    press(btn) {
        const o = RowMore.current();
        if (o && o.btn === btn) RowMore.close(true);
        else RowMore.open(btn, false);
    },

    // The row a click would open: its call is written on the row itself
    _rowOf(el) {
        return el && el.closest ? el.closest('tr[onclick]') : null;
    },

    // On the way down, before a row that opens on a click hears it: More
    // in such a row, and the menu's own edge there (not an item, whose
    // call must run first: onItem).
    onClickFirst(e) {
        const t = e.target && e.target.closest ? e.target : null;
        if (!t || !RowMore._rowOf(t)) return;
        const btn = t.closest('.row-more-btn');
        if (!btn && !(t.closest('.row-more-menu') && !t.closest('.row-more-item'))) return;
        e.stopPropagation();
        if (btn) RowMore.press(btn);
    },

    onClick(e) {
        const btn = e.target && e.target.closest ? e.target.closest('.row-more-btn') : null;
        if (btn) RowMore.press(btn);
    },

    // An item chosen (an unavailable one never gets here): its call has
    // run, whether or not the call kept the click to itself; the menu
    // closes, the focus back on More unless the call took it (a dialog).
    // Listened for on the item, after its own call (RowMore.open).
    onItem(e) {
        const item = e.currentTarget;
        if (RowMore._rowOf(item)) e.stopPropagation();
        const o = RowMore.current();
        if (!o || !o.menu.contains(item)) return;
        const back = !document.activeElement || document.activeElement === document.body || o.menu.contains(document.activeElement);
        RowMore.close(back);
    },

    onPointerDown(e) {
        const o = RowMore.current();
        if (!o) return;
        const t = e.target;
        if (o.menu.contains(t)) {
            // the menu's own edge is not the row under it
            if (!(t.closest && t.closest('.row-more-item'))) e.preventDefault();
            return;
        }
        if (!o.btn.contains(t)) RowMore.close(false);
    },

    onFocusIn(e) {
        const o = RowMore.current();
        if (o && !o.menu.contains(e.target) && e.target !== o.btn) RowMore.close(false);
    },

    onScroll(e) {
        const o = RowMore.current();
        if (!o || (e.target && e.target.nodeType === 1 && o.menu.contains(e.target))) return;
        const b = o.btn.getBoundingClientRect();
        if (`${b.left},${b.top}` !== o.at) RowMore.close(false);
    },
};
if (typeof window !== 'undefined') window.RowMore = RowMore;
if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('keydown', RowMore.onKeydown, true);
    document.addEventListener('click', RowMore.onClickFirst, true);
    document.addEventListener('click', RowMore.onClick);
    document.addEventListener('mousedown', RowMore.onPointerDown, true);
    document.addEventListener('focusin', RowMore.onFocusIn);
    document.addEventListener('scroll', RowMore.onScroll, true);
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
        window.addEventListener('resize', () => RowMore.close(false));
    }
}

// Every row a list endpoint has, a page at a time. For lists that must be
// complete — the open invoices a payment can go to — never just the newest
// page (issue #191). It asks until a page comes back empty, so a server that
// sends fewer than asked for (payroll sends at most 500) is read to the end.
async function fetchAllPages(path, pageSize = 1000) {
    const sep = path.includes('?') ? '&' : '?';
    let all = [];
    let skip = 0;
    for (let n = 0; n < 1000; n++) { // a million rows; never an endless loop
        const url = path + sep + 'skip=' + skip + '&limit=' + pageSize;
        const page = await API.get(url);
        if (!page.length) break;
        all = all.concat(page);
        skip += page.length;
    }
    return all;
}

// A picker lists the newest page of a list. When that page came back full
// there are older rows it cannot show, so the picker gets a box that asks
// the server by number or name and puts what it finds in the list (#1848).
// Each kind answers [{ value, label }, ...]; label is plain text, escaped here.
const FindOlder = {
    PAGE: 500,   // what a list endpoint sends when no limit is asked for
    FOUND: 100,  // most matches asked for at a time
    // looked up when the box is used, so a page's file can load in any order
    kinds: {
        fillsInvoice: (q) => PurchaseOrdersPage.findInvoices(q),
        linkPO: (q) => InvoicesPage.findPOs(q),
        assetDocument: (q) => FixedAssetsPage.findDocuments(q),
    },
    _first: new WeakMap(),   // each list as it was before anything was typed
    _timers: new WeakMap(),
    _asked: new WeakMap(),

    // The box for the <select> with this id; nothing when the list is whole.
    boxHtml(selectId, kind, cut, label) {
        if (!cut) return '';
        const id = escapeHtml(selectId);
        return `<input type="search" class="find-older" id="${id}-find" data-find-for="${id}" data-find-kind="${escapeHtml(kind)}"
                aria-label="${escapeHtml(label)}" placeholder="${escapeHtml(label)}" autocomplete="off" aria-describedby="${id}-found"
                oninput="FindOlder.typed(this)" onkeydown="FindOlder.key(event, this)" style="margin-bottom:4px;">
            <div id="${id}-found" class="find-older-status" role="status" style="font-size:10px; color:var(--gray-500);">The list shows the newest. Type here to find an older one.</div>`;
    },

    // Enter looks at once and must not save the form the box sits in.
    key(e, box) {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        clearTimeout(FindOlder._timers.get(box));
        FindOlder.run(box);
    },

    typed(box) {
        clearTimeout(FindOlder._timers.get(box));
        FindOlder._timers.set(box, setTimeout(() => FindOlder.run(box), 250));
    },

    async run(box) {
        const select = document.getElementById(box.dataset.findFor);
        const find = FindOlder.kinds[box.dataset.findKind];
        if (!select || !find) return;
        const status = document.getElementById(box.dataset.findFor + '-found');
        const say = (text) => { if (status) status.textContent = text; };
        if (!FindOlder._first.has(select)) FindOlder._first.set(select, select.innerHTML);
        const chosen = select.value;
        const q = box.value.trim();
        const asked = (FindOlder._asked.get(box) || 0) + 1;
        FindOlder._asked.set(box, asked);
        if (!q) {
            // the list as it opened, with what is chosen now still chosen
            const kept = FindOlder._option(select, chosen);
            select.innerHTML = FindOlder._first.get(select);
            FindOlder._keep(select, chosen, kept);
            say('The list shows the newest. Type here to find an older one.');
            return;
        }
        let rows;
        try { rows = await find(q, box); } catch (err) { say(err.message || 'Could not look that up.'); return; }
        if (FindOlder._asked.get(box) !== asked) return;  // an answer to older typing
        const kept = FindOlder._option(select, chosen);
        const blank = FindOlder._option(select, '');
        select.innerHTML = (blank || '') + rows
            .map(r => `<option value="${escapeHtml(r.value)}">${escapeHtml(r.label)}</option>`).join('');
        FindOlder._keep(select, chosen, kept);
        if (!rows.length) say('None found.');
        else say(`${rows.length} found.` + (rows.length >= FindOlder.FOUND ? ' There may be more: type more to narrow it.' : ''));
    },

    _option(select, value) {
        const opt = Array.from(select.options).find(o => o.value === String(value));
        return opt ? opt.outerHTML : null;
    },

    // What was chosen stays chosen, and stays in the list, whatever was found.
    _keep(select, chosen, html) {
        if (chosen && html && !Array.from(select.options).some(o => o.value === chosen)) {
            select.insertAdjacentHTML('beforeend', html);
        }
        select.value = chosen;
    },
};

function filterRows(selectId, rowSelector) {
    const status = $(`#${selectId}`)?.value;
    $$(rowSelector).forEach(row => {
        row.style.display = (!status || row.dataset.status === status) ? '' : 'none';
    });
}
const COUNTRIES = [
    { code: 'US', name: 'United States' },
    { code: 'CA', name: 'Canada' },
    { code: 'IE', name: 'Ireland' },
    { code: 'GB', name: 'United Kingdom' },
    { code: 'AU', name: 'Australia' },
    { code: '-', name: '──────────', disabled: true },
    { code: 'AR', name: 'Argentina' },
    { code: 'AT', name: 'Austria' },
    { code: 'BE', name: 'Belgium' },
    { code: 'BR', name: 'Brazil' },
    { code: 'BG', name: 'Bulgaria' },
    { code: 'CL', name: 'Chile' },
    { code: 'CN', name: 'China' },
    { code: 'CO', name: 'Colombia' },
    { code: 'HR', name: 'Croatia' },
    { code: 'CZ', name: 'Czech Republic' },
    { code: 'DK', name: 'Denmark' },
    { code: 'EG', name: 'Egypt' },
    { code: 'EE', name: 'Estonia' },
    { code: 'FI', name: 'Finland' },
    { code: 'FR', name: 'France' },
    { code: 'DE', name: 'Germany' },
    { code: 'GR', name: 'Greece' },
    { code: 'HK', name: 'Hong Kong' },
    { code: 'HU', name: 'Hungary' },
    { code: 'IS', name: 'Iceland' },
    { code: 'IN', name: 'India' },
    { code: 'ID', name: 'Indonesia' },
    { code: 'IL', name: 'Israel' },
    { code: 'IT', name: 'Italy' },
    { code: 'JP', name: 'Japan' },
    { code: 'KE', name: 'Kenya' },
    { code: 'LV', name: 'Latvia' },
    { code: 'LT', name: 'Lithuania' },
    { code: 'LU', name: 'Luxembourg' },
    { code: 'MY', name: 'Malaysia' },
    { code: 'MX', name: 'Mexico' },
    { code: 'MA', name: 'Morocco' },
    { code: 'NL', name: 'Netherlands' },
    { code: 'NZ', name: 'New Zealand' },
    { code: 'NG', name: 'Nigeria' },
    { code: 'NO', name: 'Norway' },
    { code: 'PK', name: 'Pakistan' },
    { code: 'PE', name: 'Peru' },
    { code: 'PH', name: 'Philippines' },
    { code: 'PL', name: 'Poland' },
    { code: 'PT', name: 'Portugal' },
    { code: 'RO', name: 'Romania' },
    { code: 'SA', name: 'Saudi Arabia' },
    { code: 'SG', name: 'Singapore' },
    { code: 'SK', name: 'Slovakia' },
    { code: 'SI', name: 'Slovenia' },
    { code: 'ZA', name: 'South Africa' },
    { code: 'KR', name: 'South Korea' },
    { code: 'ES', name: 'Spain' },
    { code: 'SE', name: 'Sweden' },
    { code: 'CH', name: 'Switzerland' },
    { code: 'TW', name: 'Taiwan' },
    { code: 'TH', name: 'Thailand' },
    { code: 'TR', name: 'Turkey' },
    { code: 'UA', name: 'Ukraine' },
    { code: 'AE', name: 'United Arab Emirates' },
    { code: 'UY', name: 'Uruguay' },
    { code: 'VN', name: 'Vietnam' },
];

// A customer's name in a picker and a list: "Parent: Sub" for a
// sub-customer (#638), the name itself otherwise. The API's full_name;
// a row made on the page (a quick add) has only its name.
function customerLabel(c) {
    return (c && (c.full_name || c.name)) || '';
}

function countryOptions(selected) {
    return COUNTRIES.map(c =>
        `<option value="${c.code}"${c.disabled ? ' disabled' : ''}${c.code === selected ? ' selected' : ''}>${c.name}</option>`
    ).join('');
}

// ---------------------------------------------------------------------------
// Class tracking dimension — shared dropdown for entry forms.
// Returns a labeled form-group; the system-default class ("Uncategorized")
// lists first and is preselected when no selectedId is given. Archived
// classes are excluded (historical rows keep them; new entries can't).
// ---------------------------------------------------------------------------
// With Settings' "Warn when a transaction is saved without a class" on
// (#243), a new document starts with no class chosen — a blank first
// choice — and ClassWarn.ok asks before it is saved that way.
async function classFormGroupHtml(selectedId) {
    let classes = [];
    try { classes = await API.get('/classes'); } catch (e) { return ''; }
    if (!classes.length) return '';
    const blank = !selectedId && ClassWarn.enabled();
    return ClassPick.group({
        name: 'class_id', list: classes, selected: selectedId || null, pickDefault: !blank,
        lead: blank ? ClassPick.chooseOption() : '',
    });
}

// ---------------------------------------------------------------------------
// Class pickers, class columns and class filters (#1648, discussion #1647).
// Every class <select>, class column and class filter in the window is
// drawn here, so what a class picker offers and when a class shows at all
// are said in one place; tests/test_class_pickers_shared.py fails a page
// that draws its own. The kinds:
//   group() / picker()     a form's labeled Class field / the bare select
//   lineHead() / lineCell() a grid's Class column, a picker on each line
//   filter()               a report's or a list's class filter
//   head() / text() / column() / said()  a read-only class: a column's
//                          heading, a cell, a listViewHtml column, a line
//                          of a record's view
// with options() for their <option>s and keep() to choose, after the
// draw, a class a picker does not list (one archived since).
//
// Classes turned off under Settings → Company → Features (#1648; a
// nonprofit keeps them on, its funds are its classes): a form's field and
// a line's picker become a hidden field holding the record's own class
// (`kept`), so an edit never strips it and a new record sends none, as a
// blank picker does; a grid's Class column stays as a hidden cell, so the
// columns after it keep their headings; filters, read-only columns and
// view lines are not drawn.
//
// A picker's parts: `id`, `name`, `cls` (its class attribute), `aria` (its
// aria-label) and `attrs` (the rest, as written: ' data-no-search
// onchange="…"'); its options are `options` (drawn already) or `list` with
// the options() choices below. `kept` is the record's own class, what the
// field holds for the record (the selected one unless given).
// ---------------------------------------------------------------------------
const ClassPick = {
    // Does the window show classes? (featureOn: utils.js, below)
    shown() { return typeof featureOn !== 'function' || featureOn('classes'); },

    // "— choose a class —", chosen: the first option where Settings asks
    // for a class to be picked every time (#243)
    chooseOption() { return `<option value="" selected>— choose a ${T('class').toLowerCase()} —</option>`; },

    // The <option>s of the class list `list`, in its order (the server's:
    // the system default first, then by name).
    //   lead         options before the classes ('<option value="">All</option>')
    //   selected     the id chosen (null or '': none)
    //   archived     which archived classes are listed: 'all' (the default:
    //                every one in `list`), 'own' (the selected one only),
    //                'none'
    //   mark         " (archived)" after an archived class's name
    //   pickDefault  with none selected, the system default is
    options(list, o = {}) {
        const sel = o.selected === undefined || o.selected === null ? '' : String(o.selected);
        const archived = o.archived || 'all';
        const rows = (list || []).filter(c => !c.is_archived || archived === 'all'
            || (archived === 'own' && sel !== '' && String(c.id) === sel));
        return (o.lead || '') + rows.map(c => {
            const on = sel !== '' ? String(c.id) === sel : !!(o.pickDefault && c.is_system_default);
            return `<option value="${c.id}"${on ? ' selected' : ''}>${escapeHtml(c.name)}${o.mark && c.is_archived ? ' (archived)' : ''}</option>`;
        }).join('');
    },

    _attrs(o) {
        return (o.id ? ` id="${escapeHtml(o.id)}"` : '') + (o.name ? ` name="${escapeHtml(o.name)}"` : '')
            + (o.cls ? ` class="${escapeHtml(o.cls)}"` : '');
    },
    _options(o) { return o.options !== undefined ? o.options : ClassPick.options(o.list, o); },
    _kept(o) {
        const v = o.kept !== undefined ? o.kept : o.selected;
        return v === undefined || v === null ? '' : String(v);
    },
    _select(o) {
        if (!ClassPick.shown()) {
            return `<input type="hidden"${ClassPick._attrs(o)} value="${escapeHtml(ClassPick._kept(o))}">`;
        }
        return `<select${ClassPick._attrs(o)}${o.aria ? ` aria-label="${escapeHtml(o.aria)}"` : ''}${o.attrs || ''}>${ClassPick._options(o)}</select>`;
    },

    // The bare picker, for a place that labels it itself (a review row,
    // the register's entry row, a bulk bar).
    picker(o = {}) { return ClassPick._select(o); },

    // A form's Class field: `label` (T('Class') unless given) over the
    // picker, tied to it by `for` when it has an id; `labelAttrs` and
    // `groupAttrs` are written into the label's and the group's tags. With
    // `bare`, the label and the picker side by side, no group (a toolbar).
    group(o = {}) {
        if (!ClassPick.shown()) return ClassPick._select(o);
        const label = o.label !== undefined ? o.label : T('Class');
        const pair = `<label${o.id ? ` for="${escapeHtml(o.id)}"` : ''}${o.labelAttrs || ''}>${label}</label>
            ${ClassPick._select(o)}`;
        return o.bare ? pair : `<div class="form-group"${o.groupAttrs || ''}>${pair}</div>`;
    },

    // A grid's Class column: the heading, and the picker in a line's cell.
    lineHead(attrs = '') {
        return ClassPick.shown() ? `<th scope="col"${attrs}>${T('Class')}</th>` : '<th scope="col" hidden></th>';
    },
    lineCell(o = {}) { return `<td${o.tdAttrs || ''}${ClassPick.shown() ? '' : ' hidden'}>${ClassPick._select(o)}</td>`; },

    // A report's or a list's filter: its label and picker, side by side,
    // or in a form-group with `group: true`.
    filter(o = {}) {
        if (!ClassPick.shown()) return '';
        const label = o.label !== undefined ? o.label : T('Class');
        const pair = `<label for="${escapeHtml(o.id)}"${o.labelAttrs || ''}>${label}</label>
            ${ClassPick._select(o)}`;
        return o.group ? `<div class="form-group"${o.groupAttrs || ''}>${pair}</div>` : pair;
    },

    // A read-only Class column: its heading, a cell (`empty` where the
    // row has none) and a listViewHtml column (sorted by `key`, if given).
    head(attrs = '') { return ClassPick.shown() ? `<th scope="col"${attrs}>${T('Class')}</th>` : ''; },
    text(name, o = {}) {
        return ClassPick.shown() ? `<td${o.attrs || ''}>${name ? escapeHtml(name) : (o.empty || '')}</td>` : '';
    },
    column(key) { return ClassPick.shown() ? [key ? { label: T('Class'), key } : T('Class')] : []; },
    // a record's view: "Class: Retail", a line of its details (none
    // without a class)
    said(name) { return name && ClassPick.shown() ? `<strong>${T('Class')}:</strong> ${escapeHtml(name)}<br>` : ''; },

    // Choose `id` in a drawn picker, adding it as a choice named `text`
    // when the picker does not list it (a class archived since); no
    // `text`, nothing is added.
    keep(el, id, text) {
        if (!el) return;
        const want = id === undefined || id === null ? '' : String(id);
        if (el.tagName === 'SELECT' && text && ![...el.options].some(o => o.value === want)) {
            const opt = document.createElement('option');
            opt.value = want;
            opt.textContent = text;
            el.appendChild(opt);
        }
        el.value = want;
    },
};
// ---- end of the class pickers ----------------------------------------------

// Settings → Classes → "Warn when a transaction is saved without a class"
// (#243, QuickBooks' "Prompt to assign classes"). Every document form asks
// ClassWarn.ok before it saves: with the setting off, or a class chosen on
// the header, or one on every line, it says yes; otherwise it asks, and the
// person decides — a transaction saved without a class is reported under
// Uncategorized, which is what the by-class reports always promised. The
// setting arrives with the company settings the shell loads (App.settings).
const ClassWarn = {
    // never while Classes is turned off (#1648): there is no field to fill
    enabled() {
        return typeof App !== 'undefined' && !!App.settings && App.settings.class_warn_blank === 'true'
            && ClassPick.shown();
    },
    message() {
        return Terms.text('No class is chosen, so this will be reported under Uncategorized on the P&L by Class. Save it anyway?');
    },
    // `lines`, for a multi-line form: { rows: '#bill-lines tr', cls: 'line-function' }
    // — the line selects are `.${cls}-fund`; a class on every line is as good
    // as one on the header. `used(row)`, on a form that keeps a blank line
    // open, says which rows are lines: a blank one has no class to choose.
    async ok(form, lines = null) {
        if (!ClassWarn.enabled()) return true;
        if (!form || !form.class_id) return true;   // no class picker on this form
        if (form.class_id.value) return true;
        if (lines) {
            const selects = $$(lines.rows).filter(r => !lines.used || lines.used(r)).map(r => r.querySelector(`.${lines.cls}-fund`)).filter(Boolean);
            if (selects.length && selects.every(sel => sel.value)) return true;
        }
        return await askConfirm(ClassWarn.message());
    },
    // a page form with its own class select (Make Deposits)
    async okValue(value) {
        if (!ClassWarn.enabled() || value) return true;
        return await askConfirm(ClassWarn.message());
    },
};

// Make Deposits' destination (#734, #735), from Settings → Connections →
// Deposits: default_deposit_account_id is the bank account Make Deposits
// opens on, and the first bank listed under Undeposited Funds in a
// payment's or a sales receipt's Deposit To ("" = none: today's order);
// deposit_account_ids (a JSON list, "[]" = every bank account) narrows the
// bank accounts those pickers offer; an account deactivated in the chart is
// left off them (#741) unless it is an existing record's own. Nothing is
// hidden anywhere else. Pure
// functions of the settings and the bank accounts a page already has; a
// page loaded alone (the node probes) may not have this object, so pages
// ask with typeof.
const DepositAccounts = {
    _settings(s) {
        return s || (typeof App !== 'undefined' && App.settings) || {};
    },
    // the default's id as a string, '' for none
    defaultId(s) {
        const v = String(DepositAccounts._settings(s).default_deposit_account_id || '').trim();
        return /^\d+$/.test(v) ? v : '';
    },
    // the default, when it is one of `banks` and still active; '' otherwise
    // (a default deactivated after it was chosen never opens a deposit)
    startId(banks, s) {
        const d = DepositAccounts.defaultId(s);
        return d && (banks || []).some(a => String(a.id) === d && a.is_active !== false) ? d : '';
    },
    // the chosen ids as strings; [] for every bank account
    chosenIds(s) {
        let ids = [];
        try { ids = JSON.parse(DepositAccounts._settings(s).deposit_account_ids || '[]'); } catch (err) { ids = []; }
        return Array.isArray(ids) ? ids.map(String).filter(v => /^\d+$/.test(v)) : [];
    },
    // `accounts` less the ones deactivated in the chart (#741), which take
    // no new deposit (the server refuses one), except `keepId`, an
    // existing record's own account, so an edit keeps it
    active(accounts, keepId = null) {
        const keep = keepId === null || keepId === undefined ? '' : String(keepId);
        return (accounts || []).filter(a => a.is_active !== false || String(a.id) === keep);
    },
    // The bank accounts a deposit destination offers, in their own order:
    // the active chosen ones (every active one when none is chosen, or
    // none of them is here), plus `keepId`, an existing record's own
    // account, wherever it is and even when inactive, so an edit keeps it.
    banks(banks, s, keepId = null) {
        const chosen = new Set(DepositAccounts.chosenIds(s));
        const keep = keepId === null || keepId === undefined ? '' : String(keepId);
        const usable = DepositAccounts.active(banks, keepId);
        const shown = usable.filter(a => chosen.has(String(a.id)) || String(a.id) === keep);
        return chosen.size && usable.some(a => chosen.has(String(a.id))) ? shown : usable;
    },
    // Customer deposits and retainers (#1237): the liability accounts
    // Settings → Deposits lists for Record Payment's Deposit To, in the
    // chart's order. Only active liability accounts canHoldCustomerDeposits
    // takes (the server refuses the rest on save, and treats one ticked
    // before it stopped qualifying as not ticked), plus
    // `keepId` when it is one of them, so an edit keeps it even if
    // deactivated since. [] when none is listed: the form as before.
    customerDepositIds(s) {
        let ids = [];
        try { ids = JSON.parse(DepositAccounts._settings(s).customer_deposit_account_ids || '[]'); } catch (err) { ids = []; }
        return Array.isArray(ids) ? ids.map(String).filter(v => /^\d+$/.test(v)) : [];
    },
    customerDeposits(accounts, s, keepId = null) {
        const chosen = new Set(DepositAccounts.customerDepositIds(s));
        if (!chosen.size) return [];
        return DepositAccounts.active(accounts, keepId)
            .filter(a => chosen.has(String(a.id)) && DepositAccounts.canHoldCustomerDeposits(a, s, accounts));
    },
    // The payroll liabilities (#1237): the seeded 23xx accounts a pay run,
    // a benefits posting or a PTO accrual finds by number, and every account
    // a payroll_*_account_id setting names, as id strings. Never a customer
    // deposit account (the server refuses them on save, and ignores one
    // ticked before it became one).
    PAYROLL_NUMBERS: ['2300', '2310', '2320', '2330', '2340', '2350', '2360', '2370', '2380', '2390'],
    payrollIds(accounts, s) {
        const out = new Set((accounts || [])
            .filter(a => DepositAccounts.PAYROLL_NUMBERS.includes(String(a.account_number || '')))
            .map(a => String(a.id)));
        const set = DepositAccounts._settings(s);
        for (const key of Object.keys(set)) {
            if (!/^payroll_.+_account_id$/.test(key)) continue;
            const v = String(set[key] || '').trim();
            if (/^\d+$/.test(v)) out.add(v);
        }
        return out;
    },
    // The construction liabilities the app posts to on its own, by the name
    // the posting code finds them by (accounting.CONSTRUCTION_ACCOUNTS):
    // retainage held from subs, the WIP entry's two, use tax, and Customer
    // Deposits, whose job deposits the pay application applies (a Record
    // Payment from it would apply that money twice). Never a customer
    // deposit account (tests/test_retainer_account_guards.py pins the list).
    // These are the accounts' names as stored, matched and never shown, so
    // a nonprofit's chart is matched by the same names.
    CONSTRUCTION_POSTED_NAMES: [
        'Retainage Payable',
        'Billings in Excess of Costs and Estimated Earnings',
        'Provision for Loss on Uncompleted Contracts',
        'Customer Deposits', // literal face: an account name matched, not shown
        'Use Tax Payable',
    ],
    // a liability that is no bank or credit card account, no control
    // account, no construction account the app posts to and no payroll
    // account (#1237): the rule the server's save applies, less being
    // active, which the caller decides
    canHoldCustomerDeposits(a, s, accounts) {
        return !!a && a.account_type === 'liability' && !a.bank_kind && !a.is_control
            && !DepositAccounts.CONSTRUCTION_POSTED_NAMES.includes(a.name)
            && !DepositAccounts.payrollIds(accounts, s).has(String(a.id));
    },
    // `banks` with the default first, the rest in their own order
    defaultFirst(banks, s) {
        const d = DepositAccounts.startId(banks, s);
        if (!d) return banks;
        return banks.filter(a => String(a.id) === d).concat(banks.filter(a => String(a.id) !== d));
    },
};

// Pay Bills' Pay From Account (#1423), from Settings → Connections → Bill
// Payments: default_pay_from_account_id is the account Pay Bills opens on
// ("" = none: Select..., as before). Pure functions of the settings and the
// accounts the form already offers; a page loaded alone (the node probes)
// may not have this object, so pages ask with typeof.
const PayFromAccounts = {
    // the default's id as a string, '' for none
    defaultId(s) {
        const set = s || (typeof App !== 'undefined' && App.settings) || {};
        const v = String(set.default_pay_from_account_id || '').trim();
        return /^\d+$/.test(v) ? v : '';
    },
    // the default, when it is one of `accounts` and still active; ''
    // otherwise (one deactivated or deleted since opens as with none)
    startId(accounts, s) {
        const d = PayFromAccounts.defaultId(s);
        return d && (accounts || []).some(a => String(a.id) === d && a.is_active !== false) ? d : '';
    },
};

// ---- QuickBooks Desktop's transaction warnings (#481) --------------------
// Company settings (Settings → Transaction Warnings), off until a company
// turns them on. They arrive with the company settings the shell loads
// (App.settings); a setting the server never sent is off.
//   warn_date_past / _days, warn_date_future / _days: a transaction dated
//       more than N days before today (90) or after it (30) asks before it
//       saves. The books are still in last year in January. The closing
//       date keeps its own lock.
//   warn_edit_transaction: saving changes to a transaction already saved
//       asks first (a void and a delete already ask).
// Every transaction form asks TxnWarn.ok before it saves, beside the class
// and credit-limit questions, and so does the register's quick row.
const TxnWarn = {
    _on(key) {
        return typeof App !== 'undefined' && !!App.settings && App.settings[key] === 'true';
    },
    _days(key, fallback) {
        const n = parseInt(typeof App !== 'undefined' && App.settings ? App.settings[key] : '', 10);
        return n > 0 ? n : fallback;
    },
    // Calendar days from `today` to the ISO date `iso`: negative before it,
    // null for no date.
    daysFrom(iso, today = new Date()) {
        const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
        if (!m) return null;
        const day = Date.UTC(+m[1], +m[2] - 1, +m[3]);
        const now = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
        return Math.round((day - now) / 86400000);
    },
    // The question for a date far from today, or null.
    dateMessage(iso, today = new Date()) {
        const days = TxnWarn.daysFrom(iso, today);
        if (days === null) return null;
        const plural = (n) => `${n} day${n === 1 ? '' : 's'}`;
        if (days < 0 && TxnWarn._on('warn_date_past') && -days > TxnWarn._days('warn_date_past_days', 90)) {
            return `The date ${formatDate(iso)} is ${plural(-days)} in the past. Save it with this date?`;
        }
        if (days > 0 && TxnWarn._on('warn_date_future') && days > TxnWarn._days('warn_date_future_days', 30)) {
            return `The date ${formatDate(iso)} is ${plural(days)} in the future. Save it with this date?`;
        }
        return null;
    },
    EDIT_MESSAGE: 'You are changing a transaction that was already saved. Save your changes?',
    // Before a save: true to go ahead. `opts.date` when the form has no
    // date field named "date"; `opts.editing` for a transaction already saved.
    // A date carried from the last entry posted (#566: the register keeps
    // it) was asked about when it was first typed; `opts.carried`, or the
    // date box's data-carried, names it, and it is not asked about again
    // unless the date is changed. An edit asks about its date only when the
    // date was changed: the date it was saved with, the date box's own
    // value as the form drew it (or `opts.saved`), was asked about when it
    // was saved (2.29.1 gate, #813).
    async ok(form, opts = {}) {
        const box = form && form.date;
        const date = opts.date !== undefined ? opts.date : (box ? box.value : '');
        const carried = opts.carried !== undefined ? opts.carried
            : (box && box.dataset ? box.dataset.carried : undefined);
        const saved = opts.saved !== undefined ? opts.saved
            : (opts.editing && box && typeof box.defaultValue === 'string' ? box.defaultValue : undefined);
        const unchanged = date && (date === carried || (!!saved && date === saved));
        const message = unchanged ? null : TxnWarn.dateMessage(date);
        if (message && !(await askConfirm(message))) return false;
        if (opts.editing && TxnWarn._on('warn_edit_transaction') && !(await askConfirm(TxnWarn.EDIT_MESSAGE))) return false;
        return true;
    },
};

// One question for every line form before it saves a document with no lines,
// or whose lines add up to $0.00: the invoice's own ("This invoice adds up to
// $0.00. Save it anyway?"), with the kind's name in the company's words. Yes
// goes on to the save, and what the server will not take that way it refuses
// in a sentence the form shows; No leaves the form as it stands. A locked
// form never gets here: its submit is answered by App.lockForms.
const ZeroTotal = {
    // the kind as the company says it: a nonprofit's invoice is its
    // 'pledge' and its sales receipt its 'donation', the words its form's
    // title and its "updated" message already use
    noun(kind) {
        return String(typeof T === 'function' ? T(kind) : kind).toLowerCase();
    },
    // `asSaid`: the kind is already the document's word (a nonprofit's
    // invoice form names it by its pledge box), so it is not reworded
    question(kind, asSaid = false) {
        const noun = asSaid ? String(kind).toLowerCase() : ZeroTotal.noun(kind);
        return `This ${noun} adds up to $0.00. Save it anyway?`;
    },
    isZero(total) { return Math.round((Number(total) || 0) * 100) === 0; },
    // Before a save: null for No, else the flags to send with it: {} when
    // there is something to save, {allow_zero_total: true} when the person
    // said yes, which the invoice's and credit memo's server check takes as
    // its answer, so it is asked once.
    async ask(kind, total, asSaid = false) {
        if (!ZeroTotal.isZero(total)) return {};
        return (await askConfirm(ZeroTotal.question(kind, asSaid))) ? { allow_zero_total: true } : null;
    },
};
window.ZeroTotal = ZeroTotal;

// The app's own questions (#1706). The browser's confirm(), prompt() and
// alert() are headed with the page's address, which in the desktop window
// is "127.0.0.1:3001 says"; no script of the app calls them
// (tests/test_no_native_dialogs.py). Each of these returns a promise:
//   askConfirm(message, { danger })  true for OK, false for Cancel or Escape
//   askText(message, value)          the text typed ('' when left blank), or
//                                    null for Cancel or Escape
//   sayNotice(message)               resolves once it is read
//   askChoice({ title, message, yes, no })  two answers named for what they do
// askConfirm starts on OK, as the browser's did, so Enter says yes; with
// `danger` (a void, a delete) OK is red. They come one at a time: a second
// waits for the first.
const _questions = [];
function _askInTurn(settings) {
    return new Promise(resolve => {
        const show = () => _showQuestion(settings, (answer) => {
            _questions.shift();
            resolve(answer);
            if (_questions.length) _questions[0]();
        });
        _questions.push(show);
        if (_questions.length === 1) show();
    });
}

function askConfirm(message, { danger = false } = {}) {
    return _askInTurn({ message, yes: 'OK', no: 'Cancel', danger, start: 'yes' }).then(a => a.yes);
}

function askText(message, value = '') {
    return _askInTurn({ message, yes: 'OK', no: 'Cancel', text: value }).then(a => (a.yes ? a.text : null));
}

function sayNotice(message) {
    return _askInTurn({ message, yes: 'OK', start: 'yes' }).then(() => undefined);
}

// Focus starts on `no`, the safe answer.
function askChoice({ title, message, yes, no }) {
    return _askInTurn({ title, message, yes, no, start: 'no' }).then(a => a.yes);
}

// One question over whatever is open, the sign-in screens included. The
// page behind it takes no key and no click until it is answered; focus then
// goes back to the control it was asked from. A `text` makes it a question
// with a box to type in; no `no` leaves one button.
function _showQuestion({ title = 'SlowBooks Pro', message, yes, no, danger, start, text }, answered) {
    const overlay = document.createElement('div');
    overlay.className = 'choice-overlay';
    overlay.setAttribute('style', 'position:fixed;inset:0;z-index:100000;background:rgba(0,0,0,0.45);'
        + 'display:flex;align-items:center;justify-content:center;padding:16px;');
    const box = document.createElement('div');
    box.setAttribute('role', 'alertdialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'choice-title');
    box.setAttribute('aria-describedby', 'choice-text');
    box.setAttribute('style', 'background:var(--panel-bg,#fff);color:var(--text-primary,#111);'
        + 'border:1px solid var(--panel-border,#c0c8d0);border-radius:6px;padding:18px 20px;'
        + 'max-width:440px;width:100%;box-shadow:0 12px 40px rgba(0,0,0,0.35);font-size:13px;');
    const h = document.createElement('h3');
    h.id = 'choice-title';
    h.textContent = title;
    h.setAttribute('style', 'margin:0 0 8px;font-size:15px;');
    const p = document.createElement('p');
    p.id = 'choice-text';
    p.textContent = message;
    p.setAttribute('style', 'margin:0 0 12px;line-height:1.45;white-space:pre-line;overflow-wrap:anywhere;'
        // of the window as it is seen: under Text size a viewport unit grows with the page
        + 'max-height:calc(60vh / var(--ui-scale, 1));overflow-y:auto;');
    const buttons = document.createElement('div');
    buttons.setAttribute('style', 'display:flex;justify-content:flex-end;gap:6px;flex-wrap:wrap;');
    const button = (label, cls, answer) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = `btn ${cls}`;
        b.textContent = label;
        b.dataset.answer = answer;
        buttons.append(b);
        return b;
    };
    const noBtn = no ? button(no, 'btn-secondary', 'no') : null;
    const yesBtn = button(yes, danger ? 'btn-danger' : 'btn-primary', 'yes');
    let input = null;
    if (text !== undefined) {
        input = document.createElement('input');
        input.type = 'text';
        input.autocomplete = 'off';
        input.value = text == null ? '' : text;
        input.setAttribute('aria-labelledby', 'choice-text');
        input.setAttribute('style', 'width:100%;box-sizing:border-box;padding:6px 8px;margin:0 0 12px;');
    }
    box.append(h, p, ...(input ? [input] : []), buttons);
    overlay.appendChild(box);

    // an item of a row's More hands back to More: the menu closes
    const opener = RowMore.buttonOf(dialogOpener());
    const openedAt = Date.now();
    let keyed = _byKeyboard();
    // The key that asked the question does not answer it: until a key is
    // pressed afresh, what is left of the last one (its repeat, its press
    // or its release) does nothing here.
    let fresh = false;
    const finish = (said) => {
        document.removeEventListener('keydown', onKey, true);
        document.removeEventListener('keypress', onRest, true);
        document.removeEventListener('keyup', onRest, true);
        overlay.remove();
        if (opener && document.contains(opener)) focusFor(opener, keyed);
        answered({ yes: said, text: input ? input.value : null });
    };
    const stops = [input, noBtn, yesBtn].filter(Boolean);
    // capture: the keys are this question's, not the form's or the page's
    // underneath (Escape would close the form, Ctrl+S save it)
    const onKey = (e) => {
        const active = document.activeElement;
        // the closing-date password came up over it: that box has the keys
        if (active && !overlay.contains(active)
            && (overlay.compareDocumentPosition(active) & Node.DOCUMENT_POSITION_FOLLOWING)) return;
        e.stopPropagation();
        if (e.repeat && !fresh) { e.preventDefault(); return; }
        fresh = true;
        keyed = true;
        if (e.isComposing) return;  // an input method's own Enter or Escape
        if (e.key === 'Escape') { e.preventDefault(); finish(false); return; }
        if (e.key === 'Tab') {
            e.preventDefault();
            const step = e.shiftKey ? -1 : 1;
            const at = stops.indexOf(active);
            stops[at < 0 ? 0 : (at + step + stops.length) % stops.length].focus();
            return;
        }
        if (e.key === 'Enter' && input && active === input) { e.preventDefault(); finish(true); return; }
        // focus went elsewhere (a page behind that finished loading): bring
        // it back rather than let the key act there
        if (!box.contains(active)) { e.preventDefault(); first.focus(); return; }
        // the browser's own Back and Save Page, which the page keeps off
        if (SaveKeys.isSaveS(e) || (window.App && App.isBackKey && App.isBackKey(e))) e.preventDefault();
        if (active !== input && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) p.scrollTop += e.key === 'ArrowDown' ? 40 : -40;
    };
    const onRest = (e) => { if (!fresh) e.preventDefault(); };
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('keypress', onRest, true);
    document.addEventListener('keyup', onRest, true);
    // a press beside the box leaves the keyboard where it is
    overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) e.preventDefault(); });
    overlay.addEventListener('pointerdown', () => { keyed = false; });
    const answer = (said) => (e) => {
        // the second click of the double-click that asked is no answer
        if (e.detail > 1 && Date.now() - openedAt < 500) return;
        finish(said);
    };
    if (noBtn) noBtn.addEventListener('click', answer(false));
    yesBtn.addEventListener('click', answer(true));
    document.body.appendChild(overlay);
    const first = input || (start === 'no' && noBtn ? noBtn : yesBtn);
    first.focus();
    if (input) input.select();
}

// A duplicate check number (#481): the server's 409 (code
// duplicate_check_number) asks "keep the number / go back and edit". Keep
// sends the same request again with allow_duplicate_check_number; Go back
// leaves the form open on its check number (`field`). `send(query)` makes
// the request; resolves to its answer, or null when the person went back.
const CheckNumberWarn = {
    isDuplicate(err) {
        return !!err && err.status === 409 && !!err.detail && err.detail.code === 'duplicate_check_number';
    },
    async send(send, field = null) {
        try {
            return await send(undefined);
        } catch (err) {
            if (!CheckNumberWarn.isDuplicate(err)) throw err;
            const keep = await askChoice({
                title: 'This check number is already used',
                message: `${err.detail.message} Keep the number, or go back and edit it?`,
                yes: 'Keep the number',
                no: 'Go back and edit',
            });
            if (keep) return send({ allow_duplicate_check_number: true });
            if (field && document.contains(field)) {
                focusFor(field, true);
                try { field.select(); } catch (e) { /* not selectable */ }
            }
            return null;
        }
    },
};

// ---------------------------------------------------------------------------
// Nonprofit function dimension — program / management / fundraising (the
// Form 990 Part IX columns). Only rendered in nonprofit mode; a blank
// value means "default from the fund" (the server fills it at posting).
// ---------------------------------------------------------------------------
// A customer marked non-taxable (reseller permit, exempt organization) pays
// no sales tax on any line. The server enforces it; this makes the page say
// so instead of showing ticked Tax boxes that will not be charged. Called
// from each sales form's recalc(), so it holds after a customer change, an
// item pick or a new line. A box's own state is kept and restored when the
// form switches back to a taxable customer.
//
// The estimate, invoice and sales receipt forms also carry the document's
// own "Sales tax exempt" switch (#864), passed as `form`: on, every line's
// box is held off the same way and a new line starts untaxed; a
// non-taxable customer holds the switch on. A new document's switch starts
// as its job is (the job picker's data-taxable) and follows a change of job.
const TaxExempt = {
    enforce(customers, customerId, tbody, form) {
        const c = (customers || []).find(x => x.id == customerId);
        const custExempt = !!c && c.is_taxable === false;
        const docForm = form || (tbody && tbody.closest ? tbody.closest('form') : null);
        const sw = form ? form.querySelector('[name="tax_exempt"]') : null;
        if (sw) {
            if (custExempt) {
                if (!sw.disabled) sw.dataset.was = sw.checked ? '1' : '0';
                sw.checked = true;
                sw.disabled = true;
                sw.title = `${c.name} is non-taxable, so this is always sales tax exempt`;
            } else if (sw.disabled && sw.dataset.was !== undefined) {
                sw.disabled = false;
                sw.checked = sw.dataset.was === '1';
                delete sw.dataset.was;
                sw.title = TaxExempt.SWITCH_TITLE;
            }
        }
        const exempt = custExempt || (!!sw && sw.checked);
        // the rate is grayed while exempt: no sales tax is worked out from it
        const rate = docForm && docForm.querySelector ? docForm.querySelector('[name="tax_rate"]') : null;
        if (rate) {
            if (exempt) {
                rate.disabled = true;
                rate.title = custExempt
                    ? `${c.name} is non-taxable: no sales tax is charged`
                    : 'Marked sales tax exempt: no sales tax is charged';
            } else {
                rate.disabled = false;
                rate.title = '';
            }
        }
        // the paper behind the exemption: the customer's when the customer
        // is exempt; the job's when a taxable customer's document is exempt
        // by its switch (or, on a form with no switch, by the job it carries)
        const byJob = !custExempt && !!c && (sw ? sw.checked : !!(docForm && docForm.dataset && docForm.dataset.exemptJob));
        TaxExempt.certificate(docForm, custExempt || byJob ? c : null);
        if (!tbody) return exempt;
        tbody.querySelectorAll('.line-taxable').forEach(box => {
            if (exempt) {
                if (!box.disabled) box.dataset.was = box.checked ? '1' : '0';
                box.checked = false;
                box.disabled = true;
                box.title = custExempt
                    ? `${c.name} is non-taxable (reseller or exempt): no sales tax on any line`
                    : 'Marked sales tax exempt: no sales tax on any line';
            } else if (box.disabled) {
                box.disabled = false;
                box.checked = box.dataset.was !== '0';
                box.title = 'Sales tax applies to this line';
            }
        });
        return exempt;
    },

    SWITCH_TITLE: 'No sales tax on any line; the PDF says the sale is exempt',

    // A tax-exempt customer whose exemption certificate is missing, or
    // expired as of the document's date, is still not charged: the form says
    // so in the open, under the customer, and nothing is blocked. The
    // sentence is the server's (one function decides it, the same one the
    // API's tax_note and the customer's page read). `customer` is the
    // form's customer when the document is exempt (the customer is marked
    // tax exempt, or the document's own switch is on, as an exempt job
    // sets it: then the job's certificate is the one judged), else null.
    // The note is a
    // polite live region, there before it is filled, and it follows the
    // customer, the date and the job; a look that fails says nothing.
    certificate(form, customer) {
        if (!form || !form.querySelector || typeof API === 'undefined') return;
        const picker = form.querySelector('[name="customer_id"]');
        if (!picker) return;
        let note = form.querySelector('.tax-exempt-warning');
        if (!note) {
            if (!customer) return;
            const group = picker.closest('.form-group') || picker.parentNode;
            group.insertAdjacentHTML('beforeend',
                '<div class="tax-exempt-warning" role="status" style="color:var(--text-warning); font-size:11px; font-weight:600; margin-top:4px;"></div>');
            note = group.querySelector('.tax-exempt-warning');
            // the date and the job change what is true; the customer and
            // the lines already come through each form's recalc
            const again = () => TaxExempt.certificate(form, note._customer || null);
            for (const name of ['date', 'start_date', 'job_id']) {
                const box = form.querySelector(`[name="${name}"]`);
                if (box) box.addEventListener('change', again);
            }
        }
        note._customer = customer;
        const day = form.querySelector('[name="date"]') || form.querySelector('[name="start_date"]');
        const job = form.querySelector('select[name="job_id"]');
        // a saved recurring invoice is judged as the API judges it: as of
        // its next invoice's date, not the day it started, and by the job
        // it carries (its form shows neither as a box to read)
        const asOf = form.dataset.exemptAsOf || (day && day.value) || '';
        const jobId = (job ? job.value : form.dataset.exemptJob) || '';
        const sw = form.querySelector('[name="tax_exempt"]');
        const key = customer ? [customer.id, asOf, jobId, sw ? sw.checked : ''].join('|') : '';
        if (note.dataset.key === key) return;
        note.dataset.key = key;
        // another customer's sentence never stands under this one's name
        if (!customer || note.dataset.customer !== String(customer.id)) note.textContent = '';
        note.dataset.customer = customer ? String(customer.id) : '';
        if (!customer) return;
        const query = [];
        if (asOf) query.push(`as_of=${encodeURIComponent(asOf)}`);
        if (jobId) query.push(`job_id=${encodeURIComponent(jobId)}`);
        if (sw) query.push(`tax_exempt=${sw.checked ? 'true' : 'false'}`);
        API.get(`/customers/${customer.id}/exemption-warning${query.length ? '?' + query.join('&') : ''}`)
            .then(answer => { if (note.dataset.key === key) note.textContent = (answer && answer.warning) || ''; })
            .catch(() => { if (note.dataset.key === key) note.textContent = ''; });
    },

    // The header switch, named tax_exempt; `onchange` is the form's recalc.
    switchHtml(on, onchange) {
        return `<div class="form-group"><label>Sales tax</label>
            <label style="font-weight:normal;"><input type="checkbox" name="tax_exempt" title="${TaxExempt.SWITCH_TITLE}" ${on ? 'checked' : ''} onchange="${onchange}"> Sales tax exempt</label></div>`;
    },

    // Whether the job picked in `select` is exempt (its option's data-taxable).
    jobExempt(select) {
        const opt = select && select.options ? select.options[select.selectedIndex] : null;
        return !!opt && opt.value !== '' && opt.dataset && opt.dataset.taxable === '0';
    },

    // A change of job sets the switch to the job's, then `recalc` runs.
    watchJob(form, recalc) {
        const select = form ? form.querySelector('select[name="job_id"]') : null;
        if (!select) return;
        select.addEventListener('change', () => TaxExempt.followJob(form, recalc));
    },

    followJob(form, recalc) {
        const sw = form ? form.querySelector('[name="tax_exempt"]') : null;
        const select = form ? form.querySelector('select[name="job_id"]') : null;
        if (!sw || !select) return;
        if (sw.disabled) {
            // held on by a non-taxable customer: what it goes back to
            sw.dataset.was = TaxExempt.jobExempt(select) ? '1' : '0';
        } else {
            sw.checked = TaxExempt.jobExempt(select);
        }
        if (recalc) recalc();
    },

    // The switch's value for the save body.
    value(form) {
        const sw = form ? form.querySelector('[name="tax_exempt"]') : null;
        return sw ? !!sw.checked : undefined;
    },
};
window.TaxExempt = TaxExempt;

const Nonprofit = {
    FUNCTIONS: [['program', 'Program services'], ['management', 'Management & general'], ['fundraising', 'Fundraising']],
    enabled() { return Terms.isNonprofit(); },
    NONE: '__none__',
    optionsHtml(selected, blank = 'From fund') {
        return `<option value="">${blank}</option>` + Nonprofit.FUNCTIONS.map(([v, l]) =>
            `<option value="${v}" ${v === selected ? 'selected' : ''}>${l}</option>`).join('')
            + `<option value="${Nonprofit.NONE}" ${selected === null ? '' : ''}>Unassigned (allocate later)</option>`;
    },
    // The API distinction: no key = take the fund's default function;
    // an explicit null = leave the line unassigned for a period-end rule.
    _payload(v) {
        if (!v) return {};
        if (v === Nonprofit.NONE) return { function: null };
        return { function: v };
    },
    linePayload(row, cls) { return Nonprofit._payload(row.querySelector(`.${cls}`)?.value); },
    formPayload(form) { return Nonprofit._payload(form.function ? form.function.value : ''); },
    // Header-level picker for one-line documents (expense, CC charge)
    functionFormGroupHtml(selected) {
        if (!Nonprofit.enabled()) return '';
        return `<div class="form-group"><label>Function</label>
            <select name="function">${Nonprofit.optionsHtml(selected)}</select></div>`;
    },
    label(fn) { const f = Nonprofit.FUNCTIONS.find(([v]) => v === fn); return f ? f[1] : (fn || ''); },
    // Per-line cells + header for multi-line documents (journal, bill,
    // invoice): a class, and in nonprofit mode a function and the Split
    // button that expands the line by a saved allocation rule. Call
    // loadFunds() before rendering rows.
    //
    // The class cell is for every company (#243): a bill from the lumber
    // yard splits across two divisions on its lines, and posting has always
    // honoured a line's class over the header's. It is drawn once the
    // company has a class of its own (Uncategorized alone has nothing to
    // choose); a nonprofit's funds always draw it. An archived class a line
    // already carries stays a choice, so an edit does not strip it.
    // Neither cell names itself: nameFields names a field in a table from
    // its column and its line ("Class, line 2", "Function, line 2"), as
    // the Item and Account cells beside them are named. A fixed "Class for
    // this line" read the same on every line (macOS gate NEW-37).
    _funds: null,
    _rules: null,
    async loadFunds() {
        try {
            const [funds, rules] = await Promise.all([
                API.get('/classes?include_archived=true'),
                Nonprofit.enabled() ? API.get('/nonprofit/allocation-rules') : Promise.resolve([]),
            ]);
            Nonprofit._funds = funds;
            Nonprofit._rules = rules;
        } catch (e) { Nonprofit._funds = Nonprofit._funds || []; Nonprofit._rules = Nonprofit._rules || []; }
    },
    lineClassShown() {
        return ClassPick.shown()
            && (Nonprofit.enabled() || (Nonprofit._funds || []).some(f => !f.is_system_default && !f.is_archived));
    },
    // the line's Class cell is drawn: shown, or hidden holding the line's
    // class while Classes is turned off (#1648)
    _lineClassDrawn() { return Nonprofit.lineClassShown() || !ClassPick.shown(); },
    classHeadHtml() { return Nonprofit._lineClassDrawn() ? ClassPick.lineHead() : ''; },
    classCellHtml(cls, fundSelected, empty = 'Same as header') {
        if (!Nonprofit._lineClassDrawn()) return '';
        return ClassPick.lineCell({
            cls: `${cls}-fund`, attrs: ' data-no-search', list: Nonprofit._funds || [],
            lead: `<option value="">${empty}</option>`, archived: 'own', mark: true,
            // a line's own class, strictly: a string id chose none here
            selected: typeof fundSelected === 'number' ? fundSelected : null,
            kept: fundSelected,
        });
    },
    // The same cell where the form has no header class to fall back on
    // (Quick Entry, #1051): the empty choice is "No class".
    classCellNoHeaderHtml(cls, fundSelected) {
        return Nonprofit.classCellHtml(cls, fundSelected, 'No class');
    },
    headHtml() { return Nonprofit.classHeadHtml() + (Nonprofit.enabled() ? `<th scope="col">Function</th>` : ''); },
    // The Function picker and Split share the cell side by side, the picker
    // taking what room Split leaves: a picker as wide as the cell (the line
    // tables' rule for a field) pushed Split out over the next column's
    // control, where the mouse could not reach it. The picker's least width
    // is set in the stylesheet (.np-function), not left to the browser's
    // measure of its words, which a Mac's fonts made wider than the room
    // the column gave it, over Split (#1451).
    cellHtml(cls, selected, fundSelected) {
        const split = Nonprofit.enabled() && (Nonprofit._rules || []).length ? `<button type="button" class="btn btn-sm btn-secondary np-split" title="Split this line by an allocation rule" onclick="Nonprofit.splitRow(this)">Split</button>` : '';
        return Nonprofit.classCellHtml(cls, fundSelected) + (Nonprofit.enabled()
            ? `<td><span class="np-function"><select class="${cls}">${Nonprofit.optionsHtml(selected, '—')}</select>${split}</span></td>`
            : '');
    },
    fromRow(row, cls) { return row.querySelector(`.${cls}`)?.value || null; },
    fundFromRow(row, cls) { const v = row.querySelector(`.${cls}-fund`)?.value; return v ? parseInt(v) : null; },
    fromForm(form) { return form.function ? (form.function.value || null) : null; },

    // Split: an inline chooser under the row; on Apply the page's
    // splitApply(row, lines) clones the row into one line per share.
    // The chooser's row is not a line: it is marked as belonging to the
    // line above (data-line-part), so the lines under it keep their
    // numbers, it travels with its line and goes when the line is removed;
    // its picker is named for that line (data-line-name: nameFields keeps
    // the number right).
    splitRow(btn) {
        const row = btn.closest('tr');
        const next = row.nextElementSibling;
        if (next && next.classList.contains('np-split-row')) { next.remove(); btn.focus(); return; }
        const rules = (Nonprofit._rules || []).map(r => `<option value="${r.id}">${escapeHtml(r.name)}</option>`).join('');
        const place = typeof LineOrder === 'undefined' ? 1 : LineOrder.rows(row.parentNode).indexOf(row) + 1;
        row.insertAdjacentHTML('afterend', `<tr class="np-split-row" data-line-part><td colspan="12" style="background:var(--gray-50);font-size:11px;">
            Split this line by <select class="np-split-rule" data-line-name aria-label="Allocation rule, line ${place}">${rules}</select>
            <button type="button" class="btn btn-sm btn-primary" onclick="Nonprofit.splitApply(this)">Apply</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="Nonprofit.splitCancel(this)">Cancel</button>
            <span class="np-split-msg" style="margin-left:8px;color:var(--gray-500)"></span></td></tr>`);
    },
    // Cancel closes the chooser and hands the keyboard back to the line's
    // Split button, where it came from.
    splitCancel(btn) {
        const chooser = btn.closest('tr');
        const split = chooser.previousElementSibling && chooser.previousElementSibling.querySelector('.np-split');
        chooser.remove();
        if (split) split.focus();
    },
    async splitApply(btn) {
        const chooser = btn.closest('tr');
        const row = chooser.previousElementSibling;
        const page = row.dataset.jeline !== undefined ? JournalPage : (row.dataset.billline !== undefined ? BillsPage : null);
        if (!page || !page.splitApply) return;
        const amount = page.lineAmount(row);
        const msg = chooser.querySelector('.np-split-msg');
        if (!(amount > 0)) { msg.textContent = 'Enter an amount first'; return; }
        const ruleId = chooser.querySelector('.np-split-rule').value;
        const form = row.closest('form');
        const headerFund = form && form.class_id && form.class_id.value ? `&class_id=${form.class_id.value}` : '';
        const rowFund = row.querySelector('select[class$="-fund"]')?.value;
        try {
            const res = await API.get(`/nonprofit/allocation-rules/${ruleId}/split?amount=${amount}${rowFund ? `&class_id=${rowFund}` : headerFund}`);
            chooser.remove();
            page.splitApply(row, res);
        } catch (err) { msg.textContent = err.message; }
    },
};

// Normalize a form's class_id string to int-or-null for the API payload.
function classIdFromForm(form) {
    const v = form.class_id ? form.class_id.value : '';
    return v ? parseInt(v) : null;
}

// A payment's Class (#686): Receive Payments and Pay Bills, under the rule
// the register's entry row and the feed's rows follow (#671). Shown once
// the company has a class of its own; the default class chosen unless
// Settings asks for a class to be picked every time, and the documents'
// own class when every one applied has the same. A class the person picks
// stays picked.
const PaymentClass = {
    _classes: [],
    async load() {
        try { PaymentClass._classes = await API.get('/classes'); } catch (e) { PaymentClass._classes = []; }
        return PaymentClass._classes;
    },
    shown() { return (PaymentClass._classes || []).some(c => !c.is_system_default && !c.is_archived); },
    groupHtml(id) {
        if (!PaymentClass.shown()) return '';
        const blank = ClassWarn.enabled();
        return ClassPick.group({
            id, name: 'class_id', attrs: ` data-write data-no-search onchange="this.dataset.edited = '1'"`,
            list: PaymentClass._classes, archived: 'none', pickDefault: !blank,
            lead: blank ? ClassPick.chooseOption() : '',
        });
    },
    // `classIds`: the class of each document applied (null for none)
    follow(select, classIds) {
        // a hidden field (Classes turned off, #1648) is left as it is
        if (!select || select.tagName !== 'SELECT' || select.dataset.edited) return;
        const ids = [...new Set((classIds || []).map(v => (v ? String(v) : '')))];
        const has = v => [...select.options].some(o => o.value === v);
        let want = ids.length === 1 && ids[0] && has(ids[0]) ? ids[0] : null;
        if (want === null) {
            const def = (PaymentClass._classes || []).find(c => c.is_system_default);
            want = ClassWarn.enabled() || !def || !has(String(def.id)) ? '' : String(def.id);
        }
        if (has(want)) select.value = want;
    },
    // An edit opens on the class the payment was saved with, and keeps it:
    // the box follows the documents applied only on a new payment.
    keep(select, classId) {
        if (!select || select.tagName !== 'SELECT') return;
        const own = classId ? String(classId) : '';
        if (![...select.options].some(o => o.value === own)) return;
        select.value = own;
        select.dataset.edited = '1';
    },
};

// ---------------------------------------------------------------------------
// Job-costing dimension — shared "Customer: Job" dropdown for entry forms.
// Lists every active job; when the form has a customer select (pass its id),
// the list narrows to that customer's jobs — the moment the customer is
// chosen, and whenever the picker is reached — so the customer can be
// changed at any point and the jobs follow, and a chosen job of another
// customer is cleared. Returns '' when the company has no jobs yet — the
// field simply doesn't exist.
// ---------------------------------------------------------------------------
async function jobFormGroupHtml(selectedId, customerSelectId) {
    let jobs = [];
    try { jobs = await API.get('/jobs'); } catch (e) { return ''; }
    if (!jobs.length) return '';
    const opts = jobs.map(j =>
        `<option value="${j.id}" data-customer="${j.customer_id}" data-taxable="${j.is_taxable === false ? '0' : '1'}" ${selectedId === j.id ? 'selected' : ''}>${escapeHtml(j.full_name || j.name)}</option>`
    ).join('');
    const bind = customerSelectId ? `data-customer-select="${customerSelectId}"` : '';
    return `<div class="form-group"><label>${T('Job')}</label>
        <select name="job_id" ${bind}><option value="">${Terms.text('— No job —')}</option>${opts}</select></div>`;
}

const JobPicker = {
    // Hide jobs that belong to other customers than the one selected, and
    // clear a chosen one that does. No customer yet: every job; a customer
    // being quick-added ("+ New Customer") has none; a form whose blank
    // choice stands for a customer (the sales receipt's walk-in, or
    // "__new__" until there is one) says so with data-blank-customer on
    // its customer select.
    sync(select) {
        const custSel = document.getElementById(select.dataset.customerSelect);
        const cid = custSel ? (custSel.value || custSel.dataset.blankCustomer || '') : '';
        for (const opt of select.options) {
            if (!opt.value) continue;
            const mine = !cid || (cid !== '__new__' && opt.dataset.customer === cid);
            opt.hidden = !mine;
            opt.disabled = !mine;  // macOS's native menu shows a hidden option; disabled it cannot be picked
            if (!mine && opt.selected) select.value = '';
        }
    },
    // The job pickers a customer select narrows.
    boundTo(custSel) {
        if (!custSel || !custSel.id) return [];
        return Array.from(document.querySelectorAll(`select[data-customer-select="${CSS.escape(custSel.id)}"]`));
    },
    // A line's stored job id, kept only if it is the form's customer's: a
    // job of another customer stored on a line (books from before the rule
    // that a document carries its own customer's jobs) is dropped, so the
    // save clears it. A job the picker doesn't list (an inactive one) is
    // kept — it can't be told apart from the customer's own.
    ownJob(form, jobId) {
        if (!jobId || !form.job_id || !form.customer_id || !form.customer_id.value) return jobId;
        const opt = Array.from(form.job_id.options).find(o => o.value === String(jobId));
        if (!opt || !opt.dataset.customer) return jobId;
        return opt.dataset.customer === form.customer_id.value ? jobId : null;
    },
    // What to say when a copy (a converted estimate, a duplicated invoice)
    // left another customer's jobs off: the server names them.
    leftOffNote(names) {
        if (!names || !names.length) return '';
        const one = names.length === 1;
        return `${T(one ? 'Job' : 'Jobs')} ${names.join(', ')} ${one ? "isn't" : "aren't"} this ${T('customer')}'s and ${one ? 'was' : 'were'} left off`;
    },
};

// The select's own focus ran the filter, and the type-ahead box in front of
// it (combobox.js) never gives it that, so the list was never narrowed
// (2.22.0 gate, NEW-36). Now: the customer's choice narrows it as it is
// made, and reaching the picker — its box or the select itself — does too.
// (The node probes load this file with a bare document.)
if (typeof document !== 'undefined' && document.body && typeof document.addEventListener === 'function') {
    document.addEventListener('change', (e) => {
        if (e.target instanceof HTMLSelectElement) JobPicker.boundTo(e.target).forEach(s => JobPicker.sync(s));
    });
    document.addEventListener('focusin', (e) => {
        const el = e.target;
        if (!(el instanceof Element)) return;
        const wrap = el.closest('.cbx');
        const sel = el.matches('select[data-customer-select]') ? el
            : wrap ? wrap.querySelector('select[data-customer-select]') : null;
        if (sel) JobPicker.sync(sel);
    });
}

// ---------------------------------------------------------------------------
// Cost codes — the job-costing chart, chosen per LINE on cost forms.
// CostCodes.load() caches the active list for the open form; optionsHtml()
// renders the <option>s for a line select; a company with no cost codes
// gets no column at all.
// ---------------------------------------------------------------------------
const CostCodes = {
    _list: null,
    async load() {
        try { CostCodes._list = await API.get('/cost-codes'); } catch (e) { CostCodes._list = []; }
        return CostCodes._list;
    },
    any() { return !!(CostCodes._list && CostCodes._list.length); },
    optionsHtml(selectedId) {
        return '<option value="">--</option>' + (CostCodes._list || []).map(c =>
            `<option value="${c.id}" ${selectedId === c.id ? 'selected' : ''}>${'\u00a0\u00a0'.repeat(c.depth || 0)}${escapeHtml(c.label || (c.code + ' ' + c.name))}</option>`).join('');
    },
    // <td> for a line row, or '' when the company has no cost codes
    cellHtml(cls, selectedId) {
        return CostCodes.any() ? `<td><select class="${cls}">${CostCodes.optionsHtml(selectedId)}</select></td>` : '';
    },
    headHtml(label = 'Cost Code') { return CostCodes.any() ? `<th scope="col">${label}</th>` : ''; },
    // the label for a line's cost code on a read-only view ('' when none)
    labelOf(id) {
        const c = (CostCodes._list || []).find(x => x.id === id);
        return c ? (c.label || (c.code + ' ' + c.name)) : '';
    },
    // <td> for a read-only row, or '' when the company has no cost codes
    viewCellHtml(id) { return CostCodes.any() ? `<td>${escapeHtml(CostCodes.labelOf(id))}</td>` : ''; },
    fromRow(row, cls) {
        const v = row.querySelector(`.${cls}`)?.value;
        return v ? parseInt(v) : null;
    },
};

// ---------------------------------------------------------------------------
// Cost types — the per-LINE cost type that sits beside the cost code on a cost
// form (#550). Same shape as CostCodes; shown in construction mode under the
// cost code column's gate (CostCodes.any()), since a line only carries a cost
// type where it carries a cost code. Business and Nonprofit forms keep their
// nine columns (the bill form fits the agents' window exactly) and post the
// code's own type. Blank means "use the cost code's own type".
// ---------------------------------------------------------------------------
const CostTypes = {
    _list: null,
    async load() {
        try { CostTypes._list = await API.get('/cost-types'); } catch (e) { CostTypes._list = []; }
        return CostTypes._list;
    },
    // construction mode, and gated the same way the cost code column is
    any() { return Terms.isConstruction() && CostCodes.any(); },
    optionsHtml(selected) {
        return '<option value="">--</option>' + (CostTypes._list || []).map(t =>
            `<option value="${escapeHtml(t.code)}" ${selected === t.code ? 'selected' : ''}>${escapeHtml(t.name)}</option>`).join('');
    },
    // <td> for a line row, or '' when there is no cost code column
    cellHtml(cls, selected) {
        return CostTypes.any() ? `<td><select class="${cls}">${CostTypes.optionsHtml(selected)}</select></td>` : '';
    },
    headHtml(label = 'Cost Type') { return CostTypes.any() ? `<th scope="col">${label}</th>` : ''; },
    fromRow(row, cls) {
        const v = row.querySelector(`.${cls}`)?.value;
        return v || null;
    },
    // The account a construction line with a cost code or type and no account
    // posts to, as the server resolves it: the code's account, else the
    // default account of the line's type (its own, else the code's). Needs
    // CostCodes.load() and CostTypes.load(); null when nothing names one.
    accountFor(costCodeId, costType) {
        if (!Terms.isConstruction() || (!costCodeId && !costType)) return null;
        const code = costCodeId ? (CostCodes._list || []).find(c => c.id === costCodeId) : null;
        if (code && code.account_id) return code.account_id;
        const type = costType || (code ? code.cost_type : null);
        const t = type ? (CostTypes._list || []).find(x => x.code === type) : null;
        return (t && t.default_account_id) || null;
    },
};

// ---------------------------------------------------------------------------
// Revenue by cost code (#1055) — the cost code and cost type on a SALES line
// (invoice, sales receipt), so one item ("Project revenue") can be split per
// code and type while the income account stays the item's. Drawn in
// construction mode once the company has cost codes, and shown only while a
// job is chosen (the header's, or one the line already carries); with no
// job the line sends none. Outside construction the row keeps what a line
// already carries (data-cost-code-id / data-cost-type), so an edit never
// strips it.
// ---------------------------------------------------------------------------
const SalesCost = {
    async load() {
        if (typeof Terms === 'undefined' || !Terms.isConstruction()) return;
        await Promise.all([CostCodes.load(), CostTypes.load()]);
    },
    on() { return typeof Terms !== 'undefined' && Terms.isConstruction() && CostCodes.any(); },
    headHtml() {
        if (!SalesCost.on()) return '';
        return '<th scope="col" class="sales-cost-col" title="The cost code this revenue belongs to on the job reports">Cost Code</th>'
            + '<th scope="col" class="sales-cost-col" title="Blank uses the cost code\'s own type">Cost Type</th>';
    },
    cellHtml(line) {
        if (!SalesCost.on()) return '';
        return `<td class="sales-cost-col"><select class="line-cost-code">${CostCodes.optionsHtml(line.cost_code_id == null ? null : Number(line.cost_code_id))}</select></td>`
            + `<td class="sales-cost-col"><select class="line-cost-type">${CostTypes.optionsHtml(line.cost_type || null)}</select></td>`;
    },
    // the row's data attributes: what the line carries where no cell is drawn
    dataAttrs(line) {
        const dim = (v) => (v == null ? '' : escapeHtml(String(v)));
        return `data-cost-code-id="${dim(line.cost_code_id)}" data-cost-type="${dim(line.cost_type)}"`;
    },
    _jobChosen(form, row) {
        const header = form && form.job_id ? form.job_id.value : '';
        return !!(header || (row && row.dataset.jobId));
    },
    // show the columns while a job is chosen on the form or a line
    sync(form, tbody) {
        if (!form || !SalesCost.on()) return;
        const rows = tbody ? [...tbody.querySelectorAll('tr')] : [];
        const shown = SalesCost._jobChosen(form, null) || rows.some(r => r.dataset.jobId);
        form.querySelectorAll('.sales-cost-col').forEach(el => { el.hidden = !shown; });
    },
    // the line's cost code and type for the payload
    fromRow(row, form) {
        if (!SalesCost.on() || !row.querySelector('.line-cost-code')) {
            return {
                cost_code_id: row.dataset.costCodeId ? parseInt(row.dataset.costCodeId) : null,
                cost_type: row.dataset.costType || null,
            };
        }
        if (!SalesCost._jobChosen(form, row)) return { cost_code_id: null, cost_type: null };
        return { cost_code_id: CostCodes.fromRow(row, 'line-cost-code'), cost_type: CostTypes.fromRow(row, 'line-cost-type') };
    },
};

// ---------------------------------------------------------------------------
// Trade packages — the bid packages a general contractor awards (#551), chosen
// per LINE on a construction estimate. Same shape as CostCodes; shown in
// construction mode only. Blank groups a line under "Unassigned".
// ---------------------------------------------------------------------------
const TradePackages = {
    _list: null,
    async load() {
        try { TradePackages._list = await API.get('/trade-packages'); } catch (e) { TradePackages._list = []; }
        return TradePackages._list;
    },
    // construction mode only, and only once some package exists
    any() { return Terms.isConstruction() && !!(TradePackages._list && TradePackages._list.length); },
    name(id) {
        const p = (TradePackages._list || []).find(p => p.id === id);
        return p ? p.name : '';
    },
    optionsHtml(selectedId) {
        return '<option value="">Unassigned</option>' + (TradePackages._list || []).map(p =>
            `<option value="${p.id}" ${selectedId === p.id ? 'selected' : ''}>${escapeHtml(p.name)}</option>`).join('');
    },
    // <td> for a line row, or '' outside construction mode
    cellHtml(cls, selectedId) {
        return TradePackages.any() ? `<td><select class="${cls}">${TradePackages.optionsHtml(selectedId)}</select></td>` : '';
    },
    headHtml(label = 'Package') { return TradePackages.any() ? `<th scope="col">${label}</th>` : ''; },
    fromRow(row, cls) {
        const v = row.querySelector(`.${cls}`)?.value;
        return v ? parseInt(v) : null;
    },
};

// Normalize a form's job_id string to int-or-null for the API payload.
function jobIdFromForm(form) {
    const v = form.job_id ? form.job_id.value : '';
    return v ? parseInt(v) : null;
}

// Is one of the company's optional areas shown (#1320, App.FEATURES)? Yes
// when the shell is not loaded (a page probe), so nothing hides by mistake.
function featureOn(key) {
    return typeof App === 'undefined' || !App || typeof App.featureOn !== 'function' || App.featureOn(key);
}

// The No online payment box (#1295) of an invoice and of a recurring
// schedule. Online Payments turned off (#1648): no box shows, and the form
// still sends the document's own choice in a hidden box, so an edit never
// changes it.
function noOnlinePaymentGroupHtml(checked, title) {
    if (!featureOn('online_payments')) {
        return `<input type="checkbox" name="no_online_payment" aria-label="No online payment" hidden ${checked ? 'checked' : ''}>`;
    }
    return `<div class="form-group"><label>Online payment</label><label style="font-weight:normal;"><input type="checkbox" name="no_online_payment" title="${escapeHtml(title)}" ${checked ? 'checked' : ''}> No online payment (no pay link)</label></div>`;
}

// ---------------------------------------------------------------------------
// Multi-currency: currency + exchange-rate inputs for document forms.
// Selecting a foreign currency prefills the rate from /api/fx/rate
// (Bank of Canada feed); the operator can always override.
// ---------------------------------------------------------------------------
const CURRENCIES = ['USD', 'CAD', 'EUR', 'GBP', 'AUD', 'JPY', 'CHF', 'MXN', 'INR', 'CNY'];

function currencyFormGroupsHtml(selected, rate) {
    // Foreign currencies turned off (#1320): no fields, and the form still
    // sends what the document has, so an edit never changes its currency
    // or its rate (a new one is in the home currency, as the fields start).
    if (!featureOn('foreign_currency')) {
        return `<input type="hidden" name="currency" value="${escapeHtml(selected ? String(selected).toUpperCase() : '')}">
            <input type="hidden" name="exchange_rate" value="${escapeHtml(rate ? String(rate) : '')}">`;
    }
    const sel = (selected || 'USD').toUpperCase();
    const opts = CURRENCIES.map(c => `<option ${c === sel ? 'selected' : ''}>${c}</option>`).join('');
    return `<div class="form-group"><label>Currency</label>
            <select name="currency" onchange="prefillFxRate(this)">${opts}</select></div>
        <div class="form-group"><label>Exchange Rate</label>
            <input name="exchange_rate" type="number" step="0.00000001" value="${rate || 1}"></div>`;
}

// The fetched rate fills the field only while nobody has typed in it since
// the currency was chosen: a rate typed while the feed answers is the
// operator's, and the document books at it. An answer for a currency that
// has since been changed is dropped too.
async function prefillFxRate(select) {
    const form = select.closest('form');
    const rateInput = form?.querySelector('[name=exchange_rate]');
    if (!rateInput) return;
    if (!rateInput.dataset.fxWatched) {
        rateInput.dataset.fxWatched = '1';
        rateInput.addEventListener('input', () => { rateInput.dataset.fxTyped = '1'; });
    }
    const asked = String((Number(rateInput.dataset.fxAsked) || 0) + 1);
    rateInput.dataset.fxAsked = asked;
    delete rateInput.dataset.fxTyped;
    const currency = select.value;
    try {
        const data = await API.get(`/fx/rate?from_currency=${encodeURIComponent(currency)}`);
        const untouched = rateInput.dataset.fxAsked === asked && !rateInput.dataset.fxTyped;
        if (data.rate && untouched && select.value === currency) rateInput.value = data.rate;
    } catch (e) { /* operator enters the rate manually */ }
}

function currencyPayloadFromForm(form) {
    const currency = form.currency ? form.currency.value : null;
    const rate = form.exchange_rate ? parseFloat(form.exchange_rate.value) : null;
    return { currency: currency || null, exchange_rate: rate || null };
}

// ---------------------------------------------------------------------------
// Clipboard — one helper, because the failure is invisible to whoever built it
//
// `navigator.clipboard` requires a SECURE CONTEXT. The desktop app is served
// over plain HTTP and it works anyway, for exactly one reason: loopback is a
// secure origin by specification. `http://127.0.0.1` and `http://localhost`
// qualify; `http://192.168.x.x` does not.
//
// So every copy button in this application works on the machine running it and
// silently stops working for anyone reaching it over a LAN — `--serve-lan`,
// Server Edition, Docker published on a host address, a tablet on the Wi-Fi.
// A developer cannot reproduce that, and neither can a QA gate: both run on
// loopback. Found on the 2.11.1 gate by measuring `isSecureContext` rather
// than by anything failing (issue #137).
//
// Hence: name the real cause when we know it, and leave the text SELECTED so
// the fallback is one keystroke rather than an instruction to aim a mouse.
function _selectElementText(el) {
    if (!el) return false;
    // a text box selects its own value (a range over the element would
    // only take its first text)
    if (typeof el.select === 'function' && typeof el.setSelectionRange === 'function') {
        try { el.focus(); el.select(); return true; } catch (e) { return false; }
    }
    if (!window.getSelection || !document.createRange) return false;
    try {
        const range = document.createRange();
        range.selectNodeContents(el);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        return true;
    } catch (e) {
        return false;
    }
}

/**
 * One line of something shown once (an invitation, a copy's passphrase) for
 * a three-column grid: its label, the value as text a click selects whole,
 * and a Copy button of its own (NEW-167: a box that selected all of its text
 * on any click gave no way to copy the password alone).
 * @param {string} id       the value element's id, for the Copy fallback
 * @param {string} label    what the line is, e.g. 'One-time password'
 * @param {string} value    the text
 * @param {string} handler  the button's onclick
 * @returns {string} HTML
 */
function copyLineHtml(id, label, value, handler) {
    return `<span style="font-size:12px; color:var(--text-muted);">${escapeHtml(label)}</span>`
        + `<code id="${id}" style="font-family:var(--font-mono); font-size:12px; user-select:all; overflow-wrap:anywhere;">${escapeHtml(value || '')}</code>`
        + `<button type="button" class="btn btn-secondary btn-sm" aria-label="Copy the ${escapeHtml(label.toLowerCase())}" onclick="${handler}">Copy</button>`;
}

/**
 * Copy `text`, reporting honestly when it cannot.
 *
 * @param {string} text      what to copy
 * @param {string} label     what to call it in the message, e.g. 'Token'
 * @param {Element} [el]     the element showing it; selected on failure so
 *                           the operator can just press the copy shortcut
 * @returns {Promise<boolean>} whether it reached the clipboard
 */
async function copyToClipboard(text, label = 'Text', el = null) {
    if (!text) {
        toast(`No ${label.toLowerCase()} to copy.`, 'error');
        return false;
    }

    const manual = _selectElementText(el)
        ? 'It is selected — press Ctrl+C (⌘C on a Mac).'
        : `Select the ${label.toLowerCase()} and copy it manually.`;

    // The cause worth naming, because it is the one nobody can reproduce.
    if (!window.isSecureContext) {
        toast(
            `Copying needs a secure connection, and this page was opened over `
            + `plain HTTP on a network address. ${manual} `
            + `(Opening SlowBooks Pro on this machine copies normally.)`,
            'error',
        );
        return false;
    }

    if (!navigator.clipboard || !navigator.clipboard.writeText) {
        toast(`This browser will not let the page copy for you. ${manual}`, 'error');
        return false;
    }

    try {
        await navigator.clipboard.writeText(text);
        toast(`${label} copied to clipboard`);
        return true;
    } catch (e) {
        // Permission refused, or the window was not focused at the moment of
        // the write. Both are recoverable by hand.
        toast(`Couldn't copy. ${manual}`, 'error');
        return false;
    }
}

// ---------------------------------------------------------------------------
// Every form field gets a name a screen reader can say (#198).
//
// Forms put a <label> beside their field (<div class="form-group"><label>
// Customer *</label><select>) without tying the two, so a screen reader said
// "combo box" where it should have said "Customer"; a grid of inputs (a
// budget, a batch of payments) had no names at all. nameFields ties them
// wherever a page or dialog draws them, so no template has to remember:
//   - a form group's label is tied to its field (clicking it focuses the
//     field), and a trailing "*" reads as required rather than "star";
//   - a label written just before its field is tied to it;
//   - a field in a table is named from its column heading and its row.
// A field that already has a name (its own label, aria-label or
// aria-labelledby) is left as it is, with one exception: a field named
// "…, line N" here is marked (data-line-name) and named again from the row
// it is in now on every pass, so after a line is inserted, removed or moved
// no two lines read the same and none reads another's number.
// ---------------------------------------------------------------------------
const _FIELD_SEL = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]), select, textarea';
let _fieldSeq = 0;

// Whether a field is named already: its aria-label or aria-labelledby, or
// a <label>. The attributes are read first: el.labels walks the whole
// document in Chromium, so on a page of thousands of named fields (a ledger
// file's problem list, #663) reading it first made every draw quadratic.
// Only the order changed; a field named either way is still named.
function _ownName(el) {
    return el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || (el.labels && el.labels.length);
}

function _cellText(cell) {
    return cell && !cell.querySelector(_FIELD_SEL) ? cell.textContent.replace(/\s+/g, ' ').trim() : '';
}

// A column heading's words and whether it marks its fields required: a
// trailing "*" ("Account *") is the mark, not part of the name, so a field
// under it is named "Account, line 2" and says it is required the way a
// form group's field does (_requiredStar), not by a symbol in its name.
function headingName(text) {
    const words = String(text || '').replace(/\s+/g, ' ').trim();
    const m = words.match(/^(.*?)\s*\*$/);
    return m ? { name: m[1], required: true } : { name: words, required: false };
}

// A label's trailing "*" marks the field required: hidden from speech, and
// the field says it is required instead.
function _requiredStar(label, field) {
    for (let n = label.lastChild; n; n = n.previousSibling) {
        if (n.nodeType === Node.ELEMENT_NODE && n.getAttribute('aria-hidden') === 'true') return;
        if (n.nodeType !== Node.TEXT_NODE || !n.textContent.trim()) continue;
        const m = n.textContent.match(/^(.*?)\s*\*\s*$/s);
        if (!m) return;
        n.textContent = m[1] + ' ';
        const star = document.createElement('span');
        star.setAttribute('aria-hidden', 'true');
        star.textContent = '*';
        n.after(star);
        if (!field.required) field.setAttribute('aria-required', 'true');
        return;
    }
}

function _tieLabel(label, field) {
    if (!field.id) field.id = `fld-${++_fieldSeq}`;
    if (!label.htmlFor) {
        label.htmlFor = field.id;
    } else if (label.htmlFor !== field.id) {
        if (!label.id) label.id = `lbl-${++_fieldSeq}`;
        field.setAttribute('aria-labelledby', label.id);
    }
    _requiredStar(label, field);
}

// The words of the heading over a field. A heading that marks its column
// required has the mark hidden from speech once (a screen reader reading
// the heading itself does not say "star" either) and its field says it is
// required.
function _headingOver(h, field) {
    const head = headingName(_cellText(h));
    if (!head.required) return head.name;
    for (let n = h.lastChild; n; n = n.previousSibling) {
        if (n.nodeType === Node.ELEMENT_NODE && n.getAttribute('aria-hidden') === 'true') break;
        if (n.nodeType !== Node.TEXT_NODE || !n.textContent.trim()) continue;
        const m = n.textContent.match(/^(.*?)\s*\*\s*$/s);
        if (!m) break;
        n.textContent = m[1] + ' ';
        const mark = document.createElement('span');
        mark.setAttribute('aria-hidden', 'true');
        mark.textContent = '*';
        n.after(mark);
        break;
    }
    if (!field.required) field.setAttribute('aria-required', 'true');
    return head.name;
}

// A table field's name, and whether it is by place ("line N").
function _gridName(field, places) {
    const cell = field.closest('td');
    const row = cell && cell.parentElement;
    const table = row && row.closest('table');
    if (!table) return { name: '', byLine: false };
    // the column heading over this cell, colspans counted
    let col = 0;
    for (const c of row.cells) { if (c === cell) break; col += c.colSpan || 1; }
    let heading = '';
    const head = table.tHead && table.tHead.rows[table.tHead.rows.length - 1];
    if (head) {
        let at = 0;
        for (const h of head.cells) {
            if (col >= at && col < at + (h.colSpan || 1)) { heading = _headingOver(h, field); break; }
            at += h.colSpan || 1;
        }
    }
    // the row: the words of its first cell before this one that has any (an
    // amount isn't a row's name), or "line N" where they're all fields
    // (a grid of lines that says so, data-line-names, is named by place
    // whatever its cells hold: two lines can hold the same words)
    const body = row.parentElement && row.parentElement.tagName === 'TBODY' ? row.parentElement : null;
    let rowName = '';
    for (const c of body && body.hasAttribute('data-line-names') ? [] : row.cells) {
        if (c === cell) break;
        if (c.matches('.amount, .col-amount')) continue;
        rowName = _cellText(c);
        if (rowName) break;
    }
    let byLine = false;
    if (!rowName && body) {
        rowName = `line ${_linePlaces(body, places).get(row)}`;
        byLine = true;
    }
    return { name: [heading, rowName].filter(Boolean).join(', '), byLine };
}

// Where each row of a table body is among its lines, counted once a pass.
// A row that belongs to the line above it (data-line-part: the nonprofit
// Split chooser) is not a line: it has that line's number, and the lines
// under it keep theirs.
function _linePlaces(body, places) {
    let rows = places.get(body);
    if (!rows) {
        rows = new Map();
        let n = 0;
        for (const r of body.rows) {
            if (!r.hasAttribute('data-line-part') || !n) n += 1;
            rows.set(r, n);
        }
        places.set(body, rows);
    }
    return rows;
}

// A field named by its line takes the number of the line it is on now (a
// field once named by its line stays named by its line, whatever its row's
// cells say later); a type-ahead picker's box carries its select's name, so
// it follows. `places` is the pass's own count of each table body's rows:
// a row's index is looked up, not counted again for every field, so a
// table of thousands of lines is one walk a pass.
function _nameByPlace(field, places) {
    const cell = field.closest('td');
    const row = cell && cell.parentElement;
    const body = row && row.parentElement;
    if (!body || body.tagName !== 'TBODY') return;
    const rows = _linePlaces(body, places);
    const was = field.getAttribute('aria-label') || '';
    const name = was.replace(/\bline \d+$/, `line ${rows.get(row)}`);
    if (name !== was) field.setAttribute('aria-label', name);
    const box = field._cbx && field._cbx.box;
    if (box && box.getAttribute('aria-label') !== name) box.setAttribute('aria-label', name);
}

// A placeholder or title: a name, if nothing better is found.
function _hint(el) {
    return (el.getAttribute('title') || (el.tagName !== 'SELECT' && el.getAttribute('placeholder')) || '').trim();
}

// Chromium reads a placeholder or title as a field's name; WebKit, and so
// VoiceOver on the Mac, doesn't. Where that's all a field has ("Email", the
// search boxes), it becomes the name, a trailing "*" read as required.
function _nameFromHint(field) {
    const hint = _hint(field);
    if (!hint) return;
    const m = hint.match(/^(.*?)\s*\*\s*$/s);
    field.setAttribute('aria-label', m ? m[1] : hint);
    if (m && !field.required) field.setAttribute('aria-required', 'true');
}

function nameFields(root = document) {
    const places = new Map();
    for (const field of root.querySelectorAll(_FIELD_SEL)) {
        // out of the accessibility tree (a type-ahead picker's select,
        // whose box carries the name): nothing to name
        if (field.hasAttribute('data-line-name')) { _nameByPlace(field, places); continue; }
        if (_ownName(field) || field.closest('[aria-hidden="true"]')) continue;
        const group = field.closest('.form-group');
        const label = group && [...group.querySelectorAll('label')].find(l => !l.querySelector(_FIELD_SEL));
        const before = field.previousElementSibling;
        if (label) {
            // The label names the group's first field. Another field in the
            // group that has a placeholder of its own keeps it: a quick add's
            // "Email" and "Phone" under Customer aren't called "Customer" too.
            if (!(label.htmlFor && label.htmlFor !== field.id && _hint(field))) {
                _tieLabel(label, field);
                continue;
            }
        } else if (before && before.tagName === 'LABEL' && !before.htmlFor && !before.querySelector(_FIELD_SEL)) {
            _tieLabel(before, field);
            continue;
        } else if (field.closest('td')) {
            const { name, byLine } = _gridName(field, places);
            if (name) {
                field.setAttribute('aria-label', name);
                if (byLine) field.setAttribute('data-line-name', '');
                continue;
            }
        }
        _nameFromHint(field);
    }
}

// Whatever a page or a dialog draws, as it is drawn. Setting attributes
// doesn't wake the observer; wrapping a label's "*" does, once, and finds
// nothing left to do.
// A wide table's horizontal scrollbar sits at the table's foot, out of
// sight while its top is read (the WIP Schedule's sixteen columns; the
// owner at the Mac, 2.30.0 gate: "sticky is the way"). This puts a second
// bar under each `.table-container--sticky` in `root` that is wider than
// its box, stuck to the bottom of the scrolling dialog while the table is
// in view, driving the same scroll; the table's own bar is hidden so there
// is one. Opt-in by class: a box that scrolls both ways (the P&L by Class
// grid) keeps its own bars. A table that fits gets nothing, and a second
// call (a redraw, a resize) starts over.
function stickyScrollbars(root) {
    if (!root || !root.querySelectorAll) return 0;
    let made = 0;
    root.querySelectorAll('.table-container--sticky').forEach(box => {
        const old = box.nextElementSibling;
        if (old && old.classList && old.classList.contains('table-scroll-sticky')) old.remove();
        box.classList.remove('has-sticky-scroll');
        if (box.scrollWidth <= box.clientWidth + 1) return;
        const bar = document.createElement('div');
        bar.className = 'table-scroll-sticky';
        bar.setAttribute('aria-hidden', 'true');
        // a scrollable box is a Tab stop in Chromium; this one is the
        // mouse's, the keyboard scrolls the table itself
        bar.tabIndex = -1;
        const spacer = document.createElement('div');
        spacer.className = 'table-scroll-sticky-spacer';
        spacer.style.width = box.scrollWidth + 'px';
        bar.appendChild(spacer);
        box.classList.add('has-sticky-scroll');
        box.insertAdjacentElement('afterend', bar);
        let syncing = false;
        const follow = (from, to) => {
            if (syncing) return;
            syncing = true;
            to.scrollLeft = from.scrollLeft;
            syncing = false;
        };
        bar.addEventListener('scroll', () => follow(bar, box));
        box.addEventListener('scroll', () => follow(box, bar));
        bar.scrollLeft = box.scrollLeft;
        made += 1;
    });
    return made;
}

// (The node tests that load this file have no MutationObserver or body.)
if (typeof MutationObserver === 'function' && typeof document !== 'undefined' && document.body) {
    new MutationObserver(() => nameFields(document)).observe(document.body, { childList: true, subtree: true });
    nameFields(document);
}

// ---------------------------------------------------------------------------
// Edit from a report line (#689). Every drill-down line (a statement's, a
// total's, the P&L Detail's, the General Ledger's) carries `edit` from the
// server (app/services/edit_targets.py): {kind, id, replace}. Edit sits
// beside the line's link and opens that kind's own form. An invoice, a
// bill, a deposit, a hand-entered journal entry and a register entry edit
// in place; an expense, a card charge, a transfer, a credit memo, a vendor
// credit, a payment and a bill payment open their form filled in, and Save
// voids the original and posts the new one (POST /api/<kind>/{id}/replace),
// the two linked. The accountant's sign-in and a read-only one see the
// link only: Edit is data-write, which App.hideWriteControls hides.
// ---------------------------------------------------------------------------
const TxnEdit = {
    WORDS: {
        invoice: 'invoice', bill: 'bill', deposit: 'deposit', journal: 'journal entry',
        bank_entry: 'register entry', expense: 'expense', cc_charge: 'card charge',
        transfer: 'transfer', credit_memo: 'credit memo', vendor_credit: 'vendor credit',
        payment: 'payment', bill_payment: 'bill payment',
    },
    // the line's Edit, or nothing (Open only)
    button(e) {
        const t = e && e.edit;
        if (!t || !Object.hasOwn(TxnEdit.WORDS, String(t.kind))) return '';
        const id = Number(t.id);
        if (!Number.isInteger(id) || id <= 0) return '';
        const word = TxnEdit.WORDS[t.kind];
        const title = t.replace
            ? `Edit this ${word}: saving voids it and posts the new one in its place`
            : `Edit this ${word}`;
        return ` <button type="button" class="btn btn-sm btn-secondary txn-edit" data-write data-edit-kind="${escapeHtml(t.kind)}" aria-label="Edit ${escapeHtml(word)} ${id}" title="${escapeHtml(title)}" onclick="TxnEdit.open(this.dataset.editKind, ${id})" style="padding:0 6px; font-size:10px;">Edit</button>`;
    },
    async open(kind, id) {
        try {
            switch (kind) {
                case 'invoice': return await InvoicesPage.showForm(id);
                case 'bill': return await BillsPage.showForm(id);
                case 'deposit': return await DepositsPage.editDeposit(id);
                case 'journal': return await JournalPage.editEntry(id);
                case 'bank_entry': {
                    const entry = await API.get(`/banking/entries/${id}`);
                    return await BankingPage.showEntryForm(entry.account_id, entry);
                }
                case 'expense': return await ExpensesPage.replace(id);
                case 'cc_charge': return await CCChargesPage.replace(id);
                case 'transfer': return await BankingPage.replaceTransfer(id);
                case 'credit_memo': return await CreditMemosPage.replace(id);
                case 'vendor_credit': return await VendorCreditsPage.replace(id);
                case 'payment': return await PaymentsPage.replace(id);
                case 'bill_payment': return await BillsPage.replacePayment(id);
                default: toast('This line has no edit; open it instead', 'error');
            }
        } catch (err) { toast(err.message, 'error'); }
    },
};

// Void-and-replace on a kind's own form (#689): the form opened by Edit is
// marked with the record it replaces; its Save posts to /replace and says
// so; a view names the record on the other side of the link.
const Replace = {
    // the open form, filled in, now saves as a replacement for `id`
    mark(form, kind, id) {
        if (!form) return;
        const word = TxnEdit.WORDS[kind] || 'transaction';
        form.dataset.replaceOf = String(Number(id));
        form.dataset.replaceKind = kind;
        const submit = form.querySelector('button[type="submit"]');
        if (submit) submit.textContent = 'Void and Replace';
        SaveKeys.label(form);  // the button's tooltip follows its new words
        const note = `<p class="replace-note" role="note" style="margin:0 0 8px; font-size:11px; color:var(--gray-500);">Saving voids ${escapeHtml(word)} #${Number(id)} and posts this one in its place; the two are linked. A reconciled line or a closed period stops it, as a void does.</p>`;
        form.insertAdjacentHTML('afterbegin', note);
        const title = document.getElementById('modal-title');
        if (title) title.textContent = `Edit ${word.charAt(0).toUpperCase()}${word.slice(1)} #${Number(id)}`;
    },
    // Where each kind's replace posts, one literal per kind (the wiring
    // test reads these; the forms build the same path from the create's
    // path plus suffix()).
    REPLACE_PATHS: {
        expense: id => `/api/expenses/${id}/replace`,
        cc_charge: id => `/api/cc-charges/${id}/replace`,
        transfer: id => `/api/transfers/${id}/replace`,
        credit_memo: id => `/api/credit-memos/${id}/replace`,
        vendor_credit: id => `/api/vendor-credits/${id}/replace`,
        payment: id => `/api/payments/${id}/replace`,
        bill_payment: id => `/api/bill-payments/${id}/replace`,
    },
    // what follows the create's path where the form posts: '' for a new
    // record, '/12/replace' for the marked one
    suffix(form) {
        const id = form && form.dataset ? form.dataset.replaceOf : '';
        return id ? `/${Number(id)}/replace` : '';
    },
    replacing(form) { return !!(form && form.dataset && form.dataset.replaceOf); },
    // "Replaced by …" / "Replaces …" on a record's view; `href(id)` is the
    // kind's own address
    links(rec, kind, href) {
        if (!rec) return '';
        const word = TxnEdit.WORDS[kind] || 'transaction';
        const out = [];
        if (rec.replaced_by_id) out.push(`<div class="replaced-by" style="margin-top:4px;">Replaced by <a href="${escapeHtml(href(Number(rec.replaced_by_id)))}">${escapeHtml(word)} #${Number(rec.replaced_by_id)}</a></div>`);
        if (rec.replaces_id) out.push(`<div class="replaces" style="margin-top:4px;">Replaces <a href="${escapeHtml(href(Number(rec.replaces_id)))}">${escapeHtml(word)} #${Number(rec.replaces_id)}</a> (void)</div>`);
        return out.join('');
    },
    // set a select or input by name, if the form has it
    set(form, name, value) {
        const el = form && form.querySelector(`[name="${name}"]`);
        if (el && value !== undefined && value !== null) el.value = String(value);
    },
};

/**
 * Attachments on a new document before its first save (#796). Enter Bill,
 * Enter Expense and Enter Credit Card Charge show the Attachments strip a
 * saved document shows. A file attached here is held by the server
 * (POST /api/attachments/pending) and its id goes on the create call as
 * `pending_attachments`, so the document and its files save together.
 * Cancel, the dialog's ×, or Escape discards them; a form lost with its tab
 * leaves them to age out after a day. One form is open at a time, so the
 * list is module state: the form calls reset() before it opens, ids() into
 * its body, and saved() once the create has answered.
 */
const PendingFiles = {
    _files: [],

    reset() { PendingFiles._files = []; },
    ids() { return PendingFiles._files.map(f => f.id); },

    stripHtml() {
        return `
        <div class="pending-files" data-write style="margin-top:12px; border-top:1px solid var(--gray-300); padding-top:8px;">
            <div style="font-weight:700; font-size:12px; margin-bottom:4px;">Attachments</div>
            <div id="pending-files-list" style="margin-bottom:8px; font-size:11px;">${PendingFiles.listHtml(PendingFiles._files)}</div>
            <div style="display:flex; flex-wrap:wrap; gap:6px; align-items:center;">
                <input type="file" id="pending-attach-file" aria-label="File to attach" style="font-size:11px;">
                <button type="button" class="btn btn-sm btn-secondary" onclick="PendingFiles.add()">Attach</button>
                <span style="font-size:11px; color:var(--gray-600);">Attached when you save.</span>
            </div>
        </div>`;
    },

    // the files on the form, each with its size and a Remove
    listHtml(files) {
        if (!files || !files.length) return '<span style="color:var(--text-muted);">No attachments</span>';
        return files.map(f =>
            `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                <span>${escapeHtml(f.filename)}</span>
                ${f.file_size == null ? '' : `<span style="color:var(--gray-400);">(${formatFileSize(f.file_size)})</span>`}
                <button type="button" data-destructive aria-label="Remove ${escapeHtml(f.filename)}" class="btn btn-sm btn-danger" data-pending-id="${escapeHtml(f.id)}" onclick="PendingFiles.remove(this.dataset.pendingId)" style="padding:0 4px; font-size:10px;">X</button>
            </div>`
        ).join('');
    },

    render() {
        const el = $('#pending-files-list');
        if (el) el.innerHTML = PendingFiles.listHtml(PendingFiles._files);
    },

    async add() {
        const input = $('#pending-attach-file');
        if (!input?.files[0]) { toast('Select a file first', 'error'); return; }
        const fd = new FormData();
        fd.append('file', input.files[0]);
        try {
            let resp;
            try { resp = await API.fetch('/api/attachments/pending', { method: 'POST', body: fd }); }
            catch (err) { throw new Error("SlowBooks Pro isn't responding (network error) — if this keeps happening, close and relaunch SlowBooks Pro."); }
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
            PendingFiles._files.push(await resp.json());
            input.value = '';
            PendingFiles.render();
        } catch (err) { toast(err.message, 'error'); }
    },

    // taken off the form: gone from the list at once; the server's copy is
    // dropped, or ages out if that request fails
    async remove(id) {
        PendingFiles._files = PendingFiles._files.filter(f => f.id !== id);
        PendingFiles.render();
        try { await API.del(`/attachments/pending/${encodeURIComponent(id)}`); } catch (e) { /* ages out */ }
    },

    // the create answered: the files are the document's now
    saved() { PendingFiles._files = []; },

    // the form closed without saving. Runs as the dialog closes, so it
    // never throws or waits.
    discard() {
        const ids = PendingFiles.ids();
        PendingFiles._files = [];
        for (const id of ids) {
            try { API.del(`/attachments/pending/${encodeURIComponent(id)}`).catch(() => {}); } catch (e) { /* ages out */ }
        }
    },
};

/**
 * Activity on every document (#894): what happened to the record, who did it
 * and when, in sentences, newest first (GET /api/activity). The panel sits
 * under the Attachments panel, closed, its heading "Activity (N)"; the count
 * is asked for when it is drawn and the rows when it is opened. A read, so a
 * read-only sign-in sees it too. The sentences come from the server in the
 * company's own words.
 */
const ActivityPanel = {
    _seq: 0,

    // the panel's HTML for one record; the count loads once it is on the page
    html(type, id) {
        const n = Number(id);
        if (!type || !(n > 0)) return '';
        const key = `activity-panel-${++ActivityPanel._seq}`;
        const t = escapeHtml(type);
        if (typeof setTimeout === 'function') setTimeout(() => ActivityPanel.loadCount(key), 0);
        return `
            <details id="${key}" class="activity-panel" data-activity-type="${t}" data-activity-id="${n}"
                ontoggle="ActivityPanel.toggled(this)"
                style="margin-top:16px; border-top:1px solid var(--gray-200); padding-top:12px;">
                <summary data-activity-toggle style="font-size:13px; font-weight:600; cursor:pointer;">Activity<span class="activity-count"></span></summary>
                <div class="activity-list" aria-live="polite" style="margin-top:8px; font-size:11px;"></div>
            </details>`;
    },

    url(type, id, countOnly) {
        let offset = 0;
        try { offset = new Date().getTimezoneOffset(); } catch (e) { offset = 0; }
        return `/activity?type=${encodeURIComponent(type)}&id=${encodeURIComponent(id)}`
            + `&tz_offset=${offset}` + (countOnly ? '&count_only=true' : '');
    },

    setCount(panel, count) {
        const el = panel && panel.querySelector('.activity-count');
        if (el) el.textContent = ` (${Number(count) || 0})`;
    },

    async loadCount(key) {
        const panel = typeof document === 'undefined' ? null : document.getElementById(key);
        if (!panel) return;
        try {
            const found = await API.get(ActivityPanel.url(panel.dataset.activityType, panel.dataset.activityId, true));
            ActivityPanel.setCount(panel, found.count);
        } catch (e) { /* the heading stays "Activity" */ }
    },

    toggled(panel) {
        if (panel.open && !panel.dataset.loaded) ActivityPanel.load(panel);
    },

    async load(panel) {
        const list = panel.querySelector('.activity-list');
        if (!list) return;
        list.innerHTML = 'Loading...';
        try {
            const found = await API.get(ActivityPanel.url(panel.dataset.activityType, panel.dataset.activityId, false));
            panel.dataset.loaded = '1';
            ActivityPanel.setCount(panel, found.count);
            list.innerHTML = ActivityPanel.rowsHtml(found.events || []);
        } catch (e) {
            list.innerHTML = `<span style="color:var(--text-muted);">${escapeHtml(e.message || 'The activity could not be read.')}</span>`;
        }
    },

    rowsHtml(events) {
        if (!events.length) return '<span style="color:var(--text-muted);">Nothing recorded yet.</span>';
        return `<ul style="list-style:none; margin:0; padding:0;">${events.map(e => `
            <li style="padding:4px 0; border-bottom:1px solid var(--gray-100);">
                <div>${escapeHtml(e.text)}</div>
                <div style="color:var(--gray-500);">${escapeHtml(e.when_local)}</div>
                ${(e.details || []).length ? `<ul style="margin:2px 0 0 16px; padding:0;">${e.details.map(d => `<li>${escapeHtml(d)}</li>`).join('')}</ul>` : ''}
            </li>`).join('')}</ul>`;
    },
};

// the shared helper each document view calls under its Attachments panel
function activityPanelHtml(type, id) { return ActivityPanel.html(type, id); }

window.ActivityPanel = ActivityPanel;
window.activityPanelHtml = activityPanelHtml;


// A record's existing download remains the fallback. Only preview verified
// raster images and PDFs, never render an upload as an HTML document.
const AttachmentPreview = {
    active: null,
    link(a) {
        const name = escapeHtml(a.filename);
        if (a.missing) return `<span>${name}</span>`;
        const preview = ['application/pdf', 'image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(a.mime_type);
        return `<a href="/api/attachments/download/${Number(a.id)}" target="_blank" rel="noopener"${preview ? ` data-preview-file="${escapeHtml(a.mime_type)}"` : ''}>${name}</a>`;
    },
    async matches(blob) {
        const bytes = new Uint8Array(await blob.slice(0, 12).arrayBuffer());
        const head = String.fromCharCode(...bytes);
        switch (blob.type) {
            case 'application/pdf': return head.startsWith('%PDF-');
            case 'image/png': return head.startsWith('\x89PNG\r\n\x1a\n');
            case 'image/jpeg': return head.startsWith('\xff\xd8\xff');
            case 'image/gif': return /^GIF8[79]a/.test(head);
            case 'image/webp': return head.startsWith('RIFF') && head.slice(8) === 'WEBP';
            default: return false;
        }
    },
    close(restore = true) {
        const current = this.active;
        if (!current) return;
        this.active = null;
        current.controller.abort();
        current.panel.remove();
        current.host.classList.remove('has-file-preview');
        current.host.style.removeProperty('--preview-width');
        window.App?.syncBack?.();
        if (current.url) URL.revokeObjectURL(current.url);
        if (restore && current.link.isConnected) current.link.focus();
    },
    inDesktop() {
        return !!window.SlowbooksDesktop?.inShell();
    },
    // Whether this browser loads a blob: file in a frame here. A blob page
    // inherits the app's frame-ancestors 'none': Chromium and Firefox load
    // it all the same, WebKit refuses it and leaves the frame blank. The
    // PDF's own frame can't tell, since a PDF viewer's page is as closed to
    // the app as a refused one, so a line of text is tried first: it can be
    // read back only where it loaded.
    framesLoad(within) {
        return new Promise(resolve => {
            const url = URL.createObjectURL(new Blob(['ok'], { type: 'text/plain' }));
            const probe = document.createElement('iframe');
            probe.hidden = true;
            probe.tabIndex = -1;
            const settle = () => {
                clearTimeout(silent);
                let loaded = false;
                try { loaded = probe.contentDocument.body.textContent.trim() === 'ok'; } catch (e) { /* refused */ }
                URL.revokeObjectURL(url);
                probe.remove();
                resolve(loaded);
            };
            // a frame stopped without a word never says it loaded
            const silent = setTimeout(settle, 3000);
            probe.onload = settle;
            probe.src = url;
            within.append(probe);
        });
    },
    async open(link) {
        this.close(false);
        const host = link.closest('#modal') || document.body;
        const panel = document.createElement('aside');
        panel.className = 'file-preview';
        panel.setAttribute('aria-label', 'Attachment preview');
        panel.innerHTML = `<header>
            <strong></strong>
            <button type="button" class="btn btn-secondary">Close</button>
            <a class="btn btn-secondary" target="_blank" rel="noopener" hidden>New tab</a>
            <a class="btn btn-secondary" target="_blank" rel="noopener">Download</a>
            <label>Width <input type="range" min="30" max="70" value="45"></label>
        </header><div role="status">Loading preview…</div>`;
        const current = { host, panel, link, controller: new AbortController() };
        this.active = current;
        // a link whose words are an action ("View") names its file apart
        const name = link.dataset.previewName || link.textContent;
        panel.querySelector('strong').textContent = name;
        const [tab, download] = panel.querySelectorAll('a');
        download.href = link.href;
        const close = panel.querySelector('button');
        close.onclick = () => this.close();
        const width = panel.querySelector('input');
        width.oninput = () => {
            // A plain number: the stylesheet turns it into a share of the
            // window and divides by the text size (test_text_size).
            host.style.setProperty('--preview-width', width.value);
            window.App?.syncBack?.();
        };
        host.classList.add('has-file-preview');
        host.append(panel);
        window.App?.syncBack?.();
        close.focus({ preventScroll: true });
        const status = panel.querySelector('[role=status]');
        try {
            const response = await API.fetch(link.href, {
                signal: current.controller.signal,
                // without it the desktop window's web view takes the answer
                // as a download and the fetch fails (desktop_shim.js)
                headers: { 'X-Slowbooks-Desktop': '1' },
            });
            if (!response.ok) throw new Error();
            const blob = await response.blob();
            if (!await this.matches(blob)) throw new Error();
            if (this.active !== current) return;
            current.url = URL.createObjectURL(blob);
            tab.href = current.url;
            // the desktop window sends a new tab to the system browser, which
            // can't open a file this page holds
            tab.hidden = this.inDesktop();
            const pdf = blob.type === 'application/pdf';
            if (pdf && (this.inDesktop() || navigator.pdfViewerEnabled === false || !await this.framesLoad(panel))) {
                if (this.active === current) status.textContent = 'PDF preview unavailable in this browser. Download the file to view it.';
                return;
            }
            if (this.active !== current) return;
            const view = document.createElement(pdf ? 'iframe' : 'img');
            view.title = name;
            // No key pressed inside a PDF viewer reaches the app, Escape
            // included, so Tab passes it by; New tab gives it the keyboard.
            if (pdf) view.tabIndex = -1;
            else view.alt = name;
            view.onerror = () => { status.textContent = 'Preview unavailable. Try downloading the file.'; };
            view.src = current.url;
            status.replaceChildren(view);
        } catch {
            if (this.active === current) status.textContent = 'Preview unavailable. Try downloading the file.';
        }
    },
};

// Capture before the desktop download handler. Modified clicks keep the
// browser's normal link behavior, including opening a separate tab.
if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('click', e => {
        const link = e.target.closest?.('a[data-preview-file]');
        // a PDF in the desktop window opens in the app's own viewer window
        if (link?.dataset.previewFile === 'application/pdf' && AttachmentPreview.inDesktop()) return;
        // an attachment, or a bank's statement a bank feed has kept
        if (!link || link.origin !== location.origin
            || !/^\/api\/(attachments\/download\/\d+|ledgersync\/documents\/statements\/\d+\/file)$/.test(link.pathname)) return;
        if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.defaultPrevented) return;
        e.preventDefault();
        e.stopPropagation();
        AttachmentPreview.open(link);
    }, true);
    // A PDF viewer that takes the focus as it loads would leave Escape dead:
    // focus goes back to Close, unless the pointer put it there.
    window.addEventListener('blur', () => setTimeout(() => {
        const panel = AttachmentPreview.active?.panel;
        const frame = document.activeElement;
        if (panel && frame?.tagName === 'IFRAME' && panel.contains(frame) && !frame.matches(':hover')) {
            panel.querySelector('button').focus({ preventScroll: true });
        }
    }, 0));
    // The file on show was deleted from its record's list: nothing to show.
    window.addEventListener('slowbooks:books-changed', e => {
        const gone = /^\/attachments\/(\d+)$/.exec(e.detail?.path || '');
        const shown = AttachmentPreview.active?.link;
        if (gone && shown?.pathname.endsWith(`/download/${gone[1]}`)) AttachmentPreview.close(false);
    });
    window.addEventListener('hashchange', () => AttachmentPreview.close(false));
}


/**
 * A record's Attachments box for a view dialog (a customer payment's, a bill
 * payment's): the files kept on it, each to open or delete, and Attach
 * File. RecordAttachments.html(type, id) goes in the dialog; load() fills
 * it once the dialog is open. Its writes carry data-write: app.js's
 * read-only pass names page methods (InvoicesPage.deleteAttachment), not
 * RecordAttachments', and it hides the list's X when the list fills in.
 */
const RecordAttachments = {
    html(type, id) {
        return `<div class="record-attachments" data-type="${escapeHtml(type)}" data-id="${Number(id)}" style="margin-top:12px; border-top:1px solid var(--gray-300); padding-top:8px;">
            <div style="font-weight:700; font-size:12px; margin-bottom:4px;">Attachments</div>
            <div class="record-attachments-list" style="margin-bottom:8px; font-size:11px;">Loading...</div>
            <div style="display:flex; gap:6px; align-items:center;" data-write>
                <input type="file" id="${escapeHtml(type)}-attach-file" aria-label="File to attach" style="font-size:11px;">
                <button type="button" class="btn btn-sm btn-secondary" onclick="RecordAttachments.upload(this)">Attach</button>
            </div>
        </div>`;
    },

    load(root) {
        (root || document).querySelectorAll('.record-attachments').forEach(box => RecordAttachments._list(box));
    },

    async _list(box) {
        const el = box.querySelector('.record-attachments-list');
        try {
            const files = await API.get(`/attachments/${box.dataset.type}/${box.dataset.id}`);
            el.innerHTML = files.length === 0
                ? '<span style="color:var(--text-muted);">No attachments</span>'
                : files.map(a => `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                    ${AttachmentPreview.link(a)}
                    ${a.file_size == null ? '' : `<span style="color:var(--gray-400);">(${formatFileSize(a.file_size)})</span>`}
                    <button data-destructive data-write type="button" aria-label="Delete attachment" class="btn btn-sm btn-danger" data-attachment="${a.id}" onclick="RecordAttachments.remove(this)" style="padding:0 4px; font-size:10px;">X</button>
                </div>`).join('');
        } catch (e) { el.textContent = ''; }
    },

    async upload(button) {
        const box = button.closest('.record-attachments');
        const input = box.querySelector('input[type="file"]');
        if (!input || !input.files[0]) { toast('Select a file first', 'error'); return; }
        const fd = new FormData();
        fd.append('file', input.files[0]);
        try {
            let resp;
            try { resp = await API.fetch(`/api/attachments/${box.dataset.type}/${box.dataset.id}`, { method: 'POST', body: fd }); }
            catch (err) { throw new Error("SlowBooks Pro isn't responding (network error)."); }
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
            toast('Attachment uploaded');
            input.value = '';
            RecordAttachments._list(box);
        } catch (err) { toast(err.message, 'error'); }
    },

    async remove(button) {
        if (!(await askConfirm('Delete this attachment?', { danger: true }))) return;
        const box = button.closest('.record-attachments');
        try {
            await API.del(`/attachments/${button.dataset.attachment}`);
            toast('Attachment deleted');
            RecordAttachments._list(box);
        } catch (err) { toast(err.message, 'error'); }
    },
};
window.RecordAttachments = RecordAttachments;
