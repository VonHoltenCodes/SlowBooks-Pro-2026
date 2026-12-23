// W-2 box 12 codes on a benefit code (#1728): the two selects on the form,
// what Save sends, and the list's column. The server side is
// tests/test_w2_box12_1728.py. Every name and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const CODE = { id: 4, code: 'PLAN', name: 'Plan', kind: 'both', category: 'pretax', calc_method: 'fixed_amount', sequence: 40, burden_routing: 'fringe_pool', is_active: true, current_rate: null };

function load(codes = {}) {
    const ctx = {
        console, sent: [], escapeHtml: esc, accountLabel: a => a.name, todayISO: () => '2026-08-06',
        formatCurrency: n => `$${n}`, rowAction: label => label, toast: () => {}, closeModal: () => {},
        hint: (text, about) => `<span class="hint" data-about="${about}">${text}</span>`,
        Terms: { text: s => s }, App: { navigate: () => {} },
        openModal: (title, html) => { ctx.modal = html; },
        listViewHtml: o => { ctx.list = o; return o.items.map(o.row).join(''); },
        API: {
            get: async url => (url.startsWith('/benefits/codes?') ? codes.all : url.startsWith('/benefits/codes/') ? codes.one : []),
            put: async (url, data) => { ctx.sent.push(data); },
            post: async (url, data) => { ctx.sent.push(data); },
        },
        FormData: class { constructor(f) { this.f = f; } entries() { return Object.entries(this.f.raw); } },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(ROOT, 'app/static/js/benefits.js'), 'utf8'), ctx);
    vm.runInContext('this.Page = BenefitsPage;', ctx);
    return ctx;
}

const select = (html, name) => html.match(new RegExp(`<select name="${name}">([^]*?)</select>`))[1];

test('the codes offered are the ones the server takes, with its words', () => {
    const py = fs.readFileSync(path.join(ROOT, 'app/services/w2_box12.py'), 'utf8');
    const dict = py.match(/BOX12_CODES = \{([^]*?)\n\}/)[1];
    const server = [...dict.matchAll(/"([A-Z]{1,2})": "([^"]+)"/g)].map(m => [m[1], m[2]]);
    assert.equal(server.length, 15);
    assert.deepEqual(JSON.parse(JSON.stringify(load().Page.BOX12)), server);
});

test('the form has a code for each side, none on a new benefit', async () => {
    const ctx = load({ one: { ...CODE, w2_box12_employee: 'S', w2_box12_employer: null } });
    await ctx.Page.showCodeForm(4);
    assert.match(ctx.modal, /W-2 box 12 code, employee side/);
    assert.match(select(ctx.modal, 'w2_box12_employee'), /<option value="S" selected>S: SIMPLE IRA deferrals</);
    assert.match(select(ctx.modal, 'w2_box12_employer'), /<option value="" selected>— none —</);
    await ctx.Page.showCodeForm();
    for (const side of ['employee', 'employer'])
        assert.match(select(ctx.modal, `w2_box12_${side}`), /<option value="" selected>/);
});

test('Save sends each side, null for none', async () => {
    const ctx = load();
    // every checkbox of the form, the employer side's taxes (#1729) with them
    const boxes = Object.fromEntries(['reduces_federal', 'reduces_state', 'reduces_fica', 'employer_taxable', 'tracks_balance',
        ...ctx.Page.EMPLOYER_TAXES.map(([key]) => key)].map(k => [k, { checked: false }]));
    const target = { ...boxes, raw: { code: 'hsa', name: 'HSA', sequence: '30', w2_box12_employee: 'W', w2_box12_employer: '' } };
    await ctx.Page.saveCode({ preventDefault() {}, target }, 4);
    assert.equal(ctx.sent[0].w2_box12_employee, 'W');
    assert.equal(ctx.sent[0].w2_box12_employer, null);
});

test('the list says whose amounts go under which code', async () => {
    const ctx = load({ all: [{ ...CODE, w2_box12_employee: 'W', w2_box12_employer: 'W' }, { ...CODE, w2_box12_employer: 'C' }, CODE] });
    const rows = (await ctx.Page._codesTab()).split('</tr>');
    assert.match(rows[0], />EE W · ER W</);
    assert.match(rows[1], />ER C</);
    assert.equal(ctx.list.columns.filter(c => c === 'W-2 box 12').length, 1);
    // one heading a cell
    assert.equal((rows[2].match(/<td/g) || []).length, ctx.list.columns.length);
});
