// A company's own tax lines (#1574): the Tax Reports page draws the
// worksheet chosen under Tax Lines and lists the accounts on no line, and the
// Tax Lines page draws each line and each account's picker. Real renders of
// app/static/js/tax.js in a vm, with the API answered here.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function load(entity, answers, sent) {
    const context = {
        window: {},
        App: { settings: entity ? { entity } : {}, navigate() {} },
        API: {
            async get(url) {
                for (const [prefix, value] of Object.entries(answers)) if (url.startsWith(prefix)) return value;
                throw new Error(`no answer for ${url}`);
            },
            async put(url, body) { sent.push(['PUT', url, body]); return {}; },
            async post(url, body) { sent.push(['POST', url, body]); return {}; },
            async del(url) { sent.push(['DELETE', url]); return {}; },
        },
        escapeHtml: value => String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        formatCurrency: value => `$${Number(value || 0).toFixed(2)}`,
        accountLabel: (a, name, sep) => [a.account_number, name].filter(Boolean).join(sep || ' '),
        accountWords: (a, name, sep) => [a.account_number, name].filter(Boolean).join(sep || ' '),
        hint: () => '<span class="hint-wrap"></span>',
        T: s => s,
        toast() {},
        document: { querySelectorAll: () => [] },
        $: () => null,
    };
    vm.createContext(context);
    // the row's buttons are drawn by utils.js's rowAction (#1647)
    const utils = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
    vm.runInContext(utils.slice(utils.indexOf('let _rowActionSeq = 0;'), utils.indexOf('// An unavailable row action (rowAction) does nothing')), context);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/tax.js'), 'utf8');
    return vm.runInContext(src + '\n({ TaxPage, TaxLinesPage });', context);
}

const NONPROFIT = { entity_type: '', label: 'a nonprofit', return_form: 'Form 990', schedule_c: false, nonprofit: true };
const WORKSHEETS = [
    { worksheet: 'schedule_c', form: 'Schedule C' },
    { worksheet: 'own', form: 'Own tax lines' },
];

test('a worksheet chosen under Tax Lines is the one the page draws, for a nonprofit too', async () => {
    const sent = [];
    const { TaxPage } = load(NONPROFIT, { '/tax/worksheets': { chosen: 'own', draws: 'own', worksheets: WORKSHEETS } }, sent);
    const html = await TaxPage.render();
    assert.match(html, /Tax Reports — Own tax lines/);
    assert.match(html, /onclick="TaxPage\.generate\(\)"/);
    assert.match(html, /href="#\/tax\/lines"/);
    assert.match(html, /a worksheet for preparing a tax return\. It is not a filed form and not tax advice/);
    assert.equal(TaxPage._reportPath(TaxPage._entityInfo(), TaxPage._chosen), '/tax/return');
});

test('with none chosen a nonprofit is still told Form 990, and pointed at Tax Lines', async () => {
    const { TaxPage } = load(NONPROFIT, { '/tax/worksheets': { chosen: null, draws: null, worksheets: WORKSHEETS } }, []);
    const html = await TaxPage.render();
    assert.match(html, /files Form 990, not Schedule C/);
    assert.match(html, /set them up under Tax Lines/);
    assert.match(html, /href="#\/tax\/lines"/);
    assert.doesNotMatch(html, /TaxPage\.generate/);
});

test('accounts on no tax line are listed with what they leave out of the totals', () => {
    const { TaxPage } = load(null, {}, []);
    const html = TaxPage._unassigned({
        unassigned: [{ account_number: '6960', account_name: 'Bad Debt Expense', amount: 37 }],
        unassigned_net: -37,
    });
    assert.match(html, /On no tax line/);
    assert.match(html, /1 account with activity in the period is on no tax line/);
    assert.match(html, /\$-37\.00 of net income/);
    assert.match(html, /Bad Debt Expense/);
    assert.match(html, /<th scope="col">/);
    assert.equal(TaxPage._unassigned({ unassigned: [] }), '');
});

test('a summary row with no line number prints the words alone', () => {
    const { TaxPage } = load(null, {}, []);
    const rows = TaxPage._summaryRows({
        summary: [{ key: 'net_profit', label: 'Net income (loss)', line: '' }],
        net_profit: 10,
    });
    assert.match(rows, /Net income \(loss\)<\/span>/);
    assert.doesNotMatch(rows, /\(line /);
});

const SHEET = {
    worksheet: 'schedule_c', form: 'Schedule C', saved: false,
    starting_set: 'schedule_c', starting_set_name: "Schedule C, SlowBooks Pro's original lines", source: 'The lines.',
    kinds: [{ value: 'receipts', label: 'Gross receipts' }, { value: 'expense', label: 'Expense or deduction' }],
    starting_sets: [{ key: 'schedule_c', name: 'original', source: 'a' }, { key: 'schedule_c_2026', name: '2026', source: 'b' }],
    lines: [
        { key: '1', code: '1', label: 'Gross receipts or sales', kind: 'receipts', text: 'Line 1 - Gross receipts or sales', accounts: 1 },
        { key: '12', code: '12', label: 'Depletion', kind: 'expense', text: 'Line 12 - Depletion', accounts: 0 },
        { key: '18', code: '18', label: 'Office expense', kind: 'expense', text: 'Line 18 - Office expense', accounts: 1 },
    ],
    accounts: [
        { id: 7, account_number: '4000', name: 'Service Income', account_type: 'income', is_active: true, line: '1', default_line: '1', placed: false },
        { id: 9, account_number: '6400', name: 'Office Supplies', account_type: 'expense', is_active: true, line: null, default_line: '18', placed: true },
    ],
};

test('the Tax Lines page draws each line and each account\'s picker', async () => {
    const { TaxLinesPage } = load(null, {
        '/tax/worksheets/': SHEET,
        '/tax/worksheets': { chosen: null, draws: 'schedule_c', entity_worksheet: 'schedule_c', worksheets: WORKSHEETS },
    }, []);
    const html = await TaxLinesPage.render();
    assert.match(html, /Tax Lines — Schedule C/);
    assert.match(html, /<option value="" selected>Follow the entity type \(Schedule C\)<\/option>/);
    assert.match(html, /exactly as SlowBooks Pro ships it/);
    // only a line no account is on can be removed: the other's Remove is
    // in its place, unavailable, saying why (#1647)
    assert.match(html, /<button class="btn btn-sm btn-secondary" data-destructive data-write aria-label="Remove Line 12 - Depletion" onclick="[^"]*">Remove<\/button>/);
    assert.match(html, /aria-label="Remove Line 18 - Office expense" onclick="[^"]*" aria-disabled="true" data-unavailable title="Accounts are on this line: move them to another line first"/);
    // the first line cannot move up, the last cannot move down
    assert.match(html, /aria-label="Move Line 1 - Gross receipts or sales up" disabled/);
    assert.match(html, /aria-label="Move Line 18 - Office expense down" disabled/);
    // every picker is named for its account and starts at its place
    assert.match(html, /aria-label="Tax line for 4000 Service Income"/);
    assert.match(html, /data-was="__default"[^>]*data-account-id="7"/);
    assert.match(html, /data-was="__none"[^>]*data-account-id="9"/);
    assert.match(html, /<option value="__none" selected>No tax line<\/option><\/select>/);
    assert.match(html, /Default: Line 18 - Office expense/);
    // the controls that change something are hidden from a read-only sign-in
    for (const m of html.matchAll(/<button[^>]*onclick="TaxLinesPage\.(\w+)/g)) {
        assert.match(m[0], /data-write/, m[1]);
    }
});

test('saving sends only the accounts whose picker moved', async () => {
    const sent = [];
    const { TaxLinesPage } = load(null, {}, sent);
    TaxLinesPage._slug = 'schedule_c';
    const pickers = [
        { value: '22', dataset: { was: '__default', accountId: '7' } },
        { value: '__none', dataset: { was: '__none', accountId: '9' } },
        { value: '__default', dataset: { was: '18', accountId: '11' } },
    ];
    TaxLinesPage._changed = () => pickers.filter(p => p.value !== p.dataset.was);
    await TaxLinesPage.saveAccounts();
    assert.deepEqual(JSON.parse(JSON.stringify(sent)), [['PUT', '/tax/worksheets/schedule_c/accounts', { accounts: [
        { account_id: 7, line: '22', use_default: false },
        { account_id: 11, line: null, use_default: true },
    ] }]]);
});

// Round 13: an Own tax lines worksheet with no lines draws a sentence that
// says how to add one, not an empty table.
const REPORT = {
    form: 'Own tax lines', worksheet: 'own', lines: [], worksheet_lines: 0,
    summary: [{ key: 'net_profit', label: 'Net income (loss)', line: '' }], net_profit: 0,
    unassigned: [{ account_number: '4000', account_name: 'Service Income', amount: 325 }], unassigned_net: 325,
};

test('a report from a worksheet with no lines says how to add one, with no empty table', () => {
    const { TaxPage } = load(null, {}, []);
    const html = TaxPage._reportHtml(REPORT);
    assert.match(html, /The Own tax lines worksheet has no lines yet, so nothing is totalled on one\. Add a line under <a href="#\/tax\/lines">Tax Lines<\/a> with \+ Add Line/);
    assert.doesNotMatch(html, /<th scope="col">Tax Line<\/th>/);
    // the totals and the accounts on no line are still there
    assert.match(html, /Net income \(loss\)/);
    assert.match(html, /On no tax line/);
    assert.match(html, /Service Income/);
    // lines with no activity in the period say so instead
    const quiet = TaxPage._reportHtml({ ...REPORT, worksheet_lines: 3 });
    assert.match(quiet, /No account on a tax line has activity in this period\./);
    assert.doesNotMatch(quiet, /<table>/);
    // a worksheet with activity on its lines draws the table as before
    const drawn = TaxPage._reportHtml({ ...REPORT, worksheet_lines: 1, lines: [
        { line: 'Program service revenue', total: 325, accounts: [{ account_number: '4000', account_name: 'Service Income', amount: 325 }] },
    ] });
    assert.match(drawn, /<th scope="col">Tax Line<\/th>/);
    assert.doesNotMatch(drawn, /tax-report-no-lines/);
});

test('the Tax Lines page of a worksheet with no lines says so and keeps + Add Line', async () => {
    const own = { ...SHEET, worksheet: 'own', form: 'Own tax lines', lines: [], starting_set: 'empty', starting_set_name: 'No lines: build your own' };
    const { TaxLinesPage } = load(null, {
        '/tax/worksheets/': own,
        '/tax/worksheets': { chosen: 'own', draws: 'own', entity_worksheet: null, worksheets: WORKSHEETS },
    }, []);
    const html = await TaxLinesPage.render();
    assert.match(html, /This worksheet has no lines yet\. Add one with \+ Add Line below, or start over from a set\./);
    assert.doesNotMatch(html, /aria-labelledby="tax-lines-lines-heading"/);
    // + Add Line is a real button, so Tab reaches it
    assert.match(html, /<button class="btn btn-primary" data-write onclick="TaxLinesPage\.showLineForm\(\)">\+ Add Line<\/button>/);
});
