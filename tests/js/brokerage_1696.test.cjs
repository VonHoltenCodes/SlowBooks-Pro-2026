// Brokerage (#1696): the pages' own logic: what each list and form shows,
// what a form sends, and the statement line by line. The server side is
// tests/test_brokerage_1696.py. Every name and figure is made up.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '../../app/static/js');
const read = f => fs.readFileSync(path.join(STATIC, f), 'utf8');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function load() {
    const ctx = {
        console, escapeHtml: esc,
        formatDate: d => String(d ?? ''),
        formatCurrency: n => `$${Number(n).toFixed(2)}`,
        todayISO: () => '2026-06-15',
        statusBadge: s => s,
        T: s => s,
        Terms: { text: s => s },
        hint: text => `<span class="hint">${text}</span>`,
        hintList: () => '',
        rowAction: (label, onclick, { attrs = '', off = '' } = {}) => `<button ${attrs} onclick="${onclick}"${off ? ` data-unavailable title="${esc(off)}"` : ''}>${label}</button>`,
        listViewHtml: o => `<table>${o.items.map(o.row).join('')}</table>`,
        document: { getElementById: () => null },
    };
    vm.createContext(ctx);
    vm.runInContext(`${read('brokerage.js')};this.P = BrokeragePage;`, ctx);
    return ctx.P;
}
const plain = x => JSON.parse(JSON.stringify(x));
const button = (html, label) => html.match(new RegExp(`<button[^>]*>${label}</button>`))[0];

const DEAL = {
    id: 4, job_id: 9, job_name: '1 <Test> Lane', property_address: '1 <Test> Lane', deal_type: 'sale', side: 'listing',
    side_words: 'Listing side', status: 'pending', status_words: 'Pending', customer_id: 3, customer_name: 'Sample Seller',
    price: 400000, gross_commission: 12000, agent_names: ['Avery Agent'], expected_closing_date: '2026-06-30', closed_date: null,
    can_delete: true, cannot_delete_reason: '', agents: [], referrals: [], bills: [], cannot_reopen_reason: '',
};
const STATEMENT = {
    date: '2026-06-30', posted: false, gross: '12000.00', gross_label: 'Commission, 3% of $400,000.00', referrals: [],
    agents: [{ name: 'Avery Agent', plan_name: 'Seventy', notes: ['One note'], lines: [
        { label: '70% of $12,000.00', amount: '8400.00', kind: 'line' },
        { label: 'Less Desk <fee>', amount: '-400.00', kind: 'line' },
        { label: 'Net to Avery Agent', amount: '8000.00', kind: 'total' },
    ] }],
    payables: [{ name: 'Avery Agent', label: 'Commission', amount: '8000.00', paid_at_closing: false }],
    company_lines: [{ label: "Company's split", amount: '3600.00', kind: 'line' }],
    company_share: '3600.00', to_brokerage: '12000.00', warnings: ['A later deal'],
};

test('a deal row escapes its address and grays a Delete it cannot do', () => {
    const P = load();
    assert.match(P.dealListHtml([]), /No deals yet/);
    const row = P.dealListHtml([DEAL]);
    assert.match(row, /1 &lt;Test&gt; Lane/);
    assert.doesNotMatch(row, /<Test>/);
    assert.match(row, /2026-06-30 \(expected\)/);
    assert.doesNotMatch(button(row, 'Delete'), /data-unavailable/);
    const closed = P.dealListHtml([{ ...DEAL, status: 'closed', closed_date: '2026-06-28', can_delete: false, cannot_delete_reason: 'It is in the books' }]);
    assert.match(button(closed, 'Delete'), /data-unavailable title="It is in the books"/);
    assert.match(closed, /<td>2026-06-28<\/td>/);
});

test('the statement shows every line, the warnings and who is paid', () => {
    const html = load().statementHtml(STATEMENT);
    for (const said of ['Nothing is posted yet', 'Commission, 3% of $400,000.00', '70% of $12,000.00', 'Less Desk &lt;fee&gt;',
        '$-400.00', 'Net to Avery Agent', 'One note', 'A later deal', "Company&#39;s split", 'A bill is made', 'The brokerage receives']) {
        assert.ok(html.includes(said), said);
    }
    assert.match(load().statementHtml({ ...STATEMENT, posted: true }), /This is what was posted/);
});

test('a deal offers what its state allows', () => {
    const P = load();
    const open = P.dealHtml(DEAL, { s: STATEMENT, why: '' });
    assert.doesNotMatch(button(open, 'Close Deal'), /data-unavailable/);
    assert.doesNotMatch(open, />Reopen</);
    const short = P.dealHtml(DEAL, { s: null, why: 'Put at least one agent on the deal.' });
    assert.match(button(short, 'Close Deal'), /title="Put at least one agent on the deal\."/);
    assert.doesNotMatch(short, />Save PDF</);
    const closed = P.dealHtml({ ...DEAL, status: 'closed', cannot_reopen_reason: 'Void the payment first' }, { s: { ...STATEMENT, posted: true }, why: '' });
    assert.match(button(closed, 'Reopen'), /title="Void the payment first"/);
    assert.doesNotMatch(closed, />Close Deal</);
    const fell = P.dealHtml({ ...DEAL, status: 'fell_through' }, { s: null, why: '' });
    assert.match(fell, /nothing was posted/);
    assert.match(fell, />Back to Pending</);
});

test('a closed deal\'s form sends only what changes no figure', () => {
    const P = load();
    const form = P.closedFormHtml({ ...DEAL, status: 'closed' });
    assert.doesNotMatch(form, /name="price"|name="property_address"|data-field=/);
    const sent = P.closedPayload({ lead_source: ' Sign ', notes: '', closing_company: 'Test Title Co', price: '1' });
    assert.deepEqual(plain(sent), { lead_source: 'Sign', office: null, notes: null, closing_company: 'Test Title Co', closing_company_address: null, closing_file_number: null });
});

test('a deal is sent as the server takes it: figures as typed, blanks as none', () => {
    const P = load();
    const sent = plain(P.dealPayload(
        { customer_id: '3', property_address: '1 Test Lane', deal_type: 'sale', side: 'both', price: '400000', commission_percent: '2.75', commission_amount: '', property_state: 'OH' },
        [{ agent_id: '5', share_percent: '60', plan_id: '', paid_at_closing: true, charges_limit: '0' }],
        [{ vendor_id: '8', percent: '', amount: '2000', paid_at_closing: false }],
    ));
    assert.equal(sent.customer_id, 3);
    assert.equal(sent.commission_percent, '2.75');
    assert.equal(sent.commission_amount, null);
    assert.equal(sent.expected_closing_date, null);
    // 0 toward charges is a choice, not a blank
    assert.deepEqual(sent.agents, [{ agent_id: 5, share_percent: '60', plan_id: null, paid_at_closing: true, charges_limit: '0' }]);
    assert.deepEqual(sent.referrals, [{ vendor_id: 8, percent: null, amount: '2000', paid_at_closing: false }]);
});

test('an agent is a vendor chosen or a new name, and is made inactive only once saved', () => {
    const P = load();
    const v = { license_number: '', plan_id: '2', plan_year_month: '4', plan_year_day: '1', team_id: '', leads_team: false };
    const made = plain(P.agentPayload({ ...v, vendor_id: '', name: 'Avery Agent' }, null));
    assert.equal(made.name, 'Avery Agent');
    assert.ok(!('vendor_id' in made) && !('is_active' in made));
    assert.deepEqual([made.plan_id, made.plan_year_month, made.team_id, made.opening_commission], [2, 4, null, '0']);
    const chosen = plain(P.agentPayload({ ...v, vendor_id: '6', name: '' }, null));
    assert.equal(chosen.vendor_id, 6);
    assert.ok(!('name' in chosen));
    const saved = plain(P.agentPayload({ ...v, is_active: false }, 5));
    assert.equal(saved.is_active, false);
    assert.ok(!('name' in saved) && !('vendor_id' in saved));
});

test('a plan sends its tiers and fees whole, and reads in words', () => {
    const P = load();
    const sent = plain(P.planPayload(
        { name: 'Tiered', agent_percent: '70', tier_method: 'next_deal', cap_amount: '', referral_timing: 'before_split' },
        [{ threshold: '50000', tier_percent: '80' }],
        [{ fee_name: 'Franchise fee', kind: 'franchise', timing: 'before_split', percent: '6', percent_of: 'commission', amount: '', payee_vendor_id: '8' }], null));
    assert.equal(sent.cap_amount, null);
    assert.deepEqual(sent.tiers, [{ threshold: '50000', agent_percent: '80' }]);
    assert.equal(sent.fees[0].name, 'Franchise fee');
    assert.equal(sent.fees[0].payee_vendor_id, 8);
    assert.equal(sent.fees[0].amount, null);
    assert.equal(P.tierWords({ threshold: 50000, agent_percent: 80 }), '80% from $50000.00');
    assert.equal(P.feeWords({ name: 'File fee', percent: null, amount: 250 }), 'File fee, $250.00');
    assert.equal(P.feeWords({ name: 'Franchise fee', percent: 2.75, amount: null }), 'Franchise fee, 2.75%');
});

test('a charge already taken or billed says what to undo first', () => {
    const P = load();
    const charge = { id: 1, date: '2026-01-05', description: 'Desk fee', amount: 100, taken: 0, taken_on: [], billed: 0, invoice_id: null, owed: 100 };
    const agent = { id: 5, owed: 100, customer_id: null, charges: [
        charge,
        { ...charge, id: 2, taken: 100, owed: 0, taken_on: [{ deal_id: 4, property_address: '1 Test Lane', amount: 100 }] },
        { ...charge, id: 3, billed: 100, owed: 0, invoice_id: 7, invoice_number: 'INV-7' },
    ] };
    const html = P.chargesHtml(agent);
    assert.equal((html.match(/Taken out of a commission: reopen that deal first/g) || []).length, 2);
    assert.equal((html.match(/Billed already: void its invoice first/g) || []).length, 2);
    assert.match(html, /data-charge="1"[^>]*style="width:auto;" >/);
    assert.match(html, /data-charge="2"[^>]*disabled>/);
    assert.match(button(html, 'Bill Ticked Charges'), /data-unavailable/);
    assert.doesNotMatch(button(P.chargesHtml({ ...agent, customer_id: 3 }), 'Bill Ticked Charges'), /data-unavailable/);
    assert.match(P.chargesHtml({ ...agent, charges: [] }), /owes nothing/);
});
