// NEW-304: the Audit Log showed a logged value that is itself a set of
// named values as "[object Object]". The row a pay run writes when a state
// is figured with an earlier year's tables stores its states that way.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = (name) => fs.readFileSync(path.join(__dirname, '../../app/static/js', name), 'utf8');

async function rendered(logs) {
    const results = { innerHTML: '' };
    const context = {
        console,
        URLSearchParams,
        setTimeout: () => 0,
        escapeHtml: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;'),
        hint: () => '',
        $: (sel) => (sel === '#audit-results' ? results : null),
        API: { get: async () => logs },
        // the shared list (utils.js, #1647): its rows, drawn by the page
        listSource: async () => ({ rows: logs }),
        listViewHtml: (opts) => opts.items.map(opts.row).join(''),
    };
    vm.createContext(context);
    vm.runInContext(JS('audit.js') + '\nthis.AuditPage = AuditPage;', context);
    await context.AuditPage.load();
    return results.innerHTML;
}

const row = (extra) => ({
    id: 1, timestamp: '2027-01-08T15:00:00', username: 'admin', table_name: 'pay_runs',
    record_id: 7, ...extra,
});

test('the states of a prior-year tables choice are spelled out', async () => {
    const html = await rendered([row({
        action: 'OVERRIDE',
        new_values: {
            prior_state_tables: 'GA:2026,OR:2026',
            states: { Georgia: 2026, Oregon: 2026 },
            note: 'Georgia and Oregon figured with 2026 tables (chosen when the run was made).',
        },
    })]);
    assert.ok(!html.includes('[object Object]'));
    assert.ok(html.includes('<strong>states</strong>: Georgia: 2026, Oregon: 2026'));
    assert.ok(html.includes('<strong>prior_state_tables</strong>: GA:2026,OR:2026'));
});

test('a list and a nested value are spelled out on INSERT and UPDATE rows too', async () => {
    const html = await rendered([
        row({ action: 'INSERT', new_values: { tags: ['a', 'b'], name: 'x' } }),
        row({
            action: 'UPDATE', changed_fields: ['meta'],
            old_values: { meta: { a: 1 } }, new_values: { meta: { a: 2, b: [3, 4] } },
        }),
    ]);
    assert.ok(!html.includes('[object Object]'));
    assert.ok(html.includes('<strong>tags</strong>: a, b'));
    assert.ok(html.includes('<strong>meta</strong>: a: 1 → a: 2, b: 3, 4'));
});

test('plain values read as before, and markup in a value is still escaped', async () => {
    const html = await rendered([row({
        action: 'EXPORT', new_values: { count: 3, ok: false, file: '<b>x', gone: null },
    })]);
    assert.ok(html.includes('<strong>count</strong>: 3'));
    assert.ok(html.includes('<strong>ok</strong>: false'));
    assert.ok(html.includes('<strong>file</strong>: &lt;b>x'));
    assert.ok(!html.includes('gone'));
});

// The Action filter offers every action the app writes by hand, so a row
// such as a pay run's OVERRIDE can be found without scrolling for it.
test('the Action filter lists every action the app writes', () => {
    const root = path.join(__dirname, '../../app');
    const written = new Set(['INSERT', 'UPDATE', 'DELETE']);
    const walk = (dir) => {
        for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
            const full = path.join(dir, entry.name);
            if (entry.isDirectory()) walk(full);
            else if (entry.name.endsWith('.py')) {
                for (const m of fs.readFileSync(full, 'utf8').matchAll(/action="([A-Z_]+)"/g)) written.add(m[1]);
            }
        }
    };
    walk(root);
    const page = JS('audit.js');
    assert.ok(written.has('OVERRIDE'));
    for (const action of written) {
        assert.ok(page.includes(`<option value="${action}">${action}</option>`), action);
    }
});
