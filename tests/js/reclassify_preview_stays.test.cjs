// Reports → Reclassify Transactions: "Preview the move" is a dry run. It
// changes nothing in the books, so it must not announce a change: an
// announced change reran the open report ("Refresh reports automatically"),
// which drew the list again with an empty plan and took the Move button
// with it. The real move is still announced (other windows hear it), and
// this window redraws the list once and keeps the result under it.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');
const classPickSource = require('./class_pick_source.cjs');

const JS = path.join(__dirname, '../../app/static/js');
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function load() {
    const listeners = {};
    const events = [];
    const broadcasts = [];
    const sent = [];
    const channels = [];
    const outside = [];
    const plan = { innerHTML: '', querySelector: () => null };
    const ctx = {
        console, JSON, URLSearchParams, Date, Promise, setTimeout, clearTimeout,
        window: {
            localStorage: { getItem: () => null },
            addEventListener: (name, fn) => { (listeners[name] = listeners[name] || []).push(fn); },
            dispatchEvent: (e) => { events.push(e); (listeners[e.type] || []).forEach((fn) => fn(e)); },
        },
        localStorage: { getItem: () => null },
        CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init && init.detail; } },
        // Like the browser's: a message reaches every other channel object
        // of the same name, the ones in the sending window included, as a
        // later task. Only the sending object itself is skipped.
        BroadcastChannel: class {
            constructor(name) { this.name = name; this.onmessage = null; channels.push(this); }
            postMessage(m) {
                if (this.outside) outside.push(m); else broadcasts.push(m);
                const data = JSON.parse(JSON.stringify(m));
                channels.filter((c) => c !== this && c.name === this.name && c.onmessage)
                    .forEach((c) => setTimeout(() => c.onmessage({ data }), 0));
            }
        },
        document: { addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], hidden: false },
        fetch: async (url, opts) => {
            const body = opts.body ? JSON.parse(opts.body) : null;
            sent.push({ url, method: opts.method, body });
            const moved = [{ date: '2026-11-02', document: 'Bill 12', description: 'paper', from_account: { label: '6000 Supplies' }, to_account: { label: '6100 Printing' }, amount: 40 }];
            return {
                status: 200, ok: true, statusText: 'OK',
                headers: { get: () => null },
                json: async () => ({ count: 1, moved, skipped: [], to_account: { label: '6100 Printing' } }),
            };
        },
        $: (sel) => (sel === '#rc-plan' ? plan : null),
        $$: () => [],
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => `$${Number(v).toFixed(2)}`,
        formatDate: (s) => s,
        toast: () => {},
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
    };
    vm.createContext(ctx);
    // the class pickers the page draws through (#1648)
    vm.runInContext(classPickSource(), ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'api.js'), 'utf8') + '\nthis.API = API;', ctx);
    vm.runInContext(fs.readFileSync(path.join(JS, 'reports.js'), 'utf8') + '\nthis.ReportsPage = ReportsPage;', ctx);
    const R = ctx.ReportsPage;
    // Reclassify open on one movable line, ticked, with a target chosen.
    let renders = 0;
    R._live = { render: async () => { renders += 1; plan.innerHTML = ''; }, content: {} };
    R._liveShown = () => true;
    R.autoRefresh = true;
    R._rc = { lists: null, lines: [{ id: 7, movable: true }], ticked: new Set([7]), plan: null, range: null };
    R._rcRequest = (dryRun) => ({ line_ids: [7], dry_run: dryRun, account_id: 61 });
    // Another window of the same books: a channel object this window's
    // code did not make.
    const otherWindow = () => {
        const c = new ctx.BroadcastChannel('slowbooks-books');
        c.outside = true;
        return c;
    };
    return { R, API: ctx.API, plan, events, broadcasts, sent, otherWindow, renders: () => renders };
}

test('Preview the move keeps its plan and Move button on screen', async () => {
    const { R, plan, events, broadcasts, sent, renders } = load();
    await R.rcPreview();
    await wait(250);  // past the automatic rerun's 150 ms
    assert.equal(sent.length, 1);
    assert.equal(sent[0].body.dry_run, true);
    assert.equal(renders(), 0, 'the list was not drawn again');
    assert.match(plan.innerHTML, /This moves 1 line/);
    assert.match(plan.innerHTML, /ReportsPage\.rcMove\(\)/);
    assert.equal(events.length, 0, 'no change announced in this window');
    assert.equal(broadcasts.length, 0, 'no change announced to other windows');
});

test('the move is announced, redraws the list once and keeps the result', async () => {
    const { R, plan, events, broadcasts, renders } = load();
    await R.rcMove();
    await wait(250);
    assert.equal(renders(), 1, 'the list is drawn again once, without the moved lines');
    assert.match(plan.innerHTML, /Moved 1 line/);
    assert.equal(events.length, 1);
    assert.equal(events[0].detail.path, '/reclassify');
    assert.equal(broadcasts.length, 1, 'other windows hear the move');
});

test('a dry run or a read-only call changes nothing in the books', () => {
    const { API } = load();
    assert.equal(API.changesBooks('POST', '/reclassify', { dry_run: true }, false), false);
    assert.equal(API.changesBooks('POST', '/reclassify', { dry_run: false }, false), true);
    assert.equal(API.changesBooks('POST', '/csv/import/accounts?dry_run=1', null, false), false);
    assert.equal(API.changesBooks('POST', '/csv/import/accounts?dry_run=0', null, false), true);
    assert.equal(API.changesBooks('POST', '/invoices/4/email-preview', {}, true), false);
    assert.equal(API.changesBooks('PUT', '/invoices/4', {}, false), true);
    assert.equal(API.changesBooks('GET', '/invoices', null, false), false);
});

test('a change made in another window still runs the open report again', async () => {
    const { R, plan, otherWindow, renders } = load();
    plan.innerHTML = 'before';
    otherWindow().postMessage({ company: '', path: '/bills' });
    await wait(250);
    assert.equal(renders(), 1, 'the other window\'s change reran the report');
    // and this window's own move, heard back over the channel, does not
    await R.rcMove();
    await wait(250);
    assert.equal(renders(), 2);
    assert.match(plan.innerHTML, /Moved 1 line/);
});
