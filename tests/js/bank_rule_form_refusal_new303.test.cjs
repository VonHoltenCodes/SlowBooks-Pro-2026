// NEW-303: after a refused Save, changing the rule form's Description box
// left the refusal on the box it was set on. The browser checks the form
// before the page's own check runs, so a blank payee refused under "any"
// stayed refused under "OR description", and a description refused under
// AND stopped every Save, with no message, once "any" hid its box.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

function box(value = '') {
    return {
        value, placeholder: '', problem: '', focused: 0,
        setCustomValidity(text) { this.problem = text; },
        focus() { this.focused += 1; },
    };
}

function load(payee, description) {
    const els = {
        'bank-rule-pattern': box(payee),
        'bank-rule-desc-pattern': box(description),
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
        API: {},
    };
    vm.createContext(context);
    vm.runInContext(JS('hint.js'), context);
    vm.runInContext(JS('bank_rules.js') + '\nthis.BankRulesPage = BankRulesPage;', context);
    return { BR: context.BankRulesPage, els };
}

test('a blank payee refused under "any" is not still refused once a description is read', () => {
    const { BR, els } = load('', '');
    els['bank-rule-pattern'].setCustomValidity('A payee pattern needs some of the text the bank prints');
    BR.joinChanged({ value: 'or' });
    assert.equal(els['bank-rule-pattern'].problem, '');
    assert.equal(els['bank-rule-desc-row'].hidden, false);
    assert.equal(els['bank-rule-pattern'].placeholder, 'blank = any payee');
});

test('a description refused under AND does not stop Save once "any" hides its box', () => {
    const { BR, els } = load('CITY OF', '*');
    els['bank-rule-desc-pattern'].setCustomValidity('A description pattern needs some of the text the bank prints');
    BR.joinChanged({ value: 'none' });
    assert.equal(els['bank-rule-desc-pattern'].problem, '');
    assert.equal(els['bank-rule-desc-row'].hidden, true);
});

test('what is still wrong is refused again at Save, in the same sentence', () => {
    const { BR } = load();
    const bad = BR.ruleProblem({ pattern: '', description_join: 'none', description_pattern: '' });
    assert.ok(bad && bad.field === 'pattern' && bad.problem);
    assert.equal(BR.ruleProblem({ pattern: '', description_join: 'or', description_pattern: '2002' }), null);
});
