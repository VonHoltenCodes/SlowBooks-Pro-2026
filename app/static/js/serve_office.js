/**
 * Serve this office from this computer (#1961, stage 4).
 *
 * On Windows the installed desktop app can make this computer the office's
 * server itself: the same script an administrator used to run from an
 * elevated PowerShell (scripts/windows/serveredition-install.ps1), started
 * by the app with Windows' own permission prompt. Nobody opens PowerShell.
 *
 * Who does what:
 *   - the server (POST /api/server-edition/office/serve) checks that an
 *     administrator is signed in at the desktop app's own window, writes the
 *     audit line and answers with a two-minute ticket;
 *   - the launcher (window.pywebview.api.serve_office) checks the ticket,
 *     checks this copy is installed for all users, asks Windows, waits for
 *     the script and says how it ended.
 * The page sends nothing that reaches the command line.
 *
 * For another screen to call:
 *   ServeOffice.start()                     the whole flow, in a dialog
 *   ServeOffice.start({ onDone: fn })       fn(result) once it has ended
 * Before any company exists there is no server and no sign-in: a first-run
 * screen in the company picker calls the launcher directly,
 *   window.pywebview.api.serve_office('')
 * which allows a call with no ticket only while this computer has no
 * company file, and answers with the same result object.
 */
const ServeOffice = {
    _busy: false,

    bridge(method) {
        const api = window.pywebview && window.pywebview.api;
        return api && typeof api[method] === 'function' ? api : null;
    },

    // What this install can do: the server's view, then the launcher's (is
    // this copy installed for all users, is the computer already serving).
    async state() {
        const st = await API.get('/server-edition/office');
        st.refusal = '';
        if (st.kind === 'offered') {
            const api = ServeOffice.bridge('office_serving_state');
            if (!api) {
                st.can_start = false;
                st.refusal = 'Serving the office is started from the SlowBooks Pro desktop app.';
            } else {
                try {
                    const here = await api.office_serving_state();
                    st.refusal = (here && here.refusal) || '';
                    st.warning = (here && here.warning) || '';
                    if (st.refusal) st.can_start = false;
                } catch (e) {
                    st.can_start = false;
                    st.refusal = 'SlowBooks Pro could not check this computer. Close and reopen it, then try again.';
                }
            }
        }
        return st;
    },

    _list(lines) {
        return `<ul style="margin:0 0 12px 18px; padding:0;">${(lines || []).map(l => `<li style="margin-bottom:4px;">${escapeHtml(l)}</li>`).join('')}</ul>`;
    },

    _guide(st) {
        const url = (st && st.guide) || 'https://www.slowbookspro.com/docs/server-edition/';
        return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener">The Server Edition guide</a>`;
    },

    // The Settings panel's words and buttons.
    async renderPanel(el) {
        if (!el) return;
        let st;
        try {
            st = await ServeOffice.state();
        } catch (e) {
            el.innerHTML = '';
            return false;
        }
        const lead = 'Several people can work in the same books at once when one computer serves them: '
            + 'everyone else opens SlowBooks Pro in a browser, with a sign-in and a role of their own.';
        let body;
        if (st.kind === 'served') {
            body = `<p style="margin:0 0 8px;">${escapeHtml(st.message)} ${ServeOffice._guide(st)} covers users, roles and backups.</p>
                ${st.can_ask_to_stop ? `<button type="button" class="btn btn-secondary" id="serve-office-stop" onclick="ServeOffice.openStop()">Stop serving the office…</button>` : ''}`;
        } else if (st.kind === 'offered') {
            body = `<p style="margin:0 0 8px;">${escapeHtml(lead)}</p>
                ${st.refusal ? `<p style="margin:0 0 8px;" id="serve-office-refusal">${escapeHtml(st.refusal)} ${ServeOffice._guide(st)}</p>` : ''}
                <button type="button" class="btn btn-primary" id="serve-office-start" onclick="ServeOffice.start()"
                    ${st.can_start ? '' : 'disabled'}>Serve this office from this computer…</button>`;
        } else {
            body = `<p style="margin:0 0 8px;">${escapeHtml(st.message)} ${ServeOffice._guide(st)}</p>`;
        }
        el.innerHTML = body;
        return true;
    },

    // The one action: explain, then do it.
    async start(opts) {
        ServeOffice._onDone = opts && typeof opts.onDone === 'function' ? opts.onDone : null;
        let st;
        try {
            st = await ServeOffice.state();
        } catch (err) {
            toast(err.message, 'error');
            return;
        }
        if (!st.can_start) {
            openModal('Serve this office from this computer', `
                <p style="margin:0 0 12px;">${escapeHtml(st.refusal || st.message || 'Only an administrator signed in to SlowBooks Pro can serve the office from this computer.')}
                    ${ServeOffice._guide(st)}</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
                </div>`);
            return;
        }
        openModal('Serve this office from this computer', `
            <div id="serve-office-dialog">
                <p style="margin:0 0 8px;">Here is what happens:</p>
                ${ServeOffice._list(st.what_will_happen)}
                ${st.warning ? `<p style="margin:0 0 8px;" id="serve-office-warning"><strong>${escapeHtml(st.warning)}</strong></p>` : ''}
                <p style="margin:0 0 12px;">Everyone else should be out of the books while this runs. To undo it later, open SlowBooks Pro
                    on this computer and choose Stop serving the office. ${ServeOffice._guide(st)}</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="button" class="btn btn-primary" id="serve-office-go" onclick="ServeOffice.run(this)">Serve this office</button>
                </div>
            </div>`);
    },

    async run(btn) {
        if (ServeOffice._busy) return;
        const api = ServeOffice.bridge('serve_office');
        if (!api) {
            toast('Serving the office is started from the SlowBooks Pro desktop app.', 'error');
            return;
        }
        ServeOffice._busy = true;
        const label = btn.textContent;
        btn.disabled = true;
        btn.textContent = 'Waiting for Windows…';
        let result;
        try {
            const go = await API.post('/server-edition/office/serve');
            result = await api.serve_office(go.ticket);
        } catch (err) {
            ServeOffice._busy = false;
            btn.disabled = false;
            btn.textContent = label;
            toast(err.message, 'error');
            return;
        }
        ServeOffice._busy = false;
        ServeOffice.showResult(result || { state: 'failed', message: 'SlowBooks Pro did not get an answer. Nothing more was done.' });
        if (ServeOffice._onDone) {
            try { ServeOffice._onDone(result); } catch (e) { /* the caller's own */ }
        }
    },

    // How it ended. Once the office is served, or the set-up stopped after
    // closing the company, this window has no books behind it: the dialog
    // has one way on and cannot be dismissed.
    showResult(result) {
        const notes = ServeOffice._list(result.notes);
        const guide = ServeOffice._guide(result);
        if (result.state === 'serving') {
            const where = (result.addresses || []).map(a =>
                `<li style="margin-bottom:4px;"><code style="user-select:all;">${escapeHtml(a)}</code></li>`).join('');
            ServeOffice._seal('This computer now serves the office', `
                <p style="margin:0 0 8px;"><strong>${escapeHtml(result.message)}</strong> Give the office this address; they open it in a browser:</p>
                <ul style="margin:0 0 12px 18px; padding:0;" id="serve-office-addresses">${where}</ul>
                <p style="margin:0 0 8px;">On this computer, SlowBooks Pro is now in your browser at
                    <code>${escapeHtml(result.local_address)}</code>. This window closes.</p>
                ${notes}
                <p style="margin:0 0 12px;">${guide} covers users, roles and backups.</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-primary" id="serve-office-open" onclick="ServeOffice.openServed()">Open SlowBooks Pro in my browser</button>
                </div>`);
            return;
        }
        if (result.window_closed_company) {
            ServeOffice._seal('The office is not being served', `
                <p style="margin:0 0 8px;" id="serve-office-failed">${escapeHtml(result.message)}</p>
                ${notes}
                <p style="margin:0 0 12px;">The company that was open here was closed for the set-up. Open it again from the company list. ${guide}</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-primary" onclick="ServeOffice.backToList()">Back to the company list</button>
                </div>`);
            return;
        }
        // declined, refused, or stopped before anything was touched: the
        // company is still open and nothing changed
        openModal('The office is not being served', `
            <p style="margin:0 0 12px;" id="serve-office-failed">${escapeHtml(result.message)} ${result.state === 'declined' ? '' : guide}</p>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
    },

    // A dialog with no way out but its own button: the page behind it has
    // no server any more, so however it is closed (the ×, Escape) it comes
    // back.
    _seal(title, html) {
        openModal(title, html, { onClose: () => setTimeout(() => ServeOffice._seal(title, html), 0) });
        const close = document.getElementById('modal-close-btn');
        if (close) close.hidden = true;
    },

    async openServed() {
        const api = ServeOffice.bridge('open_served_office');
        if (!api) return;
        const out = await api.open_served_office();
        if (out && out.success === false) toast(out.error || 'The served copy could not be opened. Open http://localhost:3001 in your browser.', 'error');
    },

    async backToList() {
        const api = ServeOffice.bridge('show_picker');
        if (api) await api.show_picker();
    },

    // A served copy, in a browser: stopping is finished on the serving
    // computer, where Windows can ask for permission.
    async openStop() {
        let st;
        try {
            st = await API.get('/server-edition/office');
        } catch (err) {
            toast(err.message, 'error');
            return;
        }
        openModal('Stop serving the office', `
            <p style="margin:0 0 8px;">Here is what stopping does:</p>
            ${ServeOffice._list((st.what_stopping_does || []).slice(0, 3))}
            <p style="margin:0 0 12px;">It is finished on the computer that serves the office, because Windows asks an administrator there for permission.</p>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                <button type="button" class="btn btn-danger" id="serve-office-stop-go" onclick="ServeOffice.askToStop(this)">Continue</button>
            </div>`);
    },

    async askToStop(btn) {
        btn.disabled = true;
        let out;
        try {
            out = await API.post('/server-edition/office/stop');
        } catch (err) {
            btn.disabled = false;
            toast(err.message, 'error');
            return;
        }
        openModal('Stop serving the office', `
            <p style="margin:0 0 8px;">To finish:</p>
            <ol style="margin:0 0 12px 18px; padding:0;" id="serve-office-stop-steps">${(out.steps || []).map(s => `<li style="margin-bottom:4px;">${escapeHtml(s)}</li>`).join('')}</ol>
            <p style="margin:0 0 12px;">The office keeps working until that is done.</p>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`);
    },
};
window.ServeOffice = ServeOffice;
