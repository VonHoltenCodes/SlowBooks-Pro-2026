// #1830: sales tax has a page of its own. What is owed, the payments made
// (what was sent and any collection allowance kept apart), Pay Sales Tax and
// the Sales Tax report. Drives the real page in tax.js over the real list
// code in utils.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const JS = path.join(__dirname, '../../app/static/js');
const UTILS = fs.readFileSync(path.join(JS, 'utils.js'), 'utf8');
const LIST = UTILS.slice(UTILS.indexOf('const _listSortState = {};'), UTILS.indexOf('function filterRows('));
const TAX = fs.readFileSync(path.join(JS, 'tax.js'), 'utf8');
const PAGE = TAX.slice(TAX.indexOf('const SalesTaxPage = {'), TAX.indexOf('/**\n * Tax Lines (#1574)'));

function page({ owed, entries }) {
    const asked = [];
    const ctx = {
        console,
        window: {},
        setTimeout: () => 0,
        document: { getElementById: () => null, activeElement: null, querySelector: () => null },
        App: { _navSeq: 1 },
        Store: { get: (k, d) => d, set: () => {} },
        escapeHtml: (s) => String(s),
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        formatDate: (d) => d,
        statusBadge: (s) => `<span class="badge">${s}</span>`,
        API: {
            get: async (url) => {
                asked.push(url);
                if (url.startsWith('/reports/balance-sheet')) {
                    return { liabilities: owed == null ? [] : [{ account_number: '2200', amount: owed }] };
                }
                return { entries };
            },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(LIST + '\n' + PAGE + '\nthis.SalesTaxPage = SalesTaxPage;', ctx);
    return { ctx, asked };
}

const PAYMENT = {
    id: 7, date: '2026-07-20', reference: '1050', voided: false,
    lines: [
        { account_name: 'Sales Tax Payable', debit: 1000, credit: 0 },
        { account_name: 'Checking', debit: 0, credit: 980 },
        { account_name: 'Other Income', debit: 0, credit: 20 },
    ],
};

test('the page shows what is owed, how to pay, and the report', async () => {
    const { ctx, asked } = page({ owed: 412.5, entries: [PAYMENT] });
    const html = await ctx.SalesTaxPage.render();
    assert.match(html, /<h2>Sales Tax<\/h2>/);
    assert.match(html, /Sales Tax Payable:<\/strong> \$412\.50 owed/);
    assert.match(html, /onclick="TaxPage\.showPaySalesTax\(\)">Pay Sales Tax<\/button>/);
    assert.match(html, /href="#\/reports\/sales-tax">Sales Tax Report<\/a>/);
    // every payment ever made, not this fiscal year's alone
    assert.ok(asked.some(u => u.startsWith('/journal?source_type=sales_tax_payment&start_date=1900-01-01')));
});

test('a payment row tells what was sent from the allowance kept', async () => {
    const { ctx } = page({ owed: 0, entries: [PAYMENT] });
    const html = await ctx.SalesTaxPage.render();
    assert.match(html, /<td>1050<\/td>\s*<td>Checking<\/td>\s*<td class="amount">\$980\.00<\/td>\s*<td class="amount">\$20\.00<\/td>/);
    assert.match(html, /href="#\/journal\/7">View Entry<\/a>/);
});

test('a payment with no allowance leaves that cell empty; a voided one says so', async () => {
    const plain = { ...PAYMENT, id: 8, voided: true, lines: PAYMENT.lines.slice(0, 2) };
    const { ctx } = page({ owed: 0, entries: [plain] });
    const html = await ctx.SalesTaxPage.render();
    assert.match(html, /<td class="amount">\$980\.00<\/td>\s*<td class="amount"><\/td>/);
    assert.match(html, /<span class="badge">void<\/span>/);
});

test('no payments yet, and tax paid ahead', async () => {
    const { ctx } = page({ owed: -25, entries: [] });
    const html = await ctx.SalesTaxPage.render();
    assert.match(html, /No sales tax payments recorded yet\./);
    assert.match(html, /\$25\.00 paid ahead/);
});
