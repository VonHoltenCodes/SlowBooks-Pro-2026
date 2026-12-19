// The release candidate's Bill job costs words on a nonprofit: the invoice
// form's panel heading and the Settings note that names it read "Grant
// costs to bill", in sentence capitals, never the dictionary's "Grant
// Costs to bill". A business reads "Job costs to bill" as before. Drives
// the real terms.js and the expressions as the page files write them.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

function context(mode) {
    const ctx = { console, window: {}, escapeHtml: (s) => String(s ?? '') };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    ctx.Terms.init({ company_type: mode });
    return ctx;
}

// the source between two markers of a page file, run as it is written: an
// expression, or the text inside a template literal (template = true)
function evaluate(ctx, src, from, to, template = false) {
    const start = src.indexOf(from);
    assert.ok(start >= 0, `${from} is in the file`);
    const end = src.indexOf(to, start);
    assert.ok(end > start, `${to} follows ${from}`);
    const code = src.slice(start + from.length, end);
    return vm.runInContext(template ? '`' + code + '`' : code, ctx);
}

const CASES = [
    ['nonprofit', 'Grant', 'donor', 'Add grant costs'],
    ['business', 'Job', 'customer', 'Add job costs'],
];

for (const [mode, Word, person, add] of CASES) {
    test(`${mode}: the invoice form's panel heading reads "${Word} costs to bill"`, () => {
        const ctx = context(mode);
        const src = read('invoices.js');
        const heading = evaluate(ctx, src,
            '<h3 id="inv-job-costs-h" tabindex="-1" style="margin:0 0 8px; font-size:14px;">',
            '</h3>', true);
        assert.equal(heading, `${Word} costs to bill`);
    });

    test(`${mode}: Settings' Bill ${Word.toLowerCase()} costs note names the "${Word} costs to bill" panel`, () => {
        const ctx = context(mode);
        const src = read('settings.js');
        const note = evaluate(ctx, src, "{ id: 'settings-bill-job-costs-help', text: ", ' },\n');
        assert.ok(note.includes(`These are what the ${Word} costs to bill panel starts with`), note);
        assert.ok(note.includes(`on a ${Word.toLowerCase()} can be put on that ${person}'s`), note);
        assert.ok(note.includes(`with ${add}.`), note);
        assert.ok(!note.includes('Grant Costs'), note);
        if (mode === 'nonprofit') assert.ok(!/\bjobs?\b/i.test(note), note);
    });
}
