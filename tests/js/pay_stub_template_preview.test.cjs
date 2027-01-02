// The pay stub email template (pay_stub_email, #1950) has a Preview in its
// editor, as the invoice and estimate templates have: for an administrator,
// a picker of the password rule and the Preview button; it asks the preview
// route for a made-up employee under that rule, and sends nothing else.
// Drives the real SettingsPage.editTemplate() and previewTemplate().
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const read = (name) => fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'static', 'js', name), 'utf8');

const TEMPLATES = {
    7: { id: 7, name: 'pay_stub_email', template_type: 'pay_stub', subject_template: 'Your pay stub', body_template: '<p>{{ password_hint }}</p>' },
    1: { id: 1, name: 'invoice_email', template_type: 'invoice', subject_template: 's', body_template: 'b' },
};

function page(role, answer) {
    const modals = [], gets = [], posts = [], toasts = [];
    const nodes = {};
    const context = {
        console, JSON, Promise,
        T: (s) => s,
        escapeHtml: (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]),
        App: { role },
        toast: (words, kind) => toasts.push([words, kind]),
        openModal: (title, html) => modals.push(html),
        closeModal() {},
        $: () => null,
        document: { getElementById: (id) => nodes[id] || null },
        drawEmailPreview: (frame, html) => { frame.drawn = html; },
        API: {
            get: async (url) => {
                gets.push(url);
                if (url.startsWith('/email-templates/')) return TEMPLATES[url.split('/').pop()];
                if (url.startsWith('/invoices')) return [{ id: 3, invoice_number: '1001', customer_name: 'A' }];
                return [];
            },
            post: async (url, body, options) => {
                posts.push({ url, body, options });
                if (answer instanceof Error) throw answer;
                return answer;
            },
        },
    };
    vm.createContext(context);
    for (const file of ['hint.js', 'settings.js']) {
        vm.runInContext(read(file) + (file === 'settings.js' ? '\nthis.SettingsPage = SettingsPage;' : ''), context);
    }
    return { S: context.SettingsPage, modals, gets, posts, toasts, nodes };
}

// the editor as the page would hold it once the dialog is open
function open(p, rule) {
    const out = { innerHTML: null };
    p.nodes['email-template-editor'] = {
        elements: {
            name: { value: 'pay_stub_email' },
            subject_template: { value: 'Typed subject' },
            body_template: { value: '<p>Typed {{ password_hint }}</p>' },
        },
    };
    p.nodes['email-template-password-rule'] = { value: rule };
    p.nodes['email-template-preview'] = out;
    p.nodes['email-template-rendered'] = {};
    return out;
}

// the editor's markup from the pay stub preview on
const previewBlock = (html) => {
    const at = html.indexOf('Preview for an employee with');
    return at < 0 ? '' : html.slice(at);
};

test('an administrator gets a Preview button in the pay stub template editor', async () => {
    const p = page('admin');
    await p.S.editTemplate(7);
    const html = p.modals[0];
    const block = previewBlock(html);
    assert.ok(block, 'the editor has the pay stub preview');
    assert.match(block, /<option value="default">the usual password<\/option>/);
    assert.match(block, /<option value="own">a password of their own<\/option>/);
    assert.match(block, /<button type="button" class="btn btn-secondary" aria-describedby="email-template-preview-help" onclick="SettingsPage\.previewTemplate\(\)">Preview<\/button>/);
    assert.match(block, /id="email-template-preview-help"/);
    assert.match(block, /<div id="email-template-preview"><\/div>/);
    // no document is read to pick from
    assert.deepEqual(p.gets, ['/email-templates/7']);
});

test('the button is the invoice template\'s button', async () => {
    const button = /<button type="button" class="btn btn-secondary" aria-describedby="email-template-preview-help" onclick="SettingsPage\.previewTemplate\(\)"[^>]*>Preview<\/button>/;
    const stub = page('admin');
    await stub.S.editTemplate(7);
    const invoice = page('admin');
    await invoice.S.editTemplate(1);
    assert.match(stub.modals[0], button);
    assert.match(invoice.modals[0], button);
    assert.equal((stub.modals[0].match(/id="email-template-preview"/g) || []).length, 1);
    assert.doesNotMatch(invoice.modals[0], /email-template-password-rule/);
});

test('any other sign-in opens the template to read it, with no preview', async () => {
    for (const role of ['bookkeeper', 'readonly', 'accountant']) {
        const p = page(role);
        await p.S.editTemplate(7);
        assert.doesNotMatch(p.modals[0], /email-template-password-rule/, role);
        assert.doesNotMatch(p.modals[0], /previewTemplate/, role);
    }
});

test('Preview asks for what is typed under the rule picked, as a read', async () => {
    for (const rule of ['default', 'own']) {
        const p = page('admin', { subject: 'Typed subject', html_body: '<p>The words</p>', unavailable: [], conditional: [] });
        const out = open(p, rule);
        await p.S.previewTemplate();
        assert.equal(p.posts.length, 1);
        const { url, body, options } = p.posts[0];
        assert.equal(url, '/email-templates/preview');
        assert.deepEqual(JSON.parse(JSON.stringify(body)), {
            password_rule: rule,
            template_name: 'pay_stub_email',
            template_type: 'pay_stub',
            subject_template: 'Typed subject',
            body_template: '<p>Typed {{ password_hint }}</p>',
        });
        assert.deepEqual(JSON.parse(JSON.stringify(options)), { readOnly: true });
        assert.match(out.innerHTML, /<strong>Subject:<\/strong> Typed subject/);
        assert.match(out.innerHTML, /<iframe id="email-template-rendered" sandbox=""/);
        // the email is drawn in the frame, never written into the page
        assert.equal(p.nodes['email-template-rendered'].drawn, '<p>The words</p>');
        assert.doesNotMatch(out.innerHTML, /The words/);
    }
});

test('a name the pay stub email does not have is said beside the preview', async () => {
    const p = page('admin', { subject: 's', html_body: '', unavailable: ['pay_url'], conditional: [] });
    const out = open(p, 'default');
    await p.S.previewTemplate();
    assert.match(out.innerHTML, /Not available to an email template:<\/strong>\s*pay_url/);
});

test('a preview that is refused says why and draws nothing', async () => {
    const p = page('admin', new Error('Template could not be rendered.'));
    const out = open(p, 'own');
    await p.S.previewTemplate();
    assert.deepEqual(p.toasts, [['Template could not be rendered.', 'error']]);
    assert.equal(out.innerHTML, '');
});
