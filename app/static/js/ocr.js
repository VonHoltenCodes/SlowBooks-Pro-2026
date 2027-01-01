/**
 * Receipt / Document Intake — shared Scan helper (Tier 2).
 * Used by the Enter Sales Receipt and Enter Bill modals:
 *
 *   1. Gating — GET /api/ocr/status; disable the Scan button with guidance
 *      when Tesseract isn't installed (the app runs exactly as before).
 *   2. Upload — POST /api/ocr/receipt (multipart); hand the extracted
 *      fields to the form's apply callback, which pre-fills and recalculates.
 *   3. Attach — after the document is saved, POST
 *      /api/ocr/intake/{id}/attach moves the stored scan into the
 *      attachments store (spec §6.5).
 *   4. Leaving the form hands the scan to the corner message. The upload stays for 72 hours.
 *
 * The scan row markup comes from scanRowHtml(); pages call wire() right
 * after openModal(). Only one modal is open at a time, so the intake id
 * is module state.
 */
const ScanHelper = {
    _intakeId: null,
    _lastResult: null,
    _applyField: null,
    _fieldTargets: null,
    _status: null,
    _statusAt: 0,
    _STATUS_TTL: 120000, // 2 minutes

    async status() {
        const now = Date.now();
        if (this._status && now - this._statusAt < this._STATUS_TTL) return this._status;
        try {
            this._status = await API.get('/ocr/status');
        } catch (err) {
            // Unknown — treat as unavailable so the button never promises
            // a scan the server can't do.
            this._status = { available: false, version: null, languages: null };
        }
        this._statusAt = now;
        return this._status;
    },

    scanRowHtml() {
        return `
        <div id="scan-row" data-write style="display:flex; align-items:center; gap:10px; margin-bottom:14px;
             padding:10px 12px; border:1px dashed var(--gray-300); border-radius:6px; background:var(--primary-light);">
            <button type="button" id="scan-btn" class="btn btn-secondary" onclick="ScanHelper.pick()">📄 Scan Receipt</button>
            <input type="file" id="scan-file" accept="image/png,image/jpeg,image/webp,application/pdf" style="display:none;">
            <button type="button" id="scan-review-btn" class="btn btn-sm btn-secondary" style="display:none;"
                onclick="ScanHelper.reviewBoxes()">🔍 Review boxes</button>
            <button type="button" id="scan-retry" class="btn btn-sm btn-secondary" hidden>Try again</button>
            <button type="button" id="scan-manual" class="btn btn-sm btn-secondary" hidden>Enter it by hand</button>
            <span role="status" id="scan-status" style="font-size:12px; color:var(--gray-600);"></span>
        </div>
        ${OcrCanvas.panelHtml()}`;
    },

    pick() {
        const input = $('#scan-file');
        if (input) input.click();
    },

    reviewBoxes() {
        if (this._lastResult && this._applyField) {
            OcrCanvas.open(this._lastResult, this._applyField, this._fieldTargets);
        }
    },

    async wire(applyCallback, applyField, fieldTargets) {
        this._scanGen++;
        this._intakeId = this._lastResult = null;
        this._applyField = applyField || null;
        this._fieldTargets = fieldTargets || null;
        const btn = $('#scan-btn');
        const input = $('#scan-file');
        if (!btn || !input) return;
        const s = await this.status();
        if (!s.available) {
            // The dialog may already have opened on Scan, its first control:
            // the status answers after openModal placed focus. A disabled
            // button cannot hold focus, which fell to the page, so Enter
            // Bill, Expense and Sales Receipt opened with focus nowhere on a
            // computer without Tesseract. Focus goes where the dialog would
            // have put it with Scan already disabled: the first field.
            const hadFocus = document.activeElement === btn;
            btn.disabled = true;
            if (hadFocus && typeof _modalLanding === 'function') focusFor(_modalLanding(), _byKeyboard());
            btn.title = "Tesseract OCR isn't installed — see Settings for install instructions.";
            const statusEl = $('#scan-status');
            if (statusEl) statusEl.textContent = "Scanning disabled — Tesseract isn't installed (see Settings).";
            return;
        }
        input.addEventListener('change', () => {
            const file = input.files[0];
            if (!file) return;
            this.scan(file, applyCallback);
            input.value = '';
        });
    },

    _scanGen: 0,

    async upload(file) {
        const fd = new FormData();
        fd.append('file', file);
        let resp;
        try { resp = await API.fetch('/api/ocr/receipt?queued=true', { method: 'POST', body: fd }); }
        catch (err) { throw new Error("SlowBooks Pro isn't responding (network error) — if this keeps happening, close and relaunch SlowBooks Pro."); }
        if (!resp.ok) throw new Error(await API.responseError(resp, 'Scan failed'));
        return resp.json();
    },

    states: { waiting: 'Waiting', scanning: 'Scanning', read: 'Ready', failed: 'Could not be read' },
    MAX_BATCH_FILES: 50,
    MAX_FILE_BYTES: 20 * 1024 * 1024,
    MAX_CONCURRENT_UPLOADS: 2,
    _uploadPaceMs: 2100,
    _ALLOWED_TYPES: new Set(['image/png', 'image/jpeg', 'image/webp', 'application/pdf']),
    _ALLOWED_EXTS: new Set(['.png', '.jpg', '.jpeg', '.webp', '.pdf']),
    _following: new Map(),
    _uploadQueue: [],
    _uploadsInFlight: 0,
    _nextUploadAt: 0,
    _localRows: [],
    _localSeq: 0,
    _items: [],
    _ttlHours: 24,
    _activeBatch: null,
    _panelOpen: false,

    // Sign-in and company changes reload the page. Stop even during the
    // interval between ending the session and leaving this document.
    signedIn() {
        return !API.sessionEnded && !$('#auth-overlay');
    },

    hasPendingUploads() {
        return this._uploadQueue.length > 0 || this._uploadsInFlight > 0;
    },

    reviewListVisible() {
        for (const el of document.querySelectorAll('[data-receipt-review]')) {
            if (!el.closest('[hidden]') && el.offsetParent !== null) return true;
        }
        return false;
    },

    syncItems(data) {
        if (!data) return;
        this._items = Array.isArray(data.items) ? data.items.map(r => ({ ...r })) : [];
        if (data.ttl_hours) this._ttlHours = data.ttl_hours;
    },

    openReview() {
        this._panelOpen = true;
        const panel = $('#expenses-receipt-review');
        if (panel) {
            panel.hidden = false;
            this.refreshLists();
            panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            const btn = panel.querySelector('[data-receipt-choose]');
            if (btn) btn.focus();
            return;
        }
        App.navigate('#/expenses');
    },

    _dropzoneHtml(idPrefix) {
        const inputId = `${idPrefix}-files`;
        return `<div class="receipt-dropzone" data-receipt-dropzone data-write role="button" tabindex="0"
            onclick="if (!event.target.closest('button')) ScanHelper._triggerPick('${inputId}')"
            onkeydown="if (event.key==='Enter'||event.key===' ') { event.preventDefault(); ScanHelper._triggerPick('${inputId}'); }"
            ondragover="ScanHelper._onDragOver(event, this)"
            ondragleave="ScanHelper._onDragLeave(event, this)"
            ondrop="ScanHelper._onDrop(event, this)">
            <div class="receipt-dropzone__row">
                <span>Drag a file here, or click to browse</span>
                <button type="button" class="btn btn-sm btn-secondary" data-receipt-choose onclick="ScanHelper._triggerPick('${inputId}')">Choose receipts</button>
            </div>
            <div class="receipt-dropzone__hint">PNG, JPEG, WebP, or PDF — up to 50 files at a time, 20 MB each</div>
            <div class="receipt-dropzone__disabled" data-receipt-disabled hidden>Scanning disabled — Tesseract isn't installed (see Settings).</div>
            <input type="file" id="${inputId}" multiple accept="image/png,image/jpeg,image/webp,application/pdf" style="display:none;"
                onchange="ScanHelper._onFilesPicked(this)">
        </div>`;
    },

    _triggerPick(inputId) {
        const input = document.getElementById(inputId);
        if (input && !input.disabled) input.click();
    },

    _onDragOver(e, el) {
        e.preventDefault();
        if (!el.classList.contains('is-disabled')) el.classList.add('dragover');
    },

    _onDragLeave(e, el) {
        if (!el.contains(e.relatedTarget)) el.classList.remove('dragover');
    },

    _onDrop(e, el) {
        e.preventDefault();
        el.classList.remove('dragover');
        if (el.classList.contains('is-disabled')) return;
        const files = e.dataTransfer && e.dataTransfer.files;
        if (files && files.length) this.uploadBatch(files);
    },

    _onFilesPicked(input) {
        const files = input.files ? Array.from(input.files) : [];
        input.value = '';
        if (files.length) this.uploadBatch(files);
    },

    async checkDropzones() {
        const zones = document.querySelectorAll('[data-receipt-dropzone]');
        if (!zones.length) return;
        const s = await this.status();
        for (const z of zones) {
            const off = !s.available;
            z.classList.toggle('is-disabled', off);
            const btn = z.querySelector('[data-receipt-choose]');
            const inp = z.querySelector('input[type="file"]');
            const msg = z.querySelector('[data-receipt-disabled]');
            if (btn) btn.disabled = off;
            if (inp) inp.disabled = off;
            if (msg) msg.hidden = !off;
        }
    },

    _progressText() {
        const b = this._activeBatch;
        if (!b || b.total < 2) return '';
        let text = `${b.done} of ${b.total} ready`;
        if (b.failed > 0) text += ` · ${b.failed} could not be read`;
        return text;
    },

    _listBodyHtml(compact) {
        const items = this._items || [];
        const local = this._localRows || [];
        const progress = this._progressText();
        const progressHtml = progress ? `<div class="receipt-batch-progress" role="status">${escapeHtml(progress)}</div>` : '';
        if (!items.length && !local.length) {
            return `${progressHtml}<div style="color:var(--gray-500);font-size:12px">Nothing waiting. Drop receipts here or choose files to scan.</div>`;
        }
        const localHtml = local.map(r => {
            if (r.state === 'uploading') {
                return `<li data-local-receipt="${r.localId}">${escapeHtml(r.filename)} <span role="status" style="color:var(--gray-500)">Uploading</span></li>`;
            }
            return `<li data-local-receipt="${r.localId}">${escapeHtml(r.filename)} <span role="status" style="color:var(--text-danger)">${escapeHtml(r.error)}</span>
                <button type="button" class="btn btn-sm btn-secondary" onclick="ScanHelper.dismissLocal(${r.localId})">Dismiss</button></li>`;
        });
        const serverHtml = items.map(r => {
            if (r.state === 'waiting' || r.state === 'scanning') this.follow(r);
            const label = r.merchant && r.state === 'read'
                ? `${escapeHtml(r.filename || r.intake_id)} — ${escapeHtml(r.merchant)}`
                : escapeHtml(r.filename || r.intake_id);
            return `<li data-receipt-id="${escapeHtml(r.intake_id)}"><span data-receipt-label>${label}</span>
                <span style="color:var(--gray-500)">(${r.expires_in_hours} h left)</span>
                ${this.actions(r.intake_id, r.state)}</li>`;
        });
        const count = items.length;
        const header = compact
            ? (count ? `<div class="card-value">${count}</div><div style="font-size:11px;color:var(--gray-500)">scanned, not yet on a document · they expire after ${this._ttlHours} h</div>` : '')
            : (count ? `<div style="font-size:11px;color:var(--gray-500);margin-bottom:4px">${count} scanned, not yet on a document · they expire after ${this._ttlHours} h</div>` : '');
        const footer = compact ? `<div style="font-size:11px;margin-top:4px"><a href="#/expenses">Enter Expenses →</a></div>` : '';
        return `${header}${progressHtml}
            <ul class="receipt-review-list">${localHtml.concat(serverHtml).join('')}</ul>${footer}`;
    },

    reviewCardHtml(d) {
        this.syncItems(d);
        setTimeout(() => this.checkDropzones(), 0);
        return `<div data-receipt-review="dashboard">
            ${this._dropzoneHtml('receipt-dash')}
            <div data-receipt-body>${this._listBodyHtml(true)}</div>
        </div>`;
    },

    reviewPanelHtml(d) {
        if (d) this.syncItems(d);
        setTimeout(() => this.checkDropzones(), 0);
        return `<div class="card receipt-review-panel" data-receipt-review="expenses" style="margin-bottom:14px;">
            <div class="card-header" style="display:flex;justify-content:space-between;align-items:center;">
                <span>Receipts to Review</span>
            </div>
            <div style="padding:12px;">
                ${this._dropzoneHtml('receipt-exp')}
                <div data-receipt-body>${this._listBodyHtml(false)}</div>
            </div>
        </div>`;
    },

    refreshLists() {
        for (const el of document.querySelectorAll('[data-receipt-review]')) {
            const body = el.querySelector('[data-receipt-body]');
            if (body) body.innerHTML = this._listBodyHtml(el.dataset.receiptReview === 'dashboard');
        }
    },

    _validateFile(file) {
        if (file.size > this.MAX_FILE_BYTES) {
            return 'Receipt scan is too large (limit 20 MB).';
        }
        const type = (file.type || '').toLowerCase();
        const name = file.name || '';
        const dot = name.lastIndexOf('.');
        const ext = dot >= 0 ? name.slice(dot).toLowerCase() : '';
        if (!this._ALLOWED_TYPES.has(type) || !this._ALLOWED_EXTS.has(ext)) {
            return `Receipt must be a PNG, JPEG, WebP image or PDF (got '${file.type || 'unknown'}').`;
        }
        return null;
    },

    uploadBatch(fileList) {
        let files = Array.from(fileList || []);
        if (!files.length) return;
        if (files.length > this.MAX_BATCH_FILES) {
            files = files.slice(0, this.MAX_BATCH_FILES);
            toast('You can add up to 50 receipts at a time. The first 50 were added.', 'info');
        }
        const valid = [];
        for (const file of files) {
            const err = this._validateFile(file);
            if (err) {
                this._localRows.unshift({ localId: ++this._localSeq, filename: file.name || 'receipt', state: 'rejected', error: err });
            } else {
                valid.push(file);
            }
        }
        const batch = valid.length >= 2 ? { total: valid.length, done: 0, failed: 0, notified: false } : null;
        if (batch) this._activeBatch = batch;
        for (const file of valid) {
            const row = { localId: ++this._localSeq, filename: file.name || 'receipt', state: 'uploading', file, batch };
            this._localRows.unshift(row);
            this._uploadQueue.push(row);
        }
        this.refreshLists();
        this._pumpUploads();
    },

    _pumpUploads() {
        while (this._uploadsInFlight < this.MAX_CONCURRENT_UPLOADS && this._uploadQueue.length > 0) {
            const row = this._uploadQueue.shift();
            this._uploadsInFlight++;
            this._sendQueuedRow(row).finally(() => {
                this._uploadsInFlight--;
                this._pumpUploads();
            });
        }
    },

    async _waitForUploadSlot() {
        const now = Date.now();
        const at = Math.max(now, this._nextUploadAt);
        this._nextUploadAt = at + this._uploadPaceMs;
        if (at > now) {
            await new Promise(resolve => setTimeout(resolve, at - now));
        }
    },

    async _uploadWithRetry(file) {
        let attempt = 0;
        while (this.signedIn()) {
            await this._waitForUploadSlot();
            if (!this.signedIn()) return null;
            const fd = new FormData();
            fd.append('file', file);
            let resp;
            try { resp = await API.fetch('/api/ocr/receipt?queued=true', { method: 'POST', body: fd }); }
            catch (err) { throw new Error("SlowBooks Pro isn't responding (network error) — if this keeps happening, close and relaunch SlowBooks Pro."); }
            if (resp.status === 429) {
                let detail = '';
                try {
                    const body = await resp.clone().json();
                    detail = body && body.detail ? String(body.detail) : '';
                } catch (_) { /* non-JSON 429 */ }
                if (detail === 'Too many receipts waiting. Try again later.') {
                    throw new Error(detail);
                }
                attempt++;
                const retryAfter = parseInt(resp.headers.get('Retry-After') || '', 10);
                const waitMs = retryAfter > 0 ? retryAfter * 1000 : Math.min(30000, 5000 * attempt);
                this._nextUploadAt = Math.max(this._nextUploadAt, Date.now() + waitMs);
                await new Promise(resolve => setTimeout(resolve, waitMs));
                continue;
            }
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Scan failed'));
            return resp.json();
        }
        return null;
    },

    async _sendQueuedRow(row) {
        try {
            const job = await this._uploadWithRetry(row.file);
            if (!job || !this.signedIn()) return;
            this._localRows = this._localRows.filter(r => r.localId !== row.localId);
            const item = {
                intake_id: job.intake_id,
                filename: row.filename,
                state: job.state || 'waiting',
                merchant: null,
                expires_in_hours: this._ttlHours,
            };
            this._items = [item, ...this._items.filter(r => r.intake_id !== job.intake_id)];
            const dash = window.DashboardPage?._data?.receipts_review;
            if (dash && Array.isArray(dash.items)) {
                dash.items = [item, ...dash.items.filter(r => r.intake_id !== job.intake_id)];
                dash.count = dash.items.length;
            }
            this.follow(job, false, () => false, null, row.batch);
            this.refreshLists();
        } catch (err) {
            row.state = 'rejected';
            row.error = err.message;
            if (row.batch) this._finishBatchItem(row.batch, false);
            this.refreshLists();
        }
    },

    _finishBatchItem(batch, ok) {
        if (!batch) return;
        if (ok) batch.done++;
        else batch.failed++;
        this.refreshLists();
        if (batch.done + batch.failed < batch.total || batch.notified) return;
        batch.notified = true;
        if (this.reviewListVisible()) return;
        let msg;
        let type = 'success';
        if (batch.failed === 0) {
            msg = `${batch.done} receipts are ready to review`;
        } else if (batch.done === 0) {
            msg = `${batch.failed} receipts could not be read`;
            type = 'error';
        } else {
            msg = `${batch.done} receipts are ready to review; ${batch.failed} could not be read`;
        }
        toastAction(msg, 'Review', () => this.openReview(), 8000, null, { type });
    },

    dismissLocal(localId) {
        this._localRows = this._localRows.filter(r => r.localId !== localId);
        this.refreshLists();
    },

    async retryFromList(id) {
        if (!this.signedIn()) return;
        try {
            const job = await API.post(`/ocr/intake/${id}/retry`);
            this.updateState(id, job.state || 'waiting');
            this.follow(job, false, () => false, null, null);
        } catch (err) { toast(err.message, 'error'); }
    },

    async discardFromList(id) {
        if (!this.signedIn()) return;
        if (!(await askConfirm('Discard this receipt scan? You will need to upload it again to scan it.', { danger: true }))) return;
        try {
            await API.del(`/ocr/intake/${id}`);
            this._removeItem(id);
            toast('Receipt scan discarded');
        } catch (err) { toast(err.message, 'error'); }
    },

    _removeItem(id) {
        this._items = this._items.filter(r => r.intake_id !== id);
        const dash = window.DashboardPage?._data?.receipts_review;
        if (dash && Array.isArray(dash.items)) {
            dash.items = dash.items.filter(r => r.intake_id !== id);
            dash.count = dash.items.length;
        }
        this.refreshLists();
    },

    async follow(job, bill = false, active = () => false, statusEl = null, batch = null) {
        const id = job.intake_id;
        if (this._following.has(id)) return;
        this._following.set(id, job.state);
        let deadline = null;
        try {
            while (job.state === 'waiting' || job.state === 'scanning') {
                const onForm = active();
                if (!onForm && deadline === null) deadline = Date.now() + 300000;
                if (!this.signedIn()) return;
                if (onForm) statusEl.textContent = this.states[job.state];
                await new Promise(resolve => setTimeout(resolve, onForm ? 1000 : 2000));
                if (!this.signedIn() || (deadline && Date.now() >= deadline)) return;
                try {
                    job = await API.get(`/ocr/intake/${id}`);
                } catch (err) {
                    if (err.status && err.status < 500) {
                        if (active()) throw err;
                        return;
                    }
                    if (active()) statusEl.textContent = err.message;
                    continue;
                }
                if (!this.signedIn()) return;
                this._following.set(id, job.state);
                this.updateState(id, job.state, job.result?.merchant?.value || null);
            }
            if (active()) return job;
            const failed = job.state === 'failed';
            if (batch) {
                this._finishBatchItem(batch, !failed);
                return;
            }
            const vendor = job.result?.merchant?.value;
            const message = failed ? 'Your receipt could not be read. Try again or enter it by hand.'
                : vendor ? `Your receipt from ${vendor} is ready` : 'Your receipt is ready';
            // toastAction writes textContent. Merchant text never becomes markup.
            toastAction(message, 'Open', () => this.open(id, bill), 8000, null,
                { type: failed ? 'error' : 'success' });
        } finally {
            this._following.delete(id);
        }
    },

    updateState(id, state, merchant = null) {
        const own = this._items.find(r => r.intake_id === id);
        if (own) {
            own.state = state;
            if (merchant) own.merchant = merchant;
        }
        const item = window.DashboardPage?._data?.receipts_review?.items?.find(r => r.intake_id === id);
        if (item) {
            item.state = state;
            if (merchant) item.merchant = merchant;
        }
        for (const row of document.querySelectorAll('[data-receipt-id]')) {
            if (row.dataset.receiptId !== id) continue;
            if (merchant && state === 'read') {
                const lbl = row.querySelector('[data-receipt-label]');
                const name = (own && own.filename) || (item && item.filename) || id;
                if (lbl) lbl.textContent = `${name} — ${merchant}`;
            }
            const st = row.querySelector('[role="status"]');
            if (st) st.textContent = this.states[state] || state;
            const actions = row.querySelector('[data-actions]');
            if (actions) actions.hidden = state !== 'read' && state !== 'failed';
            const retry = row.querySelector('[data-receipt-retry]');
            if (retry) retry.hidden = state !== 'failed';
        }
    },

    actions(id, state) {
        const safe = /^[a-f0-9]{32}$/.test(id);
        if (!safe || !state) return '';
        return `<span role="status">${this.states[state]}</span>
            <span data-actions data-write ${state === 'read' || state === 'failed' ? '' : 'hidden'}>
            <button type="button" class="btn btn-sm btn-secondary" onclick="ScanHelper.open('${id}', false)">Expense</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="ScanHelper.open('${id}', true)">Bill</button>
            <button type="button" class="btn btn-sm btn-secondary" data-receipt-retry ${state === 'failed' ? '' : 'hidden'} onclick="ScanHelper.retryFromList('${id}')">Try again</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="ScanHelper.discardFromList('${id}')">Discard</button></span>`;
    },

    async open(id, bill) {
        if (!this.signedIn()) return;
        try {
            const job = await API.get(`/ocr/intake/${id}`);
            if (!this.signedIn()) return;
            if (App.editingDialog()) {
                if (!(await askConfirm('Close this form and open the receipt?'))) return;
                closeModal();
            }
            const page = bill ? BillsPage : ExpensesPage;
            await page.showForm();
            await this.scan(null, page._applyScan, null, job);
        } catch (err) { toast(err.message, 'error'); }
    },

    async scan(file, applyCallback, retryId, saved) {
        const bill = !!$('#bill-form');
        const gen = ++this._scanGen;
        const btn = $('#scan-btn');
        const statusEl = $('#scan-status');
        const retry = $('#scan-retry');
        const manual = $('#scan-manual');
        const active = () => gen === this._scanGen && statusEl === $('#scan-status')
            && !$('#modal-overlay')?.classList.contains('hidden');
        this._intakeId = this._lastResult = null;
        if (btn) btn.disabled = true;
        if (retry) retry.disabled = true;
        if (manual) manual.disabled = true;
        const review = $('#scan-review-btn');
        if (review) review.style.display = 'none';
        if (statusEl) { statusEl.textContent = 'Waiting'; statusEl.style.color = 'var(--gray-600)'; }
        try {
            let job = saved || (retryId ? await API.post(`/ocr/intake/${retryId}/retry`) : await this.upload(file));
            retry.hidden = manual.hidden = true;
            if (!saved || job.state === 'waiting' || job.state === 'scanning') {
                job = await this.follow(job, bill, active, statusEl);
            }
            if (!job || !active()) return;
            if (job.state === 'failed') {
                statusEl.textContent = 'Could not be read';
                retry.hidden = manual.hidden = false;
                retry.onclick = () => this.scan(null, applyCallback, job.intake_id);
                manual.onclick = () => {
                    this._intakeId = job.intake_id;
                    retry.hidden = manual.hidden = true;
                    statusEl.textContent = '';
                    OcrCanvas.open(job, this._applyField, this._fieldTargets);
                };
                return;
            }
            const result = job.result;
            this._intakeId = result.intake_id || null;
            this._lastResult = result;
            applyCallback(result);
            const reviewBtn = $('#scan-review-btn');
            if (reviewBtn && result.intake_id) reviewBtn.style.display = 'inline-block';
            // Partial scans open the canvas automatically — the box-to-fix
            // moment is exactly when auto-parse fell short.
            if (result.partial && result.intake_id && this._applyField) {
                OcrCanvas.open(result, this._applyField, this._fieldTargets);
            }
            if (statusEl) {
                statusEl.textContent = this.summary(result);
                statusEl.style.color = result.partial ? 'var(--text-warning)' : 'var(--text-success)';
            }
        } catch (err) {
            if (statusEl) { statusEl.textContent = err.message; statusEl.style.color = 'var(--text-danger)'; }
        } finally {
            if (btn) btn.disabled = false;
            if (retry) retry.disabled = false;
            if (manual) manual.disabled = false;
        }
    },

    summary(result) {
        let msg = 'Scan complete — review before saving.';
        if (result.template_applied) {
            // v3 template memory: this merchant's saved layout filled the
            // amounts and the arithmetic checks out.
            msg = 'Saved layout for this merchant filled the fields — review before saving.';
        }
        if (result.partial && result.partial_reasons && result.partial_reasons.length) {
            msg = 'Partial: ' + result.partial_reasons.join('; ');
        }
        if (result.multi_page) msg += ' First page scanned.';
        return msg;
    },

    async attachAfterSave(entityType, entityId) {
        if (!this._intakeId) return;
        const intakeId = this._intakeId;
        try {
            await API.post(`/ocr/intake/${intakeId}/attach`, { entity_type: entityType, entity_id: entityId });
            this._intakeId = null;
            this._removeItem(intakeId);
        } catch (err) {
            // The document saved fine; only the evidence link failed. The
            // intake TTL reaps the file; the operator can attach manually.
            toast('Saved, but the scan image couldn\'t be attached — add it manually.', 'error');
        }
    },

    discard() {
        // Runs from the modal's Cancel button ahead of closeModal(): nothing
        // in here may throw or block, or the modal never closes.
        try { if (window.OcrCanvas) OcrCanvas.close(); } catch (_) { /* never block Cancel */ }
        this._scanGen++;
        this._lastResult = null;
        this._intakeId = null;
    },

    /**
     * Turn a boxed tax read into a percent for a tax-rate input, or explain
     * why it can't be one. `raw` is the region's raw text: a read that
     * carried a "%" IS the rate ("8.25%"). Otherwise value is an amount and
     * the rate is amount / subtotal — refused when the amount is as big as
     * the subtotal (the box caught the total, or several numbers) or the
     * rate lands past 50%, so one wrong drag can't write 1204.17% into the
     * form (VH308 lap, 2026-09-02). The percent keeps four places, as a
     * rate does: $88.75 on $1,000.00 is 8.875%, where 8.88% would save
     * $88.80 against the receipt's $88.75.
     * Returns { pct } or { error }.
     */
    taxPercent(value, subtotal, raw) {
        const text = String(raw || '');
        const num = parseFloat(String(value).replace(/[^0-9.]/g, ''));
        if (!(num > 0)) return { error: `Tax read "${value}" isn't a number — not applied.` };
        if (text.includes('%') || String(value).includes('%')) {
            if (num > 50) return { error: `Tax rate ${num}% is not plausible — not applied.` };
            return { pct: +num.toFixed(4) };
        }
        const sub = parseFloat(subtotal);
        if (!(sub > 0)) return { error: `Tax ${num.toFixed(2)} read, but there's no subtotal yet — read the Total or Subtotal first.` };
        if (num >= sub) {
            return { error: `Tax ${num.toFixed(2)} is at least the subtotal (${sub.toFixed(2)}) — not applied. Draw the box around just the tax amount.` };
        }
        const pct = (num / sub) * 100;
        if (pct > 50) return { error: `Tax ${num.toFixed(2)} on ${sub.toFixed(2)} would be ${pct.toFixed(2)}% — not applied. Draw the box around just the tax amount.` };
        return { pct: +pct.toFixed(4) };
    },
};

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('beforeunload', e => {
        if (!ScanHelper.hasPendingUploads()) return;
        e.preventDefault();
        e.returnValue = '';
    });
}
