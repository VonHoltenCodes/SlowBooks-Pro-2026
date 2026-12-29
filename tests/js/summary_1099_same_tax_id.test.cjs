// Vendor records with one tax ID are counted together toward the 1099
// threshold; the 1099 Summary says which under its table, and then its TOTAL
// row names no single figure, as neither record is above it alone.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

async function page(items, above, counted) {
    const content = { innerHTML: '', getAttribute: () => null };
    const context = {
        console, JSON, URLSearchParams, Date,
        window: {},
        $: (sel) => (sel === '#report-1099-year' ? { value: '2026' } : content),
        document: { querySelector: () => null, querySelectorAll: () => [] },
        escapeHtml: (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;'),
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        API: {
            get: async () => ({
                items, total: 5000, vendors_above_threshold: above, vendors_missing_w9: 0, threshold: 2000, ...counted,
            }),
        },
    };
    vm.createContext(context);
    const src = fs.readFileSync(path.join(__dirname, '../../app/static/js/reports.js'), 'utf8');
    vm.runInContext(src + '\nthis.ReportsPage = ReportsPage;', context);
    const R = context.ReportsPage;
    R.setAddress = () => {};
    R._refocusRow = () => false;
    R._spotlight = () => {};
    await R.load1099();
    return content.innerHTML;
}

const row = (id, name, paid) => ({ vendor_id: id, vendor_name: name, vendor_1099_type: 'NEC', total_paid: paid, above_threshold: true, w9_on_file: true });
const items = [row(1, 'Heron Signs', 1200), row(2, 'Heron Paint', 1100)];

test('the sentence is under the table, escaped', async () => {
    const html = await page(items, 2, { counted_together: ['Heron <Paint> and Heron Signs have the same tax ID.'] });
    assert.ok(html.indexOf('Heron &lt;Paint> and Heron Signs have') > html.indexOf('</table>'), html);
    assert.match(html, /<td>2 vendor\(s\) to report<\/td>/);
});

test('with none counted together the page is as it was', async () => {
    const html = await page(items, 2, {});
    assert.match(html, /<td>2 vendor\(s\) above \$2000<\/td>/);
    assert.doesNotMatch(html, /same tax ID|undefined/);
});
