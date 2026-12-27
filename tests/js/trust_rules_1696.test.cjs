// Brokerage (#1696), stage 3: a state's trust account rule on a deal's page,
// on the Trust Accounts page and on one account's own page, and the
// brokerage's own money. The server side is tests/test_trust_rules_1696.py.
// Every name and figure is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(STATIC, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load(answers = {}) {
    const sent = [];
    const ctx = {
        console, JSON, URLSearchParams, Date, escapeHtml: esc, sent,
        formatDate: d => String(d ?? ''),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-06-15',
        toast: () => {}, closeModal: () => {}, confirm: () => true, T: s => s,
        App: { isAdmin: () => true, navigate: () => {} },
        API: {
            get: async url => { sent.push(['get', url]); return answers[url] || []; },
            put: async (url, body) => { sent.push(['put', url, body]); return {}; },
        },
        Terms: { text: s => s, isNonprofit: () => false, isConstruction: () => false, isRealEstate: () => true },
        hint: text => `<span class="hint">${text}</span>`, hintList: () => '',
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

const RULE = 'Illinois, 68 Ill. Adm. Code 1450.750, as amended effective July 7, 2025';
const item = (kind, text = 'Do <this>', due = null) => ({ kind, text, cite: '1450.750(d)(1)', due });
const entry = (more = {}) => ({
    id: 1, kind: 'receipt', amount: 5000, running: 5000, date: '2026-05-01', party: 'Blair Buyer', reference: '', voided: false,
    transaction_id: 71, kind_words: 'Received', cannot_void_reason: '', ...more,
});
const deal = (state, more = {}) => ({
    id: 4, status: 'pending', deal_type: 'sale', closing_company: '', property_address: '1 Test Lane', earnest_held: [],
    trust: { has_account: true, balance: 5000, commission_due: 0, ledgers: [{ account_id: 11, account_name: 'Trust', balance: 5000, entries: [entry()] }], state },
    ...more,
});
const ON = { rule: RULE, items: [item('late'), item('past')], pay_notes: ['The money is in <dispute>.'] };
const OFF = { rule: null, items: [], pay_notes: [] };

test('a deal shows what its state\'s rule asks, with the subsection', () => {
    const { P } = load();
    const html = P.earnestHtml(deal(ON));
    assert.match(html, /badge-void">Late<\/span> Do &lt;this&gt; <span[^>]*>1450\.750\(d\)\(1\)/);
    assert.ok(html.includes(RULE));
    assert.match(html, />Escrow Record</);
    assert.match(html, />Deposit Details</);
    // a state that is not here: the deal as it was
    const plainDeal = P.earnestHtml(deal(OFF));
    assert.doesNotMatch(plainDeal, /Escrow Record|Deposit Details|Illinois|1450/);
    // the rule's own words stand in for the plain reminder, once something is open
    assert.doesNotMatch(P.earnestHtml(deal(ON, { status: 'fell_through' })), /is still held in trust for this deal/);
    assert.match(P.earnestHtml(deal(OFF, { status: 'fell_through' })), /is still held in trust for this deal/);
});

test('Pay Out says what the rule says first, and Receive Money asks for more', () => {
    const { P } = load();
    const one = [{ id: 11, name: 'Trust' }];
    assert.match(P.trustFormHtml(deal(ON), 'closing', one, []), /role="note"[^>]*>The money is in &lt;dispute&gt;\./);
    assert.doesNotMatch(P.trustFormHtml(deal(ON), 'receipt', one, []), /dispute/);
    assert.match(P.trustFormHtml(deal(ON), 'receipt', one, []), /name="deposited_date"/);
    assert.doesNotMatch(P.trustFormHtml(deal(OFF), 'receipt', one, []), /name="deposited_date"|name="paid_by"/);
    const v = { account_id: '11', date: '2026-05-01', amount: '5', reference: '', memo: '', party: 'B' };
    assert.equal('paid_by' in P.trustPayload(v, 'receipt'), false);
    const more = plain(P.trustPayload({ ...v, paid_by: 'cash', on_behalf_of: ' ', deposited_date: '2026-05-04', deposit_clock: '', receipt_given_date: '' }, 'receipt'));
    assert.deepEqual([more.party, more.paid_by, more.on_behalf_of, more.deposited_date, more.deposit_clock], ['B', 'cash', null, '2026-05-04', null]);
});

test('the escrow record speaks of a sale or a lease', () => {
    const { P } = load();
    const sale = P.escrowFormHtml(deal(ON, { seller_names: 'Sam <Seller>', direction_kind: 'written' }));
    assert.match(sale, />Seller</);
    assert.match(sale, /value="Sam &lt;Seller&gt;"/);
    assert.match(sale, /value="written" selected/);
    assert.match(P.escrowFormHtml(deal(ON, { deal_type: 'lease' })), />Landlord<[\s\S]*>Tenant<[\s\S]*Lease agreed to/);
});

const RULES = {
    state: 'IL', chosen: null, states: [{ code: 'IL', name: 'Illinois', has_rule: true }, { code: 'OH', name: 'Ohio', has_rule: false }],
    closed_days: ['2026-05-05'], rule: RULE, sentence: 'The sponsoring broker remains responsible.',
    records: [{ key: 'journal', title: 'Escrow Journal', cite: '1450.750(i)(1)', takes: ['account', 'period'] },
        { key: 'log', title: 'Master Escrow Account Log', cite: '1450.750(i)(5)', takes: ['numbers'] }],
    checklist: [{ text: 'A backup', cite: '1450.755(b)' }],
    open: [{ ...item('due', 'Deposit it', '2026-05-04'), what: '1 <Test> Lane', link: '#/brokerage/deals/4' }],
};
const NONE = { ...RULES, state: 'OH', rule: null, sentence: 'Ohio\'s are not added yet.', records: [], checklist: [], open: [], closed_days: [] };

test('the Trust Accounts page shows the rule, or that the state is not here', () => {
    const { P } = load();
    const html = P.trustHtml([], [], RULES);
    assert.ok(html.includes(RULE) && html.includes('The sponsoring broker remains responsible.'));
    assert.match(html, /own state \(Illinois\)/);
    assert.match(html, /href="#\/brokerage\/deals\/4">1 &lt;Test&gt; Lane/);
    assert.match(html, /href="#\/reports\/brokerage-state-record\?record=journal">Escrow Journal/);
    assert.match(html, /A backup <span[^>]*>1450\.755\(b\)/);
    const none = P.trustHtml([], [], NONE);
    assert.match(none, /Ohio&#39;s are not added yet\./);
    assert.doesNotMatch(none, /Still to do|Records to print|What to keep yourself|1450/);
});

test('a closed day is added to the ones there, and a state keeps them', async () => {
    const { P, sent } = load();
    P._rules = RULES;
    await P.closedDay('2026-05-06', true);
    await P.closedDay('2026-05-05', false);
    await P.saveRules({ state: 'OH' });
    assert.deepEqual(plain(sent.map(s => s[2])), [
        { state: null, closed_days: ['2026-05-05', '2026-05-06'] },
        { state: null, closed_days: [] },
        { state: 'OH', closed_days: ['2026-05-05'] },
    ]);
});

const ACCOUNT = {
    id: 2, account_id: 11, name: 'Trust <Checking>', book_balance: 5085, held: 5000, own_funds: 85, bank_name: 'Test Bank', bank_address: null,
    account_number_last_four: '4321', own_minimum: 100, own_minimum_proof: null, deal_id: null, deal_address: null, own_warning: '', own_note: 'Only enough.',
    own_entries: [{ id: 1, kind: 'in', date: '2026-05-01', amount: 100, running: 100, voided: false, transaction_id: 5, kind_words: 'Put in by the brokerage', other_account_name: 'Checking', reference: null, memo: null, cannot_void_reason: 'Used' }],
    rule: RULE, items: [item('todo')],
    months: [{ month: '2026-05-31', activity: true, statement_id: 3, statement_date: '2026-05-31', received_date: '2026-06-03', due: '2026-06-13', reconciled_date: '2026-06-10', entered_reconciled_date: null, keep_until: '2031-05-31' },
        { month: '2026-06-30', activity: false, statement_id: null, statement_date: null, received_date: null, due: null, reconciled_date: null, keep_until: '2031-06-30' }],
};

test('one trust account: its own funds, its months, and only four digits', () => {
    const { P } = load();
    const html = P.trustAccountHtml(ACCOUNT);
    assert.match(html, /Trust &lt;Checking&gt;/);
    assert.match(html, /ends in 4321/);
    assert.match(html, /title="Used"/);
    assert.match(html, /May 2026<\/td><td>2026-05-31<\/td><td>2026-06-03<\/td>\s*<td>2026-06-13/);
    assert.match(html, /June 2026 \(no activity\)[\s\S]*Not required/);
    assert.match(html, /No dates entered/);
    const other = P.trustAccountHtml({ ...ACCOUNT, rule: null, items: [], months: [], own_note: '', own_funds: 0 });
    assert.doesNotMatch(other, /Monthly Statements|1450|Illinois/);
    assert.match(other, /title="The brokerage has no money of its own here"[^>]*>Take Money Out/);
});

test('its forms: a blank account number keeps the one saved', () => {
    const { P } = load();
    const form = P.trustDetailsHtml(ACCOUNT, [{ id: 4, name: '1 Test Lane' }]);
    assert.match(form, /placeholder="Ends in 4321; leave blank to keep it"/);
    const v = { bank_name: 'Test Bank', bank_address: '', own_minimum: '100', own_minimum_proof: '', deal_id: '4', account_number: ' ' };
    assert.deepEqual(plain(P.trustDetailsPayload(v)), { bank_name: 'Test Bank', bank_address: null, own_minimum: '100', own_minimum_proof: null, deal_id: 4 });
    assert.equal(P.trustDetailsPayload({ ...v, account_number: '12' }).account_number, '12');
    // a state with no rule here is not asked for the minimum, and saving clears none
    assert.doesNotMatch(P.trustDetailsHtml({ ...ACCOUNT, rule: null }, []), /own_minimum/);
    assert.equal('own_minimum' in P.trustDetailsPayload({ bank_name: 'B', deal_id: '' }), false);
    assert.match(P.ownFormHtml(ACCOUNT, 'fee', []), /Expense account \*/);
    assert.match(P.ownFormHtml(ACCOUNT, 'in', []), /Only enough\./);
    // a month's own date is offered; the one from Banking is not typed for it
    assert.match(P.statementFormHtml(ACCOUNT, ACCOUNT.months[0]), /name="statement_date"[^>]*value="2026-05-31" readonly[\s\S]*name="reconciled_date" type="date" value=""/);
});

test('the records view asks for what each record takes', async () => {
    const data = { title: 'X', period: 'P', notes: [], sections: [
        { group: 'Sales', title: 'A', notes: ['Seller: S.'], columns: [{ key: 'a', label: 'A', kind: 'text' }], rows: [], total: null, empty: 'None' },
        { group: 'Sales', title: 'B', columns: [{ key: 'a', label: 'A', kind: 'text' }], rows: [], total: null, empty: 'None' }] };
    const asked = [];
    const run = async (rules, prefill) => {
        const c = load({ '/brokerage/trust-rules': rules, '/brokerage/trust-accounts': [{ account_id: 11, name: 'Trust' }] });
        const get = c.API.get;
        c.API.get = async url => { if (url.startsWith('/reports')) { asked.push(url); return data; } return get(url); };
        let html;
        c.R.defaultPeriod = () => 'this_month';
        c.R._exportButtons = (name, qs) => `[${qs}]`;
        c.R.openPeriodModal = async (t, p, draw, l, a, o) => { html = await draw(p, { start: '2026-05-01', end: '2026-05-31' }, o.params); };
        await c.R.brokerageStateRecord(prefill);
        return html;
    };
    const html = await run(RULES, { record: 'journal' });
    assert.equal(html.match(/>Sales</g).length, 1);
    assert.match(html, /Seller: S\./);
    const log = await run(RULES, { record: 'log', full_numbers: 'true' });
    assert.match(log, /Print whole account numbers/);
    assert.deepEqual(asked, ['/reports/brokerage-state-record?record=journal&account_id=11&start_date=2026-05-01&end_date=2026-05-31',
        '/reports/brokerage-state-record?record=log&full_numbers=true']);
    assert.match(await run(NONE), /Ohio&#39;s are not added yet\./);
});
