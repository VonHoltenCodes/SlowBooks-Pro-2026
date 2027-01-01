// The LedgerSync feed's two cards: the setup in Settings (connect, where each
// account imports, disconnect) and the day-to-day part on Bank Accounts.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');

function load({ answers = {}, boxes = {}, nodes = {}, admin = true } = {}) {
    const seen = { calls: [], toasts: [], modals: [], drawn: 0, timers: [] };
    const call = method => async (url, body) => {
        seen.calls.push([method, url, body]);
        const answer = answers[url];
        if (answer instanceof Error) throw answer;
        return answer || {};
    };
    const ctx = {
        console, window: {}, location: { origin: 'https://books.example.test', protocol: 'https:', hash: '#/banking' },
        document: {
            addEventListener() {}, getElementById: () => null, activeElement: null,
            querySelectorAll: s => boxes[s] || [],
        },
        setTimeout: fn => { seen.timers.push(fn); return 0; }, clearTimeout() {},
        App: { isAdmin: () => admin }, API: { get: call('GET'), post: call('POST') },
    };
    vm.createContext(ctx);
    vm.runInContext(read('utils.js') + '\n' + read('hint.js') + '\n' + read('banking.js')
        + '\nthis.B = BankingPage;', ctx);
    ctx.$ = s => nodes[s] || null;
    ctx.toast = (...a) => seen.toasts.push(a);
    ctx.openModal = (...a) => seen.modals.push(a);
    ctx.askConfirm = async () => true;
    ctx.B._feedsChanged = () => { seen.drawn += 1; };
    ctx.B.go = () => { seen.drawn += 1; };
    return { B: ctx.B, seen };
}

const rows = [
    { account_id: 7, account_number: '1000', name: 'Operating Checking', bank_kind: 'bank',
        feed: { bank_account_id: 3, name: 'Operating Checking' } },
    { account_id: 8, account_number: '2100', name: 'Company Card', bank_kind: 'credit_card', feed: null },
];
const feeds = [{ id: 3, name: 'Operating Checking', is_active: true, bank_kind: 'bank' }];
const off = { connected: false };
const account = (id, type, more = {}) => ({
    id, name: `Prairie ${id}`, last_four: '0001', type, currency: 'USD', balance: '1000.00',
    importable: type === 'checking' || type === 'savings', ...more,
});
const feed = (more = {}) => ({
    connected: true, client_name: 'Example & Company', since: '2026-12-01', last_sync: '',
    accounts: [account('a1', 'checking'), account('a2', 'savings'), account('a3', 'credit_card'),
        account('a4', 'checking', { currency: 'CAD', importable: false })],
    account_map: { a1: 3 }, ...more,
});
const row = (html, id) => {
    const at = html.indexOf(`data-ledgersync-account="${id}"`);
    return html.slice(at, html.indexOf('</tr>', at));
};

test('not connected: the logo, the way to a setup token, and one labelled box', () => {
    const html = load().B._renderLedgersyncSection(off, feeds, rows);
    assert.match(html, /<img src="\/static\/img\/ledgersync-logo\.svg" alt="LedgerSync"/);
    assert.ok(fs.existsSync(path.join(ROOT, 'app/static/img/ledgersync-logo.svg')));
    assert.match(html, /<a href="https:\/\/ledgersyncappv2\.com\/slowbooks-pro" target="_blank" rel="noopener">Get a setup token at LedgerSync<\/a>/);
    assert.match(html, /<form onsubmit="BankingPage\.connectLedgersync\(event\)" data-admin>/);
    assert.match(html, /<label for="ledgersync-token">LedgerSync setup token<\/label>\s*<input id="ledgersync-token" type="password" required autocomplete="off"/);
    assert.match(html, /data-admin-note>An administrator connects the bank feed\./);
    assert.doesNotMatch(html, /Disconnect|Refresh accounts|<table/);
});

test('an account chosen for a bank account that holds a replaced one says what it brings', () => {
    const { B } = load();
    for (const draw of [() => B._renderLedgersyncSection(feed({ replaced_after: { a1: '2026-08-10' } }), feeds, rows),
        () => B._ledgersyncCard(feed({ replaced_after: { a1: '2026-08-10' } }), feeds, rows)]) {
        const html = draw();
        assert.match(row(html, 'a1'), /Imports what is dated after [^<]*2026[^<]*: its bank account already holds/);
        if (html.includes('data-ledgersync-account="a2"')) assert.doesNotMatch(row(html, 'a2'), /Imports what is dated after/);
    }
    // and nothing of the kind without one
    assert.doesNotMatch(B._renderLedgersyncSection(feed(), feeds, rows), /Imports what is dated after/);
});

test('connected: who it is, a box for each account that imports, the rest grayed', () => {
    const html = load().B._renderLedgersyncSection(feed(), feeds, rows);
    assert.match(html, /<strong>Example &amp; Company<\/strong>/);
    assert.match(row(html, 'a1'), /<select class="ledgersync-map" data-ledgersync-id="a1" data-admin aria-label="Import Prairie a1 into"/);
    assert.match(row(html, 'a1'), /<option value="acct:7" selected>/);
    // bank accounts only
    assert.doesNotMatch(html, /acct:8/);
    // nothing is chosen for the person
    assert.doesNotMatch(row(html, 'a2'), / selected/);
    for (const [id, type] of [['a3', 'Credit card'], ['a4', 'Checking (CAD)']]) {
        const cells = row(html, id);
        assert.ok(cells.includes(`>${type}</td>`), cells);
        assert.equal(cells.split('<td style="color:var(--text-muted);">').length, 4, cells);
        assert.match(cells, /Not imported in this version/);
        assert.doesNotMatch(cells, /<select|<button/);
    }
    assert.match(html, /data-write onclick="BankingPage\.refreshLedgersync\(this\)">Refresh accounts/);
    assert.match(html, /data-admin onclick="BankingPage\.disconnectLedgersync\(this\)">Disconnect/);
    assert.doesNotMatch(html, /ledgersync-token/);
});

test('the setup has the sync too, once an account has somewhere to land', () => {
    const { B } = load();
    const html = B._renderLedgersyncSection(feed(), feeds, rows);
    assert.match(html, /Nothing comes in until you sync: below, or any time from <a href="#\/banking">Bank Accounts<\/a>/);
    assert.match(html, /Not synced yet\. Choose how far back to bring transactions in, then sync\./);
    assert.match(html, /<form onsubmit="BankingPage\.syncLedgersync\(event\)" data-write>/);
    assert.match(html, /<label for="ledgersync-since">Import transactions posted since<\/label>\s*<input type="date" id="ledgersync-since" value="2026-12-01"[^>]*aria-describedby="ledgersync-since-help"/);
    assert.match(html, /id="ledgersync-since-help"/);
    assert.match(html, /id="ledgersync-documents-status" role="status"/);
    assert.equal(html.split('Sync LedgerSync</button>').length, 2);
    // nothing chosen yet: a sync would bring nothing, so it is not offered
    const none = B._renderLedgersyncSection(feed({ account_map: {} }), feeds, rows);
    assert.doesNotMatch(none, /syncLedgersync|id="ledgersync-since"|Not synced yet/);
    // an account chosen only for its statements and check images has a sync
    assert.match(B._renderLedgersyncSection(feed({ account_map: {}, document_map: { a9: 3 } }), feeds, rows), /syncLedgersync/);
    // a sync already made says when
    assert.match(B._renderLedgersyncSection(feed({ last_sync: '2026-12-30T10:00:00' }), feeds, rows), /Last successful sync: /);
});

test('a sign-in that may not map reads where each account imports', () => {
    const html = load({ admin: false }).B._renderLedgersyncSection(feed(), feeds, rows);
    assert.doesNotMatch(html, /<select/);
    assert.match(row(html, 'a1'), /Operating Checking/);
    assert.match(row(html, 'a2'), /Not imported/);
});

test('an account no longer shared says so and can still be unmapped', () => {
    const html = load().B._renderLedgersyncSection(
        feed({ accounts: [account('a1', 'checking', { gone: true })] }), feeds, rows);
    assert.match(row(html, 'a1'), /Gone from LedgerSync/);
    assert.match(row(html, 'a1'), /<select class="ledgersync-map"/);
});

test('Bank Accounts has the sync and its date, first of the feeds, and no setup', () => {
    const { B } = load();
    const simplefin = { connected: true, accounts: [], account_map: {}, last_sync: '' };
    const html = B._feedCards(simplefin, off, feeds, rows, feed());
    assert.ok(html.indexOf('id="bank-feed-ledgersync"') < html.indexOf('id="bank-feed-simplefin"'));
    assert.match(html, /<form onsubmit="BankingPage\.syncLedgersync\(event\)" data-write>/);
    assert.match(html, /<label for="ledgersync-since">Import transactions posted since<\/label>\s*<input type="date" id="ledgersync-since" value="2026-12-01"[^>]*aria-describedby="ledgersync-since-help"/);
    assert.match(html, /id="ledgersync-since-help"/);
    assert.match(row(html, 'a1'), /1000\.00 USD/);
    assert.doesNotMatch(html, /data-ledgersync-account="a3"/);
    assert.doesNotMatch(html, /<select|Disconnect/);
    assert.match(B._feedCards(off, off, feeds, rows, off), /No bank feed is connected/);
});

test('a bank that needs a sign-in is said once the card is drawn', async () => {
    const line = { innerHTML: '' };
    const { B, seen } = load({
        answers: { '/ledgersync/status?check=true': { notices: ['Prairie <Bank> needs you to sign in again.'] } },
        boxes: { '.ledgersync-notices': [line] },
    });
    const html = B._renderLedgersyncSection(feed(), feeds, rows);
    assert.match(html, /<div class="ledgersync-notices" role="status"><\/div>/);
    assert.equal(seen.calls.length, 0);
    assert.equal(seen.timers.length, 1);
    await B.checkLedgersyncBanks();
    assert.match(line.innerHTML, /Prairie &lt;Bank&gt; needs you to sign in again\./);
    // nothing mapped: no bank to ask about
    B._renderLedgersyncSection(feed({ account_map: {} }), feeds, rows);
    assert.equal(seen.timers.length, 1);
});

test('a failed question about the banks says nothing', async () => {
    const line = { innerHTML: 'as it was' };
    const { B, seen } = load({
        answers: { '/ledgersync/status?check=true': new Error('no') }, boxes: { '.ledgersync-notices': [line] },
    });
    await B.checkLedgersyncBanks();
    assert.equal(line.innerHTML, 'as it was');
    assert.deepEqual(seen.toasts, []);
});

test('each feed saves its own boxes to its own route', async () => {
    const box = (key, id, value) => ({ dataset: { [key]: id }, value });
    const { B, seen } = load({ boxes: {
        '.ledgersync-map': [box('ledgersyncId', 'a1', 'acct:7'), box('ledgersyncId', 'a2', '')],
        '.mercury-map': [box('mercuryId', 'm1', 'feed:4')],
        '.simplefin-map': [box('sfid', 's1', 'acct:9')],
        '.simplefin-reverse': [{ checked: true, dataset: { sfid: 's1' } }],
    } });
    for (const source of ['ledgersync', 'mercury', 'simplefin']) await B._saveFeedMap(source);
    await B._mapFeedRow('ledgersync', 'a2', 12);
    assert.deepEqual(JSON.parse(JSON.stringify(seen.calls)), [
        ['POST', '/ledgersync/map', { mapping: {}, ledger_mapping: { a1: 7 } }],
        ['POST', '/mercury/map', { mapping: { m1: 4 }, ledger_mapping: {} }],
        ['POST', '/simplefin/map', { mapping: {}, ledger_mapping: { s1: 9 }, reversed: ['s1'] }],
        ['POST', '/ledgersync/map', { mapping: {}, ledger_mapping: { a1: 7, a2: 12 } }],
    ]);
});

test('a control knows its feed, and Reverse signs is SimpleFIN\'s', () => {
    const { B } = load();
    const el = (...names) => ({ classList: { contains: c => names.includes(c) } });
    assert.equal(B._feedOf(el('ledgersync-map')), 'ledgersync');
    assert.equal(B._feedOf(el('mercury-map')), 'mercury');
    assert.equal(B._feedOf(el('simplefin-map')), 'simplefin');
    assert.equal(B._feedOf(el('simplefin-reverse')), 'simplefin');
});

test('connecting sends what was pasted and clears the box; a refusal keeps it', async () => {
    const pasted = crypto.randomBytes(18).toString('base64url');
    const button = {};
    const e = { preventDefault() {}, target: { querySelector: () => button } };
    const input = { value: ` ${pasted} ` };
    let { B, seen } = load({ nodes: { '#ledgersync-token': input } });
    await B.connectLedgersync(e);
    assert.deepEqual({ ...seen.calls[0][2] }, { setup_token: pasted });
    assert.equal(input.value, '');
    assert.equal(seen.drawn, 1);

    input.value = pasted;
    ({ B, seen } = load({
        nodes: { '#ledgersync-token': input }, answers: { '/ledgersync/connect': new Error('Already used.') },
    }));
    await B.connectLedgersync(e);
    assert.equal(input.value, pasted);
    assert.deepEqual(seen.toasts, [['Already used.', 'error']]);
    assert.deepEqual([button.disabled, button.textContent], [false, 'Connect LedgerSync']);
});

test('disconnecting passes on that the token may still be active', async () => {
    const { B, seen } = load({ answers: { '/ledgersync/disconnect': { warning: 'May still be active.' } } });
    await B.disconnectLedgersync({});
    assert.deepEqual(seen.toasts, [['May still be active.', 'error']]);
    assert.equal(seen.drawn, 1);
});
