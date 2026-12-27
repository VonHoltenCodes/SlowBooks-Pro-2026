// An employee number (2.33.1) on the Employees list: a sortable "Employee
// no." column, there only when at least one employee in the list has a
// number, so a company that does not number its people sees the list it
// always had; the list's search box finds an employee by name, email or
// number, across every page. Drives the real list code in utils.js and the
// real page in employees.js. Every name and number is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const UTILS = fs.readFileSync(path.join(ROOT, 'app/static/js/utils.js'), 'utf8');
const LIST = UTILS.slice(UTILS.indexOf('const _listSortState = {};'), UTILS.indexOf('function filterRows('));
const PAGE = fs.readFileSync(path.join(ROOT, 'app/static/js/employees.js'), 'utf8');
const escapeHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function context(emps) {
    const ctx = {
        console,
        window: {},
        setTimeout: () => 0,
        document: { getElementById: () => null, activeElement: null, querySelector: () => null },
        App: { _navSeq: 1 },
        Store: { get: (k, d) => d, set: () => {} },
        escapeHtml,
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        ActiveLists: {
            query: () => '', remember: () => {}, pickerHtml: () => '<select id="list-show"></select>',
            emptyText: () => '', buttonHtml: () => '',
        },
        API: { get: async () => emps },
    };
    vm.createContext(ctx);
    vm.runInContext(LIST + '\n' + PAGE + '\nthis.P = EmployeesPage; this.ListView = ListView;'
        + ' this._listSortState = _listSortState; this.sortListRows = sortListRows;', ctx);
    return ctx;
}

const person = (id, first, extra = {}) => ({
    id, first_name: first, last_name: 'Sample', email: `${first.toLowerCase()}@example.com`,
    pay_type: 'hourly', pay_rate: 20, is_active: true, filing_status: 'single', employee_number: null, ...extra,
});

const headings = (html) => [...html.matchAll(/<th scope="col"[^>]*>(?:<button[^>]*>)?([^<]+)/g)].map(m => m[1].trim());

test('no employee has a number: the list it always had', async () => {
    const ctx = context([person(1, 'Avery'), person(2, 'Blair', { employee_number: '  ' })]);
    const html = await ctx.P.render();
    assert.deepEqual(headings(html), ['Name', 'Pay Type', 'Rate', 'Status', 'Filing', 'Actions']);
    assert.doesNotMatch(html, /Employee no\./);
    // every row has as many cells as the headings
    for (const tr of html.match(/<tr data-id=[\s\S]*?<\/tr>/g)) {
        assert.equal((tr.match(/<td/g) || []).length, 6);
    }
});

test('one employee with a number: a sortable Employee no. column after the name', async () => {
    const ctx = context([person(1, 'Avery'), person(2, 'Blair', { employee_number: 'E-1042' })]);
    const html = await ctx.P.render();
    assert.deepEqual(headings(html), ['Name', 'Employee no.', 'Pay Type', 'Rate', 'Status', 'Filing', 'Actions']);
    assert.match(html, /<button type="button" class="th-sort" onclick="sortListRows\('emp-list', 'employee_number'\)">Employee no\./);
    const rows = html.match(/<tr data-id=[\s\S]*?<\/tr>/g);
    for (const tr of rows) assert.equal((tr.match(/<td/g) || []).length, 7);
    assert.match(rows.find(r => r.includes('data-id="2"')), /<td>E-1042<\/td>/);
    assert.match(rows.find(r => r.includes('data-id="1"')), /<\/strong><\/td>\s*<td><\/td>/);
});

test('the number is escaped', async () => {
    const ctx = context([person(1, 'Avery', { employee_number: '<b>7' })]);
    const html = await ctx.P.render();
    assert.match(html, /<td>&lt;b&gt;7<\/td>/);
});

test('the search box finds an employee by number, name or email, on every page', () => {
    const emps = Array.from({ length: 120 }, (_, i) => person(i + 1, `Person${i + 1}`, { employee_number: `N-${1000 + i}` }));
    const ctx = context(emps);
    ctx.P._q = '';
    ctx.listViewHtml(ctx.P.listOptions(emps));
    ctx.P.filterRows('n-1119');
    assert.deepEqual(ctx.ListView.rows('emp-list').map(e => e.id), [120]);
    ctx.P.filterRows('PERSON7@EXAMPLE');
    assert.deepEqual(ctx.ListView.rows('emp-list').map(e => e.id), [7]);
    ctx.P.filterRows('');
    assert.equal(ctx.ListView.rows('emp-list').length, 120);
});

test('the search never looks at a Social Security number', () => {
    const ctx = context([]);
    const hay = ctx.P._haystack(person(1, 'Avery', { ssn_last_four: '4321', employee_number: '77' }));
    assert.doesNotMatch(hay, /4321/);
    assert.match(hay, /77/);
});

test('the form has an Employee number box with a name and a hint, beside the names', () => {
    const form = PAGE.slice(PAGE.indexOf('async showForm('), PAGE.indexOf('// ---- Social Security number'));
    const last = form.indexOf('name="last_name"');
    const num = form.indexOf('name="employee_number"');
    const ssn = form.indexOf('_ssnFieldHtml(id, emp)');
    assert.ok(last > 0 && num > last && ssn > num, 'after Last Name, before the Social Security number');
    assert.match(form, /<label for="emp-number">Employee number \$\{hint\(/);
    assert.match(form, /id="emp-number" name="employee_number" maxlength="20"/);
    assert.match(form, /Not the Social Security number/);
});
