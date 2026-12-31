// Past customers sorts by its column headings (#1958): a press asks the
// server for the rows in that order, the heading says how it is sorted and
// keeps the keyboard, and Save CSV, Labels PDF and the view's address carry
// the same order. Drives the real terms.js, reports.js and list helper.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const read = (name) => fs.readFileSync(path.join(JS, name), 'utf8');

const ROW = {
    customer_id: 7, name: 'Riverside Fund', company: '', phone: '', service_address: '', first_job: null,
    last_job: null, job_count: 1, lifetime_sales: 5, last_job_name: '', last_job_type: '', do_not_contact: false,
};

// #pc-content as the browser keeps it: setting innerHTML makes new controls,
// and one that had focus is gone, leaving focus on the body.
function contentBox(doc) {
    let html = '';
    let controls = [];
    const box = {
        closest: () => null,
        contains: (el) => controls.includes(el),
        get innerHTML() { return html; },
        set innerHTML(next) {
            if (controls.includes(doc.activeElement)) doc.activeElement = doc.body;
            html = next;
            controls = [...html.matchAll(/(<th [^>]*>)?<(button|a) ([^>]*)>(.*?)<\/\2>/g)].map(([, th, , attrs, words]) => {
                const el = {
                    words: words.replace(/ ?<span.*/, ''),
                    sorted: /\bsort-active\b/.test(th || ''),
                    getAttribute: (name) => (attrs.match(new RegExp(`(?:^| )${name}="([^"]*)"`)) || [])[1] ?? null,
                    focus() { if (controls.includes(el)) doc.activeElement = el; },
                };
                return el;
            });
        },
        querySelectorAll(sel) {
            assert.equal(sel, 'a[href], button');
            return controls;
        },
        querySelector(sel) {
            if (sel === 'th.sort-active .th-sort') return controls.find(c => c.sorted) || null;
            const [, key] = sel.match(/^\[data-row-key="(.*)"\]$/);
            return controls.find(c => c.getAttribute('data-row-key') === key) || null;
        },
        control: (words) => controls.find(c => c.words === words),
    };
    return box;
}

// The report open, with the server's answers held until the test gives them
// when `held` is set. Each answer has its number in the first row's name,
// and customer 8's row on the other side of customer 7's from the last.
async function open(prefill = {}, { mode = 'business', held = false } = {}) {
    const asked = [];
    const waiting = [];
    const body = { name: 'body' };
    const document = { body, activeElement: body, addEventListener() {}, getElementById: () => null, querySelector: () => null };
    const content = contentBox(document);
    const ctx = {
        console, URLSearchParams, window: {}, setTimeout, clearTimeout,
        document, CSS: { escape: (s) => s },
        location: { hash: '#/reports/past-customers' },
        history: { state: null, replaceState(_s, _t, url) { ctx.location.hash = url; } },
        App: { settings: {}, parseHash: (h) => ({ path: h.slice(1).split('?')[0] }), dialogAddressed() {} },
        API: {
            get: (url) => {
                asked.push(url);
                const rows = [{ ...ROW, name: `answer ${asked.length}` }, { ...ROW, customer_id: 8, name: 'Hill Trust' }];
                if (asked.length % 2 === 0) rows.reverse();
                const answer = { rows, total_rows: 2, total_sales: 10 };
                return held ? new Promise((resolve, reject) => waiting.push({ give: (change = {}) => resolve({ ...answer, ...change }), fail: () => reject(new Error('offline')) }))
                    : Promise.resolve(answer);
            },
        },
        $: (sel) => (sel === '#pc-content' ? content : null),
        openModal() {},
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (v) => '$' + Number(v || 0).toFixed(2),
        formatDate: (v) => v,
        hint: () => '',
    };
    vm.createContext(ctx);
    vm.runInContext(read('terms.js') + '\nthis.Terms = Terms; this.T = T;', ctx);
    const utils = read('utils.js');
    for (const name of ['focusFor', '_byKeyboard']) {
        const at = utils.indexOf(`\nfunction ${name}(`);
        vm.runInContext(utils.slice(at, utils.indexOf('\n}\n', at) + 3), ctx);
    }
    vm.runInContext(utils.slice(utils.indexOf('const _listSortState = {};'), utils.indexOf('function filterRows(')), ctx);
    vm.runInContext(read('reports.js') + '\nthis.ReportsPage = ReportsPage;', ctx);
    ctx.Terms.init({ company_type: mode });
    const opened = ctx.ReportsPage.pastCustomers(prefill);
    if (held) waiting.shift().give();
    await opened;
    return { ctx, page: ctx.ReportsPage, content, asked, waiting };
}

// [[words, aria-sort, arrow], …] of the headings as drawn
function headings(html) {
    return [...html.matchAll(/<th scope="col" class="([^"]*)" aria-sort="(\w+)"><button type="button" class="th-sort" onclick="ReportsPage\.sortPastCustomers\('(\w+)'\)">([^<]*)(?: <span class="sort-arrow" aria-hidden="true">(.)<\/span>)?<\/button><\/th>/g)]
        .map(([, cls, sorted, key, words, arrow]) => ({ cls, sorted, key, words, arrow: arrow || '' }));
}
const sortedOnes = (html) => headings(html).filter(h => h.sorted !== 'none').map(h => [h.key, h.sorted, h.arrow]);
const query = (url) => Object.fromEntries(new URLSearchParams(url.split('?')[1] || ''));

test('every heading is a button, and none says it is sorted until one is pressed', async () => {
    const { content, asked } = await open();
    const all = headings(content.innerHTML);
    assert.equal(all.length, 9);
    assert.equal((content.innerHTML.match(/<th /g) || []).length, 9);
    assert.deepEqual(sortedOnes(content.innerHTML), []);
    assert.deepEqual(all.filter(h => /\bamount\b/.test(h.cls)).map(h => h.key), ['job_count', 'lifetime_sales']);
    // no order asked for: the server's own
    assert.deepEqual(query(asked[0]), { active: 'all' });
});

test('the headings are in the company\'s words', async () => {
    const { content } = await open({}, { mode: 'nonprofit' });
    assert.deepEqual(headings(content.innerHTML).map(h => h.words), ['Donor', 'Company', 'Phone', 'Service address',
        'First grant', 'Last grant', 'Grants', 'Lifetime sales', 'Last grant']);
});

test('a press sorts by the column, another turns it round, and another column starts over', async () => {
    const { page, content, asked } = await open();
    const press = async (key) => {
        await page.sortPastCustomers(key);
        const { sort, direction } = query(asked.at(-1));
        return [sort, direction, ...sortedOnes(content.innerHTML)];
    };
    assert.deepEqual(await press('lifetime_sales'), ['lifetime_sales', 'asc', ['lifetime_sales', 'ascending', '▲']]);
    assert.deepEqual(await press('lifetime_sales'), ['lifetime_sales', 'desc', ['lifetime_sales', 'descending', '▼']]);
    assert.deepEqual(await press('lifetime_sales'), ['lifetime_sales', 'asc', ['lifetime_sales', 'ascending', '▲']]);
    // a date starts newest first, as on every list
    for (const key of ['first_job', 'last_job']) {
        assert.deepEqual(await press(key), [key, 'desc', [key, 'descending', '▼']]);
        assert.deepEqual(await press(key), [key, 'asc', [key, 'ascending', '▲']]);
    }
    for (const key of ['name', 'company', 'phone', 'service_address', 'job_count', 'last_job_name']) {
        assert.deepEqual(await press(key), [key, 'asc', [key, 'ascending', '▲']]);
    }
    // not a column: nothing is asked
    const n = asked.length;
    await page.sortPastCustomers('constructor');
    assert.equal(asked.length, n);
});

test('Save CSV, Labels PDF and the address carry the order and the filters', async () => {
    const { ctx, page, content } = await open({ city: 'Austin' });
    await page.sortPastCustomers('last_job');
    const want = { city: 'Austin', active: 'all', sort: 'last_job', direction: 'desc' };
    const opens = [...content.innerHTML.matchAll(/window\.open\('([^']*)','_blank'\)">([^<]*)</g)];
    assert.deepEqual(opens.map(m => [m[2], m[1].split('?')[0]]),
        [['Save CSV', '/api/customers/past.csv'], ['Labels PDF', '/api/customers/past/labels.pdf']]);
    for (const [, url] of opens) assert.deepEqual(query(url), want);
    assert.deepEqual(query(ctx.location.hash), want);
    // a filter changed after that keeps the order
    page.setPastParam('state', 'TX');
    assert.deepEqual(query(ctx.location.hash), { ...want, state: 'TX' });
});

test('an address with an order opens in it, and one it does not know is left out', async () => {
    const kept = await open({ sort: 'job_count', direction: 'desc' });
    assert.deepEqual(query(kept.asked[0]), { active: 'all', sort: 'job_count', direction: 'desc' });
    assert.deepEqual(sortedOnes(kept.content.innerHTML), [['job_count', 'descending', '▼']]);
    const odd = await open({ sort: 'job_count', direction: 'sideways' });
    assert.deepEqual(query(odd.asked[0]), { active: 'all', sort: 'job_count', direction: 'asc' });
    const unknown = await open({ sort: "x')", direction: 'desc' });
    assert.deepEqual(query(unknown.asked[0]), { active: 'all' });
    assert.deepEqual(sortedOnes(unknown.content.innerHTML), []);
});

test('the rows stay up while they are sorted, and the keyboard stays on the heading', async () => {
    const { ctx, page, content, waiting } = await open({}, { held: true });
    const pressed = content.control('Customer');
    pressed.focus();
    const done = page.sortPastCustomers('name');
    assert.match(content.innerHTML, /answer 1/);
    assert.equal(ctx.document.activeElement, pressed);
    waiting.shift().give();
    await done;
    assert.match(content.innerHTML, /answer 2/);
    assert.notEqual(content.control('Customer'), pressed);
    assert.equal(ctx.document.activeElement, content.control('Customer'));
});

test('a control in the report that Tab reached before the answer came keeps the keyboard', async () => {
    const { ctx, page, content, waiting } = await open({}, { held: true });
    // another heading, a button above the table, and a row's link, whose
    // row comes back in another place
    for (const words of ['Company', 'Lifetime sales', 'Save CSV', 'Labels PDF', 'Hill Trust', 'Hill Trust']) {
        content.control('Customer').focus();
        const done = page.sortPastCustomers('name');
        const reached = content.control(words);
        reached.focus();
        waiting.shift().give();
        await done;
        assert.notEqual(content.control(words), reached, words);
        assert.equal(ctx.document.activeElement.words, words);
        assert.equal(ctx.document.activeElement, content.control(words));
    }
    // a row no longer there: the heading sorted by
    content.control('Hill Trust').focus();
    const done = page.sortPastCustomers('company');
    waiting.shift().give({ rows: [ROW], total_rows: 1 });
    await done;
    assert.equal(ctx.document.activeElement, content.control('Company'));
});

test('focus outside the report is left where it is', async () => {
    const { ctx, page, content, waiting } = await open({}, { held: true });
    for (const outside of [{ name: 'the City box' }, ctx.document.body]) {
        content.control('Customer').focus();
        const done = page.sortPastCustomers('name');
        ctx.document.activeElement = outside;
        waiting.shift().give();
        await done;
        assert.equal(ctx.document.activeElement, outside);
    }
});

test('of two quick presses the last one is what shows, whichever is answered first', async () => {
    const { page, content, waiting } = await open({}, { held: true });
    const first = page.sortPastCustomers('lifetime_sales');
    const second = page.sortPastCustomers('lifetime_sales');
    const [one, two] = waiting.splice(0);
    two.give();
    await second;
    one.fail();
    await first;
    assert.match(content.innerHTML, /answer 3/);
    assert.deepEqual(sortedOnes(content.innerHTML), [['lifetime_sales', 'descending', '▼']]);
    assert.match(content.innerHTML, /past\.csv\?active=all&sort=lifetime_sales&direction=desc'/);
});
