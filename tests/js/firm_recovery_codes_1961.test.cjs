// A firm administrator's recovery codes (#1961), as the pages show them:
// the sheet that is shown once and not passed without the tick, before the
// first company or any other; Use a recovery code under Forgot your
// password?; and Firm Staff's count and its new set.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const { randomUUID } = require('node:crypto');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');
const read = f => fs.readFileSync(path.join(ROOT, 'app/static/js', f), 'utf8');

// made up each run: nothing that looks like a code or a password is kept here
const LETTERS = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';
const group = () => Array.from({ length: 4 }, () => LETTERS[Math.floor(Math.random() * LETTERS.length)]).join('');
const madeUpCodes = () => Array.from({ length: 10 }, () => [group(), group(), group(), group()].join('-'));
const madeUpPassword = () => randomUUID();

function esc(s) {
    return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function classList() {
    const names = new Set();
    return { add: n => names.add(n), remove: n => names.delete(n), contains: n => names.has(n) };
}

// An element that answers any selector with a stand-in of its own, as the
// other sign-in page probes do: what was drawn is read from innerHTML.
function fakeEl(tag, values) {
    const stubs = {};
    const el = {
        tagName: tag, id: '', attrs: {}, children: [], textContent: '', innerHTML: '', value: '',
        hidden: false, disabled: false, checked: false, removed: false, isConnected: true,
        listeners: {}, style: {}, classList: classList(),
        setAttribute(k, v) { if (k === 'id') this.id = v; this.attrs[k] = v; },
        appendChild(c) { this.children.push(c); return c; },
        remove() { this.removed = true; },
        querySelector(sel) {
            if (!stubs[sel]) {
                stubs[sel] = fakeEl('stub', values);
                if (values && sel in values) stubs[sel].value = values[sel];
            }
            return stubs[sel];
        },
        stubs,
        addEventListener(name, fn) { this.listeners[name] = fn; },
        focus() {},
    };
    return el;
}

// The sign-in page on an install with a firm profile: `statuses` are
// answered in turn (the last repeats), `answers` are the POSTs' answers.
function signInPage({ statuses, answers = [], values = {} }) {
    const body = fakeEl('body');
    const html = fakeEl('html');
    const calls = [];
    const copied = [];
    let prints = 0;
    const left = statuses.slice();
    const queue = answers.slice();
    const windowListeners = {};
    const ctx = {
        console, URLSearchParams, setTimeout,
        navigator: { clipboard: { writeText: async text => { copied.push(text); } } },
        window: {
            addEventListener(name, fn) { windowListeners[name] = fn; },
            location: { search: '', pathname: '/', hash: '', reload() {} },
            history: { state: null, replaceState() {} },
            print() { prints += 1; },
        },
        fetch: async (url, opts) => {
            if (String(url).endsWith('/firm/offer')) return { ok: true, json: async () => ({ offered: false }) };
            if (!opts || !opts.method) {
                const status = left.length > 1 ? left.shift() : left[0];
                return { ok: true, json: async () => status };
            }
            calls.push({ url, body: JSON.parse(opts.body) });
            const answer = queue.length ? queue.shift() : { status: 'ok', authenticated: true };
            if (typeof answer.status === 'number') {
                return { ok: false, status: answer.status, json: async () => ({ detail: answer.detail }) };
            }
            return { ok: true, json: async () => answer };
        },
        document: {
            body,
            documentElement: html,
            createElement: tag => fakeEl(tag, values),
            addEventListener() {},
            getElementById(id) {
                return body.children.find(c => c.id === id && !c.removed) || (id.startsWith('status-') ? fakeEl('span') : null);
            },
            querySelector() { return fakeEl('stub'); },
        },
    };
    ctx.window.window = ctx.window;
    ctx.window.navigator = ctx.navigator;
    vm.createContext(ctx);
    vm.runInContext(read('hint.js'), ctx);
    vm.runInContext(read('auth.js'), ctx);
    const shown = () => {
        const up = body.children.filter(c => !c.removed && c.id !== 'recovery-codes-printout');
        return up.length ? up[up.length - 1] : null;
    };
    const printSheet = () => body.children.find(c => c.id === 'recovery-codes-printout' && !c.removed) || null;
    const settle = () => new Promise(r => setTimeout(r, 0));
    return { ctx, body, html, calls, copied, prints: () => prints, shown, printSheet, settle, windowListeners, auth: () => ctx.window.SlowbooksAuth };
}

const BEFORE = {
    setup_needed: false, authenticated: false, multi_user: false, company_name: '',
    accountants_copy: null, desktop: false, firm: { sign_in: true },
};
const signedIn = more => ({
    ...BEFORE,
    firm: { sign_in: true, signed_in: true, username: 'morgan', display_name: 'Morgan Reyes', must_change_password: false, companies: [], admin: true, ...more },
});

async function codesScreen(statuses, answers) {
    const page = signInPage({ statuses, answers });
    await page.auth().promptAuth();
    await page.settle();
    return page;
}

test('an administrator who is owed their codes is shown them before anything else', async () => {
    const codes = madeUpCodes();
    // owed, and the firm's first company is still to be set up: the codes come first
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true, first_company: true, first_company_name: '' })],
        [{ status: 'ok', codes, saved: false }],
    );
    const overlay = page.shown();
    assert.match(overlay.innerHTML, /Your recovery codes/);
    assert.doesNotMatch(overlay.innerHTML, /company_name|Choose a company/);
    assert.equal(JSON.stringify(page.calls), JSON.stringify([{ url: '/api/auth/firm/recovery-codes', body: {} }]));
    const sheet = overlay.stubs['#auth-codes-box'].innerHTML;
    for (const code of codes) assert.ok(sheet.includes(`<li>${code}</li>`), code);
    assert.match(sheet, /These codes are shown this once\./);
    assert.match(sheet, /Each code works one time\./);
    assert.match(sheet, /Without them, and without another firm administrator, there is no way back in\./);
    assert.match(sheet, /<button type="button" id="recovery-codes-copy"[^>]*>Copy<\/button>/);
    assert.match(sheet, /<button type="button" id="recovery-codes-print"[^>]*>Print<\/button>/);
    assert.match(sheet, /<input type="checkbox" id="recovery-codes-saved"> I have saved these codes<\/label>/);
    assert.match(sheet, /<button type="button" id="recovery-codes-continue" disabled /);
    // the way out is Sign out, never a way on
    assert.match(overlay.stubs['#auth-link-row'].innerHTML, /id="auth-firm-sign-out"/);
    assert.doesNotMatch(overlay.stubs['#auth-link-row'].innerHTML, /auth-firm-page/);
});

test('it is not passed until the box is ticked', async () => {
    const codes = madeUpCodes();
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true }), signedIn({ recovery_codes_left: 10, first_company: true, first_company_name: '' })],
        [{ status: 'ok', codes, saved: false }, { status: 'ok', authenticated: false, first_company: true }],
    );
    const overlay = page.shown();
    const tick = overlay.stubs['#recovery-codes-saved'];
    const go = overlay.stubs['#recovery-codes-continue'];
    const said = overlay.stubs['#recovery-codes-said'];
    // pressed without the tick (a page whose button was enabled by hand): nothing is sent
    await go.listeners.click();
    assert.equal(page.calls.length, 1);
    assert.equal(said.textContent, 'Tick the box when you have saved the codes.');
    assert.equal(page.shown(), overlay);
    // ticked: the button is given, and unticking takes it away again
    tick.checked = true; tick.listeners.change();
    assert.equal(go.disabled, false);
    tick.checked = false; tick.listeners.change();
    assert.equal(go.disabled, true);
    tick.checked = true; tick.listeners.change();
    await go.listeners.click();
    await page.settle();
    assert.equal(JSON.stringify(page.calls[1]), JSON.stringify({ url: '/api/auth/firm/recovery-codes/saved', body: {} }));
    // and the next screen is whatever the status says now: no company is
    // forced on a new firm's administrator, who is offered Add a company
    assert.equal(overlay.removed, true);
    assert.doesNotMatch(page.shown().innerHTML, /company_name/);
    assert.match(page.shown().innerHTML, /id="auth-firm-add-company"/);
    assert.ok(!page.shown().innerHTML.includes(codes[0]));
});

test('saved, with one company: straight into the books', async () => {
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true })],
        [{ status: 'ok', codes: madeUpCodes(), saved: false }, { status: 'ok', authenticated: true }],
    );
    let opened = 0;
    page.ctx.window.location.reload = () => { opened += 1; };
    const overlay = page.shown();
    overlay.stubs['#recovery-codes-saved'].checked = true;
    overlay.stubs['#recovery-codes-saved'].listeners.change();
    await overlay.stubs['#recovery-codes-continue'].listeners.click();
    assert.equal(overlay.removed, true);
    assert.equal(opened, 1);
});

test('a refusal to record the tick is said and the button given back', async () => {
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true })],
        [{ status: 'ok', codes: madeUpCodes(), saved: false }, { status: 409, detail: 'That change could not be made.' }],
    );
    const overlay = page.shown();
    overlay.stubs['#recovery-codes-saved'].checked = true;
    overlay.stubs['#recovery-codes-saved'].listeners.change();
    await overlay.stubs['#recovery-codes-continue'].listeners.click();
    assert.equal(overlay.stubs['#recovery-codes-said'].textContent, 'That change could not be made.');
    assert.equal(overlay.stubs['#recovery-codes-continue'].disabled, false);
    assert.equal(overlay.removed, false);
});

test('Copy gives the ten codes and Print prints them alone', async () => {
    const codes = madeUpCodes();
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true })],
        [{ status: 'ok', codes, saved: false }, { status: 'ok', authenticated: true }],
    );
    const overlay = page.shown();
    await overlay.stubs['#recovery-codes-copy'].listeners.click();
    assert.equal(JSON.stringify(page.copied), JSON.stringify([codes.join('\n')]));
    assert.match(overlay.stubs['#recovery-codes-said'].textContent, /^Copied\./);
    overlay.stubs['#recovery-codes-print'].listeners.click();
    assert.equal(page.prints(), 1);
    const sheet = page.printSheet();
    assert.ok(sheet && codes.every(code => sheet.innerHTML.includes(`<li>${code}</li>`)));
    assert.match(sheet.innerHTML, /SlowBooks Pro recovery codes/);
    assert.match(sheet.innerHTML, /For Morgan Reyes\./);
    assert.equal(page.html.classList.contains('printing-recovery-codes'), true);
    // style.css prints that sheet and nothing else, and never shows it
    const css = fs.readFileSync(path.join(ROOT, 'app/static/css/style.css'), 'utf8');
    assert.match(css, /\n#recovery-codes-printout \{ display: none; \}/);
    assert.match(css, /html\.printing-recovery-codes body > \*:not\(#recovery-codes-printout\) \{ display: none !important; \}/);
    // The sheet's id is not the Print button's. They were one id, and the
    // rule above kept the button off the screen: the codes could be copied
    // and never printed (2.35.0-rc.1 gate).
    assert.equal(sheet.id, 'recovery-codes-printout');
    assert.doesNotMatch(css, /#recovery-codes-print[^o]/);
    assert.doesNotMatch(css, /#recovery-codes-(copy|saved|continue|sheet|list)\b/);
    // when printing is over the sheet is gone from the page
    page.windowListeners.afterprint();
    assert.equal(page.printSheet(), null);
    assert.equal(page.html.classList.contains('printing-recovery-codes'), false);
    // and a sheet still there when the person goes on goes too
    overlay.stubs['#recovery-codes-print'].listeners.click();
    page.ctx.window.location.reload = () => {};
    overlay.stubs['#recovery-codes-saved'].checked = true;
    overlay.stubs['#recovery-codes-saved'].listeners.change();
    await overlay.stubs['#recovery-codes-continue'].listeners.click();
    assert.equal(page.printSheet(), null);
});

test('a browser that will not copy says so', async () => {
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true })],
        [{ status: 'ok', codes: madeUpCodes(), saved: false }],
    );
    page.ctx.navigator.clipboard.writeText = async () => { throw new Error('refused'); };
    const overlay = page.shown();
    await overlay.stubs['#recovery-codes-copy'].listeners.click();
    assert.equal(overlay.stubs['#recovery-codes-said'].textContent,
        'This page could not copy them. Select the codes and copy them, or print them.');
});

test('codes that could not be made: the reason, and no way on', async () => {
    const page = await codesScreen(
        [signedIn({ recovery_codes_owed: true })],
        [{ status: 409, detail: 'That change could not be made.' }],
    );
    const overlay = page.shown();
    assert.equal(overlay.stubs['#auth-error'].textContent, 'That change could not be made.');
    // nothing was drawn where the codes go
    assert.ok(!overlay.stubs['#auth-codes-box'] || overlay.stubs['#auth-codes-box'].innerHTML === '');
    assert.ok(!overlay.stubs['#recovery-codes-continue']);
});

test('an administrator who is not owed any goes on as before', async () => {
    const page = await codesScreen([signedIn({ recovery_codes_left: 10, companies: [{ file: 'a.db', name: 'Alpha' }] })], []);
    assert.equal(page.calls.length, 0);
    assert.match(page.shown().innerHTML, /Choose a company/);
    assert.doesNotMatch(page.shown().innerHTML, /auth-codes-low/);
});

test('three or fewer left: the list of companies says so, to the administrator', async () => {
    const companies = [{ file: 'a.db', name: 'Alpha' }];
    const said = async firm => (await codesScreen([signedIn({ companies, ...firm })], [])).shown().innerHTML;
    assert.match(await said({ recovery_codes_left: 3 }),
        /<p id="auth-codes-low" role="status"[^>]*>You have 3 recovery codes left\. Make a new set under Settings, Firm, Firm Staff: the old codes stop working and the new ten are shown once\.<\/p>/);
    assert.match(await said({ recovery_codes_left: 1 }), /You have 1 recovery code left\./);
    assert.match(await said({ recovery_codes_left: 0 }), /You have no recovery codes left\./);
    assert.doesNotMatch(await said({ recovery_codes_left: 4 }), /auth-codes-low/);
    assert.doesNotMatch(await said({ admin: false }), /auth-codes-low/);
});

// ---- Use a recovery code ----------------------------------------------

async function recoverScreen(values, answers) {
    const page = signInPage({ statuses: [BEFORE], answers, values });
    await page.auth().promptAuth();
    const first = page.shown();
    assert.match(first.innerHTML, /<button type="button" id="auth-firm-use-code"[^>]*>Use a recovery code<\/button>/);
    // under Forgot your password?
    const panel = first.innerHTML.slice(first.innerHTML.indexOf('id="auth-forgot-panel"'));
    assert.ok(panel.indexOf('auth-firm-use-code') > 0 && panel.indexOf('auth-firm-use-code') < panel.indexOf('auth-own-company'));
    first.stubs['#auth-firm-use-code'].listeners.click();
    return page;
}

test('Forgot your password? offers Use a recovery code, which asks four things', async () => {
    const page = await recoverScreen({}, []);
    const html = page.shown().innerHTML;
    assert.match(html, /<h2 id="auth-title"[^>]*>Use a recovery code<\/h2>/);
    for (const id of ['auth-username', 'auth-recovery-code', 'auth-new-password', 'auth-new-password-confirm']) {
        assert.ok(html.includes(`id="${id}"`), id);
    }
    assert.match(html, /Each code works one time\./);
    assert.match(page.shown().stubs['#auth-link-row'].innerHTML, /Back to sign in/);
});

test('a code and a new password are sent once, and the sign-in says it worked', async () => {
    const [code] = madeUpCodes();
    const password = madeUpPassword();
    const page = await recoverScreen({
        '#auth-username': ' morgan ', '#auth-recovery-code': ` ${code.toLowerCase()} `,
        '#auth-new-password': password, '#auth-new-password-confirm': password,
    }, [{ status: 'ok' }]);
    const form = page.shown();
    await form.stubs['#auth-form'].listeners.submit({ preventDefault() {} });
    assert.equal(JSON.stringify(page.calls), JSON.stringify([{
        url: '/api/auth/firm/recover',
        body: { username: 'morgan', code: code.toLowerCase(), new_password: password },
    }]));
    const after = page.shown();
    assert.notEqual(after, form);
    assert.match(after.innerHTML, /Sign in to SlowBooks Pro/);
    assert.equal(after.stubs['#auth-lead'].textContent,
        'Your password is changed, and that recovery code is used up. Sign in with the new password.');
});

test('two new passwords that differ send nothing', async () => {
    const page = await recoverScreen({
        '#auth-username': 'morgan', '#auth-recovery-code': madeUpCodes()[0],
        '#auth-new-password': madeUpPassword(), '#auth-new-password-confirm': madeUpPassword(),
    }, []);
    const form = page.shown();
    await form.stubs['#auth-form'].listeners.submit({ preventDefault() {} });
    assert.equal(page.calls.length, 0);
    assert.equal(form.stubs['#auth-error'].textContent, 'Passwords do not match.');
});

test('a refusal is the server\'s one sentence, and the form stays', async () => {
    const password = madeUpPassword();
    const refusal = 'That username and recovery code did not work.';
    const page = await recoverScreen({
        '#auth-username': 'morgan', '#auth-recovery-code': madeUpCodes()[0],
        '#auth-new-password': password, '#auth-new-password-confirm': password,
    }, [{ status: 401, detail: refusal }]);
    const form = page.shown();
    await form.stubs['#auth-form'].listeners.submit({ preventDefault() {} });
    assert.equal(form.stubs['#auth-error'].textContent, refusal);
    assert.equal(page.shown(), form);
    assert.equal(form.stubs['#auth-submit'].disabled, false);
});

// ---- Firm Staff ---------------------------------------------------------

function firmStaff(post) {
    const page = signInPage({ statuses: [BEFORE] });
    const fields = {};
    const opened = [];
    let closed = 0, loads = 0;
    const el = sel => (fields[sel] = fields[sel] || fakeEl('stub'));
    const context = {
        window: { SlowbooksAuth: page.auth() }, console,
        document: { getElementById: () => null },
        $: el,
        escapeHtml: esc,
        formatDate: stamp => 'on:' + String(stamp).slice(0, 10),
        formatDateTime: stamp => String(stamp),
        toast() {},
        openModal: (title, html) => { opened.push([title, html]); },
        closeModal: () => { closed += 1; },
        API: { post },
    };
    vm.createContext(context);
    vm.runInContext(`${read('firm_staff.js')}\nglobalThis.FirmStaff = FirmStaff;`, context);
    context.FirmStaff.load = () => { loads += 1; };
    return { FirmStaff: context.FirmStaff, el, opened, page, closed: () => closed, loads: () => loads };
}

test('Firm Staff says a code was used, to every administrator, and the count to its owner', () => {
    const { FirmStaff } = firmStaff();
    const used = { recovery_codes_left: 9, recovered_at: '2027-01-05T10:00:00+00:00' };
    assert.equal(FirmStaff.codesNote(used, false), 'recovered with a recovery code on on:2027-01-05; 9 left');
    assert.equal(FirmStaff.codesNote(used, true), 'recovered with a recovery code on on:2027-01-05; 9 left');
    assert.equal(FirmStaff.codesNote({ recovery_codes_left: 10, recovered_at: null }, true), '10 recovery codes left');
    assert.equal(FirmStaff.codesNote({ recovery_codes_left: 10, recovered_at: null }, false), '');
    assert.equal(FirmStaff.codesNote({ recovery_codes_left: null, recovered_at: null }, true), '');
    assert.equal(FirmStaff.codesLow({ recovery_codes_left: 2 }),
        'You have 2 recovery codes left. Make a new set with New recovery codes… below: the old codes stop working and the new ten are shown once.');
    assert.equal(FirmStaff.codesLow({ recovery_codes_left: 4 }), '');
    assert.equal(FirmStaff.codesLow({ recovery_codes_left: null }), '');
    assert.match(FirmStaff.formHtml(), /<button type="button" class="btn btn-secondary" id="firm-new-codes" onclick="FirmStaff\.newCodes\(\)">New recovery codes…<\/button>/);
    const source = read('firm_staff.js');
    assert.match(source, /const codes = FirmStaff\.codesNote\(p, p\.username === data\.you\);/);
    assert.match(source, /<p id="firm-codes-low" role="status"/);
});

test('a new set asks for the current password and shows the ten once', async () => {
    const codes = madeUpCodes();
    const password = madeUpPassword();
    const sent = [];
    const staff = firmStaff(async (url, body) => { sent.push([url, body]); return { status: 'ok', codes, saved: true }; });
    staff.FirmStaff.newCodes();
    const [title, form] = staff.opened[0];
    assert.equal(title, 'New recovery codes');
    assert.match(form, /<input id="firm-codes-password" type="password" required autocomplete="current-password">/);
    assert.match(form, /Making a new set stops the old codes working/);
    staff.el('#firm-codes-password').value = password;
    await staff.FirmStaff.makeCodes({ preventDefault() {} });
    assert.equal(JSON.stringify(sent), JSON.stringify([['/auth/firm/recovery-codes', { current_password: password }]]));
    const [shownTitle, sheet] = staff.opened[1];
    assert.equal(shownTitle, 'Your new recovery codes');
    for (const code of codes) assert.ok(sheet.includes(`<li>${code}</li>`), code);
    assert.match(sheet, /These codes are shown this once\./);
    assert.match(sheet, /I have saved these codes/);
    // Continue closes it only once the box is ticked
    const box = staff.el('#firm-codes-shown');
    await box.stubs['#recovery-codes-continue'].listeners.click();
    assert.equal(staff.closed(), 0);
    box.stubs['#recovery-codes-saved'].checked = true;
    box.stubs['#recovery-codes-saved'].listeners.change();
    await box.stubs['#recovery-codes-continue'].listeners.click();
    assert.equal(staff.closed(), 1);
    assert.equal(staff.loads(), 1);
    assert.equal(box.innerHTML, '');
});

test('a wrong current password is said in the dialog, which stays', async () => {
    const staff = firmStaff(async () => { throw new Error('The current password is not right.'); });
    staff.FirmStaff.newCodes();
    staff.el('#firm-codes-password').value = madeUpPassword();
    await staff.FirmStaff.makeCodes({ preventDefault() {} });
    assert.equal(staff.el('#firm-codes-error').textContent, 'The current password is not right.');
    assert.equal(staff.el('#firm-codes-go').disabled, false);
    assert.equal(staff.opened.length, 1);
});
