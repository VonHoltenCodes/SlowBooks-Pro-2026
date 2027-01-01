// Close on a document opened from a report goes back to the report (#1990).
// A drill-down's line opens its journal entry at the entry's own address,
// over Journal Entries; Close left the person on that list and the report
// looked lost, though the toolbar's Back returned to it at the line left.
// Close is now that same step back, for every document route, and only
// for a document whose history entry was pushed from a report: one opened
// from another page, from its list or by its address closes as before.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

// The app over a history that keeps its entries, so Back can be taken.
function app(startHash) {
    const calls = [];
    const pageContent = { innerHTML: '' };
    const stub = name => new Proxy({}, {
        get: (_t, prop) => (prop === 'then' ? undefined : (...args) => {
            calls.push([`${name}.${String(prop)}`, ...args.map(String)]);
            return prop === 'render' ? `<${name}>` : '';
        }),
    });
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/app.js'), 'utf8');
    const entries = [{ url: startHash, state: null }];
    let at = 0;
    const ctx = {
        console, setTimeout, clearTimeout, Promise, URLSearchParams,
        window: {},
        document: { addEventListener() {}, querySelectorAll: () => [], getElementById: () => null },
        location: { hash: startHash },
        history: {
            get state() { return entries[at].state; },
            pushState: (s, _t, url) => {
                entries.splice(at + 1);
                entries.push({ url, state: s });
                at++;
                ctx.location.hash = url;
            },
            replaceState: (s, _t, url) => { entries[at] = { url, state: s }; ctx.location.hash = url; },
            // a traversal lands later, as a browser's does, and its hash
            // change is the router's
            back: () => {
                calls.push(['back']);
                setTimeout(() => {
                    if (at === 0) return;
                    at--;
                    ctx.location.hash = entries[at].url;
                    ctx.App.navigate(ctx.location.hash);
                }, 0);
            },
        },
        $: sel => (sel === '#page-content' ? pageContent : null), $$: () => [],
        escapeHtml: s => String(s ?? ''),
        toast: msg => calls.push(['toast', String(msg)]),
        T: s => s,
        Terms: { text: s => s, isNonprofit: () => false, isConstruction: () => false },
    };
    for (const name of new Set(src.match(/\b[A-Z][A-Za-z]*Page\b/g) || [])) ctx[name] = stub(name);
    vm.createContext(ctx);
    vm.runInContext(src + '\nthis.App = App;', ctx);
    // a link followed by the browser: a new entry with no state, then the
    // router (hashchange)
    const follow = async (url) => {
        entries.splice(at + 1);
        entries.push({ url, state: null });
        at++;
        ctx.location.hash = url;
        await ctx.App.navigate(url);
    };
    return { App: ctx.App, calls, ctx, follow, entries, where: () => at };
}

const settle = () => new Promise(r => setTimeout(r, 25));
const until = async pred => {
    for (let i = 0; i < 200 && !pred(); i++) await new Promise(r => setTimeout(r, 10));
};
const opened = (a, page, id) => a.calls.some(c => c[0] === `${page}.view` && c[1] === String(id));

const DRILL = '#/reports/account-transactions?account_id=7&start_date=2026-01-01&end_date=2026-12-31';

// The Report Center, a drill-down over it, and a line's document opened
// from the drill-down by its link.
async function fromDrillDown(docUrl, page, id) {
    const a = app('#/reports');
    await a.App.navigate('#/reports');
    await a.App.navigate(DRILL);
    await settle();
    // the line left is noted on the drill-down's entry (ReportsPage._leaveFrom)
    a.ctx.history.replaceState({ ...a.ctx.history.state, focus: 'line:31' }, '', DRILL);
    await a.follow(docUrl);
    await until(() => opened(a, page, id));
    assert.ok(opened(a, page, id), 'the document opened');
    assert.equal(a.ctx.history.state.from, DRILL, 'its entry was pushed from the drill-down');
    return a;
}

test('Close on a journal entry opened from a drill-down goes back to the drill-down', async () => {
    const a = await fromDrillDown('#/journal/42', 'JournalPage', 42);
    a.calls.length = 0;
    a.App.dialogClosed();
    // at once, the list's address, as before: what reads the address in
    // the same breath (a void's move to the list) finds what it found
    assert.equal(a.ctx.location.hash, '#/journal');
    await until(() => a.ctx.location.hash === DRILL);
    await settle();
    assert.equal(a.ctx.location.hash, DRILL);
    assert.equal(a.calls.filter(c => c[0] === 'back').length, 1, 'one step back through history');
    assert.ok(a.calls.some(c => c[0] === 'ReportsPage.openView' && c[1] === 'account-transactions'), 'the drill-down opens again');
    // the entry gone back to still names the line left, for the focus
    assert.equal(a.ctx.history.state.focus, 'line:31');
    // and the entry ahead is the document's own again, as after Back
    assert.equal(a.entries[a.where() + 1].url, '#/journal/42');
});

test('every document route closes the same way', async () => {
    for (const [url, page, id] of [
        ['#/invoices/9', 'InvoicesPage', 9],
        ['#/payments/4', 'PaymentsPage', 4],
        ['#/bills/3', 'BillsPage', 3],
        ['#/deposits/12', 'DepositsPage', 12],
    ]) {
        const a = await fromDrillDown(url, page, id);
        a.App.dialogClosed();
        await until(() => a.ctx.location.hash === DRILL);
        assert.equal(a.ctx.location.hash, DRILL, url);
    }
});

test('a document opened from another page closes to its list, as before', async () => {
    const a = app('#/collections');
    await a.App.navigate('#/collections');
    await a.follow('#/invoices/9');
    await until(() => opened(a, 'InvoicesPage', 9));
    a.App.dialogClosed();
    await settle();
    assert.equal(a.ctx.location.hash, '#/invoices');
    assert.deepEqual(a.calls.filter(c => c[0] === 'back'), []);
});

test('a document opened by its address alone closes to its list, as before', async () => {
    const a = app('#/journal/42');
    await a.App.navigate('#/journal/42');
    await until(() => opened(a, 'JournalPage', 42));
    a.App.dialogClosed();
    await settle();
    assert.equal(a.ctx.location.hash, '#/journal');
    assert.deepEqual(a.calls.filter(c => c[0] === 'back'), []);
});

test('closing the report itself is not a step back', async () => {
    const a = app('#/reports');
    await a.App.navigate('#/reports');
    await a.App.navigate(DRILL);
    await settle();
    a.App.dialogClosed();
    await settle();
    assert.equal(a.ctx.location.hash, '#/reports');
    assert.deepEqual(a.calls.filter(c => c[0] === 'back'), []);
});

test('a void that closes and moves to the list stays on the list', async () => {
    const a = await fromDrillDown('#/journal/42', 'JournalPage', 42);
    a.calls.length = 0;
    // JournalPage.void: closeModal(), then the list, in the same breath
    a.App.dialogClosed();
    await a.App.navigate('#/journal');
    await settle();
    assert.equal(a.ctx.location.hash, '#/journal');
    assert.deepEqual(a.calls.filter(c => c[0] === 'back'), [], 'the app moved on: no step back');
});

test('only a report behind a document makes Close a step back', () => {
    const a = app('#/journal/42');
    const from = f => { a.ctx.history.replaceState({ from: f, n: 1 }, '', '#/journal/42'); };
    from(DRILL);
    assert.equal(a.App.closesBack('#/journal/42'), true);
    assert.equal(a.App.closesBack('#/customers/5'), true, "a customer's page is a document too");
    assert.equal(a.App.closesBack('#/journal'), false, 'a list is not a document');
    assert.equal(a.App.closesBack(DRILL), false, 'a report view is not a document');
    from('#/reports');
    assert.equal(a.App.closesBack('#/journal/42'), true, 'the Report Center is a report page');
    for (const other of ['#/journal', '#/banking/3', '#/customers/5', '#/', null]) {
        from(other);
        assert.equal(a.App.closesBack('#/journal/42'), false, String(other));
    }
});
