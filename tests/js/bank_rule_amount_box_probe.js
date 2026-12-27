// Drive the Bank Rule form's Save (bank_rules.js, through the real api.js)
// against the server's own refusals of a rule's amount, and print, as JSON,
// what the person is shown: the sentence under the amount boxes, which box
// is marked invalid and has the keyboard, the toast, and whether the form
// closed. Read by tests/test_bank_rule_amount_box.py.
//
//   node tests/js/bank_rule_amount_box_probe.js '<cases json>'
//
// cases = [{"form": {"amount_min": "-25", "amount_max": ""},
//           "response": {"status": 422, "body": {...}}}, ...]
const fs = require('fs'), vm = require('vm');

const cases = JSON.parse(process.argv[2]);
const JS = (name) => fs.readFileSync(`app/static/js/${name}`, 'utf8');

function box(id, value) {
  const attrs = {};
  return {
    id, value,
    setAttribute(k, v) { attrs[k] = String(v); },
    removeAttribute(k) { delete attrs[k]; },
    getAttribute(k) { return k in attrs ? attrs[k] : null; },
    attrs,
  };
}

async function run(c) {
  const out = { toasts: [], posted: [], focused: null, closed: false };
  const els = {
    'bank-rule-amount-min': box('bank-rule-amount-min', c.form.amount_min),
    'bank-rule-amount-max': box('bank-rule-amount-max', c.form.amount_max),
    'bank-rule-amount-error': { textContent: '', hidden: true },
  };
  for (const el of Object.values(els)) el.focus = () => { out.focused = el.id; };
  const ctx = {
    console, URLSearchParams, setTimeout,
    window: { localStorage: { getItem: () => null } },
    document: { getElementById: (id) => els[id] || null },
    toast: (msg, kind) => { out.toasts.push([msg, kind || null]); },
    closeModal: () => { out.closed = true; },
    App: { navigate: () => {} },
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
  // the shared class pickers (#1648), as utils.js has them
  vm.runInContext(require('./class_pick_source.cjs')(), ctx);
  vm.runInContext(JS('api.js') + '\nthis.API = API;', ctx);
  vm.runInContext(JS('bank_rules.js') + '\nthis.BankRulesPage = BankRulesPage;', ctx);
  ctx.FormData = class {
    entries() {
      return Object.entries({
        name: 'Corner Cafe', pattern: 'CORNER CAFE', rule_type: 'contains', account_id: '',
        vendor_id: '', customer_id: '', memo: '', amount_min: els['bank-rule-amount-min'].value,
        amount_max: els['bank-rule-amount-max'].value, amount_direction: '', priority: '0',
        is_active: 'true',
      });
    }
  };
  const form = { querySelector: () => null };
  await ctx.BankRulesPage.save({ preventDefault() {}, target: form }, null);
  const err = els['bank-rule-amount-error'];
  out.error = { text: err.textContent, hidden: err.hidden };
  out.invalid = ['bank-rule-amount-min', 'bank-rule-amount-max']
    .filter(id => els[id].getAttribute('aria-invalid') === 'true');
  out.values = [els['bank-rule-amount-min'].value, els['bank-rule-amount-max'].value];
  // typing in a box again takes the sentence and the mark away
  ctx.BankRulesPage.clearAmountProblem();
  out.cleared = {
    text: err.textContent, hidden: err.hidden,
    invalid: ['bank-rule-amount-min', 'bank-rule-amount-max']
      .filter(id => els[id].getAttribute('aria-invalid') === 'true'),
  };
  out.lead = ctx.BankRulesPage.AMOUNT_ORDER_LEAD;
  return out;
}

(async () => {
  const results = [];
  for (const c of cases) results.push(await run(c));
  console.log(JSON.stringify(results));
})();
