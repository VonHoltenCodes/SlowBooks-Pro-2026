# Data Model

Schema reference for a SlowBooks Pro company database: one SQLite file per
company on the desktop and Server Edition, or a PostgreSQL database. 105
tables on a double-entry accounting foundation (Alembic head
`95209e8d293c` in 2.31.4: `bank_rules.class_id` and `bank_rules.job_id`, after `4810bd59e481`). For migration history, see the files under
`migrations/versions/`; for model code, see `app/models/`. The construction
and job-cost tables are described in their own sections below the table.

| Table | Purpose |
|-------|---------|
| `accounts` | Chart of Accounts — asset, liability, equity, income, expense, COGS; `parent_id` for sub-accounts, `detail_type` (one of 15, drives the statements' grouping) |
| `customers` | Customer contacts with billing/shipping addresses; `parent_customer_id` and `bill_with_parent` for sub-customers (2.31.1) |
| `vendors` | Vendor contacts |
| `items` | Product/service/material/labor items with rates; `custom1` to `custom5` are the company's own text fields (#2015, migration `c2015a7e4b90`), named in the settings `item_custom1_name` to `item_custom5_name` |
| `invoices` | Invoice headers with status tracking |
| `invoice_lines` | Invoice line items |
| `estimates` | Estimate headers |
| `estimate_lines` | Estimate line items |
| `payments` | Payment records |
| `payment_allocations` | Maps payments to invoices (many-to-many) |
| `payment_ledger_applications` | What a payment settled of a journal line on Accounts Receivable (#1288, migration `d1288a5c0b31`): `payment_id` (ON DELETE CASCADE), `transaction_line_id` (ON DELETE RESTRICT), `amount`. A void payment's rows stay, and count for nothing |
| `transactions` | Journal entry headers: `date`, `reference`, `description`, `memo`, `source_type`/`source_id` (the document that posted it), `class_id`, `job_id`, `vendor_id`, `is_adjusting`, `posted_by`; from an imported ledger (2.31.2) `source_ref` (QuickBooks' Num), `source_kind` (its Type) and `source_difference` (what posted to 3950 Import Differences) |
| `transaction_lines` | Journal entry splits (debit OR credit); `cleared` / `reconciliation_id` on bank-account lines |
| `accounts.bank_kind` | `bank` / `credit_card` — which chart accounts the register, pickers and transfers use |
| `bank_accounts` | A bank feed: the bank details of a ledger account (`account_id`), where its statement lines land; `legacy_balance` = the pre-2.10 register balance until posted or dismissed |
| `bank_transactions` | Statement lines (feeds, OFX/CSV imports) with `match_status` and the ledger line they match (`transaction_line_id`); `pick_*` hold what the To review row picked until the line is added (#904), `pick_memo` its memo (#1049, migration `f1049c2a7e5b`), `pick_cost_code_id` and `pick_cost_type` the cost code and cost type picked beside its job (#1501, migration `c1501d7a4e2b`; plain ids, no foreign key, as the other picks); `category_rule_id` (FK bank_rules, ON DELETE SET NULL, indexed) the bank rule that set `category_account_id`, null when the category was picked by hand (#1578, migration `e7b3c1d9a5f2`) |
| `reconciliations` | Reconciliation sessions over a ledger account's lines (`account_id`, `beginning_balance`, `cleared_total`) |
| `settings` | Company settings key-value store |
| `audit_log` | Automatic change tracking for all entities |
| `purchase_orders` | Purchase order headers; `invoice_id` (nullable FK `invoices.id`, ON DELETE SET NULL, indexed) is the customer invoice the order fills, one invoice to many POs, a plain reference that posts nothing (#986, migration `e986b4d2a7c3`) |
| `purchase_order_lines` | PO line items with received quantities |
| `bills` | Vendor bills (AP mirror of invoices) |
| `bill_lines` | Bill line items with expense account tracking |
| `bill_payments` | Bill payment records |
| `bill_payment_allocations` | Maps bill payments to bills |
| `bill_payment_ledger_applications` | The same as `payment_ledger_applications`, for a bill payment (`bill_payment_id`) and a line on Accounts Payable |
| `credit_memos` | Customer credit memos |
| `credit_memo_lines` | Credit memo line items |
| `vendor_credits` | Supplier credits against Accounts Payable |
| `vendor_credit_lines` | Vendor credit line items (carry the expense account, like bill lines) |
| `vendor_credit_applications` | Which bill a vendor credit settled, and for how much |
| `credit_applications` | Maps credit memos to invoices |
| `recurring_invoices` | Recurring invoice templates |
| `recurring_invoice_lines` | Recurring invoice line items |
| `email_log` | Email delivery history |
| `tax_category_mappings` | Account-to-tax-line mappings from before 2.33.0; one string per account, read against the return the entity type files (Schedule C, Form 1065, 1120 or 1120-S) (#488) by a worksheet the company has not changed |
| `tax_worksheets` | A company's saved tax worksheet (#1574): `slug` (schedule_c, form_1065, form_1120, form_1120s, own), the `starting_set` its lines came from, and `draws_report` for the one the Tax Reports page draws. No row: the worksheet as shipped |
| `tax_lines` | A saved worksheet's lines: `key` (the starting set's line number, or u1, u2… for one the company added; never changes), `code` and `label` as printed, `kind` (receipts, returns, cost, income, expense) and `position` |
| `tax_line_assignments` | The accounts placed by hand on a saved worksheet: `line_key`, or null for no tax line; an account with no row takes its default line |
| `backups` | Backup file records |
| `companies` | Multi-company database list |
| `employees` | Employee records for payroll |
| `pay_runs` | Pay run headers with totals |
| `pay_stubs` | Individual pay stubs with withholding breakdowns |
| `qbo_mappings` | Which local record a QuickBooks Online record became, written by the connector retired in 2.23.2; read so those documents still void and edit right |
| `attachments` | File attachments linked to invoices, bills, etc. |
| `bank_rules` | Pattern-matching rules for auto-categorizing bank imports; a rule may name a category, vendor, class and job (#675), and a customer for money in and a memo (`customer_id`, `memo`, #1075, migration `a1075c4d8e2f`), the cost code and cost type a line goes on the rule's job with (`cost_code_id` FK cost_codes, `cost_type`, #1501, migration `c1501d7a4e2b`), and the amount a matched line has (`amount_min`, `amount_max` Numeric(15,2), compared without the sign; `amount_direction` `in`/`out`; all nullable = any amount; #1351, migration `b1351d4e7a2c`); a pattern for the description, joined to the payee pattern (`description_pattern`, `description_rule_type`, `description_join` `none`/`and`/`or`, NOT NULL default `none` = the payee alone; #1576, migration `d3a5f19c0e42`); a star the bank prints is written `\*` in a pattern, `*` alone is the wildcard (migration `c1064a5e7b2d` escaped the stars of rules made before it, NEW-259) |
| `budgets` | Budget amounts by account and period: a monthly row has `month` (1-12) of calendar `year`; on a period fiscal calendar a row has `period` (1 to the year's period count) of the fiscal year named `year` (FY2026 is 2026) and no month; unique on account, year and month, and on account, year and period (#1504, migration `b1504a7c3e91`; monthly rows from before kept as entered) |
| `email_templates` | Customizable email templates |
| `inventory_movements` | Per-item qty/cost ledger (purchases, sales, adjustments) |
| `saved_reports` | Named (report_type + parameters) tuples |
| `document_audits` | A SHA-256 hash per generated tax-form PDF (W-2/W-3/940/941), printed in the form's footer |
| `portal_accesses` | Audit log for self-service portal hits (success + failure) |
| `login_attempts` | Authentication-attempt audit log |
| `reseller_permits` | Per-entity sales-tax reseller permits with expiration + verification trail |
| `users`, `user_preferences` | Named sign-ins with a role (administrator, bookkeeper, accountant, read-only), end date, one-time-password flag, `hide_donor_identity` (a Read-only user's, #1969), `allow_payroll` (Can run payroll, a Bookkeeper's, #2010, migration `b2010a5e7c31`); per-user preferences |
| `api_tokens` | Scoped API tokens: label, role (never administrator), `allow_backups`, `allow_payroll`, `allow_imports`, `allow_tax_forms`, `hide_donor_identity` (#1969, migration `f1969d0e7a3b`; never with `allow_backups`), `pack` (the key of the API pack it is limited to, null for none; #1792, migration `e1792a7c3b50`), hash and hint, revoked flag |
| `request_keys` | Idempotency keys seen on write requests |
| `classes` | Classes (funds in a nonprofit) with the Uncategorized default |
| `invoice_messages` | Saved messages for emailed invoices |
| `memorized_transactions`, `memorized_transaction_lines` | Memorized bills and journal entries with their schedule (2.31.1) |
| `duplicate_dismissals` | Possible Duplicates groups marked Not a duplicate |
| `stored_files` | Files kept inside the company file: the logo, attachments, employee documents (since 2.18) |
| `ocr_templates` | Per-merchant receipt layouts remembered by Scan Receipt |
| `accountants_copies` | Accountant's copies sent and applied, with the dividing date |
| `fixed_assets`, `fixed_asset_types` | Fixed assets, their type, depreciation method and runs |
| `employee_bank_accounts` | Direct-deposit accounts (routing and account numbers encrypted) |
| `benefit_codes`, `benefit_rates`, `employee_benefits`, `employee_groups`, `employee_group_benefits`, `benefit_ytd`, `pay_stub_benefits` | The benefits engine: codes with rules and effective-dated rates, enrolments by employee or group, year-to-date and per-stub amounts |
| `garnishment_orders` | Garnishment orders and their ends |
| `onboarding_tasks` | An employee's onboarding checklist |
| `time_entries` | Time entries with approval and job-cost posting |
| `pto_policies`, `pto_requests`, `pto_accruals` | Time off |
| `payroll_opening_balances`, `payroll_opening_quarters`, `payroll_opening_state_balances`, `payroll_opening_benefits` | Opening year-to-date payroll from an earlier system, quarter by quarter |
| `w2_box12_amounts` | A W-2 box 12 amount entered for an employee and a year: code TT, qualified overtime (#1924) |
| `allocation_rules`, `allocation_rule_targets`, `functional_allocations`, `functional_allocation_lines` | Nonprofit functional-expense allocations |
| `in_kind_gifts`, `in_kind_gift_lines` | In-kind gifts |
| `restriction_releases` | Releases from restriction between net-asset classes |
| `jobs`, `job_budgets`, `job_costs`, `job_cost_lines`, `job_cost_to_complete`, `job_deposits`, `cost_codes`, `cost_types`, `equipment`, `trade_packages`, `trade_package_sections`, `sov_lines`, `change_orders`, `change_order_lines`, `pay_applications`, `pay_application_lines`, `lien_waivers` | Jobs, job costing and construction mode: described section by section below |
| `brokerage_deals`, `brokerage_deal_agents`, `brokerage_deal_referrals`, `brokerage_deal_bills`, `brokerage_agents`, `brokerage_teams`, `agent_charges`, `agent_charges_taken`, `commission_plans`, `commission_plan_tiers`, `commission_plan_fees` | A real estate brokerage's deals (each on a job of its own), agents (each on a vendor), what agents owe and what closings took toward it, and commission plans (#1696); a closed deal keeps its statement as posted, and an agent's plan-year totals are added up from closed deals |
| `trust_accounts`, `trust_entries`, `brokerage_earnest_held` | Earnest money (#1696): the bank accounts marked as trust accounts; each deal's receipts and payments in one, every row with the journal entry it posted and, once void, its reversal; and earnest money someone else holds, with its delivery and release, which posts nothing. A deal's balance is added up from its rows |
| `trust_own_entries`, `trust_statements` | The brokerage's own money in a trust account for the bank's service charges, each row with its journal entry and, once void, its reversal; and the day each bank statement of a trust account was received and reconciled (#1696). What a state's rule asks to have on file is in columns that post nothing, on `brokerage_deals` (the parties, notice, directions, a dispute), `trust_entries` (when a receipt was deposited and how it was paid) and `trust_accounts` (the bank's address and its minimum); the account number is in `bank_check_details`, encrypted |
| `leases`, `lease_rent_steps` | A tenant's lease and its scheduled rents (#1631). `leases.prorate` bills part-months by the day; `leases.billed_through` is the last day its bills have covered. The schedule that bills it names it (`recurring_invoices.lease_id`, unique, SET NULL), and `recurring_invoice_lines.lease_role` (`rent`, `recoveries`) marks the lines the lease writes. Nothing here posts |

**Document tax rates (#1366).** `invoices`, `estimates`, `credit_memos`,
`recurring_invoices`, `bills`, `purchase_orders` and `vendor_credits` each
keep `tax_rate`, a fraction (0.08875 = 8.875%), Numeric(7,6) (migration
`d3d40d716684`), NOT NULL with a server default of 0 (migration
`7e2a47052486`, which set every empty rate to 0). The model's column type
(`DocumentTaxRate`, `app/models/column_types.py`) reads and writes an empty
rate as 0.

## payment_terms (#664)

The terms list. `name` (String(50), unique; what a document's own `terms`
column holds, so free text from before the list still reads), `kind`
(`standard` · `date_driven` · `end_of_month`, #1091; no check constraint, so
the third kind took no migration), `net_days` (standard: due this many days
after the date; end-of-month: this many days after the last day of the
date's month), `due_day` and `cutoff_days` (date-driven: due on that day of the
month, the next month's when the document is dated fewer than `cutoff_days`
before it), `discount_percent` (Numeric(5,2)) with `discount_days`
(standard, or end-of-month counted from the month's end) or `discount_day`
(date-driven), and `is_active`. `invoices`,
`bills`, `recurring_invoices` and `memorized_transactions` gain
`payment_term_id` (FK payment_terms, nullable): the entry their terms named
when the person picked them, whose rule gives their discount; NULL for text
that named none then, read as the old parser read it, so a term added later
never reaches it. `payments` and `bill_payments` gain `discount_override`
and `discount_override_note`, and `credit_memos` and `vendor_credits`
`discount_override`: a discount taken against the terms. A
discount taken
in Receive Payments is a credit memo with `credit_memos.discount_payment_id`
(FK payments) and one taken in Pay Bills a vendor credit with
`vendor_credits.discount_bill_payment_id` (FK bill_payments).
`payment_allocations` gains `from_remainder` (Boolean, NOT NULL, default
false): an allocation applied later from a payment's remainder, which takes
no early-payment discount (`bill_payment_allocations` has no such column).
The discount-override flags (`payments.discount_override`,
`bill_payments.discount_override`, `credit_memos.discount_override`,
`vendor_credits.discount_override`) are Boolean NOT NULL default false.
Migration `e5c1a7d3f9b2_payment_terms_list` (seeds the five form terms and an entry for any other number of days the
old parser read from text in use, and ties what that parser read as exactly
those days). It adds `ix_payment_terms_name_lower` on `lower(name)` (one
entry per name whatever the case) and indexes on `invoices.payment_term_id`,
`bills.payment_term_id`, `credit_memos.discount_payment_id` and
`vendor_credits.discount_bill_payment_id`. The downgrade drops the table and
every column and index it added, and refuses while any discount taken
against the terms still exists.

## jobs (Customer:Job / Projects)

| column | notes |
|---|---|
| id, customer_id (FK customers) | a job belongs to exactly one customer |
| name, job_number | name unique per customer, case-insensitive (API-enforced) |
| status | pending · awarded · in_progress · closed · not_awarded |
| closed_on | Date, nullable: the day the job went to Closed (cleared when it reopens), so a back-dated WIP reads it open before then (migration `b5d2e8f4a6c3`) |
| job_type, description, site_address, notes | free text |
| start_date, projected_end_date, end_date | |
| contract_amount | Numeric(15,2), drives billed-vs-contract |
| is_active | inactive = hidden from pickers, kept on history |

`job_id` (nullable FK) lives on: transactions, transaction_lines, invoices,
invoice_lines, bills, bill_lines, estimates, estimate_lines, purchase_orders,
purchase_order_lines, credit_memos, credit_memo_lines, vendor_credits,
vendor_credit_lines, recurring_invoices, memorized_transactions and their
lines, in_kind_gifts and their lines, allocation_rule_targets, time_entries.
`class_id` rides transactions and every document header and line that
posts (transaction_lines, invoice_lines, bill_lines, credit_memo_lines, the
estimate, purchase-order, vendor-credit, memorized and in-kind lines);
`customer_id` rides transaction_lines too, for a deposit split among several
payers (#606).
Attribution rule for reports: `coalesce(line.job_id, transaction.job_id)`.
Migration `e9f0a1b2c3d4_add_jobs`.

Deleting a job: refused (400) while it has posted activity or a memorized
transaction uses it, and refused (409, naming the counts) while any record
was made for it: an estimate, invoice, purchase order, bill, credit, time
entry, change order, pay application, field ticket, deposit, bank rule and
so on. The app runs SQLite without `PRAGMA foreign_keys`, so a `CASCADE` on
a child's `job_id` never runs there, and a reused job id would take the
children over. Only the job's own setup goes with it: its SOV lines, budget
rows and cost-to-complete entries; a lien waiver's `job_id` (SET NULL) is
cleared. A deleted record's attachments go with it
(`file_store.delete_record_attachments`); a voided or inactive record keeps
its files.

## cost_codes (job-costing chart)

| column | notes |
|---|---|
| id, code (unique, case-insensitive via API; normalized to the `DD SS SS` division/section shape), name | e.g. `03` Concrete, `03 30 00` Cast-in-Place Concrete |
| level | `division` · `section` · null (a custom, non-standard code) |
| cost_type | per-code default: labor · material · subcontract · equipment · other |
| account_id (FK accounts, nullable) | default posting account |
| parent_id (self FK) | a section's division; set automatically |
| notes, is_active | inactive = hidden from pickers |

`cost_code_id` (nullable FK) on transaction_lines, bill_lines, invoice_lines,
estimate_lines, purchase_order_lines, vendor_credit_lines, time_entries,
bank_rules (#1501; a bank feed line's picked one, `pick_cost_code_id`, is a
plain id). A
nullable `cost_type` (String(20)) rides every costable line —
transaction_lines, bill_lines, estimate_lines, purchase_order_lines,
vendor_credit_lines — chosen per line, falling back to the code's default when
blank. `is_billable` on transaction_lines and bill_lines marks a cost
billable to the job's customer. What has been billed is in
`invoice_line_costs` (#1206, migration `c1206a3f5d7b`): `invoice_id`,
`invoice_line_id` (both ON DELETE CASCADE), exactly one of `bill_line_id`
and `transaction_line_id` (an expense's or a card charge's debit line), `amount` (the part of
the cost billed, at cost, above zero) and `markup_pct`. A cost's unbilled
amount is its amount (a bill line's with its share of the bill's tax, as
the bill posted it) less its rows; a row is a record, never a posting, and
voiding the invoice deletes its rows. The `billed_invoice_line_id` columns
reserved on both tables in `f0a1b2c3d4e5` were never written and are unused. `purchase_orders.job_id` /
`purchase_order_lines.job_id` feed committed cost. Migrations
`f0a1b2c3d4e5_add_cost_codes`, `c8e4a2f1b3d5_division_section_cost_codes`
(#550: `level`, the four line `cost_type` columns, trade packages).

`cost_categories` (#1206, migration `c1206c8d4e21`): `name` (unique),
`sort_order`, `markup_pct`, `markup_own_line`, `markup_account_id`,
`posting` (`item`, `cost_account`, `income_account`), `income_account_id`
and `is_active`. `items.cost_category_id` and `accounts.cost_category_id`
name the category a cost or a line starts in. An `invoice_lines` row in one
keeps what it was saved with: `cost_category_id`, `cost_category_name` and
`cost_category_order` for the printed page, `is_category_markup`, and
`post_account_id` and `markup_account_id`, the accounts it posts to in place
of its item's (null: its item's).

## Trade packages (#550)

| table | purpose |
|---|---|
| trade_packages | id, name (unique), notes, is_active, sort_order, timestamps — the bid packages a GC awards |
| trade_package_sections | (package_id, cost_code_id) composite PK — a package ↔ cost-code section, many-to-many |

A package is what a sub bids; a section is what costs post to. Seeded by
`POST /api/construction/setup` when the company has none.

## Construction estimating (#551)

`estimate_lines` gains the bid shape: `trade_package_id` (nullable FK
trade_packages, SET NULL — the bid package the line belongs to; null groups
under "Unassigned"), `line_kind` (String(12), NOT NULL default `base` — one of
`base` · `allowance` · `alternate` · `unit_price`), `unit` (String(20),
nullable — SF, LF, EA, CY…) and `alternate_accepted` (Boolean, NOT NULL
default false). `estimates` gains the four compounding markups `gc_pct`,
`insurance_pct`, `fee_pct`, `bond_pct` (Numeric(7,4), NOT NULL default 0 —
percent values, 5.5 = 5.5%), `markup_allowances` (Boolean, NOT NULL
default false — the markups also build on allowance lines when true) and `accepted_at` (DateTime, nullable).
`job_budgets.locked` (Boolean, NOT NULL default false) marks the rows an
accepted estimate owns — only a change order moves them. `invoice_lines` gains
`cost_type` (String(20)) and `unit_cost` (Numeric(12,4)), both nullable, so a
converted estimate carries its cost basis onto the invoice. The bid math
(lines at cost; the markup base, the four markups compounding in order, and
their total; the subtotal of the included lines; the pre-tax bid total as
subtotal + markups, with tax covering the lines and markups together;
priced-direct and allowance totals; the package, alternate and unit-price
breakdowns) is computed, not stored — `app/services/estimating.py`. Migration
`d9f6b2c4e7a1_construction_estimating` (additive and nullable/defaulted;
downgrade reverses).

## The contract on the job (#552)

`jobs` gains the contract terms, all nullable (a job with no `contract_type`
behaves exactly as before): `contract_type` (String(12) — `lump_sum` · `gmp` ·
`cost_plus`), `original_contract_amount` (Numeric(15,2) — the sum when the
contract was first set, stamped once; `contract_amount` stays the current /
revised sum so #554 shows original + changes = revised), `fee_pct`
(Numeric(7,4)) and `fee_amount` (Numeric(15,2) — a fixed fee, which wins when
both are set), `cap_amount` (Numeric(15,2) — the GMP maximum or a cost-plus
not-to-exceed), `contingency_amount` (Numeric(15,2) — owner contingency inside
the sum), `retainage_pct` (Numeric(5,2) — held per pay application,
#555), `contract_date` (Date) and `contract_estimate_id` (FK estimates, SET
NULL).

New table `sov_lines` — the owner's schedule of values:

| column | notes |
|---|---|
| id, job_id (FK jobs, CASCADE) | the job this schedule belongs to |
| line_no (Integer), item_no (String(10)) | 1-based order; printed number ("01"…), editable |
| description (String(200)) | |
| trade_package_id (FK, SET NULL), cost_code_id (FK, SET NULL) | optional links; the cost code (section) is what the line's billing posts with |
| revenue_account_id (FK accounts, SET NULL) | the income account the line's billing credits; null posts to 4050 Contract Revenue |
| is_taxable (Boolean, NOT NULL default true) | sales tax is charged on the line's billing; every line made before it is taxable |
| kind (String(16), NOT NULL default `work`) | `work` · `allowance` · `contingency` · `general_conditions` · `insurance` · `fee` · `bond` |
| scheduled_value (Numeric(15,2), NOT NULL default 0) | |
| source_estimate_id (FK estimates, SET NULL) | set when built from an estimate |

Unique `(job_id, line_no)`. A `scheduled_value` may be negative (a deduct
alternate nets the sum down). A line's billed / stored / retainage figures are
not stored on it — a pay application bills it (#555, below), carrying those
columns on `pay_application_lines` and reading `previous` from history. The
contract sum and the schedule are **pre-tax** (tax is added per invoice). The
contract summary (changes, fee, cap remaining, contingency remaining, SOV
total and balance, billed to date) is computed, not stored —
`app/services/contracts.py`. Migration `e2a4c6d8f0b1_construction_contract`
(additive and nullable/defaulted; downgrade reverses).

## Buyout and commitments (#553)

A commitment is a purchase order — no new table. Additive columns:

- `purchase_orders.commitment_type` String(12) NOT NULL default `po`
  (`po` | `subcontract`), `trade_package_id` (FK `trade_packages.id`, SET
  NULL), `retainage_pct` Numeric(5,2) (held on every bill from the
  commitment), `scope_notes` Text.
- `purchase_order_lines.billed_amount` Numeric(15,2) NOT NULL default 0 — how
  much of the line (whose `amount` is its scheduled value) has been billed;
  remaining = `amount − billed_amount`. `received_qty` is left untouched.
- `bills.retainage_held` Numeric(15,2) NOT NULL default 0 (credited to
  Retainage Payable, 2050, not A/P; `balance_due` is the net), and
  `lien_waiver_status` String(16) (`not_required` | `pending` | `conditional`
  | `unconditional`).
- `bill_payments.coi_override` / `coi_override_note`: set when a Sub with an
  expired COI was paid by explicit override (#553).
- `bill_lines.purchase_order_line_id` (FK `purchase_order_lines.id`, SET
  NULL) — the back link partial billing tallies against.

`committed_cost` is now Σ `(amount − billed_amount)` over non-draft, non-closed
commitment lines (the remaining open value); `commitment_figures` adds
`committed_total` (Σ amount of non-draft commitments) and `billed_to_date` (Σ
billed) — `app/services/jobs_service.py`. Those two are whole-commitment
figures, so in a Business or Nonprofit company's date-ranged `job_cost_tree`
they are all-time; the totals carry `commitments_all_time: true` to say so. A
contractor's tree reads them, and committed, as of its end date
(`job_costing.commitment_lines`, as Commitment Status does), with the flag
false. Retainage is computed on the
pre-tax subtotal (tax is payable in full); the shared `vendor_compliance`
helper (`app/services/compliance.py`) feeds both the bills responses and the
buyout rows. The buyout table (bid vs bought per
package) is computed in `app/services/buyout.py`; `vendor_compliance` (Sub
W-9 / COI flags) is computed from the vendor. Migration
`f3b5d7e9a2c4_construction_buyout` (additive; backfills a closed PO's billed
lines from its bill; downgrade reverses). Retainage release (a debit back to
2050) is a release bill — see *Progress billing and retainage* (#555).

## Change orders (#554)

How a locked budget, its contract and its commitments move. Two new tables:

- `change_orders` — the document: `job_id` (FK, CASCADE), `number` String(80)
  unique (per job and kind: `<job number>-CO-001` / `-PCO-001` / `-SCO-001`,
  a PCO revision adds `-R2`; older `CO-0001` rows keep theirs), `kind` String(8)
  (`pco` | `owner` | `sub`), `status` String(10) (`draft` | `pending` |
  `approved` | `rejected` | `void` | `promoted` | `superseded`), `title`, `description`,
  `date`, `funding` String(12) (`contract` | `allowance` | `contingency`),
  `allowance_sov_line_id` (FK `sov_lines.id`, SET NULL — required when funding
  = allowance), `markup_pct` Numeric(7,4) (the CO's default markup, null →
  the job's `co_markup_pct`), `commitment_id` (FK `purchase_orders.id`, SET
  NULL — required for a sub CO), `owner_change_order_id` (FK self, SET NULL),
  `source_pco_id` (FK self, SET NULL), `apply_markup` Boolean (default true;
  the API defaults it off for allowance/contingency funding), `revision`
  Integer (default 1) and `supersedes_id` (FK self, SET NULL — the PCO revision
  this one replaced), `promoted_to_id` (FK self, SET NULL — the owner CO a PCO
  was rolled into; several PCOs may share one), `approved_at` (the click),
  `approved_on` (Date — the day it takes effect; every as-of reader uses it),
  `allowance_return` (Boolean — the CO that returns an allowance's unspent
  amount), `voided_at`.
- `change_order_lines` — `change_order_id` (FK, CASCADE), `line_order`,
  `description`, `cost_type` String(20) NOT NULL (validated against
  `cost_types`), `cost_code_id`, `trade_package_id`, `quantity`, `unit`,
  `unit_cost`, `amount` (cost = qty × unit_cost, server-computed), `markup_pct`
  (per-line override) and `sell_amount` (cost × (1 + markup/100), server-
  computed; = cost under allowance funding or on a sub CO).

Additive columns: `jobs.co_markup_pct` Numeric(7,4) (the default markup on
owner change orders), and `sov_lines.change_order_id` (FK `change_orders.id`,
SET NULL — the owner CO that owns a `change_order`-kind SOV line; `change_order`
is added to `SOV_KINDS`). The math and the apply/reverse effects live in
`app/services/change_orders.py`; the append-only commitment helper is in
`app/routes/purchase_orders.py`. On approve an owner CO writes `job_budgets`
rows with `source = change`, `locked = True` (the one path that may move a
locked budget), which the job-cost tree reads into its Changes column. Each
change order's rows are its own (`job_budgets.change_order_id`, one per code
and type), and a report as of a date takes only those of the change orders in
effect by then (`job_costing.budget_rows`).
Migrations `a7c9e1f3b5d6_construction_change_orders` and
`b8d0f2a4c6e8_change_order_revisions_markup_flag` (additive; downgrade
reverses). A billed `change_order` SOV line can no longer be voided (409
`co_billed`, filled by #555); the change-order log report is #556.

## Progress billing and retainage (#555)

The owner's progress bill from the schedule of values. Two new tables:

- `pay_applications` — `job_id` (FK jobs, CASCADE), `application_no` Integer
  (1, 2, … per job, unique `(job_id, application_no)`), `number` String(20)
  unique (`PA-<job>-<no:02>`), `period_to` Date, `date` Date, `status`
  String(10) (`draft` | `submitted` | `approved` | `void`), `retainage_pct`
  Numeric(5,2) (copied from the job at creation, editable while draft),
  `release_retainage` Numeric(15,2) default 0 (retainage billed back this
  application), `deposit_applied` Numeric(15,2) default 0 (owner deposit
  applied to the current due), `lien_waiver_status` String(16),
  `invoice_id` (FK invoices, SET NULL — the invoice approve created; null for
  an application that only moves stored material into the work),
  `tax_rate` Numeric(7,6), `charge_tax` Boolean default true (#576),
  `deposit_payment_id` (FK payments, SET NULL — the payment that drew the
  owner deposit down),
  `contract_sum_original` / `contract_sum_to_date` Numeric(15,2) nullable (the
  contract sums as of approval), `approved_at`, `voided_at`, `notes`. Retainage
  to date is net of releases.
- `lien_waivers` (#576) — `payment_id` (FK payments, CASCADE), `job_id`,
  `pay_application_id` (FK, SET NULL), `waiver_type` String(24)
  (`conditional_progress` | `unconditional_progress` | `conditional_final` |
  `unconditional_final`; unique per payment and type), `amount`,
  `through_date`, `signed_by`, `notes`.
- `pay_application_lines` — `pay_application_id` (FK, CASCADE), `sov_line_id`
  (FK `sov_lines.id`, SET NULL), `line_no`, `item_no`, `description`,
  `scheduled_value`, `this_period` and `stored` (Numeric(15,2); `previous` and
  completed / retainage are computed from history, not stored).

New table `job_deposits` — owner deposits: `job_id` (FK, CASCADE), `date`,
`amount`, `deposit_to_account_id` (FK accounts — the bank), `memo`,
`transaction_id` (FK), `voided_at`. A deposit posts DR bank / CR Customer
Deposits (2210, source_type `job_deposit`); a pay application's
`deposit_applied` draws it down with a payment to 2210 on approve.

Additive columns: `invoices.retainage_held` and `invoices.retainage_released`
(Numeric(15,2) NOT NULL default 0) and `invoices.pay_application_id` (FK
`pay_applications.id`, SET NULL); `bills.retainage_released` and
`purchase_orders.retainage_released` (Numeric(15,2) NOT NULL default 0). The
pure math and the history helpers live in `app/services/pay_applications.py`;
approve builds the invoice and its retainage journal (A/R net, Retainage
Receivable 1150 held / released, income, tax) in
`app/routes/pay_applications.py`, with the sub side (schedule and the 2050
release bill) in `app/routes/purchase_orders.py` and the deposits in
`app/routes/jobs.py`. Migration `e5c9a1f7b2d4_construction_progress_billing`
(additive and nullable/defaulted; downgrade reverses). The WIP schedule,
cost-to-complete and the other job reports are #556.

## Job cost model (milestone 3)

| table | purpose |
|---|---|
| cost_types | code (key), name, is_labor, burden_pct, burden_method (flat), default_account_id, offset_account_id, burden_offset_account_id, sort_order, is_active — the five starting types (labor/material/subcontract/equipment/other) are saved at the company's first write that needs them, never by a read (2.31.2) |
| cost_codes.parent_id | hierarchy (self FK) |
| equipment | code, name, hourly_rate, cost_code_id, recovery_account_id |
| job_costs | number (JC-000001), date, job_id (NULL for allocations), memo, source manual/time_entry/allocation, status posted/void, transaction_id, total |
| job_cost_lines | job_id, cost_code_id, cost_type, qty/rate/amount, debit_account_id, credit_account_id, employee_id, equipment_id, time_entry_id, is_burden, is_billable |
| job_budgets | job_id × (cost_code_id and/or cost_type, or neither), amount, revenue_amount, source manual/estimate/change, estimate_id, change_order_id (the change order that wrote a change row; null on the rest) — the unique key (job, code, type, source) (#554) is a partial index over the rows no change order owns, and a change order's rows are unique on (change_order_id, code, type) (migration `b5d2e8f4a6c3`) |
| wip_entry_locks | as_of (Date, primary key), transaction_id: one row per date a WIP adjusting entry stands for, written before the entry and deleted by its void, so two posts of one date cannot both land (migration `b5d2e8f4a6c3`) |
| job_cost_to_complete | job_id (CASCADE), cost_code_id (the section; NULL = Unassigned), cost_type ('' for Unassigned), amount — the typed cost to complete the WIP schedule reads (#556); unique (job, code, type), migration `c6e8f0a2d4b6` |
| employees.cost_rate, burden_pct · estimate_lines.unit_cost · time_entries.job_cost_id · transaction_lines.cost_type | |

Migration `a1b2c3d4e5f6_job_cost_model`.

