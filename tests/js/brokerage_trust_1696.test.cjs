// Brokerage (#1696), stage 2: earnest money on a deal's page, the Trust
// Accounts page, and the Brokerage reports in the Report Center. The server
// side is tests/test_brokerage_trust_1696.py and
// tests/test_brokerage_reports_1696.py. Every name and figure is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(STATIC, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load(kind = 'real_estate', admin = true) {
    const said = [];
    const got = [];
    const ctx = {
        console, JSON, URLSearchParams, escapeHtml: esc, said, got,
        formatDate: d => String(d ?? ''),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-06-15',
        statusBadge: s => s,
        toast: m => said.push(m),
        T: s => s,
        customerLabel: c => c.name,
        Terms: { text: s => s, isNonprofit: () => kind === 'nonprofit', isConstruction: () => kind === 'construction', isRealEstate: () => kind === 'real_estate' },
        App: { isAdmin: () => admin },
        API: { get: async url => { got.push(url); return []; } },
        hint: text => `<span class="hint">${text}</span>`,
        hintList: () => '',
        rowAction: (label, onclick, { attrs = '', off = '' } = {}) => `<button ${attrs} onclick="${onclick}"${off ? ` data-unavailable title="${esc(off)}"` : ''}>${label}</button>`,
        listViewHtml: o => `<table>${o.items.map(o.row).join('')}</table>`,
        document: { getElementById: () => null, querySelector: () => null },
        window: {},
    };
    vm.createContext(ctx);
    vm.runInContext(`${read('brokerage.js')}\n${read('reports.js')}\nthis.P = BrokeragePage; this.R = ReportsPage;`, ctx);
    return ctx;
}
const plain = x => JSON.parse(JSON.stringify(x));
const button = (html, label) => html.match(new RegExp(`<button[^>]*>${label}</button>`))[0];

const entry = (id, kind, amount, running, more = {}) => ({
    id, kind, amount, running, date: '2026-05-01', party: 'Blair <Buyer>', reference: '1001', voided: false,
    transaction_id: 70 + id, kind_words: kind === 'receipt' ? 'Received' : 'Returned to the buyer', cannot_void_reason: '', ...more,
});
const TRUST = {
    has_account: true, balance: 3000, commission_due: 0,
    ledgers: [{ account_id: 11, account_name: 'Trust <Checking>', balance: 3000, entries: [
        entry(1, 'receipt', 5000, 5000, { cannot_void_reason: 'Void the payment first' }), entry(2, 'refund', 2000, 3000),
        entry(3, 'refund', 500, 3000, { voided: true }),
    ] }],
};
const DEAL = { id: 4, status: 'pending', deal_type: 'sale', closing_company: 'Test Title Co', property_address: '1 Test Lane', trust: TRUST, earnest_held: [] };

test('a deal shows its trust ledger, and grays what its state refuses', () => {
    const { P } = load();
    const html = P.earnestHtml(DEAL);
    assert.match(html, /Trust &lt;Checking&gt;/);
    assert.match(html, /Blair &lt;Buyer&gt;/);
    assert.doesNotMatch(html, /<Buyer>|<Checking>/);
    // only money taken in has a receipt to print
    assert.equal(html.match(/>Print Receipt</g).length, 1);
    const voids = html.match(/<button[^>]*>Void<\/button>/g);
    assert.match(voids[0], /title="Void the payment first"/);
    assert.doesNotMatch(voids[1], /data-unavailable/);
    assert.match(voids[2], /title="Already void"/);
    // a voided entry is on the ledger and in neither column
    assert.match(html, /<span class="badge badge-void">void<\/span> \$500\.00/);
    assert.doesNotMatch(button(html, 'Pay Out'), /data-unavailable/);
    assert.doesNotMatch(html, />Move Commission</);
    assert.match(html, /#\/reports\/brokerage-trust-ledger\?deal_id=4/);
    const empty = P.earnestHtml({ ...DEAL, trust: { ...TRUST, balance: 0, ledgers: [] } });
    assert.match(button(empty, 'Pay Out'), /title="This deal has no money in trust"/);
    assert.doesNotMatch(button(empty, 'Receive Money'), /data-unavailable/);
    assert.match(P.earnestHtml({ ...DEAL, trust: { has_account: false, balance: 0, commission_due: 0, ledgers: [] } }), /href="#\/brokerage\/trust"/);
});

test('money left in trust after the deal is over is said', () => {
    const { P } = load();
    assert.match(P.earnestHtml({ ...DEAL, status: 'closed' }), /\$3000\.00 is still held in trust for this deal, which has closed/);
    assert.match(P.earnestHtml({ ...DEAL, status: 'fell_through' }), /which fell through/);
    const due = P.earnestHtml({ ...DEAL, status: 'closed', trust: { ...TRUST, commission_due: 1000 } });
    assert.match(due, /\$1000\.00 of your commission on this deal is still in trust/);
    assert.match(due, />Move Commission</);
    assert.doesNotMatch(due, /which has closed/);
});

test('money someone else holds is a record with its release', () => {
    const { P } = load();
    const held = [{ id: 7, holder_kind: 'attorney', holder_name: 'Test <Attorney>', amount: 900, delivered_date: null, released_date: null },
        { id: 8, holder_kind: 'title_company', holder_name: 'Test Title Co', amount: 100, delivered_date: '2026-05-02', released_date: '2026-06-01', release_reason: 'fell_through', released_to: 'Blair Buyer' }];
    const html = P.earnestHtml({ ...DEAL, earnest_held: held });
    assert.match(html, /Test &lt;Attorney&gt;<\/td><td>Attorney/);
    assert.match(html, /not yet<\/td>\s*<td>still held/);
    assert.match(html, /2026-06-01, The deal fell through, to Blair Buyer/);
    assert.deepEqual(plain(P.heldPayload({ holder_kind: 'attorney', holder_name: 'A', amount: '900', delivered_date: '', released_date: '', release_reason: '', released_to: ' ', notes: '' })),
        { holder_kind: 'attorney', holder_name: 'A', amount: '900', delivered_date: null, released_date: null, release_reason: null, released_to: null, notes: null });
});

test('each trust form asks for what that movement needs', () => {
    const { P } = load();
    const one = [{ id: 11, name: 'Trust Checking' }];
    const receipt = P.trustFormHtml(DEAL, 'receipt', one, []);
    assert.match(receipt, /Received from \*/);
    assert.doesNotMatch(receipt, /name="kind"|name="to_account_id"|Select\.\.\./);
    const pay = P.trustFormHtml(DEAL, 'closing', one, []);
    assert.match(pay, /name="party"[^>]*value="Test Title Co"/);
    for (const words of ['The closing company', 'Back to the buyer', 'The seller, on a default', 'Someone else']) assert.ok(pay.includes(words), words);
    assert.match(P.trustFormHtml({ ...DEAL, deal_type: 'lease' }, 'closing', one, []), /Back to the tenant/);
    // no more than the ledger has, whatever is due
    const move = P.trustFormHtml({ ...DEAL, trust: { ...TRUST, commission_due: 8000 } }, 'commission', one, [{ id: 1, name: 'Checking' }, { id: 2, name: 'Savings' }]);
    assert.match(move, /name="amount"[^>]*value="3000\.00"/);
    assert.match(move, /name="to_account_id"/);
    assert.doesNotMatch(move, /name="party"/);
    const v = { account_id: '11', date: '2026-06-01', amount: '5', reference: '', memo: '', party: 'B', kind: 'refund', to_account_id: '1' };
    assert.deepEqual(plain(P.trustPayload(v, 'closing')), { kind: 'refund', account_id: 11, date: '2026-06-01', amount: '5', reference: null, memo: null, party: 'B' });
    assert.deepEqual(plain(P.trustPayload({ ...v, kind: undefined }, 'commission')), { kind: 'commission', account_id: 11, date: '2026-06-01', amount: '5', reference: null, memo: null, to_account_id: 1 });
});

test('a trust account in use stays one', () => {
    const { P } = load();
    const row = { id: 2, account_id: 11, name: 'Trust <Checking>', is_active: true, book_balance: 3000, held: 3000, deal_count: 1, can_unmark: false, cannot_unmark_reason: 'A deal has used it' };
    const html = P.trustHtml([row], [{ id: 5, name: 'Savings' }]);
    assert.match(button(html, 'Unmark'), /title="A deal has used it"/);
    assert.match(html, /Trust &lt;Checking&gt;/);
    assert.match(html, /<option value="5" >Savings/);
    assert.match(P.trustHtml([], []), /No trust accounts/);
});

test('the statement says what comes out of trust only when some does', () => {
    const { P } = load();
    const s = { date: '2026-06-30', posted: false, gross: '100', gross_label: 'Commission', referrals: [], agents: [], company_lines: [], company_share: '100', warnings: [],
        payables: [{ name: 'A', label: 'Commission', amount: '10', paid_at_closing: false }], to_brokerage: '100', from_trust: '60.00', from_closing: '40.00' };
    assert.match(P.statementHtml(s), /Out of the earnest money you hold in trust<\/td><td class="amount">\$60\.00/);
    assert.doesNotMatch(P.statementHtml({ ...s, from_trust: '0.00' }), /in trust/);
});

test('the Brokerage reports are an administrator\'s, in a real estate company', async () => {
    const mine = c => c.R._cards().filter(x => x.view.startsWith('brokerage-'));
    for (const kind of ['business', 'nonprofit', 'construction']) assert.equal(mine(load(kind)).length, 0, kind);
    assert.equal(mine(load('real_estate', false)).length, 0);
    const c = load();
    assert.equal(mine(c).length, 9);
    assert.ok(mine(c).every(x => x.section === 'brokerage' && c.R._view(x.view).realEstate));
    const biz = load('business');
    biz.R._addressReportCenter = () => {};
    await biz.R.openView('brokerage-agents', {});
    assert.match(biz.said[0], /for real estate companies/);
    assert.equal(biz.got.length, 0);
});

test('a report is drawn from the columns the server names', () => {
    const { R } = load();
    const cols = [{ key: 'date', label: 'Date', kind: 'date' }, { key: 'property', label: 'Property', kind: 'text' }, { key: 'sides', label: 'Sides', kind: 'num' }, { key: 'amount', label: 'Amount', kind: 'money' }];
    const s = { title: 'Deals <1>', columns: cols, empty: 'None.', total: { date: 'Total', amount: 5 },
        rows: [{ date: '2026-06-01', property: '1 <Way>', sides: 1.5, amount: 5, link: '/#/brokerage/deals/4' }, { date: null, property: 'x', sides: null, amount: null, style: 'subtotal' }] };
    const data = { title: 'A Report', period: 'June', notes: ['A <note>'], sections: [s] };
    const html = R._brokerageHtml('brokerage-agents', data, 'a=1');
    assert.match(html, /<a href="#\/brokerage\/deals\/4">1 &lt;Way&gt;<\/a>/);
    assert.match(html, /<td class="amount">1\.5<\/td><td class="amount">\$5\.00<\/td>/);
    assert.match(html, /<td class="amount"><\/td><td class="amount"><\/td>/);
    assert.match(html, /<td>Total<\/td>/);
    assert.match(html, /A &lt;note&gt;/);
    assert.match(html, /\/api\/reports\/brokerage-agents\/print\?a=1/);
    assert.doesNotMatch(html, /<h3/);
    assert.match(R._brokerageHtml('x', { ...data, sections: [s, { ...s, rows: [] }] }, ''), /<h3[^>]*>Deals &lt;1&gt;<\/h3>[\s\S]*None\./);
});
