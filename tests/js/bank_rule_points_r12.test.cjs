// Round 12 bank rule points.
// - A rule whose Description is "any" saves no description pattern: a `*`
//   typed under AND and left in the box once "any" hid it was stored, and
//   came back when AND or OR was chosen again.
// - Changing the Description box leaves the keyboard on it: on Windows an
//   arrow key changes a closed select at once, and passing AND on the way
//   from "any" to "OR description" moved the focus to the pattern box.
// - A type-ahead box emptied by hand and left by Tab goes back to no
//   choice (To Review's "Pick a category…"), as one left by a click does;
//   Tab took the old choice, highlighted in the whole list, back.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

function input(value = '') {
    return {
        value, placeholder: '', problem: '', focused: 0,
        setCustomValidity(text) { this.problem = text; },
        reportValidity() {},
        focus() { this.focused += 1; },
    };
}

function loadRules(form) {
    const posted = [];
    const els = {
        'bank-rule-pattern': input(form.pattern || ''),
        'bank-rule-desc-pattern': input(form.description_pattern || ''),
        'bank-rule-desc-row': { hidden: true },
    };
    const context = {
        window: {},
        document: { getElementById: (id) => els[id] || null },
        console,
        setTimeout: () => 0,
        escapeHtml: (s) => String(s),
        T: (s) => s,
        AccountQuickAdd: { picker: (html) => html, register: () => {} },
        toast: () => {},
        closeModal: () => {},
        App: { navigate: () => {} },
        API: {
            post: async (url, data) => { posted.push(['POST', url, data]); return {}; },
            put: async (url, data) => { posted.push(['PUT', url, data]); return {}; },
        },
        FormData: class { entries() { return Object.entries(form); } },
    };
    vm.createContext(context);
    vm.runInContext(JS('hint.js'), context);
    vm.runInContext(JS('bank_rules.js') + '\nthis.BankRulesPage = BankRulesPage;', context);
    return { BR: context.BankRulesPage, els, posted };
}

const RULE = {
    name: 'City water', pattern: 'CITY OF', rule_type: 'contains', account_id: '', vendor_id: '',
    customer_id: '', memo: '', amount_min: '', amount_max: '', amount_direction: '',
    description_rule_type: 'contains', priority: '0', is_active: 'true',
};
const form = { querySelector: () => null };

for (const id of [null, 7]) {
    test(`"any" saves no description pattern, left in the hidden box (${id ? 'edit' : 'new'})`, async () => {
        const { BR, posted } = loadRules({ ...RULE, description_join: 'none', description_pattern: '*' });
        await BR.save({ preventDefault() {}, target: form }, id);
        assert.equal(posted.length, 1);
        assert.equal(posted[0][0], id ? 'PUT' : 'POST');
        assert.equal(posted[0][2].description_join, 'none');
        assert.equal(posted[0][2].description_pattern, null);
    });
}

test('AND and OR keep the description pattern, trimmed', async () => {
    for (const join of ['and', 'or']) {
        const { BR, posted } = loadRules({ ...RULE, description_join: join, description_pattern: ' 2002 ' });
        await BR.save({ preventDefault() {}, target: form }, null);
        assert.equal(posted[0][2].description_pattern, '2002');
    }
});

test('changing the Description box leaves the keyboard on it', () => {
    const { BR, els } = loadRules({});
    // "any" → AND → OR, as ArrowDown does on a closed select on Windows
    for (const value of ['and', 'or', 'none', 'or']) BR.joinChanged({ value });
    assert.equal(els['bank-rule-desc-pattern'].focused, 0);
    assert.equal(els['bank-rule-pattern'].focused, 0);
    assert.equal(els['bank-rule-desc-row'].hidden, false);
});

test('a refused Save still puts the keyboard on the description pattern', async () => {
    const { BR, posted } = loadRules({ ...RULE, description_join: 'and', description_pattern: '*' });
    const box = input('*');
    const target = { querySelector: (q) => (q === '[name="description_pattern"]' ? box : null) };
    await BR.save({ preventDefault() {}, target }, null);
    assert.equal(posted.length, 0);
    assert.equal(box.focused, 1);
    assert.ok(box.problem);
});

// ---- the type-ahead box -------------------------------------------------

function loadCombobox() {
    const context = { console, escapeHtml: (s) => String(s ?? ''), Event: class { constructor(type) { this.type = type; } } };
    vm.createContext(context);
    vm.runInContext(JS('combobox.js') + '\nthis.ComboBox = ComboBox; this.Combobox = Combobox;', context);
    return context;
}

const opt = (value, text) => ({
    value, textContent: text, disabled: false, hidden: false, style: {}, selected: false,
    classList: { contains: () => false }, parentElement: null, hasAttribute: () => false,
});

// A box over a select whose current choice is `current`, emptied by hand,
// with the whole list open and the current choice highlighted: what the
// box shows after Backspace on To Review's category box.
function emptied(options, current) {
    const ctx = loadCombobox();
    const { ComboBox, Combobox } = ctx;
    options.forEach(o => { o.selected = o.value === current; });
    const changes = [];
    const sel = {
        options, required: false,
        get value() { const o = options.find(x => x.selected); return o ? o.value : ''; },
        get selectedIndex() { return options.findIndex(x => x.selected); },
        dispatchEvent: (e) => { changes.push(e.type); },
        getAttribute: () => null,  // no tooltip of its own (sync keeps the box's, NEW-309)
    };
    // `selected = true` on one option unselects the rest, as a select does
    for (const o of options) {
        let on = o.selected;
        Object.defineProperty(o, 'selected', {
            get: () => on,
            set: (v) => { if (v) options.forEach(x => { if (x !== o) x._off(); }); on = v; },
        });
        o._off = () => { on = false; };
    }
    const me = Object.create(ComboBox.prototype);
    Object.assign(me, {
        sel, editing: true, _items: null, shown: [], active: -1,
        box: { value: '', placeholder: '', setAttribute() {}, removeAttribute() {}, setCustomValidity() {} },
    });
    me.shown = me.items();
    me.active = me.shown.findIndex(it => it.opt.selected);
    Combobox._open = me;
    // the list itself is not drawn here
    me.close = function () { if (Combobox._open === this) Combobox._open = null; this.active = -1; };
    return { me, sel, changes };
}

test('a category box emptied and left by Tab clears the category', () => {
    const options = [opt('', 'Pick a category…'), opt('10', 'Office Supplies'), opt('11', 'Rent')];
    const { me, sel, changes } = emptied(options, '10');
    me._key({ key: 'Tab', preventDefault() {} });
    assert.equal(sel.value, '');
    assert.deepEqual(changes, ['input', 'change']);
    assert.equal(me.box.value, '');
    assert.equal(me.box.placeholder, 'Pick a category…');
});

test('Tab still takes the highlighted name when the box was not emptied', () => {
    const options = [opt('', 'Pick a category…'), opt('10', 'Office Supplies'), opt('11', 'Rent')];
    const { me, sel } = emptied(options, '10');
    me.box.value = 'ren';
    me.shown = me.match('ren').list;
    me.active = 0;
    me._key({ key: 'Tab', preventDefault() {} });
    assert.equal(sel.value, '11');
});

test('a box with no blank choice goes back to its choice when emptied and left', () => {
    const options = [opt('1', 'Net 30'), opt('2', 'Due on receipt')];
    const { me, sel, changes } = emptied(options, '2');
    me._key({ key: 'Tab', preventDefault() {} });
    assert.equal(sel.value, '2');
    assert.deepEqual(changes, []);
    assert.equal(me.box.value, 'Due on receipt');
});
