// What an hourly employee's Hours box starts at on a new pay run (#1966):
// 80 when "Hours on a new pay run" was never set, the number when it holds
// one, empty when it was saved empty. A salaried employee's box is 0 as it
// was, and an empty box is sent as 0 hours, which the server refuses by
// name. Drives the real payroll.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '../../app/static/js/payroll.js'), 'utf8');
const EMPS = [
    { id: 1, first_name: 'Hourly', last_name: 'One', pay_type: 'hourly', pay_rate: 20 },
    { id: 2, first_name: 'Hourly', last_name: 'Two', pay_type: 'hourly', pay_rate: 25 },
    { id: 3, first_name: 'Salaried', last_name: 'Three', pay_type: 'salary', pay_rate: 52000 },
];

function context({ settings, settingsFail, windowCopy, boxes } = {}) {
    const modals = [];
    const posted = [];
    const ctx = {
        console, modals, posted,
        window: {},
        location: { hash: '' },
        $: (sel) => {
            const m = /^\.pr-hours\[data-emp="(\d+)"\]$/.exec(sel);
            if (m) return { value: (boxes || {})[m[1]] ?? '' };
            return null;
        },
        $$: (sel) => (sel === '.pr-check:checked' ? Object.keys(boxes || {}).map((emp) => ({ dataset: { emp } })) : []),
        API: {
            get: async (url) => {
                if (url.startsWith('/employees')) return EMPS;
                if (url === '/settings') {
                    if (settingsFail) throw new Error('offline');
                    return settings;
                }
                return [];
            },
            post: async (url, body) => { posted.push(body); return {}; },
        },
        App: { navigate() {}, settings: windowCopy || {} },
        openModal: (title, body) => modals.push({ title, body }),
        closeModal: () => {},
        toast: () => {},
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        statusBadge: (v) => v,
        hint: () => '',
        todayISO: () => '2027-01-08',
    };
    vm.createContext(ctx);
    vm.runInContext(SRC + '\nthis.PayrollPage = PayrollPage;', ctx);
    return ctx;
}

async function boxesOf(opts) {
    const ctx = context(opts);
    await ctx.PayrollPage.showRunForm();
    const body = ctx.modals[0].body;
    const out = {};
    for (const m of body.matchAll(/class="pr-hours" data-emp="(\d+)" value="([^"]*)"/g)) out[m[1]] = m[2];
    return out;
}

test('never set: every hourly box starts at 80, as it always did', async () => {
    assert.deepEqual(await boxesOf({ settings: {} }), { 1: '80', 2: '80', 3: '0' });
    assert.deepEqual(await boxesOf({ settings: { pay_run_default_hours: '80' } }), { 1: '80', 2: '80', 3: '0' });
});

test('a number: every hourly box starts at it, and a salaried box is still 0', async () => {
    assert.deepEqual(await boxesOf({ settings: { pay_run_default_hours: '86.67' } }), { 1: '86.67', 2: '86.67', 3: '0' });
    assert.deepEqual(await boxesOf({ settings: { pay_run_default_hours: '0' } }), { 1: '0', 2: '0', 3: '0' });
});

test('saved empty: every hourly box starts empty', async () => {
    assert.deepEqual(await boxesOf({ settings: { pay_run_default_hours: '' } }), { 1: '', 2: '', 3: '0' });
});

test('the settings could not be read: the window\'s own copy, and 80 with none', async () => {
    assert.deepEqual(await boxesOf({ settingsFail: true, windowCopy: { pay_run_default_hours: '40' } }), { 1: '40', 2: '40', 3: '0' });
    assert.deepEqual(await boxesOf({ settingsFail: true }), { 1: '80', 2: '80', 3: '0' });
});

test('a value that is not hours is 80, never drawn into the page', () => {
    const { PayrollPage } = context();
    for (const bad of ['"><b>', 'eighty', '-1', '745', 'Infinity']) {
        assert.equal(PayrollPage._startingHours({ pay_run_default_hours: bad }), '80');
    }
    assert.equal(PayrollPage._startingHours(null), '80');
    assert.equal(PayrollPage._startingHours({ pay_run_default_hours: null }), '80');
    assert.equal(PayrollPage._startingHours({ pay_run_default_hours: ' 37.5 ' }), '37.5');
});

test('a box left empty is sent as 0 hours, not 80; a typed one as typed', async () => {
    const ctx = context({ boxes: { 1: '', 2: '61.25' } });
    const form = { period_start: { value: '2027-01-01' }, period_end: { value: '2027-01-07' }, pay_date: { value: '2027-01-08' } };
    await ctx.PayrollPage.createRun({ preventDefault() {}, target: form });
    assert.deepEqual(JSON.parse(JSON.stringify(ctx.posted[0].stubs)), [
        { employee_id: 1, hours: 0 },
        { employee_id: 2, hours: 61.25 },
    ]);
});
