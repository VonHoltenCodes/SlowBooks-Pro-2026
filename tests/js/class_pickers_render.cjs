// The class pickers, class columns and class filters of the window, drawn
// in node from the page scripts (#1648, discussion #1647): each scenario
// below opens a page or a form the way the window does, on made-up books,
// and returns the HTML it drew. classFragments() picks out of it what is
// the class dimension's: every class <select> with its label, each table
// heading row that names a Class column and the first row under it.
// tests/js/class_pickers_shared_1648.test.cjs compares them with the HTML
// the same pages drew before they went through ClassPick (utils.js); run
// this file with node and a scripts folder to print them for that folder:
//   node tests/js/class_pickers_render.cjs app/static/js
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const CLASSES = [
    { id: 1, name: 'Uncategorized', is_system_default: true, is_archived: false, restriction: 'unrestricted' },
    { id: 2, name: 'Retail', is_system_default: false, is_archived: false, restriction: 'restricted' },
    { id: 3, name: 'Old Shop', is_system_default: false, is_archived: true, restriction: 'unrestricted' },
    { id: 4, name: 'Wholesale & Co', is_system_default: false, is_archived: false, restriction: 'unrestricted' },
];
const ACTIVE = CLASSES.filter(c => !c.is_archived);
const ACCOUNTS = [
    { id: 10, account_number: '1000', name: 'Checking', account_type: 'asset', bank_kind: 'bank', is_active: true, balance: 100 },
    { id: 11, account_number: '1200', name: 'Undeposited Funds', account_type: 'asset', is_control: true, is_active: true, balance: 0 },
    { id: 12, account_number: '6000', name: 'Supplies', account_type: 'expense', is_active: true, balance: 0 },
    { id: 13, account_number: '4000', name: 'Sales', account_type: 'income', is_active: true, balance: 0 },
];

let featuresOff = [];

function context(dir, { settings = {}, kind = 'business', routes = {} } = {}) {
    const noop = () => {};
    const store = {};
    const captured = [];
    const el = (key) => {
        if (store[key]) return store[key];
        const e = {
            id: key, value: '', dataset: {}, style: {}, options: [], hidden: false, disabled: false,
            classList: { add: noop, remove: noop, contains: () => false, toggle: noop },
            addEventListener: noop, removeEventListener: noop, setAttribute: noop, getAttribute: () => null,
            removeAttribute: noop, hasAttribute: () => false, appendChild: noop, insertAdjacentHTML(_w, h) { captured.push(h); },
            querySelector: () => null, querySelectorAll: () => [], closest: () => null, focus: noop, remove: noop,
            scrollIntoView: noop, contains: () => false,
            set innerHTML(h) { captured.push(h); this._html = h; }, get innerHTML() { return this._html || ''; },
            set textContent(t) { this._text = t; }, get textContent() { return this._text || ''; },
        };
        store[key] = e;
        return e;
    };
    const get = async (url) => {
        for (const [prefix, value] of Object.entries(routes)) {
            if (url.startsWith(prefix)) return JSON.parse(JSON.stringify(typeof value === 'function' ? value(url) : value));
        }
        if (url.startsWith('/classes')) {
            return JSON.parse(JSON.stringify(url.includes('include_archived=true') ? CLASSES : ACTIVE));
        }
        if (url.startsWith('/accounts')) return JSON.parse(JSON.stringify(ACCOUNTS));
        return [];
    };
    const ctx = {
        console, setTimeout, clearTimeout, setInterval, clearInterval, Promise, JSON, URLSearchParams, Intl,
        window: { addEventListener: noop, removeEventListener: noop, matchMedia: () => ({ matches: false, addEventListener: noop }), location: { hash: '#/' }, getComputedStyle: () => ({}) },
        document: {
            addEventListener: noop, removeEventListener: noop, querySelectorAll: () => [], querySelector: (s) => el(s),
            getElementById: (id) => el('#' + id), createElement: () => el('new'), body: el('body'), documentElement: el('html'),
            activeElement: null, title: '',
        },
        navigator: { platform: 'Linux', userAgent: '' },
        localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
        sessionStorage: { getItem: () => null, setItem: noop, removeItem: noop },
        location: { hash: '#/', search: '' },
        history: { state: null, pushState: noop, replaceState: noop },
        MutationObserver: function () { this.observe = noop; this.disconnect = noop; },
        requestAnimationFrame: (f) => f(),
        askConfirm: () => true, alert: noop, askText: () => null,
        CAPTURED: captured,
        // the areas turned off under Settings → Features (renderAll's off)
        FEATURES_OFF: featuresOff.slice(),
    };
    vm.createContext(ctx);
    const load = (f) => vm.runInContext(fs.readFileSync(path.join(dir, f), 'utf8'), ctx, { filename: f });
    for (const f of ['hint.js', 'utils.js']) load(f);
    // the shared pickers the forms put beside the class
    for (const f of ['account_quick_add.js', 'item_quick_add.js', 'line_order.js', 'payment_terms.js']) {
        if (fs.existsSync(path.join(dir, f))) load(f);
    }
    // what the shell would have: the company's settings, its words, a sign-in
    vm.runInContext(`
        var API = { get: null, post: null, put: null };
        var App = { settings: {}, role: 'admin', isAdmin: () => true, isLocked: () => false, navigate() {},
            parseHash: () => ({ path: '/', query: {} }), shortcutAttrs: () => '', featureOn: (k) => !FEATURES_OFF.includes(k), setStatus() {},
            isReadOnly: () => false, can: () => true, qeLineClasses: () => true, _accountTree: (a) => a || [] };
        var Terms = { init() {}, text: s => s, isNonprofit: () => false, isConstruction: () => false };
        var T = s => s;
        var toast = () => {};
        var openModal = (title, html) => { CAPTURED.push(html); };
        var closeModal = () => {};
    `, ctx);
    ctx.App.settings = settings;
    ctx.Terms.isNonprofit = () => kind === 'nonprofit';
    ctx.Terms.isConstruction = () => kind === 'construction';
    ctx.API.get = get;
    ctx.API.post = async () => ({});
    return { ctx, load, captured, run: (code) => vm.runInContext(code, ctx) };
}

// ---- picking the class parts out of the HTML --------------------------

const CLASS_TOKEN = /(^|[-_\s])(class|fund)([-_\s]|$)/;

function attrsOf(tag) {
    const out = {};
    for (const m of tag.matchAll(/([\w:-]+)(?:\s*=\s*"([^"]*)")?/g)) {
        if (m[1] === tag.match(/^<\s*([\w-]+)/)[1]) continue;
        out[m[1]] = m[2] === undefined ? '' : m[2];
    }
    return out;
}

// Whitespace between tags and inside them does not draw; nor does the
// order of a tag's attributes, or spaces at the ends of a text.
function normalize(html) {
    return String(html)
        .replace(/\s+/g, ' ')
        .replace(/>\s+/g, '>').replace(/\s+</g, '<')
        .replace(/<([a-zA-Z][\w-]*)((?:\s[^>]*)?)>/g, (_, name, rest) => {
            const a = attrsOf(`<${name}${rest}>`);
            const keys = Object.keys(a).sort();
            return `<${name}${keys.map(k => (a[k] === '' && !/=\s*""/.test(rest.split(k)[1] || '') ? ` ${k}` : ` ${k}="${a[k]}"`)).join('')}>`;
        });
}

function element(html, at, name) {
    // the element starting at `at`, to its matching close tag
    const open = new RegExp(`<${name}[\\s>]`, 'g');
    const close = `</${name}>`;
    let depth = 0;
    let i = at;
    while (i < html.length) {
        open.lastIndex = i;
        const o = open.exec(html);
        const c = html.indexOf(close, i);
        if (c < 0) return html.slice(at);
        if (o && o.index < c) { depth += 1; i = o.index + 1; } else { depth -= 1; i = c + close.length; if (depth === 0) return html.slice(at, i); }
    }
    return html.slice(at);
}

function isClassSelect(tag) {
    const a = attrsOf(tag);
    return ['id', 'name', 'class'].some(k => a[k] !== undefined && CLASS_TOKEN.test(a[k]) && !/union/.test(a[k]));
}

// A heading's words: its markup taken away, again until none is left (what
// one pass leaves can itself read as a tag).
function textOf(html) {
    let was;
    do { was = html; html = html.replace(/<[^>]*>/g, ''); } while (html !== was);
    return html.trim();
}

function classFragments(raw) {
    const html = normalize(raw);
    const out = [];
    for (const m of html.matchAll(/<select[^>]*>/g)) {
        if (!isClassSelect(m[0])) continue;
        const a = attrsOf(m[0]);
        // its label: tied by for=, or the group's
        let label = '';
        if (a.id) {
            const l = html.match(new RegExp(`<label[^>]*for="${a.id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}"[^>]*>.*?</label>`));
            if (l) label = l[0];
        }
        if (!label) {
            const before = html.slice(Math.max(0, m.index - 300), m.index);
            const l = before.match(/<label>[^<]*<\/label>$/);
            if (l) label = l[0];
        }
        out.push(label + element(html, m.index, 'select'));
    }
    // a hidden carrier of a form's class
    for (const m of html.matchAll(/<input[^>]*>/g)) {
        const a = attrsOf(m[0]);
        if (a.type === 'hidden' && isClassSelect(m[0])) out.push(m[0]);
    }
    for (const m of html.matchAll(/<tr[\s>]/g)) {
        const tr = element(html, m.index, 'tr');
        const heads = [...tr.matchAll(/<th[\s>].*?<\/th>/g)].map(h => textOf(h[0]));
        if (!heads.some(h => /^Class\b/.test(h))) continue;
        out.push(tr);
        // the first row under the heading
        const rest = html.slice(m.index + tr.length);
        const body = rest.search(/<tr[\s>]/);
        if (body >= 0 && rest.slice(0, body).indexOf('</table>') < 0) out.push(element(rest, body, 'tr'));
    }
    for (const m of html.matchAll(/<strong>Class:<\/strong>[^<]*/g)) out.push(m[0]);
    return out;
}

// ---- the scenarios ------------------------------------------------------

const settle = (ms = 0) => new Promise(r => setTimeout(r, ms));

const SCENARIOS = {
    // the shared form field, new and edited, with and without the
    // blank-class warning
    async 'classFormGroupHtml'(dir) {
        const out = [];
        for (const [warn, sel] of [['false', undefined], ['true', undefined], ['false', 4], ['true', 2]]) {
            const { run } = context(dir, { settings: { class_warn_blank: warn } });
            out.push(await run(`classFormGroupHtml(${sel === undefined ? '' : sel})`));
        }
        return out.join('\n');
    },
    async 'PaymentClass.groupHtml'(dir) {
        const out = [];
        for (const warn of ['false', 'true']) {
            const { run } = context(dir, { settings: { class_warn_blank: warn } });
            await run('PaymentClass.load()');
            out.push(run(`PaymentClass.groupHtml('payment-class')`));
        }
        return out.join('\n');
    },
    async 'Nonprofit line cells'(dir) {
        const out = [];
        for (const kind of ['business', 'nonprofit']) {
            const { run } = context(dir, { kind, routes: { '/nonprofit/allocation-rules': [] } });
            await run('Nonprofit.loadFunds()');
            out.push(`<table><thead><tr>${run('Nonprofit.headHtml()')}</tr></thead><tbody><tr>${run(`Nonprofit.cellHtml('je-function', 'program', 3)`)}</tr></tbody></table>`);
            out.push(`<table><thead><tr>${run('Nonprofit.classHeadHtml()')}</tr></thead><tbody><tr>${run(`Nonprofit.classCellHtml('line-class', 2)`)}${run(`Nonprofit.classCellNoHeaderHtml('line-class', null)`)}${run(`Nonprofit.classCellHtml('split', '2')`)}</tr></tbody></table>`);
        }
        return out.join('\n');
    },
    async 'Make Deposits'(dir) {
        const out = [];
        for (const warn of ['false', 'true']) {
            const { ctx, load, captured, run } = context(dir, {
                settings: { class_warn_blank: warn },
                routes: { '/deposits/pending': [], '/deposits?': [] },
            });
            load('deposits.js');
            captured.push(await run('DepositsPage.render()'));
            const c = run(`DepositsPage._otherContext({ accounts: ${JSON.stringify(ACCOUNTS)}, classes: ${JSON.stringify(ACTIVE)} })`);
            ctx.C = c;
            out.push(captured.join('\n'));
            out.push(run(`DepositsPage._otherTableHtml(C, 'dep-other-rows', [{ class_id: 4, amount: 5 }], false)`));
        }
        return out.join('\n');
    },
    async 'Bank Rules'(dir) {
        const rules = [{ id: 1, name: 'Fuel', pattern: 'SHELL', match_type: 'contains', account_name: 'Supplies', class_id: 3, class_name: 'Old Shop', priority: 1, is_active: true }];
        const { load, captured, run } = context(dir, { routes: { '/bank-rules': (url) => (url === '/bank-rules' ? rules : rules[0]), '/vendors': [], '/jobs': [], '/customers': [] } });
        load('bank_rules.js');
        captured.push(await run('BankRulesPage.render()'));
        await run('BankRulesPage.showForm(1)');
        await settle();
        return captured.join('\n');
    },

    // the register's class filter and entry row, the review rows, the bulk
    // bar and Transfer History
    async 'Register'(dir) {
        const reg = {
            account_name: 'Checking', balance: 100, opening_balance: 0, class_name: '', entries: [], total: 0,
        };
        const feedLine = { id: 7, date: '2026-09-24', amount: '-48.12', description: 'SHELL', pick_class_id: null, rule_class_id: 4, category_account_id: null };
        const { load, captured, run } = context(dir, { routes: {
            '/banking/check-register': reg, '/banking/overview': [{ account_id: 10, name: 'Checking', balance: 100 }],
            '/transfers': [{ id: 1, date: '2026-01-02', from_account_name: 'Checking', to_account_name: 'Savings', amount: 5, memo: 'x', class_name: 'Retail', status: 'posted' }],
        } });
        load('banking.js');
        try { captured.push(await run(`BankingPage.renderRegister('10', { class_id: '4' })`)); } catch (e) { captured.push(`renderRegister: ${e.message}`); }
        run(`Nonprofit._funds = ${JSON.stringify(CLASSES)}; BankingPage._classes = Nonprofit._funds; BankingPage._jobs = [];`);
        for (const warn of ['false', 'true']) {
            run(`App.settings.class_warn_blank = '${warn}'`);
            captured.push(`<div>${run(`BankingPage._quickClassHtml('data-k')`)}</div>`);
        }
        captured.push(`<div>${run(`BankingPage._reviewDimCells(${JSON.stringify(feedLine)})`)}</div>`);
        captured.push(`<div>${run(`BankingPage._reviewDimCells(${JSON.stringify({ ...feedLine, pick_class_id: 2 })})`)}</div>`);
        captured.push(`<div>${run(`BankingPage._bulkBar(10)`)}</div>`);
        await run('BankingPage.showTransfers()');
        return captured.join('\n');
    },
    async 'Reports'(dir) {
        const gl = {
            start_date: '2026-01-01', end_date: '2026-12-31', class_name: null,
            accounts: [{ account_id: 12, account_name: 'Supplies', account_number: '6000', opening_balance: 0,
                entries: [{ date: '2026-02-01', description: 'Paper', reference: '1', source_type: 'bill', debit: 5, credit: 0, running_balance: 5, class_name: 'Retail' }] }],
        };
        const rc = {
            start_date: '2026-01-01', end_date: '2026-12-31', count: 1, movable: 1, movable_total: 5, account: { label: '6000 Supplies' },
            lines: [{ id: 3, date: '2026-02-01', document: 'Bill 1', payee: 'Flour', description: 'Paper', class_name: 'Retail', amount: 5, movable: true, source_label: 'Bill' }],
        };
        const { ctx, load, captured, run } = context(dir, { routes: {
            '/reports/general-ledger': gl, '/reclassify/lines': rc, '/vendors': [], '/jobs': [], '/customers': [],
            '/reports/profit-loss?': { class_name: 'Retail', income: [], cogs: [], expenses: [], start_date: '2026-01-01', end_date: '2026-12-31' },
        } });
        load('reports.js');
        run(`ReportsPage.openPeriodModal = async (title, period, fn, label, asOf, opts = {}) => {
            CAPTURED.push(opts.toolbar || '');
            try { CAPTURED.push(await fn(period, { start: '2026-01-01', end: '2026-12-31' }, opts.params || {})); } catch (e) { CAPTURED.push('body: ' + e.message); }
        };`);
        for (const call of [
            `ReportsPage.generalLedger({ class_id: '2' })`,
            `ReportsPage.profitLossDetail({ class_id: '3' })`,
            `ReportsPage.salesByItem({ class_id: 2 })`,
            `ReportsPage.purchasesByItem({})`,
            `ReportsPage.reclassify({ account_id: '12' })`,
            `ReportsPage.profitLossOfClass(3, 'Old Shop', {})`,
        ]) {
            try { await run(call); } catch (e) { captured.push(`${call}: ${e.message}`); }
        }
        // the drill-down's toolbar, then the classes it fills in
        try { await run(`ReportsPage.openDrillDown(12, 'Supplies', '2026-01-01', '2026-12-31', 2, 'Retail')`); } catch (e) { captured.push(`drill: ${e.message}`); }
        const drill = run(`document.getElementById('drill-class')`);
        drill._html = '';
        try {
            await run(`ReportsPage._fillDrillToolbar({ account: { id: 12, name: 'Supplies' }, class_id: 3, class_name: 'Old Shop' }, [{ id: 12, label: 'Supplies' }])`);
        } catch (e) { captured.push(`fill: ${e.message}`); }
        // (the toolbar draws no #drill-class while Classes is off; the probe's
        // document answers every id)
        if (run('ClassPick.shown()')) captured.push(`<select id="drill-class">${drill._html}</select>`);
        captured.push(run(`ReportsPage._rcPlanHtml({ moved: [{ date: '2026-02-01', description: 'Paper', from_account: { label: 'A' }, to_account: { label: 'B' }, from_class: { name: 'Retail' }, to_class: { name: 'Old Shop' }, amount: 5 }], skipped: [], count: 1, to_class: { name: 'Old Shop' } }, false)`));
        return captured.join('\n');
    },
    async 'Nonprofit pages'(dir) {
        const release = { id: 1, number: 'R-1', date: '2026-01-01', class_name: 'Retail', amount: 5, status: 'posted', period_start: '', period_end: '' };
        const gift = { id: 1, number: 'G-1', date: '2026-01-01', customer_name: 'Donor', lines: [{ description: 'Desk' }], class_name: 'Retail', status: 'posted', book_value: 5 };
        const rule = { id: 1, name: 'Rent', basis: 'percent', source_account_id: 12, source_class_id: 2, is_active: true, targets: [{ class_id: 4, function: 'program', weight: 70 }] };
        const { load, captured, run } = context(dir, { kind: 'nonprofit', routes: {
            '/nonprofit/releases': [release], '/nonprofit/in-kind': [gift], '/nonprofit/allocation-rules': [rule], '/jobs': [],
        } });
        for (const f of ['nonprofit.js', 'in_kind.js']) load(f);
        for (const call of ['ReleasesPage.render()', 'InKindPage.render()']) {
            try { captured.push(await run(call)); } catch (e) { captured.push(`${call}: ${e.message}`); }
        }
        for (const call of ['ReleasesPage.showForm()', 'AllocationsPage.render()']) {
            try { await run(call); } catch (e) { captured.push(`${call}: ${e.message}`); }
        }
        try { run(`AllocationsPage._rules = ${JSON.stringify([rule])}`); await run('AllocationsPage.showRule(1)'); } catch (e) { captured.push(`showRule: ${e.message}`); }
        return captured.join('\n');
    },

    // a payment's and a bill payment's view, and the Classes page's list
    async 'Views and the Classes page'(dir) {
        const pay = { id: 1, customer_name: 'Diner', date: '2026-01-01', amount: 5, method: 'check', class_name: 'Retail', allocations: [] };
        const bp = { id: 1, vendor_name: 'Mill', date: '2026-01-01', amount: 5, method: 'check', class_name: 'Retail', allocations: [] };
        const activity = { classes: [{ id: 2, name: 'Retail', is_archived: false, income: 5, cogs: 0, expenses: 0, net_income: 5 }], company: { net_income: 5 } };
        const { load, captured, run } = context(dir, { routes: { '/payments/1': pay, '/bill-payments/1': bp, '/classes/activity': activity } });
        for (const f of ['payments.js', 'bills.js', 'classes.js']) load(f);
        for (const call of ['PaymentsPage.view(1)', 'BillsPage.viewPayment(1)']) {
            try { await run(call); } catch (e) { captured.push(`${call}: ${e.message}`); }
        }
        try { captured.push(await run(`ClassesPage._listTableHtml()`)); } catch (e) { captured.push(`classes: ${e.message}`); }
        return captured.join('\n');
    },
};

// Each page's HTML, drawn with the areas in `off` turned off.
async function renderPages(dir, off = []) {
    const out = {};
    featuresOff = off;
    try {
        for (const [name, fn] of Object.entries(SCENARIOS)) out[name] = await fn(dir);
    } finally {
        featuresOff = [];
    }
    return out;
}

async function renderAll(dir, off = []) {
    const out = {};
    for (const [name, html] of Object.entries(await renderPages(dir, off))) out[name] = classFragments(html);
    return out;
}

module.exports = { context, renderAll, renderPages, classFragments, normalize, SCENARIOS, CLASSES };

if (require.main === module) {
    renderAll(path.resolve(process.argv[2] || path.join(__dirname, '../../app/static/js')))
        .then(r => process.stdout.write(JSON.stringify(r, null, 1) + '\n'))
        .catch(e => { console.error(e); process.exit(1); });
}
