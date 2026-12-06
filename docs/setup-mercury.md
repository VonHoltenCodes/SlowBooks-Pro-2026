# Mercury bank feed

> Mercury is a trademark of Mercury Technologies, Inc. SlowBooks Pro is not
> affiliated with, endorsed by, or sponsored by Mercury. This connection uses
> Mercury's public API with a read-only token you create in your own Mercury
> account; the token stays on your SlowBooks server.

SlowBooks reads posted deposits and withdrawals from Mercury into the bank
account's **To review** list. This tracks incoming payments to your business alongside
its other bank activity. The connector only reads Mercury; it cannot send money.

## Connect

1. In Mercury, open **All Settings → Tokens**, create a **Read Only** token,
   and copy it. See [Mercury's token guide](https://docs.mercury.com/docs/getting-started).
2. In SlowBooks, sign in as an administrator and open **Settings →
   Connections → Bank Feeds** (since 2.33.0; the Bank Accounts page's **Bank
   feed setup** link opens it). In **Bank Feed (Mercury)**, paste the token and
   click **Connect Mercury**.
3. Map each Mercury account to its corresponding SlowBooks bank account under
   **Imports into**, in the same section. A choice is saved as you make it. When the chart has no account marked as a bank account,
   the row says so and offers **+ New bank account** and **Use an account I
   already have…**, which turns an asset account already in your chart into a
   bank account and maps the feed to it. The company books must
   use USD; each Mercury account needs a separate bank feed linked to a bank
   ledger account.
4. Open **Bank Accounts** (in the sidebar's Banking section). In its **Bank
   Feed (Mercury)** card, choose **Import transactions posted since** and click **Sync Mercury**.
   The initial date is 90 days ago. Choose an earlier date for older history.
5. Open the bank account's **To review** list. Match deposits to payments you
   have already recorded, or review their category and add them to the books.
   Importing a deposit does not automatically mark a customer invoice paid.

Sync runs when you click **Sync Mercury**. Each sync rechecks the selected date
range, follows every page, and skips Mercury transaction IDs already imported.
It filters by posting date so a transaction created earlier can still appear
when it posts. Pending, failed, cancelled and blocked transactions are not
imported. Reversed transactions produce a warning for manual reconciliation;
the connector does not change existing ledger entries or remove imported rows.

Use one source for an account: Mercury IDs do not identify duplicates from
SimpleFIN or a CSV/OFX export. **Refresh accounts** (on the Bank Accounts
card and in the setup) discovers newly available Mercury accounts and updates displayed
bank balances. The register balance
comes from your ledger; connecting does not create an opening balance.

## Credentials and connectivity

The token is encrypted using the company's settings encryption key and masked
in settings responses. Connecting, disconnecting, mapping accounts and the webhook
signing secret require an administrator; bookkeepers can sync and refresh accounts,
and read-only users can view the feed status.
Disconnecting forgets the token and mapping while keeping imported transactions.
Reconnect and map to the same bank feed to continue without duplicate imports.

Manual sync sends requests from the SlowBooks server to `https://api.mercury.com`.
It needs no inbound webhook, public server address, IP allowlist, or Compose
environment variable. Keep the browser-to-SlowBooks connection protected when
entering the token, as for other credentials in the app.

The connector uses Mercury's [accounts endpoint](https://docs.mercury.com/reference/getaccounts)
and [transaction feed](https://docs.mercury.com/reference/listtransactions).
If Mercury refuses a token, check its permissions or disconnect and connect
with a fresh read-only token. For a rate limit or temporary network failure,
wait and sync again; repeated successful syncs skip previously imported IDs.

## Automatic balance updates with webhooks

Open SlowBooks at your public HTTPS address. Under **Settings → Connections →
Bank Feeds → Bank Feed (Mercury) → Balance webhooks**, the app shows your
webhook URL and registration JSON. The endpoint is:

```text
https://your-slowbooks-host/api/mercury/webhook
```

Register that URL with Mercury for `checkingAccount.balance.updated` and
`savingsAccount.balance.updated`. Webhook registration requires Mercury
permission to manage webhooks; the token saved for bank sync can stay read-only.
For example, use a separately authorized token in your shell:

```bash
curl --request POST 'https://api.mercury.com/api/v1/webhooks' \
  --header "Authorization: Bearer $MERCURY_WEBHOOK_ADMIN_TOKEN" \
  --header 'Content-Type: application/json' \
  --data '{
    "url": "https://your-slowbooks-host/api/mercury/webhook",
    "eventTypes": [
      "checkingAccount.balance.updated",
      "savingsAccount.balance.updated"
    ]
  }'
```

Save the returned `secret` in **Webhook signing secret** in SlowBooks. Mercury
returns it when creating the endpoint; SlowBooks encrypts it and never displays
it again. Use the returned endpoint `id` to send a verification event:

```bash
curl --request POST "https://api.mercury.com/api/v1/webhooks/$MERCURY_WEBHOOK_ID/verify" \
  --header "Authorization: Bearer $MERCURY_WEBHOOK_ADMIN_TOKEN" \
  --header 'Content-Type: application/json' \
  --data '{"eventType":"checkingAccount.balance.updated"}'
```

**Last webhook received**, on the Bank Accounts page's Mercury card, reports the most
recent verified delivery, including test events. Only events for connected checking and savings accounts update
balances. The Bank Accounts table shows **Current balance**, **Available**, and
**Incoming transfers**; a dash means an incoming-transfer balance has not been
reported. While Bank Accounts is open, it reads the locally stored balances every 15
seconds without replacing your form inputs or calling Mercury.

The receiver verifies Mercury's HMAC-SHA256 signature over the raw request body,
rejects signatures outside a five-minute window, and tracks balance versions per
field. Repeated or out-of-order events cannot overwrite newer values. Manual
sync and refresh preserve updates that arrive after their API snapshot starts.
Keep the server clock synchronized for signature verification.

These events update bank balance snapshots only. **Sync Mercury** still imports
transactions for review; webhook delivery does not post income, change the
ledger balance, or mark invoices paid.

**One company per server for webhooks.** A webhook arrives with no sign-in, so
the endpoint serves the company currently open in this SlowBooks instance (on a
Server Edition host serving several companies, the last one opened), using that
company's signing secret and known Mercury accounts. A delivery meant for
another company is refused (401) and Mercury does not retry it; nothing reaches
another company's books, the balance simply isn't updated. Point Mercury's
webhook only at a server serving the company it belongs to. Transactions still
come in with **Sync Mercury** for any company. (Payment webhooks work the same
way; see [server-edition.md](server-edition.md).)

**Disable webhooks** clears the local signing secret; also pause or delete the
endpoint in Mercury to stop deliveries. Disconnecting the Mercury feed clears
its webhook configuration as well. Mercury does not offer webhook delivery in
its sandbox. See [Mercury's webhook guide](https://docs.mercury.com/reference/webhooks)
for registration, verification, and delivery behavior.
