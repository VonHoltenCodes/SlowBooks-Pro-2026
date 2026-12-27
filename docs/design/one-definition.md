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

They are views, in `app/db_definitions.py`. All of them read the accrual
ledger, leave voided documents out and are in home currency unless the column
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
of a converted amount and a few casts differ. There are no window functions
and no common table expressions, so any SQLite 3 the app opens can read them.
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

## What comes next

**Stage two: triggers.** `balance_due`, `amount_paid`, `status`, what is left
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

**Stage three: the cash basis.** The cash-basis lines are written into each
payment's entry when it is saved. They become a reading of the documents and
what was applied to them. Entries a person made for the cash basis only stay
as they are: their line is the only record.
