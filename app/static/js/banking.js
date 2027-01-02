/**
 * Banking — the register is the ledger account (issue #114).
 *
 * A bank or credit-card account is a chart account flagged as such; its
 * register is the ledger's lines with a running balance; a register entry
 * posts; statement lines from a feed or a file wait in "To review" until
 * they are matched to a posting or added as one; reconciliation ticks
 * ledger lines; a card is paid with a transfer.
 *
 * Sign rule, once: an amount > 0 goes INTO the account (a deposit, a card
 * payment), < 0 comes OUT (a payment, a card charge).
 */
const BankingPage = {
    _kindLabel(kind) { return kind === 'credit_card' ? 'Credit card' : 'Bank'; },

    // Every banking page is a route of its own: #/banking, and a register
    // at #/banking/<account id>. App.navigate renders without touching the
    // address bar, so the register used to keep #/banking and a refresh
    // lost it (exploratory 2.17.3, W-L6). Moving the hash renders through
    // the hashchange listener; the same hash re-renders in place.
    // Go to a page and resolve once it is drawn: App.navigate renders the
    // page and keeps the address (pushState, no hashchange), so a caller
    // that awaits this can touch the new page. Setting location.hash and
    // returning nothing let postQuickEntry focus the old row's Payee a
    // moment before the redraw replaced it (2.23.5 round 3, W-17 / NEW-146).
    go(hash) {
        return App.navigate(hash);
    },
    _cols(kind) { return kind === 'credit_card' ? ['Charge', 'Payment'] : ['Payment', 'Deposit']; },

    // ------------------------------------------------------------------
    // Overview
    // ------------------------------------------------------------------
    async render() {
        const [rows, feed, feeds, mercury, ledgersync] = await Promise.all([
            API.get('/banking/overview'),
            API.get('/simplefin/status'),
            API.get('/banking/accounts'),
            API.get('/mercury/status'),
            API.get('/ledgersync/status'),
        ]);
        let html = `
            <div class="page-header">
                <h2>Bank Accounts</h2>
                <div class="btn-group">
                    <button class="btn btn-secondary" onclick="BankingPage.showTransfers()">Transfer History…</button>
                    <button class="btn btn-secondary" onclick="BankingPage.showTransferForm()">New Transfer</button>
                    <button class="btn btn-primary" onclick="BankingPage.showAccountForm()">+ New Bank Account</button>
                </div>
            </div>`;
        html += BankingPage._legacyBanners(rows);
        if (rows.length === 0) {
            html += `<div class="empty-state"><p>No bank or credit-card accounts yet. Add one, or flag an existing chart account as a bank account.</p></div>`;
        } else {
            // The overview (#1322): every bank and card account in a row of
            // its own, with its balance, when it was last reconciled and how
            // many statement lines wait for review, each fact always there
            // ("Never", "0") so a row reads the same for every account.
            // Each row is a link to the account's register (the cards were
            // a click alone: neither the keyboard nor a screen reader could
            // open one), named by the account, the rest of the row its
            // description; Enter or Space opens it, and Back comes back to
            // it (its key, noted on its click: ReportsPage._leaveFrom).
            html += `<div class="bank-overview" id="bank-overview">`;
            for (const a of rows) {
                const owed = a.bank_kind === 'credit_card';
                const id = `bank-card-${a.account_id}`;
                html += `<a class="card card-link" href="#/banking/${a.account_id}" data-row-key="bank:${a.account_id}"
                    aria-label="${escapeHtml(a.name)}" aria-describedby="${id}-kind ${id}-value ${id}-reconciled ${id}-review ${id}-feed"
                    onclick="ReportsPage._leaveFrom(this)" onkeydown="ReportsPage._cardKey(event)">
                    <div class="bank-overview-account">
                        <div class="card-header">${escapeHtml(a.name)} <span id="${id}-kind" style="font-size:10px; color:var(--gray-400);">${accountLabel(a, '', '') ? accountLabel(a, '', '') + ' · ' : ''}${BankingPage._kindLabel(a.bank_kind)}</span></div>
                        <div id="${id}-feed" style="font-size:12px; color:var(--gray-400);">
                            ${a.feed ? BankingPage._bankDetails(a) : 'No bank feed'}
                        </div>
                    </div>
                    <div class="bank-overview-fact">
                        <div class="bank-overview-label">Balance</div>
                        <div class="card-value" id="${id}-value">${formatCurrency(a.balance)}${owed ? ' <span style="font-size:11px; color:var(--gray-500);">owed</span>' : ''}</div>
                    </div>
                    <div class="bank-overview-fact" id="${id}-reconciled">
                        <div class="bank-overview-label">Last reconciled</div>
                        <div class="bank-overview-value">${a.last_reconciled ? formatDate(a.last_reconciled) : 'Never'}</div>
                    </div>
                    <div class="bank-overview-fact" id="${id}-review">
                        <div class="bank-overview-label">To review</div>
                        <div class="bank-overview-value"${a.to_review ? ' style="color:var(--text-warning); font-weight:700;"' : ''}>${Number(a.to_review) || 0}</div>
                    </div>
                </a>`;
            }
            html += `</div>`;
        }
        html += BankingPage._feedCards(feed, mercury, feeds, rows, ledgersync);
        return html;
    },

    // An account's bank details on its row: the name typed for its statement,
    // the bank and the last four digits. The bank's name used to take the
    // place of the name typed, which was then shown nowhere (#1708). A name
    // that only repeats the account's or the bank's is left out.
    _bankDetails(a) {
        const { name, bank_name: bank, last_four: last } = a.feed;
        const typed = name && !(bank && (name === bank || name === a.name)) ? name : '';
        return [typed, bank].filter(Boolean).map(escapeHtml).join(' · ') + (last ? ` ****${escapeHtml(last)}` : '');
    },

    // ------------------------------------------------------------------
    // The bank feeds on Banking (#1322): what is done with a connected feed
    // day to day (sync, older history, the balances Mercury sends). The
    // connection itself, and where each feed imports, are set up in
    // Settings, Connections, Bank Feeds (_renderLedgersyncSection,
    // _renderFeedSection and _renderMercurySection, drawn there by
    // SettingsPage.loadBankFeeds);
    // each card here links to it.
    // ------------------------------------------------------------------
    // The link to the setup: Settings opens on its Bank Feeds section (the
    // settings_focus hand-off, SettingsPage.scrollToFocus).
    _feedSetupLink() {
        return `<a href="#/settings" class="btn btn-secondary" data-feed-setup-link
            onclick="try { sessionStorage.setItem('settings_focus', 'settings-h-bank-feeds'); } catch (e) {}">Bank feed setup</a>`;
    },

    // What differs between the feeds in the code they share, one entry a
    // feed: the class and the data attribute of its "Imports into" boxes,
    // whether it takes credit cards, and how its mapping is saved.
    _FEEDS: {
        ledgersync: {
            cls: 'ledgersync-map', attr: 'data-ledgersync-id', key: 'ledgersyncId', cards: true,
            save: ({ mapping, ledger_mapping }) => API.post('/ledgersync/map', { mapping, ledger_mapping }),
        },
        // which bank account a LedgerSync statements-and-images account
        // belongs to: the same boxes, saved by a route of their own
        ledgersyncDocs: {
            cls: 'ledgersync-docs-map', attr: 'data-ledgersync-docs-id', key: 'ledgersyncDocsId', cards: false,
            save: ({ mapping, ledger_mapping }) => API.post('/ledgersync/documents/link', { mapping, ledger_mapping }),
        },
        simplefin: {
            cls: 'simplefin-map', attr: 'data-sfid', key: 'sfid', cards: true,
            save: ({ mapping, ledger_mapping }) => {
                const reversed = [...document.querySelectorAll('.simplefin-reverse')]
                    .filter(box => box.checked).map(box => box.dataset.sfid);
                return API.post('/simplefin/map', { mapping, ledger_mapping, reversed });
            },
        },
        mercury: {
            cls: 'mercury-map', attr: 'data-mercury-id', key: 'mercuryId', cards: false,
            save: ({ mapping, ledger_mapping }) => API.post('/mercury/map', { mapping, ledger_mapping }),
        },
    },
    // The feed a mapping control belongs to; a Reverse signs tick is SimpleFIN's.
    _feedOf(el) {
        return Object.keys(BankingPage._FEEDS)
            .find(s => el.classList.contains(BankingPage._FEEDS[s].cls)) || 'simplefin';
    },

    _feedCards(feed, mercury, feeds, rows, ledgersync = { connected: false }) {
        clearTimeout(BankingPage._mercuryBalanceTimer);
        if (!feed.connected && !mercury.connected && !ledgersync.connected) {
            return `<div class="card" id="bank-feeds-none" style="margin-top:16px;">
                <div class="card-header">Bank Feeds</div>
                <p style="font-size:12px; margin-bottom:8px;">No bank feed is connected. A feed brings your bank's transactions
                    into each account's <em>To review</em> list. An administrator connects one in Settings, under Connections.</p>
                <div class="form-actions">${BankingPage._feedSetupLink()}</div>
            </div>`;
        }
        return (ledgersync.connected ? BankingPage._ledgersyncCard(ledgersync, feeds, rows) : '')
            + (feed.connected ? BankingPage._simplefinCard(feed, feeds, rows) : '')
            + (mercury.connected ? BankingPage._mercuryCard(mercury, feeds, rows) : '');
    },

    // A sentence for a connected feed none of whose accounts imports yet.
    _nothingMapped(accountMap) {
        return Object.keys(accountMap || {}).length ? ''
            : `<p class="feed-unmapped" style="font-size:12px; margin:8px 0;">No account of this feed imports yet, so a sync has nothing to bring in. Choose where each one lands in Bank feed setup.</p>`;
    },

    _simplefinCard(feed, feeds, rows) {
        const marks = BankingPage._FEED_MARKS;
        const tableRows = feed.accounts.map(a => `<tr class="simplefin-row" data-sfid="${escapeHtml(a.id)}" data-state="${escapeHtml(a.state || '')}">
                <td>${escapeHtml(a.name)}<div style="font-size:10px; color:var(--gray-400);">${escapeHtml(a.org || '')}</div>${marks[a.state] ? `<div>${marks[a.state]}</div>` : ''}</td>
                <td class="amount">${a.gone ? '—' : `${escapeHtml(a.balance)} ${escapeHtml(a.currency)}`}</td>
                <td>${BankingPage._importCell('simplefin', a.id, a.name, rows, feeds, feed.account_map[a.id], ['bank', 'credit_card'], true)}</td>
            </tr>`).join('');
        return `<div class="card" id="bank-feed-simplefin" style="margin-top:16px;">
            <div class="card-header">Bank Feeds (SimpleFIN) ${hint(`<em>Sync Now</em> brings in what your bank has posted since the last sync:
                duplicates are skipped, bank rules suggest categories, and matches to postings you already made are found.
                Everything else waits in the account's <em>To review</em> list.
                The first sync brings in about the last three months; <em>Fetch older history</em> reaches
                back as far as your SimpleFIN provider keeps.`, 'Bank Feeds (SimpleFIN)')}</div>
            <p style="font-size:12px; margin-bottom:8px;">${feed.last_sync ? `Last sync: ${escapeHtml(formatDateTime(feed.last_sync))}` : 'Not synced yet.'}</p>
            <p class="form-hint hidden" data-admin-note>${BankingPage._onlyAdminMaps(feed.account_map)}</p>
            <div class="table-container"><table>
                <thead><tr><th scope="col">Bank feed</th><th scope="col" class="amount">Balance</th><th scope="col">Imports into</th></tr></thead>
                <tbody>${tableRows}</tbody>
            </table></div>
            ${BankingPage._nothingMapped(feed.account_map)}
            <div class="form-actions" style="margin-top:12px;">
                <button class="btn btn-primary" onclick="BankingPage.syncSimpleFIN()">Sync Now</button>
                <button class="btn btn-secondary" onclick="BankingPage.showSimpleFINHistory()">Fetch older history…</button>
                ${BankingPage._feedSetupLink()}
            </div>
        </div>`;
    },

    _mercuryCard(feed, feeds, rows) {
        const tableRows = feed.accounts.map(a => `<tr data-mercury-account="${escapeHtml(a.id)}">
            <td>${escapeHtml(a.name)} ${a.last_four ? '••••' + escapeHtml(a.last_four) : ''}</td>
            <td class="amount mercury-current">${escapeHtml(a.balance)} USD</td>
            <td class="amount mercury-available">${escapeHtml(a.available_balance)} USD</td>
            <td class="amount mercury-inflight">${a.in_flight_balance === undefined ? '—' : escapeHtml(a.in_flight_balance) + ' USD'}</td>
            <td>${BankingPage._importCell('mercury', a.id, a.name, rows, feeds, feed.account_map[a.id], ['bank'], true)}</td></tr>`).join('');
        BankingPage._mercuryBalanceTimer = setTimeout(() => BankingPage.pollMercuryBalances(), 15000);
        // #977: the card's teaching behind one tortoise on its heading, a list
        return `<div class="card" id="bank-feed-mercury" style="margin-top:16px;"><div class="card-header">Bank Feed (Mercury) ${hintList('Bank Feed (Mercury)', [
            { text: `Sync posted deposits and withdrawals into <em>To review</em>.
            Match them to payments already recorded, or review and add them to your books.
            Syncing does not mark invoices paid.` },
            { name: 'Import transactions posted since', id: 'mercury-since-help', text: `Each sync checks this date range again and skips transactions already imported.
                    Choose an earlier date to bring in more history. Use one feed source per bank account to avoid duplicates from other imports.` },
            { name: 'Balances', text: `The balances above refresh every 15 seconds while Bank Accounts is open. These updates do not post ledger entries.` },
        ])}</div>
            <p class="form-hint hidden" data-admin-note>${BankingPage._onlyAdminMaps(feed.account_map)}</p>
            <p>${feed.last_sync ? 'Last successful sync: ' + escapeHtml(formatDateTime(feed.last_sync)) : 'Not synced yet.'}</p>
            <div class="table-container"><table id="mercury-balances">
                <thead><tr><th scope="col">Mercury account</th><th scope="col" class="amount">Current balance</th><th scope="col" class="amount">Available</th><th scope="col" class="amount">Incoming transfers</th><th scope="col">Imports into</th></tr></thead>
                <tbody>${tableRows}</tbody>
            </table></div>
            <p id="mercury-balance-status" aria-live="polite">${escapeHtml(BankingPage._mercuryBalanceStatus(feed))}</p>
            ${BankingPage._nothingMapped(feed.account_map)}
            <form onsubmit="BankingPage.syncMercury(event)" data-write>
                <div class="form-group" style="margin-top:12px;">
                    <label for="mercury-since">Import transactions posted since</label>
                    <input type="date" id="mercury-since" value="${escapeHtml(feed.since)}" max="${todayISO()}" required aria-describedby="mercury-since-help">
                </div>
                <div class="form-actions">
                    <button type="submit" class="btn btn-primary">Sync Mercury</button>
                    <button type="button" class="btn btn-secondary" onclick="BankingPage.refreshMercury(this)">Refresh accounts</button>
                </div>
            </form>
            <div class="form-actions" style="margin-top:12px;">${BankingPage._feedSetupLink()}</div>
        </div>`;
    },

    // ------------------------------------------------------------------
    // Bank feed setup (#1322): the connection and where each feed imports,
    // drawn in Settings, Connections, Bank Feeds. A choice of account (or
    // of Reverse signs) is saved as it is made (feedMapChanged; one made
    // with the arrow keys, once the keyboard settles: feedMapKey): Sync, on
    // Banking, imports through the mapping saved here.
    // ------------------------------------------------------------------
    // Whether the setup is the page in view (Settings), and what follows a
    // change to a connection or a mapping: the setup drawn again where it
    // is, or Banking for a change made from there.
    _inFeedSetup() { return !!document.getElementById('bank-feed-setup'); },
    _feedsChanged() {
        if (BankingPage._inFeedSetup() && typeof SettingsPage !== 'undefined') return SettingsPage.loadBankFeeds();
        return BankingPage.go('#/banking');
    },

    // A mapping box or a Reverse signs tick changed: the whole mapping is
    // saved as the page now has it (the map routes replace it), the setup
    // is drawn again from what the server kept, and focus goes back to the
    // control that changed. A refusal (two feeds into one account, #819) is
    // said, and the redraw shows the mapping as it still is.
    // `left`: the save was made as the keyboard left the box (feedMapLeft),
    // so focus stays where the keyboard went, on the same control of the
    // setup drawn again.
    async feedMapChanged(el, left = false) {
        const source = BankingPage._feedOf(el);
        const { cls: mapCls, key: idKey } = BankingPage._FEEDS[source];
        const cls = el.classList.contains(mapCls) ? mapCls : 'simplefin-reverse';
        const key = el.dataset[idKey];
        el._unsaved = false;
        try {
            await BankingPage._saveFeedMap(source);
            toast('Mapping saved');
        } catch (err) { toast(err.message, 'error'); }
        // the page was left while the mapping saved: it stays where it went
        const box = document.getElementById('bank-feed-setup');
        if (!box) return;
        const held = left ? document.activeElement : null;
        const heldKey = held && box.contains(held) ? BankingPage._feedControlKey(held) : null;
        await BankingPage._feedsChanged();
        if (left) {
            const there = heldKey && [...box.querySelectorAll('a[href], button, input, select, textarea')]
                .find(x => BankingPage._feedControlKey(x) === heldKey);
            if (there) there.focus();
            return;
        }
        const again = [...document.querySelectorAll('.' + cls)]
            .find(x => x.dataset[idKey] === key);
        if (again) again.focus();
    },

    // Which control of the setup one is, across a redraw: its row, what it
    // is, and for a button or a link its words.
    _feedControlKey(x) {
        const row = x.closest('tr');
        const worded = x.tagName === 'BUTTON' || x.tagName === 'A';
        return [row ? row.dataset.sfid || row.dataset.mercuryAccount || row.dataset.ledgersyncAccount || '' : '', x.tagName, x.className, x.id,
            worded ? x.textContent.trim() : ''].join('|');
    },

    // An "Imports into" box and the keyboard. On a closed list every Up or
    // Down arrow, and every letter typed to find an account, changes the
    // choice (Windows and Linux), and saving each one saved every account
    // the keyboard passed over: a bank feed record made for each, a feed
    // unmapped on the way past "— not imported —", and the list stopped
    // dead at an account another feed imports into, whose refusal put the
    // box back. So a choice made with the keys is held, and saved once: on
    // Enter, or as the keyboard leaves the box. A choice made with the
    // pointer, or picked from the open list, is saved as it is made.
    feedMapKey(e) {
        const el = e.currentTarget;
        if (e.key === 'Enter') {
            el._keyed = false;
            if (el._unsaved) { e.preventDefault(); BankingPage.feedMapChanged(el); }
            return;
        }
        if (!['Tab', 'Shift', 'Control', 'Alt', 'Meta', 'Escape'].includes(e.key)) el._keyed = true;
    },
    feedMapChosen(el) {
        if (!el._keyed) { BankingPage.feedMapChanged(el); return; }
        // back on the choice the setup was drawn with: nothing to save
        const saved = [...el.options].find(o => o.defaultSelected) || el.options[0];
        el._unsaved = el.value !== saved.value;
    },
    feedMapLeft(el) {
        el._keyed = false;
        if (el._unsaved) BankingPage.feedMapChanged(el, true);
    },

    _renderMercurySection(feed, feeds, rows = []) {
        let body;
        if (!feed.connected) {
            body = `<p class="form-hint hidden" data-admin-note>An administrator connects the bank feed.</p>
                <form onsubmit="BankingPage.connectMercury(event)" data-admin>
                    <div class="form-group">
                        <label for="mercury-token">Mercury read-only API token</label>
                        <input id="mercury-token" type="password" required autocomplete="off" maxlength="4096">
                    </div>
                    <button class="btn btn-primary" type="submit">Connect Mercury</button>
                </form>`;
        } else {
            const tableRows = feed.accounts.map(a => `<tr data-mercury-account="${escapeHtml(a.id)}">
                <td>${escapeHtml(a.name)} ${a.last_four ? '••••' + escapeHtml(a.last_four) : ''}</td>
                <td>${BankingPage._importCell('mercury', a.id, a.name, rows, feeds, feed.account_map[a.id], ['bank'], false, BankingPage._rowSaid(a, feed.accounts))}</td></tr>`).join('');
            body = `<p class="form-hint hidden" data-admin-note>${BankingPage._onlyAdminMaps(feed.account_map)}</p>
                <p style="font-size:12px; margin-bottom:8px;">Connected. Choose which bank account each Mercury account imports into;
                    a choice is saved as you make it. Sync from <a href="#/banking">Bank Accounts</a>.</p>
                <div class="table-container"><table id="mercury-accounts">
                    <thead><tr><th scope="col">Mercury account</th><th scope="col">Imports into</th></tr></thead>
                    <tbody>${tableRows}</tbody>
                </table></div>
                <div class="form-actions" style="margin-top:12px;">
                    <button type="button" class="btn btn-secondary" data-write onclick="BankingPage.refreshMercury(this)">Refresh accounts</button>
                    <button type="button" class="btn btn-secondary" data-admin onclick="BankingPage.disconnectMercury(this)">Disconnect</button>
                </div>
                ${BankingPage._renderMercuryWebhook(feed.webhook)}`;
        }
        // #977: the card's teaching behind one tortoise on its heading, a
        // list (connected, the card has three lines of it)
        return `<div class="card" style="margin-top:16px;"><div class="card-header">Bank Feed (Mercury) ${hintList('Bank Feed (Mercury)', feed.connected ? [
            { text: `Each Mercury account imports into the bank account chosen for it. Use one feed source per bank account
            to avoid duplicates from other imports. Disconnecting keeps the transactions already imported.` },
            { name: 'Balance webhooks', text: `Receive current, available, and incoming-transfer balance updates automatically.
            The balances on Bank Accounts refresh every 15 seconds while it is open. These updates do not post ledger entries.` },
            { name: 'Webhook URL', id: 'mercury-webhook-url-help', text: `Register the HTTPS URL below with Mercury for checking and savings balance events.
            <a href="https://docs.mercury.com/reference/createwebhook" target="_blank" rel="noopener">Mercury webhook registration</a>
            returns a signing secret; save it here. Registering requires Mercury permission to manage webhooks.` },
        ] : [
            { text: `See payments arriving in your Mercury account in SlowBooks Pro.
            Create a <strong>Read Only</strong> token in
            <a href="https://app.mercury.com/settings/tokens" target="_blank" rel="noopener">Mercury’s API token settings</a>,
            then connect here. Your token is stored encrypted on this server.` },
            { text: 'SlowBooks Pro is not affiliated with, endorsed by, or sponsored by Mercury; Mercury is a trademark of Mercury Technologies, Inc.' },
        ])}</div>${body}</div>`;
    },

    _mercuryBalanceStatus(feed) {
        const updated = feed.accounts.map(a => a.balance_updated_at || '').sort().pop();
        return (updated ? `Balances updated: ${formatDateTime(updated)}. ` : '') +
            (feed.webhook.last_received ? `Last webhook received: ${formatDateTime(feed.webhook.last_received)}.` :
                feed.webhook.configured ? 'Waiting for the first webhook.' : 'Balance webhooks are not configured.');
    },

    async pollMercuryBalances() {
        clearTimeout(BankingPage._mercuryBalanceTimer);
        const table = $('#mercury-balances');
        if (location.hash !== '#/banking' || !table) return;
        try {
            if (!document.hidden) {
                const feed = await API.get('/mercury/status');
                if ($('#mercury-balances') !== table) return;
                if (!feed.connected) { BankingPage.go('#/banking'); return; }
                for (const row of table.querySelectorAll('[data-mercury-account]')) {
                    const account = feed.accounts.find(a => a.id === row.dataset.mercuryAccount);
                    if (!account) continue;
                    for (const [className, field] of [['mercury-current', 'balance'], ['mercury-available', 'available_balance'], ['mercury-inflight', 'in_flight_balance']]) {
                        row.querySelector('.' + className).textContent = account[field] === undefined ? '—' : account[field] + ' USD';
                    }
                }
                $('#mercury-balance-status').textContent = BankingPage._mercuryBalanceStatus(feed);
            }
        } catch (err) {
            if ($('#mercury-balances') === table) $('#mercury-balance-status').textContent = 'Could not refresh balance updates. Retrying shortly.';
        } finally {
            if ($('#mercury-balances') === table && location.hash === '#/banking')
                BankingPage._mercuryBalanceTimer = setTimeout(() => BankingPage.pollMercuryBalances(), 15000);
        }
    },

    _renderMercuryWebhook(webhook) {
        const url = location.origin + webhook.path;
        const registration = JSON.stringify({ url, eventTypes: webhook.event_types }, null, 2);
        // its two teaching lines are in the card's note (#977)
        return `<details style="margin-top:16px;"><summary>Balance webhooks</summary>
            ${location.protocol !== 'https:' ? '<p>Open SlowBooks Pro at your public HTTPS address before copying this registration. Mercury cannot deliver to a LAN address.</p>' : ''}
            <div class="form-group"><label for="mercury-webhook-url">Webhook URL</label>
                <input id="mercury-webhook-url" readonly value="${escapeHtml(url)}" aria-describedby="mercury-webhook-url-help"></div>
            <div class="form-group"><label for="mercury-webhook-registration">Mercury registration JSON</label>
                <textarea id="mercury-webhook-registration" rows="7" readonly>${escapeHtml(registration)}</textarea></div>
            <form onsubmit="BankingPage.saveMercuryWebhook(event)" data-admin data-enter-submits>
                <div class="form-group"><label for="mercury-webhook-secret">Webhook signing secret</label>
                    <input type="password" id="mercury-webhook-secret" required autocomplete="off" maxlength="4096"
                        placeholder="${webhook.configured ? 'Secret saved — enter a new one to replace it' : 'Paste the signing secret returned by Mercury'}"></div>
                <div class="form-actions"><button type="submit" class="btn btn-primary">Save Webhook Secret</button>
                    ${webhook.configured ? '<button type="button" class="btn btn-secondary" onclick="BankingPage.disableMercuryWebhook(this)">Disable webhooks</button>' : ''}</div>
            </form></details>`;
    },

    async saveMercuryWebhook(e) {
        e.preventDefault();
        const button = e.target.querySelector('button[type=submit]');
        button.disabled = true;
        try {
            await API.post('/mercury/webhook-settings', { signing_secret: $('#mercury-webhook-secret').value.trim() });
            $('#mercury-webhook-secret').value = '';
            toast('Webhook secret saved. Use Mercury’s Verify endpoint to send a test event.');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },

    async disableMercuryWebhook(button) {
        if (!(await askConfirm('Stop accepting Mercury webhooks? Also pause or delete the endpoint in Mercury.'))) return;
        button.disabled = true;
        try {
            await API.del('/mercury/webhook-settings');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },

    async connectMercury(e) {
        e.preventDefault();
        const input = $('#mercury-token');
        const button = e.target.querySelector('button[type=submit]');
        button.disabled = true;
        button.textContent = 'Connecting…';
        try {
            await API.post('/mercury/connect', { api_token: input.value.trim() });
            input.value = '';
            toast('Mercury connected. Choose which bank account each account imports into.');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; button.textContent = 'Connect Mercury'; }
    },

    async syncMercury(e) {
        e.preventDefault();
        const button = e.target.querySelector('button[type=submit]');
        const since = $('#mercury-since').value;
        button.disabled = true;
        button.textContent = 'Syncing…';
        try {
            // through the mapping saved in Bank feed setup (#1322): Banking
            // holds no mapping boxes, and never posts /map
            const r = await API.post('/mercury/sync', { since });
            toast(`Mercury: ${r.imported} new, ${r.skipped} already imported, ${r.matched} matched`);
            BankingPage.go('#/banking');
            if (r.warnings.length) openModal('Mercury sync — review needed',
                r.warnings.map(w => `<p>${escapeHtml(w)}</p>`).join(''));
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; button.textContent = 'Sync Mercury'; }
    },

    async refreshMercury(button) {
        button.disabled = true;
        try {
            await API.post('/mercury/refresh');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },

    async disconnectMercury(button) {
        if (!(await askConfirm('Disconnect Mercury? Imported transactions stay in your books.', { danger: true }))) return;
        button.disabled = true;
        try {
            await API.post('/mercury/disconnect');
            toast('Mercury disconnected');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },

    // ------------------------------------------------------------------
    // LedgerSync: the customer pastes a one-time setup token from
    // LedgerSync's site; the server trades it once and reads their accounts
    // from LedgerSync itself.
    // ------------------------------------------------------------------
    _LEDGERSYNC_TYPES: {
        checking: 'Checking', savings: 'Savings', credit_card: 'Credit card', loan: 'Loan', investment: 'Investment',
    },
    _ledgersyncName(a, feed) {
        // An account removed and added again at LedgerSync has new IDs for
        // the same transactions: chosen for the bank account that holds the
        // old ones, it brings only what is dated after the last of them.
        const after = feed && feed.replaced_after && feed.replaced_after[a.id];
        return `${escapeHtml(a.name)} ${a.last_four ? '••••' + escapeHtml(a.last_four) : ''}`
            + (a.bank ? `<div style="font-size:10px; color:var(--gray-400);">${escapeHtml(a.bank)}</div>` : '')
            + (a.gone ? '<div><span class="badge badge-void">Gone from LedgerSync</span></div>' : '')
            + (after ? `<div class="form-hint">Imports what is dated after ${escapeHtml(formatDate(after))}: its bank account already holds
                LedgerSync transactions up to then, from an account LedgerSync has since replaced.</div>` : '');
    },
    // The kind of account in the books a LedgerSync account imports into:
    // LedgerSync says what each one is, so a credit card is offered the
    // credit-card accounts and a checking or savings account the bank
    // accounts, and the server refuses the other.
    _ledgersyncKinds(a) { return a.type === 'credit_card' ? ['credit_card'] : ['bank']; },
    // A card's balance as LedgerSync sends it (negative is money owed, as a
    // SimpleFIN card's is shown), with a word that says which it is.
    _ledgersyncBalance(a) {
        if (!a.balance || a.gone) return '—';
        const owed = a.type !== 'credit_card' || !Number(a.balance) ? ''
            : `<div style="font-size:10px; color:var(--gray-400);">${Number(a.balance) < 0 ? 'owed on the card' : 'overpaid, in your favor'}</div>`;
        return `${escapeHtml(a.balance)} USD${owed}`;
    },
    _ledgersyncType(a) {
        return (BankingPage._LEDGERSYNC_TYPES[a.type] || 'Other') + (a.currency === 'USD' ? '' : ` (${escapeHtml(a.currency)})`);
    },

    // A bank waiting for a new sign-in is asked about once the card is
    // drawn, and said in the card's own line when the answer comes: a slow
    // or failed answer holds up nothing. Only the banks of mapped accounts
    // are asked, so with nothing mapped there is no question.
    // `setup` is the card in Settings, which has each bank's own line and
    // its Fix this connection under this one (_ledgersyncBanks).
    _ledgersyncNotices(feed, setup = false) {
        if (Object.keys(feed.account_map || {}).length) setTimeout(() => BankingPage.checkLedgersyncBanks(), 0);
        return `<div class="ledgersync-notices" role="status"${setup ? ' data-setup="1"' : ''}></div>`;
    },
    async checkLedgersyncBanks() {
        let status;
        try { status = await API.get('/ledgersync/status?check=true'); }
        catch (err) { return; }
        const notices = status.notices || [], banks = status.banks || [];
        const lines = list => list.map(n => `<p style="font-size:12px; margin:8px 0; color:var(--text-warning);">${escapeHtml(n)}</p>`).join('');
        // the setup says a bank's sentence once, beside its button
        const elsewhere = notices.filter(n => !banks.some(b => n.startsWith(b.text)));
        document.querySelectorAll('.ledgersync-notices').forEach(el => {
            el.innerHTML = lines(el.dataset && el.dataset.setup ? elsewhere : notices);
        });
        document.querySelectorAll('.ledgersync-banks').forEach(el => { el.innerHTML = BankingPage._ledgersyncBankLines(banks); });
    },

    // Each bank that needs something, in the setup: its sentence and, where
    // a new sign-in repairs it, Fix this connection. A bank that has to be
    // called first, or that is not answering, has the sentence and no
    // button: a sign-in there cannot work.
    _ledgersyncBankLines(banks) {
        // drawn again when the banks have answered, after the page's own
        // pass over its administrator's controls: so the role is asked here
        const admin = typeof App === 'undefined' || !App.isAdmin || App.isAdmin();
        const fix = b => (admin
            ? ` <button type="button" class="btn btn-sm btn-secondary" data-admin data-connection="${escapeHtml(b.connection_id)}" data-bank="${escapeHtml(b.bank || '')}"
                aria-label="Fix this connection: ${escapeHtml(b.bank || 'a bank')}" onclick="BankingPage.fixLedgersync(this)">Fix this connection</button>`
            : ' An administrator starts the sign-in from here.');
        return (banks || []).map(b => `<p style="font-size:12px; margin:8px 0; color:var(--text-warning);" data-ledgersync-bank="${escapeHtml(b.connection_id)}">${escapeHtml(b.text)}${b.repair === 'fix' ? fix(b) : ''}</p>`).join('');
    },
    _ledgersyncBanks(feed) {
        return `<div class="ledgersync-banks">${BankingPage._ledgersyncBankLines(feed.banks)}</div>`;
    },

    // LedgerSync's own page, for adding a bank or signing in to one again,
    // opens in the person's browser and never inside SlowBooks Pro. The
    // desktop window hands an outside address to the person's own browser
    // (desktop_shim.js's window.open). A browser opens a new tab, cut off
    // from this page before it is sent to the address. False when the
    // browser opened none.
    _openOutside(url) {
        if (typeof App !== 'undefined' && App.inDesktopShell && App.inDesktopShell()) {
            window.open(url, '_blank');
            return true;
        }
        const tab = window.open('', '_blank');
        if (!tab) return false;
        tab.opener = null;
        tab.location = url;
        return true;
    },
    // A new link is asked for at every press. It is held here only until
    // the browser has it: never put in the page, in storage or in a message.
    async _ledgersyncLink(button, path, { before = null, done }) {
        const said = document.getElementById('ledgersync-link-status');
        button.disabled = true;
        try {
            const r = await API.post(path);
            if (before && !(await before(r))) return;
            // a browser that opens no tab so long after the press opens one
            // at the answer to a question
            if (!BankingPage._openOutside(r.url)
                && !((await askConfirm('Your browser did not open a new tab. Open LedgerSync\'s page now?')) && BankingPage._openOutside(r.url))) {
                toast('Your browser blocked the new tab. Allow pop-ups for SlowBooks Pro, then try again.', 'error');
                return;
            }
            if (said) said.textContent = done;
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },
    addLedgersyncBank(button) {
        return BankingPage._ledgersyncLink(button, '/ledgersync/bank-link', {
            done: `LedgerSync's page for adding a bank is open in your browser. When you are done there, choose Refresh accounts.
                A new bank's accounts can take a minute: if they are not listed yet, choose Refresh accounts again.`,
        });
    },
    fixLedgersync(button) {
        const bank = button.dataset.bank || 'this bank';
        return BankingPage._ledgersyncLink(button, `/ledgersync/connections/${encodeURIComponent(button.dataset.connection)}/fix-link`, {
            // LedgerSync now reads this bank another way: said before the
            // person starts, because every account comes back as a new one
            before: async r => !r.moved || await askConfirm(`After this repair, the accounts of ${bank} will be listed here as new ones, and each needs its bank account chosen again under Imports into. `
                + 'The ones listed now will be marked Gone from LedgerSync: set each to not imported, then choose the same bank account for the new one. Open LedgerSync\'s page?'),
            done: `LedgerSync's page for signing in to ${bank} is open in your browser. When you are done there, choose Refresh accounts.`,
        });
    },

    // The bank account a bank feed record is, as a list names it.
    _feedAccountName(bankAccountId, rows, feeds) {
        const acct = rows.find(r => r.feed && r.feed.bank_account_id === bankAccountId);
        const rec = !acct && feeds.find(b => b.id === bankAccountId);
        return acct ? accountLabel(acct) : rec ? escapeHtml(rec.account_name || rec.name) : '';
    },

    // A statements-and-images account's cell: which bank account its
    // statements and check images belong to. LedgerSync has no field that
    // says two of its accounts are one bank account, so the person chooses;
    // an account that imports at the same bank with the same last four
    // digits is offered, and never chosen for them.
    // `asText`: Banking, and a sign-in that may not change it, read it.
    _documentsCell(a, feed, rows, feeds, said, asText = false) {
        const linked = (feed.document_map || {})[a.id];
        if (asText || !BankingPage._mayMap()) {
            const name = linked ? BankingPage._feedAccountName(linked, rows, feeds) : '';
            return `<span class="feed-imports-into">${name ? `Statements and check images for ${name}` : 'Statements and check images: no bank account chosen'}</span>`;
        }
        const opts = BankingPage._importOptions(rows, feeds, linked, ['bank']).replace('— not imported —', '— not chosen —');
        if (!/<option value="(acct|feed):/.test(opts)) {
            return '<p class="feed-no-bank" style="margin:0;">No account in your chart is marked as a bank account yet.</p>';
        }
        const id = `ledgersync-docs-${escapeHtml(a.id)}`;
        const offered = linked ? null : (feed.document_suggestions || {})[a.id];
        const offeredRow = offered && rows.find(r => r.feed && r.feed.bank_account_id === offered);
        const offeredName = offered ? BankingPage._feedAccountName(offered, rows, feeds) : '';
        const suggestion = offeredName ? `<div class="form-hint" style="margin-top:4px;">Suggested: <strong>${offeredName}</strong>, where an account
                at the same bank and ending in the same four digits imports.
                <button type="button" class="btn btn-secondary btn-sm" data-admin data-select="${id}"
                    data-choice="${offeredRow ? `acct:${offeredRow.account_id}` : `feed:${offered}`}"
                    aria-label="Use the suggestion for ${escapeHtml(said)}: ${offeredName}"
                    onclick="BankingPage.useDocumentSuggestion(this)">Use suggestion</button></div>` : '';
        return `<label for="${id}" style="display:block; font-size:11px;">Statements and check images for</label>
            <select id="${id}" class="ledgersync-docs-map" data-ledgersync-docs-id="${escapeHtml(a.id)}" data-admin
                aria-label="Statements and check images of ${escapeHtml(said)} are for" onchange="BankingPage.feedMapChosen(this)"
                onkeydown="BankingPage.feedMapKey(event)" onpointerdown="this._keyed = false" onblur="BankingPage.feedMapLeft(this)">${opts}</select>${suggestion}`;
    },

    // "Use suggestion": the box takes the suggested bank account and is
    // saved as a choice made in it is.
    useDocumentSuggestion(btn) {
        const sel = document.getElementById(btn.dataset.select);
        if (!sel || ![...sel.options].some(o => o.value === btn.dataset.choice)) return;
        sel.value = btn.dataset.choice;
        BankingPage.feedMapChanged(sel);
    },

    // What a pass of statements and check images brought, in a sentence:
    // "36 check images kept, 120 more on the next sync".
    _documentsSummary(d) {
        const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
        const kept = [];
        if (d.statements_kept) kept.push(count(d.statements_kept, 'statement', 'statements'));
        if (d.images_kept) kept.push(count(d.images_kept, 'check image', 'check images'));
        const parts = kept.length ? [kept.join(' and ') + ' kept'] : [];
        if (d.remaining) parts.push(`${d.remaining} more on the next sync`);
        return parts.join(', ');
    },

    // A sync brings the first of the files and says how many are still to
    // come. LedgerSync takes one call a second, so the rest are asked for a
    // few at a time, each answer said on the card as it comes: no one
    // request runs long, and the page never looks stopped. Leaving the page
    // ends it; the next sync carries on from there.
    async _restOfDocuments(first) {
        const total = { statements_kept: first.statements_kept, images_kept: first.images_kept,
            remaining: first.remaining, messages: [...first.messages] };
        let last = first;
        while (last.remaining > 0 && last.statements_kept + last.images_kept + last.refused > 0) {
            const status = document.getElementById('ledgersync-documents-status');
            if (!status) break;
            status.textContent = `Bringing in statements and check images: ${total.statements_kept + total.images_kept} kept, ${last.remaining} to go…`;
            try { last = await API.post('/ledgersync/documents/fetch'); }
            catch (err) { total.messages.push(err.message); break; }
            total.statements_kept += last.statements_kept;
            total.images_kept += last.images_kept;
            total.remaining = last.remaining;
            total.messages.push(...last.messages);
        }
        return total;
    },

    _ledgersyncCard(feed, feeds, rows) {
        // an account this version does not import is on the setup's list only
        const linked = feed.document_map || {};
        const tableRows = feed.accounts.filter(a => a.importable || feed.account_map[a.id] || linked[a.id]).map(a => `<tr data-ledgersync-account="${escapeHtml(a.id)}">
            <td>${BankingPage._ledgersyncName(a, feed)}</td>
            <td class="amount">${BankingPage._ledgersyncBalance(a)}</td>
            <td>${a.documents ? BankingPage._documentsCell(a, feed, rows, feeds, a.name, true)
                : BankingPage._importCell('ledgersync', a.id, a.name, rows, feeds, feed.account_map[a.id], BankingPage._ledgersyncKinds(a), true)}</td></tr>`).join('');
        return `<div class="card" id="bank-feed-ledgersync" style="margin-top:16px;"><div class="card-header">Bank Feed (LedgerSync) ${hintList('Bank Feed (LedgerSync)', [
            { text: `A sync brings posted deposits and withdrawals, and a credit card's posted charges, payments and refunds, into <em>To review</em>.
            Match them to payments already recorded, or review and add them to your books.
            Syncing does not mark invoices paid.` },
            { name: 'Statements and check images', text: `After the transactions, a sync brings the bank's statements and its images of checks and deposits
            for each account they were chosen for in Bank feed setup. Each file is brought once and kept in your company file. They take about a second
            apiece, so a first sync with many of them goes on for a while, and says how far it has come.` },
            { name: 'Import transactions posted since', id: 'ledgersync-since-help', text: `A sync brings what LedgerSync has recorded since the last one and skips transactions already imported.
                    Choose an earlier date to bring in more history, which reads everything again. Use one feed source per bank account to avoid duplicates from other imports.` },
        ])}</div>
            <p class="form-hint hidden" data-admin-note>${BankingPage._onlyAdminMaps(feed.account_map)}</p>
            <p>${feed.last_sync ? 'Last successful sync: ' + escapeHtml(formatDateTime(feed.last_sync)) : 'Not synced yet.'}</p>
            ${BankingPage._ledgersyncNotices(feed)}
            <div class="table-container"><table id="ledgersync-balances">
                <thead><tr><th scope="col">LedgerSync account</th><th scope="col" class="amount">Balance</th><th scope="col">Imports into</th></tr></thead>
                <tbody>${tableRows}</tbody>
            </table></div>
            ${BankingPage._nothingMapped({ ...feed.account_map, ...linked })}
            <p id="ledgersync-documents-status" role="status" aria-live="polite" style="font-size:12px; margin:8px 0;"></p>
            <form onsubmit="BankingPage.syncLedgersync(event)" data-write>
                <div class="form-group" style="margin-top:12px;">
                    <label for="ledgersync-since">Import transactions posted since</label>
                    <input type="date" id="ledgersync-since" value="${escapeHtml(feed.since)}" max="${todayISO()}" required aria-describedby="ledgersync-since-help">
                </div>
                <div class="form-actions">
                    <button type="submit" class="btn btn-primary">Sync LedgerSync</button>
                    <button type="button" class="btn btn-secondary" onclick="BankingPage.refreshLedgersync(this)">Refresh accounts</button>
                </div>
            </form>
            <div class="form-actions" style="margin-top:12px;">${BankingPage._feedSetupLink()}</div>
        </div>`;
    },

    // The sync, in the setup too, once an account has somewhere to land: a
    // person who connects and chooses here and sees nothing come in has
    // not found the sync on Bank Accounts. The same form and the same
    // handler; a sync from here ends on Bank Accounts, where the lines are.
    _ledgersyncSyncHere(feed) {
        if (!Object.keys({ ...(feed.account_map || {}), ...(feed.document_map || {}) }).length) return '';
        return `<p style="font-size:12px; margin:12px 0 0;">${feed.last_sync
            ? 'Last successful sync: ' + escapeHtml(formatDateTime(feed.last_sync))
            : 'Not synced yet. Choose how far back to bring transactions in, then sync.'}</p>
                <p id="ledgersync-documents-status" role="status" aria-live="polite" style="font-size:12px; margin:8px 0;"></p>
                <form onsubmit="BankingPage.syncLedgersync(event)" data-write>
                    <div class="form-group">
                        <label for="ledgersync-since">Import transactions posted since</label>
                        <input type="date" id="ledgersync-since" value="${escapeHtml(feed.since)}" max="${todayISO()}" required aria-describedby="ledgersync-since-help">
                    </div>
                    <div class="form-actions">
                        <button type="submit" class="btn btn-primary">Sync LedgerSync</button>
                    </div>
                </form>`;
    },

    _renderLedgersyncSection(feed, feeds, rows = []) {
        let body;
        if (!feed.connected) {
            body = `<p style="font-size:12px; margin-bottom:8px;">LedgerSync reads your bank accounts and hands their transactions to SlowBooks Pro.
                    Connect your banks at LedgerSync, copy the setup token it gives you, and paste it here. A setup token works once.</p>
                <p style="font-size:12px; margin-bottom:8px;"><a href="https://ledgersyncappv2.com/slowbooks-pro" target="_blank" rel="noopener">Get a setup token at LedgerSync</a></p>
                <p class="form-hint hidden" data-admin-note>An administrator connects the bank feed.</p>
                <form onsubmit="BankingPage.connectLedgersync(event)" data-admin>
                    <div class="form-group">
                        <label for="ledgersync-token">LedgerSync setup token</label>
                        <input id="ledgersync-token" type="password" required autocomplete="off" maxlength="4096"
                               placeholder="Paste the one-time setup token">
                    </div>
                    <button class="btn btn-primary" type="submit">Connect LedgerSync</button>
                </form>`;
        } else {
            // the cells have a color of their own, so each is grayed
            const td = (a) => a.importable || a.documents ? '<td>' : '<td style="color:var(--text-muted);">';
            // the rows that have a dropdown
            const offered = feed.accounts.filter(a => a.importable || feed.account_map[a.id]);
            // a statements-and-images account is told from the others of
            // its name among its own kind
            const withDocuments = feed.accounts.filter(a => a.documents && !a.gone);
            const cell = (a) => a.documents && (!a.gone || (feed.document_map || {})[a.id])
                ? BankingPage._documentsCell(a, feed, rows, feeds, BankingPage._rowSaid(a, withDocuments))
                : a.importable || feed.account_map[a.id]
                    ? BankingPage._importCell('ledgersync', a.id, a.name, rows, feeds, feed.account_map[a.id], BankingPage._ledgersyncKinds(a), false, BankingPage._rowSaid(a, offered))
                    : '<span class="feed-imports-into">Not imported in this version</span>';
            const tableRows = feed.accounts.map(a => `<tr data-ledgersync-account="${escapeHtml(a.id)}">
                ${td(a)}${BankingPage._ledgersyncName(a, feed)}</td>
                ${td(a)}${BankingPage._ledgersyncType(a)}${a.documents ? '<div style="font-size:10px;">Statements and check images</div>' : ''}</td>
                ${a.documents ? '<td>' : td(a)}${cell(a)}</td></tr>`).join('');
            body = `<p class="form-hint hidden" data-admin-note>${BankingPage._onlyAdminMaps(feed.account_map)}</p>
                <p style="font-size:12px; margin-bottom:8px;">Connected${feed.client_name ? ` as <strong>${escapeHtml(feed.client_name)}</strong>` : ''}. Choose which bank account each LedgerSync account imports into, and which credit-card account each credit card;
                    a choice is saved as you make it. Nothing comes in until you sync: below, or any time from <a href="#/banking">Bank Accounts</a>.</p>
                ${BankingPage._ledgersyncNotices(feed, true)}
                ${BankingPage._ledgersyncBanks(feed)}
                <div class="table-container"><table id="ledgersync-accounts">
                    <thead><tr><th scope="col">LedgerSync account</th><th scope="col">Type</th><th scope="col">Imports into</th></tr></thead>
                    <tbody>${tableRows}</tbody>
                </table></div>
                ${BankingPage._ledgersyncSyncHere(feed)}
                <p id="ledgersync-link-status" role="status" aria-live="polite" style="font-size:12px; margin:8px 0;"></p>
                <div class="form-actions" style="margin-top:12px;">
                    <button type="button" class="btn btn-secondary" data-write onclick="BankingPage.refreshLedgersync(this)">Refresh accounts</button>
                    <button type="button" class="btn btn-secondary" data-admin onclick="BankingPage.addLedgersyncBank(this)">Add a bank</button>
                    <button type="button" class="btn btn-secondary" data-admin onclick="BankingPage.disconnectLedgersync(this)">Disconnect</button>
                </div>`;
        }
        // one logo for both themes: its dark letters need a light ground
        return `<div class="card" style="margin-top:16px;"><div class="card-header">Bank Feed (LedgerSync) ${hintList('Bank Feed (LedgerSync)', feed.connected ? [
            { text: `US dollar checking, savings and credit card accounts import: a checking or savings account into the bank account chosen for it,
            a credit card into the credit-card account chosen for it. Loans and investment accounts are listed and not imported.
            Use one feed source per account to avoid duplicates from other imports. Disconnecting keeps the transactions already imported.` },
            { name: 'Statements and check images', text: `A bank can be shared a second time at LedgerSync for its statements and its images of checks and deposits.
            Such an account brings no transactions: choose the bank account its files are for. They are kept in your company file, encrypted, and opened from
            the bank account's register by people signed in to SlowBooks Pro. An API token and the AI assistant cannot read them.
            A credit card needs no second sharing: the statements LedgerSync has for it come with its transactions and are opened from the card's register.
            Disconnecting keeps the files already brought in.` },
            { name: 'Add a bank and Fix this connection', text: `An administrator adds another bank, or signs in again to a bank that has stopped sending transactions, on LedgerSync's own page.
            Each button opens that page in your browser, with no second sign-in at LedgerSync. When you are done there, come back and choose <em>Refresh accounts</em>;
            a new bank's accounts can take a minute to be listed. <em>Fix this connection</em> is beside a bank that needs a new sign-in.
            A bank that has locked the sign-in has to be called first, and a bank that is not answering needs nothing from you.` },
            { name: 'Import transactions posted since', id: 'ledgersync-since-help', text: `A sync brings posted deposits and withdrawals, and a credit card's posted charges, payments and refunds, into each account's
            <em>To review</em> list on Bank Accounts; nothing is added to your books until you review a line. The first sync keeps what is dated on or after this date:
            choose an earlier one to bring in more history. A later sync brings what is new and skips what is already imported.` },
        ] : [
            { text: `SlowBooks Pro trades the setup token for a read-only one, stored encrypted on this server, and reads your
            transactions from LedgerSync directly. It cannot move money.` },
        ])}</div>
            <img src="/static/img/ledgersync-logo.svg" alt="LedgerSync" width="125" height="32"
                style="display:block; margin-bottom:8px; padding:4px 6px; background:#fff; border-radius:4px; box-sizing:content-box;">${body}</div>`;
    },

    async connectLedgersync(e) {
        e.preventDefault();
        const input = $('#ledgersync-token');
        const button = e.target.querySelector('button[type=submit]');
        button.disabled = true;
        button.textContent = 'Connecting…';
        try {
            const r = await API.post('/ledgersync/connect', { setup_token: input.value.trim() });
            input.value = '';
            if (r.warning) toast(r.warning, 'error');
            else toast('LedgerSync connected. Choose which bank account each account imports into.');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; button.textContent = 'Connect LedgerSync'; }
    },

    async syncLedgersync(e) {
        e.preventDefault();
        const button = e.target.querySelector('button[type=submit]');
        const since = $('#ledgersync-since').value;
        button.disabled = true;
        button.textContent = 'Syncing…';
        try {
            const r = await API.post('/ledgersync/sync', { since });
            // the transactions are in; the statements and check images
            // still to come are brought before the page is drawn again
            const brought = r.documents ? await BankingPage._restOfDocuments(r.documents) : null;
            const files = brought ? BankingPage._documentsSummary(brought) : '';
            // synced from the setup: say where the lines went, and go there
            const where = BankingPage._inFeedSetup() && r.imported ? '. They are in To review on Bank Accounts' : '';
            toast(`LedgerSync: ${r.imported} new, ${r.skipped} already imported, ${r.matched} matched${where}${files ? `. ${files}` : ''}`);
            if (!document.getElementById('ledgersync-documents-status')) return;  // the page was left
            BankingPage.go('#/banking');
            const notes = [...r.warnings, ...(brought ? brought.messages : [])];
            if (notes.length) openModal('LedgerSync sync — review needed',
                notes.map(w => `<p>${escapeHtml(w)}</p>`).join(''));
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; button.textContent = 'Sync LedgerSync'; }
    },

    async refreshLedgersync(button) {
        button.disabled = true;
        try {
            await API.post('/ledgersync/refresh');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },

    async disconnectLedgersync(button) {
        if (!(await askConfirm('Disconnect LedgerSync? Imported transactions, statements and check images stay in your books.', { danger: true }))) return;
        button.disabled = true;
        try {
            const r = await API.post('/ledgersync/disconnect');
            if (r.warning) toast(r.warning, 'error');
            else toast('LedgerSync disconnected');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
        finally { button.disabled = false; }
    },

    _legacyBanners(rows) {
        return rows.filter(a => a.feed && a.feed.legacy_balance !== null && a.feed.legacy_balance !== undefined).map(a => `
            <div class="card" style="margin-bottom:12px; border-left:4px solid var(--qb-gold);">
                <div style="font-size:12px;">
                    <strong>${escapeHtml(a.name)}</strong>: the register balance before 2.10, ${formatCurrency(a.feed.legacy_balance)},
                    is not in the ledger. Post it as the account's opening balance, or dismiss it if the ledger already carries it.
                </div>
                <div class="form-actions" style="margin-top:8px;">
                    <button class="btn btn-primary btn-sm" onclick="BankingPage.postLegacy(${a.feed.bank_account_id})">Post as opening balance</button>
                    <button class="btn btn-secondary btn-sm" onclick="BankingPage.dismissLegacy(${a.feed.bank_account_id})">Dismiss</button>
                </div>
            </div>`).join('');
    },

    async postLegacy(feedId) {
        const d = await askText('Post the opening balance as of which date? (YYYY-MM-DD)', todayISO());
        if (!d) return;
        try {
            await API.post(`/banking/accounts/${feedId}/post-legacy-balance`, { date: d });
            toastPosted('Opening balance posted');
            BankingPage.go('#/banking');
        } catch (err) { toast(err.message, 'error'); }
    },

    async dismissLegacy(feedId) {
        if (!(await askConfirm('Dismiss the pre-2.10 balance? It will not be posted.'))) return;
        try {
            await API.put(`/banking/accounts/${feedId}`, { legacy_balance: null });
            BankingPage.go('#/banking');
        } catch (err) { toast(err.message, 'error'); }
    },

    // ------------------------------------------------------------------
    // SimpleFIN bank feeds — the user brings their own credential from any
    // SimpleFIN server (bridge.simplefin.org or another provider); we claim
    // the token once, then sync on click.
    // ------------------------------------------------------------------
    // The "Imports into" choices (a support email, 2.31.1): every bank (and,
    // where the feed takes them, credit-card) account in the chart, whether
    // or not it has a bank feed record yet. Choosing one that has none makes
    // it when the mapping is saved (ledger_mapping on the map routes), so no
    // trip to + New Bank Account comes first. A feed record whose account is
    // no longer listed stays offered, so a saved mapping is never dropped.
    _importOptions(rows, feeds, mapped, kinds) {
        const listed = rows.filter(a => kinds.includes(a.bank_kind));
        const opts = ['<option value="">— not imported —</option>'];
        const shown = new Set();
        for (const a of listed) {
            const feedId = a.feed ? a.feed.bank_account_id : null;
            if (feedId) shown.add(feedId);
            const sel = feedId && feedId === mapped ? ' selected' : '';
            const named = a.feed && a.feed.name && a.feed.name !== a.name ? ` (${escapeHtml(a.feed.name)})` : '';
            opts.push(`<option value="acct:${a.account_id}"${sel}>${accountLabel(a)}${named}</option>`);
        }
        for (const ba of feeds) {
            if (shown.has(ba.id) || !ba.is_active) continue;
            if (ba.bank_kind && !kinds.includes(ba.bank_kind)) continue;
            opts.push(`<option value="feed:${ba.id}"${ba.id === mapped ? ' selected' : ''}>${escapeHtml(ba.name)}${ba.account_name ? ' → ' + escapeHtml(ba.account_name) : ''}</option>`);
        }
        return opts.join('');
    },

    // A choice's value: "acct:<chart account id>", "feed:<bank feed id>" or "".
    _importChoice(value) {
        const m = /^(acct|feed):(\d+)$/.exec(value || '');
        return m ? [m[1], parseInt(m[2], 10)] : ['none', 0];
    },

    // Whether this sign-in may change where a feed imports (#384's rule:
    // the map routes are an administrator's). The sections are also drawn
    // in a test probe that loads this file without app.js.
    _mayMap() { return typeof App === 'undefined' || App.isAdmin(); },

    // The sentence a sign-in that may not change the mapping reads above the
    // table (#718), shown by App.adminPass.
    _onlyAdminMaps(accountMap) {
        return 'Only an administrator can change where a feed imports.' +
            (Object.keys(accountMap || {}).length ? '' : ' Until one chooses an account, Sync has nothing to import.');
    },

    // A feed row's "Imports into" cell (#718). A dropdown with nothing in it
    // but "— not imported —" looked broken: an administrator spent a week
    // unable to map a connected feed whose checking account sat in the chart
    // as a plain asset. With nothing to offer, the row says why and offers
    // both ways out (+ New bank account, or making an account already in the
    // chart a bank account); with a list, the second sits under it for an
    // account that is not in it. A sign-in that may not change the mapping
    // reads it as text, never a greyed dropdown; so does everyone on Banking
    // (`asText`, #1322), where the mapping is read and the setup changes it.
    // What a feed's row is called in its dropdown's label: its name, and,
    // when another row of the list has the same name, what tells them apart.
    _rowSaid(a, all) {
        if (!all.some(b => b !== a && b.name === a.name)) return a.name;
        const bank = a.bank || a.org;
        return a.name + (a.last_four ? ` ending in ${a.last_four}` : '') + (bank ? ` at ${bank}` : '');
    },

    _importCell(source, rowId, rowName, rows, feeds, mapped, kinds, asText = false, said = rowName) {
        if (asText || !BankingPage._mayMap()) {
            const acct = mapped && rows.find(r => r.feed && r.feed.bank_account_id === mapped);
            const rec = !acct && mapped && feeds.find(b => b.id === mapped);
            const shown = acct ? accountLabel(acct) : rec ? escapeHtml(rec.account_name || rec.name) : 'Not imported';
            return `<span class="feed-imports-into">${shown}</span>`;
        }
        const opts = BankingPage._importOptions(rows, feeds, mapped, kinds);
        const data = `data-source="${source}" data-row="${escapeHtml(rowId)}" data-row-name="${escapeHtml(rowName)}" data-kinds="${kinds.join(',')}"`;
        const useOwn = `<button type="button" class="btn btn-secondary btn-sm" data-admin ${data}
            onclick="BankingPage.showUseOwnAccount(this)">Use an account I already have…</button>`;
        const { cls, attr } = BankingPage._FEEDS[source];
        const attrs = `class="${cls}" ${attr}="${escapeHtml(rowId)}"`;
        if (!/<option value="(acct|feed):/.test(opts)) {
            const what = !kinds.includes('credit_card') ? 'a bank account' : kinds.includes('bank') ? 'a bank or credit-card account' : 'a credit-card account';
            return `<p class="feed-no-bank" style="margin:0 0 6px;">No account in your chart is marked as ${what} yet.</p>
                <div class="btn-group">
                    <button type="button" class="btn btn-primary btn-sm" data-admin ${data}
                        onclick="BankingPage.newAccountForFeed(this)">+ New bank account</button>
                    ${useOwn}
                </div>`;
        }
        return `<select ${attrs} data-admin aria-label="Import ${escapeHtml(said)} into" onchange="BankingPage.feedMapChosen(this)"
                onkeydown="BankingPage.feedMapKey(event)" onpointerdown="this._keyed = false" onblur="BankingPage.feedMapLeft(this)">${opts}</select>
            <div style="margin-top:4px;">${useOwn}</div>`;
    },

    // The mapping the page's dropdowns hold, as the map routes take it: a
    // chart account under ledger_mapping, a feed record under mapping, a
    // row "— not imported —" (or with no dropdown) left out, which unmaps it.
    _feedMapping(source) {
        const { cls, key } = BankingPage._FEEDS[source];
        const mapping = {}, ledger_mapping = {};
        document.querySelectorAll('.' + cls).forEach(sel => {
            const [kind, id] = BankingPage._importChoice(sel.value);
            if (kind === 'acct') ledger_mapping[sel.dataset[key]] = id;
            else if (kind === 'feed') mapping[sel.dataset[key]] = id;
        });
        return { mapping, ledger_mapping };
    },

    // Save a feed's mapping as the page's dropdowns hold it.
    async _saveFeedMap(source) {
        await BankingPage._FEEDS[source].save(BankingPage._feedMapping(source));
    },

    // Save the mapping with one row pointed at a chart account: the map
    // routes replace the whole map, so the other rows go as the page has them.
    async _mapFeedRow(source, rowId, accountId) {
        const { mapping, ledger_mapping } = BankingPage._feedMapping(source);
        delete mapping[rowId];
        ledger_mapping[rowId] = accountId;
        await BankingPage._FEEDS[source].save({ mapping, ledger_mapping });
    },

    // + New bank account from a feed row: the usual dialog, and the account
    // it makes is where that row imports when the dialog is done.
    newAccountForFeed(btn) {
        const { source, row, rowName, kinds } = btn.dataset;
        BankingPage.showAccountForm(null, { source, row, rowName, kinds });
    },

    // The kinds of account a feed row imports into: the row's own when it
    // says (a LedgerSync row is a bank account or a credit card, never
    // either), or else what its feed takes.
    _rowKinds(source, kinds) {
        if (kinds) return kinds.split(',');
        return BankingPage._FEEDS[source].cards ? ['bank', 'credit_card'] : ['bank'];
    },

    // "Use an account I already have…" (#718): the chart's asset accounts
    // (and its liability accounts, for a feed that takes credit cards) that
    // are not bank or card accounts yet. The pick becomes a Bank (or Credit
    // card) account through the chart's own route, PUT /accounts/:id, and
    // the row is mapped to it through the feed's map route.
    async showUseOwnAccount(btn) {
        const { source, row, rowName } = btn.dataset;
        const kinds = BankingPage._rowKinds(source, btn.dataset.kinds);
        const cards = kinds.includes('credit_card'), banks = kinds.includes('bank');
        let accounts;
        try { accounts = await API.get('/accounts?active_only=true'); }
        catch (err) { toast(err.message, 'error'); return; }
        const fits = (a) => !a.bank_kind && !a.is_control && a.is_active !== false && (
            (banks && a.account_type === 'asset' && a.detail_type !== 'accounts_receivable') ||
            (cards && a.account_type === 'liability' && a.detail_type !== 'accounts_payable'));
        const choices = accounts.filter(fits);
        BankingPage._ownChoices = choices;
        if (!choices.length) {
            openModal('Use an account I already have', `
                <p>Your chart has no ${!cards ? 'asset' : banks ? 'asset or liability' : 'liability'} account that could become ${!cards ? 'a bank' : banks ? 'a bank or credit-card' : 'a credit-card'} account.
                    Use <strong>+ New bank account</strong> instead.</p>
                <div class="form-actions"><button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
            return;
        }
        const group = (label, type) => {
            const list = choices.filter(a => a.account_type === type);
            return list.length ? `<optgroup label="${label}">${list.map(a =>
                `<option value="${a.id}">${accountLabel(a)}</option>`).join('')}</optgroup>` : '';
        };
        openModal('Use an account I already have', `
            <form onsubmit="BankingPage.useOwnAccount(event)" data-source="${escapeHtml(source)}" data-row="${escapeHtml(row)}" data-row-name="${escapeHtml(rowName)}">
                <div class="form-group"><label for="own-account">Account ${hint(`Choose the account in your chart that ${escapeHtml(rowName)} is. It becomes ${!cards ? 'a bank account' : banks ? 'a bank account (or a credit-card account, for a liability)' : 'a credit-card account'}
                    with a register, and this feed imports into it.`, 'Account')}</label>
                    <select id="own-account" name="account_id" required>
                        ${banks ? group(cards ? 'Asset accounts: become bank accounts' : 'Asset accounts', 'asset') : ''}
                        ${cards ? group(banks ? 'Liability accounts: become credit-card accounts' : 'Liability accounts', 'liability') : ''}
                    </select></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Use this account</button>
                </div>
            </form>`);
    },

    async useOwnAccount(e) {
        e.preventDefault();
        const form = e.target;
        const { source, row, rowName } = form.dataset;
        const acct = (BankingPage._ownChoices || []).find(a => a.id === Number(form.account_id.value));
        if (!acct) return;
        const kind = acct.account_type === 'liability' ? 'credit_card' : 'bank';
        const what = kind === 'bank' ? 'a bank account' : 'a credit-card account';
        if (!(await askConfirm(`${accountWords(acct)} will become ${what} and get a register. ${rowName} will import into it.`))) return;
        const button = form.querySelector('button[type=submit]');
        button.disabled = true;
        try {
            await API.put(`/accounts/${acct.id}`, { detail_type: kind, bank_kind: kind });
            await BankingPage._mapFeedRow(source, row, acct.id);
            closeModal();
            toast(`${accountWords(acct)} is now ${what}. ${rowName} imports into it.`);
            BankingPage._feedsChanged();
        } catch (err) {
            button.disabled = false;
            toast(err.message, 'error');
        }
    },

    // #905: a row the bridge no longer reports, and one it reports that
    // imports nowhere yet, say so under the account's name
    _FEED_MARKS: {
        gone: '<span class="badge badge-void">Gone from SimpleFIN</span>',
        new: '<span class="badge badge-sent">New — not mapped</span>',
    },

    _renderFeedSection(feed, feeds, rows = []) {
        let body;
        // #977: the not-connected card's one teaching line, behind the
        // tortoise on its heading (the connected card's line is state and
        // stays in the open)
        let about = '';
        if (!feed.connected) {
            about = ` ${hint(`Pull transactions straight from your bank — no file exports.
                    Connect your bank at any SimpleFIN provider — the reference one is
                    <a href="https://bridge.simplefin.org" target="_blank" rel="noopener">bridge.simplefin.org</a> —
                    then paste the <strong>setup token</strong> it gives you below.
                    Your credential stays on this machine; SlowBooks Pro has no middleman server.`, 'Bank Feeds (SimpleFIN)')}`;
            body = `
                <p class="form-hint hidden" data-admin-note>An administrator connects the bank feed.</p>
                <form onsubmit="BankingPage.connectSimpleFIN(event)" data-admin>
                    <div class="form-group">
                        <label for="simplefin-token">SimpleFIN setup token</label>
                        <input type="password" id="simplefin-token" required autocomplete="off"
                               placeholder="Paste the one-time setup token">
                    </div>
                    <div class="form-actions">
                        <button type="submit" class="btn btn-primary">Connect</button>
                    </div>
                </form>`;
        } else {
            const reversed = new Set(feed.reversed || []);
            const mayMap = BankingPage._mayMap();
            const signs = (sfId) => mayMap
                ? `<label style="font-size:11px; white-space:nowrap;"><input type="checkbox" data-sfid="${escapeHtml(sfId)}" class="simplefin-reverse" data-admin
                        onchange="BankingPage.feedMapChanged(this)" ${reversed.has(sfId) ? 'checked' : ''}> Reverse signs</label>`
                : `<span style="font-size:11px;">${reversed.has(sfId) ? 'Signs reversed' : 'As the bank sends them'}</span>`;
            const marks = BankingPage._FEED_MARKS;
            BankingPage._sfFeed = feed;
            const moveTo = (a) => feed.account_map[a.id] && mayMap
                ? `<div style="margin-top:4px;"><button type="button" class="btn btn-secondary btn-sm" data-admin
                        data-sfid="${escapeHtml(a.id)}" data-row-name="${escapeHtml(a.name)}"
                        onclick="BankingPage.showSimpleFINMove(this)">Move this mapping to…</button></div>`
                : '';
            const tableRows = feed.accounts.map(a => `<tr class="simplefin-row" data-sfid="${escapeHtml(a.id)}" data-state="${escapeHtml(a.state || '')}">
                    <td>${escapeHtml(a.name)}<div style="font-size:10px; color:var(--gray-400);">${escapeHtml(a.org || '')}</div>${marks[a.state] ? `<div>${marks[a.state]}</div>` : ''}</td>
                    <td class="amount">${a.gone ? '—' : `${escapeHtml(a.balance)} ${escapeHtml(a.currency)}`}</td>
                    <td>${BankingPage._importCell('simplefin', a.id, a.name, rows, feeds, feed.account_map[a.id], ['bank', 'credit_card'], false, BankingPage._rowSaid(a, feed.accounts))}${moveTo(a)}</td>
                    <td>${signs(a.id)}</td>
                </tr>`).join('');
            body = `
                <p style="font-size:12px; margin-bottom:8px;">
                    Connected. Choose which SlowBooks Pro bank account each feed lands in; a choice is saved as you make it.
                    Sync from <a href="#/banking">Bank Accounts</a>.
                    If a feed shows a bank account's balance as negative and its deposits as withdrawals,
                    tick <em>Reverse signs</em> for it before syncing.
                    <em>Refresh accounts</em> reads the account list again (an account added at your SimpleFIN
                    provider, or a replacement card); a card that came back under a new account takes its
                    old one's place with <em>Move this mapping to…</em>, and its first sync reaches back
                    the usual three months.
                </p>
                <p class="form-hint hidden" data-admin-note>${BankingPage._onlyAdminMaps(feed.account_map)} The administrator also sets whether a feed's signs are reversed.</p>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Bank feed</th><th scope="col" class="amount">Balance</th><th scope="col">Imports into</th><th scope="col">Amounts</th></tr></thead>
                    <tbody>${tableRows}</tbody>
                </table></div>
                ${BankingPage._sfLimitsHtml(feed)}
                <div class="form-actions" style="margin-top:12px;">
                    <button class="btn btn-secondary" data-admin onclick="BankingPage.refreshSimpleFIN()">Refresh accounts</button>
                    <button class="btn btn-secondary" data-admin onclick="BankingPage.showSimpleFINUpdateToken()">Update token…</button>
                    <button class="btn btn-secondary" data-admin onclick="BankingPage.disconnectSimpleFIN()">Disconnect</button>
                </div>`;
        }
        return `<div class="card" style="margin-top:16px;">
            <div class="card-header">Bank Feeds (SimpleFIN)${about}</div>${body}</div>`;
    },

    // What a sync brings in, for this company: the accounts it syncs and the
    // first day it imports (simplefin_only_accounts, simplefin_not_before).
    // The line under the table says what is saved; What syncs… chooses, from
    // the accounts the connection offers now, read live and kept nowhere.
    _sfLimitsHtml(feed) {
        const names = {};
        (feed.accounts || []).forEach(a => { names[a.id] = a.name; });
        const only = feed.only_accounts;
        const accounts = only == null
            ? 'every account the connection offers'
            : only.map(id => (names[id] && names[id] !== id ? `${names[id]} (${id})` : id)).join(', ');
        const lines = feed.not_before
            ? `lines dated ${formatDate(feed.not_before)} or later`
            : 'every line the bank sends';
        return `<div class="simplefin-limits" role="group" aria-label="What a sync brings in" style="margin-top:12px;">
                <p style="margin:0 0 4px;"><strong>What a sync brings in:</strong> ${escapeHtml(accounts)}; ${escapeHtml(lines)}.</p>
                ${feed.limits_error ? `<p class="form-hint" role="alert" style="color:var(--danger, #b91c1c);">${escapeHtml(feed.limits_error)}.</p>` : ''}
                <p class="form-hint hidden" data-admin-note>An administrator chooses which accounts sync and the first day a sync imports.</p>
                <button type="button" class="btn btn-secondary btn-sm" data-admin onclick="BankingPage.showSimpleFINLimits()">What syncs…</button>
            </div>`;
    },

    // What syncs…: a box per account the connection offers (its name,
    // institution and id) and the first day a sync imports. The list is
    // read from SimpleFIN when the dialog opens; when it cannot be, the
    // dialog says so and the first day can still be saved.
    async showSimpleFINLimits() {
        const feed = BankingPage._sfFeed || {};
        openModal('What Syncs', '<p id="simplefin-limits-reading" role="status">Reading the account list from SimpleFIN…</p>');
        let offered = null;
        let problem = '';
        try {
            offered = await API.get('/simplefin/offered-accounts');
        } catch (err) {
            problem = err.message;
        }
        // closed, or another dialog opened, while the list was read
        if (!document.getElementById('simplefin-limits-reading')) return;
        const notBefore = offered ? offered.not_before : (feed.not_before || '');
        const boxes = offered ? offered.accounts.map((a, i) => `<div style="margin:4px 0;">
                    <input type="checkbox" id="simplefin-sync-${i}" name="sync" value="${escapeHtml(a.id)}"
                        ${a.offered ? 'data-offered="1"' : ''} ${a.syncs ? 'checked' : ''}
                        aria-describedby="simplefin-sync-${i}-about">
                    <label for="simplefin-sync-${i}" style="font-weight:normal; display:inline;">Sync ${escapeHtml(a.name || a.id)}</label>
                    <div id="simplefin-sync-${i}-about" style="font-size:11px; color:var(--gray-500); margin-left:22px;">${a.org ? escapeHtml(a.org) + ' · ' : ''}Account id ${escapeHtml(a.id)}${a.offered ? '' : ' · not offered by the connection now'}</div>
                </div>`).join('') : '';
        const accountsPart = offered
            ? `<fieldset style="border:1px solid var(--border); border-radius:4px; padding:8px 12px;" aria-describedby="simplefin-limits-accounts-help">
                    <legend style="font-size:13px; font-weight:600;">Accounts this company syncs</legend>
                    ${boxes || '<p>The connection offers no accounts.</p>'}
                    <div class="form-hint" id="simplefin-limits-accounts-help">Only the ticked accounts are asked for and kept: an account left out never reaches the account list. With every box ticked, every account syncs, one added at your SimpleFIN provider later included.</div>
                </fieldset>`
            : `<p role="alert">The account list could not be read from SimpleFIN: ${escapeHtml(String(problem).replace(/\.\s*$/, ''))}. The accounts this company syncs stay as they are; try again later. The first day can still be saved.</p>`;
        openModal('What Syncs', `
            <form onsubmit="BankingPage.saveSimpleFINLimits(event)" data-offered="${offered ? '1' : ''}">
                ${accountsPart}
                <div class="form-group" style="margin-top:12px;">
                    <label for="simplefin-not-before">Do not import lines dated before</label>
                    <input type="date" id="simplefin-not-before" name="not_before" value="${escapeHtml(notBefore)}" aria-describedby="simplefin-not-before-help">
                    <div class="form-hint" id="simplefin-not-before-help">For books moved from another program whose last weeks are already entered: no sync, Fetch older history included, brings in a line dated before this day. Leave it empty to import every line the bank sends.</div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Choices</button>
                </div>
            </form>`);
    },

    async saveSimpleFINLimits(e) {
        e.preventDefault();
        const form = e.target;
        const body = { not_before: form.not_before.value };
        const boxes = [...form.querySelectorAll('input[name=sync]')];
        if (form.dataset.offered && boxes.length) {
            const ticked = boxes.filter(box => box.checked).map(box => box.value);
            if (!ticked.length) {
                toast('Tick at least one account to sync. To stop syncing, disconnect the feed.', 'error');
                return;
            }
            const everyOffered = boxes.filter(box => box.dataset.offered).every(box => box.checked);
            body.only_accounts = everyOffered ? null : ticked;
        }
        const button = form.querySelector('button[type=submit]');
        button.disabled = true;
        try {
            await API.post('/simplefin/limits', body);
            closeModal();
            toast('Saved what a sync brings in');
            BankingPage._feedsChanged();
        } catch (err) {
            button.disabled = false;
            toast(err.message, 'error');
        }
    },

    async connectSimpleFIN(e) {
        e.preventDefault();
        const token = $('#simplefin-token').value.trim();
        if (!token) return;
        try {
            const data = await API.post('/simplefin/claim', { setup_token: token });
            toast(`Connected — found ${data.accounts.length} account(s). Now choose where each one imports.`);
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
    },

    async syncSimpleFIN() {
        try {
            // through the mapping saved in Bank feed setup (#1322): Banking
            // holds no mapping boxes, and never posts /map
            const r = await API.post('/simplefin/sync');
            toast(`Synced: ${r.imported} new, ${r.skipped} duplicates skipped`);
            if (r.warnings && r.warnings.length) toast(r.warnings[0], 'error');
            BankingPage.go('#/banking');
        } catch (err) { toast(err.message, 'error'); }
    },

    // Older history: how far back is the person's choice; how much there is
    // depends on the SimpleFIN provider. The server fetches it in slices the
    // Bridge accepts; duplicates are skipped as on any sync.
    showSimpleFINHistory() {
        openModal('Fetch older history', `
            <form onsubmit="BankingPage.fetchSimpleFINHistory(event)">
                <div class="form-group">
                    <label for="simplefin-history">Reach back ${hint(`How much history there is depends on your SimpleFIN provider: the SimpleFIN Bridge keeps
                    about 90 days, and others, such as BankSync, keep up to a year. Transactions already
                    imported are skipped; the rest wait in each account's <em>To review</em> list, where
                    anything from before your books began can be excluded.`, 'Reach back')}</label>
                    <select id="simplefin-history" name="history_months">
                        <option value="3">3 months</option>
                        <option value="6">6 months</option>
                        <option value="12" selected>12 months</option>
                    </select>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Fetch</button>
                </div>
            </form>`);
    },

    async fetchSimpleFINHistory(e) {
        e.preventDefault();
        const months = parseInt(e.target.history_months.value, 10);
        const btn = e.target.querySelector('button[type=submit]');
        if (btn) { btn.disabled = true; btn.textContent = 'Fetching…'; }
        try {
            const r = await API.post('/simplefin/sync', { history_months: months });
            closeModal();
            toast(`Fetched back to ${formatDate(r.since)}: ${r.imported} new, ${r.skipped} duplicates skipped`);
            if (r.warnings && r.warnings.length) toast(r.warnings[0], 'error');
            BankingPage.go('#/banking');
        } catch (err) {
            if (btn) { btn.disabled = false; btn.textContent = 'Fetch'; }
            toast(err.message, 'error');
        }
    },

    // Refresh accounts (#905): the bridge's account list again, balances
    // only; needs no mapping, unlike Sync Now.
    async refreshSimpleFIN() {
        try {
            const r = await API.post('/simplefin/refresh');
            const parts = [`${r.added.length} new`];
            if (r.gone.length) parts.push(`${r.gone.length} gone from SimpleFIN`);
            toast(`Account list refreshed: ${parts.join(', ')}`);
            if (r.warnings && r.warnings.length) toast(r.warnings[0], 'error');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
    },

    // Move this mapping to… (#905): a mapped row's SlowBooks account and its
    // Reverse signs choice go to another SimpleFIN account in one step, the
    // old one unmapped (a reissued card under a new account id).
    showSimpleFINMove(btn) {
        const { sfid, rowName } = btn.dataset;
        const feed = BankingPage._sfFeed || { accounts: [], account_map: {} };
        const choices = feed.accounts.filter(a => !a.gone && a.id !== sfid && !feed.account_map[a.id]);
        if (!choices.length) {
            openModal('Move this mapping', `
                <p>Every SimpleFIN account in the list already imports somewhere. If the account this mapping
                    belongs to now is new at your SimpleFIN provider, use <strong>Refresh accounts</strong> first;
                    one that imports elsewhere is set to <em>— not imported —</em> and saved first.</p>
                <div class="form-actions"><button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
            return;
        }
        openModal('Move this mapping', `
            <form onsubmit="BankingPage.moveSimpleFIN(event)" data-sfid="${escapeHtml(sfid)}">
                <p>${escapeHtml(rowName)} stops importing. The SimpleFIN account you choose imports into the same
                    SlowBooks Pro account from now on, with the same Reverse signs choice. Its first sync brings in
                    about the last three months; anything already imported is skipped.</p>
                <div class="form-group"><label for="simplefin-move-to">Move to</label>
                    <select id="simplefin-move-to" name="to_id" required>
                        ${choices.map(a => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.name)}${a.org ? ' (' + escapeHtml(a.org) + ')' : ''}</option>`).join('')}
                    </select></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Move mapping</button>
                </div>
            </form>`);
    },

    async moveSimpleFIN(e) {
        e.preventDefault();
        const form = e.target;
        const button = form.querySelector('button[type=submit]');
        button.disabled = true;
        try {
            await API.post('/simplefin/move', { from_id: form.dataset.sfid, to_id: form.to_id.value });
            closeModal();
            toast('Mapping moved');
            BankingPage._feedsChanged();
        } catch (err) {
            button.disabled = false;
            toast(err.message, 'error');
        }
    },

    // Update token (#905): a fresh setup token for the connection already
    // here; the mappings, Reverse signs choices and sync dates stay.
    showSimpleFINUpdateToken() {
        openModal('Update SimpleFIN token', `
            <form onsubmit="BankingPage.updateSimpleFINToken(event)" data-enter-submits>
                <div class="form-group"><label for="simplefin-new-token">New setup token ${hint(`Paste a new setup token from your SimpleFIN provider. Every mapping and Reverse signs choice
                    is kept; a mapped account the new connection does not report is shown as
                    <em>Gone from SimpleFIN</em>, to move to its new account or set to not imported.`, 'New setup token')}</label>
                    <input type="password" id="simplefin-new-token" name="setup_token" required autocomplete="off"
                           placeholder="Paste the one-time setup token"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Token</button>
                </div>
            </form>`);
    },

    async updateSimpleFINToken(e) {
        e.preventDefault();
        const form = e.target;
        const token = form.setup_token.value.trim();
        if (!token) return;
        const button = form.querySelector('button[type=submit]');
        button.disabled = true;
        try {
            const r = await API.post('/simplefin/update-token', { setup_token: token });
            closeModal();
            toast(`Token updated: ${Object.keys(r.account_map).length - r.missing.length} mapping(s) kept`);
            if (r.missing.length) {
                toast(`Not in the new connection: ${r.missing.map(m => m.name).join(', ')}. ` +
                    'Move each mapping to its new account, or set it to not imported.', 'error');
            }
            BankingPage._feedsChanged();
        } catch (err) {
            button.disabled = false;
            toast(err.message, 'error');
        }
    },

    async disconnectSimpleFIN() {
        if (!(await askConfirm('Disconnect the SimpleFIN bank feed? Imported transactions are kept.', { danger: true }))) return;
        try {
            await API.post('/simplefin/disconnect');
            toast('Bank feed disconnected');
            BankingPage._feedsChanged();
        } catch (err) { toast(err.message, 'error'); }
    },

    // ------------------------------------------------------------------
    // New bank account: an existing chart account flagged bank/card, or a
    // new one; plus its feed identity and an opening balance.
    // ------------------------------------------------------------------
    // `accountId`: the account a register's Import file asked for, chosen in
    // the list when it has no feed yet (2.31.2 gate, NEW-189: it opened on
    // 1000 Checking, the list's first, for every imported account).
    // `feedRow` ({source, row, rowName}): a bank feed row's + New bank
    // account (#718); the account the dialog makes is where it imports.
    // `importAfter`: the register's Import file asked for the feed, so
    // Create goes back to that register and on to its import, not to
    // Banking (2.31.2 gate, NEW-189's return, #813).
    async showAccountForm(accountId = null, feedRow = null, importAfter = false) {
        BankingPage._accountFormFeedRow = feedRow;
        BankingPage._accountFormImportFor = importAfter && accountId != null ? accountId : null;
        const [bankAccts, feeds] = await Promise.all([
            API.get('/accounts?bank=1&active_only=true'),
            API.get('/banking/accounts'),
        ]);
        const taken = new Set(feeds.map(f => f.account_id));
        // Mercury feeds bank accounts only; a LedgerSync row says which of
        // the two it is
        const rowKinds = feedRow ? BankingPage._rowKinds(feedRow.source, feedRow.kinds) : ['bank', 'credit_card'];
        const free = bankAccts.filter(a => !taken.has(a.id) && rowKinds.includes(a.bank_kind));
        BankingPage._accountFormChoices = free;
        const opts = free.map(a => `<option value="${a.id}">${accountLabel(a)} (${BankingPage._kindLabel(a.bank_kind)})</option>`).join('');
        openModal('New Bank Account', `
            <form onsubmit="BankingPage.saveAccount(event)" data-amount-form>
                <div class="form-grid">
                    <div class="form-group full-width"><label>Ledger account *</label>
                        <select name="account_id" aria-describedby="acct-choice-note" onchange="BankingPage._toggleNewAcct(this); BankingPage._showLedgerBalance(this.form)">
                            ${opts}<option value="__new__">+ Create a new chart account…</option>
                        </select>
                        <div id="acct-choice-note" style="font-size:11px; margin-top:4px;" role="status"></div></div>
                    <div id="new-acct-fields" class="form-group full-width" style="display:${free.length ? 'none' : 'block'};">
                        <div class="form-grid">
                            <div class="form-group"><label>Account name</label><input name="new_name"></div>
                            <div class="form-group"><label>Account number</label><input name="new_number" placeholder="e.g. 1020"></div>
                            <div class="form-group"><label>Kind</label>
                                <select name="new_kind">${rowKinds.includes('bank') ? '<option value="bank">Bank (asset)</option>' : ''}${rowKinds.includes('credit_card') ? '<option value="credit_card">Credit card (liability)</option>' : ''}</select></div>
                        </div>
                    </div>
                    <div class="form-group"><label>Feed / statement name *</label>
                        <input name="name" required placeholder="e.g. Numerica Operating"></div>
                    <div class="form-group"><label>Bank name</label>
                        <input name="bank_name"></div>
                    <div class="form-group"><label>Last 4 digits</label>
                        <input name="last_four" maxlength="4"></div>
                    <div class="form-group"><label>Statement balance ${hint('What the statement says on the As-of date: cash in the bank, or the amount owed on a card. Posted against the opening-balance offset account (3900) — unless the books already carry this account, when only a difference you confirm is posted.', 'Statement balance')}</label>
                        <input name="opening_balance" class="money" type="number" step="any" value="0" oninput="this.dataset.touched = '1'">
                        <div id="acct-ledger-note" style="font-size:11px; margin-top:4px;" role="status"></div></div>
                    <div class="form-group"><label>As of</label>
                        <input name="opening_date" type="date" value="${todayISO()}" onchange="BankingPage._showLedgerBalance(this.form)"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Bank Account</button>
                </div>
            </form>`);
        const sel = document.querySelector('select[name=account_id]');
        if (!free.length) { if (sel) sel.value = '__new__'; }
        else if (sel && accountId != null && free.some(a => a.id === accountId)) sel.value = String(accountId);
        if (sel) {
            BankingPage._sayAccountChoice(sel);
            BankingPage._showLedgerBalance(sel.form);
        }
    },

    _toggleNewAcct(sel) {
        const box = $('#new-acct-fields');
        if (box) box.style.display = sel.value === '__new__' ? 'block' : 'none';
        BankingPage._sayAccountChoice(sel);
    },

    // What Save will do with the account chosen, said under the list: the
    // form opens on an account already in the chart, and someone expecting
    // a new one saw nothing appear (#1708).
    _sayAccountChoice(sel) {
        const note = $('#acct-choice-note');
        if (!note) return;
        const acct = BankingPage._formAccount(sel.value);
        note.textContent = acct
            ? `These bank details will be added to your existing account: ${acct.name}. No new account is created.`
            : 'A new account will be created with these bank details.';
    },
    _formAccount(value) {
        return (BankingPage._accountFormChoices || []).find(a => String(a.id) === String(value)) || null;
    },

    // What the books already say about the chosen account on the As-of
    // date, shown beside the statement balance. Savings that already held
    // $300 from a transfer took a second $300 when the statement balance
    // was posted blind (exploratory 2.17.3, W-H6): the ledger's figure is
    // the starting value now, so a matching statement posts nothing.
    async _showLedgerBalance(form) {
        const note = $('#acct-ledger-note');
        if (!form || !note) return;
        const accountId = form.account_id.value;
        const untouched = !form.opening_balance.dataset.touched;
        note.textContent = '';
        if (!accountId || accountId === '__new__') {
            if (untouched) form.opening_balance.value = '0';
            return;
        }
        const asOf = form.opening_date.value || todayISO();
        try {
            const led = await API.get(`/banking/ledger-balance?account_id=${accountId}&as_of=${asOf}`);
            if (form.account_id.value !== accountId) return;  // changed meanwhile
            if (untouched) form.opening_balance.value = led.has_postings ? Number(led.balance).toFixed(2) : '0';
            if (!led.has_postings) return;
            note.textContent = `The books already show ${formatCurrency(led.balance)} in ${led.account_name} on ${formatDate(led.as_of)}. Enter the statement's figure: if it differs, you'll be asked before the difference is posted.`;
        } catch (err) { /* the note is a courtesy; the server still guards the save */ }
    },

    async saveAccount(e) {
        e.preventDefault();
        const form = e.target;
        try {
            let accountId = form.account_id.value;
            const existing = BankingPage._formAccount(accountId);
            let done = existing ? `Bank details added to your existing account: ${existing.name}.` : 'Bank details added.';
            if (accountId === '__new__') {
                const kind = form.new_kind.value;
                const created = await API.post('/accounts', {
                    name: form.new_name.value,
                    account_number: form.new_number.value || null,
                    account_type: kind === 'credit_card' ? 'liability' : 'asset',
                    bank_kind: kind,
                });
                accountId = created.id;
                done = `New account created: ${form.new_name.value}. Its bank details are saved.`;
            }
            const body = {
                name: form.name.value,
                account_id: parseInt(accountId, 10),
                bank_name: form.bank_name.value || null,
                last_four: form.last_four.value || null,
                opening_balance: form.opening_balance.value || '0',
                opening_date: form.opening_date.value || null,
            };
            try {
                await API.post('/banking/accounts', body);
            } catch (err) {
                // The ledger already carries this account and the statement
                // differs: say both figures, and post only the difference
                // when the user says so.
                if (!(err.status === 409 && err.detail && err.detail.code === 'ledger_has_balance')) throw err;
                if (!(await askConfirm(`${err.detail.message}\n\nPost the ${formatCurrency(Number(err.detail.difference))} difference now?`))) {
                    toast('Nothing was created. Enter the balance the books already show to post nothing.', 'error');
                    return;
                }
                await API.post('/banking/accounts', { ...body, post_difference: true });
            }
            const feedRow = BankingPage._accountFormFeedRow;
            BankingPage._accountFormFeedRow = null;
            if (feedRow) {
                // the page under the dialog still holds the other rows' choices
                await BankingPage._mapFeedRow(feedRow.source, feedRow.row, parseInt(accountId, 10));
                toast(`${done} ${feedRow.rowName} imports into it.`);
            } else {
                toast(done);
            }
            closeModal();
            const importFor = BankingPage._accountFormImportFor;
            BankingPage._accountFormImportFor = null;
            if (importFor != null && parseInt(accountId, 10) === importFor) {
                await BankingPage.go(`#/banking/${importFor}`);
                await BankingPage.showOFXImport(importFor);
                return;
            }
            // from a feed row, the setup is where it was asked (#1322)
            if (feedRow) BankingPage._feedsChanged();
            else BankingPage.go('#/banking');
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    // ------------------------------------------------------------------
    // The register — route #/banking/:accountId?start_date=…&end_date=…&class_id=…
    // ------------------------------------------------------------------
    // The register's filters (#236): a date range and a class, carried in
    // the address (replaced in place when changed, so Back never walks
    // through them) and sent to the service, which computes the balance
    // brought forward under the same class test.
    _regFilter: { start_date: '', end_date: '', class_id: '' },
    // the class column's rule and the classes, read through a guard: the
    // register is also drawn in a test probe that loads this file alone
    _lineClassShown() { return typeof Nonprofit !== 'undefined' && Nonprofit.lineClassShown(); },
    _classes_() { return (typeof Nonprofit !== 'undefined' && Nonprofit._funds) || BankingPage._classes || []; },
    _regFilterId: null,  // the register it is for

    // The From date each register was last read from (#663), so one worked
    // from the start of the month opens there, the date in its From box.
    // Kept in this browser, as a list keeps its Show choice, by sign-in,
    // company and account; Clear, or a From emptied, forgets it. The
    // company is the file (or database) the server says is open
    // (/api/companies, asked once a page load): account ids start again in
    // every company file, a rename leaves the file as it was, and a company
    // with no name yet, or still called My Company, has one too, where
    // /api/auth/status names neither. Failing a file, the company's name
    // (whose it is, as the Recent list keys its own); a company with
    // neither keeps no From, so two of them never share one.
    _companyFile: null,
    _companyAsked: null,
    _openCompany() {
        if (!BankingPage._companyAsked) {
            BankingPage._companyAsked = Promise.resolve()
                .then(() => API.get('/companies'))
                .then(list => {
                    const open = (Array.isArray(list) ? list : []).find(c => c && c.is_current);
                    return open ? String(open.file || open.database_name || '') : '';
                })
                .catch(() => '')
                .then(file => { BankingPage._companyFile = file; return file; });
        }
        return BankingPage._companyAsked;
    },
    _fromKey(id) {
        const owner = (typeof App !== 'undefined' && App._tabsOwner) || '';
        const bar = owner.indexOf('|');  // "user|company name"; a username has no |
        const user = bar < 0 ? '' : owner.slice(0, bar);
        const name = bar < 0 ? owner : owner.slice(bar + 1);
        const file = BankingPage._companyFile;
        const company = file ? `file:${file}` : name ? `name:${name}` : '';
        return company ? `slowbooks-register-from:${user}|${company}:${id}` : null;
    },
    // A From kept for a day after today is not used: it would open the
    // register on nothing yet, wherever the link came from.
    _lastFrom(id) {
        try {
            const key = BankingPage._fromKey(id);
            const v = (key && localStorage.getItem(key)) || '';
            return BankingPage._likelyDate(v) && v <= todayISO() ? v : '';
        } catch (e) { return ''; }
    },
    // A From with a year no books hold (a year typed a digit at a time), or
    // after today (a look at checks dated ahead), is not kept; the one kept
    // before it stays.
    _keepFrom(id, date) {
        try {
            const key = BankingPage._fromKey(id);
            if (!key) return;
            if (!date) localStorage.removeItem(key);
            else if (BankingPage._likelyDate(date) && date <= todayISO()) localStorage.setItem(key, date);
        } catch (e) { /* not kept: the next visit opens on every date */ }
    },

    // Hide voided (#694): the register leaves out its voided entries and
    // the reversals that voided them (the service marks both `voided`),
    // off unless chosen. Kept in this browser by sign-in, as the From is,
    // for every register and company: a way of reading the register, not a
    // filter of one account's. Store (utils.js) survives a window with no
    // localStorage; the guard, a probe that loads this file alone.
    _hideVoidedKey() {
        const owner = (typeof App !== 'undefined' && App._tabsOwner) || '';
        const bar = owner.indexOf('|');
        return `slowbooks-register-hide-voided:${bar < 0 ? '' : owner.slice(0, bar)}`;
    },
    _hidingVoided() {
        return typeof Store !== 'undefined' && Store.get(BankingPage._hideVoidedKey()) === '1';
    },
    _withoutVoided(entries) {
        let off = 0;
        const shown = [];
        for (const e of entries) {
            if (e.voided) { off += Number(e.amount) || 0; continue; }
            shown.push(off ? { ...e, balance: Math.round((Number(e.balance) - off) * 100) / 100 } : e);
        }
        return shown;
    },
    // The box changed: kept, and the register drawn again on its own
    // filter and scroll, the keyboard back on the box.
    async regHideVoided(box, id) {
        if (typeof Store !== 'undefined') {
            if (box.checked) Store.set(BankingPage._hideVoidedKey(), '1');
            else Store.remove(BankingPage._hideVoidedKey());
        }
        const keyboard = typeof App !== 'undefined' && typeof App.keyboardFocus === 'function' && App.keyboardFocus();
        await BankingPage._backToRegister(id);
        const again = document.getElementById('reg-hide-voided');
        if (again) focusFor(again, keyboard);
    },

    // How the register is read (#903): its order (Oldest first, as a
    // ledger reads, or Newest first) and where it opens (its newest
    // entries, #728, or the top of the page, where To review is). Kept in
    // this browser by sign-in for every register and company, as Hide
    // voided is. Open at not chosen: the top of the page while lines wait
    // in To review, the newest entries otherwise.
    _regPrefKey(name) {
        const owner = (typeof App !== 'undefined' && App._tabsOwner) || '';
        const bar = owner.indexOf('|');
        return `slowbooks-register-${name}:${bar < 0 ? '' : owner.slice(0, bar)}`;
    },
    _regPref(name) {
        return typeof Store !== 'undefined' ? Store.get(BankingPage._regPrefKey(name)) : null;
    },
    _keepRegPref(name, value) {
        if (typeof Store === 'undefined') return;
        if (value) Store.set(BankingPage._regPrefKey(name), value);
        else Store.remove(BankingPage._regPrefKey(name));
    },
    _newestFirst() { return BankingPage._regPref('sort') === 'newest'; },
    _openAtChosen() {
        const v = BankingPage._regPref('open-at');
        return v === 'newest' || v === 'top' ? v : '';
    },
    // The order changed: kept, and the register drawn again in place, the
    // keyboard back on the box.
    async regSortChanged(sel, id) {
        BankingPage._keepRegPref('sort', sel.value === 'newest' ? 'newest' : '');
        const keyboard = typeof App !== 'undefined' && typeof App.keyboardFocus === 'function' && App.keyboardFocus();
        await BankingPage._backToRegister(id);
        const again = document.getElementById('reg-sort');
        if (again) focusFor(again, keyboard);
    },
    // Where it opens: kept for the next opening; the page stays put.
    regOpenAtChanged(sel) {
        BankingPage._keepRegPref('open-at', sel.value === 'newest' || sel.value === 'top' ? sel.value : '');
    },
    // Where the newest entries are: the foot of the page read oldest first,
    // the entry row under the filter bar read newest first.
    _scrollToNewest() {
        const box = document.getElementById('content');
        if (!box) return;
        const bar = document.getElementById('reg-filters');
        if (BankingPage._newestFirst() && bar) {
            box.scrollTop += bar.getBoundingClientRect().top - box.getBoundingClientRect().top - 8;
        } else {
            box.scrollTop = box.scrollHeight;
        }
    },
    // Jump to top / Jump to newest (#903). From the keyboard the focus goes
    // too: to the entry row's date (or the Sort box, the row hidden) for
    // the newest, to the page's heading for the top.
    jumpRegister(where) {
        const keyboard = typeof App !== 'undefined' && typeof App.keyboardFocus === 'function' && App.keyboardFocus();
        const box = document.getElementById('content');
        let to = null;
        if (where === 'top') {
            if (box) box.scrollTop = 0;
            to = document.querySelector('#page-content .page-header h2');
        } else {
            BankingPage._scrollToNewest();
            const qe = document.getElementById('qe-date');
            to = qe && qe.offsetParent !== null ? qe : document.getElementById('reg-sort');
        }
        if (keyboard && to) {
            if (to.tagName === 'H2' && !to.hasAttribute('tabindex')) to.setAttribute('tabindex', '-1');
            try { to.focus({ preventScroll: true, focusVisible: true }); } catch (e) { /* stays */ }
        }
    },
    // The To review count, a link to the list (#903): the list comes into
    // view and takes the focus, as a skip link's target does.
    jumpToReview(e) {
        if (e) e.preventDefault();
        const panel = document.getElementById('reg-review');
        if (!panel) return false;
        if (typeof panel.scrollIntoView === 'function') panel.scrollIntoView({ block: 'start' });
        try { panel.focus({ preventScroll: true }); } catch (err) { /* stays */ }
        return false;
    },

    // A date the register takes from its boxes, its address or the From it
    // keeps (#663): a real date in a year the books can hold, 1900 to 2199
    // (the years a request may carry, app/schemas/common.py). A year typed
    // a digit at a time reads 0002, 0020 and 0202 before it is 2026.
    _likelyDate(v) {
        const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(v || ''));
        if (!m || +m[1] < 1900 || +m[1] > 2199) return false;
        const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
        return d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3];
    },
    _yearsSaid: 'the year must be between 1900 and 2199',

    // The address of a register opened to show an entry dated `date`
    // (#663): on the From it keeps, as any link to it opens, unless that is
    // after the entry's date and would leave the entry out; then from the
    // entry's own date. With no From kept it opens on every date.
    // `showVoided` (a voided entry asked for, W-113) adds show_voided=1: that
    // load draws the voided rows though Hide voided is the choice kept.
    async hrefShowing(accountId, date, { showVoided = false } = {}) {
        await BankingPage._openCompany();
        const id = Number(accountId);
        const from = BankingPage._lastFrom(id);
        const start = from && date && from > date ? String(date) : from;
        const q = [start ? `start_date=${encodeURIComponent(start)}` : '', showVoided ? 'show_voided=1' : ''].filter(Boolean).join('&');
        return `#/banking/${id}${q ? `?${q}` : ''}`;
    },

    _regFilterFrom(query) {
        const q = query || {};
        // a date that is not one, or From after To, is said so and ignored
        const dates = datesFromQuery(q);
        // and one in a year no books hold (#663)
        for (const key of ['start_date', 'end_date']) {
            if (dates[key] && !BankingPage._likelyDate(dates[key])) {
                toast(`${key} in the address is out of range (${dates[key]}): ${BankingPage._yearsSaid} — ignored`, 'error');
                dates[key] = '';
            }
        }
        return {
            ...dates,
            // no class filter while Classes is turned off (#1648)
            class_id: ClassPick.shown() && /^\d+$/.test(q.class_id || '') ? q.class_id : '',
        };
    },

    _regUrl(id) {
        // one register's filter is not carried to another
        const f = String(BankingPage._regFilterId) === String(id) ? BankingPage._regFilter : {};
        const q = ['start_date', 'end_date', 'class_id'].filter(k => f[k]).map(k => `${k}=${encodeURIComponent(f[k])}`).join('&');
        return `#/banking/${id}${q ? `?${q}` : ''}`;
    },

    // A filter change, typed or chosen. From after To is refused before
    // the address is touched, as the reports refuse it (W-4: written to
    // the address first, the dates came back through datesFromQuery as
    // "in the address … both ignored", and both boxes were emptied):
    // said, with the filter kept, and the boxes put back to it — the
    // register, and its address, stay on that filter. A date half typed,
    // or in a year no books hold, is refused the same way, box by box
    // (#663).
    regFilterChanged(id, filter = null) {
        const was = BankingPage._regFilter;
        let refused = false;
        const typed = (sel, word, kept) => {
            const box = $(sel);
            const why = BankingPage._dateRefused(box, word);
            if (!why) return (box && box.value) || '';
            refused = true;
            toast(`${why} — kept ${BankingPage._keptWords(was)}`, 'error');
            BankingPage._putBack(box, kept);
            return kept || '';
        };
        const next = filter || {
            start_date: typed('#reg-start', 'From', was.start_date),
            end_date: typed('#reg-end', 'To', was.end_date),
            class_id: $('#reg-class')?.value || '',
        };
        if (reversedRangeRefused(next.start_date, next.end_date, { start: was.start_date, end: was.end_date })) {
            const startEl = $('#reg-start');
            const endEl = $('#reg-end');
            if (startEl) startEl.value = was.start_date;
            if (endEl) endEl.value = was.end_date;
            return;
        }
        // a date refused and nothing else changed: the register stays as it is
        if (refused && ['start_date', 'end_date', 'class_id'].every(k => (next[k] || '') === (was[k] || ''))) return;
        BankingPage._regFilter = next;
        BankingPage._regFilterId = id;
        BankingPage._keepFrom(id, next.start_date);
        const url = BankingPage._regUrl(id);
        if ((location.hash || '#/') !== url) history.replaceState(history.state, '', url);
        return App.navigate(url);
    },

    regClear(id) {
        BankingPage.regFilterChanged(id, { start_date: '', end_date: '', class_id: '' });
    },

    // Why a date box's date is not one to apply (#663), or '': a date half
    // typed (a part left empty), or one in a year no books hold.
    _dateRefused(box, word) {
        if (!box) return '';
        if (!box.value) return box.validity && box.validity.badInput ? `The ${word} date is not complete` : '';
        return BankingPage._likelyDate(box.value) ? '' : `The ${word} date's year, ${box.value.slice(0, 4)}, is out of range: ${BankingPage._yearsSaid}`;
    },

    // The filter in use, as a refusal names what it kept (reversedRangeRefused).
    _keptWords(f) {
        return f.start_date && f.end_date ? `${formatDate(f.start_date)} to ${formatDate(f.end_date)}`
            : f.start_date ? `from ${formatDate(f.start_date)}`
                : f.end_date ? `to ${formatDate(f.end_date)}` : 'every date';
    },

    // A date box back on a date. Emptied, its type goes to text and back:
    // WebKit left the parts of a half typed date in a box only emptied
    // (settings.js clearClosingDate).
    _putBack(box, date) {
        if (!box) return;
        if (date) { box.value = date; return; }
        box.type = 'text';
        box.value = '';
        box.type = 'date';
    },

    // From and To apply as a text box's change does (#663): on Enter, or
    // when the filter bar is left, not at each whole date a box makes while
    // one is typed. Chromium and WebView2 fire change on the first
    // keystroke that forms a date, and the register drawn again on it cut
    // the typing short (11 typed into the month gave January, a day from 10
    // up became 1 to 3, a year 0002) and kept that From for every later
    // visit. A date picked from the calendar, or stepped with the date keys
    // (+ - T M H Y R), applies at once, as the other date filters apply
    // their change: nothing is being typed. Moving between From, To, the
    // class and Clear is staying in the bar, so From and To typed one after
    // the other apply together.
    regFiltersKey(e, id) {
        if (e.key === 'Tab') { BankingPage._tabbed = e.shiftKey ? 'back' : 'on'; return; }
        BankingPage._tabbed = null;
        const box = e.target;
        if ((box.id !== 'reg-start' && box.id !== 'reg-end') || e.defaultPrevented) return;
        if (e.key === 'Enter') {
            e.preventDefault();
            BankingPage._applyDates(id, { focus: box.id });
        } else if (BankingPage._editsDate(e)) {
            box.dataset.typed = '1';
        }
    },

    // A key that changes a date box's month, day or year as typed: a digit,
    // Backspace or Delete, an arrow up or down; not Tab, Enter, the arrows
    // across, nor a key held with Ctrl, Alt or Cmd.
    _editsDate(e) {
        if (e.ctrlKey || e.altKey || e.metaKey) return false;
        return /^[0-9]$/.test(e.key) || ['Backspace', 'Delete', 'ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.key);
    },

    // A press on a box: its calendar opening, or a click into a part of it.
    // What is picked from the calendar applies at once.
    regDatePointer(box) { delete box.dataset.typed; },

    regDateChanged(box, id) {
        if (box.dataset.typed) return;  // typed: on Enter, or when the bar is left
        BankingPage._applyDates(id, { focus: document.activeElement === box ? box.id : null });
    },

    // The bar left. Not when the focus only moved within it, or the window
    // lost it, or the page is going. Left by the keyboard, the register is
    // drawn again and the keyboard goes on past the bar. Left by a click on
    // a link or a button, the dates apply once that click is done, and not
    // if it took the page elsewhere (Back, the sidebar): drawn then, the
    // register could land over the page the click opened.
    regFiltersLeft(e, id) {
        const bar = e.currentTarget;
        const to = e.relatedTarget;
        const past = BankingPage._tabbed;
        BankingPage._tabbed = null;
        if ((to && bar.contains(to)) || bar.contains(document.activeElement)) return;
        if (!document.contains(bar) || !BankingPage._onRegister(id) || !BankingPage._datesTyped()) return;
        const keyboard = typeof App !== 'undefined' && typeof App.keyboardFocus === 'function' && App.keyboardFocus();
        if (!keyboard && to && to.closest && to.closest('a[href], button')) BankingPage._applyAfterClick(id);
        else BankingPage._applyDates(id, { focus: to && to.id ? to.id : null, past: keyboard ? past : null });
    },

    // Whether a date box holds what the register is not on: a date typed
    // and not applied yet, or one half typed. Never on a bar a newer drawing
    // of the register is replacing: that drawing has the filter already
    // (Clear, a save), and Chromium's focusout as the old bar is taken away
    // read its old dates as typed.
    _datesTyped() {
        const bar = document.getElementById('reg-filters');
        if (!bar || bar.dataset.drawn !== String(BankingPage._drawing)) return false;
        const f = BankingPage._regFilter;
        return [['reg-start', 'start_date'], ['reg-end', 'end_date']].some(([el, k]) => {
            const box = document.getElementById(el);
            return !!box && (!!(box.validity && box.validity.badInput) || (box.value || '') !== (f[k] || ''));
        });
    },

    _applyDates(id, { focus = null, past = null } = {}) {
        ['reg-start', 'reg-end'].forEach(k => { const box = document.getElementById(k); if (box) delete box.dataset.typed; });
        if (!BankingPage._datesTyped()) return;
        const drawn = BankingPage.regFilterChanged(id);
        if (drawn && (focus || past)) drawn.then(() => BankingPage._focusAfterDates(focus, past));
    },

    _applyAfterClick(id) {
        if (BankingPage._afterClick) document.removeEventListener('click', BankingPage._afterClick, true);
        const after = () => {
            document.removeEventListener('click', after, true);
            BankingPage._afterClick = null;
            setTimeout(() => { if (BankingPage._onRegister(id)) BankingPage._applyDates(id); }, 0);
        };
        BankingPage._afterClick = after;
        document.addEventListener('click', after, true);
    },

    // The keyboard where it was once the register is drawn again: in the
    // box Enter was pressed in, on the control it moved to, or past the bar
    // (the stop after it, or before it for Shift+Tab). Focus the redraw did
    // not take (a box outside the page) is left where it is.
    _focusAfterDates(focus, past) {
        const active = document.activeElement;
        if (active && active !== document.body && document.contains(active)) return;
        let el = focus ? document.getElementById(focus) : null;
        const page = document.getElementById('page-content');
        const bar = document.getElementById('reg-filters');
        if (!el && past && page && bar) {
            const after = past === 'on';
            const side = [...page.querySelectorAll(_TAB_SEL)]
                .filter(s => !bar.contains(s) && !!(bar.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING) === after);
            if (!after) side.reverse();
            el = side.find(s => s.tabIndex >= 0 && !s.matches(':disabled') && _drawn(s)) || null;
        }
        if (el) focusFor(el, true);
    },

    // Back to the register after a change made on it (#663): on its own
    // dates and class, which the bare address dropped, with the page where
    // it was and, given an entry, that entry's row in view: scrolled to
    // only when it is not, so a row on screen stays where it was.
    async _backToRegister(accountId, { txnId = null, top = null } = {}) {
        const box = document.getElementById('content');
        const at = top === null ? (box ? box.scrollTop : 0) : top;
        await BankingPage.go(BankingPage._regUrl(accountId));
        const row = txnId ? document.querySelector(`#page-content tr[data-txn="${Number(txnId)}"]`) : null;
        if (box) box.scrollTop = at;
        if (row && typeof row.scrollIntoView === 'function') row.scrollIntoView({ block: 'nearest' });
        return row;
    },

    // After + Entry, Edit or Transfer saves on the register: the dialog
    // closes and the entry comes into view. One the dates leave out was
    // said with the save's toast; one the class leaves out is said here.
    async _showSaved(accountId, txnId, outside) {
        const box = document.getElementById('content');
        const top = box ? box.scrollTop : 0;
        closeModal();
        const row = await BankingPage._backToRegister(accountId, { txnId, top });
        const cls = (BankingPage._ctx || {}).className;
        if (!row && !outside && cls && BankingPage._regFilter.class_id && document.getElementById('reg-class')) {
            toast(`This entry is not in ${T('class').toLowerCase()} ${cls}, so the register does not show it.`);
        }
    },

    // The register drawn (#728): opened, it shows the newest entries and
    // the entry row; drawn again in place (a filter changed by hand) the
    // page stays where it was. A save's way back (_backToRegister) puts its
    // own place after this. Only the scroll moves: nothing takes the focus.
    // Open at (#903) can choose the top of the page instead; not chosen,
    // the register opens there while lines wait in To review.
    mountRegister() {
        if (!BankingPage._openAtEnd) return;
        BankingPage._openAtEnd = false;
        const at = BankingPage._openAtChosen() || (BankingPage._reviewWaiting ? 'top' : 'newest');
        const box = document.getElementById('content');
        if (at === 'top') { if (box) box.scrollTop = 0; } else BankingPage._scrollToNewest();
    },

    // Whether the page under any dialog open is this account's register.
    _onRegister(id) {
        return App.parseHash(location.hash).path === `/banking/${id}`;
    },

    _drawing: 0,  // each drawing of a register, its filter bar marked with it

    async renderRegister(accountId, query) {
        const id = parseInt(accountId, 10);
        const drawing = ++BankingPage._drawing;
        // opened, not drawn again in place (#728): the page under it is not
        // this register (a filter changed, a save, a void redraw it in place)
        const bar = document.querySelector('#reg-filters');
        BankingPage._openAtEnd = !(bar && bar.dataset.account === String(id));
        const q = query || {};
        await BankingPage._openCompany();  // whose From is kept
        const f = BankingPage._regFilterFrom(q);
        // no dates in the address: the From date this register was last
        // read from (#663); a From in the address is the one kept
        if (!q.start_date && !q.end_date) f.start_date = BankingPage._lastFrom(id);
        else if (f.start_date) BankingPage._keepFrom(id, f.start_date);
        BankingPage._regFilter = f;
        BankingPage._regFilterId = id;
        // a date the address carried that was refused (not one, From after
        // To) is not kept on the bar: the address reads the dates in use, so
        // a reload does not toast again (NEW-35 review)
        {
            const want = BankingPage._regUrl(id);
            if ((location.hash || '') !== want && (location.hash || '').startsWith(`#/banking/${id}`)) {
                history.replaceState(history.state, '', want);
                if (window.App && App.addressShown) App.addressShown();
            }
        }
        const filterQs = Object.entries(f).filter(([, v]) => v).map(([k, v]) => `&${k}=${encodeURIComponent(v)}`).join('');
        const [reg, overview, classes, chartAll, vendors, customers, jobs, , kept] = await Promise.all([
            API.get(`/banking/check-register?account_id=${id}${filterQs}`),
            API.get('/banking/overview'),
            API.get('/classes?include_archived=true').catch(() => []),
            API.get('/accounts').catch(() => []),
            API.get('/vendors?active_only=true').catch(() => null),
            API.get('/customers?active_only=true&tree=1').catch(() => null),
            API.get('/jobs').catch(() => []),
            // the review rows' Cost Code and Cost Type (#1501)
            BankingPage._loadCosts().catch(() => null),
            // the statements and check images a bank feed has kept for this
            // account, asked for with the rest; none when the answer is
            // anything but the four lists
            API.get(`/ledgersync/documents/register?account_id=${id}`).catch(() => null),
        ]);
        const had = kept && typeof kept === 'object' && !Array.isArray(kept) ? kept : {};
        BankingPage._documents = {
            statements: Array.isArray(had.statements) ? had.statements : [],
            lines: had.lines && typeof had.lines === 'object' ? had.lines : {},
            entries: had.entries && typeof had.entries === 'object' ? had.entries : {},
            unmatched: Array.isArray(had.unmatched) ? had.unmatched : [],
        };
        // the whole chart names a sub-account by its path; the active
        // accounts are the ones offered
        BankingPage._chartAll = chartAll;
        const chart = chartAll.filter(a => a.is_active !== false);
        BankingPage._accounts = chart;
        BankingPage._setVendors(vendors);
        BankingPage._customerNames = customers ? new Set(customers.map(c => c.name.toLowerCase())) : null;
        // the class, job and name boxes of the review rows and the entry row
        // (#671) draw from these: the classes as the forms read them
        // (Nonprofit.lineClassShown), the jobs, the active customers
        if (typeof Nonprofit !== 'undefined') Nonprofit._funds = Array.isArray(classes) ? classes : [];
        BankingPage._classes = Array.isArray(classes) ? classes : [];
        BankingPage._jobs = Array.isArray(jobs) ? jobs : [];
        if (customers) BankingPage._customers = customers;
        const info = overview.find(a => a.account_id === id) || {};
        const feed = info.feed || null;
        const kind = reg.bank_kind;
        const [outLabel, inLabel] = BankingPage._cols(kind);
        let review = [];
        // the whole queue: a year fetched from a feed can be more than a page
        if (feed) review = await fetchAllPages(`/banking/transactions?bank_account_id=${feed.bank_account_id}&status=unmatched`);
        BankingPage._reviewWaiting = review.length > 0;  // where it opens (#903)
        // the lines set aside, by the user or by an import as already in
        // the books, for Show excluded (W-116)
        const excluded = feed ? await API.get(`/banking/accounts/${feed.bank_account_id}/feed/excluded`).catch(() => null) : null;
        // the class chosen, for + Entry to take (#663): one archived is not
        // in the form's list, so a new entry is not given it
        const chosen = f.class_id ? classes.find(c => String(c.id) === f.class_id) || null : null;
        BankingPage._ctx = { accountId: id, accountName: reg.account_name, feedId: feed ? feed.bank_account_id : null, kind, lastReconciled: info.last_reconciled || null, className: reg.class_name || '', classId: chosen && !chosen.is_archived ? chosen.id : null };

        let html = `
            <div class="page-header">
                <h2>${escapeHtml(reg.account_name)} <span style="font-size:11px; color:var(--gray-400);">${accountLabel(reg, '', '') ? accountLabel(reg, '', '') + ' · ' : ''}${BankingPage._kindLabel(kind)}</span></h2>
                <div class="btn-group">
                    <button class="btn btn-secondary" onclick="BankingPage.go('#/banking')">Back</button>
                    <button class="btn btn-primary" onclick="BankingPage.showEntryForm(${id})">+ Entry</button>
                    <button class="btn btn-secondary" onclick="BankingPage.showTransferForm(${id})">New Transfer</button>
                    <button class="btn btn-secondary" onclick="BankingPage.showOFXImport(${id})">Import file</button>
                    ${feed ? `<button class="btn btn-secondary" onclick="BankingPage.findMatches(${feed.bank_account_id}, ${id})">Find matches</button>` : ''}
                    <button class="btn btn-secondary" onclick="BankingPage.startReconcile(${id})">Reconcile</button>
                    <button class="btn btn-secondary" onclick="BankingPage.showReconciliations(${id})">Reconciliations…</button>
                    ${BankingPage._documents.statements.length ? `<button type="button" class="btn btn-secondary" id="reg-statements" onclick="BankingPage.showStatements()">Statements…</button>` : ''}
                </div>
            </div>
            <div class="card-grid" style="margin-bottom:16px;">
                <div class="card"><div class="card-header">${kind === 'credit_card' ? 'Amount owed' : 'Balance'}</div>
                    <div class="card-value">${formatCurrency(reg.balance)}</div></div>
                <div class="card"><div class="card-header">To review</div>
                    <div class="card-value">${review.length ? `<a href="#/banking/${id}" id="reg-review-count" style="color:inherit;" onclick="return BankingPage.jumpToReview(event)" aria-label="${review.length} to review: go to the To review list">${review.length}</a>` : review.length}</div>
                    <div style="font-size:11px; color:var(--gray-500);">${feed ? 'statement lines not yet in the books' : 'no bank feed on this account'}</div></div>
                ${info.last_reconciled ? `<div class="card"><div class="card-header">Last reconciled</div><div class="card-value" style="font-size:16px;">${formatDate(info.last_reconciled)}</div></div>` : ''}
            </div>`;

        if (review.length) html += BankingPage._reviewPanel(review, feed.bank_account_id, id, kind);
        if (excluded && excluded.count > 0) html += BankingPage._excludedPanel(excluded, id);
        html += BankingPage._unmatchedImagesPanel(BankingPage._documents.unmatched);

        const filtered = !!(f.start_date || f.end_date || f.class_id);
        // voided entries and their reversals left out of the rows drawn
        // (#694). The running balance is the service's, from every line,
        // less what the voided lines above a row moved it: a void and its
        // reversal (posted on the void's date) come to nothing, so past
        // the pair each row shown has the ledger's balance, and a row
        // between them reads as the rows shown add up, a void as nothing.
        // A voided entry asked for (a search's "(void)" hit, W-113) comes
        // with show_voided=1: this load draws the voided rows and shows the
        // box unticked, the choice kept untouched; the address drops it
        // (_regUrl), so the next draw hides them again.
        const askedVoided = q.show_voided === '1' && BankingPage._hidingVoided();
        const hideVoided = !askedVoided && BankingPage._hidingVoided();
        const shown = hideVoided ? BankingPage._withoutVoided(reg.entries) : reg.entries;
        const hiddenCount = reg.entries.length - shown.length;
        const voidedCount = askedVoided ? reg.entries.filter(e => e.voided).length : 0;
        const noteStyle = 'font-size:11px; color:var(--gray-600); margin:6px 0 0;';
        const hiddenNote = hiddenCount
            ? `<p id="reg-voided-note" role="status" style="${noteStyle}">${hiddenCount} ${hiddenCount === 1 ? 'row' : 'rows'} hidden: voided entries and their reversals</p>`
            : voidedCount
                ? `<p id="reg-voided-note" role="status" style="${noteStyle}">${voidedCount} voided ${voidedCount === 1 ? 'row' : 'rows'} shown: a voided entry was asked for</p>`
                : '';
        // From and To apply on Enter or once the bar is left, a pick from the
        // calendar at once (#663: regFiltersKey)
        const newestFirst = BankingPage._newestFirst();
        const openAt = BankingPage._openAtChosen();
        const dateBox = `onpointerdown="BankingPage.regDatePointer(this)" onchange="BankingPage.regDateChanged(this, ${id})"`;
        html += `
            <div class="toolbar" id="reg-filters" data-page-wide data-drawn="${drawing}" data-account="${id}" style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;"
                onkeydown="BankingPage.regFiltersKey(event, ${id})" onfocusout="BankingPage.regFiltersLeft(event, ${id})">
                <label for="reg-start" style="font-size:11px;">From</label>
                <input type="date" id="reg-start" value="${escapeHtml(f.start_date)}" ${dateBox}>
                <label for="reg-end" style="font-size:11px;">To</label>
                <input type="date" id="reg-end" value="${escapeHtml(f.end_date)}" ${dateBox}>
                ${ClassPick.filter({ id: 'reg-class', labelAttrs: ' style="font-size:11px;"', attrs: ` data-no-search onchange="BankingPage.regFilterChanged(${id})"`,
                    list: classes, selected: f.class_id, mark: true, lead: `<option value="">All ${T('classes').toLowerCase()}</option>` })}
                <label for="reg-hide-voided" style="font-size:11px; display:inline-flex; align-items:center; gap:4px;"><input type="checkbox" id="reg-hide-voided"${hideVoided ? ' checked' : ''} onchange="BankingPage.regHideVoided(this, ${id})">Hide voided</label>
                <label for="reg-sort" style="font-size:11px;">Sort</label>
                <select id="reg-sort" data-no-search onchange="BankingPage.regSortChanged(this, ${id})"><option value="oldest"${newestFirst ? '' : ' selected'}>Oldest first</option><option value="newest"${newestFirst ? ' selected' : ''}>Newest first</option></select>
                <label for="reg-open-at" style="font-size:11px;">Open at</label>
                <select id="reg-open-at" data-no-search onchange="BankingPage.regOpenAtChanged(this)"><option value=""${openAt ? '' : ' selected'}>To review if any, else newest</option><option value="newest"${openAt === 'newest' ? ' selected' : ''}>Newest entries</option><option value="top"${openAt === 'top' ? ' selected' : ''}>Top of page (To review)</option></select>
                <button type="button" class="btn btn-sm btn-secondary" id="reg-jump-newest" onclick="BankingPage.jumpRegister('newest')">Jump to newest</button>
                ${filtered ? `<button type="button" class="btn btn-sm btn-secondary" onclick="BankingPage.regClear(${id})">Clear</button>` : ''}
                ${filtered ? `<span id="reg-filter-note" style="font-size:11px; color:var(--gray-500);">Showing ${reg.class_name ? `${T('class').toLowerCase()} <strong>${escapeHtml(reg.class_name)}</strong>` : 'every ' + T('class').toLowerCase()}${f.start_date ? ` from ${formatDate(f.start_date)}` : ''}${f.end_date ? ` to ${formatDate(f.end_date)}` : ''}: the running balance counts these lines${reg.class_name ? ` only — the account's whole balance is ${formatCurrency(reg.balance)}` : ''}.</span>` : ''}
            </div>`;

        // the quick-entry row at the foot of the register (#329): date,
        // payee, memo, category, ref, payment or deposit; Enter or Post
        // posts it through the same call as + Entry, and the next row is
        // ready. The list reads oldest to newest, as a ledger does, with the
        // running balance down the right. A date filter keeps the row (#663:
        // a register worked from the start of the month never showed it). A
        // class filter puts a line in its place: the running balance above it
        // counts that class's lines only (and where the company has no class
        // of its own the row has no class box, #671, so its entry would post
        // with none and leave the list).
        const quickRow = f.class_id ? BankingPage._entryRowOff(!!(chosen && chosen.is_system_default))
            : BankingPage._quickEntryRow(id, kind, chart, outLabel, inLabel);
        // Newest first (#903): the entry row heads the list, under the
        // column heads, in a body of its own (a <tfoot> draws at the foot
        // wherever it is written)
        const entryFirst = newestFirst && quickRow.replace(/^<tfoot>/, '<tbody class="reg-entry-first">').replace(/<\/tfoot>$/, '</tbody>');
        const jumpTop = `<div id="reg-jumps" style="margin:6px 0 0;"><button type="button" class="btn btn-sm btn-secondary" id="reg-jump-top" onclick="BankingPage.jumpRegister('top')">Jump to top</button></div>`;
        // one set of columns, empty or not (#729): the empty register's
        // header said Category where the populated one said Type
        const head = `<thead><tr>
                    <th scope="col" aria-sort="${newestFirst ? 'descending' : 'ascending'}">Date</th><th scope="col">Payee</th><th scope="col">Memo</th><th scope="col">Ref #</th><th scope="col">Type</th><th scope="col">Category</th>
                    <th scope="col" class="amount">${outLabel}</th><th scope="col" class="amount">${inLabel}</th><th scope="col" class="amount">Balance</th>
                    <th scope="col" title="✓ cleared · R reconciled">✓</th><th scope="col"></th>
                </tr></thead>`;
        if (!reg.entries.length) {
            html += `<div class="empty-state"><p>${filtered ? 'Nothing posted to this account for these filters' : 'Nothing posted to this account yet'}</p></div>`;
            html += newestFirst ? `<div class="table-container" data-row-buttons><table class="reg-table">${head}${entryFirst}<tbody></tbody></table></div>`
                : `<div class="table-container" data-row-buttons><table class="reg-table">${head}<tbody></tbody>${quickRow}</table></div>`;
        } else {
            // the running balance is the service's, read oldest first;
            // Newest first only draws the rows the other way up (#903)
            const rows = (newestFirst ? [...shown].reverse() : shown).map(e => `
                <tr data-txn="${e.transaction_id}" style="${e.voided ? 'color:var(--gray-400); text-decoration:line-through;' : ''}">
                    <td>${formatDate(e.date)}</td>
                    <td>${escapeHtml(e.payee || '')}</td>
                    <td>${BankingPage._memoCell(e)}</td>
                    <td>${escapeHtml(e.reference || '')}</td>
                    <td style="font-size:10px; color:var(--gray-500);">${escapeHtml(sourceWord(e.source_type, e.source_kind, e.doc_label))}</td>
                    ${BankingPage._categoryCell(e)}
                    <td class="amount">${e.payment > 0 ? formatCurrency(e.payment) : ''}</td>
                    <td class="amount">${e.deposit > 0 ? formatCurrency(e.deposit) : ''}</td>
                    <td class="amount" style="font-weight:700;">${formatCurrency(e.balance)}</td>
                    <td style="text-align:center;">${BankingPage._clearedCell(e, id)}</td>
                    <td style="white-space:nowrap;">${BankingPage._imagesButton('entries', e.transaction_id, `${e.payee || 'the entry'} of ${formatDate(e.date)}`)}${BankingPage._printCheckButton(e)}${BankingPage._editButton(e, id)}${BankingPage._voidedFilesButton(e)}${e.voidable ? `<button data-destructive class="btn btn-sm btn-secondary" onclick="BankingPage.voidEntry('${e.source_type}', ${e.transaction_id}, ${id})">Void</button>` : ''}</td>
                </tr>`).join('');
            // oldest first, so the balance brought forward (a start date's
            // doing) opens the table (2.23.5 round 2, NEW-142); the entry
            // row follows the entries on a populated register as on an
            // empty one (W-14, NEW-140)
            const opening = f.start_date ? `<tr style="color:var(--gray-500);" id="reg-opening"><td>${formatDate(f.start_date)}</td><td colspan="7">Balance brought forward${reg.class_name ? ` (${escapeHtml(reg.class_name)})` : ''}</td><td class="amount">${formatCurrency(reg.opening_balance)}</td><td></td><td></td></tr>` : '';
            // Newest first: the balance brought forward is the oldest line,
            // so it closes the table
            html += newestFirst
                ? `<div class="table-container" data-row-buttons><table class="reg-table">${head}${entryFirst}<tbody>${rows}${opening}</tbody></table></div>${hiddenNote}${jumpTop}`
                : `<div class="table-container" data-row-buttons><table class="reg-table">${head}<tbody>${opening}${rows}</tbody>${quickRow}</table></div>${hiddenNote}${jumpTop}`;
        }
        return html;
    },

    // The register's ✓ column (#715): R for a line a completed
    // reconciliation holds, ✓ for one cleared, blank otherwise. For a sign-in
    // that writes, the mark on a line no reconciliation holds is a button that
    // clears it, or takes the mark off, by hand, as in QuickBooks Desktop's
    // register: the same flag a feed match or a reconciliation tick sets. A
    // voided entry gets no button; a read-only or accountant's sign-in sees
    // the mark only (data-write, App.hideWriteControls, as elsewhere).
    _clearedCell(e, accountId) {
        if (e.reconciliation_id) {
            return `<span title="Reconciled: a completed reconciliation holds this line's cleared mark">R</span>`;
        }
        const mark = e.cleared ? '✓' : '';
        const locked = typeof App !== 'undefined' && typeof App.isLocked === 'function' && App.isLocked();
        if (locked || e.voided || !e.line_id) {
            return e.cleared ? `<span title="Cleared">✓</span>` : '';
        }
        const name = escapeHtml(BankingPage._clearedName(e));
        return `<button type="button" class="reg-cleared" data-write data-line="${e.line_id}" data-cleared="${e.cleared ? '1' : ''}"
            data-name="${name}" aria-label="${e.cleared ? `Mark ${name} not cleared` : `Mark ${name} cleared`}"
            title="${e.cleared ? 'Cleared. Click to mark it not cleared' : 'Not cleared. Click to mark it cleared'}"
            style="min-width:22px; height:20px; padding:0 4px; border:1px solid var(--gray-300); border-radius:3px; background:transparent; color:inherit; font:inherit; cursor:pointer; line-height:1;"
            onclick="BankingPage.toggleRegCleared(this, ${Number(accountId)}, ${Number(e.line_id)})">${mark}</button>`;
    },
    // What the ✓ button is named for (#715): "check 1042", or the kind of
    // entry, its date and amount where it has no number.
    _clearedName(e) {
        const check = e.reference && Number(e.payment) > 0 && (e.source_type === 'bank_entry' || e.source_type === 'expense');
        const word = check ? 'check' : sourceWord(e.source_type, e.source_kind, e.doc_label).toLowerCase();
        if (e.reference) return `${word} ${e.reference}`;
        const amount = Number(e.payment) > 0 ? e.payment : e.deposit;
        return `${word} of ${formatDate(e.date)}${e.payee ? ` to ${e.payee}` : ''}, ${formatCurrency(amount)}`;
    },
    async toggleRegCleared(btn, accountId, lineId) {
        const want = btn.dataset.cleared !== '1';
        btn.disabled = true;
        try {
            const res = await API.post(`/banking/registers/${accountId}/lines/${lineId}/cleared`, { cleared: want });
            const on = !!res.cleared;
            const name = btn.dataset.name || '';
            btn.textContent = on ? '✓' : '';
            btn.dataset.cleared = on ? '1' : '';
            btn.setAttribute('aria-label', on ? `Mark ${name} not cleared` : `Mark ${name} cleared`);
            btn.title = on ? 'Cleared. Click to mark it not cleared' : 'Not cleared. Click to mark it cleared';
        } catch (err) {
            toast(err.message, 'error');
        } finally {
            btn.disabled = false;
            focusFor(btn, typeof App !== 'undefined' && typeof App.keyboardFocus === 'function' && App.keyboardFocus());
        }
    },

    // Where a register line opens: the document behind it, or — for a
    // posting with none of its own (a void, a sales-tax or payroll payment,
    // an import) — its journal entry. Every line opens something.
    _entryHref(e) {
        return e.source_link || `#/journal/${e.transaction_id}`;
    },

    // The Memo cell: the memo, linking to what the line opens, over the
    // register (App.openOver), so Close comes back to it. A bank entry
    // (posted here, or from the bank feed) is edited with its row's Edit,
    // so its memo stays words and the link beside it is named for what it
    // opens — the journal posting behind the entry. A memo that itself
    // linked to #/journal/… read as "this is a journal entry", the kind
    // that cannot be edited, and testers went looking for a way to change
    // it. A void bank entry keeps the plain link: there is nothing to edit.
    // The register's Category (#729): the account the posting's other line
    // went to; for several, "3 accounts", each account and amount in the
    // cell's tooltip and, for a screen reader, in hidden text after it.
    _categoryCell(e) {
        const lines = Array.isArray(e.category_lines) ? e.category_lines : [];
        const words = l => accountWords({ account_number: l.account_number }, l.account_name || '');
        if (lines.length === 1) {
            return `<td style="font-size:11px;">${escapeHtml(words(lines[0]))}</td>`;
        }
        if (!lines.length) return `<td style="font-size:11px;">${escapeHtml(e.category || '')}</td>`;
        const each = lines.map(l => `${words(l)} ${formatCurrency(l.amount)}`);
        return `<td style="font-size:11px;" title="${escapeHtml(each.join('\n'))}">${lines.length} accounts<span class="visually-hidden">: ${escapeHtml(each.join('; '))}</span></td>`;
    },

    // The link to the entry is what a double-click on the row opens
    // (data-row-open, #1317), whatever its memo says and whether or not
    // the row has an Edit button beside it; a bank entry made here has no
    // such link (Posting is its journal posting), and opens its Edit form.
    _memoCell(e) {
        const href = escapeHtml(BankingPage._entryHref(e));
        if (e.source_type !== 'bank_entry' || !e.editable) {
            return `<a href="${href}" data-row-open onclick="return App.openOver(event, this.getAttribute('href'))">${escapeHtml(e.description || 'View entry')}</a>`;
        }
        return `${e.description ? `${escapeHtml(e.description)} ` : ''}<a href="${href}" onclick="return App.openOver(event, this.getAttribute('href'))" style="font-size:10px;" title="The journal posting behind this bank entry; use Edit to change it">Posting</a>`;
    },

    // A register entry opens for editing (#388); the register says which
    // (`editable`: a bank entry, a hand-entered journal entry or a deposit
    // that is not void — a reconciled one too, its amount and date locked).
    // Each opens its own editor: the + Entry form, the journal form, the
    // deposit form.
    _editButton(e, accountId) {
        if (!e.editable) return '';
        let onclick;
        if (e.source_type === 'manual') onclick = `JournalPage.editEntry(${e.transaction_id})`;
        else if (e.source_type === 'deposit') onclick = `DepositsPage.editDeposit(${e.transaction_id})`;
        else onclick = `BankingPage.editEntry(${e.transaction_id}, ${accountId})`;
        return `<button class="btn btn-sm btn-secondary" onclick="${onclick}">Edit</button>`;
    },

    // A voided bank entry has no Edit, and Edit was the way to its
    // attachments (#600): Files opens the ones it kept, to read (2.31.0
    // gate, #813).
    _voidedFilesButton(e) {
        if (!e.voided || e.source_type !== 'bank_entry') return '';
        return `<button type="button" class="btn btn-sm btn-secondary" data-readonly-ok onclick="BankingPage.showVoidedFiles(${e.transaction_id})" title="The files kept with this voided entry">Files</button>`;
    },

    async showVoidedFiles(id) {
        openModal('Attachments (voided entry)', `
            <div id="entry-attachments-list" style="margin-bottom:8px; font-size:11px;">Loading...</div>
            ${typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('bank_entry', id)}
            <div class="form-actions"><button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
        await BankingPage.loadAttachments(id, { keep: true });
    },

    // A check written here, or an expense paid from this account, prints
    // its check (discussion #354); the register says which (`printable`:
    // money out of a bank account, not a card, not void).
    _printCheckButton(e) {
        if (!e.printable) return '';
        return `<button class="btn btn-sm btn-secondary" onclick="window.open('/api/checks/print?transaction_id=${e.transaction_id}','_blank')">Print Check</button> `;
    },

    // One To review row. data-id is the shared list's own mark for a row
    // (ListView keeps the keyboard on it through a redraw).
    _reviewRow(t, accountId) {
        return `
            <tr data-review-line="${t.id}" data-id="${t.id}">
                <td><input type="checkbox" class="review-tick" data-review-tick="${t.id}" data-write aria-label="Tick the line of ${formatDate(t.date)}, ${escapeHtml(t.payee || t.description || 'no payee')}, ${formatCurrency(t.amount)}" onchange="BankingPage.tickChanged()"></td>
                <td>${formatDate(t.date)}</td>
                <td>${escapeHtml(t.payee || '')}<div style="font-size:10px; color:var(--gray-400);">${escapeHtml(t.description || '')}</div>${BankingPage._imagesButton('lines', t.id, `the line of ${formatDate(t.date)}, ${t.payee || t.description || 'no payee'}`)}</td>
                <td class="amount" style="${t.amount >= 0 ? 'color:var(--text-success)' : 'color:var(--text-danger)'}">${formatCurrency(t.amount)}</td>
                <td>${AccountQuickAdd.picker(`<select id="cat-${t.id}" class="review-cat" data-write data-current="${t.category_account_id || ''}" aria-label="Category" onchange="BankingPage.setCategory(${t.id}, this)"><option value="">${t.category_name ? escapeHtml(t.category_name) : 'Pick a category…'}</option></select>`, 'review', { ctx: accountId })}</td>
                ${BankingPage._reviewDimCells(t)}
                <td style="white-space:nowrap;" data-write><div style="display:grid; grid-template-columns:1fr 1fr; gap:4px;" data-write>
                    <button class="btn btn-sm btn-primary" onclick="BankingPage.addLine(${t.id}, ${accountId})">Add</button>
                    ${t.suggested_payout ? `<button class="btn btn-sm btn-secondary" onclick="BankingPage.showPayout(${t.id}, ${accountId})" title="Record this deposit as a ${escapeHtml(t.suggested_payout.display_name)} payout, clearing the clearing account">Payout…</button>` : ''}
                    <button class="btn btn-sm btn-secondary" onclick="BankingPage.showMatch(${t.id}, ${accountId})">Match</button>
                    <button class="btn btn-sm btn-secondary" onclick="BankingPage.excludeLine(${t.id}, ${accountId})">Exclude</button>
                    <button class="btn btn-sm btn-secondary" onclick="BankingPage.ruleFromLine(${t.id}, ${accountId})" title="A bank rule from this payee and the category chosen">Rule…</button>
                </div>
                </td>
            </tr>`;
    },

    _reviewPanel(review, feedId, accountId, kind) {
        // the lines by id, for "Rule…" (the payee and the category chosen)
        BankingPage._reviewLines = Object.fromEntries(review.map(t => [t.id, t]));
        setTimeout(() => BankingPage._fillCategorySelects(kind), 0);
        // one column for the row's picks (NEW-197: three columns pushed
        // Match / Exclude / Rule… past the right edge at 1280)
        const dimHead = [BankingPage._lineClassShown() ? T('Class') : '', (BankingPage._jobs || []).length ? T('Job') : '', (BankingPage._jobs || []).length && BankingPage._costsOn() ? (BankingPage._typesOn() ? 'Cost code and type' : 'Cost code') : '', 'Name', 'Memo'].filter(Boolean).join(' / ');
        // The list every list is (#1686, as #1647 made the others): only the
        // page in view is in the document, under the one pager. A year of
        // statement lines imported at once used to be drawn whole, every
        // line with its pickers, and the window stopped answering.
        // another account's list is another list: it opens on its first
        // page, where this account's comes back on the page it was left on
        if (BankingPage._reviewListOf !== accountId) delete _listSortState[BankingPage.REVIEW_LIST];
        BankingPage._reviewListOf = accountId;
        const list = listViewHtml({
            id: BankingPage.REVIEW_LIST,
            name: 'To review',
            columns: [
                `<input type="checkbox" id="review-tick-all" data-write aria-label="Tick every line shown" onchange="BankingPage.tickAll(this)">`,
                'Date', 'Bank says', { label: 'Amount', cls: 'amount' }, 'Category', dimHead, 'Actions',
            ],
            items: review,
            row: t => BankingPage._reviewRow(t, accountId),
            drawn: () => BankingPage._reviewPageDrawn(),
        });
        return `<div class="card" id="reg-review" data-review-panel tabindex="-1" role="region" aria-label="To review" style="margin-bottom:16px; border-left:4px solid var(--qb-gold);">
            <div class="card-header">To review — ${review.length} statement line${review.length === 1 ? '' : 's'} not in the books ${hint(`What you pick on a line is kept on it until it is added. <strong>Add</strong> posts the line with its category and the ${BankingPage._lineClassShown() ? `${T('class').toLowerCase()}, ` : ''}${(BankingPage._jobs || []).length ? `${T('job').toLowerCase()}, ` : ''}vendor or ${T('customer').toLowerCase()} and the memo chosen beside it; <strong>Add all categorised</strong> posts every line that has one, each with its own.
                Tick lines to set a category, ${BankingPage._lineClassShown() ? `${T('class').toLowerCase()}, ` : ''}${(BankingPage._jobs || []).length ? `${T('job').toLowerCase()}, ` : ''}or name on all of them from the bar above the list; <strong>Add selected</strong> sets what the bar holds on them and adds them.
                <strong>Match</strong> links it to something you already entered.
                A ${kind === 'credit_card' ? 'card payment' : 'transfer'} is a line whose category is another bank or card account.`, 'To review')}
                <span style="float:right;">
                    <button type="button" class="btn btn-sm btn-secondary" data-write onclick="BankingPage.applyRules(${feedId}, ${accountId})" title="Run the bank rules on this account's lines waiting here; a category you picked stays">Apply rules</button>
                    <button type="button" class="btn btn-sm btn-secondary" data-write onclick="BankingPage.addSelected(${feedId}, ${accountId})" title="Add the ticked lines, with what the bar above the list sets on them">Add selected</button>
                    <button class="btn btn-sm btn-secondary" onclick="BankingPage.addAll(${feedId}, ${accountId})">Add all categorised</button>
                    <button type="button" class="btn btn-sm btn-secondary" data-write id="review-exclude-all" onclick="BankingPage.excludeAll(${feedId}, ${accountId})" aria-label="${BankingPage._excludeAllSays()}" title="Set aside every line shown on this page of the list; Show excluded, under the list, has each one with Restore">Exclude all shown</button>
                </span>
            </div>
            ${BankingPage._bulkBar(accountId)}
            ${list}${BankingPage._vendorDatalist('review-vendors')}
        </div>`;
    },

    // The To review list's id in the shared list code (ListView).
    REVIEW_LIST: 'review-list',

    // A page of To review drawn by its pager (another page, another Rows per
    // page): its category pickers get the chart, and the ticks start clear,
    // since a tick is on a line shown.
    _reviewPageDrawn() {
        BankingPage._fillReviewCats();
        const all = document.getElementById('review-tick-all');
        if (all) { all.checked = false; all.indeterminate = false; }
        BankingPage.tickChanged();
        const out = document.getElementById('review-exclude-all');
        if (out) out.setAttribute('aria-label', BankingPage._excludeAllSays());
    },

    // Show excluded (W-116): the feed's excluded statement lines, under the
    // review list, each with why it is out of To review and Restore, which
    // brings it back. A real button, aria-expanded, opens the list; shown
    // only when there is one (N from the server). Restore is data-write: a
    // read-only or accountant's sign-in sees the list but not the button.
    _excludedPanel(excluded, accountId) {
        const n = excluded.count;
        const why = (l) => l.reason === 'in_books'
            ? 'Already in the books: same date and amount as a matched line'
            : 'Excluded by you';
        const rows = (excluded.lines || []).map(l => `
            <tr data-excluded="${l.id}">
                <td>${formatDate(l.date)}</td>
                <td>${escapeHtml(l.payee || '')}<div style="font-size:10px; color:var(--gray-400);">${escapeHtml(l.description || '')}</div></td>
                <td class="amount">${formatCurrency(l.amount)}</td>
                <td>${escapeHtml(why(l))}</td>
                <td class="actions"><button type="button" class="btn btn-sm btn-secondary" data-write onclick="BankingPage.restoreLine(${l.id}, ${accountId})" aria-label="Restore ${escapeHtml(l.payee || 'the line')}, ${formatDate(l.date)}, ${formatCurrency(l.amount)}, to To review">Restore</button></td>
            </tr>`).join('');
        return `<div class="excluded-lines" style="margin-bottom:16px;">
            <button type="button" class="btn btn-sm btn-secondary" id="excluded-toggle" data-readonly-ok aria-expanded="false" aria-controls="excluded-list" onclick="BankingPage.toggleExcluded(this)">Show excluded (${n})</button>
            <div id="excluded-list" class="card" hidden style="margin-top:6px;">
                <div class="card-header">Excluded — ${n} statement line${n === 1 ? '' : 's'} set aside, not in To review ${hint('<strong>Restore</strong> returns a line to To review, where it can be added or matched. Nothing here is posted.', 'Excluded')}</div>
                <div class="table-container"><table>
                    <thead><tr><th scope="col">Date</th><th scope="col">Bank says</th><th scope="col" class="amount">Amount</th><th scope="col">Why</th><th scope="col" class="actions">Actions</th></tr></thead>
                    <tbody>${rows}</tbody></table></div>
            </div>
        </div>`;
    },

    // ------------------------------------------------------------------
    // Statements and check images a bank feed has kept for the account
    // (LedgerSync). They show whole account numbers and signatures: the
    // server gives them to a signed-in person and never to an API token.
    // ------------------------------------------------------------------
    _imageAddress(id) { return `/api/ledgersync/documents/images/${Number(id)}/file`; },
    _statementAddress(id) { return `/api/ledgersync/documents/statements/${Number(id)}/file`; },

    // The control on a line or an entry that has images: one image or
    // several (a deposit can have one for each check in it).
    _imagesButton(kind, key, said) {
        const list = ((BankingPage._documents || {})[kind] || {})[key] || [];
        if (!list.length) return '';
        const words = list.length === 1 ? 'Check image' : `${list.length} images`;
        return `<button type="button" class="btn btn-sm btn-secondary" data-readonly-ok data-check-images="${list.length}"
            data-images-of="${kind}" data-images-key="${escapeHtml(String(key))}"
            aria-label="${escapeHtml(`${words} for ${said}`)}"
            onclick="BankingPage.showCheckImages(this.dataset.imagesOf, this.dataset.imagesKey)">${words}</button> `;
    },

    // The images the bank has that LedgerSync matched to no line here:
    // listed, never hidden, each to be opened.
    _unmatchedImagesPanel(unmatched) {
        const n = (unmatched || []).length;
        if (!n) return '';
        const list = listViewHtml({
            id: 'unmatched-images-list',
            name: 'Check images not matched to a line',
            columns: ['Date', 'Check #', 'Bank says', { label: 'Amount', cls: 'amount' }, { label: 'Actions', cls: 'actions' }],
            items: unmatched,
            row: (image) => `<tr data-image="${image.id}">
                <td>${image.transaction_date ? formatDate(image.transaction_date) : ''}</td>
                <td>${escapeHtml(image.check_number || image.read_from_image.check_number || '')}</td>
                <td>${escapeHtml(image.payee || image.read_from_image.payee || '')}<div style="font-size:10px; color:var(--gray-400);">${escapeHtml(image.description || '')}</div></td>
                <td class="amount">${image.amount === null ? '' : formatCurrency(image.amount)}</td>
                <td class="actions"><button type="button" class="btn btn-sm btn-secondary" data-readonly-ok
                    aria-label="View the check image${image.transaction_date ? ` of ${formatDate(image.transaction_date)}` : ''}${image.check_number ? `, check ${escapeHtml(image.check_number)}` : ''}"
                    data-images-key="${Number(image.id)}" onclick="BankingPage.showCheckImages('unmatched', this.dataset.imagesKey)">View</button></td>
            </tr>`,
        });
        return `<div class="unmatched-images" style="margin-bottom:16px;">
            <button type="button" class="btn btn-sm btn-secondary" id="unmatched-images-toggle" data-readonly-ok aria-expanded="false" aria-controls="unmatched-images" onclick="BankingPage.toggleUnmatchedImages(this)">Show check images not matched to a line (${n})</button>
            <div id="unmatched-images" class="card" hidden style="margin-top:6px;">
                <div class="card-header">Check images not matched to a line — ${n} ${hint('Images of checks and deposits your bank keeps that LedgerSync has not matched to a transaction in this account. When LedgerSync matches one, the next sync puts it on its line.', 'Check images not matched to a line')}</div>
                ${list}
            </div>
        </div>`;
    },

    toggleUnmatchedImages(btn) {
        const list = document.getElementById('unmatched-images');
        if (!list) return;
        const open = btn.getAttribute('aria-expanded') !== 'true';
        btn.setAttribute('aria-expanded', String(open));
        list.hidden = !open;
        btn.textContent = btn.textContent.replace(/^(Show|Hide)/, open ? 'Hide' : 'Show');
    },

    // What the bank says of an image, and what was read off it, apart.
    _imageFacts(image) {
        const row = (label, value) => value ? `<div><span style="color:var(--gray-500);">${label}:</span> ${escapeHtml(value)}</div>` : '';
        const read = image.read_from_image;
        const bank = row('Date', image.transaction_date ? formatDate(image.transaction_date) : '') + row('Check #', image.check_number)
            + row('Payee', image.payee) + row('Amount', image.amount === null ? '' : formatCurrency(image.amount)) + row('Description', image.description);
        const seen = row('Date', read.check_date ? formatDate(read.check_date) : '') + row('Check #', read.check_number)
            + row('Payee', read.payee) + row('Amount', read.amount === null ? '' : formatCurrency(read.amount)) + row('Bank', read.bank_name);
        return `<div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; font-size:12px;">
            <div><strong>The bank says</strong>${bank || '<div>Nothing</div>'}</div>
            <div><strong>Read from the image</strong>${seen || '<div>Nothing was read</div>'}</div>
        </div>`;
    },

    // Every image of a line, an entry or one unmatched image, in a dialog.
    // The files are read as the app reads everything else, under this
    // sign-in, and shown from memory: nothing of them is cached or kept by
    // the browser.
    async showCheckImages(kind, key) {
        const kept = BankingPage._documents || {};
        const list = kind === 'unmatched'
            ? (kept.unmatched || []).filter(i => String(i.id) === String(key))
            : (kept[kind] || {})[key] || [];
        if (!list.length) return;
        (BankingPage._imageUrls || []).forEach(u => URL.revokeObjectURL(u));
        BankingPage._imageUrls = [];
        const many = list.length > 1;
        openModal(many ? `${list.length} check images` : 'Check image', `
            ${list.map((image, n) => `<section class="check-image" data-image="${image.id}" aria-label="${many ? `Image ${n + 1} of ${list.length}` : 'Check image'}" style="margin-bottom:16px;">
                ${many ? `<h3 style="font-size:13px; margin:0 0 6px;">Image ${n + 1} of ${list.length}</h3>` : ''}
                <div role="status" class="check-image-view" style="min-height:40px; margin-bottom:8px;">Loading the image…</div>
                ${BankingPage._imageFacts(image)}
                <div style="margin-top:6px;"><a class="btn btn-sm btn-secondary" href="${BankingPage._imageAddress(image.id)}" target="_blank" rel="noopener">Download</a></div>
            </section>`).join('')}
            <div class="form-actions"><button type="button" class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
        for (const image of list) {
            const box = document.querySelector(`#modal .check-image[data-image="${image.id}"] .check-image-view`);
            if (!box) return;
            try {
                // without the header the desktop window's web view takes the
                // answer as a download and the fetch fails (desktop_shim.js)
                const response = await API.fetch(BankingPage._imageAddress(image.id), { headers: { 'X-Slowbooks-Desktop': '1' } });
                if (!response.ok) throw new Error();
                const blob = await response.blob();
                if (!box.isConnected) return;
                if (!await AttachmentPreview.matches(blob)) {
                    box.textContent = 'This image is in a format this window cannot show. Download it to view it.';
                    continue;
                }
                const url = URL.createObjectURL(blob);
                BankingPage._imageUrls.push(url);
                const view = document.createElement('img');
                view.alt = `Image of the ${image.amount !== null && Number(image.amount) > 0 ? 'check or deposit' : 'check'}${image.check_number ? ` numbered ${image.check_number}` : ''}${image.payee ? `, ${image.payee}` : ''}`;
                view.style.cssText = 'max-width:100%; height:auto; border:1px solid var(--gray-300); background:#fff;';
                view.src = url;
                box.replaceChildren(view);
            } catch (err) {
                if (box.isConnected) box.textContent = 'The image could not be opened. Try Download.';
            }
        }
    },

    // The bank's statements kept for the account, the newest first.
    showStatements() {
        const rows = (BankingPage._documents || {}).statements || [];
        const said = (s) => s.statement_date ? `Statement of ${formatDate(s.statement_date)}` : 'Undated statement';
        const body = rows.length ? `<div class="table-container"><table>
            <thead><tr><th scope="col">Statement date</th><th scope="col" class="actions">Actions</th></tr></thead>
            <tbody>${rows.map(s => `<tr data-statement="${s.id}">
                <td>${s.statement_date ? formatDate(s.statement_date) : 'Undated'}</td>
                <td class="actions">${BankingPage._statementLink(s, 'View', 'btn btn-sm btn-secondary')}
                    <a class="btn btn-sm btn-secondary" href="${BankingPage._statementAddress(s.id)}" target="_blank" rel="noopener" aria-label="Download the ${escapeHtml(said(s).toLowerCase())}">Download</a></td>
            </tr>`).join('')}</tbody></table></div>` : '<p>No statements kept for this account yet.</p>';
        openModal('Statements', body + `<div class="form-actions"><button class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
    },

    // A link that opens a statement beside the page (the attachments'
    // preview), with Download in it.
    _statementLink(s, words, cls) {
        const name = s.statement_date ? `Statement of ${formatDate(s.statement_date)}` : 'Undated statement';
        return `<a class="${cls}" href="${BankingPage._statementAddress(s.id)}" target="_blank" rel="noopener" data-preview-file="application/pdf"
            data-preview-name="${escapeHtml(name)}" aria-label="${escapeHtml(`${words === 'View' ? 'View the' : words + ':'} ${name.toLowerCase()}`)}">${words}</a>`;
    },

    // The statement kept for a reconciliation's period, asked once for each
    // statement date (the view is drawn again at every tick).
    async _reconStatementFor(accountId, statementDate) {
        const key = `${accountId}|${statementDate}`;
        const held = BankingPage._reconStatement;
        if (held && held.key === key) return held.row;
        let row = null;
        try {
            const r = await API.get(`/ledgersync/documents/statements?account_id=${accountId}&near=${encodeURIComponent(statementDate)}`);
            row = r.statements[0] || null;
        } catch (err) { /* none to offer */ }
        BankingPage._reconStatement = { key, row };
        return row;
    },

    toggleExcluded(btn) {
        const list = document.getElementById('excluded-list');
        if (!list) return;
        const open = btn.getAttribute('aria-expanded') !== 'true';
        btn.setAttribute('aria-expanded', String(open));
        list.hidden = !open;
        btn.textContent = btn.textContent.replace(/^(Show|Hide)/, open ? 'Hide' : 'Show');
    },

    async _fillCategorySelects(kind) {
        BankingPage._chartAll = await API.get('/accounts');
        const accounts = BankingPage._chartAll.filter(a => a.is_active !== false);
        BankingPage._reviewAccounts = accounts.filter(a => BankingPage.CATEGORY_TYPES.includes(a.account_type));
        BankingPage._fillReviewCats();
    },

    // Every review line's category picker drawn from the chart as it is
    // now; a line keeps its own choice (one picked a moment ago, not yet
    // reloaded, included).
    _reviewAccounts: null,
    // The whole chart as last read, inactive accounts too: what a category
    // picker's sub-account path is read from.
    _chartAll: [],
    // The register's category pickers name a sub-account by its path,
    // "Telephone Expense: 8127", as the chart nests it (a QuickBooks import
    // names it by its leaf alone), and list it under its parent, in the
    // chart's order. The path comes from the whole chart, so a parent of
    // another type, or an inactive one, still names itself. Each account
    // shown, with the name to label it by.
    _categoryNames(shown) {
        const all = BankingPage._chartAll || [];
        const known = new Set(all.map(a => a.id));
        const chart = all.concat(shown.filter(a => !known.has(a.id)));
        const path = App._accountTree(chart).path;
        const wanted = new Set(shown.map(a => a.id));
        return App._accountTreeOrder(chart, false)
            .filter(({ a }) => wanted.has(a.id))
            .map(({ a }) => ({ a, name: path(a) }));
    },
    // The bank and card accounts under their own heading (#948): a line
    // whose category is another bank or card account posts as a transfer,
    // and the heading says so where the hand goes; the kind label stays.
    _fillReviewCats() {
        // the chart not read yet (a page of the list turned before the
        // first read came back): that read fills every picker in view
        if (!BankingPage._reviewAccounts) return;
        const usable = BankingPage._reviewAccounts;
        // the chart's names and order are worked out once, not for each row
        const named = BankingPage._categoryNames(usable);
        const transfers = named.filter(({ a }) => a.bank_kind);
        const categories = named.filter(({ a }) => !a.bank_kind);
        document.querySelectorAll('select.review-cat, select.review-bulk-cat').forEach(sel => {
            const current = sel.value || sel.dataset.current;
            const opt = ({ a, name }) => `<option value="${a.id}" ${String(a.id) === current ? 'selected' : ''}>${accountLabel(a, name)}${a.bank_kind ? ' (' + BankingPage._kindLabel(a.bank_kind).toLowerCase() + ')' : ''}</option>`;
            sel.innerHTML = '<option value="">Pick a category…</option>'
                + `<optgroup label="Categories">${categories.map(opt).join('')}</optgroup>`
                + (transfers.length ? `<optgroup label="Transfer to another account">${transfers.map(opt).join('')}</optgroup>` : '');
        });
    },

    async addLine(lineId, accountId) {
        // a pick on another row a moment ago is kept before this one posts
        await Promise.allSettled([...BankingPage._pendingCategories]);
        const sel = $(`#cat-${lineId}`);
        const picks = BankingPage._reviewPicks(lineId);
        const body = { ...picks };
        if (sel && sel.value) body.category_account_id = parseInt(sel.value, 10);
        if (document.getElementById(`rv-class-${lineId}`) && !(await ClassWarn.okValue(picks.class_id))) return;
        try {
            const added = await API.post(`/banking/transactions/${lineId}/add`, body);
            const said = added.vendor_name ? `Added to the books for ${added.vendor_name}` : 'Added to the books';
            const outside = BankingPage._outsideFilter(BankingPage._lineDate(added, lineId));
            toast(outside ? `${said}. ${outside}` : said);
            BankingPage._dropReviewRow(lineId, accountId);
            // a name typed that is no vendor's is the payee the offer names
            BankingPage._offerFeedVendors([picks.payee ? { ...added, payee: picks.payee } : added]);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The review row's Class, Job and Name (#671), shown under the rules
    // every form follows: a class once the company has one of its own
    // (Uncategorized alone has nothing to choose; a nonprofit's funds always),
    // a job once there are jobs. The name is the payee picker the register
    // uses: money out, a vendor (the vendor list suggested; a name that is
    // no vendor's posts as the payee's text); money in, a customer, whose
    // jobs the Job box then narrows to. Left blank, the line posts as it
    // always did: no class, no job, the vendor its payee or rule names.
    //
    // Each box is kept on the line as it is picked (#904), the way the
    // category is, and the row is drawn with what was kept: another line's
    // Add, Exclude, Match or Rule…, and a reload, used to lose every name,
    // class and job not yet added.
    _reviewDimCells(t) {
        const small = 'font-size:11px; padding:2px 4px; width:150px; display:block;';
        const save = `onchange="BankingPage.setPicks(${t.id})"`;
        const sel = (id, kept) => (String(id) === String(kept) ? ' selected' : '');
        // where nothing was picked, the class, job and vendor the line's
        // bank rule gives it: the row shows what Add posts
        const or = (pick, rule) => (pick !== null && pick !== undefined ? pick : rule);
        let html = '';
        if (BankingPage._lineClassShown()) {
            html += ClassPick.picker({ id: `rv-class-${t.id}`, cls: 'review-class', aria: `${T('Class')}, line ${t.id}`,
                attrs: ` data-write data-no-search style="${small}" ${save}`, list: BankingPage._classes_(), archived: 'none',
                selected: or(t.pick_class_id, t.rule_class_id), lead: '<option value="">—</option>' });
        }
        const moneyIn = parseFloat(t.amount) > 0;
        const jobs = BankingPage._jobs || [];
        if (jobs.length) {
            const opts = jobs.map(j => `<option value="${j.id}" data-customer="${j.customer_id}"${sel(j.id, or(t.pick_job_id, t.rule_job_id))}>${escapeHtml(j.full_name || j.name)}</option>`).join('');
            const bind = moneyIn ? ` data-customer-select="rv-customer-${t.id}"` : '';
            html += `<select id="rv-job-${t.id}" class="review-job" data-write data-no-search${bind} aria-label="${T('Job')}, line ${t.id}" style="${small}" ${save}><option value="">${Terms.text('— No job —')}</option>${opts}</select>`;
            html += BankingPage._reviewCostHtml(t, or(t.pick_job_id, t.rule_job_id), small, save);
        }
        if (moneyIn) {
            const opts = (BankingPage._customers || [])
                .map(c => `<option value="${c.id}"${sel(c.id, or(t.pick_customer_id, t.rule_customer_id))}>${escapeHtml(customerLabel(c))}</option>`).join('');
            html += `<select id="rv-customer-${t.id}" class="review-customer" data-write aria-label="${T('Customer')}, line ${t.id}" style="${small}" ${save}><option value="">—</option>${opts}</select>`;
        } else {
            const kept = t.pick_vendor_name || t.pick_payee || t.rule_vendor_name || '';
            html += `<input type="text" id="rv-vendor-${t.id}" class="review-vendor" data-write list="review-vendors" autocomplete="off" aria-label="Vendor, line ${t.id}" placeholder="${escapeHtml(t.payee || 'Vendor')}" value="${escapeHtml(kept)}" style="${small}" ${save}>`;
        }
        // the entry's memo (#1049), kept on the line like the rest; where
        // none was typed, the memo the line's bank rule gives it (#1075)
        // At most MEMO_MAX characters, as the server keeps (W-191); near
        // the limit the count shows under it.
        const memo = t.pick_memo || t.rule_memo || '';
        html += `<input type="text" id="rv-memo-${t.id}" class="review-memo" data-write maxlength="${BankingPage.MEMO_MAX}" autocomplete="off" aria-label="Memo, line ${t.id}" aria-describedby="rv-memo-count-${t.id}" placeholder="Memo" value="${escapeHtml(memo)}" style="${small}" ${save} oninput="BankingPage.memoCount(this, ${t.id})">`;
        html += `<span id="rv-memo-count-${t.id}" class="review-memo-count" aria-live="polite">${BankingPage.memoCountText(memo.length)}</span>`;
        return `<td><div style="display:grid; gap:2px;">${html}</div></td>`;
    },

    // The row's Cost Code and Cost Type (#1501), beside its Job box under
    // the register form's gate (_costsOn, _typesOn): shown while a job is
    // chosen, hidden (and sent as none) while it is not. Drawn with what
    // was picked, else what the line's rule gives it on the rule's own job
    // (_rowCosts); a code the list no longer holds (archived) stays a choice.
    _reviewCostHtml(t, jobId, style, save) {
        if (!BankingPage._costsOn()) return '';
        const { code, type } = BankingPage._rowCosts(t);
        // the row's boxes are display:block, which the hidden attribute
        // does not beat: none is said in the style
        if (!jobId) style += ' display:none;';
        let codeOpts = CostCodes.optionsHtml(code == null ? null : Number(code));
        if (code != null && !(CostCodes._list || []).some(c => String(c.id) === String(code))) {
            const name = t.pick_cost_code_id != null && String(t.pick_cost_code_id) === String(code) ? t.pick_cost_code_name : t.rule_cost_code_name;
            codeOpts += `<option value="${escapeHtml(String(code))}" selected>${escapeHtml(BankingPage._archivedCode(name))}</option>`;
        }
        let html = `<select id="rv-cost-code-${t.id}" class="review-cost-code" data-write data-no-search aria-label="Cost code, line ${t.id}" style="${style}" ${save}>${codeOpts}</select>`;
        if (BankingPage._typesOn()) {
            html += `<select id="rv-cost-type-${t.id}" class="review-cost-type" data-write data-no-search aria-label="Cost type, line ${t.id}" title="Blank uses the cost code's own type" style="${style}" ${save}>${CostTypes.optionsHtml(type || null)}</select>`;
        }
        return html;
    },
    // The pair a row starts with: its own picks when it has either; else
    // its rule's, while the row's job is the rule's (a job picked instead
    // takes none of the rule's, as the server adds it).
    _rowCosts(t) {
        if (!t) return { code: null, type: null };
        if (t.pick_cost_code_id != null || t.pick_cost_type != null) {
            return { code: t.pick_cost_code_id != null ? t.pick_cost_code_id : null, type: t.pick_cost_type || null };
        }
        const job = t.pick_job_id != null ? t.pick_job_id : t.rule_job_id;
        if (job != null && String(job) === String(t.rule_job_id)) {
            return { code: t.rule_cost_code_id != null ? t.rule_cost_code_id : null, type: t.rule_cost_type || null };
        }
        return { code: null, type: null };
    },
    // The rule's cost code and cost type go with the rule's job (#1521):
    // when the row's Job changes, a box still holding what the rule gave
    // is emptied for any other job, so the row keeps none of the rule's
    // (as the server adds it); back on the rule's job with both boxes
    // empty, the rule's pair shows again. A code or type picked by hand
    // stays, and so does one picked on another job. The job the boxes
    // were for is the last one seen here (no job hides them and changes
    // nothing), else the one the row was drawn with.
    _ruleCostsFollowJob(lineId) {
        const t = (BankingPage._reviewLines || {})[lineId];
        const jobBox = document.getElementById(`rv-job-${lineId}`);
        if (!t || !jobBox || !jobBox.value || t.rule_job_id == null) return;
        const now = jobBox.value;
        const drawn = t.pick_job_id != null ? t.pick_job_id : t.rule_job_id;
        const was = t._shownJob !== undefined ? t._shownJob : String(drawn);
        t._shownJob = now;
        const ruleJob = String(t.rule_job_id);
        if (now === was || (now !== ruleJob && was !== ruleJob)) return;
        const onRule = now === ruleJob;
        const boxes = [
            [document.getElementById(`rv-cost-code-${lineId}`), t.rule_cost_code_id],
            [document.getElementById(`rv-cost-type-${lineId}`), t.rule_cost_type],
        ].filter(([box]) => box);
        if (onRule) {
            if (boxes.every(([box]) => !box.value)) {
                for (const [box, rule] of boxes) box.value = rule != null ? String(rule) : '';
            }
            return;
        }
        for (const [box, rule] of boxes) {
            if (rule != null && box.value === String(rule)) box.value = '';
        }
    },
    // Show the row's cost boxes while its Job box holds a job.
    _syncReviewCosts(lineId) {
        const job = document.getElementById(`rv-job-${lineId}`);
        const on = !!(job && job.value);
        for (const id of [`rv-cost-code-${lineId}`, `rv-cost-type-${lineId}`]) {
            const el = document.getElementById(id);
            if (el) el.style.display = on ? 'block' : 'none';
        }
    },

    // The most a To review memo holds: the server's MEMO_MAX (W-191).
    MEMO_MAX: 500,

    // "487 of 500 characters" once a memo is within 50 of the limit, else
    // nothing.
    memoCountText(n) {
        return n >= BankingPage.MEMO_MAX - 50 ? `${n} of ${BankingPage.MEMO_MAX} characters` : '';
    },

    memoCount(input, lineId) {
        const out = document.getElementById(`rv-memo-count-${lineId}`);
        if (out) out.textContent = BankingPage.memoCountText(input.value.length);
    },

    // The bar above the To review list (#1053): what it holds is set on
    // every ticked line, by Set on ticked or by Add selected before it
    // adds them. A box left at its blank choice changes nothing. Money-out
    // lines take the vendor, money-in lines the customer.
    _bulkBar(accountId) {
        const small = 'font-size:11px; padding:2px 4px; width:150px;';
        let html = `<select id="bulk-cat" class="review-bulk-cat" data-write aria-label="Category for the ticked lines" style="${small}"><option value="">Pick a category…</option></select>`;
        if (BankingPage._lineClassShown()) {
            html += ClassPick.picker({ id: 'bulk-class', aria: `${T('Class')} for the ticked lines`, attrs: ` data-write data-no-search style="${small}"`,
                list: BankingPage._classes_(), archived: 'none', lead: `<option value="">${T('Class')}…</option>` });
        }
        const jobs = BankingPage._jobs || [];
        if (jobs.length) {
            const opts = jobs.map(j => `<option value="${j.id}">${escapeHtml(j.full_name || j.name)}</option>`).join('');
            html += `<select id="bulk-job" data-write data-no-search aria-label="${T('Job')} for the ticked lines" style="${small}"><option value="">${T('Job')}…</option>${opts}</select>`;
        }
        html += `<input type="text" id="bulk-vendor" data-write list="review-vendors" autocomplete="off" aria-label="Vendor for the ticked money-out lines" placeholder="Vendor (money out)" style="${small}">`;
        const custs = (BankingPage._customers || [])
            .map(c => `<option value="${c.id}">${escapeHtml(customerLabel(c))}</option>`).join('');
        html += `<select id="bulk-customer" data-write aria-label="${T('Customer')} for the ticked money-in lines" style="${small}"><option value="">${T('Customer')} (money in)…</option>${custs}</select>`;
        return `<div class="review-bulk" role="group" aria-labelledby="review-bulk-label" data-write style="display:flex; flex-wrap:wrap; gap:6px; align-items:center; margin:6px 0; font-size:11px;">
                <span id="review-bulk-label">For the ticked lines (<span id="review-ticked" aria-live="polite">none ticked</span>):</span>
                ${html}
                <button type="button" class="btn btn-sm btn-secondary" data-write onclick="BankingPage.applyToTicked()">Set on ticked</button>
            </div>`;
    },

    _tickedIds() {
        return [...document.querySelectorAll('input.review-tick:checked')]
            .map(b => parseInt(b.dataset.reviewTick, 10)).filter(Number.isFinite);
    },

    // the count beside the bar, and the header box ticked, clear or mixed
    tickChanged() {
        const boxes = [...document.querySelectorAll('input.review-tick')];
        const n = boxes.filter(b => b.checked).length;
        const out = document.getElementById('review-ticked');
        if (out) out.textContent = n ? `${n} ticked` : 'none ticked';
        const all = document.getElementById('review-tick-all');
        if (all) {
            all.checked = n > 0 && n === boxes.length;
            all.indeterminate = n > 0 && n < boxes.length;
        }
    },

    tickAll(box) {
        document.querySelectorAll('input.review-tick').forEach(b => { b.checked = box.checked; });
        BankingPage.tickChanged();
    },

    // Set what the bar holds on each ticked line, kept on the line as a pick
    // on the row is (setCategory, setPicks). Returns how many lines changed,
    // or null when nothing is ticked.
    async applyToTicked({ quiet = false } = {}) {
        const ids = BankingPage._tickedIds();
        if (!ids.length) { toast('Tick the lines first: the box at the start of each row.', 'error'); return null; }
        const val = (id) => { const el = document.getElementById(id); return el && el.value ? el.value.trim() : ''; };
        const cat = val('bulk-cat'), cls = val('bulk-class'), job = val('bulk-job');
        const vendor = val('bulk-vendor'), customer = val('bulk-customer');
        if (!(cat || cls || job || vendor || customer)) {
            if (!quiet) toast(Terms.text('Choose a category, class, job or name in the bar to set on the ticked lines.'), 'error');
            return 0;
        }
        const lines = BankingPage._reviewLines || {};
        const saves = [];
        let changed = 0;
        for (const id of ids) {
            const t = lines[id];
            if (!t) continue;
            const moneyIn = parseFloat(t.amount) > 0;
            let picks = false;
            const set = (elId, value) => {
                const el = document.getElementById(elId);
                if (!el || !value) return false;
                if (el.tagName === 'SELECT' && !el.querySelector(`option[value="${CSS.escape(value)}"]`)) return false;
                el.value = value;
                return true;
            };
            if (cat) {
                const sel = document.getElementById(`cat-${id}`);
                if (sel) {
                    if (!sel.querySelector(`option[value="${CSS.escape(cat)}"]`)) {
                        const src = document.querySelector(`#bulk-cat option[value="${CSS.escape(cat)}"]`);
                        if (src) sel.appendChild(src.cloneNode(true));
                    }
                    sel.value = cat;
                    saves.push(BankingPage.setCategory(id, sel));
                }
            }
            picks = set(`rv-class-${id}`, cls) || picks;
            if (moneyIn) picks = set(`rv-customer-${id}`, customer) || picks;
            else picks = set(`rv-vendor-${id}`, vendor) || picks;
            picks = set(`rv-job-${id}`, job) || picks;
            if (picks) saves.push(BankingPage.setPicks(id));
            if (cat || picks) changed += 1;
        }
        await Promise.allSettled(saves);
        if (!quiet) toast(`Set on ${changed} ticked line${changed === 1 ? '' : 's'}`);
        return changed;
    },

    // Add selected (#1053): the ticked lines, after the bar's choices are
    // set on them, each with its own row's picks; each line that cannot
    // post (no category yet) is named in the toast with its reason, as a
    // warning, and stays ticked (W-190).
    async addSelected(feedId, accountId) {
        const ids = BankingPage._tickedIds();
        if (!ids.length) { toast('Tick the lines to add first: the box at the start of each row.', 'error'); return; }
        try {
            await BankingPage.applyToTicked({ quiet: true });
            await Promise.allSettled([...BankingPage._pendingCategories]);
            const lines = BankingPage._reviewLines || {};
            const picked = ids.map(id => ({ id, ...BankingPage._reviewPicks(id) }))
                .filter(p => Object.keys(p).length > 1);
            const r = await API.post(`/banking/accounts/${feedId}/feed/add-all`, { line_ids: ids, lines: picked });
            const skipped = new Set(r.skipped.map(x => x.id));
            const outside = BankingPage._outsideFilterAll(ids.filter(id => !skipped.has(id) && lines[id]).map(id => String(lines[id].date || '')));
            const notAdded = BankingPage._notAddedText(r.skipped, lines);
            const said = `Added ${r.added} of ${ids.length} ticked.${notAdded ? ` ${notAdded}` : ''}`;
            // a line left out is a warning, not a success (W-190)
            toast(outside ? `${said} ${outside}` : said, !r.added ? 'error' : (r.skipped.length ? 'warning' : undefined));
            await BankingPage._backToRegister(accountId);
            // the lines not added stay ticked, to be fixed and added again
            BankingPage._tickAgain(r.skipped.map(x => x.id));
            const typed = Object.fromEntries(picked.filter(p => p.payee).map(p => [p.id, p.payee]));
            BankingPage._offerFeedVendors((r.without_vendor || []).map(id => lines[id])
                .filter(Boolean).map(t => (typed[t.id] ? { ...t, payee: typed[t.id] } : t)));
        } catch (err) { toast(err.message, 'error'); }
    },

    // Each line Add selected or Add all did not add, named by its date,
    // the bank's text and its amount, with its own reason (W-190): "Not
    // added: Oct 3, 2026, BETA HOMES CHECK, $120.00: Pick a category …".
    // '' when every line was added.
    _notAddedText(skipped, lines = {}) {
        if (!skipped || !skipped.length) return '';
        const named = skipped.map(x => {
            const t = lines[x.id] || {};
            const day = x.date || t.date;
            const payee = x.payee || t.payee || t.description;
            const amount = x.amount != null ? x.amount : t.amount;
            const what = [day ? formatDate(day) : '', payee || '', amount != null && amount !== '' ? formatCurrency(amount) : '']
                .filter(Boolean).join(', ') || `line ${x.id}`;
            return `${what}: ${String(x.reason || '').replace(/\.$/, '')}`;
        });
        return `Not added (${skipped.length}): ${named.join('; ')}.`;
    },

    // Tick these review lines again after the list is drawn anew.
    _tickAgain(ids) {
        let any = false;
        for (const id of ids || []) {
            const box = document.querySelector(`input.review-tick[data-review-tick="${Number(id)}"]`);
            if (box) { box.checked = true; any = true; }
        }
        if (any) BankingPage.tickChanged();
    },

    // What a review row chose besides its category, as the add call takes it.
    _reviewPicks(lineId) {
        const val = (id) => { const el = document.getElementById(id); return el && el.value ? el.value : ''; };
        const picks = {};
        for (const [box, key] of [['rv-class', 'class_id'], ['rv-job', 'job_id'], ['rv-customer', 'customer_id']]) {
            const v = val(`${box}-${lineId}`);
            if (v) picks[key] = parseInt(v, 10);
        }
        const name = val(`rv-vendor-${lineId}`).trim();
        if (name) {
            const vendorId = BankingPage._payeeVendorId(name);
            if (vendorId) picks.vendor_id = vendorId; else picks.payee = name;
        }
        const memo = val(`rv-memo-${lineId}`).trim();
        if (memo) picks.memo = memo;
        // where on the job the cost belongs (#1501): only with a job; with
        // no Cost Type box, the type the row carried stays while its code does
        if (picks.job_id) {
            const t = (BankingPage._reviewLines || {})[lineId];
            const kept = BankingPage._rowCosts(t);
            const costs = BankingPage._costsFrom(document.getElementById(`rv-cost-code-${lineId}`),
                document.getElementById(`rv-cost-type-${lineId}`),
                { costCodeId: kept.code != null ? String(kept.code) : '', costType: kept.type || '' }, true);
            if (costs.cost_code_id != null) picks.cost_code_id = costs.cost_code_id;
            if (costs.cost_type) picks.cost_type = costs.cost_type;
        }
        return picks;
    },

    // A review row's class, job and name kept on the line as they are
    // picked (#904), as setCategory keeps the category: the whole row at
    // once, a box left blank clearing its pick, so a job the Customer box
    // just cleared (JobPicker, after this handler) is cleared on the line
    // too. Read a moment later for that reason; tracked with the category
    // saves, which Add, Add all, Rule… and the rest wait for.
    setPicks(lineId) {
        const saving = new Promise(resolve => setTimeout(resolve, 0))
            .then(() => {
                // the cost boxes show while a job is chosen (#1501), and
                // the rule's pair goes with the rule's job (#1521)
                BankingPage._ruleCostsFollowJob(lineId);
                BankingPage._syncReviewCosts(lineId);
                return API.request('PATCH', `/banking/transactions/${lineId}`, {
                    class_id: null, job_id: null, customer_id: null, vendor_id: null, payee: null, memo: null,
                    cost_code_id: null, cost_type: null,
                    ...BankingPage._reviewPicks(lineId),
                });
            })
            .then(saved => {
                const t = (BankingPage._reviewLines || {})[lineId];
                if (t && saved) Object.assign(t, saved);
            })
            .catch(err => toast(err.message, 'error'));
        BankingPage._pendingCategories.add(saving);
        saving.finally(() => BankingPage._pendingCategories.delete(saving));
        return saving;
    },

    // A line gone from To review by its own Add, Exclude or Match (#904):
    // only its row leaves the list. The rest of the list stays as it is,
    // each row with what was typed and the focus where it was; the page
    // around it (the counts, the register with the new entry, its balance,
    // Show excluded) is drawn again. The list as the server has it now
    // decides: a line that arrived meanwhile, or no list left, draws the
    // whole page again, as before.
    _drops: 0,
    async _dropReviewRow(lineId, accountId) {
        const content = document.getElementById('page-content');
        const live = content && content.querySelector('[data-review-panel]');
        const row = live && live.querySelector(`tr[data-review-line="${Number(lineId)}"]`);
        if (!row || !BankingPage._onRegister(accountId)) return BankingPage._backToRegister(accountId);
        const next = row.nextElementSibling || row.previousElementSibling;
        const hadFocus = row.contains(document.activeElement);
        row.remove();
        if (BankingPage._reviewLines) delete BankingPage._reviewLines[lineId];
        BankingPage.tickChanged();
        if (hadFocus && next) {
            const add = next.querySelector('button.btn-primary');
            if (add) add.focus();
        }
        const mine = ++BankingPage._drops;
        const box = document.getElementById('content');
        let html;
        try {
            html = await BankingPage.renderRegister(accountId, App.parseHash(location.hash).query);
        } catch (err) { return BankingPage._backToRegister(accountId); }
        if (mine !== BankingPage._drops || !live.isConnected) return;
        const at = box ? box.scrollTop : 0;
        const fresh = document.createElement('div');
        fresh.innerHTML = html;
        const panel = fresh.querySelector('[data-review-panel]');
        // The list's page as the server has it now (the draw above gave the
        // shared list the lines and kept its page): the rows this page
        // holds. One already shown stays as it is; one this page gained (the
        // next page's first line moves up as a line leaves; a line that
        // arrived meanwhile) is put in its place; one it lost leaves.
        const list = ListView.pageOf(BankingPage.REVIEW_LIST);
        const body = live.querySelector(`#${BankingPage.REVIEW_LIST}-table tbody`);
        if (!panel || !list || !body) {
            content.innerHTML = html;
        } else {
            const want = list.shown.map(t => String(t.id));
            const wanted = new Set(want);
            [...body.querySelectorAll('tr[data-review-line]')]
                .filter(tr => !wanted.has(tr.dataset.reviewLine)).forEach(tr => tr.remove());
            const have = new Map([...body.querySelectorAll('tr[data-review-line]')].map(tr => [tr.dataset.reviewLine, tr]));
            let gained = false;
            let at = body.firstElementChild;
            list.shown.forEach(t => {
                const id = String(t.id);
                let tr = have.get(id);
                if (!tr) {
                    const made = document.createElement('tbody');
                    made.innerHTML = BankingPage._reviewRow(t, accountId);
                    tr = made.firstElementChild;
                    gained = true;
                }
                if (tr !== at) body.insertBefore(tr, at);
                else at = at.nextElementSibling;
            });
            if (gained) BankingPage._fillReviewCats();
            ListView.shown(BankingPage.REVIEW_LIST);
            BankingPage.tickChanged();
            const head = live.querySelector('.card-header');
            if (head) head.replaceWith(panel.querySelector('.card-header'));
            const kids = [...fresh.childNodes];
            const i = kids.indexOf(panel);
            [...content.childNodes].forEach(n => { if (n !== live) n.remove(); });
            kids.slice(0, i).forEach(n => content.insertBefore(n, live));
            kids.slice(i + 1).forEach(n => content.appendChild(n));
        }
        if (box) box.scrollTop = at;
    },

    // Record a provider payout from the review queue (#584): the deposit
    // net clears the clearing account for the gross and books any fee, the
    // same split the register uses. Net is the statement amount (read-only);
    // gross prefills to the net (fee 0). The clearing balance is shown as
    // information only: it already holds the net of every capture not yet
    // paid out, so prefilling it would book the rest as fees. Raise the gross
    // only for a fee the capture did not book; the server refuses a gross over
    // the balance. Posts through the normal Add path so the line links and
    // voids/reconciliation behave as usual.
    showPayout(lineId, accountId) {
        const t = (BankingPage._reviewLines || {})[lineId];
        if (!t || !t.suggested_payout) return;
        const net = Math.abs(parseFloat(t.amount) || 0);
        const bal = parseFloat(t.suggested_payout.clearing_balance) || 0;
        const name = t.suggested_payout.display_name;
        const gross = net;
        openModal(`Record ${escapeHtml(name)} payout`, `
            <form onsubmit="BankingPage.submitPayout(event, ${lineId}, ${accountId})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Gross cleared ${hint(`This ${escapeHtml(formatCurrency(net))} deposit clears the ${escapeHtml(name)} clearing
                    account, which holds ${escapeHtml(formatCurrency(bal))} awaiting payout. Leave the gross
                    at the net unless the processor took a fee that was not booked when the payment came in:
                    the gross less the net is booked as fee.`, 'Gross cleared')}</label>
                        <input id="payout-gross" class="money" data-field="gross" type="number" step="any" value="${gross.toFixed(2)}"
                            oninput="BankingPage._payoutFee()"></div>
                    <div class="form-group"><label>Fee</label>
                        <input id="payout-fee" type="number" step="0.01" min="0" value="${Math.max(0, gross - net).toFixed(2)}" readonly></div>
                    <div class="form-group"><label>Net to bank</label>
                        <input id="payout-net" type="number" value="${net.toFixed(2)}" readonly></div>
                    <div class="form-group"><label>Clearing balance</label>
                        <input type="text" value="${escapeHtml(formatCurrency(bal))}" readonly aria-readonly="true"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Record payout</button>
                </div>
            </form>`);
    },

    // Fee = gross − net, recomputed as the gross changes; never negative.
    _payoutFee() {
        const gross = parseFloat($('#payout-gross').value) || 0;
        const net = parseFloat($('#payout-net').value) || 0;
        $('#payout-fee').value = Math.max(0, gross - net).toFixed(2);
    },

    async submitPayout(e, lineId, accountId) {
        e.preventDefault();
        const t = (BankingPage._reviewLines || {})[lineId];
        const sp = t && t.suggested_payout;
        if (!sp) return;
        const gross = parseFloat($('#payout-gross').value) || 0;
        const net = parseFloat($('#payout-net').value) || 0;
        if (gross < net) {
            AmountProblem.say(e.target, $('#payout-gross'), 'The gross cannot be less than the net');
            toast('The gross cannot be less than the net', 'error');
            return;
        }
        try {
            // The server builds the split from the gross, so the clearing and
            // fee account ids never touch the client.
            const paid = await API.post(`/banking/transactions/${lineId}/payout`, {
                provider: sp.provider, gross: String(gross),
            });
            closeModal();
            const outside = BankingPage._outsideFilter(BankingPage._lineDate(paid, lineId));
            toast(outside ? `Payout recorded. ${outside}` : 'Payout recorded');
            BankingPage._backToRegister(accountId);
        } catch (err) { AmountProblem.show(e.target, err, { gross: ['The gross cleared'] }); toast(err.message, 'error'); }
    },

    // A feed line added with a payee no vendor has (#491): the entry
    // posted with the payee as text, and a toast offers to make it a
    // vendor and name it on the entry, as the register's quick row does
    // (payeeTyped). Money out only; a name is asked once a session. A
    // transfer (a line categorised to a bank or card account) names nobody
    // and the server makes no vendor of it, so it is not offered; nor is a
    // line with no payee.
    _offerFeedVendors(lines) {
        const transfer = (t) => (BankingPage._reviewAccounts || [])
            .some(a => a.bank_kind && String(a.id) === String(t.category_account_id));
        const want = lines.filter(t => t && !t.vendor_id && parseFloat(t.amount) < 0 && (t.payee || '').trim()
            && !transfer(t)
            && !BankingPage._payeesAsked.has(t.payee.trim().toLowerCase()));
        if (!want.length) return;
        want.forEach(t => BankingPage._payeesAsked.add(t.payee.trim().toLowerCase()));
        const names = [...new Set(want.map(t => t.payee.trim()))];
        const ms = (typeof window !== 'undefined' && window.__payeeToastMs) || 15000;
        const text = names.length === 1 ? `Add "${names[0]}" as a vendor?`
            : `${names.length} payees are not on the vendor list. Add them as vendors?`;
        toastAction(text, 'Add', () => BankingPage.feedVendors(want.map(t => t.id)), ms, 'Not now', { focusOnShow: true });
    },

    async feedVendors(lineIds) {
        try {
            const r = await API.post('/banking/transactions/vendors', { line_ids: lineIds });
            const made = r.created.map(v => v.name);
            if (BankingPage._vendorNames) made.forEach(n => BankingPage._vendorNames.add(n.toLowerCase()));
            if (BankingPage._vendorsByName) r.created.forEach(v => BankingPage._vendorsByName.set(v.name.trim().toLowerCase(), { id: v.id, name: v.name }));
            toast(made.length === 1 ? `${made[0]} added to Vendors`
                : made.length ? `${made.length} vendors added` : `Linked to ${r.linked} vendor${r.linked === 1 ? '' : 's'}`);
        } catch (err) { toast(err.message, 'error'); }
    },

    async excludeLine(lineId, accountId) {
        try {
            await Promise.allSettled([...BankingPage._pendingCategories]);
            await API.post(`/banking/transactions/${lineId}/exclude`);
            BankingPage._dropReviewRow(lineId, accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // Exclude all shown (#705): every line the review list shows, after
    // a confirm that says how many. A month imported twice, or a year of
    // lines from before the books began, was one Exclude per line.
    // The lines To review shows: the page of the list in view (#1686).
    _shownIds() {
        const view = ListView.pageOf(BankingPage.REVIEW_LIST);
        return (view ? view.shown : []).map(t => Number(t.id)).filter(Number.isFinite);
    },

    // What Exclude all shown says to a screen reader: how many lines that is.
    _excludeAllSays() {
        const n = BankingPage._shownIds().length;
        return `Exclude all shown: ${n} statement line${n === 1 ? '' : 's'}`;
    },

    async excludeAll(feedId, accountId) {
        const ids = BankingPage._shownIds();
        if (!ids.length) return;
        const n = ids.length;
        if (!(await askConfirm(`Exclude all ${n} statement line${n === 1 ? '' : 's'} shown? They leave To review and nothing is posted; Show excluded brings any back.`))) return;
        try {
            const r = await API.post(`/banking/accounts/${feedId}/feed/exclude-all`, { line_ids: ids });
            toast(`Excluded ${r.excluded} statement line${r.excluded === 1 ? '' : 's'}`);
            BankingPage._backToRegister(accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async restoreLine(lineId, accountId) {
        try {
            await API.post(`/banking/transactions/${lineId}/restore`);
            toast('Restored to To review');
            BankingPage._backToRegister(accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async unmatchLine(lineId, accountId) {
        try {
            await API.post(`/banking/transactions/${lineId}/unmatch`);
            BankingPage._backToRegister(accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // A category picked in a line's dropdown is saved as it is picked, so
    // "Add all categorised" posts it and a reload still shows it. Before,
    // a pick lived only in the dropdown until that line's own Add: Add all
    // posted just the rule-categorised lines, and reloading lost the rest
    // (exploratory 2.17.3, W-M12).
    _pendingCategories: new Set(),

    // A bank rule from a statement line (#259): the rule form opens with
    // the payee as the pattern and the category chosen here filled in, so
    // the two screens that know the same payee hand it across; the vendor,
    // class and job picked on the row come too (#904), and the customer and
    // memo (#1075; a rule names no name that is no vendor's). Saved, the
    // rules run over
    // the queue, and the register comes back with every row's picks, which
    // are kept on the lines.
    async ruleFromLine(lineId, accountId) {
        const line = (BankingPage._reviewLines || {})[lineId] || {};
        const sel = document.getElementById(`cat-${lineId}`);
        await Promise.allSettled([...BankingPage._pendingCategories]);
        const accountChosen = sel && (sel.value || sel.dataset.current);
        const payee = (line.payee || line.description || '').trim();
        if (!payee) { toast('This line has no payee to make a rule from.', 'error'); return; }
        const picks = BankingPage._reviewPicks(lineId);
        BankRulesPage.showForm(null, {
            // the line's whole description names the rule, so the meter
            // number or reference is in view for a description pattern
            name: (line.description || '').trim() || payee,
            // the bank's text as it is written: a star it prints is a star
            // (NEW-259), not "anything"
            pattern: BankRulesPage.escapePattern(payee),
            account_id: accountChosen ? parseInt(accountChosen, 10) : '',
            vendor_id: picks.vendor_id || '',
            class_id: picks.class_id || '',
            job_id: picks.job_id || '',
            // where on that job the cost belongs (#1501)
            cost_code_id: picks.cost_code_id || '',
            cost_type: picks.cost_type || '',
            customer_id: picks.customer_id || '',
            memo: picks.memo || '',
            // a Name that is no vendor's: the form offers it as a new
            // vendor (#1221)
            new_vendor: picks.payee || '',
            from: 'a statement line',
            afterSave: async ({ vendor } = {}) => {
                // a vendor the form made for this line's Name: the line
                // keeps it as its pick, as it keeps a vendor named on it
                if (vendor && picks.payee) await BankingPage._keepNewVendor(lineId, vendor);
                // the rules run on this line's account only (#1577); Apply
                // rules on another account's To Review, or Apply Rules Now,
                // runs them there
                const feed = line.bank_account_id;
                try { await API.post(feed ? `/bank-rules/apply?bank_account_id=${feed}` : '/bank-rules/apply'); } catch (e) { /* the rule is saved; the queue catches it on the next import */ }
                App.refresh();
            },
        });
    },

    // The vendor a rule from this line made (#1221): known to the Name
    // boxes, and named in this line's, saved as its pick.
    async _keepNewVendor(lineId, vendor) {
        const key = (vendor.name || '').trim().toLowerCase();
        if (!key) return;
        if (BankingPage._vendorsByName) BankingPage._vendorsByName.set(key, { id: vendor.id, name: vendor.name });
        if (BankingPage._vendorNames) BankingPage._vendorNames.add(key);
        const box = document.getElementById(`rv-vendor-${lineId}`);
        if (!box) return;
        box.value = vendor.name;
        await BankingPage.setPicks(lineId);
    },

    setCategory(lineId, sel) {
        const value = sel.value ? parseInt(sel.value, 10) : null;
        const saving = API.request('PATCH', `/banking/transactions/${lineId}`, { category_account_id: value })
            .then(() => { sel.dataset.current = value ? String(value) : ''; })
            .catch(err => { sel.value = sel.dataset.current || ''; toast(err.message, 'error'); });
        BankingPage._pendingCategories.add(saving);
        saving.finally(() => BankingPage._pendingCategories.delete(saving));
        return saving;
    },

    async addAll(feedId, accountId) {
        try {
            // A pick made a moment ago may still be on its way.
            await Promise.allSettled([...BankingPage._pendingCategories]);
            const lines = BankingPage._reviewLines || {};
            // the lines it posts: each with a category, as the server takes them
            const categorised = Object.values(lines).filter(t => {
                const sel = document.getElementById(`cat-${t.id}`);
                return sel ? !!sel.dataset.current : !!t.category_account_id;
            });
            // each row's own class, job and name go with it (#671)
            const picked = Object.values(lines)
                .map(t => ({ id: t.id, ...BankingPage._reviewPicks(t.id) }))
                .filter(p => Object.keys(p).length > 1);
            const r = await API.post(`/banking/accounts/${feedId}/feed/add-all`, picked.length ? { lines: picked } : undefined);
            const skipped = new Set(r.skipped.map(x => x.id));
            const outside = BankingPage._outsideFilterAll(categorised.filter(t => !skipped.has(t.id)).map(t => String(t.date || '')));
            const notAdded = BankingPage._notAddedText(r.skipped, lines);
            const said = `Added ${r.added}.${notAdded ? ` ${notAdded}` : ''}`;
            toast(outside ? `${said} ${outside}` : said, r.skipped.length ? 'warning' : undefined);
            BankingPage._backToRegister(accountId);
            const typed = Object.fromEntries(picked.filter(p => p.payee).map(p => [p.id, p.payee]));
            BankingPage._offerFeedVendors((r.without_vendor || []).map(id => lines[id])
                .filter(Boolean).map(t => (typed[t.id] ? { ...t, payee: typed[t.id] } : t)));
        } catch (err) { toast(err.message, 'error'); }
    },

    // Apply rules (#1577): the bank rules run on this account's To Review
    // only; Bank Rules → Apply Rules Now runs them on every account's. A
    // category picked by hand stays (#1578).
    async applyRules(feedId, accountId) {
        try {
            const r = await API.post(`/bank-rules/apply?bank_account_id=${feedId}`);
            const name = (BankingPage._ctx && BankingPage._ctx.accountName) || 'this account';
            toast(BankRulesPage.applyMessage(r, name));
            BankingPage._backToRegister(accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async findMatches(feedId, accountId) {
        try {
            const r = await API.post(`/banking/accounts/${feedId}/feed/auto-match`);
            const inBooks = r.already_in_books ? `; ${r.already_in_books} already in the books through an earlier statement line` : '';
            toast(`Matched ${r.matched} statement line${r.matched === 1 ? '' : 's'}${inBooks}`);
            BankingPage._backToRegister(accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // Match's date range (#1050): 30 days either side of the line by
    // default, or 90 days, a year or all dates; the choice is kept for the
    // sitting (this tab), so the next line opens with it.
    MATCH_RANGES: [['30', '30 days'], ['90', '90 days'], ['365', 'A year'], ['all', 'All dates']],
    _matchRange() {
        let kept = BankingPage._matchDays;
        if (!kept) { try { kept = sessionStorage.getItem('sb.matchDays'); } catch (e) { kept = null; } }
        return BankingPage.MATCH_RANGES.some(([v]) => v === kept) ? kept : '30';
    },
    _keepMatchRange(value) {
        BankingPage._matchDays = value;
        try { sessionStorage.setItem('sb.matchDays', value); } catch (e) { /* kept in memory for the sitting */ }
    },
    async matchRangeChanged(sel, lineId, accountId) {
        BankingPage._keepMatchRange(sel.value);
        await BankingPage.showMatch(lineId, accountId, { refocus: true });
    },

    async showMatch(lineId, accountId, { refocus = false } = {}) {
        try {
            const days = BankingPage._matchRange();
            const cands = await API.get(`/banking/transactions/${lineId}/candidates?days=${days}`);
            // each posting's date, for Matched to say one the dates leave out
            BankingPage._matchDates = Object.fromEntries(cands.map(c => [c.line_id, c.date]));
            const rows = cands.map(c => `<tr>
                <td>${formatDate(c.date)} <span style="font-size:10px; color:var(--gray-400);">${c.days_off ? c.days_off + 'd off' : 'same day'}</span></td>
                <td>${escapeHtml(c.payee || c.description || '')}</td>
                <td>${escapeHtml(c.reference || '')}</td>
                <td style="font-size:10px;">${escapeHtml(sourceWord(c.source_type, c.source_kind, c.doc_label))}</td>
                <td class="actions"><button class="btn btn-sm btn-primary" onclick="BankingPage.matchLine(${lineId}, ${c.line_id}, ${accountId})" aria-label="Match to ${escapeHtml(c.payee || c.description || 'this posting')}, ${formatDate(c.date)}">Match</button></td>
            </tr>`).join('');
            const range = BankingPage.MATCH_RANGES.find(([v]) => v === days)[1];
            const within = days === 'all' ? 'on any date' : `within ${range.toLowerCase()} of this line`;
            const opts = BankingPage.MATCH_RANGES.map(([v, label]) => `<option value="${v}"${v === days ? ' selected' : ''}>${label}</option>`).join('');
            const bar = `<div style="margin-bottom:8px; font-size:12px;"><label for="match-range">Look for postings</label>
                <select id="match-range" data-readonly-ok onchange="BankingPage.matchRangeChanged(this, ${lineId}, ${accountId})" style="margin-left:6px;">${opts}</select>
                <span style="color:var(--gray-500); margin-left:6px;">either side of the line's date</span></div>`;
            // with nothing to match, the line most often pays open bills
            // (or is a customer's payment): name that way, and open it
            const offer = BankingPage._feedPayOffer(lineId, accountId);
            const t = (BankingPage._reviewLines || {})[lineId];
            const moneyIn = t && parseFloat(t.amount) > 0;
            const payWay = !offer ? ''
                : moneyIn ? ` If it is a ${T('customer').toLowerCase()}'s payment, pick or check the ${T('customer').toLowerCase()} under <strong>Receive payment</strong> above.`
                : ' If it pays open bills, pick or check the vendor under <strong>Pay bills</strong> above.';
            openModal('Match to a posting', bar + offer + (rows
                ? `<div class="table-container"><table><thead><tr><th scope="col">Date</th><th scope="col">Payee / description</th><th scope="col">Ref #</th><th scope="col">Type</th><th scope="col" class="actions">Actions</th></tr></thead><tbody>${rows}</tbody></table></div>`
                : `<p>Nothing in the books has this amount ${within}.${payWay} Otherwise look further back, or use <strong>Add</strong> to post it.</p>`));
            if (!rows && offer) await BankingPage.openFeedPay(lineId, accountId, { focus: !refocus });
            if (refocus) { const sel = document.getElementById('match-range'); if (sel) sel.focus(); }
        } catch (err) { toast(err.message, 'error'); }
    },

    // Receive payment / Pay bills from a line (#1056): a money-in line
    // pays a customer's open invoices, a money-out line a vendor's open
    // bills, in full or in part. The server posts one payment for the
    // line's whole amount, on its date, into or out of this account, and
    // matches it to the line; what is not applied stays a credit on the
    // customer or a prepayment to the vendor, as Receive Payments and Pay
    // Bills leave it. When a card processor kept a fee out of the deposit
    // (#1689), the payment is the line plus the fee typed in the panel.
    _feedPayOffer(lineId, accountId) {
        const t = (BankingPage._reviewLines || {})[lineId];
        if (!t) return '';
        const moneyIn = parseFloat(t.amount) > 0;
        const what = moneyIn ? `pays ${T('customer').toLowerCase()} ${T('invoices').toLowerCase()} still open` : 'pays vendor bills still open';
        return `<div class="feed-pay" data-write style="margin:0 0 10px; padding:8px; border:1px solid var(--gray-200); border-radius:4px;">
                <button type="button" class="btn btn-sm btn-secondary" data-write id="feed-pay-open" aria-expanded="false" aria-controls="feed-pay-panel" onclick="BankingPage.openFeedPay(${lineId}, ${accountId})">${moneyIn ? 'Receive payment…' : 'Pay bills…'}</button>
                <span style="font-size:11px; color:var(--gray-500); margin-left:6px;">when this ${moneyIn ? 'deposit' : 'payment'} ${what}</span>
                <div id="feed-pay-panel" hidden style="margin-top:8px;"></div>
            </div>`;
    },

    _feedPayCtx: null,

    async openFeedPay(lineId, accountId, { focus = true } = {}) {
        const t = (BankingPage._reviewLines || {})[lineId];
        const panel = document.getElementById('feed-pay-panel');
        const opener = document.getElementById('feed-pay-open');
        if (!t || !panel) return;
        const open = BankingPage._feedPayCtx;
        if (!panel.hidden && open && open.lineId === lineId) {
            // already open (by itself, when nothing matched): keep the picks
            const party = document.getElementById('feed-pay-party');
            if (party && focus) party.focus();
            return;
        }
        const moneyIn = parseFloat(t.amount) > 0;
        const ctx = { lineId, accountId, moneyIn, amount: Math.abs(parseFloat(t.amount) || 0), docs: [] };
        BankingPage._feedPayCtx = ctx;
        let picked = '';
        let options = '';
        let payee = t.payee || t.description || '';
        const parties = moneyIn ? (BankingPage._customers || [])
            : [...(BankingPage._vendorsByName || new Map()).values()].sort((a, b) => a.name.localeCompare(b.name));
        if (moneyIn) {
            const sel = document.getElementById(`rv-customer-${lineId}`);
            picked = String((sel && sel.value) || t.pick_customer_id || '');
        } else {
            const box = document.getElementById(`rv-vendor-${lineId}`);
            if (box && box.value.trim()) payee = box.value;
            picked = String(BankingPage._payeeVendorId(box ? box.value : '') || t.pick_vendor_id || t.rule_vendor_id || '');
        }
        if (!picked) picked = await BankingPage._feedPayGuess(moneyIn, ctx.amount, payee, parties);
        if (BankingPage._feedPayCtx !== ctx || document.getElementById('feed-pay-panel') !== panel) return;  // closed or reopened meanwhile
        options = parties.map(p => `<option value="${p.id}"${String(p.id) === picked ? ' selected' : ''}>${escapeHtml(moneyIn ? customerLabel(p) : p.name)}</option>`).join('');
        const who = moneyIn ? T('Customer') : 'Vendor';
        panel.innerHTML = `<form id="feed-pay-form" onsubmit="BankingPage.submitFeedPay(event)" data-amount-form>
                <div class="form-group" style="margin-bottom:6px;"><label for="feed-pay-party">${who}</label>
                    <select id="feed-pay-party" onchange="BankingPage.loadFeedPayDocs()"><option value="">Pick the ${who.toLowerCase()}…</option>${options}</select></div>
                <div id="feed-pay-docs"></div>
                ${moneyIn ? BankingPage._feedPayFeeHtml() : ''}
                <p id="feed-pay-sum" aria-live="polite" style="font-size:12px; margin:6px 0;"></p>
                <div class="form-actions">
                    <button type="submit" class="btn btn-primary" id="feed-pay-submit">${moneyIn ? 'Receive payment' : 'Pay bills'}</button>
                </div>
            </form>`;
        panel.hidden = false;
        if (opener) opener.setAttribute('aria-expanded', 'true');
        if (window.App && typeof window.App.lockForms === 'function') window.App.lockForms(panel);
        // The picker takes focus as it appears, before the open invoices or
        // bills of the one picked are read: after that read, the focus sat
        // on Receive payment… while it ran, where a key pressed meanwhile
        // went to the button, and was then taken from wherever Tab or a
        // click had moved it (#1406).
        const party = document.getElementById('feed-pay-party');
        if (party && focus) party.focus();
        await BankingPage.loadFeedPayDocs();
    },

    // Processing fee (#1689): what a card processor kept before the money
    // reached the bank, and the expense it goes to; the blank account is
    // the one the online providers' fees use.
    _feedPayFeeHtml() {
        const accounts = (BankingPage._accounts || []).filter(a => a.account_type === 'expense' && a.is_active !== false);
        return `<div class="form-grid" style="margin-top:8px;">
                <div class="form-group"><label for="feed-pay-fee">Processing fee taken out (optional)</label>
                    <input id="feed-pay-fee" class="money" data-field="fee_amount" type="number" step="any" oninput="BankingPage.feedPayFeeChanged()"></div>
                <div class="form-group"><label for="feed-pay-fee-account">Fee expense account</label>
                    <select id="feed-pay-fee-account" data-field="fee_account_id"><option value="">Default (Merchant Account Fees)</option>${accounts.map(a =>
                        `<option value="${a.id}">${escapeHtml((a.account_number ? a.account_number + ' · ' : '') + a.name)}</option>`).join('')}</select></div>
            </div>`;
    },

    _feedPayFeeCents() {
        const box = document.getElementById('feed-pay-fee');
        return box ? Math.max(0, Math.round((parseFloat(box.value) || 0) * 100)) : 0;
    },

    // What there is to apply, in cents: the line, and the fee with it
    _feedPayCovers(ctx) { return Math.round(ctx.amount * 100) + BankingPage._feedPayFeeCents(); },

    // A fee typed after the invoices were filled: they are filled again
    // with what the payment now comes to, unless an amount was typed
    feedPayFeeChanged() {
        const ctx = BankingPage._feedPayCtx;
        if (!ctx) return;
        if (!ctx.typed) {
            const puts = BankingPage._feedPayFill(ctx);
            for (const box of document.querySelectorAll('#feed-pay-docs input.feed-pay-amount')) {
                const put = puts.get(String(box.dataset.doc)) || 0;
                box.value = put ? (put / 100).toFixed(2) : '';
            }
        }
        BankingPage._feedPaySum();
    },

    // An amount typed in the Apply column is the person's from then on
    feedPayTyped() {
        if (BankingPage._feedPayCtx) BankingPage._feedPayCtx.typed = true;
        BankingPage._feedPaySum();
    },

    // How much of each open document the payment covers, by its id
    _feedPayFill(ctx) {
        let left = BankingPage._feedPayCovers(ctx);
        const dueOf = d => Math.round((parseFloat(d.balance_due) || 0) * 100);
        const exact = ctx.docs.filter(d => dueOf(d) === left);
        const puts = new Map();
        for (const d of ctx.docs) {
            const due = dueOf(d);
            const put = exact.length === 1 ? (d === exact[0] ? due : 0) : Math.max(0, Math.min(due, left));
            left -= put;
            puts.set(String(d.id), put);
        }
        return puts;
    },

    // The one to pay or receive from when the line does not say: the one
    // whose name begins the bank's payee text ("PARTS DEPOT #4411" is Parts
    // Depot), the longest such name, since the bank naming someone beats an
    // amount that happens to agree; else the only one with an open bill (or
    // invoice) of exactly the line's amount; else none ('').
    async _feedPayGuess(moneyIn, amount, payee, parties) {
        const text = String(payee || '').trim().toLowerCase();
        let best = null;
        for (const p of parties) {
            const name = String(p.name || '').trim().toLowerCase();
            if (!name || !text.startsWith(name) || /[a-z0-9]/.test(text.charAt(name.length))) continue;
            if (!best || name.length > best.name.length) best = { id: String(p.id), name };
        }
        if (best) return best.id;
        const known = new Set(parties.map(p => String(p.id)));
        const cents = Math.round((amount || 0) * 100);
        try {
            const docs = await fetchAllPages(moneyIn ? '/invoices?open_only=true' : '/bills?open_only=true');
            const who = new Set(docs
                .filter(d => d.status !== 'void' && Math.round((parseFloat(d.balance_due) || 0) * 100) === cents)
                .map(d => String(moneyIn ? (d.bill_to_customer_id || d.customer_id) : d.vendor_id)));
            if (who.size === 1) {
                const [id] = who;
                if (known.has(id)) return id;
            }
        } catch (err) { /* no guess: the panel says to pick one */ }
        return '';
    },

    // the open invoices or bills of the one picked, oldest first, each
    // filled with what the line covers, oldest first, as Receive Payments
    // fills them; but when just one of them is still due exactly the line's
    // amount, the line plainly pays that one, so only it is filled
    async loadFeedPayDocs() {
        const ctx = BankingPage._feedPayCtx;
        const party = document.getElementById('feed-pay-party');
        const box = document.getElementById('feed-pay-docs');
        if (!ctx || !party || !box) return;
        if (!party.value) {
            ctx.docs = [];
            box.innerHTML = `<p style="font-size:12px;">Pick the ${ctx.moneyIn ? `${T('customer').toLowerCase()} to see their open ${T('invoices').toLowerCase()}` : 'vendor to see their open bills'}.</p>`;
            BankingPage._feedPaySum();
            return;
        }
        const id = parseInt(party.value, 10);
        let docs;
        try {
            docs = ctx.moneyIn
                ? await fetchAllPages(`/invoices?customer_id=${id}&open_only=true&billed_to=true`)
                : await fetchAllPages(`/bills?vendor_id=${id}&open_only=true`);
        } catch (err) { toast(err.message, 'error'); return; }
        if (BankingPage._feedPayCtx !== ctx || party.value !== String(id)) return;
        docs = docs.filter(d => d.status !== 'void' && (parseFloat(d.balance_due) || 0) > 0)
            .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.id - b.id));
        ctx.docs = docs;
        ctx.typed = false;
        const word = ctx.moneyIn ? T('Invoice') : 'Bill';
        if (!docs.length) {
            box.innerHTML = `<p style="font-size:12px;">${escapeHtml(party.options[party.selectedIndex].text)} has no open ${ctx.moneyIn ? T('invoices').toLowerCase() : 'bills'}.</p>`;
            BankingPage._feedPaySum();
            return;
        }
        const puts = BankingPage._feedPayFill(ctx);
        const rows = docs.map(d => {
            const due = Math.round((parseFloat(d.balance_due) || 0) * 100);
            const put = puts.get(String(d.id));
            const num = ctx.moneyIn ? d.invoice_number : (d.bill_number || d.id);
            return `<tr>
                <td>${escapeHtml(String(num || ''))}</td>
                <td>${formatDate(d.date)}</td>
                <td class="amount">${formatCurrency(d.balance_due)}</td>
                <td><input type="number" class="feed-pay-amount money" data-doc="${d.id}" data-due="${(due / 100).toFixed(2)}" step="any" value="${put ? (put / 100).toFixed(2) : ''}" aria-label="Amount to apply to ${escapeHtml((ctx.moneyIn ? invoiceDocName(d) : word).toLowerCase())} ${escapeHtml(String(num || ''))}" oninput="BankingPage.feedPayTyped()" style="width:110px;"></td>
            </tr>`;
        }).join('');
        box.innerHTML = `<div class="table-container"><table><thead><tr><th scope="col">${escapeHtml(word)}</th><th scope="col">Date</th><th scope="col" class="amount">Still due</th><th scope="col">Apply</th></tr></thead><tbody>${rows}</tbody></table></div>`;
        if (window.App && typeof window.App.lockForms === 'function') window.App.lockForms(box);
        BankingPage._feedPaySum();
    },

    _feedPayAmounts() {
        return [...document.querySelectorAll('#feed-pay-docs input.feed-pay-amount')]
            .map(i => ({ id: parseInt(i.dataset.doc, 10), cents: Math.round((parseFloat(i.value) || 0) * 100) }))
            .filter(a => a.cents > 0);
    },

    // what the line covers, what is applied, and where the rest goes
    _feedPaySum() {
        const ctx = BankingPage._feedPayCtx;
        const out = document.getElementById('feed-pay-sum');
        if (!ctx || !out) return;
        const fee = BankingPage._feedPayFeeCents();
        const line = BankingPage._feedPayCovers(ctx);
        const applied = BankingPage._feedPayAmounts().reduce((n, a) => n + a.cents, 0);
        const money = (c) => formatCurrency(c / 100);
        if (fee) {
            // the payment is the line plus the fee (#1689)
            const whole = `this line's ${money(line - fee)} plus the ${money(fee)} fee`;
            out.textContent = applied > line ? `Applied ${money(applied)}, more than ${whole}, ${money(line)}. Lower an amount.`
                : applied === line ? `Applying ${money(line)}: ${whole}.`
                : `Applying ${money(applied)} of ${money(line)}, ${whole}; the ${money(line - applied)} left over stays a credit on the ${T('customer').toLowerCase()}, to apply later.`;
        } else if (applied > line) {
            out.textContent = `Applied ${money(applied)}, more than this line's ${money(line)}. Lower an amount.`;
        } else if (applied === line) {
            out.textContent = `Applying all of this line's ${money(line)}.`;
        } else {
            const rest = ctx.moneyIn ? `stays a credit on the ${T('customer').toLowerCase()}, to apply later` : 'stays a prepayment to the vendor, to apply later';
            out.textContent = `Applying ${money(applied)} of this line's ${money(line)}; the ${money(line - applied)} left over ${rest}.`;
        }
    },

    async submitFeedPay(e) {
        e.preventDefault();
        const ctx = BankingPage._feedPayCtx;
        const party = document.getElementById('feed-pay-party');
        if (!ctx || !party) return;
        if (!party.value) { toast(`Pick the ${ctx.moneyIn ? T('customer').toLowerCase() : 'vendor'} first.`, 'error'); party.focus(); return; }
        // an Apply figure finer than a cent, a minus, or more than its
        // document still owes, at its box (#1442)
        const form = e.target;
        // (the fee's box is checked with them, #1689; it has nothing due)
        const boxes = [...document.querySelectorAll('#feed-pay-docs input.feed-pay-amount, #feed-pay-fee')];
        if (AmountProblem.rows(form, boxes)) return;
        const over = boxes.find(i => i.dataset.due !== undefined && Math.round((parseFloat(i.value) || 0) * 100) > Math.round((parseFloat(i.dataset.due) || 0) * 100));
        if (over) {
            const said = `${AmountProblem.label(over)}: ${formatCurrency(parseFloat(over.value))} is more than the ${formatCurrency(parseFloat(over.dataset.due))} still due.`;
            AmountProblem.say(form, over, said);
            toast(said, 'error');
            return;
        }
        const amounts = BankingPage._feedPayAmounts();
        if (!amounts.length) { toast(`Enter an amount to apply to at least one ${ctx.moneyIn ? T('invoice').toLowerCase() : 'bill'}.`, 'error'); return; }
        const { lineId, accountId, moneyIn } = ctx;
        const picks = BankingPage._reviewPicks(lineId);
        const body = moneyIn
            ? { customer_id: parseInt(party.value, 10), allocations: amounts.map(a => ({ invoice_id: a.id, amount: (a.cents / 100).toFixed(2) })) }
            : { vendor_id: parseInt(party.value, 10), allocations: amounts.map(a => ({ bill_id: a.id, amount: (a.cents / 100).toFixed(2) })) };
        if (picks.class_id) body.class_id = picks.class_id;
        if (picks.memo) body.memo = picks.memo;
        const fee = moneyIn ? BankingPage._feedPayFeeCents() : 0;
        if (fee) {
            body.fee_amount = (fee / 100).toFixed(2);
            const feeAccount = document.getElementById('feed-pay-fee-account');
            if (feeAccount && feeAccount.value) body.fee_account_id = parseInt(feeAccount.value, 10);
        }
        try {
            await Promise.allSettled([...BankingPage._pendingCategories]);
            const done = await API.post(`/banking/transactions/${lineId}/${moneyIn ? 'receive-payment' : 'pay-bills'}`, body);
            closeModal();
            const who = party.options[party.selectedIndex].text;
            const said = moneyIn ? `Payment from ${who} received and matched` : `Bills of ${who} paid and matched`;
            const outside = BankingPage._outsideFilter(BankingPage._lineDate(done, lineId));
            toast(outside ? `${said}. ${outside}` : said);
            BankingPage._feedPayCtx = null;
            BankingPage._dropReviewRow(lineId, accountId);
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    async matchLine(lineId, ledgerLineId, accountId) {
        try {
            await Promise.allSettled([...BankingPage._pendingCategories]);
            await API.post(`/banking/transactions/${lineId}/match`, { line_id: ledgerLineId });
            const outside = BankingPage._outsideFilter(String((BankingPage._matchDates || {})[ledgerLineId] || ''));
            toast(outside ? `Matched. ${outside}` : 'Matched');
            closeModal();
            BankingPage._dropReviewRow(lineId, accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async voidEntry(sourceType, txnId, accountId) {
        if (!(await askConfirm('Void this entry? A reversing entry is posted; the original stays in the ledger.', { danger: true }))) return;
        const path = sourceType === 'transfer' ? `/transfers/${txnId}/void`
            : sourceType === 'cc_charge' ? `/cc-charges/${txnId}/void`
            : `/banking/entries/${txnId}/void`;
        try {
            await API.post(path);
            toast('Voided');
            BankingPage._backToRegister(accountId);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The row's category box is narrow: a sub-account's path is cut short
    // when the list is closed, so the whole name is its tooltip.
    _titleCategory(sel) {
        const o = sel.options[sel.selectedIndex];
        sel.title = o && o.value ? o.text : '';
    },

    _quickEntryRow(accountId, kind, chart, outLabel, inLabel) {
        const cats = BankingPage._categoryNames((chart || [])
            .filter(a => a.id !== accountId && BankingPage.CATEGORY_TYPES.includes(a.account_type)))
            .map(({ a, name }) => `<option value="${a.id}">${accountLabel(a, name)}${a.bank_kind ? ' (transfer)' : ''}</option>`).join('');
        const key = `onkeydown="BankingPage._quickKey(event, ${accountId})"`;
        const now = new Date();
        const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
        // the date of this register's last post, while the page lives (#566)
        const carried = BankingPage._lastDate[accountId] || '';
        // the row lives in its own <tfoot>, after the entries (a <tbody>
        // before them, read newest first, #903); every field is
        // named for the new entry, apart from the page's other fields
        return `<tfoot><tr id="reg-quick-entry" data-write style="background:var(--primary-light);">
                    <td><input type="date" id="qe-date" aria-label="New entry date" value="${carried || today}" data-carried="${carried}" style="width:120px; font-size:11px; padding:2px 4px;" ${key}></td>
                    <td><input type="text" id="qe-payee" list="qe-payee-vendors" autocomplete="off" aria-label="New entry payee" placeholder="Payee" style="width:100%; font-size:11px; padding:2px 4px;" onblur="BankingPage.payeeTyped(this.value, BankingPage._rowMoneyIn(), 'qe-payee')" ${key}>${BankingPage._vendorDatalist('qe-payee-vendors')}</td>
                    <td><input type="text" id="qe-memo" aria-label="New entry memo" placeholder="Memo" style="width:100%; font-size:11px; padding:2px 4px;" ${key}></td>
                    <td><input type="text" id="qe-ref" aria-label="New entry check or reference number" placeholder="Ref" style="width:60px; font-size:11px; padding:2px 4px;" ${key}></td>
                    <td></td>
                    <td>${AccountQuickAdd.picker('<select id="qe-category" aria-label="New entry category" data-no-search ' + key + ' onchange="BankingPage._titleCategory(this)" style="font-size:11px; padding:2px 4px; max-width:150px;"><option value="">Category…</option>' + cats + '</select>', 'register', { ctx: accountId, id: 'qe-category-add', style: 'font-size:11px; padding:2px 6px;' })}${BankingPage._quickClassHtml(key)}</td>
                    <td class="amount"><input type="number" step="0.01" min="0" id="qe-out" class="money" aria-label="New entry ${escapeHtml(outLabel)}" placeholder="0.00" style="width:90px; font-size:11px; padding:2px 4px; text-align:right;" ${key}></td>
                    <td class="amount"><input type="number" step="0.01" min="0" id="qe-in" class="money" aria-label="New entry ${escapeHtml(inLabel)}" placeholder="0.00" style="width:90px; font-size:11px; padding:2px 4px; text-align:right;" ${key}></td>
                    <td></td><td></td>
                    <td><button type="button" class="btn btn-sm btn-primary" onclick="BankingPage.postQuickEntry(${accountId})">Post</button></td>
                </tr>
                <tr data-write><td colspan="11" id="qe-category-host" style="padding:0; border:0;"></td></tr></tfoot>`;
    },

    // The entry row's Class (#671), as + Entry has it: shown once the
    // company has a class of its own, the default class chosen unless
    // Settings asks for a class to be picked every time.
    _quickClassHtml(key) {
        if (!BankingPage._lineClassShown()) return '';
        const blank = ClassWarn.enabled();
        return ClassPick.picker({ id: 'qe-class', aria: `New entry ${T('class').toLowerCase()}`,
            attrs: ` data-no-search ${key} style="display:block; margin-top:2px; font-size:11px; padding:2px 4px; max-width:150px;"`,
            list: BankingPage._classes_(), archived: 'none', pickDefault: !blank, kept: '',
            lead: blank ? ClassPick.chooseOption() : '<option value="">—</option>' });
    },

    // In the entry row's place while a class is chosen (#663). The
    // company's default class (Uncategorized) counts every line with no
    // class, the row's entry among them, so there the balance is the
    // reason alone.
    _entryRowOff(isDefault = false) {
        const cls = T('class').toLowerCase();
        // a company with a class of its own has a class box on the row
        // (#671); the balance is the reason then too
        const why = isDefault || BankingPage._lineClassShown() ? `the running balance counts this ${cls} only`
            : `it has no ${cls} box, and the running balance counts this ${cls} only`;
        return `<tfoot><tr id="reg-quick-entry-off" data-write><td colspan="11" style="padding:6px 10px; font-size:11px; color:var(--gray-500);">The entry row is hidden while a ${cls} is chosen: ${why}. Choose All ${T('classes').toLowerCase()} to use it, or post with + Entry.</td></tr></tfoot>`;
    },

    // Enter in the quick row. As before, it posts the entry, unless the
    // preference "Enter moves between fields" is on (#480): then it moves
    // to the row's next field, and only Enter in the last amount (or Post)
    // posts, the rule every form follows. Enter on a button is its own.
    _quickKey(event, accountId) {
        if (event.key !== 'Enter' || event.defaultPrevented) return;
        // the category list never posted on Enter; it only moves through
        if (!DataEntryPrefs.enter_moves && event.target.tagName === 'SELECT') return;
        const row = document.getElementById('reg-quick-entry');
        if (row && enterMovesOn(event, row)) return;
        event.preventDefault();
        BankingPage.postQuickEntry(accountId);
    },

    // The date of the last entry posted in each register, by account id,
    // for the quick row and + Entry to open with (#566, QuickBooks keeps
    // it). Held in memory only: it lasts the page's life, and sign-in
    // reloads the page. One register's date is not another's.
    _lastDate: {},

    // An entry dated outside the register's From and To would leave the
    // list without a word when it is drawn again: the toast says so (#663).
    _outsideFilter(date) {
        const f = BankingPage._regFilter;
        if (date && f.start_date && date < f.start_date) return `Its date, ${formatDate(date)}, is before the From date, so the register does not show it.`;
        if (date && f.end_date && date > f.end_date) return `Its date, ${formatDate(date)}, is after the To date, so the register does not show it.`;
        return '';
    },

    // Several entries posted at once (Add all categorised): those the
    // register's dates leave out, said as _outsideFilter says one.
    _outsideFilterAll(dates) {
        if (dates.length === 1) return BankingPage._outsideFilter(dates[0]);
        const f = BankingPage._regFilter;
        const before = (d) => !!(d && f.start_date && d < f.start_date);
        const after = (d) => !!(d && f.end_date && d > f.end_date);
        const out = dates.filter(d => before(d) || after(d));
        if (!out.length) return '';
        const side = out.some(before) && out.some(after) ? 'before the From date or after the To date'
            : out.some(before) ? 'before the From date' : 'after the To date';
        return out.length === 1
            ? `One of them, dated ${formatDate(out[0])}, is ${side}, so the register does not show it.`
            : `${out.length} of them are dated ${side}, so the register does not show them.`;
    },

    // The date a statement line posted on: the answer's, else the queue's.
    _lineDate(answer, lineId) {
        const line = (BankingPage._reviewLines || {})[lineId] || {};
        return String((answer && answer.date) || line.date || '');
    },

    // The quick row posts through the same call as + Entry (#329): money
    // out from the left amount box, money in from the right one (a card's
    // charge and payment the same way), one of them; then the register
    // redraws on its filter (#663) with the entry in place and the row
    // ready for the next.
    async postQuickEntry(accountId) {
        const v = (sel) => (document.getElementById(sel) || {}).value || '';
        const out = parseFloat(v('qe-out') || '0'), inn = parseFloat(v('qe-in') || '0');
        if (!v('qe-category')) { toast('Choose a category', 'error'); return; }
        if ((out > 0) === (inn > 0)) { toast('Enter an amount in one column', 'error'); return; }
        const data = {
            account_id: accountId,
            date: v('qe-date'),
            amount: out > 0 ? (-out).toFixed(2) : inn.toFixed(2),
            category_account_id: parseInt(v('qe-category'), 10),
            payee: v('qe-payee') || null,
            vendor_id: BankingPage._payeeVendorId(v('qe-payee')),
            description: v('qe-memo') || null,
            check_number: v('qe-ref') || null,
        };
        // the row's class (#671), when it has the box; a transfer keeps it too
        const classBox = document.getElementById('qe-class');
        if (classBox) {
            data.class_id = classBox.value ? parseInt(classBox.value, 10) : null;
            if (!(await ClassWarn.okValue(data.class_id))) return;
        }
        // a date far from today asks first, as every form does (#481),
        // unless it is the last entry's date carried over (#566)
        const dateBox = document.getElementById('qe-date');
        const carried = dateBox && dateBox.dataset ? dateBox.dataset.carried : undefined;
        if (!(await TxnWarn.ok(null, { date: data.date, carried }))) return;
        try {
            // a check number the account already has: keep it or edit it
            const posted = await CheckNumberWarn.send(
                q => API.post('/banking/transactions', data, q ? { query: q } : undefined),
                document.getElementById('qe-ref'));
            if (!posted) return;
            BankingPage._lastDate[accountId] = data.date;
            const outside = BankingPage._outsideFilter(data.date);
            toastPosted(outside ? `Entry posted. ${outside}` : 'Entry posted');
            BankingPage.payeeTyped(data.payee, inn > 0, 'qe-payee');
            await BankingPage.go(BankingPage._regUrl(accountId));
            BankingPage._focusPayee();
        } catch (err) { toast(err.message, 'error'); }
    },

    // The cursor in the new row's Payee once the register is drawn, and
    // kept there through any redraw that follows the post (the page can
    // draw more than once as its lists arrive): tried every 50 ms for a
    // second until the box has the focus (W-17 / NEW-146).
    _focusPayee(tries = 20) {
        // Yield to an open toast question (the Add payee / Not now prompt moves
        // focus to itself); do not yank the keyboard back out of it.
        const active = document.activeElement;
        if (active && active.closest && active.closest('#toast-container')) return;
        const next = document.getElementById('qe-payee');
        if (next && document.activeElement !== next) {
            next.focus();
            if (typeof next.scrollIntoView === 'function') next.scrollIntoView({ block: 'center' });
        }
        if (tries > 0 && (!next || document.activeElement !== next)) {
            setTimeout(() => BankingPage._focusPayee(tries - 1), 50);
        }
    },

    // ------------------------------------------------------------------
    // + Entry (posts) and Transfer
    // ------------------------------------------------------------------
    async showEntryForm(accountId, entry = null) {
        BankingPage._chartAll = await API.get('/accounts');
        const accounts = BankingPage._chartAll.filter(a => a.is_active !== false);
        const me = accounts.find(a => a.id === accountId) || {};
        const isCard = me.bank_kind === 'credit_card';
        const catOpts = BankingPage._categoryNames(accounts
            .filter(a => a.id !== accountId && BankingPage.CATEGORY_TYPES.includes(a.account_type)))
            .map(({ a, name }) => `<option value="${a.id}">${accountLabel(a, name)}${a.bank_kind ? ' (' + BankingPage._kindLabel(a.bank_kind).toLowerCase() + ')' : ''}</option>`).join('');
        BankingPage._accounts = accounts;
        if (!BankingPage._vendorNames) {
            const vendors = await API.get('/vendors?active_only=true').catch(() => null);
            if (vendors) BankingPage._setVendors(vendors);
        }
        // the names a deposit line can carry (#606): every open of the form
        // reads the list afresh, so a donor added elsewhere is there
        const customers = await API.get('/customers?active_only=true&tree=1').catch(() => null);
        if (customers) {
            BankingPage._customers = customers;
            BankingPage._customerNames = new Set(customers.map(c => c.name.toLowerCase()));
        }
        await Nonprofit.loadFunds();
        // a new entry on a register shown for one class takes that class
        // (#663), so one posted as the class line suggests stays in the
        // list; an edit keeps its own
        const ctx = BankingPage._ctx || {};
        const shownFor = !entry && ctx.accountId === accountId && String(BankingPage._regFilterId) === String(accountId)
            && BankingPage._regFilter.class_id ? ctx.classId : null;
        const classGroup = await classFormGroupHtml(shownFor || undefined);
        // the entry's job beside its class (#671 put one on the review row)
        const jobGroup = await jobFormGroupHtml(entry ? entry.job_id : null);
        // and where on the job its cost belongs (#1501), as a bill line says
        await BankingPage._loadCosts();
        const costGroups = jobGroup ? BankingPage._costGroupsHtml() : '';
        // a new entry opens on the register's last posted date (#566); an
        // edit fills in its own
        const carried = (!entry && BankingPage._lastDate[accountId]) || '';
        PendingFiles.reset();  // files attached before the first save (#881)
        openModal('New Register Entry', `
            <form onsubmit="BankingPage.saveEntry(event, ${accountId})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Date *</label>
                        <input name="date" type="date" required value="${carried || todayISO()}" data-carried="${carried}"></div>
                    <div class="form-group"><label>Amount * ${hint(isCard ? 'Negative = a charge (owe more). Positive = a payment to the card.' : 'Negative = money out (a payment). Positive = money in (a deposit).', 'Amount')}</label>
                        <input name="amount" class="money" type="number" step="any" required></div>
                    <div class="form-group"><label>Payee</label>
                        <input name="payee" id="entry-payee" list="entry-payee-vendors" autocomplete="off" onblur="BankingPage.payeeTyped(this.value, BankingPage._formMoneyIn(), 'entry-payee')">
                        ${BankingPage._vendorDatalist('entry-payee-vendors')}</div>
                    <div class="form-group"><label>Check / ref #</label>
                        <input name="check_number"></div>
                    <div class="form-group full-width" id="entry-category-group"><label>Category * ${hint('(the other side of the entry; a bank or card account makes it a transfer)', 'Category')}</label>
                        ${AccountQuickAdd.picker(`<select name="category_account_id" id="entry-category"><option value="">Select…</option>${catOpts}</select>`, 'register', { ctx: accountId, id: 'entry-category-add', label: 'Add a new account…' })}</div>
                    <div class="form-group full-width"><label>Memo</label>
                        <input name="description"></div>
                    ${classGroup}
                    ${jobGroup}
                    ${costGroups}
                    <div class="form-group" id="entry-name-group"><label>${T('Customer')} <span style="font-weight:normal; color:var(--gray-500);">(who the money came from or went to)</span></label>
                        ${BankingPage.nameSelectHtml('entry-name', 'customer_id', null, `${T('Customer')}`)}</div>
                    <div class="form-group full-width" id="entry-splits" style="display:none;">
                        <label>Split across accounts ${hint("(each line's share of the amount; a loan payment's principal and interest, a check that pays several things, a card processor's deposit as the gross with the fee taken out)", 'Split across accounts')}</label>
                        <table class="data-table" style="font-size:12px;"><thead><tr><th scope="col">Account</th><th scope="col" class="amount">Amount</th><th scope="col">Taken out</th><th scope="col">${T('Customer')}</th>${Nonprofit.classHeadHtml()}${BankingPage._splitCostHeadHtml()}<th scope="col">Memo</th><th scope="col"></th></tr></thead>
                        <tbody id="entry-split-rows"></tbody></table>
                        ${BankingPage.newNameBoxHtml()}
                        <div style="display:flex; gap:8px; align-items:center; margin-top:4px;">
                            <button type="button" class="btn btn-sm btn-secondary" onclick="BankingPage.addSplitRow()">+ Line</button>
                            <span id="entry-split-note" role="status" style="font-size:11px; color:var(--gray-500);"></span>
                        </div>
                    </div>
                    <div class="form-group full-width">
                        <button type="button" class="btn btn-sm btn-secondary" id="entry-split-toggle" onclick="BankingPage.toggleSplits()">Split this entry…</button>
                    </div>
                </div>
                ${entry ? '' : PendingFiles.stripHtml()}
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Entry</button>
                </div>
            </form>
            ${entry ? BankingPage._attachmentsHtml(entry.id) + (typeof activityPanelHtml === 'undefined' ? '' : activityPanelHtml('bank_entry', entry.id)) : ''}`, { onClose: () => PendingFiles.discard() });
        BankingPage._splitCats = catOpts;
        if (entry) BankingPage._fillEntryForm(entry);
        if (entry) BankingPage.loadAttachments(entry.id);
        const form = document.querySelector('#modal-body form');
        if (form && form.job_id) form.job_id.addEventListener('change', () => BankingPage._syncCosts(form));
        BankingPage._syncCosts(form);
    },

    // ------------------------------------------------------------------
    // Cost code and cost type (#1501): where on the job an entry's cost
    // belongs when its account alone does not say. The bill form's pickers
    // (CostCodes, CostTypes in utils.js) and its gate: the Cost Code box
    // once the company has cost codes, the Cost Type box beside it in
    // construction mode. Shown while a job is chosen, as the sales lines'
    // are (SalesCost): with no job the entry sends none, and the server
    // refuses them. A plain entry has the two boxes beside the Job box; a
    // split's lines have a pair each. What the form has no box for rides
    // along on it (data-cost-code-id / data-cost-type), so an edit keeps it.
    // ------------------------------------------------------------------
    async _loadCosts() {
        if (typeof CostCodes === 'undefined') return;
        await Promise.all([CostCodes.load(), CostTypes.load()]);
    },
    _costsOn() { return typeof CostCodes !== 'undefined' && CostCodes.any(); },
    _typesOn() { return BankingPage._costsOn() && CostTypes.any(); },
    _costGroupsHtml() {
        if (!BankingPage._costsOn()) return '';
        let html = `<div class="form-group entry-cost-group"><label for="entry-cost-code">Cost Code</label>
            <select name="cost_code_id" id="entry-cost-code" class="entry-cost-code">${CostCodes.optionsHtml(null)}</select></div>`;
        if (BankingPage._typesOn()) {
            html += `<div class="form-group entry-cost-group"><label for="entry-cost-type">Cost Type ${hint("(blank uses the cost code's own type)", 'Cost Type')}</label>
                <select name="cost_type" id="entry-cost-type" class="entry-cost-type">${CostTypes.optionsHtml(null)}</select></div>`;
        }
        return html;
    },
    _splitCostHeadHtml() {
        if (!BankingPage._costsOn()) return '';
        return '<th scope="col" class="split-cost-col">Cost Code</th>'
            + (BankingPage._typesOn() ? '<th scope="col" class="split-cost-col" title="Blank uses the cost code\'s own type">Cost Type</th>' : '');
    },
    _splitCostCellsHtml(n) {
        if (!BankingPage._costsOn()) return '';
        return `<td class="split-cost-col"><select class="split-cost-code" aria-label="Split line ${n} cost code" data-no-search>${CostCodes.optionsHtml(null)}</select></td>`
            + (BankingPage._typesOn() ? `<td class="split-cost-col"><select class="split-cost-type" aria-label="Split line ${n} cost type" data-no-search>${CostTypes.optionsHtml(null)}</select></td>` : '');
    },
    // An archived (inactive) cost code by its own code and name, as the bank
    // rule dialog shows one: the server sends its name, so no id is shown.
    _archivedCode(name) {
        return `${name || 'Cost code'} (archived)`;
    },
    // a code or type the lists no longer hold (an archived code) stays a choice
    _setCostBox(sel, value, label) {
        if (!sel) return;
        const want = value == null ? '' : String(value);
        if (want && sel.options && ![...sel.options].some(o => o.value === want) && typeof document.createElement === 'function') {
            const opt = document.createElement('option');
            opt.value = want;
            opt.textContent = label || want;
            sel.appendChild(opt);
        }
        sel.value = want;
    },
    // Show the boxes while a job is chosen: the entry's pair on a plain
    // entry, the lines' columns while the split shows.
    _syncCosts(form) {
        if (!form || typeof form.querySelectorAll !== 'function') return;
        const job = !!(form.job_id && form.job_id.value);
        const split = BankingPage._splitsOpen();
        form.querySelectorAll('.entry-cost-group').forEach(el => { el.style.display = job && !split ? '' : 'none'; });
        const lineJob = [...form.querySelectorAll('#entry-split-rows tr')].some(r => r.dataset.jobId);
        form.querySelectorAll('.split-cost-col').forEach(el => { el.hidden = !(job || lineJob); });
    },
    // The pair to send for a line: from its boxes when the form has them
    // (none while the line is on no job), else what it carried in.
    _costsFrom(codeSel, typeSel, carried, onJob) {
        if (!codeSel) {
            return {
                cost_code_id: carried.costCodeId ? parseInt(carried.costCodeId, 10) : null,
                cost_type: carried.costType || null,
            };
        }
        if (!onJob) return { cost_code_id: null, cost_type: null };
        const code = codeSel.value ? parseInt(codeSel.value, 10) : null;
        let type;
        if (typeSel) type = typeSel.value || null;
        // no Cost Type box (outside construction): a type the line carried
        // stays while its code does; a new code brings its own
        else type = String(code || '') === String(carried.costCodeId || '') ? (carried.costType || null) : null;
        return { cost_code_id: code, cost_type: type };
    },

    // The receipt behind a register entry (#600): the same panel, files and
    // routes as a journal entry's. Only an entry already posted has one.
    _attachmentsHtml(id) {
        return `<div style="margin-top:12px; border-top:1px solid var(--gray-300); padding-top:8px;">
            <div style="font-weight:700; font-size:12px; margin-bottom:4px;">Attachments</div>
            <div id="entry-attachments-list" style="margin-bottom:8px; font-size:11px;">Loading...</div>
            <div style="display:flex; gap:6px; align-items:center;">
                <input type="file" id="entry-attach-file" aria-label="File to attach" style="font-size:11px;">
                <button type="button" class="btn btn-sm btn-secondary" onclick="BankingPage.uploadAttachment(${id})">Attach</button>
            </div>
        </div>`;
    },

    // `opts.keep`: a voided entry's files, listed to open, without Delete.
    async loadAttachments(id, opts = {}) {
        const el = $('#entry-attachments-list');
        if (!el) return;
        try {
            const attachments = await API.get(`/attachments/bank_entry/${id}`);
            if (attachments.length === 0) {
                el.innerHTML = '<span style="color:var(--text-muted);">No attachments</span>';
            } else {
                el.innerHTML = attachments.map(a =>
                    `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:0 8px; padding:2px 0;">
                        ${AttachmentPreview.link(a)}
                        ${a.file_size == null ? '' : `<span style="color:var(--gray-400);">(${formatFileSize(a.file_size)})</span>`}
                        ${opts.keep ? '' : `<button type="button" data-destructive aria-label="Delete attachment" class="btn btn-sm btn-danger" onclick="BankingPage.deleteAttachment(${a.id},${id})" style="padding:0 4px; font-size:10px;">X</button>`}
                        ${storedFileNote(a)}
                    </div>`
                ).join('');
            }
        } catch (e) { el.innerHTML = ''; }
    },

    async uploadAttachment(id) {
        const fileInput = $('#entry-attach-file');
        if (!fileInput?.files[0]) { toast('Select a file first', 'error'); return; }
        const formData = new FormData();
        formData.append('file', fileInput.files[0]);
        try {
            const resp = await API.fetch(`/api/attachments/bank_entry/${id}`, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Upload failed'));
            toast('Attachment uploaded');
            fileInput.value = '';
            BankingPage.loadAttachments(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    async deleteAttachment(attachmentId, id) {
        if (!(await askConfirm('Delete this attachment?', { danger: true }))) return;
        try {
            await API.del(`/attachments/${attachmentId}`);
            toast('Attachment deleted');
            BankingPage.loadAttachments(id);
        } catch (err) { toast(err.message, 'error'); }
    },

    // Edit (#388): a register entry opens in the + Entry form, filled in;
    // Save sends it back as a PUT and the row is rewritten in place.
    async editEntry(txnId, accountId) {
        try {
            const entry = await API.get(`/banking/entries/${txnId}`);
            await BankingPage.showEntryForm(accountId, entry);
        } catch (err) { toast(err.message, 'error'); }
    },

    // The form as "Edit entry": the entry's fields in the boxes, its split
    // lines when it has them, and the entry id on the form for saveEntry.
    // What the form has no box for rides along on it and goes back with
    // the save (#388 review): the entry's job when there is no Job box,
    // and each split line's own class and job. A class archived since
    // keeps its place in the list.
    _fillEntryForm(entry) {
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        const title = document.getElementById('modal-title');
        if (title) title.textContent = 'Edit entry';
        form.dataset.entryId = entry.id;
        form.dataset.jobId = entry.job_id || '';
        form.date.defaultValue = form.date.value = entry.date;  // the saved date (TxnWarn.ok, #813)
        form.amount.value = Number(entry.amount).toFixed(2);
        form.payee.value = entry.payee || '';
        form.dataset.payee = (entry.payee || '').trim();
        form.dataset.vendorId = entry.vendor_id || '';
        form.check_number.value = entry.reference || '';
        form.description.value = entry.description || '';
        BankingPage._setName(form.customer_id, entry.customer_id, entry.customer_name);
        form.category_account_id.value = entry.category_account_id || '';
        if (form.class_id) {
            const want = entry.class_id ? String(entry.class_id) : '';
            ClassPick.keep(form.class_id, want, want ? `${entry.class_name || T('Class') + ' ' + want} (archived)` : '—');
        }
        // a job made inactive since keeps its place, or saving would clear it
        if (form.job_id && entry.job_id && ![...form.job_id.options].some(o => o.value === String(entry.job_id))) {
            const opt = document.createElement('option');
            opt.value = String(entry.job_id);
            opt.textContent = `${entry.job_name || T('Job') + ' ' + entry.job_id} (inactive)`;
            form.job_id.appendChild(opt);
            form.job_id.value = String(entry.job_id);
        }
        // the plain entry's cost code and cost type (#1501)
        form.dataset.costCodeId = entry.cost_code_id || '';
        form.dataset.costType = entry.cost_type || '';
        BankingPage._setCostBox(form.cost_code_id, entry.cost_code_id, BankingPage._archivedCode((entry.cost_code_names || {})[entry.cost_code_id]));
        BankingPage._setCostBox(form.cost_type, entry.cost_type, entry.cost_type);
        // a gift on a named donor's line gets the thank-you letter (#606)
        if (Terms.isNonprofit() && entry.gift_letters && entry.gift_letters.length) {
            const box = document.createElement('div');
            box.className = 'form-group full-width';
            box.id = 'entry-gift-letters';
            box.innerHTML = entry.gift_letters.map(g =>
                `<button type="button" class="btn btn-sm btn-secondary" onclick="window.open('/api/donors/gifts/bank-entry/${g.line_id}/acknowledgment/pdf','_blank')">Acknowledgment (PDF): ${escapeHtml(g.customer_name || '')} ${formatCurrency(g.amount)}</button> `
                + `<button type="button" class="btn btn-sm btn-secondary" onclick="Donors.emailAcknowledgment('bank-entry', ${g.line_id})">Email</button>`).join('<br>');
            const grid = form.querySelector('.form-grid');
            if (grid) grid.appendChild(box);
        }
        if (entry.splits && entry.splits.length) {
            if (!BankingPage._splitsOpen()) BankingPage.toggleSplits();
            const body = document.getElementById('entry-split-rows');
            if (body) body.innerHTML = '';
            entry.splits.forEach(sp => {
                BankingPage.addSplitRow();
                const row = body ? body.lastElementChild : null;
                if (!row) return;
                row.querySelector('.split-cat').value = sp.category_account_id;
                // a line that goes the other way from the entry (a fee on a
                // deposit, a refund on a check, #387) is shown as it was
                // typed: its own number with Taken out ticked
                const part = Number(sp.amount);
                const against = (part < 0) !== (Number(entry.amount) < 0);
                row.querySelector('.split-amt').value = (against ? -part : part).toFixed(2);
                row.querySelector('.split-fee').checked = against;
                row.querySelector('.split-memo').value = sp.description || '';
                BankingPage._setName(row.querySelector('.split-name'), sp.customer_id, null);
                BankingPage._setSplitClass(row, sp.class_id);
                row.dataset.classId = sp.class_id || '';
                row.dataset.jobId = sp.job_id || '';
                // the line's cost code and cost type (#1501)
                row.dataset.costCodeId = sp.cost_code_id || '';
                row.dataset.costType = sp.cost_type || '';
                BankingPage._setCostBox(row.querySelector('.split-cost-code'), sp.cost_code_id, BankingPage._archivedCode((entry.cost_code_names || {})[sp.cost_code_id]));
                BankingPage._setCostBox(row.querySelector('.split-cost-type'), sp.cost_type, sp.cost_type);
            });
            BankingPage.splitNote();
        }
        // a reconciled entry says so as it opens: its amount and date stay
        // as the statement has them (the server refuses a change)
        if (entry.reconciled_note) {
            form.date.readOnly = true;
            form.amount.readOnly = true;
            const note = document.createElement('div');
            note.id = 'entry-reconciled-note';
            note.setAttribute('role', 'note');
            note.className = 'form-group full-width';
            note.style.cssText = 'display:block; padding:8px 10px; border:1px solid var(--warning, #b7791f); border-radius:4px; font-size:12px;';
            note.textContent = entry.reconciled_note;
            const grid = form.querySelector('.form-grid');
            if (grid) grid.prepend(note); else form.prepend(note);
        }
    },

    // Splits (#330): the Category becomes the first line and more lines
    // take their share; the note says what is left to place. Posted as one
    // entry with several lines, as the API's `splits`. A line can go the
    // other way from the entry (#387): "Taken out" on a line makes it run
    // opposite the entry's direction, so a card processor's fee is typed as
    // the positive number the statement shows and the deposit's lines are
    // the gross income and the fee, adding up to the net the bank got. The
    // same box on a check is a refund netted against it. Only the magnitude
    // typed counts, so the line's own sign (620 or −620) does not matter.
    // The table is shown and hidden by style, not the hidden attribute:
    // .form-group's display:flex won over `hidden`, so the lines showed
    // before "Split this entry…" and what was typed there did not count
    // (2.23.5 round 2, NEW-141).
    _splitsOpen() {
        const box = document.getElementById('entry-splits');
        return !!box && box.style.display !== 'none';
    },
    toggleSplits() {
        const box = document.getElementById('entry-splits');
        if (!box) return;
        const open = !BankingPage._splitsOpen();
        box.style.display = open ? '' : 'none';
        const toggle = document.getElementById('entry-split-toggle');
        if (toggle) toggle.textContent = open ? 'Not a split' : 'Split this entry…';
        // six columns of lines are wider than the 700px dialog: the dialog
        // takes the line-item tables' width while the split shows, so no
        // sideways scroll (NEW-204, the owner's, 2.31.6 gate)
        const modal = document.getElementById('modal');
        if (modal && modal.contains(box)) modal.classList.toggle('modal--wide', open);
        // each line names its own; the entry's single name is for a plain entry
        const nameGroup = document.getElementById('entry-name-group');
        if (nameGroup) nameGroup.style.display = open ? 'none' : '';
        // the single Category box is for a plain entry too: a split's first
        // line is the category the entry posts under, so the box goes away
        // while the lines show, its pick carried to the first line, and comes
        // back with the first line's account when the split is undone. The
        // box's pick wins over whatever the first line held from an earlier
        // split: split, undo, pick another category, split again, and the
        // first line is the new pick (2.31.6, W-110)
        const catGroup = document.getElementById('entry-category-group');
        const cat = document.getElementById('entry-category');
        if (catGroup) catGroup.style.display = open ? 'none' : '';
        if (open && !document.querySelectorAll('#entry-split-rows tr').length) { BankingPage.addSplitRow(); BankingPage.addSplitRow(); }
        const first = document.querySelector('#entry-split-rows tr .split-cat');
        if (open && cat && first && cat.value) first.value = cat.value;
        if (!open && cat && first && first.value) cat.value = first.value;
        BankingPage.splitNote();
        BankingPage._syncCosts(box.closest ? box.closest('form') : null);
    },
    // The Name (customer, a donor in a nonprofit) on a deposit line (#606):
    // a select of active customers with "+ New Customer" at the top, as the
    // document forms have it. Small cell helpers in the journal form's mould.
    _nameOptions(selected) {
        const list = BankingPage._customers || [];
        return `<option value="">—</option>`
            + (App.isLocked() ? '' : `<option value="__new__">+ ${T('New Customer')}</option>`)
            + list.map(c => `<option value="${c.id}"${c.id === selected ? ' selected' : ''}>${escapeHtml(customerLabel(c))}</option>`).join('');
    },
    nameSelectHtml(id, name, selected, label) {
        return `<select${id ? ` id="${id}"` : ''}${name ? ` name="${name}"` : ''} aria-label="${escapeHtml(label)}" onchange="BankingPage.nameChosen(this)">${BankingPage._nameOptions(selected)}</select>`;
    },
    nameCellHtml(cls, selected, label) {
        return `<td><select class="${cls}" aria-label="${escapeHtml(label)}" onchange="BankingPage.nameChosen(this)">${BankingPage._nameOptions(selected)}</select></td>`;
    },
    nameFromRow(row) {
        const v = row.querySelector('.split-name')?.value;
        return v && v !== '__new__' ? parseInt(v, 10) : null;
    },
    // A name an edit opens on stays a choice though the customer has since
    // gone inactive (the list holds active ones only).
    _setName(sel, id, name) {
        if (!sel) return;
        const want = id ? String(id) : '';
        if (want && ![...sel.options].some(o => o.value === want)) {
            const opt = document.createElement('option');
            opt.value = want;
            opt.textContent = name || `${T('Customer')} ${want}`;
            sel.appendChild(opt);
        }
        sel.value = want;
    },
    // a class archived since stays a choice on its line, as in the journal form
    _setSplitClass(row, id) {
        const want = id ? String(id) : '';
        ClassPick.keep(row.querySelector('.split-fund'), want, want ? `${T('Class')} ${want} (archived)` : '');
    },
    // "+ New Customer" opens one small box under the form; Save adds the
    // customer, offers it in every name picker and picks it where it was asked.
    newNameBoxHtml() {
        if (App.isLocked()) return '';
        return `<div id="entry-new-name" style="display:none; margin-top:6px; padding:8px; border:1px solid var(--gray-300); border-radius:4px;" onkeydown="BankingPage.newNameKey(event)">
            <div style="font-weight:700; font-size:11px; margin-bottom:4px;">Quick Add ${T('Customer')}</div>
            <input id="entry-new-name-input" placeholder="Name *" aria-label="${T('Customer')} name" aria-required="true" maxlength="200" style="width:60%;">
            <button type="button" class="btn btn-sm btn-primary" onclick="BankingPage.saveNewName()">Save</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="BankingPage.cancelNewName()">Cancel</button>
        </div>`;
    },
    _newNameFor: null,
    nameChosen(sel) {
        const box = document.getElementById('entry-new-name');
        if (!box || sel.value !== '__new__') { if (box && sel.value !== '__new__') box.style.display = 'none'; return; }
        BankingPage._newNameFor = sel;
        box.style.display = 'block';
        const input = document.getElementById('entry-new-name-input');
        if (input) input.focus();
    },
    newNameKey(e) {
        if (e.key === 'Enter' && e.target.tagName !== 'BUTTON') { e.preventDefault(); e.stopPropagation(); BankingPage.saveNewName(); }
        else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); BankingPage.cancelNewName(); }
    },
    cancelNewName() {
        const box = document.getElementById('entry-new-name');
        if (box) box.style.display = 'none';
        if (BankingPage._newNameFor) BankingPage._newNameFor.value = '';
        BankingPage._newNameFor = null;
    },
    async saveNewName() {
        const input = document.getElementById('entry-new-name-input');
        const name = input ? input.value.trim() : '';
        if (!name) { toast(`${T('Customer')} name is required`, 'error'); if (input) input.focus(); return; }
        try {
            const made = await API.post('/customers', { name });
            (BankingPage._customers = BankingPage._customers || []).push(made);
            if (BankingPage._customerNames) BankingPage._customerNames.add(name.toLowerCase());
            const opt = `<option value="${made.id}">${escapeHtml(made.name)}</option>`;
            document.querySelectorAll('#modal-body select[name="customer_id"], #modal-body .split-name')
                .forEach(sel => sel.insertAdjacentHTML('beforeend', opt));
            if (BankingPage._newNameFor) BankingPage._newNameFor.value = String(made.id);
            input.value = '';
            document.getElementById('entry-new-name').style.display = 'none';
            BankingPage._newNameFor = null;
        } catch (err) {
            const dupes = err.status === 409 && err.detail && err.detail.duplicates;
            toast(dupes ? `Not added: ${dupes.map(d => d.name).join(', ')} already exists` : err.message, 'error');
        }
    },

    addSplitRow() {
        const body = document.getElementById('entry-split-rows');
        if (!body) return;
        const n = body.querySelectorAll('tr').length + 1;
        body.insertAdjacentHTML('beforeend', `<tr>
            <td><select class="split-cat" aria-label="Split line ${n} account" data-no-search><option value="">Select…</option>${BankingPage._splitCats || ''}</select></td>
            <td class="amount"><input class="split-amt money" type="number" step="any" aria-label="Split line ${n} amount" oninput="BankingPage.splitNote()" style="text-align:right;"></td>
            <td style="text-align:center;"><input class="split-fee" type="checkbox" style="width:auto;" aria-label="Split line ${n} taken out" title="A fee the processor kept, or a refund netted against a check: this line goes the other way from the entry" onchange="BankingPage.splitNote()"></td>
            ${BankingPage.nameCellHtml('split-name', null, `${T('Customer')}, line ${n}`)}${Nonprofit.classCellHtml('split', null)}${BankingPage._splitCostCellsHtml(n)}
            <td><input class="split-memo" type="text" aria-label="Split line ${n} memo"></td>
            <td><button type="button" class="btn btn-sm btn-secondary" aria-label="Remove split line ${n}" onclick="this.closest('tr').remove(); BankingPage.splitNote();">×</button></td>
        </tr>`);
        if (typeof body.closest === 'function') BankingPage._syncCosts(body.closest('form'));
    },
    // The entry's direction: +1 for money in (a deposit), −1 for money out
    // (a check). Nothing typed yet counts as +1. A split line follows this
    // direction, and "Taken out" flips it (#387).
    _entrySign(form) {
        const amt = parseFloat(form.amount.value || '0') || 0;
        return amt < 0 ? -1 : 1;
    },
    // A split line's signed amount. A plain line runs the entry's direction;
    // "Taken out" makes it go the opposite way — a fee on a deposit, or a
    // refund on a check. Only the magnitude typed is used, so 620 and −620
    // both read as the entry's side. Null when nothing was typed.
    _splitAmount(row, sign) {
        const typed = row.querySelector('.split-amt').value;
        if (typed === '') return null;
        const mag = Math.abs(parseFloat(typed) || 0);
        const dir = row.querySelector('.split-fee').checked ? -sign : sign;
        return dir * mag;
    },
    splitNote() {
        const note = document.getElementById('entry-split-note');
        const form = note ? note.closest('form') : null;
        if (!note || !form) return;
        const total = parseFloat(form.amount.value || '0') || 0;
        const sign = BankingPage._entrySign(form);
        const placed = [...form.querySelectorAll('#entry-split-rows tr')].reduce((sum, r) => sum + (BankingPage._splitAmount(r, sign) || 0), 0);
        const left = Math.round((total - placed) * 100) / 100;
        note.textContent = total ? (left === 0 ? `Every cent of ${formatCurrency(total)} is placed` : `${formatCurrency(left)} of ${formatCurrency(total)} still to place (a fee or a refund goes the other way: tick Taken out)`) : 'Enter the amount first';
    },

    // The split lines to post. A line with an amount but no account, or an
    // account but no amount, is said so and nothing posts (2.23.5 round 2,
    // W-13: a −120.00 line with no account was dropped without a word and
    // the entry posted short). A line with neither is an empty row and is
    // skipped.
    _splitLines(form) {
        if (!BankingPage._splitsOpen()) return null;
        const rows = [...form.querySelectorAll('#entry-split-rows tr')];
        const sign = BankingPage._entrySign(form);
        const splits = [];
        rows.forEach((r, i) => {
            const account = r.querySelector('.split-cat').value;
            const amount = r.querySelector('.split-amt').value;
            if (!account && amount === '') return;
            if (!account) throw new Error(`Split line ${i + 1} has an amount but no account. Choose the account, or remove the line.`);
            if (amount === '') throw new Error(`Split line ${i + 1} has an account but no amount. Enter its share, or remove the line.`);
            splits.push({
                category_account_id: parseInt(account, 10),
                amount: BankingPage._splitAmount(r, sign).toFixed(2),
                description: r.querySelector('.split-memo').value || null,
                // the name on the line (#606); null clears it
                customer_id: BankingPage.nameFromRow(r),
                // a line's own class: the picker's when the form shows one,
                // else the one carried from the entry (#388)
                ...(r.querySelector('.split-fund')
                    ? (Nonprofit.fundFromRow(r, 'split') ? { class_id: Nonprofit.fundFromRow(r, 'split') } : {})
                    : (r.dataset.classId ? { class_id: parseInt(r.dataset.classId, 10) } : {})),
                ...(r.dataset.jobId ? { job_id: parseInt(r.dataset.jobId, 10) } : {}),
                // where on its job the line's cost belongs (#1501)
                ...BankingPage._costsFrom(r.querySelector('.split-cost-code'), r.querySelector('.split-cost-type'),
                    r.dataset, !!(r.dataset.jobId || jobIdFromForm(form))),
            });
        });
        return splits.length ? splits : null;
    },

    // The split lines, for ClassWarn: the rows _splitLines posts, so an
    // empty one is not asked about.
    _splitClassLines: {
        rows: '#entry-split-rows tr',
        cls: 'split',
        used: r => !!(r.querySelector('.split-cat').value || r.querySelector('.split-amt').value),
    },

    // The entry as the form has it now, for a post or an edit's save.
    // Throws the sentence to show when it can't be sent.
    _entryData(form, accountId) {
        const splits = BankingPage._splitLines(form);
        if (!splits && !form.category_account_id.value) throw new Error('Choose a category, or split the entry');
        const data = {
            account_id: accountId,
            date: form.date.value,
            amount: form.amount.value,
            category_account_id: splits ? splits[0].category_account_id : parseInt(form.category_account_id.value, 10),
            payee: form.payee.value || null,
            // a vendor picked or exactly typed; an edit keeps its own while the payee is as it was (#590)
            vendor_id: BankingPage._payeeVendorId(form.payee.value, form.dataset.entryId
                ? { payee: form.dataset.payee || '', vendorId: form.dataset.vendorId ? parseInt(form.dataset.vendorId, 10) : null } : null),
            description: form.description.value || null,
            check_number: form.check_number.value || null,
            class_id: classIdFromForm(form),
            job_id: jobIdFromForm(form),
            ...(splits ? { splits } : {}),
        };
        // the plain entry's name (#606), money in or out: null clears it;
        // a box left on "+ New" is not sent, so an edit keeps the name
        const name = form.customer_id.value;
        if (!splits && name !== '__new__') data.customer_id = name ? parseInt(name, 10) : null;
        // an edit with no Job box (the company has no active job) sends the
        // entry's own job back; with a box, what the box holds is sent
        if (form.dataset.entryId && !form.job_id) data.job_id = form.dataset.jobId ? parseInt(form.dataset.jobId, 10) : null;
        // a plain entry's cost code and cost type (#1501), when the form has
        // the boxes; with none, an edit keeps the entry's (nothing is sent)
        if (!splits && form.cost_code_id) {
            Object.assign(data, BankingPage._costsFrom(form.cost_code_id, form.cost_type || null, form.dataset, data.job_id != null));
        }
        return data;
    },

    async saveEntry(e, accountId) {
        e.preventDefault();
        const form = e.target;
        // a split line's amount finer than a cent, at its box (#1442): the
        // lines are sent to the cent; either sign is taken (Taken out sets
        // the side)
        if (BankingPage._splitsOpen() && AmountProblem.rows(form, form.querySelectorAll('#entry-split-rows .split-amt'), { negative: true })) return;
        let data;
        try { data = BankingPage._entryData(form, accountId); } catch (err) { toast(err.message, 'error'); return; }
        const entryId = form.dataset.entryId ? parseInt(form.dataset.entryId, 10) : null;
        if (!(await TxnWarn.ok(form, { editing: !!entryId }))) return;
        // a split asks about its lines, as a bill does: a class on every line
        // is as good as one on the entry
        if (!(await ClassWarn.ok(form, BankingPage._splitsOpen() ? BankingPage._splitClassLines : null))) return;
        if (entryId) { await BankingPage._putEntry(entryId, data, accountId); return; }
        try {
            const posted = await CheckNumberWarn.send(
                q => API.post('/banking/transactions', { ...data, pending_attachments: PendingFiles.ids() }, q ? { query: q } : undefined),
                form.check_number || null);
            if (!posted) return;
            PendingFiles.saved();
            BankingPage._lastDate[accountId] = data.date;
            const outside = BankingPage._outsideFilter(data.date);
            toastPosted(outside ? `Entry posted. ${outside}` : 'Entry posted');
            BankingPage.payeeTyped(data.payee, parseFloat(data.amount) > 0, 'qe-payee');
            await BankingPage._showSaved(accountId, posted.id, outside);
        } catch (err) { AmountProblem.show(form, err, { amount: ['Amount must'] }); toast(err.message, 'error'); }
    },

    // The edit's save (#388). A change of category on an entry a completed
    // reconciliation holds comes back 409 ("This entry was reconciled on the
    // Sep 30, 2026 statement. Changing its category moves its amount
    // between accounts in a period already reconciled."): the sentence is
    // shown in the form with "Change it anyway", which saves what the form
    // holds then, with confirm_reconciled.
    async _putEntry(entryId, data, accountId) {
        try {
            const form = document.querySelector('#modal-body form');
            const saved = await CheckNumberWarn.send(
                q => API.put(`/banking/entries/${entryId}`, data, q ? { query: q } : undefined),
                (form && form.check_number) || null);
            if (!saved) return;
            const outside = BankingPage._outsideFilter(data.date);
            const said = [saved.note, outside].filter(Boolean).join(' ');
            toastPosted(said ? `Entry saved. ${said}` : 'Entry saved');
            await BankingPage._showSaved(accountId, entryId, outside);
        } catch (err) {
            if (err.status === 409 && err.detail && err.detail.code === 'reconciled' && !data.confirm_reconciled) {
                BankingPage._askReconciled(entryId, accountId, err.detail.message);
                return;
            }
            AmountProblem.show(form, err, { amount: ['Amount must'] });
            toast(err.message, 'error');
        }
    },

    _askReconciled(entryId, accountId, message) {
        const form = document.querySelector('#modal-body form');
        if (!form) { toast(message, 'error'); return; }
        BankingPage._pendingEdit = { entryId, accountId };
        let box = document.getElementById('entry-reconciled-warning');
        if (!box) {
            box = document.createElement('div');
            box.id = 'entry-reconciled-warning';
            box.setAttribute('role', 'alert');
            box.className = 'form-group full-width';
            box.style.cssText = 'display:block; padding:8px 10px; border:1px solid var(--warning, #b7791f); border-radius:4px; font-size:12px;';
            const actions = form.querySelector('.form-actions');
            if (actions) actions.before(box); else form.appendChild(box);
        }
        box.innerHTML = `<p style="margin:0 0 8px;">${escapeHtml(message)}</p>
            <button type="button" class="btn btn-sm btn-primary" onclick="BankingPage.saveEntryAnyway()">Change it anyway</button>
            <button type="button" class="btn btn-sm btn-secondary" onclick="BankingPage.keepEntry()">Keep it as it is</button>`;
        const first = box.querySelector('button');
        if (first) first.focus();
    },

    // "Change it anyway": the form as it is now, not as it was at the first
    // Save — a change made after the warning is saved too (#388 review)
    async saveEntryAnyway() {
        const pending = BankingPage._pendingEdit;
        const form = document.querySelector('#modal-body form');
        if (!pending || !form) return;
        let data;
        try { data = BankingPage._entryData(form, pending.accountId); } catch (err) { toast(err.message, 'error'); return; }
        BankingPage._pendingEdit = null;
        await BankingPage._putEntry(pending.entryId, { ...data, confirm_reconciled: true }, pending.accountId);
    },

    // "Keep it as it is": the warning goes and the focus goes back to the
    // form, on the category the warning was about (not lost to the page)
    keepEntry() {
        BankingPage._pendingEdit = null;
        const box = document.getElementById('entry-reconciled-warning');
        if (box) box.remove();
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        const target = BankingPage._splitsOpen()
            ? form.querySelector('#entry-split-rows .split-cat')
            : form.category_account_id;
        // a picker with type-ahead is answered in its box, not the select
        const el = target && target._cbx ? target._cbx.box : target;
        (el || form.querySelector('button[type="submit"]')).focus();
    },

    // ------------------------------------------------------------------
    // A payee or a category typed that is not on the list is added from
    // the row or the form (#386, from a bookkeeper's notes): the payee as
    // a customer or a vendor, offered once per name and session; the
    // category as a new account under a chosen parent, made from the Add
    // button beside the picker (never from arrowing the select, #386 review).
    // ------------------------------------------------------------------
    CATEGORY_TYPES: ['expense', 'income', 'cogs', 'asset', 'liability', 'equity'],
    _accounts: null,      // the chart as last drawn: the parents offered, the picker's new option
    _vendorNames: null,   // lower-cased; null until the register has loaded them
    _vendorsByName: null, // lower-cased name -> {id, name}, for the payee box (#590)
    _customerNames: null, // lower-cased; null until the register has loaded them
    _payeesAsked: new Set(),

    // The vendor list as loaded: the names the payee box suggests and the
    // ids a picked or exactly typed name links the entry to (#590).
    _setVendors(vendors) {
        BankingPage._vendorsByName = vendors
            ? new Map(vendors.map(v => [v.name.trim().toLowerCase(), { id: v.id, name: v.name }])) : null;
        BankingPage._vendorNames = vendors ? new Set(BankingPage._vendorsByName.keys()) : null;
    },

    // The payee box's suggestions: a native datalist of the vendors, so a
    // pick fills the box with the vendor's name exactly. The names in it
    // are the ones the entry links to when it posts.
    _vendorDatalist(id) {
        const opts = [...(BankingPage._vendorsByName || new Map()).values()]
            .map(v => `<option value="${escapeHtml(v.name)}"></option>`).join('');
        return `<datalist id="${id}">${opts}</datalist>`;
    },

    // The vendor an entry is paid to: the one whose name is the payee, as
    // typed or picked (capitals and edge spaces aside); else, on an edit,
    // the entry's own while its payee text is untouched; else none (null),
    // and the payee stays text (#590).
    _payeeVendorId(payee, keep = null) {
        const name = (payee || '').trim();
        const hit = BankingPage._vendorsByName && BankingPage._vendorsByName.get(name.toLowerCase());
        if (hit) return hit.id;
        return keep && name === keep.payee ? keep.vendorId : null;
    },

    // Which side the money is on for the quick-entry row and the + Entry
    // form: true = money in (a deposit), false = money out, null = not
    // known yet (no amount typed), so the offer waits until the entry posts.
    _rowMoneyIn() {
        const v = (id) => parseFloat((document.getElementById(id) || {}).value || '0') || 0;
        const out = v('qe-out'), inn = v('qe-in');
        if (inn > 0 && !(out > 0)) return true;
        if (out > 0 && !(inn > 0)) return false;
        return null;
    },
    _formMoneyIn() {
        const amt = document.querySelector('#modal-body [name="amount"]');
        const n = amt ? parseFloat(amt.value) : NaN;
        return Number.isNaN(n) || n === 0 ? null : n > 0;
    },

    // The payee as typed, on blur and again when the entry posts: not a
    // vendor's or a customer's name and not asked before, a toast offers to
    // add it — a customer for money in, a vendor for money out, the
    // categorized import's rule. Until the amount tells the side (moneyIn
    // null), the offer waits for the post, which knows it. The entry goes
    // on with the text either way; Not now, or no answer, is not asked
    // again this session. The toast moves focus to itself and gives it back
    // to the row, so the keyboard can answer (returnFocusId).
    payeeTyped(payee, moneyIn, returnFocusId) {
        const name = (payee || '').trim();
        if (!name || (!BankingPage._vendorNames && !BankingPage._customerNames)) return;
        const key = name.toLowerCase();
        const onList = (BankingPage._vendorNames && BankingPage._vendorNames.has(key))
            || (BankingPage._customerNames && BankingPage._customerNames.has(key));
        if (onList || BankingPage._payeesAsked.has(key)) return;
        if (moneyIn === null || moneyIn === undefined) return; // the post will ask once the side is known
        BankingPage._payeesAsked.add(key);
        const noun = moneyIn ? T('customer') : 'vendor';
        // TEST SEAM: window.__payeeToastMs is read only so browser tests
        // (test_browser_register_quick_add.py) can shorten the 15 s toast;
        // nothing in the app sets it.
        const ms = (typeof window !== 'undefined' && window.__payeeToastMs) || 15000;
        toastAction(
            `Add "${name}" as a ${noun}?`, 'Add',
            () => BankingPage.addParty(name, moneyIn), ms, 'Not now',
            { focusOnShow: true, returnFocus: () => document.getElementById(returnFocusId) },
        );
    },

    // Money in makes the payee a customer, money out a vendor — the same
    // name the entry posted with, so the register resolves to it (there is
    // no counterparty foreign key on a register entry; the link is by name,
    // as the categorized import's is).
    async addParty(name, moneyIn) {
        const path = moneyIn ? '/customers' : '/vendors';
        const list = moneyIn ? T('Customers') : 'Vendors';
        const noun = moneyIn ? T('customer') : 'vendor';
        const names = moneyIn ? BankingPage._customerNames : BankingPage._vendorNames;
        try {
            const made = await API.post(path, { name });
            if (names) names.add(name.toLowerCase());
            if (!moneyIn && made && made.id && BankingPage._vendorsByName) {
                BankingPage._vendorsByName.set(name.trim().toLowerCase(), { id: made.id, name });
            }
            toast(`${name} added to ${list}`);
        } catch (err) {
            // a near match (409): the entry keeps its text; no second party
            const dupes = err.status === 409 && err.detail && err.detail.duplicates;
            toast(dupes ? `Not added: ${dupes.map(d => d.name).join(', ')} is already a ${noun}` : err.message, 'error');
        }
    },

    // The category's new account is the shared quick add (account_quick_add.js,
    // #485): any of the six types, never the register's own account as a
    // parent; the new account goes into both category pickers and the split
    // lines' list, and the cursor moves on to the amount in the row or the
    // memo in the form.
    _registerAccountAdd() {
        AccountQuickAdd.register('register', {
            types: BankingPage.CATEGORY_TYPES,
            chart: () => (BankingPage._accounts = BankingPage._accounts || []),
            excludeId: (accountId) => accountId,
            host: (select) => (select.id === 'qe-category' ? document.getElementById('qe-category-host') : null),
            added: (made, select) => {
                // into the chart the paths are read from, so an account
                // added under this one is named by its path too
                const all = (BankingPage._chartAll = BankingPage._chartAll || []);
                if (!all.some(a => a.id === made.id)) all.push(made);
                const name = BankingPage._categoryNames([made])[0].name;
                const opt = `<option value="${made.id}">${accountLabel(made, name)}</option>`;
                if (select && select.id === 'qe-category') select.title = accountWords(made, name);
                for (const id of ['qe-category', 'entry-category']) {
                    const s = document.getElementById(id);
                    if (s && !s.querySelector(`option[value="${made.id}"]`)) s.insertAdjacentHTML('beforeend', opt);
                }
                if (BankingPage._splitCats) BankingPage._splitCats += opt;
            },
            next: (select) => (select.id === 'qe-category'
                ? document.getElementById('qe-out')
                : document.querySelector('#modal-body input[name="description"]')),
        });
        // A review line's category (#492): the new account is picked on that
        // line and saved there as a pick is (its change event), and every
        // other line can choose it. The keyboard goes back to the picker.
        AccountQuickAdd.register('review', {
            types: BankingPage.CATEGORY_TYPES,
            compact: true,
            change: true,
            chart: () => (BankingPage._reviewAccounts = BankingPage._reviewAccounts || []),
            excludeId: (accountId) => accountId,
            added: () => BankingPage._fillReviewCats(),
        });
    },

    async showTransferForm(fromId = null) {
        const accounts = await API.get('/accounts?bank=1&active_only=true');
        // the class both lines carry (#676), as on + Entry
        const classGroup = await classFormGroupHtml();
        const opt = (a, sel) => `<option value="${a.id}" ${sel ? 'selected' : ''}>${accountLabel(a)} (${BankingPage._kindLabel(a.bank_kind).toLowerCase()})</option>`;
        const fromOpts = accounts.map(a => opt(a, a.id === fromId)).join('');
        const firstCard = accounts.find(a => a.bank_kind === 'credit_card' && a.id !== fromId);
        const toOpts = accounts.map(a => opt(a, firstCard ? a.id === firstCard.id : a.id !== fromId)).join('');
        openModal('New Transfer', `
            <form onsubmit="BankingPage.saveTransfer(event)" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Date *</label><input name="date" type="date" required value="${todayISO()}"></div>
                    <div class="form-group"><label>Amount *</label><input name="amount" class="money" type="number" step="any" required></div>
                    <div class="form-group"><label>From *</label><select name="from_account_id" required>${fromOpts}</select></div>
                    <div class="form-group"><label>To * ${hint('Move money between bank and card accounts. Paying a card is a transfer from the bank to the card.', 'To')}</label><select name="to_account_id" required>${toOpts}</select></div>
                    <div class="form-group"><label>Reference</label><input name="reference"></div>
                    <div class="form-group"><label>Memo</label><input name="memo"></div>
                    ${classGroup}
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Transfer</button>
                </div>
            </form>`);
    },

    // Edit from a report line (#689): the Transfer form filled in; Save
    // voids the transfer and posts the new one in its place.
    async replaceTransfer(id) {
        const t = (await API.get('/transfers')).find(x => x.id === Number(id));
        if (!t) { toast('Transfer not found', 'error'); return; }
        if (t.status === 'void') { toast('This transfer is void; there is nothing to change.', 'error'); return; }
        await BankingPage.showTransferForm(t.from_account_id);
        const form = document.querySelector('#modal-body form');
        if (!form) return;
        Replace.set(form, 'date', t.date);
        Replace.set(form, 'amount', Number(t.amount).toFixed(2));
        Replace.set(form, 'from_account_id', t.from_account_id);
        Replace.set(form, 'to_account_id', t.to_account_id);
        Replace.set(form, 'reference', t.reference || '');
        Replace.set(form, 'memo', t.memo || '');
        Replace.set(form, 'class_id', t.class_id || '');
        Replace.mark(form, 'transfer', id);
    },

    async saveTransfer(e) {
        e.preventDefault();
        const form = e.target;
        if (!(await TxnWarn.ok(form))) return;
        if (!(await ClassWarn.ok(form))) return;
        try {
            const t = await API.post('/transfers' + (typeof Replace === 'undefined' ? '' : Replace.suffix(form)), {
                date: form.date.value,
                from_account_id: parseInt(form.from_account_id.value, 10),
                to_account_id: parseInt(form.to_account_id.value, 10),
                amount: form.amount.value,
                memo: form.memo.value || null,
                reference: form.reference.value || null,
                class_id: classIdFromForm(form),
            });
            const here = BankingPage._onRegister(t.from_account_id);
            const outside = here ? BankingPage._outsideFilter(form.date.value) : '';
            if ((typeof Replace !== 'undefined' && Replace.replacing(form))) toastPosted(`Transfer voided and replaced by transfer #${t.id}${outside ? `. ${outside}` : ''}`);
            else toastPosted(outside ? `Transfer posted. ${outside}` : 'Transfer posted');
            if (here) { await BankingPage._showSaved(t.from_account_id, t.id, outside); return; }
            closeModal();
            BankingPage.go(`#/banking/${t.from_account_id}`);
        } catch (err) { AmountProblem.show(form, err, { amount: ['Transfer amount'] }); toast(err.message, 'error'); }
    },

    async showTransfers() {
        const rows = await API.get('/transfers');
        const body = rows.length ? `<div class="table-container"><table>
            <thead><tr><th scope="col">Date</th><th scope="col">From</th><th scope="col">To</th><th scope="col" class="amount">Amount</th><th scope="col">Memo</th>${rows.some(t => t.class_name) ? ClassPick.head() : ''}<th scope="col" class="actions">Actions</th></tr></thead>
            <tbody>${rows.map(t => `<tr style="${t.status === 'void' ? 'color:var(--gray-400); text-decoration:line-through;' : ''}">
                <td>${formatDate(t.date)}</td><td>${escapeHtml(t.from_account_name)}</td><td>${escapeHtml(t.to_account_name)}</td>
                <td class="amount">${formatCurrency(t.amount)}</td><td>${escapeHtml(t.memo || '')}</td>${rows.some(x => x.class_name) ? ClassPick.text(t.class_name) : ''}
                <td class="actions"><span class="actions-set">${rowAction('Void', `BankingPage.voidTransfer(${t.id})`, { attrs: 'data-destructive', off: t.status === 'void' ? 'This transfer is already void' : '' })}</span></td>
            </tr>`).join('')}</tbody></table></div>` : '<p>No transfers yet.</p>';
        openModal('Transfer History', body);
    },

    async voidTransfer(id) {
        if (!(await askConfirm('Void this transfer?', { danger: true }))) return;
        try {
            await API.post(`/transfers/${id}/void`);
            toast('Transfer voided');
            closeModal();
            BankingPage.go('#/banking');
        } catch (err) { toast(err.message, 'error'); }
    },

    // ------------------------------------------------------------------
    // Reconciliation — over the ledger's lines
    // ------------------------------------------------------------------
    async startReconcile(accountId) {
        // A statement on or before the last reconciled one is refused by
        // the server; the form says where the last one ended and won't
        // offer an earlier date.
        const ctx = BankingPage._ctx || {};
        const last = ctx.accountId === accountId ? ctx.lastReconciled : null;
        let minDate = '';
        if (last) {
            const d = new Date(last + 'T00:00:00');
            d.setDate(d.getDate() + 1);
            minDate = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
        }
        const defaultDate = minDate && todayISO() < minDate ? minDate : todayISO();
        openModal('Begin Reconciliation', `
            <form onsubmit="BankingPage.createReconciliation(event, ${accountId})" data-amount-form>
                ${last ? `<p style="margin-bottom:12px; font-size:11px; color:var(--gray-500);">This account is reconciled through ${formatDate(last)}; the statement date comes after that.</p>` : ''}
                <div class="form-grid">
                    <div class="form-group"><label>Statement Date *</label>
                        <input name="statement_date" type="date" required value="${defaultDate}" ${minDate ? `min="${minDate}"` : ''}></div>
                    <div class="form-group"><label>Statement Ending Balance * ${hint('Enter the ending date and balance from your statement. For a card, the balance is the amount owed.', 'Statement Ending Balance')}</label>
                        <input name="statement_balance" class="money" type="number" step="any" required></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Begin Reconciliation</button>
                </div>
            </form>`);
    },

    async createReconciliation(e, accountId) {
        e.preventDefault();
        const form = e.target;
        const typedDate = form.statement_date.value;
        const typedBalance = form.statement_balance.value;
        try {
            const recon = await API.post('/banking/reconciliations', {
                account_id: accountId,
                statement_date: typedDate,
                statement_balance: typedBalance,
            });
            closeModal();
            BankingPage.showReconcileView(recon.id);
        } catch (err) {
            const existing = err && err.detail && err.detail.existing_id;
            if (!existing) { AmountProblem.show(form, err); toast(err.message, 'error'); return; }
            closeModal();
            // One session per account (409). Rather than drop the date and
            // balance just typed and reopen the old figures (#497), offer to
            // move the open session onto them (PUT, #389/#400).
            try {
                const open = await API.get(`/banking/reconciliations/${existing}/transactions`);
                const ctx = BankingPage._ctx || {};
                const acct = ctx.accountId === accountId && ctx.accountName ? ctx.accountName : 'this account';
                const msg = `A reconciliation of ${acct} through ${formatDate(open.statement_date)} is already open `
                    + `with an ending balance of ${formatCurrency(open.statement_balance)}.\n\n`
                    + `Use the date and balance you just typed (${formatCurrency(Number(typedBalance))} through ${formatDate(typedDate)})? `
                    + `Cancel keeps the open one as it is.`;
                if (await askConfirm(msg)) {
                    await API.put(`/banking/reconciliations/${existing}`, {
                        statement_date: typedDate,
                        statement_balance: typedBalance,
                    });
                }
            } catch (putErr) {
                toast(putErr.message, 'error');
            }
            BankingPage.showReconcileView(existing);
        }
    },

    // The view can show only the lines dated through a day of the session
    // (#331): several statements reconciled back to back are started with
    // the last statement's date, and each month is worked with the later
    // lines hidden. The session's figures are the session's; the hidden
    // lines are counted under the table and Mark through takes the same day.
    _reconThrough: {},
    _reconDay: {},
    reconShowThrough(reconId, value) {
        BankingPage._reconThrough[reconId] = value || '';
        BankingPage.showReconcileView(reconId);
    },
    // The day box: a new day re-filters the list while the box is ticked,
    // and is kept either way, so Mark through that date and the list agree
    // (2.23.5 round 2, W-15 / NEW-143: the list stayed on the old day and
    // Mark through marked the hidden lines).
    reconDayChanged(reconId, value) {
        BankingPage._reconDay[reconId] = value || '';
        const only = document.getElementById('recon-only-through');
        if (only && only.checked) BankingPage.reconShowThrough(reconId, value);
    },
    // The order of the reconcile list (#716): any of its four columns,
    // ascending or descending, as QuickBooks Desktop's reconcile window
    // sorts; date order (the server's) until a heading is pressed. Kept per
    // account in this browser, scoped as the register's From is, so a
    // statement worked by check number opens that way next month too.
    _RECON_SORTS: ['date', 'payee', 'ref', 'amount'],
    _reconSortKey(accountId) {
        const key = BankingPage._fromKey(accountId);
        return key ? key.replace('slowbooks-register-from:', 'slowbooks-reconcile-sort:') : null;
    },
    _reconSortNow: {},  // this page load's choice, where none can be kept
    _reconSortFor(accountId) {
        const key = BankingPage._reconSortKey(accountId);
        const now = BankingPage._reconSortNow[key || `:${accountId}`];
        if (now) return now;
        try {
            const kept = key && typeof Store !== 'undefined' ? JSON.parse(Store.get(key) || 'null') : null;
            if (kept && BankingPage._RECON_SORTS.includes(kept.column) && ['asc', 'desc'].includes(kept.direction)) return kept;
        } catch (e) { /* not kept: date order */ }
        return { column: 'date', direction: 'asc' };
    },
    // Ref # is a check number: numbers compare as numbers (998 before
    // 1002), a number before a reference that is not one, text as text, and
    // a line with none last whichever way the column is sorted. A tie keeps
    // the server's order (date, then entry).
    _reconSorted(rows, sort) {
        const text = (t) => {
            if (sort.column === 'payee') return String(t.payee || t.description || '').trim();
            if (sort.column === 'ref') return String(t.check_number || '').trim();
            return '';
        };
        const sign = sort.direction === 'desc' ? -1 : 1;
        const cmp = (a, b) => {
            if (sort.column === 'date') return a.date < b.date ? -1 : a.date > b.date ? 1 : 0;
            if (sort.column === 'amount') return Number(a.amount) - Number(b.amount);
            const x = text(a), y = text(b);
            if (sort.column === 'ref') {
                const nx = /^\d+$/.test(x), ny = /^\d+$/.test(y);
                if (nx && ny) return Number(x) - Number(y);
                if (nx !== ny) return nx ? -1 : 1;
            }
            return x.toLowerCase().localeCompare(y.toLowerCase());
        };
        return rows.map((t, i) => [t, i]).sort(([a, i], [b, j]) => {
            if (sort.column === 'payee' || sort.column === 'ref') {
                const ea = !text(a), eb = !text(b);
                if (ea !== eb) return ea ? 1 : -1;
            }
            return sign * cmp(a, b) || i - j;
        }).map(([t]) => t);
    },
    _reconHead(reconId, accountId, sort, column, label, cls = '') {
        const on = sort.column === column;
        const ariaSort = on ? (sort.direction === 'asc' ? 'ascending' : 'descending') : 'none';
        const arrow = on ? ` <span class="sort-arrow" aria-hidden="true">${sort.direction === 'asc' ? '▲' : '▼'}</span>` : '';
        return `<th scope="col" class="${['sortable', on ? 'sort-active' : '', cls].filter(Boolean).join(' ')}" aria-sort="${ariaSort}">`
            + `<button type="button" class="th-sort" id="recon-sort-${column}" onclick="BankingPage.reconSortBy(${reconId}, ${Number(accountId)}, '${column}')">${label}${arrow}</button></th>`;
    },
    // A heading pressed: that column ascending, or the other way if it is
    // the column already sorted on.
    reconSortBy(reconId, accountId, column) {
        if (!BankingPage._RECON_SORTS.includes(column)) return;
        const now = BankingPage._reconSortFor(accountId);
        const next = { column, direction: now.column === column && now.direction === 'asc' ? 'desc' : 'asc' };
        const key = BankingPage._reconSortKey(accountId);
        BankingPage._reconSortNow[key || `:${accountId}`] = next;
        if (key && typeof Store !== 'undefined') Store.set(key, JSON.stringify(next));
        return BankingPage.showReconcileView(reconId);
    },
    async showReconcileView(reconId) {
        const [data] = await Promise.all([
            API.get(`/banking/reconciliations/${reconId}/transactions`),
            BankingPage._openCompany(),  // whose order is kept
        ]);
        // Drawn again (a tick, Mark all, the Through filter, Change…, a
        // heading): the list keeps its order, the page its scroll, and the
        // keyboard its place (#716).
        const again = !!document.querySelector(`#recon-view[data-recon="${Number(reconId)}"]`);
        const box = document.getElementById('content');
        const top = box ? box.scrollTop : 0;
        const focusedId = again && document.activeElement ? document.activeElement.id : '';
        const keyboard = typeof App !== 'undefined' && typeof App.keyboardFocus === 'function' && App.keyboardFocus();
        const sort = BankingPage._reconSortFor(data.account_id);
        // the bank's own statement for this period, when a feed has kept it
        const statement = await BankingPage._reconStatementFor(data.account_id, data.statement_date);
        const through = BankingPage._reconThrough[reconId] || '';
        const day = through || BankingPage._reconDay[reconId] || data.statement_date;
        const inReach = through ? data.transactions.filter(t => t.date <= through) : data.transactions;
        const shown = BankingPage._reconSorted(inReach, sort);
        const hidden = data.transactions.length - shown.length;
        const rows = shown.map(t => {
            const cls = t.reconciled ? 'style="background:var(--primary-light);"' : '';
            const amtCls = t.amount >= 0 ? 'color:var(--text-success)' : 'color:var(--text-danger)';
            const said = ['Cleared', formatDate(t.date), t.payee || t.description, formatCurrency(t.amount)].filter(Boolean).join(', ');
            return `<tr ${cls} data-line="${t.id}">
                <td><input type="checkbox" data-write id="recon-line-${t.id}" ${t.reconciled ? 'checked' : ''} aria-label="${escapeHtml(said)}"
                    onchange="BankingPage.toggleCleared(${reconId}, ${t.id}, this)"></td>
                <td>${formatDate(t.date)}</td>
                <td>${escapeHtml(t.payee || t.description || '')}${t.matched ? ' <span title="matched to a statement line" style="color:var(--text-success);">●</span>' : ''}</td>
                <td>${escapeHtml(t.check_number || '')}</td>
                <td class="amount" style="${amtCls}">${formatCurrency(t.amount)}</td>
            </tr>`;
        }).join('');
        const balanced = Math.abs(data.difference) < 0.01;
        const diffColor = balanced ? 'var(--success)' : 'var(--danger)';
        $('#page-content').innerHTML = `
            <div id="recon-view" data-recon="${Number(reconId)}">
            <div class="page-header">
                <h2>Reconcile — statement of ${formatDate(data.statement_date)}</h2>
                <div class="btn-group">
                    ${statement ? BankingPage._statementLink(statement, 'View statement', 'btn btn-secondary') : ''}
                    <button class="btn btn-secondary" onclick="BankingPage.go(BankingPage._regUrl(${data.account_id}))">Later</button>
                    <button class="btn btn-secondary" onclick="BankingPage.abandonReconcile(${reconId}, ${data.account_id})">Abandon</button>
                    <button class="btn btn-primary" id="recon-finish-btn" onclick="BankingPage.finishReconcile(${reconId}, ${data.account_id})">Finish Reconciliation</button>
                </div>
            </div>
            <div id="recon-finish-msg" role="alert" style="font-size:12px; color:var(--danger); margin-bottom:8px;"></div>
            ${data.ticked_after_date > 0 ? `<div role="status" style="font-size:12px; color:var(--gray-600); margin-bottom:8px;">${data.ticked_after_date} ticked line${data.ticked_after_date === 1 ? '' : 's'} ${data.ticked_after_date === 1 ? 'falls' : 'fall'} after the statement date and won't be stamped when you finish; ${data.ticked_after_date === 1 ? 'it carries' : 'they carry'} to the next reconciliation, still ticked.</div>` : ''}
            <div class="card-grid" style="margin-bottom:16px;">
                <div class="card"><div class="card-header">Beginning Balance</div>
                    <div class="card-value">${formatCurrency(data.beginning_balance)}</div></div>
                <div class="card"><div class="card-header">Cleared</div>
                    <div class="card-value" id="recon-cleared">${formatCurrency(data.cleared_total)}</div></div>
                <div class="card"><div class="card-header">Statement Balance</div>
                    <div class="card-value">${formatCurrency(data.statement_balance)}</div>
                    <button type="button" class="btn btn-sm btn-secondary" style="margin-top:4px;" data-write
                        aria-label="Change the statement date or ending balance"
                        onclick="BankingPage.changeStatement(${reconId}, '${data.statement_date}', ${data.statement_balance})">Change…</button></div>
                <div class="card"><div class="card-header">Difference</div>
                    <div class="card-value" id="recon-diff" style="color:${diffColor}">${formatCurrency(data.difference)}</div>
                    <div style="font-size:11px; font-weight:600;" role="status">${balanced ? '✓ Balanced — ready to finish' : '⚠ Out of balance — finish when this is $0.00'}</div></div>
            </div>
            <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:8px;" data-write>
                <button class="btn btn-sm btn-secondary" onclick="BankingPage.markAll(${reconId}, true)">Mark all</button>
                <label for="recon-through" style="font-size:11px;">Through</label>
                <input type="date" id="recon-through" value="${escapeHtml(day)}" max="${data.statement_date}" style="font-size:11px; padding:2px 6px;"
                    aria-describedby="recon-through-note" onchange="BankingPage.reconDayChanged(${reconId}, this.value)">
                <label style="font-size:11px; font-weight:normal;"><input type="checkbox" id="recon-only-through" ${through ? 'checked' : ''} style="width:auto; vertical-align:middle;"
                    onchange="BankingPage.reconShowThrough(${reconId}, this.checked ? document.getElementById('recon-through').value : '')"> Show only lines through that date</label>
                <button class="btn btn-sm btn-secondary" onclick="BankingPage.markAll(${reconId}, true, document.getElementById('recon-through').value)">Mark through that date</button>
                <button class="btn btn-sm btn-secondary" onclick="BankingPage.markAll(${reconId}, false)">Clear all</button>
            </div>
            <div class="table-container"><table>
                <thead><tr><th scope="col" style="width:30px;"></th>${BankingPage._reconHead(reconId, data.account_id, sort, 'date', 'Date')}${BankingPage._reconHead(reconId, data.account_id, sort, 'payee', 'Payee / Description')}${BankingPage._reconHead(reconId, data.account_id, sort, 'ref', 'Ref #')}${BankingPage._reconHead(reconId, data.account_id, sort, 'amount', 'Amount', 'amount')}</tr></thead>
                <tbody>${rows || '<tr><td colspan="5" style="text-align:center;">No ledger lines up to this date</td></tr>'}</tbody>
            </table></div>
            <div id="recon-through-note" role="status" style="font-size:11px; color:var(--gray-500); margin-top:6px;">${hidden ? `${hidden} later line${hidden === 1 ? '' : 's'} hidden (dated after ${formatDate(through)}); the figures above count the whole session` : ''}</div>
            </div>`;
        if (again && box) box.scrollTop = top;
        const back = focusedId ? document.getElementById(focusedId) : null;
        if (back) {
            try { back.focus({ preventScroll: true, ...(keyboard ? { focusVisible: true } : {}) }); } catch (e) { /* stays where it is */ }
        }
    },

    // The statement's ending balance and date can be corrected while the
    // reconciliation is in progress (#389): a transposed digit was a fresh
    // start. The ticks stay; the view re-renders with the new difference.
    changeStatement(reconId, statementDate, statementBalance) {
        openModal('Change Statement', `
            <form onsubmit="BankingPage.saveStatement(event, ${reconId})" data-amount-form>
                <div class="form-grid">
                    <div class="form-group"><label>Statement Date *</label>
                        <input name="statement_date" type="date" required value="${escapeHtml(statementDate)}"></div>
                    <div class="form-group"><label>Statement Ending Balance * ${hint('Correct the ending date or balance from your statement. The lines you have ticked stay ticked; the difference is refigured.', 'Statement Ending Balance')}</label>
                        <input name="statement_balance" class="money" type="number" step="any" required value="${Number(statementBalance).toFixed(2)}"></div>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Save Statement</button>
                </div>
            </form>`);
    },

    async saveStatement(e, reconId) {
        e.preventDefault();
        const form = e.target;
        try {
            const res = await API.put(`/banking/reconciliations/${reconId}`, {
                statement_date: form.statement_date.value,
                statement_balance: form.statement_balance.value,
            });
            closeModal();
            // The Through day and filter are bounded by the statement date;
            // start them over so they cannot sit past a date moved earlier.
            BankingPage._reconThrough[reconId] = '';
            BankingPage._reconDay[reconId] = '';
            // A date moved earlier can leave lines ticked past it; they are
            // not on this session and carry to the next one (#400 review).
            const n = res.ticked_after_date;
            toast(n > 0
                ? `Statement changed. ${n} ticked line${n === 1 ? '' : 's'} ${n === 1 ? 'falls' : 'fall'} after the new date; ${n === 1 ? 'it carries' : 'they carry'} to the next reconciliation, still ticked.`
                : 'Statement changed');
            BankingPage.showReconcileView(reconId);
        } catch (err) { AmountProblem.show(form, err); toast(err.message, 'error'); }
    },

    // Every line at once (#258): ticked, ticked through a date, or all
    // unticked; the view re-renders with the new difference, as one tick
    // does. Lines after the statement date are never on the session.
    async markAll(reconId, cleared, through = null) {
        try {
            const res = await API.post(`/banking/reconciliations/${reconId}/mark-all`, { cleared, ...(through ? { through } : {}) });
            toast(`${res.changed} line${res.changed === 1 ? '' : 's'} ${cleared ? 'marked' : 'cleared'}; difference ${formatCurrency(res.difference)}`);
            BankingPage.showReconcileView(reconId);
        } catch (err) { toast(err.message, 'error'); }
    },

    async toggleCleared(reconId, lineId, checkbox) {
        try {
            await API.post(`/banking/reconciliations/${reconId}/toggle/${lineId}`);
            BankingPage.showReconcileView(reconId);
        } catch (err) {
            checkbox.checked = !checkbox.checked;
            toast(err.message, 'error');
        }
    },

    // An out-of-balance Finish was a disabled button: it did nothing and
    // said nothing (exploratory 2.17.3, W-M20). It says why now — the
    // difference, and what to do about it — and a finished reconciliation
    // opens its report.
    async finishReconcile(reconId, accountId) {
        const msg = $('#recon-finish-msg');
        try {
            const data = await API.get(`/banking/reconciliations/${reconId}/transactions`);
            if (Math.abs(data.difference) >= 0.005) {
                const why = `Not finished: the difference is ${formatCurrency(data.difference)}, and it must be $0.00. Tick the lines that are on your statement, or check the statement's ending balance.`;
                if (msg) msg.textContent = why;
                toast(why, 'error');
                return;
            }
            if (!(await askConfirm('Mark this reconciliation as complete? Cleared lines are locked.'))) return;
            await API.post(`/banking/reconciliations/${reconId}/complete`);
            toast('Reconciliation completed');
            BankingPage.go(BankingPage._regUrl(accountId));
            BankingPage.showReconReport(reconId);
        } catch (err) {
            if (msg) msg.textContent = err.message;
            toast(err.message, 'error');
        }
    },

    // A reconciliation's buttons (#1647): a finished one has its report, an
    // unfinished one is continued; each row has all four in their places.
    // Continue opens the reconciliation, which a read-only sign-in may look
    // at as it always could, so that sign-in sees it unavailable too.
    _reconRowActions(r) {
        const done = r.status === 'completed';
        const unfinished = done ? '' : 'This reconciliation is not finished: Continue it first';
        return [
            rowAction('Report', `BankingPage.showReconReport(${r.id})`, { attrs: done ? 'data-row-open' : '', off: unfinished, read: true }),
            rowAction('Print', `window.open('/api/banking/reconciliations/${r.id}/print', '_blank')`, { off: unfinished, read: true }),
            rowAction('Save PDF', `window.open('/api/banking/reconciliations/${r.id}/pdf', '_blank')`, { off: unfinished, read: true }),
            rowAction('Continue', `closeModal(); BankingPage.showReconcileView(${r.id})`, { cls: done ? 'btn-secondary' : 'btn-primary', off: done ? 'This reconciliation is finished' : '', read: true }),
        ].join(' ');
    },

    async showReconciliations(accountId) {
        try {
            const rows = await API.get(`/banking/reconciliations?account_id=${accountId}`);
            const body = rows.length ? `<div class="table-container"><table>
                <thead><tr><th scope="col">Statement date</th><th scope="col" class="amount">Ending balance</th><th scope="col">Status</th><th scope="col" class="actions">Actions</th></tr></thead>
                <tbody>${rows.map(r => `<tr>
                    <td>${formatDate(r.statement_date)}</td>
                    <td class="amount">${formatCurrency(r.statement_balance)}</td>
                    <td>${r.status === 'completed' ? `Completed ${r.completed_at ? formatDate(r.completed_at) : ''}` : 'In progress'}</td>
                    <td class="actions">${BankingPage._reconRowActions(r)}</td>
                </tr>`).join('')}</tbody></table></div>` : '<p>No reconciliations for this account yet.</p>';
            openModal('Reconciliations', body + `<div class="form-actions"><button class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
        } catch (err) { toast(err.message, 'error'); }
    },

    // `opts.view`: opened as a report view, from the Report Center's
    // Reconciliation Reports list (#395) or by its address
    // (#/reports/reconciliation-report?id=4, ReportsPage.reconciliationReport).
    // The dialog then has that address, so the toolbar's Back is live over
    // it and returns to the list, as Close does (#1790: with no address of
    // its own Back sat inert under the overlay, as it does under a form);
    // and it has Fill window, as every report has. Without it (Banking's
    // own Reconciliations list, the end of a reconciliation) it is a plain
    // dialog over the page with a plain Close.
    async showReconReport(reconId, opts) {
        const view = !!(opts && opts.view);
        try {
            const r = await API.get(`/banking/reconciliations/${reconId}/report`);
            const L = r.labels;
            const line = (label, amount, style = '') => `<tr style="${style}"><td>${escapeHtml(label)}</td><td class="amount">${formatCurrency(amount)}</td></tr>`;
            const bold = 'font-weight:700; background:var(--gray-50);';
            const summary = `<div class="table-container"><table><tbody>
                ${line('Beginning balance', r.beginning_balance)}
                ${line(`Cleared ${L.increase.toLowerCase()} (${r.cleared.increase.count})`, r.cleared.increase.total)}
                ${line(`Cleared ${L.decrease.toLowerCase()} (${r.cleared.decrease.count})`, r.cleared.decrease.total)}
                ${line('Cleared balance', r.cleared_balance, bold)}
                ${line('Statement ending balance', r.ending_balance)}
                ${line('Difference', r.difference, bold)}
                ${line(`Uncleared ${L.increase.toLowerCase()} (${r.uncleared.increase.count})`, r.uncleared.increase.total)}
                ${line(`Uncleared ${L.decrease.toLowerCase()} (${r.uncleared.decrease.count})`, r.uncleared.decrease.total)}
                ${line(`Register balance as of ${formatDate(r.statement_date)}`, r.register_balance, bold)}
            </tbody></table></div>`;
            const detail = [['cleared', 'Cleared'], ['uncleared', 'Uncleared']].map(([state, title]) =>
                ['increase', 'decrease'].filter(side => r[state][side].items.length).map(side => `
                    <h4 style="margin:12px 0 4px; font-size:12px;">${title} ${escapeHtml(L[side].toLowerCase())}</h4>
                    <div class="table-container"><table>
                        <thead><tr><th scope="col">Date</th><th scope="col">Ref #</th><th scope="col">Payee / description</th><th scope="col" class="amount">Amount</th></tr></thead>
                        <tbody>${r[state][side].items.map(i => `<tr>
                            <td>${formatDate(i.date)}</td><td>${escapeHtml(i.reference || '')}</td>
                            <td>${escapeHtml(i.payee || i.description || '')}</td><td class="amount">${formatCurrency(i.amount)}</td>
                        </tr>`).join('')}</tbody>
                    </table></div>`).join('')).join('');
            // The address goes on the bar in the task that opens the dialog
            // (after the fetch, not before it), so openModal finds the mark
            // the view's own and keeps it (App.dialogAddressed).
            const fills = view && ReportsPage._fills();
            if (view) ReportsPage.setAddress('reconciliation-report', { id: reconId });
            // Close on the view: back to the list (#395), through history
            // when the view was opened from it, so Back and Close agree
            const close = view ? "ReportsPage.backTo('reconciliation-reports', {})" : 'closeModal()';
            openModal(`Reconciliation — ${r.account_name}, statement of ${formatDate(r.statement_date)}`, `
                ${summary}${detail}
                <div class="form-actions">${view ? ReportsPage._fillButton(fills) : ''}
                    <button type="button" class="btn btn-secondary" onclick="${close}">Close</button>
                    <button type="button" class="btn btn-secondary" onclick="window.open('/api/banking/reconciliations/${reconId}/print', '_blank')">Print</button>
                    <button type="button" class="btn btn-primary" onclick="window.open('/api/banking/reconciliations/${reconId}/pdf', '_blank')">Save PDF</button>
                </div>`, view ? { fill: fills } : undefined);
        } catch (err) { toast(err.message, 'error'); }
    },

    async abandonReconcile(reconId, accountId) {
        if (!(await askConfirm('Abandon this reconciliation? Ticks are kept.'))) return;
        try {
            await API.del(`/banking/reconciliations/${reconId}`);
            BankingPage.go(BankingPage._regUrl(accountId));
        } catch (err) { toast(err.message, 'error'); }
    },

    // ------------------------------------------------------------------
    // File import (OFX/QFX/QBO; CSV: Bank of America, Chase checking/credit,
    // PayPal, or any file whose header names a date, a description and an
    // amount — and, for one that doesn't, a step that asks which column is
    // which) — needs the account's bank details; asks for them the first
    // time, in the user's words (#1708).
    // ------------------------------------------------------------------
    _csvMapping: null,   // the mapping step's answer, sent with preview and import
    _csvLayout: null,    // the columns and sample rows the step shows

    async showOFXImport(accountId) {
        const feeds = await API.get('/banking/accounts');
        const feed = feeds.find(f => f.account_id === accountId);
        if (!feed) {
            const ctx = BankingPage._ctx;
            const account = (ctx && ctx.accountId === accountId && ctx.accountName) || 'this account';
            if (await askConfirm(`Before the first file goes into ${account}, SlowBooks Pro asks for the account's bank details. `
                + 'It keeps them, so you are asked only once. Enter them now?')) BankingPage.showAccountForm(accountId, null, true);
            return;
        }
        const feedId = feed.id;
        BankingPage._csvMapping = null;
        BankingPage._csvLayout = null;
        openModal('Import Bank File', `
            <form id="ofx-form" onsubmit="BankingPage.previewOFX(event, ${feedId}, ${accountId})">
                <div class="form-group">
                    <label>Select an OFX/QFX/QBO file, or a CSV export (Bank of America, Chase checking, Chase credit, PayPal, or any file with date, description and amount columns)</label>
                    <input type="file" name="file" accept=".ofx,.qfx,.qbo,.csv" required id="ofx-file" onchange="BankingPage._csvMapping = null">
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
                    <button type="submit" class="btn btn-primary">Preview Import</button>
                </div>
            </form>
            <div id="ofx-preview" style="margin-top:12px;"></div>`);
    },

    _isCsvFile(file) {
        return /\.csv$/i.test(file.name || '');
    },

    async previewOFX(e, feedId, accountId) {
        e.preventDefault();
        const file = $('#ofx-file').files[0];
        if (!file) return;
        const isCsv = BankingPage._isCsvFile(file);
        const formData = new FormData();
        formData.append('file', file);
        if (isCsv && BankingPage._csvMapping) formData.append('mapping', JSON.stringify(BankingPage._csvMapping));
        // The pane stayed empty for the whole round trip and the button
        // stayed live, so a second click put a second parse in flight
        // (2.13.0 gate, owner + skytech). Say something first, and take
        // the button away until the answer is back.
        const submit = e.target.querySelector('button[type="submit"]');
        if (submit) submit.disabled = true;
        $('#ofx-preview').innerHTML = '<p class="form-hint">Reading the file — this can take a moment for a year of statement lines.</p>';
        try {
            const endpoint = isCsv ? '/api/bank-import/preview-csv' : '/api/bank-import/preview';
            const resp = await API.fetch(endpoint, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Parse failed'));
            const data = await resp.json();
            if (isCsv && data.error && data.header_row) {
                // A layout detection missed ("Unknown CSV format" with no
                // way forward — exploratory 2.17.3, W-L15): ask which
                // column is which, then preview again with the answer.
                $('#ofx-preview').innerHTML = BankingPage._mappingStep(data, data.has_header !== false);
                return;
            }
            if (isCsv && data.error) throw new Error(data.error);
            const layout = data.format === 'generic'
                ? (BankingPage._csvMapping ? 'the columns you chose' : 'date, description and amount columns')
                : data.format;
            const rows = data.transactions.map(t => `<tr>
                <td>${escapeHtml(t.date || '')}</td>
                <td>${escapeHtml(t.payee || '')}</td>
                <td class="amount" style="${t.amount >= 0 ? 'color:var(--text-success)' : 'color:var(--text-danger)'}">${formatCurrency(t.amount)}</td>
                <td>${escapeHtml(isCsv ? (t.description || '') : (t.fitid || ''))}</td>
            </tr>`).join('');
            $('#ofx-preview').innerHTML = `
                <div style="margin-bottom:8px; font-size:11px;">
                    <strong>${data.transactions.length}</strong> ${data.transactions.length === 1 ? 'transaction' : 'transactions'} found.
                    ${isCsv && data.format ? `Format: ${escapeHtml(layout)}.` : ''}
                    ${isCsv && data.unread ? `${data.unread} row${data.unread === 1 ? '' : 's'} could not be read and will be skipped.` : ''}
                    ${data.account_id ? `Account: ${escapeHtml(data.account_id)}` : ''}
                </div>
                <div class="table-container" style="max-height:300px; overflow-y:auto;"><table>
                    <thead><tr><th scope="col">Date</th><th scope="col">Payee</th><th scope="col" class="amount">Amount</th><th scope="col">${isCsv ? 'Description' : 'FITID'}</th></tr></thead>
                    <tbody>${rows}</tbody>
                </table></div>
                <div class="form-actions" style="margin-top:12px;">
                    <button class="btn btn-primary" onclick="BankingPage.confirmOFXImport(${feedId}, ${accountId}, this)">Import ${data.transactions.length} ${data.transactions.length === 1 ? 'Transaction' : 'Transactions'}</button>
                </div>`;
        } catch (err) {
            $('#ofx-preview').innerHTML = `<div style="color:var(--danger); font-size:11px;">${escapeHtml(err.message)}</div>`;
        } finally {
            if (submit) submit.disabled = false;
        }
    },

    _mappingStep(layout, hasHeader) {
        BankingPage._csvLayout = layout;
        const head = layout.header_row || [];
        const sample = hasHeader ? (layout.sample || []) : [head].concat(layout.sample || []).slice(0, 5);
        const names = head.map((c, i) => (hasHeader && c) ? `${i + 1}: ${c}` : `Column ${i + 1}`);
        const chosen = BankingPage._csvMapping || {};
        const guess = layout.suggested || {};
        const pick = (role, required) => {
            const current = chosen[role] !== undefined && chosen[role] !== null ? chosen[role] : guess[role];
            return `<select id="csv-map-${role}">
                <option value="">${required ? 'Choose…' : '— none —'}</option>
                ${names.map((n, i) => `<option value="${i}" ${current === i ? 'selected' : ''}>${escapeHtml(n)}</option>`).join('')}
            </select>`;
        };
        const fmt = chosen.date_format || 'auto';
        const fmtOpt = (value, text) => `<option value="${value}" ${fmt === value ? 'selected' : ''}>${text}</option>`;
        return `
            <div style="font-size:11px; margin-bottom:8px;" role="status">${escapeHtml(layout.error || '')}</div>
            <div class="form-grid">
                <div class="form-group full-width"><label><input type="checkbox" id="csv-map-header" ${hasHeader ? 'checked' : ''}
                    onchange="BankingPage._redrawMapping(this.checked)"> The first row holds column names</label></div>
                <div class="form-group"><label for="csv-map-date">Date *</label>${pick('date', true)}</div>
                <div class="form-group"><label for="csv-map-date_format">Date format</label>
                    <select id="csv-map-date_format">${fmtOpt('auto', 'Work it out')}${fmtOpt('MM/DD/YYYY', 'MM/DD/YYYY')}${fmtOpt('DD/MM/YYYY', 'DD/MM/YYYY')}${fmtOpt('YYYY-MM-DD', 'YYYY-MM-DD')}</select></div>
                <div class="form-group"><label for="csv-map-description">Description *</label>${pick('description', true)}</div>
                <div class="form-group"><label for="csv-map-payee">Payee</label>${pick('payee')}</div>
                <div class="form-group"><label for="csv-map-amount">Amount (one column; money out is negative)</label>${pick('amount')}</div>
                <div class="form-group"><label for="csv-map-check_number">Check #</label>${pick('check_number')}</div>
                <div class="form-group"><label for="csv-map-debit">…or money out (debit)</label>${pick('debit')}</div>
                <div class="form-group"><label for="csv-map-credit">…and money in (credit)</label>${pick('credit')}</div>
            </div>
            <div class="table-container" style="max-height:180px; overflow:auto;"><table>
                <thead><tr>${names.map(n => `<th scope="col">${escapeHtml(n)}</th>`).join('')}</tr></thead>
                <tbody>${sample.map(r => `<tr>${names.map((_, i) => `<td>${escapeHtml(r[i] || '')}</td>`).join('')}</tr>`).join('')}</tbody>
            </table></div>
            <div class="form-actions" style="margin-top:12px;">
                <button type="button" class="btn btn-primary" onclick="BankingPage.previewMapped()">Preview with these columns</button>
            </div>`;
    },

    _redrawMapping(hasHeader) {
        if (BankingPage._csvLayout) $('#ofx-preview').innerHTML = BankingPage._mappingStep(BankingPage._csvLayout, hasHeader);
    },

    previewMapped() {
        const col = role => {
            const el = $(`#csv-map-${role}`);
            return el && el.value !== '' ? parseInt(el.value, 10) : null;
        };
        BankingPage._csvMapping = {
            date: col('date'),
            description: col('description'),
            payee: col('payee'),
            amount: col('amount'),
            debit: col('debit'),
            credit: col('credit'),
            check_number: col('check_number'),
            date_format: $('#csv-map-date_format').value,
            has_header: $('#csv-map-header').checked,
        };
        $('#ofx-form').requestSubmit();
    },

    async confirmOFXImport(feedId, accountId, importBtn) {
        // Same guard on the import itself: one click, one import. The
        // button comes in from its own onclick (`this`) — the first cut
        // found it through document.activeElement, and WebKit does not
        // focus a button on click, so on macOS the guard never engaged
        // (@macbase1, 2.13.0 gate, with a real click in a real WKWebView).
        const label = importBtn ? importBtn.textContent : '';
        if (importBtn) { importBtn.disabled = true; importBtn.textContent = 'Importing…'; }
        try {
            const file = $('#ofx-file').files[0];
            const isCsv = BankingPage._isCsvFile(file);
            const formData = new FormData();
            formData.append('file', file);
            if (isCsv && BankingPage._csvMapping) formData.append('mapping', JSON.stringify(BankingPage._csvMapping));
            const endpoint = isCsv
                ? `/api/bank-import/import-csv/${feedId}`
                : `/api/bank-import/import/${feedId}`;
            const resp = await API.fetch(endpoint, { method: 'POST', body: formData });
            if (!resp.ok) throw new Error(await API.responseError(resp, 'Import failed'));
            const data = await resp.json();
            const inBooks = data.already_in_books ? `, ${data.already_in_books} already in the books` : '';
            toast(`Imported ${data.imported} (${data.skipped} duplicates skipped, ${data.matched || 0} matched to the books${inBooks})`);
            closeModal();
            BankingPage._backToRegister(accountId);
        } catch (err) {
            toast(err.message, 'error');
        } finally {
            // A failed import hands the button back, on every engine.
            if (importBtn) { importBtn.disabled = false; importBtn.textContent = label; }
        }
    },
};

// the register's category quick add (#386), on the shared helper (#485)
if (typeof AccountQuickAdd !== 'undefined') BankingPage._registerAccountAdd();
