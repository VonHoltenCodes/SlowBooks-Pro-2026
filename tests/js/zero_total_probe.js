// Evaluate invoices.js with stubs and run SalesLines.sendAllowingZero and
// InvoicesPage.duplicate the way the pages do when the server says a
// document adds up to $0.00. Prints one JSON object for the pytest side.
const fs = require('fs'), vm = require('vm');

const asked = [];
let answer = true;
const toasts = [];
const bodies = [];
let refuseFirst = true;
// Duplicate past the payer's credit limit (2.31.1 gate, W-79)
let refuseOverLimit = false;

function zeroTotal(question) {
  const err = new Error('This invoice adds up to $0.00. Enter a rate on at least one line before saving it.');
  err.status = 409;
  err.detail = { code: 'zero_total', message: err.message, question };
  return err;
}

// the server's other question (#256): past the customer's credit limit
function creditLimit(ask = 'Save it anyway?') {
  const err = new Error("Salt & Pine's credit limit is $500.00. With this invoice they would owe $550.00.");
  err.status = 409;
  err.detail = { code: 'credit_limit', message: err.message, question: err.message + ' ' + ask };
  return err;
}

const ctx = {
  console,
  window: {},
  location: { hash: '#/invoices' },
  App: { settings: { home_currency: 'USD' }, navigate: () => {} },
  T: (s) => s,
  // a business: the duplicate's toast names the document by its word
  Terms: { isNonprofit: () => false, text: (s) => s },
  formatCurrency: (n) => '$' + (Number(n) || 0).toFixed(2),
  askConfirm: (msg) => { asked.push(msg); return answer; },
  toast: (msg) => { toasts.push(msg); },
  closeModal: () => {},
  API: {
    post: async (path, body) => {
      bodies.push(body === undefined ? null : body);
      if (refuseOverLimit && !(body && body.allow_over_credit_limit)) {
        throw creditLimit('Duplicate it anyway?');
      }
      if (refuseFirst && !(body && body.allow_zero_total)) {
        throw zeroTotal('This invoice adds up to $0.00. Duplicate it anyway?');
      }
      return { id: 2, invoice_number: '1002' };
    },
  },
};
vm.createContext(ctx);
vm.runInContext(
  fs.readFileSync('app/static/js/invoices.js', 'utf8')
    + '\nthis.SalesLines = SalesLines; this.InvoicesPage = InvoicesPage;',
  ctx,
);
const S = ctx.SalesLines, P = ctx.InvoicesPage;

(async () => {
  const out = {};

  // yes
  let sent = [];
  answer = true;
  let result = await S.sendAllowingZero(async (allow) => {
    sent.push(allow);
    if (!allow.allow_zero_total) throw zeroTotal('This invoice adds up to $0.00. Duplicate it anyway?');
    return 'INV-2';
  });
  out.yes = { asked: asked.splice(0), sent, result };

  // the credit limit: the same shape, the flag the server named
  sent = [];
  result = await S.sendAllowingZero(async (flags) => {
    sent.push(flags);
    if (!flags.allow_over_credit_limit) throw creditLimit();
    return 'INV-3';
  });
  out.creditLimit = { asked: asked.splice(0), sent, result };

  // both questions in one save: each asked once, both flags granted
  sent = [];
  result = await S.sendAllowingZero(async (flags) => {
    sent.push(flags);
    if (!flags.allow_zero_total) throw zeroTotal('This invoice adds up to $0.00. Save it anyway?');
    if (!flags.allow_over_credit_limit) throw creditLimit();
    return 'INV-4';
  });
  out.both = { asked: asked.splice(0), sent, result };

  // a flag already granted that the server still refuses: not asked again
  sent = [];
  try {
    await S.sendAllowingZero(async (flags) => { sent.push(flags); throw creditLimit(); }, { allow_over_credit_limit: true });
    out.stubborn = { asked: asked.splice(0), error: null };
  } catch (e) {
    out.stubborn = { asked: asked.splice(0), sent, error: e.detail.code };
  }

  // no
  sent = [];
  answer = false;
  result = await S.sendAllowingZero(async (allow) => {
    sent.push(allow);
    throw zeroTotal('This invoice adds up to $0.00. Save it anyway?');
  });
  asked.splice(0);
  out.no = { sent, result };

  // another refusal is passed on untouched
  answer = true;
  try {
    await S.sendAllowingZero(async () => {
      const err = new Error('Customer not found');
      err.status = 404;
      err.detail = 'Customer not found';
      throw err;
    });
    out.other = { asked: asked.splice(0), error: null };
  } catch (e) {
    out.other = { asked: asked.splice(0), error: e.message };
  }

  // the invoice view's Duplicate button
  answer = true;
  await P.duplicate(1);
  out.duplicate = { bodies: bodies.splice(0), toasts: toasts.splice(0) };

  // Duplicate past the credit limit: the server's question, then the
  // request again with the flag it named; no, and nothing is sent again
  refuseFirst = false;
  refuseOverLimit = true;
  asked.splice(0);
  await P.duplicate(1);
  out.duplicateOverLimit = { asked: asked.splice(0), bodies: bodies.splice(0), toasts: toasts.splice(0) };
  answer = false;
  await P.duplicate(1);
  out.duplicateOverLimitNo = { asked: asked.splice(0).length, bodies: bodies.splice(0), toasts: toasts.splice(0) };

  console.log(JSON.stringify(out));
})();
