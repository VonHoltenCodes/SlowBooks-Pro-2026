// The invoice email preview shows someone's saved template. It is drawn in a
// sandboxed frame (nothing in it runs, nothing in it reaches the app), as the
// template preview in Settings is, and is never written into the page itself.
// Drives the real InvoicesPage.refreshEmailPreview() and showEmailPreview().
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

function el(tag) {
    const node = {
        tagName: tag, children: [], attrs: {}, style: {}, title: '', srcdoc: undefined,
        _text: null, _html: null,
        setAttribute(k, v) { this.attrs[k] = v; },
        appendChild(c) { this.children.push(c); },
        querySelector(sel) { return this.children.find((c) => c.tagName === sel) || null; },
    };
    Object.defineProperty(node, 'textContent', {
        get() { return this._text; },
        set(v) { this._text = v; if (v === '') this.children = []; },
    });
    Object.defineProperty(node, 'innerHTML', {
        get() { return this._html; },
        set(v) { this._html = v; },
    });
    return node;
}

const read = (name) => fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'static', 'js', name), 'utf8');

// the one helper both previews draw with, taken from utils.js as it is
function helper() {
    const src = read('utils.js');
    const from = src.indexOf('const EMAIL_PREVIEW_STYLE');
    assert.ok(from > 0, 'utils.js has the preview helper');
    return src.slice(from, src.indexOf('\n}\n', from) + 3);
}

// #1943: the app's own style, whole and closed before the email begins
const STYLE = '<style>html{font-family:Arial,Helvetica,sans-serif}</style>';

function page(answer) {
    const target = el('div');
    const form = { recipient: { value: '' }, subject: { value: '' }, message: { value: '' } };
    const context = {
        console, window: {}, setTimeout, clearTimeout,
        document: { addEventListener() {}, createElement: (tag) => el(tag) },
        $: (sel) => (sel === '#email-preview' ? target : sel === '#modal-body form' ? form : null),
        API: { post: async () => { if (answer instanceof Error) throw answer; return answer; } },
    };
    vm.createContext(context);
    vm.runInContext(helper(), context);
    vm.runInContext(read('invoices.js') + '\nthis.InvoicesPage = InvoicesPage;', context);
    return { InvoicesPage: context.InvoicesPage, target, form };
}

const BODY = '<p>Thank you</p><img src="x" onerror="window.ran = 1">';

test('the email is drawn in a sandboxed frame, never in the page', async () => {
    const { InvoicesPage, target, form } = page({ subject: 'Invoice 1001', html_body: BODY });
    await InvoicesPage.refreshEmailPreview(4, true);
    assert.equal(target.innerHTML, null, 'the page never takes the email as its own markup');
    assert.equal(target.children.length, 1);
    const frame = target.children[0];
    assert.equal(frame.tagName, 'iframe');
    assert.equal(frame.attrs.sandbox, '', 'an empty sandbox: no scripts, no same-origin, no forms');
    assert.equal(frame.srcdoc, STYLE + BODY);
    assert.equal(form.subject.value, 'Invoice 1001');
});

test('typing draws again in the same frame', async () => {
    const { InvoicesPage, target } = page({ subject: 's', html_body: BODY });
    await InvoicesPage.refreshEmailPreview(4);
    const first = target.children[0];
    InvoicesPage.showEmailPreview(target, '<p>Second</p>');
    assert.equal(target.children.length, 1);
    assert.equal(target.children[0], first);
    assert.equal(first.srcdoc, STYLE + '<p>Second</p>');
});

test('the style in front is the same whatever the email holds, and the email is not touched', () => {
    for (const body of ['</style><script>1</script>', '<base href="https://x.test/">', '$&$1${1}', '<style>', '']) {
        const { InvoicesPage, target } = page({});
        InvoicesPage.showEmailPreview(target, body);
        assert.equal(target.children[0].srcdoc, STYLE + body);
        assert.equal(target.children[0].attrs.sandbox, '');
    }
});

test('both previews draw with the helper, in a frame with an empty sandbox', () => {
    assert.match(read('invoices.js'), /setAttribute\('sandbox', ''\)[\s\S]*drawEmailPreview\(frame, html\)/);
    assert.match(read('settings.js'), /<iframe id="email-template-rendered" sandbox=""[\s\S]*?drawEmailPreview\(frame, p\.html_body\)/);
    for (const name of ['invoices.js', 'settings.js']) assert.doesNotMatch(read(name), /srcdoc/);
});

test('a preview that cannot be made says so in plain text', async () => {
    const { InvoicesPage, target } = page(new Error('offline'));
    await InvoicesPage.refreshEmailPreview(4);
    assert.equal(target.textContent, 'Preview unavailable: offline');
    assert.equal(target.innerHTML, null);
});

test('no page writes an email body into itself', () => {
    const dir = path.join(__dirname, '..', '..', 'app', 'static', 'js');
    for (const name of fs.readdirSync(dir).filter((f) => f.endsWith('.js'))) {
        const src = fs.readFileSync(path.join(dir, name), 'utf8');
        assert.ok(!/innerHTML\s*=\s*[\w.]*html_body/.test(src), `${name} writes html_body with innerHTML`);
    }
});
