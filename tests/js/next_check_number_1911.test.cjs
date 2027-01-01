// A bank account's next check number (#1911) on the account's form: the
// field is drawn for a bank account and hidden for any other type, follows
// the Type picker, and Save sends the number only when it moved. Real
// renders of app/static/js/app.js in a vm.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load(page = {}) {
    const ctx = {
        console, setTimeout, clearTimeout, Promise, JSON, FormData: page.FormData,
        window: { addEventListener() {}, dispatchEvent() {} },
        document: {
            addEventListener() {}, querySelectorAll: () => [], getElementById: () => null,
            querySelector: sel => (page.nodes || {})[sel] || null,
            title: '', body: { classList: { toggle() {} } },
        },
        location: { hash: '#/' },
        history: { state: null, pushState() {}, replaceState() {} },
        $: sel => (page.nodes || {})[sel] || null,
        $$: () => [],
        escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        hint: (text, name, id) => `<span class="hint-wrap" id="${id}">${text}</span>`,
        toast: () => {},
        closeModal: () => {},
        T: s => s,
        Terms: { init: () => {}, text: s => s, isNonprofit: () => false, isConstruction: () => false, isRealEstate: () => false },
        API: page.API || { get: async () => ({}) },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'app.js'), 'utf8') + '\nthis.App = App;', ctx);
    return ctx;
}

test('the field is drawn for a bank account with its number, and hidden for another type', () => {
    const { App } = load();
    const bank = App._accountNextCheckField({ detail_type: 'bank', next_check_number: '1051' });
    assert.match(bank, /<label for="account-next-check">Next check number/);
    assert.match(bank, /name="next_check_number"[^>]*data-was="1051"[^>]*value="1051"/);
    assert.match(bank, /inputmode="numeric" pattern="\\d\{1,9\}" maxlength="9"/);
    assert.match(bank, /aria-describedby="account-next-check-hint"/);
    assert.doesNotMatch(bank, /id="account-next-check-group" hidden/);
    const expense = App._accountNextCheckField({ detail_type: 'expense', next_check_number: null });
    assert.match(expense, /id="account-next-check-group" hidden/);
    assert.match(expense, /data-was="" value=""/);
});

test('the field follows the Type picker', () => {
    const group = { hidden: true };
    const picker = { value: 'bank', selectedOptions: [{ dataset: { accountType: 'asset' } }] };
    const { App } = load({ nodes: { '#account-next-check-group': group, 'select[name=detail_type]': picker } });
    App._accountTaxShown();
    assert.equal(group.hidden, false);
    picker.value = 'credit_card';
    App._accountTaxShown();
    assert.equal(group.hidden, true);
});

test('the number goes only when it moved, and only for a bank account', () => {
    const { App } = load();
    assert.equal(App._nextCheckToSend('2001', '1051', true), '2001');
    assert.equal(App._nextCheckToSend(' 2001 ', '1051', true), '2001');
    assert.equal(App._nextCheckToSend('1051', '1051', true), undefined);
    assert.equal(App._nextCheckToSend('', '1051', true), undefined);
    assert.equal(App._nextCheckToSend('2001', '', false), undefined);
    assert.equal(App._nextCheckToSend('1001', '', true), '1001');
});

function save(values, was) {
    const sent = [];
    class FakeFormData {
        constructor(form) { this.form = form; }
        entries() { return Object.entries(this.form.values); }
    }
    const ctx = load({
        FormData: FakeFormData,
        API: {
            get: async () => ({}),
            put: async (url, body) => { sent.push(['PUT', url, body]); return { id: 7 }; },
            post: async (url, body) => { sent.push(['POST', url, body]); return { id: 8 }; },
        },
    });
    ctx.App.navigate = () => {};
    ctx.App._saveAccountTax = async () => {};
    const form = {
        values,
        detail_type: { value: values.detail_type, dataset: { was: values.detail_type }, selectedOptions: [{ dataset: { accountType: 'asset' } }] },
        next_check_number: { value: values.next_check_number, dataset: { was } },
    };
    return ctx.App.saveAccount({ preventDefault() {}, target: form }, 7).then(() => sent);
}

test('Save sends a changed number with the account', async () => {
    const sent = await save({ name: 'Checking', detail_type: 'bank', next_check_number: '5001' }, '1051');
    assert.equal(sent.length, 1);
    assert.equal(sent[0][1], '/accounts/7');
    assert.equal(sent[0][2].next_check_number, '5001');
});

test('Save leaves an untouched number out, and any number on an account that is not a bank account', async () => {
    let sent = await save({ name: 'Checking', detail_type: 'bank', next_check_number: '1051' }, '1051');
    assert.equal('next_check_number' in sent[0][2], false);
    sent = await save({ name: 'Supplies', detail_type: 'expense', next_check_number: '77' }, '');
    assert.equal('next_check_number' in sent[0][2], false);
});
