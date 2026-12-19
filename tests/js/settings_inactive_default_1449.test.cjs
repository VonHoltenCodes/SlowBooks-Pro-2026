// Settings: a default account made inactive since it was chosen (#1449).
// Save sends it back with the rest of the page; the server keeps it as it
// was, saves the other settings and answers with a sentence saying the
// default needs a new choice. The page shows that sentence, as a toast that
// stays as long as a refusal's, after "Settings saved". The server side is
// tests/test_pay_from_account_setting_1423.py and
// tests/test_deposit_account_settings.py.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const NOTE = 'Default pay-from account: Savings is inactive, so it was left as it was. Choose another account, or None.';

function fixture(answer) {
    const toasts = [];
    const writes = [];
    const context = {
        API: { get: async () => ({}), put: async (url, data) => { writes.push({ url, data }); return answer; } },
        setTimeout() {}, T: value => value, Terms: { text: value => value, isNonprofit: () => false, isConstruction: () => false },
        escapeHtml: value => String(value ?? ''),
        toast(message, type) { toasts.push([message, type || 'success']); },
        document: { getElementById: () => null },
        FormData: class {
            constructor(form) { this.form = form; }
            entries() { return Object.entries(this.form.fields); }
        },
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/payment_terms.js'), 'utf8'), context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/hint.js'), 'utf8'), context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/settings.js'), 'utf8') + '\nthis.page = SettingsPage;', context);
    // what Save does after the answer that this fake page has no part for
    context.page._afterFeaturesSaved = () => {};
    context.page.loadUnreadableSecrets = () => {};
    context.page.showClosingState = () => {};
    return { page: context.page, toasts, writes };
}

const form = { fields: { invoice_notes: 'Thank you', default_pay_from_account_id: '2' }, querySelector: () => null };

test('a default left as it was is named after Settings saved, as a lasting toast', async () => {
    const f = fixture({ account_notes: [NOTE] });
    await f.page.save({ preventDefault() {}, target: form });
    assert.equal(f.writes[0].data.default_pay_from_account_id, '2');
    assert.deepEqual(f.toasts, [['Settings saved', 'success'], [NOTE, 'error']]);
});

test('a save with no default left as it was says only Settings saved', async () => {
    const f = fixture({});
    await f.page.save({ preventDefault() {}, target: form });
    assert.deepEqual(f.toasts, [['Settings saved', 'success']]);
});
