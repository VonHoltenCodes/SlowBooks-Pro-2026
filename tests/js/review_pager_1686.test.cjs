// #1686: To review is drawn by the shared list code, a page at a time. The
// list code gained three small things for it: `drawn` (a list whose rows
// need more than their HTML, here a category picker filled from the chart,
// is told each time its rows are drawn again), ListView.pageOf (the page in
// view) and ListView.shown (a page that put the rows in the document itself
// has the pager drawn to match). Drives the real list code in utils.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const UTILS = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
const LIST = UTILS.slice(UTILS.indexOf('const _listSortState = {};'), UTILS.indexOf('function filterRows('));

function context() {
    const nodes = {};
    const node = (id) => (nodes[id] = nodes[id] || {
        id, innerHTML: '', scrollTop: 0, contains: () => false, querySelector: () => null,
        classList: { toggle: () => {} }, setAttribute: () => {}, focus: () => {},
    });
    const ctx = {
        console,
        window: {},
        setTimeout: () => 0,
        document: { getElementById: (id) => node(id), activeElement: null, querySelector: () => null },
        App: { _navSeq: 1 },
        Store: { get: (k, d) => d, set: () => {} },
        API: { get: async () => [] },
    };
    vm.createContext(ctx);
    vm.runInContext(LIST + '\nthis.listViewHtml = listViewHtml; this.ListView = ListView;', ctx);
    return { ctx, nodes };
}

const rows = (n) => Array.from({ length: n }, (_, i) => ({ id: i + 1 }));
const row = (r) => `<tr data-id="${r.id}"><td>${r.id}</td></tr>`;

test('drawn is called each time the rows are drawn again, not for the first HTML', () => {
    const { ctx, nodes } = context();
    const calls = [];
    ctx.listViewHtml({ id: 'rv', columns: ['N'], items: rows(250), row, drawn: (state) => calls.push(state.page) });
    assert.deepEqual(calls, []);
    ctx.ListView.go('rv', 'next');
    assert.deepEqual(calls, [1]);
    assert.match(nodes['rv-table'].innerHTML, /<tr data-id="101">/);
    ctx.ListView.setRows('rv', '50');
    assert.deepEqual(calls, [1, 2]);  // record 101 stays in view: page 3 of 50s
    ctx.ListView.go('rv', 'first');
    assert.deepEqual(calls, [1, 2, 0]);
});

test('a list with no drawn is drawn as before, and a drawn that throws leaves the rows', () => {
    const { ctx, nodes } = context();
    ctx.listViewHtml({ id: 'a', columns: ['N'], items: rows(150), row });
    ctx.ListView.go('a', 'next');
    assert.match(nodes['a-table'].innerHTML, /<tr data-id="150">/);
    ctx.listViewHtml({ id: 'b', columns: ['N'], items: rows(150), row, drawn: () => { throw new Error('no chart yet'); } });
    ctx.ListView.go('b', 'next');
    assert.match(nodes['b-table'].innerHTML, /<tr data-id="150">/);
});

test('pageOf is the page in view; a list not drawn has none', () => {
    const { ctx } = context();
    ctx.listViewHtml({ id: 'p', columns: ['N'], items: rows(230), row });
    assert.deepEqual(ctx.ListView.pageOf('p').shown.map(r => r.id).slice(0, 2), [1, 2]);
    assert.equal(ctx.ListView.pageOf('p').shown.length, 100);
    ctx.ListView.go('p', 'last');
    const last = ctx.ListView.pageOf('p');
    assert.deepEqual([last.start, last.end, last.total], [200, 230, 230]);
    assert.equal(ctx.ListView.pageOf('never'), null);
});

test('shown: the page drew its own rows, and the pager is drawn to match', () => {
    const { ctx, nodes } = context();
    const all = rows(230);
    ctx.listViewHtml({ id: 's', columns: ['N'], items: all, row });
    ctx.ListView.go('s', 'last');
    // the list is given again with 30 lines fewer (the page left has gone):
    // the page kept settles on the last there is
    ctx.listViewHtml({ id: 's', columns: ['N'], items: all.slice(0, 200), row });
    ctx.ListView.shown('s');
    assert.match(nodes['s-pager'].innerHTML, /Records 101–200 of 200/);
    assert.equal(ctx.ListView.pageOf('s').page, 1);
});
