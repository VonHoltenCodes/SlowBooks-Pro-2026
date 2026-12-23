# ============================================================================
# Migrate from QuickBooks Online — without the Intuit API.
#
# QuickBooks Online's own Export data (the gear → Tools → Export data) hands
# every user a zip of Excel workbooks: the reports Balance Sheet, Profit and
# Loss, Trial Balance, General Ledger and Journal, and the lists Customers,
# Vendors and Employees. No Intuit developer app, no production keys, no
# questionnaire: the route Intuit's developer portal made impractical for a
# bookkeeper connecting their own books (the API connector was retired in
# 2.23.2 for that reason).
#
# This dialect feeds the shared migration engine (migration_common):
#   coa  the Balance Sheet and the P&L, one text — every leaf with a figure
#        is an account, typed by the section it sits under, a sub-account
#        named Parent:Child as QuickBooks writes it elsewhere; with account
#        numbers on, the number is the account's and the Journal's "1010
#        Parent:Child" spelling is the path (#767); the Account List report
#        beside the zip, when given, is the chart first (coa_list)
#   gl_order  the General Ledger's account headings, in chart order: they
#        place the zero-balance accounts the statements and the Trial
#        Balance leave off (#767)
#   gl   the Journal — one block per transaction: a dated first line, its
#        split lines, a totals row, a blank row
#   tb   the Trial Balance — and the basis its footer names
#   customers / vendors / employees — the contact lists, names as
#        QuickBooks has them (an employee's name and contact details only:
#        the export carries nothing of pay or payroll)
#   ar_aging  the A/R Aging Detail report, a download of its own beside the
#        zip (Reports → A/R Aging Detail → Export to Excel): the invoices
#        still open and the customer payments not yet applied. The Journal
#        posts them to the export's own receivable account as history; they
#        are carried over to 1100 Accounts Receivable as documents, so the
#        aging and every customer's balance are right. When the report
#        carries all the Journal leaves there, that account is 1100 itself
#        (no empty one beside it, #704); otherwise they are moved from it.
#        An invoice the Journal holds at a larger total comes at that total
#        with a payment for the part paid (#711).
#   ap_aging  the A/P Aging Detail report, the same kind of download
#        (Reports → A/P Aging Detail → Export to Excel): the bills still open,
#        the vendor credits and the bill payments not yet applied. They are
#        carried onto 2000 as documents with no posting of their own, the
#        history having put their balance there, so the A/P aging and every
#        vendor's balance are right (#713).
#
# The export's payable account ("Accounts Payable (A/P)") is 2000 Accounts
# Payable here, its balance on the control, no second account made (#704).
#
# The bundle's quirks, read as they come: a leading blank column on the
# journal and the lists, every figure as formula text ("=23683.16", the
# engine's parse_amount strips it), labels indented by three spaces per
# level, "Total …" rows and report arithmetic (Net Income …) that are not
# accounts, memo-only rows inside a block, and a footer that says which
# basis the reports were run on. A Trial Balance on the cash basis cannot
# be checked against the Journal, which is accrual by nature: it is set
# aside with a note rather than mistaken for opening balances.
#
# Built against a real export (a 24-year company, 9,510 transactions, every
# block balanced to the cent) and that company's A/R Aging Detail report
# (every open invoice and unapplied payment matched to its Journal block,
# the report's total equal to what the Journal leaves on receivables); the
# fixtures in tests/fixtures/qbo_export/ are invented books in that layout.
# Nothing of the real files is here.
# ============================================================================

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal

from sqlalchemy.orm import Session, joinedload

from app.models.accounts import Account, AccountType, DetailType
from app.models.contacts import Customer, Vendor
from app.services.account_label import label_for
from app.services.migration_common import (
    _missing_problem,
    account_paths,
    books_by_name,
    dry_run_bundle,
    is_unknown_account_error,
    numbered_aliases,
    parse_amount,
    parse_date,
    planned_sub_account_note,
    run_import_bundle,
    spec_path,
    strip_code_suffix,
)
from app.services.safe_errors import DataProblem
from app.services.two_tense import TwoTense, as_done

LABEL = "QuickBooks Online export"
SOURCE_TYPE = "qbo_export_import"
_DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y")

# Filenames as the export names them (Balance_sheet.xlsx …), and as people
# save them. Order matters: "journal" before "general" (General_ledger is
# the journal again, by account, and is left alone).
_KINDS = (
    # A report downloaded beside the bundle, named by QuickBooks
    # "<Company>_A_R_Aging_Detail_Report.xlsx": before "customer" and
    # "vendor", which an aging report's name may carry too.
    ("aging", "ar_aging"),
    ("balance_sheet", "coa"),
    ("balance sheet", "coa"),
    ("balancesheet", "coa"),
    ("profit_and_loss", "coa"),
    ("profit and loss", "coa"),
    ("profitandloss", "coa"),
    # the Account List report (Reports → Account List → Export to Excel),
    # a download of its own beside the zip: the chart with every account's
    # number, type and description (#767)
    ("account_list", "coa_list"),
    ("account list", "coa_list"),
    ("accountlist", "coa_list"),
    ("chart", "coa"),
    ("journal", "gl"),
    # the General Ledger repeats the Journal by account; its account
    # headings, in chart order, place the accounts the statements and the
    # Trial Balance leave off (#767)
    ("general_ledger", "gl_order"),
    ("general ledger", "gl_order"),
    ("generalledger", "gl_order"),
    ("trial", "tb"),
    ("customer", "customers"),
    ("vendor", "vendors"),
    ("supplier", "vendors"),
    # the Employee Contact List: names and contact details, no pay (#711)
    ("employee", "employees"),
    # The Customer Contact List under the company's own word for its
    # customers (Settings → Advanced → Customer label): Clients.xlsx,
    # Donors.xlsx, Members.xlsx. Last, so every other report's name wins.
    ("client", "customers"),
    ("donor", "customers"),
    ("guest", "customers"),
    ("member", "customers"),
    ("patient", "customers"),
    ("tenant", "customers"),
)

# The section a leaf sits under decides its type. "LIABILITIES AND EQUITY"
# decides nothing by itself; Liabilities and Equity below it do.
_SECTION_TYPES = {
    "assets": AccountType.ASSET,
    "liabilities": AccountType.LIABILITY,
    "equity": AccountType.EQUITY,
    "income": AccountType.INCOME,
    "other income": AccountType.INCOME,
    # above Gross Profit, as QuickBooks prints it (2.26 imported it as an
    # expense; deferred to the statements' change, #390)
    "cost of goods sold": AccountType.COGS,
    "expenses": AccountType.EXPENSE,
    "other expenses": AccountType.EXPENSE,
    # a nonprofit company's QuickBooks Online words for the same sections
    # (a Hacksburg export, 2.31.11: every account "sits under no section that
    # names its type" because its statement said Revenue and Expenditures)
    "revenue": AccountType.INCOME,
    "other revenue": AccountType.INCOME,
    "expenditures": AccountType.EXPENSE,
    "other expenditures": AccountType.EXPENSE,
    "net assets": AccountType.EQUITY,
}
_KIND_SECTIONS = {"bank accounts": "bank", "credit cards": "credit_card"}
# The reports' headings that name a detail type (#390); the innermost one an
# account sits under wins. Accounts Receivable / Payable hold only on 1100 /
# 2000, so an account under those headings takes the default here.
_DETAIL_SECTIONS = {
    "bank accounts": DetailType.BANK,
    "other current assets": DetailType.OTHER_CURRENT_ASSET,
    "fixed assets": DetailType.FIXED_ASSET,
    "other assets": DetailType.OTHER_ASSET,
    "credit cards": DetailType.CREDIT_CARD,
    "other current liabilities": DetailType.OTHER_CURRENT_LIABILITY,
    "long-term liabilities": DetailType.LONG_TERM_LIABILITY,
    "other income": DetailType.OTHER_INCOME,
    "other expenses": DetailType.OTHER_EXPENSE,
}
# The reports' own headings. A labelled row with no figure that is not one
# of these is a parent account whose children follow (QuickBooks shows a
# parent with no activity of its own as a bare heading over them).
_SECTIONS = {
    "assets",
    "current assets",
    "bank accounts",
    "accounts receivable",
    "other current assets",
    "fixed assets",
    "other assets",
    "liabilities and equity",
    "liabilities",
    "current liabilities",
    "accounts payable",
    "credit cards",
    "other current liabilities",
    "long-term liabilities",
    "equity",
    "income",
    "cost of goods sold",
    "expenses",
    "other income",
    "other expenses",
    "revenue",
    "expenditures",
    "other revenue",
    "other expenditures",
    "net assets",
    "liabilities and net assets",
}
# Report arithmetic that carries a figure but is not an account.
_ARITHMETIC = {
    "net income",
    "gross profit",
    "net operating income",
    "net other income",
    "retained earnings",
    # the nonprofit statement's words for the same lines
    "net revenue",
    "net operating revenue",
    "net other revenue",
}
_BASIS = re.compile(r"\b(cash|accrual)\s+basis\b", re.I)
# A label that carries QuickBooks Online's account number (Settings →
# Advanced → Chart of accounts → Enable account numbers): the number, a
# space, the name — "1010 Operating Checking", or "1012.001 Reserve" for an
# account numbered under its parent's number (#767).
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\s+(\S.*)$")
# What QuickBooks Online appends to a deleted account's name: "(deleted)",
# or "(deleted-1)" when more than one carried the name.
_DELETED = re.compile(r"\(deleted(?:-\d+)?\)$", re.I)
# A statement's title in its preamble, for the one sentence about a report
# exported without indentation.
_TITLES = re.compile(
    r"balance sheet|statement of financial position|profit and loss|"
    r"statement of activit|income statement",
    re.I,
)


def uses_numbers(labels, names_in_books=()) -> bool:
    """Whether the export's accounts carry QuickBooks Online's account
    numbers: three or more of the statements' labels start with one, or one
    does and the books write a number in front of a Parent:Child path
    ("1010 Operating:Operating Checking"). A company with one account named
    for a year ("2024 Gala") keeps it as a name, as every company did before
    #767. Two live accounts that start with the same number and differ after
    it are names ("123 Main St", "123 Main St-Escrow"): QuickBooks Online
    gives every account its own number (#1220)."""
    stripped = [label.strip() for label in labels]
    if _shared_numbers(stripped):
        return False
    numbered = sum(1 for label in stripped if _NUMBERED.match(label))
    if numbered >= 3:
        return True
    return numbered >= 1 and any(
        ":" in name and _NUMBERED.match(name.strip()) for name in names_in_books
    )


def _shared_numbers(labels) -> bool:
    """Whether two live (not deleted) labels start with the same number and
    say something different after it: a number QuickBooks Online would have
    refused twice, so a street address or the like in the name (#1220)."""
    rest_by_code: dict[str, str] = {}
    for label in labels:
        m = _NUMBERED.match(label)
        if m is None or _DELETED.search(label):
            continue
        rest = m.group(2).strip().lower()
        if rest_by_code.setdefault(m.group(1), rest) != rest:
            return True
    return False


def _spellings(reports: list[dict]) -> tuple[set[str], set[str]]:
    """The books' spelling of every statement account read both ways, as
    (numbered, whole names), lowercased: numbered, a sub-account is its own
    number in front of the parents' names with their numbers left off
    ("1010 operating:operating checking"); unnumbered, the labels joined
    whole ("123 main st:roof"). The Journal and the Trial Balance write one
    of the two, which says which the company is (#1220)."""
    numbered: set[str] = set()
    plain: set[str] = set()
    for report in reports:
        if report["rows"] and not report["indented"] and len(report["rows"]) >= 5:
            continue  # refused for its shape in parse_coa (W-142)
        # (indentation, numbered bare path, whole path); None for a section
        stack: list[tuple[int, str | None, str | None]] = []
        for name, value, indent in report["rows"]:
            low = name.lower()
            if low.startswith("total") or low in _ARITHMETIC:
                continue
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if value == "" and low in _SECTIONS:
                stack.append((indent, None, None))
                continue
            parent = next((e for e in reversed(stack) if e[1] is not None), None)
            code, leaf = _split_code(name, True)
            bare = f"{parent[1]}:{leaf}" if parent else leaf
            whole = f"{parent[2]}:{name}" if parent else name
            numbered.add(_book_name(code, bare).lower())
            plain.add(whole.lower())
            stack.append((indent, bare, whole))
    return numbered, plain


def _chart_numbered(
    reports: list[dict],
    listed: list[dict],
    names_in_books=(),
    numbers_off: bool = False,
    here: tuple[frozenset, frozenset] = (frozenset(), frozenset()),
) -> bool:
    """Whether the company numbers its accounts, from the files themselves
    first (#767, #1220):

    - the Account List report's Account # column has a number: numbered;
    - no statement label starts with a number: not numbered;
    - the books spell a sub-account the way only one reading of the
      statements gives (numbered "1010 Operating:Operating Checking"
      under "Operating" and "1010 Operating Checking"; whole "123 Main
      St:Roof" under "123 Main St" and "Roof"): that reading;
    - the Account List names an account by the whole label ("123 Main St"
      beside the Balance Sheet's "123 Main St"): not numbered;
    - an earlier import of these files says which: SlowBooks' chart
      (``here``, from _chart_here) holds a statement label as a numbered
      account ("1010 Checking" is Checking, number 1010) or as a whole
      name with no number ("88 Larkspur Ln"), and not both ways;
    - SlowBooks' own Settings → Use account numbers is off: not numbered;
    - else the labels as before (uses_numbers), leaving out a book name
      whose parent is a statement account spelled whole, which an
      unnumbered company writes too."""
    if any(spec["code"] for spec in listed):
        return True
    labels = [name.strip() for report in reports for name, _, _ in report["rows"]]
    looks = [label for label in labels if _NUMBERED.match(label)]
    if not looks:
        return False
    numbered, plain = _spellings(reports)
    books = [n.strip().lower() for n in names_in_books if ":" in n]
    only_numbered = any(n in numbered and n not in plain for n in books)
    only_plain = any(n in plain and n not in numbered for n in books)
    if only_numbered != only_plain:
        return only_numbered
    leaves = {spec["name"].strip().lower() for spec in listed}
    if any(label.lower() in leaves for label in looks):
        return False
    # a second upload of the same export reads it as the first one did,
    # whatever the setting says now: else a company imported with numbers
    # and the setting turned off afterwards gets "1010 Checking" beside its
    # Checking (1010)
    by_number, whole = here
    held_numbered = any(
        "{} {}".format(*_split_code(label, True)).lower() in by_number
        for label in looks
    )
    held_whole = any(label.lower() in whole for label in looks)
    if held_numbered != held_whole:
        return held_numbered
    if numbers_off:
        return False
    evidence = [
        n
        for n in names_in_books
        if ":" not in n or n.strip().lower().rsplit(":", 1)[0] not in plain
    ]
    return uses_numbers(labels, evidence)


def chart_numbered(
    csv_text: str,
    names_in_books=(),
    numbers_off: bool = False,
    here: tuple[frozenset, frozenset] = (frozenset(), frozenset()),
) -> bool:
    """_chart_numbered for the chart text (the statements, and the Account
    List when the upload has it), the decision parse_coa and ledger_order
    share."""
    rows = _rows(csv_text)
    return _chart_numbered(
        _statement_reports(rows),
        _account_list(rows)[0],
        names_in_books,
        numbers_off,
        here,
    )


def _chart_here(db: Session) -> tuple[frozenset, frozenset]:
    """SlowBooks' top-level accounts as _chart_numbered weighs them,
    lowercased: (a numbered one's number and name, "1010 checking"; an
    unnumbered one's name, "88 larkspur ln") (#1220)."""
    by_number: set[str] = set()
    whole: set[str] = set()
    for acct, path in account_paths(db):
        if acct.parent_id is not None:
            continue
        if acct.account_number:
            by_number.add(f"{acct.account_number} {path}".lower())
        else:
            whole.add(path.lower())
    return frozenset(by_number), frozenset(whole)


def _split_code(label: str, numbered: bool) -> tuple[str | None, str]:
    """(account number, name) for a label when the company numbers its
    accounts; else (None, the label)."""
    if numbered:
        m = _NUMBERED.match(label.strip())
        if m:
            return m.group(1), m.group(2).strip()
    return None, label.strip()


def _book_name(code: str | None, path: str) -> str:
    """The name the Journal, the Trial Balance and the General Ledger write
    for an account: its own number in front of the whole Parent:Child path,
    the parents' numbers left off ("2201 Long-term loans:Bank loan")."""
    return f"{code} {path}" if code else path


# The Account List report's Type column → (account type, the detail type
# the statements' sections give, bank kind). Accounts Receivable / Payable,
# equity, income, cost of goods sold and expenses take the model's default
# detail type, as they do from the statements (#390).
_LIST_TYPES = {
    "bank": (AccountType.ASSET, DetailType.BANK, "bank"),
    "accounts receivable (a/r)": (AccountType.ASSET, None, None),
    "accounts receivable": (AccountType.ASSET, None, None),
    "other current assets": (AccountType.ASSET, DetailType.OTHER_CURRENT_ASSET, None),
    "other current asset": (AccountType.ASSET, DetailType.OTHER_CURRENT_ASSET, None),
    "fixed assets": (AccountType.ASSET, DetailType.FIXED_ASSET, None),
    "fixed asset": (AccountType.ASSET, DetailType.FIXED_ASSET, None),
    "other assets": (AccountType.ASSET, DetailType.OTHER_ASSET, None),
    "other asset": (AccountType.ASSET, DetailType.OTHER_ASSET, None),
    "accounts payable (a/p)": (AccountType.LIABILITY, None, None),
    "accounts payable": (AccountType.LIABILITY, None, None),
    "credit card": (AccountType.LIABILITY, DetailType.CREDIT_CARD, "credit_card"),
    "other current liabilities": (
        AccountType.LIABILITY,
        DetailType.OTHER_CURRENT_LIABILITY,
        None,
    ),
    "other current liability": (
        AccountType.LIABILITY,
        DetailType.OTHER_CURRENT_LIABILITY,
        None,
    ),
    "long term liabilities": (
        AccountType.LIABILITY,
        DetailType.LONG_TERM_LIABILITY,
        None,
    ),
    "long-term liabilities": (
        AccountType.LIABILITY,
        DetailType.LONG_TERM_LIABILITY,
        None,
    ),
    "long term liability": (
        AccountType.LIABILITY,
        DetailType.LONG_TERM_LIABILITY,
        None,
    ),
    "long-term liability": (
        AccountType.LIABILITY,
        DetailType.LONG_TERM_LIABILITY,
        None,
    ),
    "equity": (AccountType.EQUITY, None, None),
    "income": (AccountType.INCOME, None, None),
    "revenue": (AccountType.INCOME, None, None),
    "other income": (AccountType.INCOME, DetailType.OTHER_INCOME, None),
    "other revenue": (AccountType.INCOME, DetailType.OTHER_INCOME, None),
    "cost of goods sold": (AccountType.COGS, None, None),
    "expenses": (AccountType.EXPENSE, None, None),
    "expense": (AccountType.EXPENSE, None, None),
    "expenditures": (AccountType.EXPENSE, None, None),
    "other expense": (AccountType.EXPENSE, DetailType.OTHER_EXPENSE, None),
    "other expenses": (AccountType.EXPENSE, DetailType.OTHER_EXPENSE, None),
    "other expenditures": (AccountType.EXPENSE, DetailType.OTHER_EXPENSE, None),
}
# What parse_coa inferred about accounts the reports hide, for the dry run
# to say (the engine's parser contract returns accounts and errors only).
_COA_NOTES: list[str] = []
# Trial-balance accounts with a balance that parse_coa could not place (no
# parent the chart has): the import refuses them by name (#690, W-108).
_COA_UNPLACED: list[str] = []
# The statements parse_coa refused for their shape (a report exported from
# the Reports page has no indentation): their accounts are not in the chart,
# so the dry run stops at that one sentence instead of naming each account
# the Journal and the Trial Balance then miss (W-142).
_COA_UNREAD: list[str] = []
# The export's payable account, mapped onto 2000, as (its path, the
# control's name in a sentence), for the A/P note (W-117).
_COA_PAYABLE: list[tuple[str, str]] = []


# QuickBooks Online's name for the A/P Aging Detail report's download,
# "<Company>_A_P_Aging_Detail_Report.xlsx", and as people save it ("AP
# Aging.xlsx", "Payables aging.xlsx"): before the A/R aging's "aging", and
# so before "vendor" and "supplier", which its name may carry too (#713).
_AP_AGING_NAME = re.compile(
    r"(?:^|[^a-z])a[\s_\-]?p[\s_\-]*aging|payables?[\s_\-]*aging"
)


def classify_filename(name: str) -> str | None:
    lowered = (name or "").lower()
    if _AP_AGING_NAME.search(lowered):
        return "ap_aging"
    for fragment, kind in _KINDS:
        if fragment in lowered:
            return kind
    return None


# ── rows ───────────────────────────────────────────────────────────────────


def _rows(text: str) -> list[list[str]]:
    """The file's rows as lists of cells, the delimiter sniffed from the
    first line, cells kept verbatim (a label's leading spaces are its
    indentation)."""
    text = text.lstrip("﻿")
    first = text.split("\n", 1)[0]
    delimiter = "\t" if "\t" in first else ","
    return [list(row) for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def _cell(row: list[str], i: int) -> str:
    return row[i] if i < len(row) else ""


# ── the chart: the balance sheet and the P&L ───────────────────────────────


def _statement_reports(rows: list[list[str]]) -> list[dict]:
    """The statements in the chart text, each as its rows after the header
    row (label, figure, indentation), with the title its preamble names and
    whether any row is indented. The Account List's rows are not a
    statement's: its header ends one, and its rows (a number or nothing in
    the first cell, a TOTAL row) are read by _account_list."""
    reports: list[dict] = []
    current: dict | None = None
    title = ""
    for row in rows:
        raw = _cell(row, 0)
        value = _cell(row, 1).strip()
        name = raw.strip()
        cells = [c.strip().lower() for c in row]
        if "account name" in cells and "type" in cells:
            if current is not None:
                reports.append(current)
                current = None
            continue
        if not name:
            if value.lower() == "total":  # the header row; a report starts here
                if current is not None:
                    reports.append(current)
                current = {"title": title or "statement", "rows": [], "indented": False}
                title = ""
            continue
        if current is None:
            if _TITLES.search(name):
                title = name  # the preamble: company, title, date range
            continue
        if _BASIS.search(name) and value == "":
            reports.append(current)  # the footer: "… - Cash Basis"
            current = None
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent:
            current["indented"] = True
        current["rows"].append((name, value, indent))
    if current is not None:
        reports.append(current)
    return reports


def _account_list(rows: list[list[str]]) -> tuple[list[dict], list[str], list[str]]:
    """The Account List report's accounts, when the chart text carries it
    (Reports → Account List → Export to Excel, #767): Account #, Account
    Name as the full Parent:Child path, Type, Detail type, Description and
    the balance. Returns (specs, their paths with no numbers, errors); a
    spec's parent is left for parse_coa to resolve, since the list may put
    a parent after its children."""
    specs: list[dict] = []
    bares: list[str] = []
    errors: list[str] = []
    header: list[str] | None = None
    for row in rows:
        cells = [c.strip().lower() for c in row]
        if header is None:
            if "account name" in cells and "type" in cells:
                header = cells
            continue
        first = _cell(row, 0).strip()
        if first.lower() == "total" or _BASIS.search(first):
            header = None  # the list ends at its TOTAL row
            continue
        path = _cell(row, header.index("account name")).strip()
        if not path:
            continue
        kind = _cell(row, header.index("type")).strip()
        typed = _LIST_TYPES.get(kind.lower())
        if typed is None:
            errors.append(
                f"Account List: {path!r} is of a type the import does not know, "
                f"{kind!r}; give it one of QuickBooks' account types"
            )
            continue
        acct_type, detail, bank_kind = typed
        code = (
            _cell(row, header.index("account #")).strip()
            if "account #" in header
            else ""
        )
        description = (
            _cell(row, header.index("description")).strip()
            if "description" in header
            else ""
        )
        leaf = path.rsplit(":", 1)[1].strip() if ":" in path else path
        specs.append(
            {
                "code": code or None,
                "name": leaf,
                "path": _book_name(code or None, path),
                "type": acct_type,
                "description": description or None,
                "bank_kind": bank_kind,
                "detail_type": detail,
                "parent": path.rsplit(":", 1)[0].strip() if ":" in path else None,
                "receivable": kind.lower().startswith("accounts receivable"),
                "payable": kind.lower().startswith("accounts payable"),
            }
        )
        bares.append(path)
    return specs, bares, errors


def parse_coa(
    csv_text: str,
    also: tuple[str, ...] = (),
    ordered: tuple[str, ...] = (),
    amounts: dict | None = None,
    ledger: tuple[str, ...] = (),
    numbered: bool | None = None,
    held: frozenset = frozenset(),
) -> tuple[list[dict], list[str]]:
    """Accounts from one or both reports (the route joins them). A row with
    a label and a figure is an account; a labelled row with no figure is a
    section (ASSETS, Bank Accounts …) or a parent whose own total follows.
    Indentation says what sits under what.

    ``also`` names accounts the books use (the Journal's, the Trial
    Balance's) that the reports may not show: QuickBooks Online leaves a
    zero-balance row off the Balance Sheet and the Profit and Loss. A
    sub-account of one the reports do show is planned under it with its
    parent's type, and a Trial Balance account so planned is noted in the
    engine's words (#690). Any other is placed by the type of its neighbour
    in ``ledger`` (the General Ledger's account headings, in the chart's
    order, which list the zero-balance accounts the Trial Balance leaves off
    too, #767) or else in ``ordered`` (the Trial Balance's names) when the
    accrual Trial Balance's ``amounts`` give it no balance; one with a
    balance is not placed, and the import refuses it by name (W-108). With
    none of these it is named, for the person to add first.

    A sub-account is named by its leaf ("Federal Unemployment (940)"), its
    parent set, and carries its full "Parent:Child" ``path``, the name the
    Journal and the Trial Balance write and the import matches it by: the
    statements join the parents' names to it (NEW-203). A company with
    account numbers switched on has them on every statement row ("1010
    Operating Checking" under "Operating"), while the books write the
    account's own number in front of the whole path and leave the parents'
    off ("1010 Operating:Operating Checking", "Memberships:Family
    Memberships" under "4000 Memberships"); the number is the spec's
    ``code``, the rest its name, and the path is the books' spelling (#767).
    The Account List report, when the text carries it, is the chart first:
    every account's type, number and description; the statements add the
    deleted accounts it leaves out.

    ``numbered`` is the caller's decision (chart_numbered, with the
    company's own setting); None decides from the files alone. ``held``
    names (lowercased paths, names and matching keys) the books already
    have: an account the books hold is not refused as missing from the
    chart, so adding it first clears that refusal (#1220)."""
    accounts: list[dict] = []
    errors: list[str] = []
    notes = _COA_NOTES
    notes.clear()
    unplaced = _COA_UNPLACED
    unplaced.clear()
    unread = _COA_UNREAD
    unread.clear()
    rows = _rows(csv_text)
    reports = _statement_reports(rows)
    listed, list_bares, list_errors = _account_list(rows)
    errors.extend(list_errors)
    if numbered is None:
        numbered = _chart_numbered(reports, listed, also)
    seen: set[str] = set()
    # the Parent:Child path with no numbers in it → the spec: what a
    # sub-account's parent, and the books' spellings, are found by
    by_bare: dict[str, dict] = {}

    def add(spec: dict, bare: str) -> None:
        key = spec_path(spec).lower()
        if key in seen:
            return
        seen.add(key)
        accounts.append(spec)
        by_bare.setdefault(bare.lower(), spec)
        by_bare.setdefault(strip_code_suffix(bare), spec)

    for spec, bare in zip(listed, list_bares):
        add(spec, bare)
    for spec in listed:
        parent = spec.get("parent")
        if parent:
            found = by_bare.get(parent.lower()) or by_bare.get(
                strip_code_suffix(parent)
            )
            if found is not None:
                spec["parent"] = spec_path(found)

    for report in reports:
        if report["rows"] and not report["indented"] and len(report["rows"]) >= 5:
            unread.append(report["title"])
            errors.append(
                f"The {report['title']} has no indentation, as a report exported "
                f"from the Reports page has: upload the Balance Sheet and the "
                f"Profit and Loss from Export data (the gear → Export data), "
                f"which the import reads"
            )
            continue
        # (indentation, label, is it an account, the books' name, the bare path)
        stack: list[tuple[int, str, bool, str, str]] = []
        for name, value, indent in report["rows"]:
            low = name.lower()
            if low.startswith("total") or low in _ARITHMETIC:
                continue
            while stack and stack[-1][0] >= indent:
                stack.pop()
            is_account = value != "" or low not in _SECTIONS
            book, bare = name, name
            if is_account:
                sections = [n.lower() for _, n, acct, _, _ in stack if not acct]
                parent = next((entry for entry in reversed(stack) if entry[2]), None)
                acct_type = None
                for section in sections:
                    if section in _SECTION_TYPES:
                        acct_type = _SECTION_TYPES[section]
                code, leaf = _split_code(name, numbered)
                bare = f"{parent[4]}:{leaf}" if parent else leaf
                # a top-level account is written as the statement writes it
                # ("716  S First St", two spaces kept, #1220)
                book = _book_name(code, bare) if parent else name
                if acct_type is None:
                    errors.append(
                        f"Chart: {name!r} sits under no section that names its type"
                    )
                else:
                    kind = next(
                        (k for s, k in _KIND_SECTIONS.items() if s in sections), None
                    )
                    add(
                        {
                            "code": code,
                            "name": leaf,
                            "path": book,
                            "type": acct_type,
                            "description": None,
                            "bank_kind": kind,
                            "detail_type": next(
                                (
                                    _DETAIL_SECTIONS[s]
                                    for s in reversed(sections)
                                    if s in _DETAIL_SECTIONS
                                ),
                                None,
                            ),
                            "parent": parent[3] if parent else None,
                            # the account the Journal's invoices and
                            # payments post to (QuickBooks names it
                            # "Accounts Receivable (A/R)")
                            "receivable": "accounts receivable" in sections,
                            # the account its bills post to ("Accounts
                            # Payable (A/P)"): it lands on 2000 (#704)
                            "payable": "accounts payable" in sections,
                        },
                        bare,
                    )
            stack.append((indent, name, is_account, book, bare))
    by_name = {spec_path(a).lower(): a for a in accounts}
    # an account the books name another way ("Parent:Child (940)" beside the
    # report's indented child) is the same account, not a new one (#690)
    by_key = {strip_code_suffix(spec_path(a)): a for a in accounts}
    on_tb = {n.strip().lower() for n in ordered}
    on_ledger = {n.strip().lower() for n in ledger}
    for name in also:
        key = name.strip().lower()
        if not key or key in by_name or key in _ARITHMETIC:
            continue
        if strip_code_suffix(name) in by_key:
            continue
        code, bare = _split_code(name, numbered)
        parent = bare.rsplit(":", 1)[0] if ":" in bare else ""
        leaf = bare.rsplit(":", 1)[1].strip() if ":" in bare else bare
        parent_spec = (
            by_bare.get(parent.lower())
            or by_bare.get(strip_code_suffix(parent))
            or by_name.get(parent.lower())
            or by_key.get(strip_code_suffix(parent))
            if parent
            else None
        )
        path = name.strip()
        if parent_spec is not None:
            acct_type, parent_path = parent_spec["type"], spec_path(parent_spec)
            if key in on_tb:
                # the engine's own words (#690): one note, and the engine
                # finds the account planned here and plans no second one
                notes.append(planned_sub_account_note(path, parent_path, acct_type))
        else:
            if unread:
                # A statement the import could not read is where this account
                # most likely sits: its neighbours are not all here to type it
                # by (with the Balance Sheet unread, the deleted card came out
                # "an income account" from the Profit and Loss's), and the
                # refusal already says what to do (W-142).
                continue
            balance = (amounts or {}).get(path, Decimal("0"))
            if amounts is not None and key in on_tb and balance != 0:
                # A balance on an account with no parent the chart has: not
                # a zero row the reports left off. Guessing its type would
                # put the balance on a made-up top-level account; it is
                # named and the import refuses (W-108, #690).
                unplaced.append(path)
                continue
            # The Trial Balance lists accounts in the chart's order, assets
            # through expenses: the nearest listed neighbour the reports do
            # show says what kind this one is; the General Ledger's headings,
            # in the same order, place one the Trial Balance leaves off too
            # (a zero-balance account QuickBooks deleted, #767).
            acct_type = _type_from_neighbours(name, ordered, by_name, by_key)
            if acct_type is None and ledger:
                acct_type = _type_from_neighbours(name, ledger, by_name, by_key)
            # with no parent, the books' whole spelling is its name, so the
            # person sees where it came from
            leaf = bare
            parent_path = None
            if acct_type is None:
                if key in held or strip_code_suffix(name) in held:
                    # added to the chart already: the engine finds it there
                    # and the Journal's lines post to it (#1220)
                    continue
                errors.append(
                    f"Account {name!r} is in the books but not on the Balance Sheet "
                    f"or the Profit and Loss (QuickBooks Online leaves a zero-balance "
                    f"row off both): add it to the chart with its type, then import "
                    f"again"
                )
                continue
            where = (
                "General Ledger"
                if key in on_ledger and key not in on_tb
                else "Trial Balance"
            )
            notes.append(
                f"Account {name!r} is not on the Balance Sheet or the Profit and Loss; "
                f"from its place in the {where} it is a{'n' if acct_type.value[0] in 'aeiou' else ''} "
                f"{acct_type.value} account. Correct it in Chart of Accounts if that is wrong."
            )
        spec = {
            "code": code,
            "name": leaf,
            "path": path,
            "type": acct_type,
            "description": None,
            "bank_kind": None,
            # a sub-account takes its parent's (the model's rule); a
            # top-level one guessed from its neighbours, the default
            "detail_type": None,
            "parent": parent_path,
        }
        accounts.append(spec)
        by_name[key] = spec
        by_name.setdefault(path.lower(), spec)
        by_key.setdefault(strip_code_suffix(name), spec)
        by_bare.setdefault(bare.lower(), spec)
    # A QuickBooks number SlowBooks keeps for a control account (2000
    # Accounts Payable, 2200 Sales Tax Payable …) would make the account
    # the one the posting codes find by that number: it is left off, and
    # the account comes across unnumbered, named in one note. The
    # receivable and the payable land on the controls themselves (#704).
    from app.services import control_accounts

    kept_off: list[str] = []
    for spec in accounts:
        code = spec.get("code")
        if (
            code
            and control_accounts.is_control_number(code)
            and not (spec.get("receivable") or spec.get("payable"))
        ):
            control, _purpose = control_accounts.describe(code)
            kept_off.append(f"{code} ({spec['name']}; {control} here)")
            spec["code"] = None
    if kept_off:
        one = len(kept_off) == 1

        def numbers_kept(left: str, come: str) -> str:
            return (
                f"{'A number' if one else 'Numbers'} "
                f"SlowBooks Pro keeps for its control accounts {left} left off, so "
                f"{'that account' if one else 'those accounts'} {come} across "
                f"without one: {', '.join(kept_off)}. Number them in Chart of "
                f"Accounts if you like."
            )

        notes.append(
            TwoTense(
                numbers_kept("is" if one else "are", "comes" if one else "come"),
                numbers_kept("was" if one else "were", "came"),
            )
        )
    deleted = sum(1 for spec in accounts if _DELETED.search(spec["name"]))
    if deleted:
        head = (
            f"{deleted} account{'s' if deleted != 1 else ''} QuickBooks Online had "
            f"deleted ('(deleted)' in the name)"
        )
        tail = (
            f"across inactive, with {'their' if deleted != 1 else 'its'} history posted"
        )
        notes.append(
            TwoTense(
                f"{head} {'come' if deleted != 1 else 'comes'} {tail}",
                f"{head} came {tail}",
            )
        )
    return accounts, errors


def _type_from_neighbours(
    name: str, listed: tuple[str, ...], by_name: dict, by_key: dict | None = None
):
    """The type of the nearest account before ``name`` in ``listed`` (the
    Trial Balance's order) that the chart knows, else the nearest after; a
    neighbour the Trial Balance spells another way is found by its matching
    key (#690)."""
    lowered = [n.strip().lower() for n in listed]
    key = name.strip().lower()
    if key not in lowered:
        return None
    i = lowered.index(key)
    for j in list(range(i - 1, -1, -1)) + list(range(i + 1, len(lowered))):
        spec = by_name.get(lowered[j]) or (by_key or {}).get(
            strip_code_suffix(lowered[j])
        )
        if spec is not None:
            return spec["type"]
    return None


# ── the journal ────────────────────────────────────────────────────────────


def parse_gl(csv_text: str) -> tuple[list[dict], list[str]]:
    """Journal blocks as the engine's groups: rows of {journal, date,
    account, description, reference, debit, credit}. A block begins with a
    dated line and ends at its totals row (no account, the sums) or at a
    blank row; memo-only rows in between are not lines."""
    rows = _rows(csv_text)
    errors: list[str] = []
    groups: list[list[dict]] = []
    header_at = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if (
            "date" in cells
            and "account" in cells
            and ("debit" in cells or "credit" in cells)
        ):
            header_at = i
            break
    if header_at is None:
        return [], ["Journal: no header row with Date, Account, Debit and Credit"]
    header = [c.strip().lower() for c in rows[header_at]]

    def idx(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    i_date, i_type, i_num, i_name = (
        idx("date"),
        idx("transaction type", "type"),
        idx("num", "no.", "number"),
        idx("name"),
    )
    i_memo, i_acct, i_debit, i_credit = (
        idx("memo/description", "memo", "description"),
        idx("account"),
        idx("debit"),
        idx("credit"),
    )
    if None in (i_date, i_acct, i_debit, i_credit):
        return [], ["Journal: the header row lacks Date, Account, Debit or Credit"]
    current: list[dict] | None = None
    block_name = block_type = block_num = ""
    counter: dict[str, int] = {}
    for n, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        date_raw = _cell(row, i_date).strip()
        ttype = _cell(row, i_type).strip() if i_type is not None else ""
        account = _cell(row, i_acct).strip()
        debit_raw = _cell(row, i_debit).strip()
        credit_raw = _cell(row, i_credit).strip()
        if date_raw and ttype:
            if current:
                groups.append(current)
            try:
                date = parse_date(date_raw, _DATE_FORMATS)
            except Exception as exc:  # DataProblem: an unreadable date
                errors.append(f"Journal row {n}: {exc}")
                current = None
                continue
            block_type = ttype
            block_num = _cell(row, i_num).strip() if i_num is not None else ""
            block_name = _cell(row, i_name).strip() if i_name is not None else ""
            key = f"{block_type} {block_num}".strip() + f" · {date.isoformat()}"
            counter[key] = counter.get(key, 0) + 1
            if counter[key] > 1:
                key = f"{key} #{counter[key]}"
            current = []
            current_date = date
            current_key = key[:100]
            current_desc = (
                block_type
                + (f" {block_num}" if block_num else "")
                + (f" — {block_name}" if block_name else "")
            )[:200]
        if current is None:
            continue
        if not account:
            if debit_raw or credit_raw:
                # A row with amounts and no account is the block's totals
                # row when it carries the block's sums; an item at 0.00
                # inside an invoice comes out the same way with a bare 0,
                # and is not the end of anything.
                sd = sum(r["debit"] for r in current)
                sc = sum(r["credit"] for r in current)
                try:
                    td, tc = parse_amount(debit_raw), parse_amount(credit_raw)
                except Exception:
                    errors.append(
                        f"Journal row {n}: unreadable amount beside no account"
                    )
                    continue
                if (td, tc) == (sd, sc) and current:
                    groups.append(current)
                    current = None
                elif td == 0 and tc == 0:
                    continue  # a zero line with no account
                else:
                    errors.append(
                        f"Journal {current_key}: a line with no account carries {td}/{tc}"
                    )
            continue  # a memo-only row (Subtotal, an address line), or a blank
        try:
            debit = parse_amount(debit_raw)
            credit = parse_amount(credit_raw)
        except Exception as exc:
            errors.append(f"Journal row {n}: {exc}")
            continue
        memo = _cell(row, i_memo).strip() if i_memo is not None else ""
        line_name = _cell(row, i_name).strip() if i_name is not None else ""
        current.append(
            {
                "journal": current_key,
                "date": current_date,
                "account": account,
                "description": (
                    current_desc
                    + (f": {memo}" if memo else "")
                    + (
                        f" ({line_name})"
                        if line_name and line_name != block_name
                        else ""
                    )
                )[:500],
                "reference": current_key,
                "debit": debit,
                "credit": credit,
                # the block's own words, for the carry-over to find an
                # invoice and its payments by (#711)
                "type": block_type,
                "num": block_num,
                "name": block_name,
            }
        )
    if current:
        groups.append(current)
    return groups, errors


# ── the trial balance ──────────────────────────────────────────────────────


def trial_balance_basis(csv_text: str) -> str | None:
    """ "cash" or "accrual" from the report's footer, else None."""
    for row in reversed(_rows(csv_text)):
        for cell in row:
            m = _BASIS.search(cell)
            if m:
                return m.group(1).lower()
    return None


def combine_same_kind(kind, kept_text, kept_name, new_text, new_name):
    """Two files of one kind in one upload. The route joins same-kind files
    (MYOB exports journals per type), but a Trial Balance is one report: a
    second one's title rows, "Trial Balance" and "All Dates", read as
    expense accounts at 0.00 once joined (2.31.11 gate, W-133). One is
    kept, the accrual one where the two differ; the route notes the file
    set aside and asks same_kind_note for the one sentence (W-135: a note
    per extra file said "Two" twice with three files). None leaves the
    route's joining to every other kind."""
    if kind != "tb":
        return None
    if (
        trial_balance_basis(new_text) == "accrual"
        and trial_balance_basis(kept_text) != "accrual"
    ):
        return new_text, new_name
    return kept_text, kept_name


def _basis_words(text):
    basis = trial_balance_basis(text)
    return f" ({basis} basis)" if basis else ""


def same_kind_note(kind, kept_name, kept_text, set_aside):
    """The dry run's sentence for a kind that keeps one file: how many
    came, which was read, which were set aside (name and basis each)."""
    if kind != "tb" or not set_aside:
        return None
    count = len(set_aside) + 1
    words = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}.get(count, str(count))
    aside = [f"{name}{_basis_words(text)}" for name, text in set_aside]
    listed = (
        aside[0] if len(aside) == 1 else ", ".join(aside[:-1]) + f" and {aside[-1]}"
    )
    return (
        f"{words} Trial Balance files were in the upload: {kept_name}"
        f"{_basis_words(kept_text)} was read and {listed} set aside; "
        "the import reads one Trial Balance."
    )


def parse_tb(csv_text: str) -> tuple[dict, list[str]]:
    balances: dict[str, Decimal] = {}
    errors: list[str] = []
    rows = _rows(csv_text)
    header_at = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if "debit" in cells and "credit" in cells:
            header_at = i
            break
    if header_at is None:
        return {}, ["Trial balance: no header row with Debit and Credit"]
    header = [c.strip().lower() for c in rows[header_at]]
    i_debit, i_credit = header.index("debit"), header.index("credit")
    for n, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        name = _cell(row, 0).strip()
        if not name or name.lower().startswith("total") or _BASIS.search(name):
            continue
        try:
            net = parse_amount(_cell(row, i_debit)) - parse_amount(_cell(row, i_credit))
        except Exception as exc:
            errors.append(f"Trial balance row {n}: {exc}")
            continue
        # the name as written: the engine keys it as it keys the journal
        # (strip_code_suffix), and names it so if the chart lacks it (#690)
        balances[name] = balances.get(name, Decimal("0")) + net
    return balances, errors


# ── the lists ──────────────────────────────────────────────────────────────


def parse_contacts(csv_text: str, label: str) -> list[dict]:
    """Rows of the Customer, Vendor or Employee Contact List: {name,
    email, phone, address} with the list's own column names."""
    rows = _rows(csv_text)
    # The Customer list is headed by the word the company calls its
    # customers (Customer, Client, Donor, Guest, Member, Patient or Tenant:
    # a "Member Contact List" with a "Member" column for a nonprofit that
    # calls them members); any of them is the name column.
    labels = CUSTOMER_LABELS if label.lower() == "customer" else (label.lower(),)
    if label.lower() == "vendor":
        # the Supplier Contact List of a company in a region QuickBooks
        # Online calls vendors suppliers (#713)
        labels = ("vendor", "supplier")
    header_at = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if any(lab in cells for lab in labels) and any(
            "phone" in c or "email" in c for c in cells
        ):
            header_at = i
            break
    if header_at is None:
        return []
    header = [c.strip().lower() for c in rows[header_at]]

    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    i_name = col(*labels)
    i_phone, i_email = col("phone numbers", "phone"), col("email")
    i_addr = col("billing address", "address")
    i_full = col("full name")
    out = []
    for row in rows[header_at + 1 :]:
        name = _cell(row, i_name).strip()
        if not name:
            continue
        out.append(
            {
                "name": name[:200],
                "email": (_cell(row, i_email).strip() if i_email is not None else "")[
                    :200
                ],
                "phone": (_cell(row, i_phone).strip() if i_phone is not None else "")[
                    :50
                ],
                "address": (_cell(row, i_addr).strip() if i_addr is not None else ""),
                "full_name": (_cell(row, i_full).strip() if i_full is not None else ""),
            }
        )
    return out


def _phone(raw: str) -> tuple[str, str]:
    """ "Mobile: (555) 010-2001" → ("", "(555) 010-2001"); "Phone: …" → phone."""
    mobile = ""
    phone = raw
    m = re.match(r"(?i)^(mobile|cell)\s*:\s*(.+)$", raw)
    if m:
        return "", m.group(2).strip()
    m = re.match(r"(?i)^(phone|work|office)\s*:\s*(.+)$", raw)
    if m:
        phone = m.group(2).strip()
    return phone, mobile


def _address(raw: str) -> tuple[str, str]:
    lines = [ln.strip() for ln in raw.replace("\r", "").split("\n") if ln.strip()]
    if not lines:
        return "", ""
    return lines[0][:200], ", ".join(lines[1:])[:200]


def _import_contacts(db: Session, bundle: dict) -> tuple[int, int]:
    """The Customer list's names as QuickBooks Online spells them: a
    sub-customer is "Parent:Sub" (the export carries no parent column; the
    colon, which a QuickBooks name cannot otherwise hold, is the parent
    reference), and is made a sub-customer under its parent here (#638),
    the parent first if the list did not carry it."""
    from app.services.jobs_service import resolve_customer_and_job

    created_customers = created_vendors = 0
    if "customers" in bundle:
        have = {c.qb_name.lower() for c in db.query(Customer).all()}
        for spec in parse_contacts(bundle["customers"], "Customer"):
            if spec["name"].lower() in have:
                continue
            phone, mobile = _phone(spec["phone"])
            a1, a2 = _address(spec["address"])
            if ":" in spec["name"]:
                db.flush()
                before = db.query(Customer).count()
                customer, job = resolve_customer_and_job(
                    db, spec["name"], sub_customers=True
                )
                if job is not None:
                    # on file as a job (an earlier IIF import): not a customer
                    have.add(spec["name"].lower())
                    continue
                if customer is None or customer.parent_customer_id is None:
                    # "A:" or ":B": no sub-customer in it; the name as given
                    customer = Customer(name=spec["name"])
                    db.add(customer)
                    db.flush()
                created_customers += db.query(Customer).count() - before
            else:
                customer = Customer(name=spec["name"])
                db.add(customer)
                created_customers += 1
            customer.email = spec["email"] or None
            customer.phone = phone or None
            customer.mobile = mobile or None
            customer.bill_address1 = a1 or None
            customer.bill_address2 = a2 or None
            have.add(spec["name"].lower())
    if "vendors" in bundle:
        have = {v.name.lower() for v in db.query(Vendor.name).all()}
        for spec in parse_contacts(bundle["vendors"], "Vendor"):
            if spec["name"].lower() in have:
                continue
            phone, mobile = _phone(spec["phone"])
            a1, a2 = _address(spec["address"])
            vendor = Vendor(
                name=spec["name"], email=spec["email"] or None, phone=phone or None
            )
            for attr, value in (
                ("mobile", mobile),
                ("address1", a1),
                ("address2", a2),
                ("bill_address1", a1),
                ("bill_address2", a2),
            ):
                if value and hasattr(Vendor, attr):
                    setattr(vendor, attr, value)
            db.add(vendor)
            have.add(spec["name"].lower())
            created_vendors += 1
    db.flush()
    return created_customers, created_vendors


def _city_state_zip(line: str) -> tuple[str, str, str] | None:
    """ "Cedar Hollow IL 60999" or "Springfield, IL 62701" → its parts."""
    m = re.match(r"^(.+?)[,\s]+([A-Za-z]{2})\s+(\d{5}(?:-\d{4})?)$", line.strip())
    if not m:
        return None
    return m.group(1).strip(" ,"), m.group(2).upper(), m.group(3)


def _new_employees(db: Session, bundle: dict) -> list[dict]:
    """The Employee Contact List's people not on the Employees list yet,
    matched by name under every spelling the list may use (#711)."""
    from app.services.qb_time_import import _employees, _key

    if "employees" not in bundle:
        return []
    have = set(_employees(db))
    out = []
    for spec in parse_contacts(bundle["employees"], "Employee"):
        key = _key(spec["name"])
        if key in have:
            continue
        have.add(key)
        out.append(spec)
    return out


def employee_count(db: Session, bundle: dict) -> int:
    """How many people on the bundle's Employee Contact List the import
    would add: the ones not on the Employees list yet."""
    return len(_new_employees(db, bundle))


def _import_employees(db: Session, bundle: dict) -> int:
    """The Employee Contact List into Employees: the name, the email and
    the address, the fields an employee has here. Nothing about pay: the
    export carries none, and payroll is set up on the employee when it is
    wanted. The list's phone has no field on an employee and is left."""
    from app.models.payroll import Employee
    from app.services.qb_time_import import _split_name

    made = 0
    for spec in _new_employees(db, bundle):
        first, last = _split_name(spec["name"])
        employee = Employee(
            first_name=first[:100], last_name=last[:100], is_active=True
        )
        employee.email = spec["email"] or None
        lines = [
            ln.strip()
            for ln in spec["address"].replace("\r", "").split("\n")
            if ln.strip()
        ]
        if lines:
            employee.address1 = lines[0][:200]
            rest = lines[1:]
            parts = _city_state_zip(rest[-1]) if rest else None
            if parts:
                employee.city, employee.state, employee.zip = parts
                rest = rest[:-1]
            if rest:
                employee.address2 = ", ".join(rest)[:200]
        db.add(employee)
        made += 1
    db.flush()
    return made


# ── the open invoices: the A/R Aging Detail report ─────────────────────────

# The item a carried-over invoice's line is on. Its income account is the
# export's own receivable account, on purpose: the sale is in the imported
# history already, so the invoice's posting moves its open balance from
# that account to 1100 Accounts Receivable and touches no income (when that
# account is 1100 itself, nothing moves). An edit or a void of the invoice
# posts through the same item, so it stays true. It is inactive after the
# import: on the carried invoices, in no item picker (#711).
CARRY_ITEM = "QuickBooks Online open balance"


# What QuickBooks Online lets a company call its customers (Settings →
# Advanced → Other preferences → Customer label); the lists and reports
# head their columns with the word chosen.
CUSTOMER_LABELS = (
    "customer",
    "client",
    "donor",
    "guest",
    "member",
    "patient",
    "tenant",
)

# The customer column of the A/R Aging Detail report under each label
# QuickBooks Online offers for customers ("<label> full name", or the bare
# label on an older export), with or without the plural.
CUSTOMER_LABEL_COLUMN = re.compile(
    r"(customer|client|donor|guest|member|patient|tenant)s?( full name)?"
)


def parse_ar_aging(
    csv_text: str, left_out: list[dict] | None = None
) -> tuple[list[dict], list[str], list[str]]:
    """The A/R Aging Detail report's rows as {kind, type, date, num,
    customer, due_date, amount, open}: kind "invoice" for an invoice with
    an open balance, "payment" for a payment or customer deposit not
    (fully) applied, whose open balance is negative. The report's own
    layout: the title rows, a
    header row (Date, Transaction type, Num, Customer full name, Due date,
    Amount, Open balance), a section per aging bucket with its "Total for"
    row, a TOTAL row and a footer with the time it was run. Returns the
    rows, the errors (nothing can be carried) and the notes (a row left
    where it is). ``left_out``, when given, collects each row with an open
    balance that is not carried over as {type, num, customer, open}."""
    rows = _rows(csv_text)
    items: list[dict] = []
    errors: list[str] = []
    notes: list[str] = []
    header_at = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if "date" in cells and "open balance" in cells:
            header_at = i
            break
    if header_at is None:
        errors.append(
            "The A/R Aging Detail report has no row with Date and Open balance "
            "columns: export it from QuickBooks Online (Reports → A/R Aging "
            "Detail → Export to Excel) and upload it as it downloads"
        )
        return items, errors, notes
    title = " ".join(c.strip() for row in rows[:header_at] for c in row if c.strip())
    if not re.search(r"\bA/?R\s+aging\b", title, re.I):
        notes.append(
            f"{title[:120] or 'The aging report'} is not read: the open invoices "
            "come from the A/R Aging Detail report, the open bills from the A/P "
            "Aging Detail report."
        )
        return items, errors, notes
    header = [c.strip().lower() for c in rows[header_at]]

    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    i_date, i_type = col("date"), col("transaction type", "type")
    i_num, i_due = col("num", "no.", "number"), col("due date")
    # QuickBooks Online calls customers what the company chose (Settings →
    # Advanced → Other preferences → Customer label): Customers, Clients,
    # Donors, Guests, Members, Patients or Tenants, and the report heads
    # the column with that word ("Member full name" for a nonprofit that
    # calls them members). Any of them is the customer column.
    i_cust = col("customer full name", "customer", "name")
    if i_cust is None:
        for n, name in enumerate(header):
            if CUSTOMER_LABEL_COLUMN.fullmatch(name):
                i_cust = n
                break
    i_amount, i_open = col("amount"), col("open balance")
    if None in (i_type, i_cust):
        errors.append(
            "The A/R Aging Detail report lacks its Transaction type or Customer "
            "column (Customer, Client, Donor, Guest, Member, Patient or Tenant "
            "full name, as QuickBooks labels them): export it with the report's "
            "own columns"
        )
        return items, errors, notes
    stated_total = None
    left_alone = Decimal("0")  # the open balances of rows not carried over
    numbers: dict[str, int] = {}
    for n, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        label = _cell(row, 0).strip()
        if label.upper() == "TOTAL":
            try:
                stated_total = parse_amount(_cell(row, i_open))
            except Exception:  # the total as a formula ("=H29+H33"): no figure
                stated_total = None
            continue
        raw_date = _cell(row, i_date).strip()
        ttype = _cell(row, i_type).strip()
        if not raw_date or not ttype:
            continue  # a section's heading or its total, a blank, the footer
        customer = _cell(row, i_cust).strip()
        num = _cell(row, i_num).strip() if i_num is not None else ""
        try:
            day = parse_date(raw_date, _DATE_FORMATS)
            raw_due = _cell(row, i_due).strip() if i_due is not None else ""
            due = parse_date(raw_due, _DATE_FORMATS) if raw_due else day
            open_ = parse_amount(_cell(row, i_open))
            amount = (
                parse_amount(_cell(row, i_amount)) if i_amount is not None else open_
            )
        except Exception as exc:  # DataProblem: an unreadable cell
            errors.append(f"A/R Aging Detail row {n}: {exc}")
            continue
        what = f"{ttype} {num}".strip() + f" of {day:%m/%d/%Y} for {customer}"
        if not customer:
            errors.append(f"A/R Aging Detail row {n}: {what} names no customer")
            continue
        # A Deposit row is a customer's deposit with no invoice: money
        # received and not applied, which is what a Payment row is (#1461).
        kind = {
            "invoice": "invoice",
            "payment": "payment",
            "deposit": "payment",
        }.get(ttype.lower())
        if kind is None or (kind == "invoice") != (open_ > 0) or open_ == 0:
            left_alone += open_
            if open_ == 0:
                notes.append(f"{what} is not carried over: nothing is open on it.")
                continue
            if left_out is not None:
                left_out.append(
                    {"type": ttype, "num": num, "customer": customer, "open": open_}
                )
            head = (
                f"{what} ({open_:,.2f} open) is not carried over: the amount stays "
                "on the export's receivable account, and the customer's aging here"
            )
            tail = f"{'higher' if open_ < 0 else 'lower'} by {abs(open_):,.2f}."
            notes.append(TwoTense(f"{head} will read {tail}", f"{head} reads {tail}"))
            continue
        if kind == "invoice":
            # QuickBooks Online lets two invoices share a number; ours are unique
            base = num or f"QBO-{day:%Y%m%d}"
            numbers[base] = numbers.get(base, 0) + 1
            if numbers[base] > 1 or not num:
                why = (
                    "the report gives it no number"
                    if not num
                    else "another open invoice has its number"
                )
                num = f"{base}-{numbers[base]}"
                notes.append(f"{what}: carried over as invoice {num} ({why})")
        items.append(
            {
                "kind": kind,
                "type": ttype,
                "date": day,
                "num": num[:50],
                "customer": customer[:200],
                "due_date": due,
                "amount": amount,
                "open": open_,
            }
        )
    carried = sum((i["open"] for i in items), Decimal("0"))
    if stated_total is not None and not errors and carried + left_alone != stated_total:
        errors.append(
            f"The A/R Aging Detail report's TOTAL ({stated_total:,.2f}) is not "
            "the sum of its rows: export it again"
        )
    return items, errors, notes


def _rows_not_carried(rows: list[dict]) -> str:
    """The A/R Aging Detail rows not carried over, for a sentence: type,
    number, customer and amount of the first five, then "and N more"."""
    said = [
        f"{r['type']} {r['num']}".strip() + f" for {r['customer']} ({r['open']:,.2f})"
        for r in rows[:5]
    ]
    if len(rows) > 5:
        said.append(f"and {len(rows) - 5} more")
    return ", ".join(said)


def _receivable_name(
    bundle: dict, groups: list[list[dict]], numbered: bool | None = None
) -> str | None:
    """The export's receivable account: the one the Balance Sheet lists
    under Accounts Receivable (if there are several, the one the Journal's
    invoices post to), else the account the invoices debit. ``numbered`` is
    the chart's decision (chart_numbered), so a sub-account named for a
    street ("Accounts Receivable (A/R):88 Larkspur Ln") is spelled here as
    the chart spells it (#1220)."""
    accounts = _chart_specs(bundle, numbered)
    # the path, the name the Journal posts to (NEW-203)
    listed = [spec_path(a) for a in accounts if a.get("receivable")]
    used: dict[str, int] = {}
    for group in groups:
        if group and group[0]["journal"].startswith("Invoice "):
            for row in group:
                if row["debit"] > 0:
                    used[row["account"]] = used.get(row["account"], 0) + 1
    if len(listed) == 1:
        return listed[0]
    for name in sorted(used, key=used.get, reverse=True):
        if not listed or name in listed:
            return name
    return listed[0] if listed else None


def _customer_names(db: Session, bundle: dict) -> dict[str, str]:
    """Every name a customer may go by, lowercased, to the name it has
    here: the books' customers, then the Customer list's names and (when
    one person has it) its Full Name column."""
    names = {c.qb_name.lower(): c.qb_name for c in db.query(Customer).all()}
    if "customers" in bundle:
        listed = parse_contacts(bundle["customers"], "Customer")
        for spec in listed:
            names.setdefault(spec["name"].lower(), spec["name"])
        by_full: dict[str, list[str]] = {}
        for spec in listed:
            if spec.get("full_name"):
                by_full.setdefault(spec["full_name"].lower(), []).append(spec["name"])
        for full, display in by_full.items():
            if len(display) == 1:
                names.setdefault(full, display[0])
    return names


# The words a carried invoice's payment for its paid part opens its notes
# with: it is no unapplied credit, and a second upload does not take it
# for one (#711).
_PAID_PART = "The part of QuickBooks Online invoice"


def _journal_invoices(groups: list[list[dict]], receivable: str) -> dict:
    """What the Journal says of each invoice and customer payment, for
    carrying an open invoice at its total (#711): {"invoices": {(number,
    name): (date, total on the receivable)}, "payments": [(name, date,
    amount off the receivable, number)]}, names lowercased."""
    invoices: dict = {}
    payments: list = []
    for group in groups:
        first = group[0] if group else None
        if first is None:
            continue
        kind = (first.get("type") or "").lower()
        on_ar = sum(
            (r["debit"] - r["credit"] for r in group if r["account"] == receivable),
            Decimal("0"),
        )
        name = (first.get("name") or "").lower()
        if kind == "invoice" and first.get("num"):
            invoices.setdefault((first["num"], name), (first["date"], on_ar))
        elif kind == "payment" and on_ar < 0:
            payments.append((name, first["date"], -on_ar, first.get("num") or ""))
    return {"invoices": invoices, "payments": payments}


def _at_total(item: dict, journal: dict) -> bool:
    """Whether the Journal holds the open invoice ``item`` (its number and
    customer) at a total above what is open: then it is carried at that
    total, dated as the Journal dates it, with a payment for the part paid,
    dated as the Journal's payment of that amount from the customer on or
    after the invoice (else on the invoice's date). Sets item["total"],
    item["paid"], item["paid_on"] and item["paid_ref"]."""
    names = {item["customer"].lower(), item.get("listed_as", "").lower()}
    hit = next(
        (
            journal["invoices"][(item["num"], n)]
            for n in names
            if (item["num"], n) in journal["invoices"]
        ),
        None,
    )
    if hit is None or hit[1] <= item["open"]:
        return False
    day, total = hit
    paid = total - item["open"]
    paid_on, paid_ref = day, ""
    for name, when, amount, num in sorted(
        journal["payments"], key=lambda p: (p[1], p[3])
    ):
        if name in names and when >= day and amount == paid:
            paid_on, paid_ref = when, num
            break
    item.update(date=day, total=total, paid=paid, paid_on=paid_on, paid_ref=paid_ref)
    return True


def _carry_plan(db: Session, bundle: dict) -> dict:
    """What the A/R Aging Detail report carries over, checked against the
    Journal and the books before anything is written: the invoices and
    payments to carry (the ones already here left out), the export's
    receivable account, the errors and the notes. Without the report, a
    note says what the Journal leaves on receivables and how to bring it."""
    from app.models.accounts import Account
    from app.models.invoices import Invoice
    from app.models.payments import Payment
    from app.services.accounting import get_ar_account_id
    from app.services.settings_service import use_account_numbers

    plan = {
        "given": "ar_aging" in bundle,
        "invoices": [],
        "payments": [],
        "duplicates": 0,
        "errors": [],
        "notes": [],
        "receivable": None,
        # the Journal's receivable is 1100 here (#704)
        "onto_control": False,
        # invoices carried at their Journal total, with a payment (#711)
        "at_total": 0,
    }
    if "gl" not in bundle or "coa" not in bundle:
        return plan  # the engine names what is missing
    groups, _ = parse_gl(bundle["gl"])
    # read the chart the way the import's own chart parser does (#1220)
    numbered = chart_numbered(
        bundle["coa"],
        _names_in_use(bundle),
        not use_account_numbers(db),
        _chart_here(db),
    )
    receivable = _receivable_name(bundle, groups, numbered)
    plan["receivable"] = receivable
    left = sum(
        (
            row["debit"] - row["credit"]
            for group in groups
            for row in group
            if row["account"] == receivable
        ),
        Decimal("0"),
    )
    if not plan["given"]:
        if receivable and left:
            plan["notes"].append(
                f"The Journal leaves {left:,.2f} on {receivable}: the invoices still "
                "open and the payments not yet applied. To carry them over as "
                "invoices and customer credits, download QuickBooks Online's A/R "
                "Aging Detail report (Reports → A/R Aging Detail → Export to Excel) "
                "and upload it with the export."
            )
        return plan
    left_out: list[dict] = []
    items, errors, notes = parse_ar_aging(bundle["ar_aging"], left_out)
    left_out_total = sum((r["open"] for r in left_out), Decimal("0"))
    plan["errors"].extend(errors)
    plan["notes"].extend(notes)
    if not items:
        return plan
    if receivable is None:
        plan["errors"].append(
            "The export has no receivable account (the Balance Sheet's Accounts "
            "Receivable): the open invoices cannot be carried over"
        )
        return plan
    try:
        control = db.get(Account, get_ar_account_id(db))
    except Exception:
        control = None
    total = sum((i["open"] for i in items), Decimal("0"))
    # the account the chart import puts the receivable on: the books' own
    # by that path, or, for a company with numbers, the same-named one
    # without the number ("11000 Accounts Receivable" lands on the seeded
    # 1100 Accounts Receivable, #767); the import looks it up the same way
    # (#1448)
    kind = next(
        (
            spec["type"]
            for spec in _chart_specs(bundle, numbered)
            if spec_path(spec).lower() == receivable.lower()
        ),
        None,
    )
    plan["numbered"] = numbered
    plan["receivable_type"] = kind
    found = _landed_account(db, receivable, numbered, kind)
    # The report carries every cent the Journal leaves on the receivable:
    # the Journal's receivable lands on 1100 itself, as the A/P account
    # lands on 2000, and no empty account is left beside it (#704). The
    # carried documents then post nothing: their balance is in 1100 by the
    # history already. A receivable an earlier import made stays as it is.
    plan["onto_control"] = (
        control is not None
        and total == left
        and (found is None or found.id == control.id)
    )
    if (
        control is not None
        and not plan["onto_control"]
        and found is not None
        and found.id == control.id
    ):
        if left_out:
            why = (
                f"The A/R Aging Detail report has {len(left_out)} "
                f"{'row' if len(left_out) == 1 else 'rows'} that "
                f"{'is' if len(left_out) == 1 else 'are'} not carried over: "
                f"{_rows_not_carried(left_out)}, together {left_out_total:,.2f}. "
            )
        else:
            why = (
                f"The A/R Aging Detail report's open balances come to {total:,.2f}, "
                f"and the Journal leaves {left:,.2f} on {receivable} (the report "
                "may have been run on another day than the export). "
            )
        if control.name.lower() == receivable.lower():
            named = f"is named {receivable!r}, as 1100 is here"
        else:
            # a numbered spelling of 1100's name (#1448)
            named = f"is {receivable!r}, which is {label_for(control, db)} here"
        plan["errors"].append(
            why + f"The export's receivable account {named}, so the history posts "
            "to 1100 and "
            f"{left - total:,.2f} would sit in 1100 with no document behind it. "
            "Rename 1100 in the Chart of Accounts here, or rename the account in "
            "QuickBooks Online (its default name is Accounts Receivable (A/R)) and "
            "export again, or import without the A/R Aging Detail report."
        )
        return plan
    names = _customer_names(db, bundle)
    journal = _journal_invoices(groups, receivable)
    unknown = set()
    for item in items:
        item["listed_as"] = item["customer"]  # as the report writes it
        name = names.get(item["customer"].lower())
        if name is None:
            unknown.add(item["customer"])
            name = item["customer"]
        item["customer"] = name
    for name in sorted(unknown):
        head = f"{name} is on the A/R Aging Detail report but not on the Customer list:"
        tail = "created with the carried-over documents"
        plan["notes"].append(
            TwoTense(
                f"{head} the customer will be {tail}", f"{head} the customer was {tail}"
            )
        )
    if plan["onto_control"]:
        receivable_id = control.id
    else:
        receivable_id = found.id if found is not None else None
    here = {
        inv.invoice_number: inv.customer.qb_name
        for inv in db.query(Invoice).options(joinedload(Invoice.customer))
        if inv.customer is not None
    }
    carried_payments: dict[tuple, int] = {}
    if receivable_id is not None:
        for pay in (
            db.query(Payment)
            .options(joinedload(Payment.customer))
            .filter(
                Payment.deposit_to_account_id == receivable_id,
                Payment.is_voided.isnot(True),
            )
        ):
            if (pay.notes or "").startswith(_PAID_PART):
                continue  # the paid part of a carried invoice, not a credit
            cname = pay.customer.qb_name if pay.customer is not None else ""
            key = (cname.lower(), pay.date, Decimal(str(pay.amount)))
            carried_payments[key] = carried_payments.get(key, 0) + 1
    for item in items:
        if item["kind"] == "invoice":
            owner = here.get(item["num"])
            if owner is None:
                if _at_total(item, journal):
                    plan["at_total"] += 1
                plan["invoices"].append(item)
            elif owner.lower() == item["customer"].lower():
                plan["duplicates"] += 1
            else:
                plan["errors"].append(
                    f"Number {item['num']} is on an invoice in the books already, "
                    f"for {owner}, not {item['customer']}"
                )
        else:
            key = (item["customer"].lower(), item["date"], -item["open"])
            if carried_payments.get(key):
                carried_payments[key] -= 1
                plan["duplicates"] += 1
            else:
                plan["payments"].append(item)
    control_name = (
        label_for(control, db) if control is not None else "Accounts Receivable"
    )
    if plan["duplicates"] == len(items):
        plan["notes"].append(
            f"All {len(items)} rows of the A/R Aging Detail report are in the books "
            "already from an earlier import: nothing is carried over twice."
        )
        return plan
    if plan["duplicates"]:
        plan["notes"].append(_rows_here_already("A/R", plan["duplicates"], len(items)))
    if plan["at_total"]:
        plan["notes"].append(
            f"{plan['at_total']} of the open invoices "
            f"{'is' if plan['at_total'] == 1 else 'are'} carried at "
            f"{'its' if plan['at_total'] == 1 else 'their'} total from the "
            "Journal, with a customer payment for the part already paid, so "
            "the customer's history reads as it did in QuickBooks Online."
        )
    if plan["onto_control"]:
        head = (
            f"The A/R Aging Detail report's open invoices and unapplied payments "
            f"come to {total:,.2f}, what the Journal leaves on {receivable}: "
            f"{receivable} is {control_name} here, so the Journal"
        )
        tail = "across as its invoices and customer credits."
        plan["notes"].append(
            TwoTense(
                f"{head} posts to it and no second receivable account is made; "
                f"they come {tail}",
                f"{head} posted to it and no second receivable account was made; "
                f"they came {tail}",
            )
        )
    elif total == left:
        head = (
            f"The A/R Aging Detail report's open invoices and unapplied payments "
            f"come to {total:,.2f}, what the Journal leaves on {receivable}: they"
        )
        tail = f"to {control_name} as invoices and customer credits, and {receivable}"
        plan["notes"].append(
            TwoTense(
                f"{head} move {tail} ends at zero.",
                f"{head} moved {tail} ended at zero.",
            )
        )
    else:
        if not left_out:
            why = " (a report run on another day than the export)"
        else:
            why = (
                ". The rows not carried over come to "
                f"{left_out_total:,.2f}: {_rows_not_carried(left_out)}"
            )
            if left_out_total != left - total:
                why += (
                    "; the rest is likely a report run on another day than the export"
                )
        plan["notes"].append(
            f"The A/R Aging Detail report's open balances come to {total:,.2f}, and "
            f"the Journal leaves {left:,.2f} on {receivable}: the difference, "
            f"{left - total:,.2f}, stays on {receivable}{why}."
        )
    return plan


def _carry_item(db: Session, receivable_id: int):
    from app.models.items import Item, ItemType

    item = db.query(Item).filter(Item.name == CARRY_ITEM).first()
    if item is None:
        item = Item(
            name=CARRY_ITEM,
            item_type=ItemType.SERVICE,
            description=(
                "Open balances carried over from QuickBooks Online. Its income "
                "account is the imported receivable account on purpose: the "
                "sales are in the imported history already."
            ),
            rate=Decimal("0"),
            is_taxable=False,
            is_active=True,
        )
        db.add(item)
    item.income_account_id = receivable_id
    db.flush()
    return item


def _carried_receivable(db: Session, plan: dict):
    """The books' account the export's receivable landed on, looked up as
    the plan looked it up (_landed_account), for a carry-over that does
    not post onto 1100 itself. One the books do not hold is a sentence for
    the person importing, not a crash (#1448)."""
    found = _landed_account(
        db, plan["receivable"], plan.get("numbered"), plan.get("receivable_type")
    )
    if found is None:
        raise DataProblem(
            f"The export's receivable account {plan['receivable']!r} is not in "
            "the Chart of Accounts here, so the A/R Aging Detail report's open "
            "invoices and unapplied payments cannot be carried over. Import "
            "without the A/R Aging Detail report, then enter them by hand."
        )
    return found


def _check_carried_receivable(db: Session, plan: dict, accounts: list[dict]) -> None:
    """Refuse, before anything is written, a carry-over whose receivable
    neither the chart import makes or places (one of its accounts) nor
    the books hold (#1448)."""
    if not (plan["invoices"] or plan["payments"]) or plan.get("onto_control"):
        return
    wanted = plan["receivable"].lower()
    if any(spec_path(spec).lower() == wanted for spec in accounts):
        return
    _carried_receivable(db, plan)


def _import_carried(db: Session, plan: dict) -> tuple[int, int]:
    """Carry the plan's invoices and payments over: each invoice with its
    number, dates and open balance on the CARRY_ITEM line (its posting:
    1100 debited, the receivable account credited), each unapplied
    payment for its open part, unapplied (its posting: the receivable
    account debited, 1100 credited). Returns (invoices, payments).

    An invoice the Journal holds at a larger total is carried at that
    total, with a customer payment for the part already paid applied to it
    (its posting: the receivable account debited, 1100 credited), so it
    reads as it did and 1100 moves by its open balance alone (#711).

    When the Journal's receivable is 1100 itself (plan["onto_control"],
    #704) the history has put the open balances there already: the
    documents post nothing, and CARRY_ITEM's account is 1100, so an edit of
    one posts nothing either.

    CARRY_ITEM is made inactive once they are written: it stays on them and
    out of every item picker (#711)."""
    from app.models.accounts import Account
    from app.models.invoices import Invoice, InvoiceLine, InvoiceStatus
    from app.models.payments import Payment, PaymentAllocation
    from app.routes.invoices.helpers import _post_invoice_journal
    from app.services.accounting import create_journal_entry, get_ar_account_id
    from app.services.sub_customers import invoice_addresses

    if not (plan["invoices"] or plan["payments"]):
        return 0, 0
    ar_id = get_ar_account_id(db)
    if plan.get("onto_control"):
        receivable = db.get(Account, ar_id)
    else:
        # where the chart import put it, found as the plan found it (#1448)
        receivable = _carried_receivable(db, plan)
    post = not plan.get("onto_control")
    item = _carry_item(db, receivable.id)
    from app.services.jobs_service import resolve_customer_and_job

    customers = {c.qb_name.lower(): c for c in db.query(Customer).all()}

    def customer(name):
        """The customer the report names; "Parent:Sub" is the sub-customer
        (#638), made under its parent when the list did not carry it."""
        found = customers.get(name.lower())
        if found is None and ":" in name:
            found, _job = resolve_customer_and_job(db, name, sub_customers=True)
        if found is None:
            found = Customer(name=name)
            db.add(found)
            db.flush()
        customers[name.lower()] = found
        return found

    def payment_posting(payment, who, amount, memo):
        """The receivable debited and 1100 credited by ``amount``."""
        if not post:
            return
        txn = create_journal_entry(
            db,
            payment.date,
            f"Payment from {who.name} (carried over from QuickBooks Online)",
            [
                {
                    "account_id": receivable.id,
                    "debit": amount,
                    "credit": Decimal("0"),
                    "description": memo,
                },
                {
                    "account_id": ar_id,
                    "debit": Decimal("0"),
                    "credit": amount,
                    "description": memo,
                },
            ],
            source_type="payment",
            source_id=payment.id,
            reference=payment.reference or "",
        )
        payment.transaction_id = txn.id

    for spec in plan["invoices"]:
        who = customer(spec["customer"])
        amount = spec["open"]
        total = spec.get("total") or amount
        paid = total - amount
        partly = spec["amount"] != amount
        invoice = Invoice(
            invoice_number=spec["num"],
            customer_id=who.id,
            status=InvoiceStatus.PARTIAL if paid else InvoiceStatus.SENT,
            date=spec["date"],
            due_date=spec["due_date"],
            terms="",
            subtotal=total,
            tax_rate=Decimal("0"),
            tax_amount=Decimal("0"),
            total=total,
            amount_paid=Decimal("0"),
            balance_due=total,
            notes=(
                "Carried over from QuickBooks Online's A/R Aging Detail report: "
                + (
                    f"the sale is in the imported history, at its total, with "
                    f"the {paid:,.2f} already paid."
                    if paid
                    else "the sale is in the imported history, and this is "
                    "what was open."
                )
            ),
            # The report carries no address: billed as a new invoice is,
            # through the one helper, the payer's Bill To (the property's
            # street under its name for a tenant billed with it) and the
            # customer's ship-to.
            **invoice_addresses(db, who),
        )
        db.add(invoice)
        db.flush()
        line = InvoiceLine(
            invoice_id=invoice.id,
            item_id=item.id,
            description=(
                f"QuickBooks Online invoice {spec['num']} of {spec['date']:%m/%d/%Y}"
                + (
                    f" for {spec['amount']:,.2f}, {amount:,.2f} of it open"
                    if partly and not paid
                    else ""
                )
            ),
            quantity=Decimal("1"),
            rate=total,
            amount=total,
            is_taxable=False,
            line_order=0,
        )
        db.add(line)
        db.flush()
        if post:
            txn = _post_invoice_journal(db, invoice, [line], who.name)
            # A $0.00 line posts no journal (#499).
            invoice.transaction_id = txn.id if txn is not None else None
        if paid:
            payment = Payment(
                customer_id=who.id,
                date=spec.get("paid_on") or spec["date"],
                amount=paid,
                reference=spec.get("paid_ref") or None,
                deposit_to_account_id=receivable.id,
                notes=(
                    f"{_PAID_PART} {spec['num']} already paid there. The money "
                    "is in the imported history."
                ),
            )
            db.add(payment)
            db.flush()
            db.add(
                PaymentAllocation(
                    payment_id=payment.id, invoice_id=invoice.id, amount=paid
                )
            )
            invoice.amount_paid = paid
            invoice.balance_due = amount
            payment_posting(payment, who, paid, "Paid part carried over")
    for spec in plan["payments"]:
        who = customer(spec["customer"])
        amount = -spec["open"]
        payment = Payment(
            customer_id=who.id,
            date=spec["date"],
            amount=amount,
            reference=spec["num"] or None,
            deposit_to_account_id=receivable.id,
            notes=(
                "Carried over from QuickBooks Online's A/R Aging Detail report: "
                + (
                    f"a payment of {-spec['amount']:,.2f}, {amount:,.2f} of it not "
                    "applied there"
                    if spec["amount"] != spec["open"]
                    else "a payment not applied there"
                )
                + ". The money is in the imported history."
            ),
        )
        db.add(payment)
        db.flush()
        payment_posting(payment, who, amount, "Unapplied payment carried over")
    if not post:
        # the name a void of one of them moves its balance to (#704)
        from app.services.settings_service import set_setting

        set_setting(db, RECEIVABLE_SETTING, plan["receivable"])
    # on the carried invoices, in no picker (#711)
    item.is_active = False
    db.flush()
    return len(plan["invoices"]), len(plan["payments"])


# ── voiding a document carried onto 1100 (#704) ────────────────────────────
#
# With the export's receivable on 1100 itself, a carried invoice or payment
# has no posting of its own: its balance is in 1100 by the history. A void
# takes it off the A/R aging, so it also moves the amount off 1100, to
# QuickBooks Online's own receivable account (by the name the export used,
# made when first needed), as the carry-over through that account did
# before: the aging still equals 1100, and nothing leaves the books.

RECEIVABLE_SETTING = "qbo_export_receivable_name"
_DEFAULT_RECEIVABLE = "Accounts Receivable (A/R)"


def _ar_control(db: Session):
    from app.models.accounts import Account
    from app.services.accounting import get_ar_account_id

    try:
        return db.get(Account, get_ar_account_id(db))
    except Exception:  # MissingControlAccount: nothing carried onto it
        return None


def is_carried_invoice(db: Session, invoice) -> bool:
    """An invoice the carry-over wrote onto 1100 with no posting."""
    if invoice.transaction_id is not None:
        return False
    control = _ar_control(db)
    if control is None:
        return False
    return any(
        line.item is not None
        and line.item.name == CARRY_ITEM
        and line.item.income_account_id == control.id
        for line in invoice.lines
    )


def is_carried_payment(db: Session, payment) -> bool:
    """A customer payment the carry-over wrote onto 1100 with no posting:
    an unapplied credit, or the paid part of an invoice."""
    if payment.transaction_id is not None:
        return False
    control = _ar_control(db)
    if control is None or payment.deposit_to_account_id != control.id:
        return False
    notes = payment.notes or ""
    return notes.startswith(_PAID_PART) or notes.startswith(
        "Carried over from QuickBooks Online"
    )


def _receivable_account(db: Session, control):
    """QuickBooks Online's receivable account, made now if the books lack
    it: an Other Current Asset, not a control."""
    from app.models.accounts import Account, AccountType, DetailType
    from app.services.settings_service import get_setting_raw

    name = (get_setting_raw(db, RECEIVABLE_SETTING) or "").strip()
    name = name or _DEFAULT_RECEIVABLE
    found = books_by_name(db).get(name.lower())
    if found is not None and found.id == control.id:
        # the export named it as 1100 is named here
        name = f"{name} (QuickBooks Online)"
        found = books_by_name(db).get(name.lower())
    if found is not None:
        return found
    account = Account(
        name=name[:200],
        account_type=AccountType.ASSET,
        detail_type=DetailType.OTHER_CURRENT_ASSET.value,
        description=(
            "QuickBooks Online's receivable: the balances of carried-over "
            "invoices and customer credits voided here."
        ),
    )
    db.add(account)
    db.flush()
    return account


def void_carried_posting(db: Session, *, invoice=None, payment=None) -> str | None:
    """For a carried document voided: the entry that moves what the void
    takes off the aging off 1100 (an invoice's open balance to QuickBooks'
    receivable; a payment's amount back from it), dated today. Returns the
    sentence for the person, or None for any other document. Call it
    before the document's own amounts change."""
    from datetime import date

    from app.services.accounting import create_journal_entry

    if invoice is not None:
        if not is_carried_invoice(db, invoice):
            return None
        amount = Decimal(str(invoice.balance_due or 0))
        from app.services.donor_documents import document_label
        from app.services.terminology import terms_from_db

        what = f"{document_label(invoice, terms_from_db(db))} {invoice.invoice_number}"
        source_type, source_id = "invoice_void", invoice.id
        reference = invoice.invoice_number or ""
    else:
        if payment is None or not is_carried_payment(db, payment):
            return None
        amount = Decimal(str(payment.amount or 0))
        what = "Payment" + (f" {payment.reference}" if payment.reference else "")
        source_type, source_id = "payment_void", payment.id
        reference = payment.reference or ""
    if amount <= 0:
        return None
    control = _ar_control(db)
    receivable = _receivable_account(db, control)
    memo = f"VOID {what}, carried over from QuickBooks Online"
    off_control = invoice is not None  # an invoice leaves 1100; a payment returns
    create_journal_entry(
        db,
        date.today(),
        memo,
        [
            {
                "account_id": receivable.id if off_control else control.id,
                "debit": amount,
                "credit": Decimal("0"),
                "description": memo,
            },
            {
                "account_id": control.id if off_control else receivable.id,
                "debit": Decimal("0"),
                "credit": amount,
                "description": memo,
            },
        ],
        source_type=source_type,
        source_id=source_id,
        reference=reference,
    )
    control_name = label_for(control, db)
    if off_control:
        return (
            f"{what} was carried over from QuickBooks Online: its {amount:,.2f} "
            f"moved from {control_name} to {receivable.name}, where it sat in "
            "QuickBooks Online."
        )
    return (
        f"{what} was carried over from QuickBooks Online: its {amount:,.2f} "
        f"moved from {receivable.name} back to {control_name}."
    )


# ── the open bills: the A/P Aging Detail report (#713) ─────────────────────
#
# The payables mirror of the A/R Aging Detail report. The Journal posts the
# bills, bill payments and vendor credits to the export's payable account,
# which is 2000 Accounts Payable here (#704): 2000 carries their balance by
# the history, with no bill behind it, so A/P Aging and Pay Bills showed
# nothing. The report, a download of its own beside the zip (Reports → A/P
# Aging Detail → Export to Excel), lists what was open; each row comes
# across as a document on 2000 with no posting of its own, as an invoice
# carried onto 1100 does: an open bill as a bill for its open balance (its
# one line on 2000 itself, the counterpart the A/R side's carry item has on
# 1100), an unapplied vendor credit as a vendor credit, an unapplied bill
# payment as a bill payment applied to no bill. A/P Aging then equals 2000,
# and every vendor's balance its aging row.

# What a carried-over payables document's notes open with: a second upload
# knows it, and does not carry it twice.
_AP_CARRIED = "Carried over from QuickBooks Online's A/P Aging Detail report"
# What the bill payment for a carried bill's paid part opens its notes with:
# it is no unapplied payment, and a second upload does not take it for one.
_AP_PAID_PART = "The part of QuickBooks Online bill"
# The setting that keeps the export's payable account's name, for the
# account a void of a carried payables document moves its amount to.
PAYABLE_SETTING = "qbo_export_payable_name"
_DEFAULT_PAYABLE = "Accounts Payable (A/P)"
# The source types of the entry such a void posts, by the document's kind:
# not the document's own "<kind>_void", which Books Check reads as the
# reversal of its posting. Each is document-keyed in app/services/voids.py
# (its source_id is the document's id), and the document has no posting, so
# the register finds nothing of its own voided by it.
CARRY_VOID_SOURCES = {
    "bill": "qbo_carry_bill_void",
    "vendor_credit": "qbo_carry_vendor_credit_void",
    "bill_payment": "qbo_carry_bill_payment_void",
}

# The vendor column of the A/P Aging Detail report: "Vendor display name"
# as QuickBooks Online writes it, the older "Vendor" and "Vendor full name",
# and the Supplier spellings some regions' companies have.
VENDOR_LABEL_COLUMN = re.compile(r"(vendor|supplier)s?( display name| full name)?")


def _aging_title(text: str) -> str:
    """The rows above an aging report's Date / Open balance header, as one
    line ("" when the report has no such header)."""
    rows = _rows(text)
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if "date" in cells and "open balance" in cells:
            return " ".join(c.strip() for r in rows[:i] for c in r if c.strip())
    return ""


def _place_agings(bundle: dict) -> dict:
    """An aging report placed by its title when its name says the other
    side ("Aging.xlsx" holding the A/P Aging Detail is read as the A/P
    report), so neither is refused for the other's title."""
    out = dict(bundle)
    sides = {
        "ar_aging": re.compile(r"\bA/?R\s+aging\b", re.I),
        "ap_aging": re.compile(r"\bA/?P\s+aging\b", re.I),
    }
    for kind, other in (("ar_aging", "ap_aging"), ("ap_aging", "ar_aging")):
        text = bundle.get(kind)
        if text is None or other in bundle:
            continue
        title = _aging_title(text)
        if sides[other].search(title) and not sides[kind].search(title):
            out[other] = out.pop(kind)
    return out


# A cell reference in a report's formula ("H7"), and a formula of figures
# and cell references added and taken away ("=H8+H13+H16"), the only kind
# QuickBooks Online writes in the A/P Aging Detail report's totals.
_CELL_REF = re.compile(r"([A-Z]{1,3})([0-9]+)")
_SUM_FORMULA = re.compile(
    r"=\s*[+-]?\s*(?:[A-Z]{1,3}[0-9]+|[0-9.]+)(?:\s*[+-]\s*(?:[A-Z]{1,3}[0-9]+|[0-9.]+))*\s*"
)
_DAY_FIRST = re.compile(r"\s*([0-9]{1,2})/([0-9]{1,2})/([0-9]{2,4})\s*")


def _column_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1


def _formula_value(rows: list[list[str]], text: str, depth: int = 0) -> Decimal | None:
    """A total cell's figure: the figure itself, or a formula of figures and
    cells added and taken away worked out from the sheet's own cells (a
    cell that is a formula in turn is worked out the same way). None for
    anything else, or a cell beyond the sheet."""
    text = (text or "").strip()
    if not text.startswith("="):
        try:
            return parse_amount(text)
        except Exception:  # DataProblem
            return None
    if depth > 20 or not _SUM_FORMULA.fullmatch(text):
        return None
    total = Decimal("0")
    for sign, term in re.findall(r"([+-]?)\s*([A-Z]{1,3}[0-9]+|[0-9.]+)", text[1:]):
        ref = _CELL_REF.fullmatch(term)
        if ref:
            r, c = int(ref.group(2)) - 1, _column_index(ref.group(1))
            if r >= len(rows):
                return None
            value = _formula_value(rows, _cell(rows[r], c), depth + 1)
        else:
            try:
                value = Decimal(term)
            except Exception:  # InvalidOperation
                value = None
        if value is None:
            return None
        total += -value if sign == "-" else value
    return total


def parse_ap_aging(csv_text: str) -> tuple[list[dict], list[str], list[str]]:
    """The A/P Aging Detail report's rows as {kind, type, row, date, num,
    vendor, due_date, amount, open}: kind "bill" for a bill with an open
    balance, "credit" for a vendor credit not (fully) applied and "payment"
    for a bill payment not (fully) applied, whose open balances are
    negative. The report's layout, as the 2026-11-22 download writes it:
    the company, the title, the period, a blank row, the header (an empty
    first column, then Date, Transaction type, Num, Vendor display name, Due
    date, Past due, Amount, Open balance; an earlier download had no empty
    first column, and both are read), a section per aging bucket opened by
    its heading in the first column and closed by its "Total for" row, a
    TOTAL row and the time it was run. The totals are formulas, worked out
    from the rows' cells and checked against the rows read.
    Returns the rows, the errors (a row that cannot be read: nothing is
    carried) and the notes (a row left where it is, by its row number)."""
    rows = _rows(csv_text)
    items: list[dict] = []
    errors: list[str] = []
    notes: list[str] = []
    header_at = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if "date" in cells and "open balance" in cells:
            header_at = i
            break
    if header_at is None:
        title = " ".join(c.strip() for r in rows[:4] for c in r if c.strip())
        if re.search(r"\bsummary\b", title, re.I):
            errors.append(
                "This is the A/P Aging Summary report, which lists each vendor's "
                "total and none of the bills behind it. Upload the A/P Aging "
                "Detail report instead (Reports → A/P Aging Detail → Export to "
                "Excel), as it downloads"
            )
        else:
            errors.append(
                "The A/P Aging Detail report has no row with Date and Open balance "
                "columns: export it from QuickBooks Online (Reports → A/P Aging "
                "Detail → Export to Excel) and upload it as it downloads"
            )
        return items, errors, notes
    header = [c.strip().lower() for c in rows[header_at]]

    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    twice = [
        name
        for name in ("date", "transaction type", "amount", "open balance", "due date")
        if header.count(name) > 1
    ]
    if twice:
        errors.append(
            f"The A/P Aging Detail report has more than one {twice[0].capitalize()} "
            "column, so the import cannot tell which to read: export it with the "
            "report's own columns"
        )
        return items, errors, notes
    i_date, i_type = col("date"), col("transaction type", "type")
    i_num, i_due = col("num", "no.", "number"), col("due date")
    i_vendor = col("vendor display name", "vendor", "vendor full name")
    if i_vendor is None:
        for n, name in enumerate(header):
            if VENDOR_LABEL_COLUMN.fullmatch(name):
                i_vendor = n
                break
    i_amount, i_open = col("amount"), col("open balance")
    if None in (i_type, i_vendor):
        errors.append(
            "The A/P Aging Detail report lacks its Transaction type or Vendor "
            "column (Vendor display name, or Supplier display name, as "
            "QuickBooks labels it): export it with the report's own columns"
        )
        return items, errors, notes
    if i_due is None:
        notes.append(
            "The A/P Aging Detail report has no Due date column: each bill is "
            "carried with its own date as its due date. Export the report with "
            "its own columns to keep the due dates."
        )
    stated_total = None
    total_unread = False
    left_alone = Decimal("0")  # the open balances of rows not carried over
    for n, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        label = _cell(row, 0).strip()
        if label.upper() == "TOTAL":
            stated_total = _formula_value(rows, _cell(row, i_open))
            total_unread = stated_total is None and bool(_cell(row, i_open).strip())
            continue
        if label.lower().startswith("total for "):
            continue  # a bucket's total: TOTAL is checked
        raw_date = _cell(row, i_date).strip()
        ttype = _cell(row, i_type).strip()
        raw_open = _cell(row, i_open).strip()
        raw_amount = _cell(row, i_amount).strip() if i_amount is not None else ""
        if not raw_date or not ttype:
            if raw_open or raw_amount:
                errors.append(
                    f"A/P Aging Detail row {n} has an amount but no "
                    f"{'date' if not raw_date else 'transaction type'}: export "
                    "the report again with its own columns"
                )
            continue  # a bucket's heading, a blank, the footer
        vendor = _cell(row, i_vendor).strip()
        num = _cell(row, i_num).strip() if i_num is not None else ""
        doc = " ".join(p for p in (ttype, num) if p)
        raw_due = _cell(row, i_due).strip() if i_due is not None else ""
        try:
            day = parse_date(raw_date, _DATE_FORMATS)
            due = parse_date(raw_due, _DATE_FORMATS) if raw_due else day
        except Exception as exc:  # DataProblem: an unreadable date
            day_first = [
                m
                for m in (_DAY_FIRST.fullmatch(raw_date), _DAY_FIRST.fullmatch(raw_due))
                if m and int(m.group(1)) > 12 and int(m.group(2)) <= 12
            ]
            if day_first:
                errors.append(
                    f"A/P Aging Detail row {n}: the date {day_first[0].group(0).strip()} "
                    "reads day first. SlowBooks Pro reads this report's dates month "
                    "first (MM/DD/YYYY), as QuickBooks Online writes them for a US "
                    "company: set the company's date format to MM/DD/YYYY and export "
                    "the report again"
                )
            else:
                errors.append(f"A/P Aging Detail row {n}: {exc}")
            continue
        what = f"{doc} of {day:%m/%d/%Y}" + (f" for {vendor}" if vendor else "")
        if not raw_open:
            errors.append(
                f"A/P Aging Detail row {n}: the {what} has no Open balance: "
                "export the report again"
            )
            continue
        if i_amount is not None and not raw_amount:
            errors.append(
                f"A/P Aging Detail row {n}: the {what} has no Amount: export the "
                "report again"
            )
            continue
        try:
            open_ = parse_amount(raw_open)
            amount = parse_amount(raw_amount) if i_amount is not None else open_
        except Exception as exc:  # DataProblem: an unreadable amount
            errors.append(f"A/P Aging Detail row {n}: {exc}")
            continue
        if not vendor:
            errors.append(f"A/P Aging Detail row {n}: the {what} names no vendor")
            continue
        if not open_:
            notes.append(
                f"A/P Aging Detail row {n}: the {what} has nothing open, so "
                "there is nothing to carry over for it."
            )
            continue
        lowered = ttype.lower()
        if lowered == "bill":
            known, kind = True, "bill" if open_ > 0 else None
        elif lowered in ("vendor credit", "supplier credit"):
            known, kind = True, "credit" if open_ < 0 else None
        elif lowered.startswith(("bill payment", "supplier payment")):
            known, kind = True, "payment" if open_ < 0 else None
        else:
            known, kind = False, None
        if kind is None:
            left_alone += open_
            why = (
                "a bill is carried for what is still owed on it and a credit or a "
                "payment for what is not yet applied, and this open balance is "
                "the other way round"
                if known
                else "the import carries open bills, vendor credits and bill "
                "payments, and QuickBooks Online's A/P Aging Detail report "
                "names this row's type for none of them"
            )
            notes.append(
                f"A/P Aging Detail row {n}: the {what} ({open_:,.2f} open) is not "
                f"carried over: {why}. Its balance stays on Accounts Payable with "
                "no document behind it; enter it after the import."
            )
            continue
        if not amount or (amount > 0) != (open_ > 0) or abs(open_) > abs(amount):
            errors.append(
                f"A/P Aging Detail row {n}: the {what} is open for {open_:,.2f}, "
                f"which does not fit within its amount of {amount:,.2f}. Check "
                "the row in QuickBooks Online and export the report again"
            )
            continue
        if len(num) > 50:
            notes.append(
                f"A/P Aging Detail row {n}: the number {num} is longer than 50 "
                f"characters and is carried over as {num[:50]}."
            )
        items.append(
            {
                "kind": kind,
                "type": ttype,
                "row": n,
                "date": day,
                "num": num[:50],
                "vendor": vendor[:200],
                "due_date": due,
                "amount": amount,
                "open": open_,
            }
        )
    carried = sum((i["open"] for i in items), Decimal("0"))
    if stated_total is not None and not errors and carried + left_alone != stated_total:
        errors.append(
            f"The A/P Aging Detail report's TOTAL ({stated_total:,.2f}) is not "
            f"the sum of the rows read ({carried + left_alone:,.2f}): export it "
            "again and upload it as it downloads"
        )
    elif total_unread and not errors:
        notes.append(
            "The A/P Aging Detail report's TOTAL could not be worked out, so the "
            "rows read were not checked against it."
        )
    return items, errors, notes


def _chart_specs(bundle: dict, numbered: bool | None = None) -> list[dict]:
    """The export's chart as parse_coa reads it, the dry run's notes left
    as they were (parse_coa keeps its notes for the dry run). ``numbered``
    is the chart's decision (chart_numbered), so an account named for a
    street is spelled here as the chart spells it (#1220)."""
    saved = list(_COA_NOTES)
    saved_unplaced = list(_COA_UNPLACED)
    saved_unread = list(_COA_UNREAD)
    try:
        accounts, _ = parse_coa(bundle.get("coa", ""), numbered=numbered)
    finally:
        _COA_NOTES[:] = saved
        _COA_UNPLACED[:] = saved_unplaced
        _COA_UNREAD[:] = saved_unread
    return accounts


def _payable_specs(accounts: list[dict]) -> list[dict]:
    """The export's payable account(s): the Balance Sheet's Accounts
    Payable; of several, the one named "Accounts Payable (A/P)". One is
    2000 here (_onto_controls)."""
    payables = [a for a in accounts if a.get("payable")]
    if len(payables) > 1:
        payables = [
            a for a in payables if spec_path(a).lower() == "accounts payable (a/p)"
        ]
    return payables


def _vendor_names(db: Session, bundle: dict) -> tuple[dict[str, str], set[str]]:
    """Every name a vendor may go by, lowercased, to the name it has here
    (the books' vendors, then the Vendor list's names and, when one vendor
    has it, its Full Name), and the lowercased names the books and the
    list hold."""
    names = {v.name.lower(): v.name for v in db.query(Vendor).all()}
    if "vendors" in bundle:
        listed = parse_contacts(bundle["vendors"], "Vendor")
        for spec in listed:
            names.setdefault(spec["name"].lower(), spec["name"])
        by_full: dict[str, list[str]] = {}
        for spec in listed:
            if spec.get("full_name"):
                by_full.setdefault(spec["full_name"].lower(), []).append(spec["name"])
        for full, display in by_full.items():
            if len(display) == 1:
                names.setdefault(full, display[0])
    return names, set(names)


def _journal_bill_payments(gl_text: str, payable: str) -> list[tuple]:
    """The Journal's bill payments, for dating a carried bill's paid part
    (#711's mirror): [(vendor lowercased, date, amount off the payable,
    number)]."""
    key = strip_code_suffix(payable)
    groups, _ = parse_gl(gl_text)
    out = []
    for group in groups:
        first = group[0] if group else None
        if first is None:
            continue
        kind = (first.get("type") or "").lower()
        if not kind.startswith(("bill payment", "supplier payment")):
            continue
        off = sum(
            (
                (r["debit"] or Decimal("0")) - (r["credit"] or Decimal("0"))
                for r in group
                if strip_code_suffix(r["account"]) == key
            ),
            Decimal("0"),
        )
        if off > 0:
            name = (first.get("name") or "").lower()
            out.append((name, first["date"], off, first.get("num") or ""))
    return out


def _bill_at_total(item: dict, journal: list[tuple]) -> None:
    """A bill the report shows partly paid (its Amount above its Open
    balance) is carried at its Amount with a bill payment for the part
    paid, dated as the Journal's payment of that amount to the vendor on or
    after the bill (else on the bill's date). Sets item["total"],
    item["paid"], item["paid_on"] and item["paid_ref"]."""
    paid = item["amount"] - item["open"]
    names = {item["vendor"].lower(), item.get("listed_as", "").lower()}
    paid_on, paid_ref = item["date"], ""
    for name, when, amount, num in sorted(journal, key=lambda p: (p[1], p[3])):
        if name in names and when >= item["date"] and amount == paid:
            paid_on, paid_ref = when, num
            break
    item.update(total=item["amount"], paid=paid, paid_on=paid_on, paid_ref=paid_ref)


def _carried_shape(doc, ap_id: int) -> bool:
    """A bill or a vendor credit as the A/P carry-over writes one, whatever
    its status: no posting, and every line on 2000 itself."""
    if doc.transaction_id is not None:
        return False
    lines = list(doc.lines)
    return bool(lines) and all(ln.account_id == ap_id for ln in lines)


def _named_payable_entries(db: Session, ap_id: int) -> list[int]:
    """The entries an earlier import of this export brought onto 2000 and
    named for a vendor (#915)."""
    from app.models.transactions import Transaction, TransactionLine

    return [
        tid
        for (tid,) in db.query(Transaction.id)
        .filter(
            Transaction.source_type == SOURCE_TYPE,
            Transaction.vendor_id.isnot(None),
            Transaction.id.in_(
                db.query(TransactionLine.transaction_id).filter(
                    TransactionLine.account_id == ap_id
                )
            ),
        )
        .order_by(Transaction.id)
    ]


def _payables_plan(db: Session, bundle: dict) -> dict:
    """What the A/P Aging Detail report carries over, checked against the
    Journal and the books before anything is written: the bills, vendor
    credits and bill payments to carry (the ones an earlier import carried
    left out), the vendors matched and to be made, the errors and the
    notes."""
    from app.models.bills import Bill, BillPayment
    from app.models.vendor_credits import VendorCredit
    from app.services.accounting import get_ap_account_id

    plan = {
        "given": "ap_aging" in bundle,
        "bills": [],
        "credits": [],
        "payments": [],
        "duplicates": 0,
        "errors": [],
        "notes": [],
        "payable": None,
        "vendors_matched": 0,
        "vendors_created": 0,
        "total": Decimal("0"),
        "unname": [],
    }
    if not plan["given"] or "gl" not in bundle or "coa" not in bundle:
        return plan  # the engine names what is missing; W-117's note stands
    items, errors, notes = parse_ap_aging(bundle["ap_aging"])
    plan["errors"].extend(errors)
    plan["notes"].extend(notes)
    if not items:
        if not errors:
            plan["notes"].append(
                "The A/P Aging Detail report lists no open bills, vendor credits "
                "or bill payments: none are carried over."
            )
        return plan
    from app.services.settings_service import use_account_numbers

    # read the chart the way the import's own chart parser does (#1220)
    numbered = chart_numbered(
        bundle["coa"],
        _names_in_use(bundle),
        not use_account_numbers(db),
        _chart_here(db),
    )
    payables = _payable_specs(_chart_specs(bundle, numbered))
    try:
        control = db.get(Account, get_ap_account_id(db))
    except Exception:  # MissingControlAccount
        control = None
    if len(payables) != 1 or control is None:
        read = sum((i["open"] for i in items), Decimal("0"))
        if control is None:
            why = "these books have no Accounts Payable account (2000)."
        elif not payables:
            why = (
                "the export's Balance Sheet has no Accounts Payable account. "
                "Check that the report and the Export data zip come from the "
                "same company."
            )
        else:
            why = (
                "the export's Balance Sheet has more than one Accounts Payable "
                "account and none is named Accounts Payable (A/P)."
            )
        plan["errors"].append(
            f"The A/P Aging Detail report lists {len(items)} open "
            f"{'item' if len(items) == 1 else 'items'} ({read:,.2f}), and they "
            f"cannot be carried over: {why}"
        )
        return plan
    payable = spec_path(payables[0])
    plan["payable"] = payable
    left = _payable_balance({"gl": bundle["gl"]}, payable)
    names, known = _vendor_names(db, bundle)
    matched, unknown = set(), set()
    for item in items:
        item["listed_as"] = item["vendor"]  # as the report writes it
        name = names.get(item["vendor"].lower())
        if name is None:
            unknown.add(item["vendor"])
            name = item["vendor"]
        else:
            matched.add(name.lower())
        item["vendor"] = name
    plan["vendors_matched"] = len(matched)
    plan["vendors_created"] = len({n.lower() for n in unknown})
    # A vendor name with a colon is how QuickBooks writes a sub-vendor
    # (Parent:Child). No download has shown one, so one the Vendor list does
    # not hold is refused by its row rather than made a vendor of that name.
    for item in items:
        if item["vendor"] in unknown and ":" in item["vendor"]:
            plan["errors"].append(
                f"A/P Aging Detail row {item['row']}: the vendor "
                f"{item['vendor']} is not on the Vendor list, and its name reads "
                "as a sub-vendor (Parent:Child), which the import does not carry "
                "over. Upload the Vendors list from the same Export data zip, or "
                "enter this bill after the import"
            )
    if plan["errors"]:
        return plan
    for name in sorted(unknown):
        head = f"{name} is on the A/P Aging Detail report but not on the Vendor list:"
        tail = "created with the carried-over documents"
        plan["notes"].append(
            TwoTense(
                f"{head} the vendor will be {tail}", f"{head} the vendor was {tail}"
            )
        )
    # What an earlier import carried, so a second upload does not carry it
    # twice: known by its shape (no posting, every line on 2000; a bill
    # payment paid from 2000 with no posting and applied to no bill), which
    # an edit of its notes does not change, voided ones included (a void
    # has moved its amount off the aging already).
    carried_bills: dict[tuple, int] = {}
    for bill in db.query(Bill).filter(Bill.transaction_id.is_(None)):
        if not _carried_shape(bill, control.id):
            continue
        key = (bill.vendor.name.lower(), bill.date, Decimal(str(bill.total)))
        carried_bills[key] = carried_bills.get(key, 0) + 1
    carried_credits: dict[tuple, int] = {}
    for vc in db.query(VendorCredit).filter(VendorCredit.transaction_id.is_(None)):
        if not _carried_shape(vc, control.id):
            continue
        key = (vc.vendor.name.lower(), vc.date, Decimal(str(vc.total)))
        carried_credits[key] = carried_credits.get(key, 0) + 1
    carried_payments: dict[tuple, int] = {}
    for bp in db.query(BillPayment).filter(
        BillPayment.transaction_id.is_(None),
        BillPayment.pay_from_account_id == control.id,
    ):
        if bp.allocations or (bp.notes or "").startswith(_AP_PAID_PART):
            continue  # a carried bill's paid part, not an unapplied payment
        key = (bp.vendor.name.lower(), bp.date, Decimal(str(bp.amount)))
        carried_payments[key] = carried_payments.get(key, 0) + 1
    # An earlier import of this export without the report named the
    # Journal's A/P entries for their vendors (#915), so A/P Aging shows the
    # balance by vendor already: the carried documents take their place,
    # and those entries' vendor names are cleared, or the balance would
    # age twice.
    plan["unname"] = _named_payable_entries(db, control.id)
    if plan["unname"]:
        count = len(plan["unname"])
        plan["notes"].append(
            f"{count} of the Journal's entries on {label_for(control, db)}, from an "
            f"earlier import of this export, {'is' if count == 1 else 'are'} "
            "named for "
            f"{'its vendor' if count == 1 else 'their vendors'}, so A/P Aging "
            "already shows that balance by vendor. The carried-over bills, vendor "
            "credits and bill payments take their place: those entries' vendor "
            "names are cleared, so the balance is not counted twice."
        )
    numbers = {n for (n,) in db.query(VendorCredit.credit_number).all()}
    lists = {"bill": "bills", "credit": "credits", "payment": "payments"}
    seen = {"bill": carried_bills, "credit": carried_credits}
    journal = _journal_bill_payments(bundle["gl"], payable)
    for item in items:
        if item["kind"] == "bill" and item["amount"] > item["open"]:
            _bill_at_total(item, journal)
        amount = (
            item.get("total", item["open"]) if item["kind"] == "bill" else -item["open"]
        )
        key = (item["vendor"].lower(), item["date"], amount)
        held = seen.get(item["kind"], carried_payments)
        if held.get(key):
            held[key] -= 1
            plan["duplicates"] += 1
            continue
        if item["kind"] == "credit":
            # a vendor credit's number is unique here; QuickBooks' need not be
            base = item["num"] or f"QBO-VC-{item['date']:%Y%m%d}"
            num, k = base, 1
            while num in numbers:
                k += 1
                num = f"{base}-{k}"
            if num != item["num"]:
                why = (
                    "the report gives it no number"
                    if not item["num"]
                    else "another vendor credit has its number"
                )
                plan["notes"].append(
                    f"A/P Aging Detail row {item['row']}: carried over as vendor "
                    f"credit {num} ({why})"
                )
            numbers.add(num)
            item["num"] = num
        plan[lists[item["kind"]]].append(item)
    total = sum((i["open"] for i in items), Decimal("0"))
    plan["total"] = total
    control_name = label_for(control, db)
    partly = [b for b in plan["bills"] if b.get("paid")]
    if partly:
        plan["notes"].append(
            f"{len(partly)} of the open bills "
            f"{'is' if len(partly) == 1 else 'are'} carried at "
            f"{'its' if len(partly) == 1 else 'their'} full amount, with a bill "
            "payment for the part already paid, so the vendor's history reads "
            "as it did in QuickBooks Online."
        )
    if plan["duplicates"] == len(items):
        plan["notes"].append(
            f"All {len(items)} rows of the A/P Aging Detail report are in the books "
            "already from an earlier import: nothing is carried over twice."
        )
        return plan
    if plan["duplicates"]:
        plan["notes"].append(_rows_here_already("A/P", plan["duplicates"], len(items)))
    if total == left:
        head = (
            f"The A/P Aging Detail report's open bills, vendor credits and "
            f"unapplied bill payments come to {total:,.2f}, what the Journal "
            f"leaves on {payable}: {payable} is {control_name} here, so they"
        )
        tail = (
            "across as its bills, vendor credits and bill payments with no "
            f"posting of their own, and A/P Aging equals {control_name}."
        )
        plan["notes"].append(TwoTense(f"{head} come {tail}", f"{head} came {tail}"))
    elif total < left:
        plan["notes"].append(
            f"The A/P Aging Detail report's open balances come to {total:,.2f}, "
            f"and the Journal leaves {left:,.2f} on {payable}, which is "
            f"{control_name} here: the difference, {left - total:,.2f}, stays on "
            f"{control_name} with no bill behind it (a report run on another day "
            "than the export, or a row not carried over)."
        )
    else:
        head = (
            f"The A/P Aging Detail report's open balances come to {total:,.2f}, "
            f"{total - left:,.2f} more than the {left:,.2f} the Journal leaves on "
            f"{payable}, which is {control_name} here: A/P Aging"
        )
        more = f"{total - left:,.2f} more than {control_name}, and Books Check"
        tail = (
            "the difference. Check that the report was run on the same day "
            "as the export and for the same company."
        )
        plan["notes"].append(
            TwoTense(
                f"{head} will show {more} will show {tail}",
                f"{head} shows {more} shows {tail}",
            )
        )
    return plan


def _ap_control(db: Session):
    from app.services.accounting import get_ap_account_id

    try:
        return db.get(Account, get_ap_account_id(db))
    except Exception:  # MissingControlAccount: nothing carried onto it
        return None


def is_carried_payable(db: Session, doc, ap_id: int | None = None) -> bool:
    """A bill, vendor credit or bill payment the A/P carry-over wrote onto
    2000 with no posting (#713). Only the carry-over makes one: a bill or a
    credit whose every line is on 2000 itself and that posted nothing, a
    bill payment paid from 2000 that posted nothing. Books Check does not
    look for its entry, a void moves its amount off 2000, and its lines
    are not edited."""
    from app.models.bills import BillPayment

    if doc.transaction_id is not None:
        return False
    if ap_id is None:
        control = _ap_control(db)
        if control is None:
            return False
        ap_id = control.id
    if isinstance(doc, BillPayment):
        return doc.pay_from_account_id == ap_id
    if str(getattr(doc.status, "value", doc.status)) in ("draft", "void"):
        return False
    lines = list(doc.lines)
    return bool(lines) and all(ln.account_id == ap_id for ln in lines)


def _payable_account(db: Session, control):
    """QuickBooks Online's payable account, made now if the books lack it:
    an Other Current Liability, not a control."""
    from app.models.accounts import AccountType, DetailType
    from app.services.settings_service import get_setting_raw

    name = (get_setting_raw(db, PAYABLE_SETTING) or "").strip() or _DEFAULT_PAYABLE
    found = books_by_name(db).get(name.lower())
    if found is not None and found.id == control.id:
        # the export named it as 2000 is named here
        name = f"{name} (QuickBooks Online)"
        found = books_by_name(db).get(name.lower())
    if found is not None:
        return found
    account = Account(
        name=name[:200],
        account_type=AccountType.LIABILITY,
        detail_type=DetailType.OTHER_CURRENT_LIABILITY.value,
        description=(
            "QuickBooks Online's payable: the balances of carried-over bills, "
            "vendor credits and bill payments voided here."
        ),
    )
    db.add(account)
    db.flush()
    return account


def void_carried_payable_posting(
    db: Session, *, bill=None, credit=None, payment=None
) -> str | None:
    """For a carried payables document voided: the entry that moves what
    the void takes off the A/P aging off 2000, dated today, the way a
    carried invoice's void moves its balance off 1100 (#704). A bill's open
    balance leaves 2000 for QuickBooks' payable; a vendor credit's total and
    a bill payment's amount, which the void adds back to the aging, come
    back onto 2000 from it. Returns the sentence for the person, or None
    for any other document. Call it before the document's amounts change."""
    from datetime import date

    from app.services.accounting import create_journal_entry

    control = _ap_control(db)
    if control is None:
        return None
    doc = bill if bill is not None else credit if credit is not None else payment
    if doc is None or not is_carried_payable(db, doc, control.id):
        return None
    kind = (
        "bill"
        if bill is not None
        else "vendor_credit" if credit is not None else "bill_payment"
    )
    if bill is not None:
        amount = Decimal(str(bill.balance_due or 0))
        what = f"Bill {bill.bill_number}"
        reference = bill.bill_number or ""
    elif credit is not None:
        amount = Decimal(str(credit.total or 0))
        what = f"Vendor credit {credit.credit_number}"
        reference = credit.credit_number or ""
    else:
        amount = Decimal(str(payment.amount or 0))
        what = "Bill payment" + (
            f" {payment.check_number}" if payment.check_number else ""
        )
        reference = payment.check_number or ""
    if amount <= 0:
        return None
    payable = _payable_account(db, control)
    memo = f"VOID {what}, carried over from QuickBooks Online"
    off_control = bill is not None  # a bill leaves 2000; a credit returns
    create_journal_entry(
        db,
        date.today(),
        memo,
        [
            {
                "account_id": control.id if off_control else payable.id,
                "debit": amount,
                "credit": Decimal("0"),
                "description": memo,
            },
            {
                "account_id": payable.id if off_control else control.id,
                "debit": Decimal("0"),
                "credit": amount,
                "description": memo,
            },
        ],
        source_type=CARRY_VOID_SOURCES[kind],
        source_id=doc.id,
        reference=reference,
    )
    control_name = label_for(control, db)
    if off_control:
        return (
            f"{what} was carried over from QuickBooks Online: its {amount:,.2f} "
            f"moved from {control_name} to {payable.name}, where it sat in "
            "QuickBooks Online."
        )
    return (
        f"{what} was carried over from QuickBooks Online: its {amount:,.2f} "
        f"moved from {payable.name} back to {control_name}."
    )


# A carried bill's fields whose change would move its amount or post it.
_CARRIED_BILL_MONEY = ("tax_rate", "currency", "exchange_rate", "retainage_held")


def carried_bill_edit_refusal(bill, data, update_data: dict) -> str | None:
    """The sentence refusing an edit of a carried bill that changes its
    lines or its amount (#713, as #704 keeps a carried invoice's lines): it
    has no posting of its own, so an edit would move the aging without
    moving 2000. The lines sent back as stored are no change; the dates,
    terms, number, vendor and notes edit as on any bill."""

    def as_sent(ln):
        qty = Decimal(str(ln.quantity if ln.quantity is not None else 1))
        rate = Decimal(str(ln.rate or 0))
        return (
            ln.account_id,
            (qty * rate).quantize(Decimal("0.01")),
            ln.description or "",
        )

    changed = False
    if data.lines is not None:
        sent = [as_sent(ln) for ln in data.lines]
        stored = [
            as_sent(ln)
            for ln in sorted(bill.lines, key=lambda x: (x.line_order or 0, x.id))
        ]
        changed = sent != stored
    for key in _CARRIED_BILL_MONEY:
        if key in update_data:
            old = getattr(bill, key)
            new = update_data[key]
            if isinstance(old, Decimal) or isinstance(new, (int, float, Decimal)):
                changed = changed or Decimal(str(old or 0)) != Decimal(str(new or 0))
            else:
                changed = changed or (old or None) != (new or None)
    if not changed:
        return None
    return (
        "This bill was carried over from QuickBooks Online as an open balance, "
        "so its lines and amount stay as they came. Void it and enter the bill "
        "again, or enter a vendor credit for the difference."
    )


def _import_carried_payables(db: Session, plan: dict) -> tuple[int, int, int]:
    """Carry the plan's bills, vendor credits and bill payments onto 2000,
    each with no posting: the history has put their balance there already.
    A bill's one line, for its open balance, is on 2000 itself, as the A/R
    carry item's account is 1100 when the receivable lands there (#704), so
    the bill moves nothing. Returns (bills, credits, payments)."""
    from app.models.bills import (
        Bill,
        BillLine,
        BillPayment,
        BillPaymentAllocation,
        BillStatus,
    )
    from app.models.vendor_credits import (
        VendorCredit,
        VendorCreditLine,
        VendorCreditStatus,
    )
    from app.services.accounting import get_ap_account_id
    from app.services.check_memo import generated_bill_number_base

    if not (plan["bills"] or plan["credits"] or plan["payments"]):
        return 0, 0, 0
    ap_id = get_ap_account_id(db)
    vendors = {v.name.lower(): v for v in db.query(Vendor).all()}

    def vendor(name):
        found = vendors.get(name.lower())
        if found is None:
            found = Vendor(name=name)
            db.add(found)
            db.flush()
            vendors[name.lower()] = found
        return found

    bill_numbers: dict[int, set[str]] = {}

    def bill_number(who, spec):
        """The report's number; one it lacks is the product's own default,
        the same base the check memo reads as "no reference" (#800)."""
        if spec["num"]:
            return spec["num"]
        taken = bill_numbers.setdefault(
            who.id,
            {n for (n,) in db.query(Bill.bill_number).filter(Bill.vendor_id == who.id)},
        )
        base = generated_bill_number_base(who.name, spec["date"])
        num, k = base, 1
        while num in taken:
            k += 1
            num = f"{base}-{k}"
        taken.add(num)
        return num

    for spec in plan["bills"]:
        who = vendor(spec["vendor"])
        amount = spec["open"]
        total = spec.get("total") or amount
        paid = total - amount
        num = bill_number(who, spec)
        partly = spec["amount"] != amount and not paid
        bill = Bill(
            bill_number=num,
            vendor_id=who.id,
            status=BillStatus.PARTIAL if paid else BillStatus.UNPAID,
            date=spec["date"],
            due_date=spec["due_date"],
            terms="",
            subtotal=total,
            tax_rate=Decimal("0"),
            tax_amount=Decimal("0"),
            total=total,
            amount_paid=paid,
            balance_due=amount,
            notes=(
                f"{_AP_CARRIED}: "
                + (
                    f"the bill is in the imported history, at its total, with "
                    f"the {paid:,.2f} already paid."
                    if paid
                    else "the bill is in the imported history, and this is what "
                    "was open."
                )
            ),
        )
        db.add(bill)
        db.flush()
        db.add(
            BillLine(
                bill_id=bill.id,
                account_id=ap_id,
                description=(
                    f"QuickBooks Online bill {spec['num'] or num} of "
                    f"{spec['date']:%m/%d/%Y}"
                    + (
                        f" for {spec['amount']:,.2f}, {amount:,.2f} of it open"
                        if partly
                        else ""
                    )
                ),
                quantity=Decimal("1"),
                rate=total,
                amount=total,
                line_order=0,
            )
        )
        if paid:
            payment = BillPayment(
                vendor_id=who.id,
                date=spec.get("paid_on") or spec["date"],
                amount=paid,
                check_number=spec.get("paid_ref") or None,
                pay_from_account_id=ap_id,
                notes=(
                    f"{_AP_PAID_PART} {spec['num'] or num} already paid there. "
                    "The money is in the imported history."
                ),
            )
            db.add(payment)
            db.flush()
            db.add(
                BillPaymentAllocation(
                    bill_payment_id=payment.id, bill_id=bill.id, amount=paid
                )
            )
    for spec in plan["credits"]:
        who = vendor(spec["vendor"])
        amount = -spec["open"]
        credit = VendorCredit(
            credit_number=spec["num"],
            vendor_id=who.id,
            status=VendorCreditStatus.ISSUED,
            date=spec["date"],
            subtotal=amount,
            tax_rate=Decimal("0"),
            tax_amount=Decimal("0"),
            total=amount,
            amount_applied=Decimal("0"),
            balance_remaining=amount,
            notes=(
                f"{_AP_CARRIED}: "
                + (
                    f"a vendor credit of {-spec['amount']:,.2f}, {amount:,.2f} of "
                    "it not applied there"
                    if spec["amount"] != spec["open"]
                    else "a vendor credit not applied there"
                )
                + ". It is in the imported history."
            ),
        )
        db.add(credit)
        db.flush()
        db.add(
            VendorCreditLine(
                vendor_credit_id=credit.id,
                account_id=ap_id,
                description=(
                    f"QuickBooks Online vendor credit of {spec['date']:%m/%d/%Y}"
                ),
                quantity=Decimal("1"),
                rate=amount,
                amount=amount,
                line_order=0,
            )
        )
    for spec in plan["payments"]:
        who = vendor(spec["vendor"])
        amount = -spec["open"]
        method = re.search(r"\(([^)]*)\)", spec["type"])
        db.add(
            BillPayment(
                vendor_id=who.id,
                date=spec["date"],
                amount=amount,
                method=(method.group(1).strip().lower()[:50] if method else None),
                check_number=spec["num"] or None,
                pay_from_account_id=ap_id,
                notes=(
                    f"{_AP_CARRIED}: "
                    + (
                        f"a bill payment of {-spec['amount']:,.2f}, {amount:,.2f} "
                        "of it not applied there"
                        if spec["amount"] != spec["open"]
                        else "a bill payment not applied there"
                    )
                    + ". The money is in the imported history."
                ),
            )
        )
    # the name a void of one of them moves its amount to (#704's mirror)
    from app.services.settings_service import set_setting

    set_setting(db, PAYABLE_SETTING, plan["payable"])
    db.flush()
    return len(plan["bills"]), len(plan["credits"]), len(plan["payments"])


# ── the engine's hooks ─────────────────────────────────────────────────────


def _names_in_use(bundle: dict) -> tuple[str, ...]:
    """Every account the Journal posts to and the Trial Balance lists, in
    first-seen order, so the chart parser can fill what the reports hide."""
    seen: dict[str, None] = {}
    tb_text = bundle.get("tb") or bundle.get("tb_names_only")
    if tb_text:  # first: its order is the chart's, assets through expenses
        for name in _tb_names(tb_text):
            seen.setdefault(name, None)
    if "gl" in bundle:
        groups, _ = parse_gl(bundle["gl"])
        for group in groups:
            for row in group:
                seen.setdefault(row["account"], None)
    return tuple(seen)


def _tb_names(csv_text: str) -> list[str]:
    """The Trial Balance's account names as written, after its header row
    and before its footer; nothing from the preamble."""
    names: list[str] = []
    started = False
    for row in _rows(csv_text):
        cells = [c.strip().lower() for c in row]
        if not started:
            started = "debit" in cells and "credit" in cells
            continue
        name = _cell(row, 0).strip()
        if name and not name.lower().startswith("total") and not _BASIS.search(name):
            names.append(name)
    return names


def ledger_order(csv_text: str, numbered: bool | None = None) -> tuple[str, ...]:
    """The General Ledger's accounts in its order, the chart's: every
    account with history, the zero-balance ones the statements and the Trial
    Balance leave off among them, spelled the way the Journal writes them
    (#767). A heading is a row with nothing in it but a label (a
    sub-account's indented under its parent's); the lines under it and its
    "Total for" row are not. ``numbered`` is the chart's decision
    (chart_numbered); None decides from the headings alone."""
    rows = _rows(csv_text)
    header_at = None
    for i, row in enumerate(rows):
        cells = [c.strip().lower() for c in row]
        if (
            "date" in cells
            and "account" in cells
            and ("debit" in cells or "credit" in cells)
        ):
            header_at = i
            break
    if header_at is None:
        return ()
    labels: list[tuple[int, str]] = []
    for row in rows[header_at + 1 :]:
        filled = [cell for cell in row if cell.strip()]
        if len(filled) != 1:
            continue
        raw = filled[0]
        name = raw.strip()
        low = name.lower()
        if _BASIS.search(name):
            break  # the footer
        if low.startswith("total") or low in _ARITHMETIC or low.startswith("="):
            continue
        if re.fullmatch(r"[-\d.,$()\s]+", name):
            continue  # a figure alone (a beginning balance)
        labels.append((len(raw) - len(raw.lstrip(" ")), name))
    if numbered is None:
        numbered = uses_numbers([name for _, name in labels])
    order: list[str] = []
    stack: list[tuple[int, str]] = []  # (indentation, the bare path)
    for indent, name in labels:
        while stack and stack[-1][0] >= indent:
            stack.pop()
        code, leaf = _split_code(name, numbered)
        bare = f"{stack[-1][1]}:{leaf}" if stack else leaf
        # a top-level heading as written, two spaces kept (#1220)
        order.append(_book_name(code, bare) if stack else name)
        stack.append((indent, bare))
    return tuple(order)


def _onto_controls(db: Session, accounts: list[dict], plan: dict | None) -> None:
    """Map the export's control accounts onto the books' (#704): its
    payable account ("Accounts Payable (A/P)", the one under the Balance
    Sheet's Accounts Payable; of several, the one by that name) onto 2000,
    always; its receivable onto 1100 when the carry-over says so
    (plan["onto_control"]). The engine then makes no second account, and
    the Journal's and the Trial Balance's lines land on the control, which
    keeps its type. A note says so for the payable."""
    from app.services.accounting import get_ap_account_id, get_ar_account_id
    from app.services.migration_common import onto_accounts

    payables = _payable_specs(accounts)
    mapped = []
    if len(payables) == 1:
        try:
            payables[0]["onto"] = get_ap_account_id(db)
            mapped.append(payables[0])
        except Exception:  # MissingControlAccount: the account is made as before
            pass
    if plan and plan.get("onto_control") and plan.get("receivable"):
        wanted = plan["receivable"].lower()
        for spec in accounts:
            if spec_path(spec).lower() == wanted:
                spec["onto"] = get_ar_account_id(db)
    landed = onto_accounts(db, mapped)
    _COA_PAYABLE.clear()
    for spec in mapped:
        control = landed.get(spec_path(spec).lower())
        if control is not None:
            _COA_PAYABLE.append((spec_path(spec), label_for(control, db)))
            head = f"{spec_path(spec)} is {label_for(control, db)} here: its balance"
            _COA_NOTES.append(
                TwoTense(
                    f"{head} lands there, and no second payable account is made.",
                    f"{head} landed there, and no second payable account was made.",
                )
            )


def _onto_unnumbered(db: Session, accounts: list[dict], numbered: bool = True) -> None:
    """A spec spelled with a number whose account the books hold under the
    same path with no number — an earlier upload made it and left off a
    number the books already used, or a control number, or it is the seeded
    chart's account of that name — is that account (#767): not created
    again, and the Journal's "1000 Cash Box" resolves to it, as "Cash Box"
    would. Not for a company without numbers: "123 Main St" is not the
    books' "Main St" (#1220)."""
    if not numbered:
        return
    in_books = books_by_name(db)
    for spec in accounts:
        if spec.get("onto") is not None:
            continue
        path = spec_path(spec)
        if path.lower() in in_books:
            continue
        acct = _landed_account(db, path, numbered, spec["type"], in_books)
        if acct is not None:
            spec["onto"] = acct.id


def _landed_account(
    db: Session,
    path: str,
    numbered: bool | None,
    kind=None,
    in_books: dict | None = None,
):
    """The books' account the chart import puts the export's account
    ``path`` on, or None when it makes a new one: the account the books
    hold under that path, else, for a company with numbers, the one they
    hold under the same path with no number (_onto_unnumbered, #767), of
    the same type when ``kind`` is given. A company without numbers keeps
    "123 Main St" apart from the books' "Main St" (#1220). The carry-over's
    plan and its import look the receivable up here, so both name the
    account the history lands on (#1448)."""
    if in_books is None:
        in_books = books_by_name(db)
    found = in_books.get(path.lower())
    if found is not None or not numbered:
        return found
    # the books' spelling carries the number whether or not the account
    # keeps it (a control number is left off before this)
    spelled = _NUMBERED.match(path)
    if spelled is None:
        return None
    acct = in_books.get(spelled.group(2).strip().lower())
    if acct is not None and (kind is None or acct.account_type == kind):
        return acct
    return None


def _used_numbers_note(db: Session, accounts: list[dict]) -> None:
    """One note naming the QuickBooks numbers the books already use on other
    accounts: the engine leaves such a number off when it creates the
    account (the name stays), which it does without a word (#767). An
    account the books already hold is not created, so its number is not
    in question."""
    used = {n for (n,) in db.query(Account.account_number).all() if n is not None}
    in_books = books_by_name(db)
    taken: list[str] = []
    for spec in accounts:
        code = spec.get("code")
        if spec.get("onto") is not None or spec_path(spec).lower() in in_books:
            continue
        if code and code in used:
            taken.append(f"{code} ({spec['name']})")
            used.discard(code)  # named once
    if taken:
        one = len(taken) == 1

        def numbers_taken(left: str, come: str) -> str:
            return (
                f"{'A number' if one else 'Numbers'} the books already use on "
                f"another account {left} left off, so "
                f"{'that account' if one else 'those accounts'} {come} across "
                f"without one: {', '.join(taken)}. Renumber in Chart of Accounts "
                f"if you like."
            )

        _COA_NOTES.append(
            TwoTense(
                numbers_taken("is" if one else "are", "comes" if one else "come"),
                numbers_taken("was" if one else "were", "came"),
            )
        )


def _parsers(bundle: dict, db: Session | None = None, plan: dict | None = None):
    also = _names_in_use(bundle)
    tb_text = bundle.get("tb") or bundle.get("tb_names_only")
    ordered = tuple(_tb_names(tb_text)) if tb_text else ()
    # the accrual Trial Balance's figures, the ones the opening balances
    # come from: a cash-basis one is set aside and gives none
    amounts = parse_tb(bundle["tb"])[0] if "tb" in bundle else None

    def coa(text):
        held: frozenset = frozenset()
        numbers_off = False
        if db is not None:
            from app.services.settings_service import use_account_numbers

            # the company's own Settings → Use account numbers (#1220)
            numbers_off = not use_account_numbers(db)
            # the books' accounts by their whole path (and a numbered one's
            # QuickBooks spelling), not by a bare leaf name: what adding the
            # account to the chart puts there
            pairs = account_paths(db)
            paths = [path for _, path in pairs] + [
                alias for _, _, alias in numbered_aliases(pairs)
            ]
            held = frozenset(p.lower() for p in paths) | {
                strip_code_suffix(p) for p in paths
            }
        here = _chart_here(db) if db is not None else (frozenset(), frozenset())
        numbered = chart_numbered(text, also, numbers_off, here)
        # the General Ledger's headings, for the accounts the statements and
        # the Trial Balance leave off (#767), read the way the chart is
        ledger = (
            ledger_order(bundle["gl_order"], numbered) if bundle.get("gl_order") else ()
        )
        accounts, errors = parse_coa(
            text, also, ordered, amounts, ledger, numbered=numbered, held=held
        )
        if db is not None:
            _onto_controls(db, accounts, plan)
            _onto_unnumbered(db, accounts, numbered)
            _used_numbers_note(db, accounts)
        return accounts, errors

    return {
        "coa": coa,
        "gl": parse_gl,
        "tb": parse_tb,
    }


PARSERS = {"coa": parse_coa, "gl": parse_gl, "tb": parse_tb}


def _fold_list(bundle: dict) -> dict:
    """The Account List report, when the upload has it, read with the
    statements as the chart (#767): one chart text, the list first."""
    if "coa_list" not in bundle:
        return bundle
    bundle = dict(bundle)
    listed = bundle.pop("coa_list")
    bundle["coa"] = "\n".join(t for t in (listed, bundle.get("coa", "")) if t)
    return bundle


def _retire_deleted(db: Session) -> int:
    """QuickBooks Online's "(deleted)" accounts are inactive accounts whose
    history still posts; they come across the same way, retired once their
    journals are in (every account is made active, so a deleted parent
    takes its deleted children while the chart is made, #416)."""
    retired = 0
    for acct in db.query(Account).filter(Account.is_active.is_(True)).all():
        if _DELETED.search(acct.name or ""):
            acct.is_active = False
            retired += 1
    return retired


def _prepare(bundle: dict) -> tuple[dict, list[str]]:
    """The bundle the engine sees, and the notes to add. A cash-basis Trial
    Balance is set aside: the Journal is accrual, and the engine would read
    the difference (open invoices, unpaid bills) as opening balances."""
    bundle = dict(bundle)
    notes: list[str] = []
    if "tb" in bundle and trial_balance_basis(bundle["tb"]) == "cash":
        bundle["tb_names_only"] = bundle.pop("tb")
        bundle["tb_set_aside"] = True  # the engine's "no trial balance" note stays out
        notes.append(
            "The Trial Balance was exported on the cash basis, and the Journal is "
            "accrual, so the two cannot be compared: balances were not verified. "
            "To verify, set the company's report basis to Accrual in QuickBooks "
            "Online, export again, and dry-run with that Trial Balance."
        )
    return bundle, notes


def _rows_here_already(report: str, here: int, rows: int) -> str:
    head = f"{here} of the {report} Aging Detail report's {rows} rows"
    source = "in the books already from an earlier import"
    return TwoTense(
        f"{head} are {source} and will be skipped, not carried over twice",
        f"{head} were {source} and were skipped, not carried over twice",
    )


def _listed(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + f" and {names[-1]}"


def dry_run_notes(bundle: dict, names: list[str]) -> list[str]:
    """What the dry run says of the upload's file names: when no file is
    the customer list, one sentence naming the files that came and the
    names a customer list is read under. The import goes ahead without it
    (open invoices still come in under the A/R Aging Detail's names)."""
    if "customers" in bundle:
        return []
    shown = [n for n in names if n][:12]
    more = len([n for n in names if n]) - len(shown)
    files = _listed(shown + ([f"{more} more"] if more > 0 else [])) or "none"
    labels = [lab.capitalize() for lab in CUSTOMER_LABELS]
    return [
        f"No customer list was found, so no customers are read from one: the "
        f"files are {files}, and a customer list is read from a file whose name "
        f"has {', '.join(labels[:-1])} or {labels[-1]} in it (Customers.xlsx "
        f"or Members.xlsx, say)."
    ]


def _counts(db: Session, bundle: dict) -> dict:
    """The customers and vendors an import would make: the lists' names not
    in the books yet, as _import_contacts counts them."""

    def new(kind, label, model):
        if kind not in bundle:
            return 0
        have = {row.name.lower() for row in db.query(model.name).all()}
        names = {spec["name"].lower() for spec in parse_contacts(bundle[kind], label)}
        return len(names - have)

    return {
        "customers": new("customers", "Customer", Customer),
        "vendors": new("vendors", "Vendor", Vendor),
        "employees": len(_new_employees(db, bundle)),
    }


def _unplaced_problem(errors: list[str]) -> str | None:
    """The refusal for the Trial Balance accounts parse_coa could not place
    (W-108), unless the engine has already named them in its own words."""
    unplaced = list(_COA_UNPLACED)
    if not unplaced:
        return None
    problem = _missing_problem(unplaced)
    if any("do not list" in e and all(repr(n) in e for n in unplaced) for e in errors):
        return None
    return problem


def _payable_balance(prepared: dict, path: str) -> Decimal:
    """What the export leaves owed on its payable account, a credit as a
    positive figure: the accrual Trial Balance's, else the Journal's sum."""
    key = strip_code_suffix(path)
    if "tb" in prepared:
        balances, _ = parse_tb(prepared["tb"])
        found = [v for n, v in balances.items() if strip_code_suffix(n) == key]
        if found:
            return -sum(found, Decimal("0"))
    total = Decimal("0")
    if "gl" in prepared:
        groups, _ = parse_gl(prepared["gl"])
        for group in groups:
            for row in group:
                if strip_code_suffix(row["account"]) == key:
                    total += (row["credit"] or Decimal("0")) - (
                        row["debit"] or Decimal("0")
                    )
    return total


def _payable_named(db: Session, prepared: dict, path: str) -> Decimal:
    """Of what the Journal leaves owed on the payable account, the part whose
    entries name a vendor the import will know: one on the Vendors list in
    the upload, or already in the books. Those entries age as that vendor's
    once imported (#915); the rest is the balance W-117 spoke of."""
    key = strip_code_suffix(path)
    known = {v.lower() for (v,) in db.query(Vendor.name)}
    if "vendors" in prepared:
        known |= {
            spec["name"].lower()
            for spec in parse_contacts(prepared["vendors"], "Vendor")
        }
    total = Decimal("0")
    if "gl" in prepared and known:
        groups, _ = parse_gl(prepared["gl"])
        for group in groups:
            for row in group:
                if strip_code_suffix(row["account"]) != key:
                    continue
                if str(row.get("name") or "").strip().lower() in known:
                    total += (row["credit"] or Decimal("0")) - (
                        row["debit"] or Decimal("0")
                    )
    return total


def _payable_note(db: Session, prepared: dict) -> list[str]:
    """W-117: the export brings the payable account's balance and none of
    the bills behind it. Since #915 the entries that name a vendor age as
    that vendor's, so the note says where each part of the balance shows
    (NEW-226): the named part on the A/P Aging and the vendors' balances,
    with Pay Bills still empty; the unnamed part nowhere until the bills
    are entered. Said when either part is not zero."""
    if len(_COA_PAYABLE) != 1:
        return []
    path, control = _COA_PAYABLE[0]
    owed = _payable_balance(prepared, path)
    if not owed:
        return []
    named = _payable_named(db, prepared, path)
    unnamed = owed - named
    notes = []
    if named:
        what = (
            f"{named:,.2f} owed to vendors"
            if named > 0
            else f"{-named:,.2f} paid to vendors ahead of their bills"
        )
        notes.append(
            f"The export brings {what} on {control} as the Journal's own entries, "
            f"each with its vendor, and none of the bills behind them: the A/P "
            f"Aging and the vendors' balances show it by vendor, and Pay Bills has "
            f"nothing to pay until those open bills are entered here."
        )
    if unnamed:
        what = (
            f"{unnamed:,.2f} owed to vendors"
            if unnamed > 0
            else f"{-unnamed:,.2f} paid to vendors ahead of their bills"
        )
        notes.append(
            f"The export brings {what} as a balance on {control}, with no bills "
            f"behind it and no vendor on the Vendors list named on its entries. "
            f"A/P Aging lists only bills entered here and the vendors' own entries, "
            f"so it will not show that {abs(unnamed):,.2f} until those bills are "
            f"entered here or paid off against {control}."
        )
    return notes


def has_carried_documents(db: Session) -> bool:
    """Whether the books hold a document the carry-over wrote: an open
    invoice or a payment with no entry of its own, covered by the imported
    Journal (#914, #919)."""
    from app.models.invoices import Invoice
    from app.models.payments import Payment

    for invoice in db.query(Invoice).filter(Invoice.transaction_id.is_(None)):
        if is_carried_invoice(db, invoice):
            return True
    for payment in db.query(Payment).filter(Payment.transaction_id.is_(None)):
        if is_carried_payment(db, payment):
            return True
    return False


_NOT_ON_STATEMENTS = re.compile(
    r"^Account ('.*'|\".*\") is in the books but not on the Balance Sheet "
)
_UNKNOWN_IN_GL = re.compile(r"^GL references account ('.*'|\".*\") not present ")


def _named_once(errors: list[str]) -> list[str]:
    """An account already refused as "in the books but not on the Balance
    Sheet or the Profit and Loss" is not named again as one the chart lacks:
    without the General Ledger the deleted card came back twice, the second
    time in the import's own words (#813)."""
    named = {m.group(1) for e in errors if (m := _NOT_ON_STATEMENTS.match(e))}
    if not named:
        return errors
    return [
        e
        for e in errors
        if not ((m := _UNKNOWN_IN_GL.match(e)) and m.group(1) in named)
    ]


def _payables_counts(plan: dict, verdict: dict) -> None:
    """What the dry run says of the A/P Aging Detail report (#713)."""
    verdict["open_bills"] = len(plan["bills"])
    verdict["vendor_credits"] = len(plan["credits"])
    verdict["unapplied_bill_payments"] = len(plan["payments"])
    verdict["aging_vendors_matched"] = plan["vendors_matched"]
    verdict["aging_vendors_created"] = plan["vendors_created"]
    verdict["open_payables_total"] = float(plan["total"])


def _payable_note_unless_carried(
    db: Session, prepared: dict, ap_plan: dict
) -> list[str]:
    """W-117's note that the payables come as a balance with no bills, left
    out when the A/P Aging Detail report carries the bills behind it."""
    if ap_plan["payable"] is not None:
        return []
    return _payable_note(db, prepared)


_EXPORT_DATA = (
    "QuickBooks Online's Export data zip (the gear → Export data → Reports "
    "tab, All dates → Export to Excel), uploaded as it downloads, with the "
    "Account List, A/R Aging Detail and A/P Aging Detail reports beside it"
)


def _missing_files(bundle: dict) -> list[str]:
    """What an upload without the Journal, or without the statements, lacks,
    in this source's words (#910). The shared sentence asked for "a file
    whose name has 'general', 'ledger' or 'journal' in it" while a General
    Ledger report sat in the upload: this path reads the Journal inside the
    Export data zip and leaves the General Ledger alone (it repeats the
    Journal by account), and reports downloaded one by one from the Reports
    page are not that export."""
    errors: list[str] = []
    if "gl" not in bundle:
        sentence = f"No Journal was uploaded. The import reads the Journal inside {_EXPORT_DATA}."
        if "gl_order" in bundle:
            sentence += (
                " The General Ledger report was uploaded and is not read: it "
                "repeats the Journal by account, and the import needs the "
                "Journal itself."
            )
        errors.append(sentence)
    if "coa" not in bundle:
        errors.append(
            "No Balance Sheet or Profit and Loss was uploaded. The chart is read "
            f"from the two statements inside {_EXPORT_DATA}; a chart of accounts "
            "report downloaded on its own from the Reports page is not it, "
            "though the Account List report is read beside the zip."
        )
    return errors


def dry_run(db: Session, bundle: dict) -> dict:
    bundle = _place_agings(_fold_list(bundle))
    plan = _carry_plan(db, bundle)
    ap_plan = _payables_plan(db, bundle)
    prepared, notes = _prepare(bundle)
    _COA_PAYABLE.clear()
    verdict = dry_run_bundle(
        db, prepared, _parsers(prepared, db, plan), LABEL, SOURCE_TYPE, _missing_files
    )
    if _COA_UNREAD:
        # A statement refused for its shape leaves its accounts out of the
        # chart, so every one of them the Journal names came back "not present
        # in the chart of accounts", one error each (eight behind one Balance
        # Sheet). The refusal is the one error; those wait for the re-export
        # (W-142).
        verdict["errors"] = [
            e for e in verdict["errors"] if not is_unknown_account_error(e)
        ]
    verdict["errors"] = _named_once(verdict["errors"])
    verdict["warnings"] = (
        notes
        + list(_COA_NOTES)
        + _payable_note_unless_carried(db, prepared, ap_plan)
        + verdict["warnings"]
    )
    unplaced = _unplaced_problem(verdict["errors"])
    if unplaced:
        verdict["errors"] = verdict["errors"] + [unplaced]
        verdict["ok"] = False
    verdict.update(_counts(db, bundle))
    verdict["errors"] = verdict["errors"] + plan["errors"] + ap_plan["errors"]
    verdict["ok"] = verdict["ok"] and not plan["errors"] and not ap_plan["errors"]
    verdict["warnings"] = verdict["warnings"] + plan["notes"] + ap_plan["notes"]
    if plan["given"]:
        verdict["open_invoices"] = len(plan["invoices"])
        verdict["unapplied_payments"] = len(plan["payments"])
    if ap_plan["given"]:
        _payables_counts(ap_plan, verdict)
    return verdict


def _name_control_lines(db: Session, named: list[dict], plan: dict) -> int:
    """The Journal names a transaction's party once, on its first row
    ("Bill · BN-24827 · Brookside Nursery · Job Materials", then the A/P
    line with no Name), and the parser puts that name on every line of the
    block. Here, once the Vendors and Customers lists are in, an A/P entry
    whose name is a vendor's takes that vendor (Transaction.vendor_id) and
    an A/R line whose name is a customer's takes that customer
    (TransactionLine.customer_id), the shape the IIF import gives them, so
    the agings, the balances and Books Check read them as that party's
    (#897, #915). A name on neither list is left as it is.

    Not when carried documents cover that side: with the A/R Aging Detail
    given, the open invoices and unapplied payments ARE the receivable, and
    naming the Journal's A/R lines too would count the balance twice; the
    same holds for A/P once the A/P Aging Detail carries the open bills
    (#713, ``plan["ap_given"]``)."""
    if not named:
        return 0
    from app.models.transactions import Transaction, TransactionLine
    from app.services import control_accounts

    vendors = {v.name.lower(): v.id for v in db.query(Vendor.id, Vendor.name)}
    customers = {c.qb_name.lower(): c.id for c in db.query(Customer)}
    ar_id = control_accounts.find(db, "1100")
    count = 0
    for entry in named:
        key = entry["name"].lower()
        if entry["kind"] == "payable":
            if plan.get("ap_given"):
                continue
            vid = vendors.get(key)
            txn = db.get(Transaction, entry["transaction_id"]) if vid else None
            if txn is not None and txn.vendor_id is None:
                txn.vendor_id = vid
                count += 1
        else:
            if plan.get("given"):
                continue
            cid = customers.get(key)
            if cid is None or ar_id is None:
                continue
            for line in db.query(TransactionLine).filter(
                TransactionLine.transaction_id == entry["transaction_id"],
                TransactionLine.account_id == ar_id,
                TransactionLine.customer_id.is_(None),
            ):
                line.customer_id = cid
                count += 1
    if count:
        db.flush()
    return count


def _unname_payable_entries(db: Session, ids: list[int]) -> None:
    """Clear the vendor an earlier import put on the Journal's A/P entries
    (#915), once carried documents stand for that balance (#713)."""
    from app.models.transactions import Transaction

    for txn in db.query(Transaction).filter(Transaction.id.in_(ids)):
        txn.vendor_id = None
    db.flush()


def _refused_counts(refused: dict, plan: dict, ap_plan: dict) -> dict:
    refused.update(
        imported_accounts=0,
        imported_journals=0,
        imported_customers=0,
        imported_vendors=0,
        imported_employees=0,
    )
    if plan["given"]:
        refused.update(imported_open_invoices=0, imported_unapplied_payments=0)
    if ap_plan["given"]:
        refused.update(
            imported_open_bills=0,
            imported_vendor_credits=0,
            imported_unapplied_bill_payments=0,
        )
    return refused


def run_import(db: Session, bundle: dict) -> dict:
    bundle = _place_agings(_fold_list(bundle))
    plan = _carry_plan(db, bundle)  # checked before anything is written
    ap_plan = _payables_plan(db, bundle)
    if plan["errors"] or ap_plan["errors"]:
        return _refused_counts(dry_run(db, bundle), plan, ap_plan)
    prepared, notes = _prepare(bundle)
    _COA_PAYABLE.clear()
    parsers = _parsers(prepared, db, plan)
    if "coa" in prepared:
        # a balance the chart has no place for refuses before anything is
        # written, as a 422 with its names (#690, W-108)
        accounts, _ = parsers["coa"](prepared["coa"])
        # the carried documents' receivable is found before the chart and
        # the Journal are committed, not after (#1448)
        _check_carried_receivable(db, plan, accounts)
        if _COA_UNPLACED:
            raise DataProblem(_missing_problem(list(_COA_UNPLACED)))
        if _COA_UNREAD:
            # a statement refused for its shape: the dry run's one sentence,
            # and nothing written (W-142)
            return _refused_counts(dry_run(db, bundle), plan, ap_plan)
    result = run_import_bundle(
        db, prepared, parsers, SOURCE_TYPE, LABEL, _missing_files
    )
    result["warnings"] = (
        notes
        + list(_COA_NOTES)
        + _payable_note_unless_carried(db, prepared, ap_plan)
        + result["warnings"]
        + plan["notes"]
        + ap_plan["notes"]
    )
    if result["ok"]:
        # the notes were made for the dry run; by now it is done (#1707)
        result["warnings"] = as_done(result["warnings"])
    result.update(_counts(db, bundle))
    if ap_plan["given"]:
        _payables_counts(ap_plan, result)
    invoices = payments = 0
    bills = credits = bill_payments = 0
    named = result.pop("named_control_lines", [])
    if result["ok"]:
        try:
            _retire_deleted(db)
            customers, vendors = _import_contacts(db, bundle)
            employees = _import_employees(db, bundle)
            # the carried bills are the payable by vendor, so the Journal's A/P
            # entries are not named for their vendors as well (#713)
            _name_control_lines(
                db, named, {**plan, "ap_given": ap_plan["payable"] is not None}
            )
            if ap_plan["payable"] is not None and ap_plan["unname"]:
                _unname_payable_entries(db, ap_plan["unname"])
            invoices, payments = _import_carried(db, plan)
            bills, credits, bill_payments = _import_carried_payables(db, ap_plan)
            # the chart, the Journal and everything carried with them are one
            # unit: a failure here rolls the whole import back (#1462)
            db.commit()
        except Exception:
            db.rollback()
            raise
        # the payments it created get their cash-basis lines now (#483)
        from app.services.cash_basis import backfill_after_import

        backfill_after_import(db)
    else:
        customers = vendors = employees = 0
    result["imported_customers"] = customers
    result["imported_vendors"] = vendors
    result["imported_employees"] = employees
    if plan["given"]:
        result["imported_open_invoices"] = invoices
        result["imported_unapplied_payments"] = payments
    if ap_plan["given"]:
        result["imported_open_bills"] = bills
        result["imported_vendor_credits"] = credits
        result["imported_unapplied_bill_payments"] = bill_payments
    return result
