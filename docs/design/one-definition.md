# One definition per figure (#1843)

What a customer owes used to be worked out three ways: the customer page
added up the balance stored on each invoice, the A/R Aging started from the
same stored balances and put back what came later, and the statement added up
the documents and what was applied to them. While the app wrote every row the
three agreed. A row written by anything else (a script, an import, an older
version) could leave them apart, and one kind of row, a journal line on
Accounts Receivable naming a customer, was on two of them and missing from
the third.

A figure that can be worked out from other rows now has one definition, in
the database, and everything that shows it reads that.

## The definitions

They are views, in `app/db_definitions.py`. These read the accrual
ledger (the cash basis has its own, below), leave voided documents out and are in home currency unless the column
says otherwise. Each has one row per record, keyed by its id.

| View | Key | What it says |
|---|---|---|
| `sbp_invoice_settlement` | `invoice_id` | Total, retainage held and released, payments applied, payments the bank returned, credits applied, `amount_paid`, `balance_due` in the invoice's currency and `home_balance_due` |
| `sbp_bill_settlement` | `bill_id` | The same for a bill. A release bill's total is the retainage it releases, so nothing is added for it; a draft is not owed |
| `sbp_credit_memo_remaining` | `credit_memo_id` | Total, applied, refunded, `balance_remaining` |
| `sbp_vendor_credit_remaining` | `vendor_credit_id` | Total, applied, `balance_remaining` |
| `sbp_payment_remaining` | `payment_id` | Amount, applied, refunded, `unapplied` and `home_unapplied` |
| `sbp_bill_payment_remaining` | `bill_payment_id` | The same for a bill payment |
| `sbp_receivable_line` | `transaction_line_id` | A standing journal line on Accounts Receivable that names a customer: `amount`, what standing payments applied to it (#1288), `remaining` |
| `sbp_payable_line` | `transaction_line_id` | The same on Accounts Payable, for a vendor |
| `sbp_customer_balance` | `customer_id` | Open invoices, less credits left, less unapplied payments, plus what remains of the journal lines on Accounts Receivable naming the customer: `balance` |
| `sbp_vendor_balance` | `vendor_id` | The same on Accounts Payable |
| `sbp_account_balance` | `account_id` | Debits, credits and `balance`, on the account's normal side |
| `sbp_item_on_hand` | `item_id` | The sum of the item's movements |

The SQL is written once and works on SQLite and PostgreSQL; only the rounding
of a converted amount and a few casts differ. These have no window functions
and no common table expressions; the cash basis needs both.
Each figure is a subquery by id: reading one row reads that record's rows and
no others, given the indexes migration `b1843d0c5a71` adds.

PostgreSQL's just-in-time compiler takes seconds over a query of this shape
and saves nothing. `db_definitions.before_reading(db)` turns it off for the
transaction; call it before reading a view.

## Installing them

They are not part of the migration history. A migration that rebuilds a table
would have to know about every view that reads it, so `migrations/env.py`
drops them before it changes a schema and installs them after it reaches the
newest one. They are also installed:

- after `create_all`, which runs when the app starts and when a Server
  Edition server opens another company;
- after a backup is restored.

`install()` compares what is there with what it would write and does nothing
when they match. To change a definition, change its SQL; the next start
replaces it.

## Who reads them

- `contact_balances`: the customer and vendor lists and pages, the CSV
  exports, the assistant.
- `open_balances`: the agings, and any balance on a past day. It starts from
  the views and puts back what is dated after the day asked for.
- `stored_figures`: every stored figure beside its definition, for Books Check.

The statement is a list of documents, not one figure, so it still adds them
up (`statement_activity`). Books Check holds every customer's last line to
`sbp_customer_balance`.

A balance counts every document whatever its date. The agings and a statement
count those dated by their day. When something is dated ahead, the customer's
and the vendor's page say both.

## Stage two: the database keeps the stored figures

`amount_paid`, `balance_due`, what is applied and left of a credit,
`accounts.balance` and an item's quantity on hand stay as columns, for the
lists that filter and sort on them. No Python works them out. Triggers
(`app/db_triggers.py`) do, in the statement that changed a row they depend
on, whoever wrote it.

Each trigger is described once and written out for SQLite and for
PostgreSQL. There are two kinds.

**Set from the view.** A document's figures are set from its row of the view.

| When this changes | these are set |
|---|---|
| an invoice's or a bill's total, retainage, void or draft state, or a stored figure itself | that document |
| a credit memo's or a vendor credit's total, void state or stored figure | that credit |
| `payment_allocations`, `bill_payment_allocations` | the document paid (both, when one is moved) |
| `credit_applications`, `vendor_credit_applications` | the document and the credit |
| a payment's or a bill payment's `is_voided` | every document it paid |
| a credit voided or brought back; a document voided or brought back | what it was applied to; what was applied to it |
| the entry of a returned check, of a refund, or of either's void | the invoices it paid; the credit memo |
| the money line of a refund's entry | the credit memo |
| an account added, or its type changed | that account's balance |

Only a row that differs is written, so a trigger that fires on its own write
finds nothing to do and stops.

**Moved by the row.** A ledger line moves its account's balance, and a
movement its item's quantity, by what the row adds. Their views add up every
line of the account, so setting them from the view on each line would make an
import's cost grow with the square of its length. Books Check holds both to
their views, and `rebuild_stored_balances` sets the accounts to theirs at
every start. PostgreSQL does this once per statement, with the accounts
locked in the order of their ids, so two postings cannot wait for each other.
A cash-basis line moves nothing.

Two figures differ from their view on purpose: a draft bill owes nothing, and
its stored balance says what it will come to; a void credit's applied amount
is 0.

### Status

Paid and partial are what the money says, so the trigger that moves the
figures moves the status with them: nothing left is `PAID` (a credit
`APPLIED`), something paid is `PARTIAL`, and a document that was one of those
and has nothing paid on it is `SENT` (a bill `UNPAID`, a credit `ISSUED`).
`VOID` is never changed, a draft bill stays a draft, and a new row keeps the
status it was given. Python still decides draft, sent and void, the status a
document opens with, and the status an edit ends on, which it reads off the
figures.

### In Python

Change the rows, then ask:

```python
db.add(PaymentAllocation(...))
settled(db, invoice)        # stored_figures: flush, and read the figures back
if invoice.balance_due < 0: ...
```

`settled` also writes what moved to the audit log, since no flush carries it.
A new document reads its figures back as it is inserted
(`db_triggers.read_back`), so none is passed when one is made. `posted(db,
account_ids)` is the same for accounts, and `create_journal_entry` calls it.
`align(db, Model)` brings a whole table to its definition in one statement,
for books written without the triggers.

**What stayed in Python:** an item's average cost, and the running quantity
and average on each movement. They depend on the order of the movements, not
on their sum.

### Installing them

The installer above puts them in after the views and takes them out first, by
the same comparison. A migration that rebuilds a table loses its triggers
with it; they are back with the views when the schema is at its newest.

To add a table to a view a stored figure comes from, add a rule for it:
`test_every_table_a_definition_reads_has_its_triggers` names it until then.

### Books an older version wrote

The triggers act on the rows touched from then on, so what an older version
left out of step is set once (`app/services/realign.py`): every figure and
status in the table above, every account's balance, and the count of every item
whose stock is tracked. The ledger, the payments and the movements are read and
not written, in an open period and in a closed one.

- **Where it runs.** It is a start-up job (`company_startup.PASSES`), before
  the others that touch balances, so each company gets it when it is first
  opened, and a restore runs it on the books it put in place. It cannot be a
  migration: the views are out of the way while a schema changes and come back
  when it is at its newest.
- **Once.** A row in the books' own settings, `stored_figures_aligned`, says
  that it ran. It is claimed first and written with the changes in one
  transaction: a failure leaves the books as they were, is named in the log and
  is tried again at the next start, and a second server waits and finds it
  done. A backup from before it has no such row and gets it again.
- **What counts as off.** What `db_triggers.settle(..., whole=True)` would
  write. Unlike a trigger it looks at the status too: an invoice stored as paid
  with its whole balance still due is off, though its amounts agree. A draft
  with nothing paid on it stays a draft.
- **On record.** Each row that moved is an audit-log entry with the old and new
  figures, by the system, from `update:<version>`. Books Check reads its list
  from those entries: documents stored as paid with nothing paid or credited on
  them, then the rest. An empty amount that became 0.00 reads the same, so it is
  in the audit log and not on the list.
- **Said once.** An administrator sees a notice until they open the list or
  dismiss it. Books where nothing moved get no notice and no list.

A document stored as paid with no payment gets no rule of its own: its
definition says it is owed. The QuickBooks Online connector that 2.23.2 removed
took an invoice's paid amount from QuickBooks Online and its payments in a
separate step, so an invoice whose payment did not come across was left so.

An item made with a starting quantity before 2.27.0 has no movement for it, so
its count is higher than its movements come to. The count is the one that is
right, and since 2.34.1 it stays: the difference is recorded as one stock
movement (source `starting_quantity`) at the item's average cost, with no
journal entry, so neither the average nor the ledger moves, and Books Check
lists the items. 2.34.0 lowered the count instead and said to enter the stock
with Adjust Quantity, which posts its value a second time where the books
already carried it. Books that 2.34.0 opened get each lowered count back once
(`realign.put_back_lowered_counts`, the start-up job after this one), by the
same kind of movement; an item adjusted since, or no longer tracked, is left
as it is and Books Check says how many.

Accounts are also brought to their definition at every start, as before.

A build from before the triggers must not write to books that have them: it
would add each line to an account the database has added it to already. The
schema's revision stops it, as it stops any newer company file. Two builds
that share a revision and differ in this must not share books.

### Restoring and opening a file

A trigger in a file runs when the app writes to it, and a backup can come from
anywhere. A trigger's name proves nothing about what it does.

- `backup_files.inspect` refuses a file with a trigger that is not named as
  ours are, or with a table or an index that is.
- A restore compares the file's `sbp_` views and triggers with this build's,
  text for text. Any difference and they are all taken out of a staged copy,
  so they never reach the company's file. This build's go in before anything
  else is written; a restore that cannot put them in puts the books back.
- Opening a backup as a new company, and every open by the desktop app, runs
  `migrations/env.py`, which takes them out first and puts this build's in.
- A server's start and each company it serves compare and replace them before
  the first start-up job.
- PostgreSQL compares by a comment, which a dump carries too, so after a
  restore they are made again whatever it says.

## Stage three: the cash basis (built)

Accrual and cash are two readings of the same entries. A payment used to
write, into its own entry, what it recognized on the cash basis; an edit of
the invoice wrote it again, a void copied it, an import and every start caught
up what had none. All of that is gone. `sbp_cash_ledger` works the cash basis
out from the documents and what settled them, and no cash line is written for
a document any more, except as a closed period's record (below).

### The views

| View | What it says |
|---|---|
| `sbp_cash_settlement` | What settled each invoice and bill, entry by entry: payments, returned payments (negative), early-payment discounts |
| `sbp_cash_unapplied` | Money received or paid on no document yet. Money applied to a journal line (#1288) is not here when its entry posts an account besides Accounts Receivable and Payable on both bases: the entry counts on its own date. When it does not (a balance moved between names, an opening balance on the accrual basis only) the money is still here |
| `sbp_cash_release` | Whose held retainage each release gives back |
| `sbp_cash_own_line`, `sbp_cash_document_line` | What a document has to recognize, line by line |
| `sbp_cash_recognized` | What each settlement recognized, line by line |
| `sbp_cash_ledger` | The reading: the columns of `transaction_lines` |

By any day the cash basis has recognized, of a document, its lines prorated to
all that has settled it by then, in whole cents, the odd cent on the largest
share. A settlement recognizes that less what stood before it, in the order
(date, entry). So the shares of a document always add up to what was applied,
and a document settled in full reads the same on both bases to the cent.

`sbp_cash_ledger` is that, plus every line that counts on both bases, plus the
cash lines of entries a person made for the cash basis only. The two kinds of
cash line are told apart by the entry: `CASH_DERIVED_SOURCES` are the entries
of payments, refunds, returns and discounts and their voids. A cash line in
one of those came from an older version. A cash line in any other entry was
typed, is the only record of itself, and is read as it stands.

It needs window functions, recursive and materialized common table expressions
and JSON: **SQLite 3.38** (February 2022) or later, or PostgreSQL 12.

### Reading it

A report asks for a basis with `cash_basis.reading(basis)`, as before. For
`cash`, `app/cash_reading.py` puts the reading in the place of
`transaction_lines` in the statement, whoever wrote the statement; that is the
only place that does.

Working out a book of 45,000 invoices takes two to four seconds, and a report
asks more than once. So the first question of a transaction keeps the answer in
a temporary table of its connection, and the rest read that. Any write, commit
or rollback lets go of it. It is a copy for as long as one report takes, not a
second set of figures: nothing has to be kept in step with it. If that is too
slow for the largest books, the next step is a table kept by stage two's
triggers, document by document.

### A closed period stays as it was filed

On and before the closing date, an entry reads the cash lines on file for it,
exactly as they are (`app/services/cash_filing.py`).
`transactions.cash_lines_filed` marks such an entry with the closing date it
was filed under. Every entry not marked is worked out.

- **An upgraded file** with a closing date: the migration marks the entries in
  the closed period that have cash lines. Those lines are what its reports
  showed.
- **The closing date is set or moved later:** the days it newly covers are
  filed once, as they read at that moment. Days already filed are not touched.
- **It is moved earlier or cleared:** the days it opens are worked out again.
  Their lines stay on file, unread. Closing them again files them as they read
  then; lines that replaces go to the audit log.
- **A payment after the close on an invoice from before it** is worked out. It
  takes the running total less what the filed entries recognized of that
  invoice, so an invoice changed since the close is brought right by its next
  settlement, on an open day.
- **An entry posted into a closed period** under the password or the warning is
  filed as it is posted. A void of a filed entry takes that entry's lines back
  as they stand.

Three things about this cannot be exact. A prepayment filed as Unapplied Cash
Payment Income and applied after the close stays there in the closed year, and
the invoice's income is not recognized: applying posts no entry, so there is no
open day to put it on. Filed lines that name no document (some
early 2.30 files) are not counted in the running total, so the next settlement may round
a cent differently. And an invoice changed after the close with nothing left
to settle has no later entry to bring it right, so its filed income stands.

### What is left on file

Cash lines older versions wrote are not deleted. Outside a closed period
nothing reads them. Books Check names the entries they say something else for,
as information, for someone comparing with an older report. They are kept for
good (the owner's decision, 2026-12-27): they are the only record of what an
older version reported, they cost a little space, and deleting them cannot be
undone. They are the lines with `basis = 'cash'` whose entry's source type is in
`CASH_DERIVED_SOURCES` and whose `cash_lines_filed` is empty.
