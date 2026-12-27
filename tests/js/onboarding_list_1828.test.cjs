// #1828: the Onboarding Checklists list opens on the people still being
// onboarded (active employees whose checklist is not finished), by name.
// The Show choice brings back the finished, the inactive, or everyone, and
// the choice is kept on coming back. Drives the real list code in utils.js
// and the real page in onboarding.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const UTILS = fs.readFileSync(path.join(JS, 'utils.js'), 'utf8');
const LIST = UTILS.slice(UTILS.indexOf('const _listSortState = {};'), UTILS.indexOf('function filterRows('));
const PAGE = fs.readFileSync(path.join(JS, 'onboarding.js'), 'utf8');

const EMPLOYEES = [
    { id: 1, first_name: 'Wendy', last_name: 'Alder', is_active: true },
    { id: 2, first_name: 'Abel', last_name: 'Zorn', is_active: true },
    { id: 3, first_name: 'Mona', last_name: 'Birch', is_active: true },
    { id: 4, first_name: 'Carl', last_name: 'Dunn', is_active: false },
];
// Mona has finished; the rest have not; Carl has left
const DONE = { 1: 3, 2: 0, 3: 8, 4: 2 };

function page() {
    const ctx = {
        console,
        window: {},
        setTimeout: () => 0,
        document: { getElementById: () => null, activeElement: null, querySelector: () => null },
        App: { _navSeq: 1 },
        Store: { get: (k, d) => d, set: () => {} },
        escapeHtml: (s) => String(s),
        API: {
            get: async (url) => {
                if (url.startsWith('/employees')) return EMPLOYEES;
                const id = Number(url.split('/').pop());
                return { complete: DONE[id], total: 8, percent_complete: Math.round(DONE[id] / 8 * 100) };
            },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(LIST + '\n' + PAGE
        + '\nthis.OnboardingPage = OnboardingPage; this.ListView = ListView;'
        + ' this._listSortState = _listSortState; this._listPageOf = _listPageOf;', ctx);
    return ctx;
}

const view = (ctx) => {
    const got = ctx._listPageOf(ctx._listSortState['onboarding-list']);
    return (got.rows || got.all || got.items || got).map(r => r.name);
};

test('the list opens on active employees not yet finished, by name', async () => {
    const ctx = page();
    const html = await ctx.OnboardingPage.render();
    assert.deepEqual(view(ctx), ['Abel Zorn', 'Wendy Alder']);
    // the Show choice says so, and offers the rest
    assert.match(html, /<select id="onboarding-show" aria-label="Show"/);
    assert.match(html, /<option value="todo" selected>Not finished<\/option>/);
    assert.match(html, /<option value="">All employees<\/option>/);
    assert.match(html, /<option value="done">Finished<\/option>/);
    assert.match(html, /<option value="inactive">Inactive employees<\/option>/);
    assert.doesNotMatch(html, /Mona|Carl/);
});

test('Show brings back the finished, the inactive, and everyone', async () => {
    const ctx = page();
    await ctx.OnboardingPage.render();
    ctx.ListView.setFilter('onboarding-list', 'done');
    assert.deepEqual(view(ctx), ['Mona Birch']);
    ctx.ListView.setFilter('onboarding-list', 'inactive');
    assert.deepEqual(view(ctx), ['Carl Dunn']);
    ctx.ListView.setFilter('onboarding-list', '');
    assert.deepEqual(view(ctx), ['Abel Zorn', 'Carl Dunn', 'Mona Birch', 'Wendy Alder']);
});

test('coming back keeps the choice made, All employees included', async () => {
    const ctx = page();
    await ctx.OnboardingPage.render();
    ctx.ListView.setFilter('onboarding-list', '');
    const html = await ctx.OnboardingPage.render();
    assert.equal(view(ctx).length, 4);
    assert.doesNotMatch(html, /<option value="todo" selected>/);
});

test('a list with no initial choice still opens on everything', () => {
    const ctx = page();
    vm.runInContext('this.renderListPage = renderListPage;', ctx);
    ctx.renderListPage({
        title: 'T', id: 'plain', empty: '', columns: ['Name'],
        items: [{ id: 1, status: 'open' }, { id: 2, status: 'paid' }],
        row: r => `<tr data-id="${r.id}"><td></td></tr>`,
        filter: { id: 'plain-f', options: [['open', 'Open'], ['paid', 'Paid']] },
    });
    assert.equal(ctx._listSortState.plain.filterValue, '');
});
