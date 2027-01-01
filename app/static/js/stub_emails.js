/**
 * Email pay stubs (#1950): from a processed pay run, each employee's stub
 * PDF, locked with a password, to the address on the employee's record.
 *
 *   Payroll -> a processed run -> Email stubs
 *
 * The dialog says, before anything is sent, who gets an email, which
 * password opens each file (the company's rule, or the employee's own
 * password), and who is left out and why. It never shows a password or a
 * digit of a Social Security number: the server forms the password and
 * answers with the rule's name only. An administrator's dialog, like the
 * rest of payroll. The server side is app/services/stub_emails.py.
 */
const StubEmails = {
    _run: null,
    _last: null,

    RULE_NAMES: { default: 'Name and last four', own: 'Own password' },

    async open(runId, last = null) {
        let view;
        try { view = await API.get(`/payroll/${runId}/stub-emails`); }
        catch (err) { toast(err.message, 'error'); return; }
        StubEmails._run = view;
        StubEmails._last = last;
        openModal(`Email pay stubs: pay date ${formatDate(view.pay_date)}`, StubEmails._html(view, last), { wide: true });
    },

    // What happened to a stub, or what Send now would do with it.
    _statusWords(item) {
        if (item.status === 'sent') {
            return `Sent ${item.sent_at ? formatDateTime(item.sent_at) : ''}${item.sent_to ? ` to ${item.sent_to}` : ''}`.trim();
        }
        if (item.status === 'sending') return 'Being sent now';
        if (item.reason) return `Left out: ${item.reason}`;
        if (item.status === 'failed') return `Not sent: ${item.error || 'the email failed.'} Send now tries again.`;
        return 'Will be sent';
    },

    _summaryWords(res) {
        const parts = [];
        const say = (n, word) => { if (n) parts.push(`${n} ${word}`); };
        say(res.sent, 'sent');
        say(res.failed, 'failed');
        say(res.skipped, 'left out');
        say(res.already_sent, 'already sent');
        say(res.taken, 'being sent by another window');
        say(res.held, 'held');
        let words = parts.length ? `${parts.join(', ')}.` : 'Nothing to send.';
        if (res.stopped) words += ` ${res.stopped}`;
        if (res.test_mode_note) words += ` ${res.test_mode_note}`;
        return words;
    },

    _html(view, last) {
        const items = view.items || [];
        const toSend = items.filter(i => i.will_send).length;
        const rows = items.map(i => `
            <tr>
                <td>${escapeHtml(i.employee_name)}</td>
                <td>${escapeHtml(i.to || '—')}</td>
                <td>${escapeHtml(StubEmails.RULE_NAMES[i.password_rule] || i.password_rule || '')}</td>
                <td>${escapeHtml(StubEmails._statusWords(i))}</td>
                <td class="actions">${i.already_sent ? `<button type="button" class="btn btn-sm btn-secondary" aria-label="${escapeHtml(`Send again — ${i.employee_name}`)}" onclick="StubEmails.sendAgain(${Number(i.stub_id)})">Send again</button>` : ''}</td>
            </tr>`).join('');
        const sched = view.schedule;
        const waiting = sched && (sched.status === 'scheduled' || sched.status === 'sending');
        const schedNote = !sched ? ''
            : waiting ? `Scheduled for ${formatDate(sched.send_on)}.`
            : sched.status === 'done' ? `The scheduled send ran: ${sched.note || ''}`
            : `The scheduled send for ${formatDate(sched.send_on)} did not run. ${sched.note || ''}`;
        const blocked = view.paused
            ? 'Pay stub emails are paused under Settings → Payroll and checks → Pay Stub Emails. Nothing is sent until they are resumed.'
            : !view.email_set_up ? 'Outgoing email is not set up yet. Set it up under Settings → Email, then come back.'
            : !view.processed ? 'Only a processed pay run can be emailed.' : '';
        const can = !blocked;
        return `
            ${last ? `<div class="card" role="status" style="padding:10px 12px;margin:0 0 8px"><p style="margin:0"><strong>${escapeHtml(StubEmails._summaryWords(last))}</strong></p></div>` : ''}
            ${blocked ? `<div class="card note--caution" role="note" style="padding:10px 12px;margin:0 0 8px"><p style="margin:0">${escapeHtml(blocked)}</p></div>` : ''}
            <p style="font-size:12px;margin:0 0 4px;">Each employee gets their own pay stub as a PDF that opens only with a password. <strong>The password:</strong> ${escapeHtml(view.rules.default)} ${escapeHtml(view.rules.default_details)}</p>
            <p style="font-size:12px;margin:0 0 8px;">An employee whose record has a password set for them uses that one instead. The Password column says which applies to each employee. The email says how the password is formed, never the password itself.</p>
            <div class="table-container table-container--scroll"><table>
                <thead><tr><th scope="col">Employee</th><th scope="col">Email</th><th scope="col">Password</th><th scope="col">Status</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead>
                <tbody>${rows}</tbody>
            </table></div>
            <div id="stub-email-error" role="alert" style="color:var(--danger);font-size:12px;margin-top:8px;"></div>
            <div class="form-grid" style="margin-top:8px;">
                <div class="form-group"><label for="stub-email-day">Send on a day instead</label>
                    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                        <input id="stub-email-day" type="date" value="${escapeHtml((waiting && sched.send_on) || view.default_send_on)}" ${can ? '' : 'disabled'}>
                        <button type="button" class="btn btn-secondary" ${can ? '' : 'disabled'} onclick="StubEmails.schedule()">${waiting ? 'Change the day' : 'Schedule'}</button>
                        ${waiting ? '<button type="button" class="btn btn-secondary" onclick="StubEmails.cancelSchedule()">Cancel the scheduled send</button>' : ''}
                    </div>
                    <small id="stub-email-day-hint" style="color:var(--gray-400);">${escapeHtml(schedNote ? schedNote + ' ' : '')}The day offered is ${view.days_before === 0 ? 'the pay date' : view.days_before === 1 ? 'the day before the pay date' : `${view.days_before} days before the pay date`} (Settings → Payroll and checks → Pay Stub Emails). SlowBooks Pro sends on that day while it is open; if it is closed that day, it sends when it is next opened.</small></div>
            </div>
            <div class="form-actions">
                <button type="button" class="btn btn-primary" id="stub-email-send" ${can && toSend ? '' : 'disabled'} onclick="StubEmails.send()">Send now${toSend ? ` (${toSend})` : ''}</button>
                <button type="button" class="btn btn-secondary" onclick="PayrollPage.view(${Number(view.pay_run_id)})">Back to the pay run</button>
                <button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>`;
    },

    _fail(err) {
        const box = document.getElementById('stub-email-error');
        if (box) box.textContent = err.message || 'That did not work.';
        toast(err.message, 'error');
    },

    async _post(body, button) {
        const run = StubEmails._run;
        if (!run) return;
        if (button) button.disabled = true;
        try {
            const res = await API.post(`/payroll/${run.pay_run_id}/stub-emails/send`, body);
            toast(StubEmails._summaryWords(res), res.failed || res.stopped ? 'warning' : 'success');
            await StubEmails.open(run.pay_run_id, res);
        } catch (err) {
            if (button) button.disabled = false;
            StubEmails._fail(err);
        }
    },

    // Pressed twice, the second press finds the button off; and the server
    // sends nobody the same stub twice in any case.
    send() {
        return StubEmails._post({}, document.getElementById('stub-email-send'));
    },

    async sendAgain(stubId) {
        const run = StubEmails._run;
        const item = run && (run.items || []).find(i => i.stub_id === stubId);
        if (!item) return;
        const ok = await askConfirm(`Send ${item.employee_name} this pay stub again? It was already sent${item.sent_to ? ` to ${item.sent_to}` : ''}.`);
        if (!ok) return;
        return StubEmails._post({ again: true, stub_ids: [stubId] }, null);
    },

    async schedule() {
        const run = StubEmails._run;
        const day = (document.getElementById('stub-email-day') || {}).value;
        if (!run) return;
        try {
            const res = await API.put(`/payroll/${run.pay_run_id}/stub-emails/schedule`, { send_on: day || null });
            toast(`Pay stubs scheduled for ${formatDate(res.schedule.send_on)}`);
            await StubEmails.open(run.pay_run_id);
        } catch (err) { StubEmails._fail(err); }
    },

    async cancelSchedule() {
        const run = StubEmails._run;
        if (!run) return;
        try {
            await API.del(`/payroll/${run.pay_run_id}/stub-emails/schedule`);
            toast('The scheduled send is canceled');
            await StubEmails.open(run.pay_run_id);
        } catch (err) { StubEmails._fail(err); }
    },

    // The Payroll page's line about sends that wait, did not run, or left
    // someone out. Blank when there is nothing to say, or on any error.
    async pageNote() {
        let seen;
        try { seen = await API.get('/payroll/stub-emails'); } catch (err) { return ''; }
        const lines = [];
        if (seen.paused) lines.push('Pay stub emails are paused (Settings → Payroll and checks → Pay Stub Emails).');
        for (const s of seen.scheduled || []) {
            const open = `<a href="#" onclick="StubEmails.open(${Number(s.pay_run_id)});return false;">Open</a>`;
            if (s.status === 'missed') lines.push(`A scheduled pay stub email for ${escapeHtml(formatDate(s.send_on))} did not run. ${escapeHtml(s.note || '')} ${open}`);
            else lines.push(`Pay stubs are scheduled to be emailed on ${escapeHtml(formatDate(s.send_on))}. ${open}`);
        }
        for (const u of seen.unsent || []) {
            lines.push(`${u.count === 1 ? '1 pay stub was' : `${u.count} pay stubs were`} not emailed on a pay run. <a href="#" onclick="StubEmails.open(${Number(u.pay_run_id)});return false;">See who</a>`);
        }
        if (!lines.length) return '';
        return `<div class="card" role="note" id="stub-email-note" style="padding:8px 12px;margin:0 0 12px;font-size:12px;">${lines.map(l => `<p style="margin:0">${l}</p>`).join('')}</div>`;
    },

    // Once per browser tab session, for an administrator: send the pay
    // stubs whose scheduled day has come. The app looks on its own every few
    // minutes for the company it was started for; this covers a company
    // opened beside it, and the moment after sign-in. Quiet on any error.
    checkDue() {
        if (typeof App === 'undefined' || !App.isAdmin() || !App.featureOn('payroll')) return;
        const KEY = 'sb_stub_emails_checked';
        try { if (sessionStorage.getItem(KEY)) return; } catch (e) { return; }
        const done = () => { try { sessionStorage.setItem(KEY, '1'); } catch (e) { /* no storage */ } };
        API.post('/payroll/stub-emails/run-due').then(res => {
            done();
            const sent = ((res && res.runs) || []).reduce((n, r) => n + (r.sent || 0), 0);
            if (sent > 0) toast(`Emailed ${sent} scheduled pay stub${sent === 1 ? '' : 's'}`);
        }).catch(err => { if (err && err.status !== 401) done(); });
    },
};
