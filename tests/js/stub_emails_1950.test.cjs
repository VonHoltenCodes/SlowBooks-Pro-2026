// Email pay stubs (#1950): the dialog's own logic, and the employee form's
// pay stub password field. The server side is tests/test_email_stubs_1950.py.
// Every name and address is made up; a password is made per run and never
// written here.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(STATIC, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load({ admin = true, payroll = true, api = {} } = {}) {
    const calls = [];
    const opened = [];
    const toasts = [];
    const store = {};
    const ctx = {
        console, escapeHtml: esc,
        formatDate: d => `<${d}>`,
        formatDateTime: d => `at ${d}`,
        toast: (m, t) => toasts.push([m, t || 'success']),
        askConfirm: async () => true,
        closeModal: () => {},
        openModal: (title, html) => opened.push({ title, html }),
        hint: () => '', hintList: () => '',
        T: w => w,
        Terms: { text: w => w },
        App: { isAdmin: () => admin, featureOn: k => (k === 'payroll' ? payroll : true) },
        PayrollPage: {},
        sessionStorage: { getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; } },
        document: { getElementById: () => null },
        API: {
            get: async p => { calls.push(['GET', p]); return api.get ? api.get(p) : {}; },
            post: async (p, b) => { calls.push(['POST', p, b]); return api.post ? api.post(p, b) : {}; },
            put: async (p, b) => { calls.push(['PUT', p, b]); return api.put ? api.put(p, b) : {}; },
            del: async p => { calls.push(['DELETE', p]); return {}; },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(`${read('employees.js')};${read('stub_emails.js')};this.S = StubEmails;this.E = EmployeesPage;`, ctx);
    return { S: ctx.S, E: ctx.E, calls, opened, toasts, store };
}
const plain = x => JSON.parse(JSON.stringify(x));

const RULES = { default: 'The first four letters, then the last four digits.', default_details: 'Only letters count.', own: 'Own.', employee_hint: '' };
const item = (over = {}) => ({
    stub_id: 11, employee_id: 1, employee_name: 'Pat <Worker>', to: 'pat@example.com', password_rule: 'default',
    will_send: true, already_sent: false, reason: null, status: null, sent_at: null, error: null, sent_to: null, ...over,
});
const view = (over = {}) => ({
    pay_run_id: 5, pay_date: '2026-10-02', processed: true, paused: false, email_set_up: true, rules: RULES,
    days_before: 1, default_send_on: '2026-10-01', schedule: null, items: [item()], ...over,
});

test('the dialog says the rule, and for each employee which password applies', () => {
    const { S } = load();
    const html = S._html(view({ items: [item(), item({ stub_id: 12, employee_name: 'Sam Rivera', password_rule: 'own' })] }), null);
    assert.match(html, /The password:<\/strong> The first four letters, then the last four digits\. Only letters count\./);
    assert.match(html, /a password set for them uses that one instead/);
    assert.match(html, /Pat &lt;Worker&gt;/);
    assert.doesNotMatch(html, /<Worker>/);
    assert.match(html, /<td>Name and last four<\/td>/);
    assert.match(html, /<td>Own password<\/td>/);
    assert.match(html, /Send now \(2\)/);
    assert.match(html, /value="2026-10-01"/);
    assert.match(html, /the day before the pay date/);
    assert.match(html, /sends when it is next opened/);
});

test('who is left out is said with the reason, and is not counted in Send now', () => {
    const { S } = load();
    const html = S._html(view({ items: [
        item(),
        item({ stub_id: 12, employee_name: 'Noah Mail', to: null, will_send: false, reason: 'no email address on the employee record' }),
    ] }), null);
    assert.match(html, /Left out: no email address on the employee record/);
    assert.match(html, /<td>—<\/td>/);
    assert.match(html, /Send now \(1\)/);
});

test('a sent stub says when and where, and only it has Send again', () => {
    const { S } = load();
    const html = S._html(view({ items: [
        item({ will_send: false, already_sent: true, status: 'sent', sent_at: '2026-10-01T09:00:00', sent_to: 'pat@example.com' }),
        item({ stub_id: 12, employee_name: 'Lee Park', status: 'failed', error: 'The email could not be sent.' }),
    ] }), { sent: 1, failed: 1, skipped: 0, already_sent: 0, taken: 0, held: 0 });
    assert.match(html, /Sent at 2026-10-01T09:00:00 to pat@example\.com/);
    assert.equal((html.match(/>Send again</g) || []).length, 1);
    assert.match(html, /StubEmails\.sendAgain\(11\)/);
    assert.match(html, /Not sent: The email could not be sent\. Send now tries again\./);
    assert.match(html, /role="status"[^>]*><p[^>]*><strong>1 sent, 1 failed\.</);
});

test('nothing to send, paused or email not set up: Send now is off and the dialog says why', () => {
    const { S } = load();
    const off = h => /id="stub-email-send" disabled/.test(h);
    assert.ok(off(S._html(view({ items: [item({ will_send: false, already_sent: true, status: 'sent' })] }), null)));
    const paused = S._html(view({ paused: true }), null);
    assert.ok(off(paused));
    assert.match(paused, /Pay stub emails are paused under Settings → Payroll and checks → Pay Stub Emails/);
    const noMail = S._html(view({ email_set_up: false }), null);
    assert.ok(off(noMail));
    assert.match(noMail, /Outgoing email is not set up yet/);
    assert.ok(!off(S._html(view(), null)));
});

test('a scheduled run shows its day, and can be changed or canceled', () => {
    const { S } = load();
    const html = S._html(view({ schedule: { send_on: '2026-09-30', status: 'scheduled', note: null } }), null);
    assert.match(html, /Scheduled for &lt;2026-09-30&gt;\./);
    assert.match(html, /value="2026-09-30"/);
    assert.match(html, />Change the day</);
    assert.match(html, />Cancel the scheduled send</);
    const missed = S._html(view({ schedule: { send_on: '2026-09-30', status: 'missed', note: 'Use Send now.' } }), null);
    assert.match(missed, /did not run\. Use Send now\./);
    assert.match(missed, />Schedule</);
    assert.match(S._html(view({ days_before: 0 }), null), /The day offered is the pay date /);
    assert.match(S._html(view({ days_before: 3 }), null), /3 days before the pay date/);
});

test('the result of a send is said in words', () => {
    const { S } = load();
    assert.equal(S._summaryWords({ sent: 2, failed: 0, skipped: 1, already_sent: 3 }), '2 sent, 1 left out, 3 already sent.');
    assert.equal(S._summaryWords({ sent: 0 }), 'Nothing to send.');
    assert.equal(S._summaryWords({ sent: 1, held: 1, stopped: 'Paused.', test_mode_note: 'Test mode.' }), '1 sent, 1 held. Paused. Test mode.');
});

test('Send now posts once to the run, then shows the list again with the result', async () => {
    const res = { sent: 1, failed: 0, skipped: 0, already_sent: 0, taken: 0, held: 0 };
    const { S, calls, opened, toasts } = load({ api: { get: () => view(), post: () => res } });
    await S.open(5);
    assert.match(opened[0].title, /Email pay stubs: pay date <2026-10-02>/);
    await S.send();
    assert.deepEqual(plain(calls.filter(c => c[0] === 'POST')), [['POST', '/payroll/5/stub-emails/send', {}]]);
    assert.equal(opened.length, 2);
    assert.match(opened[1].html, /1 sent\./);
    assert.deepEqual(toasts[0], ['1 sent.', 'success']);
});

test('Send again asks first, and names the one stub', async () => {
    const sent = item({ will_send: false, already_sent: true, status: 'sent', sent_to: 'pat@example.com' });
    const { S, calls } = load({ api: { get: () => view({ items: [sent] }), post: () => ({ sent: 1 }) } });
    await S.open(5);
    await S.sendAgain(11);
    assert.deepEqual(plain(calls.filter(c => c[0] === 'POST')), [['POST', '/payroll/5/stub-emails/send', { again: true, stub_ids: [11] }]]);
});

test('the window asks for due pay stubs once a session, and only for an administrator with payroll on', async () => {
    const admin = load({ api: { post: () => ({ ran: true, runs: [{ sent: 2 }, { status: 'missed' }] }) } });
    admin.S.checkDue();
    await new Promise(r => setImmediate(r));
    admin.S.checkDue();
    assert.deepEqual(admin.calls.map(c => [c[0], c[1]]), [['POST', '/payroll/stub-emails/run-due']]);
    assert.deepEqual(admin.toasts, [['Emailed 2 scheduled pay stubs', 'success']]);
    for (const who of [{ admin: false }, { payroll: false }]) {
        const other = load(who);
        other.S.checkDue();
        assert.equal(other.calls.length, 0);
    }
});

test('the Payroll page says what waits, what did not run and who was left unsent', async () => {
    const { S } = load({ api: { get: () => ({ paused: false,
        scheduled: [{ pay_run_id: 5, send_on: '2026-10-01', status: 'scheduled' }, { pay_run_id: 4, send_on: '2026-09-01', status: 'missed', note: 'Use <Send now>.' }],
        unsent: [{ pay_run_id: 3, count: 2 }] }) } });
    const html = await S.pageNote();
    assert.match(html, /scheduled to be emailed on &lt;2026-10-01&gt;/);
    assert.match(html, /did not run\. Use &lt;Send now&gt;\./);
    assert.match(html, /2 pay stubs were not emailed/);
    assert.match(html, /StubEmails\.open\(3\)/);
    assert.equal(await load({ api: { get: () => ({ scheduled: [], unsent: [] }) } }).S.pageNote(), '');
    assert.equal(await load({ api: { get: () => { throw new Error('403'); } } }).S.pageNote(), '');
});

test('the employee form shows the field to an administrator only, and never a password', () => {
    const { E } = load();
    const usual = E._stubPasswordFieldHtml({ stub_password_mode: 'default', has_stub_password: false });
    assert.match(usual, /<option value="default" selected>/);
    assert.match(usual, /name="stub_password" type="password" autocomplete="new-password"/);
    assert.match(usual, /hidden\s+placeholder="8 to 64/);
    assert.doesNotMatch(usual, /value="[^"]+" *name="stub_password"|name="stub_password"[^>]*value=/);
    const own = E._stubPasswordFieldHtml({ stub_password_mode: 'own', has_stub_password: true });
    assert.match(own, /<option value="own" selected>/);
    assert.match(own, /placeholder="On file\. Type a new one to replace it"/);
    assert.doesNotMatch(own, /name="stub_password"[^>]*hidden/);
    assert.equal(load({ admin: false }).E._stubPasswordFieldHtml({}), '');
    assert.equal(load({ payroll: false }).E._stubPasswordFieldHtml({}), '');
});

test('the form sends the rule only when it changed, and a password only when typed', () => {
    const { E } = load();
    const word = crypto.randomBytes(9).toString('base64url');
    const take = (data, emp) => { E._stubPasswordFields(data, emp); return plain(data); };
    assert.deepEqual(take({ a: 1, stub_password_mode: 'default', stub_password: '' }, { stub_password_mode: 'default' }), { a: 1 });
    assert.deepEqual(take({ stub_password_mode: 'own', stub_password: word }, { stub_password_mode: 'default' }), { stub_password_mode: 'own', stub_password: word });
    assert.deepEqual(take({ stub_password_mode: 'own', stub_password: '' }, { stub_password_mode: 'own' }), {});
    assert.deepEqual(take({ stub_password_mode: 'own', stub_password: word }, { stub_password_mode: 'own' }), { stub_password: word });
    assert.deepEqual(take({ stub_password_mode: 'default', stub_password: word }, { stub_password_mode: 'own' }), { stub_password_mode: 'default' });
    // the field was not drawn (not an administrator): nothing is sent
    assert.deepEqual(take({ a: 1 }, { stub_password_mode: 'own' }), { a: 1 });
});
