// The vendor form's 1099 Type select: rendered off unless the vendor is a
// 1099 vendor, and switched by the 1099 Vendor answer. Prints JSON:
// {"new": <select tag>, "not1099": <tag>, "is1099": <tag>, "toggle": [...],
//  "newMisc"/"not1099Misc"/"is1099Misc"/"misc1099": {tag, group, html},
//  "miscToggle": [...], "boxesBlank"/"boxesOne"/"boxesOwnWords":
//  [{value, selected, text}]}.
const fs = require('fs'), vm = require('vm');

let modalHtml = '';
let construction = false;
let ownWords = false;
const vendors = {
  7: { id: 7, name: 'Paper Co', is_1099_vendor: false, vendor_1099_type: null, country: 'US' },
  8: { id: 8, name: 'Jo Designer', is_1099_vendor: true, vendor_1099_type: 'NEC', country: 'US' },
  9: { id: 9, name: 'Ace', vendor_type: 'sub', coi_carrier: '"><script>x</script>', country: 'US' },
  10: { id: 10, name: 'River Royalties Co', is_1099_vendor: true, vendor_1099_type: 'MISC', vendor_1099_misc_box: '2', country: 'US' },
  11: { id: 11, name: 'Sample Rent Co', is_1099_vendor: true, vendor_1099_type: 'MISC', vendor_1099_misc_box: null, country: 'US' },
  12: { id: 12, name: 'Sample Hall Co', is_1099_vendor: true, vendor_1099_type: 'MISC', vendor_1099_misc_box: '1', country: 'US' },
};
const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ctx = {
  console,
  window: {},
  escapeHtml,
  // construction mode is flipped per-scenario below
  Terms: { isConstruction: () => construction, isNonprofit: () => false },
  // set per-scenario: a company type that has its own words for things
  T: (s) => (ownWords ? `[own word for ${s}]` : s),
  hint: (text) => `<span class="hint-pop" hidden>${text}</span>`,
  countryOptions: () => '<option>US</option>',
  openModal: (_title, html) => { modalHtml = html; },
  API: {
    get: async (path) => {
      if (path === '/accounts') return [];
      const m = /^\/vendors\/(\d+)$/.exec(path);
      if (m) return vendors[m[1]];
      throw new Error('unexpected ' + path);
    },
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/payment_terms.js', 'utf8') + '\nthis.PaymentTerms = PaymentTerms;', ctx);
vm.runInContext(fs.readFileSync('app/static/js/vendors.js', 'utf8') + '\nthis.VendorsPage = VendorsPage;', ctx);
const V = ctx.VendorsPage;

const typeTag = () => (/<select name="vendor_1099_type"[^>]*>/.exec(modalHtml) || [''])[0];
const answerTag = () => (/<select name="is_1099_vendor"[^>]*>/.exec(modalHtml) || [''])[0];
const miscBox = () => ({
  tag: (/<select name="vendor_1099_misc_box"[^>]*>/.exec(modalHtml) || [''])[0],
  group: ((/<div class="form-group" id="vendor-1099-misc-box-group" style="([^"]*)">/.exec(modalHtml) || ['', ''])[1]),
  html: modalHtml,
});

(async () => {
  const out = {};
  await V.showForm();
  out.new = typeTag();
  out.answer = answerTag();
  await V.showForm(7);
  out.not1099 = typeTag();
  await V.showForm(8);
  out.is1099 = typeTag();
  await V.showForm();
  out.newMisc = miscBox();
  await V.showForm(7);
  out.not1099Misc = miscBox();
  await V.showForm(8);
  out.is1099Misc = miscBox();
  await V.showForm(10);
  out.misc1099 = miscBox();

  // The box list for a stored blank and a stored "1", and in a company
  // type with its own words.
  const boxOptions = () => {
    const select = /<select name="vendor_1099_misc_box"[^>]*>([\s\S]*?)<\/select>/.exec(modalHtml)[1];
    return [...select.matchAll(/<option value="([^"]*)" (selected)?>([^<]*)<\/option>/g)]
      .map((m) => ({ value: m[1], selected: !!m[2], text: m[3] }));
  };
  await V.showForm(11);
  out.boxesBlank = boxOptions();
  await V.showForm(12);
  out.boxesOne = boxOptions();
  ownWords = true;
  await V.showForm(12);
  out.boxesOwnWords = boxOptions();
  ownWords = false;

  // The MISC box switch: shown and enabled only for a 1099 vendor of type
  // MISC (any case); hidden and disabled otherwise.
  const wrapper = { style: {} };
  const miscBoxEl = { disabled: true, closest: () => wrapper };
  const miscToggleFields = {
    is_1099_vendor: { value: 'true' },
    vendor_1099_type: { value: 'NEC' },
    vendor_1099_misc_box: miscBoxEl,
  };
  const miscToggleForm = { elements: { namedItem: (n) => miscToggleFields[n] || null } };
  const miscToggle = [];
  for (const [is1099, type] of [['true', 'NEC'], ['true', 'MISC'], ['true', 'misc'], ['false', 'MISC']]) {
    miscToggleFields.is_1099_vendor.value = is1099;
    miscToggleFields.vendor_1099_type.value = type;
    V.toggle1099MiscBox({ form: miscToggleForm });
    miscToggle.push({ is1099, type, disabled: miscBoxEl.disabled, display: wrapper.style.display });
  }
  out.miscToggle = miscToggle;

  // The switch: Yes turns the type on; No turns it off and empties it.
  const type = { disabled: true, value: '' };
  const form = { elements: { namedItem: (n) => (n === 'vendor_1099_type' ? type : null) } };
  const answer = { form, value: 'true' };
  const steps = [];
  V.toggle1099Type(answer);
  steps.push({ answer: 'Yes', disabled: type.disabled, value: type.value });
  type.value = 'MISC';
  answer.value = 'false';
  V.toggle1099Type(answer);
  steps.push({ answer: 'No', disabled: type.disabled, value: type.value });
  out.toggle = steps;

  // ----- construction mode: the Sub section and the 1099 flip -----
  construction = true;
  await V.showForm();        // a new vendor in construction mode
  out.subNew = modalHtml;
  await V.showForm(9);       // an existing sub with an unsafe COI carrier
  out.subEdit = modalHtml;

  // toggleSubFields('sub') turns 1099 on (NEC) and reveals the fields;
  // back to '' clears the four. A fake form stands in for the DOM.
  const fields = {
    is_1099_vendor: { value: 'false' },
    vendor_1099_type: { value: '', disabled: true },
    license_number: { value: 'EC-1' },
    coi_carrier: { value: 'Travelers' },
    coi_policy_number: { value: 'P-1' },
    coi_expires: { value: '2027-01-01' },
  };
  const subRows = [{ hidden: true }, { hidden: true }, { hidden: true }, { hidden: true }];
  const subForm = {
    elements: { namedItem: (n) => fields[n] || null },
    querySelectorAll: () => subRows,
  };
  fields.is_1099_vendor.form = subForm;
  V.toggleSubFields({ value: 'sub', form: subForm });
  const onState = {
    is_1099_vendor: fields.is_1099_vendor.value,
    vendor_1099_type: fields.vendor_1099_type.value,
    hidden: subRows.map((r) => r.hidden),
  };
  V.toggleSubFields({ value: '', form: subForm });
  const offState = {
    hidden: subRows.map((r) => r.hidden),
    cleared: [fields.license_number, fields.coi_carrier, fields.coi_policy_number, fields.coi_expires]
      .map((f) => f.value),
  };
  out.subToggle = { on: onState, off: offState };

  // A Sub already on 1099-MISC keeps MISC — toggleSubFields must not switch
  // it to NEC silently (#431, review item 5).
  const miscFields = {
    is_1099_vendor: { value: 'true' },
    vendor_1099_type: { value: 'MISC', disabled: false },
  };
  const miscForm = {
    elements: { namedItem: (n) => miscFields[n] || null },
    querySelectorAll: () => [{ hidden: true }, { hidden: true }, { hidden: true }, { hidden: true }],
  };
  V.toggleSubFields({ value: 'sub', form: miscForm });
  out.subToggleMisc = {
    is_1099_vendor: miscFields.is_1099_vendor.value,
    vendor_1099_type: miscFields.vendor_1099_type.value,
  };
  console.log(JSON.stringify(out));
})();
