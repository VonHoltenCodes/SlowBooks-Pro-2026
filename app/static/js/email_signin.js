(function () {
    'use strict';

    var PROVIDERS = {
        google: {
            label: 'Google',
            suggest: 'Google Workspace or Gmail',
            steps: 3,
            idStep: 2
        },
        microsoft: {
            label: 'Microsoft',
            suggest: 'Microsoft 365 or Outlook.com',
            steps: 6,
            idStep: 5
        }
    };

    var TITLES = {
        google: [
            'Create the project and its sign-in screen',
            'Allow Gmail and create the key',
            'Sign in with Google'
        ],
        microsoftBuiltin: ['Sign in with Microsoft'],
        microsoft: [
            'Register SlowBooks Pro with Microsoft',
            'Allow sign-in with a code',
            'Allow sending mail',
            'Turn on Authenticated SMTP for your mailbox',
            'Paste the app\u2019s IDs',
            'Sign in with Microsoft'
        ]
    };

    var LINKS = {
        googleProject: 'https://console.cloud.google.com/projectcreate',
        googleBranding: 'https://console.cloud.google.com/auth/branding',
        googleScopes: 'https://console.cloud.google.com/auth/scopes',
        googleClients: 'https://console.cloud.google.com/auth/clients/create',
        msCreate:
            'https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/CreateApplicationBlade/isMSAApp~/false',
        msApps:
            'https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade',
        msAdmin: 'https://admin.microsoft.com/#/users',
        msDeviceLogin: 'https://microsoft.com/devicelogin'
    };

    var state = {
        settings: {},
        status: null,
        method: 'password',
        savedMethod: 'password',
        methodTouched: false,
        forcedWizard: '',
        alert: null,
        suggestedProvider: '',
        suggestedTenant: '',
        detect: null,
        gmailApp: false,
        showMethods: true,
        wizard: {
            google: {
                step: 1,
                clientId: '',
                clientSecret: '',
                secretSaved: false,
                hadSecret: false,
                clientIdOk: false,
                started: false,
                authUrl: '',
                pasted: '',
                lastCheckKey: ''
            },
            microsoft: {
                step: 1,
                clientId: '',
                tenant: '',
                ownApp: false,
                clientIdOk: false,
                tenantOk: false,
                started: false,
                userCode: '',
                verificationUri: '',
                expiresAt: 0,
                intervalMs: 5000,
                polling: false,
                pollTimer: null,
                countdownTimer: null,
                lastCheckKey: ''
            }
        }
    };

    var checkTimer = null;
    var msWarnDismissed = false; // until the page is reloaded
    var detectSeq = 0;

    function esc(value) {
        return escapeHtml(String(value == null ? '' : value));
    }

    function parseClientFile(text) {
        var bad = 'That file isn\u2019t a Google key file. On the client\u2019s page in Google Cloud press Download JSON, then drop that file here.';
        if (typeof text !== 'string' || !text.trim()) return {ok: false, message: bad};
        if (text.length > 65536) return {ok: false, message: 'That file is too big to be a Google key file.'};
        var data;
        try {
            data = JSON.parse(text);
        } catch (e) {
            return {ok: false, message: bad};
        }
        if (!data || typeof data !== 'object') return {ok: false, message: bad};
        if (data.web && !data.installed) {
            return {ok: false, message: 'That key is for a Web application. Create a Desktop app client instead and download its JSON.'};
        }
        var c = data.installed;
        if (!c || typeof c !== 'object') return {ok: false, message: bad};
        var id = typeof c.client_id === 'string' ? c.client_id.trim() : '';
        if (!/^[0-9]+-[A-Za-z0-9_]+\.apps\.googleusercontent\.com$/.test(id)) {
            return {ok: false, message: 'The file has no Google client ID in it. Download the JSON again from the client\u2019s page.'};
        }
        var secret = typeof c.client_secret === 'string' ? c.client_secret.trim() : '';
        if (!secret) {
            return {ok: false, message: 'The file has no client secret in it. On the client\u2019s page add a new secret, then download the JSON again.'};
        }
        return {ok: true, clientId: id, clientSecret: secret};
    }

    function providerName(provider) {
        return PROVIDERS[provider] ? PROVIDERS[provider].label : String(provider || '');
    }

    function msBuiltin() {
        var st = state.status || {};
        return !!st.builtin_ms && !state.wizard.microsoft.ownApp;
    }

    function stepCount(provider) {
        if (provider === 'microsoft' && msBuiltin()) return 1;
        return PROVIDERS[provider] ? PROVIDERS[provider].steps : 1;
    }

    function idStepOf(provider) {
        if (provider === 'microsoft' && msBuiltin()) return 0;
        return PROVIDERS[provider] ? PROVIDERS[provider].idStep : 0;
    }

    function titlesOf(provider) {
        if (provider === 'microsoft' && msBuiltin()) return TITLES.microsoftBuiltin;
        return TITLES[provider];
    }

    function el(id) {
        return document.getElementById(id);
    }

    function currentMethod() {
        var checked = document.querySelector('#eo-root input[name="eo_method"]:checked');
        return checked ? checked.value : 'password';
    }

    function currentFromAddress() {
        var s = state.settings || {};
        var value = s.smtp_from_email || s.smtp_user || '';
        if (!value) {
            var input = document.querySelector('input[name="smtp_from_email"]');
            if (input) value = input.value;
        }
        return (value || '').trim();
    }

    function isFresh() {
        var s = state.settings || {};
        var m = s.email_auth || 'password';
        return m === 'password' && !String(s.smtp_host || '').trim() && !s.email_oauth_account;
    }

    function setField(name, value) {
        var input = document.querySelector('[name="' + name + '"]');
        if (!input || input.value === value) return;
        input.value = value;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new Event('change', {bubbles: true}));
    }

    function selectMethod(method) {
        var radio = document.querySelector(
            '#eo-root input[name="eo_method"][value="' + method + '"]'
        );
        if (radio) radio.checked = true;
        onRadioChange();
    }

    function smtpHostValue() {
        var input = document.querySelector('[name="smtp_host"]');
        var v = input ? input.value : (state.settings || {}).smtp_host;
        return String(v || '').trim().toLowerCase().replace(/\.$/, '');
    }

    function msPasswordWarn() {
        if (state.method !== 'password' || msWarnDismissed) return false;
        var host = smtpHostValue();
        if (host === 'smtp.office365.com' || host === 'smtp-mail.outlook.com') return true;
        var d = state.detect;
        return !!(d && (d.kind === 'm365' || d.kind === 'outlook'));
    }

    // The part after the last '@', trimmed and lower-cased, or '' when the
    // typed address holds no usable domain. Only this domain ever leaves the
    // browser (SR6-2): the full address stays here and in the form fields.
    function domainOfAddress(addr) {
        var text = String(addr || '').trim();
        var at = text.lastIndexOf('@');
        if (at < 0) return '';
        var domain = text.slice(at + 1).trim().toLowerCase().replace(/\.$/, '');
        if (!domain || domain.indexOf('.') < 0 || /\s/.test(domain)) return '';
        return domain;
    }

    function runDetect(addr, apply) {
        var text = String(addr || '').trim();
        var box = el('eo-detect-result');
        if (!box) return;
        var domain = domainOfAddress(text);
        if (!domain) {
            box.innerHTML = '';
            if (text) {
                state.showMethods = true;
                showMethods();
            }
            return;
        }
        var seq = ++detectSeq;
        box.innerHTML =
            '<p class="eo-muted">' + esc('Checking ' + domain + '\u2026') + '</p>';
        API.get('/settings/email-oauth/detect?domain=' + encodeURIComponent(domain))
            .then(function (res) {
                if (seq !== detectSeq) return;
                state.detect = res || null;
                state.suggestedProvider = (res && res.provider) || '';
                state.suggestedTenant = (res && res.tenant) || '';
                var m = state.wizard.microsoft;
                if (state.suggestedTenant && !m.tenant) m.tenant = state.suggestedTenant;
                if (apply) applyDetect(text);
                renderDetect();
                renderBody();
            })
            .catch(function () {
                if (seq !== detectSeq) return;
                state.detect = {
                    domain: domain,
                    kind: 'unknown',
                    provider: '',
                    recommend: 'password',
                    tenant: '',
                    looked_up: false
                };
                if (apply) applyDetect(text);
                renderDetect();
                renderBody();
            });
    }

    function applyDetect(addr) {
        var d = state.detect;
        if (!d) return;
        if (d.recommend === 'password') {
            state.gmailApp = d.kind === 'gmail';
            if (state.gmailApp) {
                setField('smtp_host', 'smtp.gmail.com');
                setField('smtp_port', '587');
                setField('smtp_use_tls', 'true');
                setField('smtp_user', addr);
            } else {
                state.showMethods = true;
            }
            selectMethod('password');
        } else {
            state.gmailApp = false;
            selectMethod(d.recommend);
        }
        showMethods();
    }

    function showMethods() {
        var fs = el('eo-methods');
        if (fs) fs.hidden = !state.showMethods;
    }

    function detectLine(d) {
        var dom = d.domain || '';
        if (d.kind === 'gmail') {
            return [dom, ' is a personal Gmail address. The quickest way is an app password.'];
        }
        if (d.kind === 'outlook') {
            return [dom, ' is a personal Microsoft account: Sign in with Microsoft.'];
        }
        if (d.kind === 'workspace') {
            return [dom, ' gets its mail through Google Workspace: Sign in with Google.'];
        }
        if (d.kind === 'm365') {
            return [dom, ' gets its mail through Microsoft 365: Sign in with Microsoft.'];
        }
        if (d.kind === 'other') {
            return [dom, ' uses another mail provider: use the username and password it gives you.'];
        }
        return [
            dom,
            ' could not be checked just now. Use the password your mail provider gives you, or choose Google or Microsoft.'
        ];
    }

    function renderDetect() {
        var box = el('eo-detect-result');
        var d = state.detect;
        if (!box || !d) return;
        var line = detectLine(d);
        var html =
            '<p class="eo-detected"><strong>' + esc(line[0]) + '</strong>' + esc(line[1]) + '</p>';
        html += '<p class="eo-alt">';
        if (d.recommend && d.recommend !== state.method) {
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="detect-use">Use this</button> ';
        }
        html +=
            '<button type="button" class="eo-text-btn" data-admin data-write data-eo-action="choose-another">Not right? Choose another</button></p>';
        box.innerHTML = html;
        attachActions(box);
    }

    function detailKind(err) {
        var d = err && err.detail;
        if (d && typeof d === 'object') return d.kind || '';
        return '';
    }

    function errToAlert(err) {
        var message = (err && err.message) || 'Something went wrong.';
        return {message: message, kind: detailKind(err)};
    }

    function fmtMmSs(totalSeconds) {
        var sec = Math.max(0, Math.round(totalSeconds));
        var m = Math.floor(sec / 60);
        var s = sec % 60;
        return m + ':' + (s < 10 ? '0' : '') + s;
    }

    function linkHtml(text, href) {
        if (typeof href !== 'string' || href.indexOf('https://') !== 0) {
            href = LINKS.msDeviceLogin;
        }
        return (
            '<a class="btn btn-sm btn-secondary eo-link-btn" data-admin data-write href="' +
            esc(href) +
            '" target="_blank" rel="noopener noreferrer">' +
            esc(text) +
            ' \u2192</a>'
        );
    }

    var copySeq = 0;

    function copyRowHtml(label, value) {
        copySeq += 1;
        var id = 'eo-copy-' + copySeq;
        return (
            '<div class="eo-copy-row">' +
            '<label class="eo-copy-label" for="' +
            id +
            '">' +
            esc(label) +
            '</label>' +
            '<input class="eo-copy-value" data-admin data-write id="' +
            id +
            '" type="text" readonly value="' +
            esc(value) +
            '">' +
            '<button type="button" class="btn btn-sm btn-secondary eo-copy-btn" data-admin data-write aria-label="Copy ' +
            esc(label) +
            '">Copy</button>' +
            '</div>'
        );
    }

    function alertHtml(alert) {
        if (!alert) return '';
        var html =
            '<div class="eo-alert" role="alert"><p>' +
            esc(alert.message || 'Something went wrong.') +
            '</p>';
        var kind = alert.kind || '';
        var provider =
            state.method !== 'password'
                ? state.method
                : (state.status && state.status.provider) || '';
        if (!provider) provider = (state.status && state.status.provider) || '';
        if (kind === 'smtp_auth_off') {
            html += linkHtml('Open the Microsoft 365 admin center', LINKS.msAdmin);
            html +=
                ' <button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="alert-goto" data-provider="microsoft" data-step="' +
                (msBuiltin() ? 1 : 4) +
                '">Go to that step</button>';
        } else if (kind === 'client') {
            var idStep = idStepOf(provider) || stepCount(provider);
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="alert-goto" data-provider="' +
                esc(provider || 'google') +
                '" data-step="' +
                idStep +
                '">Check the IDs</button>';
        } else if (kind === 'expired' || kind === 'denied') {
            var last = stepCount(provider);
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="alert-goto" data-provider="' +
                esc(provider || 'google') +
                '" data-step="' +
                last +
                '">Sign in again</button>';
        } else if (kind === 'network') {
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="alert-retry">Try again</button>';
        }
        html += '</div>';
        return html;
    }

    function sectionHtml(s, isAdmin) {
        s = s || {};
        var method = s.email_auth || 'password';
        if (method !== 'password' && method !== 'google' && method !== 'microsoft') {
            method = 'password';
        }
        if (!isAdmin) {
            var label =
                method === 'google' ? 'Google' : method === 'microsoft' ? 'Microsoft' : 'Password';
            var line = 'Sign-in method: ' + label;
            if (s.email_oauth_account) {
                line += ' \u00b7 Sending as ' + s.email_oauth_account;
            }
            return '<p class="eo-readonly">' + esc(line) + '</p>';
        }
        var fresh =
            method === 'password' &&
            !String(s.smtp_host || '').trim() &&
            !s.email_oauth_account;
        function checked(value) {
            return value === method ? ' checked' : '';
        }
        return (
            '<div class="eo" id="eo-root" data-method="' +
            esc(method) +
            '">' +
            '<div class="eo-detect" id="eo-detect">' +
            '<label for="eo-from">What address do you send email from?</label>' +
            '<div class="eo-detect-row">' +
            '<input type="email" class="eo-input" data-admin data-write id="eo-from" form="eo-detached" autocomplete="email" placeholder="you@yourcompany.com" value="' +
            esc(s.smtp_from_email || s.smtp_user || '') +
            '">' +
            '<button type="button" class="btn btn-sm btn-primary eo-btn" data-admin data-write id="eo-detect-btn">Continue</button>' +
            '</div>' +
            '<div class="eo-detect-result" id="eo-detect-result" aria-live="polite"></div>' +
            '</div>' +
            '<fieldset class="eo-methods" id="eo-methods"' + (fresh ? ' hidden' : '') + '><legend>Sign-in method</legend>' +
            '<label class="eo-radio' + (method === 'password' ? ' is-checked' : '') + '"><input type="radio" data-admin data-write name="eo_method" value="password"' +
            " form='eo-detached'" +
            checked('password') +
            '> Password (most mail providers)</label>' +
            '<label class="eo-radio' + (method === 'google' ? ' is-checked' : '') + '"><input type="radio" data-admin data-write name="eo_method" value="google"' +
            " form='eo-detached'" +
            checked('google') +
            '> Sign in with Google</label>' +
            '<label class="eo-radio' + (method === 'microsoft' ? ' is-checked' : '') + '"><input type="radio" data-admin data-write name="eo_method" value="microsoft"' +
            " form='eo-detached'" +
            checked('microsoft') +
            '> Sign in with Microsoft</label>' +
            '</fieldset>' +
            '<input type="hidden" name="email_auth" id="eo-email-auth" value="' +
            esc(method) +
            '">' +
            '<div id="eo-body"></div>' +
            '</div>'
        );
    }

    function mount(s) {
        state.settings = s || {};
        copySeq = 0;
        var root = el('eo-root');
        if (!root) return;
        state.status = null;
        state.alert = null;
        state.forcedWizard = '';
        state.suggestedProvider = '';
        state.methodTouched = false;
        state.detect = null;
        state.gmailApp = false;
        state.showMethods = !isFresh();
        var g = state.wizard.google;
        g.step = 1;
        g.clientId = state.settings.email_oauth_client_id || '';
        g.clientSecret = '';
        g.secretSaved = state.settings.email_oauth_client_secret === '********';
        g.hadSecret = false;
        g.clientIdOk = false;
        g.started = false;
        g.authUrl = '';
        g.pasted = '';
        g.lastCheckKey = '';
        var m = state.wizard.microsoft;
        m.step = 1;
        m.clientId = state.settings.email_oauth_client_id || '';
        m.tenant = state.settings.email_oauth_tenant || '';
        m.ownApp = state.settings.email_auth === 'microsoft' && !!state.settings.email_oauth_client_id;
        m.clientIdOk = false;
        m.tenantOk = false;
        m.started = false;
        m.userCode = '';
        m.verificationUri = '';
        m.expiresAt = 0;
        m.intervalMs = 5000;
        m.polling = false;
        m.pollTimer = null;
        m.countdownTimer = null;
        m.lastCheckKey = '';
        if (checkTimer) {
            clearTimeout(checkTimer);
            checkTimer = null;
        }
        var saved = state.settings.email_auth || 'password';
        if (saved !== 'password' && saved !== 'google' && saved !== 'microsoft') {
            saved = 'password';
        }
        state.savedMethod = saved;
        state.method = currentMethod() || 'password';
        if (!root.querySelector('input[name="eo_method"]')) return;
        if (root.getAttribute('data-eo-wired') !== '1') {
            root.setAttribute('data-eo-wired', '1');
            var radios = root.querySelectorAll('input[name="eo_method"]');
            for (var i = 0; i < radios.length; i++) {
                radios[i].addEventListener('change', onRadioChange);
            }
            var from = el('eo-from');
            var go = el('eo-detect-btn');
            var runFromInput = function () {
                var v = from ? from.value.trim() : '';
                if (v) setField('smtp_from_email', v);
                runDetect(v, true);
            };
            if (go) go.addEventListener('click', runFromInput);
            if (from) {
                from.addEventListener('keydown', function (ev) {
                    if (ev.key === 'Enter') {
                        ev.preventDefault();
                        runFromInput();
                    }
                });
            }
            var hostInput = document.querySelector('[name="smtp_host"]');
            if (hostInput && hostInput.getAttribute('data-eo-host') !== '1') {
                hostInput.setAttribute('data-eo-host', '1');
                hostInput.addEventListener('input', function () {
                    if (state.method === 'password') renderBody();
                });
            }
        }
        applyPasswordFields();
        try {
            renderBody();
        } finally {
            API.get('/settings/email-oauth/status')
                .then(function (st) {
                    state.status = st || null;
                    if (st && st.method === 'microsoft' && st.client_id) {
                        state.wizard.microsoft.ownApp = true;
                    }
                    var serverMethod = (st && st.method) || '';
                    if (
                        st &&
                        st.connected &&
                        (serverMethod === 'google' || serverMethod === 'microsoft') &&
                        !state.methodTouched
                    ) {
                        var radio = document.querySelector(
                            '#eo-root input[name="eo_method"][value="' + serverMethod + '"]'
                        );
                        if (radio) radio.checked = true;
                        state.method = serverMethod;
                        setSavedMethod(serverMethod);
                        applyPasswordFields();
                    }
                    renderBody();
                })
                .catch(function () {
                    state.status = null;
                    renderBody();
                });
            runDetect(currentFromAddress(), isFresh());
        }
    }

    function onRadioChange() {
        state.method = currentMethod();
        if (state.method !== 'password') state.gmailApp = false;
        state.methodTouched = true;
        state.forcedWizard = '';
        state.alert = null;
        stopPolling();
        syncHiddenMethod();
        applyPasswordFields();
        renderBody();
    }

    function syncHiddenMethod() {
        var input = el('eo-email-auth');
        if (!input) return;
        var value = state.method === 'password' ? 'password' : state.savedMethod;
        if (input.value === value) return;
        input.value = value;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new Event('change', {bubbles: true}));
    }

    function setSavedMethod(method) {
        // The server already saved this method (a sign-in finished or was
        // disconnected), so the hidden field takes it without marking the
        // form as changed.
        state.savedMethod = method;
        var input = el('eo-email-auth');
        if (!input) return;
        input.value = state.method === 'password' ? 'password' : method;
        input.defaultValue = input.value;
    }

    function markRadios() {
        var radios = document.querySelectorAll('#eo-root input[name="eo_method"]');
        for (var i = 0; i < radios.length; i++) {
            var label = radios[i].closest ? radios[i].closest('.eo-radio') : null;
            if (label) label.classList.toggle('is-checked', !!radios[i].checked);
        }
    }

    function applyPasswordFields() {
        markRadios();
        var names = ['smtp_password', 'smtp_host', 'smtp_port', 'smtp_user', 'smtp_use_tls'];
        for (var i = 0; i < names.length; i++) {
            var input = document.querySelector('[name="' + names[i] + '"]');
            var group = input && input.closest ? input.closest('.form-group') : null;
            if (group) group.hidden = state.method !== 'password';
            if (input) input.disabled = state.method !== 'password';
        }
        var testBtn = document.querySelector('button[onclick="SettingsPage.testEmail()"]');
        if (testBtn) testBtn.hidden = state.method !== 'password';
        var existing = el('eo-user-note');
        if (existing && existing.parentNode) existing.parentNode.removeChild(existing);
        if (state.method === 'password') return;
        var fromInput = document.querySelector('[name="smtp_from_email"]');
        var fromGroup = fromInput && fromInput.closest ? fromInput.closest('.form-group') : null;
        if (!fromGroup) return;
        var note = document.createElement('small');
        note.className = 'eo-fields-note';
        note.id = 'eo-user-note';
        note.textContent = 'The mail server, port and username are set for you when you connect.';
        fromGroup.appendChild(note);
    }

    function passwordPanelHtml(st) {
        var html = '';
        if (state.gmailApp) {
            html +=
                '<div class="eo-card eo-apppw">' +
                '<p class="eo-card-title">' +
                esc('Use a Gmail app password') +
                '</p>' +
                '<p>' +
                esc(
                    'Turn on 2-Step Verification for this Google account, then create an app password and paste it into Password below. The server, port and username are filled in for you.'
                ) +
                '</p>' +
                linkHtml(
                    'Open Google app passwords',
                    'https://myaccount.google.com/apppasswords'
                ) +
                '<p class="eo-alt"><button type="button" class="eo-text-btn" data-admin data-write data-eo-action="use-google">Sign in with Google instead</button></p>' +
                '</div>';
        }
        if (msPasswordWarn()) {
            html +=
                '<div class="eo-warn" role="status">' +
                '<p>' +
                esc(
                    'Microsoft is turning off password sign-in for Office 365 mail. Switch to Sign in with Microsoft to keep email working.'
                ) +
                '</p>' +
                '<div class="eo-actions">' +
                '<button type="button" class="btn btn-sm btn-primary eo-btn" data-admin data-write data-eo-action="use-microsoft">Switch to Sign in with Microsoft</button> ' +
                '<button type="button" class="eo-text-btn" data-admin data-write data-eo-action="dismiss-ms-warn">Dismiss</button>' +
                '</div>' +
                '</div>';
        }
        if (st && st.connected) {
            var name = providerName(st.provider || '');
            var account = st.account ? ' as ' + st.account : '';
            html +=
                '<div class="eo-card">' +
                '<p>' +
                esc(
                    "You're still connected to " +
                        name +
                        account +
                        '. Save Settings to send with the password instead; the sign-in stays saved until you press Disconnect.'
                ) +
                '</p>' +
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="disconnect">Disconnect</button>' +
                '</div>';
        }
        return html;
    }

    function connectedCardHtml(provider, st) {
        var name = providerName(provider);
        var html = '<div class="eo-card eo-connected">';
        if (state.alert) html += alertHtml(state.alert);
        html +=
            '<p class="eo-connected-title"><span class="eo-ok" aria-hidden="true">\u2713</span> Connected to ' +
            esc(name) +
            '</p>';
        html += '<p>Sending as ' + esc(st.account || '') + '</p>';
        if (st.connected_at) {
            var d = new Date(Number(st.connected_at) * 1000);
            if (!isNaN(d.getTime())) {
                html += '<p>since ' + esc(d.toLocaleDateString()) + '</p>';
            }
        }
        html += '<div class="eo-actions">';
        html +=
            '<button type="button" class="btn btn-sm btn-primary eo-btn" data-admin data-write data-eo-action="test-email">Send test email</button> ';
        html +=
            '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="signin-again">Sign in again</button> ';
        html +=
            '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="disconnect">Disconnect</button>';
        html += '</div>';
        html += '<div id="eo-test-result" aria-live="polite"></div>';
        html += '</div>';
        return html;
    }

    function wizardHtml(provider) {
        var w = state.wizard[provider];
        var st = state.status || {};
        var total = stepCount(provider);
        var html = '<div class="eo-wizard">';
        if (total > 1) {
            html += '<p class="eo-progress">Step ' + w.step + ' of ' + total + '</p>';
        }
        if (st.connected && st.provider === provider) {
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="back-connected">Back to the connected view</button>';
        }
        html += '<ol class="eo-steps">';
        for (var i = 1; i <= total; i++) {
            var cls = 'eo-step';
            if (i === w.step) cls += ' is-open';
            else if (i < w.step) cls += ' is-done';
            html += '<li class="' + cls + '" data-step="' + i + '">';
            html +=
                '<h4 class="eo-step-title" tabindex="-1">' +
                (i < w.step ? '<span class="eo-ok" aria-hidden="true">\u2713</span> ' : '') +
                esc(titlesOf(provider)[i - 1]) +
                '</h4>';
            if (i === w.step) {
                html += '<div class="eo-step-body">' + stepBodyHtml(provider, i) + '</div>';
            }
            html += '</li>';
        }
        html += '</ol>';
        html += navHtml(provider);
        html += '</div>';
        return html;
    }

    function navHtml(provider) {
        var w = state.wizard[provider];
        var html = '<div class="eo-nav">';
        if (w.step > 1) {
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-nav="back">Back</button> ';
        }
        if (w.step < stepCount(provider)) {
            html +=
                '<button type="button" class="btn btn-sm btn-primary eo-btn eo-primary" data-admin data-write data-eo-nav="next"' +
                (nextDisabled(provider) ? ' disabled' : '') +
                '>Next</button>';
        }
        html += '</div>';
        return html;
    }

    function stepBodyHtml(provider, n) {
        var html = state.alert ? alertHtml(state.alert) : '';
        if (provider === 'google') html += googleStepHtml(n);
        else html += microsoftStepHtml(n);
        return html;
    }

    function googleStepHtml(n) {
        var s = state.settings || {};
        var from = currentFromAddress();
        var w = state.wizard.google;
        var html = '';
        if (n === 1) {
            html +=
                '<p>' +
                esc(
                    'Sign in with the Google account you send email from. Create a project named SlowBooks Mail (press Create), then open the sign-in screen and press Get started.'
                ) +
                '</p>';
            html += linkHtml('Open Google Cloud', LINKS.googleProject);
            html += copyRowHtml('Project name', 'SlowBooks Mail');
            html += linkHtml('Open Google sign-in screen', LINKS.googleBranding);
            html += copyRowHtml('App name', 'SlowBooks Pro');
            if (from) html += copyRowHtml('Support email', from);
            html +=
                '<p>' +
                esc(
                    'For Audience: if your email is on Google Workspace (your own domain), pick Internal. For a personal @gmail.com, pick External, then on the Audience page press Publish app. Google will show an \u2018unverified app\u2019 notice when you sign in; that is your own app, so choose Advanced, then Continue.'
                ) +
                '</p>';
        } else if (n === 2) {
            html +=
                '<p>' +
                esc(
                    'Allow Gmail: press Add or remove scopes, paste the scope into \u2018Manually add scopes\u2019, press Add to table, then Update and Save.'
                ) +
                '</p>';
            html += linkHtml('Open Google scopes', LINKS.googleScopes);
            html += copyRowHtml('Scope', 'https://mail.google.com/');
            html +=
                '<p>' +
                esc(
                    'Then create the key: choose Desktop app, name it SlowBooks Pro, press Create, and download the JSON file Google offers.'
                ) +
                '</p>';
            html += linkHtml('Open Google clients', LINKS.googleClients);
            html += copyRowHtml('Application type', 'Desktop app');
            html += copyRowHtml('Name', 'SlowBooks Pro');
            var savedSecret = s.email_oauth_client_secret === '********';
            html +=
                '<div class="eo-drop" data-admin data-write id="eo-drop" tabindex="0" role="button" aria-describedby="eo-drop-status">' +
                '<p class="eo-drop-text">' +
                esc('Drop the downloaded client_secret_\u2026.json here') +
                '</p>' +
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write id="eo-drop-pick">Choose the file</button>' +
                '<input type="file" id="eo-key-file" data-admin data-write accept=".json,application/json" hidden>' +
                '</div>' +
                '<p class="eo-check" id="eo-drop-status" aria-live="polite"></p>' +
                '<p class="eo-fields-note">' + esc('The file is read here in your browser; only the client ID and secret are saved.') + '</p>';
            html +=
                '<details class="eo-manual" id="eo-manual"' +
                (w.clientId ? ' open' : '') +
                '><summary>' +
                esc('Or paste them by hand') +
                '</summary>';
            html += '<label for="eo-client-id">Client ID</label>';
            html +=
                '<input type="text" class="eo-input" data-admin data-write id="eo-client-id" autocomplete="off" placeholder="1234567890-abc123.apps.googleusercontent.com" value="' +
                esc(w.clientId) +
                '">';
            html += '<p class="eo-check" id="eo-check-client-id" aria-live="polite"></p>';
            html += '<label for="eo-client-secret">Client secret</label>';
            html +=
                '<input type="password" class="eo-input" data-admin data-write id="eo-client-secret" autocomplete="off" placeholder="' +
                esc(savedSecret ? 'Saved \u2014 leave blank to keep it' : 'Paste the client secret (it usually starts with GOCSPX-)') +
                '" value="">';
            html += '<p class="eo-check" id="eo-check-client-secret" aria-live="polite"></p>';
            html += '</details>';
        } else if (n === 3) {
            if (!w.started) {
                html +=
                    '<p>' +
                    esc(
                        'Press the button below, allow access at Google, then paste the address you get back.'
                    ) +
                    '</p>';
                html +=
                    '<button type="button" class="btn btn-sm btn-primary eo-btn eo-primary" data-admin data-write data-eo-action="google-start">Sign in with Google</button>';
            } else {
                if (w.authUrl) html += linkHtml('Open the Google sign-in page again', w.authUrl);
                html += '<div class="eo-example">';
                html +=
                    '<p>' +
                    esc(
                        'After you allow access, your browser opens a page that says \u2018This site can\u2019t be reached\u2019. That\u2019s expected: nothing runs at that address. Copy the whole address from the address bar and paste it here.'
                    ) +
                    '</p>';
                html +=
                    '<pre class="eo-example-url">' +
                    esc(
                        'http://127.0.0.1:53682/?state=Xy12\u2026&code=4/0AeanS0Z\u2026&scope=https://mail.google.com/'
                    ) +
                    '</pre>';
                html += '</div>';
                html += '<label for="eo-pasted">Pasted address</label>';
                html +=
                    '<textarea class="eo-input" data-admin data-write id="eo-pasted" rows="3" placeholder="Paste the address that starts with http://127.0.0.1:53682/">' +
                    esc(w.pasted) +
                    '</textarea>';
                html +=
                    '<button type="button" class="btn btn-sm btn-primary eo-btn eo-primary" data-admin data-write data-eo-action="google-finish">Finish</button>';
            }
        }
        return html;
    }

    function msSignInHtml(builtin) {
        var w = state.wizard.microsoft;
        var html = '';
        if (!w.started) {
            if (builtin) {
                html +=
                    '<p>' +
                    esc(
                        'Press the button, then sign in with the mailbox you send from. No app to register.'
                    ) +
                    '</p>';
            } else {
                html +=
                    '<p>' +
                    esc('Press the button below to get a sign-in code for this mailbox.') +
                    '</p>';
            }
            html +=
                '<button type="button" class="btn btn-sm btn-primary eo-btn eo-primary" data-admin data-write data-eo-action="ms-get-code">Get my sign-in code</button>';
        } else {
            var left = w.expiresAt ? (w.expiresAt - Date.now()) / 1000 : 0;
            html += '<p class="eo-code" id="eo-user-code">' + esc(w.userCode) + '</p>';
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="copy-code" aria-label="Copy code">Copy code</button> ';
            html += linkHtml('Open microsoft.com/devicelogin', w.verificationUri || LINKS.msDeviceLogin);
            html +=
                '<p>' +
                esc('Enter the code there and sign in with the mailbox you send from.') +
                '</p>';
            html +=
                '<p role="status" id="eo-poll-status" class="eo-poll"><span class="eo-spinner" aria-hidden="true"></span><span class="eo-poll-text">' +
                esc('Waiting for you to sign in\u2026 (code good for ' + fmtMmSs(left) + ')') +
                '</span></p>';
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="ms-cancel">Cancel</button>';
        }
        if (builtin) {
            html +=
                '<p class="eo-tip">' +
                esc(
                    'Microsoft 365: Authenticated SMTP must be on for this mailbox (Microsoft 365 admin center, the user, Mail, Manage email apps). Outlook.com accounts skip this.'
                ) +
                '</p>';
            html += linkHtml('Open the Microsoft 365 admin center', LINKS.msAdmin);
            html +=
                '<p class="eo-alt"><button type="button" class="eo-text-btn" data-admin data-write data-eo-action="ms-own-app">Use my own Entra app</button></p>';
        } else if ((state.status || {}).builtin_ms) {
            html +=
                '<p class="eo-alt"><button type="button" class="eo-text-btn" data-admin data-write data-eo-action="ms-builtin">Use the built-in SlowBooks Pro app</button></p>';
        }
        return html;
    }

    function microsoftStepHtml(n) {
        var w = state.wizard.microsoft;
        var html = '';
        if (msBuiltin()) {
            html += msSignInHtml(true);
            return html;
        }
        if (n === 1) {
            html +=
                '<p>' +
                esc(
                    'Sign in as an administrator. Name it. Under \u2018Supported account types\u2019 choose \u2018Accounts in this organizational directory only\u2019 for a work mailbox, or the option that includes personal Microsoft accounts for Outlook.com. Leave Redirect URI empty. Press Register.'
                ) +
                '</p>';
            html += linkHtml('Open Microsoft Entra', LINKS.msCreate);
            html += copyRowHtml('Name', 'SlowBooks Pro');
        } else if (n === 2) {
            html +=
                '<p>' +
                esc(
                    'Open the app you just made, go to Authentication, turn on \u2018Allow public client flows\u2019, and press Save.'
                ) +
                '</p>';
            html += linkHtml('Open Microsoft Entra apps', LINKS.msApps);
            html += copyRowHtml('Setting', 'Allow public client flows');
        } else if (n === 3) {
            html +=
                '<p>' +
                esc(
                    'In API permissions press Add a permission, choose \u2018APIs my organization uses\u2019, search for Office 365 Exchange Online, pick Delegated permissions, tick SMTP.Send, press Add permissions. If you\u2019re the administrator, press \u2018Grant admin consent\u2019.'
                ) +
                '</p>';
            html += linkHtml('Open Microsoft Entra apps', LINKS.msApps);
            html += copyRowHtml('API', 'Office 365 Exchange Online');
            html += copyRowHtml('Permission', 'SMTP.Send');
        } else if (n === 4) {
            html +=
                '<p>' +
                esc(
                    'Open the user you send from, choose Mail, then Manage email apps, tick Authenticated SMTP, and Save. (Outlook.com accounts: skip this step.) Microsoft turns this off by default from the end of 2026, so this step matters.'
                ) +
                '</p>';
            html += linkHtml('Open the Microsoft 365 admin center', LINKS.msAdmin);
            html += copyRowHtml('Setting', 'Authenticated SMTP');
        } else if (n === 5) {
            html +=
                '<p>' +
                esc(
                    'On the app\u2019s Overview page, copy the Application (client) ID and the Directory (tenant) ID. For a personal Outlook.com account, type consumers as the tenant.'
                ) +
                '</p>';
            html += '<label for="eo-client-id">Application (client) ID</label>';
            html +=
                '<input type="text" class="eo-input" data-admin data-write id="eo-client-id" autocomplete="off" placeholder="00000000-0000-0000-0000-000000000000" value="' +
                esc(w.clientId) +
                '">';
            html += '<p class="eo-check" id="eo-check-client-id" aria-live="polite"></p>';
            html += '<label for="eo-tenant">Directory (tenant) ID</label>';
            html +=
                '<input type="text" class="eo-input" data-admin data-write id="eo-tenant" autocomplete="off" placeholder="your tenant ID, or consumers" value="' +
                esc(w.tenant) +
                '">';
            html += '<p class="eo-check" id="eo-check-tenant" aria-live="polite"></p>';
        } else if (n === 6) {
            html += msSignInHtml(false);
        }
        return html;
    }

    function renderBody() {
        var body = el('eo-body');
        if (!body) return;
        var root = el('eo-root');
        if (root) root.setAttribute('data-method', state.method);
        var m = state.wizard.microsoft;
        if (m.polling && (state.method !== 'microsoft' || !m.started)) {
            stopPolling();
        }
        var st = state.status || {};
        var provider = state.method;
        var html;
        if (provider === 'password') {
            html = passwordPanelHtml(st);
        } else if (st.connected && st.provider === provider && !state.forcedWizard) {
            html = connectedCardHtml(provider, st);
        } else {
            html = wizardHtml(provider);
        }
        body.innerHTML = html;
        wireBody();
    }

    function focusOpenStep() {
        var h = document.querySelector('#eo-body .eo-step.is-open .eo-step-title');
        if (h) h.focus();
    }

    function goStep(provider, n, focus) {
        var meta = PROVIDERS[provider];
        if (!meta) return;
        if (n < 1) n = 1;
        if (n > stepCount(provider)) n = stepCount(provider);
        state.method = provider;
        var radio = document.querySelector(
            '#eo-root input[name="eo_method"][value="' + provider + '"]'
        );
        if (radio) radio.checked = true;
        state.wizard[provider].step = n;
        state.alert = null;
        applyPasswordFields();
        renderBody();
        if (focus) focusOpenStep();
    }

    function attachActions(container) {
        var nodes = container.querySelectorAll('[data-eo-action]');
        for (var i = 0; i < nodes.length; i++) {
            nodes[i].addEventListener('click', onAction);
        }
    }

    function wireBody() {
        var body = el('eo-body');
        if (!body) return;
        var provider = state.method;
        var i;
        var nodes = body.querySelectorAll('.eo-copy-btn');
        for (i = 0; i < nodes.length; i++) {
            nodes[i].addEventListener('click', onCopyBtn);
        }
        attachActions(body);
        var navBack = body.querySelector('[data-eo-nav="back"]');
        if (navBack) {
            navBack.addEventListener('click', function () {
                goStep(provider, state.wizard[provider].step - 1, true);
            });
        }
        var navNext = body.querySelector('[data-eo-nav="next"]');
        if (navNext) {
            navNext.addEventListener('click', function () {
                goStep(provider, state.wizard[provider].step + 1, true);
            });
        }
        wireIdFields(provider);
        updateGate();
        if (provider === 'google') wireKeyFile();
    }

    function onCopyBtn(ev) {
        var btn = ev.currentTarget;
        var row = btn.closest ? btn.closest('.eo-copy-row') : null;
        var input = row ? row.querySelector('.eo-copy-value') : null;
        var labelEl = row ? row.querySelector('.eo-copy-label') : null;
        var label = labelEl ? labelEl.textContent : 'value';
        var value = input ? input.value : '';
        copyToClipboard(value, label, input || btn);
    }

    function onAction(ev) {
        var btn = ev.currentTarget;
        var action = btn.getAttribute('data-eo-action');
        if (action === 'test-email') return doTestEmail(btn);
        if (action === 'disconnect') return doDisconnect(btn);
        if (action === 'signin-again') return doSignInAgain(btn);
        if (action === 'google-start') return doGoogleStart(btn);
        if (action === 'google-finish') return doGoogleFinish(btn);
        if (action === 'ms-get-code') return doMsGetCode(btn);
        if (action === 'ms-cancel') return doMsCancel(btn);
        if (action === 'copy-code') {
            var w = state.wizard.microsoft;
            var codeEl = el('eo-user-code');
            copyToClipboard(w.userCode, 'code', codeEl || btn);
            return;
        }
        if (action === 'ms-own-app' || action === 'ms-builtin') {
            stopPolling();
            var mw = state.wizard.microsoft;
            mw.ownApp = action === 'ms-own-app';
            mw.started = false;
            mw.userCode = '';
            mw.step = 1;
            state.alert = null;
            renderBody();
            focusOpenStep();
            return;
        }
        if (action === 'back-connected') {
            state.forcedWizard = '';
            state.alert = null;
            renderBody();
            return;
        }
        if (action === 'detect-use') {
            var input0 = el('eo-from');
            applyDetect(input0 ? input0.value.trim() : currentFromAddress());
            renderDetect();
            return;
        }
        if (action === 'choose-another') {
            state.showMethods = true;
            showMethods();
            var first =
                document.querySelector('#eo-root input[name="eo_method"]:checked') ||
                document.querySelector('#eo-root input[name="eo_method"]');
            if (first) first.focus();
            return;
        }
        if (action === 'use-google') {
            state.gmailApp = false;
            selectMethod('google');
            renderDetect();
            return;
        }
        if (action === 'use-microsoft') {
            selectMethod('microsoft');
            renderDetect();
            return;
        }
        if (action === 'dismiss-ms-warn') {
            msWarnDismissed = true;
            renderBody();
            return;
        }
        if (action === 'alert-goto') {
            var p = btn.getAttribute('data-provider') || state.method;
            var n = parseInt(btn.getAttribute('data-step'), 10) || 1;
            state.forcedWizard = p;
            goStep(p, n, true);
            return;
        }
        if (action === 'alert-retry') {
            state.alert = null;
            renderBody();
        }
    }

    function testEmailFixHtml(message) {
        var msg = String(message == null ? '' : message);
        var html = '';
        if (msg.indexOf('Authenticated SMTP') >= 0) {
            html += '<div class="eo-actions">';
            html += linkHtml('Open the Microsoft 365 admin center', LINKS.msAdmin);
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="alert-goto" data-provider="microsoft" data-step="' +
                (msBuiltin() ? 1 : 4) +
                '">Show me the steps</button>';
            html += '</div>';
        } else if (
            msg.indexOf('expired') >= 0 ||
            msg.indexOf('did not accept the saved sign-in') >= 0
        ) {
            html += '<div class="eo-actions">';
            html +=
                '<button type="button" class="btn btn-sm btn-secondary eo-btn" data-admin data-write data-eo-action="signin-again">Sign in again</button>';
            html += '</div>';
        }
        if (msg.indexOf('password sign-in for Office 365') >= 0) {
            html += '<div class="eo-actions">';
            html +=
                '<button type="button" class="btn btn-sm btn-primary eo-btn" data-admin data-write data-eo-action="use-microsoft">Switch to Sign in with Microsoft</button>';
            html += '</div>';
        }
        return html;
    }

    function doTestEmail(btn) {
        var st = state.status || {};
        var account = st.account || currentFromAddress() || 'your address';
        var resultEl = el('eo-test-result');
        btn.disabled = true;
        API.post('/settings/test-email', {})
            .then(function () {
                btn.disabled = false;
                if (resultEl) {
                    resultEl.innerHTML =
                        '<p class="eo-ok">Test email sent to ' +
                        esc(account) +
                        '. Check that inbox.</p>';
                }
            })
            .catch(function (err) {
                btn.disabled = false;
                if (resultEl) {
                    var alert = errToAlert(err);
                    resultEl.innerHTML = alertHtml(alert) + testEmailFixHtml(alert.message);
                    attachActions(resultEl);
                }
            });
    }

    function doDisconnect(btn) {
        var st = state.status || {};
        var name = providerName(st.provider || state.method);
        if (
            !window.confirm(
                'Disconnect ' +
                    name +
                    '? SlowBooks Pro will stop sending email until you sign in again or switch back to a password.'
            )
        ) {
            return;
        }
        btn.disabled = true;
        API.post('/settings/email-oauth/disconnect', {})
            .then(function (st2) {
                state.status = st2 || null;
                state.forcedWizard = '';
                state.alert = null;
                stopPolling();
                toast('Disconnected from ' + name + '.', 'success');
                setSavedMethod('password');
                renderBody();
            })
            .catch(function (err) {
                btn.disabled = false;
                state.alert = errToAlert(err);
                renderBody();
            });
    }

    function doSignInAgain(btn) {
        var provider = (state.status && state.status.provider) || state.method;
        if (!PROVIDERS[provider]) return;
        state.forcedWizard = provider;
        state.wizard[provider].step = stepCount(provider);
        state.alert = null;
        renderBody();
        focusOpenStep();
    }

    function doGoogleStart(btn) {
        var w = state.wizard.google;
        var secret = w.clientSecret || '';
        btn.disabled = true;
        API.post('/settings/email-oauth/start', {
            provider: 'google',
            client_id: (w.clientId || '').trim(),
            client_secret: secret,
            login_hint: currentFromAddress()
        })
            .then(function (res) {
                res = res || {};
                var url = res.auth_url || res.url || '';
                w.authUrl = url;
                var secretInput = el('eo-client-secret');
                if (secretInput) secretInput.value = '';
                w.clientSecret = '';
                if (secret || w.secretSaved) w.hadSecret = true;
                w.started = true;
                state.alert = null;
                renderBody();
                if (url) window.open(url, '_blank', 'noopener');
            })
            .catch(function (err) {
                btn.disabled = false;
                state.alert = errToAlert(err);
                renderBody();
            });
    }

    function doGoogleFinish(btn) {
        var w = state.wizard.google;
        var input = el('eo-pasted');
        if (input) w.pasted = input.value;
        btn.disabled = true;
        API.post('/settings/email-oauth/finish', {pasted: w.pasted})
            .then(function (res) {
                res = res || {};
                var provider = res.provider || 'google';
                state.status = {
                    method: provider,
                    provider: provider,
                    connected: true,
                    account: res.account || '',
                    pending: ''
                };
                state.forcedWizard = '';
                state.alert = null;
                w.started = false;
                w.authUrl = '';
                w.pasted = '';
                toast('Connected to Google as ' + (res.account || 'your account'), 'success');
                setSavedMethod(provider);
                renderBody();
            })
            .catch(function (err) {
                btn.disabled = false;
                state.alert = errToAlert(err);
                renderBody();
            });
    }

    function doMsGetCode(btn) {
        var w = state.wizard.microsoft;
        btn.disabled = true;
        API.post('/settings/email-oauth/start', {
            provider: 'microsoft',
            client_id: msBuiltin() ? '' : (w.clientId || '').trim(),
            tenant: msBuiltin() ? (state.suggestedTenant || '') : (w.tenant || '').trim(),
            login_hint: currentFromAddress()
        })
            .then(function (res) {
                res = res || {};
                w.started = true;
                w.userCode = res.user_code || '';
                w.verificationUri = res.verification_uri || res.verification_url || LINKS.msDeviceLogin;
                w.expiresAt = Date.now() + (Number(res.expires_in) || 900) * 1000;
                w.intervalMs = Math.max(Number(res.interval) || 5, 5) * 1000;
                state.alert = null;
                renderBody();
                startPolling();
            })
            .catch(function (err) {
                btn.disabled = false;
                state.alert = errToAlert(err);
                renderBody();
            });
    }

    function doMsCancel(btn) {
        var w = state.wizard.microsoft;
        stopPolling();
        btn.disabled = true;
        function done() {
            w.started = false;
            w.userCode = '';
            state.alert = null;
            renderBody();
        }
        API.post('/settings/email-oauth/cancel', {}).then(done).catch(done);
    }

    function checkPayload(provider) {
        var w = state.wizard[provider];
        if (!w) return {};
        var body = {provider: provider};
        var clientId = (w.clientId || '').trim();
        if (clientId) body.client_id = clientId;
        if (provider === 'google') {
            var secret = w.clientSecret || '';
            if (secret && secret !== '********') body.client_secret = secret;
        } else {
            var tenant = (w.tenant || '').trim();
            if (tenant) body.tenant = tenant;
        }
        return body;
    }

    function scheduleCheck(provider) {
        if (checkTimer) clearTimeout(checkTimer);
        checkTimer = setTimeout(function () {
            checkTimer = null;
            runCheck(provider);
        }, 400);
    }

    function runCheck(provider) {
        var w = state.wizard[provider];
        if (!w) return;
        var payload = checkPayload(provider);
        if (!payload.client_id && !payload.tenant) {
            setCheckRow('eo-check-client-id', '');
            setCheckRow('eo-check-client-secret', '');
            setCheckRow('eo-check-tenant', '');
            updateGate();
            return;
        }
        API.post('/settings/email-oauth/check', payload)
            .then(function (res) {
                res = res || {};
                if (payload.client_id) setCheckRow('eo-check-client-id', res.client_id);
                if (payload.client_secret) {
                    setCheckRow('eo-check-client-secret', res.client_secret);
                }
                if (payload.tenant) setCheckRow('eo-check-tenant', res.tenant);
                w.clientIdOk = !!payload.client_id && !res.client_id;
                if (provider === 'microsoft') {
                    w.tenantOk = !!payload.tenant && !res.tenant;
                }
                updateGate();
            })
            .catch(function (err) {
                var message = (err && err.message) || 'The check could not run.';
                if (payload.client_id) setCheckRow('eo-check-client-id', message);
                if (payload.client_secret) setCheckRow('eo-check-client-secret', message);
                if (payload.tenant) setCheckRow('eo-check-tenant', message);
            });
    }

    function setCheckRow(id, value) {
        var row = el(id);
        if (!row) return;
        row.classList.remove('ok', 'bad');
        if (value === null) {
            row.textContent = '\u2713 Looks right';
            row.classList.add('ok');
        } else if (value) {
            row.textContent = String(value);
            row.classList.add('bad');
        } else {
            row.textContent = '';
        }
    }

    function wireIdFields(provider) {
        var w = state.wizard[provider];
        if (!w) return;
        var cid = el('eo-client-id');
        if (cid) {
            cid.addEventListener('input', function () {
                w.clientId = cid.value;
                w.clientIdOk = false;
                w.lastCheckKey = '';
                updateGate();
                scheduleCheck(provider);
            });
        }
        var secret = el('eo-client-secret');
        if (secret) {
            secret.addEventListener('input', function () {
                w.clientSecret = secret.value;
                w.lastCheckKey = '';
                scheduleCheck(provider);
            });
        }
        var tenant = el('eo-tenant');
        if (tenant) {
            tenant.addEventListener('input', function () {
                w.tenant = tenant.value;
                w.tenantOk = false;
                w.lastCheckKey = '';
                updateGate();
                scheduleCheck(provider);
            });
        }
        var pasted = el('eo-pasted');
        if (pasted) {
            pasted.addEventListener('input', function () {
                w.pasted = pasted.value;
            });
        }
        var payload = checkPayload(provider);
        var key = JSON.stringify(payload);
        if ((payload.client_id || payload.tenant) && key !== w.lastCheckKey) {
            w.lastCheckKey = key;
            scheduleCheck(provider);
        }
    }

    function wireKeyFile() {
        var drop = el('eo-drop');
        var input = el('eo-key-file');
        var pick = el('eo-drop-pick');
        if (!drop || !input) return;
        function useText(text) {
            var res = parseClientFile(text);
            var status = el('eo-drop-status');
            if (!res.ok) {
                if (status) {
                    status.textContent = res.message;
                    status.className = 'eo-check bad';
                }
                return;
            }
            var w = state.wizard.google;
            w.clientId = res.clientId;
            w.clientSecret = res.clientSecret;
            w.clientIdOk = false;
            w.lastCheckKey = '';
            var cid = el('eo-client-id');
            var sec = el('eo-client-secret');
            if (cid) cid.value = res.clientId;
            if (sec) sec.value = res.clientSecret;
            if (status) {
                status.textContent = '\u2713 Read the client ID and secret from the file.';
                status.className = 'eo-check ok';
            }
            updateGate();
            scheduleCheck('google');
        }
        function readFile(file) {
            if (!file) return;
            if (file.size > 65536) {
                useText(new Array(65538).join('x'));
                return;
            }
            var reader = new FileReader();
            reader.onload = function () {
                useText(String(reader.result || ''));
            };
            reader.onerror = function () {
                useText('');
            };
            reader.readAsText(file);
        }
        if (pick) {
            pick.addEventListener('click', function () {
                input.click();
            });
        }
        drop.addEventListener('keydown', function (ev) {
            if (ev.key === 'Enter' || ev.key === ' ') {
                ev.preventDefault();
                input.click();
            }
        });
        input.addEventListener('change', function () {
            readFile(input.files && input.files[0]);
            input.value = '';
        });
        drop.addEventListener('dragover', function (ev) {
            ev.preventDefault();
            drop.classList.add('is-over');
        });
        drop.addEventListener('dragleave', function () {
            drop.classList.remove('is-over');
        });
        drop.addEventListener('drop', function (ev) {
            ev.preventDefault();
            drop.classList.remove('is-over');
            var files = ev.dataTransfer && ev.dataTransfer.files;
            readFile(files && files[0]);
        });
    }

    function gateOk(provider) {
        var w = state.wizard[provider];
        if (!w) return false;
        if (provider === 'google') {
            var typed = (w.clientSecret || '').length > 0;
            return !!w.clientIdOk && (typed || !!w.secretSaved || !!w.hadSecret);
        }
        return !!w.clientIdOk && !!w.tenantOk;
    }

    function nextDisabled(provider) {
        var w = state.wizard[provider];
        var meta = PROVIDERS[provider];
        if (!w || !meta) return false;
        if (w.step !== idStepOf(provider)) return false;
        return !gateOk(provider);
    }

    function updateGate() {
        var btn = document.querySelector('[data-eo-nav="next"]');
        if (!btn) return;
        btn.disabled = nextDisabled(state.method);
    }

    function startPolling() {
        var w = state.wizard.microsoft;
        if (w.polling) return;
        w.polling = true;
        w.countdownTimer = setInterval(tickCountdown, 1000);
        schedulePoll(w.intervalMs);
    }

    function schedulePoll(delay) {
        var w = state.wizard.microsoft;
        w.pollTimer = setTimeout(pollOnce, delay);
    }

    function stopPolling() {
        var w = state.wizard.microsoft;
        w.polling = false;
        if (w.pollTimer) {
            clearTimeout(w.pollTimer);
            w.pollTimer = null;
        }
        if (w.countdownTimer) {
            clearInterval(w.countdownTimer);
            w.countdownTimer = null;
        }
    }

    function tickCountdown() {
        var w = state.wizard.microsoft;
        if (!w.polling) return;
        var root = el('eo-root');
        if (!root || !document.body.contains(root)) {
            stopPolling();
            return;
        }
        var left = Math.max(0, (w.expiresAt - Date.now()) / 1000);
        var statusEl = el('eo-poll-status');
        if (statusEl) {
            var textEl = statusEl.querySelector('.eo-poll-text');
            if (textEl) {
                textEl.textContent =
                    'Waiting for you to sign in\u2026 (code good for ' + fmtMmSs(left) + ')';
            }
        }
        if (left <= 0) {
            stopPolling();
            w.started = false;
            w.userCode = '';
            state.alert = {message: 'The code ran out. Get a new code.', kind: 'code_expired'};
            renderBody();
        }
    }

    function pollOnce() {
        var w = state.wizard.microsoft;
        w.pollTimer = null;
        if (!w.polling) return;
        var root = el('eo-root');
        if (!root || !document.body.contains(root)) {
            stopPolling();
            return;
        }
        API.post('/settings/email-oauth/poll', {})
            .then(function (res) {
                if (!w.polling) return;
                res = res || {};
                if (res.connected) {
                    stopPolling();
                    w.started = false;
                    w.userCode = '';
                    var provider = res.provider || 'microsoft';
                    state.status = {
                        method: provider,
                        provider: provider,
                        connected: true,
                        account: res.account || '',
                        pending: ''
                    };
                    state.forcedWizard = '';
                    state.alert = null;
                    toast('Connected to Microsoft as ' + (res.account || 'your account'), 'success');
                    setSavedMethod(provider);
                    renderBody();
                    return;
                }
                schedulePoll(w.intervalMs);
            })
            .catch(function (err) {
                if (!w.polling) return;
                stopPolling();
                w.started = false;
                w.userCode = '';
                var alert = errToAlert(err);
                if (alert.kind === 'pending_expired') {
                    alert = {message: 'The code ran out. Get a new code.', kind: 'code_expired'};
                }
                state.alert = alert;
                renderBody();
            });
    }

    window.EmailSignIn = {
        sectionHtml: sectionHtml,
        mount: mount,
        parseClientFile: parseClientFile,
        domainOfAddress: domainOfAddress
    };
})();