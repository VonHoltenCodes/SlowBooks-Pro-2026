// Run auth.js's promptAuth() on an install with a firm profile (#1961), on a
// minimal fake DOM: which screen it paints for a given /api/auth/status
// answer, and what a submit of that screen sends.
//
//   node tests/js/firm_auth_probe.js '{"statuses": [...], "search": "",
//        "values": {"#auth-username": "lee"}, "checked": ["#auth-clients-many"],
//        "offer": {"offered": true}, "answers": [{...}], "submit": true}'
//
// `statuses` are answered in turn (the last one repeats); `answers` are the
// POSTs' answers in turn ({"status": 401, "detail": "..."} is a refusal).
const fs = require('fs'), vm = require('vm');

const scenario = JSON.parse(process.argv[2]);
const values = scenario.values || {};
// the boxes and radio buttons that are ticked
const checked = scenario.checked || [];

function esc(s) {
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function fakeEl(tag) {
  const stubs = {};
  return {
    tagName: tag,
    id: '',
    attrs: {},
    children: [],
    textContent: '',
    innerHTML: '',
    value: '',
    hidden: false,
    disabled: false,
    removed: false,
    listeners: {},
    setAttribute(k, v) { if (k === 'id') this.id = v; this.attrs[k] = v; },
    appendChild(c) { this.children.push(c); return c; },
    remove() { this.removed = true; },
    querySelector(sel) {
      if (!stubs[sel]) {
        stubs[sel] = fakeEl('stub');
        if (sel in values) stubs[sel].value = values[sel];
        if (checked.includes(sel)) stubs[sel].checked = true;
      }
      return stubs[sel];
    },
    stubs,
    addEventListener(name, fn) { this.listeners[name] = fn; },
    focus() {},
    get outerHTML() {
      return '<' + tag + ' value="' + esc(this.value) + '">' + esc(this.textContent) + '</' + tag + '>';
    },
  };
}

const body = fakeEl('body');
const statusText = fakeEl('span');
const statusCompany = fakeEl('span');
const calls = [];
const statuses = scenario.statuses.slice();
const answers = (scenario.answers || []).slice();
let reloads = 0;

const ctx = {
  console,
  URLSearchParams,
  setTimeout,
  escapeHtml: esc,
  window: {
    addEventListener() {},
    location: {
      search: scenario.search || '',
      pathname: '/',
      hash: '',
      reload() { reloads += 1; },
    },
    history: { state: null, replaceState() {} },
  },
  fetch: async (url, opts) => {
    if (String(url).endsWith('/firm/offer')) {
      // what GET /api/auth/firm/offer says; null is a server without it
      if (!scenario.offer) return { ok: false, status: 404, json: async () => ({ detail: 'Not Found' }) };
      return { ok: true, json: async () => scenario.offer };
    }
    if (!opts || !opts.method) {
      const status = statuses.length > 1 ? statuses.shift() : statuses[0];
      return { ok: true, json: async () => status };
    }
    calls.push({ url, body: JSON.parse(opts.body) });
    const answer = answers.length ? answers.shift() : { status: 'ok', authenticated: true };
    if (typeof answer.status === 'number') {
      return { ok: false, status: answer.status, json: async () => ({ detail: answer.detail }) };
    }
    return { ok: true, json: async () => answer };
  },
  document: {
    body,
    createElement: fakeEl,
    addEventListener() {},
    getElementById(id) {
      if (id === 'status-text') return statusText;
      if (id === 'status-company') return statusCompany;
      return body.children.find(c => c.id === id && !c.removed) || null;
    },
    querySelector() { return fakeEl('stub'); },
  },
};
// the app's own window: the launcher's bridge, with the methods named
const bridgeCalls = [];
if (scenario.bridge) {
  const api = {};
  for (const name of scenario.bridge) api[name] = async (...args) => { bridgeCalls.push([name, ...args]); return {}; };
  ctx.window.pywebview = { api };
}
ctx.window.window = ctx.window;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/hint.js', 'utf8'), ctx);
vm.runInContext(fs.readFileSync('app/static/js/auth.js', 'utf8'), ctx);

function shown() {
  const overlays = body.children.filter(c => !c.removed);
  return overlays.length ? overlays[overlays.length - 1] : null;
}

(async () => {
  const auth = ctx.window.SlowbooksAuth;
  const [a, b] = await Promise.all([auth.promptAuth(), auth.promptAuth()]);
  const first = shown();
  const firstHtml = first ? first.innerHTML : '';
  let error = '';
  if (scenario.click && first) {
    const target = first.stubs[scenario.click];
    if (target && target.listeners.click) await target.listeners.click();
  }
  const form = shown();
  if (scenario.submit && form) {
    const handler = form.querySelector('#auth-form').listeners.submit;
    await handler({ preventDefault() {} });
    await new Promise(r => setTimeout(r, 0));
    error = form.querySelector('#auth-error').textContent;
  }
  const last = shown();
  console.log(JSON.stringify({
    results: [a, b],
    overlays: body.children.filter(c => !c.removed).length,
    html: firstHtml,
    link_row: first && first.stubs['#auth-link-row'] ? first.stubs['#auth-link-row'].innerHTML : '',
    after_click_html: scenario.click && form ? form.innerHTML : '',
    final_html: last ? last.innerHTML : '',
    calls,
    bridge_calls: bridgeCalls,
    error,
    reloads,
    status_text: statusText.textContent,
    status_company: statusCompany.textContent,
  }));
})();
