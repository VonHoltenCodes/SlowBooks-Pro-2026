// The bill payment view's number, changed to one already used, and "Keep the
// number" pressed (bills.js saveNumber through utils.js CheckNumberWarn and
// the real api.js API.put). The server stub answers the first PUT with the
// duplicate-number 409 and any PUT that carries
// ?allow_duplicate_check_number=true with 200, the way the route does.
// Prints JSON: the URLs sent, the toasts shown, the choice dialog's count.
const fs = require('fs'), vm = require('vm');

const requests = [];
const toasts = [];
let asked = 0;
const field = { value: '1060', select() {} };

function respond(url) {
  if (url.includes('allow_duplicate_check_number=true')) {
    return { status: 200, body: { id: 5, check_number: '1060' } };
  }
  return {
    status: 409,
    body: { detail: { code: 'duplicate_check_number', message: 'Check 1060 is already used.' } },
  };
}

const ctx = {
  console,
  URLSearchParams,
  setTimeout,
  window: { localStorage: null, dispatchEvent() {} },
  CustomEvent: function CustomEvent() {},
  document: {
    getElementById: (id) => (id === 'bill-payment-number' ? field : null),
    contains: () => true,
  },
  escapeHtml: (s) => String(s ?? ''),
  toast: (m, k) => toasts.push([m, k || null]),
  askChoice: async () => { asked++; return true; },
  focusFor: () => {},
  fetch: async (url, opts) => {
    requests.push({ url, method: opts.method });
    const r = respond(url);
    return {
      status: r.status,
      ok: r.status >= 200 && r.status < 300,
      statusText: '',
      headers: { get: () => null },
      json: async () => r.body,
    };
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/api.js', 'utf8') + '\nthis.API = API;', ctx);

// CheckNumberWarn as utils.js has it (utils.js as a whole needs a page).
const utils = fs.readFileSync('app/static/js/utils.js', 'utf8');
const start = utils.indexOf('const CheckNumberWarn = {');
const end = utils.indexOf('\n};', start) + 3;
if (start < 0 || end < start) throw new Error('CheckNumberWarn not found in utils.js');
vm.runInContext(utils.slice(start, end) + '\nthis.CheckNumberWarn = CheckNumberWarn;', ctx);

vm.runInContext(fs.readFileSync('app/static/js/bills.js', 'utf8') + '\nthis.BillsPage = BillsPage;', ctx);
ctx.BillsPage.viewPayment = () => {};

(async () => {
  await ctx.BillsPage.saveNumber(5);
  console.log(JSON.stringify({ requests, toasts, asked }));
})();
