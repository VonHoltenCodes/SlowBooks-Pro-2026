// Nonprofit corporation in the Legal entity lists (#1705).
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '../..');

function screen(status) {
    return JSON.parse(execFileSync(process.execPath,
        [path.join(__dirname, 'auth_prompt_probe.js'), JSON.stringify({ status })],
        { cwd: ROOT, encoding: 'utf8' }));
}

test('Settings and Setup both offer Nonprofit corporation', () => {
    const src = fs.readFileSync(path.join(ROOT, 'app/static/js/settings.js'), 'utf8');
    const SettingsPage = vm.runInNewContext(`${src}\nSettingsPage;`, { window: {}, console });
    const html = SettingsPage._entityOptions('nonprofit_corp');
    assert.match(html, /<option value="nonprofit_corp" selected>Nonprofit corporation<\/option>/);
    // it is no S corporation: no wages-before-distributions note
    assert.equal(SettingsPage._isSCorp({ entity_type: 'nonprofit_corp' }), false);
    const setup = screen({ setup_needed: true, authenticated: false, company_name: '' });
    assert.equal(setup.screen, 'setup');
    assert.match(setup.html, /<option value="nonprofit_corp">Nonprofit corporation<\/option>/);
    assert.match(setup.html, /Nonprofit corporation also makes this a nonprofit company/);
});
