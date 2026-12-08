// Round 6 of the 2.32.2 gate (M-3, W-266).
//
// M-3: the vocabulary swap keeps the article agreeing with the word it puts
// in: a nonprofit's "an invoice" is "a pledge", never "an pledge". The rule
// lives in Terms.text (terms.js) and must match terminology.py's, which
// tests/test_nonprofit_articles_r6.py checks with the same sentences.
//
// W-266: a credit memo's Edit form shows an original that is no longer
// open by its own number, never the record's id.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');
const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures/article_cases_r6.json'), 'utf8'));

function terms(mode) {
    const ctx = { console };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    ctx.Terms.init({ company_type: mode });
    return ctx.Terms;
}

test('nonprofit: the article agrees with the word that replaces the one it stood before', () => {
    const t = terms('nonprofit');
    for (const [said, reads] of CASES.nonprofit) assert.equal(t.text(said), reads, said);
});

test('nonprofit: the five sentences the Mac read (M-3)', () => {
    const t = terms('nonprofit');
    const payments = read('payments.js');
    // the sentences are in the page as the business says them
    for (const said of [
        'it can be applied to an invoice later.',
        'is not applied to an invoice.',
    ]) assert.ok(payments.includes(said), said);
    for (const [said, reads] of CASES.mac) {
        assert.equal(t.text(said), reads);
        assert.ok(!/\ban pledge/i.test(t.text(said)));
    }
});

test('business and construction: every sentence reads as written', () => {
    for (const [said] of [...CASES.nonprofit, ...CASES.mac]) {
        assert.equal(terms('business').text(said), said);
        assert.equal(terms('construction').text(said), said);
    }
    assert.equal(terms('construction').text('a Subcontractor and an invoice'), 'a Sub and an invoice');
});

test('a credit memo\'s Edit form shows a closed original by its number (W-266)', () => {
    const memos = read('credit_memos.js');
    const at = memos.indexOf('async replace(');
    assert.ok(at > 0);
    const body = memos.slice(at, memos.indexOf("Replace.set(form, 'date', cm.date)", at));
    // the document is read on every company type, and its number is shown
    assert.match(body, /const original = await API\.get\(`\/invoices\/\$\{cm\.original_invoice_id\}`\);/);
    assert.match(body, /number = original\.invoice_number \|\| ''/);
    assert.match(body, /\$\{number \? ' #' \+ escapeHtml\(number\) : ''\}<\/option>/);
    // the record's id is the option's value and never its text
    assert.ok(!/#\$\{Number\(cm\.original_invoice_id\)\}/.test(body));
});

test('no page puts "an" in front of a word it looks up apart from it', () => {
    for (const name of fs.readdirSync(JS).filter(n => n.endsWith('.js'))) {
        assert.doesNotMatch(read(name), /\ban \$\{T\(/, name);
    }
    const t = terms('nonprofit');
    assert.equal(t.text('an invoice'), 'a pledge');
});
