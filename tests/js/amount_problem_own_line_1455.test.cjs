// The amount sentence a form shows when no one box is meant (#1455): its own
// line above the buttons. On the journal entry form the buttons sit in a
// footer row beside the totals (a flex row), and the sentence used to be put
// inside that row, beside them, narrowing "Save Journal Entry" to three
// lines. It now goes above that row; on a form whose buttons are its own
// line (every other form), above the buttons as before.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (f) => fs.readFileSync(path.join(__dirname, '../../app/static/js', f), 'utf8');

// just enough of an element for AmountProblem.say and clear
class El {
    constructor(tag, cls = '', display = '') {
        this.tagName = tag.toUpperCase();
        this.className = cls;
        this.childNodes = [];
        this.parentNode = null;
        this.attrs = {};
        this.style = { cssText: '', display };
        this.textContent = '';
    }
    append(...kids) { for (const k of kids) { k.parentNode = this; this.childNodes.push(k); } return this; }
    insertBefore(n, ref) { n.parentNode = this; this.childNodes.splice(this.childNodes.indexOf(ref), 0, n); return n; }
    appendChild(n) { return this.append(n) && n; }
    removeChild(n) { this.childNodes = this.childNodes.filter(c => c !== n); n.parentNode = null; return n; }
    remove() { if (this.parentNode) { const p = this.parentNode; p.childNodes = p.childNodes.filter(c => c !== this); this.parentNode = null; } }
    contains(n) { for (let x = n; x; x = x.parentNode) if (x === this) return true; return false; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    removeAttribute(k) { delete this.attrs[k]; }
    all() { return this.childNodes.flatMap(c => [c, ...c.all()]); }
    querySelector(sel) { return this.all().find(e => sel.startsWith('.') && e.className.split(' ').includes(sel.slice(1))) || null; }
    querySelectorAll(sel) { return this.all().filter(e => sel.startsWith('.') && e.className.split(' ').includes(sel.slice(1))); }
}

function helper() {
    const ctx = { document: { createElement: t => new El(t), addEventListener() {} } };
    vm.createContext(ctx);
    const utils = JS('utils.js');
    const from = utils.indexOf('const AmountProblem = {');
    const last = "document.addEventListener('submit', (e) => { AmountProblem.clear(e.target); }, true);";
    vm.runInContext(utils.slice(from, utils.indexOf(last, from) + last.length) + '\nthis.AmountProblem = AmountProblem;', ctx);
    return ctx.AmountProblem;
}

const SENTENCE = 'Line 1: Amounts are in cents: at most two decimal places.';

test('a footer row beside the totals: the sentence takes its own line above the row', () => {
    const AP = helper();
    const form = new El('form');
    const lines = new El('table');
    const totals = new El('div');
    const actions = new El('div', 'form-actions');
    const footer = new El('div', '', 'flex').append(totals, actions);
    form.append(lines, footer);
    AP.say(form, null, SENTENCE);
    const line = form.querySelector('.amount-problem');
    assert.equal(line.textContent, SENTENCE);
    assert.equal(line.parentNode, form);
    assert.deepEqual(form.childNodes, [lines, line, footer]);
    // the row keeps only its totals and its buttons
    assert.deepEqual(footer.childNodes, [totals, actions]);
    AP.clear(form);
    assert.equal(form.querySelectorAll('.amount-problem').length, 0);
});

test('buttons on their own line: the sentence goes just above them, as before', () => {
    const AP = helper();
    const form = new El('form');
    const grid = new El('div', 'form-grid');
    const actions = new El('div', 'form-actions');
    form.append(grid, actions);
    AP.say(form, null, SENTENCE);
    const line = form.querySelector('.amount-problem');
    assert.deepEqual(form.childNodes, [grid, line, actions]);
    // and in a block wrapper that is not a row, still just above them
    const form2 = new El('form');
    const wrap = new El('div');
    const actions2 = new El('div', 'form-actions');
    form2.append(wrap.append(new El('p'), actions2));
    AP.say(form2, null, SENTENCE);
    const line2 = form2.querySelector('.amount-problem');
    assert.equal(line2.parentNode, wrap);
    assert.equal(wrap.childNodes[wrap.childNodes.indexOf(line2) + 1], actions2);
});

test("the journal entry form's buttons are in such a flex row", () => {
    const src = JS('journal.js');
    const at = src.indexOf('id="je-submit"');
    const row = src.lastIndexOf('<div style="', src.lastIndexOf('<div class="form-actions"', at));
    assert.match(src.slice(row, src.indexOf('>', row)), /display:flex/);
});
