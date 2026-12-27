// Union Payroll, piece 4 (#1654): the Labor Rate Sheet section on the Union
// Payroll page. The figuring is the server's
// (tests/test_union_labor_rate_1654.py); this checks how the page asks for
// it, draws it and sends a setup. Every name and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load() {
    const ctx = {
        console,
        URLSearchParams,
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-12-20',
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        hintList: about => `<span class="hint-list" data-about="${about}"></span>`,
        setTimeout: () => 0,
        window: {},
        document: { querySelectorAll: () => [], getElementById: () => null },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'union_payroll.js'), 'utf8'), ctx);
    vm.runInContext('this.UnionPage = UnionPage;', ctx);
    return ctx;
}

const line = (kind, label, words, amounts) => ({ kind, label, words, amounts });
const REP = {
    local_id: 1, local_name: 'Test Local 30', local_words: 'Example Union Local 30', trade_words: 'Example Trade <T>',
    sheet_id: 4, sheet_label: 'Test Sheet A', dates_words: 'from 06/01/2026, with no end',
    setup_id: 2, setup_name: 'Test Contractor A', prepared_for: 'Example GC', project: '',
    columns: [{ key: 'st', title: 'Straight time' }, { key: 'ot', title: 'Time and a half' }, { key: 'dt', title: 'Double time' }],
    blocks: [
        { classification_id: 7, classification: 'Journeyman', total: [50, 70, 90], lines: [
            line('wage', 'Base wage', '$40.00/hr', [40, 60, 80]),
            line('fund', 'Health', '$10.00/hr worked', [10, 10, 10]),
            line('subtotal', 'Subtotal (cost)', '', [50, 70, 90]),
            line('total', 'Total hourly rate', '', [50, 70, 90]),
        ] },
        { classification_id: 8, classification: 'Foreman', total: [55, 77.5, 100], lines: [
            line('wage', 'Base wage', '$45.00/hr', [45, 67.5, 90]),
            line('fund', 'Health', '$10.00/hr worked', [10, 10, 10]),
            line('subtotal', 'Subtotal (cost)', '', [55, 77.5, 100]),
            line('total', 'Total hourly rate', '', [55, 77.5, 100]),
        ] },
    ],
    monthly_notes: [{ text: 'Assessment: $25.00 a month for each member (Journeyman, Foreman), billed by the month, not in the hourly rates above.' }],
};

test('the sheet address carries the sheet, setup, each classification and the words typed', () => {
    const { UnionPage } = load();
    assert.equal(UnionPage.laborRateQuery({ sheet_id: 4, local_id: 1, setup_id: 2, class_ids: [7, 8], prepared_for: ' Example GC ', project: '' }),
        'sheet_id=4&setup_id=2&class_ids=7&class_ids=8&prepared_for=Example+GC');
    // no sheet chosen: the local's sheet in force today; no setup: the default
    assert.equal(UnionPage.laborRateQuery({ local_id: 1, class_ids: [] }), 'local_id=1');
    // what a person types can't break out of the Print button's quotes
    assert.match(UnionPage.laborRateQuery({ sheet_id: 4, project: `A'B"<C>` }), /project=A%27B%22%3CC%3E/);
});

test('the sheets are choices newest first, the one in force today marked and chosen', () => {
    const { UnionPage } = load();
    const sheets = [{ id: 3, label: 'Sheet 2025' }, { id: 4, label: 'Sheet 2026 <A>' }];
    const html = UnionPage.laborSheetOptions(sheets, 4, null);
    assert.match(html, /^<option value="4" selected>Sheet 2026 &lt;A&gt; \(in force today\)<\/option><option value="3" >Sheet 2025<\/option>$/);
    assert.match(UnionPage.laborSheetOptions(sheets, 4, '3'), /<option value="3" selected>/);
});

test('the classifications with a wage are boxes, the active ones ticked', () => {
    const { UnionPage } = load();
    const classes = [
        { id: 7, name: 'Journeyman', is_active: true },
        { id: 8, name: 'Foreman', is_active: false },
        { id: 9, name: 'Helper', is_active: true },
    ];
    const html = UnionPage.laborClassBoxes(classes, [7, 8]);
    assert.match(html, /value="7" style="width:auto;" checked> Journeyman/);
    assert.match(html, /value="8" style="width:auto;" > Foreman \(inactive\)/);
    assert.doesNotMatch(html, /Helper/);
    assert.match(UnionPage.laborClassBoxes(classes, []), /gives no classification a wage/);
});

test('the setups are choices with the default chosen; none saved is the starting figures', () => {
    const { UnionPage } = load();
    const setups = [{ id: 2, name: 'Test Contractor A', is_default: true }, { id: 5, name: 'Test Contractor B', is_default: false }];
    assert.match(UnionPage.laborSetupOptions(setups), /<option value="2" selected>Test Contractor A \(default\)<\/option>/);
    assert.match(UnionPage.laborSetupOptions(setups, 5), /<option value="5" selected>Test Contractor B<\/option>/);
    assert.match(UnionPage.laborSetupOptions([]), /Starting figures/);
    assert.equal(UnionPage.laborLastWords({ last_sheet_label: 'Test Sheet A', last_local_name: 'Test Local 30', last_printed_at: '2026-12-01T10:00:00+00:00' }),
        'This setup was last printed from "Test Sheet A" of Test Local 30, 2026-12-01.');
    assert.equal(UnionPage.laborLastWords({}), '');
});

test('the sheet draws a summary and a four-column table per classification', () => {
    const { UnionPage } = load();
    const html = UnionPage.laborRateHtml(REP, 'sheet_id=4&setup_id=2');
    // never a wide page: classifications go down, the three columns across
    assert.doesNotMatch(html, /data-page-wide/);
    assert.equal((html.match(/<table /g) || []).length, 1 + 2);
    assert.match(html, /<th scope="row" style="text-align:left;">Journeyman<\/th><td class="amount">\$50\.00<\/td><td class="amount">\$70\.00<\/td><td class="amount">\$90\.00<\/td>/);
    assert.match(html, /aria-label="Labor rate, Foreman"/);
    // every row: its heading and three amounts
    const fmRows = html.split('aria-label="Labor rate, Foreman"')[1].split('<tbody>')[1].split('</tbody>')[0].split('</tr>').filter(r => r.includes('<th'));
    assert.equal(fmRows.length, 4);
    for (const r of fmRows) assert.equal((r.match(/<td class="amount">/g) || []).length, 3);
    assert.match(html, /\$77\.50/);
    assert.match(html, /\$10\.00\/hr worked/);
    assert.match(html, /Example Trade &lt;T&gt;/);
    assert.match(html, /Prepared for Example GC/);
    assert.match(html, /Assessment: \$25\.00 a month/);
    assert.match(html, /\/api\/union\/labor-rate\/print\?sheet_id=4&setup_id=2/);
    assert.match(html, /\/api\/union\/labor-rate\/csv\?sheet_id=4&setup_id=2/);
    assert.match(html, /\/api\/union\/labor-rate\/pdf\?sheet_id=4&setup_id=2/);
});

test('a setup is sent with its overrides and added lines, blanks left out', () => {
    const { UnionPage } = load();
    const values = {
        name: ' Test Contractor A ', prepared_for: '', is_default: 'on',
        ss_percent: '6.2', medicare_percent: '1.45', futa_percent: '', suta_percent: '2',
        wc_percent: '10', wc_include_overtime_premium: '', gl_percent: '2', gl_base: 'wages_fringes',
        overhead_percent: '10', profit_percent: '10', profit_base: 'subtotal_overhead', notes: '',
        'wc-7-percent': '', 'wc-7-code': '', 'wc-9-percent': '5', 'wc-9-code': '1000',
        'x-3-name': 'Safety', 'x-3-kind': 'percent', 'x-3-amount': '1', 'x-3-base': 'subtotal', 'x-3-scales': 'on',
        'x-0-name': 'Small tools', 'x-0-kind': 'per_hour', 'x-0-amount': '1', 'x-0-base': 'base_wage', 'x-0-scales': '',
        'x-1-name': '  ', 'x-1-kind': 'per_hour', 'x-1-amount': '5', 'x-1-base': 'base_wage', 'x-1-scales': '',
    };
    const body = UnionPage.laborSetupPayload(values, [7, 9]);
    assert.equal(body.name, 'Test Contractor A');
    assert.equal(body.prepared_for, null);
    assert.equal(body.is_default, true);
    assert.equal(body.futa_percent, '0');
    assert.equal(body.suta_percent, '2');
    assert.equal(body.wc_include_overtime_premium, false);
    assert.deepEqual(JSON.parse(JSON.stringify(body.wc_overrides)), [{ classification_id: 9, percent: '5', code: '1000' }]);
    assert.deepEqual(JSON.parse(JSON.stringify(body.extra_lines)), [
        { name: 'Small tools', kind: 'per_hour', amount: '1', base: 'base_wage', scales: false },
        { name: 'Safety', kind: 'percent', amount: '1', base: 'subtotal', scales: true },
    ]);
});

test('every box of the setup form has a name a screen reader says', () => {
    const { UnionPage } = load();
    const row = UnionPage._lrExtraRow({ name: 'Bond', kind: 'per_hour', amount: 0.5, base: 'base_wage', scales: true }, 2);
    const boxes = row.match(/<(input|select)\b[^>]*>/g);
    assert.equal(boxes.length, 5);
    for (const b of boxes) assert.match(b, /aria-label="Added line 3, /);
    assert.match(row, /aria-label="Remove added line 3"/);
});

test('the local box starts on a union local, though a wage determination sorts ahead of it', () => {
    const { UnionPage } = load();
    const locals = [
        { id: 7, name: 'A County Determination', kind: 'prevailing_wage', is_active: true },
        { id: 3, name: 'Test Local 30', kind: 'union', is_active: true },
    ];
    let html;
    try { html = UnionPage.laborRateFormHtml(locals); } catch (e) { assert.fail(String(e)); }
    assert.match(html, /<option value="3" selected>/);
    assert.doesNotMatch(html, /<option value="7" selected>/);
    // only determinations on file: the first of them
    html = UnionPage.laborRateFormHtml([locals[0]]);
    assert.match(html, /<option value="7" selected>/);
});

test('a setup saved while a sheet is on the screen draws the sheet again', async () => {
    // The sheet shown was figured from the setup as it was; the PDF follows
    // the saved one, so the screen must too.
    for (const shown of [true, false]) {
        const ctx = load();
        const calls = [];
        ctx.toast = () => {};
        ctx.closeModal = () => {};
        ctx.API = {
            get: async url => { calls.push(`GET ${url}`); return url.endsWith('/setups') ? [] : { wc_overrides: [] }; },
            put: async url => { calls.push(`PUT ${url}`); return { id: 2 }; },
            post: async url => { calls.push(`POST ${url}`); return { id: 2 }; },
        };
        const UP = ctx.UnionPage;
        UP._lrFormClassIds = [];
        UP._values = () => ({ name: 'Test Contractor A' });
        UP.laborSetupPayload = () => ({ name: 'Test Contractor A', wc_overrides: [] });
        UP.laborLoadSetups = async id => { calls.push(`setups ${id}`); };
        UP.showLaborRate = async () => { calls.push('show'); };
        ctx.document.getElementById = id => (id === 'lr-out' ? { querySelector: sel => (shown && sel === '.lr-sheet' ? {} : null) } : null);
        await UP.saveLaborSetup({ preventDefault() {}, target: {} }, 2);
        assert.deepEqual(calls.filter(c => c === 'show' || c.startsWith('setups')), shown ? ['setups 2', 'show'] : ['setups 2']);
    }
});
