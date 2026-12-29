// #1736: Tab stays on the layer that covers the page (the splash, sign-in,
// first-run Setup) in a browser whose Tab passes over buttons and links, as
// WebKit's does on a Mac with Full Keyboard Access off. Drives utils.js's
// own keepFocusOn, _tabStops and _tabTo on a small document.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const UTILS = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
const fn = (name) => {
    const at = UTILS.indexOf(`\nfunction ${name}(`);
    assert.ok(at > 0, name);
    return UTILS.slice(at, UTILS.indexOf('\n}\n', at) + 3);
};
const CODE = UTILS.match(/^const _TAB_SEL = .*$/m)[0]
    + ['_drawn', '_tabStops', 'focusFor', '_tabTo', '_isCovered', 'keepFocusOn'].map(fn).join('');

// `inLayer` controls sit on the layer, the others under it; `over` ones are
// on something that opened over the layer. `skips`: Tab passes over buttons.
function page(spec, { skips }) {
    const listeners = [];
    const all = [];
    const body = { tagName: 'BODY' };
    const layer = { contains: (n) => !!n && !!n.inLayer, querySelectorAll: () => all.filter(c => c.inLayer) };
    const state = { up: true };
    const document = {
        body, activeElement: body,
        addEventListener: (type, f, capture) => listeners.push({ type, f, capture: !!capture }),
        elementFromPoint: (x) => (state.up && !all[x].inLayer && !all[x].over ? layer : all[x]),
    };
    const fire = (type, ev) => {
        ev.defaultPrevented = false;
        ev.preventDefault = () => { ev.defaultPrevented = true; };
        for (const phase of [true, false]) listeners.filter(l => l.type === type && l.capture === phase).forEach(l => l.f(ev));
        return ev;
    };
    const landed = [];
    spec.forEach(([id, tag, where], i) => {
        const el = {
            id, tagName: tag.toUpperCase(), type: tag === 'input' ? 'text' : '', tabIndex: 0,
            inLayer: where === 'layer', over: where === 'over',
            matches: () => false, checkVisibility: () => true, select() {},
            contains: (n) => n === el,
            getBoundingClientRect: () => ({ left: i, top: 0, width: 0, height: 0 }),
            compareDocumentPosition: (o) => (all.indexOf(o) > i ? 4 : 2),
            focus() {
                if (document.activeElement === el) return;
                const relatedTarget = document.activeElement === body ? null : document.activeElement;
                document.activeElement = el;
                landed.push(id);
                fire('focusin', { target: el, relatedTarget });
            },
        };
        all.push(el);
    });
    const ctx = { document, Node: { DOCUMENT_POSITION_FOLLOWING: 4 } };
    vm.createContext(ctx);
    vm.runInContext(`${CODE}\nthis.keepFocusOn = keepFocusOn;`, ctx);
    ctx.keepFocusOn(() => (state.up ? layer : null));
    const tab = (shiftKey = false) => {
        const e = fire('keydown', { key: 'Tab', shiftKey });
        if (!e.defaultPrevented) {
            const stops = all.filter(c => c === document.activeElement || !skips || c.tagName === 'INPUT');
            const i = stops.indexOf(document.activeElement);
            const step = shiftKey ? -1 : 1;
            stops[i < 0 ? (shiftKey ? stops.length - 1 : 0) : (i + step + stops.length) % stops.length].focus();
        }
        fire('keyup', { key: 'Tab' });
        return document.activeElement.id;
    };
    const focus = (id) => { all.find(c => c.id === id).focus(); return document.activeElement.id; };
    return { tab, focus, state, landed };
}

const SEARCH = ['search', 'input', 'page'];
const SETUP = [SEARCH, ['hint', 'button', 'layer'], ['name', 'input', 'layer'], ['email', 'input', 'layer'], ['submit', 'button', 'layer']];
const SPLASH = [SEARCH, ['text', 'div', 'layer'], ['link', 'a', 'layer'], ['ok', 'button', 'layer']];

test('Setup: Shift+Tab from the first field goes to the button before it, not the search box', () => {
    const p = page(SETUP, { skips: true });
    p.focus('name');
    assert.equal(p.tab(true), 'hint');
    assert.equal(p.tab(true), 'submit');
    assert.equal(p.tab(true), 'email');
    assert.equal(p.tab(true), 'name');
});

test('Setup: Tab past the last field reaches the button, then goes round', () => {
    const p = page(SETUP, { skips: true });
    p.focus('name');
    assert.deepEqual([p.tab(), p.tab(), p.tab()], ['email', 'submit', 'hint']);
});

test('the splash, with no field on it: every stop is reached, both ways', () => {
    const p = page(SPLASH, { skips: true });
    assert.deepEqual([p.tab(), p.tab(), p.tab(), p.tab()], ['text', 'link', 'ok', 'text']);
    assert.deepEqual([p.tab(true), p.tab(true), p.tab(true)], ['ok', 'link', 'text']);
});

test('a browser whose Tab stops on every control walks as before, and never lands outside', () => {
    const p = page(SETUP, { skips: false });
    p.focus('hint');
    assert.deepEqual([p.tab(), p.tab(), p.tab(), p.tab()], ['name', 'email', 'submit', 'hint']);
    assert.deepEqual([p.tab(true), p.tab(true)], ['submit', 'email']);
    assert.ok(!p.landed.includes('search'));
});

test('focus a script gives to what is covered goes back to where it was', () => {
    const p = page(SETUP, { skips: true });
    assert.equal(p.focus('search'), 'hint');  // from nowhere: the first stop
    p.focus('email');
    assert.equal(p.focus('search'), 'email');
});

test('what opens over the layer keeps its focus, and a layer put away keeps none', () => {
    const p = page([...SETUP, ['yes', 'button', 'over']], { skips: true });
    p.focus('name');
    assert.equal(p.focus('yes'), 'yes');
    p.state.up = false;
    assert.equal(p.focus('search'), 'search');
    assert.equal(p.tab(), 'name');  // Tab is the browser's again
});
