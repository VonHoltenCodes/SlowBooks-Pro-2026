// Loading the real list helpers must also work in a non-interactive window.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../app/static/js/utils.js'), 'utf8');
const preview = vm.runInNewContext(source + '\nAttachmentPreview', {
    window: {}, document: { addEventListener() {} },
});

test('missing files stay plain text and unsupported files remain downloads', () => {
    const file = { id: 7, filename: 'Bill <1> & notes', mime_type: 'text/csv' };
    assert.equal(preview.link({ ...file, missing: true }), '<span>Bill &lt;1&gt; &amp; notes</span>');
    const download = preview.link(file);
    assert.match(download, /href="\/api\/attachments\/download\/7"/);
    assert.doesNotMatch(download, /data-preview-file/);
    assert.match(download, /Bill &lt;1&gt; &amp; notes/);
});

test('only a supported type paired with its own signature qualifies for preview', async () => {
    const samples = [
        ['image/jpeg', 'ffd8ffe0'],
        ['image/gif', '474946383761'], // GIF87a
        ['image/gif', '474946383961'], // GIF89a
        ['image/webp', '524946460000000057454250'], // RIFF .... WEBP
    ];
    for (const [type, hex] of samples) {
        const bytes = Buffer.from(hex, 'hex');
        assert.equal(await preview.matches(new Blob([bytes], { type })), true, type);
        assert.equal(await preview.matches(new Blob([bytes], { type: 'text/html' })), false);
        assert.equal(await preview.matches(new Blob([bytes.subarray(0, 2)], { type })), false);
    }
    assert.equal(await preview.matches(new Blob(['RIFF....WAVE'], { type: 'image/webp' })), false);
});
