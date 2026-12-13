// Drive the real save of several forms with an amount box (#1442) against
// the server's own refusals, through the real api.js and the shared
// AmountProblem of utils.js, on a small DOM of the forms' own amount boxes
// (their tags are read from the page scripts, so the probe sees the markup
// the app draws). Prints, as JSON, what the person is shown for each case:
// the sentence on the form and where it sits, which box is marked invalid
// and described by it and has the keyboard, the toasts, what was posted and
// whether the form closed; then what typing in the box leaves. Read by
// tests/test_amount_boxes_1442.py.
//
//   node tests/js/amount_problem_probe.js '<cases json>'
//
// cases = [{"form": "payment", "values": {"amount": "10.005"},
//           "response": {"status": 422, "body": {...}}}, ...]
// A case with "invalid": true fires the browser's own check (a required
// amount left blank) instead of a save.
const fs = require('fs'), vm = require('vm');

const cases = JSON.parse(process.argv[2]);
const JS = (name) => fs.readFileSync(`app/static/js/${name}`, 'utf8');

// ---- a DOM just big enough for a form ------------------------------------
const VOID = new Set(['input', 'br', 'img', 'hr', 'meta', 'link']);
class Text {
  constructor(text) { this.nodeType = 3; this.textContent = text; this.parentNode = null; }
}
class El {
  constructor(tag, attrs = {}) {
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this.attrs = { ...attrs };
    this.childNodes = [];
    this.parentNode = null;
    this.style = { cssText: '' };
    this.value = attrs.value !== undefined ? attrs.value : '';
    this.checked = 'checked' in attrs;
    const self = this;
    this.dataset = new Proxy({}, {
      get: (_, k) => self.attrs['data-' + String(k).replace(/[A-Z]/g, c => '-' + c.toLowerCase())],
      set: (_, k, v) => { self.attrs['data-' + String(k).replace(/[A-Z]/g, c => '-' + c.toLowerCase())] = String(v); return true; },
      deleteProperty: (_, k) => { delete self.attrs['data-' + String(k).replace(/[A-Z]/g, c => '-' + c.toLowerCase())]; return true; },
    });
    this.classList = {
      contains: (c) => (self.attrs.class || '').split(/\s+/).includes(c),
      add: (c) => { if (!self.classList.contains(c)) self.attrs.class = ((self.attrs.class || '') + ' ' + c).trim(); },
    };
  }
  get id() { return this.attrs.id || ''; }
  set id(v) { this.attrs.id = v; }
  get className() { return this.attrs.class || ''; }
  set className(v) { this.attrs.class = v; }
  get type() { return (this.attrs.type || (this.tagName === 'INPUT' ? 'text' : '')).toLowerCase(); }
  get name() { return this.attrs.name || ''; }
  get required() { return 'required' in this.attrs; }
  get readOnly() { return 'readonly' in this.attrs; }
  get disabled() { return 'disabled' in this.attrs; }
  get hidden() { return 'hidden' in this.attrs; }
  set hidden(v) { if (v) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  get children() { return this.childNodes.filter(n => n.nodeType === 1); }
  get textContent() { return this.childNodes.map(n => n.textContent).join(''); }
  set textContent(v) { this.childNodes = [new Text(String(v))]; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  hasAttribute(k) { return k in this.attrs; }
  appendChild(n) { if (n.parentNode) n.parentNode.removeChild(n); n.parentNode = this; this.childNodes.push(n); return n; }
  insertBefore(n, ref) {
    if (n.parentNode) n.parentNode.removeChild(n);
    const at = this.childNodes.indexOf(ref);
    n.parentNode = this;
    this.childNodes.splice(at < 0 ? this.childNodes.length : at, 0, n);
    return n;
  }
  removeChild(n) { this.childNodes = this.childNodes.filter(c => c !== n); n.parentNode = null; return n; }
  contains(n) { for (let x = n; x; x = x.parentNode) if (x === this) return true; return false; }
  matches(sel) {
    const m = /^([a-z]*)((?:[.#][\w-]+|\[[^\]]+\])*)$/i.exec(sel.trim());
    if (!m) throw new Error('selector ' + sel);
    if (m[1] && this.tagName !== m[1].toUpperCase()) return false;
    for (const part of m[2].match(/[.#][\w-]+|\[[^\]]+\]/g) || []) {
      if (part[0] === '.' && !this.classList.contains(part.slice(1))) return false;
      if (part[0] === '#' && this.id !== part.slice(1)) return false;
      if (part[0] === '[') {
        const a = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(part);
        if (!(a[1] in this.attrs)) return false;
        if (a[2] !== undefined && this.attrs[a[1]] !== a[2]) return false;
      }
    }
    return true;
  }
  closest(sel) { for (let x = this; x && x.nodeType === 1; x = x.parentNode) if (x.matches(sel)) return x; return null; }
  _all() { const out = []; for (const c of this.children) { out.push(c, ...c._all()); } return out; }
  // a compound selector, or one with descendants ("#expense-lines tr")
  _is(sel) {
    const parts = sel.trim().split(/\s+/);
    if (!this.matches(parts.pop())) return false;
    let x = this.parentNode;
    while (parts.length && x && x.nodeType === 1) { if (x.matches(parts[parts.length - 1])) parts.pop(); x = x.parentNode; }
    return !parts.length;
  }
  querySelectorAll(sel) { return this._all().filter(e => sel.split(',').some(s => e._is(s))); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  get form() { return this.parentNode ? this.parentNode.closest('form') : null; }
  get labels() { const g = this.closest('.form-group'); const l = g && g.querySelector('label'); return l ? [l] : []; }
  get elements() { return this._all().filter(e => /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(e.tagName)); }
  get willValidate() { return this.tagName === 'INPUT' && !this.readOnly && !this.disabled && this.type !== 'hidden'; }
  get validity() {
    const missing = this.required && this.value === '';
    return { valid: !missing && !this._badInput, valueMissing: missing, badInput: !!this._badInput };
  }
  focus() { El.focused = this; }
}
El.focused = null;

function parse(html) {
  const root = new El('div');
  let at = root;
  const re = /<(\/?)([a-z0-9]+)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*(\/?)>|([^<]+)/gi;
  let m;
  while ((m = re.exec(html))) {
    if (m[5] !== undefined) { if (m[5].trim()) at.appendChild(new Text(m[5])); continue; }
    if (m[1]) { at = at.parentNode || root; continue; }
    const attrs = {};
    for (const a of m[3].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] === undefined ? '' : a[2];
    const el = new El(m[2], attrs);
    at.appendChild(el);
    if (!VOID.has(m[2].toLowerCase()) && !m[4]) at = el;
  }
  return root.children[0];
}
// a form's named fields, as a browser gives them (form.amount)
function asForm(el) {
  return new Proxy(el, {
    get(t, k) {
      if (k in t || typeof k !== 'string') { const v = t[k]; return typeof v === 'function' ? v.bind(t) : v; }
      return t.querySelector(`[name="${k}"]`) || undefined;
    },
  });
}

// ---- the forms: their own amount box, from the page script -----------------
// The tag as the script writes it, with its template parts filled in.
function tag(file, marker) {
  const src = JS(file);
  const at = src.indexOf(marker);
  if (at < 0) throw new Error(`${marker} not in ${file}`);
  const start = src.lastIndexOf('<input', at);
  return src.slice(start, src.indexOf('>', at) + 1).replace(/\$\{[^}]*\}/g, '');
}
const group = (label, box) => `<div class="form-group"><label>${label}</label>${box}</div>`;
const actions = '<div class="form-actions"><button type="submit" class="btn btn-primary">Save</button></div>';
const FORMS = {
  payment: () => `<form id="payment-form" data-amount-form><div class="form-grid">
      ${group('Customer *', '<select name="customer_id"><option value="7" selected>7</option></select>')}
      ${group('Date *', '<input name="date" type="date" value="2026-09-20">')}
      ${group('Amount *', tag('payments.js', 'oninput="PaymentsPage._autoApply()"'))}
      ${group('Method', '<select name="method"><option value="">--</option></select>')}
      ${group('Check #', '<input name="check_number">')}
      ${group('Reference', '<input name="reference">')}
      ${group('Deposit To', '<select name="deposit_to_account_id"><option value="">--</option></select>')}
      ${group('Notes', '<textarea name="notes"></textarea>')}
    </div><div id="payment-invoices"></div><input type="checkbox" id="keep-credit" checked>${actions}</form>`,
  writeoff: () => `<form data-amount-form><div class="form-grid">
      ${group('Date *', '<input name="date" type="date" value="2026-09-30">')}
      ${group('Amount *', tag('invoices.js', '<input name="amount" class="money" type="number" step="any" required value="${balance'))}
      ${group('Memo', '<input name="memo">')}
    </div>${actions}</form>`,
  garnishment: () => `<form data-amount-form><div class="form-grid">
      ${group('Employee *', '<select name="employee_id"><option value="3" selected>3</option></select>')}
      ${group('Case number', '<input name="case_number">')}
      ${group('Order Type *', '<select name="garnishment_type"><option value="creditor" selected>c</option></select>')}
      ${group('Method', '<select name="calc_method"><option value="fixed" selected>f</option></select>')}
      ${group('Amount ($ or %) *', tag('deductions.js', '<input name="amount"'))}
      ${group('Priority', '<input name="priority" type="number" value="1">')}
    </div><input type="checkbox" name="supports_secondary_family"><input type="checkbox" name="in_arrears_12_weeks">${actions}</form>`,
  // Record Payment with one open invoice in its Apply table (#1442's rows)
  payment_rows: () => FORMS.payment().replace('<div id="payment-invoices"></div>',
    `<div id="payment-invoices"><table><thead><tr><th>Discount</th><th>Apply</th></tr></thead><tbody><tr>
      <td>${tag('payments.js', 'class="alloc-discount money"')}</td>
      <td>${tag('payments.js', 'class="alloc-amount money"')}</td></tr></tbody></table></div>`),
  expense: () => `<form id="expense-form" data-amount-form><div class="form-grid">
      ${group('Date *', '<input name="date" type="date" value="2026-09-02">')}
      ${group('Paid From *', '<select name="paid_from_account_id"><option value="11" selected>11</option></select>')}
      ${group('Amount Paid *', tag('expenses.js', 'oninput="ExpensesPage.amountChanged()"'))}
      ${group('Reference', '<input name="reference">')}
      ${group('Memo', '<textarea name="memo"></textarea>')}
    </div><table><tbody id="expense-lines"><tr><td><select class="line-account"><option value="12" selected>12</option></select></td>
      <td><input class="line-desc"></td><td class="col-amount">${tag('expenses.js', 'class="line-amt money"')}</td></tr></tbody></table>${actions}</form>`,
};

async function run(c) {
  const out = { toasts: [], posted: [], closed: false };
  const listeners = {};
  const doc = new El('div');
  const el = parse(FORMS[c.form]());
  // a select's value is its selected option's
  for (const sel of el.querySelectorAll('select')) {
    const opt = sel.querySelector('option[selected]') || sel.querySelector('option');
    sel.value = opt ? opt.getAttribute('value') : '';
  }
  doc.appendChild(el);
  const form = asForm(el);
  // the row boxes' names, as the page fills them in for invoice 1001
  for (const b of form.querySelectorAll('.alloc-discount')) b.setAttribute('aria-label', 'Discount on 1001');
  for (const b of form.querySelectorAll('.alloc-amount')) {
    b.setAttribute('aria-label', 'Apply to 1001');
    b.setAttribute('data-invoice', '1001');
    b.setAttribute('data-max', '300.00');
  }
  const ROW = { line: '.line-amt', alloc: '.alloc-amount', discount: '.alloc-discount' };
  for (const [k, v] of Object.entries(c.values || {})) {
    const box = ROW[k] ? form.querySelector(ROW[k]) : form.querySelector(`[name="${k}"]`);
    box.value = v;
  }
  El.focused = null;
  const pass = async (x) => true;
  const ctx = {
    console, URLSearchParams, setTimeout, Proxy,
    window: { localStorage: { getItem: () => null } },
    document: {
      createElement: (t) => new El(t),
      getElementById: (id) => { const x = doc.querySelector(`#${id}`); return x && x.tagName === 'FORM' ? form : x; },
      querySelector: (s) => doc.querySelector(s),
      querySelectorAll: (s) => doc.querySelectorAll(s),
      addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
    },
    Node: { ELEMENT_NODE: 1, TEXT_NODE: 3 },
    toast: (msg, kind) => { out.toasts.push([msg, kind || null]); },
    toastPosted: (msg) => { out.toasts.push([msg, 'posted']); },
    closeModal: () => { out.closed = true; },
    App: { navigate: () => {}, refresh: () => {}, requestKey: () => 'k' },
    T: (s) => s, Terms: { text: (s) => s, isNonprofit: () => false },
    formatCurrency: (n) => '$' + Number(n || 0).toFixed(2),
    $: (s) => { const x = doc.querySelector(s); return x && x.tagName === 'FORM' ? form : x; },
    $$: (s) => doc.querySelectorAll(s),
    TxnWarn: { ok: pass }, ClassWarn: { ok: pass }, Overdraft: { confirm: pass },
    ZeroTotal: { ask: () => true },
    PaymentTerms: { asksOverride: () => false, rememberDiscountAccount: () => {} },
    classIdFromForm: () => null, jobIdFromForm: () => null,
    CostCodes: { fromRow: () => null }, CostTypes: { fromRow: () => null },
    Nonprofit: { fundFromRow: () => null, linePayload: () => ({}) },
    VendorQuickAdd: { ensure: async () => 5 },
    CheckNumberWarn: { send: (fn) => fn(null) },
    PendingFiles: { ids: () => [], saved: () => {} },
    ScanHelper: { attachAfterSave: async () => {} },
    QuickMath: { boxName: () => 'the amount' },
    fetch: async (url, opts) => {
      out.posted.push([opts.method, url, JSON.parse(opts.body)]);
      const r = c.response;
      return {
        status: r.status, ok: r.status >= 200 && r.status < 300, statusText: '',
        headers: { get: () => null }, json: async () => r.body,
      };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(JS('api.js') + '\nthis.API = API;', ctx);
  // the shared helper alone, as utils.js has it
  const utils = JS('utils.js');
  const from = utils.indexOf('const AmountProblem = {');
  const last = "document.addEventListener('submit', (e) => { AmountProblem.clear(e.target); }, true);";
  const to = utils.indexOf(last, from) + last.length;
  vm.runInContext(utils.slice(from, to) + '\nthis.AmountProblem = AmountProblem;', ctx);
  const PAGES = { payment: ['payments.js', 'PaymentsPage'], payment_rows: ['payments.js', 'PaymentsPage'], writeoff: ['invoices.js', 'InvoicesPage'],
    garnishment: ['deductions.js', 'DeductionsPage'], expense: ['expenses.js', 'ExpensesPage'] };
  const [file, page] = PAGES[c.form];
  vm.runInContext(JS(file) + `\nthis.${page} = ${page};`, ctx);
  const P = ctx[page];
  if (c.form === 'expense') P.recalc = () => 0;
  const ev = { preventDefault() {}, target: form };
  if (c.invalid) {
    // the browser's own check: the first field it would stop on
    const box = form.querySelector(`[name="${c.invalid}"]`);
    let prevented = false;
    ctx.AmountProblem.invalid({ target: box, preventDefault() { prevented = true; } });
    out.prevented = prevented;
  } else if (c.form === 'payment' || c.form === 'payment_rows') await P.save(ev);
  else if (c.form === 'writeoff') await P.saveWriteOff(ev, 21);
  else if (c.form === 'garnishment') await P.saveGarnishment(ev);
  else if (c.form === 'expense') await P.save(ev);

  const lines = form.querySelectorAll('.amount-problem');
  const line = lines[0] || null;
  const describedBy = (el) => (el.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
  const boxes = form.querySelectorAll('input').filter(i => i.type === 'number');
  const invalid = boxes.filter(b => b.getAttribute('aria-invalid') === 'true');
  const name = (el) => el ? (el.name || el.className) : null;
  out.lines = lines.length;
  out.said = line ? {
    text: line.textContent,
    role: line.getAttribute('role'),
    // where it sits: the box's own form group, or the form's line above Save
    under: line.parentNode.matches('.form-group') ? name(line.parentNode.querySelector('input')) : 'form',
    before_actions: (() => {
      const sibs = line.parentNode.children;
      const next = sibs[sibs.indexOf(line) + 1];
      return !!next && next.matches('.form-actions');
    })(),
    style: line.style.cssText,
  } : null;
  out.invalid = invalid.map(name);
  out.described = invalid.map(b => describedBy(b).includes(line && line.id));
  out.focused = name(El.focused);
  out.values = boxes.map(b => b.value);
  // typing in another box leaves it; typing in the box takes the sentence
  // and the mark away (the page's own input listener)
  const typed = (target) => (listeners.input || []).forEach(fn => fn({ target }));
  const other = form.elements.find(f => f.tagName === 'INPUT' && f !== invalid[0]);
  if (invalid[0] && other) {
    typed(other);
    out.kept = form.querySelectorAll('.amount-problem').length;
  }
  if (invalid[0]) typed(invalid[0]);
  out.cleared = {
    lines: form.querySelectorAll('.amount-problem').length,
    invalid: boxes.filter(b => b.getAttribute('aria-invalid') === 'true').map(name),
    described: boxes.filter(b => describedBy(b).some(id => id.startsWith('amount-problem-'))).map(name),
  };
  return out;
}

(async () => {
  const results = [];
  for (const c of cases) results.push(await run(c));
  console.log(JSON.stringify(results));
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
