// The 1099 Summary's TOTAL row (#1833). With no 1099-MISC vendor listed the
// count is of vendors over the one 1099-NEC threshold, and says so. Each
// 1099-MISC box has a threshold of its own, so with one listed the row says
// how many there are to report and names no figure.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

async function totalRow(items, above) {
    const content = { innerHTML: '', getAttribute: () => null };
    const context = {
        console, JSON, URLSearchParams, Date,
        window: {},
        $: (sel) => (sel === '#report-1099-year' ? { value: '2026' } : content),
        document: { querySelector: () => null, querySelectorAll: () => [] },
        escapeHtml: (s) => String(s ?? ''),
        formatCurrency: (n) => `$${Number(n).toFixed(2)}`,
        T: (s) => s,
        Terms: { text: (s) => s, isNonprofit: () => false, isConstruction: () => false },
        API: {
            get: async () => ({
                items, total: 5000, vendors_above_threshold: above, vendors_missing_w9: 0, threshold: 2000,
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
    const row = /<tr[^>]*>\s*<td colspan="3">TOTAL<\/td>[\s\S]*?<\/tr>/.exec(content.innerHTML);
    assert.ok(row, content.innerHTML);
    return row[0];
}

const nec = { vendor_id: 1, vendor_name: 'Sample Installs', vendor_1099_type: 'NEC', total_paid: 3000, above_threshold: true, w9_on_file: true };
const misc = { vendor_id: 2, vendor_name: 'Sample Royalties', vendor_1099_type: 'MISC', vendor_1099_misc_box: '2', vendor_1099_misc_box_title: 'Royalties', total_paid: 25, above_threshold: true, w9_on_file: true };

test('with no 1099-MISC vendor the row names the threshold', async () => {
    assert.match(await totalRow([nec], 1), /<td>1 vendor\(s\) above \$2000<\/td>/);
});

test('with a 1099-MISC vendor the row says how many to report', async () => {
    const row = await totalRow([nec, misc], 2);
    assert.match(row, /<td>2 vendor\(s\) to report<\/td>/);
    assert.doesNotMatch(row, /above/);
});
