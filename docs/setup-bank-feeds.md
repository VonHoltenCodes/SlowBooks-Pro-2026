# Bank Feeds (SimpleFIN) — pull transactions straight from your bank

SlowBooks can sync bank transactions automatically using
[SimpleFIN](https://www.simplefin.org/), an open protocol where **you**
hold the bank credential — not SlowBooks, and not any middleman server we
run. There is no SlowBooks cloud in the loop: your machine talks directly
to your SimpleFIN bridge over HTTPS.

## How it works

1. You sign up for a SimpleFIN bridge — the reference one is
   [bridge.simplefin.org](https://bridge.simplefin.org/) (about **$1.50/month**,
   paid by you to them; SlowBooks takes nothing). Any other service that
   issues SimpleFIN setup tokens works the same way: SlowBooks follows the
   claim URL inside the token, whatever server it names, as long as it is
   HTTPS and not a private or local address.
2. On the bridge's site, you connect your bank(s). The bridge handles the
   bank login, MFA, and aggregation.
3. The bridge gives you a one-time **setup token**. Paste it into
   **Settings → Connections → Bank Feeds → Bank Feeds (SimpleFIN) →
   Connect**. Connecting, mapping, refreshing the account list, moving a
   mapping, updating the token and disconnecting are an administrator's,
   and all of them are in that section (since 2.33.0; they were on the
   Bank Accounts page, which now has a **Bank feed setup** link that opens
   it). A bookkeeper runs the syncs, on Bank Accounts.
4. SlowBooks exchanges the token once for a permanent read-only access
   credential, stored encrypted-at-rest in your company file and never
   shown again, anywhere.
5. Map each bridge account, in the same section: the **Imports into** list
   offers every bank and credit-card account in your chart, and picking one
   makes the feed for it. A choice is saved as you make it (since 2.33.0). An account is offered once its
   detail type is Bank or Credit Card. If none is, the row says "No account
   in your chart is marked as a bank or credit-card account yet." and offers
   **+ New bank account** (the account it makes is where that feed imports)
   and **Use an account I already have…**, which lists your chart's asset
   and liability accounts: the one you pick becomes a Bank (or Credit Card)
   account with a register, and the feed imports into it. The same button
   sits under the list when your account is not in it, which is the usual
   case for a checking account added to the chart as a plain asset. A
   sign-in other than the administrator's sees where each feed imports as
   text. Each feed imports into an account of its own: two feeds into one
   account would bring its lines in twice, so the choice is refused with
   "Map each SimpleFIN account to a separate bank account" and the list
   goes back to what is saved (since 2.32.0). Tick **Reverse signs** on a
   feed whose bridge reports money out as positive.
6. Open **Bank Accounts** (in the sidebar's Banking section). The connected
   feed has a card there with its accounts, their balances and where each imports, and the
   two things done with a feed day to day: click **Sync Now** whenever you
   want fresh transactions, and **Fetch older history…** to reach further
   back. **Bank feed setup** on the card goes back to the section in
   Settings.

Synced transactions land in the same review flow as OFX/CSV imports:

- **Duplicates are skipped automatically** (dedup on the bridge's stable
  transaction id, same mechanism as OFX FITIDs) — syncing twice never
  double-imports.
- **Matches are found on arrival** — a line whose amount the ledger already
  has (same side, within five days) is linked to that posting and cleared.
- **Bank rules apply on arrival** — anything your rules match gets a suggested
  category. Nothing posts by itself: the account's *To review* list is where
  you **Add** a line (posts it with the category), **Match** it, or **Exclude**
  it; *Add all categorised* posts the rule-suggested ones in one click.
- Pending transactions are ignored until they post (their ids aren't
  stable before that).
- **A transfer between two of your own accounts** (checking to checking,
  checking to a card) is a line whose category is the other bank or card
  account: the Category list keeps those under **Transfer to another
  account**. **Add** it on one side and the line posts as a transfer, not as
  income or an expense; when the other account's feed brings in its side of
  the same amount, that line finds the transfer you posted and offers
  **Match**, so nothing posts twice. Paying a credit card from checking works
  the same way, with the card as the category.

The first sync reaches back roughly three months; every later sync re-checks a 7-day
overlap window before your last sync so late-posting transactions are
never missed. Each feed keeps its own last sync (since 2.32.0), so a feed
mapped after the others takes the full three months on its first sync,
not just the week before theirs.

## New accounts, replacement cards and a new token

- **Refresh accounts** reads the bridge's account list again — balances
  only, no transactions, and it works before anything is mapped. An
  account the bridge reports that imports nowhere is marked **New — not
  mapped**; a mapped account the bridge no longer reports stays in the
  table marked **Gone from SimpleFIN**, so its mapping is not lost
  silently. A sync updates the list the same way.
- **Move this mapping to…** (on any mapped row) is for a card the bank
  reissued: the new card usually arrives as a new SimpleFIN account. Pick
  it and, in one step, the old account stops importing and the new one
  imports into the same SlowBooks account, with the old one's **Reverse
  signs** choice. The new account's first sync reaches back the usual
  three months; anything already imported is skipped. Mapping the new card
  beside the old one in the **Imports into** list is still refused (two
  feeds into one account would bring its lines in twice).
- **Update token…** takes a fresh setup token for the connection you
  already have — when the bridge refuses the stored credential, or after
  you set the connection up again at your provider. Every mapping, Reverse
  signs choice and sync date is kept. A mapped account the new connection
  doesn't report is named when you save and shown as **Gone from
  SimpleFIN**: move its mapping to its new account, or set it to not
  imported.

**Older history.** **Fetch older history…** reaches back 3, 6 or 12 months
(the API takes `POST /api/simplefin/sync {"history_months": N}`, up to 24).
How much there is depends on your SimpleFIN provider: the SimpleFIN Bridge
keeps about 90 days, while others, such as BankSync, keep up to a year. The
Bridge refuses a request spanning more than 90 days, so SlowBooks asks for
the range in slices of 85 days, oldest first; transactions already imported
are skipped, and the rest wait in *To review* like any other line, where
anything from before your books began can be excluded.

## Limiting what the bridge sends

Each company chooses what its own sync brings in: in **Settings →
Connections → Bank Feeds**, under the account table, an administrator's
**What syncs…** opens a dialog with both choices. The line above the button
says what is saved. A company that chooses nothing syncs every account from
the usual first-sync window, as before. Each company file keeps its own
choices, as it keeps its own connection; nothing in the `.env` sets them.

- **Accounts this company syncs.** The dialog reads the account list from
  your SimpleFIN provider when it opens (balances only) and shows a box per
  account, with its name, its bank and its SimpleFIN account id. Untick an
  account and no request asks for it again: every request names only the
  ticked accounts, and anything else in the answer is left out before it is
  saved, so a personal account on the same login never reaches the account
  table or the audit log, and the one you untick leaves the table when you
  save. The list the dialog reads is not saved anywhere. With every box
  ticked the company syncs every account, one you add at your provider
  later included. An account that imports into a SlowBooks account can't be
  unticked until it is set to *— not imported —*. If the list can't be read
  (the provider is down, or the token needs updating) the dialog says so in
  a sentence and leaves the accounts as they were; the first day can still
  be saved. Connecting again, or **Disconnect**, clears the choice, since a
  new connection's account ids are its own.
- **Do not import lines dated before** is the earliest day a sync brings
  in, for books moved from another program whose last weeks are already
  entered. No request reaches below it, **Fetch older history…** skips the
  slices before it, and any transaction the provider sends from before it is
  dropped. The day starts at 00:00 UTC, as every SimpleFIN date does. Leave
  it empty to import every line the bank sends. It belongs to the books, so
  it stays through Disconnect and a new connection.

Connecting asks for balances only: no transactions leave the provider before
an account is mapped. For the API: `GET /api/simplefin/offered-accounts`
lists what the connection offers (`id`, `name`, `org`, and `syncs`), and
`POST /api/simplefin/limits` saves `{"only_accounts": ["…"], "not_before":
"YYYY-MM-DD"}` (`null` is every account, `""` is no first day, and a field
left out keeps what is saved); both are an administrator's. `GET
/api/simplefin/status` carries `only_accounts` and `not_before` for every
sign-in. The settings are `simplefin_only_accounts` (a JSON list of ids, or
empty) and `simplefin_not_before`.

## Trying it without a bank

SimpleFIN publishes a public demo. Generate a demo setup token at
[beta-bridge.simplefin.org/info/developers](https://beta-bridge.simplefin.org/info/developers)
and paste it in — you'll get a fake "SimpleFIN Savings" account with
sample transactions to play with. Disconnect afterward to clear it.

## Notes & troubleshooting

- **"SimpleFIN did not answer within 120 seconds."** The bridge refreshes
  every institution behind your token on one request, and a slow night can
  take longer than that. Try the sync again; if it keeps happening, set
  `SLOWBOOKS_SIMPLEFIN_TIMEOUT=240` (seconds) in the `.env` beside the app's
  other settings and restart. The default is 120 seconds, and the floor is 10.
- **"Could not reach the SimpleFIN bridge: the connection was not answered…"**
  is a different thing: the bridge's address never answered the connection
  at all (the time named is what was measured, not the setting). Check the
  connection in Settings → Connections → Bank Feeds and that this
  computer can reach the internet; raising the timeout does not help here.
- **"SimpleFIN was not ready…"** The bridge answered "ask again" (an HTTP
  307 redirect to the same address) each time SlowBooks Pro asked. It
  follows up to three redirects, waiting a little between tries, and only to
  the address the connection already uses; your SimpleFIN credentials are
  never sent anywhere else. Wait a few minutes and sync again.
- **"SimpleFIN answered "payment required" (HTTP 402)."** That is SimpleFIN's
  answer, passed on. It does not always mean money is owed: SimpleFIN has
  sent it by mistake during an outage of its own. Check your SimpleFIN
  account, or ask SimpleFIN, then sync again.
- **Other failures say what went wrong.** An answer SlowBooks Pro did not expect
  names its HTTP number; a bridge whose name cannot be looked up (DNS) and a
  security certificate that cannot be verified each have their own sentence.
  None of them means the connection has to be set up again.

- **Setup tokens are single-use.** If a connect attempt fails and the
  token was consumed, generate a fresh token on the bridge site.
- **Desktop installs work fully** — the sync is outbound HTTPS polling;
  no webhooks, no ports to open, no server required.
- **One source per account.** A feed's transaction ids don't match an OFX
  or CSV export of the same account, so importing both doubles the lines;
  pick the feed or the file.
- **Not too often.** The SimpleFIN Bridge asks for 24 or fewer requests a
  day per token and can disable a token that goes well past that. Each Sync
  Now is one request; fetching 12 months of older history is about five.
- **Payouts from Stripe, PayPal or Square** show a **Payout…** button in To
  review when the clearing-account option is on ([setup-stripe.md](setup-stripe.md)).
- **Disconnecting** (Settings → Connections → Bank Feeds → Disconnect) forgets the
  credential, mapping, and cache. Transactions already imported stay in
  your registers. To replace only the credential, use **Update token…**
  instead: it keeps the mappings.
- **"The SimpleFIN bridge refused the stored credentials"** means the
  access credential was revoked or expired at the provider. Get a fresh
  setup token there and use **Update token…**.
- **Coverage** is whatever your bridge supports — the reference bridge
  covers most US and Canadian institutions.
- If a mapped account stops appearing in syncs, the bank connection
  usually needs re-authentication **on the bridge's site**, not in
  SlowBooks.

## Why SimpleFIN and not Plaid?

Plaid requires the application developer to hold API credentials and run
a server that proxies every user's bank data. That's the opposite of the
SlowBooks design (your data, your machine, no phone-home). SimpleFIN
inverts the relationship: each user brings their own credential, and the
data flows straight to their computer.
