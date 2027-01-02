# LedgerSync bank feed

LedgerSync ([ledgersync.com](https://ledgersync.com)) is a bank-data service:
you connect your banks there, and it reads their accounts and transactions.
With this feed, SlowBooks Pro brings the posted deposits and withdrawals of
your checking and savings accounts, and the posted charges, payments and
refunds of your credit cards, into each account's **To review**
list, and, where you share them at LedgerSync, the bank's statements and its
images of checks and deposits. The connection only reads; it cannot move money.
LedgerSync is a paid service billed by LedgerSync.

## Connect

1. At LedgerSync, open
   [the SlowBooks Pro page](https://ledgersyncappv2.com/slowbooks-pro), connect
   your banks and copy the **setup token**. A setup token works once.
2. In SlowBooks Pro, sign in as an administrator and open **Settings →
   Connections → Bank Feeds**. In **Bank Feed (LedgerSync)**, the first one,
   paste the setup token and click **Connect LedgerSync**. SlowBooks Pro trades
   it for a read-only token of its own and forgets the setup token.
3. Choose the bank account each LedgerSync account corresponds to under
   **Imports into**. A credit card is offered the chart's credit-card accounts,
   and a checking or savings account its bank accounts: LedgerSync says which
   each one is, so a card cannot be pointed at a bank account or the reverse. Each account is listed with its last four digits and, under
   its name, the bank it is at. Every account starts as not imported, and
   nothing comes in until you choose. A choice is saved as you make it. When the chart has no
   account marked as a bank account, the row says so and offers
   **+ New bank account** and **Use an account I already have…**. Each
   LedgerSync account needs a bank account of its own, and the company books
   must use US dollars.
4. If a bank is also shared for its statements and check images, its account is
   on the list a second time, marked **Statements and check images**. Choose
   the bank account its files are for under **Statements and check images for**
   (see [Statements and check images](#statements-and-check-images) below).
5. Sync. Nothing comes in until you do. Once an account has a bank account
   chosen, the same card has **Import transactions posted since** and
   **Sync LedgerSync** under the list: choose the date and click it. The date
   starts as the first of the current month. Choose an earlier one for older
   history, as far back as LedgerSync has it. A sync from here ends on **Bank
   Accounts** (in the sidebar's Banking section), where the same sync is in
   the **Bank Feed (LedgerSync)** card for every day after.
6. Open the bank account's **To review** list. Match each line to what you have
   already recorded, or choose its category and add it to the books. Importing
   a deposit does not mark an invoice paid.

If LedgerSync does not accept the setup token, its reason is shown. If no answer
comes back at all, get a new setup token at LedgerSync and connect with that one:
the first may already have been used.

## What imports

**Checking, savings and credit card accounts in US dollars.** A bank sign-in
often shares more than that. Loans, investment accounts and accounts in another
currency are listed, grayed, as "Not imported in this version". An account
LedgerSync holds only statements and check images for has no transactions to
give; its files are brought instead (see
[Statements and check images](#statements-and-check-images)).

**Credit cards.** A credit card imports into a credit-card account (a liability
in the chart), never into a bank account. A charge or a fee comes in as a
charge, which raises what is owed once you add it to the books; a payment to
the card or a refund comes in as a payment, which lowers it. On **Bank
Accounts**, the feed's card shows a credit card's balance as LedgerSync sends
it, a negative number for money owed, with "owed on the card" under it (or
"overpaid, in your favor" under a positive one). When the card is paid from a
checking account that also imports, the payment arrives twice, once on each
account: **Add** one of them with the other account as its category (a
transfer), and the other line then offers that entry under **Match** (or
**Find matches** takes it), so nothing posts twice. A company that
connected before credit cards were imported needs no new connection: the card
can be chosen as soon as the update is installed.

**Posted transactions.** A pending one waits until the bank posts it. Card
charges often stay pending for days, so a sync can bring fewer lines than the
card's page at the bank shows; the counts a sync reports are of posted lines only.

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
again, so an account you add at LedgerSync appears (see [Add a bank](#add-a-bank)). An account that imports and is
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

## Statements and check images

LedgerSync can hold a bank's own statement PDFs and its images of checks and
deposits. They come on a connection of their own, so the same bank account can
be on the list twice: once for its transactions, and once marked **Statements
and check images**.

**Choosing the bank account.** Nothing at LedgerSync says for certain that the
two are the same account, so you choose: under **Statements and check images
for**, pick the bank account the files belong to. When an account that imports
is at the same bank and ends in the same four digits, its bank account is shown
as **Suggested** with a **Use suggestion** button. It is never chosen for you,
and where nothing is suggested you choose from the list. Choosing is an administrator's, like the rest of the setup.

**What a sync brings.** After the transactions, **Sync LedgerSync** brings:

- each statement LedgerSync lists for the account, as a PDF. LedgerSync lists
  the 50 most recent. An account that imports transactions brings its own
  statements too, when its bank's feed has them; that is how a credit card's
  statements come, and they are listed under **Statements…** on the card's
  register and offered when you reconcile it. A statements-and-images account
  is chosen for a bank account only.
- each image the bank keeps of a check you wrote or a deposit you made.

How far back the statements and the images go is set on your LedgerSync
account, not here.

Each file is brought once and kept in your company file, so a backup carries
it. It is not asked for again while that copy is kept. LedgerSync takes one
request a second, so a first sync with many files goes on for a while. The card
says how many are in and how many are to come, about fifteen at a time; if you
leave the page, the next sync carries on from there, and the message says how
many are left ("36 check images kept, 120 more on the next sync").

A file that is not what it should be (a statement that is not a PDF, an image
that is not a PNG, JPEG, GIF or TIFF, a statement over 25 MB or an image over
10 MB) is not kept, and the sync says so once. If LedgerSync cannot be reached
part way, the transactions already imported and the files already brought stay,
and the next sync brings the rest.

**Where they show.**

- **A line with an image.** LedgerSync matches an image to a bank transaction.
  When that transaction is a line here, in **To review** or in the register, the
  line has a **Check image** button. A deposit of several checks says how many
  images it has and shows all of them. Each image is shown with what the bank
  says of it (date, check number, payee, amount) beside what was read off the
  image itself, which can differ. If LedgerSync later matches an image to
  another transaction, the next sync moves it. SlowBooks Pro does no matching
  of its own.
- **Check images not matched to a line.** Images LedgerSync has matched to
  nothing in this account are listed on the bank account's register under that
  name, each with **View**.
- **Statements.** The register's **Statements…** button lists the account's
  statements by date, with **View** and **Download**.
- **Reconcile.** A reconciliation whose statement date is within a week of a
  kept statement's date has **View statement** at the top.

Nothing here changes a printed page.

**Who can see them.** A statement or a check image shows full account and
routing numbers and signatures.

- Anyone signed in to SlowBooks Pro whose role reads the bank register can
  open them: administrators, bookkeepers, accountants and read-only users.
- An API token cannot, whatever its role, and so the AI assistant cannot:
  neither the files nor the lists of payees and check numbers that go with
  them.
- They are not in an accountant's copy, not in the audit log, and not in a
  support request.
- The files are encrypted in the company file with the settings encryption
  key, which is kept outside it. A backup restored on another computer that
  does not have that key holds files that cannot be opened there; the next sync
  brings them in again from LedgerSync.

## Add a bank

To share another bank with SlowBooks Pro, an administrator opens **Settings →
Connections → Bank Feeds** and clicks **Add a bank** in **Bank Feed
(LedgerSync)**. LedgerSync's page for adding a bank opens in your browser, with
no second sign-in at LedgerSync; from the desktop app it opens in the browser
you normally use, not inside SlowBooks Pro. Add the bank there.

When you are done, come back and click **Refresh accounts**. A new bank's
accounts can take a minute to reach LedgerSync: if they are not on the list
yet, click **Refresh accounts** again. Then choose the bank account each new
account imports into, as in [Connect](#connect).

Each click asks LedgerSync for a new link, which works for 4 hours. LedgerSync
gives one company 10 links an hour, for adding a bank and fixing a connection
together; past that it says when to try again.

## When a bank needs a new sign-in

Banks ask for a new sign-in from time to time. The feed then shows a line naming
the bank, on Bank Accounts and in the setup.

**Fix a connection.** In **Settings → Connections → Bank Feeds**, the line has a
**Fix this connection** button for an administrator. It opens LedgerSync's page
for signing in to that bank again in your browser, as **Add a bank** does. Sign
in there, come back, and click **Refresh accounts**. The link works for 6 days,
and each click asks for a new one. There is nothing else to change in SlowBooks
Pro. The button is offered for a bank that needs you to act or that has been
disconnected:

- **The bank locked your sign-in.** The line says to call the bank first, and
  there is no button: signing in again cannot work until the bank has unlocked
  it. Once it has, click **Refresh accounts**.
- **The bank is not answering.** The line says so, and there is no button: the
  problem is at the bank or at LedgerSync, and a new sign-in usually does not
  help. Nothing is needed from you.

**When the bank comes back as new accounts.** LedgerSync sometimes changes the
way it reads a bank. The repair then brings the bank back as new accounts, and
SlowBooks Pro says so before your browser opens. After the repair and
**Refresh accounts**, the accounts listed before are marked **Gone from
LedgerSync**: set each to not imported and choose the same bank account for the
new one. It then imports only what is dated after the last LedgerSync
transaction already in that bank account, so nothing comes in twice.

**The link is not kept.** Anyone who has one of these links can open it, so
SlowBooks Pro hands it to your browser and keeps no copy: it is not in the
company file, a backup, the audit log or any log. Only an administrator signed
in to SlowBooks Pro can ask for one; an API token cannot, and so the AI
assistant cannot.

If the connection was removed at LedgerSync, or your LedgerSync account is not
active, LedgerSync's own message says what to do. The feed and its choices stay
as they are. An account that is made active again works with the same token. A
connection that was removed needs a new setup token: click **Disconnect**, then
connect again.

## Disconnect

**Disconnect** tells LedgerSync to end the token, then forgets the token and the
account choices here. Imported transactions stay, and so do the statements and
check images already brought in: they remain on their lines and in the bank
account's lists. Nothing is removed. If LedgerSync cannot be
reached, SlowBooks Pro still forgets the token and says it may still be active at
LedgerSync, where you can remove it. To continue later, connect with a new setup
token and choose the same bank accounts; nothing already imported comes in twice,
and a file already kept is not brought again.

**Before you cancel LedgerSync, sync once more.** The statements and check
images already brought in are in your company file and stay there. LedgerSync
removes a cancelled account's files, so one that was not brought in before then
cannot be brought in afterwards.

## Credentials and connectivity

The token is encrypted with the company's settings encryption key and is never
shown again, in Settings or anywhere else. It reads one LedgerSync customer's
accounts and nothing more. Connecting, disconnecting, adding a bank, fixing a
connection and choosing where accounts
import, or which bank account statements and check images are for, require an
administrator; bookkeepers can sync and refresh accounts, and read-only users
can view the feed.

SlowBooks Pro talks to `https://api.ledgersyncappv2.com` directly from the
computer it runs on (the server, on a Server Edition host). No other server is
in between, and it needs no public address and no open port.
