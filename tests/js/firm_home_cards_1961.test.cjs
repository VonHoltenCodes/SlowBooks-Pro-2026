// The Home page's firm cards (#1961): a new firm's welcome in its sample
// company (an administrator's, with one button to Settings, Firm; anyone
// else's, with none), and the one-time word to an administrator of an
// install of several companies that a firm profile can be set up.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const vm = require('vm');

function page({ firm = null, admin = true, username = 'pat', convert = null, inCopy = false } = {}) {
  const store = {};
  const asked = [];
  const ctx = {
    console,
    escapeHtml: (s) => String(s),
    hint: () => '',
    App: { firm, username, inCopy, isAdmin: () => admin },
    API: {
      get: async (path) => {
        asked.push(path);
        if (path === '/auth/firm/convert') {
          if (!convert) { const e = new Error('no'); e.status = 403; throw e; }
          return convert;
        }
        return {};
      },
    },
    window: { localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } } },
    sessionStorage: { setItem: (k, v) => { store['session:' + k] = v; } },
    document: { getElementById: () => ({ innerHTML: 'x' }), addEventListener() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync('app/static/js/dashboard.js', 'utf8') + '\nthis.DashboardPage = DashboardPage;', ctx);
  return { D: ctx.DashboardPage, store, asked, ctx };
}

async function card(opts) {
  const p = page(opts);
  p.D._firmCard = await p.D._firmCardKind();
  return { ...p, kind: p.D._firmCard, html: p.D._firmCardHtml() };
}

test('a firm administrator in the sample company is welcomed and sent to Settings, Firm', async () => {
  const { kind, html, D, store } = await card({ firm: { staff: true, admin: true, welcome: true } });
  assert.strictEqual(kind, 'welcome-admin');
  assert.match(html, /Welcome to SlowBooks Pro/);
  assert.match(html, /sample company/);
  assert.strictEqual((html.match(/btn-primary/g) || []).length, 1);
  assert.match(html, /href="#\/settings"/);
  assert.ok(html.indexOf('Add your staff') < html.indexOf('Add your first client company'));
  D.firmGo('settings-h-firm-staff', 'welcome');
  assert.strictEqual(store['session:settings_focus'], 'settings-h-firm-staff');
  // going there does not dismiss the welcome; Dismiss does, for this person
  assert.strictEqual(await D._firmCardKind(), 'welcome-admin');
  D.firmDismiss('welcome');
  assert.strictEqual(await D._firmCardKind(), null);
});

test('anyone else in the sample company is told to come back, with no button', async () => {
  const { kind, html, asked } = await card({ firm: { staff: true, admin: false, welcome: true }, admin: false });
  assert.strictEqual(kind, 'welcome-staff');
  assert.match(html, /Welcome to SlowBooks Pro/);
  assert.match(html, /Come back when your administrator has finished setting up your firm\./);
  assert.doesNotMatch(html, /<button|<a /);
  assert.deepStrictEqual(asked, []);
});

test('no welcome once the firm has a company of its own, or for a company\'s own user', async () => {
  assert.strictEqual((await card({ firm: { staff: true, admin: true } })).kind, null);
  const own = await card({ firm: { staff: false }, admin: true });
  assert.strictEqual(own.kind, null);
  assert.deepStrictEqual(own.asked, []);  // a firm's install is never offered one
});

test('an administrator of several companies with no firm profile is told once', async () => {
  const { kind, html, D } = await card({ convert: { offered: true, companies: 3 } });
  assert.strictEqual(kind, 'notice');
  assert.match(html, /New: a firm profile/);
  assert.match(html, /One sign-in for your staff across every client company, with its own Firm settings for administrators\. Set it up in Settings → Firm when you are ready\. Nothing changes until you do\./);
  assert.match(html, /id="dash-firm-dismiss"/);
  D.firmDismiss('notice');
  assert.strictEqual(await D._firmCardKind(), null);
});

test('its button counts as having seen it', async () => {
  const { D, store } = await card({ convert: { offered: true, companies: 2 } });
  D.firmGo('settings-h-firm-profile', 'notice');
  assert.strictEqual(store['session:settings_focus'], 'settings-h-firm-profile');
  assert.strictEqual(await D._firmCardKind(), null);
});

test('the notice is one person\'s: another administrator on this computer still sees it', async () => {
  const a = await card({ convert: { offered: true, companies: 2 }, username: 'pat' });
  a.D.firmDismiss('notice');
  a.ctx.App.username = 'sam';
  assert.strictEqual(await a.D._firmCardKind(), 'notice');
});

test('never where a firm profile would not be offered, and never to anyone but an administrator', async () => {
  assert.strictEqual((await card({ convert: { offered: true, companies: 1 } })).kind, null);
  assert.strictEqual((await card({ convert: { offered: false, companies: 4 } })).kind, null);
  assert.strictEqual((await card({ convert: null })).kind, null);  // the server refuses the question
  const plain = await card({ convert: { offered: true, companies: 4 }, admin: false });
  assert.strictEqual(plain.kind, null);
  assert.deepStrictEqual(plain.asked, []);  // not even asked
  assert.strictEqual((await card({ convert: { offered: true, companies: 4 }, inCopy: true })).kind, null);
});
