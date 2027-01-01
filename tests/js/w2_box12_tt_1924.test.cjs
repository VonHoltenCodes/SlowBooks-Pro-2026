// W-2 box 12 code TT on the Tax Forms page (#1924): the notes for the year
// chosen, the amount box for the employee chosen, and what Save sends. The
// server side is tests/test_w2_box12_tt_1924.py. Every name and number is
// made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const NOTE = 'Ann Example: 10.5 overtime hours on 2026 paychecks and no amount entered for box 12 code TT of the W-2.';
const YEAR = {
    year: 2026,
    codes: [{ code: 'TT', label: 'Qualified overtime compensation', from_year: 2026 }],
    employees: [
        { employee_id: 3, name: 'Ann Example', overtime_hours: '10.50', amounts: {} },
        { employee_id: 4, name: 'Bea Example', overtime_hours: '1.00', amounts: { TT: '212.00' } },
    ],
    notes: [NOTE],
};

function load({ year = '2026', emp = '', answer = YEAR, refuse = null } = {}) {
    const els = {
        'w2-year': { value: year },
        'w2-employee': { value: emp },
        'w2-box12-entered': { innerHTML: '' },
    };
    const ctx = {
        console, els, got: [], sent: [], toasts: [], shown: [],
        escapeHtml: esc,
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        toast: (text, kind) => { ctx.toasts.push([text, kind || '']); },
        AmountProblem: { show: (form, err) => { ctx.shown.push(err.message); return true; } },
        document: { getElementById: id => els[id] || null },
        window: { open: () => {} },
        API: {
            get: async url => { ctx.got.push(url); return answer; },
            put: async (url, data) => {
                ctx.sent.push([url, data]);
                if (refuse) throw Object.assign(new Error(refuse), { status: 422 });
            },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(ROOT, 'app/static/js/tax_forms.js'), 'utf8'), ctx);
    vm.runInContext('this.Page = TaxFormsPage;', ctx);
    return ctx;
}

const form = typed => ({ querySelector: () => ({ value: typed }) });
const submit = typed => ({ preventDefault() {}, target: form(typed) });

test('with no employee chosen the year\'s notes show, and no amount box', async () => {
    const ctx = load();
    await ctx.Page.loadEntered();
    const html = ctx.els['w2-box12-entered'].innerHTML;
    assert.deepEqual(ctx.got, ['/tax-forms/w2-box12?year=2026']);
    assert.match(html, /class="card note--caution" role="note"/);
    assert.ok(html.includes(esc(NOTE)));
    assert.ok(html.includes('Box 12 code TT: qualified overtime'));
    assert.ok(html.includes('Choose an employee above'));
    assert.ok(!html.includes('<input'));
});

test('the hint says what TT is and which part of overtime counts', async () => {
    const ctx = load();
    await ctx.Page.loadEntered();
    const html = ctx.els['w2-box12-entered'].innerHTML;
    assert.match(html, /data-about="Box 12 code TT: qualified overtime"/);
    assert.ok(html.includes('Fair Labor Standards Act'));
    assert.ok(html.includes('&quot;half&quot; of time-and-a-half'));
    assert.ok(html.includes('Enter 0 if none of the overtime qualifies'));
});

test('an employee with no amount has an empty amount box and the hours', async () => {
    const ctx = load({ emp: '3' });
    await ctx.Page.loadEntered();
    const html = ctx.els['w2-box12-entered'].innerHTML;
    assert.match(html, /<form id="w2-box12-form" onsubmit="TaxFormsPage\.saveEntered\(event\)"[^>]* data-amount-form>/);
    const box = html.match(/<input id="w2-box12-tt"[^>]*>/)[0];
    assert.ok(box.includes('type="number"') && box.includes('class="money"') && box.includes('step="any"'));
    assert.ok(box.includes('name="amount"') && box.includes('value=""'));
    assert.ok(!/\s(min|max)="/.test(box));
    assert.ok(html.includes('10.5 overtime hours on the 2026 paychecks.'));
    assert.ok(html.includes('<label for="w2-box12-tt">'));
});

test('an employee with an amount has it in the box; one hour is said as one', async () => {
    const ctx = load({ emp: '4' });
    await ctx.Page.loadEntered();
    const html = ctx.els['w2-box12-entered'].innerHTML;
    assert.ok(html.match(/<input id="w2-box12-tt"[^>]*>/)[0].includes('value="212.00"'));
    assert.ok(html.includes('1 overtime hour on the 2026 paychecks.'));
});

test('an employee the year does not list has no overtime hours', async () => {
    const ctx = load({ emp: '9' });
    await ctx.Page.loadEntered();
    const html = ctx.els['w2-box12-entered'].innerHTML;
    assert.ok(html.includes('No overtime hours on the 2026 paychecks.'));
    assert.ok(html.includes('value=""'));
});

test('a year before 2026 shows nothing and asks the server nothing', async () => {
    const ctx = load({ year: '2025', emp: '3' });
    ctx.els['w2-box12-entered'].innerHTML = 'old';
    await ctx.Page.loadEntered();
    assert.equal(ctx.els['w2-box12-entered'].innerHTML, '');
    assert.deepEqual(ctx.got, []);
});

test('Save sends the amount as typed for the year and the employee, and reloads', async () => {
    const ctx = load({ emp: '3' });
    await ctx.Page.saveEntered(submit(' 139.13 '));
    assert.deepEqual(JSON.parse(JSON.stringify(ctx.sent)), [
        ['/tax-forms/w2/3/box12', { year: 2026, code: 'TT', amount: '139.13' }],
    ]);
    assert.deepEqual(ctx.toasts, [['Box 12 code TT amount saved', '']]);
    assert.deepEqual(ctx.got, ['/tax-forms/w2-box12?year=2026']);
    assert.ok(ctx.els['w2-box12-entered'].innerHTML.includes('w2-box12-form'));
});

test('a zero is sent as zero, and a blank takes the entry away', async () => {
    const ctx = load({ emp: '4' });
    await ctx.Page.saveEntered(submit('0'));
    await ctx.Page.saveEntered(submit(''));
    assert.deepEqual(ctx.sent.map(s => s[1].amount), ['0', null]);
    assert.deepEqual(ctx.toasts.map(t => t[0]), ['Box 12 code TT amount saved', 'Box 12 code TT entry removed']);
});

test('a refusal is said on the form and in a toast, and nothing reloads', async () => {
    const ctx = load({ emp: '3', refuse: 'The box 12 amount cannot be finer than a cent.' });
    await ctx.Page.saveEntered(submit('1.234'));
    assert.deepEqual(ctx.shown, ['The box 12 amount cannot be finer than a cent.']);
    assert.deepEqual(ctx.toasts, [['The box 12 amount cannot be finer than a cent.', 'error']]);
    assert.deepEqual(ctx.got, []);
});

test('Save with no employee chosen asks for one and sends nothing', async () => {
    const ctx = load();
    await ctx.Page.saveEntered(submit('5'));
    assert.deepEqual(ctx.sent, []);
    assert.equal(ctx.toasts[0][1], 'error');
});

test('the year and the employee both reload the box 12 area when changed', () => {
    const src = fs.readFileSync(path.join(ROOT, 'app/static/js/tax_forms.js'), 'utf8');
    assert.match(src, /<input id="w2-year"[^>]*onchange="TaxFormsPage\.loadEntered\(\)"/);
    assert.match(src, /<select id="w2-employee" onchange="TaxFormsPage\.loadEntered\(\)"/);
    assert.ok(src.includes('<div id="w2-box12-entered">'));
});
