// What a company started from another may also bring, each by its own
// choice (#1961): that company's bank rules and its memorized journal
// entries. The two boxes on + New Company, shown only with a company chosen
// in Start from, and the same two on New companies from a spreadsheet, asked
// once for the whole run.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');
const escapeHtml = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

const TEMPLATES = [{ name: 'Firm Standard', file: 'firm-standard.db', current: true, company_type: 'business' }];
const SUMMARY = '12 bank rules (3 left out: without a vendor, customer or job they would do nothing). 4 memorized journal entries, paused.';

function pages({ templates = TEMPLATES } = {}) {
    const shown = {};
    const context = {
        window: { pywebview: { api: { show_picker() {} } } }, console, escapeHtml, shown,
        hint: () => '', T: s => s, Terms: { text: s => s },
        openModal: (title, html) => { shown.title = title; shown.html = html; },
        closeModal() {}, App: { navigate() {} },
        API: { get: async p => p === '/companies/templates' ? templates : {} },
    };
    vm.createContext(context);
    vm.runInContext(`${read('settings.js')}\n${read('companies.js')}
        globalThis.CompaniesPage = CompaniesPage; globalThis.CompanyBulkPage = CompanyBulkPage;`, context);
    return context;
}

test('the two boxes sit in a form group that starts hidden, neither ticked', async () => {
    const c = pages();
    await c.CompaniesPage.showCreate();
    const group = c.shown.html.match(/<div class="form-group full-width" id="new-company-extras" hidden>([\s\S]*?)<\/div>\s*<div class="form-group full-width"><label for="new-company-file"/);
    assert.ok(group, 'the group follows Start from and comes before File name');
    const boxes = [...group[1].matchAll(/<input type="checkbox" name="(\w+)" id="([\w-]+)" aria-describedby="([\w-]+)">/g)];
    assert.deepEqual(boxes.map(b => b[1]), ['copy_bank_rules', 'copy_memorized_transactions']);
    assert.doesNotMatch(group[1], /checked/);
    // each box has its sentence, by the id it is described by
    for (const box of boxes) assert.ok(group[1].includes(`<div id="${box[3]}"`), box[3]);
    assert.match(group[1], /Bring its bank rules/);
    assert.match(group[1], /a rule that would then do nothing is left out/);
    assert.match(group[1], /Bring its memorized journal entries/);
    assert.match(group[1], /They arrive paused and set to remind/);
    assert.match(group[1], /Memorized bills name a vendor and are left out/);
});

test('with no company to start from there are no boxes', async () => {
    const c = pages({ templates: [] });
    await c.CompaniesPage.showCreate();
    assert.doesNotMatch(c.shown.html, /new-company-extras|copy_bank_rules/);
});

test('choosing a company shows the boxes; the standard starter hides and clears them', () => {
    const c = pages();
    const boxes = [{ checked: true }, { checked: true }];
    const extras = { hidden: true, querySelectorAll: () => boxes };
    const type = { value: 'business', disabled: false };
    const note = { textContent: '' };
    const parts = { '#new-company-extras': extras, '#new-company-type': type, '#new-company-type-note': note };
    const select = { value: 'firm-standard.db', selectedOptions: [{ dataset: { type: 'business' } }], form: { querySelector: s => parts[s] } };
    c.CompaniesPage.templateChosen(select);
    assert.equal(extras.hidden, false);
    assert.deepEqual(boxes.map(b => b.checked), [true, true]);
    select.value = '';
    c.CompaniesPage.templateChosen(select);
    assert.equal(extras.hidden, true);
    assert.deepEqual(boxes.map(b => b.checked), [false, false]);
});

async function create(fields, ticked, answer) {
    const c = pages();
    const sent = [];
    const said = [];
    c.FormData = class { constructor(form) { this.form = form; } entries() { return Object.entries(this.form.fields); } };
    c.API.post = async (p, data) => { sent.push({ ...data }); return answer; };
    c.toast = text => said.push(text);
    const parts = {
        '#company-create-status': { textContent: '' },
        '#company-create-error': { textContent: '' },
        'button[type="submit"]': { disabled: false, textContent: 'Create Company' },
    };
    const form = { fields, querySelector: sel => parts[sel] };
    for (const name of ['copy_bank_rules', 'copy_memorized_transactions']) form[name] = { checked: ticked.includes(name) };
    await c.CompaniesPage.create({ preventDefault() {}, target: form });
    return { sent, said };
}

test('a ticked box is sent as true, an unticked one is not sent', async () => {
    // a ticked box is "on" among the form's fields, as a browser gives it
    const { sent, said } = await create(
        { name: 'Juniper Row Bakery', template: 'firm-standard.db', copy_bank_rules: 'on', description: '' },
        ['copy_bank_rules'], { file: 'juniper-row-bakery.db', summary: SUMMARY });
    assert.deepEqual(sent, [{ name: 'Juniper Row Bakery', template: 'firm-standard.db', copy_bank_rules: true, description: '' }]);
    // the answer's own words of what came are said
    assert.equal(said.length, 1);
    assert.ok(said[0].startsWith('Company created.'));
    assert.ok(said[0].endsWith(` It came with: ${SUMMARY}`));
    // and that it has the other company's document wording, to be checked
    assert.ok(said[0].includes("It has the other company's document wording ("));
    assert.ok(said[0].includes('Check it for this company'));
});

test('a company started from the standard starter says nothing of wording', async () => {
    const { said } = await create({ name: 'Plain Co', description: '' }, [], { file: 'plain-co.db' });
    assert.equal(said.length, 1);
    assert.ok(!said[0].includes('wording'));
});

test('both ticked are both sent; neither ticked sends neither and says nothing more', async () => {
    const both = await create(
        { name: 'A', template: 'firm-standard.db', copy_bank_rules: 'on', copy_memorized_transactions: 'on' },
        ['copy_bank_rules', 'copy_memorized_transactions'], { file: 'a.db', summary: SUMMARY });
    assert.equal(both.sent[0].copy_bank_rules, true);
    assert.equal(both.sent[0].copy_memorized_transactions, true);
    const none = await create({ name: 'B', template: 'firm-standard.db' }, [], { file: 'b.db' });
    assert.deepEqual(none.sent, [{ name: 'B', template: 'firm-standard.db' }]);
    assert.doesNotMatch(none.said[0], /came with/);
});

test('a box left ticked is not sent without a company to start from', async () => {
    const { sent } = await create(
        { name: 'C', template: '', company_type: 'business', copy_bank_rules: 'on', copy_memorized_transactions: 'on' },
        ['copy_bank_rules', 'copy_memorized_transactions'], { file: 'c.db' });
    assert.deepEqual(sent, [{ name: 'C', company_type: 'business' }]);
});

// ---- New companies from a spreadsheet -----------------------------------

const row = (n, name, more = {}) => ({
    row: n, name, file: '', entity_type: '', entity_label: '', company_type: '', company_type_label: 'Business',
    month: '', month_label: '', template: '', template_name: '', problems: [], ok: true, ...more,
});

async function run(ticked) {
    const c = pages();
    const sent = [];
    const asked = [];
    const boxes = {
        'bulk-companies-bank-rules': { checked: ticked.includes('rules') },
        'bulk-companies-memorized': { checked: ticked.includes('memorized') },
        'bulk-companies-results': { innerHTML: '' },
    };
    c.document = { getElementById: id => boxes[id] || null, querySelector: () => null };
    c.$ = sel => boxes[sel.replace('#', '')] || null;
    c.askConfirm = async text => { asked.push(text); return true; };
    c.API.post = async (p, body) => { sent.push({ ...body }); return body.template ? { file: 'x.db', summary: SUMMARY } : { file: 'y.db' }; };
    const html = c.CompanyBulkPage.render();
    c.CompanyBulkPage._preview = {
        rows: [
            row(2, 'Juniper Row Bakery', { template: 'firm-standard.db', template_name: 'Firm Standard' }),
            row(3, 'Cedar Point Arts', { company_type: 'nonprofit' }),
        ],
        ready: 2, refused: 0, unknown_columns: [],
    };
    await c.CompanyBulkPage.make();
    return { html, sent, asked, results: c.CompanyBulkPage._results, page: c.CompanyBulkPage, boxes };
}

test('the spreadsheet page asks the two choices once, with the same boxes', async () => {
    const { html } = await run([]);
    const group = html.match(/<div class="form-group" id="bulk-companies-extras">([\s\S]*?)<\/div>\s*<button type="submit"/);
    assert.ok(group, 'the choices sit in the form, above Preview');
    assert.match(group[1], /For every row that starts from a company/);
    assert.match(group[1], /name="copy_bank_rules" id="bulk-companies-bank-rules"/);
    assert.match(group[1], /name="copy_memorized_transactions" id="bulk-companies-memorized"/);
    assert.doesNotMatch(group[1], /checked/);
});

test('a run with both ticked sends them on each row that starts from a company, and on no other', async () => {
    const { sent, asked, results, page, boxes } = await run(['rules', 'memorized']);
    assert.deepEqual(sent, [
        { name: 'Juniper Row Bakery', template: 'firm-standard.db', copy_bank_rules: true, copy_memorized_transactions: true },
        { name: 'Cedar Point Arts', company_type: 'nonprofit' },
    ]);
    // the confirm says what the run will bring, before anything is made
    assert.match(asked[0], /The 1 company that starts from another also gets that company's bank rules and memorized journal entries\./);
    // each row's result says what came with it
    assert.equal(results[2].details, `Started from Firm Standard. ${SUMMARY}`);
    assert.equal(results[3].details, '');
    assert.ok(page._statusHtml({ row: 2 }).includes(escapeHtml(SUMMARY)));
    assert.ok(boxes['bulk-companies-results'].innerHTML.includes(escapeHtml(SUMMARY)));
});

test('the count above the table moves as each company is made', async () => {
    // It read "0 made so far" until the run ended, while the rows turned to
    // Made one by one (2.35.0-rc.1 gate).
    const c = pages();
    const seen = [];
    const boxes = {
        'bulk-companies-results': { innerHTML: '' },
        'bulk-companies-made': { textContent: 'not yet drawn' },
    };
    c.document = { getElementById: id => boxes[id] || null, querySelector: () => null };
    c.$ = sel => boxes[sel.replace('#', '')] || null;
    c.askConfirm = async () => true;
    c.API.post = async (p, body) => {
        seen.push({ name: body.name, count: boxes['bulk-companies-made'].textContent, drawn: boxes['bulk-companies-results'].innerHTML });
        if (body.name === 'Refused Row') throw new Error('That name is taken.');
        return { file: 'x.db' };
    };
    c.CompanyBulkPage.render();
    c.CompanyBulkPage._preview = {
        rows: [row(2, 'One'), row(3, 'Refused Row'), row(4, 'Two'), row(5, 'Three')],
        ready: 4, refused: 0, unknown_columns: [],
    };
    await c.CompanyBulkPage.make();
    assert.deepEqual(seen.map(s => [s.name, s.count]), [['One', '0'], ['Refused Row', '1'], ['Two', '1'], ['Three', '2']]);
    // the line drawn while the run goes holds the count in a place of its own
    assert.match(seen[0].drawn, /one at a time: <span id="bulk-companies-made">0<\/span> made so far\. Keep this page open\./);
    assert.equal(boxes['bulk-companies-made'].textContent, '3');
    assert.match(boxes['bulk-companies-results'].innerHTML, /<strong>Done\.<\/strong> 3 made, 1 refused\./);
});

test('a run with neither ticked sends neither and the confirm says nothing of them', async () => {
    const { sent, asked } = await run([]);
    assert.deepEqual(sent[0], { name: 'Juniper Row Bakery', template: 'firm-standard.db' });
    assert.doesNotMatch(asked[0], /bank rules|memorized/);
});

test('one box ticked sends that one alone', async () => {
    const { sent, asked } = await run(['memorized']);
    assert.deepEqual(sent[0], { name: 'Juniper Row Bakery', template: 'firm-standard.db', copy_memorized_transactions: true });
    assert.match(asked[0], /also gets that company's memorized journal entries\./);
});
