// + New Company's Company Type and File name, and Company Files' Open (#1705).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');
const escapeHtml = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

function pages({ desktop = false, companies = [], served = [] } = {}) {
    const shown = {};
    const window = desktop ? { pywebview: { api: { show_picker() {} } } } : {};
    const context = {
        window, console, escapeHtml, shown,
        hint: () => '', T: s => s, Terms: { text: s => s },
        openModal: (title, html) => { shown.title = title; shown.html = html; },
        API: {
            get: async p => p === '/companies' ? companies
                : p === '/auth/status' ? { companies: served } : {},
        },
    };
    vm.createContext(context);
    vm.runInContext(`${read('settings.js')}\n${read('companies.js')}
        globalThis.CompaniesPage = CompaniesPage; globalThis.SettingsPage = SettingsPage;`, context);
    return context;
}

const options = html => [...html.matchAll(/<option value="(\w+)" ?(selected)?>([^<]+)</g)]
    .map(m => [m[1], m[3], !!m[2]]);

test('+ New Company asks for the company type, Business to start with', async () => {
    const c = pages();
    await c.CompaniesPage.showCreate();
    const { html } = c.shown;
    assert.match(html, /<label for="new-company-type">Company Type<\/label>/);
    const select = html.match(/<select id="new-company-type" name="company_type"[^>]*>([\s\S]*?)<\/select>/)[1];
    assert.deepEqual(options(select), [
        ['business', 'Business', true], ['nonprofit', 'Nonprofit', false], ['construction', 'Construction', false],
        ['real_estate', 'Real Estate', false],
    ]);
});

test('the file name box says what it is for, wherever the company is kept', async () => {
    const hintIn = html => html.match(/id="new-company-file-hint"[^>]*>([^<]*)</)[1];
    const files = [{ name: 'Lantern Hill', file: 'lantern-hill.db', is_current: true }];
    const cases = [
        [{ desktop: true, companies: files },
            'The name of this company&#39;s file on this computer: letters, numbers, hyphens and underscores, saved in lowercase. Leave it blank to use the company name.'],
        [{ companies: files },
            'The name of this company&#39;s file on the server: letters, numbers, hyphens and underscores, saved in lowercase. Leave it blank to use the company name.'],
        [{ companies: [{ name: 'Lantern Hill', database_name: 'lantern', is_current: true }] },
            'The name this company&#39;s books are kept under on the server: letters, numbers, hyphens and underscores, saved in lowercase. It is needed here.'],
    ];
    for (const [where, words] of cases) {
        const c = pages(where);
        await c.CompaniesPage.render();
        await c.CompaniesPage.showCreate();
        assert.match(c.shown.html, /<label for="new-company-file">File name<\/label>/);
        // the key the server reads stays; a capital is taken and saved in
        // lowercase, and the system is asked not to add one (NEW-328)
        // a hyphen too, as the server allows and its own file names have
        // (PN1-5); the escape is what a pattern needs inside [ ]
        assert.ok(c.shown.html.includes('name="database_name" pattern="[A-Za-z0-9_\\-]+" title="Letters, numbers, hyphens and underscores only"'));
        const rule = new RegExp('^(?:' + c.shown.html.match(/pattern="([^"]+)"/)[1] + ')$', 'u');  // a browser reads it with v; this escape is good in both
        for (const ok of ['gate-shop-2333', 'Gatebuild1', 'a_b', '2333']) assert.ok(rule.test(ok), ok);
        for (const no of ['gate shop', 'a.db', 'a/b', '']) assert.ok(!rule.test(no), no);
        assert.match(c.shown.html, /autocapitalize="off" autocorrect="off" autocomplete="off" spellcheck="false"/);
        assert.match(c.shown.html, /aria-describedby="new-company-file-hint"/);
        assert.doesNotMatch(c.shown.html, /database name/i);
        assert.equal(hintIn(c.shown.html), words);
    }
});

test('an Open button on Company Files is named for its company', async () => {
    const both = [
        { name: 'Lantern Hill', file: 'a.db', is_current: true },
        { name: 'Juniper & Row', file: 'b.db', is_current: false },
    ];
    const html = await pages({ companies: both, served: both }).CompaniesPage.render();
    assert.match(html, /data-file="b\.db" aria-label="Open Juniper &amp; Row"/);
});

// NEW-328 and PM1-4 (2.33.3 gate, the Mac): a capital in the file name is
// lowercased and sent, and a refusal stays on the form.
function createForm(fields) {
    const parts = {
        '#company-create-status': { textContent: '' },
        '#company-create-error': { textContent: '' },
        'button[type="submit"]': { disabled: false, textContent: 'Create Company' },
    };
    return { parts, fields, querySelector: sel => parts[sel] };
}

async function create(fields, post) {
    const c = pages({ desktop: true });
    const sent = [];
    const said = [];
    c.FormData = class { constructor(form) { this.form = form; } entries() { return Object.entries(this.form.fields); } };
    c.API.post = async (p, data) => { sent.push([p, { ...data }]); return post(); };
    c.toast = (text, kind) => said.push([text, kind || '']);
    c.closeModal = () => { said.push(['closed', '']); };
    c.App = { navigate() {} };
    const form = createForm(fields);
    await c.CompaniesPage.create({ preventDefault() {}, target: form });
    return { sent, said, form };
}

test('a file name typed with a capital is sent in lowercase', async () => {
    const { sent } = await create(
        { name: 'Gate Builders', company_type: 'construction', database_name: ' Gatebuild1 ', description: '' },
        () => ({ file: 'gatebuild1.db' }));
    assert.equal(sent.length, 1);
    assert.equal(sent[0][1].database_name, 'gatebuild1');
});

test('a blank file name is left out, so the company name names the file', async () => {
    const { sent } = await create(
        { name: 'Gate Shop', company_type: 'business', database_name: '  ', description: '' },
        () => ({ file: 'gate-shop.db' }));
    assert.equal('database_name' in sent[0][1], false);
});

test('a refusal is said on the form as well as in the toast, and the button comes back', async () => {
    const words = "Another company file (gate-shop.db) is already named 'Gate Shop'. Choose a name that tells the two apart.";
    const { said, form } = await create(
        { name: 'Gate Shop', company_type: 'business', database_name: 'other', description: '' },
        () => { throw new Error(words); });
    assert.deepEqual(said, [[words, 'error']]);
    assert.equal(form.parts['#company-create-error'].textContent, words);
    assert.equal(form.parts['#company-create-status'].textContent, '');
    assert.equal(form.parts['button[type="submit"]'].disabled, false);
    assert.match(await pagesHtml(), /<div id="company-create-error" role="alert"/);
});

async function pagesHtml() {
    const c = pages();
    await c.CompaniesPage.showCreate();
    return c.shown.html;
}
