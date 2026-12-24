// Two things every bank feed's screens share: a stored moment is shown in
// this computer's own time, and two rows with one name get dropdowns whose
// names differ (the bank, the last four digits).
process.env.TZ = 'America/Chicago';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');

function load() {
    const ctx = {
        console, window: {}, location: { origin: 'https://books.example.test', protocol: 'https:', hash: '#/banking' },
        document: { addEventListener() {}, getElementById: () => null, activeElement: null, querySelectorAll: () => [] },
        setTimeout: () => 0, clearTimeout() {},
        App: { isAdmin: () => true }, API: {},
    };
    vm.createContext(ctx);
    vm.runInContext(read('utils.js') + '\n' + read('hint.js') + '\n' + read('banking.js')
        + '\nthis.B = BankingPage; this.formatDateTime = formatDateTime;', ctx);
    return ctx;
}

// a narrow space before AM/PM in some versions of the date library
const plain = s => s.replace(/[\u202f\u00a0]/g, ' ');

const rows = [{ account_id: 7, account_number: '1000', name: 'Operating Checking', bank_kind: 'bank',
    feed: { bank_account_id: 3, name: 'Operating Checking' } }];
const feeds = [{ id: 3, name: 'Operating Checking', is_active: true, bank_kind: 'bank' }];

test('a stored moment is shown in this computer\'s time, not as UTC', () => {
    const { formatDateTime } = load();
    // the server writes UTC with its offset: 19:20 UTC is 1:20 in the afternoon in Chicago
    assert.equal(plain(formatDateTime('2026-12-24T19:20:11+00:00')), 'Dec 24, 2026, 1:20 PM');
    assert.equal(plain(formatDateTime('2026-12-24T19:20:11Z')), 'Dec 24, 2026, 1:20 PM');
    // one with no offset is UTC too
    assert.equal(plain(formatDateTime('2026-12-24T19:20:11')), 'Dec 24, 2026, 1:20 PM');
    // late in the evening in UTC is still the day before here
    assert.equal(plain(formatDateTime('2026-07-02T03:05:00+00:00')), 'Jul 1, 2026, 10:05 PM');
    assert.equal(formatDateTime(''), '');
    assert.equal(formatDateTime(null), '');
    // what cannot be read is shown as it came
    assert.equal(formatDateTime('soon'), 'soon');
});

test('every feed says when it last synced in local time', () => {
    const { B } = load();
    const at = '2026-12-24T19:20:11+00:00';
    const cards = [
        B._simplefinCard({ connected: true, accounts: [], account_map: {}, last_sync: at, reversed: [] }, feeds, rows),
        B._mercuryCard({ connected: true, accounts: [], account_map: {}, last_sync: at, since: '2026-01-01',
            webhook: { configured: true, last_received: at } }, feeds, rows),
        B._ledgersyncCard({ connected: true, accounts: [], account_map: {}, last_sync: at, since: '2026-01-01' }, feeds, rows),
    ].map(plain);
    assert.match(cards[0], /Last sync: Dec 24, 2026, 1:20 PM/);
    assert.match(cards[1], /Last successful sync: Dec 24, 2026, 1:20 PM/);
    assert.match(cards[1], /Last webhook received: Dec 24, 2026, 1:20 PM\./);
    assert.match(cards[2], /Last successful sync: Dec 24, 2026, 1:20 PM/);
    for (const card of cards) assert.doesNotMatch(card, /19:20/);
});

test('a row is called by its name, and by more only when another row has the same name', () => {
    const { B } = load();
    const a = { id: 'a', name: 'Checking', last_four: '0685', bank: 'Prairie Bank' };
    const b = { id: 'b', name: 'Checking', last_four: '1111', bank: 'Second Bank' };
    const c = { id: 'c', name: 'Savings', last_four: '3248', bank: 'Prairie Bank' };
    assert.equal(B._rowSaid(c, [a, b, c]), 'Savings');
    assert.equal(B._rowSaid(a, [a, b, c]), 'Checking ending in 0685 at Prairie Bank');
    assert.equal(B._rowSaid(b, [a, b, c]), 'Checking ending in 1111 at Second Bank');
    // with only one of them known, what there is
    assert.equal(B._rowSaid({ name: 'Checking', last_four: '0685' }, [a, b]), 'Checking ending in 0685');
    // a SimpleFIN row's bank is its org
    assert.equal(B._rowSaid({ name: 'Checking', org: 'Demo Bank' }, [a, b]), 'Checking at Demo Bank');
});

test('LedgerSync: the bank is under the account\'s name, and two Checkings have two dropdown names', () => {
    const { B } = load();
    const acct = (id, name, last_four, bank, more = {}) => ({ id, name, last_four, bank, type: 'checking',
        currency: 'USD', balance: '10.00', importable: true, ...more });
    const feed = { connected: true, client_name: 'Example Company', since: '2026-12-01', last_sync: '',
        account_map: {}, accounts: [
            acct('a1', 'Checking', '0685', 'Prairie <Bank>'),
            acct('a2', 'Checking', '1111', 'Second Bank'),
            acct('a3', 'Savings', '3248', 'Prairie <Bank>'),
            // one that is not offered does not make a twin of one that is
            acct('a4', 'Savings', '9999', 'Third Bank', { type: 'loan', importable: false }),
            acct('a5', 'Money Market', '7777', ''),
        ] };
    const html = B._renderLedgersyncSection(feed, feeds, rows);
    const names = [...html.matchAll(/aria-label="(Import [^"]* into)"/g)].map(m => m[1]);
    assert.deepEqual(names, [
        'Import Checking ending in 0685 at Prairie &lt;Bank&gt; into',
        'Import Checking ending in 1111 at Second Bank into',
        'Import Savings into',
        'Import Money Market into',
    ]);
    assert.equal(new Set(names).size, names.length);
    // the bank, escaped, under the name; nothing where LedgerSync gave none
    assert.equal(html.split('Prairie &lt;Bank&gt;</div>').length - 1, 2);
    assert.match(html, /Checking ••••1111<div[^>]*>Second Bank<\/div>/);
    assert.match(html, /Money Market ••••7777\s*<\/td>/);
    assert.doesNotMatch(html, /<Bank>/);
    // the day-to-day card on Bank Accounts names the bank too
    assert.match(B._ledgersyncCard({ ...feed, account_map: { a2: 3 } }, feeds, rows), /Checking ••••1111<div[^>]*>Second Bank<\/div>/);
});

test('Mercury and SimpleFIN: two rows with one name have two dropdown names', () => {
    const { B } = load();
    const mercury = B._renderMercurySection({ connected: true, since: '2026-01-01', last_sync: '', account_map: {},
        webhook: { configured: false }, accounts: [
            { id: 'm1', name: 'Checking', last_four: '1234', balance: '1.00', available_balance: '1.00' },
            { id: 'm2', name: 'Checking', last_four: '5678', balance: '1.00', available_balance: '1.00' },
        ] }, feeds, rows);
    assert.deepEqual([...mercury.matchAll(/aria-label="(Import [^"]* into)"/g)].map(m => m[1]),
        ['Import Checking ending in 1234 into', 'Import Checking ending in 5678 into']);
    const simplefin = B._renderFeedSection({ connected: true, last_sync: '', account_map: {}, reversed: [], accounts: [
        { id: 's1', name: 'Checking', org: 'Demo Bank', balance: '1.00', currency: 'USD' },
        { id: 's2', name: 'Checking', org: 'Other Bank', balance: '1.00', currency: 'USD' },
        { id: 's3', name: 'Savings', org: 'Demo Bank', balance: '1.00', currency: 'USD' },
    ] }, feeds, rows);
    assert.deepEqual([...simplefin.matchAll(/aria-label="(Import [^"]* into)"/g)].map(m => m[1]),
        ['Import Checking at Demo Bank into', 'Import Checking at Other Bank into', 'Import Savings into']);
});
