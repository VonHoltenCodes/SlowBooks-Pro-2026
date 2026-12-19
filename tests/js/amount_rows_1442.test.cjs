// The amount boxes in a table's rows (#1442): AmountProblem.rows, the shared
// check a save makes on its row boxes before it adds them up in cents. The
// first figure finer than a cent, or a minus where the rows take none, is
// said at that box in the server's words ("Apply to 1001 is in whole cents;
// 10.005 isn't."), on the form's own line above its buttons, with the box
// marked invalid, described by the sentence and given the keyboard, and as
// a toast; the save stops there. Whole cents (with trailing zeros), a blank
// box and a box that is disabled or read-only pass.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (f) => fs.readFileSync(path.join(__dirname, '../../app/static/js', f), 'utf8');

// just enough of an element for AmountProblem.rows, say and clear
class El {
    constructor(tag, cls = '', attrs = {}) {
        this.tagName = tag.toUpperCase();
        this.className = cls;
        this.childNodes = [];
        this.parentNode = null;
        this.attrs = { ...attrs };
        this.style = { cssText: '', display: '' };
        this.textContent = '';
        this.value = '';
        this.disabled = false;
        this.readOnly = false;
        this.validity = { badInput: false };
        this.labels = [];
    }
    append(...kids) { for (const k of kids) { k.parentNode = this; this.childNodes.push(k); } return this; }
    insertBefore(n, ref) { n.parentNode = this; this.childNodes.splice(this.childNodes.indexOf(ref), 0, n); return n; }
    appendChild(n) { return this.append(n) && n; }
    removeChild(n) { this.childNodes = this.childNodes.filter(c => c !== n); n.parentNode = null; return n; }
    contains(n) { for (let x = n; x; x = x.parentNode) if (x === this) return true; return false; }
    closest() { return null; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    removeAttribute(k) { delete this.attrs[k]; }
    focus() { El.focused = this; }
    all() { return this.childNodes.flatMap(c => [c, ...c.all()]); }
    querySelector(sel) { return this.all().find(e => sel.startsWith('.') && e.className.split(' ').includes(sel.slice(1))) || null; }
    querySelectorAll(sel) { return this.all().filter(e => sel.startsWith('.') && e.className.split(' ').includes(sel.slice(1))); }
}

function page() {
    const toasts = [];
    const ctx = {
        document: { createElement: t => new El(t), addEventListener() {} },
        toast: (m, kind) => toasts.push([m, kind]),
        QuickMath: { boxName: () => 'Scheduled value, line 2' },
    };
    vm.createContext(ctx);
    const utils = JS('utils.js');
    const from = utils.indexOf('const AmountProblem = {');
    const last = "document.addEventListener('submit', (e) => { AmountProblem.clear(e.target); }, true);";
    vm.runInContext(utils.slice(from, utils.indexOf(last, from) + last.length) + '\nthis.AmountProblem = AmountProblem;', ctx);
    // a form of two rows and its buttons
    const box = (name, value) => { const b = new El('input', 'money', { 'aria-label': name }); b.value = value; return b; };
    const one = box('Apply to 1001', '');
    const two = box('Apply to 1002', '');
    const actions = new El('div', 'form-actions');
    const form = new El('form').append(new El('table').append(one, two), actions);
    El.focused = null;
    return { P: ctx.AmountProblem, form, one, two, actions, toasts };
}

test('a figure finer than a cent is said at its box in the server\'s words, and stops the save', () => {
    const { P, form, one, two, actions, toasts } = page();
    one.value = '10.01';
    two.value = '10.005';
    assert.equal(P.rows(form, [one, two]), true);
    const sentence = "Apply to 1002 is in whole cents; 10.005 isn't.";
    assert.deepEqual(toasts, [[sentence, 'error']]);
    // on the form's own line, just above its buttons
    const line = form.childNodes[form.childNodes.indexOf(actions) - 1];
    assert.equal(line.className, 'amount-problem');
    assert.equal(line.textContent, sentence);
    assert.equal(line.getAttribute('role'), 'alert');
    // the box it is about: marked, described by it, given the keyboard
    assert.equal(two.getAttribute('aria-invalid'), 'true');
    assert.equal(two.getAttribute('aria-describedby'), line.id);
    assert.equal(El.focused, two);
    assert.equal(one.getAttribute('aria-invalid'), null);
    // the next save takes it away
    P.clear(form);
    assert.equal(form.querySelectorAll('.amount-problem').length, 0);
    assert.equal(two.getAttribute('aria-invalid'), null);
    assert.equal(two.getAttribute('aria-describedby'), null);
});

test('the figure is written as the server writes it', () => {
    const { P } = page();
    const said = (v) => { const b = new El('input', 'money', { 'aria-label': 'Line 1 amount' }); b.value = v; return P.rowProblem(b, false); };
    assert.equal(said('10.0050'), "Line 1 amount is in whole cents; 10.005 isn't.");
    assert.equal(said('+0.001'), "Line 1 amount is in whole cents; 0.001 isn't.");
    assert.equal(said('1e-3'), "Line 1 amount is in whole cents; 0.001 isn't.");
    assert.equal(said('-2.555'), "Line 1 amount is in whole cents; -2.555 isn't.");
});

test('whole cents, trailing zeros, a blank box and a box not in use pass', () => {
    const { P, form, one, two, toasts } = page();
    for (const v of ['10', '10.1', '10.10', '10.010', '0.07', '1234567.89', '1e2', '']) {
        one.value = v;
        assert.equal(P.rows(form, [one]), false, v);
    }
    two.value = '10.005';
    two.disabled = true;
    assert.equal(P.rows(form, [two]), false);
    two.disabled = false;
    two.readOnly = true;
    assert.equal(P.rows(form, [two]), false);
    assert.deepEqual(toasts, []);
    assert.equal(form.querySelectorAll('.amount-problem').length, 0);
});

test('a minus is refused unless the rows take one', () => {
    const { P, form, one, toasts } = page();
    one.value = '-5';
    assert.equal(P.rows(form, [one]), true);
    assert.deepEqual(toasts, [["Apply to 1001 can't be negative.", 'error']]);
    // a split line or a deduct line may be a minus; finer than a cent is not
    assert.equal(P.rows(form, [one], { negative: true }), false);
    one.value = '-5.001';
    assert.equal(P.rows(form, [one], { negative: true }), true);
    assert.equal(toasts.at(-1)[0], "Apply to 1001 is in whole cents; -5.001 isn't.");
});

test('what the browser cannot read as a number is said as the server says it', () => {
    const { P, form, one, toasts } = page();
    one.value = '';
    one.validity = { badInput: true };
    assert.equal(P.rows(form, [one]), true);
    assert.deepEqual(toasts, [['Apply to 1001 must be a number.', 'error']]);
});

test('a box with no name of its own is named by its column and line', () => {
    const { P, form, toasts } = page();
    const b = new El('input', 'money');
    b.value = '3.333';
    form.childNodes[0].append(b);
    assert.equal(P.rows(form, [b]), true);
    assert.deepEqual(toasts, [["Scheduled value, line 2 is in whole cents; 3.333 isn't.", 'error']]);
});
