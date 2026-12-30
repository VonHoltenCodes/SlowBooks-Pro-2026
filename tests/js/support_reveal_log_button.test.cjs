// Contact support offers Reveal log file only where the server says this
// reader may open the log (can_reveal_log): the installed app, and an
// administrator who is signed in. Drives the real SupportPage.open().
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const NOTE = 'Ask an administrator to send it.';

async function dialog(answer) {
    let html = '';
    const context = {
        window: {},
        navigator: { userAgent: 'TestUA/1.0' },
        document: { addEventListener() {}, getElementById: () => null },
        API: { get: async () => { if (answer instanceof Error) throw answer; return answer; } },
        escapeHtml: (s) => String(s),
        hint: () => '',
        openModal: (_title, body) => { html = body; },
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../app/static/js/support.js'), 'utf8'), context);
    await context.window.SupportPage.open();
    return html;
}

const diag = (extra) => ({
    version: '2.34.2', platform: 'macOS', deployment: 'native', environment: 'Version: v2.34.2',
    reply_to: '', log_tail: '', log_available: false, log_note: '', is_native: true, ...extra,
});

test('a reader the server allows is offered the button', async () => {
    assert.match(await dialog(diag({ can_reveal_log: true })), /Reveal log file/);
});

test('anyone else in the installed app is not, and keeps the note', async () => {
    const html = await dialog(diag({ can_reveal_log: false, log_note: NOTE }));
    assert.doesNotMatch(html, /Reveal log file|revealLog/);
    assert.ok(html.includes(NOTE));
    assert.match(html, /Copy diagnostics/);
});

test('no button when the diagnostics cannot be loaded', async () => {
    assert.doesNotMatch(await dialog(new Error('offline')), /Reveal log file/);
});
