// The LedgerSync card's Add a bank and Fix this connection (#2030): which
// bank gets a button, how LedgerSync's page is opened, and that its address
// goes to the browser and is put nowhere else.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');
// an address like the ones LedgerSync gives, made for this run
const address = () => `https://link.example.test/s/${crypto.randomBytes(18).toString('base64url')}`;

function load({ answers = {}, boxes = {}, admin = true, desktop = false, blocked = 0, confirms = [] } = {}) {
    const seen = { calls: [], toasts: [], asked: [], opened: [], tabs: [], drawn: 0, timers: [], stored: [] };
    const said = { textContent: '' };
    const call = method => async (url, body) => {
        seen.calls.push([method, url, body]);
        const answer = answers[url];
        if (answer instanceof Error) throw answer;
        return answer || {};
    };
    const store = { setItem: (...a) => seen.stored.push(a), getItem: () => null, removeItem() {} };
    const window = {
        // the desktop shim's window.open hands an outside address to the
        // person's own browser and answers null; a browser answers a tab,
        // or null when it blocked it
        open(url, target) {
            seen.opened.push([url, target]);
            if (desktop) return null;
            if (blocked > 0) { blocked -= 1; return null; }
            const tab = { opener: window, location: url };
            seen.tabs.push(tab);
            return tab;
        },
    };
    const ctx = {
        console, window, location: { origin: 'https://books.example.test', protocol: 'https:', hash: '#/settings' },
        localStorage: store, sessionStorage: store,
        document: {
            addEventListener() {}, activeElement: null,
            getElementById: id => (id === 'ledgersync-link-status' ? said : null),
            querySelectorAll: s => boxes[s] || [],
        },
        setTimeout: fn => { seen.timers.push(fn); return 0; }, clearTimeout() {},
        App: { isAdmin: () => admin, inDesktopShell: () => desktop },
        API: { get: call('GET'), post: call('POST') },
    };
    vm.createContext(ctx);
    vm.runInContext(read('utils.js') + '\n' + read('hint.js') + '\n' + read('banking.js')
        + '\nthis.B = BankingPage;', ctx);
    ctx.toast = (...a) => seen.toasts.push(a);
    ctx.askConfirm = async (message) => { seen.asked.push(message); return confirms.length ? confirms.shift() : true; };
    ctx.B._feedsChanged = () => { seen.drawn += 1; };
    return { B: ctx.B, seen, said };
}

const feeds = [{ id: 3, name: 'Operating Checking', is_active: true, bank_kind: 'bank' }];
const rows = [{ account_id: 7, account_number: '1000', name: 'Operating Checking', bank_kind: 'bank',
    feed: { bank_account_id: 3, name: 'Operating Checking' } }];
const bank = (repair, more = {}) => ({
    connection_id: 'con_TEST_1', bank: 'Prairie & Sons Bank', repair,
    text: `Prairie & Sons Bank says: ${repair}.`, ...more,
});
const feed = (more = {}) => ({
    connected: true, client_name: 'Example Company', since: '2026-12-01', last_sync: '',
    accounts: [{ id: 'a1', name: 'Prairie a1', last_four: '0001', type: 'checking', currency: 'USD', balance: '10.00',
        importable: true, connection_id: 'con_TEST_1', bank: 'Prairie & Sons Bank' }],
    account_map: {}, banks: [], ...more,
});
const button = (data = {}) => ({ dataset: data, disabled: false });
const FIX = '/ledgersync/connections/con_TEST_1/fix-link';

test('a connected company has Add a bank, an administrator\'s, beside Refresh accounts and Disconnect', () => {
    const html = load().B._renderLedgersyncSection(feed(), feeds, rows);
    assert.match(html, /<button type="button" class="btn btn-secondary" data-write onclick="BankingPage\.refreshLedgersync\(this\)">Refresh accounts<\/button>\s*<button type="button" class="btn btn-secondary" data-admin onclick="BankingPage\.addLedgersyncBank\(this\)">Add a bank<\/button>\s*<button type="button" class="btn btn-secondary" data-admin onclick="BankingPage\.disconnectLedgersync\(this\)">Disconnect<\/button>/);
    assert.match(html, /<p id="ledgersync-link-status" role="status" aria-live="polite"/);
    // the hint says what the two buttons do
    assert.match(html, /Add a bank and Fix this connection/);
    // no plan to cancel here, and no way to LedgerSync's billing
    assert.doesNotMatch(html, /Cancel plan|Cancel my|billing/i);
    // not connected: nothing to add a bank to
    assert.doesNotMatch(load().B._renderLedgersyncSection({ connected: false }, feeds, rows), /Add a bank|Fix this connection/);
    // Bank Accounts keeps the day-to-day card: the buttons are the setup's
    assert.doesNotMatch(load().B._ledgersyncCard(feed({ banks: [bank('fix')] }), feeds, rows), /Add a bank|Fix this connection/);
});

test('a bank that needs a sign-in has Fix this connection; the others have their sentence and no button', () => {
    const { B } = load();
    const html = B._renderLedgersyncSection(feed({ banks: [
        bank('fix'), bank('call_bank', { connection_id: 'con_TEST_2' }), bank('bank_down', { connection_id: 'con_TEST_3' }),
    ] }), feeds, rows);
    const line = id => {
        const at = html.indexOf(`data-ledgersync-bank="${id}"`);
        return html.slice(at, html.indexOf('</p>', at));
    };
    assert.match(line('con_TEST_1'), /Prairie &amp; Sons Bank says: fix\. <button type="button" class="btn btn-sm btn-secondary" data-admin data-connection="con_TEST_1" data-bank="Prairie &amp; Sons Bank"\s+aria-label="Fix this connection: Prairie &amp; Sons Bank" onclick="BankingPage\.fixLedgersync\(this\)">Fix this connection<\/button>/);
    for (const [id, word] of [['con_TEST_2', 'call_bank'], ['con_TEST_3', 'bank_down']]) {
        assert.ok(line(id).includes(`Prairie &amp; Sons Bank says: ${word}.`), line(id));
        assert.doesNotMatch(line(id), /<button/);
    }
    // a bank that is well has no line at all
    assert.doesNotMatch(B._renderLedgersyncSection(feed(), feeds, rows), /data-ledgersync-bank|Fix this connection<\/button>/);
    // a sign-in that is not an administrator's reads who does it, and has no button
    const plain = load({ admin: false }).B._ledgersyncBankLines([bank('fix')]);
    assert.doesNotMatch(plain, /<button/);
    assert.match(plain, /An administrator starts the sign-in from here\./);
});

test('when the banks have answered, each line is drawn again and the setup says a sentence once', async () => {
    const setup = { dataset: { setup: '1' }, innerHTML: '' }, daily = { innerHTML: '' }, lines = { innerHTML: '' };
    const fix = bank('fix');
    const { B } = load({
        boxes: { '.ledgersync-notices': [setup, daily], '.ledgersync-banks': [lines] },
        answers: { '/ledgersync/status?check=true': {
            notices: [`${fix.text} An administrator starts the sign-in with Fix this connection.`, 'Your LedgerSync account is not active.'],
            banks: [fix],
        } },
    });
    await B.checkLedgersyncBanks();
    assert.match(lines.innerHTML, /data-connection="con_TEST_1"/);
    assert.doesNotMatch(setup.innerHTML, /says: fix/);
    assert.match(setup.innerHTML, /Your LedgerSync account is not active\./);
    // Bank Accounts has no button, so its line says where the button is
    assert.match(daily.innerHTML, /says: fix\. An administrator starts the sign-in with Fix this connection\./);
});

test('Add a bank asks for a new link at each press and opens it in a new tab cut off from the page', async () => {
    const first = address();
    const answers = { '/ledgersync/bank-link': { url: first } };
    const { B, seen, said } = load({ answers });
    const pressed = button();
    await B.addLedgersyncBank(pressed);
    assert.deepEqual(seen.calls, [['POST', '/ledgersync/bank-link', undefined]]);
    // a blank tab first, its way back to this page removed, then the address
    assert.deepEqual(seen.opened, [['', '_blank']]);
    assert.deepEqual(seen.tabs, [{ opener: null, location: first }]);
    assert.equal(seen.asked.length, 0);
    assert.match(said.textContent, /is open in your browser\. When you are done there, choose Refresh accounts\./);
    assert.match(said.textContent, /A new bank's accounts can take a minute: if they are not listed yet, choose Refresh accounts again\./);
    assert.equal(pressed.disabled, false);
    // nothing reads LedgerSync again by itself: no timer, no redraw
    assert.equal(seen.timers.length, 0);
    assert.equal(seen.drawn, 0);
    // the address is in no message, no storage and no line of the page
    assert.ok(!said.textContent.includes(first));
    assert.deepEqual(seen.stored, []);
    assert.deepEqual(seen.toasts, []);
    // the next press asks again and opens what that answer gave
    const second = address();
    answers['/ledgersync/bank-link'] = { url: second };
    await B.addLedgersyncBank(pressed);
    assert.equal(seen.calls.length, 2);
    assert.equal(seen.tabs[1].location, second);
});

test('in the desktop window the address goes to the person\'s own browser by the shim\'s window.open', async () => {
    const url = address();
    const { B, seen, said } = load({ desktop: true, answers: { '/ledgersync/bank-link': { url } } });
    await B.addLedgersyncBank(button());
    assert.deepEqual(seen.opened, [[url, '_blank']]);
    assert.equal(seen.asked.length, 0);
    assert.match(said.textContent, /is open in your browser/);
    // and that is the shim's path for an outside address, not a new bridge
    const shim = read('desktop_shim.js');
    assert.match(shim, /const outside = url && inDesktopShell\(\) \? externalWebUrl\(url\) : '';/);
    assert.match(shim, /window\.pywebview\.api\.open_external\(outside\);/);
    assert.match(read('app.js'), /inDesktopShell\(\) \{ return !!\(window\.SlowbooksDesktop && window\.SlowbooksDesktop\.inShell/);
});

test('a browser that blocks the tab is asked once more at a question, and says so if it blocks that too', async () => {
    const url = address();
    let { B, seen, said } = load({ blocked: 1, answers: { '/ledgersync/bank-link': { url } } });
    await B.addLedgersyncBank(button());
    assert.equal(seen.asked.length, 1);
    assert.match(seen.asked[0], /did not open a new tab/);
    assert.ok(!seen.asked[0].includes(url));
    assert.equal(seen.tabs[0].location, url);
    assert.equal(seen.calls.length, 1);  // the same link: no second asking
    assert.match(said.textContent, /is open in your browser/);

    ({ B, seen, said } = load({ blocked: 2, answers: { '/ledgersync/bank-link': { url } } }));
    await B.addLedgersyncBank(button());
    assert.equal(seen.tabs.length, 0);
    assert.deepEqual(seen.toasts, [['Your browser blocked the new tab. Allow pop-ups for SlowBooks Pro, then try again.', 'error']]);
    assert.equal(said.textContent, '');

    ({ B, seen, said } = load({ blocked: 1, confirms: [false], answers: { '/ledgersync/bank-link': { url } } }));
    await B.addLedgersyncBank(button());
    assert.equal(seen.tabs.length, 0);
    assert.equal(said.textContent, '');
});

test('Fix this connection asks for that bank\'s link and opens it', async () => {
    const url = address();
    const { B, seen, said } = load({ answers: { [FIX]: { url, moved: false } } });
    await B.fixLedgersync(button({ connection: 'con_TEST_1', bank: 'Prairie Bank' }));
    assert.deepEqual(seen.calls, [['POST', FIX, undefined]]);
    assert.equal(seen.asked.length, 0);
    assert.deepEqual(seen.tabs, [{ opener: null, location: url }]);
    assert.equal(said.textContent, 'LedgerSync\'s page for signing in to Prairie Bank is open in your browser. When you are done there, choose Refresh accounts.');
});

test('a bank that will come back as new accounts says so before the browser opens', async () => {
    const url = address();
    let { B, seen, said } = load({ answers: { [FIX]: { url, moved: true } } });
    await B.fixLedgersync(button({ connection: 'con_TEST_1', bank: 'Prairie Bank' }));
    assert.equal(seen.asked.length, 1);
    assert.match(seen.asked[0], /^After this repair, the accounts of Prairie Bank will be listed here as new ones, and each needs its bank account chosen again under Imports into\./);
    assert.ok(!seen.asked[0].includes(url));
    assert.equal(seen.tabs[0].location, url);

    // answered no: nothing opens, and nothing says it did
    ({ B, seen, said } = load({ confirms: [false], answers: { [FIX]: { url, moved: true } } }));
    const pressed = button({ connection: 'con_TEST_1', bank: 'Prairie Bank' });
    await B.fixLedgersync(pressed);
    assert.deepEqual(seen.opened, []);
    assert.equal(said.textContent, '');
    assert.equal(pressed.disabled, false);
    // the question is the app's own, never the browser's
    assert.doesNotMatch(read('banking.js'), /[^.\w](confirm|alert|prompt)\(/);
});

test('a refusal is said in LedgerSync\'s own words and opens nothing', async () => {
    const words = 'You have asked for 10 links this hour. Try again at 3:00 PM.';
    for (const press of [B => B.addLedgersyncBank(button()), B => B.fixLedgersync(button({ connection: 'con_TEST_1' }))]) {
        const { B, seen, said } = load({ answers: { '/ledgersync/bank-link': new Error(words), [FIX]: new Error(words) } });
        await press(B);
        assert.deepEqual(seen.toasts, [[words, 'error']]);
        assert.deepEqual(seen.opened, []);
        assert.equal(said.textContent, '');
    }
});
