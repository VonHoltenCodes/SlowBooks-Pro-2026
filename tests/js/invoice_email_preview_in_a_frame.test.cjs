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
    const src = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'static', 'js', 'invoices.js'), 'utf8');
    vm.runInContext(src + '\nthis.InvoicesPage = InvoicesPage;', context);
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
    assert.equal(frame.srcdoc, BODY);
    assert.equal(form.subject.value, 'Invoice 1001');
});

test('typing draws again in the same frame', async () => {
    const { InvoicesPage, target } = page({ subject: 's', html_body: BODY });
    await InvoicesPage.refreshEmailPreview(4);
    const first = target.children[0];
    InvoicesPage.showEmailPreview(target, '<p>Second</p>');
    assert.equal(target.children.length, 1);
    assert.equal(target.children[0], first);
    assert.equal(first.srcdoc, '<p>Second</p>');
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
