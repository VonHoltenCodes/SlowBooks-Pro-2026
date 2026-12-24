# Banking: the register is the ledger

Since 2.10 there is one ledger. A bank or credit-card account is a chart
account flagged as such; its register is the ledger's lines on that account;
a register entry posts; statement lines from a feed or a file wait until you
match them to a posting or add them as one; reconciliation ticks ledger
lines; a card is paid with a transfer. (Issue #114, from discussion #112.)

## Accounts

**Chart of Accounts → New Account (or Edit) → Type: Bank**, or **Type: Credit
Card**. Checking (1000), Savings (1010) and Credit Card (2100) come flagged.
Only flagged accounts appear in "Paid From", "Deposit To", "Pay From
Account", the transfer form and the **Bank Accounts** page (its heading and
the sidebar link both read Bank Accounts; the link sits in the sidebar's
Banking section). `GET /api/accounts?bank=1`.

An account's **bank details** (Bank Accounts → + New Bank Account) are the name
on its statement, its bank and the last four digits, and they are where
SimpleFIN or a file import lands. They belong to exactly one ledger account.
The first **Import file** on an account with none asks for them, once. An **opening balance** entered there
(the form calls it **Statement balance**, as of the **As of** date) posts
against 3900 Opening Balance Equity (created on demand): for a bank,
the cash in it; for a card, the amount owed. When the ledger already
carries the account on the As-of date, the statement balance is compared
with it instead: equal posts nothing, and a difference posts (as "Opening
balance adjustment") only after you confirm — the form shows what the books
hold (`GET /api/banking/ledger-balance?account_id=&as_of=`); the API
answers 409 `ledger_has_balance` until the request carries
`post_difference: true`.

The form's **Ledger account** list starts with the bank and credit-card
accounts already in your chart that have no bank details yet. Choosing one
adds the details to that account; **+ Create a new chart account…** makes a
new one. The line under the list says which will happen, and the message after
saving names the account.

**The overview** (since 2.33.0). The Bank Accounts page lists every bank and
credit-card account in a row of its own: the account with its bank details
(the name typed for its statement, the bank and the last four digits), its
**Balance** (the
ledger's; a card's is the amount owed), when it was **Last reconciled** (the
statement date of its last finished reconciliation, or Never) and how many
statement lines wait **To review** (0 when none do). A row is a link to the
account's register: click it, or Tab to it and press Enter or Space.
`GET /api/banking/overview` returns the same rows.

**Bank feeds.** Connecting a LedgerSync, SimpleFIN or Mercury feed, choosing the account
each of its accounts imports into and the rest of a feed's setup are in
**Settings → Connections → Bank Feeds** (since 2.33.0; they were on the
page itself before). The Bank Accounts page keeps what is done with a
connected feed day to day (Sync Now, Fetch older history…, Sync LedgerSync, Sync
Mercury) and a **Bank feed setup** link that opens that section. See
[setup-ledgersync.md](setup-ledgersync.md),
[setup-bank-feeds.md](setup-bank-feeds.md) and [setup-mercury.md](setup-mercury.md).

## One sign rule

| amount | bank account | credit card |
|---|---|---|
| **> 0** | money in — DR bank | a payment to the card — DR card (owe less) |
| **< 0** | money out — CR bank | a charge — CR card (owe more) |

The same rule on both kinds. Display follows the account's natural balance,
so a card register shows the amount owed as a positive number, with
*Charge* and *Payment* columns instead of *Payment* and *Deposit*. Bank
statements (OFX/QFX, CSV, SimpleFIN) already carry their amounts this way;
nothing is flipped on import.

## The register

Bank Accounts → an account (its own address, `#/banking/<account id>`, so a
refresh stays on it). Every posting on the account — expenses, deposits,
bill payments, customer payments, payroll, card charges, transfers, register
entries, journal entries — with payee, reference (a bill payment's check
number included), type, the category it was posted against (an entry over
several accounts says "3 accounts", with each account and amount in the
cell's tooltip), a link to the document, the running balance, and a
✓ when it has cleared or **R** when a reconciliation has closed it. The
register opens at its newest lines and the entry row; changing a filter or
saving an entry leaves the page where it is.

**Marking a line cleared by hand.** Keeping the register against online
banking, without a formal reconciliation, you can tick each entry as it
posts at the bank: click the ✓ cell of the row (or Tab to it and press Space
or Enter), and the cell shows ✓; click again to take the mark off. It is the
same mark a bank-feed match or a reconciliation tick sets, so the next
reconciliation opens with the line already ticked and counted in its cleared
figure (when it is dated on or before the statement date; a later one waits,
still ticked, for the reconciliation that reaches it), and unticking it there
takes the ✓ off in the register too. A line marked **R** belongs to a
completed reconciliation and cannot be changed here; a voided entry cannot be
marked. A read-only or accountant's sign-in sees the marks but cannot change
them, and every change is in the audit log. `POST
/api/banking/registers/{account_id}/lines/{line_id}/cleared {cleared}`.

**+ Entry** posts a register entry: date, amount (sign per the rule), payee,
check/ref number, **category** (required — the other side of the entry),
memo, and for money in a **Customer** (who the money came from; a Donor in
a nonprofit). A category that is itself a bank or card account makes it a
transfer.
"Split this entry…" takes an account and amount per line and posts one
entry with several lines (a check that pays several things, a loan
payment's principal and interest); a deposit splits the same way, each line
with its own customer and class when a deposit holds several people's money
(#606), and a line ticked **Taken out** goes the other way from the entry,
so a card processor's deposit is the gross as income, the fee as an expense,
and the net the bank got (`splits` on the API, each line signed, with
`customer_id` and `class_id` per line; a line against the entry's sign is the
fee or a refund).
Register entries, transfers and card charges have **Void** (a mirror-image
reversal; the original stays). An entry a completed reconciliation holds
cannot be voided.

A register entry's row has **Edit** (part of #388): the same form, filled in, and
Save rewrites the entry on the same journal entry (its links, statement
match and audit trail stay with it). A fix that leaves every line's account
and amount alone (payee, memo, check number, date, class, job) updates the
entry where it is, and saving it unchanged writes nothing; a new amount or
category replaces the lines (each old line a DELETE in the audit log, each
new one an INSERT). The form carries back what it has no box for: the
entry's job, a split line's own class or job, a class archived since; a
line with a class of its own (an imported check's) keeps it. A memo-only
entry (a memo, no payee) reopens with the memo in Memo, not in Payee: no
payee is stored as the sentinel "Bank entry" on the header, which tells a
memo-only entry from a payee-only one and shows a blank Payee in the
register. No migration; entries posted before this still read their memo as
the payee.

The Edit dialog also carries an **Attachments** panel (#600): attach a receipt,
scanned check or deposit slip to a register entry as you would to a journal
entry (`/api/attachments/bank_entry/{id}`). The files stay with the entry if
it is voided.

**Cost code and cost type** (#1501): while a job is chosen, the form shows
**Cost Code** beside the Job box (once the company has cost codes) and, in
construction mode, **Cost Type**, as a bill line has them; a split entry's
lines have a pair each. They say where on the job the entry's cost belongs
when its account alone does not: the job's Cost Detail reads the entry under
the type and code chosen, ahead of the cost type whose default account it
posted to, and an entry that names neither still reads by its account. A
blank type is the cost code's own. They only go with a job: an entry on no
job that names either is refused with a sentence saying to choose the job,
a transfer takes neither, and taking the entry off its job takes them off.
A code that is not on the chart or a type the company does not have is
refused as on a bill. A void carries them. A line waiting in To review takes
them on its row, beside its Job, and a bank rule that sets a job can set
them too (see Bank feeds below), so a feed line need not be added and then
edited.

An entry a completed reconciliation holds says so when it opens: its
amount and date stay as the statement has them (refused, as its void is;
correct the difference with a new entry). Its payee, memo, check number,
class and job can change; a new category or split asks first, with
**Change it anyway**. On an entry that is only cleared, a changed amount
loses the tick, and the page says so. An entry added from a statement line
stays linked to it; when its amount changes, the statement line goes back
to review without its category, so **Add all categorised** doesn't post it
again. A void entry is not edited; an edit that would make the entry a
transfer is refused (void it and post the transfer). Read-only and
accountant sign-ins don't see Edit.

A hand-entered journal entry and a deposit open for editing from their rows
the same way (the rest of #388): the journal entry opens the journal form
and the deposit opens the deposit form, each filled in, and Save rewrites
it on the same journal entry (`PUT /api/journal/{id}`, `PUT
/api/deposits/{id}`). A deposit's form lists the payments it took and any
still waiting, so Save can swap which ones it includes — the dropped
payments go back on the Make Deposits list. Both keep their amount and date
when a completed reconciliation holds them, as a register entry does; a
journal entry asks first before moving an amount to a different account in
that period, and its reconciled line keeps its own account. A deposit an
IIF or QuickBooks-report import posted with its own splits (straight to
income, with classes and memos, not via Undeposited Funds) keeps every line:
its date, reference, class and job can be fixed, and a change to the payments
it takes is refused with the reason (void it and deposit again). An edit on
a journal entry keeps each line's class and cost code unless the form has a
picker for them. A deposit whose new total takes a cleared mark off its bank
line says so, as the journal entry's edit does. An accountant's
sign-in posts and voids journal entries but does not edit them, so it is
offered no Edit on these rows.

### Where deposits go

Settings → Connections → Deposits holds the **default deposit account**
(#734): the bank account Make Deposits opens on. Left blank, Make Deposits
opens on the first bank account in the list, as it always did. Receive
Payment and Enter Sales Receipt still open Deposit To on Undeposited Funds;
the default is the first bank account listed under it, so posting straight
to the bank is one step down. A company with no Undeposited Funds account
has nothing to deposit later, so Deposit To starts on the default there. Only
a bank account from the chart can be the default. A deposit or a payment
already saved keeps the account it went into.

The same section's **Deposit into these accounts** (#735) ticks the bank
accounts a deposit goes into: Make Deposits lists only those, and so does
Deposit To on Receive Payment and Enter Sales Receipt, under Undeposited
Funds. With none ticked, every bank account is listed. The list only
shortens those pickers: an account left off stays active, with its register,
its reconciliations and its lines in every report, and a deposit or a
payment already made into it keeps that account when it is edited. When
accounts are ticked, the default deposit account must be one of them.

A bank account made inactive in the chart is left off all of these pickers
(#741), and a new deposit, payment, batch payment or sales receipt into one
is refused, naming the account, with nothing saved. A deposit or a payment
already in it keeps it: the deposit still opens, prints and edits, and the
payment's edit still offers its own account. A blank Deposit To still
posts to Undeposited Funds.

**Customer deposits and retainers** (#1237), in the same section, is for
money a customer paid ahead and you hold in a liability account, such as
Retainer Payable. It is empty, and changes nothing, until an administrator
ticks an account; only active liability accounts that are no bank or credit
card account, no control account (Accounts Payable, Sales Tax Payable and
the like), no construction account the app posts to on its own (Retainage
Payable, the two WIP liabilities and Use Tax Payable) and no payroll account
(the 2300 to 2390 payroll liabilities, and any account Settings → Payroll and
checks → Payroll Accounts posts to) can be ticked. Customer Deposits cannot be
ticked either: a job's deposits post there and are applied on the pay
application, so a payment from it here would apply the same money twice. A
payroll account cannot be chosen for an account ticked here, and an account
cannot be ticked here and chosen for payroll in the same save. A ticked account appears in Deposit To on Receive
Payment only, below the bank accounts, in a group of its own, "Apply a
customer deposit or retainer (no money moves)". A payment into it applies the money
held to the customer's invoices: it debits the liability and credits A/R, no
money moves, and it never waits in Undeposited Funds. Such a payment must be
applied to invoices in full, and the form asks before applying more than the
account holds; the API refuses both the same way on `POST /api/payments` and
on an edit (`POST /api/payments/{id}/replace`), and `allow_overdraw` applies
more than the account holds. Batch Payments, the importers and the bank feed
are not checked, and a sales receipt deposited to a ticked account posts as
it always has. An account ticked
here and later changed so it no longer qualifies (made a bank or credit card
account, made inactive, or taken as a construction account the app posts
to on its own) is shown as
"(unavailable)", is not offered in Deposit To and takes deposits as any such
account does; it does not stop the rest of Settings saving, and unticking it
takes it off the list.
Editing any payment keeps its own Deposit To and Method, whether or not the
account is ticked here or is a bank account at all. An edit that keeps a
ticked account may not leave more unapplied than the payment had, and asks
before taking more than the account holds once it takes more than the payment
did, so a payment saved before the account was ticked can still be corrected.

Above the register, **From**, **To** and **Class** narrow what it shows. A
From date adds a *Balance brought forward* row, and the running balance
counts the lines shown. The dates apply when you press Enter or leave the
boxes (a date picked from the calendar applies at once); a half-typed date,
or a year outside 1900–2199, is refused and the register stays as it was.
The From date you last used is remembered for that account in that company
file, so the register reopens there; **Clear**, or an emptied From, forgets
it. The entry row stays with a date filter; while a class is chosen it is
hidden (the row has no class box) and + Entry posts with the chosen class.
Saving, editing or voiding an entry, a transfer, a file import, the bank
feed's review actions and the reconcile screen's Later, Finish and Abandon
keep the dates, the class and the page's place, and bring a saved entry
into view; an entry you post or edit that falls outside the dates is kept,
and the message says so (2.31.2).

The entry row at the foot of the register posts the same way (Enter or
Post). After a post the row (and + Entry) opens on the date just posted,
each register its own, until the page is reloaded or you sign in again; in the
date box, as in any date box, + and − step a day, T is today, M / H and
Y / R jump to the ends of the month and the year (QuickBooks-style keys).
The payee box there, and in + Entry, suggests the vendors as you type (#590).
Picking one, or typing a name that is exactly a vendor's (capitals and edge
spaces aside), links the entry to that vendor — `vendor_id` on the entry, as
a bank-feed line has (#491) — so it shows on the vendor's payment history
(#569) with the bill payments and expenses; an API caller sends `vendor_id`,
or just the payee, and gets the same. Editing the payee to another vendor's
name moves the link, and to a name no vendor has drops it; a transfer has no
vendor. A linked entry counts toward that vendor's 1099-NEC, and the 1099
Summary, beside its bill payments (QuickBooks counts a register check the
same way), subject to the same vendor rules — a 1099 vendor of NEC type, the
IRS reporting threshold ($600 for payments through 2025, $2,000 for
payments from 2026 on), voided entries left out, and only an entry paid from a bank
account (not a credit card) counts, by its expense and cost-of-goods lines; a refund linked to the vendor nets
off. A bank-feed line linked to a vendor counts the same. A transfer, and
text with no vendor, do not. A payee typed there, or in + Entry, that is not already a customer's
or a vendor's name is offered as one — a customer for money in (a deposit),
a vendor for money out, matching the categorized import — with Add / Not
now; the entry posts either way, and Add names the party so the entry's
payee resolves to it. The question's toast takes focus and returns it to the
row only when answered (or if it still holds the focus as it goes), holds its
auto-dismiss while focused or hovered, and — in the + Entry dialog — folds
into the dialog's Tab cycle, so it answers by keyboard; a toast left to time
out leaves the caret where the typing moved on to. An
**Add** button beside the category picker makes a new account in place —
name, type, an optional parent (never a control account) and number — and
selects it.

`POST /api/banking/transactions {account_id, date, amount,
category_account_id, payee?, description?, check_number?, class_id?,
job_id?, cost_code_id?, cost_type?, splits?: [{category_account_id, amount,
description?, class_id?, job_id?, cost_code_id?, cost_type?}]}` → the
journal entry (the split lines add up to `amount`; none is zero; no bank or
card account among them; a split line may name its own `class_id`, `job_id`,
`cost_code_id` and `cost_type`, the entry's pair being the default for a
line that names neither; a cost code or type needs a job, the line's or the
entry's, #1501). `GET /api/banking/entries/{id}` is a register entry in that
shape (plus `class_id`, `class_name`, `job_id`, a plain entry's
`cost_code_id` and `cost_type`, each split's own class, job, cost code and
cost type, `reconciled_on` and `reconciled_note`); `PUT
/api/banking/entries/{id}` takes the same fields, any left out keeping what
the entry has (the cost code and cost type go together: either one sent sets
both), and rewrites it (on a reconciled entry: 400 for a new amount
or date, 409 with the statement date for a new category or split until
`confirm_reconciled` is true; the answer's `uncleared` names the lines that
lost their mark). `GET
/api/banking/check-register?account_id=` is the register
(`start_date`/`end_date` optional; an opening balance is carried in for a
range); its rows say `editable`.

A check written here, or an Expense paid from a bank account, prints from
its register row (Print Check) and from the expense's view: `GET
/api/checks/print?transaction_id=` renders the same 3-per-page voucher
as a bill payment's check, the reference as the check number and each
split line on the stub. The register marks the rows that print
(`printable`): money out of a bank account, not a card, not void. A bill
payment's check prints from its bill.

### Where bill payments come from

Settings → Connections → Bill Payments holds the **default pay-from
account** (#1423, #1457): the account Pay Bills opens on in Pay From
Account, on the Bills page and from a vendor's page, and Enter Expense opens
on in Paid From. It can still be changed for a run. Only an account Pay
Bills itself offers can be the default: an active bank or credit card
account from the chart. Left blank, Pay Bills opens on Select... and Enter
Expense keeps its own starting account (the default deposit account, then
the first active checking) as they always did, and so they do when the
default has since been made inactive or deleted; Settings then names it
*(unavailable)* until another is picked. A bill payment sent to the API
without an account pays from the default and records that account, falling
back to Checking when there is none or it is no longer usable; a payment
already saved keeps its account.

### A bill payment's check memo

The memo line of a bill payment's check is the payment's memo (`notes`).
When Pay Bills pays exactly one bill and no memo is typed on the payment, the
payment takes that bill's memo, so the account or invoice number the vendor
asked for is already on the check. A payment of several bills starts blank,
for you to type (the stub lists each bill). A memo sent with the payment is
never replaced. The payment's own view (Bill Payment) has a **Check memo**
field; **Print Check** there saves what is in it, then opens the check
(`PUT /api/bill-payments/{id}/memo`, `{"notes": "..."}`; blank clears it; a
void payment is refused).

### Printing several checks at once

Pay Bills by check with **Check #** left blank writes the check without a
number; it waits to be printed. **Bills → Print Checks** (also offered right
after such a Pay Bills) lists the waiting checks for a bank account, oldest
first: payee, date, amount and memo, each with a tick box. **Starting check #**
is filled from one past the highest number on the account and numbers the
ticked rows in order; any row's number can be changed before printing (a gap
is yours to choose; a number the account already has is refused). **Print
Checks** opens one PDF with a check to a page of the same voucher stock as a
single check, in the order listed, and gives each check the number it printed
with, so it leaves the list. A void payment is not listed. A check printed
once reprints singly from its payment (Print Check).

`GET /api/checks/unprinted?bank_account_id=` answers `next_check_number` and
`checks` (`bill_payment_id`, `payee`, `date`, `amount`, `memo`).
`POST /api/checks/print-batch` takes `{"bank_account_id": 1, "checks":
[{"bill_payment_id": 7, "check_number": "1051"}, ...]}` and answers the PDF;
a number that is not digits, repeats in the batch, or is already on the
account, a check that is not waiting on that account, or a payment dated in
a closed period is refused, and nothing is numbered unless the whole batch
prints.

### Pre-printed check stock

Settings → Payroll and checks → Check Printing chooses how every check prints, for the whole
company. **Plain / voucher stock** (the default) prints the full face —
"Pay to the order of", the memo and signature lines, the amount box and
borders — and the two stubs, onto blank paper or voucher stock. **Pre-printed
stock: values only** is for stock that already carries those labels, lines
and the signature rule, the company's name and address and the check number:
SlowBooks then prints only the values — payee, amount, amount in words, date
and memo — in exactly the places they take on plain stock (what the stock
carries is left blank, not taken out, so nothing shifts), with nothing of its
own on top. The stubs are the same either way.

Because no two batches of stock line up exactly, a **horizontal** and a
**vertical nudge** (in inches, −0.5 to +0.5 in 0.01 steps) shift the check
portion only — not the stubs — to line the values up with the pre-printed
boxes. A positive nudge moves the values right and down. **Print a test
check** opens a sample check (Sample Payee, $1,234.56, today, "Alignment
test") in a new tab; print it on plain paper and hold it against your stock
to see how far to nudge. The test check uses the stock and nudges as they
stand in the form, saved or not, so a change can be tried before saving it
(`GET /api/checks/test-print?check_stock=&check_position=&check_nudge_x_in=&check_nudge_y_in=&check_field_layout=&check_amount_no_dollar_sign=&check_amount_asterisk_fill=`,
each optional). This applies to every check print path — a bill
payment, Pay Bills, the batch print of waiting checks, a register check
and an expense paid from a bank account.

**Field layout** (v2.31.12) is for stock whose boxes do not all sit where
the check prints them: one company's payee line may sit right while its date
is too far left and its amount box wants a larger figure, and the nudges move
everything together. A table under the nudges has a row for each field of the
check — **payee**, **payee address**, **date**, **amount in figures**,
**amount in words** and **memo** — with four columns: **Left/right** and
**Up/down**, in inches from where the field prints today (−1 to +1 in 0.01
steps; a positive offset moves it right and down), applied on top of the
nudges; **Size**, in points (6 to 18, one decimal place; empty prints the size
it prints at today: payee 12, payee address 9, date 10, amount in figures 14,
or 12 with the check on top, amount in words 9, memo 8); and **Bold** (the
payee and the amount in figures are bold today, the others are not). Each
change moves or restyles that field only: a field keeps its baseline as its
size changes and nothing laid out after it moves (the payee's address, which
runs to several lines, grows from its first line; a right-aligned field, the
date or the amount, grows to the left, and on plain stock the date's DATE
label moves with it). **Reset field layout to defaults** empties the table;
Save Settings saves it like the rest. The layout applies to the check at the
bottom and on top, to plain, pre-printed and blank stock, and to every print
path, and the test check prints it as it stands in the form, saved or not.
With nothing set (the default), every check prints exactly as before. The API
keeps it in one setting, `check_field_layout`: JSON keyed by field (`payee`,
`payee_address`, `date`, `amount`, `amount_words`, `memo`), each holding only
what differs from today — `x` and `y` (inches), `size` (points) and `bold`
(true or false), such as `{"date": {"x": -0.2, "size": 12, "bold": true}}`;
`""` is today's layout. A value out of bounds is refused with a sentence that
names the field, and nothing is saved.

**The amount in figures** has two boxes of its own. Some stock prints its
own "$" beside the amount box; **Leave the dollar sign off the amount**
(v2.32.0) prints the figures as "1,234.56" so the check does not show two.
**Fill the amount with asterisks** prints two asterisks in front of the
figures so nothing can be written ahead of them:
`$**1,234.56`, or `**1,234.56` with the dollar sign left off. Both are
off by default, so a check that prints right today prints the same after an
upgrade, whichever stock is chosen; turn them on to suit your stock. The
figures stay right-aligned, so the last figure ends where it always has and
the asterisks take room to its left; with the check on top, a payee's name
long enough to be cut before the amount is cut 0.2 in sooner to leave them
that room. With the check at the bottom and no address line under the
company's name, or one, the payee's line sits beside the amount box, and a
name long enough to reach it is cut with "…" just short of the box,
whatever the amount and either box; with both address lines the line is
below the box and a long name prints whole. A check prints as it did
before where the app cannot be sure the line is beside the box: a payee set
larger than 12 pt or moved part of the way off the box in the layout, a
payee set smaller than 7.5 pt with one address line (a long name that small
can still touch the bottom of the box), or a company name or address line
that might wrap or has letters the check's font does not have. Either box applies to the check
at the bottom and on top, to plain, pre-printed and blank stock, to every
print path and to the test check, saved or not. The amount in words, the
stubs, the vouchers and the MICR line print as they always have. The API
keeps them as
`check_amount_no_dollar_sign` and `check_amount_asterisk_fill`, `"true"` or
`"false"` on `PUT /api/settings`.

**Check position** (v2.31.9) says where the check sits on the sheet.
**Check at the bottom** (the default) prints two stubs and then the check,
as above. **Check on top** prints the check in the top third and two
vouchers below it, the way QuickBooks Desktop's standard voucher checks are
laid out, so that stock can be used with at most a nudge. On a check on top
the date is at the top right, the payee is on the next line with the amount
in numbers at the right edge, the amount in words is on the line below, and
the payee's address is under that at the left. Each voucher shows the payee
and the date on one line, then what the check paid (the bill, or the
account and description) with each amount, and at its foot the bank
account's name and the check's total. The stock (plain or values only) and
the nudges apply to the check either way; the nudges never move the stubs
or vouchers. The test check follows the position chosen in the form.

**The payee's address** (v2.31.9) prints on the check under the amount in
words, at the left, so the check can go out in a window envelope: the
payee's name and the vendor's street, city, state and ZIP code. It prints
for a bill payment, Pay Bills, the batch print, and a register check or
expense paid to a vendor; when the vendor has no address on file (or the
check has no vendor), no address prints and nothing else on the check
moves. The test check prints a made-up address so the block can be lined
up too.

### Blank check stock

**Print on blank check stock** (Settings → Payroll and checks → Check
Printing, off by default) prints the whole check onto stock that carries
nothing: the company's logo (when one is saved under Company Logo), name and
address at the top left, with the logo first and the name and address beside
it; the bank's name and city and state centered below them; the check number
at the top right with the fractional routing number under it; and the MICR
line along the bottom edge of the check. The labels, lines and borders print
as they do on plain stock, whatever the Check Stock choice says, and the
date, payee, amount, amount in words, payee's address, memo and signature
line print exactly where they do without it. It works with the check at the
bottom or on top, the nudges, and every print path: a bill payment, Pay
Bills, the batch print and a register check or expense.

Each bank account keeps its own details, under **Bank account details for
blank stock** in the same section: pick the account, then enter the bank's
name, its city and state, the 9-digit **routing number** (checked against
the ABA check digit), the **account number** (digits, with dashes where the
bank prints them, up to 17 characters) and, if your bank's checks show one,
the **fractional routing number** (like 70-1234/719). **Save bank account
details** saves them on their own, apart from the settings form. The
account number is stored encrypted and reads back as its last four; leave
the box empty to keep it. With blank stock on, a check on an account that
has no routing or account number is refused with a message saying where to
enter them, and nothing is numbered.

**The MICR line** follows the ANSI X9.100-160 layout: characters 1/8 inch
apart, their baseline 3/16 inch above the check's bottom edge, the fields
counted from the right edge. From left to right it carries the check number
between two On-Us symbols, the routing number between two Transit symbols,
and the account number followed by an On-Us symbol. The characters are the
E-13B set, drawn by SlowBooks, so no MICR font is needed.

**Encode the amount in the MICR line** (off by default) also prints the
amount, in cents, between two Amount symbols at the right end of the line.
That field is normally encoded by the bank where the check is deposited;
printing it yourself means the amount cannot be changed without it showing.

The blank check stock and the MICR toner are yours to buy. A bank's
equipment reads the MICR line magnetically, which works only when it is
printed with MICR toner; printed with ordinary toner it is readable by eye
and by camera but may be rejected by a reader-sorter. Ask your bank to test
a few checks before you rely on them. The test check on blank stock prints
a sample bank, routing number and account number, never a saved account's,
so it can be lined up without printing a check a bank would take
(`GET /api/checks/test-print?check_blank_stock=true&check_micr_amount=true`).

`GET /api/settings/check-bank-details/{account_id}` answers `bank_name`,
`bank_city_state`, `fractional_routing`, `routing_number`,
`account_number_last_four` and `has_account_number`; `PUT` takes any of the
first four and `account_number` (an empty one clears it); an unknown field
or a bad value is a 422.

### Pre-printed deposit slips

A deposit prints as SlowBooks' own slip on plain paper (the account, the
date, each payment with who, number, method and amount, the subtotals and
the total). A company whose bank gives it pre-printed deposit slips, with the
bank's labels, boxes and MICR line already on them, can print the deposit
onto those instead: Settings → Payroll and checks → Check Printing →
**Deposit slips** → **Deposit slip stock** → *Pre-printed deposit slips from
the bank*. A deposit's Print and Save PDF then lay only the figures, each in
its box, and print no labels, no logo, no MICR line and no routing or account
digits. *Plain paper* (the default) prints the slip exactly as before.

**The layout.** Measure your slip with a ruler, from its top-left corner as
it feeds into the printer, and type where each figure goes in the **Deposit
slip layout** table:

| Figure | Left is | Default left, top (in) |
|---|---|---|
| Date (MM/DD/YYYY) | where it starts | 1.00, 0.90 |
| Account (the bank account's name in SlowBooks) | where it starts | 1.00, 0.55 |
| Cash | where it ends | 7.90, 0.55 |
| Check number (first line) | where it starts | 4.90, 0.85 |
| Check amount (first line) | where it ends | 7.90, 0.85 |
| Checks subtotal | where it ends | 7.90, 2.90 |
| Total | where it ends | 7.90, 3.20 |

Left and top are inches from the slip's top-left corner (0 to 11, 0.01
steps); top is the top of the figure. Amounts are placed by where they end,
so the cents of every line sit in one column, and print without a dollar
sign (the slip's box carries its own). **Size** is in points (6 to 18; every
figure prints at 10 by default) and clearing **Print** leaves a figure off,
for a slip that already carries the account's name, say. **Check lines on
the slip** (1 to 30, default 8) and **Line spacing** (0.1 to 1 inch, default
0.25) say how many checks the slip lists and how far apart its lines are; the
check number and amount rows place the first line and the rest follow below
it. The defaults are a generic business slip at the top of the sheet: a
starting point, not any one bank's.

Every payment the deposit took that is not cash goes on a check line, with
its check number (or its reference when it has none); the cash prints as one
amount, the checks subtotal is the sum of the check lines, and the total is
the deposit's amount. Checks past the slip's lines continue on another page
at the same lines, with the date and account, for the back of the slip or a
second slip; the subtotal (of every check) and the total print on the first
page. The deposit's other lines (money never invoiced, #792) print with its
payments, after them, the same way (#883): a cash line adds to the cash, and
any other line goes on a check line, with its check number when it has one; a
deposit of other lines alone prints the same way, and the slip's figures
always add up to the deposit's total. A void deposit prints its date, its
account and VOID in the total's box, and no figures. A deposit with a fee
taken off (#1689) prints on SlowBooks Pro's plain slip even with this stock
chosen: the bank's slip has no place for a fee, so its figures would not add
up to the total.

A **left/right** and an **up/down nudge** (−0.5 to +0.5 inch, 0.01 steps; a
positive nudge moves right and down) shift every figure together, for a
printer that feeds a little off. **Print a test slip** opens a sample deposit
(two checks, 1001 for 1,234.56 and 1002 for 250.00, and 75.00 cash on
"Sample Checking", dated today) laid out for pre-printed slips with the
layout and nudges as they stand in the form, saved or not; print it on plain
paper and hold it against a slip, or print it on a spare slip. **Reset deposit
slip layout to defaults** puts every figure back. Save Settings saves the
stock, the nudges and the layout, an administrator's change like the rest of
the settings; anyone who prints deposits can print the test slip.

**An office copy on the same sheet.** Some slips carry the office copy beside
or below the bank's copy on the same sheet, with its own boxes. Tick **Print
an office copy** (off by default) and every figure prints a second time, the
whole set moved right by **Office copy left/right offset** and down by
**Office copy up/down offset** (inches, −11 to 11, 0.01 steps; a negative
offset moves it left or up). The defaults, 0 and 3.5, put the copy one
generic slip's height below. The copy's figures are the same, at the same
sizes and with the same figures left off; the nudges move both copies, and a
deposit that runs onto more pages prints the office copy on each. Anything
the offset pushes past the sheet's edge is cut there. Plain paper never
prints an office copy.

**The layout as a file.** **Save layout to a file** saves the layout, the
office copy and the nudges as they stand in the form, saved or not, as
`Deposit slip layout.json`, to keep, to set up another company with, or to
put back after a reset; anyone who prints deposits can save one. **Load a
layout file** (an administrator's) reads one back into the boxes, checked
the way Save Settings checks them: a file larger than 16 KB, one that is not
a layout file, one with a key the format does not have (or a key given
twice), and one holding a value out of bounds are each refused with a
sentence saying why, and nothing changes. A loaded layout takes effect when
the settings are saved, so print a test slip first.

**The format, for making your own.** Through the API the layout is the
setting `deposit_slip_layout`: JSON keyed by figure (`date`, `account`,
`cash`, `check_number`, `check_amount`, `checks_subtotal`, `total`), each
holding only what differs from the defaults above — `x` and `y` (inches),
`size` (points) and `show` (`false` leaves it off) — plus `check_lines` with
`count` and `spacing`:

```json
{
  "date": {"x": 1.25, "y": 0.9},
  "account": {"show": false},
  "total": {"x": 7.5, "size": 12},
  "check_lines": {"count": 6, "spacing": 0.3}
}
```

`office_copy` (#1010) holds `show` (`true` prints the office copy; off by
default), `x` and `y` (the copy's offset in inches, −11 to 11, defaults 0
and 3.5): `{"office_copy": {"show": true, "y": 4}}`.

`""` (the default) is the defaults. `PUT /api/settings` with
`deposit_slip_stock` (`plain` | `preprinted`), `deposit_slip_layout` (the
object or its JSON text), `deposit_slip_nudge_x_in` and
`deposit_slip_nudge_y_in` saves them; a value out of bounds is refused with a
sentence naming the figure, and nothing is saved. `GET
/api/deposits/test-slip?deposit_slip_layout=&deposit_slip_nudge_x_in=&deposit_slip_nudge_y_in=`
(each optional) answers the test slip, and a deposit's own
`GET /api/deposits/{id}/pdf` and `/print-preview` print by the layout when
the stock is pre-printed.

The layout file is JSON with exactly these keys: `format` (always `"SlowBooks
Pro deposit slip layout"`), `version` (`1`), `layout` (the setting's object:
every figure written out, or only what differs from the defaults) and,
optionally, `nudge_x_in` and `nudge_y_in` (left out, 0):

```json
{
  "format": "SlowBooks Pro deposit slip layout",
  "version": 1,
  "layout": {"date": {"x": 1.25}, "office_copy": {"show": true, "y": 4}},
  "nudge_x_in": 0.05,
  "nudge_y_in": 0
}
```

`GET /api/settings/deposit-slip-layout-file?deposit_slip_layout=&deposit_slip_nudge_x_in=&deposit_slip_nudge_y_in=`
(each optional, checked as saving would; left out, the saved setting) answers
the file. `POST /api/settings/deposit-slip-layout-file` with the file as
`file` (multipart) answers `deposit_slip_layout`, `deposit_slip_nudge_x_in`
and `deposit_slip_nudge_y_in` as `PUT /api/settings` would store them, and
stores nothing; a file it will not read is a 422 whose `detail` starts "This
file was not loaded:" and says why. Loading is an administrator's, as the
settings are.

## Transfers

**New Transfer** on the Bank Accounts page or a register: date, amount, from,
to, and a class (v2.31.4), carried on both lines and shown in the list that
**Transfer History…** on the Bank Accounts page opens.
DR to / CR from. Paying a card is a transfer from the bank to the card.
`POST /api/transfers` (`class_id`), `GET /api/transfers`,
`POST /api/transfers/{id}/void`. A register entry whose category is a bank
or card account posts as a transfer and keeps its class and job.

## Bank feeds and file imports: the review queue

A statement line arriving by a bank feed (LedgerSync,
[setup-ledgersync.md](setup-ledgersync.md), SimpleFIN, [setup-bank-feeds.md](setup-bank-feeds.md),
or Mercury, [setup-mercury.md](setup-mercury.md)), or an OFX/QFX/QBO or CSV
import. A feed's **Imports into** list offers every bank and card account in
the chart, and picking one makes the feed for it (2.31.1). CSV
files: the Bank of America, Chase and PayPal layouts, or any file whose
header names a date, a description (or payee / memo) and either one signed
amount or money-out / money-in columns. For a file whose header says none
of that, the import dialog shows its columns and a few rows and asks which
is which (and the date format); the answer travels with the preview and the
import as a `mapping` form field (JSON: column indexes for `date`,
`description`, `payee`, `amount` or `debit`/`credit`, `check_number`, plus
`date_format` and `has_header`).

Apart from the bank account you import into, linked to its ledger account,
nothing has to exist first: no vendors, no expense accounts. The import
needs the bank account (any other is a 404), and adding a line from the
review queue needs it linked to its ledger account (a 400, "Link this feed
to a ledger account first"). The payee on a line is free text until it is
matched or a rule names a vendor, and a line with no category arrives
uncategorised and is categorised in the review queue.

1. **Duplicates are skipped** (bank transaction id / FITID, or a
   content-derived id for CSV).
2. **Bank rules suggest a category** for lines whose payee (or description) matches a rule,
   and a rule can carry a vendor, a class and a job (v2.31.4), which the
   line comes in with unless the row names its own. A rule that sets a job
   can also set a **Cost Code** and, in construction mode, a **Cost Type**
   (#1501; the boxes show beside its Job once the company has cost codes,
   while a job is chosen), which a line comes in with when it goes on the
   rule's job: a job picked on the row instead takes none of them, and a
   cost code or type picked on the row wins over the rule's. A rule's cost
   code or type with no job, a code not on the chart or a type the company
   does not have is refused when the rule is saved (422); taking the rule
   off its job takes them off too, and a cost code a rule names cannot be
   deleted (mark it inactive, or change the rule).
   Rules never post. A rule can also ask for an amount: the form's
   **Amount from** and **Amount to** (`amount_min`, `amount_max`), each
   included, either left blank for no limit that way and the same figure in
   both for that amount exactly, and **Direction** (`amount_direction`:
   Money out `out`, Money in `in`, or blank for either). The amount is
   compared without its sign, to the cent, and the rule matches only when
   its pattern and its amount both do; a line with no amount matches no
   rule that asks for one. A negative figure, one finer than a cent, a
   direction other than in or out, and an Amount from above the Amount to
   are refused with a sentence (422) when the rule is saved. Give a rule
   with an amount a priority at or above the same merchant's rule without
   one. A rule can also read the line's **description**, the text the bank
   prints beside the payee (a meter number, a service address): under
   **Look for**, the **Description** box offers **AND description** (both
   must match) or **OR description** (either may), with a description
   pattern and its own match type, where **any** is the payee alone (`description_join` `none`, `and` or
   `or`; `description_pattern`; `description_rule_type` `contains`,
   `starts_with` or `exact`). With the description joined the payee
   pattern may be left blank, and the description pattern needs text;
   an amount still has to match whichever patterns do. A city that bills
   several meters under one payee is told apart this way. The Bank Rules
   list shows each rule's patterns under **Look For**, and **Rule…** names
   a new rule by the line's whole description. The vendor form's
   bank-feed rule is the vendor's rule without an amount or a description
   pattern; a rule with either for the same vendor is left as it is.

   **A rule run never replaces a category you picked** (#1578). Each line
   remembers whether its category came from a rule. A run of the rules
   (**Apply Rules Now** on Banking > Bank Rules, the run after a rule is
   saved from **Rule…**, and the one after every import and sync) fills a
   line that has no category, and keeps a category a rule set in step with
   the rules as they are now; a category picked in the line's list stays as
   picked. To let the rules decide a line you picked, clear its category
   and run them. **Deleting or changing a rule takes back the categories it
   set** on lines still waiting in To Review. Deleted, its lines lose the
   category it set, and another rule that matches them fills them again.
   Edited, the lines it no longer matches lose the category and the ones it
   now matches that have no category get it. Turned off (Active: No), it
   matches nothing, as if deleted. Lines already added to the books keep
   their category. **Apply Rules Now** says on how many lines the category
   changed. Over the API a line's `category_rule_id` names the rule that
   set its category (null for one picked by hand), and `DELETE
   /api/bank-rules/{id}` answers with `lines_changed`.

   **Where a run reaches** (#1577). A rule names no account: one rule for
   a vendor files that vendor's lines in every bank and card account. A
   run, though, follows where you are. **Apply rules** on an account's To
   Review runs the rules on that account's lines only, and saving a rule
   from **Rule…** on a statement line runs them on that line's account
   only. **Apply Rules Now** on Banking > Bank Rules runs them on every
   bank and card account and says how many lines changed in each ("Categories
   changed on 7 lines: 4 in Checking, 3 in Visa."), or that no categories
   changed. An import or sync runs them on the account it imports into.
   Over the API, `POST /api/bank-rules/apply?bank_account_id=` runs on one
   bank or card account (left out, on all of them) and answers with
   `matched`, `total_unmatched` and `accounts` (`[{bank_account_id, name,
   changed}]`).
3. **Auto-match**: the line looks for the one ledger line on the account with
   its amount on its side within ±5 days; a check number narrows to entries
   carrying it as reference. Exactly one nearest candidate → linked and the
   ledger line is cleared. Two equal candidates → the line waits. The check
   number comes from a CSV's Check # column, from an OFX/QFX/QBO file's
   `<CHECKNUM>`, or from a feed that gives one.
4. Everything else is **To review** on the account. Beside the category a
   row takes a **Class** (once the company has a class of its own), a
   **Job** (once it has a job) and a **Name**: a vendor for money out, a
   customer for money in (v2.31.4); left blank, the line posts as before,
   and a bank rule's class and job fill in where the row names none. While
   the row's Job holds a job, a **Cost Code** (once the company has cost
   codes) and, in construction mode, a **Cost Type** show under it (#1501),
   kept on the line like its other picks (`PATCH
   /api/banking/transactions/{id} {cost_code_id, cost_type}`, checked as an
   entry's are against the row's job, else its rule's; the row's job taken
   off with no rule's job behind it takes them off) and posted with it. A
   kept cost code deleted since, or kept with no job left, is passed over
   when the line is added, as a kept job that is gone is.
   - **Add** — posts it as a register entry with the category (a bank or card
     category → a transfer; a positive card line with the paying bank as
     category is a card payment), the class, job and name, and links it
     (`POST …/transactions/{id}/add {category_account_id, class_id, job_id,
     vendor_id | payee, customer_id, cost_code_id?, cost_type?}`; a class or
     job must exist; a cost code or cost type, #1501, needs the job the entry
     ends up on, the one named, picked or given by the rule).
   - **Match** — pick from the ledger lines within 30 days with that amount.
   - **Exclude** — drop it (Restore brings it back).
   - **Add all categorised** — adds every line that carries a category and
     reports what it skipped (a closed period, for instance). A category
     picked in a line's list is saved on the line as it is picked
     (`PATCH /api/banking/transactions/{id} {category_account_id}`), so
     Add all posts it and a reload keeps it; the rows' class, job and name
     picks go with the call (`POST …/feed/add-all {lines: [{id, class_id,
     job_id, vendor_id, customer_id, payee, cost_code_id, cost_type}]}`); a
     line whose cost code or type cannot post (no job) is reported, not
     added.
   - **Find matches** — re-runs auto-match for the feed.
   - **Apply rules** — runs the bank rules on this account's lines
     waiting in To Review: a line with no category is filled, a category a
     rule set follows the rules, and a category you picked stays. Not
     offered to a read-only or accountant sign-in.
   - **Rule…** — makes a bank rule from the line, for the next one like it.
     The rule form opens with the line's payee as the pattern and its
     category, class, job and name filled in. When the line's Name is a
     vendor, the Vendor box picks that vendor; when it is a name that is no
     vendor's yet, the Vendor box opens on **+ New Vendor** with the name
     filled in, so creating the rule adds the vendor too (v2.32.0). The
     vendor is added first; a name close to an active vendor's uses that
     vendor instead, as a bill's quick add does. If the vendor cannot be
     added, the rule is not saved and the message says why; if the rule is
     refused after the vendor was added, the message says so and the form
     keeps the new vendor picked. The line stays in To review with the
     vendor as its Name, and the lines the rule matches show it. **+ New
     Vendor** is in the Vendor box on Banking > Bank Rules too, and is not
     offered to a read-only or accountant sign-in. A name typed in the
     Vendor box that matches no vendor does not add one on its own: choose
     **+ New Vendor** for that.
   - **Match** → **Receive payment…** — posts a customer payment for a money-in
     line and applies it to their open invoices (#1056). When a card processor
     kept a fee out of the deposit (#1689), enter it as **Processing fee taken
     out**: the payment is the line plus the fee, so a $97 line with a $3 fee
     pays a $100 invoice in full, and the fee goes to **Merchant Account
     Fees**, or the expense account you choose. For several payments that
     arrived as one net deposit, use Make Deposits and its **Less a fee**,
     then match the line to the deposit.
   - **Payout…** — on a Stripe, PayPal or Square payout, when payments post
     to a clearing account: posts the payout against it, fee and all
     ([setup-stripe.md](setup-stripe.md), "How it posts").

`GET /api/banking/transactions?bank_account_id=&status=unmatched`;
`/transactions/{id}/candidates`, `match {line_id}`, `receive-payment
{customer_id, allocations, class_id?, memo?, fee_amount?, fee_account_id?}`, `unmatch`, `add
{category_account_id?…}`, `exclude`, `restore`;
`/accounts/{feed}/feed/add-all`, `/feed/auto-match`.

Voiding a posting that a statement line is linked to sends the line back to
the queue.

## Reconciliation

Bank Accounts → an account → **Reconcile**: statement date and ending balance (for
a card, the amount owed). The session lists the ledger lines on the account
up to that date that no completed reconciliation holds; matched statement
lines arrive ticked; **Mark all**, **Clear all** and **Mark through that
date** tick in bulk. The list is in date order; click **Date**, **Payee /
Description**, **Ref #** or **Amount** to sort it by that column, and again
to reverse it. Ref # sorts check numbers as numbers (check 998 before check
1002), other references after them as text, and lines with none last. The
order holds while you tick lines, mark them all, show only the lines through
a date or change the statement, and the page stays where you were; it is
remembered for the account on this computer. **Beginning balance** is the prior completed statement's
balance; **difference** = statement − (beginning + cleared). Finish when the
difference is zero: the cleared lines are stamped with the reconciliation
and locked. **Abandon** drops the session and keeps the ticks. One open
reconciliation per account. **A completed reconciliation is final**: it
cannot be reopened or undone, and the entries it holds keep their amount and
date (correct a mistake with a new entry; a QuickBooks import's partial entry
held by one is left in place and its difference cleared by journal entry).

`POST /api/banking/reconciliations {account_id, statement_date,
statement_balance}` (409 with `existing_id` when one is open), `GET
/{id}/transactions`, `POST /{id}/toggle/{line_id}`, `POST /{id}/complete`,
`DELETE /{id}`. `PUT /{id} {statement_balance?, statement_date?}` corrects
the statement while the reconciliation is in progress (the screen's
**Change…** button): the ticks stay and the difference is refigured; a date
moved earlier leaves the lines after it off the session, ticks kept. Those
lines won't be stamped when you finish and carry to the next reconciliation
still ticked, so the change response and the reconcile screen count them —
only the ticks the earlier move left behind, not a deposit a bank-feed match
or a register clear cleared after a date that never moved.

A statement date on or before the last completed one is refused. Finish
names the difference when it isn't $0.00. A completed reconciliation keeps
a report — beginning and ending balances, the items it cleared, what was
still outstanding on the statement date, the register balance then — on
screen (register → **Reconciliations…**) and as a PDF: `GET /{id}/report`,
`GET /{id}/pdf`.

## Upgrading from 2.9 and earlier

- The old register kept its own balance. It is **not posted for you**; the
  Bank Accounts page shows it once per feed with **Post as opening balance**
  (as of a date you pick, against 3900) or **Dismiss** (if the ledger already
  carries it through Opening Balances or journal entries).
- A feed that was never linked to a ledger account gets a bank account
  created and linked (named after the feed, next free 10x0 number).
- Rows ticked in the old side-ledger reconciliations are **excluded** from
  the review queue; Restore brings one back. Old reconciliations stay in the
  history.
- Old register rows that were never posted are statement lines now: review
  them like an import.
- API: `POST /api/banking/accounts` needs `account_id` and takes
  `opening_balance` (the old `balance` field is refused); `POST
  /api/banking/transactions` needs `category_account_id` and returns the
  journal entry; `GET /api/banking/transactions` lists statement lines only.

### Evidence-assisted matching and exception review (#1780)

In the statement review queue, select **Match → Evidence-assisted
suggestions**. This is optional, local and works offline, without an AI
provider. Exact amounts and the correct debit/credit side are mandatory.
A versioned 0–100 heuristic ranks eligible existing postings by date,
reference/check number, normalized payee and earlier linked statement rows
within the previous year (at most 1,000 rows). It is a ranking, not a
statistical probability; multiple candidates must be inspected. A conflicting
reference lowers the score even if the amount is exact.

The matching panel links available image attachments on the posting or its
associated payment document. These are ordinary existing company attachments,
not OCR-verified check data; a receipt image does not prove a check matches.
The panel does not copy image bytes into the audit log or send them to any
external provider. Legacy shared-folder files and HR attachments are omitted.
Use the existing document's Attachments panel to add a photograph or scan.

**Approve match** records an ordinary manual feed match to an existing
ledger line and marks it cleared; it does not post a new journal entry.
**Record rejection** records the review without changing the posting. Both
record the candidate ID, score, reasons, image attachment IDs (not contents),
decision, time and actor in the existing Audit Log. Repeated identical
decisions do not add new decisions. The server refreshes the statement and
ledger candidate under locks and rechecks the amount, account, cleared
period, void state and allocation before approval. The ordinary manual
matching dialog remains available. Do not use a score as a substitute for
looking at the actual statement and checks.

Possible grouped matches are shown separately: the bounded search considers
two or three same-direction lines in a five-day window on either side
(exact sums; at most 24 candidates per pool, 10 results). A truncated search
is marked. **They are advisory only**: the existing bank statement schema
has one ledger-line link per row; durable multi-line allocation, unmatching,
void/replacement handling and provenance for groups need a follow-up.
Use existing grouped deposit/payment or manual reconciliation workflows as
appropriate; do not post a duplicate entry solely to resolve a suggestion.

**Reconcile → Review exceptions** shows the authoritative statement and
register balances, cleared-line progress, age and amount of outstanding
ledger lines, same-day/same-amount/same-payee/reference possible duplicates
in unmatched statement rows, and reference-bearing ledger lines without
linked images. This is a live review, not an immutable statement snapshot.
A duplicate or missing-image flag is for investigation, not a factual error.
Lists display the first 200 items; counts include the entire scope.
The original reconciliation must still balance to zero before completing
and completed reconciliations cannot be reopened. The reconciliation report
and the Accountant's Package now include outstanding item counts by age.

#### REST API (existing company-scoped authentication)

- `GET /api/banking/transactions/{id}/assisted-matches?days=30`
  (also 90, 365 or all): candidate IDs, score and reasons, ambiguity,
  truncation, previous decision and advisory groups. At most 100 single-line
  candidates; no ledger writes.
- `POST /api/banking/transactions/{id}/assisted-decision` with
  `{"line_id":42,"decision":"approve","days":"30"}` (or reject): requires
  an administrator or bookkeeper signed in with a session, not an API
  token. Approval of a stale, conflicting or out-of-scope match is refused.
- `GET /api/banking/reconciliations/{id}/exceptions`: live summary for
  an open reconciliation. Money fields are returned as exact decimal strings.

Use existing company-scoped, read-only API tokens for an optional external
assistant. The new read endpoints never supply image attachment IDs or
image-availability counts to API tokens. No third-party service is called by
SlowBooks. Existing token permissions for other endpoints are unchanged.
The feature does not depend on #1764, #1765 or #1773 being merged; those
features can consume or augment the review results independently.
