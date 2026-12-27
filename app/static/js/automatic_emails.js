/**
 * Automatic Emails (#1680): what SlowBooks Pro emails customers in a run
 * (payment reminders, monthly statements, collection letters), on one page:
 * whether each is on, paused or off and why, its schedule, who gets it, and
 * a pause for the whole company. A pause changes no other setting and no
 * customer's own boxes. Nothing on these pages sends an email.
 *
 * #/automatic-emails lists the kinds; #/automatic-emails/statements (or
 * reminders, letters) lists who gets one. The other pages say a kind is
 * paused with noticeHtml() and besideBox(), read from the settings.
 */
const AutomaticEmails = {
    KINDS: {
        reminders: {
            label: 'Payment reminders',
            // where the kind's own settings are: an address, and the
            // Settings section to land on
            settings: { href: '#/settings', focus: 'settings-h-collections', words: 'Settings' },
        },
        statements: {
            label: 'Monthly statements',
            settings: { href: '#/collections', words: 'Collections' },
        },
        letters: {
            label: 'Collection letters',
            settings: { href: '#/reports/ar-aging', get words() { return T('A/R Aging'); } },
        },
    },
    kinds() { return Object.keys(AutomaticEmails.KINDS); },

    // ---- said on other pages ----------------------------------------------

    paused(kind, settings) {
        const s = settings || (typeof App !== 'undefined' && App.settings) || {};
        return String(s[`auto_email_pause_${kind}`] || '') === 'true';
    },

    noticeHtml(kind, settings) {
        if (!AutomaticEmails.paused(kind, settings)) return '';
        return `<div class="email-test-mode-notice" role="note" data-auto-email-paused="${kind}">${AutomaticEmails.KINDS[kind].label} are paused for the whole company. <a href="#/automatic-emails">Automatic Emails</a></div>`;
    },

    besideBox(kind, settings) {
        return AutomaticEmails.paused(kind, settings)
            ? ` <span data-auto-email-paused="${kind}" style="font-size:11px; color:var(--text-warning);">(paused for the whole company)</span>` : '';
    },

    // ---- the page ----------------------------------------------------------

    async render() {
        const data = await API.get('/automatic-emails');
        return `
            <div class="page-header">
                <h2>Automatic Emails ${hint(Terms.text('The emails SlowBooks Pro sends to every customer they apply to. Pausing one stops it for the whole company and changes nothing else: each customer keeps its boxes, and resuming puts it back as it was. An email you send to one customer yourself, such as an invoice or Remind now, is not held by a pause.'), 'Automatic Emails')}</h2>
                <a class="btn btn-secondary" href="#/settings" onclick="${AutomaticEmails._focus('settings-h-email-smtp')}">Email settings</a>
            </div>
            ${typeof EmailTestMode !== 'undefined' ? EmailTestMode.noticeHtml() : ''}
            <div id="auto-email-host">${AutomaticEmails._kindsHtml(data.kinds)}</div>`;
    },

    _kindsHtml(kinds) {
        return listViewHtml({
            id: 'auto-email-kinds',
            columns: ['Email', 'Status', 'Schedule', escapeHtml(T('Customers')), 'Last run', 'Next due', 'Actions'],
            items: kinds.map(k => ({ ...k, id: k.kind })),
            row: k => AutomaticEmails._kindRow(k),
        });
    },

    // Settings opens on this section (SettingsPage.scrollToFocus)
    _focus(id) {
        return `try { sessionStorage.setItem('settings_focus', '${id}'); } catch (e) {}`;
    },

    _stateHtml(k) {
        const [cls, word] = { on: ['applied', 'On'], paused: ['pending', 'Paused'] }[k.state] || ['cancelled', 'Off'];
        const why = k.why ? `<div style="font-size:11px; color:var(--text-muted);">${escapeHtml(k.why.charAt(0).toUpperCase() + k.why.slice(1))}</div>` : '';
        return `<span class="badge badge-${cls}">${word}</span>${why}`;
    },

    // "12", and under it how many a run made now would write to
    _countHtml(k) {
        const n = v => Number(v).toLocaleString('en-US');
        const some = k.applies_to
            ? `<div style="font-size:11px; color:var(--text-muted);">${n(k.ready)} would be sent now, ${n(k.left_out)} not</div>` : '';
        return `<a href="#/automatic-emails/${k.kind}" aria-label="${escapeHtml(`${k.label}: ${n(k.applies_to)}, see who gets them`)}">${n(k.applies_to)}</a>${some}`;
    },

    // The kind's own settings. With the area turned off under Features its
    // pages are hidden, so the link goes to the switch.
    _settingsLink(k) {
        const own = AutomaticEmails.KINDS[k.kind].settings;
        const to = k.feature_on === false && k.kind !== 'letters'
            ? { href: '#/settings', focus: 'settings-h-features', words: 'Features' } : own;
        return `<a class="btn btn-sm btn-secondary" href="${to.href}"${to.focus ? ` onclick="${AutomaticEmails._focus(to.focus)}"` : ''} aria-label="${escapeHtml(`${k.label}: ${to.words}`)}">${escapeHtml(to.words)}</a>`;
    },

    // the pause is an administrator's, as the settings beside it are
    _pauseButton(k) {
        return `<button type="button" class="btn btn-sm btn-secondary" id="auto-email-pause-${k.kind}" data-admin data-write aria-label="${escapeHtml(`${k.paused ? 'Resume' : 'Pause'} ${k.label.toLowerCase()}`)}" onclick="AutomaticEmails.setPaused('${k.kind}', ${k.paused ? 'false' : 'true'}, this)">${k.paused ? 'Resume' : 'Pause'}</button>`;
    },

    _kindRow(k) {
        const wrap = 'style="white-space:normal; min-width:150px;"';
        const next = k.next_due ? escapeHtml(formatDate(k.next_due))
            : (k.by_itself ? '—' : 'When someone sends them');
        return `<tr data-id="${k.kind}">
            <td><a href="#/automatic-emails/${k.kind}" data-row-open>${escapeHtml(k.label)}</a></td>
            <td ${wrap}>${AutomaticEmails._stateHtml(k)}</td>
            <td ${wrap}>${escapeHtml(k.schedule)}</td>
            <td>${AutomaticEmails._countHtml(k)}</td>
            <td>${k.last_ran ? escapeHtml(formatDate(k.last_ran)) : 'Never'}</td>
            <td style="white-space:normal;">${next}</td>
            <td class="actions">${AutomaticEmails._pauseButton(k)} ${AutomaticEmails._settingsLink(k)}</td>
        </tr>`;
    },

    async setPaused(kind, paused, btn) {
        if (btn) btn.disabled = true;
        try {
            const k = await API.put(`/automatic-emails/${kind}`, { paused });
            const next = !paused && k.next_due ? ` The next run is ${formatDate(k.next_due)}.` : '';
            toast(`${k.label} ${paused ? 'paused. None go out until they are resumed.' : `resumed.${next}`}`, 'success');
            // the pages that say a kind is paused read the shell's copy
            if (typeof App.refreshSettings === 'function') await App.refreshSettings('automatic-emails');
            if ($('#auto-email-host')) {
                const data = await API.get('/automatic-emails');
                const host = $('#auto-email-host');
                if (host) host.innerHTML = AutomaticEmails._kindsHtml(data.kinds);
            } else {
                await AutomaticEmails._reloadKind(kind);
            }
            // the button was drawn again: the keyboard stays on it
            $(`#auto-email-pause-${kind}`)?.focus();
        } catch (err) {
            if (btn) btn.disabled = false;
            toast(err.message, 'error');
        }
    },

    // ---- who gets one kind -------------------------------------------------

    _ticked: new Set(),   // the customers ticked on the statements list
    _items: [],

    async renderKind(kind) {
        if (!Object.prototype.hasOwnProperty.call(AutomaticEmails.KINDS, kind)) return '<p>Page not found</p>';
        delete _listSortState[`auto-email-${kind}`];
        AutomaticEmails._ticked.clear();
        const data = await API.get(`/automatic-emails/${kind}/customers`);
        setTimeout(() => AutomaticEmails._syncTicks(), 0);
        return `<div id="auto-email-who">${AutomaticEmails._whoHtml(data)}</div>`;
    },

    async _reloadKind(kind) {
        const data = await API.get(`/automatic-emails/${kind}/customers`);
        const box = $('#auto-email-who');
        if (!box) return;
        box.innerHTML = AutomaticEmails._whoHtml(data);
        AutomaticEmails._syncTicks();
    },

    _filter(kind) {
        const options = [['ready', 'Would be sent now'], ['left', 'On, not sent now']];
        if (kind === 'statements') options.push(['off', 'Monthly statement off']);
        else options[1][1] = 'Not sent now';
        return { id: 'auto-email-show', listId: `auto-email-${kind}`, key: 'show', options, label: 'Show', all: 'Everyone' };
    },

    _whoHtml({ kind: k, items }) {
        const kind = k.kind;
        const id = `auto-email-${kind}`;
        const filter = AutomaticEmails._filter(kind);
        const kept = _listSortState[id];
        AutomaticEmails._items = items.map(r => ({
            ...r, id: r.customer_id, show: r.will_send ? 'ready' : r.applies === false ? 'off' : 'left',
        }));
        const about = {
            reminders: Terms.text('Customers with an invoice that is overdue or has reached a reminder rule.'),
            statements: Terms.text('Every active customer, with the addresses a monthly statement goes to. Tick customers to turn their monthly statement on or off together. That sends nothing.'),
            letters: Terms.text('Customers with an invoice 30 days overdue or more: who a 30-day letter would go to today.'),
        }[kind];
        const none = { reminders: 'No invoices are overdue.', statements: 'No customers yet.', letters: 'No invoices are 30 days overdue.' }[kind];
        const head = `
            <div class="page-header page-header--filters">
                <h2>${escapeHtml(k.label)} ${hint(about, k.label)}</h2>
                ${items.length ? `<div class="page-header__filters">${_listFilterHtml(filter, (kept && kept.filterValue) || '')}</div>` : ''}
                <div class="btn-group">
                    <a class="btn btn-secondary" href="#/automatic-emails">All automatic emails</a>
                    ${AutomaticEmails._pauseButton(k)}
                    ${AutomaticEmails._settingsLink(k)}
                </div>
            </div>
            <div id="auto-email-state" style="margin:4px 0 8px; font-size:12px;">${AutomaticEmails._stateHtml(k)} <span>${escapeHtml(k.schedule)}</span></div>`;
        if (!items.length) return `${head}<div class="empty-state"><p>${escapeHtml(Terms.text(none))}</p></div>`;
        return `${head}${kind === 'statements' ? AutomaticEmails._bulkHtml() : ''}${listViewHtml({
            id, filter,
            columns: AutomaticEmails._whoColumns(kind),
            sort: { id, column: 'customer_name', direction: 'asc' },
            items: AutomaticEmails._items,
            row: r => AutomaticEmails._whoRow(kind, r),
            drawn: () => AutomaticEmails._syncTicks(),
        })}`;
    },

    _whoColumns(kind) {
        const cols = [
            { label: escapeHtml(T('Customer')), key: 'customer_name' },
            { label: 'Goes to', key: 'to' },
        ];
        if (kind === 'statements') {
            cols.unshift({ label: `<input type="checkbox" id="auto-email-all" data-write aria-label="${escapeHtml(Terms.text('Tick every customer in the list'))}" onchange="AutomaticEmails.tickAll(this.checked)">` });
            cols.push({ label: 'Monthly statement', key: 'monthly_statement' }, { label: 'Last sent', key: 'last_sent' });
        } else {
            cols.push({ label: escapeHtml(T('Invoices')), cls: 'amount', key: 'invoices' },
                { label: 'Days overdue', cls: 'amount', key: 'days_overdue' });
        }
        cols.push({ label: 'In a run now', key: 'show' });
        return cols;
    },

    _whoRow(kind, r) {
        const id = Number(r.customer_id);
        const name = escapeHtml(r.customer_name);
        const cc = (r.cc || []).length
            ? `<div style="font-size:11px; color:var(--text-muted);">CC ${escapeHtml(r.cc.join(', '))}</div>` : '';
        const says = r.will_send ? 'Would be sent'
            : `<span style="color:var(--text-muted);">Not sent: ${escapeHtml(r.reason || '')}</span>`;
        const tick = kind === 'statements'
            ? `<td><input type="checkbox" class="auto-email-tick" data-write data-customer="${id}"${AutomaticEmails._ticked.has(id) ? ' checked' : ''} aria-label="Tick ${name}" onchange="AutomaticEmails.tick(${id}, this.checked)"></td>` : '';
        const middle = kind === 'statements'
            ? `<td>${r.monthly_statement ? 'On' : 'Off'}</td><td>${r.last_sent ? escapeHtml(formatDate(r.last_sent)) : 'Never'}</td>`
            : `<td class="amount">${Number(r.invoices)}</td><td class="amount">${Math.max(0, Number(r.days_overdue))}</td>`;
        return `<tr data-id="${id}">${tick}
            <td><a href="#/customers/${id}">${name}</a></td>
            <td>${r.to ? escapeHtml(r.to) : '—'}${cc}</td>${middle}
            <td style="white-space:normal; min-width:150px;">${says}</td>
        </tr>`;
    },

    // ---- the monthly statement box, many at once ---------------------------

    _bulkHtml() {
        return `<div class="toolbar" role="group" aria-labelledby="auto-email-bulk-label" data-write>
            <span id="auto-email-bulk-label">${escapeHtml(Terms.text('For the ticked customers'))} (<span id="auto-email-count" aria-live="polite">none ticked</span>):</span>
            <button type="button" class="btn btn-sm btn-secondary" data-write data-auto-email-bulk onclick="AutomaticEmails.setStatements(true)">Turn monthly statement on</button>
            <button type="button" class="btn btn-sm btn-secondary" data-write data-auto-email-bulk onclick="AutomaticEmails.setStatements(false)">Turn monthly statement off</button>
        </div>`;
    },

    tick(id, on) {
        if (on) AutomaticEmails._ticked.add(id); else AutomaticEmails._ticked.delete(id);
        AutomaticEmails._syncTicks();
    },

    // the whole list as filtered, its other pages too
    tickAll(on) {
        AutomaticEmails._ticked.clear();
        if (on) ListView.rows('auto-email-statements').forEach(r => AutomaticEmails._ticked.add(r.id));
        $$('.auto-email-tick').forEach(box => { box.checked = on; });
        AutomaticEmails._syncTicks();
    },

    // Only rows in the list count: one the filter took away is unticked, so
    // the buttons never change a customer that is out of sight.
    _syncTicks() {
        const label = $('#auto-email-count');
        if (!label) return;
        const rows = ListView.rows('auto-email-statements');
        const inList = new Set(rows.map(r => r.id));
        [...AutomaticEmails._ticked].forEach(id => { if (!inList.has(id)) AutomaticEmails._ticked.delete(id); });
        const n = AutomaticEmails._ticked.size;
        label.textContent = n ? `${n.toLocaleString('en-US')} ticked` : 'none ticked';
        $$('[data-auto-email-bulk]').forEach(b => { b.disabled = !n; });
        const all = $('#auto-email-all');
        if (all) {
            all.checked = n > 0 && n === rows.length;
            all.indeterminate = n > 0 && n < rows.length;
        }
    },

    async setStatements(on) {
        const ids = [...AutomaticEmails._ticked];
        if (!ids.length) return;
        const who = n => `${n.toLocaleString('en-US')} ${T(n === 1 ? 'Customer' : 'Customers').toLowerCase()}`;
        const word = on ? 'on' : 'off';
        if (!(await askConfirm(`Turn the monthly statement ${word} for ${who(ids.length)}? No email is sent now.`))) return;
        try {
            const res = await API.post('/automatic-emails/statements/customers', { customer_ids: ids, monthly_statement: on });
            const same = ids.length - res.changed;
            toast(`Monthly statement turned ${word} for ${who(res.changed)}.${same ? ` ${same.toLocaleString('en-US')} already ${same === 1 ? 'was' : 'were'}.` : ''}`, 'success');
            AutomaticEmails._ticked.clear();
            await AutomaticEmails._reloadKind('statements');
        } catch (err) { toast(err.message, 'error'); }
    },
};
window.AutomaticEmails = AutomaticEmails;
