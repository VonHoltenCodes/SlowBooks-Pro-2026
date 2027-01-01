/**
 * API wrapper — every page talks to the backend through this thin
 * fetch() layer.
 */
const API = {
    // Requests under way, and what waits for there to be none (idle):
    // Ctrl+Enter in an open picker (combobox.js, #1316) saves once the
    // chosen name's own lookups (an invoice's terms and due date, a
    // payment's open invoices) have come back.
    _busy: 0,
    _idleWaiters: [],
    busy() { return API._busy > 0; },
    idle() {
        if (!API.busy()) return Promise.resolve();
        return new Promise(resolve => API._idleWaiters.push(resolve));
    },
    // readOnly: a POST or PUT that changes nothing in the books (a preview,
    // a dry run) — it is not announced, so no open report runs again.
    async request(method, path, body = null, headers = null, readOnly = false) {
        API._busy += 1;
        try {
            return await API._send(method, path, body, headers, readOnly);
        } finally {
            API._busy -= 1;
            if (!API._busy) API._idleWaiters.splice(0).forEach(resolve => resolve());
        }
    },
    async _send(method, path, body = null, headers = null, readOnly = false) {
        // Set when a change refused for the closing date is sent again with
        // the override password the person typed. Used for that one change
        // only: never kept, never logged.
        let closingPassword = null;
        for (;;) {
            const opts = {
                method,
                credentials: 'same-origin',
                // extra headers: an Idempotency-Key names one intended payment,
                // so a retry after a lost response books it once (#292)
                headers: Object.assign({ 'Content-Type': 'application/json' }, headers || {}),
            };
            // null-safe: a window with no storage (WebKitGTK in pywebview's
            // private mode has a null localStorage) still makes every request
            let companyId = null;
            try { companyId = window.localStorage ? window.localStorage.getItem('slowbooks_company') : null; } catch (e) { companyId = null; }
            if (companyId) opts.headers['X-Company-Id'] = companyId;
            // Percent-encoded: a header value cannot carry every character
            // a password can.
            if (closingPassword) opts.headers['X-Closing-Date-Password'] = encodeURIComponent(closingPassword);
            if (body) opts.body = JSON.stringify(body);
            let res;
            try {
                res = await fetch(`/api${path}`, opts);
            } catch (err) {
                // The browser's bare "Failed to fetch" means the local server is
                // gone (desktop shell still showing the page). Say so.
                throw new Error("SlowBooks Pro isn't responding (network error) — if this keeps happening, close and relaunch SlowBooks Pro.");
            }
            if (res.status === 401 && window.SlowbooksAuth) {
                // Session expired, never authed, or fresh install -- let auth.js
                // re-check status and pick setup vs. login. Hardcoding promptLogin
                // here races with the DOMContentLoaded check on first install.
                // While its dialog is up, this request waits: the page reloads
                // once the person is in, so nothing is lost by not answering,
                // and nothing behind the dialog reports a failure that is not
                // one ("Error loading page" behind a new company's setup —
                // explore 2.17.3, M18).
                const waiting = await window.SlowbooksAuth.promptAuth();
                if (waiting === true) return new Promise(() => {});
                const err = new Error('Not authenticated');
                err.status = 401;
                throw err;
            }
            if (API.roleUnknown(res) && window.SlowbooksAuth) {
                // The sign-in's role is one this version does not know
                // (#1935): the server refuses it everything, so its sentence
                // and Sign out go up over the page, as the sign-in box does.
                const waiting = await window.SlowbooksAuth.promptAuth();
                if (waiting === true) return new Promise(() => {});
            }
            if (res.status === 429) {
                throw new Error('Rate limit exceeded -- slow down and try again');
            }
            if (!res.ok) {
                const errBody = await res.json().catch(() => ({ detail: res.statusText }));
                // FastAPI HTTPException(detail=str) → string; HTTPException(detail=dict) → object;
                // pydantic validation (422) → array of {loc, msg, message} entries.
                // Carry both the human message and the structured body so callers can
                // introspect 409s, 422s, etc. without losing information.
                const detail = errBody && errBody.detail !== undefined ? errBody.detail : errBody;
                const message = API.errorMessage(detail, res.statusText);
                // A change inside the closed period, on a company with a
                // closing-date password: the server says so in a header. Ask
                // for the password here and send the same change again; the
                // "Password (optional)" setting did nothing before (explore
                // 2.17.3, M7). Cancel keeps the refusal as it was. With no
                // password set, no header comes back and nothing is asked.
                const override = res.status === 403 && res.headers && typeof res.headers.get === 'function'
                    ? res.headers.get('X-Closing-Date-Override') : null;
                // No password set and the company warns (Settings → Closing
                // Date → Without a password): ask, and send the same change
                // again marked as answered. Cancel keeps the refusal.
                if (override === 'confirm' && !closingPassword) {
                    const ok = await API.askClosingDateConfirm(message);
                    if (ok) { closingPassword = 'confirm'; continue; }
                }
                // "locked": too many wrong passwords — show the refusal, don't ask again
                if (override === 'password' || override === 'wrong-password') {
                    const typed = await API.askClosingDatePassword(message, override === 'wrong-password');
                    if (typed) { closingPassword = typed; continue; }
                }
                const err = new Error(message);
                err.status = res.status;
                err.detail = detail;
                err.body = errBody;
                throw err;
            }
            const out = await res.json();
            if (path === '/auth/logout' || path === '/auth/company') API.sessionEnded = true;
            if (API.changesBooks(method, path, body, readOnly)) API.changed(path);
            return out;
        }
    },
    // Whether a request that went through may have changed the books. A
    // GET never does; neither does a request marked read-only, nor a dry
    // run (`dry_run: true` in the body, or dry_run=true / 1 on the
    // address), which answers with the plan and writes nothing. Announcing
    // one reran the open report, and a report that holds the plan (Reports
    // → Reclassify Transactions) drew itself again without it.
    changesBooks(method, path, body, readOnly) {
        if (method === 'GET' || readOnly) return false;
        if (body && typeof body === 'object' && body.dry_run === true) return false;
        if (/[?&]dry_run=(1|true)(&|$)/i.test(path || '')) return false;
        return true;
    },
    // A GET that asks whether its answer changed (#828): `tag` is the ETag
    // of the copy held, sent as If-None-Match. Resolves to {status, etag,
    // body}: a 304 has no body and keeps the tag, a 200 carries the new
    // body and its tag. Quiet by design: a refusal (a 401 before sign-in,
    // a lost server) resolves with its status and no body, asks nothing
    // and shows nothing; the caller keeps what it has. no-store, so the
    // browser hands the 304 to the page rather than answering from its
    // own cache.
    async revalidate(path, tag) {
        const headers = {};
        let companyId = null;
        try { companyId = window.localStorage ? window.localStorage.getItem('slowbooks_company') : null; } catch (e) { companyId = null; }
        if (companyId) headers['X-Company-Id'] = companyId;
        if (tag) headers['If-None-Match'] = tag;
        let res;
        try {
            res = await fetch(`/api${path}`, { method: 'GET', credentials: 'same-origin', cache: 'no-store', headers });
        } catch (err) {
            return { status: 0, etag: null, body: null };
        }
        const etag = res.headers && typeof res.headers.get === 'function' ? res.headers.get('ETag') : null;
        if (res.status === 304) return { status: 304, etag: etag || tag || null, body: null };
        if (!res.ok) return { status: res.status, etag: null, body: null };
        const body = await res.json().catch(() => null);
        return { status: res.status, etag: body ? etag : null, body };
    },
    // This window's own name on the slowbooks-books channel. A message
    // reaches every channel object of that name, the ones in the sending
    // window included, so a listener skips the ones carrying this name:
    // this window already heard its change through the event below.
    _windowId: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`,
    // A write went through: a report open on this page, or in another
    // window or tab of the same books, can run again (#482). Preferences
    // and signing in change nothing in the books.
    changed(path) {
        if (/^\/(preferences|auth)(\/|$)/.test(path)) return;
        try { window.dispatchEvent(new CustomEvent('slowbooks:books-changed', { detail: { path } })); } catch (e) { /* old browser */ }
        try {
            if (typeof BroadcastChannel === 'function') {
                if (!API._channel) API._channel = new BroadcastChannel('slowbooks-books');
                API._channel.postMessage({ company: (window.localStorage && window.localStorage.getItem('slowbooks_company')) || '', path, from: API._windowId });
            }
        } catch (e) { /* no channel: this window still hears its own */ }
    },
    // The closed-period warning, one at a time like the
    // password dialog, in the app's own question (utils.js askConfirm).
    askClosingDateConfirm(message) {
        // The refusal's second sentence ("The change was not saved: ...")
        // is for a caller that cannot confirm; the person here can, so the
        // dialog gives the date and asks.
        const dated = String(message).split(' The change was not saved:')[0];
        const ask = () => askConfirm(`${dated}\n\nSave the change anyway?`);
        const next = API._closingPromptChain.then(ask, ask);
        API._closingPromptChain = next.catch(() => {});
        return next;
    },
    // One dialog at a time: a second refused change waits for the first.
    _closingPromptChain: Promise.resolve(),
    // Asks for the closing-date password over whatever is open (the form
    // being saved stays underneath, untouched). Resolves to what was typed,
    // or null for Cancel / Escape.
    askClosingDatePassword(message, wrong) {
        const ask = () => new Promise(resolve => {
            const overlay = document.createElement('div');
            overlay.setAttribute('style', 'position:fixed;inset:0;z-index:1000;background:rgba(0,0,0,0.45);'
                + 'display:flex;align-items:center;justify-content:center;padding:16px;');
            const box = document.createElement('form');
            box.setAttribute('role', 'dialog');
            box.setAttribute('aria-modal', 'true');
            box.setAttribute('aria-labelledby', 'closing-pw-title');
            box.setAttribute('style', 'background:var(--panel-bg,#fff);color:var(--text-primary,#111);'
                + 'border:1px solid var(--panel-border,#c0c8d0);border-radius:6px;padding:18px 20px;'
                + 'max-width:440px;width:100%;box-shadow:0 12px 40px rgba(0,0,0,0.35);font-size:13px;');
            const title = document.createElement('h3');
            title.id = 'closing-pw-title';
            title.textContent = 'This date is in a closed period';
            title.setAttribute('style', 'margin:0 0 8px;font-size:15px;');
            const text = document.createElement('p');
            text.textContent = message;
            text.setAttribute('style', 'margin:0 0 12px;line-height:1.45;');
            const label = document.createElement('label');
            label.textContent = 'Closing-date password';
            label.setAttribute('style', 'display:block;font-weight:600;margin-bottom:4px;');
            const input = document.createElement('input');
            input.type = 'password';
            input.autocomplete = 'off';
            input.required = true;
            input.setAttribute('aria-label', 'Closing-date password');
            input.setAttribute('style', 'width:100%;box-sizing:border-box;padding:6px 8px;');
            label.appendChild(input);
            const note = document.createElement('div');
            note.setAttribute('role', 'alert');
            note.setAttribute('style', 'color:var(--danger,#c33);min-height:16px;margin:6px 0 0;');
            note.textContent = wrong ? 'That password is not correct. Try again, or cancel.' : '';
            const buttons = document.createElement('div');
            buttons.setAttribute('style', 'display:flex;justify-content:flex-end;gap:6px;margin-top:12px;');
            const cancel = document.createElement('button');
            cancel.type = 'button';
            cancel.className = 'btn btn-secondary';
            cancel.textContent = 'Cancel';
            const ok = document.createElement('button');
            ok.type = 'submit';
            ok.className = 'btn btn-primary';
            ok.textContent = 'Make this change';
            buttons.append(cancel, ok);
            box.append(title, text, label, note, buttons);
            overlay.appendChild(box);
            // the focused control, or the one just pressed (utils.js
            // dialogOpener: WebKit focuses no clicked button, NEW-320)
            const opener = typeof dialogOpener === 'function' ? dialogOpener() : document.activeElement;
            const finish = value => {
                document.removeEventListener('keydown', onKey, true);
                overlay.remove();
                if (opener && document.contains(opener)) {
                    // the ring by keyboard, also on WebKit (utils.js focusFor, NEW-43)
                    if (typeof focusFor === 'function' && typeof _byKeyboard === 'function') focusFor(opener, _byKeyboard());
                    else { try { opener.focus(); } catch (e) { /* gone */ } }
                }
                resolve(value);
            };
            // Capture phase, so Escape closes this dialog and not the form
            // underneath it.
            const onKey = e => {
                if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(null); }
            };
            document.addEventListener('keydown', onKey, true);
            cancel.addEventListener('click', () => finish(null));
            box.addEventListener('submit', e => { e.preventDefault(); finish(input.value || null); });
            document.body.appendChild(overlay);
            input.focus();
        });
        const next = API._closingPromptChain.then(ask, ask);
        API._closingPromptChain = next.catch(() => null);
        return next;
    },
    // The sentence to show for an error body's `detail`. A 422 is a list of
    // entries, each with a plain `message` from the server ("Name is
    // required.") — the page used to show validator text instead: "name:
    // String should have at least 1 character" (explore 2.17.3, L5). An
    // entry without one still names its field, never a bare "Unprocessable
    // Entity" (#64).
    errorMessage(detail, fallback) {
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) {
            return detail.map(d => {
                if (!d) return '';
                if (d.message) return d.message;
                const field = (d.loc || []).filter(p => p !== 'body').join('.');
                return field ? `${field}: ${d.msg}` : d.msg;
            }).filter(Boolean).join(' ') || fallback || 'Request failed';
        }
        return (detail && detail.message) || fallback || 'Request failed';
    },
    // The same sentence for a refused request a page sent with fetch()
    // itself — uploads post FormData and downloads read a file, so they
    // can't go through request(). Those pages printed a 422's list of
    // entries as "[object Object]", and a body that is not JSON (a proxy's
    // error page) as a SyntaxError. Reads the body; call it only when
    // !res.ok.
    async responseError(res, fallback) {
        let body = null;
        try { body = await res.json(); } catch (e) { body = null; }
        const detail = body && typeof body === 'object' ? body.detail : undefined;
        if (detail === undefined || detail === null || detail === ''
            || (Array.isArray(detail) && !detail.length)) {
            return `${fallback || 'Request failed'} (HTTP ${res.status})`;
        }
        return API.errorMessage(detail, fallback);
    },
    // fetch() for a request a page sends itself: an upload's FormData, a
    // file it reads. When the sign-in has ended (401) the sign-in box opens,
    // as it does for request(); the upload buttons used to show "Not
    // authenticated" in red and leave the person to work out why. While the
    // box is up this never answers: the page reloads once the person is in,
    // and the upload is not sent again by itself, because the person who
    // signs in may be someone else or may open another company.
    // the gate's refusal of a role this version does not know (#1935)
    roleUnknown(res) {
        return res.status === 403 && !!res.headers && typeof res.headers.get === 'function'
            && res.headers.get('X-SlowBooks-Role-Unknown') === '1';
    },
    async fetch(url, opts) {
        const res = await fetch(url, opts);
        if ((res.status === 401 || API.roleUnknown(res)) && window.SlowbooksAuth) {
            const waiting = await window.SlowbooksAuth.promptAuth();
            if (waiting === true) return new Promise(() => {});
        }
        return res;
    },
    // post/put accept an optional opts.query → appended as a query string.
    // Used e.g. by vendors/customers to retry with ?force=true after a
    // duplicate-warning 409. opts.readOnly marks a call that changes
    // nothing in the books (a preview): see changesBooks.
    get(path)       { return this.request('GET', path); },
    post(path, data, opts, headers) { return this.request('POST', path + _qs(opts), data, headers, !!(opts && opts.readOnly)); },
    // opts.version (#1949): the version a record's edit form was opened
    // with (an invoice, estimate, bill, customer, vendor or item answers
    // `version`). Sent in If-Match, with the page's clock offset for the
    // time in the refusal, so a save made after someone else changed the
    // record is refused (409 "record_changed") with a sentence saying who
    // changed it and when. That sentence is said here, in a notice that
    // stays until it is read (a toast is gone in seconds), and the error
    // is marked alreadySaid so the form's own catch says nothing more; the
    // form stays open with what was typed. A put with no version (a
    // list's quick edit) is not checked.
    async put(path, data, opts) {
        const version = opts && opts.version;
        const readOnly = !!(opts && opts.readOnly);
        if (!version) return this.request('PUT', path + _qs(opts), data, null, readOnly);
        let offset = 0;
        try { offset = new Date().getTimezoneOffset(); } catch (e) { offset = 0; }
        const query = _qs({ query: { ...(opts.query || {}), tz_offset: offset } });
        // a path may carry a query of its own (?with_subs=true)
        const url = path + (path.includes('?') ? '&' + query.slice(1) : query);
        try {
            return await this.request('PUT', url, data, { 'If-Match': `"${version}"` }, readOnly);
        } catch (err) {
            if (err && err.status === 409 && err.detail && err.detail.code === 'record_changed') {
                if (typeof sayNotice === 'function') {
                    await sayNotice(err.message);
                    err.alreadySaid = true;
                }
            }
            throw err;
        }
    },
    del(path)       { return this.request('DELETE', path); },
};

function _qs(opts) {
    if (!opts || !opts.query) return '';
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(opts.query)) {
        if (v !== undefined && v !== null) params.append(k, String(v));
    }
    const s = params.toString();
    return s ? '?' + s : '';
}
