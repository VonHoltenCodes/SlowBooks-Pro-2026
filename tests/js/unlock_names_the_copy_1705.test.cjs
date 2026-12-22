// The unlock screen names a restored copy as the company list does (#1705).
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const { test } = require('node:test');

const ROOT = path.join(__dirname, '../..');

function screen(status) {
    return JSON.parse(execFileSync(process.execPath,
        [path.join(__dirname, 'auth_prompt_probe.js'), JSON.stringify({ status })],
        { cwd: ROOT, encoding: 'utf8' }));
}

test('the unlock screen names a restored copy as the company list does', () => {
    const books = { company_name: 'Lantern Hill Pottery', company_listed_name: 'Lantern Hill Pottery (2)' };
    const login = screen({ setup_needed: false, authenticated: false, ...books });
    assert.match(login.html, />Unlock Lantern Hill Pottery \(2\)</);
    assert.match(login.html, /Enter the password for Lantern Hill Pottery \(2\) to continue\./);
    assert.equal(login.status_company, 'Company: Lantern Hill Pottery (2)');
    // Setup fills in the name the books carry
    const setup = screen({ setup_needed: true, authenticated: false, ...books });
    assert.match(setup.html, /value="Lantern Hill Pottery"/);
});
