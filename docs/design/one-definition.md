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
| `sbp_customer_balance` | `customer_id` | Open invoices, less credits left, less unapplied payments, plus journal lines on Accounts Receivable naming the customer: `balance` |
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

## Stage two, still to come

`balance_due`, `amount_paid`, `status`, what is left
of a credit, `accounts.balance` and an item's quantity stay as columns, for
the lists that filter and sort on them, and triggers on the rows they depend
on set them from the views. The places in Python that write them today go
away. To be settled there:

- the restore check (`backup_files.inspect`) refuses a file holding a trigger
  and has to accept these, by name and by text;
- a migration that rebuilds a table drops its triggers, so they are installed
  and set aside where the views are;
- an item's average cost is a running figure that depends on the order of its
  movements, not a sum.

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
| `sbp_cash_unapplied` | Money received or paid on no document yet |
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
as information, for someone comparing with an older report. A later release can
delete exactly these: lines with `basis = 'cash'` whose entry's source type is
in `CASH_DERIVED_SOURCES` and whose `cash_lines_filed` is empty.
