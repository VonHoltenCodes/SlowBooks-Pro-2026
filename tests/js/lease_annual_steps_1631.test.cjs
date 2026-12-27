/* A lease's yearly rent steps (#1631, leases.js): one every year, on the
 * start date's anniversary, whatever day that is. Run:
 *   node --test tests/js/lease_annual_steps_1631.test.cjs
 */
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../app/static/js/leases.js'), 'utf8');
const context = {};
vm.createContext(context);
vm.runInContext(`${source}\nglobalThis.steps = leaseAnnualSteps;`, context);
const steps = (...a) => Array.from(context.steps(...a), s => `${s.date} ${s.rent}`);

test('a lease begun on February 29 steps every year, on the 28th or the 29th', () => {
    assert.deepEqual(steps('2028-02-29', '2033-02-28', 1000, 10), [
        '2029-02-28 1100.00',
        '2030-02-28 1210.00',
        '2031-02-28 1331.00',
        '2032-02-29 1464.10',
        '2033-02-28 1610.51',
    ]);
});

test('any other day is its own anniversary, through the last day of the term', () => {
    assert.deepEqual(steps('2027-01-31', '2029-01-31', 1000, 3), [
        '2028-01-31 1030.00',
        '2029-01-31 1060.90',
    ]);
    assert.deepEqual(steps('2027-02-28', '2028-12-31', 1000, 3), ['2028-02-28 1030.00']);
    assert.deepEqual(steps('2027-01-01', '2027-12-31', 1000, 3), []);
});

test('half a cent rounds up', () => {
    // 1,000.50 at 5% is 1,050.525
    assert.deepEqual(steps('2027-01-01', '2028-01-01', 1000.5, 5), ['2028-01-01 1050.53']);
});
