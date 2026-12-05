// The setup screen's Legal entity picker: a short fixed list of kinds stays
// the system's own dropdown (type-ahead took it for a payee picker, and its
// list opened behind the screen), and a type-ahead list in something layered
// above it (the setup and sign-in screen) opens one layer above that.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function load(extra = {}) {
    const context = { console, escapeHtml: (s) => String(s ?? ''), ...extra };
    vm.createContext(context);
    const src = fs.readFileSync(path.join(JS, 'combobox.js'), 'utf8');
    vm.runInContext(src + '\nthis.Combobox = Combobox; this.ComboBox = ComboBox;', context);
    return context;
}

// A <select> as Combobox.wants() reads it, from the markup's attributes.
function selectFrom(tag, optionCount) {
    const attrs = {};
    for (const m of tag.matchAll(/([a-z-]+)(?:="([^"]*)")?/g)) attrs[m[1]] = m[2] ?? '';
    return {
        name: attrs.name || '', id: attrs.id || '', multiple: false, size: 0,
        options: { length: optionCount },
        hasAttribute: a => a in attrs,
        getAttribute: a => (a in attrs ? attrs[a] : null),
    };
}

// auth.js's entityField(), as the setup screen draws it.
function entityFieldHTML() {
    const src = fs.readFileSync(path.join(JS, 'auth.js'), 'utf8');
    const choices = src.match(/var ENTITY_CHOICES = \[[\s\S]*?\n {4}\];/)[0];
    const field = src.match(/function entityField\(\) \{[\s\S]*?\n {4}\}/)[0];
    const context = { labelStyle: () => '', inputStyle: () => '' };
    vm.createContext(context);
    vm.runInContext(`${choices}\n${field}\nthis.html = entityField(); this.count = ENTITY_CHOICES.length;`, context);
    return context;
}

test('the setup screen\'s Legal entity stays the system\'s own dropdown', () => {
    const { Combobox } = load();
    const { html, count } = entityFieldHTML();
    const tag = html.match(/<select\b[^>]*>/)[0];
    assert.match(tag, /\bid="entity_choice"/);
    const sel = selectFrom(tag, count);
    assert.equal(Combobox.wants(sel), false);
    // without its mark, "entity" alone would have taken it
    const unmarked = selectFrom(tag.replace(/\sdata-no-search/, ''), count);
    assert.equal(Combobox.wants(unmarked), true);
});

test('Settings\' Entity type is a kind already and is left alone', () => {
    const { Combobox } = load();
    const src = fs.readFileSync(path.join(JS, 'settings.js'), 'utf8');
    const tag = src.match(/<select id="entity-type"[^>]*>/)[0];
    assert.equal(Combobox.wants(selectFrom(tag, 11)), false);
});

// Elements with a computed style, chained by parentElement.
function el(style, parent = null) {
    return { style: {}, parentElement: parent, _cs: { position: 'static', zIndex: 'auto', ...style } };
}

function layerFor(chain) {
    const body = el({});
    let parent = body;
    for (const style of chain) parent = el(style, parent);
    const pop = el({ position: 'fixed', zIndex: '450' });
    const ctx = load({
        document: { body },
        getComputedStyle: n => ({
            ...n._cs,
            zIndex: n === pop && n.style.zIndex ? n.style.zIndex : n._cs.zIndex,
        }),
    });
    ctx.Combobox._pop = pop;
    const me = { box: { parentElement: parent } };
    ctx.ComboBox.prototype._layer.call(me);
    return pop.style.zIndex;
}

test('a list in the setup and sign-in screen opens above it', () => {
    // #auth-overlay: position fixed, z-index 99999; the form inside it
    assert.equal(layerFor([{ position: 'fixed', zIndex: '99999' }, {}]), '100000');
});

test('a list on a page or in a dialog keeps the stylesheet\'s layer', () => {
    assert.equal(layerFor([{}, {}]), '');
    assert.equal(layerFor([{ position: 'fixed', zIndex: '200' }, { position: 'relative', zIndex: '1' }]), '');
});

test('a z-index on an unpositioned element is not a layer', () => {
    assert.equal(layerFor([{ position: 'static', zIndex: '99999' }]), '');
});

test('the outermost layer around the box counts, capped at the top', () => {
    // a layer inside another is ordered only within it: the outer one sits
    // beside the list on <body>, so it alone sets the list's layer
    assert.equal(layerFor([{ position: 'fixed', zIndex: '500' }, { position: 'relative', zIndex: '2000' }]), '501');
    assert.equal(layerFor([{ position: 'fixed', zIndex: '200' }, { position: 'relative', zIndex: '2000' }]), '');
    assert.equal(layerFor([{ position: 'fixed', zIndex: '99999' }, { position: 'relative', zIndex: 'auto' }, {}]), '100000');
    assert.equal(layerFor([{ position: 'fixed', zIndex: '2147483647' }]), '2147483647');
});
