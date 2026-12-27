// The employee form's Social Security number box (#1654). It shows
// •••-••-1234; it takes the full number or only the last four; an
// administrator with a full number on file gets Show, which asks the server
// for it (purpose "view", recorded in the audit log), and Hide, which puts
// the mask back. A non-administrator never gets the button. What the box
// adds to the saved body: nothing when unchanged, `ssn` for a full number,
// `ssn_last_four` for four digits (clearing a full number on file), both
// cleared when emptied. No number here belongs to anyone: they are built
// from parts.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const escapeHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// area, group and serial in the issued ranges
const number = () => [String(100 + 23), String(10 + 7), String(2000 + 468)].join('-');

function page(role, apiAnswer) {
    const els = {};
    const posted = [];
    const toasts = [];
    const ctx = {
        console, Promise,
        escapeHtml,
        toast: (m, kind) => toasts.push([m, kind]),
        App: { role, isAdmin: () => role === 'admin' },
        API: { post: async (url, body) => { posted.push([url, body]); if (apiAnswer instanceof Error) throw apiAnswer; return apiAnswer; } },
        document: { getElementById: (id) => els[id] || null },
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(ROOT, 'app/static/js/employees.js'), 'utf8') + '\nthis.P = EmployeesPage;', ctx);
    return { P: ctx.P, els, posted, toasts };
}

function box(mask) {
    return { value: mask, dataset: { ssnMask: mask } };
}

function button() {
    const attrs = { 'aria-pressed': 'false' };
    return { textContent: 'Show', getAttribute: (k) => attrs[k], setAttribute: (k, v) => { attrs[k] = v; } };
}

test('the mask shows the last four only', () => {
    const { P } = page('admin');
    assert.equal(P._ssnMask('1234'), '•••-••-1234');
    assert.equal(P._ssnMask(null), '');
});

test('the box adds nothing while it shows what it was given', () => {
    const { P } = page('admin');
    const emp = { ssn_last_four: '2468', has_full_ssn: true };
    assert.deepEqual({ ...P._ssnFields('•••-••-2468', emp, '') }, {});
    const shown = number();
    assert.deepEqual({ ...P._ssnFields(shown, emp, shown) }, {});
    assert.deepEqual({ ...P._ssnFields('', {}, '') }, {});
});

test('a full number is sent as ssn, four digits as the last four', () => {
    const { P } = page('admin');
    const full = number();
    assert.deepEqual({ ...P._ssnFields(` ${full} `, {}, '') }, { ssn: full });
    assert.deepEqual({ ...P._ssnFields(full.replace(/-/g, ''), {}, '') }, { ssn: full.replace(/-/g, '') });
    assert.deepEqual({ ...P._ssnFields('0042', { ssn_last_four: '0041' }, '') }, { ssn_last_four: '0042' });
    // four digits over a full number on file replace it, so the two agree
    assert.deepEqual({ ...P._ssnFields('0042', { ssn_last_four: '2468', has_full_ssn: true }, '') }, { ssn: '', ssn_last_four: '0042' });
    // anything else goes as ssn, for the server's sentence
    assert.deepEqual({ ...P._ssnFields('12-34', {}, '') }, { ssn: '12-34' });
});

test('an emptied box clears what is on file', () => {
    const { P } = page('admin');
    assert.deepEqual({ ...P._ssnFields('', { ssn_last_four: '2468', has_full_ssn: true }, '') }, { ssn: '', ssn_last_four: '' });
    assert.deepEqual({ ...P._ssnFields('  ', { ssn_last_four: '2468' }, '') }, { ssn_last_four: '' });
});

test('Show is drawn for an administrator with a full number on file only', () => {
    const full = { ssn_last_four: '2468', has_full_ssn: true };
    const admin = page('admin').P;
    const html = admin._ssnFieldHtml(7, full);
    assert.match(html, /id="emp-ssn-show"[^>]*data-admin/);
    assert.match(html, /aria-pressed="false"/);
    assert.match(html, /EmployeesPage\.toggleSsn\(7\)/);
    assert.match(html, /value="•••-••-2468"/);
    assert.match(html, /<label for="emp-ssn">Social Security number<\/label>/);
    assert.match(html, /title="The full Social Security number/);
    // only the last four on file, or a new employee: no Show
    assert.doesNotMatch(admin._ssnFieldHtml(7, { ssn_last_four: '2468', has_full_ssn: false }), /emp-ssn-show/);
    assert.doesNotMatch(admin._ssnFieldHtml(null, full), /emp-ssn-show/);
    for (const role of ['bookkeeper', 'readonly', 'accountant']) {
        assert.doesNotMatch(page(role).P._ssnFieldHtml(7, full), /emp-ssn-show/, role);
    }
});

test('Show asks the server with purpose view, Hide puts the mask back', async () => {
    const full = number();
    const { P, els, posted } = page('admin', { employee_id: 7, ssn: full, ssn_last_four: '2468', has_full_ssn: true });
    els['emp-ssn'] = box('•••-••-2468');
    els['emp-ssn-show'] = button();
    await P.toggleSsn(7);
    assert.deepEqual(posted.map(([u, b]) => [u, { ...b }]), [['/employees/7/ssn', { purpose: 'view' }]]);
    assert.equal(els['emp-ssn'].value, full);
    assert.equal(els['emp-ssn-show'].getAttribute('aria-pressed'), 'true');
    assert.equal(els['emp-ssn-show'].textContent, 'Hide');
    // the shown number saved unchanged adds nothing
    assert.deepEqual({ ...P._ssnFields(els['emp-ssn'].value, { ssn_last_four: '2468', has_full_ssn: true }, P._ssnRevealed) }, {});
    await P.toggleSsn(7);
    assert.equal(posted.length, 1);  // Hide asks nothing
    assert.equal(els['emp-ssn'].value, '•••-••-2468');
    assert.equal(P._ssnRevealed, '');
    assert.equal(els['emp-ssn-show'].getAttribute('aria-pressed'), 'false');
    assert.equal(els['emp-ssn-show'].textContent, 'Show');
});

test('Hide keeps a number typed over the shown one', async () => {
    const { P, els } = page('admin', { ssn: number() });
    els['emp-ssn'] = box('•••-••-2468');
    els['emp-ssn-show'] = button();
    await P.toggleSsn(7);
    els['emp-ssn'].value = '0042';
    await P.toggleSsn(7);
    assert.equal(els['emp-ssn'].value, '0042');
});

test('a refusal is said and nothing is shown', async () => {
    const { P, els, toasts } = page('admin', new Error('Admin role required'));
    els['emp-ssn'] = box('•••-••-2468');
    els['emp-ssn-show'] = button();
    await P.toggleSsn(7);
    assert.equal(els['emp-ssn'].value, '•••-••-2468');
    assert.deepEqual(toasts, [['Admin role required', 'error']]);
    assert.equal(els['emp-ssn-show'].getAttribute('aria-pressed'), 'false');
});

test('save sends the box through _ssnFields, never as ssn_entry', () => {
    const src = fs.readFileSync(path.join(ROOT, 'app/static/js/employees.js'), 'utf8');
    const save = src.slice(src.indexOf('async save(e, id)'), src.indexOf('_detailHints(id)'));
    assert.ok(save.includes('delete data.ssn_entry'));
    assert.ok(save.includes('EmployeesPage._ssnFields(ssnTyped'));
    assert.ok(!src.includes('name="ssn_last_four"'));
});

test('typing over the mask starts the number afresh; a click selects nothing', () => {
    const { P } = page('admin');
    const ev = (inputType, data) => ({ inputType, data, prevented: false, preventDefault() { this.prevented = true; } });
    const b = { ...box('•••-••-2468'), maxLength: 11 };
    let e = ev('insertText', '5');
    P._ssnBeforeInput(b, e);
    assert.equal(b.value, '5');
    assert.equal(e.prevented, true);
    // once changed, typing is the browser's own
    e = ev('insertText', '1');
    P._ssnBeforeInput(b, e);
    assert.equal(b.value, '5');
    assert.equal(e.prevented, false);
    // a delete key on the mask empties the box
    const c = { ...box('•••-••-2468'), maxLength: 11 };
    P._ssnBeforeInput(c, ev('deleteContentBackward', null));
    assert.equal(c.value, '');
    // a paste replaces it, cut to the box's length
    const d = { ...box('•••-••-2468'), maxLength: 11 };
    P._ssnBeforeInput(d, { inputType: 'insertFromPaste', data: null, dataTransfer: { getData: () => '000-00-0000 extra' }, preventDefault() {} });
    assert.equal(d.value, '000-00-0000');
    // undo is left alone
    const u = { ...box('•••-••-2468'), maxLength: 11 };
    P._ssnBeforeInput(u, ev('historyUndo', null));
    assert.equal(u.value, '•••-••-2468');
});
