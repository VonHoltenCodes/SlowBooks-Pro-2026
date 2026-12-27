# LedgerSync bank feed

LedgerSync ([ledgersync.com](https://ledgersync.com)) is a bank-data service:
you connect your banks there, and it reads their accounts and transactions.
With this feed, SlowBooks Pro brings the posted deposits and withdrawals of
your checking and savings accounts into each bank account's **To review**
list. The connection only reads; it cannot move money.

## Connect

1. At LedgerSync, open
   [the SlowBooks Pro page](https://ledgersyncappv2.com/slowbooks-pro), connect
   your banks and copy the **setup token**. A setup token works once.
2. In SlowBooks Pro, sign in as an administrator and open **Settings →
   Connections → Bank Feeds**. In **Bank Feed (LedgerSync)**, the first one,
   paste the setup token and click **Connect LedgerSync**. SlowBooks Pro trades
   it for a read-only token of its own and forgets the setup token.
3. Choose the bank account each LedgerSync account corresponds to under
   **Imports into**. Each account is listed with its last four digits and, under
   its name, the bank it is at. Every account starts as not imported, and
   nothing comes in until you choose. A choice is saved as you make it. When the chart has no
   account marked as a bank account, the row says so and offers
   **+ New bank account** and **Use an account I already have…**. Each
   LedgerSync account needs a bank account of its own, and the company books
   must use US dollars.
4. Open **Bank Accounts** (in the sidebar's Banking section). In its **Bank
   Feed (LedgerSync)** card, choose **Import transactions posted since** and
   click **Sync LedgerSync**. The date starts as the first of the current month.
   Choose an earlier one for older history, as far back as LedgerSync has it.
5. Open the bank account's **To review** list. Match each line to what you have
   already recorded, or choose its category and add it to the books. Importing
   a deposit does not mark an invoice paid.

If LedgerSync does not accept the setup token, its reason is shown. If no answer
comes back at all, get a new setup token at LedgerSync and connect with that one:
the first may already have been used.

## What imports

**Checking and savings accounts in US dollars.** A bank sign-in often shares more
than that. Credit cards, loans, investment accounts and accounts in another
currency are listed, grayed, as "Not imported in this version". So is an account
LedgerSync holds only statements and check images for: it has no transactions to
give.

**Posted transactions.** A pending one waits until the bank posts it.

Sync runs when you click **Sync LedgerSync**. Each sync skips the transactions
already imported. A paid check brings its check number, so it finds the check
written in the books by its number.

The first sync of an account reads everything LedgerSync has for it and keeps
what is dated on or after the date you chose. A later sync reads what LedgerSync
has recorded since, and goes on until it is past the last 30 days, because a bank
can report a transaction weeks after its date. Choosing an earlier date reads
everything again. LedgerSync asks for one request a second, so a long history
takes about a second for every 500 transactions.

If a transaction's date or amount cannot be read, nothing is imported for that
account and a message says which account it was; the others still import.

Use one source for an account. LedgerSync's transaction IDs do not identify
duplicates from another feed or from a bank file.

**Refresh accounts** (on the Bank Accounts card and in the setup) reads the list
again, so an account you add at LedgerSync appears. An account that imports and is
no longer shared stays on the list, marked **Gone from LedgerSync**, until you set
it to not imported.

**An account removed and added again at LedgerSync** comes back as a new one, and
LedgerSync gives its old transactions new IDs. Set the one marked gone to not
imported and choose the same bank account for the new one: it then imports only
what is dated after the last LedgerSync transaction already in that bank account,
and the setup says so beside it. Without that, the old transactions would come in
a second time.

If LedgerSync lists the same bank account twice, from two of its data sources,
import only one of them. The register balance comes from your own ledger; connecting
does not create an opening balance.

## When a bank needs a new sign-in

Banks ask for a new sign-in from time to time. The feed then shows a line naming
the bank. Sign in to it again at LedgerSync; there is nothing to change in
SlowBooks Pro. A line can also say that the bank itself needs you, for example to
unlock your sign-in there.

If the connection was removed at LedgerSync, or your LedgerSync account is not
active, LedgerSync's own message says what to do. The feed and its choices stay
as they are. An account that is made active again works with the same token. A
connection that was removed needs a new setup token: click **Disconnect**, then
connect again.

## Disconnect

**Disconnect** tells LedgerSync to end the token, then forgets the token and the
account choices here. Imported transactions stay. If LedgerSync cannot be
reached, SlowBooks Pro still forgets the token and says it may still be active at
LedgerSync, where you can remove it. To continue later, connect with a new setup
token and choose the same bank accounts; nothing already imported comes in twice.

## Credentials and connectivity

The token is encrypted with the company's settings encryption key and is never
shown again, in Settings or anywhere else. It reads one LedgerSync customer's
accounts and nothing more. Connecting, disconnecting and choosing where accounts
import require an administrator; bookkeepers can sync and refresh accounts, and
read-only users can view the feed.

SlowBooks Pro talks to `https://api.ledgersyncappv2.com` directly from the
computer it runs on (the server, on a Server Edition host). No other server is
in between, and it needs no public address and no open port.
