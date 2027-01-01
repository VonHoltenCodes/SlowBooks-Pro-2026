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
 *   4. Leaving the form hands the scan to the corner message. The upload stays for 24 hours.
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
    _following: new Map(),

    // Sign-in and company changes reload the page. Stop even during the
    // interval between ending the session and leaving this document.
    signedIn() {
        return !API.sessionEnded && !$('#auth-overlay');
    },

    async follow(job, bill = false, active = () => false, statusEl = null) {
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
                this.updateState(id, job.state);
            }
            if (active()) return job;
            const vendor = job.result?.merchant?.value;
            const failed = job.state === 'failed';
            const message = failed ? 'Your receipt could not be read. Try again or enter it by hand.'
                : vendor ? `Your receipt from ${vendor} is ready` : 'Your receipt is ready';
            // toastAction writes textContent. Merchant text never becomes markup.
            toastAction(message, 'Open', () => this.open(id, bill), 8000, null,
                { type: failed ? 'error' : 'success' });
        } finally {
            this._following.delete(id);
        }
    },

    updateState(id, state) {
        const item = window.DashboardPage?._data?.receipts_review?.items?.find(r => r.intake_id === id);
        if (item) item.state = state;
        for (const row of document.querySelectorAll('[data-receipt-id]')) {
            if (row.dataset.receiptId !== id) continue;
            row.querySelector('[role="status"]').textContent = this.states[state];
            row.querySelector('[data-actions]').hidden = state !== 'read' && state !== 'failed';
        }
    },

    actions(id, state) {
        const safe = /^[a-f0-9]{32}$/.test(id);
        if (!safe || !state) return '';
        return `<span role="status">${this.states[state]}</span>
            <span data-actions data-write ${state === 'read' || state === 'failed' ? '' : 'hidden'}>
            <button type="button" class="btn btn-sm btn-secondary" onclick="ScanHelper.open('${id}', false)">Expense</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="ScanHelper.open('${id}', true)">Bill</button></span>`;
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
