// Navigate app.js's router to each hash given and report what came up: the
// page's HTML and every call made on a page object. The pages are stubs
// that record calls; render() returns "<Name>".
//
//   node tests/js/app_routes_probe.js '["#/deposits/7", ...]' [--nonprofit]
//
// --nonprofit: the company is a nonprofit, so the nonprofit-only pages
// (releases, allocations, in-kind gifts) render rather than refuse.
//
// Prints {"<hash>": {"page": "<html>", "calls": [["DepositsPage.view", "7"], ...]}}.
const fs = require('fs'), vm = require('vm');

const hashes = JSON.parse(process.argv[2]);
const nonprofit = process.argv.includes('--nonprofit');
const construction = process.argv.includes('--construction');
const realEstate = process.argv.includes('--real-estate');
const src = fs.readFileSync('app/static/js/app.js', 'utf8');

let calls = [];
const stub = (name) => new Proxy({}, {
  get: (_t, prop) => {
    if (prop === 'then') return undefined; // not a promise
    return (...args) => {
      calls.push([`${name}.${String(prop)}`, ...args]);
      return prop === 'render' ? `<${name}>` : '';
    };
  },
});

const pageContent = { innerHTML: '' };
const ctx = {
  console, setTimeout, clearTimeout, Promise,
  window: {},
  document: { addEventListener() {}, querySelectorAll: () => [] },
  location: { hash: '#/' },
  // App.navigate keeps the address in step with the page it shows
  history: {
    pushState: (_s, _t, url) => { ctx.location.hash = url; },
    replaceState: (_s, _t, url) => { ctx.location.hash = url; },
  },
  $: (sel) => (sel === '#page-content' ? pageContent : null),
  $$: () => [],
  escapeHtml: (s) => String(s ?? ''),
  toast: (msg) => calls.push(['toast', String(msg)]),
  T: (s) => s,
  Terms: { text: (s) => s, isNonprofit: () => nonprofit, isConstruction: () => construction, isRealEstate: () => realEstate, mode: realEstate ? 'real_estate' : 'business' },
};
// every page object app.js names gets a recording stub
for (const name of new Set(src.match(/\b[A-Z][A-Za-z]*Page\b/g) || [])) ctx[name] = stub(name);
vm.createContext(ctx);
vm.runInContext(src + '\nthis.App = App;', ctx);
// A synthetic construction-only route (this phase ships none) to exercise the
// route.construction guard: it renders only for a construction company.
ctx.App.routes['/__ctest'] = {
  page: 'dashboard', label: 'Contractor Test', construction: true, render: () => '<CTest>',
};

(async () => {
  const out = {};
  for (const hash of hashes) {
    calls = [];
    pageContent.innerHTML = '';
    await ctx.App.navigate(hash);
    await new Promise((r) => setTimeout(r, 5)); // the document opens after the page
    out[hash] = { page: pageContent.innerHTML, calls };
  }
  console.log(JSON.stringify(out));
})();
