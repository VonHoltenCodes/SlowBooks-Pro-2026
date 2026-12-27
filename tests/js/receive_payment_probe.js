// Evaluate payments.js with a stub DOM and drive Receive Payment: typing the
// amount fills Apply oldest invoice first; money left over needs the
// "keep it as a credit" box; the open-invoice list keeps drafts and drops
// voids. Prints one JSON object per line for tests/test_receive_payment_form.py.
const fs = require('fs'), vm = require('vm');

const el = (props = {}) => ({ style: {}, textContent: '', hidden: false, value: '', checked: false, dataset: {}, ...props });
const amount = el();
const allocs = [
  el({ dataset: { invoice: '11', max: '312.30' } }), // oldest first, as rendered
  el({ dataset: { invoice: '12', max: '500.00' } }),
];
const creditAllocs = [
  el({ dataset: { invoice: '11', number: '1001', max: '312.30' } }),
  el({ dataset: { invoice: '12', number: '1002', max: '500.00' } }),
];
const host = el({ querySelectorAll: (sel) => (sel === '.alloc-amount' ? allocs : []) });
const byId = {
  '#payment-invoices': host,
  '#keep-credit-row': el({ hidden: true }),
  '#keep-credit-text': el(),
  '#keep-credit': el(),
  '#alloc-status': el(),
  '[name="amount"]': amount,
  '#credit-status': el(),
};
const toasts = [], posts = [];
const ctx = {
  console,
  window: {},
  $: (sel) => byId[sel] || null,
  $$: (sel) => (sel === '#payment-invoices .alloc-amount' ? allocs
    : sel === '.credit-alloc' ? creditAllocs : []),
  T: (s) => s,
  Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
  formatCurrency: (n) => '$' + Number(n || 0).toFixed(2),
  formatDate: (s) => s,
  escapeHtml: (s) => String(s),
  todayISO: () => '2026-09-26',
  toast: (msg, kind) => toasts.push([msg, kind || 'success']),
  AmountProblem: { show: () => false, say() {}, clear() {}, rows: () => false },
  openModal: () => {}, closeModal: () => {},
  App: { navigate: () => {} },
  // the date question (#481) has tests of its own
  TxnWarn: { ok: async () => true },
  API: {
    post: async (path, body) => {
      posts.push([path, JSON.parse(JSON.stringify(body))]);
      if (ctx.refuseOnce) {
        const msg = ctx.refuseOnce;
        ctx.refuseOnce = null;
        throw new Error(msg);
      }
      return {};
    },
    get: async () => [],
  },
  askConfirm: (q) => { ctx.asked = q; return true; },
  // utils.js helpers the form calls since #686 (the probe loads payments.js alone)
  ClassWarn: { ok: async () => true },
  classIdFromForm: () => null,
  PaymentClass: { follow() {} },
  // utils.js's invoiceDocName: a business names every invoice by its word
  invoiceDocName: () => 'Invoice',
  location: { hash: '#/payments' },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/payment_terms.js', 'utf8') + '\nthis.PaymentTerms = PaymentTerms;', ctx);
vm.runInContext(fs.readFileSync('app/static/js/payments.js', 'utf8') + '\nthis.PaymentsPage = PaymentsPage;', ctx);
const P = ctx.PaymentsPage;
P._invoices = [{ id: 11, invoice_number: '1001' }, { id: 12, invoice_number: '1002' }];
const state = () => ({
  apply: allocs.map((a) => a.value),
  keepShown: !byId['#keep-credit-row'].hidden,
  keepText: byId['#keep-credit-text'].textContent,
  status: byId['#alloc-status'].textContent,
});
const out = (name, extra = {}) => console.log(JSON.stringify({ name, ...state(), ...extra }));

amount.value = '400';
P._autoApply();
out('partial');

amount.value = '900';
P._autoApply();
out('over');

allocs[1].value = '100.00'; // the user changes an Apply amount
P._updateAllocStatus();
out('edited');

(async () => {
  const form = {
    customer_id: { value: '3' }, date: { value: '2026-09-26' }, amount: { value: '900' },
    method: { value: 'Check' }, check_number: { value: '5521' }, reference: { value: '' },
    deposit_to_account_id: { value: '' }, notes: { value: '' },
  };
  allocs[1].value = '500.00';
  P._updateAllocStatus();
  await P.save({ preventDefault() {}, target: form });
  out('save-unticked', { posts: posts.length, toast: toasts[toasts.length - 1] });
  byId['#keep-credit'].checked = true;
  await P.save({ preventDefault() {}, target: form });
  out('save-ticked', { posts: posts.length, body: posts[0] && posts[0][1] });

  const open = P._openInvoices([
    { id: 3, date: '2026-09-20', status: 'sent', balance_due: '10.00' },
    { id: 1, date: '2026-08-01', status: 'draft', balance_due: '5.00' },
    { id: 2, date: '2026-08-15', status: 'void', balance_due: '7.00' },
    { id: 4, date: '2026-07-01', status: 'paid', balance_due: '0.00' },
    { id: 5, date: '2026-08-01', status: 'partial', balance_due: '1.00' },
  ]);
  console.log(JSON.stringify({ name: 'open', ids: open.map((i) => i.id) }));

  // An Apply amount over its invoice's balance while the total matches:
  // the browser blocks the save, so the status must not read as done.
  amount.value = '500';
  allocs[0].value = '400.00';
  allocs[1].value = '100.00';
  P._updateAllocStatus();
  out('over-balance');
  allocs[0].value = '312.30';
  allocs[1].value = '187.70';
  P._updateAllocStatus();
  out('fully');

  // Apply Credit: the same over-balance check, a $600 credit
  creditAllocs[0].value = '400.00';
  creditAllocs[1].value = '100.00';
  P._creditStatus(60000);
  console.log(JSON.stringify({ name: 'credit-over-balance', status: byId['#credit-status'].textContent }));
  creditAllocs[0].value = '312.30';
  P._creditStatus(60000);
  console.log(JSON.stringify({ name: 'credit-ok', status: byId['#credit-status'].textContent }));

  // An early-payment discount (#664): suggested from the invoice's terms
  // while the payment date is on or before its discount date, taken off
  // what Apply fills, and sent with the account picked beside it.
  const discs = [el({ dataset: { invoice: '11' } }), el({ dataset: { invoice: '12' } })];
  byId['#payment-invoices .alloc-discount[data-invoice="11"]'] = discs[0];
  byId['#payment-invoices .alloc-discount[data-invoice="12"]'] = discs[1];
  byId['#discount-account-row'] = el({ hidden: true });
  byId['#discount-account'] = el({ value: '41' });
  byId['#payment-form [name="date"]'] = el({ value: '2026-09-26' });
  host.querySelectorAll = (sel) => (sel === '.alloc-amount' ? allocs : sel === '.alloc-discount' ? discs : []);
  ctx.$$ = (sel) => (sel === '#payment-invoices .alloc-amount' ? allocs
    : sel === '#payment-invoices .alloc-discount' ? discs : []);
  P._invoices = [
    { id: 11, invoice_number: '1001', balance_due: '312.50', discount_percent: '2.00', discount_date: '2026-09-30' },
    // its discount date has passed
    { id: 12, invoice_number: '1002', balance_due: '500.00', discount_percent: '2.00', discount_date: '2026-09-20' },
  ];
  allocs[0].dataset.max = '312.50';
  amount.value = '806.25';
  P._suggestDiscounts();
  out('discount', { discounts: discs.map((d) => d.value), accountShown: !byId['#discount-account-row'].hidden });
  posts.length = 0;
  await P.save({ preventDefault() {}, target: { ...form, amount: { value: '806.25' } } });
  out('discount-save', { body: posts[0] && posts[0][1] });

  // Omarchy B3: two invoices in their discount window and a payment that
  // covers only the first. The second gets no Apply, so no discount: a
  // discount comes with a payment on its invoice.
  P._invoices[1].discount_date = '2026-09-30';
  amount.value = '306.25';
  P._suggestDiscounts();
  out('discount-unreached', { discounts: discs.map((d) => d.value) });
  posts.length = 0;
  await P.save({ preventDefault() {}, target: { ...form, amount: { value: '306.25' } } });
  out('discount-unreached-save', { body: posts[0] && posts[0][1] });

  // A discount the terms don't offer: the server's sentence is asked as a
  // question, and a yes sends it again with the override.
  posts.length = 0;
  ctx.refuseOnce = "Invoice 1001's discount had to be taken by Sep 30, 2026; this payment is dated Oct 2, 2026. Send allow_discount_override to take it anyway.";
  P._requestKey = null;
  await P.save({ preventDefault() {}, target: { ...form, amount: { value: '306.25' } } });
  out('discount-override', {
    asked: ctx.asked,
    sent: posts.map((p) => !!p[1].allow_discount_override),
  });

  // #1639: a date change keeps what the person typed in Apply. Two open
  // invoices with no discount terms, $500 received: Apply fills oldest
  // first, the person moves it all to the second, then corrects the date.
  const dateBox = byId['#payment-form [name="date"]'];
  const dated = (name) => out(name, { discounts: discs.map((d) => d.value) });
  P._invoices = [
    { id: 11, invoice_number: '1001', balance_due: '312.50' },
    { id: 12, invoice_number: '1002', balance_due: '500.00' },
  ];
  amount.value = '500';
  dateBox.value = '2026-09-26';
  P._suggestDiscounts();  // the list as it is drawn
  dated('date-drawn');
  allocs[0].value = '';
  P._applyChanged(allocs[0]);
  allocs[1].value = '500.00';
  P._applyChanged(allocs[1]);
  dateBox.value = '2026-10-15';
  P._dateChanged();
  dated('date-kept');
  // the second invoice's terms offer 2% until Sep 30, and the date moves
  // into that window: the typed Apply stays, the discount nobody typed
  // follows the terms on the row that is paid, and the form says the row
  // is now over its balance
  P._invoices[1] = { ...P._invoices[1], discount_percent: '2.00', discount_date: '2026-09-30' };
  dateBox.value = '2026-09-28';
  P._dateChanged();
  dated('date-discount-typed');
  // a discount typed by hand stays through a date that drops the terms' own
  discs[1].value = '4.00';
  P._discountChanged(discs[1]);
  dateBox.value = '2026-10-15';
  P._dateChanged();
  dated('date-discount-kept');
  // with nothing typed (Apply oldest first fills the column again), a date
  // that moves a discount fills Apply again, as it always did
  dateBox.value = '2026-09-28';
  P._suggestDiscounts();
  dated('date-untyped-in-window');
  dateBox.value = '2026-10-15';
  P._dateChanged();
  dated('date-untyped-refilled');
})();
