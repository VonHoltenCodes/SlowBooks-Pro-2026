"""API packs (#1792): the operations one kind of outside service needs,
named and kept together.

A pack is a list, nothing more: which operations a tax preparer's program, a
payroll service's, a receipt-capture, a job cost reporting, a certified
payroll filing, an estimating, a progress billing, a field time, a subcontractor
compliance or a route sales program calls to do its job, grouped by the step of the job they belong to. This file is the record.
docs/api-packs.md is written from it (scripts/gen_api_packs_doc.py), and
tests/test_api_packs.py holds every pack to three things: each operation is
one the app really has, each is reached by the token the pack names, and none
is an operation no token may ever call.

A pack never adds to what a token may reach: that is still decided by its
role and its permissions in app/main.py, and a pack names the narrowest token
that reaches all of it today (`role` and `permissions`). A token can be
limited to a pack when it is made (api_tokens.pack holds the key): the gate
then asks `allows()` first and refuses every operation the pack does not
list, and the role and permission checks run after it as for any token.

An operation is (method, path), the path as /openapi.json spells it. A pack's
`version` goes up by one whenever an operation leaves it or changes shape;
adding one does not change it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

READ_METHODS = ("GET", "HEAD", "OPTIONS")

# The words Settings → Users and security → API Tokens uses for each
# permission box, by the token's own field.
PERMISSION_WORDS = {
    "allow_backups": "Can make backups",
    "allow_payroll": "Can run payroll",
    "allow_imports": "Can import",
    "allow_tax_forms": "Can read tax forms",
}

ROLE_WORDS = {
    "admin": "Administrator",
    "bookkeeper": "Bookkeeper",
    "readonly": "Read-only",
    "accountant": "Accountant",
}


@dataclass(frozen=True)
class Group:
    """One step of the job, and the operations it uses."""

    title: str
    about: str
    operations: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Pack:
    key: str
    title: str
    version: int
    about: str
    # the narrowest token that reaches every operation in the pack today
    role: str
    permissions: tuple[str, ...]
    groups: tuple[Group, ...]
    # what the pack leaves out on purpose, in a sentence each
    not_in_it: tuple[str, ...] = ()
    # fields a token limited to this pack reads blank, though the operation
    # that carries them is in the pack (see ``withheld``)
    withholds: tuple[str, ...] = ()

    def operations(self) -> tuple[tuple[str, str], ...]:
        return tuple(op for g in self.groups for op in g.operations)

    def reads(self) -> tuple[tuple[str, str], ...]:
        return tuple(op for op in self.operations() if op[0] in READ_METHODS)

    def writes(self) -> tuple[tuple[str, str], ...]:
        return tuple(op for op in self.operations() if op[0] not in READ_METHODS)


# a field a pack can withhold
VENDOR_TAX_ID = "vendor_tax_id"


def _reads_only(
    groups: tuple[Group, ...], reworded: dict[str, tuple[str, str]]
) -> tuple[Group, ...]:
    """The same groups with their writes left out, and a group that held
    only writes gone. ``reworded`` gives a group whose words speak of its
    writes another title and description."""
    out = []
    for g in groups:
        reads = tuple(op for op in g.operations if op[0] in READ_METHODS)
        if reads:
            out.append(Group(*reworded.get(g.title, (g.title, g.about)), reads))
    return tuple(out)


def _with_files(path: str, *kinds: str) -> tuple[tuple[str, str], ...]:
    """A report and its files: the figures, then each file kind asked for."""
    return (("GET", path),) + tuple(("GET", f"{path}/{k}") for k in kinds)


TAX_PREPARATION = Pack(
    key="tax-preparation",
    title="Tax preparation",
    version=1,
    about=(
        "For a program a tax preparer or an outside accountant runs at year "
        "end: it reads the closed year's figures, the tax forms and the "
        "fixed assets, and posts the adjusting entries the preparer decides "
        "on. It reads the books and writes journal entries, and nothing else."
    ),
    role="accountant",
    permissions=("allow_tax_forms",),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "The chart of accounts",
            "Every account with its type, its number and its balance, and "
            "the first date the books hold anything.",
            (
                ("GET", "/api/accounts"),
                ("GET", "/api/accounts/{account_id}"),
                ("GET", "/api/accounts/detail-types"),
                ("GET", "/api/reports/first-date"),
            ),
        ),
        Group(
            "The year's statements",
            "The trial balance, the general ledger and the financial "
            "statements for any dates, as figures and as CSV or PDF files, "
            "and profit and loss by class, as figures: one class for each "
            "rental property gives Form 8825 its columns.",
            _with_files("/api/reports/trial-balance", "csv", "pdf")
            + _with_files("/api/reports/general-ledger", "csv", "pdf")
            + _with_files("/api/reports/profit-loss", "csv", "pdf")
            + _with_files("/api/reports/profit-loss-detail", "csv", "pdf")
            + (("GET", "/api/reports/profit-loss-by-class"),)
            + _with_files("/api/reports/balance-sheet", "csv", "pdf")
            + (
                ("GET", "/api/reports/cash-flow"),
                ("GET", "/api/reports/financial-statements/pdf"),
            )
            + _with_files("/api/reports/account-transactions", "csv", "pdf"),
        ),
        Group(
            "Checks before the return",
            "What to look at before relying on the figures: the books "
            "check, entries dated in a closed period, the adjusting entries "
            "already posted, and the accountant's package with its list of "
            "contents.",
            _with_files("/api/reports/books-check", "csv", "pdf")
            + _with_files("/api/reports/closing-date-exceptions", "csv", "pdf")
            + _with_files("/api/reports/adjusting-entries", "csv", "pdf")
            + (
                ("GET", "/api/reports/accountants-package"),
                ("GET", "/api/reports/accountants-package/manifest"),
            ),
        ),
        Group(
            "Tax lines",
            "Each account's line on the return, the return's figures by "
            "line, Schedule C, and the worksheets behind them.",
            (
                ("GET", "/api/tax/mappings"),
                ("GET", "/api/tax/return"),
                ("GET", "/api/tax/return/csv"),
                ("GET", "/api/tax/schedule-c"),
                ("GET", "/api/tax/schedule-c/csv"),
                ("GET", "/api/tax/worksheets"),
                ("GET", "/api/tax/worksheets/{worksheet}"),
            ),
        ),
        Group(
            "Tax forms",
            "The figures and the PDFs of the 1099s and Form 1096, the W-2s, "
            "Forms 940 and 941, state unemployment wages, the payroll tax "
            "liability, the local tax report, and the sales tax collected. "
            "For the 1099s, the vendors with their addresses and tax IDs, "
            "and what each was paid. An employee's Social Security number "
            "is given as its last four digits.",
            (
                ("GET", "/api/vendors"),
                ("GET", "/api/vendors/{vendor_id}/payment-history"),
                ("GET", "/api/reports/1099-summary"),
                ("GET", "/api/tax-forms/1099"),
                ("GET", "/api/tax-forms/1099/{vendor_id}/pdf"),
                ("GET", "/api/tax-forms/1096/pdf"),
                ("GET", "/api/tax-forms/1099-misc"),
                ("GET", "/api/tax-forms/1099-misc/{vendor_id}/pdf"),
                ("GET", "/api/tax-forms/1096-misc/pdf"),
                ("GET", "/api/tax-forms/w2"),
                ("GET", "/api/tax-forms/w2/{employee_id}"),
                ("GET", "/api/tax-forms/w2/{employee_id}/pdf"),
                ("GET", "/api/tax-forms/w2-box12"),
                ("GET", "/api/tax-forms/940"),
                ("GET", "/api/tax-forms/940/pdf"),
                ("GET", "/api/tax-forms/941"),
                ("GET", "/api/tax-forms/941/pdf"),
                ("GET", "/api/tax-forms/sui"),
                ("GET", "/api/tax-forms/liability"),
                ("GET", "/api/tax-forms/work-state-missing"),
                ("GET", "/api/payroll/local-tax/report"),
                ("GET", "/api/payroll/local-tax/report/csv"),
            )
            + _with_files("/api/reports/sales-tax", "csv", "pdf"),
        ),
        Group(
            "Fixed assets",
            "The asset register with each asset's cost, method, life and "
            "depreciation to date, and the register checked against the "
            "ledger.",
            (
                ("GET", "/api/fixed-assets"),
                ("GET", "/api/fixed-assets/{asset_id}"),
                ("GET", "/api/fixed-assets/types"),
                ("GET", "/api/fixed-assets/reports/reconciliation"),
            ),
        ),
        Group(
            "Adjusting entries",
            "Read the journal, post an entry, and void one this token "
            "posted. The only writes in the pack.",
            (
                ("GET", "/api/journal"),
                ("GET", "/api/journal/{entry_id}"),
                ("POST", "/api/journal"),
                ("POST", "/api/journal/{entry_id}/void"),
            ),
        ),
    ),
    not_in_it=(
        "Employee records, pay runs and pay stubs: the forms above carry "
        "what a return needs from payroll.",
        "Changing an account, a tax line or a fixed asset: the preparer "
        "tells the bookkeeper, or posts a journal entry.",
        "Invoices, bills and customers as records: the statements and the "
        "general ledger carry their figures.",
        "Adding or changing a vendor.",
    ),
)


# Built from the pack above, so a read added there is in both.
TAX_PREPARATION_READ_ONLY = Pack(
    key="tax-preparation-read-only",
    title="Read-only tax preparation",
    version=1,
    about=(
        "For a program that fills in tax forms or checks the year's figures "
        "and changes nothing: everything the Tax preparation pack reads, "
        "and none of what it posts."
    ),
    role="readonly",
    permissions=("allow_tax_forms",),
    groups=_reads_only(
        TAX_PREPARATION.groups,
        {
            "Adjusting entries": (
                "The journal",
                "The journal entries, adjusting entries among them, and one "
                "entry with its lines.",
            )
        },
    ),
    not_in_it=(
        "Any change to the books: a program that posts adjusting entries "
        "takes the Tax preparation pack.",
        "Employee records, pay runs and pay stubs: the forms above carry "
        "what a return needs from payroll.",
        "Invoices, bills and customers as records: the statements and the "
        "general ledger carry their figures.",
    ),
)


PAYROLL_SERVICER = Pack(
    key="payroll-servicer",
    title="Payroll servicer",
    version=1,
    about=(
        "For a program that runs a company's payroll from outside: it keeps "
        "the employees and what they are paid, takes the hours, runs and "
        "processes pay runs, and produces the quarter's and the year's "
        "payroll forms."
    ),
    role="bookkeeper",
    permissions=("allow_payroll",),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, what this "
            "pack holds, the accounts payroll posts to, and the states the "
            "app has withholding tables for.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
                ("GET", "/api/accounts"),
                ("GET", "/api/settings/payroll-accounts"),
                ("GET", "/api/payroll/states"),
            ),
        ),
        Group(
            "Employees",
            "List, read, add and change an employee, and read or set the "
            "pay for the year so far when payroll starts mid-year. A Social "
            "Security number is given as its last four digits.",
            (
                ("GET", "/api/employees"),
                ("POST", "/api/employees"),
                ("GET", "/api/employees/{emp_id}"),
                ("PUT", "/api/employees/{emp_id}"),
                ("GET", "/api/employees/{emp_id}/ytd"),
                ("GET", "/api/employees/{emp_id}/opening-ytd"),
                ("PUT", "/api/employees/{emp_id}/opening-ytd"),
                ("GET", "/api/payroll/opening-ytd"),
                ("GET", "/api/payroll/opening-ytd/template"),
                ("POST", "/api/payroll/opening-ytd/import"),
            ),
        ),
        Group(
            "What a person is paid and what comes out of it",
            "Kinds of earnings, benefits and who is enrolled in them, and "
            "garnishments.",
            (
                ("GET", "/api/payroll/earnings-types"),
                ("POST", "/api/payroll/earnings-types"),
                ("GET", "/api/payroll/earnings-types/{type_id}"),
                ("PUT", "/api/payroll/earnings-types/{type_id}"),
                ("GET", "/api/benefits/codes"),
                ("POST", "/api/benefits/codes"),
                ("GET", "/api/benefits/codes/{code_id}"),
                ("PUT", "/api/benefits/codes/{code_id}"),
                ("GET", "/api/benefits/codes/{code_id}/rates"),
                ("POST", "/api/benefits/codes/{code_id}/rates"),
                ("GET", "/api/benefits/enrollments"),
                ("POST", "/api/benefits/enrollments"),
                ("PUT", "/api/benefits/enrollments/{enrollment_id}"),
                ("GET", "/api/benefits/employee/{emp_id}/resolved"),
                ("GET", "/api/benefits/ytd"),
                ("GET", "/api/deductions/garnishments"),
                ("POST", "/api/deductions/garnishments"),
                ("POST", "/api/deductions/garnishments/{order_id}/end"),
            ),
        ),
        Group(
            "Hours",
            "Time entries: list, add, change, and the totals for a period. An "
            "approved entry takes no change (409) until a person rejects it in "
            "the app; a field sent back as it stands is no change.",
            (
                ("GET", "/api/time-entries"),
                ("POST", "/api/time-entries"),
                ("PUT", "/api/time-entries/{entry_id}"),
                ("GET", "/api/time-entries/summary"),
            ),
        ),
        Group(
            "Pay runs",
            "Make a pay run, read it, process it (which posts it to the "
            "books), void it, read a pay stub, work a net amount back to its "
            "gross, and the payroll register.",
            (
                ("GET", "/api/payroll"),
                ("POST", "/api/payroll"),
                ("GET", "/api/payroll/{run_id}"),
                ("POST", "/api/payroll/{run_id}/process"),
                ("POST", "/api/payroll/{run_id}/void"),
                ("GET", "/api/payroll/{run_id}/paystub/{stub_id}"),
                ("POST", "/api/payroll/gross-up"),
                ("GET", "/api/payroll/register"),
                ("GET", "/api/payroll/register/csv"),
            ),
        ),
        Group(
            "What is owed",
            "The payroll tax liability, benefit amounts to remit, and local "
            "taxes withheld, by collector.",
            (
                ("GET", "/api/tax-forms/liability"),
                ("GET", "/api/benefits/remittance"),
                ("GET", "/api/payroll/local-tax/jurisdictions"),
                ("GET", "/api/payroll/local-tax/report"),
                ("GET", "/api/payroll/local-tax/report/csv"),
            ),
        ),
        Group(
            "The quarter's and the year's forms",
            "Forms 941 and 940, state unemployment wages, W-2s and the W-3: "
            "the figures, the PDFs, generating a form into the form history, "
            "and checking a kept form against the books.",
            (
                ("GET", "/api/tax-forms/941"),
                ("GET", "/api/tax-forms/941/pdf"),
                ("GET", "/api/tax-forms/940"),
                ("GET", "/api/tax-forms/940/pdf"),
                ("GET", "/api/tax-forms/sui"),
                ("GET", "/api/tax-forms/w2"),
                ("GET", "/api/tax-forms/w2/{employee_id}"),
                ("GET", "/api/tax-forms/w2/{employee_id}/pdf"),
                ("GET", "/api/tax-forms/w2-box12"),
                ("PUT", "/api/tax-forms/w2/{employee_id}/box12"),
                ("GET", "/api/tax-forms/work-state-missing"),
                ("POST", "/api/payroll/forms/941/{year}/{quarter}"),
                ("POST", "/api/payroll/forms/941/{year}/{quarter}/pdf"),
                ("GET", "/api/payroll/forms/941/{year}/{quarter}/pdf"),
                ("POST", "/api/payroll/forms/940/{year}"),
                ("POST", "/api/payroll/forms/940/{year}/pdf"),
                ("GET", "/api/payroll/forms/940/{year}/pdf"),
                ("POST", "/api/payroll/forms/w2/{emp_id}"),
                ("POST", "/api/payroll/forms/w2/{emp_id}/pdf"),
                ("GET", "/api/payroll/forms/w2/{emp_id}/pdf"),
                ("POST", "/api/payroll/forms/w3/{year}"),
                ("POST", "/api/payroll/forms/w3/{year}/pdf"),
                ("GET", "/api/payroll/forms/w3/{year}/pdf"),
                ("GET", "/api/document-audits"),
                ("GET", "/api/document-audits/{audit_id}"),
                ("GET", "/api/document-audits/{audit_id}/check"),
            ),
        ),
    ),
    not_in_it=(
        "Direct deposit: the bank file holds every employee's full account "
        "number and stays with an administrator signed in to the app.",
        "An employee's bank accounts, documents, E-Verify case and portal " "sign-in.",
        "Deleting an employee, a pay run, a kind of earnings, a benefit or "
        "a garnishment.",
        "Paid time off and union payroll: both have operations of their "
        "own, to be packs of their own.",
        "Invoices, bills, banking and the rest of the daily books.",
    ),
)


RECEIPT_CAPTURE = Pack(
    key="receipt-capture",
    title="Receipt capture",
    version=1,
    about=(
        "For a program that captures receipts from outside: it looks up the "
        "accounts and the coding a receipt is posted to, finds the vendor or "
        "adds one, uploads the receipt image, and posts the expense. It can "
        "void or replace an expense, and read the register to see whether "
        "the payment is already there."
    ),
    role="bookkeeper",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Accounts and coding",
            "Every account with its type and its number, the detail types, "
            "and the classes, jobs and cost codes a receipt can be coded to.",
            (
                ("GET", "/api/accounts"),
                ("GET", "/api/accounts/{account_id}"),
                ("GET", "/api/accounts/detail-types"),
                ("GET", "/api/classes"),
                ("GET", "/api/jobs"),
                ("GET", "/api/cost-codes"),
            ),
        ),
        Group(
            "Vendors",
            "List and read vendors, check a name for a duplicate, and add a "
            "vendor the books do not have yet.",
            (
                ("GET", "/api/vendors"),
                ("GET", "/api/vendors/check-duplicate"),
                ("GET", "/api/vendors/{vendor_id}"),
                ("POST", "/api/vendors"),
            ),
        ),
        Group(
            "Expenses and receipt images",
            "List and read expenses, upload a receipt image to hold until "
            "the expense is posted, post an expense with that image, and "
            "void or replace one.",
            (
                ("GET", "/api/expenses"),
                ("GET", "/api/expenses/{expense_id}"),
                ("POST", "/api/expenses"),
                ("POST", "/api/expenses/{expense_id}/void"),
                ("POST", "/api/expenses/{expense_id}/replace"),
                ("POST", "/api/attachments/pending"),
            ),
        ),
        Group(
            "The register",
            "The bank and card register, to see whether a receipt's payment "
            "is already recorded as a register entry.",
            (("GET", "/api/banking/check-register"),),
        ),
    ),
    # a receipt tool matches a vendor by name; it has no use for the number
    withholds=(VENDOR_TAX_ID,),
    not_in_it=(
        "A vendor's tax ID: a token limited to this pack reads every vendor "
        "without it.",
        "Deleting a vendor, an expense, an account or anything else.",
        "Changing a vendor or deleting one: the pack adds a vendor it "
        "cannot find, and leaves the rest to the bookkeeper.",
        "CSV and bank imports, and matching a bank-feed line to what is "
        "in the books.",
        "Bills, credit-card charges, refunds and vendor credits.",
        "Payroll, tax forms and the rest of the books.",
    ),
)


JOB_COST_REPORTING = Pack(
    key="job-cost-reporting",
    title="Job cost reporting",
    version=1,
    about=(
        "For a program that reports on a contractor's jobs from outside: an "
        "owner's dashboard, or the work-in-progress schedule a surety, a "
        "lender or an outside accountant asks for. It reads each job's "
        "contract, budget, committed cost, cost to date and billing as "
        "totals, not line by line, and changes nothing. Several of the "
        "reports are for a company whose type is Construction; any other "
        "company is told so."
    ),
    role="readonly",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Jobs and cost codes",
            "Every job with its customer and status, one job with its "
            "figures, its contract and schedule of values, and the cost "
            "codes and cost types the figures are kept by.",
            (
                ("GET", "/api/jobs"),
                ("GET", "/api/jobs/{job_id}"),
                ("GET", "/api/jobs/{job_id}/contract"),
                ("GET", "/api/cost-codes"),
                ("GET", "/api/cost-codes/tree"),
                ("GET", "/api/cost-types"),
            ),
        ),
        Group(
            "Budget and cost",
            "A job's budget and its cost by cost code, as CSV or PDF files, "
            "and across jobs: budget against actual, profitability with each "
            "job's unbilled costs as one figure, and cost by vendor. The "
            "profitability reads end with a No job row: the income and costs "
            "tagged to no job, in total, so their totals are the company's.",
            (
                ("GET", "/api/jobs/{job_id}/budgets"),
                ("GET", "/api/jobs/{job_id}/cost-tree/csv"),
                ("GET", "/api/jobs/{job_id}/cost-tree/pdf"),
                ("GET", "/api/jobs/budget-vs-actual"),
                ("GET", "/api/reports/job-budget-vs-actual/csv"),
                ("GET", "/api/reports/job-budget-vs-actual/pdf"),
                ("GET", "/api/jobs/profitability"),
            )
            + _with_files("/api/reports/job-profitability", "csv", "pdf")
            + _with_files("/api/reports/job-cost-by-vendor", "csv", "pdf"),
        ),
        Group(
            "Work in progress and the forecast",
            "The work-in-progress schedule with its over and under billing, "
            "and what each job still has to spend.",
            _with_files("/api/reports/wip-schedule", "csv", "pdf")
            + _with_files("/api/reports/cost-to-complete", "csv", "pdf")
            + (("GET", "/api/jobs/{job_id}/cost-to-complete-forecast"),)
            + _with_files("/api/reports/cost-to-complete-forecast", "csv", "pdf"),
        ),
        Group(
            "Commitments and change orders",
            "What has been bought out against the budget, each commitment "
            "with what is billed and what remains, and the change orders, "
            "approved and still waiting.",
            (("GET", "/api/jobs/{job_id}/buyout"),)
            + _with_files("/api/reports/buyout", "csv", "pdf")
            + _with_files("/api/reports/commitment-status", "csv", "pdf")
            + _with_files("/api/reports/change-order-log", "csv", "pdf")
            + _with_files("/api/reports/pending-change-order-log", "csv", "pdf"),
        ),
        Group(
            "Retainage and equipment",
            "Retainage held, and what each piece of equipment earned against "
            "what it cost, one row for each.",
            _with_files("/api/reports/retainage", "csv", "pdf")
            + (("GET", "/api/reports/equipment-earnings"),),
        ),
    ),
    not_in_it=(
        "Any change to the books, the work-in-progress adjusting entry "
        "included: an accountant posts that in the app.",
        "Job cost entries, a job's transactions and the cost detail line by "
        "line: the pack gives cost by job, cost code, cost type and vendor.",
        "The unbilled costs one by one, and the equipment report's detail and "
        "files, which list its job cost entries.",
        "Profit and loss by job, which is the company's whole income "
        "statement account by account.",
        "Employees, time entries and payroll.",
        "Invoices, bills, purchase orders and change orders as records: the "
        "reports carry their figures.",
    ),
)


CERTIFIED_PAYROLL_FILING = Pack(
    key="certified-payroll-filing",
    title="Certified payroll filing",
    version=1,
    about=(
        "For a program that files certified payroll from outside, such as a "
        "prevailing-wage reporting portal: it finds the jobs marked for "
        "certified payroll and reads each week's report. The report names "
        "every employee on the job with the hours, the rate and the pay of "
        "the week, as the filing does. It changes nothing in the books."
    ),
    role="bookkeeper",
    permissions=("allow_payroll",),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Covered jobs",
            "The jobs marked for certified payroll with their project "
            "details, one job with its weeks, and the wage determinations "
            "that govern them. The read of one job answers for a job that is "
            "not marked too, with its name, site and number and no money.",
            (
                ("GET", "/api/union/certified/jobs"),
                ("GET", "/api/union/certified/jobs/{job_id}"),
                ("GET", "/api/union/certified/determinations"),
            ),
        ),
        Group(
            "The weekly report",
            "One job's report for one week, read from the processed pay runs, "
            "as figures and as CSV or PDF files. A Social Security number is "
            "given as its last four digits. A program's download saves "
            "nothing: the week is not saved or marked as printed. The plan "
            "credits read gives what the company pays per hour toward benefit "
            "plans for every employee who has a credit, not only those on a "
            "covered job.",
            _with_files("/api/union/certified/report", "csv", "pdf")
            + (("GET", "/api/union/certified/plan-credits"),),
        ),
    ),
    not_in_it=(
        "The company's jobs with their contract amounts, costs and profit.",
        "Marking a job for certified payroll, and setting a classification "
        "or a benefit plan credit.",
        "The week's Statement of Compliance and who signs it: a person signs "
        "it in the app, and the report carries what was saved.",
        "Employee records, time entries, pay runs and pay stubs: a program "
        "that runs payroll takes the Payroll servicer pack.",
    ),
)


ESTIMATING_HAND_OFF = Pack(
    key="estimating-hand-off",
    title="Estimating hand-off",
    version=1,
    about=(
        "For a takeoff or estimating program: it looks up the customer, the "
        "job, the cost codes and the items a bid is priced against, adds a "
        "customer or a job the books do not have yet, and puts the finished "
        "estimate in the books with its file. A revised price arrives as a "
        "new estimate; a person accepts one in the app."
    ),
    role="bookkeeper",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Customers and jobs",
            "List customers and jobs, read one customer, check a customer's "
            "name for a duplicate, and add a customer or a job the books do "
            "not have. The customer reads carry the balance, the credit limit "
            "and the tax ID, and the job list the contract amount. Adding a "
            "customer can also set a credit limit, a tax exemption, a parent "
            "customer to bill with and a Stripe customer id; adding a job can "
            "also set a contract amount, a status, awarded or closed "
            "included, and a tax exemption.",
            (
                ("GET", "/api/customers"),
                ("GET", "/api/customers/check-duplicate"),
                ("GET", "/api/customers/{customer_id}"),
                ("POST", "/api/customers"),
                ("GET", "/api/jobs"),
                ("POST", "/api/jobs"),
            ),
        ),
        Group(
            "Cost codes and items",
            "The cost codes, cost types and trade packages an estimate's "
            "lines are coded to, and the items with their prices and costs.",
            (
                ("GET", "/api/cost-codes"),
                ("GET", "/api/cost-codes/tree"),
                ("GET", "/api/cost-types"),
                ("GET", "/api/trade-packages"),
                ("GET", "/api/items"),
                ("GET", "/api/items/{item_id}"),
            ),
        ),
        Group(
            "Estimates",
            "List and read estimates, read one as a PDF, upload a file to "
            "hold until the estimate is saved, and create an estimate with "
            "its lines and that file. A file no estimate names cannot be "
            "taken back through the pack: it goes on no record, no other "
            "sign-in or token can use it, it cannot be used after 24 hours, "
            "and the next upload after that deletes it.",
            (
                ("GET", "/api/estimates"),
                ("GET", "/api/estimates/{estimate_id}"),
                ("GET", "/api/estimates/{estimate_id}/pdf"),
                ("POST", "/api/attachments/pending"),
                ("POST", "/api/estimates"),
            ),
        ),
    ),
    not_in_it=(
        "Changing an estimate: the same operation can accept it. A person "
        "voids the one a new estimate replaces.",
        "Accepting an estimate, turning it into an invoice, marking it lost, "
        "voiding it or emailing it.",
        "Changing or deleting a customer, a job, a cost code or an item.",
        "A job's cost, profit, budget, contract terms and schedule of "
        "values. The contract amount is the exception: the job list gives it "
        "and adding a job can set it.",
        "Any limit on what a new customer or job is saved with, the credit "
        "limit, contract amount, status and tax exemption included: a pack "
        "limits which operations a program calls, not what it sends.",
        "Deleting a file it uploaded by mistake.",
        "Invoices, bills, banking, payroll and the rest of the books.",
    ),
)


PROGRESS_BILLING = Pack(
    key="progress-billing",
    title="Progress billing and change orders",
    version=1,
    about=(
        "For the contractor's own project management program: it "
        "reads a job's contract and schedule of values, prices change orders "
        "and sends them for an answer, and fills in the month's pay "
        "application. A person approves both in the app: approving a change "
        "order moves the contract, and approving a pay application makes the "
        "invoice. The reads carry the contractor's cost, markup and margin, "
        "and every customer and purchase order, so it is not for a program "
        "an owner signs in to."
    ),
    role="bookkeeper",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "The job and its contract",
            "Customers and jobs, a job's contract with its schedule of values "
            "and the deposits its owner paid, the cost codes and cost types a "
            "change is priced by, and the purchase orders and subcontracts a "
            "sub's change order is written against.",
            (
                ("GET", "/api/customers"),
                ("GET", "/api/customers/{customer_id}"),
                ("GET", "/api/jobs"),
                ("GET", "/api/jobs/{job_id}"),
                ("GET", "/api/jobs/{job_id}/contract"),
                ("GET", "/api/jobs/{job_id}/deposits"),
                ("GET", "/api/cost-codes"),
                ("GET", "/api/cost-types"),
                ("GET", "/api/purchase-orders"),
                ("GET", "/api/purchase-orders/{po_id}"),
            ),
        ),
        Group(
            "Change orders",
            "List, read and print change orders and total the ones still "
            "waiting; create one, change it, submit it, revise a potential "
            "one and withdraw one the owner has not answered. Change, revise "
            "and withdraw also work on a change order a person already "
            "submitted, until it is approved or rejected: a changed one stays "
            "submitted with its new price, and a revised one is replaced by a "
            "new draft.",
            (
                ("GET", "/api/change-orders"),
                ("GET", "/api/change-orders/pending-summary"),
                ("GET", "/api/change-orders/{co_id}"),
                ("GET", "/api/change-orders/{co_id}/pdf"),
                ("POST", "/api/change-orders"),
                ("PUT", "/api/change-orders/{co_id}"),
                ("POST", "/api/change-orders/{co_id}/submit"),
                ("POST", "/api/change-orders/{co_id}/revise"),
                ("POST", "/api/change-orders/{co_id}/withdraw"),
            ),
        ),
        Group(
            "Pay applications",
            "List, read and print pay applications and the payments received "
            "on one; create one, fill in the period's work and stored "
            "materials, take in new schedule of values lines, and submit it. "
            "Changing one can also set the retainage percent, a retainage "
            "release, the sales tax, the deposit applied and the lien waiver "
            "status. Changing one also works on an application a person "
            "already submitted, until it is approved: it stays submitted with "
            "the new figures. Taking in lines changes a draft only. Making an "
            "application on a job whose contract sum has no type saved "
            "records the contract as a lump sum, with its original amount.",
            (
                ("GET", "/api/pay-applications"),
                ("GET", "/api/pay-applications/{app_id}"),
                ("GET", "/api/pay-applications/{app_id}/pdf"),
                ("GET", "/api/pay-applications/{app_id}/payments"),
                ("POST", "/api/pay-applications"),
                ("PUT", "/api/pay-applications/{app_id}"),
                ("POST", "/api/pay-applications/{app_id}/refresh-lines"),
                ("POST", "/api/pay-applications/{app_id}/submit"),
            ),
        ),
        Group(
            "Retainage and lien waivers",
            "The retainage held on each job, and the lien waivers given to "
            "the owner, to list and to print.",
            _with_files("/api/reports/retainage", "csv", "pdf")
            + (
                ("GET", "/api/lien-waivers"),
                ("GET", "/api/lien-waivers/{waiver_id}/pdf"),
            ),
        ),
    ),
    not_in_it=(
        "Approving, rejecting or voiding a change order, and making one from "
        "a potential change order.",
        "Approving, voiding or deleting a pay application.",
        "Making a lien waiver: it gives up a right, so a person makes it.",
        "Changing a job, its contract, its schedule of values, its deposits "
        "or a purchase order.",
        "Recording a payment, and invoices, bills, banking, payroll and the "
        "rest of the books.",
    ),
)


FIELD_TIME = Pack(
    key="field-time",
    title="Field time",
    version=1,
    about=(
        "For a time clock or crew app: it sends each worker's hours to the "
        "books, coded to a job and a cost code, and submits them. A person "
        "approves the hours in the app and posts them to the job."
    ),
    role="bookkeeper",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Who and what the hours are for",
            "The employees, the jobs and the cost codes. The employee list "
            "gives names, email, work state, hire date and how each is paid "
            "(hourly or salary), with the pay rate, tax elections and home "
            "address blank. The job list gives every job with its contract "
            "amount.",
            (
                ("GET", "/api/employees"),
                ("GET", "/api/jobs"),
                ("GET", "/api/cost-codes"),
            ),
        ),
        Group(
            "Time entries",
            "List the hours, every employee's, with their notes; send new "
            "ones; and submit them for approval. Send an Idempotency-Key "
            "with each new entry, and an entry sent again after a dropped "
            "connection is saved once. The hours are saved as sent, for any "
            "day and any employee, and wait as a draft. For an employee on a "
            "union sheet with an overtime rule, a new entry splits that "
            "week's hours again into regular and overtime, approved ones "
            "included. Submitting works on an entry whatever its status, "
            "apart from time an employee entered in the portal: one a person "
            "approved or rejected goes back to waiting for approval.",
            (
                ("GET", "/api/time-entries"),
                ("POST", "/api/time-entries"),
                ("POST", "/api/time-entries/{entry_id}/submit"),
            ),
        ),
    ),
    not_in_it=(
        "Approving, rejecting or deleting hours, and posting them to a job.",
        "Changing an entry: the same operation changes hours a person already "
        "approved, and leaves them approved. A person corrects an entry in "
        "the app.",
        "Pay rates, pay runs, time off and the rest of payroll.",
        "Adding or changing an employee, a job or a cost code.",
        "Invoices, bills, banking and the rest of the books.",
    ),
)


SUBCONTRACTOR_COMPLIANCE = Pack(
    key="subcontractor-compliance",
    title="Subcontractor compliance",
    version=1,
    about=(
        "For a tracker that collects subcontractors' certificates of "
        "insurance, W-9s and lien waivers: it reads what is on file and what "
        "is missing, and records what came in. Where the company lets "
        "SlowBooks Pro hold bills for missing paperwork, recording a paper "
        "lifts the hold SlowBooks Pro placed for it, so the bill can be paid. "
        "A hold a person placed stays until a person releases it."
    ),
    role="bookkeeper",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Paperwork on file",
            "Every vendor's name, W-9, trade license and certificate of "
            "insurance, and no tax ID, address or balance; change those facts "
            "for one vendor; and the Compliance report, for a company whose "
            "type is Construction, which lists what is missing or running "
            "out, with the number and total of each paid bill whose waiver "
            "status is not settled. The report goes by the status on the bill "
            "itself, so a bill stays on it after a waiver is recorded, until "
            "a person changes that status. An expired date or a W-9 taken off "
            "holds that vendor's open bills where the company allows it, and "
            "a current one lifts that hold.",
            (
                ("GET", "/api/vendors/compliance"),
                ("GET", "/api/vendors/{vendor_id}/compliance"),
                ("PATCH", "/api/vendors/{vendor_id}/compliance"),
                ("GET", "/api/reports/compliance"),
            ),
        ),
        Group(
            "Lien waivers and notices received",
            "The jobs, with their contract amounts; the lien waivers and lien "
            "notices received; upload the signed paper, then record the "
            "waiver or notice with it. An unconditional waiver lifts the hold "
            "SlowBooks Pro placed for want of it. A waiver that names no bill "
            "covers the job's paid bills up to its through date, or all of "
            "them when it is final. A notice that asks for a joint check can "
            "hold that subcontractor's bills on the job. A file nothing names "
            "cannot be used after 24 hours, and the next upload after that "
            "deletes it.",
            (
                ("GET", "/api/jobs"),
                ("GET", "/api/incoming-lien-waivers"),
                ("GET", "/api/lien-notices"),
                ("POST", "/api/attachments/pending"),
                ("POST", "/api/incoming-lien-waivers"),
                ("POST", "/api/lien-notices"),
            ),
        ),
    ),
    not_in_it=(
        "Releasing a hold, placing one, and paying a bill.",
        "Applying the program's holds to every bill: the same operation also "
        "lifts holds.",
        "The vendor's own record, with its tax ID, address and balance, and "
        "adding a vendor or marking one a subcontractor.",
        "Changing or deleting a waiver or a notice, and reading or deleting " "a file.",
        "Bills and purchase orders, the lien waivers given to an owner, "
        "banking, payroll and the rest of the books.",
    ),
)


ROUTE_SALES = Pack(
    key="route-sales",
    title="Route sales",
    version=1,
    about=(
        "For an app a route-sales driver carries: it looks up customers and "
        "items, writes invoices and credit memos, records payments, counts "
        "the stock, and syncs with the company's own SlowBooks Pro. What it "
        "writes is entered in the books at once, with no person approving "
        "it. The reads carry every customer with its balance, every item "
        "with its cost, and the chart of accounts with each account's "
        "balance, so the token belongs on a device the company trusts."
    ),
    role="bookkeeper",
    permissions=(),
    groups=(
        Group(
            "Start",
            "Who the token is, which version of the app answered, and what "
            "this pack holds.",
            (
                ("GET", "/api/whoami"),
                ("GET", "/api/system"),
                ("GET", "/api/packs"),
                ("GET", "/api/packs/{key}"),
            ),
        ),
        Group(
            "Customers",
            "The customers on the route, each with its address, terms and "
            "balance; add one met on the route, and change one's details.",
            (
                ("GET", "/api/customers"),
                ("GET", "/api/customers/{customer_id}"),
                ("POST", "/api/customers"),
                ("PUT", "/api/customers/{customer_id}"),
            ),
        ),
        Group(
            "Items and stock",
            "The items with their prices and quantities on hand, and one "
            "item's stock movements, newest first. After a count, correct "
            "one item's quantity, or several items in one adjustment, and "
            "list the adjustments of several items already made. Each "
            "adjustment posts a journal entry.",
            (
                ("GET", "/api/items"),
                ("GET", "/api/items/{item_id}/movements"),
                ("POST", "/api/items/{item_id}/adjust"),
                ("GET", "/api/inventory/adjustments"),
                ("POST", "/api/inventory/adjustments"),
            ),
        ),
        Group(
            "Invoices",
            "List and read invoices; write one, change one and void one. "
            "Send an Idempotency-Key with each new invoice, and an invoice "
            "sent again after a dropped connection is made once. An invoice "
            "takes the next number in the company's series and, unless it is "
            "sent as a draft, is entered in the books and takes its items "
            "off the stock on hand. A draft waits for a person to post it "
            "in the app.",
            (
                ("GET", "/api/invoices"),
                ("GET", "/api/invoices/{invoice_id}"),
                ("POST", "/api/invoices"),
                ("PUT", "/api/invoices/{invoice_id}"),
                ("POST", "/api/invoices/{invoice_id}/void"),
            ),
        ),
        Group(
            "Credit memos",
            "List and read credit memos; write one for goods a customer "
            "gives back, apply it to an invoice of the same customer, and "
            "void one. Send an Idempotency-Key with each new credit memo and "
            "each application, and one sent again is made, or applied, once. "
            "A credit memo for returned stock puts the quantity back on "
            "hand.",
            (
                ("GET", "/api/credit-memos"),
                ("GET", "/api/credit-memos/{cm_id}"),
                ("POST", "/api/credit-memos"),
                ("POST", "/api/credit-memos/{cm_id}/apply"),
                ("POST", "/api/credit-memos/{cm_id}/void"),
            ),
        ),
        Group(
            "Payments",
            "List and read the payments received, and record one against "
            "the invoices it pays. Send an Idempotency-Key with each new "
            "payment, and a payment sent again is recorded once.",
            (
                ("GET", "/api/payments"),
                ("GET", "/api/payments/{payment_id}"),
                ("POST", "/api/payments"),
            ),
        ),
        Group(
            "The chart of accounts",
            "Every account with its type, its number and its balance, for "
            "the account a payment is deposited to and the income account "
            "of a line.",
            (("GET", "/api/accounts"),),
        ),
        Group(
            "The company's sales defaults",
            "The company's name, address and contact lines as a ticket "
            "prints them, its currency, the default terms and sales tax "
            "rate, whether a new line starts taxable, the invoice number "
            "prefix, whether quantities may be fractions, whether a sale "
            "past the stock on hand is refused, and the account payments "
            "are deposited to. It is the part of the settings such an app "
            "needs, and nothing else of them.",
            (("GET", "/api/settings/sales-defaults"),),
        ),
    ),
    not_in_it=(
        "Deleting anything: a customer, an item, a draft invoice.",
        "Voiding a payment, applying one again, refunding one and recording "
        "a returned one.",
        "Refunding a credit memo, and replacing one.",
        "Adding or changing an item or its price, and an account.",
        "Emailing or printing an invoice, posting a draft, writing one off, "
        "and late fees.",
        "The rest of the company's settings: the whole answer holds the "
        "company's tax ID, its bank routing number and its mail server, "
        "which an app on a phone has no use for.",
        "Estimates, sales receipts, bills, banking, payroll, reports and the "
        "rest of the books.",
    ),
)


PACKS: tuple[Pack, ...] = (
    TAX_PREPARATION,
    TAX_PREPARATION_READ_ONLY,
    PAYROLL_SERVICER,
    RECEIPT_CAPTURE,
    JOB_COST_REPORTING,
    CERTIFIED_PAYROLL_FILING,
    ESTIMATING_HAND_OFF,
    PROGRESS_BILLING,
    FIELD_TIME,
    SUBCONTRACTOR_COMPLIANCE,
    ROUTE_SALES,
)


def pack(key: str) -> Pack | None:
    return next((p for p in PACKS if p.key == key), None)


def pack_missing(key: str | None) -> bool:
    """A token's stored key names a pack this version of the app does not
    have. Such a token is refused everything: with its limit unknown, letting
    it through would let it do all its role may."""
    return key is not None and pack(key) is None


# The path parameters that are a word. Every other one in a pack is a whole
# number, and matches digits only: "/api/accounts/{account_id}" is then not
# also "/api/accounts/unused-seeded", an operation of its own that the pack
# does not list. tests/test_api_pack_tokens_1792.py holds this to the types
# the app's own routes give.
WORD_PARAMETERS = frozenset({"key", "worksheet"})

_PARAMETER_RE = re.compile(r"\{([^}]+)\}")


def path_pattern(template: str) -> re.Pattern:
    """A pack path as a pattern for a request's path: each {name} is one
    segment, never more. A converter ("{name:path}") would match across
    segments, and no pack path may use one."""
    out, at = [], 0
    for m in _PARAMETER_RE.finditer(template):
        name = m.group(1)
        if ":" in name:
            raise ValueError(f"a pack path cannot use a converter: {template}")
        out.append(re.escape(template[at : m.start()]))
        out.append("[^/]+" if name in WORD_PARAMETERS else "[0-9]+")
        at = m.end()
    out.append(re.escape(template[at:]))
    return re.compile("".join(out))


@lru_cache(maxsize=None)
def _patterns(p: Pack) -> dict[str, tuple[re.Pattern, ...]]:
    """The pack's patterns by method, compiled once."""
    by_method: dict[str, list[re.Pattern]] = {}
    for method, path in p.operations():
        by_method.setdefault(method, []).append(path_pattern(path))
    return {method: tuple(found) for method, found in by_method.items()}


def allows(p: Pack, method: str, path: str) -> bool:
    """The request is one of the pack's operations."""
    return any(rx.fullmatch(path) for rx in _patterns(p).get(method, ()))


# What a token limited to a pack is told, in the gate's 403.
def withheld(request, field: str) -> bool:
    """Whether the caller is a token limited to a pack that reads ``field``
    blank. A sign-in, and a token with no pack, are never held back here."""
    principal = getattr(request.state, "token_principal", None) or {}
    its_pack = pack(principal.get("pack") or "")
    return bool(its_pack and field in its_pack.withholds)


PACK_REFUSAL = (
    'The API token "{label}" is limited to the {title} pack, and this is not '
    "in the pack. GET /api/packs/{key} lists what is."
)
PACK_MISSING_REFUSAL = (
    'The API token "{label}" is limited to a pack this version of SlowBooks '
    'Pro does not have ("{key}"), so it is refused everything. Revoke it '
    "under Settings, API Tokens, and make a new one."
)


def described(p: Pack) -> dict:
    """The pack as GET /api/packs gives it."""
    return {
        "key": p.key,
        "title": p.title,
        "version": p.version,
        "about": p.about,
        "role": p.role,
        "permissions": list(p.permissions),
        "reads": len(p.reads()),
        "writes": len(p.writes()),
        "groups": [
            {
                "title": g.title,
                "about": g.about,
                "operations": [
                    {
                        "method": method,
                        "path": path,
                        "write": method not in READ_METHODS,
                    }
                    for method, path in g.operations
                ],
            }
            for g in p.groups
        ],
        "not_in_it": list(p.not_in_it),
    }


# What no pack may hold: a full Social Security number, a restore, the bank
# file and an employee's bank accounts, papers and portal sign-in, the
# installer, and the parts of the app that decide who may do what (tokens,
# users, sign-in, companies, backups, imports, the AI assistant's
# connection), and the combined reports, which read other company files
# (#1983). A token is never an administrator's (Settings refuses to make
# one), so most of these no token reaches today; the list keeps a pack from
# holding one whatever a later role or permission allows.
NEVER_IN_A_PACK = (
    r"^/api/employees/[^/]+/ssn(/|$)",  # a full Social Security number
    r"^/api/backups/restore(/|$)",  # replaces the whole company
    r"^/api/payroll/[^/]+/nacha(/|$)",  # every employee's bank account
    r"^/api/payroll/(?:[^/]+/)?stub-emails(/|$)",  # emails pay stubs out (#1950)
    r"^/api/employees/[^/]+/(bank-accounts|documents|everify)(/|$)",
    r"^/api/employees/[^/]+/portal-(token|access)(/|$)",  # a sign-in
    r"^/api/system/app-update(/|$)",  # downloads and opens an installer
    r"^/api/system/auto-update(/|$)",  # lets the computer update itself
    r"^/api/system/activity$",  # the page's own: someone is at the screen
    r"^/api/(tokens|users|auth|companies|company-file)(/|$)",
    r"^/api/(backups|migration|switchboard)(/|$)",
    r"^/api/reports/combined-",  # reads other company files (#1983)
)
