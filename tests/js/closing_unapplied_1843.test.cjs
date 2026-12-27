// A later closing date says what it leaves on the cash basis before it is
// saved (#1843): money received and not applied to an invoice, or paid and
// not applied to a bill, stays in the period once it is closed.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');

function settingsPage({ saved = '', answer = { received: '0.00', paid: '0.00' }, fails = false, yes = true } = {}) {
    const seen = { asked: [], calls: [] };
    const context = {
        API: {
            get: async (p) => {
                seen.calls.push(p);
                if (fails) throw new Error('no answer');
                return answer;
            },
        },
        setTimeout() {}, T: v => v, encodeURIComponent, Number,
        Terms: { text: v => v, isNonprofit: () => false, isConstruction: () => false },
        escapeHtml: v => String(v ?? ''),
        formatCurrency: v => '$' + Number(v).toFixed(2),
        formatDate: v => v,
        askConfirm: async (q) => { seen.asked.push(q); return yes; },
        toast() {}, URLSearchParams,
        document: { getElementById: () => null, querySelectorAll: () => [] },
        window: {},
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'payment_terms.js'), 'utf8'), context);
    vm.runInContext(fs.readFileSync(path.join(JS, 'settings.js'), 'utf8') + '\nthis.page = SettingsPage;', context);
    context.page._savedClosingDate = saved;
    return { page: context.page, seen };
}

test('no closing date typed, or the one in force, asks nothing', async () => {
    for (const [saved, typed] of [['', ''], ['2026-06-30', '2026-06-30'], ['2026-06-30', '2026-05-31'], ['2026-06-30', '']]) {
        const { page, seen } = settingsPage({ saved, answer: { received: '400.00', paid: '0.00' } });
        assert.equal(await page._confirmClosingUnapplied({ closing_date: typed }), true);
        assert.deepEqual(seen.calls, []);
        assert.deepEqual(seen.asked, []);
    }
});

test('a later date with nothing unapplied saves with no question', async () => {
    const { page, seen } = settingsPage({ saved: '2026-06-30' });
    assert.equal(await page._confirmClosingUnapplied({ closing_date: '2026-07-31' }), true);
    assert.deepEqual(seen.calls, ['/settings/closing-date/unapplied?through=2026-07-31']);
    assert.deepEqual(seen.asked, []);
});

test('money received and not applied is named, with where it stays, and the answer decides', async () => {
    for (const yes of [true, false]) {
        const { page, seen } = settingsPage({ answer: { received: '400.00', paid: '0.00', received_account: 'Unapplied Cash Payment Income', paid_account: null }, yes });
        assert.equal(await page._confirmClosingUnapplied({ closing_date: '2026-06-30' }), yes);
        assert.equal(seen.asked.length, 1);
        const q = seen.asked[0];
        assert.ok(q.startsWith('Dated on or before 2026-06-30: $400.00 received from customers is not applied to an invoice. '), q);
        assert.ok(q.includes('counts in the period it is dated in, as Unapplied Cash Payment Income, and once'), q);
        assert.ok(q.includes('once the period is closed it stays there'), q);
        assert.ok(q.endsWith('Close the books through 2026-06-30 now?'), q);
        assert.ok(!q.includes('paid to vendors'), q);
    }
});

test('both sides are named when both have something', async () => {
    const { page } = settingsPage();
    const q = page._closingUnappliedText({ received: '400.00', paid: '40.00', received_account: 'Prepaid Gifts', paid_account: 'Vendor Prepayments' }, '2026-06-30');
    assert.ok(q.includes(', as Prepaid Gifts or Vendor Prepayments, and once'), q);
    const bare = page._closingUnappliedText({ received: '400.00', paid: '40.00' }, '2026-06-30');
    assert.ok(bare.includes('it is dated in, and once the period is closed it stays there'), bare);
    assert.ok(q.includes('$400.00 received from customers is not applied to an invoice, and $40.00 paid to vendors is not applied to a bill.'), q);
    assert.equal(page._closingUnappliedText({ received: '0.00', paid: '40.00' }, '2026-06-30').includes('received from customers'), false);
});

test('an amount below zero, or none, is not a warning', async () => {
    const { page } = settingsPage();
    assert.equal(page._closingUnappliedText({ received: '-25.00', paid: '0.00' }, '2026-06-30'), '');
    assert.equal(page._closingUnappliedText(null, '2026-06-30'), '');
});

test('a check that cannot be made does not hold up the save', async () => {
    const { page, seen } = settingsPage({ fails: true });
    assert.equal(await page._confirmClosingUnapplied({ closing_date: '2026-06-30' }), true);
    assert.deepEqual(seen.asked, []);
});
