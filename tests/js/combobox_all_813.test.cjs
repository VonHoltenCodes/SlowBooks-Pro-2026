// The type-ahead's blank choice (#813): a report picker's first entry,
// "All" or "All classes", is the whole list and is found by typing it;
// Deposit To's "Undeposited Funds (deposit later)" (data-choice) is an
// account, the box's value rather than its placeholder (which VoiceOver
// read it as); a "Select..." blank is no choice and is never a match.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function load() {
    const context = { console, escapeHtml: (s) => String(s ?? '') };
    vm.createContext(context);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/combobox.js'), 'utf8');
    vm.runInContext(src + '\nthis.ComboBox = ComboBox;', context);
    return context.ComboBox;
}

const opt = (value, text, attrs = []) => ({
    value, textContent: text, disabled: false, hidden: false, style: {},
    classList: { contains: () => false }, parentElement: null, hasAttribute: a => attrs.includes(a),
});

// sync() also keeps the box's tooltip (round 14, NEW-309): the fakes get
// the attribute calls and the methods it uses.
function withTitle(ComboBox, me) {
    me.sel.getAttribute = () => null;
    me.box.setAttribute = (a, v) => { me.box[a] = v; };
    me.box.removeAttribute = (a) => { delete me.box[a]; };
    me._mirrorTitle = () => ComboBox.prototype._mirrorTitle.call(me);
    me._chosenText = () => ComboBox.prototype._chosenText.call(me);
    return me;
}

function box(options) {
    const ComboBox = load();
    const me = { sel: { options }, _items: null };
    me.items = () => ComboBox.prototype.items.call(me);
    return (q) => ComboBox.prototype.match.call(me, q).list.map(it => it.text);
}

test('typing "All" finds a report picker\'s All entry', () => {
    const match = box([opt('', 'All'), opt('1', 'Bakery'), opt('2', 'Catering'), opt('3', 'Wall art')]);
    assert.deepEqual([...match('All')], ['All', 'Wall art']);
    assert.deepEqual([...match('al')], ['All', 'Wall art']);
});

test('"All classes" is found by its words too', () => {
    const match = box([opt('', 'All classes'), opt('1', 'Bakery')]);
    assert.deepEqual([...match('all cl')], ['All classes']);
});

// 2.33.2 gate, PM3-7: the fee's Expense account
test('typing "Default" finds a "Default (…)" line, first', () => {
    const match = box([opt('', 'Default (Merchant Account Fees)'), opt('7', '6210 · Merchant Account Fees'), opt('8', '6300 · Default Judgments')]);
    assert.deepEqual([...match('Default')], ['Default (Merchant Account Fees)', '6300 · Default Judgments']);
    assert.deepEqual([...match('merchant')], ['Default (Merchant Account Fees)', '6210 · Merchant Account Fees']);
});

test('a "Select..." blank is still no match', () => {
    const match = box([opt('', 'Select...'), opt('1', 'Select Foods')]);
    assert.deepEqual([...match('sel')], ['Select Foods']);
});

test('Deposit To\'s Undeposited Funds is a choice: the box\'s value, found by typing', () => {
    const ComboBox = load();
    const options = [opt('', 'Undeposited Funds (deposit later)', ['data-choice']), opt('1', 'Checking')];
    const me = withTitle(ComboBox, { sel: { options, selectedIndex: 0, required: false, value: '' }, _items: null, editing: false,
        box: { value: 'x', placeholder: 'x', setCustomValidity() {} } });
    me.items = () => ComboBox.prototype.items.call(me);
    ComboBox.prototype.sync.call(me);
    assert.equal(me.box.value, 'Undeposited Funds (deposit later)');
    assert.equal(me.box.placeholder, '');
    assert.deepEqual([...ComboBox.prototype.match.call(me, 'undep').list.map(it => it.text)], ['Undeposited Funds (deposit later)']);
    // a "Select..." blank stays the placeholder
    const plain = withTitle(ComboBox, { sel: { options: [opt('', 'Select...'), opt('1', 'A')], selectedIndex: 0, required: false, value: '' },
        editing: false, box: { value: 'x', placeholder: '', setCustomValidity() {} } });
    ComboBox.prototype.sync.call(plain);
    assert.equal(plain.box.value, '');
    assert.equal(plain.box.placeholder, 'Select...');
});
