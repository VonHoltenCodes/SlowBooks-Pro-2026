// Load contacts.js, customers.js and vendors.js the way the page does (classic
// scripts sharing one global, where `window` is that global and a top-level
// const is no property of it) and prove a contact saved, cancelled or made
// inactive goes back to the customer's or the vendor's page.
const fs = require('fs'), vm = require('vm');
const calls = [], writes = [];
const ctx = {
  console, setTimeout: (f) => f(),
  document: { addEventListener: () => {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] },
  toast: () => {}, openModal: () => {}, closeModal: () => {}, escapeHtml: (s) => s, T: (s) => s, Terms: { text: (s) => s }, $: () => null,
  App: {},
  API: {
    get: async () => [],
    post: async (url) => { writes.push('POST ' + url); return {}; },
    put: async (url) => { writes.push('PUT ' + url); return {}; },
    del: async (url) => { writes.push('DELETE ' + url); return {}; },
  },
};
vm.createContext(ctx);
vm.runInContext('this.window = this;', ctx);
for (const name of ['contacts.js', 'customers.js', 'vendors.js']) {
  vm.runInContext(fs.readFileSync('app/static/js/' + name, 'utf8'), ctx, { filename: name });
}
ctx.calls = calls;
vm.runInContext(`
  CustomersPage.showDetails = (id) => calls.push('customers ' + id);
  VendorsPage.showDetails = (id) => calls.push('vendors ' + id);
`, ctx);
const field = (value) => ({ value });
const form = () => ({
  first_name: field('Pat'), last_name: field(''), title: field(''), email: field(''),
  phone: field(''), mobile: field(''), notes: field(''),
  is_primary: { checked: false },
  receives_invoices: { checked: false }, receives_statements: { checked: false }, receives_reminders: { checked: false },
  receives_purchase_orders: { checked: false },
});
(async () => {
  const P = ctx.ContactsPanel;
  for (const [kind, id] of [['customers', 4], ['vendors', 7]]) {
    await P.save({ preventDefault() {}, target: form() }, kind, id, null);
    await P.setActive(kind, id, 2, false);
    P._back(kind, id);   // Cancel
  }
  console.log('writes:', writes.join(' | '));
  console.log('back to:', calls.join(' | '));
})().catch((e) => { console.error(e); process.exit(1); });
