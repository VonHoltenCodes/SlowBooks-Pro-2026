// Firm Staff (#1961): Add Person asks once however often it is pressed
// while the request is out.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const { randomUUID } = require('node:crypto');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');

// made up each run: nothing that looks like a password is written here
const oneTime = () => randomUUID();

function page(post) {
    const fields = {
        '#firm-new-username': { value: ' lee ' },
        '#firm-new-display': { value: 'Lee Park' },
        '#firm-new-role': { value: 'bookkeeper' },
        '#firm-new-every': { checked: true },
        '#firm-add-person': { disabled: false },
    };
    const said = [];
    const context = {
        window: {}, console, fields, said,
        document: { getElementById: () => null },
        $: sel => fields[sel] || null,
        escapeHtml: s => String(s ?? ''),
        toast: (text, kind) => said.push([text, kind || '']),
        API: { post },
    };
    vm.createContext(context);
    vm.runInContext(`${read('firm_staff.js')}\nglobalThis.FirmStaff = FirmStaff;`, context);
    context.FirmStaff.showOneTime = (...args) => said.push(['one-time', args[1].username]);
    context.FirmStaff.load = () => {};
    return context;
}

test('the button that adds a person has a name the page can find', () => {
    assert.match(read('firm_staff.js'), /<button type="button" class="btn btn-primary" id="firm-add-person" onclick="FirmStaff\.add\(\)">Add Person<\/button>/);
});

test('a second press while the request is out asks nothing', async () => {
    const sent = [];
    let answer;
    const c = page((url, body) => { sent.push([url, body]); return new Promise(resolve => { answer = resolve; }); });
    const first = c.FirmStaff.add();
    assert.equal(c.fields['#firm-add-person'].disabled, true);
    await c.FirmStaff.add();
    await c.FirmStaff.add();
    assert.equal(sent.length, 1);
    assert.equal(JSON.stringify(sent[0]), JSON.stringify(['/auth/firm/staff', { username: 'lee', display_name: 'Lee Park', role: 'bookkeeper', every_company: true }]));
    answer({ username: 'lee', display_name: 'Lee Park', password: oneTime() });
    await first;
    assert.equal(c.fields['#firm-add-person'].disabled, false);
    assert.equal(JSON.stringify(c.said), JSON.stringify([['one-time', 'lee']]));
    // and it can be pressed again for the next person
    c.fields['#firm-new-username'].value = 'kim';
    const next = c.FirmStaff.add();
    assert.equal(sent.length, 2);
    answer({ username: 'kim', display_name: 'Kim', password: oneTime() });
    await next;
});

test('a refusal gives the button back', async () => {
    const c = page(async () => { throw new Error('Username already exists'); });
    await c.FirmStaff.add();
    assert.equal(c.fields['#firm-add-person'].disabled, false);
    assert.equal(JSON.stringify(c.said), JSON.stringify([['Username already exists', 'error']]));
    assert.equal(c.fields['#firm-new-username'].value, ' lee ');
});
