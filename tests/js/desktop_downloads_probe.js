// Downloads in the desktop app. Part one drives desktop_shim.js (the shell's
// window.open and link clicks) against canned answers of each kind and
// records which native bridge call each one reached. Part two drives the
// IIF page's export, which fetches the file itself, in the desktop app and
// in a browser. Prints one JSON object.
const fs = require('fs'), vm = require('vm');

const ORIGIN = 'http://127.0.0.1:3001';
const answers = {
  '/api/attachments/download/1': { type: 'image/jpeg', disposition: 'inline; filename="receipt.jpg"', body: 'JPEGDATA' },
  '/api/attachments/download/2': { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', disposition: "inline; filename*=utf-8''mileage%20log.xlsx", body: 'PK..' },
  '/api/attachments/download/3': { type: 'application/pdf', disposition: 'inline; filename="W-9.pdf"', body: '%PDF-1.4' },
  '/api/employees/1/documents/7': { type: 'application/pdf', disposition: 'inline; filename="W-4.pdf"', body: '%PDF-1.4' },
  '/api/iif/export/all': { type: 'text/plain; charset=windows-1252', disposition: 'inline; filename="slowbooks_export.iif"', body: '!ACCNT\tNAME' },
  '/api/csv/export/customers': { type: 'text/csv; charset=utf-8', disposition: 'inline; filename=customers.csv', body: 'Name\nAcme' },
  '/api/invoices/1/pdf': { type: 'application/pdf', disposition: 'inline; filename=Invoice_1001.pdf', body: '%PDF-1.7' },
  '/api/invoices/1/print-preview': { type: 'text/html; charset=utf-8', disposition: '', body: '<html>Invoice</html>' },
};

function response(url) {
  const a = answers[new URL(url, ORIGIN).pathname];
  const headers = { 'content-type': a.type, 'content-disposition': a.disposition };
  const bytes = Buffer.from(a.body);
  const blob = { size: bytes.length, type: a.type, arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length) };
  return {
    ok: true, status: 200,
    headers: { get: (k) => headers[k.toLowerCase()] || null },
    blob: async () => blob,
    arrayBuffer: async () => blob.arrayBuffer(),
    text: async () => a.body,
    json: async () => JSON.parse(a.body),
  };
}

async function shim() {
  const bridge = [];
  const fetched = [];
  let clickHandler = null;
  const api = {
    save_document_file: async (name, b64, folder) => { bridge.push(['save_document_file', name, Buffer.from(b64, 'base64').toString(), ...(folder ? [folder] : [])]); return { success: true, path: '/Documents/SlowBooks Pro/Reports/' + name }; },
    open_document_pdf: async (name, b64, folder) => { bridge.push(['open_document_pdf', name, ...(folder ? [folder] : [])]); return { success: true, path: '/Documents/SlowBooks Pro/Documents/' + name }; },
    open_document_html: async (title, html) => { bridge.push(['open_document_html', html]); return { success: true }; },
    reveal_path: async () => ({ success: true }),
    open_external: (url) => { bridge.push(['open_external', url]); return { success: true }; },
  };
  const webView = [];
  const win = {
    location: { href: ORIGIN + '/#/', origin: ORIGIN },
    open: (url) => { webView.push(url); return null; },
    addEventListener() {},
    pywebview: { api },
  };
  const ctx = {
    console, URL, Promise, Buffer, btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
    Uint8Array, String,
    window: win,
    navigator: { userAgent: 'node' },
    setTimeout: (fn, ms) => (ms > 1000 ? 0 : setTimeout(fn, ms)),
    document: { addEventListener: (type, fn) => { if (type === 'click') clickHandler = fn; } },
    fetch: async (url, opts) => { fetched.push([url, (opts && opts.headers) || {}]); return response(url); },
    toast() {}, toastAction() {},
  };
  // the page's own uploads and file reads go through API.fetch, which is fetch() here
  if (ctx.API && !ctx.API.fetch) ctx.API.fetch = (...a) => ctx.fetch(...a);
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('app/static/js/desktop_shim.js', 'utf8'), ctx, { filename: 'desktop_shim.js' });

  const out = {};
  for (const url of Object.keys(answers)) {
    bridge.length = 0;
    win.open(url, '_blank');
    await new Promise((r) => setTimeout(r, 20));
    out[url] = bridge.slice();
  }
  out.headers_sent = fetched.every(([, h]) => h['X-Slowbooks-Desktop'] === '1');

  // A blob: link (a file the page already holds) is left to the web view.
  fetched.length = 0;
  let prevented = false;
  const blobLink = { href: 'blob:' + ORIGIN + '/5f0c', closest: (sel) => (/mailto/.test(sel) ? null : blobLink) };
  clickHandler({ target: blobLink, preventDefault: () => { prevented = true; } });
  await new Promise((r) => setTimeout(r, 20));
  out.blob_link = { prevented, fetched: fetched.length };

  // A script's new window for another site's page, or for the portal, goes
  // to the system browser through the bridge; other schemes are left alone.
  out.outside = {};
  for (const url of ['https://accounts.example.com/o/oauth2/auth?client_id=1', '/portal/abc', 'javascript:void(0)']) {
    bridge.length = 0; webView.length = 0;
    win.open(url, '_blank', 'noopener');
    out.outside[url] = { bridge: bridge.slice(), web_view: webView.slice() };
  }
  // An older launcher without the bridge call: the web view's own handling.
  const keep = api.open_external;
  delete api.open_external;
  bridge.length = 0; webView.length = 0;
  win.open('https://accounts.example.com/', '_blank', 'noopener');
  out.outside_no_bridge = { bridge: bridge.slice(), web_view: webView.slice() };
  api.open_external = keep;

  const saver = win.SlowbooksDesktop && win.SlowbooksDesktop.saveFile;
  const file = { arrayBuffer: async () => new Uint8Array([33, 72, 68, 82]).buffer }; // "!HDR"
  bridge.length = 0;
  out.saveFile_desktop = saver ? await saver(file, 'a.iif') : null;
  out.saveFile_bridge = bridge.slice();
  delete win.pywebview;
  out.saveFile_browser = saver ? await saver(file, 'a.iif') : null;
  return out;
}

async function iifExport(desktop) {
  const saved = [];
  const clicked = [];
  const toasts = [];
  const fetched = [];
  const win = {};
  if (desktop) win.SlowbooksDesktop = { saveFile: async (blob, name) => { saved.push(name); return true; } };
  const ctx = {
    console, Promise, setTimeout,
    window: win,
    URL: { createObjectURL: () => 'blob:' + ORIGIN + '/1', revokeObjectURL() {} },
    document: { createElement: () => ({ click() { clicked.push(this.download); } }) },
    fetch: async (url, opts) => { fetched.push((opts && opts.headers) || {}); return response(url); },
    $: () => null, $$: () => [],
    toast: (m) => toasts.push(m),
    escapeHtml: (s) => String(s),
    App: { setStatus() {} },
    API: { responseError: async () => 'refused' },
  };
  // the page's own uploads and file reads go through API.fetch, which is fetch() here
  if (ctx.API && !ctx.API.fetch) ctx.API.fetch = (...a) => ctx.fetch(...a);
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('app/static/js/iif.js', 'utf8') + '\nthis.IIFPage = IIFPage;', ctx);
  await ctx.IIFPage._download('/api/iif/export/all', 'fallback.iif');
  return { header: (fetched[0] || {})['X-Slowbooks-Desktop'] || null, saved, clicked, toasts };
}

(async () => {
  const out = { shim: await shim(), iif_desktop: await iifExport(true), iif_browser: await iifExport(false) };
  console.log(JSON.stringify(out));
  process.exit(0);
})();
