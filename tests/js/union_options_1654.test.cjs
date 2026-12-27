// Union Payroll (#1654): the sheet's options on the screens. The time
// entry form shows only the fields the sheets in force turn on (the
// overtime rule's split of the day's hours, the daily minimum, the "no
// employer contributions" box, premiums and allowances); a split typed by
// hand is marked and kept; the sheet editor's weekday, holidays and
// multiplier choices; the employee's union options; the breakdown's added
// lines. The server side is tests/test_union_options_1654.py. Every name
// and number is made up.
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
        escapeHtml: esc,
        formatDate: d => String(d),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        Terms: { text: s => s },
        window: {},
        document: { querySelectorAll: () => [], getElementById: () => null },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'union_payroll.js'), 'utf8'), ctx);
    vm.runInContext('this.UnionPage = UnionPage;', ctx);
    return ctx.UnionPage;
}

const CTX = {
    work_sheet: { id: 1, label: 'Sheet A', local_id: 1 },
    home_sheet: { id: 1, label: 'Sheet A' },
    overtime_rule: 'over 8 hours a day at 1.5x',
    daily_minimum_hours: 4,
    no_contribution_hours: true,
    extras: [
        { id: 5, name: 'Height <hi>', kind: 'premium_per_hour', amount: 2, taxable: true },
        { id: 6, name: 'Parking', kind: 'daily_allowance', amount: 10, taxable: false },
    ],
    split: { regular: 8, overtime: 2, doubletime: 0, rule: 'over 8 hours a day at 1.5x' },
};

test('the form shows only what the sheets turn on', () => {
    const U = load();
    const none = { work_sheet: { label: 'Sheet A' }, overtime_rule: null, daily_minimum_hours: null, no_contribution_hours: false, extras: [] };
    assert.equal(U.entryOptionsHtml(none, {}), '');
    assert.equal(U.entryOptionsHtml(null, {}), '');
    const html = U.entryOptionsHtml(CTX, { total: 10, byHand: false, extras: new Set([6]) });
    assert.match(html, /over 8 hours a day at 1\.5x/);
    assert.match(html, /<label for="te-union-total">Hours worked that day<\/label>/);
    assert.match(html, /id="te-union-total"[^>]*value="10"/);
    assert.match(html, /name="union_split_by_hand"/);
    assert.match(html, /paid 4 hours at straight time/);
    assert.match(html, /name="union_no_contribution"/);
    assert.match(html, /Height &lt;hi&gt; \(\$2\.00 an hour\)/);
    assert.match(html, /name="union_extra_6" value="true" style="width:auto;" checked/);
    assert.match(html, /Parking \(\$10\.00 for the day, not taxed\)/);
    assert.doesNotMatch(html, /name="union_extra_5"[^>]*checked/);
    // only the extras: no rule box, no school-day box
    const only = U.entryOptionsHtml({ ...none, extras: CTX.extras }, {});
    assert.doesNotMatch(only, /te-union-total|union_no_contribution/);
    assert.match(only, /union_extra_5/);
});

test('the split fills the boxes unless it was changed by hand', () => {
    const U = load();
    assert.deepEqual({ ...U.splitToFill(CTX.split, false) }, { regular_hours: '8.00', overtime_hours: '2.00', doubletime_hours: '0.00' });
    assert.equal(U.splitToFill(CTX.split, true), null);
    assert.equal(U.splitToFill(null, false), null);
});

test('typing a split box while a rule shows marks it changed by hand', () => {
    const U = load();
    for (const f of ['regular_hours', 'overtime_hours', 'doubletime_hours']) assert.equal(U.marksByHand(f, true), true);
    assert.equal(U.marksByHand('regular_hours', false), false); // no rule: hours are always typed
    assert.equal(U.marksByHand('date', true), false);
});

test('the payload carries the mark, the box and the chosen extras', () => {
    const U = load();
    const data = U.timeEntryPayload({
        union_classification_id: '', union_split_by_hand: 'true', union_no_contribution: 'true',
        union_extra_5: 'true', union_extra_6: 'true', hours_regular: 8,
    });
    assert.equal(data.union_split_by_hand, true);
    assert.equal(data.union_no_contribution, true);
    assert.deepEqual([...data.union_extra_ids], [5, 6]);
    assert.ok(!('union_extra_5' in data));
    // a form without the options sends none of them
    const plain = U.timeEntryPayload({ union_classification_id: '10' });
    assert.ok(!('union_split_by_hand' in plain) && !('union_extra_ids' in plain));
});

test('the sheet editor: weekday, holidays and the multiplier choices', () => {
    const U = load();
    const reg = [
        { key: 'week_starts_on', kind: 'weekday', label: 'The pay week starts on', help: 'h', weekdays: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] },
        { key: 'holidays', kind: 'dates', label: 'Holidays', help: 'h' },
        { key: 'overtime_rule', kind: 'group', label: 'Overtime rule', help: 'h', fields: [
            { key: 'daily_after_hours', label: 'Overtime after hours in a day', low: 1, high: 24, choices: null },
            { key: 'saturday_multiplier', label: 'Saturday multiplier', low: 1, high: 4, choices: [1, 1.5, 2] },
        ] },
    ];
    const out = U.optionsPayload({
        'opt-week_starts_on': '7', 'opt-holidays': '2026-07-03\n2026-12-25, 2027-01-01',
        'opt-overtime_rule-daily_after_hours': '8', 'opt-overtime_rule-saturday_multiplier': '1.5',
    }, reg);
    assert.deepEqual(JSON.parse(JSON.stringify(out)), {
        week_starts_on: 7, holidays: ['2026-07-03', '2026-12-25', '2027-01-01'],
        overtime_rule: { daily_after_hours: 8, saturday_multiplier: 1.5 },
    });
    const sel = U.optionFieldHtml('uso-overtime_rule', reg[2], reg[2].fields[1], { saturday_multiplier: 2 });
    assert.match(sel, /<label for="uso-overtime_rule-saturday_multiplier">Saturday multiplier<\/label>/);
    assert.match(sel, /<option value="2" selected>2x<\/option>/);
    assert.match(sel, /<option value="">Not set<\/option>/);
    const html = U.headerHtml({ id: 1, local_id: 1, label: 'S', effective_from: '2026-06-01', options: { week_starts_on: 7, holidays: ['2026-07-03'] } }, reg);
    assert.match(html, /<option value="7" selected>Sunday<\/option>/);
    assert.match(html, /<textarea id="uso-holidays" name="opt-holidays"[^>]*>2026-07-03<\/textarea>/);
});

test('extras keep their id so the entries that chose them keep them', () => {
    const U = load();
    const out = U.extrasPayload({ 'x-0-id': '5', 'x-0-name': 'Height', 'x-0-kind': 'premium_per_hour', 'x-0-amount': '2', 'x-0-taxable': 'on', 'x-1-name': 'New', 'x-1-kind': 'daily_allowance', 'x-1-amount': '10', 'x-1-taxable': '' });
    assert.equal(out[0].id, 5);
    assert.ok(!('id' in out[1]));
    assert.match(U._extraRow({ id: 5, name: 'Height' }, 0), /<input type="hidden" name="x-0-id" value="5">/);
});

test("the employee's union options: step hours and the funds the member chooses", () => {
    const U = load();
    const html = U.employeeOptionsFieldsHtml({ step_hours: 95, step: { advance_after_hours: 100, advance_to: 'Apprentice 2' }, choosable_funds: [{ id: 9, name: 'Building <b>', on: true }] });
    assert.match(html, /<label for="emp-union-step-hours">Hours toward the next step<\/label>/);
    assert.match(html, /value="95"/);
    assert.match(html, /After 100 hours: Apprentice 2\./);
    assert.match(html, /name="union_optin_9" style="width:auto;" checked> Building &lt;b&gt;/);
    const data = { first_name: 'Uma', union_step_hours: '12.5', union_optin_9: 'on', union_optin_10: '' };
    assert.deepEqual(JSON.parse(JSON.stringify(U.takeEmployeeExtras(data))), { step_hours: 12.5, opt_in_fund_ids: [9] });
    assert.deepEqual(Object.keys(data), ['first_name']);
    assert.equal(U.takeEmployeeExtras({ first_name: 'Pat' }), null); // no union section
});

test('the breakdown names the lines the options add', () => {
    const U = load();
    const base = { local_name: 'Test Local 30', sheet_label: 'Sheet A', classification_name: 'Journeyman', wage: 40, hours_regular: 3, hours_overtime: 0, hours_doubletime: 0, amount: 120 };
    const stub = {
        employee_id: 1,
        union_wages: [
            { ...base, line_kind: null, hours_regular: 5, amount: 200 },
            { ...base, line_kind: 'minimum' },
            { ...base, line_kind: 'premium', extra_name: 'Height', wage: 2, amount: 6 },
            { ...base, line_kind: 'allowance', extra_name: 'Parking', wage: 10, days: 3, amount: 30, taxable: false },
        ],
        union_funds: [],
    };
    const html = U.payBreakdownHtml(stub, 'Uma Example');
    assert.match(html, /<td>Minimum daily hours \(Journeyman\)<\/td>/);
    assert.match(html, /<td>Height premium \(Journeyman\)<\/td>/);
    assert.match(html, /<td>Parking \(not taxed, added to net pay\)<\/td>/);
    assert.match(html, /colspan="3">3 days<\/td>/);
});

test('the pay stub setting reads on or off', () => {
    const U = load();
    assert.match(U.stubSettingHtml(true), /id="union-stub-employer"[^>]*checked/);
    assert.doesNotMatch(U.stubSettingHtml(false), /style="width:auto" checked/);
    assert.match(U.stubSettingHtml(true), /Show employer fund contributions on union pay stubs<\/label>/);
});
