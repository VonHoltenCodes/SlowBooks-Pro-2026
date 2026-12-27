// The Weekly Review dialog (#1805) offers what the server allows for the
// week as it stands, and says why when it allows nothing.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function page(extra = {}) {
    const ctx = { T: s => s, escapeHtml: s => String(s ?? ''), ...extra };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'time_entries.js'), 'utf8') + '\nthis.P = TimeEntriesPage;', ctx);
    return ctx.P;
}
const entry = (status, more = {}) => ({ portal_entered: true, locked: false, status, ...more });

test('a submitted week is approved or returned, an approved one returned', () => {
    const P = page();
    const submitted = P.reviewActionsHtml([entry('submitted'), entry('submitted')]);
    assert.match(submitted, /Approve week/);
    assert.match(submitted, /Return week/);
    const approved = P.reviewActionsHtml([entry('approved')]);
    assert.doesNotMatch(approved, /Approve week/);
    assert.match(approved, /Return week/);
    assert.match(approved, /id="ts-return-reason"/);
});

test('a paid or job-costed week says what to void first', () => {
    const html = page().reviewActionsHtml([entry('approved', { locked: true })]);
    assert.doesNotMatch(html, /<button/);
    assert.match(html, /void the pay run/);
});

test('a draft week, or one with no portal time, is not approved or returned', () => {
    for (const rows of [[entry('draft')], [entry('approved', { portal_entered: false })]]) {
        assert.doesNotMatch(page().reviewActionsHtml(rows), /Approve week|Return week/);
    }
});
