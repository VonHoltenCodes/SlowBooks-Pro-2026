// Every kind of posting the server writes (a Transaction's source_type) has
// a word on the screen: the ledger's word list (utils.js sourceWord) names
// each one, its _void/_edit/_apply forms through their base, and a job's or
// grant's Transactions and Cost Detail rows (JobsPage.sourceLabel) never
// show the internal key. On a nonprofit a job's own postings read "Grant
// cost", "Grant cost reversal"; a business keeps every word it had. Drives
// the real terms.js, sourceWord and jobs.js; the server's kinds are read
// from app/ itself, so a new one without a word fails here.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const JS = path.join(ROOT, 'app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');
const UTILS = read('utils.js');

function slice(src, start, end) {
    const i = src.indexOf(start);
    assert.ok(i >= 0, `${start} is in the file`);
    return src.slice(i, src.indexOf(end, i) + end.length);
}

const SOURCE_WORD = slice(UTILS, 'function sourceWord(type, kind, doc) {', '\n}\n');

function context(mode) {
    const ctx = {
        console,
        window: {},
        document: { addEventListener() {}, getElementById: () => null, querySelector: () => null },
        location: { hash: '' },
        history: { replaceState() {} },
        App: { settings: {} },
        API: { get: async () => [] },
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        statusBadge: (v) => v,
        hint: () => '',
        todayISO: () => '2026-12-06',
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    vm.runInContext(SOURCE_WORD + '\nthis.sourceWord = sourceWord;', ctx);
    vm.runInContext(read('jobs.js') + '\nthis.JobsPage = JobsPage;', ctx);
    ctx.Terms.init({ company_type: mode });
    return ctx;
}

// The keys sourceWord lists by name (its own word or a function of T).
const LISTED = new Set(
    [...slice(SOURCE_WORD, 'const words = {', '};').matchAll(/(\w+):\s*(?:'|\(\))/g)].map((m) => m[1]),
);

function pyFiles(dir) {
    const out = [];
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        const p = path.join(dir, e.name);
        if (e.isDirectory()) out.push(...pyFiles(p));
        else if (e.name.endsWith('.py')) out.push(p);
    }
    return out;
}

// The source_type values app/ posts or reads back: a literal given as
// source_type (keyword, assignment, either side of a conditional), one
// compared with it, a module constant or a dict's values given as it, the
// void kinds voids.py knows, and Migrate Data's import kinds.
function serverSourceTypes() {
    const kinds = new Set();
    const KIND = /^[a-z][a-z0-9_]*$/;
    const quoted = (s) => [...s.matchAll(/"([a-z][a-z0-9_]*)"/g)].map((m) => m[1]);
    const files = pyFiles(path.join(ROOT, 'app'));
    const texts = new Map(files.map((f) => [f, fs.readFileSync(f, 'utf8')]));
    // A module constant's literal(s), by file: NAME, or NAME[] for a dict's
    // values. A name a file imports is looked up in every file.
    const constants = new Map();
    const everywhere = new Map();
    for (const [file, text] of texts) {
        const own = new Map();
        for (const m of text.matchAll(/^([A-Z][A-Z0-9_]*)\s*=\s*("[a-z][a-z0-9_]*")\s*$/gm)) {
            own.set(m[1], quoted(m[2]));
        }
        for (const m of text.matchAll(/^([A-Z][A-Z0-9_]*)\s*=\s*\{([^}]*)\}/gm)) {
            const values = [...m[2].matchAll(/:\s*"([a-z][a-z0-9_]*)"/g)].map((v) => v[1]);
            if (values.length) own.set(`${m[1]}[]`, values);
        }
        constants.set(file, own);
        for (const [name, values] of own) everywhere.set(name, [...(everywhere.get(name) || []), ...values]);
    }
    const lookup = (file, name) => constants.get(file).get(name) || everywhere.get(name) || [];
    for (const [file, text] of texts) {
        for (const line of text.split('\n')) {
            let m;
            // source_type="x", void_source_type="x", source_type = "x" if … else "y"
            if ((m = line.match(/source_type\s*=\s*(?!=)(.*)$/))) {
                const rhs = m[1];
                quoted(rhs).forEach((k) => kinds.add(k));
                const name = rhs.match(/^([A-Z][A-Z0-9_]*)\s*(\[)?/);
                if (name) lookup(file, name[2] ? `${name[1]}[]` : name[1]).forEach((k) => kinds.add(k));
            }
            // source_type, source_id = "x", …
            if ((m = line.match(/source_type,\s*\w+\s*=\s*"([a-z][a-z0-9_]*)"/))) kinds.add(m[1]);
            // .source_type == "x"
            for (const c of line.matchAll(/source_type\s*==\s*"([a-z][a-z0-9_]*)"/g)) kinds.add(c[1]);
        }
        if (file.endsWith(path.join('services', 'voids.py'))) {
            quoted(text).filter((k) => k.endsWith('_void')).forEach((k) => kinds.add(k));
        }
        if (file.endsWith(path.join('routes', 'migration.py'))) {
            quoted(slice(text, 'SOURCES = {', '\n}\n')).filter((k) => k.endsWith('_import')).forEach((k) => kinds.add(k));
        }
    }
    return [...kinds].filter((k) => KIND.test(k)).sort();
}

const KINDS = serverSourceTypes();

// A kind's base: what is left after its _void/_edit/_apply ends.
function base(kind) {
    for (const end of ['_void', '_edit', '_apply']) {
        if (kind.endsWith(end) && kind.length > end.length) return base(kind.slice(0, -end.length));
    }
    return kind;
}

test('the scan finds the server\'s kinds, the reversal and the bank-feed entry among them', () => {
    for (const k of ['invoice', 'bill_void', 'job_cost', 'job_cost_void', 'job_cost_reversal',
        'job_cost_reversal_void', 'bank_entry', 'payment_apply', 'invoice_edit', 'wip_adjustment',
        'xero_import', 'qb_ledger_import', 'accountants_copy', 'inventory_adjustment']) {
        assert.ok(KINDS.includes(k), `${k} is found in app/`);
    }
    assert.ok(KINDS.length > 60, `${KINDS.length} kinds`);
});

test('sourceWord lists a word for every kind the server posts', () => {
    const missing = KINDS.filter((k) => !LISTED.has(base(k)));
    assert.deepEqual(missing, [], 'kinds with no word in sourceWord');
});

for (const mode of ['business', 'construction', 'nonprofit']) {
    test(`no posting kind shows its internal key (${mode})`, () => {
        const { JobsPage, sourceWord } = context(mode);
        for (const k of KINDS) {
            for (const [where, word] of [['sourceWord', sourceWord(k)], ['sourceLabel', JobsPage.sourceLabel(k)]]) {
                assert.ok(!word.includes('_'), `${where}(${k}) = ${word}`);
                assert.ok(/^[A-Z]/.test(word), `${where}(${k}) = ${word}`);
            }
        }
    });
}

test('a nonprofit names an accrual\'s reversal a grant cost reversal everywhere', () => {
    const { JobsPage, sourceWord } = context('nonprofit');
    assert.equal(sourceWord('job_cost'), 'Grant cost');
    assert.equal(sourceWord('job_cost_reversal'), 'Grant cost reversal');
    assert.equal(sourceWord('job_cost_reversal_void'), 'Grant cost reversal void');
    assert.equal(sourceWord('job_deposit'), 'Grant deposit');
    assert.equal(JobsPage.sourceLabel('job_cost_reversal'), 'Grant cost reversal');
    assert.equal(JobsPage.sourceLabel('bank_entry'), 'Bank entry');
    // the words it already had on the grant's tabs stay
    assert.equal(JobsPage.sourceLabel('job_cost'), 'Grant cost');
    assert.equal(JobsPage.sourceLabel('job_cost_void'), 'Void grant cost');
    assert.equal(JobsPage.sourceLabel('invoice', 'Donation Receipt'), 'Donation Receipt');
    assert.equal(JobsPage.sourceLabel('sales_receipt'), 'Donation');
});

for (const mode of ['business', 'construction']) {
    test(`a ${mode} reads job cost reversal and bank entry, and keeps every word it had`, () => {
        const { JobsPage, sourceWord } = context(mode);
        assert.equal(sourceWord('job_cost_reversal'), 'Job cost reversal');
        assert.equal(sourceWord('job_deposit'), 'Job deposit');
        assert.equal(JobsPage.sourceLabel('job_cost_reversal'), 'Job cost reversal');
        assert.equal(JobsPage.sourceLabel('bank_entry'), 'Bank entry');
        assert.equal(JobsPage.sourceLabel(''), 'Entry');
        assert.equal(JobsPage.sourceLabel(null), 'Entry');
        const before = {
            invoice: 'Invoice', bill: 'Bill', expense: 'Expense', cc_charge: 'Card charge', manual: 'Journal',
            credit_memo: 'Credit memo', vendor_credit: 'Vendor credit', vendor_credit_void: 'Void vendor credit',
            sales_receipt: 'Sales receipt', deposit: 'Deposit', check: 'Check', job_cost: 'Job cost',
            job_cost_void: 'Void job cost', expense_void: 'Void expense', bill_void: 'Void bill',
            payroll: 'Payroll', payroll_void: 'Void payroll',
        };
        for (const [k, word] of Object.entries(before)) assert.equal(JobsPage.sourceLabel(k), word, k);
        // a kind sourceWord spelled out before reads the same now that it is listed
        for (const k of ['wip_adjustment', 'wip_reversal', 'accountants_copy', 'qbo_carry_bill_void',
            'qbo_carry_vendor_credit_void', 'qbo_carry_bill_payment_void']) {
            const spelled = k.replace(/_/g, ' ');
            assert.equal(sourceWord(k), spelled.charAt(0).toUpperCase() + spelled.slice(1), k);
        }
    });
}

test('a nonprofit names an invoice\'s void by the invoice\'s own document', () => {
    const { JobsPage } = context('nonprofit');
    assert.equal(JobsPage.sourceLabel('invoice_void', 'Invoice'), 'Void invoice');
    assert.equal(JobsPage.sourceLabel('invoice_void', 'Pledge'), 'Void pledge');
    assert.equal(JobsPage.sourceLabel('invoice_void', 'Donation Receipt'), 'Void donation receipt');
    assert.equal(JobsPage.sourceLabel('invoice_edit', 'Invoice'), 'Invoice edit');
    assert.equal(JobsPage.sourceLabel('invoice', 'Invoice'), 'Invoice');
});

for (const mode of ['business', 'construction', 'nonprofit']) {
    test(`every void on a job's rows reads "Void …" (${mode})`, () => {
        const { JobsPage } = context(mode);
        for (const k of KINDS.filter((kind) => kind.endsWith('_void'))) {
            assert.match(JobsPage.sourceLabel(k), /^Void [^ ]/, k);
        }
        const job = mode === 'nonprofit' ? 'grant' : 'job';
        assert.equal(JobsPage.sourceLabel('credit_memo_void'), 'Void credit memo');
        assert.equal(JobsPage.sourceLabel('job_cost_reversal_void'), `Void ${job} cost reversal`);
        assert.equal(JobsPage.sourceLabel('qbo_carry_bill_void'), 'Void qbo carry bill');
        assert.equal(JobsPage._inSentence('QuickBooks import'), 'QuickBooks import');
    });
}

// The ledger's Source and Type words (General Ledger, an account's
// drill-down, the register, the Journal view) name a nonprofit's invoice row
// by its own document, which the server hands each row as doc_label.
test('a nonprofit\'s ledger names each invoice row by its own document', () => {
    const { sourceWord } = context('nonprofit');
    assert.equal(sourceWord('invoice', null, 'Invoice'), 'Invoice');
    assert.equal(sourceWord('invoice', null, 'Pledge'), 'Pledge');
    assert.equal(sourceWord('invoice', null, 'Donation Receipt'), 'Donation Receipt');
    assert.equal(sourceWord('invoice_void', null, 'Invoice'), 'Invoice void');
    assert.equal(sourceWord('invoice_edit', null, 'Pledge'), 'Pledge edit');
    // a row the server named nothing reads the company's word, as before
    assert.equal(sourceWord('invoice'), 'Pledge');
    // only an invoice row takes a document name
    assert.equal(sourceWord('bill', null, 'Invoice'), 'Bill');
    assert.equal(sourceWord('invoice', 'Invoice', 'Pledge'), 'Invoice (imported)');
});

for (const mode of ['business', 'construction']) {
    test(`${mode}: every invoice row reads Invoice in the ledger`, () => {
        const { sourceWord } = context(mode);
        assert.equal(sourceWord('invoice', null, 'Sales Receipt'), 'Invoice');
        assert.equal(sourceWord('invoice_void', null, null), 'Invoice void');
    });
}
