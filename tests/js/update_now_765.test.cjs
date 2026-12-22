// Update now (#765): App.showUpdateJob draws the server's answer under the
// update notice: progress with Cancel while it runs, the sentence and the
// download page's link when a check failed, the next step when the installer
// opened. Pulled out of app.js on its own, with a stand-in for the notice.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');

const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/app.js'), 'utf8');

function escapeHtml(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function showUpdateJob() {
    const m = src.match(/\n    showUpdateJob\(box, job\) \{\n([\s\S]*?)\n    \},\n/);
    assert.ok(m, 'App.showUpdateJob is in app.js');
    return new Function('escapeHtml', 'box', 'job', m[1]).bind(null, escapeHtml);
}

function box() {
    const el = () => ({ hidden: false, disabled: false, textContent: '', innerHTML: '' });
    const parts = {
        '.update-install__status': el(),
        '.update-install__go': el(),
        '.update-install__cancel': el(),
    };
    return { parts, querySelector: sel => parts[sel] };
}

test('while it downloads: progress, Cancel, no Update now', () => {
    const b = box();
    const going = showUpdateJob()(b, { state: 'downloading', received: 1048576 * 5, total: 1048576 * 50 });
    assert.equal(going, true);
    assert.equal(b.parts['.update-install__status'].textContent, 'Downloading the installer: 5.0 of 50.0 MB');
    assert.equal(b.parts['.update-install__cancel'].hidden, false);
    assert.equal(b.parts['.update-install__go'].hidden, true);
});

test('a failed check says which, escaped, with the download page', () => {
    const b = box();
    const going = showUpdateJob()(b, {
        state: 'failed',
        message: 'The update was not installed: <b>signer</b>',
        download_url: 'https://www.slowbookspro.com/#install',
    });
    assert.equal(going, false);
    const html = b.parts['.update-install__status'].innerHTML;
    assert.match(html, /&lt;b&gt;signer&lt;\/b&gt;/);
    assert.match(html, /href="https:\/\/www.slowbookspro.com\/#install"/);
    assert.equal(b.parts['.update-install__cancel'].hidden, true);
    assert.equal(b.parts['.update-install__go'].hidden, false);
});

test('once the installer is open: the next step, nothing to press', () => {
    const b = box();
    const going = showUpdateJob()(b, { state: 'launched', message: 'The installer is open.' });
    assert.equal(going, false);
    assert.equal(b.parts['.update-install__status'].textContent, 'The installer is open.');
    assert.equal(b.parts['.update-install__go'].hidden, true);
    assert.equal(b.parts['.update-install__cancel'].hidden, true);
});

test('the banner sends no address, path or checksum', () => {
    const start = src.slice(src.indexOf('    async startUpdate(box) {'), src.indexOf('    showUpdateJob(box, job) {'));
    assert.match(start, /API\.post\('\/system\/app-update\/start', \{\}\)/);
    assert.doesNotMatch(start, /url|sha256|path:/);
});
