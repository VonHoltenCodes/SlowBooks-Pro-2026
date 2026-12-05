// Save buttons (#1316): a form's main button reads "Save" and the thing
// saved, new or edited; Save & New on the forms entered in runs; Ctrl+Enter
// (⌘Return on a Mac) saves from any field and plain Enter never saves a
// record; a form whose main button is not "Save <Thing>" keeps plain Enter.
// SaveKeys and SaveAndNew are utils.js; the words are read off the pages.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = name => fs.readFileSync(path.join(JS, name), 'utf8');

function load({ mac = false, enterMoves = false } = {}) {
    const calls = [];
    const context = {
        calls,
        window: {},
        App: {
            settings: {},
            isMac: () => mac,
            _dialogUnder: null,
            matchRoute: () => ({ route: { document: false }, param: null }),
            parseHash: h => ({ path: h }),
            navigate: async (h) => { calls.push('navigate:' + h); },
        },
        location: { hash: '#/customers' },
        document: { addEventListener() {}, querySelectorAll: () => [] },
        Event: class { constructor(type) { this.type = type; } },
    };
    vm.createContext(context);
    vm.runInContext(read('utils.js')
        + '\nthis.SaveKeys = SaveKeys; this.SaveAndNew = SaveAndNew; this.DataEntryPrefs = DataEntryPrefs;'
        + '\ncloseModal = (o) => { calls.push("close:" + JSON.stringify(o || {})); };', context);
    context.DataEntryPrefs.enter_moves = enterMoves;
    return context;
}

const key = (over = {}) => ({
    key: 'Enter', ctrlKey: false, metaKey: false, altKey: false, shiftKey: false,
    isComposing: false, repeat: false, defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true; },
    ...over,
});

// A form with one field of the given tag, a main button (its words in
// `text`) and Save & New.
function form({ id = 'customer-form', tag = 'INPUT', type = 'text', disabled = false, attrs = {}, prompt = false,
    text = 'Save Customer', dataset = {} } = {}) {
    const sent = [];
    const main = { hasAttribute: a => a === 'aria-keyshortcuts' && false, disabled, closest: () => null, textContent: text };
    const more = { hasAttribute: a => a === 'data-save-new', disabled: false, closest: () => null, textContent: 'Save & New' };
    const f = {
        id, sent, dataset,
        matches: sel => sel.split(',').map(s => s.trim()).includes('#' + id),
        hasAttribute: a => prompt && a === 'data-enter-submits',
        querySelectorAll: () => [main, more],
        requestSubmit: (b) => sent.push(b === main ? 'main' : b === more ? 'more' : 'none'),
        contains: () => true,
    };
    const field = {
        tagName: tag, type, form: f, isContentEditable: false,
        getAttribute: a => (a in attrs ? attrs[a] : null),
        closest: sel => (sel === 'form' ? f : null),
    };
    return { f, field, main, more };
}

test('Ctrl+Enter is the save key; on a Mac ⌘Return is, and Ctrl+Return still saves', () => {
    const pc = load().SaveKeys;
    assert.equal(pc.isSaveKey(key({ ctrlKey: true })), true);
    assert.equal(pc.isSaveKey(key({ metaKey: true })), false);
    assert.equal(pc.isSaveKey(key()), false);
    assert.equal(pc.isSaveKey(key({ ctrlKey: true, shiftKey: true })), false);
    assert.equal(pc.isSaveKey(key({ ctrlKey: true, altKey: true })), false);
    assert.equal(pc.isSaveKey(key({ ctrlKey: true, key: 's' })), false);
    assert.deepEqual({ ...pc.shown() }, { text: 'Ctrl+Enter', aria: 'Control+Enter' });
    const mac = load({ mac: true }).SaveKeys;
    assert.equal(mac.isSaveKey(key({ metaKey: true })), true);
    assert.equal(mac.isSaveKey(key({ ctrlKey: true })), true);
    assert.equal(mac.isSaveKey(key()), false);
    assert.deepEqual({ ...mac.shown() }, { text: '⌘Return', aria: 'Meta+Enter' });
});

test('Ctrl+Enter sends the form through its main button, never Save & New', () => {
    const { SaveKeys } = load();
    for (const tag of ['INPUT', 'TEXTAREA', 'SELECT']) {
        const { f, field } = form({ tag });
        const e = key({ ctrlKey: true, target: field });
        SaveKeys.handle(e);
        assert.deepEqual(f.sent, ['main'], tag);
        assert.equal(e.defaultPrevented, true);
    }
});

test('a key held down saves once, and a disabled Save sends nothing', () => {
    const { SaveKeys } = load();
    const held = form();
    SaveKeys.handle(key({ ctrlKey: true, target: held.field }));
    SaveKeys.handle(key({ ctrlKey: true, repeat: true, target: held.field }));
    assert.deepEqual(held.f.sent, ['main']);
    const locked = form({ disabled: true });
    const e = key({ ctrlKey: true, target: locked.field });
    SaveKeys.handle(e);
    assert.deepEqual(locked.f.sent, []);
    assert.equal(e.defaultPrevented, true);
});

test('plain Enter in a field saves nothing and is held back from the form', () => {
    const { SaveKeys } = load();
    for (const [tag, type] of [['INPUT', 'text'], ['INPUT', 'checkbox'], ['INPUT', 'date'], ['SELECT', 'select-one']]) {
        const { f, field } = form({ tag, type });
        const e = key({ target: field });
        SaveKeys.handle(e);
        assert.deepEqual(f.sent, [], tag + ' ' + type);
        assert.equal(e.defaultPrevented, true, tag + ' ' + type);
    }
});

test('Enter stays the control\'s own in a notes box, on a button and in an open list', () => {
    const { SaveKeys } = load();
    const own = [
        form({ tag: 'TEXTAREA' }),
        form({ tag: 'BUTTON', type: 'submit' }),
        form({ tag: 'INPUT', type: 'submit' }),
        form({ tag: 'INPUT', attrs: { role: 'combobox', 'aria-expanded': 'true' } }),
    ];
    for (const { f, field } of own) {
        const e = key({ target: field });
        SaveKeys.handle(e);
        assert.equal(e.defaultPrevented, false, field.tagName);
        assert.deepEqual(f.sent, []);
    }
    // a key a control already took (a pick from a list) is left alone
    const { f, field } = form();
    SaveKeys.handle(key({ ctrlKey: true, defaultPrevented: true, target: field }));
    assert.deepEqual(f.sent, []);
});

test('Quick Entry and sign-in keep their own keys', () => {
    const { SaveKeys } = load();
    for (const id of ['qe-form', 'bqe-form', 'auth-form']) {
        const { f, field } = form({ id });
        const plain = key({ target: field });
        SaveKeys.handle(plain);
        assert.equal(plain.defaultPrevented, false, id);
        const ctrl = key({ ctrlKey: true, target: field });
        SaveKeys.handle(ctrl);
        assert.equal(ctrl.defaultPrevented, false, id);
        assert.deepEqual(f.sent, [], id);
    }
});

test('a form saves a record when its main button reads "Save <Thing>", or it is a Void and Replace', () => {
    const { SaveKeys } = load();
    for (const text of ['Save Customer', 'Save Transfer', "Save Job Cost", 'Save Opening Balances']) {
        assert.equal(SaveKeys.savesRecord(form({ text }).f), true, text);
    }
    for (const text of ['Pay Selected Bills', 'Generate PDF', 'Begin Reconciliation', 'Make this change',
        'Encrypt the company file', 'Replace my books with this backup', 'Saved', 'Saving...']) {
        assert.equal(SaveKeys.savesRecord(form({ text }).f), false, text);
    }
    // an edit opened from a report line: its Save reads Void and Replace
    assert.equal(SaveKeys.savesRecord(form({ text: 'Void and Replace', dataset: { replaceOf: '7' } }).f), true);
    // a prompt whose button reads Save (Set your password) says so
    assert.equal(SaveKeys.savesRecord(form({ text: 'Save Password', prompt: true }).f), false);
    // no button to send it: nothing is a save
    const bare = form();
    bare.f.querySelectorAll = () => [];
    assert.equal(SaveKeys.savesRecord(bare.f), false);
});

test('plain Enter is the browser\'s in a form that saves no record; Ctrl+Enter still sends it', () => {
    for (const enterMoves of [false, true]) {
        const { SaveKeys } = load({ enterMoves });
        for (const opts of [{ text: 'Pay Selected Bills' }, { text: 'Generate PDF' },
            { text: 'Save Password', prompt: true, type: 'password' }]) {
            const { f, field } = form(opts);
            const plain = key({ target: field });
            SaveKeys.handle(plain);
            assert.equal(plain.defaultPrevented, false, opts.text);  // the browser submits it
            assert.deepEqual(f.sent, [], opts.text);
            SaveKeys.handle(key({ ctrlKey: true, target: field }));
            assert.deepEqual(f.sent, ['main'], opts.text);
        }
        // and on a record form, the same key is held back, on or off
        const record = form({ text: 'Save Transfer' });
        const plain = key({ target: record.field });
        SaveKeys.handle(plain);
        assert.equal(plain.defaultPrevented, true);
        assert.deepEqual(record.f.sent, []);
        const replace = form({ text: 'Void and Replace', dataset: { replaceOf: '3' } });
        const again = key({ target: replace.field });
        SaveKeys.handle(again);
        assert.equal(again.defaultPrevented, true);
    }
});

test('the prompt mark is on the three that read Save; the other prompts go by their words', () => {
    assert.match(read('app.js'), /<form onsubmit="App\.savePassword\(event\)"[^>]*\bdata-enter-submits\b/);
    assert.match(read('banking.js'), /<form onsubmit="BankingPage\.updateSimpleFINToken\(event\)" data-enter-submits>/);
    assert.match(read('banking.js'), /<form onsubmit="BankingPage\.saveMercuryWebhook\(event\)" data-admin data-enter-submits>/);
    let marks = 0;
    for (const file of PAGES) marks += read(file).split('data-enter-submits').length - 1;
    assert.equal(marks, 3 + 1);  // + SaveKeys.PROMPT in utils.js
    // the closing-date password, the passphrases and the accountant's copy
    // answer to Enter because their buttons are not a save
    assert.match(read('api.js'), /ok\.textContent = 'Make this change';/);
    assert.match(read('settings.js'), /\$\{enable \? 'Encrypt the company file' : 'Remove the encryption'\}<\/button>/);
    assert.match(read('settings.js'), />Make a new recovery key<\/button>/);
    assert.match(read('companies.js'), />Open the copy<\/button>/);
});

test('Quick Entry\'s Ctrl+Enter is not a dialog\'s: nothing under an open one is sent', () => {
    const src = read('app.js');
    assert.match(src, /if \(e\.ctrlKey && e\.key === 'Enter' && !App\.dialogOpen\(e\.target\)\) \{/);
    const at = src.indexOf('    dialogOpen(el) {');
    const body = src.slice(at, src.indexOf('\n    },', at) + 7);
    const ctx = { hidden: true };
    vm.createContext(ctx);
    vm.runInContext(`const $ = () => ({ classList: { contains: () => hidden } }); this.A = {${body}};`, ctx);
    const inPrompt = { closest: sel => (sel === '[aria-modal="true"]' ? {} : null) };
    const onPage = { closest: () => null };
    assert.equal(ctx.A.dialogOpen(onPage), false);
    assert.equal(ctx.A.dialogOpen(inPrompt), true);
    ctx.hidden = false;
    assert.equal(ctx.A.dialogOpen(onPage), true);
});

test('an edit of a payment or card charge leaves Ctrl+Enter to the main button', () => {
    for (const [file, page] of [['payments.js', 'PaymentsPage'], ['cc_charges.js', 'CCChargesPage']]) {
        const ctx = { e: null };
        vm.createContext(ctx);
        const src = read(file);
        const at = src.indexOf('    _keys(e) {');
        const body = src.slice(at, src.indexOf('\n    },', at) + 7);
        vm.runInContext(`const SaveKeys = { isSaveKey: e => e.ctrlKey && e.key === 'Enter' }; this.P = {${body}};`, ctx);
        const run = (buttons) => {
            const sent = [];
            const e = key({ ctrlKey: true, stopped: false, stopPropagation() { this.stopped = true; } });
            e.currentTarget = { querySelector: () => buttons[0] || null, requestSubmit: b => sent.push(b) };
            ctx.P._keys(e);
            return { e, sent };
        };
        // a new one: Save & New takes the key, and the document never sees it
        const more = { disabled: false, classList: { contains: () => false } };
        const fresh = run([more]);
        assert.deepEqual(fresh.sent, [more], page);
        assert.equal(fresh.e.stopped && fresh.e.defaultPrevented, true, page);
        // an edit (no Save & New): left for SaveKeys.handle on the document
        const edit = run([]);
        assert.deepEqual(edit.sent, [], page);
        assert.equal(edit.e.stopped || edit.e.defaultPrevented, false, page);
        // a read-only sign-in (the button hidden): still nothing at all
        const hidden = run([{ disabled: false, classList: { contains: () => true } }]);
        assert.deepEqual(hidden.sent, [], page);
        assert.equal(hidden.e.stopped, true, page);
    }
});

test('Save & New: the button, the question, and the fresh form after the page is redrawn', async () => {
    const ctx = load();
    const { SaveAndNew } = ctx;
    const html = SaveAndNew.html('vendor');
    assert.match(html, /^<button type="submit" class="btn btn-primary" data-write data-save-new\s+title="Save this vendor and start the next one">Save &amp; New<\/button>$/);
    assert.equal(SaveAndNew.asked({ submitter: { hasAttribute: a => a === 'data-save-new' } }), true);
    assert.equal(SaveAndNew.asked({ submitter: { hasAttribute: () => false } }), false);
    assert.equal(SaveAndNew.asked({}), false);  // Ctrl+S, a replayed save: no button behind it
    await SaveAndNew.next(async () => { ctx.calls.push('open'); });
    assert.deepEqual(ctx.calls, ['close:{"keepAddress":true}', 'navigate:#/customers', 'open']);
    // over a document (a customer's page): left as it is, the form opens over it
    ctx.calls.length = 0;
    ctx.App._dialogUnder = '#/customers/4';
    await SaveAndNew.next(async () => { ctx.calls.push('open'); });
    assert.deepEqual(ctx.calls, ['open']);
});

// ---- The words on the buttons ------------------------------------------

const PAGES = fs.readdirSync(JS).filter(f => f.endsWith('.js') && f !== 'chart.umd.js');
const SUBMIT = /<button\b(?=[^>]*\btype="submit")[^>]*>([^<]*)</g;

function submits(file) {
    const out = [];
    const src = read(file);
    for (const m of src.matchAll(SUBMIT)) out.push(m[1].replace(/\s+/g, ' ').trim());
    return out;
}

// Buttons that do something other than save a record keep their verb, and
// these five were named so: a payout recorded, a construction deposit
// recorded, a new company, an invitation and a sub order created.
const KEEP_VERB = ['Record payout', 'Record', 'Create Company', 'Create the invitation', 'Create sub order'];

test('no form\'s main button has a Create/Update pair, or a bare Save', () => {
    for (const file of PAGES) {
        for (const text of submits(file)) {
            // words that change with new or edit: ${id ? 'Update' : 'Create'}
            assert.doesNotMatch(text, /\$\{\s*(id|bill|entry|[a-z]+\.id)\s*\?/, `${file}: ${text}`);
            assert.notEqual(text, 'Save', file);
            // the verbs that keep their word, by decision (#1316)
            if (!KEEP_VERB.includes(text)) {
                assert.doesNotMatch(text, /^(Update|Create|Record|Add|Register|Post)\b/, `${file}: ${text}`);
            }
            // a Save reads in title case on every form (Save Change Order,
            // not Save change order)
            assert.doesNotMatch(text, /^Save [a-z]/, `${file}: ${text}`);
        }
        const src = read(file);
        assert.doesNotMatch(src, /submit\.textContent = 'Save'/, file);
    }
    // the opening balances page's own button (not a form's submit)
    assert.match(read('opening_balances.js'), />Save Opening Balances<\/button>/);
});

test('each record form reads Save and its thing', () => {
    const want = {
        'customers.js': ["Save ${T('Customer')}"],
        'vendors.js': ['Save Vendor'],
        'items.js': ['Save Item', 'Save Adjustment'],
        'invoices.js': ["Save ${T('Invoice')}"],
        'bills.js': ['Save Bill'],
        'payments.js': ['Save Payment'],
        'cc_charges.js': ['Save Charge'],
        'expenses.js': ['Save Expense'],
        'estimates.js': ['Save Estimate'],
        'sales_receipts.js': ["Save ${T('Sales Receipt')}"],
        'credit_memos.js': ['Save Credit Memo'],
        'vendor_credits.js': ['Save Vendor Credit'],
        'purchase_orders.js': ['Save Purchase Order'],
        'journal.js': ['Save Journal Entry'],
        'app.js': ['Save Account'],
        'banking.js': ['Save Bank Account', 'Save Entry', 'Save Statement', 'Save Token', 'Save Transfer'],
        'companies.js': ['Create Company'],
        'bank_rules.js': ['Save Bank Rule'],
        'jobs.js': ["Save ${T('Job')}", 'Save Change Order', 'Save Pay Application',
            'Save Contract Terms'],
        'field_tickets.js': ['Save Ticket'],
        'job_costs.js': ["Save ${T('Job')} Cost", 'Save Date'],
        'in_kind.js': ['Save Gift'],
        'nonprofit.js': ['Save Release', 'Save Allocation'],
        'employees.js': ['Save Employee', 'Save E-Verify Case'],
        'time_entries.js': ['Save Time Entry'],
        'deductions.js': ['Save Garnishment'],
        'pto.js': ['Save Policy'],
        'benefits.js': ['Save Benefit Code', 'Save Rate', 'Save Group', 'Save Enrollment'],
        'fixed_assets.js': ['Save Asset Type', 'Save Asset', 'Save Purchase'],
        'deposits.js': ['Save Deposit'],
        'memorized.js': ['Save Memorized Bill', 'Save Memorized Journal Entry'],
        'recurring.js': ["Save ${T('Recurring Invoices').replace(/s$/, '')}"],
        'reseller_permits.js': ['Save Reseller Permit'],
        'settings.js': ['Save Settings', 'Save Template', 'Save Message', 'Save Term', 'Save Fund'],
    };
    for (const [file, words] of Object.entries(want)) {
        const have = submits(file);
        for (const w of words) assert.ok(have.includes(w), `${file}: ${w} not among ${JSON.stringify(have)}`);
    }
});

test('the five that keep their verb still read as they did', () => {
    const kept = {
        'banking.js': ['Record payout'],
        'settings.js': ['Record payout', 'Create the invitation'],
        'companies.js': ['Create Company'],
        'jobs.js': ['Create sub order', 'Record'],
    };
    for (const [file, words] of Object.entries(kept)) {
        const have = submits(file);
        for (const w of words) assert.ok(have.includes(w), `${file}: ${w} not among ${JSON.stringify(have)}`);
    }
    // New Company's button reads the same again after a refusal
    assert.match(read('companies.js'), /btn\.textContent = 'Create Company'/);
});

test('Save & New is on the seven forms entered in runs, after the main button, for a new record only', () => {
    const helper = {
        'customers.js': "${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html(T('customer'))}",
        'vendors.js': "${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html('vendor')}",
        'items.js': "${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html('item')}",
        'invoices.js': "${id || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html(T('invoice'))}",
        'bills.js': "${bill || typeof SaveAndNew === 'undefined' ? '' : SaveAndNew.html('bill')}",
    };
    for (const [file, call] of Object.entries(helper)) {
        const src = read(file);
        const at = src.indexOf(call);
        assert.ok(at > 0, file);
        // the main button is the submit just before it: the form's first
        const before = src.slice(0, at);
        assert.match(before.slice(before.lastIndexOf('<button')), /^<button type="submit"[^>]*>Save /, file);
        assert.equal(src.split('SaveAndNew.html(').length, 2, file);
    }
    // Receive Payment and the card charge had theirs (#1006, #1011)
    for (const file of ['payments.js', 'cc_charges.js']) {
        const src = read(file);
        const main = src.search(/<button type="submit" class="btn btn-primary">Save (Payment|Charge)<\/button>/);
        const more = src.indexOf('data-write data-save-new');
        assert.ok(main > 0 && more > main, file);
    }
    // and nowhere else
    const withIt = PAGES.filter(f => f !== 'utils.js' && /data-save-new\b[^\]]/.test(read(f).replace(/\[data-save-new\]/g, '')) || /SaveAndNew\.html\(/.test(read(f)));
    assert.deepEqual(withIt.filter(f => f !== 'utils.js').sort(),
        ['bills.js', 'cc_charges.js', 'customers.js', 'invoices.js', 'items.js', 'payments.js', 'vendors.js']);
});

test('a Save & New that meets the duplicate question is still one after "Create Anyway"', () => {
    for (const [file, page] of [['customers.js', 'CustomersPage'], ['vendors.js', 'VendorsPage']]) {
        const src = read(file);
        assert.ok(src.includes(`${page}._pendingNew = andNew;`), file);
        assert.ok(src.includes(`andNew: ${page}._pendingNew === true`), file);
    }
});
