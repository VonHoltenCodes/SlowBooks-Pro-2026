// Automatic Emails (#1680): the page draws each kind with its state and why,
// its schedule, its counts and its dates; the pause; who gets one kind and
// why not; the monthly statement turned on or off for the ticked customers;
// and the notice on the pages where a paused kind's own settings are.
// The list is drawn by the real shared list (utils.js).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load({ settings = {}, answers = {}, yes = true } = {}) {
    const seen = { calls: [], toasts: [], asked: [], refreshed: 0 };
    const els = {};
    const el = (id) => (els[id] = els[id] || { id, innerHTML: '', textContent: '', focus() { seen.focused = id; } });
    const context = {
        console, Intl, URLSearchParams, setTimeout: () => 0, clearTimeout() {},
        window: {}, location: { hash: '#/automatic-emails' }, sessionStorage: { setItem() {} },
        document: {
            addEventListener() {}, getElementById: () => null, querySelectorAll: () => [],
            querySelector: (sel) => els[sel.replace('#', '')] || null,
            documentElement: { getAttribute: () => null },
        },
        T: (s) => s, Terms: { text: (s) => s, isNonprofit: () => false },
        App: { settings, refreshSettings: async () => { seen.refreshed += 1; } },
        API: {
            get: async (p) => { seen.calls.push(['GET', p]); return answers[p]; },
            put: async (p, b) => { seen.calls.push(['PUT', p, b]); return answers[`PUT ${p}`]; },
            post: async (p, b) => { seen.calls.push(['POST', p, b]); return answers[`POST ${p}`]; },
        },
    };
    vm.createContext(context);
    for (const f of ['utils.js', 'hint.js', 'automatic_emails.js']) {
        vm.runInContext(fs.readFileSync(path.join(JS, f), 'utf8'), context);
    }
    vm.runInContext('this.ListView = ListView;', context);
    context.toast = (text, kind) => seen.toasts.push([text, kind]);
    context.askConfirm = async (q) => { seen.asked.push(q); return yes; };
    return { A: context.window.AutomaticEmails, context, seen, el };
}

const kind = (over) => ({
    kind: 'reminders', label: 'Payment reminders', state: 'on', paused: false, why: null, feature_on: true,
    by_itself: true, schedule: 'Once a day.', applies_to: 12, ready: 10, left_out: 2,
    last_ran: '2026-12-25', next_due: '2026-12-26', ...over,
});
const statements = (over) => kind({ kind: 'statements', label: 'Monthly statements', by_itself: false, next_due: null, last_ran: null, ...over });

test('each kind is a row: state, schedule, counts, dates, pause and its settings', async () => {
    const { A } = load({ answers: { '/automatic-emails': { kinds: [kind(), statements({ state: 'paused', paused: true, why: 'paused here for the whole company' })] } } });
    const html = await A.render();
    assert.match(html, /<h2>Automatic Emails /);
    assert.match(html, /id="auto-email-kinds-view"/, 'the shared list draws it');
    assert.match(html, /badge-applied">On</);
    assert.match(html, /badge-pending">Paused<\/span><div[^>]*>Paused here for the whole company/);
    assert.match(html, /Once a day\./);
    assert.match(html, /10 would be sent now, 2 not/);
    assert.match(html, /Dec 25, 2026/);
    assert.match(html, /Dec 26, 2026/);
    assert.match(html, /Never/);
    assert.match(html, /When someone sends them/);
    assert.match(html, /href="#\/automatic-emails\/statements"/);
    assert.match(html, /setPaused\('reminders', true, this\)">Pause</);
    assert.match(html, /setPaused\('statements', false, this\)">Resume</);
    assert.match(html, /href="#\/collections"/);
    // the pause is an administrator's
    for (const b of html.match(/<button[^>]*auto-email-pause-[^>]*>/g)) assert.match(b, /data-admin data-write/);
});

test('an area turned off says why and links to the switch', () => {
    const { A } = load();
    const html = A._kindRow(kind({ state: 'off', feature_on: false, why: 'Email Reminders is turned off under <Features>', next_due: null }));
    assert.match(html, /badge-cancelled">Off<\/span><div[^>]*>Email Reminders is turned off under &lt;Features&gt;/);
    assert.match(html, /settings-h-features/);
    // letters are sent from Reports, which the switch leaves alone
    assert.match(A._settingsLink(kind({ kind: 'letters', label: 'Collection letters', feature_on: false })), /#\/reports\/ar-aging/);
});

test('a pause is saved, the settings copy follows and the row is drawn again', async () => {
    const paused = kind({ state: 'paused', paused: true, next_due: null });
    const { A, seen, el } = load({ answers: { 'PUT /automatic-emails/reminders': paused, '/automatic-emails': { kinds: [paused] } } });
    el('auto-email-host'); el('auto-email-pause-reminders');
    await A.setPaused('reminders', true, null);
    assert.equal(JSON.stringify(seen.calls[0]), JSON.stringify(['PUT', '/automatic-emails/reminders', { paused: true }]));
    assert.equal(seen.refreshed, 1);
    assert.match(el('auto-email-host').innerHTML, />Resume</);
    assert.match(seen.toasts[0][0], /Payment reminders paused\./);
    assert.equal(seen.focused, 'auto-email-pause-reminders');
});

const WHO = {
    kind: statements(),
    items: [
        { customer_id: 1, customer_name: 'Ada <Co>', to: 'ada@example.com', cc: ['desk@example.com'], monthly_statement: true, applies: true, will_send: true, reason: null, last_sent: '2026-11-02' },
        { customer_id: 2, customer_name: 'Bo', to: null, cc: [], monthly_statement: true, applies: true, will_send: false, reason: 'no email address on file', last_sent: null },
        { customer_id: 3, customer_name: 'Cy', to: 'cy@example.com', cc: [], monthly_statement: false, applies: false, will_send: false, reason: 'Send a monthly statement is not ticked', last_sent: null },
    ],
};

test('who gets statements: addresses, why not, and a tick on every row', async () => {
    const { A } = load({ answers: { '/automatic-emails/statements/customers': WHO } });
    const html = await A.renderKind('statements');
    assert.match(html, /Ada &lt;Co&gt;/);
    assert.match(html, /ada@example\.com<div[^>]*>CC desk@example\.com/);
    assert.match(html, /Would be sent/);
    assert.match(html, /Not sent: no email address on file/);
    assert.match(html, /Not sent: Send a monthly statement is not ticked/);
    const ticks = html.match(/<input[^>]*auto-email-tick[^>]*>/g);
    assert.equal(ticks.length, 3);
    for (const t of ticks) assert.match(t, /data-write/);
    assert.match(html, /<div class="toolbar"[^>]*data-write>/);
    assert.match(html, /Turn monthly statement on/);
    assert.match(html, /<option value="off">Monthly statement off/);
});

test('reminders have no ticks, and an unknown kind is no page', async () => {
    const { A } = load({ answers: { '/automatic-emails/reminders/customers': { kind: kind(), items: [
        { customer_id: 5, customer_name: 'Di', to: 'di@example.com', cc: [], applies: true, will_send: true, reason: null, invoices: 2, days_overdue: 9 }] } } });
    const html = await A.renderKind('reminders');
    assert.ok(!html.includes('auto-email-tick') && !html.includes('Turn monthly statement'));
    assert.match(html, /<td class="amount">2<\/td><td class="amount">9<\/td>/);
    assert.match(await A.renderKind('constructor'), /Page not found/);
});

test('the ticked customers change together, after a question', async () => {
    const answers = {
        '/automatic-emails/statements/customers': WHO,
        'POST /automatic-emails/statements/customers': { changed: 1, monthly_statement: true },
    };
    const { A, seen, el } = load({ answers });
    await A.renderKind('statements');
    el('auto-email-count'); el('auto-email-who');
    await A.setStatements(true);
    assert.equal(seen.asked.length, 0, 'nothing ticked, nothing asked');
    A.tick(1, true); A.tick(3, true);
    assert.equal(el('auto-email-count').textContent, '2 ticked');
    await A.setStatements(true);
    assert.equal(seen.asked[0], 'Turn the monthly statement on for 2 customers? No email is sent now.');
    const post = seen.calls.find(c => c[0] === 'POST');
    assert.equal(JSON.stringify(post[2]), JSON.stringify({ customer_ids: [1, 3], monthly_statement: true }));
    assert.equal(seen.toasts[0][0], 'Monthly statement turned on for 1 customer. 1 already was.');
    assert.equal(A._ticked.size, 0);

    const no = load({ answers, yes: false });
    await no.A.renderKind('statements');
    no.A._ticked.add(1);
    await no.A.setStatements(false);
    assert.ok(!no.seen.calls.some(c => c[0] === 'POST'));
});

test('a row the filter took away is no longer ticked', async () => {
    const { A, context, el } = load({ answers: { '/automatic-emails/statements/customers': WHO } });
    await A.renderKind('statements');
    el('auto-email-count');
    A.tickAll(true);
    assert.equal(A._ticked.size, 3);
    context.ListView.setFilter('auto-email-statements', 'off');
    A._syncTicks();
    assert.deepEqual([...A._ticked], [3]);
});

test('a paused kind says so beside its own settings, and only then', () => {
    const { A } = load({ settings: { auto_email_pause_reminders: 'true' } });
    assert.match(A.noticeHtml('reminders'), /Payment reminders are paused for the whole company\./);
    assert.match(A.besideBox('reminders'), /paused for the whole company/);
    assert.equal(A.noticeHtml('statements'), '');
    assert.equal(A.besideBox('letters'), '');
    assert.match(A.noticeHtml('letters', { auto_email_pause_letters: 'true' }), /Collection letters are paused/);
    // each of those pages asks
    const src = f => fs.readFileSync(path.join(JS, f), 'utf8');
    assert.match(src('settings.js'), /AutomaticEmails\.noticeHtml\('reminders', s\)/);
    assert.match(src('collections.js'), /noticeHtml\('reminders'\) \+ AutomaticEmails\.noticeHtml\('statements'\)/);
    assert.match(src('reports.js'), /AutomaticEmails\.noticeHtml\('letters'\)/);
    assert.match(src('customers.js'), /_paused\('statements'\)/);
});
