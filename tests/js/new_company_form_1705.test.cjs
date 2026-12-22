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

test('+ New Company asks for the company type, Business to start with', () => {
    const c = pages();
    c.CompaniesPage.showCreate();
    const { html } = c.shown;
    assert.match(html, /<label for="new-company-type">Company Type<\/label>/);
    const select = html.match(/<select id="new-company-type" name="company_type">([\s\S]*?)<\/select>/)[1];
    assert.deepEqual(options(select), [
        ['business', 'Business', true], ['nonprofit', 'Nonprofit', false], ['construction', 'Construction', false],
    ]);
});

test('the file name box says what it is for, wherever the company is kept', async () => {
    const hintIn = html => html.match(/id="new-company-file-hint"[^>]*>([^<]*)</)[1];
    const files = [{ name: 'Lantern Hill', file: 'lantern-hill.db', is_current: true }];
    const cases = [
        [{ desktop: true, companies: files },
            'The name of this company&#39;s file on this computer: lowercase letters and numbers. Leave it blank to use the company name.'],
        [{ companies: files },
            'The name of this company&#39;s file on the server: lowercase letters and numbers. Leave it blank to use the company name.'],
        [{ companies: [{ name: 'Lantern Hill', database_name: 'lantern', is_current: true }] },
            'The name this company&#39;s books are kept under on the server: lowercase letters and numbers. It is needed here.'],
    ];
    for (const [where, words] of cases) {
        const c = pages(where);
        await c.CompaniesPage.render();
        c.CompaniesPage.showCreate();
        assert.match(c.shown.html, /<label for="new-company-file">File name<\/label>/);
        // the key the server reads, and the rule on what may be typed, stay
        assert.match(c.shown.html, /name="database_name" pattern="\[a-z0-9_\]\+"/);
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
