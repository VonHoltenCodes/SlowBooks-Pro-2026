// The bank rule form's Vendor box takes a new vendor (#1221): "+ New Vendor"
// and its name box (VendorQuickAdd, as on a bill), filled in from a To
// review line's Name when that is no vendor's; Save makes the vendor first,
// then the rule with it; a sign-in that can't add a vendor is not offered it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

const VENDORS = [{ id: 5, name: 'Harbor Light Bakery', is_active: true }];

// A select, its name box and the box around it, as the form draws them.
function fakeSelect(html) {
    const options = [...html.matchAll(/<option value="([^"]*)"[^>]*>([^<]*)<\/option>/g)]
        .map(m => ({ value: m[1], textContent: m[2] }));
    return {
        value: '',
        options,
        querySelector(q) {
            const m = /option\[value="([^"]*)"\]/.exec(q);
            return m ? options.find(o => o.value === m[1]) || null : null;
        },
        insertAdjacentHTML(_where, more) { options.push(...fakeSelect(more).options); },
        dispatchEvent() {},
    };
}

function load({ locked = false, vendorPost } = {}) {
    const calls = { toast: [], post: [], modal: null, after: [], focused: [] };
    const els = {};
    const context = {
        window: {},
        console,
        document: {
            getElementById: (id) => els[id] || null,
            querySelector: (sel) => (sel.startsWith('#') ? els[sel.slice(1)] || null : null),
        },
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        T: (s) => s,
        accountLabel: (a) => a.name,
        customerLabel: (c) => c.name,
        AccountQuickAdd: { picker: (html) => html, register: () => {} },
        App: { isLocked: () => locked, navigate: () => {}, refresh: () => {} },
        toast: (msg, kind) => { calls.toast.push([msg, kind]); },
        closeModal: () => {},
        openModal: (title, html) => {
            calls.modal = html;
            const at = html.indexOf('<select id="bank-rule-vendor"');
            els['bank-rule-vendor'] = fakeSelect(html.slice(at, html.indexOf('</select>', at) + 9));
            if (html.includes('id="bank-rule-vendor-new"')) {
                els['bank-rule-vendor-new'] = { style: { display: 'none' } };
                els['bank-rule-vendor-new-name'] = { value: '', focus() { calls.focused.push('name'); } };
            }
        },
        API: {
            get: async (url) => (url === '/vendors' ? VENDORS : []),
            post: async (url, body) => {
                calls.post.push([url, body]);
                if (url === '/vendors') return vendorPost(body);
                if (url === '/bank-rules' && context.ruleFails) {
                    throw new Error('Pick a category account or a vendor for the rule');
                }
                return { id: 1, ...body };
            },
        },
    };
    vm.createContext(context);
    vm.runInContext(JS('utils.js').match(/function \$\(sel[^\n]*\n/)[0], context);
    vm.runInContext(JS('hint.js'), context);
    vm.runInContext(JS('vendors.js') + '\nthis.VendorQuickAdd = VendorQuickAdd;', context);
    vm.runInContext(JS('bank_rules.js') + '\nthis.BankRulesPage = BankRulesPage;', context);
    const form = {
        querySelector: (sel) => (sel.startsWith('#') ? els[sel.slice(1)] || null : null),
    };
    context.FormData = class {
        constructor() {
            this._d = {
                name: 'ACME', pattern: 'ACME SUPPLY', rule_type: 'contains', account_id: '',
                vendor_id: els['bank-rule-vendor'].value, customer_id: '', memo: '',
                priority: '0', is_active: 'true',
            };
        }
        entries() { return Object.entries(this._d); }
    };
    const submit = () => context.BankRulesPage.save({ preventDefault() {}, target: form }, null);
    return { BR: context.BankRulesPage, ctx: context, calls, els, submit };
}

const fromLine = (calls, extra = {}) => ({
    name: 'SQ *ACME SUPPLY #4471', pattern: 'SQ \\*ACME SUPPLY #4471', from: 'a statement line',
    afterSave: async (r) => { calls.after.push(r); }, ...extra,
});

test('the Vendor box offers + New Vendor and its name box, labelled as on a bill', async () => {
    const { BR, calls } = load();
    await BR.showForm();
    const html = calls.modal;
    assert.match(html, /<select id="bank-rule-vendor" name="vendor_id" aria-describedby="bank-rule-vendor-hint" onchange="BankRulesPage\.vendorPicked\(\)"><option value="">-- None --<\/option><option value="__new__" data-explicit>\+ New Vendor<\/option><option value="5"/);
    assert.match(html, /<input id="bank-rule-vendor-new-name" placeholder="Name \*" aria-label="Vendor name" aria-required="true"/);
    assert.match(html, /<label for="bank-rule-vendor">Vendor /);
    // the panel sits in the Vendor box's own group, before the Customer one
    assert.ok(html.indexOf('id="bank-rule-vendor-new"') < html.indexOf('<label for="bank-rule-customer">'));
});

test('a line whose Name is no vendor opens on + New Vendor with the name filled in', async () => {
    const { BR, calls, els } = load();
    await BR.showForm(null, fromLine(calls, { new_vendor: ' Acme Supply ' }));
    assert.equal(els['bank-rule-vendor'].value, '__new__');
    assert.equal(els['bank-rule-vendor-new-name'].value, 'Acme Supply');
    assert.equal(els['bank-rule-vendor-new'].style.display, 'block');
    assert.deepEqual(calls.focused, [], 'the keyboard is left where the dialog puts it');
    assert.doesNotMatch(calls.modal, /new_vendor/);
});

test('a line naming a vendor keeps that vendor picked, as before', async () => {
    const { BR, calls, els } = load();
    await BR.showForm(null, fromLine(calls, { vendor_id: 5, new_vendor: '' }));
    assert.match(calls.modal, /<option value="5" selected>Harbor Light Bakery<\/option>/);
    assert.notEqual(els['bank-rule-vendor'].value, '__new__');
    assert.equal(els['bank-rule-vendor-new-name'].value, '');
});

test('a read-only or accountant sign-in is not offered a new vendor', async () => {
    const { BR, calls, els } = load({ locked: true });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    assert.doesNotMatch(calls.modal, /New Vendor|bank-rule-vendor-new|VendorQuickAdd/);
    assert.match(calls.modal, /<select id="bank-rule-vendor" name="vendor_id" aria-describedby="bank-rule-vendor-hint"><option value="">-- None --<\/option><option value="5"/);
    assert.equal(els['bank-rule-vendor'].value, '');
});

test('Save makes the vendor first, then the rule with it', async () => {
    const { BR, calls, els, submit } = load({ vendorPost: (b) => ({ id: 77, name: b.name }) });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    await submit();
    assert.deepEqual(calls.post.map(p => p[0]), ['/vendors', '/bank-rules']);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.post[0][1])), { name: 'Acme Supply' });
    assert.equal(calls.post[1][1].vendor_id, 77);
    assert.deepEqual(calls.toast.at(-1), ['Rule created; vendor "Acme Supply" added', undefined]);
    assert.equal(els['bank-rule-vendor'].value, 77);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.after)), [{ vendor: { id: 77, name: 'Acme Supply', added: true } }]);
});

test('a near match to an active vendor is used, as on a bill', async () => {
    const dupe = () => {
        const err = new Error('A similarly-named vendor already exists.');
        err.status = 409;
        err.detail = { duplicates: [{ id: 5, name: 'Harbor Light Bakery' }] };
        throw err;
    };
    const { BR, calls, submit } = load({ vendorPost: dupe });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Harbor Lite Bakery' }));
    await submit();
    assert.equal(calls.post[1][1].vendor_id, 5);
    assert.deepEqual(calls.toast.map(t => t[0]), ['Using existing vendor "Harbor Light Bakery"', 'Rule created']);
    assert.equal(calls.after[0].vendor.added, false);
});

test('a vendor that cannot be made saves no rule, and says why', async () => {
    const { BR, calls, els, submit } = load({ vendorPost: () => { throw new Error('Vendor name is too long'); } });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    await submit();
    assert.deepEqual(calls.post.map(p => p[0]), ['/vendors']);
    assert.deepEqual(calls.toast.at(-1), ['The rule was not saved: the vendor could not be added. Vendor name is too long.', 'error']);
    assert.equal(els['bank-rule-vendor'].value, '__new__');
    assert.deepEqual(calls.after, []);
});

test('a blank name saves nothing', async () => {
    const { BR, calls, els, submit } = load({ vendorPost: () => assert.fail('no vendor is posted') });
    await BR.showForm();
    els['bank-rule-vendor'].value = '__new__';
    await submit();
    assert.deepEqual(calls.post, []);
    assert.deepEqual(calls.toast.at(-1), ['The rule was not saved: enter a name for the new vendor.', 'error']);
});

test('a rule refused after the vendor was made says so, with the vendor kept picked', async () => {
    const { BR, ctx, calls, els, submit } = load({ vendorPost: (b) => ({ id: 78, name: b.name }) });
    ctx.ruleFails = true;
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    await submit();
    assert.deepEqual(calls.toast.at(-1), ['Vendor "Acme Supply" was added, but the rule was not saved: Pick a category account or a vendor for the rule', 'error']);
    assert.equal(els['bank-rule-vendor'].value, 78);
    assert.equal(els['bank-rule-vendor-new'].style.display, 'none');
    assert.deepEqual(calls.after, []);
    // saved again, the vendor is not made twice
    ctx.ruleFails = false;
    await submit();
    assert.deepEqual(calls.post.map(p => p[0]), ['/vendors', '/bank-rules', '/bank-rules']);
    assert.equal(calls.post[2][1].vendor_id, 78);
});

test('Rule… on a line hands its unknown Name over, and keeps the vendor made as the line pick', async () => {
    const src = JS('banking.js');
    const rule = src.slice(src.indexOf('async ruleFromLine('), src.indexOf('setCategory(lineId, sel)'));
    assert.match(rule, /new_vendor: picks\.payee \|\| '',/);
    assert.match(rule, /if \(vendor && picks\.payee\) await BankingPage\._keepNewVendor\(lineId, vendor\);/);
    // before the rules run over the queue and the register is drawn again
    // (on the line's own account, #1577)
    assert.ok(rule.indexOf("/bank-rules/apply") > 0);
    assert.ok(rule.indexOf('_keepNewVendor(lineId') < rule.indexOf("/bank-rules/apply"));
    assert.match(rule, /box\.value = vendor\.name;\n\s+await BankingPage\.setPicks\(lineId\);/);
});

// A close match: "Acme Supply" typed, "Acme Supplies" already in the books.
const closeMatch = () => {
    const err = new Error('A similarly-named vendor already exists.');
    err.status = 409;
    err.detail = { duplicates: [{ id: 9, name: 'Acme Supplies' }] };
    throw err;
};

test('a vendor made with the panel\'s own Save goes to the line on Create Rule', async () => {
    const { BR, ctx, calls, els, submit } = load({ vendorPost: closeMatch });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    await ctx.VendorQuickAdd.save('bank-rule-vendor');
    assert.equal(els['bank-rule-vendor'].value, 9);
    await submit();
    assert.deepEqual(calls.post.map(p => p[0]), ['/vendors', '/bank-rules']);
    assert.equal(calls.post[1][1].vendor_id, 9);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.after)), [{ vendor: { id: 9, name: 'Acme Supplies', added: false } }]);
});

test('a rule refused, then saved, still hands the vendor made to the line', async () => {
    const { BR, ctx, calls, submit } = load({ vendorPost: closeMatch });
    ctx.ruleFails = true;
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    await submit();
    assert.deepEqual(calls.after, []);
    ctx.ruleFails = false;
    await submit();
    assert.deepEqual(calls.post.map(p => p[0]), ['/vendors', '/bank-rules', '/bank-rules']);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.after)), [{ vendor: { id: 9, name: 'Acme Supplies', added: false } }]);
});

test('a vendor picked from the list is no vendor the form made', async () => {
    const { BR, calls, els, submit } = load({ vendorPost: () => assert.fail('no vendor is posted') });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    els['bank-rule-vendor'].value = '5';
    await submit();
    assert.deepEqual(JSON.parse(JSON.stringify(calls.after)), [{ vendor: null }]);
});

test('a made vendor from an earlier form is forgotten when the form opens again', async () => {
    const { BR, ctx, calls, els, submit } = load({ vendorPost: (b) => ({ id: 77, name: b.name }) });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    await ctx.VendorQuickAdd.save('bank-rule-vendor');
    await BR.showForm(null, fromLine(calls));
    els['bank-rule-vendor'].insertAdjacentHTML('beforeend', '<option value="77">Acme Supply</option>');
    els['bank-rule-vendor'].value = '77';
    await submit();
    assert.deepEqual(JSON.parse(JSON.stringify(calls.after)), [{ vendor: null }]);
});

test('a second save while the first is still out posts nothing more', async () => {
    let release;
    const gate = new Promise(r => { release = r; });
    const { BR, calls, submit } = load({ vendorPost: async (b) => { await gate; return { id: 77, name: b.name }; } });
    await BR.showForm(null, fromLine(calls, { new_vendor: 'Acme Supply' }));
    const first = submit();
    const second = submit();
    release();
    await Promise.all([first, second]);
    assert.deepEqual(calls.post.map(p => p[0]), ['/vendors', '/bank-rules']);
    // and the form takes a save again once it is done
    assert.equal(BR._saving, false);
});

test('choosing + New Vendor shows the name box and leaves the keyboard on the Vendor box', async () => {
    const { BR, calls, els } = load();
    await BR.showForm();
    els['bank-rule-vendor'].value = '__new__';
    BR.vendorPicked();
    assert.equal(els['bank-rule-vendor-new'].style.display, 'block');
    assert.deepEqual(calls.focused, []);
    els['bank-rule-vendor'].value = '5';
    BR.vendorPicked();
    assert.equal(els['bank-rule-vendor-new'].style.display, 'none');
});
