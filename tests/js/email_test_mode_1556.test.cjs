// Test mode for outgoing email (#1556): while "Send all email to a test
// address" is on, every place that sends says where the email will go
// before the send (a dialog's marked form, a confirm question), and the
// answer to a batch says where they went. EmailTestMode (utils.js) reads
// the shell's copy of the settings.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load(settings) {
    const context = {
        window: {}, App: { settings }, document: { addEventListener() {} },
        Event: class { constructor(type) { this.type = type; } },
    };
    vm.createContext(context);
    const js = fs.readFileSync(path.join(JS, 'utils.js'), 'utf8');
    vm.runInContext(js + '\nthis.EmailTestMode = EmailTestMode;', context);
    return context.EmailTestMode;
}

const ON = { email_safe_mode_enabled: 'true', email_safe_mode_redirect_to: 'qa-inbox@example.com' };

test('off: nothing is said anywhere', () => {
    const M = load({ email_safe_mode_enabled: 'false', email_safe_mode_redirect_to: 'qa-inbox@example.com' });
    assert.equal(M.address(), null);
    assert.equal(M.text(), '');
    assert.equal(M.noticeHtml(), '');
    assert.equal(M.confirmText('Send 3?'), 'Send 3?');
    assert.equal(M.withResult('Sent 3.', {}), 'Sent 3.');
});

test('on: the notice names the test address, in the theme class, not a colour', () => {
    const M = load(ON);
    assert.equal(M.address(), 'qa-inbox@example.com');
    assert.equal(M.text(), 'Test mode is on: every email goes to qa-inbox@example.com, not to the recipient.');
    const html = M.noticeHtml();
    assert.ok(html.includes('class="email-test-mode-notice"'), html);
    assert.ok(html.includes('role="note"'), html);
    assert.ok(!/style=|#[0-9a-f]{3,6}\b/i.test(html), html);
    assert.equal(M.confirmText('Send 3?'), `Send 3?\n\n${M.text()}`);
});

test('on with no test address: says nothing will be sent', () => {
    const M = load({ email_safe_mode_enabled: 'TRUE', email_safe_mode_redirect_to: '  ' });
    assert.equal(M.address(), '');
    assert.equal(M.text(), 'Test mode is on with no test address: no email will be sent.');
});

test('settings handed over win over the shell copy (the Settings page after Save)', () => {
    const M = load({});
    assert.equal(M.text(), '');
    assert.ok(M.text(ON).includes('qa-inbox@example.com'));
});

test("a batch's answer says where the emails went", () => {
    const M = load(ON);
    const note = 'Test mode is on: these emails went to qa-inbox@example.com, not to the recipients.';
    assert.equal(M.withResult('Sent 3.', { test_mode_note: note }), `Sent 3. ${note}`);
});

test('a dialog marked data-sends-email gets the notice at its top', () => {
    const M = load(ON);
    const inserted = [];
    const form = { insertAdjacentHTML: (where, html) => inserted.push([where, html]) };
    const root = { querySelectorAll: (sel) => (sel === '[data-sends-email]' ? [form] : []) };
    M.mark(root);
    assert.deepEqual(inserted, [['afterbegin', M.noticeHtml()]]);
    // off: nothing is added
    const off = load({});
    inserted.length = 0;
    off.mark(root);
    assert.deepEqual(inserted, []);
});

test('every email dialog and question is marked', () => {
    const read = (f) => fs.readFileSync(path.join(JS, f), 'utf8');
    assert.ok(/InvoicesPage\.sendEmail\([^"]*\)" data-sends-email>/.test(read('invoices.js')));
    assert.ok(/EstimatesPage\.sendEmail\([^"]*\)" data-sends-email>/.test(read('estimates.js')));
    assert.ok(read('collections.js').includes('<div data-sends-email>${bodyHtml}</div>'));
    assert.ok(read('collections.js').includes('EmailTestMode.noticeHtml()'));
    const reports = read('reports.js');
    assert.equal((reports.match(/EmailTestMode\.confirmText\(ask\)/g) || []).length, 3);
    assert.ok(read('nonprofit.js').includes('EmailTestMode.confirmText(ask)'));
    assert.ok(read('utils.js').includes("EmailTestMode.mark($('#modal-body'))"));
});

test('the Settings page has no hard-coded test-mode colours', () => {
    const settings = fs.readFileSync(path.join(JS, 'settings.js'), 'utf8');
    for (const colour of ['#fff8db', '#d99b00', '#5c3d00']) assert.ok(!settings.includes(colour), colour);
    assert.ok(settings.includes('<label for="email-safe-mode-enabled">Send all email to a test address</label>'));
    assert.ok(settings.includes('<label for="email-safe-mode-redirect-to">Test address</label>'));
});
